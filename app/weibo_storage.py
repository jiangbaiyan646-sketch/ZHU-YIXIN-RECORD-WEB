from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re
from uuid import uuid4

from fastapi import UploadFile
from . import cloudbase_storage


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}


class InvalidWeiboMedia(ValueError):
    pass


@dataclass(frozen=True)
class StoredWeiboMedia:
    kind: str
    relative_path: str
    mime_type: str


def _media_kind(filename: str, content_type: str | None) -> tuple[str, str]:
    suffix = Path(filename).suffix.lower()
    if suffix in IMAGE_EXTENSIONS and (content_type or "").startswith("image/"):
        return "image", suffix
    if suffix in VIDEO_EXTENSIONS and (content_type or "").startswith("video/"):
        return "video", suffix
    raise InvalidWeiboMedia("仅支持 JPG、PNG、WebP、GIF、MP4、WebM 或 MOV 文件")


def _safe_path(root: Path, relative_path: str) -> Path:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise InvalidWeiboMedia("媒体路径无效")
    candidate = (root / Path(*relative.parts)).resolve()
    resolved_root = root.resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise InvalidWeiboMedia("媒体路径无效")
    return candidate


async def save_weibo_upload(upload: UploadFile, account_slug: str, post_id: int, root: Path, max_bytes: int = 50 * 1024 * 1024) -> StoredWeiboMedia:
    filename = upload.filename or ""
    kind, suffix = _media_kind(filename, upload.content_type)
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", account_slug) or post_id < 0:
        raise InvalidWeiboMedia("媒体归属无效")
    content = await upload.read(max_bytes + 1)
    if not content:
        raise InvalidWeiboMedia("媒体文件不能为空")
    if len(content) > max_bytes:
        raise InvalidWeiboMedia("单个媒体文件不能超过 50MB")
    folder = "profile" if post_id == 0 else str(post_id)
    relative_path = PurePosixPath(account_slug) / folder / f"{uuid4().hex}{suffix}"
    if cloudbase_storage.enabled():
        cloudbase_storage.upload_bytes("weibo-media/" + relative_path.as_posix(), content, upload.content_type or "application/octet-stream")
    else:
        destination = _safe_path(root, relative_path.as_posix())
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    return StoredWeiboMedia(kind=kind, relative_path=relative_path.as_posix(), mime_type=upload.content_type or "application/octet-stream")


def delete_weibo_media(relative_path: str, root: Path) -> None:
    if cloudbase_storage.enabled():
        cloudbase_storage.delete_object("weibo-media/" + relative_path)
        return
    path = _safe_path(root, relative_path)
    path.unlink(missing_ok=True)


def public_weibo_media_url(relative_path: str) -> str:
    _safe_path(Path("."), relative_path)
    return "/weibo-media/" + PurePosixPath(relative_path).as_posix()

