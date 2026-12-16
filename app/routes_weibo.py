import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .config import DEFAULT_DB_PATH
from .weibo_db import get_weibo_account, get_weibo_post, list_weibo_accounts, list_weibo_months, list_weibo_post_media, list_weibo_posts
from .weibo_storage import public_weibo_media_url, live_fields


router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _db_path() -> str:
    return os.getenv("STAGE_DB_PATH", str(DEFAULT_DB_PATH))


def _account_or_404(account_slug: str):
    account = get_weibo_account(_db_path(), account_slug)
    if account is None:
        raise HTTPException(status_code=404, detail="微博账号不存在")
    return account


def _account_payload(account) -> dict:
    return {"slug": account.slug, "display_name": account.display_name, "bio": account.bio, "profile_url": account.profile_url, "avatar_path": account.avatar_path, "cover_path": account.cover_path}


def _parse_post_cursor(cursor: str | None) -> tuple[str, int] | None:
    if cursor is None:
        return None
    posted_at, separator, post_id = cursor.rpartition("|")
    if not separator or not posted_at:
        raise ValueError("分页位置无效")
    try:
        parsed_id = int(post_id)
    except ValueError as exc:
        raise ValueError("分页位置无效") from exc
    if parsed_id < 1:
        raise ValueError("分页位置无效")
    return posted_at, parsed_id


def _post_payload(post, account_slug: str, media_items: list) -> dict:
    return {
        "id": post.id,
        "posted_at": post.posted_at,
        "text_content": post.text_content,
        "detail_url": f"/weibo/{account_slug}?post={post.id}",
        "media": [
            {"id": item.id, "kind": item.kind, "url": public_weibo_media_url(item.relative_path), **live_fields(item.relative_path)}
            for item in media_items
        ],
    }


@router.get("/weibo", response_class=HTMLResponse)
def weibo_hub(request: Request):
    return templates.TemplateResponse(request=request, name="weibo_hub.html", context={"accounts": [_account_payload(item) for item in list_weibo_accounts(_db_path())]})


@router.get("/weibo/{account_slug}", response_class=HTMLResponse)
def weibo_account_page(request: Request, account_slug: str):
    account = _account_or_404(account_slug)
    return templates.TemplateResponse(request=request, name="weibo_account.html", context={"account": _account_payload(account)})


@router.get("/api/weibo/accounts")
def weibo_accounts():
    return {"items": [_account_payload(item) for item in list_weibo_accounts(_db_path())]}


@router.get("/api/weibo/{account_slug}/posts")
def weibo_posts(account_slug: str, page_size: int = 20, cursor: str | None = None, before_date: str | None = None, exact_date: str | None = None, q: str | None = None):
    _account_or_404(account_slug)
    try:
        page = list_weibo_posts(
            _db_path(),
            account_slug,
            page_size=page_size,
            cursor=_parse_post_cursor(cursor),
            before_date=before_date,
            exact_date=exact_date,
            query=q,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    media_by_post = list_weibo_post_media(_db_path(), [post.id for post in page.items if post.id is not None])
    return {"items": [_post_payload(post, account_slug, media_by_post.get(post.id, [])) for post in page.items], "next_cursor": page.next_cursor}


@router.get("/api/weibo/{account_slug}/posts/{post_id}")
def weibo_post_detail(account_slug: str, post_id: int):
    _account_or_404(account_slug)
    post = get_weibo_post(_db_path(), post_id)
    if post is None or post.account_slug != account_slug or post.is_draft:
        raise HTTPException(status_code=404, detail="微博不存在")
    media_by_post = list_weibo_post_media(_db_path(), [post.id])
    return _post_payload(post, account_slug, media_by_post.get(post.id, []))


@router.get("/api/weibo/{account_slug}/directory")
def weibo_directory(account_slug: str):
    _account_or_404(account_slug)
    return {"items": [{"year": item.year, "month": item.month, "post_count": item.post_count} for item in list_weibo_months(_db_path(), account_slug)]}
