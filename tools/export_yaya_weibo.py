"""Small, resumable export of a member's Weibo posts exposed by 牙牙消息.

Reads the existing Pocket48 login locally. Credentials are never written to output.
"""

import argparse
import base64
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time
import traceback
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
from uuid import uuid4


OWNER_ID = "530452"  # 朱怡欣, from the installed application's member directory
ACCOUNT_IDS = {"朱怡欣": OWNER_ID, "柏欣妤": "614528"}
API_URL = "https://pocketapi.48.cn/im/api/v1/chatroom/msg/list/aim/type"
SHANGHAI = timezone(timedelta(hours=8))
SETTINGS = Path.home() / "AppData/Roaming/牙牙消息/settings.json"


def parse_post(raw):
    ext = raw.get("extInfo") or {}
    if isinstance(ext, str):
        ext = json.loads(ext)
    timestamp = int(raw["msgTime"])
    images = ext.get("coverUrlList")
    if not isinstance(images, list):
        images = [ext["coverUrl"]] if ext.get("coverUrl") else []
    return {
        "id": str(ext.get("id") or raw.get("msgidClient") or timestamp),
        "date": datetime.fromtimestamp(timestamp / 1000, SHANGHAI).strftime("%Y-%m-%d"),
        "timestamp": timestamp,
        "text": str(ext.get("content") or raw.get("bodys") or ""),
        "images": [str(url) for url in images if url],
    }


def organize_posts(posts):
    """Newest dates first; posts within one date oldest to newest."""
    result = []
    by_date = {}
    for post in posts:
        by_date.setdefault(post["date"], []).append(post)
    for date in sorted(by_date, reverse=True):
        for number, post in enumerate(sorted(by_date[date], key=lambda p: (p["timestamp"], p["id"])), 1):
            result.append({**post, "folder": f"{date}_{number:03d}"})
    return result


def validate_request(start, end, save_text, save_images):
    """Validate the inclusive Beijing-date range and content choices."""
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError) as error:
        raise ValueError("日期格式应为 YYYY-MM-DD") from error
    if first > last:
        raise ValueError("结束日期不能早于开始日期")
    if not (save_text or save_images):
        raise ValueError("至少选择文案或图片中的一项")
    return first, last


def collect_posts(settings, start, end, emit=None, owner_id=OWNER_ID):
    """Scan newest to oldest until the first page older than start."""
    found, seen, errors, cursor = [], set(), [], 0
    for page_number in range(1, 10001):
        try:
            raw_page, next_cursor = fetch_page(settings, cursor, owner_id)
        except Exception as error:
            token = str(settings.get("p48Token") or "")
            reason = f"第 {page_number} 页读取失败：{type(error).__name__}: {error}"
            detail = "".join(traceback.format_exception(error))
            if token:
                reason = reason.replace(token, "[已隐藏登录令牌]")
                detail = detail.replace(token, "[已隐藏登录令牌]")
            errors.append({"kind": "page", "date": "未知", "id": "", "reason": reason, "detail": detail})
            break
        if not raw_page:
            break
        page_dates = []
        for raw in raw_page:
            try:
                post = parse_post(raw)
            except (AttributeError, ValueError, TypeError, KeyError) as error:
                raw_id = raw.get("msgidClient") if isinstance(raw, dict) else ""
                errors.append({"kind": "post", "date": "未知", "id": str(raw_id or ""), "reason": f"微博解析失败：{type(error).__name__}"})
                continue
            post_date = date.fromisoformat(post["date"])
            page_dates.append(post_date)
            if start <= post_date <= end and post["id"] not in seen:
                seen.add(post["id"])
                found.append(post)
        if emit:
            emit({"type": "scan", "page": page_number, "date": min(page_dates).isoformat() if page_dates else "未知", "found": len(found)})
        if page_dates and min(page_dates) < start:
            break
        if not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor
        time.sleep(0.25)
    return found, errors


def _pa():
    prefix = f"{int(time.time() * 1000)}{uuid4().hex}"
    digest = hashlib.md5((prefix + "ejrw9u345h32u@#&%^#G").encode()).hexdigest()
    return base64.b64encode((prefix + digest + "2021060901").encode()).decode()


def _headers(settings):
    profile = settings.get("p48ClientProfile")
    app_name = profile if profile in {"pocket48", "seine48"} else "pocket48"
    version, build = ("1.3.5", "26102601") if app_name == "seine48" else ("7.1.45", "26102701")
    device_id = str(settings.get("p48ClientDeviceId") or "")
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "User-Agent": f"PocketFans201807/{version}_{build} (SM-G9730:Android 12;Samsung V417IR release-keys)",
        "Accept-Language": "zh-Hans-CN;q=1",
        "appInfo": json.dumps({
            "IMEI": device_id, "deviceId": device_id, "appName": app_name,
            "appVersion": version, "appBuild": build, "deviceName": "SM-G9730",
            "osType": "android", "osVersion": "12", "phoneName": "SM-G9730",
            "phoneSystemVersion": "12", "vendor": "Samsung",
        }, ensure_ascii=False),
        "token": settings["p48Token"], "pa": _pa(), "P-Sign-Type": "V0",
    }
    if app_name == "seine48":
        headers["X-Custom-Device-Type"] = "ANDROID"
    return headers


