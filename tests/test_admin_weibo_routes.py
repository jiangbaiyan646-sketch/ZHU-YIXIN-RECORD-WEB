import sqlite3

from app import routes_admin_weibo
from app.weibo_db import create_weibo_account
from app.weibo_models import WeiboAccount


def login(client):
    response = client.post("/admin/login", data={"username": "admin", "password": "secret"})
    assert response.status_code == 303


def test_admin_can_create_a_post_but_visitors_cannot(client):
    create_weibo_account(client.db_path, WeiboAccount("large", "GNZ48-朱怡欣-", "", None, None, None))

    denied = client.post("/admin/weibo/posts", data={"account_slug": "large", "posted_at": "2026-10-16", "text_content": "测试微博"})
    login(client)
    created = client.post("/admin/weibo/posts", data={"account_slug": "large", "posted_at": "2026-10-16", "text_content": "测试微博"})

    assert denied.status_code == 401
    assert created.status_code == 201
    assert created.json()["text_content"] == "测试微博"
    assert created.json()["posted_at"] == "2026-10-16T00:00:00"


def test_admin_post_uploads_media(client, tmp_path, monkeypatch):
    create_weibo_account(client.db_path, WeiboAccount("large", "GNZ48-朱怡欣-", "", None, None, None))
    monkeypatch.setenv("WEIBO_MEDIA_ROOT", str(tmp_path / "media"))
    login(client)

    response = client.post(
        "/admin/weibo/posts",
        data={"account_slug": "large", "posted_at": "2026-10-16T12:00", "text_content": "有媒体的微博"},
        files=[("media", ("photo.jpg", b"image", "image/jpeg")), ("media", ("clip.mp4", b"video", "video/mp4"))],
    )

    assert response.status_code == 201
    assert [item["kind"] for item in response.json()["media"]] == ["image", "video"]
    assert len(list((tmp_path / "media").rglob("*.*"))) == 2


def test_admin_can_update_account_profile_and_delete_post(client):
    create_weibo_account(client.db_path, WeiboAccount("large", "旧名称", "", None, None, None))
    login(client)
    profile = client.put("/admin/weibo/accounts/large", data={"display_name": "GNZ48-朱怡欣-", "bio": "账号简介", "profile_url": "https://weibo.com/example"})
    post = client.post("/admin/weibo/posts", data={"account_slug": "large", "posted_at": "2026-10-16T12:00", "text_content": "待删除微博"})
    deleted = client.delete(f"/admin/weibo/posts/{post.json()['id']}")

    assert profile.status_code == 200
    assert profile.json()["display_name"] == "GNZ48-朱怡欣-"
    assert deleted.status_code == 200
    assert client.get("/api/weibo/large/posts").json()["items"] == []


def test_admin_can_upload_avatar_and_cover(client, tmp_path, monkeypatch):
    create_weibo_account(client.db_path, WeiboAccount("large", "大号", "", None, None, None))
    monkeypatch.setenv("WEIBO_MEDIA_ROOT", str(tmp_path / "media"))
    login(client)
    response = client.post("/admin/weibo/accounts/large/profile-media", files={"avatar": ("avatar.jpg", b"avatar", "image/jpeg"), "cover": ("cover.png", b"cover", "image/png")})

    assert response.status_code == 200
    assert response.json()["avatar_path"].startswith("large/profile/")
    assert response.json()["cover_path"].startswith("large/profile/")


def test_admin_can_create_a_new_weibo_account_and_see_it_in_management_page(client):
    login(client)
    created = client.post("/admin/weibo/accounts", data={"slug": "new-account", "display_name": "新微博号", "bio": "新账号简介", "profile_url": "https://weibo.com/new"})
    page = client.get("/admin/weibo")

    assert created.status_code == 201
    assert created.json()["slug"] == "new-account"
    assert "新微博号" in page.text


def test_admin_page_includes_media_staging_and_drag_drop_controls(client):
    login(client)
    page = client.get("/admin/weibo")

    assert 'id="weibo-media-dropzone"' in page.text
    assert 'id="weibo-media-preview"' in page.text
    assert 'data-sortable-media="staged"' in page.text
    assert 'data-existing-media-editor' in page.text
    assert "拖动文件到这里" in page.text


