"""Resume CloudBase media migration with pooled HTTP connections."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import getpass
import mimetypes
import os
import sys
import threading
import time
from urllib.parse import quote, urljoin

import httpx

from upload_cloudbase_media import BUCKET, media_files


ENV_ID = os.environ.get("CLOUDBASE_ENV_ID", "")
API_ROOT = f"https://{ENV_ID}.api.tcloudbasegateway.com"
LOCAL = threading.local()


def client() -> httpx.Client:
    if not hasattr(LOCAL, "client"):
        LOCAL.client = httpx.Client(timeout=httpx.Timeout(120.0, connect=20.0), limits=httpx.Limits(max_keepalive_connections=4, max_connections=4))
    return LOCAL.client


def upload_one(item, key: str):
    index, (path, object_key) = item
    object_url = API_ROOT + f"/v1/storages/object/{BUCKET}/" + quote(object_key, safe="/")
    auth = {"Authorization": "Bearer " + key}
    size = path.stat().st_size
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    trace = "--trace-index" in sys.argv and index == int(sys.argv[sys.argv.index("--trace-index") + 1])

    def exists():
        for attempt in range(4):
            try:
                response = client().head(object_url, headers=auth)
                if response.status_code == 404:
                    return False
                response.raise_for_status()
                remote_size = int(response.headers.get("content-length", "-1"))
                if remote_size != size:
                    raise RuntimeError(f"Existing file length mismatch: {object_key}")
                return True
            except (httpx.TransportError, httpx.HTTPStatusError):
                if attempt == 3:
                    raise RuntimeError(f"Cannot inspect {object_key}") from None
                time.sleep(2 * (attempt + 1))
        return False

    if exists():
        return index, "skipped"
    if trace:
        print(index, "HEAD missing; size", size, flush=True)

    direct = size <= 1024 * 1024
    for attempt in range(4):
        try:
            if direct:
                if trace:
                    print(index, "direct POST", flush=True)
                response = client().post(object_url, headers={**auth, "Content-Type": content_type}, content=path.read_bytes())
                if trace:
                    print(index, "direct status", response.status_code, flush=True)
                if response.status_code in (400, 413):
                    direct = False
                    continue
            else:
                if trace:
                    print(index, "sign POST", flush=True)
                sign_url = API_ROOT + f"/v1/storages/object/upload/sign/{BUCKET}/" + quote(object_key, safe="/")
                signed = client().post(sign_url, headers=auth)
                if trace:
                    print(index, "sign status", signed.status_code, flush=True)
                signed.raise_for_status()
                data = signed.json()
                upload_url = data.get("fullURL") or data.get("url")
                if not upload_url:
                    raise RuntimeError(f"No signed URL for {object_key}")
                response = client().put(urljoin(API_ROOT, upload_url), headers={"Content-Type": content_type}, content=path.read_bytes())
                if trace:
                    print(index, "signed PUT status", response.status_code, flush=True)
            if response.status_code in (200, 201, 204):
                return index, "uploaded"
            if exists():
                return index, "uploaded"
            if response.status_code < 500:
                raise RuntimeError(f"Upload failed for {object_key}: HTTP {response.status_code} {response.text[:160]}")
        except (httpx.TransportError, httpx.HTTPStatusError):
            if exists():
                return index, "uploaded"
            if attempt == 3:
                raise RuntimeError(f"Upload failed repeatedly for {object_key}") from None
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Upload failed repeatedly for {object_key}")


def main():
    files = list(media_files())
    print(f"Inventory: {len(files)} files, {sum(p.stat().st_size for p, _ in files)} bytes", flush=True)
    if not ENV_ID:
        raise RuntimeError("Set CLOUDBASE_ENV_ID")
    start = int(sys.argv[sys.argv.index("--start-index") + 1]) - 1 if "--start-index" in sys.argv else 0
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else len(files) - start
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 4
    key = getpass.getpass("CloudBase server API key: ")
    tasks = list(enumerate(files[start:start + limit], start + 1))
    uploaded = skipped = 0
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(upload_one, task, key) for task in tasks]
        for future in as_completed(futures):
            index, status = future.result()
            uploaded += status == "uploaded"
            skipped += status == "skipped"
            done = uploaded + skipped
            if done % 25 == 0 or done == len(tasks):
                print(f"{done}/{len(tasks)} done: {uploaded} uploaded, {skipped} skipped; last index {index}", flush=True)
    print("Complete", flush=True)


if __name__ == "__main__":
    main()