def fetch_page(settings, next_time=0, owner_id=OWNER_ID):
    payload = json.dumps({"extMsgType": "WEI_BO", "roomId": "", "ownerId": owner_id, "nextTime": next_time}).encode()
    request = Request(API_URL, data=payload, headers=_headers(settings), method="POST")
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("status") != 200 and not result.get("success"):
        raise RuntimeError(f"Pocket48 returned status {result.get('status')}; check login in 牙牙消息")
    content = result.get("content") or {}
    return content.get("message") or content.get("messageList") or [], int(content.get("nextTime") or 0)


def _download_image(url, destination):
    full_url = urljoin("https://source.48.cn/", url)
    if urlparse(full_url).scheme != "https":
        raise ValueError("non-HTTPS image URL")
    request = Request(full_url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=25) as response:
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if not content_type.startswith("image/"):
            raise ValueError(f"not an image ({content_type})")
        data = response.read(30 * 1024 * 1024 + 1)
    if len(data) > 30 * 1024 * 1024:
        raise ValueError("image larger than 30 MB")
    suffix = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}.get(content_type, ".img")
    target = destination.with_suffix(suffix)
    target.write_bytes(data)
    return target.name


def export_posts(posts, output, save_text=True, save_images=True, emit=None):
    output.mkdir(parents=True, exist_ok=True)
    report = []
    ordered = organize_posts(posts)
    for completed, post in enumerate(ordered, 1):
        if emit:
            emit({"type": "download", "date": post["date"], "id": post["id"], "completed": completed - 1, "total": len(ordered)})
        folder = output / post["folder"]
        folder.mkdir(exist_ok=True)
        text_failure = ""
        if save_text:
            try:
                (folder / "微博.txt").write_text(f"日期：{post['date']}\n\n{post['text']}\n", encoding="utf-8")
            except OSError as error:
                text_failure = type(error).__name__
        files, failures = [], []
        for index, url in enumerate(post["images"] if save_images else [], 1):
            existing = list(folder.glob(f"图片_{index:02d}.*"))
            if existing:
                files.append(existing[0].name)
                continue
            for attempt in range(2):
                try:
                    files.append(_download_image(url, folder / f"图片_{index:02d}"))
                    break
                except Exception as error:
                    if attempt == 1:
                        reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
                        failures.append({"number": index, "reason": reason})
                    else:
                        time.sleep(1)
        report.append({"folder": post["folder"], "date": post["date"], "id": post["id"], "images": files, "failed_images": failures, "failed_text": text_failure})
        (output / "导出清单.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if emit:
            emit({"type": "download", "date": post["date"], "id": post["id"], "completed": completed, "total": len(ordered)})
    if not ordered:
        (output / "导出清单.json").write_text("[]", encoding="utf-8")
    return report


def run_range_export(settings, start, end, save_text, save_images, output_root, emit=None, owner_name="朱怡欣", owner_id=OWNER_ID):
    first, last = validate_request(start, end, save_text, save_images)
    if ACCOUNT_IDS.get(owner_name) != owner_id:
        raise ValueError("抓取账号无效")
    posts, errors = collect_posts(settings, first, last, emit, owner_id)
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    output = output_root / f"{owner_name}微博_{start}_至_{end}_{datetime.now():%Y%m%d-%H%M%S}_{uuid4().hex[:6]}"
    output.mkdir()
    report = export_posts(posts, output, save_text=save_text, save_images=save_images, emit=emit)
    for item in report:
        if item["failed_text"]:
            errors.append({"kind": "text", "date": item["date"], "id": item["id"], "reason": f"文案保存失败：{item['failed_text']}"})
        for image in item["failed_images"]:
            errors.append({"kind": "image", "date": item["date"], "id": item["id"], "reason": f"第 {image['number']} 张图片失败：{image['reason']}"})
    (output / "失败清单.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
    diagnostics = [f"{item['reason']}\n{item['detail']}" for item in errors if item.get("detail")]
    if diagnostics:
        (output / "诊断日志.txt").write_text("\n\n".join(diagnostics), encoding="utf-8")
    return {"output": output, "posts": report, "errors": errors, "incomplete": any(item["kind"] == "page" for item in errors)}


def main():
    parser = argparse.ArgumentParser(description="试抓朱怡欣在牙牙消息中的微博文案、日期和图片")
    parser.add_argument("--pages", type=int, default=1, help="读取页数，默认 1 页")
    parser.add_argument("--posts", type=int, default=3, help="最多保存的微博数，默认 3 条")
    parser.add_argument("--output", type=Path, default=Path("exports/yaya-weibo/试抓"))
    args = parser.parse_args()
    if args.pages < 1 or args.posts < 1:
        parser.error("--pages 和 --posts 必须大于 0")
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    if not settings.get("p48Token"):
        raise SystemExit("牙牙消息尚未登录口袋48，请先在应用内登录")
    posts, seen, cursor = [], set(), 0
    for _ in range(args.pages):
        page, next_time = fetch_page(settings, cursor)
        for raw in page:
            post = parse_post(raw)
            if post["id"] not in seen:
                posts.append(post)
                seen.add(post["id"])
        if not page or not next_time or next_time == cursor or len(posts) >= args.posts:
            break
        cursor = next_time
        time.sleep(0.3)
    report = export_posts(posts[:args.posts], args.output)
    print(f"保存微博 {len(report)} 条，图片 {sum(len(item['images']) for item in report)} 张，失败 {sum(len(item['failed_images']) for item in report)} 张")
    print(f"输出目录：{args.output.resolve()}")


if __name__ == "__main__":
    main()
