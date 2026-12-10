from datetime import datetime
import os

from .db import get_connection
from .message_avatar_models import MessageAvatarRule


class AvatarRuleConflict(ValueError):
    pass


def init_message_avatar_db(db_path: str) -> None:
    if os.getenv("CLOUDBASE_ENV_ID"):
        return
    with get_connection(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS message_avatar_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id TEXT NOT NULL,
                start_at TEXT NOT NULL,
                end_at TEXT,
                relative_path TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_message_avatar_rules_sender_time "
            "ON message_avatar_rules(sender_id, start_at)"
        )


def _normalized_time(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise AvatarRuleConflict("头像时间格式无效") from exc
    if parsed.tzinfo is not None:
        raise AvatarRuleConflict("头像时间不能包含时区")
    return parsed.replace(microsecond=0).isoformat()


def _normalized_rule(rule: MessageAvatarRule) -> MessageAvatarRule:
    start_at = _normalized_time(rule.start_at)
    end_at = _normalized_time(rule.end_at) if rule.end_at else None
    if end_at is not None and start_at >= end_at:
        raise AvatarRuleConflict("头像结束时间必须晚于开始时间")
    if not rule.sender_id.strip() or not rule.relative_path.strip() or not rule.original_filename.strip():
        raise AvatarRuleConflict("头像规则信息不完整")
    return MessageAvatarRule(
        rule.id,
        rule.sender_id.strip(),
        start_at,
        end_at,
        rule.relative_path,
        rule.original_filename,
        rule.created_at,
        rule.updated_at,
    )


def _conflict(db_path: str, rule: MessageAvatarRule, excluded_id: int | None = None) -> MessageAvatarRule | None:
    init_message_avatar_db(db_path)
    where = ["sender_id=?", "(end_at IS NULL OR end_at > ?)"]
    params: list[object] = [rule.sender_id, rule.start_at]
    if rule.end_at is not None:
        where.append("start_at < ?")
        params.append(rule.end_at)
    if excluded_id is not None:
        where.append("id != ?")
        params.append(excluded_id)
    with get_connection(db_path) as connection:
        row = connection.execute(
            f"SELECT * FROM message_avatar_rules WHERE {' AND '.join(where)} ORDER BY start_at LIMIT 1",
            params,
        ).fetchone()
    return MessageAvatarRule(**dict(row)) if row else None


def _check_conflict(db_path: str, rule: MessageAvatarRule, excluded_id: int | None = None) -> None:
    conflicting = _conflict(db_path, rule, excluded_id)
    if conflicting:
        range_end = conflicting.end_at or "持续生效"
        raise AvatarRuleConflict(f"头像时间与已有规则冲突：{conflicting.start_at} 至 {range_end}")


def create_message_avatar_rule(db_path: str, rule: MessageAvatarRule) -> int:
    normalized = _normalized_rule(rule)
    _check_conflict(db_path, normalized)
    now = datetime.now().replace(microsecond=0).isoformat()
    with get_connection(db_path) as connection:
        result = connection.execute(
            """
            INSERT INTO message_avatar_rules
                (sender_id, start_at, end_at, relative_path, original_filename, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                normalized.sender_id,
                normalized.start_at,
                normalized.end_at,
                normalized.relative_path,
                normalized.original_filename,
                now,
                now,
            ),
        )
    return int(result.lastrowid)


def list_message_avatar_rules(db_path: str, sender_id: str) -> list[MessageAvatarRule]:
    init_message_avatar_db(db_path)
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM message_avatar_rules WHERE sender_id=? ORDER BY start_at ASC, id ASC",
            (sender_id,),
        ).fetchall()
    return [MessageAvatarRule(**dict(row)) for row in rows]


def get_message_avatar_rule(db_path: str, rule_id: int) -> MessageAvatarRule | None:
    init_message_avatar_db(db_path)
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT * FROM message_avatar_rules WHERE id=?", (rule_id,)).fetchone()
    return MessageAvatarRule(**dict(row)) if row else None


def update_message_avatar_rule(db_path: str, rule_id: int, rule: MessageAvatarRule) -> MessageAvatarRule | None:
    existing = get_message_avatar_rule(db_path, rule_id)
    if existing is None:
        return None
    normalized = _normalized_rule(MessageAvatarRule(
        rule_id,
        rule.sender_id,
        rule.start_at,
        rule.end_at,
        rule.relative_path,
        rule.original_filename,
        existing.created_at,
        None,
    ))
    _check_conflict(db_path, normalized, excluded_id=rule_id)
    now = datetime.now().replace(microsecond=0).isoformat()
    with get_connection(db_path) as connection:
        connection.execute(
            """
            UPDATE message_avatar_rules
            SET sender_id=?, start_at=?, end_at=?, relative_path=?, original_filename=?, updated_at=?
            WHERE id=?
            """,
            (
                normalized.sender_id,
                normalized.start_at,
                normalized.end_at,
                normalized.relative_path,
                normalized.original_filename,
                now,
                rule_id,
            ),
        )
    return get_message_avatar_rule(db_path, rule_id)


def delete_message_avatar_rule(db_path: str, rule_id: int) -> MessageAvatarRule | None:
    existing = get_message_avatar_rule(db_path, rule_id)
    if existing is None:
        return None
    with get_connection(db_path) as connection:
        connection.execute("DELETE FROM message_avatar_rules WHERE id=?", (rule_id,))
    return existing


def message_avatar_path_is_referenced(db_path: str, relative_path: str) -> bool:
    init_message_avatar_db(db_path)
    with get_connection(db_path) as connection:
        return connection.execute(
            "SELECT 1 FROM message_avatar_rules WHERE relative_path=? LIMIT 1",
            (relative_path,),
        ).fetchone() is not None


def find_message_avatar_rule(db_path: str, sender_id: str, sent_at: str) -> MessageAvatarRule | None:
    instant = _normalized_time(sent_at)
    init_message_avatar_db(db_path)
    with get_connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT * FROM message_avatar_rules
            WHERE sender_id=? AND start_at <= ? AND (end_at IS NULL OR end_at > ?)
            ORDER BY start_at DESC, id DESC
            LIMIT 1
            """,
            (sender_id, instant, instant),
        ).fetchone()
    return MessageAvatarRule(**dict(row)) if row else None

