import sqlite3

from .chronicle_models import ChronicleAlbum, ChronicleEvent, ChronicleImage
from .db import get_connection


def init_chronicle_db(db_path: str) -> None:
    with get_connection(db_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS chronicle_events (id INTEGER PRIMARY KEY AUTOINCREMENT, event_date TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS chronicle_albums (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, archive_month TEXT NOT NULL, cover_image_id INTEGER);
            CREATE TABLE IF NOT EXISTS chronicle_images (id INTEGER PRIMARY KEY AUTOINCREMENT, album_id INTEGER NOT NULL REFERENCES chronicle_albums(id) ON DELETE CASCADE, relative_path TEXT NOT NULL UNIQUE, mime_type TEXT NOT NULL, sort_order INTEGER NOT NULL);
        """)


def create_event(db_path: str, event: ChronicleEvent) -> int:
    with get_connection(db_path) as connection:
        return int(connection.execute("INSERT INTO chronicle_events (event_date,title,description) VALUES (?,?,?)", (event.event_date, event.title, event.description)).lastrowid)


def list_public_events(db_path: str) -> list[ChronicleEvent]:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT id,event_date,title,description FROM chronicle_events ORDER BY event_date ASC,id ASC").fetchall()
    return [ChronicleEvent(**dict(row)) for row in rows]


def create_album(db_path: str, album: ChronicleAlbum) -> int:
    with get_connection(db_path) as connection:
        return int(connection.execute("INSERT INTO chronicle_albums (title,archive_month,cover_image_id) VALUES (?,?,?)", (album.title, album.archive_month, album.cover_image_id)).lastrowid)


def get_album(db_path: str, album_id: int) -> ChronicleAlbum | None:
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT id,title,archive_month,cover_image_id FROM chronicle_albums WHERE id=?", (album_id,)).fetchone()
    return ChronicleAlbum(**dict(row)) if row else None


def add_album_images(db_path: str, album_id: int, images: list[ChronicleImage]) -> list[int]:
    with get_connection(db_path) as connection:
        ids = [int(connection.execute("INSERT INTO chronicle_images (album_id,relative_path,mime_type,sort_order) VALUES (?,?,?,?)", (album_id, image.relative_path, image.mime_type, image.sort_order)).lastrowid) for image in images]
        album = connection.execute("SELECT cover_image_id FROM chronicle_albums WHERE id=?", (album_id,)).fetchone()
        if album and album["cover_image_id"] is None and ids:
            connection.execute("UPDATE chronicle_albums SET cover_image_id=? WHERE id=?", (ids[0], album_id))
    return ids


def delete_album_image(db_path: str, image_id: int) -> str | None:
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT album_id,relative_path FROM chronicle_images WHERE id=?", (image_id,)).fetchone()
        if not row:
            return None
        connection.execute("DELETE FROM chronicle_images WHERE id=?", (image_id,))
        cover = connection.execute("SELECT cover_image_id FROM chronicle_albums WHERE id=?", (row["album_id"],)).fetchone()
        if cover and cover["cover_image_id"] == image_id:
            next_image = connection.execute("SELECT id FROM chronicle_images WHERE album_id=? ORDER BY sort_order,id LIMIT 1", (row["album_id"],)).fetchone()
            connection.execute("UPDATE chronicle_albums SET cover_image_id=? WHERE id=?", (next_image["id"] if next_image else None, row["album_id"]))
    return str(row["relative_path"])


def list_public_albums(db_path: str) -> list[ChronicleAlbum]:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT a.id,a.title,a.archive_month,a.cover_image_id FROM chronicle_albums a JOIN chronicle_images i ON i.id=a.cover_image_id ORDER BY a.archive_month DESC,a.id DESC").fetchall()
    return [ChronicleAlbum(**dict(row)) for row in rows]


def public_album_images(db_path: str):
    with get_connection(db_path) as connection:
        rows = connection.execute("""
            SELECT i.id,i.album_id,i.relative_path,i.mime_type,i.sort_order
            FROM chronicle_images i JOIN chronicle_albums a ON a.id=i.album_id
            JOIN chronicle_images cover ON cover.id=a.cover_image_id
            ORDER BY i.album_id,i.sort_order,i.id
        """).fetchall()
    grouped = {}
    for row in rows:
        grouped.setdefault(row["album_id"], []).append(ChronicleImage(**dict(row)))
    return grouped


def list_album_images(db_path: str, album_id: int) -> list[ChronicleImage]:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT id,album_id,relative_path,mime_type,sort_order FROM chronicle_images WHERE album_id=? ORDER BY sort_order,id", (album_id,)).fetchall()
    return [ChronicleImage(**dict(row)) for row in rows]


def list_albums(db_path: str) -> list[ChronicleAlbum]:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT id,title,archive_month,cover_image_id FROM chronicle_albums ORDER BY archive_month DESC,id DESC").fetchall()
    return [ChronicleAlbum(**dict(row)) for row in rows]


def update_event(db_path: str, event_id: int, event: ChronicleEvent) -> bool:
    with get_connection(db_path) as connection:
        return connection.execute("UPDATE chronicle_events SET event_date=?,title=?,description=? WHERE id=?", (event.event_date,event.title,event.description,event_id)).rowcount == 1


def delete_event(db_path: str, event_id: int) -> bool:
    with get_connection(db_path) as connection:
        return connection.execute("DELETE FROM chronicle_events WHERE id=?", (event_id,)).rowcount == 1


def delete_album(db_path: str, album_id: int) -> list[str] | None:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT relative_path FROM chronicle_images WHERE album_id=?", (album_id,)).fetchall()
        result = connection.execute("DELETE FROM chronicle_albums WHERE id=?", (album_id,))
    return [str(row["relative_path"]) for row in rows] if result.rowcount else None


def set_album_cover(db_path: str, album_id: int, image_id: int) -> bool:
    with get_connection(db_path) as connection:
        exists = connection.execute("SELECT 1 FROM chronicle_images WHERE id=? AND album_id=?", (image_id, album_id)).fetchone()
        if not exists:
            return False
        connection.execute("UPDATE chronicle_albums SET cover_image_id=? WHERE id=?", (image_id, album_id))
        rows = connection.execute("SELECT id FROM chronicle_images WHERE album_id=? ORDER BY sort_order,id", (album_id,)).fetchall()
        ordered = [image_id] + [row["id"] for row in rows if row["id"] != image_id]
        for order, current_id in enumerate(ordered):
            connection.execute("UPDATE chronicle_images SET sort_order=? WHERE id=?", (order, current_id))
    return True


def set_album_image_order(db_path: str, album_id: int, image_ids: list[int]) -> bool:
    if len(image_ids) != len(set(image_ids)): return False
    with get_connection(db_path) as connection:
        existing = {row["id"] for row in connection.execute("SELECT id FROM chronicle_images WHERE album_id=?", (album_id,))}
        if existing != set(image_ids): return False
        for order, image_id in enumerate(image_ids): connection.execute("UPDATE chronicle_images SET sort_order=? WHERE id=?", (order,image_id))
    return True
