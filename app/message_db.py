import sqlite3
import os
from pathlib import Path

from .message_models import MediaMessageItem, MediaPage, MediaRecord, MessageArchive, MessageMergeReport, MessagePage, MessageRecord


def _get_connection(db_path: str) -> sqlite3.Connection:
    if os.getenv("CLOUDBASE_ENV_ID"):
        from .cloudbase_pg import CloudBaseConnection
        return CloudBaseConnection()
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_message_db(db_path: str) -> None:
    if os.getenv("CLOUDBASE_ENV_ID"):
        return
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with _get_connection(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS message_archives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id TEXT NOT NULL,
                room_name TEXT NOT NULL,
                source_filename TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                message_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_message_archives_room_id
                ON message_archives(room_id);

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                archive_id INTEGER NOT NULL REFERENCES message_archives(id) ON DELETE CASCADE,
                source_key TEXT NOT NULL,
                sort_time INTEGER NOT NULL,
                sent_at TEXT NOT NULL,
                message_type TEXT NOT NULL,
                sender_id TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                sender_avatar_url TEXT,
                text_content TEXT NOT NULL DEFAULT '',
                reply_summary TEXT,
                raw_content_json TEXT NOT NULL,
                origin TEXT NOT NULL DEFAULT 'msg48_history',
                UNIQUE(archive_id, source_key)
            );
            CREATE INDEX IF NOT EXISTS idx_messages_archive_sort_time
                ON messages(archive_id, sort_time DESC, id DESC);

            CREATE TABLE IF NOT EXISTS media_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK(kind IN ('image', 'video')),
                url TEXT NOT NULL,
                mime_or_extension TEXT,
                width INTEGER,
                height INTEGER,
                duration INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_media_items_message_id
                ON media_items(message_id);
            """
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(messages)")}
        if "origin" not in columns:
            connection.execute("ALTER TABLE messages ADD COLUMN origin TEXT NOT NULL DEFAULT 'msg48_history'")


def replace_message_archive(
    db_path: str,
    archive: MessageArchive,
    messages: list[MessageRecord],
    media: list[MediaRecord],
) -> int:
    init_message_db(db_path)
    with _get_connection(db_path) as connection:
        connection.execute("DELETE FROM message_archives WHERE room_id=?", (archive.room_id,))
        archive_cursor = connection.execute(
            """
            INSERT INTO message_archives
                (room_id, room_name, source_filename, imported_at, message_count)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                archive.room_id,
                archive.room_name,
                archive.source_filename,
                archive.imported_at,
                len(messages),
            ),
        )
        archive_id = int(archive_cursor.lastrowid)
        message_ids: dict[str, int] = {}
        for message in messages:
            message_ids[message.source_key] = _insert_message(connection, archive_id, message)

        fallback_message_id = next(iter(message_ids.values()), None)
        for item in media:
            message_id = item.message_id or (
                message_ids.get(item.message_source_key or "") or fallback_message_id
            )
            if message_id is None:
                raise ValueError("媒体必须关联一条消息")
            _insert_media(connection, message_id, item)
    return archive_id


def merge_message_archive(
    db_path: str,
    archive: MessageArchive,
    messages: list[MessageRecord],
    media: list[MediaRecord],
) -> MessageMergeReport:
    """Merge a YaYa export into the room without removing legacy messages."""
    init_message_db(db_path)
    media_by_key: dict[str, list[MediaRecord]] = {}
    for item in media:
        if item.message_source_key:
            media_by_key.setdefault(item.message_source_key, []).append(item)

    with _get_connection(db_path) as connection:
        archive_id = _existing_or_new_archive(connection, archive)
        added_count = updated_count = skipped_existing_count = 0
        media_count = 0
        for message in messages:
            incoming_media = media_by_key.get(message.source_key, [])
            existing = _existing_message_for_merge(connection, archive_id, message)
            if existing is None:
                message_id = _insert_message(connection, archive_id, message)
                for item in incoming_media:
                    _insert_media(connection, message_id, item)
                added_count += 1
                media_count += len(incoming_media)
                continue

            existing_message = MessageRecord(**dict(existing))
            existing_media = _media_for_message(connection, existing_message.id)
            if existing_message.origin == "yaya_msg" and _same_message(existing_message, existing_media, message, incoming_media):
                skipped_existing_count += 1
                continue

            _update_message(connection, existing_message.id, message)
            connection.execute("DELETE FROM media_items WHERE message_id=?", (existing_message.id,))
            for item in incoming_media:
                _insert_media(connection, existing_message.id, item)
            updated_count += 1
            media_count += len(incoming_media)

        message_count = int(connection.execute("SELECT COUNT(*) FROM messages WHERE archive_id=?", (archive_id,)).fetchone()[0])
        connection.execute(
            "UPDATE message_archives SET room_name=?, source_filename=?, imported_at=?, message_count=? WHERE id=?",
            (archive.room_name, archive.source_filename, archive.imported_at, message_count, archive_id),
        )
    return MessageMergeReport(added_count, updated_count, skipped_existing_count, media_count)


