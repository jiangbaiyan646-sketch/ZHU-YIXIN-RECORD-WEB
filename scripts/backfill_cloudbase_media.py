"""Inventory and safely backfill the missing Weibo and quiz media via CloudBase CLI."""

from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import os
import shutil
from urllib.parse import urljoin, urlsplit
import httpx
import subprocess
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "data" / "backup-restored-20261207" / "data"
REPORT_DIR = PROJECT / "data" / "media-transfer"
CLI = PROJECT / "tools" / "cloudbase-cli" / "node_modules" / "@cloudbase" / "cli" / "bin" / "tcb"
ENV_ID = "zhuyixin-memory-web-d8bld7d9a80a"
BUCKET = "zhuyixin-media"
FOLDERS = ("quiz-media", "weibo-media")
HOST = f"https://{ENV_ID}.api.tcloudbasegateway.com"
DELAYS = (0, 5, 15, 30, 60, 90, 120, 180)


class LoginError(RuntimeError):
    pass


def cli(*args: str) -> dict:
    if not CLI.is_file():
        raise RuntimeError("缺少 CloudBase CLI；请先运行：npm install @cloudbase/cli@3.10.0 --prefix tools/cloudbase-cli --no-save --no-package-lock")
    command = ["node", str(CLI), "storage", "objects", *args, "--json", "-e", ENV_ID]
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("云端清单或签名请求超过 120 秒") from exc
    if result.returncode:
        try:
            error = json.loads(result.stdout)["error"]
        except (ValueError, KeyError, TypeError):
            raise RuntimeError(f"CLI 退出码 {result.returncode}") from None
        code = str(error.get("code", "CLI_ERROR"))
        if "AUTH" in code or "LOGIN" in code:
            raise LoginError(f"{code} 请重新登录 CloudBase 后再打开补传程序")
        raise RuntimeError(f"{code} 请求 ID {error.get('requestId', '-')}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CloudBase CLI 输出无法解析") from exc


def local_files() -> dict[str, Path]:
    files: dict[str, Path] = {}
    for folder in FOLDERS:
        root = SOURCE / folder
        if not root.is_dir():
            raise RuntimeError(f"找不到备份目录：{root}")
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()):
                key = path.relative_to(SOURCE).as_posix()
                files[key] = path
    return files


def remote_files() -> dict[str, int]:
    objects: dict[str, int] = {}
    cursor = ""
    while True:
        args = ["list", "-b", BUCKET, "--limit", "1000"]
        if cursor:
            args.extend(["--cursor", cursor])
        for delay in (0, 5, 20, 60):
            try:
                time.sleep(delay)
                data = cli(*args).get("data", {})
                if not isinstance(data.get("objects"), list) or not isinstance(data.get("hasNext"), bool):
                    raise RuntimeError("云端清单不完整")
                break
            except LoginError:
                raise
            except RuntimeError as exc:
                if delay == 60:
                    raise
                print(f"读取清单失败，稍后重试 {exc}", flush=True)
        for obj in data["objects"]:
            metadata = obj.get("metadata") or {}
            objects[obj["name"]] = int(metadata.get("size", metadata.get("contentLength", -1)))
        if not data.get("hasNext"):
            return objects
        next_cursor = data.get("nextCursor", "")
        if not next_cursor or next_cursor == cursor:
            raise RuntimeError("云端对象分页游标异常；已停止，以免清单不完整")
        cursor = next_cursor


def write_report(local: dict[str, Path], remote: dict[str, int]) -> list[str]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    pending: list[str] = []
    counts = {"已上传": 0, "待上传": 0, "大小不一致": 0}
    report = REPORT_DIR / "补传清单.csv"
    temp = report.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["状态", "云端路径", "本地大小(字节)", "云端大小(字节)", "本地文件"])
        for key, path in sorted(local.items(), key=lambda item: (FOLDERS.index(item[0].split("/")[0]), item[0])):
            local_size = path.stat().st_size
            remote_size = remote.get(key)
            if remote_size is None:
                status = "待上传"
                pending.append(key)
            elif remote_size == local_size:
                status = "已上传"
            else:
                status = "大小不一致"
            counts[status] += 1
            writer.writerow([status, key, local_size, "" if remote_size is None else remote_size, str(path)])
    temp.replace(report)
    print(f"本地 {len(local)} 个，已上传 {counts['已上传']} 个，待上传 {counts['待上传']} 个，大小不一致 {counts['大小不一致']} 个。", flush=True)
    print(f"清单：{report}", flush=True)
    if counts["大小不一致"]:
        print("补传时会复核空文件，非空且大小不符的文件保留原样。", flush=True)
    return pending


