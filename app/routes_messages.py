import json
import os
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from fastapi.responses import StreamingResponse

from .config import ZHU_YIXIN_EXPORT_SENDER_ID
from .message_avatar_db import find_message_avatar_rule
from .message_avatar_storage import public_message_avatar_url
from .message_db import context_messages, get_media_message_item, get_message_avatar, list_media, list_messages, query_media_page, query_messages


def public_message_payload(db_path: str, room_id: str) -> list[dict]:
    messages = list_messages(db_path, room_id)
    media = list_media(db_path, room_id)
    media_by_message: dict[int, list[dict]] = {}
    for item in media:
        media_by_message.setdefault(item.message_id, []).append(_media_dict(item))

    payload = []
    for message in messages:
        item = {
            "id": message.id,
            "source_key": message.source_key,
            "timestamp": message.sent_at,
            "sort_time": message.sort_time,
            "type": message.message_type,
            "sender": {
                "id": message.sender_id,
                "name": message.sender_name,
                "avatar_url": _sender_avatar_url(db_path, message),
            },
            "text": message.text_content,
            "reply_summary": message.reply_summary,
            "media": media_by_message.get(message.id, []),
        }
        if message.message_type == "LIVEPUSH":
            item["live"] = _live_payload(message.raw_content_json, message.text_content)
        payload.append(item)
    return payload


def public_message_page_payload(db_path: str, room_id: str, *, start_date=None, end_date=None, query=None, order="desc", page=1, page_size=100, around=None):
    if around:
        messages = context_messages(db_path, room_id, around)
        if messages is None:
            return None
        return {"items": _page_items(db_path, room_id, messages), "context": True, "focus_source_key": around}
    result = query_messages(db_path, room_id, start_date=start_date, end_date=end_date, query=query, order=order, page=page, page_size=page_size)
    return {"items": _page_items(db_path, room_id, result.items), "total": result.total, "page": result.page, "page_size": result.page_size, "has_more": result.has_more, "context": False}


def _page_rules(db_path, messages):
    if any(m.sender_id == ZHU_YIXIN_EXPORT_SENDER_ID and
           not (m.origin == "yaya_msg" and m.sender_avatar_url and
                (_YAYA_URLS is None or m.sender_avatar_url in _YAYA_URLS)) for m in messages):
        from .message_avatar_db import list_message_avatar_rules
        return list_message_avatar_rules(db_path, ZHU_YIXIN_EXPORT_SENDER_ID)
    return []


def _page_items(db_path: str, room_id: str, messages: list) -> list[dict]:
    media_by_message: dict[int, list[dict]] = {}
    message_ids = {message.id for message in messages}
    for media in list_media(db_path, room_id, message_ids=message_ids):
        media_by_message.setdefault(media.message_id, []).append(_media_dict(media))
    rules = _page_rules(db_path, messages)
    return [_message_dict(db_path, message, media_by_message.get(message.id, []), avatar_rules=rules) for message in messages]


def _message_dict(db_path: str, message, media: list[dict], *, avatar_rules=None, avatar_urls=None):
    item = {
        "id": message.id, "source_key": message.source_key, "timestamp": message.sent_at, "sort_time": message.sort_time,
        "type": message.message_type, "sender": {"id": message.sender_id, "name": message.sender_name, "avatar_url": _sender_avatar_url(db_path, message, avatar_rules, avatar_urls)},
        "text": "" if message.message_type == "AUDIO" else message.text_content,
        "reply_summary": message.reply_summary,
        "media": [*media, *_audio_media(message)],
    }
    reply_member_name = _reply_member_name(message)
    if reply_member_name:
        item["reply_member_name"] = reply_member_name
    if message.message_type == "LIVEPUSH":
        item["live"] = _live_payload(message.raw_content_json, message.text_content)
    return item


def _audio_media(message) -> list[dict]:
    if message.message_type != "AUDIO":
        return []
    try:
        content = json.loads(message.raw_content_json)
    except json.JSONDecodeError:
        return []
    url = _safe_url(content.get("url")) if isinstance(content, dict) else None
    if not url:
        return []
    return [{
        "kind": "audio",
        "url": url,
        "extension": content.get("ext"),
        "duration": content.get("dur"),
    }]


