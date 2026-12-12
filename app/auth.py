import base64
import hashlib
import hmac
import os
import secrets
import json
import time
import urllib.error
import urllib.request

from fastapi import HTTPException
from starlette.requests import Request


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, rounds, encoded_salt, encoded_digest = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(encoded_salt.encode())
        expected = base64.urlsafe_b64decode(encoded_digest.encode())
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(rounds))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def verify_admin(username: str, password: str) -> bool:
    configured_username = os.getenv("ADMIN_USERNAME", "")
    configured_hash = os.getenv("ADMIN_PASSWORD_HASH", "")
    return username == configured_username and verify_password(password, configured_hash)


def require_admin(request: Request) -> None:
    if os.getenv("CLOUDBASE_ENV_ID"):
        email = os.getenv("ADMIN_EMAIL", "").strip().lower()
        if (
            email
            and request.session.get("cloudbase_admin_email") == email
            and request.session.get("cloudbase_admin_sub")
            and float(request.session.get("cloudbase_admin_expires", 0)) > time.time()
        ):
            return
        raise HTTPException(status_code=401, detail="需要管理员登录")
    if not request.session.get("is_admin"):
        raise HTTPException(status_code=401, detail="需要管理员登录")


def cloudbase_auth_enabled() -> bool:
    return bool(os.getenv("CLOUDBASE_ENV_ID"))


def cloudbase_auth_request(path: str, body: dict | None = None, access_token: str | None = None) -> dict:
    env_id = os.getenv("CLOUDBASE_ENV_ID", "")
    if not env_id or not path.startswith("/auth/v1/"):
        raise RuntimeError("CloudBase 身份认证配置不完整")
    headers = {"Content-Type": "application/json"}
    if access_token:
        headers["Authorization"] = "Bearer " + access_token
    request = urllib.request.Request(
        f"https://{env_id}.api.tcloudbasegateway.com{path}",
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers=headers,
        method="POST" if body is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=401, detail="验证码无效或已过期，请重试") from exc
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=503, detail="暂时无法连接身份认证服务") from exc
    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="身份认证服务响应异常")
    return result

