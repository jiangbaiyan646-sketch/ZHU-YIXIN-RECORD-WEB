import gzip
import json
from unittest.mock import Mock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware
from app.public_archive import ArchiveMiddleware, CloudState
from app import private_cos


def test_archive_authorized_edit_and_sections(tmp_path, monkeypatch):
    monkeypatch.delenv("CLOUDBASE_ENV_ID",raising=False)
    entries = {"/messages":["messages","items.gz","text/html"],
               "/archive/gallery/0.json":["messages","items.gz","application/json"],
               "/stages":["stages","items.gz","text/html"],
               "/archive/stages.json":["stages","items.gz","application/json"]}
    (tmp_path/"catalog.json").write_text(json.dumps({"files":entries,"revision":"test"}))
    (tmp_path/"items.gz").write_bytes(gzip.compress(b"snapshot"))
    app=FastAPI()
    state=Mock()
    stale=set()
    state.active.side_effect=lambda section,revision: section not in stale
    state.invalidate.side_effect=stale.add
    app.add_middleware(ArchiveMiddleware,root=tmp_path,state=state)
    app.add_middleware(SessionMiddleware,secret_key="test")
    from fastapi import Request
    @app.get("/login")
    def login(request:Request):
        request.session["is_admin"]=True

    @app.get("/stages")
    def live():
        return {"title":"new"}

    @app.post("/admin/import")
    def edit():
        return {"ok":True}

    with TestClient(app) as client:
        assert client.get("/stages").text=="snapshot"
        assert client.get("/messages",headers={"accept-encoding":"identity"}).text=="snapshot"
        assert client.get("/catalog.json").status_code==404
        assert client.post("/admin/import").status_code==401
        assert not stale
        client.get("/login")
        assert client.post("/admin/import").status_code==200
        assert client.get("/stages").json()=={"title":"new"}
        assert client.get("/archive/stages.json").status_code==410
        assert client.get("/archive/gallery/0.json").text=="snapshot"
        assert client.get("/messages").text=="snapshot"
        state.invalidate.side_effect=OSError()
        assert client.post("/admin/import").status_code==503


def test_revision_and_restart(monkeypatch):
    import io
    store={"archive-state/messages.txt":b"test"}
    client=Mock()
    client.get_object.side_effect=lambda **kw: {"Body":Mock(get_raw_stream=lambda:io.BytesIO(store[kw["Key"]]))}
    monkeypatch.setattr(private_cos,"client",lambda:client)
    monkeypatch.setattr(private_cos,"put",lambda key,data,mime:store.update({key:data}))
    state=CloudState()
    assert state.active("messages","test")
    assert not state.active("messages","old")
    assert state.active("messages","test")
    assert client.get_object.call_count==1
    state.invalidate("messages")
    assert not CloudState().active("messages","test")
    assert not state.active("messages","test")
    assert not state.active("weibo","test")
