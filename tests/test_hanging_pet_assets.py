from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


CLIENT = TestClient(app)
PET_ASSETS = [
    "idle.png",
    "greeting-01.png",
    "greeting-02.png",
    "greeting-03.png",
    "greeting-04.png",
    "greeting-05.png",
    "dizzy-01.png",
    "dizzy-02.png",
]


def test_home_renders_one_hanging_pet_and_other_pages_render_none():
    home = CLIENT.get("/")
    assert home.status_code == 200
    assert home.text.count('id="hanging-pet"') == 1

    for path in ["/stages", "/messages", "/chronicle", "/chronicle/photos", "/admin/login"]:
        response = CLIENT.get(path)
        assert response.status_code == 200
        assert 'id="hanging-pet"' not in response.text


def test_home_pet_has_music_but_no_device_motion_control():
    home = CLIENT.get("/")

    assert 'id="hanging-pet-music-toggle"' in home.text
    assert 'id="hanging-pet-motion-toggle"' not in home.text

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "hanging_pet.js").read_text(encoding="utf-8")
    assert "DeviceMotionEvent" not in script
    assert "devicemotion" not in script


def test_pet_animation_images_and_playlist_are_served_as_static_assets():
    for filename in PET_ASSETS:
        response = CLIENT.get(f"/static/pet/{filename}")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("image/png")

    playlist = CLIENT.get("/static/pet/music/playlist.js")
    assert playlist.status_code == 200
    assert "HANGING_PET_PLAYLIST" in playlist.text


def test_pet_asset_directory_contains_exactly_the_declared_animation_images():
    static_root = Path(__file__).resolve().parents[1] / "app" / "static" / "pet"
    assert {path.name for path in static_root.glob("*.png")} == set(PET_ASSETS)
