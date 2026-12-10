import os
import re
import tempfile
from datetime import datetime

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from .auth import require_admin, verify_admin
from .config import DEFAULT_DB_PATH
from .db import create_stage_record, delete_stage_record, get_stage_record, insert_stage_record_before, move_stage_record, next_display_order, update_stage_record
from .importer import import_workbook, is_safe_url
from .message_importer import import_jsonl
from .models import StageRecord
from .routes_admin_message_avatars import router as message_avatar_router


DB_PATH = os.getenv("STAGE_DB_PATH", str(DEFAULT_DB_PATH))
router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="app/templates")


class StagePayload(BaseModel):
    date: str
    team: str
    show_name: str
    song_name: str = ""
    notes: str = ""
    primary_url: str | None = None


def _record_from_payload(payload: StagePayload, order: int = 0) -> StageRecord:
    date_text = payload.date.strip()
    compact_date = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", date_text)
    if compact_date:
        date_text = f"{compact_date.group(1)}-{compact_date.group(2)}-{compact_date.group(3)}"
    try:
        normalized_date = datetime.strptime(date_text, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="日期必须是 YYYY-MM-DD") from exc
    if not all([payload.team.strip(), payload.show_name.strip()]):
        raise HTTPException(status_code=422, detail="队伍和公演名称不能为空")
    if payload.primary_url and not is_safe_url(payload.primary_url):
        raise HTTPException(status_code=422, detail="链接必须是 http 或 https 地址")
    return StageRecord(normalized_date, payload.team.strip(), payload.show_name.strip(), payload.song_name.strip(), payload.notes.strip(), payload.primary_url, order)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="admin_login.html", context={"error": None})


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    if not verify_admin(username, password):
        raise HTTPException(status_code=401, detail="账号或密码错误")
    request.session["is_admin"] = True
    return RedirectResponse("/admin", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@router.get("", response_class=HTMLResponse)
def admin_page(request: Request):
    require_admin(request)
    return templates.TemplateResponse(request=request, name="admin.html", context={})


@router.post("/import")
async def import_stages(request: Request, file: UploadFile = File(...)):
    require_admin(request)
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in {".xls", ".xlsx"}:
        raise HTTPException(status_code=422, detail="只支持 .xls 或 .xlsx 文件")
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="文件不能超过 10MB")
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
            temporary.write(content)
            temporary_path = temporary.name
        report = import_workbook(temporary_path, DB_PATH)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)
    status_code = 200 if not report.errors else 422
    return JSONResponse({"imported_count": report.imported_count, "skipped_blank_rows": report.skipped_blank_rows, "errors": report.errors}, status_code=status_code)


@router.post("/message-import")
async def import_messages(request: Request, file: UploadFile = File(...)):
    require_admin(request)
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix != ".jsonl":
        raise HTTPException(status_code=422, detail="只支持 .jsonl 文件")
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="消息文件不能超过 50MB")
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
            temporary.write(content)
            temporary_path = temporary.name
        report = import_jsonl(temporary_path, DB_PATH)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)
    payload = {
        "imported_count": report.imported_count,
        "added_count": report.added_count,
        "updated_count": report.updated_count,
        "skipped_existing_count": report.skipped_existing_count,
        "skipped_non_member_count": report.skipped_non_member_count,
        "media_count": report.media_count,
        "skipped_blank_lines": report.skipped_blank_lines,
        "errors": [{"line": item.line, "message": item.message} for item in report.errors],
    }
    return JSONResponse(payload, status_code=200 if not report.errors else 422)


@router.post("/stages", status_code=201)
def create_stage(request: Request, payload: StagePayload, before_id: int | None = None):
    require_admin(request)
    record = _record_from_payload(payload, next_display_order(DB_PATH))
    if before_id is None:
        record_id = create_stage_record(DB_PATH, record)
    else:
        record_id = insert_stage_record_before(DB_PATH, record, before_id)
    saved = get_stage_record(DB_PATH, record_id)
    return {**payload.model_dump(), "date": saved.event_date, "id": record_id, "display_order": saved.display_order}


@router.put("/stages/{record_id}")
def update_stage(request: Request, record_id: int, payload: StagePayload):
    require_admin(request)
    existing = get_stage_record(DB_PATH, record_id)
    if not existing:
        raise HTTPException(status_code=404, detail="舞台记录不存在")
    record = _record_from_payload(payload, existing.display_order)
    update_stage_record(DB_PATH, record_id, record)
    return {**payload.model_dump(), "id": record_id, "display_order": existing.display_order}


@router.delete("/stages/{record_id}")
def delete_stage(request: Request, record_id: int):
    require_admin(request)
    if not delete_stage_record(DB_PATH, record_id):
        raise HTTPException(status_code=404, detail="舞台记录不存在")
    return {"deleted": True}


@router.post("/stages/{record_id}/move")
def move_stage(request: Request, record_id: int, direction: int):
    require_admin(request)
    if direction not in (-1, 1) or not move_stage_record(DB_PATH, record_id, direction):
        raise HTTPException(status_code=400, detail="无法调整舞台顺序")
    return {"moved": True}


router.include_router(message_avatar_router)
