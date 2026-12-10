import json

from app.db import init_db
from app.message_db import list_media, list_messages, replace_message_archive
from app.message_importer import import_jsonl, parse_message_line
from app.message_models import MessageArchive, MessageRecord


def message_line(key, message_type, content, *, sender_id="530452", sender_name="GNZ48-朱怡欣", role_id=3, sort_time=1790000000000):
    return json.dumps(
        {
            "schemaVersion": 1,
            "key": key,
            "sortTime": sort_time,
            "timeStr": "2026-10-13 15:00:00",
            "messageType": message_type,
            "sender": {
                "name": sender_name,
                "avatarUrl": "https://example.com/avatar.gif",
                "userId": sender_id,
                "roleId": role_id,
            },
            "content": content,
        },
        ensure_ascii=False,
    )


def test_parse_message_line_requires_message_key_and_time():
    parsed = parse_message_line('{"messageType":"TEXT"}', 8)

    assert parsed.line == 8
    assert "key" in parsed.message


def test_import_normalizes_nested_message_types_and_media(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    source_path = tmp_path / "messages.jsonl"
    source_path.write_text(
        "\n".join(
            [
                message_line("text", "TEXT", {"text": "全房间消息"}),
                message_line(
                    "image",
                    "IMAGE",
                    {"url": "https://example.com/image.jpg", "ext": "jpg", "w": 120, "h": 80},
                    sender_id="other",
                    sender_name="其他成员",
                    sort_time=1790000000001,
                ),
                message_line(
                    "video",
                    "VIDEO",
                    {"url": "https://example.com/video.mp4", "ext": "mp4", "w": 640, "h": 360, "dur": 12},
                    sort_time=1790000000002,
                ),
                message_line(
                    "reply",
                    "REPLY",
                    {"replyInfo": {"replyText": "粉丝原来的消息", "replyName": "粉丝A", "text": "朱怡欣自己的回复"}},
                    sort_time=1790000000003,
                ),
                message_line(
                    "share",
                    "SHARE_POSTS",
                    {"shareInfo": {"title": "分享标题"}},
                    sort_time=1790000000004,
                ),
                message_line(
                    "live",
                    "LIVEPUSH",
                    {"livePushInfo": {"liveTitle": "直播标题", "liveCover": "https://example.com/live.jpg"}},
                    sort_time=1790000000005,
                ),
                message_line(
                    "express",
                    "EXPRESSIMAGE",
                    {"expressImgInfo": {"emotionRemote": "https://example.com/express.png", "width": 30, "height": 30}},
                    sort_time=1790000000006,
                ),
                message_line(
                    "flip-video",
                    "FLIPCARD_VIDEO",
                    {"filpCardInfo": {"answer": json.dumps({"url": "https://example.com/flip.mp4", "duration": 4, "width": 414, "height": 233})}},
                    sort_time=1790000000007,
                ),
            ]
        ),
        encoding="utf-8",
    )

    report = import_jsonl(str(source_path), db_path)

    assert report.errors == []
    assert report.imported_count == 8
    assert report.media_count == 4
    messages = list_messages(db_path, "1279521")
    media = list_media(db_path, "1279521")
    assert {message.sender_id for message in messages} == {"530452", "other"}
    assert {item.kind for item in media} == {"image", "video"}
    assert "粉丝原来的消息" in next(message.reply_summary for message in messages if message.source_key == "reply")
    assert next(message.text_content for message in messages if message.source_key == "image") == ""
    assert next(message.text_content for message in messages if message.source_key == "express") == ""
    assert "直播标题" in next(message.text_content for message in messages if message.source_key == "live")


def test_invalid_media_url_is_omitted_without_becoming_a_playable_record(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    source_path = tmp_path / "messages.jsonl"
    source_path.write_text(
        message_line("unsafe", "IMAGE", {"url": "javascript:alert(1)", "ext": "jpg"}) + "\n",
        encoding="utf-8",
    )

    report = import_jsonl(str(source_path), db_path)

    assert report.errors == []
    assert report.imported_count == 1
    assert list_media(db_path, "1279521") == []


def test_invalid_lines_return_errors_without_replacing_previous_archive(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    replace_message_archive(
        db_path,
        MessageArchive("1279521", "大房间", "old.jsonl", "2026-10-13T16:00:00+08:00", 1),
        [
            MessageRecord(
                None,
                "old-message",
                100,
                "2026-10-13 15:00:00",
                "TEXT",
                "old-user",
                "旧用户",
                None,
                "旧数据",
                None,
                "{}",
            )
        ],
        [],
    )
    source_path = tmp_path / "broken.jsonl"
    source_path.write_text(
        message_line("valid", "TEXT", {"text": "新数据"}) + "\n不是 JSON\n",
        encoding="utf-8",
    )

    report = import_jsonl(str(source_path), db_path)

    assert report.imported_count == 0
    assert report.errors[0].line == 2
    assert [message.source_key for message in list_messages(db_path, "1279521")] == ["old-message"]


def test_blank_lines_are_counted_and_duplicate_keys_are_rejected(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    source_path = tmp_path / "duplicates.jsonl"
    line = message_line("same", "TEXT", {"text": "重复"})
    source_path.write_text(f"{line}\n\n{line}\n", encoding="utf-8")

    report = import_jsonl(str(source_path), db_path)

    assert report.skipped_blank_lines == 1
    assert report.imported_count == 0
    assert any("重复" in error.message for error in report.errors)


def test_repeated_yaya_import_only_adds_new_messages_and_reports_skips(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    first_path = tmp_path / "first.jsonl"
    first_path.write_text(message_line("one", "TEXT", {"text": "第一条"}) + "\n", encoding="utf-8")
    second_path = tmp_path / "second.jsonl"
    second_path.write_text(
        "\n".join([
            message_line("one", "TEXT", {"text": "第一条"}),
            message_line("two", "TEXT", {"text": "新增消息"}, sort_time=1790000000001),
        ]),
        encoding="utf-8",
    )

    first = import_jsonl(str(first_path), db_path)
    second = import_jsonl(str(second_path), db_path)

    assert first.added_count == 1
    assert first.updated_count == 0
    assert second.added_count == 1
    assert second.updated_count == 0
    assert second.skipped_existing_count == 1
    assert [message.source_key for message in list_messages(db_path, "1279521")] == ["two", "one"]


def test_yaya_import_keeps_member_messages_and_excludes_fans_and_system_messages(tmp_path):
    db_path = str(tmp_path / "messages.db")
    init_db(db_path)
    source_path = tmp_path / "mixed.jsonl"
    source_path.write_text(
        "\n".join([
            message_line("member", "TEXT", {"text": "成员消息"}, role_id=3),
            message_line("fan", "TEXT", {"text": "粉丝消息"}, sender_id="fan-1", sender_name="粉丝", role_id=1, sort_time=1790000000001),
            message_line("system", "TEXT", {"text": "系统消息"}, sender_id="63", sender_name="袋王", role_id=999, sort_time=1790000000002),
        ]),
        encoding="utf-8",
    )

    report = import_jsonl(str(source_path), db_path)

    assert report.added_count == 1
    assert report.skipped_non_member_count == 2
    assert [message.source_key for message in list_messages(db_path, "1279521")] == ["member"]
