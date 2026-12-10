from dataclasses import dataclass


@dataclass(frozen=True)
class StageRecord:
    event_date: str
    team: str
    show_name: str
    song_name: str
    notes: str = ""
    primary_url: str | None = None
    display_order: int = 0
    id: int | None = None


@dataclass(frozen=True)
class RawStageRow:
    event_date: str
    team: str
    show_name: str
    song_name: str
    notes: str = ""
    primary_url: str | None = None
    source_row: int = 0


@dataclass(frozen=True)
class NormalizedStageRow(RawStageRow):
    pass
