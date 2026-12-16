"""Explicit download step only. Preview startup never fetches avatars."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import re
import sqlite3
import subprocess
from PIL import Image
from .local_files import WORK

folder = WORK / 'message-avatar-media' / 'yaya'


def download(url):
    if not re.fullmatch(r'https://source3\.48\.cn/[a-zA-Z0-9/_-]+\.(?:jpg|jpeg|gif|png|webp)', url, re.I):
        return None
    digest = sha256(url.encode()).hexdigest()
    try:
        existing = next((p for p in folder.glob(digest + '.*') if p.suffix != '.partial'), None)
        raw = existing.read_bytes() if existing else subprocess.check_output([
            'curl.exe','-q','-fsS','--retry','2','--max-time','25','--max-filesize','10485760',url])
        with Image.open(BytesIO(raw)) as image:
            suffix = {'JPEG':'jpg','GIF':'gif','PNG':'png','WEBP':'webp'}[image.format]
            frames = getattr(image, 'n_frames', 1)
            for index in range(frames):
                image.seek(index)
                image.load()
            print(url.split('/')[-1][:10], suffix, frames, len(raw))
        path = folder / (digest + '.' + suffix)
        if not existing:
            tmp = path.with_suffix('.partial')
            tmp.write_bytes(raw)
            tmp.replace(path)
        return 'yaya/' + path.name
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print('下载或校验失败', type(exc).__name__)
        return None


if __name__ == '__main__':
    folder.mkdir(exist_ok=True)
    with sqlite3.connect((WORK/'stages.db').as_uri()+'?mode=ro', uri=True) as db:
        urls = [row[0] for row in db.execute("SELECT DISTINCT sender_avatar_url FROM messages WHERE origin='yaya_msg' AND sender_avatar_url IS NOT NULL")]
    with ThreadPoolExecutor(max_workers=4) as pool:
        mapping = {url:path for url,path in zip(urls,pool.map(download,urls)) if path}
    tmp = WORK/'yaya-map.tmp'
    tmp.write_text(json.dumps(mapping,indent=2),encoding='utf-8')
    tmp.replace(WORK/'yaya-map.json')
    print('完成',len(mapping),'/',len(urls))
