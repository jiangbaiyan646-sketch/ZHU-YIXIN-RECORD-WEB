from app.chronicle_db import (
    add_album_images,
    create_album,
    create_event,
    delete_album_image,
    get_album,
    list_public_albums,
    list_public_events,
)
from app.chronicle_models import ChronicleAlbum, ChronicleEvent, ChronicleImage
from app.db import init_db


def database_path(tmp_path):
    path = tmp_path / "chronicle.db"
    init_db(str(path))
    return str(path)


def test_events_and_albums_sort_newest_first_without_merging_same_month(tmp_path):
    db_path = database_path(tmp_path)
    create_event(db_path, ChronicleEvent(None, "2024-06-01", "较早", ""))
    create_event(db_path, ChronicleEvent(None, "2026-08-16", "较新", ""))
    snh = create_album(db_path, ChronicleAlbum(None, "SNH 拍摄", "2026-10", None))
    gnz = create_album(db_path, ChronicleAlbum(None, "GNZ 拍摄", "2026-10", None))
    add_album_images(db_path, snh, [ChronicleImage(None, snh, "snh/a.jpg", "image/jpeg", 0)])
    add_album_images(db_path, gnz, [ChronicleImage(None, gnz, "gnz/a.jpg", "image/jpeg", 0)])

    assert [event.title for event in list_public_events(db_path)] == ["较早", "较新"]
    assert [album.title for album in list_public_albums(db_path)] == ["GNZ 拍摄", "SNH 拍摄"]


def test_deleting_current_cover_uses_first_remaining_image(tmp_path):
    db_path = database_path(tmp_path)
    album_id = create_album(db_path, ChronicleAlbum(None, "活动", "2026-10", None))
    ids = add_album_images(db_path, album_id, [
        ChronicleImage(None, album_id, "a.jpg", "image/jpeg", 0),
        ChronicleImage(None, album_id, "b.jpg", "image/jpeg", 1),
    ])

    assert get_album(db_path, album_id).cover_image_id == ids[0]
    assert delete_album_image(db_path, ids[0]) == "a.jpg"
    assert get_album(db_path, album_id).cover_image_id == ids[1]
