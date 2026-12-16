import os
import re
import secrets
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .auth import require_admin
from .config import DEFAULT_DB_PATH, WEIBO_MEDIA_MAX_BYTES, WEIBO_MEDIA_ROOT
from .weibo_db import append_weibo_media, create_weibo_media, create_weibo_post, get_weibo_account, get_weibo_post, list_weibo_accounts
from .weibo_db import delete_weibo_media_item, delete_weibo_post, list_weibo_post_media, list_weibo_posts, set_weibo_media_order, update_weibo_account, update_weibo_post
from .weibo_models import WeiboAccount, WeiboMedia, WeiboPost
from .weibo_storage import InvalidWeiboMedia, live_fields, pair_uploads, delete_weibo_media, save_weibo_upload
from .importer import is_safe_url


router = APIRouter(prefix="/admin/weibo")
templates = Jinja2Templates(directory="app/templates")


def _db_path() -> str:
    return os.getenv("STAGE_DB_PATH", str(DEFAULT_DB_PATH))


def _media_root() -> Path:
    return Path(os.getenv("WEIBO_MEDIA_ROOT", str(WEIBO_MEDIA_ROOT)))


@router.get("", response_class=HTMLResponse)
def admin_weibo_page(request: Request):
    require_admin(request)
    return templates.TemplateResponse(request=request, name="admin_weibo.html", context={"accounts": list_weibo_accounts(_db_path())})


@router.post("/accounts", status_code=201)
def create_account(request: Request, slug: str = Form(""), display_name: str = Form(...), bio: str = Form(""), profile_url: str = Form("")):
    require_admin(request)
    slug = slug.strip().lower() or f"account-{secrets.token_hex(4)}"
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise HTTPException(status_code=422, detail="账号标识只能使用小写字母、数字和短横线")
    if not display_name.strip():
        raise HTTPException(status_code=422, detail="账号名称不能为空")
    profile_url = profile_url.strip()
    if profile_url and not is_safe_url(profile_url):
        raise HTTPException(status_code=422, detail="微博链接必须是 http 或 https 地址")
    if get_weibo_account(_db_path(), slug) is not None:
        raise HTTPException(status_code=409, detail="这个账号标识已存在")
    account = WeiboAccount(slug, display_name.strip(), bio.strip(), profile_url or None, None, None)
    from .weibo_db import create_weibo_account

    create_weibo_account(_db_path(), account)
    return {"slug": account.slug, "display_name": account.display_name, "bio": account.bio, "profile_url": account.profile_url}


@router.post("/posts", status_code=201)
async def create_post(request: Request, account_slug: str = Form(...), posted_at: str = Form(...), text_content: str = Form(""), media: list[UploadFile] = File(default=[]),
                      live_index: list[int] = Form(default=[]), live_video: list[UploadFile] = File(default=[]),
                      live_thumb: list[UploadFile] = File(default=[])):
    require_admin(request)
    if get_weibo_account(_db_path(), account_slug) is None:
        raise HTTPException(status_code=422, detail="微博账号不存在")
    try:
        normalized_time = datetime.fromisoformat(posted_at).replace(microsecond=0).isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="发布时间格式无效") from exc
    try:
        pairs = pair_uploads(media, live_index, live_video, live_thumb)
    except InvalidWeiboMedia as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    post_id = create_weibo_post(_db_path(), WeiboPost(None, account_slug, normalized_time, text_content.strip()))
    saved_media = []
    paths = []
    try:
        for sort_order, upload in enumerate(media):
            stored = await save_weibo_upload(upload, account_slug, post_id, _media_root(), WEIBO_MEDIA_MAX_BYTES, live=pairs.get(sort_order))
            paths.append(stored.relative_path)
            media_id = create_weibo_media(_db_path(), WeiboMedia(None, post_id, stored.kind, stored.relative_path, stored.mime_type, sort_order))
            saved_media.append({"id": media_id, "kind": stored.kind, "relative_path": stored.relative_path, **live_fields(stored.relative_path)})
    except Exception as exc:
        delete_weibo_post(_db_path(), post_id)
        for path in paths:
            delete_weibo_media(path, _media_root())
        detail = str(exc) if isinstance(exc, InvalidWeiboMedia) else "媒体上传失败，请检查文件后重试"
        raise HTTPException(status_code=422 if isinstance(exc, InvalidWeiboMedia) else 500, detail=detail) from exc
    return {"id": post_id, "account_slug": account_slug, "posted_at": normalized_time, "text_content": text_content.strip(), "media": saved_media}


def _post_payload(post: WeiboPost, media_by_post: dict[int, list[WeiboMedia]]) -> dict:
    return {
        "id": post.id,
        "account_slug": post.account_slug,
        "posted_at": post.posted_at,
        "text_content": post.text_content,
        "media": [
            {"id": item.id, "kind": item.kind, "relative_path": item.relative_path, "mime_type": item.mime_type, "sort_order": item.sort_order, **live_fields(item.relative_path)}
            for item in media_by_post.get(post.id or 0, [])
        ],
    }


@router.get("/posts")
def find_posts(request: Request, account_slug: str, before_date: str | None = None, exact_date: str | None = None, q: str | None = None):
    require_admin(request)
    if get_weibo_account(_db_path(), account_slug) is None:
        raise HTTPException(status_code=404, detail="微博账号不存在")
    try:
        page = list_weibo_posts(_db_path(), account_slug, page_size=100, before_date=before_date, exact_date=exact_date, query=q)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    media_by_post = list_weibo_post_media(_db_path(), [post.id for post in page.items if post.id is not None])
    return {"items": [_post_payload(post, media_by_post) for post in page.items]}


