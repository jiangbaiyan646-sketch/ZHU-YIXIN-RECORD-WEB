"""Isolate all preview writes from the restored backup and CloudBase."""
import os
from pathlib import Path
import secrets
import shutil

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data" / "local-preview"
SOURCE = ROOT / "data" / "backup-restored-20261207" / "data"
MEDIA = ("weibo-media", "quiz-media", "chronicle-media", "message-avatar-media")


def prepare():
    os.chdir(ROOT)
    os.environ["MEDIA_BACKEND"] = "local"
    os.environ["PUBLIC_ARCHIVE"] = "0"
    os.environ.update(CLOUDBASE_ENV_ID="", CLOUDBASE_API_KEY="", PYTHON_DOTENV_DISABLED="1",
                      APP_ENV="development", SESSION_HTTPS_ONLY="0", SESSION_SECRET=secrets.token_urlsafe(),
                      STAGE_DB_PATH=str(WORK / "stages.db"), QUIZ_DB_PATH=str(WORK / "quiz.sqlite"))
    WORK.mkdir(exist_ok=True)
    os.environ['LOCAL_YAYA_MAP'] = str(WORK / 'yaya-map.json')
    for name in (*MEDIA, "stages.db", "quiz.sqlite"):
        dest = WORK / name
        if name in MEDIA:
            os.environ[name.upper().replace("-", "_") + "_ROOT"] = str(dest)
        if dest.exists():
            continue
        temp = WORK / (name + ".partial")
        if name in MEDIA:
            shutil.copytree(SOURCE / name, temp, dirs_exist_ok=True)
        else:
            shutil.copyfile(SOURCE / name, temp)
        temp.rename(dest)


def thumbnail(file):
    from PIL import Image, ImageOps
    target = WORK / "thumbs" / (file.relative_to(WORK).as_posix() + ".webp")
    if target.exists() and target.stat().st_mtime >= file.stat().st_mtime:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(file) as im:
        im.thumbnail((480, 480), Image.Resampling.LANCZOS)
        preview = ImageOps.exif_transpose(im)
        tmp = target.with_suffix(".part")
        preview.save(tmp, "WEBP", quality=78, method=2)
        tmp.replace(target)


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    prepare()
    files = [p for p in (WORK / "weibo-media").rglob("*") if p.is_file()]
    def build(p):
        try:
            thumbnail(p)
        except (OSError, ValueError) as exc:
            print(p.name, type(exc).__name__)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, _ in enumerate(pool.map(build, files), 1):
            if i % 500 == 0:
                print(i, "/", len(files), flush=True)
    print("已完成缩略图处理", len(files))
