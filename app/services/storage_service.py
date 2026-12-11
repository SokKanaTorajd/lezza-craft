"""Image storage: Vercel Blob (object storage) in production, local folder fallback in development.

Images are NEVER stored as BLOBs in the database and NEVER written to Vercel's ephemeral filesystem.
The database only keeps the resulting public URL.
"""

from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.request
from typing import Optional

from app.config import settings

MAX_IMAGE_BYTES = 3 * 1024 * 1024  # 3 MB
EXT_BY_MIME = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
BLOB_API_URL = "https://blob.vercel-storage.com"


def detect_image_mime(data: bytes) -> Optional[str]:
    if len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _upload_to_vercel_blob(path: str, raw: bytes, mime: str) -> str:
    req = urllib.request.Request(
        f"{BLOB_API_URL}/{path}",
        data=raw,
        method="PUT",
        headers={
            "Authorization": f"Bearer {settings.BLOB_READ_WRITE_TOKEN}",
            "x-api-version": "7",
            "x-content-type": mime,
            "x-add-random-suffix": "1",
            "x-cache-control-max-age": "31536000",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 (fixed https host)
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ValueError("Gagal mengunggah foto ke penyimpanan cloud. Coba lagi.") from exc
    url = payload.get("url")
    if not url or not str(url).startswith("https://"):
        raise ValueError("Penyimpanan cloud tidak mengembalikan URL yang valid.")
    return str(url)


def store_image(*, raw: bytes, folder: str) -> str:
    """Validate (magic bytes, max 3 MB) and store an image. Returns the public URL to save in the DB."""
    if not raw:
        raise ValueError("File foto kosong.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Ukuran foto maksimal 3 MB.")
    mime = detect_image_mime(raw)
    if not mime:
        raise ValueError("Format foto harus JPEG, PNG, atau WebP yang valid.")

    name = f"{secrets.token_hex(8)}.{EXT_BY_MIME[mime]}"
    path = f"{folder}/{name}"

    if settings.BLOB_READ_WRITE_TOKEN:
        return _upload_to_vercel_blob(path, raw, mime)

    if settings.IS_VERCEL:
        raise ValueError("Penyimpanan foto belum dikonfigurasi (BLOB_READ_WRITE_TOKEN).")

    # Local development fallback (git-ignored folder static/uploads)
    target = settings.UPLOAD_DIR / folder
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_bytes(raw)
    return f"/static/uploads/{path}"
