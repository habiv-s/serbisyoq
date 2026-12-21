"""Application settings loaded from environment variables (and an optional `.env` file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_DIR = ROOT_DIR / "app"


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE per line) so no extra dependency is needed."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _resolve(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else ROOT_DIR / path


@dataclass(frozen=True)
class Settings:
    host: str = _env("HOST", "127.0.0.1")
    port: int = int(_env("PORT", "8000"))
    reload: bool = _env("RELOAD", "true").lower() in {"1", "true", "yes"}
    secret_key: str = _env("SECRET_KEY", "change-this-dev-secret-key")

    db_path: Path = _resolve(_env("SERBISYOQ_DB_PATH", "data/serbisyoq.db"))
    uploads_dir: Path = APP_DIR / "static" / "uploads"
    max_upload_mb: int = 50

    default_admin_username: str = _env("DEFAULT_ADMIN_USERNAME", "admin")
    default_admin_password: str = _env("DEFAULT_ADMIN_PASSWORD", "peso-admin-2026")

    sms_provider: str = _env("SMS_PROVIDER", "simulated")
    sms_webhook_url: str = _env("SMS_WEBHOOK_URL", "")

    smtp_host: str = _env("SMTP_HOST", "")
    smtp_port: int = int(_env("SMTP_PORT", "587"))
    smtp_user: str = _env("SMTP_USER", "")
    smtp_pass: str = _env("SMTP_PASS", "")
    smtp_from: str = _env("SMTP_FROM", "SerbisyoQ PESO <noreply@serbisyoq.local>")
    email_webhook_url: str = _env("EMAIL_WEBHOOK_URL", "")
    email_webhook_secret: str = _env("EMAIL_WEBHOOK_SECRET", "")


settings = Settings()
