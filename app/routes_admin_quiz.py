"""Exam administration behind the site's existing admin session."""

import os
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .auth import require_admin
from .config import PROJECT_ROOT
from . import quiz_db
from . import cloudbase_storage
from .routes_quiz import DB_PATH


MEDIA_ROOT = Path(os.getenv("QUIZ_MEDIA_ROOT", str(PROJECT_ROOT / "data" / "quiz-media")))
router = APIRouter(prefix="/admin/exams")
templates = Jinja2Templates(directory="app/templates")

MEDIA_TYPES = {
    "image/jpeg": ("image", ".jpg", 10 * 1024 * 1024),
    "image/png": ("image", ".png", 10 * 1024 * 1024),
    "image/webp": ("image", ".webp", 10 * 1024 * 1024),
    "image/gif": ("image", ".gif", 10 * 1024 * 1024),
    "audio/mpeg": ("audio", ".mp3", 25 * 1024 * 1024),
    "audio/mp4": ("audio", ".m4a", 25 * 1024 * 1024),
    "audio/wav": ("audio", ".wav", 25 * 1024 * 1024),
    "audio/ogg": ("audio", ".ogg", 25 * 1024 * 1024),
    "video/mp4": ("video", ".mp4", 100 * 1024 * 1024),
    "video/webm": ("video", ".webm", 100 * 1024 * 1024),
}


def _practice(practice_id):
    result = quiz_db.get_practice_by_id(DB_PATH, practice_id)
    if not result:
        raise HTTPException(404, "问卷不存在")
    return result


def _question(practice_id, question_id):
    result = quiz_db.get_question(DB_PATH, practice_id, question_id)
    if not result:
        raise HTTPException(404, "题目不存在")
    return result


def _save(operation):
    try:
        return operation()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except quiz_db.sqlite3.IntegrityError as exc:
        raise HTTPException(409, "链接标识已被使用") from exc


def _remove_local_media(url):
    if not url or not url.startswith("/uploads/"):
        return
    filename = url.removeprefix("/uploads/")
    if filename != Path(filename).name:
        return
    if cloudbase_storage.enabled():
        cloudbase_storage.delete_object("quiz-media/" + filename)
        return
    path = MEDIA_ROOT / filename
    if path.is_file():
        path.unlink()


@router.get("", response_class=HTMLResponse)
def exams_page(request: Request):
    require_admin(request)
    return templates.TemplateResponse(request=request, name="admin_exams.html", context={"practices": quiz_db.list_practices(DB_PATH)})


@router.post("", status_code=201)
async def create_exam(request: Request):
    require_admin(request)
    data = await request.json()
    practice_id = _save(lambda: quiz_db.save_practice(DB_PATH, data))
    return {"id": practice_id}


@router.get("/attempts", response_class=HTMLResponse)
def attempts_page(request: Request, page: int = 1):
    require_admin(request)
    page = max(1, page)
    summaries = quiz_db.list_attempts(DB_PATH, limit=100, offset=(page - 1) * 100)
    attempts = [quiz_db.get_attempt(DB_PATH, row["id"]) for row in summaries]
    return templates.TemplateResponse(request=request, name="admin_exam_attempts.html", context={"attempts": attempts, "page": page, "has_next": len(summaries) == 100})


@router.get("/{practice_id}", response_class=HTMLResponse)
def edit_page(request: Request, practice_id: str):
    require_admin(request)
    return templates.TemplateResponse(request=request, name="admin_exam_edit.html", context={"practice": _practice(practice_id)})


@router.get("/{practice_id}/data")
def exam_data(request: Request, practice_id: str):
    require_admin(request)
    return _practice(practice_id)


@router.patch("/{practice_id}")
async def update_exam(request: Request, practice_id: str):
    require_admin(request)
    old = _practice(practice_id)
    data = await request.json()
    merged = {**old, **old["copy"], **data, "id": practice_id}
    _save(lambda: quiz_db.save_practice(DB_PATH, merged))
    return _practice(practice_id)


@router.post("/{practice_id}/questions", status_code=201)
async def create_question(request: Request, practice_id: str):
    require_admin(request)
    _practice(practice_id)
    data = await request.json()
    question_id = _save(lambda: quiz_db.save_question(DB_PATH, practice_id, data))
    return _question(practice_id, question_id)


@router.patch("/{practice_id}/questions/{question_id}")
async def update_question(request: Request, practice_id: str, question_id: str):
    require_admin(request)
    old = _question(practice_id, question_id)
    data = await request.json()
    merged = {**old, **data, "id": question_id}
    _save(lambda: quiz_db.save_question(DB_PATH, practice_id, merged))
    return _question(practice_id, question_id)


@router.delete("/{practice_id}/questions/{question_id}")
def delete_question(request: Request, practice_id: str, question_id: str):
    require_admin(request)
    old = _question(practice_id, question_id)
    _save(lambda: quiz_db.delete_question(DB_PATH, practice_id, question_id))
    for field in ("media", "explanationMedia"):
        _remove_local_media((old.get(field) or {}).get("url"))
    return {"ok": True}


@router.post("/{practice_id}/questions/{question_id}/media", status_code=201)
async def upload_media(request: Request, practice_id: str, question_id: str, placement: str = Form(...), altText: str = Form(""), file: UploadFile = File(...)):
    require_admin(request)
    _question(practice_id, question_id)
    if placement not in {"prompt", "explanation"}:
        raise HTTPException(422, "媒体位置无效")
    spec = MEDIA_TYPES.get(file.content_type or "")
    if not spec or (placement == "explanation" and spec[0] != "image"):
        raise HTTPException(422, "文件格式不支持")
    kind, suffix, limit = spec
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(422, "文件过大")
    if not content:
        raise HTTPException(422, "文件不能为空")
    filename = f"{uuid4()}{suffix}"
    path = MEDIA_ROOT / filename
    if cloudbase_storage.enabled():
        cloudbase_storage.upload_bytes("quiz-media/" + filename, content, file.content_type or "application/octet-stream")
    else:
        MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    url = f"/uploads/{filename}"
    try:
        old_url = _save(lambda: quiz_db.replace_media(DB_PATH, practice_id, question_id, placement, kind, url, altText))
    except Exception:
        _remove_local_media(url)
        raise
    _remove_local_media(old_url)
    return {"kind": kind, "url": url, "altText": altText}


@router.delete("/{practice_id}/questions/{question_id}/media")
def delete_media(request: Request, practice_id: str, question_id: str, placement: str):
    require_admin(request)
    _question(practice_id, question_id)
    if placement not in {"prompt", "explanation"}:
        raise HTTPException(422, "媒体位置无效")
    old_url = quiz_db.remove_media(DB_PATH, practice_id, question_id, placement)
    _remove_local_media(old_url)
    return {"ok": True}