def _reply_member_name(message) -> str | None:
    if message.message_type not in {"REPLY", "AUDIO_REPLY", "GIFTREPLY", "AUDIO_GIFT_REPLY"}:
        return None
    try:
        content = json.loads(message.raw_content_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(content, dict):
        return None
    reply = content.get("replyInfo") or content.get("giftReplyInfo")
    name = reply.get("replyName") if isinstance(reply, dict) else None
    if isinstance(name, str) and name.startswith(("SNH48-", "GNZ48-", "BEJ48-", "CKG48-", "SHY48-")):
        return name
    return None


def _local_yaya_urls():
    config = os.getenv('LOCAL_YAYA_MAP')
    if not config or os.getenv('CLOUDBASE_ENV_ID') or not Path(config).is_file():
        return None
    root = Path(os.environ['MESSAGE_AVATAR_MEDIA_ROOT'])
    mapping = json.loads(Path(config).read_text(encoding='utf-8'))
    return {url: public_message_avatar_url(path) for url, path in mapping.items()
            if path.startswith('yaya/') and (root / path).is_file()}


_YAYA_URLS = _local_yaya_urls()


def _sender_avatar_url(db_path: str, message, avatar_rules=None, avatar_urls=None) -> str | None:
    """Prefer a YaYa avatar, otherwise resolve the local historical fallback."""
    if message.origin == "yaya_msg" and message.sender_avatar_url:
        from . import private_cos
        if private_cos.enabled():
            from .yaya_cos import cached_url
            return cached_url(message.sender_avatar_url) or message.sender_avatar_url
        if _YAYA_URLS is None:
            return message.sender_avatar_url
        if message.sender_avatar_url in _YAYA_URLS:
            return _YAYA_URLS[message.sender_avatar_url]
    if message.sender_id == ZHU_YIXIN_EXPORT_SENDER_ID:
        if avatar_rules is None:
            rule = find_message_avatar_rule(db_path, message.sender_id, message.sent_at)
        else:
            from .message_avatar_db import _normalized_time
            instant = _normalized_time(message.sent_at)
            rule = next((r for r in reversed(avatar_rules) if r.start_at <= instant and
                         (r.end_at is None or r.end_at > instant)), None)
        if rule:
            if avatar_urls is not None:
                return avatar_urls[rule.relative_path]
            return public_message_avatar_url(rule.relative_path)
    return message.sender_avatar_url


def public_media_payload(db_path: str, room_id: str) -> list[dict]:
    messages = {message.id: message for message in list_messages(db_path, room_id)}
    payload = []
    for media in list_media(db_path, room_id):
        message = messages.get(media.message_id)
        if message is None:
            continue
        payload.append(
            {
                **_media_dict(media),
                "message": {
                    "id": message.id,
                    "source_key": message.source_key,
                    "timestamp": message.sent_at,
                    "sort_time": message.sort_time,
                    "sender": {
                        "id": message.sender_id,
                        "name": message.sender_name,
                        "avatar_url": _sender_avatar_url(db_path, message),
                    },
                },
            }
        )
    return payload


def public_media_page_payload(
    db_path: str, room_id: str, *, start_date: str | None = None, end_date: str | None = None,
    order: str = "desc", page: int = 1, page_size: int = 100,
) -> dict:
    result = query_media_page(
        db_path, room_id, start_date=start_date, end_date=end_date, order=order, page=page, page_size=page_size,
    )
    rules = _page_rules(db_path, (item.message for item in result.items))
    return {
        "items": [
            {
                **_media_dict(item.media),
                "message": {
                    "id": item.message.id,
                    "source_key": item.message.source_key,
                    "timestamp": item.message.sent_at,
                    "sort_time": item.message.sort_time,
                    "sender": {
                        "id": item.message.sender_id,
                        "name": item.message.sender_name,
                        "avatar_url": _sender_avatar_url(db_path, item.message, rules),
                    },
                },
            }
            for item in result.items
        ],
        "total": result.total,
        "page": result.page,
        "page_size": result.page_size,
        "has_more": result.has_more,
    }


def _media_dict(media) -> dict:
    return {
        "id": media.id,
        "kind": media.kind,
        "url": media.url,
        "extension": media.mime_or_extension,
        "width": media.width,
        "height": media.height,
        "duration": media.duration,
    }


def _live_payload(raw_content_json: str, fallback_title: str) -> dict:
    try:
        content = json.loads(raw_content_json)
    except json.JSONDecodeError:
        content = {}
    live_info = content.get("livePushInfo", {}) if isinstance(content, dict) else {}
    cover_url = _safe_url(live_info.get("liveCover"))
    result = {"title": str(live_info.get("liveTitle") or fallback_title)}
    if cover_url:
        result["cover_url"] = cover_url
    return result


def _safe_url(value) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    return value if parsed.scheme.lower() in {"http", "https"} and parsed.netloc else None


def avatar_payload(db_path: str, message_id: int):
    url = get_message_avatar(db_path, message_id)
    host = (urlparse(url).hostname or "") if url else ""
    if not (host == "msg48.org" or host.endswith(".48.cn") or host.endswith(".yunxinsvr.com")):
        return None
    return _fetch_avatar(url)


def media_download_response(db_path: str, media_id: int) -> StreamingResponse | None:
    item = get_media_message_item(db_path, media_id)
    if item is None or item.media.kind != "video" or not _safe_download_url(item.media.url):
        return None
    request = Request(item.media.url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        remote = urlopen(request, timeout=20)
    except OSError:
        return None
    timestamp = item.message.sent_at.replace(" ", "_").replace(":", "-")
    filename = f"pocket-message_{timestamp}_{media_id}.mp4"
    return StreamingResponse(
        _stream_remote_media(remote),
        media_type="video/mp4",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _safe_download_url(value: str) -> bool:
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host.endswith(".48.cn") or host.endswith(".yunxinsvr.com") or host == "nim-nosdn.netease.im"
    )


def _stream_remote_media(remote):
    try:
        while chunk := remote.read(64 * 1024):
            yield chunk
    finally:
        remote.close()


def _fetch_avatar(url: str) -> tuple[bytes, str]:
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=10) as response:
        return response.read(), response.headers.get_content_type() or "image/jpeg"
