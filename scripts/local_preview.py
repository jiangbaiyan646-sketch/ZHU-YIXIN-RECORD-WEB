"""Loopback-only preview. No CloudBase credentials or cloud login needed."""
import os
import secrets
import sys
from .local_files import WORK, SOURCE, prepare


def make_preview(use_cos=False):
    prepare()
    from app.auth import hash_password
    credentials = WORK / '本地登录.txt'
    if not credentials.exists():
        credentials.write_text('账号 local\n密码 ' + secrets.token_urlsafe(18) + '\n', encoding='utf-8')
    os.environ.update(ADMIN_USERNAME='local', ADMIN_PASSWORD_HASH=hash_password(
        credentials.read_text(encoding='utf-8').splitlines()[1].split()[1]))
    from app.main import app, DB_PATH
    from .local_archive import build, PUBLIC, write
    from app.routes_public import public_records
    from app.public_archive import edited_section
    from fastapi import FastAPI
    from fastapi.responses import FileResponse, RedirectResponse, Response
    from fastapi.staticfiles import StaticFiles
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    from starlette.middleware.gzip import GZipMiddleware

    print('正在生成本机预览，请稍候…')
    pages = build(app, DB_PATH)
    sign = None
    if use_cos:
        from .private_media import signer
        sign = signer(SOURCE)
    preview = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    preview.mount('/archive', StaticFiles(directory=PUBLIC/'archive'))
    preview.mount('/thumbs', StaticFiles(directory=WORK/'thumbs', check_dir=False))
    preview.mount('/', app)
    dirty = set()

    @preview.middleware('http')
    async def serve(request, call_next):
        path = request.url.path
        if request.method == 'GET':
            section = path.split('/')[1]
            if section not in dirty and path in pages:
                return FileResponse(pages[path], headers={'Cache-Control':'no-store'})
            if path.startswith('/archive/'):
                resource = path.split('/')[2].split('.')[0]
                if ('messages' if resource == 'gallery' else resource) in dirty:
                    return Response(status_code=410, headers={'Cache-Control':'no-store'})
            if sign:
                link = sign(path)
                if link:
                    return RedirectResponse(link, headers={'Cache-Control':'no-store'})
        response = await call_next(request)
        if request.method in ('POST','PUT','DELETE','PATCH') and 200 <= response.status_code < 400:
            section = edited_section(path)
            if section == 'stages':
                try:
                    write('stages', public_records(DB_PATH))
                    dirty.discard(section)
                except OSError:
                    dirty.add(section)
            elif section:
                dirty.add(section)
        return response

    preview.add_middleware(GZipMiddleware, minimum_size=1024)
    preview.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost','127.0.0.1'])
    return preview


if __name__ == '__main__':
    import uvicorn
    server = make_preview('--cos' in sys.argv)
    print('请打开 http://127.0.0.1:8765/   关闭窗口即可停止预览')
    uvicorn.run(server, host='127.0.0.1', port=8765, access_log=False)
