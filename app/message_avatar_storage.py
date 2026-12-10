from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import uuid4

from fastapi import UploadFile
from . import cloudbase_storage


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_MESSAGE_AVATAR_BYTES = 10 * 1024 * 1024


class InvalidMessageAvatar(ValueError):
    pass


@dataclass(frozen=True)
class StoredMessageAvatar:
    relative_path: str
    mime_type: str


def _safe_path(root: Path, relative_path: str) -> Path:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise InvalidMessageAvatar("头像路径无效")
    candidate = (root / Path(*relative.parts)).resolve()
    resolved_root = root.resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise InvalidMessageAvatar("头像路径无效")
    return candidate


def _image_suffix(upload: UploadFile) -> str:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in IMAGE_EXTENSIONS or not (upload.content_type or "").startswith("image/"):
        raise InvalidMessageAvatar("只支持 JPG、PNG、WebP 或 GIF 图片")
    return suffix


async def save_message_avatar_upload(upload: UploadFile, root: Path, max_bytes: int = MAX_MESSAGE_AVATAR_BYTES) -> StoredMessageAvatar:
    suffix = _image_suffix(upload)
    content = await upload.read(max_bytes + 1)
    if not content:
        raise InvalidMessageAvatar("头像图片不能为空")
    if len(content) > max_bytes:
        raise InvalidMessageAvatar("头像图片不能超过 10MB")
    relative_path = f"{uuid4().hex}{suffix}"
    if cloudbase_storage.enabled():
        cloudbase_storage.upload_bytes("message-avatar-media/" + relative_path, content, upload.content_type or "application/octet-stream")
    else:
        destination = _safe_path(root, relative_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    return StoredMessageAvatar(relative_path, upload.content_type or "application/octet-stream")


def delete_message_avatar_file(relative_path: str, root: Path) -> None:
    if cloudbase_storage.enabled():
        cloudbase_storage.delete_object("message-avatar-media/" + relative_path)
        return
    _safe_path(root, relative_path).unlink(missing_ok=True)


def message_avatar_file_path(relative_path: str, root: Path) -> Path:
    return _safe_path(root, relative_path)


def public_message_avatar_url(relative_path: str) -> str:
    _safe_path(Path("."), relative_path)
    return "/admin/message-avatar-media/" + PurePosixPath(relative_path).as_posix()

