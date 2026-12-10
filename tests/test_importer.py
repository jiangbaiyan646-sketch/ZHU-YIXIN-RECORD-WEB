from pathlib import Path

from app.importer import import_workbook, normalize_rows, parse_workbook
from app.models import RawStageRow


def test_normalize_rows_inherits_only_consecutive_blank_dates():
    rows = [
        RawStageRow("2018-01-01", "Team X", "Show A", "Song 1", ""),
        RawStageRow("", "", "", "Song 2", ""),
        RawStageRow("2018-01-02", "Team Y", "Show B", "Song 3", ""),
    ]

    normalized = normalize_rows(rows)

    assert [(row.event_date, row.team, row.show_name) for row in normalized] == [
        ("2018-01-01", "Team X", "Show A"),
        ("2018-01-01", "Team X", "Show A"),
        ("2018-01-02", "Team Y", "Show B"),
    ]


def test_parse_xlsx_recognizes_chinese_headers_and_optional_link(tmp_path):
    pytest = __import__("pytest")
    openpyxl = pytest.importorskip("openpyxl")
    path = Path(tmp_path) / "stages.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["日期", "队伍", "公演名称", "曲目名称", "备注", "主链接"])
    sheet.append(["2018-01-01", "Team X", "Show A", "Song 1", "首演", "https://example.com"])
    workbook.save(path)

    result = parse_workbook(str(path))

    assert result.errors == []
    assert result.rows[0].song_name == "Song 1"
    assert result.rows[0].primary_url == "https://example.com"


def test_parse_xls_converts_native_excel_date(tmp_path):
    xlwt = __import__("pytest").importorskip("xlwt")
    import datetime

    path = Path(tmp_path) / "stages.xls"
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("舞台")
    for index, header in enumerate(["日期", "队伍", "公演名称", "曲目名称", "备注"]):
        sheet.write(0, index, header)
    style = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    sheet.write(1, 0, datetime.datetime(2018, 1, 1), style)
    for index, value in enumerate(["Team X", "Show A", "Song 1", ""]):
        sheet.write(1, index + 1, value)
    workbook.save(str(path))

    result = parse_workbook(str(path))

    assert result.errors == []
    assert result.rows[0].event_date == "2018-01-01"


def test_parse_xls_converts_eight_digit_numeric_date(tmp_path):
    xlwt = __import__("pytest").importorskip("xlwt")

    path = Path(tmp_path) / "stages-with-compact-date.xls"
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("舞台")
    for index, header in enumerate(["日期", "队伍", "公演名称", "曲目名称", "备注"]):
        sheet.write(0, index, header)
    sheet.write(1, 0, 20170429)
    for index, value in enumerate(["Team X", "Show A", "Song 1", ""]):
        sheet.write(1, index + 1, value)
    workbook.save(str(path))

    result = parse_workbook(str(path))

    assert result.errors == []
    assert result.rows[0].event_date == "2017-04-29"


def test_parse_xls_reads_all_year_worksheets(tmp_path):
    xlwt = __import__("pytest").importorskip("xlwt")

    path = Path(tmp_path) / "stages-by-year.xls"
    workbook = xlwt.Workbook()
    headers = ["日期", "队伍", "公演名称", "曲目名称", "备注"]
    for year, compact_date in [("2017", 20170429), ("2018", 20180101)]:
        sheet = workbook.add_sheet(year)
        for index, header in enumerate(headers):
            sheet.write(0, index, header)
        sheet.write(1, 0, compact_date)
        for index, value in enumerate(["Team X", f"Show {year}", "Song 1", ""]):
            sheet.write(1, index + 1, value)
    workbook.save(str(path))

    result = parse_workbook(str(path))

    assert result.errors == []
    assert [row.event_date for row in result.rows] == ["2017-04-29", "2018-01-01"]


def test_parse_xls_allows_optional_notes_column_per_worksheet(tmp_path):
    xlwt = __import__("pytest").importorskip("xlwt")

    path = Path(tmp_path) / "stages-without-notes.xls"
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("2021")
    for index, header in enumerate(["日期", "队伍", "公演名称", "曲目名称"]):
        sheet.write(0, index, header)
    for index, value in enumerate([20210101, "Team X", "Show 2021", "Song 1"]):
        sheet.write(1, index, value)
    workbook.save(str(path))

    result = parse_workbook(str(path))

    assert result.errors == []
    assert result.rows[0].notes == ""


def test_import_rejects_song_without_a_date_group(tmp_path):
    openpyxl = __import__("openpyxl")
    source = Path(tmp_path) / "invalid.xlsx"
    database = Path(tmp_path) / "stages.db"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["日期", "队伍", "公演名称", "曲目名称", "备注"])
    sheet.append(["", "", "", "Song without date", ""])
    workbook.save(source)

    report = import_workbook(str(source), str(database))

    assert report.imported_count == 0
    assert any("第 2 行" in error for error in report.errors)


def test_normalize_rejects_missing_team_or_show():
    rows = [RawStageRow("2018-01-01", "", "Show A", "Song 1", "", source_row=2)]

    with __import__("pytest").raises(ValueError, match="队伍和公演名称不能为空"):
        normalize_rows(rows)


def test_normalize_allows_performance_without_individual_song():
    rows = [RawStageRow("2018-01-01", "Team X", "Show A", "", "参加公演")]

    normalized = normalize_rows(rows)

    assert normalized[0].song_name == ""
    assert normalized[0].notes == "参加公演"


def test_normalize_inherits_missing_context_fields_even_when_date_repeats():
    rows = [
        RawStageRow("2018-04-07", "Team X", "Show A", "Song 1"),
        RawStageRow("2018-04-07", "", "Show B", "Song 2"),
    ]

    normalized = normalize_rows(rows)

    assert [(row.event_date, row.team, row.show_name) for row in normalized] == [
        ("2018-04-07", "Team X", "Show A"),
        ("2018-04-07", "Team X", "Show B"),
    ]
