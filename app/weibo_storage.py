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


def live_paths(path: str):
    # Only server-generated LIVE covers have siblings. Legacy UUID paths are unchanged.
    stem = PurePosixPath(path).stem
    match = re.fullmatch(r"live-[0-9a-f]{32}-(mp4|webm|mov)", stem)
    if match:
        base = str(PurePosixPath(path).with_suffix(""))
        return base + "." + match[1], base + ".thumb.jpg"


def live_fields(path: str):
    pair = live_paths(path)
    if not pair:
        return {}
    return {"live_url": public_weibo_media_url(pair[0]), "thumbnail": public_weibo_media_url(pair[1])}


def pair_uploads(media, indexes, clips, thumbs):
    if not (len(indexes) == len(set(indexes)) == len(clips) == len(thumbs)):
        raise InvalidWeiboMedia("LIVE 封面、视频和缩略图必须一一对应")
    pairs = {}
    for i, clip, thumb in zip(indexes, clips, thumbs):
        if not 0 <= i < len(media):
            raise InvalidWeiboMedia("LIVE 封面位置无效")
        cover = media[i]
        if (_media_kind(cover.filename or "", cover.content_type)[1] not in {".jpg",".jpeg",".png",".webp"}
                or _media_kind(clip.filename or "", clip.content_type)[0] != "video"
                or thumb.content_type != "image/jpeg"):
            raise InvalidWeiboMedia("请选择静态封面和对应的 LIVE 视频")
        pairs[i] = (clip, thumb)
    return pairs


async def save_weibo_upload(upload: UploadFile, account_slug: str, post_id: int, root: Path, max_bytes: int = 50 * 1024 * 1024, *, live=None) -> StoredWeiboMedia:
    filename = upload.filename or ""
    kind, suffix = _media_kind(filename, upload.content_type)
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", account_slug) or post_id < 0:
        raise InvalidWeiboMedia("媒体归属无效")
    folder = "profile" if post_id == 0 else str(post_id)
    stem = uuid4().hex
    if live:
        stem = f"live-{stem}-{Path(live[0].filename).suffix.lower()[1:]}"
    relative_path = PurePosixPath(account_slug) / folder / f"{stem}{suffix}"
    parts = [(relative_path.as_posix(), upload, max_bytes)]
    if live:
        video, thumbnail = live_paths(relative_path.as_posix())
        parts += [(thumbnail, live[1], 1024 * 1024), (video, live[0], max_bytes)]
    written = []
    try:
        for path, part, limit in parts:
            content = await part.read(limit + 1)
            if not content or len(content) > limit:
                raise InvalidWeiboMedia(f"媒体文件不能为空或超过 {limit // 1048576} MB")
            if live and path == thumbnail and not content.startswith(b"\xff\xd8\xff"):
                raise InvalidWeiboMedia("缩略图格式错误")
            if cloudbase_storage.enabled():
                cloudbase_storage.upload_bytes("weibo-media/" + path, content, part.content_type)
            else:
                destination = _safe_path(root, path)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
            written.append(path)
            del content
    except Exception:
        for path in written:
            _delete_one(path, root)
        raise
    return StoredWeiboMedia(kind=kind, relative_path=relative_path.as_posix(), mime_type=upload.content_type or "application/octet-stream")


def delete_weibo_media(relative_path: str, root: Path) -> None:
    for path in (relative_path, *(live_paths(relative_path) or ())):
        _delete_one(path, root)


def _delete_one(relative_path, root):
    if cloudbase_storage.enabled():
        cloudbase_storage.delete_object("weibo-media/" + relative_path)
        return
    path = _safe_path(root, relative_path)
    path.unlink(missing_ok=True)


def public_weibo_media_url(relative_path: str) -> str:
    _safe_path(Path("."), relative_path)
    return "/weibo-media/" + PurePosixPath(relative_path).as_posix()
