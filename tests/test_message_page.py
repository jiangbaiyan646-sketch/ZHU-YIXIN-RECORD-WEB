from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def test_message_page_loads_the_scoped_chat_stylesheet(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.DB_PATH", str(tmp_path / "messages.db"))

    with TestClient(app) as client:
        response = client.get("/messages")

    assert response.status_code == 200
    assert "/static/messages.css" in response.text


def test_message_script_keeps_media_preview_hooks_inside_chat_markup():
    root = Path(__file__).resolve().parents[1]
    script = (root / "app" / "static" / "messages.js").read_text(encoding="utf-8")
    stylesheet = (root / "app" / "static" / "messages.css").read_text(encoding="utf-8")

    assert "chat-message" in script
    assert "chat-bubble" in script
    assert "data-preview-media" in script
    assert ".chat-message" in stylesheet
    assert ".chat-bubble" in stylesheet


def test_message_page_has_confirmed_filter_card_and_defers_media_loading():
    root = Path(__file__).resolve().parents[1]
    page = (root / "app" / "templates" / "messages.html").read_text(encoding="utf-8")
    script = (root / "app" / "static" / "messages.js").read_text(encoding="utf-8")
    stylesheet = (root / "app" / "static" / "messages.css").read_text(encoding="utf-8")

    assert 'id="message-show-all"' in page
    assert 'id="message-apply-filter"' in page
    assert 'id="message-load-status"' in page
    assert "async function loadMessages" in script
    assert "async function loadMediaPage" in script
    assert "Promise.all([fetch(`/api/messages?${params}`), fetch(\"/api/messages/media?room_id=1279521\")])" not in script
    assert ".message-filter-card" in stylesheet
    assert ".message-date-card" in stylesheet


def test_message_page_preview_works_in_message_stream_and_sidebar_can_float():
    root = Path(__file__).resolve().parents[1]
    page = (root / "app" / "templates" / "messages.html").read_text(encoding="utf-8")
    script = (root / "app" / "static" / "messages.js").read_text(encoding="utf-8")
    stylesheet = (root / "app" / "static" / "messages.css").read_text(encoding="utf-8")

    assert 'id="message-today"' not in page
    assert "message-sidebar-placeholder" in page
    assert "function mediaForPreview" in script
    assert 'class="media-modal-download"' in script
    assert ">⬇ 下载 MP4</a>" in script
    assert "is-desktop-floating" in script
    assert ".message-sidebar.is-desktop-floating" in stylesheet
    assert ".media-modal-download { display: inline-flex" in stylesheet
    assert ".media-modal { z-index: 100; }" in stylesheet
    assert 'document.querySelector("#media-modal-body video")?.pause();' in script
    assert 'document.querySelector("#media-modal-body")?.replaceChildren();' in script
