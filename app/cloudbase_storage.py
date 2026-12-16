"""CloudBase PostgreSQL storage operations for the FastAPI server."""

from __future__ import annotations

import os
import json
from pathlib import PurePosixPath
from urllib.parse import quote, urljoin
import urllib.error
import urllib.request
from . import private_cos


BUCKET = "zhuyixin-media"


def enabled() -> bool:
    return private_cos.enabled() or bool(os.getenv("CLOUDBASE_ENV_ID"))


def object_url(key: str) -> str:
    if private_cos.enabled():
        return private_cos.media_url(key)
    path = PurePosixPath(key)
    if not key or path.is_absolute() or ".." in path.parts or "\\" in key:
        raise ValueError("媒体路径无效")
    env_id = os.environ["CLOUDBASE_ENV_ID"]
    return f"https://{env_id}.api.tcloudbasegateway.com/v1/storages/object/{BUCKET}/{quote(path.as_posix(), safe='/')}"


def _headers() -> dict[str, str]:
    key = os.environ.get("CLOUDBASE_API_KEY", "")
    if not key:
        raise RuntimeError("CLOUDBASE_API_KEY is required for media writes")
    return {"Authorization": "Bearer " + key}


def upload_bytes(key: str, content: bytes, content_type: str) -> None:
    if private_cos.enabled():
        return private_cos.put(private_cos.media_key(key), content, content_type)
    env_id = os.environ["CLOUDBASE_ENV_ID"]
    base_url = f"https://{env_id}.api.tcloudbasegateway.com"
    sign_url = object_url(key).replace(f"/object/{BUCKET}/", f"/object/upload/sign/{BUCKET}/")
    sign_request = urllib.request.Request(sign_url, data=b"", method="POST", headers=_headers())
    try:
        with urllib.request.urlopen(sign_request, timeout=30) as response:
            signed = json.load(response)
        upload_url = signed.get("fullURL") or signed.get("url")
        if not upload_url:
            raise RuntimeError("CloudBase 未返回媒体上传地址")
        request = urllib.request.Request(
            urljoin(base_url, upload_url), data=content, method="PUT",
            headers={"Content-Type": content_type},
        )
        with urllib.request.urlopen(request, timeout=300) as response:
            if response.status not in (200, 201, 204):
                raise RuntimeError("媒体上传失败")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"媒体上传失败：HTTP {exc.code}") from exc


def delete_object(key: str) -> None:
    if private_cos.enabled():
        return private_cos.remove(private_cos.media_key(key))
    request = urllib.request.Request(object_url(key), method="DELETE", headers=_headers())
    try:
        with urllib.request.urlopen(request, timeout=30):
            pass
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise RuntimeError(f"媒体删除失败：HTTP {exc.code}") from exc
