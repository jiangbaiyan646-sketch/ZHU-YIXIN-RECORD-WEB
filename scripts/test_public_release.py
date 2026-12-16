"""Exercise a staged artifact on loopback with a throwaway database and mocked COS."""
import os
import gc
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import Mock

from .local_files import prepare, WORK, ROOT
import httpx
import uvicorn


def check(target):
    prepare()
    sys.path.insert(0,str(target))
    os.chdir(target)
    with tempfile.TemporaryDirectory(dir=WORK) as sandbox:
        testdb = Path(sandbox)/"stages.db"
        shutil.copyfile(WORK/"stages.db",testdb)
        os.environ.update(STAGE_DB_PATH=str(testdb),QUIZ_DB_PATH=str(Path(sandbox)/"quiz.sqlite"))
        from app.auth import hash_password
        os.environ.update(ADMIN_USERNAME="test",ADMIN_PASSWORD_HASH=hash_password("test"))
        from app.main import app
        assert Path(sys.modules["app.main"].__file__).resolve().parent == target/"app"
        from app.public_archive import ArchiveMiddleware
        from starlette.middleware.sessions import SessionMiddleware
        from fastapi import FastAPI
        state = Mock()
        invalid = set()
        state.active.side_effect = lambda section,revision: section not in invalid
        state.invalidate.side_effect = invalid.add
        server = FastAPI()
        server.mount("/",app)
        server.add_middleware(ArchiveMiddleware,root=target/"app"/"public_export",state=state)
        server.add_middleware(SessionMiddleware,secret_key=os.environ["SESSION_SECRET"])
        real = sqlite3.connect
        reads = []
        def track(*args, **kwargs):
            c = real(*args, **kwargs)
            c.set_trace_callback(lambda s: reads.append(1) if s.strip().startswith("SELECT") else None)
            return c
        sqlite3.connect = track
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = str(sock.getsockname()[1])
            runner = uvicorn.Server(uvicorn.Config(server,log_level="error",access_log=False))
            thread = threading.Thread(target=runner.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if runner.started: break
                    time.sleep(.05)
                with httpx.Client(base_url="http://127.0.0.1:"+port,trust_env=False,timeout=20) as client:
                    for page in ["/","/messages","/weibo","/weibo/account-a2286c5a","/weibo/account-f5b74166","/chronicle","/chronicle/photos","/stages"]:
                        assert "/static/archive.js" in client.get(page).raise_for_status().text
                    assert client.get("/admin/workbooks/current").status_code==401
                    for path in ["/data/stages.db","/catalog.json","/archive/../stages.db","/public_export/catalog.json","/archive/rows.bin"]:
                        assert client.get(path).status_code==404
                    assert 'data-selection="1"' in client.get("/messages").text
                    for invalid_ids in ["0,0","0,-1","99999999",",".join(map(str,range(101)))]:
                        assert client.get("/archive/messages/selection",params={"ids":invalid_ids}).status_code==400
                    env=dict(os.environ,TEST_PORT=port)
                    subprocess.run(["node","scripts/check_static_only.cjs"],cwd=ROOT,env=env,check=True)
                    print("SQL reads for static pages, paging, search:",len(reads))
                    assert not reads
                    subprocess.run(["node","scripts/check_archive.cjs"],cwd=ROOT,env=env,check=True)
                    before=len(client.get("/archive/stages.json").json())
                    assert client.post("/admin/login",data={"username":"test","password":"test"}).status_code==303
                    response=client.post("/admin/stages",json={"date":"2018-01-01","team":"X","show_name":"Test","song_name":"Only in sandbox"})
                    assert response.status_code==201,response.status_code
                    assert client.get("/archive/stages.json").status_code==410
                    assert len(client.get("/api/stages").json())==before+1
                    reads.clear()
                    assert client.get("/archive/messages/0.json").status_code==200
                    assert client.get("/archive/weibo/account-a2286c5a/posts.json").status_code==200
                    assert not reads
                    print("Isolated update passed",before,before+1)
            finally:
                sqlite3.connect = real
                runner.should_exit=True
                thread.join(5)
                os.chdir(ROOT)
                # sqlite3 connection/callback cycles can hold Windows file handles.
                gc.collect()


if __name__=="__main__":
    check(Path(sys.argv[1]).resolve())