def _existing_or_new_archive(connection: sqlite3.Connection, archive: MessageArchive) -> int:
    row = connection.execute(
        "SELECT id FROM message_archives WHERE room_id=? ORDER BY id DESC LIMIT 1", (archive.room_id,)
    ).fetchone()
    if row:
        return int(row[0])
    cursor = connection.execute(
        """
        INSERT INTO message_archives (room_id, room_name, source_filename, imported_at, message_count)
        VALUES (?, ?, ?, ?, 0)
        """,
        (archive.room_id, archive.room_name, archive.source_filename, archive.imported_at),
    )
    return int(cursor.lastrowid)


def _existing_message_for_merge(connection: sqlite3.Connection, archive_id: int, incoming: MessageRecord) -> sqlite3.Row | None:
    by_key = connection.execute(
        "SELECT * FROM messages WHERE archive_id=? AND source_key=?", (archive_id, incoming.source_key)
    ).fetchone()
    if by_key:
        return by_key
    if not _normalized_text(incoming.text_content) and not _normalized_text(incoming.reply_summary):
        return None
    candidates = connection.execute(
        """
        SELECT * FROM messages
        WHERE archive_id=? AND origin='msg48_history' AND sender_id=? AND sort_time=? AND message_type=?
        """,
        (archive_id, incoming.sender_id, incoming.sort_time, incoming.message_type),
    ).fetchall()
    return next((row for row in candidates if _same_legacy_identity(row, incoming)), None)


def _same_legacy_identity(row: sqlite3.Row, incoming: MessageRecord) -> bool:
    return (
        _normalized_text(row["text_content"]) == _normalized_text(incoming.text_content)
        and _normalized_text(row["reply_summary"]) == _normalized_text(incoming.reply_summary)
    )


def _normalized_text(value: str | None) -> str:
    return (value or "").strip()


def _same_message(existing: MessageRecord, existing_media: list[MediaRecord], incoming: MessageRecord, incoming_media: list[MediaRecord]) -> bool:
    return (
        existing.source_key == incoming.source_key
        and existing.sort_time == incoming.sort_time
        and existing.sent_at == incoming.sent_at
        and existing.message_type == incoming.message_type
        and existing.sender_id == incoming.sender_id
        and existing.sender_name == incoming.sender_name
        and existing.sender_avatar_url == incoming.sender_avatar_url
        and existing.text_content == incoming.text_content
        and existing.reply_summary == incoming.reply_summary
        and existing.raw_content_json == incoming.raw_content_json
        and _media_signature(existing_media) == _media_signature(incoming_media)
    )


def _media_signature(items: list[MediaRecord]) -> list[tuple]:
    return [
        (item.kind, item.url, item.mime_or_extension, item.width, item.height, item.duration)
        for item in items
    ]


def _insert_message(connection: sqlite3.Connection, archive_id: int, message: MessageRecord) -> int:
    cursor = connection.execute(
        """
        INSERT INTO messages
            (archive_id, source_key, sort_time, sent_at, message_type,
             sender_id, sender_name, sender_avatar_url, text_content,
             reply_summary, raw_content_json, origin)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            archive_id, message.source_key, message.sort_time, message.sent_at, message.message_type,
            message.sender_id, message.sender_name, message.sender_avatar_url, message.text_content,
            message.reply_summary, message.raw_content_json, message.origin,
        ),
    )
    return int(cursor.lastrowid)


def _update_message(connection: sqlite3.Connection, message_id: int | None, message: MessageRecord) -> None:
    connection.execute(
        """
        UPDATE messages SET source_key=?, sort_time=?, sent_at=?, message_type=?, sender_id=?, sender_name=?,
            sender_avatar_url=?, text_content=?, reply_summary=?, raw_content_json=?, origin=?
        WHERE id=?
        """,
        (
            message.source_key, message.sort_time, message.sent_at, message.message_type, message.sender_id,
            message.sender_name, message.sender_avatar_url, message.text_content, message.reply_summary,
            message.raw_content_json, message.origin, message_id,
        ),
    )


def _insert_media(connection: sqlite3.Connection, message_id: int | None, item: MediaRecord) -> None:
    connection.execute(
        """
        INSERT INTO media_items (message_id, kind, url, mime_or_extension, width, height, duration)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (message_id, item.kind, item.url, item.mime_or_extension, item.width, item.height, item.duration),
    )


