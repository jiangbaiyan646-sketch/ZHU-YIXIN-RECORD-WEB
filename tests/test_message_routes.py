import json

from app.db import init_db
from app.main import app
from app.message_db import replace_message_archive
from app.message_avatar_db import create_message_avatar_rule
from app.message_avatar_models import MessageAvatarRule
from app.message_models import MediaRecord, MessageArchive, MessageRecord
from app.routes_messages import public_media_payload, public_message_page_payload, public_message_payload
from fastapi.testclient import TestClient


def seed_messages(db_path):
    init_db(str(db_path))
    messages = [
        MessageRecord(
            None,
            "text",
            200,
            "2026-10-13 15:00:00",
            "TEXT",
            "other",
            "其他成员",
            None,
            "大家好",
            None,
            '{"text":"大家好"}',
        ),
        MessageRecord(
            None,
            "image",
            100,
            "2026-10-13 14:00:00",
            "IMAGE",
            "530452",
            "GNZ48-朱怡欣",
            "https://example.com/avatar.gif",
            "",
            None,
            '{"url":"https://example.com/image.jpg"}',
        ),
        MessageRecord(
            None,
            "live",
            50,
            "2026-10-12 20:00:00",
            "LIVEPUSH",
            "530452",
            "GNZ48-朱怡欣",
            None,
            "直播标题",
            None,
            '{"livePushInfo":{"liveTitle":"直播标题","liveCover":"https://example.com/live.jpg"}}',
        ),
        MessageRecord(
            None,
            "audio",
            150,
            "2026-10-13 14:30:00",
            "AUDIO",
            "530452",
            "GNZ48-朱怡欣",
            None,
            "AUDIO",
            None,
            '{"url":"https://example.com/audio.aac","ext":"aac","dur":7}',
        ),
        MessageRecord(
            None,
            "member-reply",
            125,
            "2026-10-13 14:15:00",
            "REPLY",
            "530452",
            "GNZ48-朱怡欣",
            None,
            "收到啦",
            "成员原消息",
            '{"replyInfo":{"text":"收到啦","replyText":"成员原消息","replyName":"GNZ48-杨媛媛"}}',
        ),
    ]
    media = [
        MediaRecord(None, "image", "https://example.com/image.jpg", "jpg", 100, 80, None, "image"),
        MediaRecord(None, "video", "https://example.com/video.mp4", "mp4", 640, 360, 12, "live"),
    ]
    replace_message_archive(
        str(db_path),
        MessageArchive("1279521", "大房间", "messages.jsonl", "2026-10-13T16:00:00+08:00", 5),
        messages,
        media,
    )


def test_public_payload_keeps_all_senders_and_gallery_keeps_all_media(tmp_path):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)

    messages = public_message_payload(str(db_path), "1279521")
    media = public_media_payload(str(db_path), "1279521")

    assert {message["sender"]["id"] for message in messages} == {"other", "530452"}
    assert {item["kind"] for item in media} == {"image", "video"}
    assert all("raw_content_json" not in message for message in messages)


def test_live_push_is_a_non_clickable_placeholder(tmp_path):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)

    live = next(item for item in public_message_payload(str(db_path), "1279521") if item["type"] == "LIVEPUSH")

    assert live["live"]["title"] == "直播标题"
    assert live["live"]["cover_url"] == "https://example.com/live.jpg"
    assert "href" not in live["live"]


def test_public_routes_expose_hub_stage_page_and_message_page(tmp_path, monkeypatch):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    monkeypatch.setattr("app.main.DB_PATH", str(db_path))

    with TestClient(app) as client:
        home = client.get("/")
        stages = client.get("/stages")
        messages = client.get("/messages")

    assert home.status_code == 200
    assert 'href="/stages"' in home.text
    assert 'href="/messages"' in home.text
    assert stages.status_code == 200
    assert "朱怡欣舞台合集" in stages.text
    assert messages.status_code == 200
    assert "图片/视频" in messages.text


def test_message_api_returns_all_messages_and_media_context(tmp_path, monkeypatch):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    monkeypatch.setattr("app.main.DB_PATH", str(db_path))

    with TestClient(app) as client:
        response = client.get("/api/messages", params={"room_id": "1279521"})
        media_response = client.get("/api/messages/media", params={"room_id": "1279521"})

    assert response.status_code == 200
    assert response.json()["total"] == 5
    assert response.json()["items"][0]["sender"]["name"] == "其他成员"
    assert media_response.status_code == 200
    assert media_response.json()[0]["message"]["source_key"] == "image"


def test_media_api_can_return_a_bounded_page_without_changing_legacy_list_response(tmp_path, monkeypatch):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    monkeypatch.setattr("app.main.DB_PATH", str(db_path))

    with TestClient(app) as client:
        paged = client.get("/api/messages/media", params={"room_id": "1279521", "page": 1, "page_size": 1})
        legacy = client.get("/api/messages/media", params={"room_id": "1279521"})

    assert paged.status_code == 200
    assert paged.json()["total"] == 2
    assert len(paged.json()["items"]) == 1
    assert paged.json()["has_more"] is True
    assert isinstance(legacy.json(), list)


def test_paginated_media_api_respects_the_selected_chronological_order(tmp_path, monkeypatch):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    monkeypatch.setattr("app.main.DB_PATH", str(db_path))

    with TestClient(app) as client:
        oldest_first = client.get("/api/messages/media", params={"room_id": "1279521", "page": 1, "page_size": 1, "order": "asc"})

    assert oldest_first.status_code == 200
    assert oldest_first.json()["items"][0]["message"]["source_key"] == "live"


