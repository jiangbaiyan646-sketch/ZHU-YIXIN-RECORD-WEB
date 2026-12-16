"""Private workbook versions. Database commit selects the visible COS objects."""
import logging
import os
from pathlib import Path

from . import private_cos
from .db import get_connection


class BackupError(Exception):
    pass


def replace_cloud(connection, path, rows):
    if not private_cos.enabled():
        raise BackupError("独立 COS 尚未启用，未改动舞台记录。")
    try:
        key = private_cos.backup("excel", path.suffix.lower(), path.read_bytes())
    except Exception:
        raise BackupError("Excel 备份上传失败，未改动舞台记录。") from None
    try:
        result = connection.call_rpc("app_replace_stages", {"payload": {"key": key, "rows": rows}})
        if result.get("count") != len(rows):
            raise ValueError()
    except Exception:
        # A timeout can follow a committed transaction. Never delete the new key here.
        raise BackupError("未收到数据库完整确认，请先核对当前版和舞台记录，再决定是否重试。") from None
    expired = result.get("expired")
    if expired and expired != key:
        try:
            private_cos.remove(private_cos.excel_key(expired))
        except Exception:
            logging.warning("旧版 Excel 清理失败，已保留新版本。")


def rotate_local(connection, path):
    connection.execute("""CREATE TABLE IF NOT EXISTS stage_workbooks (
        slot TEXT PRIMARY KEY, suffix TEXT NOT NULL, content BLOB NOT NULL)""")
    connection.execute("DELETE FROM stage_workbooks WHERE slot='previous'")
    connection.execute("UPDATE stage_workbooks SET slot='previous' WHERE slot='current'")
    connection.execute("INSERT INTO stage_workbooks VALUES ('current',?,?)",
                       (path.suffix.lower(), path.read_bytes()))


def download(db_path, slot):
    if slot not in ("current", "previous"):
        return None
    with get_connection(db_path) as connection:
        if os.getenv("CLOUDBASE_ENV_ID"):
            if not private_cos.enabled():
                return None
            key = connection.call_rpc("app_excel_version", {"requested_slot":slot}).get("key")
            return (Path(key).suffix, private_cos.read_excel(key)) if key else None
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stage_workbooks'").fetchone():
            return None
        row = connection.execute("SELECT suffix, content FROM stage_workbooks WHERE slot=?", (slot,)).fetchone()
        return tuple(row) if row else None
