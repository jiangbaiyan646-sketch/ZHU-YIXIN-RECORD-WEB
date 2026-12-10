from app.db import init_db
from app.message_avatar_db import (
    AvatarRuleConflict,
    create_message_avatar_rule,
    find_message_avatar_rule,
    init_message_avatar_db,
    list_message_avatar_rules,
)
from app.message_avatar_models import MessageAvatarRule


SENDER_ID = "530452"


def rule(start_at, end_at, path="avatar.jpg"):
    return MessageAvatarRule(None, SENDER_ID, start_at, end_at, path, "原始头像.jpg", None, None)


def test_adjacent_avatar_rules_are_valid_and_boundary_uses_later_rule(tmp_path):
    db_path = str(tmp_path / "avatars.db")
    init_db(db_path)
    init_message_avatar_db(db_path)

    first_id = create_message_avatar_rule(db_path, rule("2022-07-18T19:31:52", "2022-07-19T00:00:00", "first.jpg"))
    second_id = create_message_avatar_rule(db_path, rule("2022-07-19T00:00:00", None, "second.jpg"))

    rules = list_message_avatar_rules(db_path, SENDER_ID)
    matched = find_message_avatar_rule(db_path, SENDER_ID, "2022-07-19T00:00:00")

    assert [item.id for item in rules] == [first_id, second_id]
    assert matched.id == second_id
    assert matched.relative_path == "second.jpg"


def test_avatar_rules_reject_overlaps_invalid_ranges_and_later_open_rule(tmp_path):
    db_path = str(tmp_path / "avatars.db")
    init_db(db_path)
    init_message_avatar_db(db_path)
    create_message_avatar_rule(db_path, rule("2022-07-18T19:31:52", None))

    for candidate in (
        rule("2022-07-18T19:31:52", "2022-07-18T19:31:52", "invalid.jpg"),
        rule("2022-07-19T00:00:00", "2022-07-20T00:00:00", "later.jpg"),
    ):
        try:
            create_message_avatar_rule(db_path, candidate)
        except AvatarRuleConflict as error:
            assert "头像" in str(error)
        else:
            raise AssertionError("冲突的头像时间段不应被保存")
