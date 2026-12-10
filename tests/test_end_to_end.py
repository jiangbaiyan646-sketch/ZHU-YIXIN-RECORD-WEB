from pathlib import Path
import json

from openpyxl import Workbook


def _message_line(key, message_type, content, sender_id="530452", sender_name="GNZ48-朱怡欣"):
    return json.dumps({
        "key": key,
        "sortTime": 1790000000000,
        "timeStr": "2026-10-13 15:00:00",
        "messageType": message_type,
        "sender": {"userId": sender_id, "name": sender_name},
        "content": content,
    }, ensure_ascii=False)


def test_imported_records_are_visible_publicly_after_admin_flow(client, tmp_path):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    source = Path(tmp_path) / "stages.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["日期", "队伍", "公演名称", "曲目名称", "备注"])
    sheet.append(["2018-01-01", "Team X", "Show A", "Song 1", ""])
    workbook.save(source)

    imported = client.post("/admin/import", files={"file": ("stages.xlsx", source.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    public = client.get("/api/stages")

    assert imported.status_code == 200
    assert public.status_code == 200
    assert public.json()[0]["year"] == 2018
    assert public.json()[0]["song_name"] == "Song 1"


def test_imported_messages_are_visible_from_hub_and_public_archive(client, tmp_path):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    source = Path(tmp_path) / "messages.jsonl"
    source.write_text(
        "\n".join([
            _message_line("text", "TEXT", {"text": "全房间文字"}, "other", "其他成员"),
            _message_line("image", "IMAGE", {"url": "https://example.com/image.jpg", "w": 120, "h": 80}),
            _message_line("live", "LIVEPUSH", {"livePushInfo": {"liveTitle": "直播标题", "liveCover": "https://example.com/live.jpg"}}),
        ]) + "\n",
        encoding="utf-8",
    )

    imported = client.post("/admin/message-import", files={"file": ("messages.jsonl", source.read_bytes(), "application/jsonl")})
    home = client.get("/")
    page = client.get("/messages")
    messages = client.get("/api/messages", params={"room_id": "1279521"})
    media = client.get("/api/messages/media", params={"room_id": "1279521"})

    assert imported.status_code == 200
    assert 'href="/messages"' in home.text
    assert page.status_code == 200
    assert messages.json()["total"] == 3
    assert {item["sender"]["id"] for item in messages.json()["items"]} == {"other", "530452"}
    assert media.json()[0]["kind"] == "image"
    live = next(item for item in messages.json()["items"] if item["type"] == "LIVEPUSH")
    assert "href" not in live