def _media_for_message(connection: sqlite3.Connection, message_id: int | None) -> list[MediaRecord]:
    rows = connection.execute(
        "SELECT id, message_id, kind, url, mime_or_extension, width, height, duration FROM media_items WHERE message_id=? ORDER BY id",
        (message_id,),
    ).fetchall()
    return [MediaRecord(**dict(row)) for row in rows]


def list_messages(db_path: str, room_id: str) -> list[MessageRecord]:
    init_message_db(db_path)
    with _get_connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT m.id, m.archive_id, m.source_key, m.sort_time, m.sent_at,
                   m.message_type, m.sender_id, m.sender_name,
                   m.sender_avatar_url, m.text_content, m.reply_summary,
                   m.raw_content_json, m.origin
            FROM messages AS m
            JOIN message_archives AS a ON a.id=m.archive_id
            WHERE a.room_id=?
            ORDER BY m.sort_time DESC, m.id DESC
            """,
            (room_id,),
        ).fetchall()
    return [MessageRecord(**dict(row)) for row in rows]


def query_messages(
    db_path: str, room_id: str, *, start_date: str | None = None, end_date: str | None = None,
    query: str | None = None, order: str = "desc", page: int = 1, page_size: int = 100,
) -> MessagePage:
    if order not in {"asc", "desc"} or page < 1 or not 1 <= page_size <= 100:
        raise ValueError("无效的消息查询参数")
    where = ["a.room_id=?"]
    params: list[object] = [room_id]
    if start_date:
        where.append("substr(m.sent_at, 1, 10) >= ?")
        params.append(start_date)
    if end_date:
        where.append("substr(m.sent_at, 1, 10) <= ?")
        params.append(end_date)
    if query:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("(m.text_content LIKE ? ESCAPE '\\' OR coalesce(m.reply_summary, '') LIKE ? ESCAPE '\\')")
        params.extend([f"%{escaped}%", f"%{escaped}%"])
    clause = " AND ".join(where)
    direction = order.upper()
    with _get_connection(db_path) as connection:
        total = int(connection.execute(
            f"SELECT COUNT(*) FROM messages AS m JOIN message_archives AS a ON a.id=m.archive_id WHERE {clause}", params
        ).fetchone()[0])
        rows = connection.execute(
            f"SELECT m.id, m.archive_id, m.source_key, m.sort_time, m.sent_at, m.message_type, m.sender_id, m.sender_name, m.sender_avatar_url, m.text_content, m.reply_summary, m.raw_content_json, m.origin FROM messages AS m JOIN message_archives AS a ON a.id=m.archive_id WHERE {clause} ORDER BY m.sort_time {direction}, m.id {direction} LIMIT ? OFFSET ?",
            [*params, page_size, (page - 1) * page_size],
        ).fetchall()
    return MessagePage([MessageRecord(**dict(row)) for row in rows], total, page, page_size, page * page_size < total)


def context_messages(db_path: str, room_id: str, source_key: str, *, radius: int = 20) -> list[MessageRecord] | None:
    messages = list_messages(db_path, room_id)
    index = next((index for index, message in enumerate(messages) if message.source_key == source_key), None)
    if index is None:
        return None
    start = max(0, index - radius)
    end = min(len(messages), index + radius + 1)
    return list(reversed(messages[start:end]))


def get_message_avatar(db_path: str, message_id: int) -> str | None:
    with _get_connection(db_path) as connection:
        row = connection.execute("SELECT sender_avatar_url FROM messages WHERE id=?", (message_id,)).fetchone()
    return str(row[0]) if row and row[0] else None


def get_media_message_item(db_path: str, media_id: int) -> MediaMessageItem | None:
    with _get_connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT media.id AS media_id, media.message_id AS media_message_id, media.kind, media.url,
                   media.mime_or_extension, media.width, media.height, media.duration,
                   m.id AS message_id, m.archive_id, m.source_key, m.sort_time, m.sent_at,
                   m.message_type, m.sender_id, m.sender_name, m.sender_avatar_url,
                   m.text_content, m.reply_summary, m.raw_content_json, m.origin
            FROM media_items AS media
            JOIN messages AS m ON m.id=media.message_id
            WHERE media.id=?
            """,
            (media_id,),
        ).fetchone()
    if row is None:
        return None
    return MediaMessageItem(
        MediaRecord(
            row["media_message_id"], row["kind"], row["url"], row["mime_or_extension"], row["width"],
            row["height"], row["duration"], id=row["media_id"],
        ),
        MessageRecord(
            row["archive_id"], row["source_key"], row["sort_time"], row["sent_at"], row["message_type"],
            row["sender_id"], row["sender_name"], row["sender_avatar_url"], row["text_content"],
            row["reply_summary"], row["raw_content_json"], row["message_id"], row["origin"],
        ),
    )


