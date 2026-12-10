import pytest

from app.config import get_session_settings, load_local_env


def test_missing_session_secret_is_not_a_known_default(monkeypatch):
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)

    secret, https_only = get_session_settings()

    assert secret != "development-only-change-me"
    assert len(secret) >= 32
    assert https_only is False


def test_production_requires_explicit_session_secret(monkeypatch):
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    monkeypatch.setenv("APP_ENV", "production")

    with pytest.raises(RuntimeError):
        get_session_settings()


def test_load_local_env_reads_project_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ADMIN_USERNAME=admin-from-file\n"
        "ADMIN_PASSWORD_HASH=hash-from-file\n"
        "SESSION_SECRET=secret-from-file\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("SESSION_SECRET", raising=False)

    load_local_env(env_file)

    assert __import__("os").environ["ADMIN_USERNAME"] == "admin-from-file"
    assert __import__("os").environ["ADMIN_PASSWORD_HASH"] == "hash-from-file"
    assert __import__("os").environ["SESSION_SECRET"] == "secret-from-file"
