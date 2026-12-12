"""Upload restored media to the public CloudBase PG Storage bucket.

Uses the documented PG Storage HTTP API. Existing object keys are skipped so
the command can resume. The API key is read from a prompt, never from a file.
"""

from __future__ import annotations

import getpass
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import mimetypes
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parents[1] / "data" / "backup-restored-20261207" / "data"
FOLDERS = ("weibo-media", "chronicle-media", "message-avatar-media", "quiz-media")
BUCKET = "zhuyixin-media"


def media_files():
    for folder in FOLDERS:
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file():
                yield path, path.relative_to(ROOT).as_posix()


def main() -> None:
    files = list(media_files())
    print(f"Media inventory: {len(files)} files, {sum(p.stat().st_size for p, _ in files)} bytes", flush=True)
    if "--execute" not in sys.argv:
        print("Dry run only. Pass --execute to upload.")
        return
    env_id = os.environ.get("CLOUDBASE_ENV_ID", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", env_id):
        raise RuntimeError("Set CLOUDBASE_ENV_ID")
    key = os.environ.get("CLOUDBASE_API_KEY") or getpass.getpass("CloudBase server API key: ")
    if "--probe-tus-index" in sys.argv:
        position = int(sys.argv[sys.argv.index("--probe-tus-index") + 1]) - 1
        path, object_key = files[position]
        api_root = f"https://{env_id}.api.tcloudbasegateway.com"
        def encoded(value: str) -> str:
            return base64.b64encode(value.encode()).decode()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        metadata = f"bucketName {encoded(BUCKET)},objectName {encoded(object_key)},contentType {encoded(content_type)}"
        create = urllib.request.Request(
            api_root + "/v1/storages/upload/resumable",
            data=b"",
            method="POST",
            headers={"Authorization": "Bearer " + key, "Tus-Resumable": "1.0.0", "Upload-Length": str(path.stat().st_size), "Upload-Metadata": metadata},
        )
        try:
            with urllib.request.urlopen(create, timeout=30) as response:
                location = response.headers["Location"]
                print("TUS session created:", response.status, flush=True)
        except urllib.error.HTTPError as exc:
            print("TUS create failed:", exc.code, exc.read(4096).decode(errors="replace")[:300], flush=True)
            return
        upload_url = urllib.parse.urljoin(api_root, location)
        offset = 0
        with path.open("rb") as source:
            while chunk := source.read(512 * 1024):
                upload = urllib.request.Request(upload_url, data=chunk, method="PATCH", headers={"Authorization": "Bearer " + key, "Tus-Resumable": "1.0.0", "Upload-Offset": str(offset), "Content-Type": "application/offset+octet-stream", "Content-Length": str(len(chunk))})
                try:
                    with urllib.request.urlopen(upload, timeout=90) as response:
                        offset = int(response.headers["Upload-Offset"])
                        print("TUS offset:", offset, "complete:", response.headers.get("Tus-Complete"), flush=True)
                except urllib.error.HTTPError as exc:
                    print("TUS PATCH failed:", exc.code, exc.read(4096).decode(errors="replace")[:300], flush=True)
                    return
        return
    if "--probe-signed-index" in sys.argv:
        position = int(sys.argv[sys.argv.index("--probe-signed-index") + 1]) - 1
        path, object_key = files[position]
        encoded_key = urllib.parse.quote(object_key, safe="/")
        sign_url = f"https://{env_id}.api.tcloudbasegateway.com/v1/storages/object/upload/sign/{BUCKET}/{encoded_key}"
        request = urllib.request.Request(sign_url, data=b"", method="POST", headers={"Authorization": "Bearer " + key})
        with urllib.request.urlopen(request, timeout=30) as response:
            signed = json.load(response)
        upload_url = signed.get("fullURL") or signed.get("url")
        if not upload_url:
            raise RuntimeError("CloudBase did not return a signed upload URL")
        upload_url = urllib.parse.urljoin(f"https://{env_id}.api.tcloudbasegateway.com", upload_url)
        print("Signed upload host:", urllib.parse.urlparse(upload_url).hostname, flush=True)
        upload = urllib.request.Request(upload_url, data=path.read_bytes(), method="PUT", headers={"Content-Type": mimetypes.guess_type(path.name)[0] or "application/octet-stream"})
        try:
            with urllib.request.urlopen(upload, timeout=180) as response:
                print("Signed upload status:", response.status, flush=True)
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read(4096))
                message = str(error.get("message", ""))[:200]
            except (ValueError, AttributeError):
                message = ""
            raise RuntimeError(f"Signed upload failed: HTTP {exc.code} {message}") from None
        return
    start = int(sys.argv[sys.argv.index("--start-index") + 1]) - 1 if "--start-index" in sys.argv else 0
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else len(files) - start
    api_root = f"https://{env_id}.api.tcloudbasegateway.com"
    base = f"{api_root}/v1/storages/object/{BUCKET}/"
    def send_one(item):
        index, (path, object_key) = item
        url = base + urllib.parse.quote(object_key, safe="/")
        common = {"Authorization": "Bearer " + key}
        def exists() -> bool:
            for check_attempt in range(1, 5):
                head = urllib.request.Request(url, method="HEAD", headers=common)
                try:
                    with urllib.request.urlopen(head, timeout=30) as response:
                        existing_size = int(response.headers.get("Content-Length", "-1"))
                    if existing_size == path.stat().st_size:
                        return True
                    raise RuntimeError(f"Existing object has different length: {object_key}")
                except urllib.error.HTTPError as exc:
                    if exc.code == 404:
                        return False
                    if exc.code < 500 or check_attempt == 4:
                        raise RuntimeError(f"CloudBase HEAD failed for {object_key}: HTTP {exc.code}") from None
                except (TimeoutError, urllib.error.URLError):
                    if check_attempt == 4:
                        raise RuntimeError(f"CloudBase HEAD timed out for {object_key}") from None
                time.sleep(check_attempt * 2)
            return False
        if exists():
            return index, "skipped"
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        use_direct = path.stat().st_size <= 1024 * 1024
        for attempt in range(1, 4):
            try:
                if use_direct:
                    upload = urllib.request.Request(url, data=path.read_bytes(), method="POST", headers={**common, "Content-Type": content_type})
                else:
                    sign_url = api_root + f"/v1/storages/object/upload/sign/{BUCKET}/" + urllib.parse.quote(object_key, safe="/")
                    sign_request = urllib.request.Request(sign_url, data=b"", method="POST", headers=common)
                    with urllib.request.urlopen(sign_request, timeout=30) as response:
                        signed = json.load(response)
                    upload_url = signed.get("fullURL") or signed.get("url")
                    if not upload_url:
                        raise RuntimeError(f"No signed upload URL for {object_key}")
                    upload = urllib.request.Request(urllib.parse.urljoin(api_root, upload_url), data=path.read_bytes(), method="PUT", headers={"Content-Type": content_type})
                with urllib.request.urlopen(upload, timeout=300) as response:
                    if response.status not in (200, 201, 204):
                        raise RuntimeError(f"Unexpected upload status {response.status}")
                return index, "uploaded"
            except urllib.error.HTTPError as exc:
                if exists():
                    return index, "uploaded"
                if use_direct and exc.code in (400, 413):
                    use_direct = False
                    continue
                if exc.code < 500 or attempt == 3:
                    try:
                        body = json.loads(exc.read(2048))
                        reason = f"{body.get('code', '')}: {str(body.get('message', ''))[:140]}"
                    except (ValueError, AttributeError):
                        reason = ""
                    raise RuntimeError(f"CloudBase upload failed for {object_key}: HTTP {exc.code} {reason}") from None
            except (TimeoutError, urllib.error.URLError) as exc:
                if exists():
                    return index, "uploaded"
                if attempt == 3:
                    raise RuntimeError(f"CloudBase upload timed out for {object_key}") from None
            time.sleep(attempt * 2)
        raise RuntimeError(f"CloudBase upload did not finish for {object_key}")
    uploaded = skipped = done = 0
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 1
    with ThreadPoolExecutor(max_workers=workers) as executor:
        pending = [executor.submit(send_one, item) for item in enumerate(files[start:start + limit], start + 1)]
        for future in as_completed(pending):
            index, status = future.result()
            uploaded += status == "uploaded"
            skipped += status == "skipped"
            done += 1
            if done % 25 == 0 or done == len(pending):
                print(f"{done}/{len(pending)} in batch: uploaded {uploaded}, skipped {skipped}; last index {index}", flush=True)
    print(f"Complete: uploaded {uploaded}, skipped {skipped}", flush=True)


if __name__ == "__main__":
    main()

