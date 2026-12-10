from dataclasses import dataclass
from pathlib import Path

from .db import list_stage_records
from .models import StageRecord


@dataclass(frozen=True)
class StageGroup:
    event_date: str
    year: int
    team: str
    show_name: str
    records: list[StageRecord]


def record_to_public_dict(record: StageRecord) -> dict:
    return {
        "id": record.id,
        "date": record.event_date,
        "year": int(record.event_date[:4]),
        "team": record.team,
        "show_name": record.show_name,
        "song_name": record.song_name,
        "notes": record.notes,
        "primary_url": record.primary_url,
        "display_order": record.display_order,
    }


def group_records(records: list[StageRecord]) -> list[StageGroup]:
    groups: list[StageGroup] = []
    for record in records:
        if groups and (groups[-1].event_date, groups[-1].team, groups[-1].show_name) == (record.event_date, record.team, record.show_name):
            previous = groups[-1]
            groups[-1] = StageGroup(previous.event_date, previous.year, previous.team, previous.show_name, [*previous.records, record])
        else:
            groups.append(StageGroup(record.event_date, int(record.event_date[:4]), record.team, record.show_name, [record]))
    return groups


def public_records(db_path: str) -> list[dict]:
    return [record_to_public_dict(record) for record in list_stage_records(db_path)]
