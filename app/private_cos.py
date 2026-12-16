"""Server-side access to the independent private bucket."""
import os
import re
from functools import lru_cache
from uuid import uuid4

BUCKET = "zhuyixin-media-1379696668"
MEDIA = {"weibo-media", "quiz-media", "chronicle-media", "message-avatar-media"}


def enabled():
    return os.getenv("MEDIA_BACKEND") == "cos"


@lru_cache(maxsize=1)
def client():
    from qcloud_cos import CosConfig, CosS3Client
    return CosS3Client(CosConfig(Region="ap-shanghai", Scheme="https",
        SecretId=os.environ["COS_SECRET_ID"].strip(), SecretKey=os.environ["COS_SECRET_KEY"].strip(),
        Token=os.getenv("COS_SESSION_TOKEN"), Timeout=30))


def media_key(key):
    parts = key.split("/")
    if len(parts) < 2 or parts[0] not in MEDIA or not all(
        re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", part) for part in parts[1:]
    ):
        raise ValueError("媒体路径无效")
    return key


def media_url(key):
    return client().get_presigned_url(Bucket=BUCKET, Key=media_key(key), Method="GET", Expired=900)


def put(key, data, mime):
    client().put_object(Bucket=BUCKET, Key=key, Body=data, ContentType=mime,
                        ACL="private", EnableMD5=True)


def remove(key):
    client().delete_object(Bucket=BUCKET, Key=key)


def backup(group, suffix, data):
    key = f"backups/{group}/{uuid4().hex}{suffix}"
    put(key, data, "application/octet-stream")
    return key


def excel_key(key):
    if not re.fullmatch(r"backups/excel/[a-f0-9]{32}\.xlsx?", key):
        raise ValueError("备份路径无效")
    return key


def read_excel(key):
    response = client().get_object(Bucket=BUCKET, Key=excel_key(key))
    return response["Body"].get_raw_stream().read()
