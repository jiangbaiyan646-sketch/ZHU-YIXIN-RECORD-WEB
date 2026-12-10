import sqlite3

from app.db import create_stage_record, init_db, list_stage_records
from app.models import StageRecord


def test_init_db_is_idempotent(tmp_path):
    db_path = str(tmp_path / "stages.db")

    init_db(db_path)
    init_db(db_path)

    with sqlite3.connect(db_path) as connection:
        table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='stage_records'"
        ).fetchone()
    assert table == ("stage_records",)


def test_records_are_returned_in_display_order(tmp_path):
    db_path = str(tmp_path / "stages.db")
    init_db(db_path)

    later = StageRecord(
        event_date="2018-01-02",
        team="Team X",
        show_name="Show B",
        song_name="Song B",
        notes="",
        primary_url=None,
        display_order=2,
    )
    earlier = StageRecord(
        event_date="2018-01-01",
        team="Team X",
        show_name="Show A",
        song_name="Song A",
        notes="",
        primary_url=None,
        display_order=1,
    )
    create_stage_record(db_path, later)
    create_stage_record(db_path, earlier)

    records = list_stage_records(db_path)

    assert [record.song_name for record in records] == ["Song A", "Song B"]
