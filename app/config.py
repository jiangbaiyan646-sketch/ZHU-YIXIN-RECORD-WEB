from pathlib import Path
import os
import secrets

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "stages.db"
WEIBO_MEDIA_ROOT = Path(os.getenv("WEIBO_MEDIA_ROOT", str(PROJECT_ROOT / "data" / "weibo-media")))
WEIBO_MEDIA_MAX_BYTES = int(os.getenv("WEIBO_MEDIA_MAX_BYTES", str(50 * 1024 * 1024)))
CHRONICLE_MEDIA_ROOT = Path(os.getenv("CHRONICLE_MEDIA_ROOT", str(PROJECT_ROOT / "data" / "chronicle-media")))
CHRONICLE_MEDIA_MAX_BYTES = int(os.getenv("CHRONICLE_MEDIA_MAX_BYTES", str(20 * 1024 * 1024)))
DEFAULT_SESSION_SECRET = "development-only-change-me"
MESSAGE_ROOM_ID = "1279521"
ZHU_YIXIN_EXPORT_SENDER_ID = "530452"


def load_local_env(env_path: Path | None = None) -> None:
    """Load the project's .env file without overwriting explicit environment variables."""
    load_dotenv(dotenv_path=env_path or PROJECT_ROOT / ".env", override=False)


load_local_env()


def get_session_settings() -> tuple[str, bool]:
    configured = os.getenv("SESSION_SECRET")
    if os.getenv("APP_ENV", "development").lower() == "production" and not configured:
        raise RuntimeError("生产环境必须设置 SESSION_SECRET")
    secret = configured or secrets.token_urlsafe(32)
    https_only = os.getenv("SESSION_HTTPS_ONLY", "").lower() in {"1", "true", "yes"}
    if os.getenv("APP_ENV", "development").lower() == "production":
        https_only = True
    return secret, https_only
