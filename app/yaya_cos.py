"""Cache only known YaYa avatar paths, never arbitrary JSONL URLs."""
from functools import lru_cache
import hashlib
import re
import httpx
from . import private_cos


def key_for(url):
    match = re.fullmatch(r"https://source3\.48\.cn/[a-zA-Z0-9/_-]+\.(jpg|jpeg|gif|png|webp)", url or "", re.I)
    if not match:
        return None
    suffix = match[1].lower().replace("jpeg", "jpg")
    return "message-avatar-media/yaya/" + hashlib.sha256(url.encode()).hexdigest() + "." + suffix


@lru_cache(maxsize=512)
def exists(key):
    from qcloud_cos.cos_exception import CosServiceError
    try:
        private_cos.client().head_object(Bucket=private_cos.BUCKET, Key=key)
    except CosServiceError as exc:
        if exc.get_status_code() == 404:
            return False
        raise
    return True


def cached_url(url):
    key = key_for(url)
    if key:
        try:
            if exists(key):
                return "/admin/" + key
        except Exception:
            pass
    return None


def store(key, raw):
    suffix = key.rsplit(".",1)[1]
    signatures = {"gif": (b"GIF87a",b"GIF89a"),"jpg": (b"\xff\xd8\xff",),
                  "png": (b"\x89PNG\r\n\x1a\n",),"webp": (b"RIFF",)}
    if not raw.startswith(signatures[suffix]) or (suffix=="webp" and raw[8:12]!=b"WEBP"):
        raise ValueError("头像格式不匹配")
    private_cos.put(key,raw,"image/"+("jpeg" if suffix=="jpg" else suffix))
    exists.cache_clear()


def cache_import(urls):
    # Best effort only. The original URL remains in the database as fallback.
    for url in sorted(set(filter(None,urls))):
        key = key_for(url)
        if not key:
            continue
        try:
            if exists(key):
                continue
            with httpx.stream("GET",url,timeout=5,follow_redirects=False) as response:
                response.raise_for_status()
                raw = bytearray()
                for chunk in response.iter_bytes(65536):
                    raw.extend(chunk)
                    if len(raw)>10*1024*1024:
                        raise ValueError("头像过大")
            store(key,bytes(raw))
        except Exception:
            continue
