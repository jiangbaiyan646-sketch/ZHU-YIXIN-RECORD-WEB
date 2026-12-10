def test_chronicle_public_pages_and_history_link(client):
    page = client.get("/chronicle")
    assert page.status_code == 200
    assert "查看历年公式照" in page.text
    assert 'href="/chronicle/photos"' in page.text
    assert client.get("/chronicle/photos").status_code == 200


def test_chronicle_page_has_top_history_link_and_album_preview(client):
    page = client.get("/chronicle")
    assert 'id="chronicle-albums-preview"' in page.text
    assert page.text.index("查看历年公式照") < page.text.index("chronicle-albums-preview")
    assert "/static/chronicle.js?v=" in page.text
    assert "/static/style.css?v=" in page.text
    assert 'id="chronicle-preview-viewer"' in page.text


def test_chronicle_admin_page_requires_login(client):
    assert client.get("/admin/chronicle").status_code == 401


def test_public_event_api_starts_empty(client):
    response = client.get("/api/chronicle/events")
    assert response.status_code == 200
    assert response.json() == []


def test_admin_can_delete_an_entire_album_and_its_images(client, tmp_path, monkeypatch):
    from app.chronicle_db import add_album_images, create_album
    from app.chronicle_models import ChronicleAlbum, ChronicleImage

    media_root = tmp_path / "chronicle-media"
    monkeypatch.setenv("CHRONICLE_MEDIA_ROOT", str(media_root))
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    album_id = create_album(client.db_path, ChronicleAlbum(None, "重复图集", "2026-10", None))
    image_path = media_root / str(album_id) / "duplicate.jpg"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"image")
    add_album_images(client.db_path, album_id, [
        ChronicleImage(None, album_id, f"{album_id}/duplicate.jpg", "image/jpeg", 0),
    ])

    deleted = client.delete(f"/admin/chronicle/albums/{album_id}")

    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}
    assert client.get("/admin/chronicle/data").json()["albums"] == []
    assert not image_path.exists()
