import sqlite3
import os
from pathlib import Path

from .models import StageRecord
from .message_db import init_message_db


def get_connection(db_path: str) -> sqlite3.Connection:
    if os.getenv("CLOUDBASE_ENV_ID"):
        from .cloudbase_pg import CloudBaseConnection
        return CloudBaseConnection()
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path: str) -> None:
    if os.getenv("CLOUDBASE_ENV_ID"):
        return
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS stage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_date TEXT NOT NULL,
                team TEXT NOT NULL,
                show_name TEXT NOT NULL,
                song_name TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                primary_url TEXT,
                display_order INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_stage_records_event_date "
            "ON stage_records(event_date)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_stage_records_display_order "
            "ON stage_records(display_order)"
        )
    init_message_db(db_path)
    from .chronicle_db import init_chronicle_db
    init_chronicle_db(db_path)
    from .weibo_db import init_weibo_db

    init_weibo_db(db_path)


def create_stage_record(db_path: str, record: StageRecord) -> int:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO stage_records
                (event_date, team, show_name, song_name, notes, primary_url, display_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.event_date,
                record.team,
                record.show_name,
                record.song_name,
                record.notes,
                record.primary_url,
                record.display_order,
            ),
        )
        return int(cursor.lastrowid)


def insert_stage_record_before(db_path: str, record: StageRecord, before_id: int | None) -> int:
    with get_connection(db_path) as connection:
        target_order = None
        if before_id is not None:
            row = connection.execute("SELECT display_order FROM stage_records WHERE id=?", (before_id,)).fetchone()
            if row:
                target_order = int(row["display_order"])
        if target_order is None:
            target_order = int(connection.execute("SELECT COALESCE(MAX(display_order), 0) + 1 FROM stage_records").fetchone()[0])
        else:
            connection.execute("UPDATE stage_records SET display_order=display_order+1 WHERE display_order>=?", (target_order,))
        cursor = connection.execute(
            """
            INSERT INTO stage_records
                (event_date, team, show_name, song_name, notes, primary_url, display_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (record.event_date, record.team, record.show_name, record.song_name, record.notes, record.primary_url, target_order),
        )
        return int(cursor.lastrowid)


def list_stage_records(db_path: str) -> list[StageRecord]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT id, event_date, team, show_name, song_name, notes, primary_url, display_order
            FROM stage_records
            ORDER BY display_order ASC, id ASC
            """
        ).fetchall()
    return [StageRecord(**dict(row)) for row in rows]


def _row_to_record(row: sqlite3.Row) -> StageRecord:
    return StageRecord(**dict(row))


def get_stage_record(db_path: str, record_id: int) -> StageRecord | None:
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT * FROM stage_records WHERE id=?", (record_id,)).fetchone()
    return _row_to_record(row) if row else None


def update_stage_record(db_path: str, record_id: int, record: StageRecord) -> bool:
    with get_connection(db_path) as connection:
        result = connection.execute(
            """UPDATE stage_records SET event_date=?, team=?, show_name=?, song_name=?, notes=?, primary_url=? WHERE id=?""",
            (record.event_date, record.team, record.show_name, record.song_name, record.notes, record.primary_url, record_id),
        )
    return result.rowcount == 1


def delete_stage_record(db_path: str, record_id: int) -> bool:
    with get_connection(db_path) as connection:
        result = connection.execute("DELETE FROM stage_records WHERE id=?", (record_id,))
    return result.rowcount == 1


def next_display_order(db_path: str) -> int:
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT COALESCE(MAX(display_order), 0) + 1 AS next_order FROM stage_records").fetchone()
    return int(row["next_order"])


def move_stage_record(db_path: str, record_id: int, direction: int) -> bool:
    records = list_stage_records(db_path)
    index = next((index for index, record in enumerate(records) if record.id == record_id), None)
    target = None if index is None else index + direction
    if target is None or target < 0 or target >= len(records):
        return False
    current = records[index]
    other = records[target]
    with get_connection(db_path) as connection:
        connection.execute(
            "UPDATE stage_records SET display_order=CASE WHEN id=? THEN ? WHEN id=? THEN ? END WHERE id IN (?,?)",
            (current.id, other.display_order, other.id, current.display_order, current.id, other.id),
        )
    return True

