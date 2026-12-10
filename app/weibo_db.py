import sqlite3
from datetime import date, timedelta

from .db import get_connection
from .weibo_models import WeiboAccount, WeiboMedia, WeiboMediaPage, WeiboMonth, WeiboPost, WeiboPostPage


def init_weibo_db(db_path: str) -> None:
    with get_connection(db_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS weibo_accounts (
                slug TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                bio TEXT NOT NULL DEFAULT '',
                profile_url TEXT,
                avatar_path TEXT,
                cover_path TEXT
            );
            CREATE TABLE IF NOT EXISTS weibo_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_slug TEXT NOT NULL REFERENCES weibo_accounts(slug) ON DELETE CASCADE,
                posted_at TEXT NOT NULL,
                text_content TEXT NOT NULL DEFAULT '',
                is_draft INTEGER NOT NULL DEFAULT 0 CHECK (is_draft IN (0, 1))
            );
            CREATE INDEX IF NOT EXISTS idx_weibo_posts_account_posted_at
                ON weibo_posts(account_slug, posted_at DESC, id DESC);
            CREATE TABLE IF NOT EXISTS weibo_media (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL REFERENCES weibo_posts(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN ('image', 'video')),
                relative_path TEXT NOT NULL UNIQUE,
                mime_type TEXT NOT NULL,
                sort_order INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_weibo_media_post_order
                ON weibo_media(post_id, sort_order);
            """
        )


def create_weibo_account(db_path: str, account: WeiboAccount) -> None:
    with get_connection(db_path) as connection:
        connection.execute(
            "INSERT INTO weibo_accounts (slug, display_name, bio, profile_url, avatar_path, cover_path) VALUES (?, ?, ?, ?, ?, ?)",
            (account.slug, account.display_name, account.bio, account.profile_url, account.avatar_path, account.cover_path),
        )


def list_weibo_accounts(db_path: str) -> list[WeiboAccount]:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT slug, display_name, bio, profile_url, avatar_path, cover_path FROM weibo_accounts ORDER BY slug").fetchall()
    return [WeiboAccount(**dict(row)) for row in rows]


def get_weibo_account(db_path: str, account_slug: str) -> WeiboAccount | None:
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT slug, display_name, bio, profile_url, avatar_path, cover_path FROM weibo_accounts WHERE slug=?", (account_slug,)).fetchone()
    return WeiboAccount(**dict(row)) if row else None


def update_weibo_account(db_path: str, account: WeiboAccount) -> bool:
    with get_connection(db_path) as connection:
        result = connection.execute(
            "UPDATE weibo_accounts SET display_name=?, bio=?, profile_url=?, avatar_path=?, cover_path=? WHERE slug=?",
            (account.display_name, account.bio, account.profile_url, account.avatar_path, account.cover_path, account.slug),
        )
    return result.rowcount == 1


def create_weibo_post(db_path: str, post: WeiboPost) -> int:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO weibo_posts (account_slug, posted_at, text_content, is_draft) VALUES (?, ?, ?, ?)",
            (post.account_slug, post.posted_at, post.text_content, int(post.is_draft)),
        )
    return int(cursor.lastrowid)


def create_weibo_media(db_path: str, media: WeiboMedia) -> int:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO weibo_media (post_id, kind, relative_path, mime_type, sort_order) VALUES (?, ?, ?, ?, ?)",
            (media.post_id, media.kind, media.relative_path, media.mime_type, media.sort_order),
        )
    return int(cursor.lastrowid)


def append_weibo_media(db_path: str, post_id: int, media: list[WeiboMedia]) -> list[int]:
    if not media:
        return []
    with get_connection(db_path) as connection:
        post = connection.execute("SELECT 1 FROM weibo_posts WHERE id=?", (post_id,)).fetchone()
        if post is None:
            return []
        next_sort_order = int(
            connection.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_sort_order FROM weibo_media WHERE post_id=?", (post_id,)).fetchone()["next_sort_order"]
        )
        ids: list[int] = []
        for offset, item in enumerate(media):
            cursor = connection.execute(
                "INSERT INTO weibo_media (post_id, kind, relative_path, mime_type, sort_order) VALUES (?, ?, ?, ?, ?)",
                (post_id, item.kind, item.relative_path, item.mime_type, next_sort_order + offset),
            )
            ids.append(int(cursor.lastrowid))
    return ids


def set_weibo_media_order(db_path: str, post_id: int, media_ids: list[int]) -> bool:
    if len(media_ids) != len(set(media_ids)):
        return False
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT id FROM weibo_media WHERE post_id=?", (post_id,)).fetchall()
        existing_ids = {int(row["id"]) for row in rows}
        if existing_ids != set(media_ids):
            return False
        for sort_order, media_id in enumerate(media_ids):
            connection.execute("UPDATE weibo_media SET sort_order=? WHERE id=?", (sort_order, media_id))
    return True


def get_weibo_post(db_path: str, post_id: int) -> WeiboPost | None:
    with get_connection(db_path) as connection:
        row = connection.execute(
            "SELECT id, account_slug, posted_at, text_content, is_draft FROM weibo_posts WHERE id=?",
            (post_id,),
        ).fetchone()
    return WeiboPost(id=row["id"], account_slug=row["account_slug"], posted_at=row["posted_at"], text_content=row["text_content"], is_draft=bool(row["is_draft"])) if row else None


def delete_weibo_post(db_path: str, post_id: int) -> list[str] | None:
    with get_connection(db_path) as connection:
        rows = connection.execute("SELECT relative_path FROM weibo_media WHERE post_id=?", (post_id,)).fetchall()
        result = connection.execute("DELETE FROM weibo_posts WHERE id=?", (post_id,))
    if result.rowcount != 1:
        return None
    return [row["relative_path"] for row in rows]


def update_weibo_post(db_path: str, post_id: int, posted_at: str, text_content: str) -> WeiboPost | None:
    with get_connection(db_path) as connection:
        result = connection.execute(
            "UPDATE weibo_posts SET posted_at=?, text_content=? WHERE id=?",
            (posted_at, text_content, post_id),
        )
        if result.rowcount != 1:
            return None
        row = connection.execute(
            "SELECT id, account_slug, posted_at, text_content, is_draft FROM weibo_posts WHERE id=?",
            (post_id,),
        ).fetchone()
    return WeiboPost(id=row["id"], account_slug=row["account_slug"], posted_at=row["posted_at"], text_content=row["text_content"], is_draft=bool(row["is_draft"]))


def delete_weibo_media_item(db_path: str, media_id: int) -> str | None:
    with get_connection(db_path) as connection:
        row = connection.execute("SELECT relative_path FROM weibo_media WHERE id=?", (media_id,)).fetchone()
        if row is None:
            return None
        connection.execute("DELETE FROM weibo_media WHERE id=?", (media_id,))
    return str(row["relative_path"])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _date_filters(before_date: str | None, exact_date: str | None) -> tuple[list[str], list[str]]:
    if before_date and exact_date:
        raise ValueError("日期筛选方式不能同时使用")
    clauses: list[str] = []
    values: list[str] = []
    if before_date:
        selected = date.fromisoformat(before_date)
        clauses.append("posted_at < ?")
        values.append((selected + timedelta(days=1)).isoformat())
    if exact_date:
        selected = date.fromisoformat(exact_date)
        clauses.extend(["posted_at >= ?", "posted_at < ?"])
        values.extend([selected.isoformat(), (selected + timedelta(days=1)).isoformat()])
    return clauses, values


def list_weibo_posts(
    db_path: str,
    account_slug: str,
    *,
    cursor: tuple[str, int] | None = None,
    page_size: int = 20,
    before_date: str | None = None,
    exact_date: str | None = None,
    query: str | None = None,
) -> WeiboPostPage:
    if page_size < 1 or page_size > 100:
        raise ValueError("每页数量必须在 1 到 100 之间")
    clauses = ["account_slug = ?", "is_draft = 0"]
    values: list[object] = [account_slug]
    date_clauses, date_values = _date_filters(before_date, exact_date)
    clauses.extend(date_clauses)
    values.extend(date_values)
    if query and query.strip():
        clauses.append("text_content LIKE ? ESCAPE '\\'")
        values.append(f"%{_escape_like(query.strip())}%")
    if cursor:
        clauses.append("(posted_at < ? OR (posted_at = ? AND id < ?))")
        values.extend([cursor[0], cursor[0], cursor[1]])
    statement = "SELECT id, account_slug, posted_at, text_content, is_draft FROM weibo_posts WHERE " + " AND ".join(clauses) + " ORDER BY posted_at DESC, id DESC LIMIT ?"
    values.append(page_size + 1)
    with get_connection(db_path) as connection:
        rows = connection.execute(statement, values).fetchall()
    has_more = len(rows) > page_size
    visible_rows = rows[:page_size]
    items = [WeiboPost(id=row["id"], account_slug=row["account_slug"], posted_at=row["posted_at"], text_content=row["text_content"], is_draft=bool(row["is_draft"])) for row in visible_rows]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = f"{last.posted_at}|{last.id}"
    return WeiboPostPage(items=items, next_cursor=next_cursor)


def list_weibo_months(db_path: str, account_slug: str) -> list[WeiboMonth]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            """SELECT CAST(substr(posted_at, 1, 4) AS INTEGER) AS year, CAST(substr(posted_at, 6, 2) AS INTEGER) AS month, COUNT(*) AS post_count
               FROM weibo_posts WHERE account_slug=? AND is_draft=0
               GROUP BY year, month ORDER BY year DESC, month DESC""",
            (account_slug,),
        ).fetchall()
    return [WeiboMonth(year=row["year"], month=row["month"], post_count=row["post_count"]) for row in rows]


def list_weibo_media(db_path: str, account_slug: str, *, cursor: tuple[str, int] | None = None, page_size: int = 30) -> WeiboMediaPage:
    if page_size < 1 or page_size > 100:
        raise ValueError("每页数量必须在 1 到 100 之间")
    clauses = ["p.account_slug=?", "p.is_draft=0"]
    values: list[object] = [account_slug]
    if cursor:
        clauses.append("(p.posted_at < ? OR (p.posted_at = ? AND m.id < ?))")
        values.extend([cursor[0], cursor[0], cursor[1]])
    values.append(page_size + 1)
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT m.id, m.post_id, m.kind, m.relative_path, m.mime_type, m.sort_order, p.posted_at FROM weibo_media m JOIN weibo_posts p ON p.id=m.post_id WHERE " + " AND ".join(clauses) + " ORDER BY p.posted_at DESC, m.id DESC LIMIT ?",
            values,
        ).fetchall()
    visible_rows = rows[:page_size]
    items = [WeiboMedia(id=row["id"], post_id=row["post_id"], kind=row["kind"], relative_path=row["relative_path"], mime_type=row["mime_type"], sort_order=row["sort_order"]) for row in visible_rows]
    next_cursor = None
    if len(rows) > page_size and visible_rows:
        row = visible_rows[-1]
        next_cursor = f"{row['posted_at']}|{row['id']}"
    return WeiboMediaPage(items=items, next_cursor=next_cursor)


def list_weibo_post_media(db_path: str, post_ids: list[int]) -> dict[int, list[WeiboMedia]]:
    if not post_ids:
        return {}
    placeholders = ",".join("?" for _ in post_ids)
    with get_connection(db_path) as connection:
        rows = connection.execute(
            f"SELECT id, post_id, kind, relative_path, mime_type, sort_order FROM weibo_media WHERE post_id IN ({placeholders}) ORDER BY post_id, sort_order",
            post_ids,
        ).fetchall()
    grouped: dict[int, list[WeiboMedia]] = {}
    for row in rows:
        item = WeiboMedia(id=row["id"], post_id=row["post_id"], kind=row["kind"], relative_path=row["relative_path"], mime_type=row["mime_type"], sort_order=row["sort_order"])
        grouped.setdefault(item.post_id, []).append(item)
    return grouped
