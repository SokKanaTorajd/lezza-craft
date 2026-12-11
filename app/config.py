"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env.local")
load_dotenv(BASE_DIR / ".env")


def _normalize_pg_url(raw: str) -> str:
    url = raw.strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    """Centralized runtime settings for Lezza Craft."""

    def __init__(self) -> None:
        self.ENV: str = os.getenv("ENV", "development").strip().lower()
        self.IS_PRODUCTION: bool = self.ENV == "production"
        self.IS_VERCEL: bool = bool(os.getenv("VERCEL"))

        raw_db_url = _normalize_pg_url(os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "")
        default_sqlite_path = Path("/tmp/lezza_craft_dev.db") if self.IS_VERCEL else (BASE_DIR / "local_dev.db")
        self.DATABASE_URL: str = raw_db_url or f"sqlite:///{default_sqlite_path}"
        self.IS_POSTGRES: bool = self.DATABASE_URL.startswith("postgresql")

        raw_unpooled_url = _normalize_pg_url(
            os.getenv("DATABASE_URL_UNPOOLED") or os.getenv("POSTGRES_URL_NON_POOLING") or ""
        )
        self.DATABASE_URL_UNPOOLED: str = raw_unpooled_url or self.DATABASE_URL

        self.BASE_URL: str = os.getenv("BASE_URL", "").strip().rstrip("/")
        self.ADMIN_PIN: str = os.getenv("ADMIN_PIN", "1234").strip()
        raw_secret = os.getenv("SECRET_KEY", "").strip()
        self.HAS_EXPLICIT_SECRET_KEY: bool = bool(raw_secret)
        self.SECRET_KEY: str = raw_secret or secrets.token_urlsafe(32)

        # Object storage for admin-uploaded images (Vercel Blob). Local dev falls back to UPLOAD_DIR.
        self.BLOB_READ_WRITE_TOKEN: str = os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()
        self.UPLOAD_DIR: Path = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "static" / "uploads")))

        # Demo/dummy data is seeded by default only outside production.
        self.SEED_DEMO_DATA: bool = _env_bool("SEED_DEMO_DATA", not self.IS_PRODUCTION)

        # Default contacts used only to seed the first records / as a last-resort fallback.
        self.DEFAULT_WA_NUMBER: str = (
            os.getenv("ADMIN_WA_NUMBER", "6287835215265").strip().lstrip("+").replace(" ", "").replace("-", "")
        )
        self.DEFAULT_BANK_NAME: str = "BRI"
        self.DEFAULT_BANK_ACCOUNT: str = "002201034195534"
        self.DEFAULT_BANK_HOLDER: str = "Cinantya Sitaresmi"

        self.BRAND_NAME: str = "Lezza Craft"
        self.BRAND_TAGLINE: str = "tiny craft, sweet moment."
        self.BRAND_LOCATION: str = "Situbondo, Jawa Timur"
        self.INSTAGRAM_HANDLE: str = "@lezza.craf"
        self.INSTAGRAM_URL: str = "https://instagram.com/lezza.craf"

        self.ADMIN_COOKIE_NAME: str = "lezza_admin_session"
        self.SESSION_MAX_AGE_SECONDS: int = 12 * 60 * 60
        self.LOGIN_MAX_ATTEMPTS: int = 5
        self.LOGIN_WINDOW_MINUTES: int = 15


settings = Settings()
