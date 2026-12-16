"""Optional published snapshots. Only files named by the generated catalog are served."""
import gzip
import json
import struct
import re
import time
from pathlib import Path
from threading import Lock

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, Response

from . import private_cos
from .auth import require_admin


def edited_section(path):
    for prefix, section in (("import","stages"), ("stages","stages"),
                            ("message-import","messages"), ("message-avatars","messages"),
                            ("chronicle","chronicle"), ("weibo","weibo")):
        route = "/admin/" + prefix
        if path == route or path.startswith(route + "/"):
            return section


class CloudState:
    """A section must explicitly match its published revision. Edits revoke it across replicas."""
    def __init__(self):
        self.cache = {}
        self.lock = Lock()

    @staticmethod
    def key(section):
        return "archive-state/" + section + ".txt"

    def active(self, section, revision):
        if section == "home":
            return True
        with self.lock:
            expires, value = self.cache.get(section, (0, ""))
            if time.monotonic() >= expires:
                try:
                    result = private_cos.client().get_object(Bucket=private_cos.BUCKET, Key=self.key(section))
                    with result["Body"].get_raw_stream() as stream:
                        value = stream.read(128).decode("ascii")
                except Exception:
                    value = ""
                self.cache[section] = (time.monotonic()+10, value)
            return value == revision

    def invalidate(self, section):
        with self.lock:
            self.cache.pop(section, None)
            private_cos.put(self.key(section), b"dynamic", "text/plain")


class ArchiveMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, root, state=None):
        super().__init__(app)
        self.root = Path(root)
        catalog = json.loads((self.root/"catalog.json").read_bytes())
        self.entries = catalog["files"]
        self.revision = catalog["revision"]
        self.state = state or CloudState()

    def select_rows(self, indices):
        rows = []
        with (self.root/"offsets.bin").open("rb") as offsets, (self.root/"rows.bin").open("rb") as data:
            for index in indices:
                offsets.seek(index * 8)
                pair = offsets.read(16)
                if len(pair) != 16:
                    return Response(status_code=400)
                start,end = struct.unpack("<QQ",pair)
                data.seek(start)
                rows.append(data.read(end-start))
        return Response(b"["+b",".join(rows)+b"]",media_type="application/json",
                        headers={"Cache-Control":"no-store"})

    async def dispatch(self, request, call_next):
        path = request.url.path
        if request.method in ("POST","PUT","PATCH","DELETE"):
            section = edited_section(path)
            if section:
                try:
                    require_admin(request)
                except HTTPException:
                    return Response(status_code=401)
                try:
                    await run_in_threadpool(self.state.invalidate, section)
                except Exception:
                    return Response('{"detail":"无法更新发布状态，已暂停写入"}',
                                    status_code=503, media_type="application/json")
            return await call_next(request)
        entry = self.entries.get(path)
        if path == "/archive/messages/selection" and request.method == "GET":
            values = request.query_params.get("ids","")
            if not re.fullmatch(r"[0-9]{1,8}(?:,[0-9]{1,8}){0,99}", values):
                return Response(status_code=400)
            indices = [int(i) for i in values.split(",")]
            if len(set(indices)) != len(indices):
                return Response(status_code=400)
            if not await run_in_threadpool(self.state.active, "messages", self.revision):
                return Response(status_code=410)
            return await run_in_threadpool(self.select_rows, indices)
        if request.method not in ("GET","HEAD") or not entry:
            return await call_next(request)
        section, filename, mime = entry
        if not await run_in_threadpool(self.state.active, section, self.revision):
            if path.startswith(("/archive/", "/thumbs/")):
                return Response(status_code=410, headers={"Cache-Control":"no-store"})
            return await call_next(request)
        headers = {"Cache-Control":"no-cache", "Vary":"Accept-Encoding"}
        file = self.root / filename
        if filename.endswith(".gz"):
            if "gzip" not in request.headers.get("accept-encoding",""):
                raw = await run_in_threadpool(lambda: gzip.decompress(file.read_bytes()))
                return Response(raw, media_type=mime, headers=headers)
            headers["Content-Encoding"] = "gzip"
        return FileResponse(file, media_type=mime, headers=headers)
