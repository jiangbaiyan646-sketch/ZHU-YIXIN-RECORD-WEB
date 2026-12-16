import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request
from starlette.middleware.sessions import SessionMiddleware

from .config import DEFAULT_DB_PATH, get_session_settings
from .db import init_db
from .routes_public import public_records
from .routes_weibo import router as weibo_router
from .config import WEIBO_MEDIA_ROOT, CHRONICLE_MEDIA_ROOT
from .routes_admin import router as admin_router
from .routes_admin_weibo import router as admin_weibo_router
from .routes_messages import avatar_payload, media_download_response, public_media_page_payload, public_media_payload, public_message_page_payload
from .routes_chronicle import router as chronicle_router
from .routes_quiz import router as quiz_router
from .routes_quiz import DB_PATH as QUIZ_DB_PATH
from .routes_admin_quiz import router as admin_quiz_router
from .routes_admin_quiz import MEDIA_ROOT as QUIZ_MEDIA_ROOT
from .quiz_db import init_quiz_db
from . import cloudbase_storage


PROJECT_ROOT = Path(__file__).resolve().parent
DB_PATH = os.getenv("STAGE_DB_PATH", str(DEFAULT_DB_PATH))
init_db(DB_PATH)
init_quiz_db(QUIZ_DB_PATH)

session_secret, session_https_only = get_session_settings()
app = FastAPI(title="朱怡欣舞台合集")
if os.getenv("PUBLIC_ARCHIVE") == "1":
    from .public_archive import ArchiveMiddleware
    from . import private_cos
    if not private_cos.enabled() or not os.getenv("CLOUDBASE_ENV_ID"):
        raise RuntimeError("公开归档需配置独立 COS 和 CloudBase 环境")
    app.add_middleware(ArchiveMiddleware, root=PROJECT_ROOT / "public_export")
app.add_middleware(SessionMiddleware, secret_key=session_secret, https_only=session_https_only)
app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "static"), name="static")
if cloudbase_storage.enabled():
    @app.get("/uploads/{relative_path:path}")
    def cloud_quiz_media(relative_path: str):
        return RedirectResponse(cloudbase_storage.object_url("quiz-media/" + relative_path), status_code=302)

    @app.get("/weibo-media/{relative_path:path}")
    def cloud_weibo_media(relative_path: str):
        return RedirectResponse(cloudbase_storage.object_url("weibo-media/" + relative_path), status_code=302)

    @app.get("/chronicle-media/{relative_path:path}")
    def cloud_chronicle_media(relative_path: str):
        return RedirectResponse(cloudbase_storage.object_url("chronicle-media/" + relative_path), status_code=302)
else:
    QUIZ_MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=QUIZ_MEDIA_ROOT), name="quiz-media")
    WEIBO_MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    app.mount("/weibo-media", StaticFiles(directory=WEIBO_MEDIA_ROOT), name="weibo-media")
    CHRONICLE_MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    app.mount("/chronicle-media", StaticFiles(directory=CHRONICLE_MEDIA_ROOT), name="chronicle-media")
templates = Jinja2Templates(directory=PROJECT_ROOT / "templates")
app.include_router(admin_router)
app.include_router(admin_quiz_router)
app.include_router(admin_weibo_router)
app.include_router(weibo_router)
app.include_router(chronicle_router)
app.include_router(quiz_router)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request=request, name="home.html", context={"creator_name": "网站制作者"})


@app.get("/stages", response_class=HTMLResponse)
def stages_page(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={"creator_name": "网站制作者"})


@app.get("/messages", response_class=HTMLResponse)
def messages_page(request: Request):
    return templates.TemplateResponse(request=request, name="messages.html", context={"room_id": "1279521", "room_name": "大房间"})


@app.get("/api/stages")
def stages():
    return JSONResponse(public_records(DB_PATH))


@app.get("/api/messages")
def messages(room_id: str = "1279521", start_date: str | None = None, end_date: str | None = None, q: str | None = None, order: str = "desc", page: int = 1, page_size: int = 100, around: str | None = None):
    try:
        payload = public_message_page_payload(DB_PATH, room_id, start_date=start_date, end_date=end_date, query=q, order=order, page=page, page_size=page_size, around=around)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload is None:
        raise HTTPException(status_code=404, detail="该消息已不在当前归档中")
    return JSONResponse(payload)


@app.get("/api/messages/media")
def message_media(room_id: str = "1279521", start_date: str | None = None, end_date: str | None = None, order: str = "desc", page: int | None = None, page_size: int = 100):
    if page is None:
        return JSONResponse(public_media_payload(DB_PATH, room_id))
    try:
        payload = public_media_page_payload(DB_PATH, room_id, start_date=start_date, end_date=end_date, order=order, page=page, page_size=page_size)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse(payload)


@app.get("/api/messages/media/{media_id}/download")
def download_message_media(media_id: int):
    response = media_download_response(DB_PATH, media_id)
    if response is None:
        raise HTTPException(status_code=404, detail="该视频暂时无法下载")
    return response


@app.get("/api/messages/avatar/{message_id}")
def message_avatar(message_id: int):
    try:
        payload = avatar_payload(DB_PATH, message_id)
    except Exception:
        payload = None
    if payload is None:
        raise HTTPException(status_code=404, detail="头像暂时无法加载")
    content, media_type = payload
    return Response(content=content, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})
