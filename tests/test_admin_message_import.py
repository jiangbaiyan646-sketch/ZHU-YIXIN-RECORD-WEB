import json

from app.message_db import list_messages


def _line(key="one", text="消息"):
    return json.dumps(
        {
            "key": key,
            "sortTime": 1790000000000,
            "timeStr": "2026-10-13 15:00:00",
            "messageType": "TEXT",
            "sender": {"userId": "530452", "name": "GNZ48-朱怡欣"},
            "content": {"text": text},
        },
        ensure_ascii=False,
    )


def _login(client):
    response = client.post("/admin/login", data={"username": "admin", "password": "secret"})
    assert response.status_code == 303


def test_message_import_requires_admin(client, tmp_path):
    source = tmp_path / "messages.jsonl"
    source.write_text(_line() + "\n", encoding="utf-8")

    response = client.post("/admin/message-import", files={"file": ("messages.jsonl", source.read_bytes(), "application/jsonl")})

    assert response.status_code == 401


def test_authenticated_message_import_returns_counts(client, tmp_path):
    _login(client)
    source = tmp_path / "messages.jsonl"
    source.write_text(_line() + "\n\n" + _line("two", "第二条") + "\n", encoding="utf-8")

    response = client.post("/admin/message-import", files={"file": ("messages.jsonl", source.read_bytes(), "application/jsonl")})

    assert response.status_code == 200
    assert response.json() == {
        "imported_count": 2,
        "added_count": 2,
        "updated_count": 0,
        "skipped_existing_count": 0,
        "skipped_non_member_count": 0,
        "media_count": 0,
        "skipped_blank_lines": 1,
        "errors": [],
    }
    assert len(list_messages(client.db_path, "1279521")) == 2


def test_malformed_message_import_preserves_prior_archive(client, tmp_path):
    _login(client)
    good = tmp_path / "good.jsonl"
    good.write_text(_line() + "\n", encoding="utf-8")
    client.post("/admin/message-import", files={"file": ("good.jsonl", good.read_bytes(), "application/jsonl")})
    broken = tmp_path / "broken.jsonl"
    broken.write_text(_line("new") + "\nnot json\n", encoding="utf-8")

    response = client.post("/admin/message-import", files={"file": ("broken.jsonl", broken.read_bytes(), "application/jsonl")})

    assert response.status_code == 422
    assert response.json()["errors"][0]["line"] == 2
    assert [message.source_key for message in list_messages(client.db_path, "1279521")] == ["one"]


def test_message_import_rejects_non_jsonl_extension(client, tmp_path):
    _login(client)

    response = client.post("/admin/message-import", files={"file": ("messages.txt", _line().encode(), "text/plain")})

    assert response.status_code == 422
    assert "jsonl" in response.json()["detail"]
