from dataclasses import dataclass


@dataclass(frozen=True)
class MessageAvatarRule:
    id: int | None
    sender_id: str
    start_at: str
    end_at: str | None
    relative_path: str
    original_filename: str
    created_at: str | None
    updated_at: str | None
