from app.weibo_db import create_weibo_account
from app.weibo_models import WeiboAccount
import pytest


@pytest.fixture
def account(client, tmp_path, monkeypatch):
    monkeypatch.setenv("WEIBO_MEDIA_ROOT", str(tmp_path / "media"))
    create_weibo_account(client.db_path, WeiboAccount("live", "LIVE", "", None, None, None))
    assert client.post("/admin/login", data={"username": "admin", "password": "secret"}).status_code == 303
    return client


def files():
    return [
        ("media", ("ordinary.gif", b"GIF89a", "image/gif")),
        ("media", ("cover.jpg", b"cover", "image/jpeg")),
        ("live_video", ("live.mp4", b"video", "video/mp4")),
        ("live_thumb", ("preview.jpg", b"\xff\xd8\xffjpeg", "image/jpeg")),
    ]


def test_live_mixed_add_order_delete(account, tmp_path):
    url = "/admin/weibo/posts"
    data = {"account_slug":"live","posted_at":"2026-12-17","live_index":"1"}
    post = account.post(url,data=data,files=files()).json()
    endpoint = url + "/" + str(post["id"])
    public = "/api/weibo/live/posts/" + str(post["id"])
    ordinary, live = account.get(public).json()["media"]
    assert "live_url" not in ordinary and live["live_url"].endswith(".mp4")
    assert live["thumbnail"].endswith(".thumb.jpg")
    assert account.put(endpoint+"/media-order",json={"media_ids":[live["id"],ordinary["id"]]}).is_success
    assert account.get(public).json()["media"][0] == live
    assert account.delete("/admin/weibo/media/"+str(live["id"])).is_success
    assert [p.suffix for p in (tmp_path/"media").rglob("*") if p.is_file()] == [".gif"]
    response = account.post(endpoint+"/media",data={"live_index":"1"},files=files())
    assert response.status_code == 201 and response.json()["media"][-1]["live_url"]
    assert account.delete(endpoint).is_success
    assert not any(p.is_file() for p in (tmp_path/"media").rglob("*"))


def test_live_reject_missing_or_empty(account, tmp_path):
    data = {"account_slug":"live","posted_at":"2026-12-17","live_index":"1"}
    parts = files()
    parts[2] = ("live_video", ("empty.mp4", b"", "video/mp4"))
    for invalid in [parts[:-1], parts]:
        assert account.post("/admin/weibo/posts",data=data,files=invalid).status_code == 422
        assert account.get("/api/weibo/live/posts").json()["items"] == []
        assert not any(p.is_file() for p in (tmp_path/"media").rglob("*"))