def test_admin_can_find_edit_and_remove_existing_weibo(client):
    create_weibo_account(client.db_path, WeiboAccount("large", "大号", "", None, None, None))
    login(client)
    created = client.post("/admin/weibo/posts", data={"account_slug": "large", "posted_at": "2026-10-16", "text_content": "原来的文案"})
    post_id = created.json()["id"]

    found = client.get("/admin/weibo/posts", params={"account_slug": "large", "q": "原来"})
    updated = client.put(f"/admin/weibo/posts/{post_id}", data={"posted_at": "2026-10-15", "text_content": "修改后的文案"})
    removed = client.delete(f"/admin/weibo/posts/{post_id}")

    assert found.status_code == 200
    assert found.json()["items"][0]["id"] == post_id
    assert updated.status_code == 200
    assert updated.json()["text_content"] == "修改后的文案"
    assert removed.status_code == 200


def test_admin_can_append_and_reorder_media_for_existing_weibo(client, tmp_path, monkeypatch):
    create_weibo_account(client.db_path, WeiboAccount("large", "大号", "", None, None, None))
    monkeypatch.setenv("WEIBO_MEDIA_ROOT", str(tmp_path / "media"))
    login(client)
    created = client.post(
        "/admin/weibo/posts",
        data={"account_slug": "large", "posted_at": "2026-10-16", "text_content": "有媒体"},
        files=[("media", ("first.jpg", b"first", "image/jpeg")), ("media", ("second.jpg", b"second", "image/jpeg"))],
    )
    post_id = created.json()["id"]

    appended = client.post(
        f"/admin/weibo/posts/{post_id}/media",
        files={"media": ("third.jpg", b"third", "image/jpeg")},
    )
    media_ids = [item["id"] for item in appended.json()["media"]]
    reordered = client.put(f"/admin/weibo/posts/{post_id}/media-order", json={"media_ids": list(reversed(media_ids))})
    listed = client.get("/admin/weibo/posts", params={"account_slug": "large"})

    assert appended.status_code == 201
    assert appended.json()["media"][-1]["sort_order"] == 2
    assert reordered.status_code == 200
    assert [item["id"] for item in listed.json()["items"][0]["media"]] == list(reversed(media_ids))


def test_admin_rejects_reordering_media_from_another_weibo(client, tmp_path, monkeypatch):
    create_weibo_account(client.db_path, WeiboAccount("large", "大号", "", None, None, None))
    monkeypatch.setenv("WEIBO_MEDIA_ROOT", str(tmp_path / "media"))
    login(client)
    first = client.post("/admin/weibo/posts", data={"account_slug": "large", "posted_at": "2026-10-16"}, files={"media": ("first.jpg", b"first", "image/jpeg")})
    second = client.post("/admin/weibo/posts", data={"account_slug": "large", "posted_at": "2026-10-15"}, files={"media": ("second.jpg", b"second", "image/jpeg")})

    response = client.put(
        f"/admin/weibo/posts/{first.json()['id']}/media-order",
        json={"media_ids": [second.json()["media"][0]["id"]]},
    )

    assert response.status_code == 422


def test_failed_existing_post_media_append_does_not_leave_file(client, tmp_path, monkeypatch):
    create_weibo_account(client.db_path, WeiboAccount("large", "大号", "", None, None, None))
    monkeypatch.setenv("WEIBO_MEDIA_ROOT", str(tmp_path / "media"))
    login(client)
    post = client.post("/admin/weibo/posts", data={"account_slug": "large", "posted_at": "2026-10-16"})

    def database_write_fails(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(routes_admin_weibo, "append_weibo_media", database_write_fails)
    client._transport.raise_server_exceptions = False
    response = client.post(f"/admin/weibo/posts/{post.json()['id']}/media", files={"media": ("photo.jpg", b"photo", "image/jpeg")})

    assert response.status_code == 500
    assert not [path for path in (tmp_path / "media").rglob("*") if path.is_file()]
