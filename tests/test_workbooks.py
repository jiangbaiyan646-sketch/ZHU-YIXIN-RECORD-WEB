import io
from pathlib import Path
import sqlite3
from unittest.mock import Mock
import pytest
from openpyxl import Workbook

from app import private_cos, workbooks, cloudbase_storage
from app.db import list_stage_records


def excel(name):
    book = Workbook()
    book.active.append(["日期","队伍","公演名称","曲目名称","备注"])
    book.active.append(["2026-12-01","X","Show",name,""])
    data = io.BytesIO()
    book.save(data)
    return data.getvalue()


def test_two_authenticated_originals_and_rollback(client):
    endpoint = "/admin/workbooks/"
    assert client.get(endpoint+"current").status_code == 401
    client.post("/admin/login",data={"username":"admin","password":"secret"})
    assert client.get(endpoint+"current").status_code == 404
    data = [excel(n) for n in ["A","B","C"]]
    for i,raw in enumerate(data):
        result = client.post("/admin/import",files={"file":("test.xlsx",raw)})
        assert result.status_code == 200
        assert client.get(endpoint+"current").content == raw
        if i:
            assert client.get(endpoint+"previous").content == data[i-1]
    assert client.post("/admin/import",files={"file":("bad.xlsx",b"broken")}).status_code == 422
    with sqlite3.connect(client.db_path) as conn:
        conn.execute("""CREATE TRIGGER block_stage BEFORE INSERT ON stage_records
                        BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
    from app.importer import import_workbook
    path = Path(client.db_path).with_suffix(".xlsx")
    path.write_bytes(data[0])
    with pytest.raises(sqlite3.IntegrityError):
        import_workbook(str(path),str(client.db_path))
    assert [r.song_name for r in list_stage_records(client.db_path)] == ["C"]
    assert client.get(endpoint+"current").content == data[2]
    assert client.get(endpoint+"previous").content == data[1]
    assert client.get(endpoint+"unknown").status_code == 404
    with sqlite3.connect(client.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM stage_workbooks").fetchone()[0] == 2


def test_private_cos_order_and_isolation(tmp_path,monkeypatch):
    monkeypatch.setenv("MEDIA_BACKEND","cos")
    cos,pg = Mock(),Mock()
    monkeypatch.setattr(private_cos,"client",lambda:cos)
    path=tmp_path/"source.xls"
    path.write_bytes(b"original")
    rows=[["2026-01-01","X","Test","","",None]]
    cos.put_object.side_effect=OSError()
    with pytest.raises(workbooks.BackupError):
        workbooks.replace_cloud(pg,path,rows)
    pg.call_rpc.assert_not_called()
    cos.put_object.side_effect=None
    pg.call_rpc.side_effect=TimeoutError()
    with pytest.raises(workbooks.BackupError):
        workbooks.replace_cloud(pg,path,rows)
    cos.delete_object.assert_not_called()
    pg.call_rpc.side_effect=None
    expired="backups/excel/"+("a"*32)+".xlsx"
    pg.call_rpc.return_value={"count":1,"expired":expired}
    workbooks.replace_cloud(pg,path,rows)
    key=cos.put_object.call_args.kwargs["Key"]
    assert key.endswith(".xls") and cos.put_object.call_args.kwargs["ACL"]=="private"
    pg.call_rpc.assert_called_with("app_replace_stages",{"payload":{"key":key,"rows":rows}})
    cos.delete_object.assert_called_once_with(Bucket=private_cos.BUCKET,Key=expired)
    for bad in [key,"quiz-media/../"+key,"quiz-media/%2e%2e/secret","weibo-media//a.jpg"]:
        with pytest.raises(ValueError):
            cloudbase_storage.object_url(bad)
    for group in private_cos.MEDIA:
        key=group+"/abc.jpg"
        cloudbase_storage.upload_bytes(key,b"abc","image/jpeg")
        assert cos.put_object.call_args.kwargs["Key"]==key
        cloudbase_storage.object_url(key)
        assert cos.get_presigned_url.call_args.kwargs["Key"]==key
        cloudbase_storage.delete_object(key)
        assert cos.delete_object.call_args.kwargs["Key"]==key


def test_yaya_preserves_gif_and_rejects_other_hosts(monkeypatch):
    from app import yaya_cos
    cos = Mock()
    monkeypatch.setattr(private_cos,"client",lambda:cos)
    url="https://source3.48.cn/avatar/2026/abc.gif"
    assert yaya_cos.key_for("https://example.org/avatar/x.gif") is None
    assert yaya_cos.key_for("https://source3.48.cn/../x.gif") is None
    key=yaya_cos.key_for(url)
    yaya_cos.store(key,b"GIF89aexample")
    assert cos.put_object.call_args.kwargs["ContentType"]=="image/gif"
    assert yaya_cos.cached_url(url)=="/admin/"+key
    yaya_cos.exists.cache_clear()