def upload(client, key, path, repair=False):
    size = path.stat().st_size
    timeout = min(300, 90 + 20 * (1 + size // 1048576))
    try:
        if not size:
            return "本地文件为空"
        options = ["--upsert"] if repair else []
        signed = cli("sign", key, "-b", BUCKET, "--upload", *options)["data"]
        url = urljoin(HOST, signed.get("fullURL") or signed["url"])
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != urlsplit(HOST).netloc or not parts.query:
            return "签名地址校验失败"
        mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
        if repair:
            check = client.head(f"{HOST}/v1/storages/object/{BUCKET}/{key}", timeout=30)
            if check.status_code != 200 or check.headers.get("content-length") != "0":
                return "未确认空文件，跳过覆盖"
        response = client.put(url, headers={"Content-Type": mime},
                              content=path.read_bytes(), timeout=httpx.Timeout(timeout, connect=30))
        if response.is_success:
            return ""
        try:
            error = response.json()
            request_id = error.get("requestId", "-") if isinstance(error, dict) else "-"
        except ValueError:
            request_id = "-"
        return f"HTTP {response.status_code} 请求 ID {request_id}"
    except LoginError:
        raise
    except (httpx.HTTPError, OSError, KeyError) as exc:
        return type(exc).__name__
    except RuntimeError as exc:
        return str(exc)


def transfer(local, remote, keys, workers):
    started = time.monotonic()
    sizes = {k: local[k].stat().st_size for k in keys}
    total = sum(sizes.values())
    errors = {}
    journal = REPORT_DIR / "补传过程.csv"
    with httpx.Client(limits=httpx.Limits(max_connections=workers, keepalive_expiry=90)) as client, \
            ThreadPoolExecutor(max_workers=workers) as pool, \
            journal.open("a", encoding="utf-8-sig", newline="") as log:
        writer = csv.writer(log)
        for attempt, delay in enumerate(DELAYS, 1):
            if delay:
                print(f"等待 {delay} 秒后复核并重试剩余文件。")
                time.sleep(delay)
                remote = remote_files()
                write_report(local, remote)
            pending = [k for k in keys if k not in remote or remote[k] == 0]
            if not pending:
                break
            print(f"第 {attempt}/{len(DELAYS)} 轮，剩余 {len(pending)} 个，关闭窗口后可以重新打开续传。")
            streak = 0
            queue = iter(pending)
            tasks = {}
            index = 0
            while True:
                while len(tasks) < workers and streak < 4:
                    key = next(queue, None)
                    if key is None:
                        break
                    index += 1
                    if remote.get(key, 0) != 0:
                        continue
                    print(f"正在处理 {index}/{len(pending)}  {key}", flush=True)
                    tasks[pool.submit(upload, client, key, local[key], remote.get(key) == 0)] = key
                if not tasks:
                    break
                for future in wait(tasks, return_when=FIRST_COMPLETED).done:
                    key = tasks.pop(future)
                    reason = future.result()
                    writer.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), attempt, key, reason or "上传返回成功"])
                    log.flush()
                    if reason:
                        print(f"暂未确认 {key} {reason}", flush=True)
                        errors[key] = reason
                        streak += 1
                    else:
                        streak = 0
                        remote[key] = local[key].stat().st_size
                if streak >= 4 and not tasks:
                    print("连续失败，暂停 60 秒后检查连接。", flush=True)
                    time.sleep(60)
                    remote = remote_files()
                    streak = 0
                done = [k for k in keys if remote.get(k) == sizes[k]]
                sent = sum(sizes[k] for k in done)
                rate = sent / max(1, time.monotonic()-started)
                eta = f"约 {(total-sent)/rate/60:.1f} 分钟" if rate and len(done) >= 5 else "估算中"
                if sent == total:
                    eta = "等待云端核对"
                print(f"本次进度 {len(done)}/{len(keys)} ({len(done)/len(keys):.1%})  平均 {rate/1024:.1f} KB/s  剩余 {eta}", flush=True)
            remote = remote_files()
            write_report(local, remote)
            if all(remote.get(k, 0) != 0 for k in keys):
                break

    failed = {k: errors.get(k, "云端缺失或大小不符") for k in keys if remote.get(k) != sizes[k]}
    report = REPORT_DIR / "补传失败.csv"
    if report.exists():
        shutil.copyfile(report, REPORT_DIR / time.strftime("补传失败-%Y%m%d-%H%M%S.csv"))
    with report.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["云端路径", "错误"])
        writer.writerows(failed.items())
    return remote


def main() -> int:
    parser = argparse.ArgumentParser(description="核对并补传微博、考试图片到 CloudBase PG 存储")
    parser.add_argument("--upload", action="store_true", help="真正上传；不传则只生成清单")
    parser.add_argument("--scope", choices=("all", "quiz", "weibo"), default="all")
    parser.add_argument("--limit", type=int, default=0, help="本次最多上传多少个；0 表示全部")
    parser.add_argument("--workers", type=int, default=2, help="同时上传数，默认 2")
    args = parser.parse_args()
    if args.limit < 0 or not 1 <= args.workers <= 4:
        parser.error("--limit 必须大于等于 0，--workers 必须在 1 到 4 之间")

    local = local_files()
    print("读取 CloudBase 存储桶文件清单…", flush=True)
    remote = remote_files()
    pending = write_report(local, remote)
    if not args.upload:
        return 0
    prefix = {"all": "", "quiz": "quiz-media/", "weibo": "weibo-media/"}[args.scope]
    pending = [key for key in pending if key.startswith(prefix)]
    pending.sort(key=lambda k: (FOLDERS.index(k.split("/")[0]), local[k].stat().st_size))
    empty = [k for k in local if k.startswith(prefix) and remote.get(k) == 0 and local[k].stat().st_size]
    if empty:
        print(f"将再次核实并修复 {len(empty)} 个空文件。")
        pending = empty + pending
    if args.limit:
        pending = pending[:args.limit]
    if pending:
        remote = transfer(local, remote, pending, args.workers)
    missing = sum(k.startswith(prefix) and k not in remote for k in local)
    conflicts = [k for k in local if k.startswith(prefix) and k in remote and remote[k] != local[k].stat().st_size]
    for key in conflicts:
        print(f"单独核查 {key} 云端 {remote[key]} 字节，未覆盖。")
    print(f"所选范围仍缺 {missing} 个，大小不一致 {len(conflicts)} 个。")
    return int(bool(conflicts or any(remote.get(k) != local[k].stat().st_size for k in pending)))


if __name__ == "__main__":
    try:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        with (REPORT_DIR / "running.lock").open("a+b") as lock:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    sys.exit("另一个补传窗口正在运行，请等待它结束。")
            sys.exit(main())
    except (RuntimeError, OSError) as error:
        sys.exit(f"补传暂停，重新打开可继续。{error}")
