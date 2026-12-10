from dataclasses import dataclass


@dataclass(frozen=True)
class MessageArchive:
    room_id: str
    room_name: str
    source_filename: str
    imported_at: str
    message_count: int = 0
    id: int | None = None


@dataclass(frozen=True)
class MessageRecord:
    archive_id: int | None
    source_key: str
    sort_time: int
    sent_at: str
    message_type: str
    sender_id: str
    sender_name: str
    sender_avatar_url: str | None
    text_content: str
    reply_summary: str | None
    raw_content_json: str
    id: int | None = None
    origin: str = "msg48_history"


@dataclass(frozen=True)
class MessagePage:
    items: list[MessageRecord]
    total: int
    page: int
    page_size: int
    has_more: bool


@dataclass(frozen=True)
class MessageMergeReport:
    added_count: int
    updated_count: int
    skipped_existing_count: int
    media_count: int


@dataclass(frozen=True)
class MediaRecord:
    message_id: int | None
    kind: str
    url: str
    mime_or_extension: str | None
    width: int | None
    height: int | None
    duration: int | None
    message_source_key: str | None = None
    id: int | None = None


@dataclass(frozen=True)
class MediaMessageItem:
    media: MediaRecord
    message: MessageRecord


@dataclass(frozen=True)
class MediaPage:
    items: list[MediaMessageItem]
    total: int
    page: int
    page_size: int
    has_more: bool
