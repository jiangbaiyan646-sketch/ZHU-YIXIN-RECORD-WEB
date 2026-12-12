from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import uuid4

from fastapi import UploadFile
from . import cloudbase_storage


class InvalidChronicleImage(ValueError):
    pass


@dataclass(frozen=True)
class StoredChronicleImage:
    relative_path: str
    mime_type: str


_ALLOWED = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def _safe_path(root: Path, relative_path: str) -> Path:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise InvalidChronicleImage("图片路径无效")
    candidate, resolved_root = (root / Path(*relative.parts)).resolve(), root.resolve()
    if resolved_root not in candidate.parents:
        raise InvalidChronicleImage("图片路径无效")
    return candidate


async def save_chronicle_upload(upload: UploadFile, album_id: int, root: Path, max_bytes: int = 20 * 1024 * 1024) -> StoredChronicleImage:
    suffix = Path(upload.filename or "").suffix.lower()
    if album_id < 1 or suffix not in _ALLOWED or upload.content_type != _ALLOWED[suffix]:
        raise InvalidChronicleImage("仅支持 JPG、PNG 或 WebP 图片")
    content = await upload.read(max_bytes + 1)
    if not content:
        raise InvalidChronicleImage("图片文件不能为空")
    if len(content) > max_bytes:
        raise InvalidChronicleImage("单张图片不能超过 20MB")
    relative_path = f"{album_id}/{uuid4().hex}{suffix}"
    if cloudbase_storage.enabled():
        cloudbase_storage.upload_bytes("chronicle-media/" + relative_path, content, upload.content_type or "application/octet-stream")
    else:
        destination = _safe_path(root, relative_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    return StoredChronicleImage(relative_path, upload.content_type)


def delete_chronicle_image(relative_path: str, root: Path) -> None:
    if cloudbase_storage.enabled():
        cloudbase_storage.delete_object("chronicle-media/" + relative_path)
        return
    _safe_path(root, relative_path).unlink(missing_ok=True)

