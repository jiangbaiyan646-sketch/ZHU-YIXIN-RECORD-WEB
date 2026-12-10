from app.models import StageRecord
from app.routes_public import group_records, record_to_public_dict


def test_group_records_shows_shared_context_once_for_same_date():
    records = [
        StageRecord("2018-01-01", "Team X", "Show A", "Song 1", display_order=1),
        StageRecord("2018-01-01", "Team X", "Show A", "Song 2", display_order=2),
        StageRecord("2018-01-02", "Team Y", "Show B", "Song 3", display_order=3),
    ]

    groups = group_records(records)

    assert [(group.event_date, group.year, len(group.records)) for group in groups] == [
        ("2018-01-01", 2018, 2),
        ("2018-01-02", 2018, 1),
    ]
    assert groups[0].team == "Team X"
    assert groups[0].show_name == "Show A"


def test_public_record_contains_complete_search_context_and_link():
    record = StageRecord("2018-01-01", "Team X", "Show A", "Song 1", "note", "https://example.com", 1, 7)

    public = record_to_public_dict(record)

    assert public == {
        "id": 7,
        "date": "2018-01-01",
        "year": 2018,
        "team": "Team X",
        "show_name": "Show A",
        "song_name": "Song 1",
        "notes": "note",
        "primary_url": "https://example.com",
        "display_order": 1,
    }


def test_same_date_different_performances_keep_separate_context():
    records = [
        StageRecord("2018-01-01", "Team X", "Show A", "Song 1", display_order=1),
        StageRecord("2018-01-01", "Team Y", "Show B", "Song 2", display_order=2),
    ]

    groups = group_records(records)

    assert [(group.team, group.show_name, len(group.records)) for group in groups] == [
        ("Team X", "Show A", 1),
        ("Team Y", "Show B", 1),
    ]