@router.post("/posts/{post_id}/media", status_code=201)
async def append_post_media(request: Request, post_id: int, media: list[UploadFile] = File(default=[]),
                      live_index: list[int] = Form(default=[]), live_video: list[UploadFile] = File(default=[]),
                      live_thumb: list[UploadFile] = File(default=[])):
    require_admin(request)
    post = get_weibo_post(_db_path(), post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="微博不存在")
    saved: list[WeiboMedia] = []
    try:
        pairs = pair_uploads(media, live_index, live_video, live_thumb)
        for index, upload in enumerate(media):
            stored = await save_weibo_upload(upload, post.account_slug, post_id, _media_root(), WEIBO_MEDIA_MAX_BYTES, live=pairs.get(index))
            saved.append(WeiboMedia(None, post_id, stored.kind, stored.relative_path, stored.mime_type, 0))
        appended_ids = append_weibo_media(_db_path(), post_id, saved)
        if len(appended_ids) != len(saved):
            raise RuntimeError("媒体保存失败")
    except (InvalidWeiboMedia, RuntimeError) as exc:
        for item in saved:
            delete_weibo_media(item.relative_path, _media_root())
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        for item in saved:
            delete_weibo_media(item.relative_path, _media_root())
        raise HTTPException(status_code=500, detail="媒体保存失败，请稍后重试") from exc
    media_by_post = list_weibo_post_media(_db_path(), [post_id])
    return _post_payload(post, media_by_post)


@router.put("/posts/{post_id}/media-order")
def reorder_post_media(request: Request, post_id: int, media_ids: list[int] = Body(embed=True)):
    require_admin(request)
    if get_weibo_post(_db_path(), post_id) is None:
        raise HTTPException(status_code=404, detail="微博不存在")
    if not set_weibo_media_order(_db_path(), post_id, media_ids):
        raise HTTPException(status_code=422, detail="媒体排序内容无效")
    return {"updated": True}


@router.put("/posts/{post_id}")
def edit_post(request: Request, post_id: int, posted_at: str = Form(...), text_content: str = Form("")):
    require_admin(request)
    try:
        normalized_time = datetime.fromisoformat(posted_at).replace(microsecond=0).isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="发布日期格式无效") from exc
    post = update_weibo_post(_db_path(), post_id, normalized_time, text_content.strip())
    if post is None:
        raise HTTPException(status_code=404, detail="微博不存在")
    media_by_post = list_weibo_post_media(_db_path(), [post_id])
    return _post_payload(post, media_by_post)


@router.put("/accounts/{account_slug}")
def update_account(request: Request, account_slug: str, display_name: str = Form(...), bio: str = Form(""), profile_url: str = Form("")):
    require_admin(request)
    existing = get_weibo_account(_db_path(), account_slug)
    if existing is None:
        raise HTTPException(status_code=404, detail="微博账号不存在")
    profile_url = profile_url.strip()
    if profile_url and not is_safe_url(profile_url):
        raise HTTPException(status_code=422, detail="微博链接必须是 http 或 https 地址")
    account = WeiboAccount(account_slug, display_name.strip(), bio.strip(), profile_url or None, existing.avatar_path, existing.cover_path)
    update_weibo_account(_db_path(), account)
    return {"slug": account.slug, "display_name": account.display_name, "bio": account.bio, "profile_url": account.profile_url}


@router.post("/accounts/{account_slug}/profile-media")
async def upload_profile_media(request: Request, account_slug: str, avatar: UploadFile | None = File(default=None), cover: UploadFile | None = File(default=None)):
    require_admin(request)
    account = get_weibo_account(_db_path(), account_slug)
    if account is None:
        raise HTTPException(status_code=404, detail="微博账号不存在")
    try:
        avatar_path = account.avatar_path
        cover_path = account.cover_path
        if avatar:
            avatar_path = (await save_weibo_upload(avatar, account_slug, 0, _media_root(), WEIBO_MEDIA_MAX_BYTES)).relative_path
        if cover:
            cover_path = (await save_weibo_upload(cover, account_slug, 0, _media_root(), WEIBO_MEDIA_MAX_BYTES)).relative_path
    except InvalidWeiboMedia as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    updated = WeiboAccount(account.slug, account.display_name, account.bio, account.profile_url, avatar_path, cover_path)
    update_weibo_account(_db_path(), updated)
    return {"avatar_path": avatar_path, "cover_path": cover_path}


@router.delete("/posts/{post_id}")
def remove_post(request: Request, post_id: int):
    require_admin(request)
    paths = delete_weibo_post(_db_path(), post_id)
    if paths is None:
        raise HTTPException(status_code=404, detail="微博不存在")
    for relative_path in paths:
        delete_weibo_media(relative_path, _media_root())
    return {"deleted": True}


@router.delete("/media/{media_id}")
def remove_media(request: Request, media_id: int):
    require_admin(request)
    relative_path = delete_weibo_media_item(_db_path(), media_id)
    if relative_path is None:
        raise HTTPException(status_code=404, detail="媒体不存在")
    delete_weibo_media(relative_path, _media_root())
    return {"deleted": True}
