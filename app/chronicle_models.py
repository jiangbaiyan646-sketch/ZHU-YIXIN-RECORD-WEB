from dataclasses import dataclass


@dataclass(frozen=True)
class ChronicleEvent:
    id: int | None
    event_date: str
    title: str
    description: str


@dataclass(frozen=True)
class ChronicleAlbum:
    id: int | None
    title: str
    archive_month: str
    cover_image_id: int | None


@dataclass(frozen=True)
class ChronicleImage:
    id: int | None
    album_id: int
    relative_path: str
    mime_type: str
    sort_order: int
