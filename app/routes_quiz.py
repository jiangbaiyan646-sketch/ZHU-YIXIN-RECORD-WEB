"""Public pages and server-side API for the pig exam."""

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .config import PROJECT_ROOT
from . import quiz_db, quiz_logic


DB_PATH = Path(os.getenv("QUIZ_DB_PATH", str(PROJECT_ROOT / "data" / "quiz.sqlite")))
router = APIRouter()
templates = Jinja2Templates(directory=PROJECT_ROOT / "app" / "templates")


@router.get("/exam", response_class=HTMLResponse)
def exam_index(request: Request):
    return templates.TemplateResponse(request=request, name="exam_index.html", context={"practices": quiz_db.list_practices(DB_PATH, published_only=True)})


@router.get("/exam/{slug}", response_class=HTMLResponse)
def exam_practice(request: Request, slug: str):
    practice = quiz_db.get_practice(DB_PATH, slug, published_only=True)
    if not practice:
        raise HTTPException(status_code=404, detail="问卷不存在或尚未发布")
    return templates.TemplateResponse(request=request, name="exam_practice.html", context={"practice": practice})


@router.get("/api/exam/{slug}")
def public_practice(slug: str):
    practice = quiz_db.get_practice(DB_PATH, slug, published_only=True)
    if not practice:
        raise HTTPException(status_code=404, detail="问卷不存在或尚未发布")
    return practice


@router.post("/api/exam/{slug}/start")
def start_attempt(slug: str):
    practice = quiz_db.get_practice(DB_PATH, slug, published_only=True)
    if not practice or not practice["questions"]:
        raise HTTPException(status_code=404, detail="问卷不存在或尚未发布")
    token = quiz_logic.create_attempt_token(practice)
    payload = quiz_logic.verify_attempt_token(token, practice)
    return {"token": token, "startedAt": payload["started"]}


@router.post("/api/exam/{slug}/questions/{question_id}/grade")
async def grade_question(request: Request, slug: str, question_id: str):
    practice = quiz_db.get_practice(DB_PATH, slug, published_only=True, include_answers=True)
    if not practice:
        raise HTTPException(status_code=404, detail="问卷不存在或尚未发布")
    question = next((item for item in practice["questions"] if item["id"] == question_id), None)
    if not question:
        raise HTTPException(status_code=404, detail="题目不存在")
    body = await request.json()
    try:
        quiz_logic.verify_attempt_token(body.get("token"), practice)
        answer = body.get("answer")
        if not quiz_logic.valid_answer(question, answer):
            raise ValueError("请填写有效答案")
        return quiz_logic.grade_answer(question, answer)
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/exam/{slug}/complete")
async def complete_attempt(request: Request, slug: str):
    if int(request.headers.get("content-length", "0") or "0") > 256 * 1024:
        raise HTTPException(status_code=413, detail="提交内容过大")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="答题数据格式不正确")
    try:
        address = quiz_logic.client_ip(request.headers, request.client.host if request.client else "")
        return quiz_logic.complete_attempt(DB_PATH, slug, body.get("token"), body.get("answers"), address)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
