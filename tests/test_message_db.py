import sqlite3

from app.db import init_db
from app.message_db import context_messages, list_media, merge_message_archive, list_messages, query_messages, replace_message_archive
from app.message_models import MediaRecord, MessageArchive, MessageRecord


def make_message(source_key: str, sort_time: int, text: str, *, message_type="TEXT", avatar_url=None, origin="msg48_history") -> MessageRecord:
    return MessageRecord(
        archive_id=None,
        source_key=source_key,
        sort_time=sort_time,
        sent_at="2026-10-13 15:00:00",
        message_type=message_type,
        sender_id="user-1",
        sender_name="测试用户",
        sender_avatar_url=avatar_url,
        text_content=text,
        reply_summary=None,
        raw_content_json='{"text":"' + text + '"}',
        origin=origin,
    )


def test_message_schema_is_created_by_init_db_and_is_idempotent(tmp_path):
    db_path = str(tmp_path / "messages.db")

    init_db(db_path)
    init_db(db_path)

    with sqlite3.connect(db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }

    assert {"stage_records", "message_archives", "messages", "media_items"} <= tables


def test_messages_and_media_are_returned_in_message_time_order(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    messages = [
        make_message("older", 100, "旧消息"),
        make_message("newer", 200, "新消息"),
    ]
    media = [
        MediaRecord(
            message_id=None,
            kind="image",
            url="https://example.com/image.jpg",
            mime_or_extension="jpg",
            width=100,
            height=80,
            duration=None,
        )
    ]

    replace_message_archive(
        db_path,
        MessageArchive(
            id=None,
            room_id="1279521",
            room_name="大房间",
            source_filename="messages.jsonl",
            imported_at="2026-10-13T16:00:00+08:00",
            message_count=2,
        ),
        messages,
        media,
    )

    stored_messages = list_messages(db_path, "1279521")
    stored_media = list_media(db_path, "1279521")

    assert [message.source_key for message in stored_messages] == ["newer", "older"]
    assert stored_media[0].url == "https://example.com/image.jpg"
    assert stored_media[0].message_id == stored_messages[0].id or stored_media[0].message_id == stored_messages[1].id


def test_replacing_a_room_archive_removes_old_messages_and_media(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    first_message = make_message("old", 100, "旧批次")
    replace_message_archive(
        db_path,
        MessageArchive(
            room_id="1279521",
            room_name="大房间",
            source_filename="old.jsonl",
            imported_at="2026-10-13T16:00:00+08:00",
            message_count=1,
        ),
        [first_message],
        [],
    )

    replace_message_archive(
        db_path,
        MessageArchive(
            room_id="1279521",
            room_name="大房间",
            source_filename="new.jsonl",
            imported_at="2026-10-13T17:00:00+08:00",
            message_count=1,
        ),
        [make_message("new", 200, "新批次")],
        [],
    )

    assert [message.source_key for message in list_messages(db_path, "1279521")] == ["new"]

    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM message_archives").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1


def test_media_rows_are_cascaded_when_their_message_is_deleted(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    message = make_message("with-media", 100, "带图片")
    media = MediaRecord(None, "image", "https://example.com/image.jpg", "jpg", 10, 10, None)
    replace_message_archive(
        db_path,
        MessageArchive(
            room_id="1279521",
            room_name="大房间",
            source_filename="messages.jsonl",
            imported_at="2026-10-13T16:00:00+08:00",
            message_count=1,
        ),
        [message],
        [media],
    )

    with sqlite3.connect(db_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        message_id = connection.execute("SELECT id FROM messages").fetchone()[0]
        connection.execute("DELETE FROM messages WHERE id=?", (message_id,))
        assert connection.execute("SELECT COUNT(*) FROM media_items").fetchone()[0] == 0


def test_query_messages_filters_literal_keyword_and_paginates_in_ascending_order(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    messages = [
        make_message("old", 100, "100% old"),
        make_message("middle", 200, "100% middle"),
        make_message("new", 300, "100% new"),
    ]
    replace_message_archive(db_path, MessageArchive("1279521", "大房间", "test.jsonl", "2026-10-14", 3), messages, [])

    page = query_messages(db_path, "1279521", query="100%", order="asc", page=1, page_size=2)

    assert [item.source_key for item in page.items] == ["old", "middle"]
    assert page.total == 3
    assert page.has_more is True


def test_context_messages_returns_neighbors_and_none_for_missing_key(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    messages = [make_message("old", 100, "old"), make_message("middle", 200, "middle"), make_message("new", 300, "new")]
    replace_message_archive(db_path, MessageArchive("1279521", "大房间", "test.jsonl", "2026-10-14", 3), messages, [])

    assert [item.source_key for item in context_messages(db_path, "1279521", "middle")] == ["old", "middle", "new"]
    assert context_messages(db_path, "1279521", "gone") is None


def test_merge_replaces_matching_legacy_message_with_yaya_message_and_media(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    legacy = make_message("yaya-image", 100, "", message_type="IMAGE", avatar_url="https://old.example/avatar.jpg")
    replace_message_archive(db_path, MessageArchive("1279521", "大房间", "legacy.jsonl", "2026-10-13", 1), [legacy], [
        MediaRecord(None, "image", "https://old.example/image.jpg", "jpg", 10, 10, None, "yaya-image"),
    ])
    yaya = make_message("yaya-image", 100, "", message_type="IMAGE", avatar_url="https://yaya.example/avatar.jpg", origin="yaya_msg")

    report = merge_message_archive(
        db_path,
        MessageArchive("1279521", "大房间", "yaya.jsonl", "2026-10-14", 1),
        [yaya],
        [MediaRecord(None, "image", "https://yaya.example/image.jpg", "jpg", 20, 20, None, "yaya-image")],
    )

    messages = list_messages(db_path, "1279521")
    assert report.added_count == 0
    assert report.updated_count == 1
    assert len(messages) == 1
    assert messages[0].source_key == "yaya-image"
    assert messages[0].origin == "yaya_msg"
    assert messages[0].sender_avatar_url == "https://yaya.example/avatar.jpg"
    assert [item.url for item in list_media(db_path, "1279521")] == ["https://yaya.example/image.jpg"]


def test_merge_keeps_distinct_media_only_messages_that_share_a_second(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    legacy = make_message("legacy-image", 100, "", message_type="IMAGE")
    replace_message_archive(db_path, MessageArchive("1279521", "大房间", "legacy.jsonl", "2026-10-13", 1), [legacy], [])
    different_yaya_image = make_message("yaya-image", 100, "", message_type="IMAGE", origin="yaya_msg")

    report = merge_message_archive(
        db_path,
        MessageArchive("1279521", "大房间", "yaya.jsonl", "2026-10-14", 1),
        [different_yaya_image],
        [],
    )

    assert report.added_count == 1
    assert report.updated_count == 0
    assert {message.source_key for message in list_messages(db_path, "1279521")} == {"legacy-image", "yaya-image"}


def test_merge_skips_an_unchanged_yaya_message_when_the_same_file_is_imported_again(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    yaya = make_message("yaya-text", 200, "重复导入", avatar_url="https://yaya.example/avatar.jpg", origin="yaya_msg")
    archive = MessageArchive("1279521", "大房间", "yaya.jsonl", "2026-10-14", 1)

    first = merge_message_archive(db_path, archive, [yaya], [])
    repeated = merge_message_archive(db_path, archive, [yaya], [])

    assert first.added_count == 1
    assert repeated.added_count == 0
    assert repeated.updated_count == 0
    assert repeated.skipped_existing_count == 1
    assert len(list_messages(db_path, "1279521")) == 1
