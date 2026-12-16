import os
import re
import tempfile
import time
from datetime import datetime

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from .auth import require_admin, verify_admin, cloudbase_auth_enabled, cloudbase_auth_request
from .config import DEFAULT_DB_PATH
from .db import create_stage_record, delete_stage_record, get_stage_record, insert_stage_record_before, move_stage_record, next_display_order, update_stage_record
from .importer import import_workbook, is_safe_url
from .message_importer import import_jsonl
from .models import StageRecord
from .routes_admin_message_avatars import router as message_avatar_router
from . import workbooks
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool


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
    return templates.TemplateResponse(request=request, name="admin_login.html", context={"error": None, "cloudbase_auth": cloudbase_auth_enabled(), "code_sent": False})


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    if cloudbase_auth_enabled():
        raise HTTPException(status_code=404, detail="请使用邮箱验证码登录")
    if not verify_admin(username, password):
        raise HTTPException(status_code=401, detail="账号或密码错误")
    request.session["is_admin"] = True
    return RedirectResponse("/admin", status_code=303)


@router.post("/login/send-code", response_class=HTMLResponse)
def send_admin_code(request: Request, email: str = Form(...)):
    allowed_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    if not cloudbase_auth_enabled() or not allowed_email:
        raise HTTPException(status_code=503, detail="管理员邮箱尚未配置")
    if email.strip().lower() != allowed_email:
        raise HTTPException(status_code=403, detail="该邮箱没有后台权限")
    data = cloudbase_auth_request("/auth/v1/verification", {"target": "ANY", "email": allowed_email})
    verification_id = data.get("verification_id")
    if not verification_id:
        raise HTTPException(status_code=502, detail="发送验证码失败")
    request.session["admin_verification_id"] = verification_id
    request.session["admin_verification_email"] = allowed_email
    request.session["admin_verification_is_user"] = data.get("is_user")
    return templates.TemplateResponse(request=request, name="admin_login.html", context={"error": None, "cloudbase_auth": True, "code_sent": True, "email": allowed_email})


@router.post("/login/verify-code")
def verify_admin_code(request: Request, code: str = Form(...)):
    verification_id = request.session.get("admin_verification_id")
    email = request.session.get("admin_verification_email")
    allowed_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    if not cloudbase_auth_enabled() or not verification_id or not email or email != allowed_email:
        raise HTTPException(status_code=401, detail="请先发送验证码")
    verified = cloudbase_auth_request(
        "/auth/v1/verification/verify",
        {"verification_id": verification_id, "verification_code": code.strip()},
    )
    token = verified.get("verification_token")
    if not token:
        raise HTTPException(status_code=401, detail="验证码无效")
    if request.session.get("admin_verification_is_user") is False:
        login_data = cloudbase_auth_request("/auth/v1/signup", {"email": email, "verification_token": token})
    else:
        try:
            login_data = cloudbase_auth_request("/auth/v1/signin", {"verification_token": token})
        except HTTPException:
            if request.session.get("admin_verification_is_user") is True:
                raise
            login_data = cloudbase_auth_request("/auth/v1/signup", {"email": email, "verification_token": token})
    access_token = login_data.get("access_token")
    if not access_token:
        raise HTTPException(status_code=502, detail="登录失败")
    profile = cloudbase_auth_request("/auth/v1/user/me", access_token=access_token)
    if profile.get("email", "").lower() != allowed_email:
        raise HTTPException(status_code=403, detail="该账号没有后台权限")
    request.session.clear()
    request.session["cloudbase_admin_email"] = allowed_email
    request.session["cloudbase_admin_sub"] = profile.get("sub") or login_data.get("sub")
    request.session["cloudbase_admin_expires"] = time.time() + min(int(login_data.get("expires_in", 7200)), 7200)
    return RedirectResponse("/admin", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@router.get("", response_class=HTMLResponse)
def admin_page(request: Request):
    require_admin(request)
    return templates.TemplateResponse(request=request, name="admin.html", context={})


@router.get("/workbooks/{slot}")
def download_workbook(request: Request, slot: str):
    require_admin(request)
    try:
        saved = workbooks.download(DB_PATH, slot)
    except Exception:
        raise HTTPException(503, "暂时无法读取备份，请稍后重试") from None
    if not saved:
        raise HTTPException(404, "尚无此版本的 Excel 备份")
    suffix, content = saved
    return Response(content, media_type="application/octet-stream", headers={
        "Cache-Control":"private, no-store",
        "Content-Disposition":f'attachment; filename="{slot}{suffix}"',
    })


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
        report = await run_in_threadpool(import_workbook, temporary_path, DB_PATH)
    except workbooks.BackupError as exc:
        return JSONResponse({"errors":[str(exc)]}, status_code=503)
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
        report = await run_in_threadpool(import_jsonl, temporary_path, DB_PATH)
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