def test_paginated_payload_keeps_media_audio_live_and_member_reply_details(tmp_path):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)

    payload = public_message_page_payload(str(db_path), "1279521", order="asc", page_size=100)
    items = {item["source_key"]: item for item in payload["items"]}

    image_media = items["image"]["media"]
    assert len(image_media) == 1
    assert image_media[0]["kind"] == "image"
    assert image_media[0]["url"] == "https://example.com/image.jpg"
    assert image_media[0]["extension"] == "jpg"
    assert image_media[0]["width"] == 100
    assert image_media[0]["height"] == 80
    assert image_media[0]["duration"] is None
    assert isinstance(image_media[0]["id"], int)
    assert items["audio"]["text"] == ""
    assert items["audio"]["media"] == [{
        "kind": "audio",
        "url": "https://example.com/audio.aac",
        "extension": "aac",
        "duration": 7,
    }]
    assert items["member-reply"]["reply_member_name"] == "GNZ48-杨媛媛"
    assert items["live"]["live"]["title"] == "直播标题"


def test_message_payload_prefers_manual_avatar_by_sender_and_exact_time_boundary(tmp_path):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    create_message_avatar_rule(
        str(db_path),
        MessageAvatarRule(None, "530452", "2026-10-13T14:00:00", "2026-10-13T14:30:00", "first.jpg", "first.jpg", None, None),
    )
    create_message_avatar_rule(
        str(db_path),
        MessageAvatarRule(None, "530452", "2026-10-13T14:30:00", None, "second.jpg", "second.jpg", None, None),
    )

    payload = public_message_page_payload(str(db_path), "1279521", order="asc", page_size=100)
    items = {item["source_key"]: item for item in payload["items"]}

    assert items["image"]["sender"]["avatar_url"] == "/admin/message-avatar-media/first.jpg"
    assert items["audio"]["sender"]["avatar_url"] == "/admin/message-avatar-media/second.jpg"
    assert items["text"]["sender"]["avatar_url"] is None


def test_yaya_avatar_overrides_manual_timeline_but_legacy_message_keeps_timeline(tmp_path):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    create_message_avatar_rule(
        str(db_path),
        MessageAvatarRule(None, "530452", "2026-10-13T14:00:00", None, "manual.jpg", "manual.jpg", None, None),
    )
    import sqlite3
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE messages SET origin=?, sender_avatar_url=? WHERE source_key='image'",
            ("yaya_msg", "https://source3.48.cn/avatar/yaya.gif"),
        )

    messages = public_message_page_payload(str(db_path), "1279521", order="asc", page_size=100)["items"]
    media = public_media_payload(str(db_path), "1279521")
    by_key = {item["source_key"]: item for item in messages}
    image_media = next(item for item in media if item["message"]["source_key"] == "image")

    assert by_key["image"]["sender"]["avatar_url"] == "https://source3.48.cn/avatar/yaya.gif"
    assert image_media["message"]["sender"]["avatar_url"] == "https://source3.48.cn/avatar/yaya.gif"
    assert by_key["audio"]["sender"]["avatar_url"] == "/admin/message-avatar-media/manual.jpg"


def test_message_api_filters_sorts_and_returns_context(tmp_path, monkeypatch):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    monkeypatch.setattr("app.main.DB_PATH", str(db_path))
    with TestClient(app) as client:
        filtered = client.get("/api/messages", params={"room_id": "1279521", "q": "大家", "order": "asc"})
        context = client.get("/api/messages", params={"room_id": "1279521", "around": "image"})

    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["source_key"] == "text"
    assert context.json()["context"] is True
    assert [item["source_key"] for item in context.json()["items"]] == ["live", "image", "member-reply", "audio", "text"]


def test_video_download_streams_the_stored_video_with_an_mp4_filename(tmp_path, monkeypatch):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    import sqlite3
    with sqlite3.connect(db_path) as connection:
        connection.execute("UPDATE media_items SET url=? WHERE kind='video'", ("https://mp4-new1.48.cn/archive/video",))
        media_id = connection.execute("SELECT id FROM media_items WHERE kind='video'").fetchone()[0]

    class FakeRemoteVideo:
        def __init__(self):
            self.chunks = [b"video-bytes", b""]

        def read(self, _size):
            return self.chunks.pop(0)

        def close(self):
            pass

    remote = FakeRemoteVideo()
    monkeypatch.setattr("app.main.DB_PATH", str(db_path))
    monkeypatch.setattr("app.routes_messages.urlopen", lambda _request, timeout: remote)

    with TestClient(app) as client:
        response = client.get(f"/api/messages/media/{media_id}/download")

    assert response.status_code == 200
    assert response.content == b"video-bytes"
    assert response.headers["content-type"].startswith("video/mp4")
    assert response.headers["content-disposition"].endswith('.mp4"')


def test_avatar_route_proxies_an_allowlisted_stored_avatar(tmp_path, monkeypatch):
    db_path = tmp_path / "messages.db"
    seed_messages(db_path)
    import sqlite3
    with sqlite3.connect(db_path) as connection:
        connection.execute("UPDATE messages SET sender_avatar_url=? WHERE source_key='image'", ("https://source3.48.cn/avatar/test.jpg",))
        message_id = connection.execute("SELECT id FROM messages WHERE source_key='image'").fetchone()[0]
    monkeypatch.setattr("app.main.DB_PATH", str(db_path))
    monkeypatch.setattr("app.routes_messages._fetch_avatar", lambda _url: (b"image-bytes", "image/jpeg"))
    with TestClient(app) as client:
        response = client.get(f"/api/messages/avatar/{message_id}")
    assert response.status_code == 200
    assert response.content == b"image-bytes"
    assert "max-age" in response.headers["cache-control"]

