import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import MESSAGE_ROOM_ID
from .message_db import merge_message_archive
from .message_models import MediaRecord, MessageArchive, MessageRecord


@dataclass(frozen=True)
class ImportErrorItem:
    line: int
    message: str


@dataclass(frozen=True)
class RawMessage:
    key: str
    sort_time: int
    sent_at: str
    message_type: str
    sender_id: str
    sender_name: str
    sender_avatar_url: str | None
    sender_role_id: int
    content: dict[str, Any]
    original: dict[str, Any]


@dataclass(frozen=True)
class MessageImportReport:
    added_count: int
    updated_count: int
    skipped_existing_count: int
    skipped_non_member_count: int
    media_count: int
    skipped_blank_lines: int
    errors: list[ImportErrorItem]

    @property
    def imported_count(self) -> int:
        return self.added_count + self.updated_count


def parse_message_line(line: str, line_number: int) -> RawMessage | ImportErrorItem:
    try:
        value = json.loads(line)
    except json.JSONDecodeError as exc:
        return ImportErrorItem(line_number, f"JSON 格式错误：{exc.msg}")
    if not isinstance(value, dict):
        return ImportErrorItem(line_number, "消息必须是 JSON 对象")

    missing = [field for field in ("key", "messageType", "sender", "content") if not value.get(field)]
    if "sortTime" not in value and "timeStr" not in value:
        missing.append("sortTime/timeStr")
    if missing:
        return ImportErrorItem(line_number, f"缺少字段：{', '.join(missing)}")

    sender = value["sender"]
    content = value["content"]
    if not isinstance(sender, dict):
        return ImportErrorItem(line_number, "sender 必须是 JSON 对象")
    if not isinstance(content, dict):
        return ImportErrorItem(line_number, "content 必须是 JSON 对象")
    if not sender.get("userId") or not sender.get("name"):
        return ImportErrorItem(line_number, "sender 缺少 userId 或 name")

    try:
        sort_time = int(value["sortTime"]) if value.get("sortTime") is not None else _time_str_to_millis(value["timeStr"])
        role_id = int(sender.get("roleId", 3))
    except (TypeError, ValueError):
        return ImportErrorItem(line_number, "sortTime/timeStr 或 roleId 不是有效数字")

    return RawMessage(
        key=str(value["key"]),
        sort_time=sort_time,
        sent_at=str(value.get("timeStr", "")),
        message_type=str(value["messageType"]),
        sender_id=str(sender["userId"]),
        sender_name=str(sender["name"]),
        sender_avatar_url=_safe_url(sender.get("avatarUrl")),
        sender_role_id=role_id,
        content=content,
        original=value,
    )


def normalize_message(
    raw: RawMessage,
    archive_id: int | None,
) -> tuple[MessageRecord, list[MediaRecord]]:
    message = MessageRecord(
        archive_id=archive_id,
        source_key=raw.key,
        sort_time=raw.sort_time,
        sent_at=raw.sent_at,
        message_type=raw.message_type,
        sender_id=raw.sender_id,
        sender_name=raw.sender_name,
        sender_avatar_url=raw.sender_avatar_url,
        text_content=_message_text(raw),
        reply_summary=_reply_summary(raw),
        raw_content_json=json.dumps(raw.content, ensure_ascii=False, separators=(",", ":")),
        origin="yaya_msg",
    )
    media = _media_for_message(raw)
    return message, media


