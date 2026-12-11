"""Anti-enumeration codes, PII masking, CSV injection sanitization, and safe URL checks."""

from __future__ import annotations

import secrets
from typing import Optional

SAFE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_secure_code(prefix: str = "LZC", length: int = 6) -> str:
    """Generate a non-enumerable code like LZC-7K4M9P or CLS-9R2T5W."""
    suffix = "".join(secrets.choice(SAFE_ALPHABET) for _ in range(length))
    return f"{prefix}-{suffix}"


def mask_name(full_name: str) -> str:
    """Mask customer full name on public tracking pages (e.g. 'Rina Putri' -> 'Rina ***')."""
    cleaned = (full_name or "").strip()
    if not cleaned:
        return "Pelanggan ***"
    first = cleaned.split()[0]
    if len(first) <= 2:
        return f"{first[0]}***"
    return f"{first} ***"


def mask_phone(phone: str) -> str:
    """Mask phone number on public tracking pages (e.g. '081234567890' -> '0812****890')."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) < 7:
        return "****"
    return f"{digits[:4]}****{digits[-3:]}"


def sanitize_csv_cell(value: object) -> str:
    """Prevent CSV formula injection (OWASP) by prefixing dangerous leading characters."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def clean_text(value: Optional[str], max_len: int = 200) -> str:
    """Collapse whitespace/control characters and cap the length of user-provided text."""
    cleaned = " ".join((value or "").split())
    return cleaned[:max_len]


def is_safe_image_url(url: Optional[str]) -> bool:
    """Allow only local /static/ or https:// image URLs."""
    if not url:
        return False
    val = url.strip()
    if ".." in val or val.startswith("//"):
        return False
    return val.startswith("/static/") or val.startswith("https://")