def list_media(db_path: str, room_id: str, *, message_ids=None) -> list[MediaRecord]:
    ids = tuple(message_ids) if message_ids is not None else ()
    if message_ids is not None and not ids:
        return []
    subset = " AND m.id IN (" + ",".join("?" for _ in ids) + ")" if ids else ""
    init_message_db(db_path)
    with _get_connection(db_path) as connection:
        rows = connection.execute(
            f"""
            SELECT media.id, media.message_id, media.kind, media.url,
                   media.mime_or_extension, media.width, media.height,
                   media.duration
            FROM media_items AS media
            JOIN messages AS m ON m.id=media.message_id
            JOIN message_archives AS a ON a.id=m.archive_id
            WHERE a.room_id=?{subset}
            ORDER BY m.sort_time DESC, m.id DESC, media.id ASC
            """,
            (room_id, *ids),
        ).fetchall()
    return [MediaRecord(**dict(row)) for row in rows]


def query_media_page(
    db_path: str, room_id: str, *, start_date: str | None = None, end_date: str | None = None,
    order: str = "desc", page: int = 1, page_size: int = 100,
) -> MediaPage:
    if order not in {"asc", "desc"} or page < 1 or not 1 <= page_size <= 100:
        raise ValueError("无效的媒体查询参数")
    where = ["a.room_id=?"]
    params: list[object] = [room_id]
    if start_date:
        where.append("substr(m.sent_at, 1, 10) >= ?")
        params.append(start_date)
    if end_date:
        where.append("substr(m.sent_at, 1, 10) <= ?")
        params.append(end_date)
    clause = " AND ".join(where)
    direction = order.upper()
    with _get_connection(db_path) as connection:
        total = int(connection.execute(
            f"SELECT COUNT(*) FROM media_items AS media JOIN messages AS m ON m.id=media.message_id JOIN message_archives AS a ON a.id=m.archive_id WHERE {clause}",
            params,
        ).fetchone()[0])
        rows = connection.execute(
            f"""
            SELECT media.id AS media_id, media.message_id AS media_message_id, media.kind, media.url,
                   media.mime_or_extension, media.width, media.height, media.duration,
                   m.id AS message_id, m.archive_id, m.source_key, m.sort_time, m.sent_at,
                   m.message_type, m.sender_id, m.sender_name, m.sender_avatar_url,
                   m.text_content, m.reply_summary, m.raw_content_json, m.origin
            FROM media_items AS media
            JOIN messages AS m ON m.id=media.message_id
            JOIN message_archives AS a ON a.id=m.archive_id
            WHERE {clause}
            ORDER BY m.sort_time {direction}, m.id {direction}, media.id ASC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, (page - 1) * page_size],
        ).fetchall()
    items = [
        MediaMessageItem(
            MediaRecord(
                row["media_message_id"], row["kind"], row["url"], row["mime_or_extension"], row["width"],
                row["height"], row["duration"], id=row["media_id"],
            ),
            MessageRecord(
                row["archive_id"], row["source_key"], row["sort_time"], row["sent_at"], row["message_type"],
                row["sender_id"], row["sender_name"], row["sender_avatar_url"], row["text_content"],
                row["reply_summary"], row["raw_content_json"], row["message_id"], row["origin"],
            ),
        )
        for row in rows
    ]
    return MediaPage(items, total, page, page_size, page * page_size < total)
