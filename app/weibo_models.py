from dataclasses import dataclass


@dataclass(frozen=True)
class WeiboAccount:
    slug: str
    display_name: str
    bio: str
    profile_url: str | None
    avatar_path: str | None
    cover_path: str | None


@dataclass(frozen=True)
class WeiboPost:
    id: int | None
    account_slug: str
    posted_at: str
    text_content: str
    is_draft: bool = False


@dataclass(frozen=True)
class WeiboMedia:
    id: int | None
    post_id: int
    kind: str
    relative_path: str
    mime_type: str
    sort_order: int


@dataclass(frozen=True)
class WeiboMonth:
    year: int
    month: int
    post_count: int


@dataclass(frozen=True)
class WeiboPostPage:
    items: list[WeiboPost]
    next_cursor: str | None


@dataclass(frozen=True)
class WeiboMediaPage:
    items: list[WeiboMedia]
    next_cursor: str | None
