"""Build a CloudRun staging directory offline, never copy local databases or credentials."""
import gzip
import hashlib
import json
import re
import shutil
import tempfile
import struct
from pathlib import Path
from .local_files import ROOT, WORK, prepare


def package():
    prepare()
    from app.main import app, DB_PATH
    from . import local_archive as archive
    target = Path(tempfile.mkdtemp(dir=WORK, prefix="release-"))
    shutil.copyfile(ROOT/"Dockerfile",target/"Dockerfile")
    shutil.copyfile(ROOT/"pyproject.toml",target/"pyproject.toml")
    shutil.copytree(ROOT/"app",target/"app",
                    ignore=shutil.ignore_patterns("public_export","__pycache__","*.pyc",".env*","*.sqlite","*.db"))
    bundle = target/"app"/"public_export"
    bundle.mkdir()
    files = {}

    def add(url, path, section, mime):
        raw = path.read_bytes()
        name = hashlib.sha256(raw).hexdigest()
        if mime != "image/webp":
            raw = gzip.compress(raw, compresslevel=5, mtime=0)
            name += ".gz"
        (bundle/name).write_bytes(raw)
        files[url] = (section, name, mime)

    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        original = archive.PUBLIC
        archive.PUBLIC = Path(tmp)
        try:
            pages = archive.build(app, DB_PATH)
            # One request can retrieve sparse search results from many different days.
            folder = archive.PUBLIC/"archive"/"messages"
            total = json.loads((folder/"index.json").read_bytes())["total"]
            with (bundle/"rows.bin").open("wb") as data, (bundle/"offsets.bin").open("wb") as offsets:
                for n in range((total+archive.CHUNK-1)//archive.CHUNK):
                    for row in json.loads((folder/f"{n}.json").read_bytes()):
                        offsets.write(struct.pack("<Q",data.tell()))
                        data.write(json.dumps(row,separators=(",",":"),ensure_ascii=False).encode())
                offsets.write(struct.pack("<Q",data.tell()))
                assert offsets.tell() == (total+1)*8
            for url, page in pages.items():
                if url == "/messages":
                    page.write_text(page.read_text(encoding="utf-8").replace(
                        '<script src="/static/archive.js"', '<script data-selection="1" src="/static/archive.js"'),encoding="utf-8")
                add(url, page, url.split("/")[1] or "home", "text/html")
            for path in (archive.PUBLIC/"archive").rglob("*"):
                if not path.is_file():
                    continue
                url = "/" + path.relative_to(archive.PUBLIC).as_posix()
                if path.suffix == ".js":
                    add(url, path, "home", "application/javascript")
                    continue
                if path.suffix != ".json":
                    raise ValueError("Unexpected output type")
                section = url.split("/")[2].split(".")[0]
                if section == "gallery":
                    section = "messages"
                if section not in {"stages","messages","weibo","chronicle"}:
                    raise ValueError("Unexpected archive section")
                add(url, path, section, "application/json")
                if path.name == "posts.json":
                    for post in json.loads(path.read_bytes()):
                        for item in post["media"]:
                            thumb = item.get("thumbnail")
                            if thumb and re.fullmatch(r"/thumbs/weibo-media/[\w/-]+\.\w+\.webp",thumb):
                                add(thumb, WORK/thumb[1:], "weibo", "image/webp")
        finally:
            archive.PUBLIC = original
    revision = hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
    (bundle/"catalog.json").write_text(json.dumps(dict(revision=revision,files=files)),encoding="utf-8")
    print(target, len(files), "files", revision)
    return target


if __name__ == "__main__":
    package()
