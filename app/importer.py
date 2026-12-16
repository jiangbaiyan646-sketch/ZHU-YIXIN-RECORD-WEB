from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import os
from . import workbooks
import re
from urllib.parse import urlparse

from .db import get_connection, init_db
from .models import NormalizedStageRow, RawStageRow, StageRecord


HEADERS = {"日期": "event_date", "队伍": "team", "公演名称": "show_name", "曲目名称": "song_name", "备注": "notes", "主链接": "primary_url"}


@dataclass(frozen=True)
class ImportResult:
    rows: list[RawStageRow]
    errors: list[str]
    skipped_blank_rows: int = 0


@dataclass(frozen=True)
class ImportReport:
    imported_count: int
    skipped_blank_rows: int
    errors: list[str]


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _normalize_date(value: object) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = _text(value).replace("/", "-").replace(".", "-")
    compact = re.fullmatch(r"(\d{8})(?:-\d+)?", text)
    if compact:
        text = f"{compact.group(1)[:4]}-{compact.group(1)[4:6]}-{compact.group(1)[6:]}"
    for pattern in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y年%m月%d日"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"日期格式无法识别：{text or '空值'}")


def is_safe_url(value: str) -> bool:
    if not value:
        return True
    try:
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


def _read_sheets(path: str) -> tuple[list[tuple[str, list[list[object]]]], list[str]]:
    suffix = Path(path).suffix.lower()
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheets = [
                (sheet.title, [list(row) for row in sheet.iter_rows(values_only=True)])
                for sheet in workbook.worksheets
            ]
            return sheets, []
        finally:
            workbook.close()
    if suffix == ".xls":
        import xlrd

        book = xlrd.open_workbook(path)
        sheets = []
        for sheet in book.sheets():
            rows = [sheet.row_values(index) for index in range(sheet.nrows)]
            headers = [_text(value) for value in rows[0]] if rows else []
            date_index = headers.index("日期") if "日期" in headers else None
            if date_index is not None:
                for row_index in range(1, sheet.nrows):
                    cell = sheet.cell(row_index, date_index)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        rows[row_index][date_index] = xlrd.xldate_as_datetime(cell.value, book.datemode)
            sheets.append((sheet.name, rows))
        return sheets, []
    return [], ["只支持 .xls 或 .xlsx 文件"]


def parse_workbook(path: str) -> ImportResult:
    try:
        sheets, errors = _read_sheets(path)
    except Exception as exc:
        return ImportResult([], [f"无法读取工作簿：{exc}"])
    if errors or not sheets:
        return ImportResult([], errors or ["工作表为空"])

    rows: list[RawStageRow] = []
    skipped = 0
    for sheet_name, values in sheets:
        if not values:
            continue
        header = [_text(value) for value in values[0]]
        positions = {name: index for index, name in enumerate(header) if name in HEADERS}
        missing = [name for name in ("日期", "队伍", "公演名称", "曲目名称") if name not in positions]
        if missing:
            errors.append(f"工作表「{sheet_name}」缺少表头：{', '.join(missing)}")
            continue
        for source_row, values_row in enumerate(values[1:], start=2):
            cells = [_text(value) for value in values_row]
            fields = {
                key: cells[index] if index < len(cells) else ""
                for header_name, index in positions.items()
                for key in [HEADERS[header_name]]
            }
            if not any(fields.values()):
                skipped += 1
                continue
            raw_date = fields["event_date"]
            try:
                normalized_date = _normalize_date(raw_date) if raw_date else ""
            except ValueError as exc:
                errors.append(f"工作表「{sheet_name}」第 {source_row} 行：{exc}")
                normalized_date = ""
            row = RawStageRow(
                normalized_date,
                fields["team"],
                fields["show_name"],
                fields["song_name"],
                fields.get("notes", ""),
                fields.get("primary_url") or None,
                source_row,
            )
            if row.primary_url and not is_safe_url(row.primary_url):
                errors.append(f"工作表「{sheet_name}」第 {source_row} 行：链接必须是 http 或 https 地址")
            rows.append(row)
    return ImportResult(rows, errors, skipped)


def normalize_rows(rows: list[RawStageRow]) -> list[NormalizedStageRow]:
    normalized: list[NormalizedStageRow] = []
    current_date = ""
    current_team = ""
    current_show_name = ""
    for row in rows:
        event_date = row.event_date or current_date
        team = row.team or current_team
        show_name = row.show_name or current_show_name
        if not event_date:
            raise ValueError(f"第 {row.source_row} 行：曲目没有可继承的日期")
        if not team or not show_name:
            raise ValueError(f"第 {row.source_row} 行：队伍和公演名称不能为空")
        normalized_row = NormalizedStageRow(
            event_date,
            team,
            show_name,
            row.song_name,
            row.notes,
            row.primary_url,
            row.source_row,
        )
        normalized.append(normalized_row)
        current_date = event_date
        current_team = team
        current_show_name = show_name
    return normalized


def import_workbook(path: str, db_path: str) -> ImportReport:
    parsed = parse_workbook(path)
    if parsed.errors:
        return ImportReport(0, parsed.skipped_blank_rows, parsed.errors)
    try:
        rows = normalize_rows(parsed.rows)
    except ValueError as exc:
        return ImportReport(0, parsed.skipped_blank_rows, [str(exc)])
    if not rows:
        return ImportReport(0, parsed.skipped_blank_rows, ["导入文件没有有效舞台记录，未修改现有数据"])

    init_db(db_path)
    with get_connection(db_path) as connection:
        values = [(r.event_date, r.team, r.show_name, r.song_name, r.notes, r.primary_url) for r in rows]
        if os.getenv("CLOUDBASE_ENV_ID"):
            workbooks.replace_cloud(connection, Path(path), values)
            return ImportReport(len(rows), parsed.skipped_blank_rows, [])
        workbooks.rotate_local(connection, Path(path))
        connection.execute("DELETE FROM stage_records")
        connection.executemany(
            """
            INSERT INTO stage_records
                (event_date, team, show_name, song_name, notes, primary_url, display_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [(*row, order) for order, row in enumerate(values, start=1)],
        )
    return ImportReport(len(rows), parsed.skipped_blank_rows, [])
