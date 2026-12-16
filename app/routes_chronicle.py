import os
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .auth import require_admin
from .chronicle_db import *
from .chronicle_models import ChronicleAlbum, ChronicleEvent, ChronicleImage
from .chronicle_storage import InvalidChronicleImage, delete_chronicle_image, save_chronicle_upload
from .config import CHRONICLE_MEDIA_MAX_BYTES, CHRONICLE_MEDIA_ROOT, DEFAULT_DB_PATH


router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _db_path() -> str:
    return os.getenv("STAGE_DB_PATH", str(DEFAULT_DB_PATH))

def _media_root() -> Path: return Path(os.getenv("CHRONICLE_MEDIA_ROOT", str(CHRONICLE_MEDIA_ROOT)))
def _event(event_date: str, title: str, description: str) -> ChronicleEvent:
    try: normalized = date.fromisoformat(event_date).isoformat()
    except ValueError as exc: raise HTTPException(422, "日期必须是 YYYY-MM-DD") from exc
    if not title.strip(): raise HTTPException(422, "标题不能为空")
    return ChronicleEvent(None, normalized, title.strip(), description.strip())
def _album_payload(album, images=None):
    if images is None:
        images = list_album_images(_db_path(), album.id)
    return {"id":album.id,"title":album.title,"month":album.archive_month,"cover_image_id":album.cover_image_id,"images":[{"id":i.id,"url":"/chronicle-media/"+i.relative_path,"sort_order":i.sort_order} for i in images]}


@router.get("/chronicle", response_class=HTMLResponse)
def chronicle_page(request: Request):
    return templates.TemplateResponse(request=request, name="chronicle.html", context={})


@router.get("/chronicle/photos", response_class=HTMLResponse)
def chronicle_photos_page(request: Request):
    return templates.TemplateResponse(request=request, name="chronicle_photos.html", context={})


@router.get("/api/chronicle/events")
def chronicle_events():
    return [{"id": event.id, "date": event.event_date, "title": event.title, "description": event.description} for event in list_public_events(_db_path())]

@router.get("/api/chronicle/albums")
def chronicle_albums():
    albums = list_public_albums(_db_path())
    images = public_album_images(_db_path())
    return [_album_payload(album, images.get(album.id, [])) for album in albums]

@router.get("/api/chronicle/albums/{album_id}")
def chronicle_album(album_id: int):
    album = get_album(_db_path(), album_id)
    if not album or not album.cover_image_id: raise HTTPException(404, "图集不存在")
    return _album_payload(album)


@router.get("/admin/chronicle", response_class=HTMLResponse)
def admin_chronicle_page(request: Request):
    require_admin(request)
    return templates.TemplateResponse(request=request, name="admin_chronicle.html", context={})

@router.get("/admin/chronicle/data")
def admin_data(request: Request):
    require_admin(request)
    return {"events":[{"id":e.id,"date":e.event_date,"title":e.title,"description":e.description} for e in list_public_events(_db_path())],"albums":[_album_payload(a) for a in list_albums(_db_path())]}

@router.post("/admin/chronicle/events")
def add_event(request: Request, event_date: str = Form(...), title: str = Form(...), description: str = Form("")):
    require_admin(request); event = _event(event_date,title,description); event_id=create_event(_db_path(),event); return {"id":event_id}
@router.put("/admin/chronicle/events/{event_id}")
def edit_event(request: Request,event_id:int,event_date:str=Form(...),title:str=Form(...),description:str=Form("")):
    require_admin(request)
    if not update_event(_db_path(),event_id,_event(event_date,title,description)): raise HTTPException(404,"事件不存在")
    return {"updated":True}
@router.delete("/admin/chronicle/events/{event_id}")
def remove_event(request: Request,event_id:int):
    require_admin(request)
    if not delete_event(_db_path(),event_id): raise HTTPException(404,"事件不存在")
    return {"deleted":True}

@router.post("/admin/chronicle/albums")
async def add_album(request:Request,title:str=Form(...),archive_month:str=Form(...),images:list[UploadFile]=File(...)):
    require_admin(request)
    if len(archive_month)!=7 or archive_month[4]!="-": raise HTTPException(422,"年月必须是 YYYY-MM")
    if not title.strip() or not images: raise HTTPException(422,"图集名称和至少一张图片不能为空")
    album_id=create_album(_db_path(),ChronicleAlbum(None,title.strip(),archive_month,None)); saved=[]
    try:
        for order,upload in enumerate(images):
            item=await save_chronicle_upload(upload,album_id,_media_root(),CHRONICLE_MEDIA_MAX_BYTES); saved.append(item); add_album_images(_db_path(),album_id,[ChronicleImage(None,album_id,item.relative_path,item.mime_type,order)])
    except InvalidChronicleImage as exc:
        delete_album(_db_path(),album_id)
        for item in saved: delete_chronicle_image(item.relative_path,_media_root())
        raise HTTPException(422,str(exc)) from exc
    return _album_payload(get_album(_db_path(),album_id))

@router.post("/admin/chronicle/albums/{album_id}/images")
async def append_images(request:Request,album_id:int,images:list[UploadFile]=File(...)):
    require_admin(request)
    if not get_album(_db_path(),album_id): raise HTTPException(404,"图集不存在")
    start=len(list_album_images(_db_path(),album_id)); saved=[]
    try:
        for offset,upload in enumerate(images):
            item=await save_chronicle_upload(upload,album_id,_media_root(),CHRONICLE_MEDIA_MAX_BYTES); saved.append(item); add_album_images(_db_path(),album_id,[ChronicleImage(None,album_id,item.relative_path,item.mime_type,start+offset)])
    except InvalidChronicleImage as exc: raise HTTPException(422,str(exc)) from exc
    return _album_payload(get_album(_db_path(),album_id))

@router.put("/admin/chronicle/albums/{album_id}/cover")
def cover(request:Request,album_id:int,image_id:int=Body(embed=True)):
    require_admin(request)
    if not set_album_cover(_db_path(),album_id,image_id): raise HTTPException(422,"封面图片无效")
    return {"updated":True}
@router.put("/admin/chronicle/albums/{album_id}/image-order")
def image_order(request:Request,album_id:int,image_ids:list[int]=Body(embed=True)):
    require_admin(request)
    if not set_album_image_order(_db_path(),album_id,image_ids): raise HTTPException(422,"排序内容无效")
    return {"updated":True}
@router.delete("/admin/chronicle/images/{image_id}")
def remove_image(request:Request,image_id:int):
    require_admin(request); path=delete_album_image(_db_path(),image_id)
    if path is None: raise HTTPException(404,"图片不存在")
    delete_chronicle_image(path,_media_root()); return {"deleted":True}
@router.delete("/admin/chronicle/albums/{album_id}")
def remove_album(request:Request,album_id:int):
    require_admin(request); paths=delete_album(_db_path(),album_id)
    if paths is None: raise HTTPException(404,"图集不存在")
    for path in paths: delete_chronicle_image(path,_media_root())
    return {"deleted":True}
