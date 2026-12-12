import os
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from . import cloudbase_storage
from fastapi.templating import Jinja2Templates

from .auth import require_admin
from .config import DEFAULT_DB_PATH, PROJECT_ROOT, ZHU_YIXIN_EXPORT_SENDER_ID
from .message_avatar_db import (
    AvatarRuleConflict,
    create_message_avatar_rule,
    delete_message_avatar_rule,
    get_message_avatar_rule,
    list_message_avatar_rules,
    message_avatar_path_is_referenced,
    update_message_avatar_rule,
)
from .message_avatar_models import MessageAvatarRule
from .message_avatar_storage import (
    InvalidMessageAvatar,
    delete_message_avatar_file,
    message_avatar_file_path,
    public_message_avatar_url,
    save_message_avatar_upload,
)


router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _db_path() -> str:
    return os.getenv("STAGE_DB_PATH", str(DEFAULT_DB_PATH))


def _media_root() -> Path:
    return Path(os.getenv("MESSAGE_AVATAR_MEDIA_ROOT", str(PROJECT_ROOT / "data" / "message-avatar-media")))


def _payload(rule: MessageAvatarRule) -> dict:
    return {
        "id": rule.id,
        "start_at": rule.start_at,
        "end_at": rule.end_at,
        "relative_path": rule.relative_path,
        "image_url": public_message_avatar_url(rule.relative_path),
        "original_filename": rule.original_filename,
    }


def _rule(start_at: str, end_at: str, relative_path: str, original_filename: str, rule_id: int | None = None) -> MessageAvatarRule:
    return MessageAvatarRule(rule_id, ZHU_YIXIN_EXPORT_SENDER_ID, start_at, end_at or None, relative_path, original_filename, None, None)


@router.get("/message-avatars", response_class=HTMLResponse)
def avatar_management_page(request: Request):
    require_admin(request)
    return templates.TemplateResponse(request=request, name="admin_message_avatars.html", context={})


@router.get("/message-avatars/rules")
def avatar_rules(request: Request):
    require_admin(request)
    return {"items": [_payload(rule) for rule in list_message_avatar_rules(_db_path(), ZHU_YIXIN_EXPORT_SENDER_ID)]}


@router.post("/message-avatars/rules", status_code=201)
async def create_avatar_rule(request: Request, start_at: str = Form(...), end_at: str = Form(""), image: UploadFile = File(...)):
    require_admin(request)
    try:
        stored = await save_message_avatar_upload(image, _media_root())
        try:
            rule_id = create_message_avatar_rule(_db_path(), _rule(start_at, end_at, stored.relative_path, image.filename or "头像图片"))
        except Exception:
            delete_message_avatar_file(stored.relative_path, _media_root())
            raise
    except (InvalidMessageAvatar, AvatarRuleConflict) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    saved = get_message_avatar_rule(_db_path(), rule_id)
    return _payload(saved)


@router.put("/message-avatars/rules/{rule_id}")
async def edit_avatar_rule(request: Request, rule_id: int, start_at: str = Form(...), end_at: str = Form(""), image: UploadFile | None = File(default=None)):
    require_admin(request)
    existing = get_message_avatar_rule(_db_path(), rule_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="头像规则不存在")
    stored = None
    try:
        if image and image.filename:
            stored = await save_message_avatar_upload(image, _media_root())
        updated = update_message_avatar_rule(
            _db_path(), rule_id,
            _rule(start_at, end_at, stored.relative_path if stored else existing.relative_path, image.filename if stored else existing.original_filename, rule_id),
        )
    except (InvalidMessageAvatar, AvatarRuleConflict) as exc:
        if stored:
            delete_message_avatar_file(stored.relative_path, _media_root())
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="头像规则不存在")
    if stored and existing.relative_path != stored.relative_path and not message_avatar_path_is_referenced(_db_path(), existing.relative_path):
        delete_message_avatar_file(existing.relative_path, _media_root())
    return _payload(updated)


@router.delete("/message-avatars/rules/{rule_id}")
def remove_avatar_rule(request: Request, rule_id: int):
    require_admin(request)
    deleted = delete_message_avatar_rule(_db_path(), rule_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="头像规则不存在")
    if not message_avatar_path_is_referenced(_db_path(), deleted.relative_path):
        delete_message_avatar_file(deleted.relative_path, _media_root())
    return {"deleted": True}


@router.get("/message-avatar-media/{relative_path:path}")
def public_avatar_media(relative_path: str):
    if cloudbase_storage.enabled():
        try:
            return RedirectResponse(cloudbase_storage.object_url("message-avatar-media/" + relative_path), status_code=302)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="头像图片不存在") from exc
    try:
        path = message_avatar_file_path(relative_path, _media_root())
    except InvalidMessageAvatar as exc:
        raise HTTPException(status_code=404, detail="头像图片不存在") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="头像图片不存在")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})

