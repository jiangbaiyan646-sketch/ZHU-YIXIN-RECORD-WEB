import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.db import init_db
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "stages.db"
    init_db(str(db_path))
    monkeypatch.setenv("STAGE_DB_PATH", str(db_path))
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password("secret"))
    from app import routes_admin
    from app import main as main_module

    routes_admin.DB_PATH = str(db_path)
    main_module.DB_PATH = str(db_path)
    test_client = TestClient(app, follow_redirects=False)
    test_client.db_path = str(db_path)
    return test_client