def import_jsonl(
    path: str,
    db_path: str,
    room_id: str = MESSAGE_ROOM_ID,
    room_name: str = "大房间",
) -> MessageImportReport:
    parsed: list[RawMessage] = []
    errors: list[ImportErrorItem] = []
    skipped_blank_lines = 0
    skipped_non_member_count = 0
    seen_keys: set[str] = set()

    with Path(path).open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                skipped_blank_lines += 1
                continue
            result = parse_message_line(line, line_number)
            if isinstance(result, ImportErrorItem):
                errors.append(result)
                continue
            if result.sender_role_id not in {2, 3}:
                skipped_non_member_count += 1
                continue
            if result.key in seen_keys:
                errors.append(ImportErrorItem(line_number, f"重复消息 key：{result.key}"))
                continue
            seen_keys.add(result.key)
            parsed.append(result)

    if errors:
        return MessageImportReport(0, 0, 0, skipped_non_member_count, 0, skipped_blank_lines, errors)

    messages: list[MessageRecord] = []
    media: list[MediaRecord] = []
    for raw in parsed:
        message, message_media = normalize_message(raw, None)
        messages.append(message)
        media.extend(message_media)

    archive = MessageArchive(
        room_id=room_id,
        room_name=room_name,
        source_filename=Path(path).name,
        imported_at=datetime.now(timezone.utc).isoformat(),
        message_count=len(messages),
    )
    from . import private_cos
    if messages and private_cos.enabled():
        try:
            private_cos.backup("messages", ".jsonl", Path(path).read_bytes())
        except Exception:
            error = ImportErrorItem(0, "消息文件备份失败，未写入数据库。")
            return MessageImportReport(0, 0, 0, skipped_non_member_count, 0, skipped_blank_lines, [error])
    merged = merge_message_archive(db_path, archive, messages, media)
    if private_cos.enabled():
        from .yaya_cos import cache_import
        cache_import(m.sender_avatar_url for m in messages)
    return MessageImportReport(
        merged.added_count,
        merged.updated_count,
        merged.skipped_existing_count,
        skipped_non_member_count,
        merged.media_count,
        skipped_blank_lines,
        [],
    )


def _time_str_to_millis(value: Any) -> int:
    parsed = datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S")
    return int(parsed.replace(tzinfo=timezone.utc).timestamp() * 1000)


def _safe_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    return value if parsed.scheme.lower() in {"http", "https"} and parsed.netloc else None


def _payload(content: dict[str, Any], *names: str) -> dict[str, Any]:
    for name in names:
        value = content.get(name)
        if isinstance(value, dict):
            return value
    return content


def _first_value(value: Any, keys: tuple[str, ...]) -> Any:
    if isinstance(value, dict):
        for key in keys:
            if value.get(key) not in (None, ""):
                return value[key]
        for nested in value.values():
            found = _first_value(nested, keys)
            if found not in (None, ""):
                return found
    elif isinstance(value, list):
        for nested in value:
            found = _first_value(nested, keys)
            if found not in (None, ""):
                return found
    return None


def _message_text(raw: RawMessage) -> str:
    if raw.message_type == "TEXT":
        return str(raw.content.get("text", ""))
    if raw.message_type == "LIVEPUSH":
        payload = _payload(raw.content, "livePushInfo")
        return str(payload.get("liveTitle", "直播消息"))
    if raw.message_type in {"IMAGE", "EXPRESSIMAGE", "VIDEO", "FLIPCARD_VIDEO"}:
        return ""
    summary = _first_value(raw.content, ("title", "text", "content", "name"))
    if summary is not None:
        return str(summary)
    return raw.message_type


def _reply_summary(raw: RawMessage) -> str | None:
    if raw.message_type not in {"REPLY", "AUDIO_REPLY", "GIFTREPLY", "AUDIO_GIFT_REPLY"}:
        return None
    payload = _payload(raw.content, "replyInfo", "giftReplyInfo")
    summary = _first_value(payload, ("replyText", "text", "content", "title", "name"))
    return str(summary) if summary is not None else "回复消息"


def _media_for_message(raw: RawMessage) -> list[MediaRecord]:
    if raw.message_type in {"IMAGE", "EXPRESSIMAGE"}:
        kind = "image"
        payload = _payload(raw.content, "expressImgInfo")
        url_keys = ("url", "imageUrl", "videoUrl", "mediaUrl", "emotionRemote")
    elif raw.message_type in {"VIDEO", "FLIPCARD_VIDEO"}:
        kind = "video"
        payload = _payload(raw.content, "filpCardInfo")
        if raw.message_type == "FLIPCARD_VIDEO":
            answer = payload.get("answer")
            if isinstance(answer, str):
                try:
                    parsed_answer = json.loads(answer)
                except json.JSONDecodeError:
                    parsed_answer = None
                if isinstance(parsed_answer, dict):
                    payload = parsed_answer
        url_keys = ("url", "imageUrl", "videoUrl", "mediaUrl")
    else:
        return []

    url = _first_value(payload, url_keys)
    safe_url = _safe_url(url)
    if not safe_url:
        return []
    return [
        MediaRecord(
            message_id=None,
            kind=kind,
            url=safe_url,
            mime_or_extension=_first_value(payload, ("ext", "extension")),
            width=_as_int(_first_value(payload, ("w", "width"))),
            height=_as_int(_first_value(payload, ("h", "height"))),
            duration=_as_int(_first_value(payload, ("dur", "duration"))),
            message_source_key=raw.key,
        )
    ]


def _as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
