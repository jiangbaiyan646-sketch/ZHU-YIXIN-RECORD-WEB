from io import BytesIO


def image_file(name="avatar.jpg", content=b"avatar"):
    return {"image": (name, BytesIO(content), "image/jpeg")}


def test_avatar_management_page_and_rule_api_require_login(client):
    assert client.get("/admin/message-avatars").status_code == 401
    assert client.get("/admin/message-avatars/rules").status_code == 401


def test_admin_can_create_adjacent_avatar_rules_and_reject_overlaps(client, tmp_path, monkeypatch):
    monkeypatch.setenv("MESSAGE_AVATAR_MEDIA_ROOT", str(tmp_path / "avatar-media"))
    client.post("/admin/login", data={"username": "admin", "password": "secret"})

    first = client.post(
        "/admin/message-avatars/rules",
        data={"start_at": "2022-07-18T19:31:52", "end_at": "2022-07-19T00:00:00"},
        files=image_file("first.jpg"),
    )
    second = client.post(
        "/admin/message-avatars/rules",
        data={"start_at": "2022-07-19T00:00:00", "end_at": ""},
        files=image_file("second.jpg"),
    )
    overlap = client.post(
        "/admin/message-avatars/rules",
        data={"start_at": "2022-07-18T20:00:00", "end_at": "2022-07-18T21:00:00"},
        files=image_file("overlap.jpg"),
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert [rule["start_at"] for rule in client.get("/admin/message-avatars/rules").json()["items"]] == [
        "2022-07-18T19:31:52", "2022-07-19T00:00:00"
    ]
    assert overlap.status_code == 422
    assert "冲突" in overlap.json()["detail"]


def test_admin_can_edit_rules_and_publicly_serve_the_uploaded_avatar(client, tmp_path, monkeypatch):
    monkeypatch.setenv("MESSAGE_AVATAR_MEDIA_ROOT", str(tmp_path / "avatar-media"))
    client.post("/admin/login", data={"username": "admin", "password": "secret"})

    created = client.post(
        "/admin/message-avatars/rules",
        data={"start_at": "2022-07-18T19:31:52", "end_at": ""},
        files=image_file("first.jpg", b"first-avatar"),
    )
    rule = created.json()
    changed = client.put(
        f"/admin/message-avatars/rules/{rule['id']}",
        data={"start_at": "2022-07-18T19:31:52", "end_at": "2022-07-19T00:00:00"},
    )
    public_image = client.get(rule["image_url"])

    assert changed.status_code == 200
    assert changed.json()["end_at"] == "2022-07-19T00:00:00"
    assert public_image.status_code == 200
    assert public_image.content == b"first-avatar"
