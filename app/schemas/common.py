"""Shared Pydantic validation helpers (Indonesian phone normalization & WIB)."""

from __future__ import annotations

import re


def normalize_id_phone(raw: str) -> str:
    """Normalize Indonesian WhatsApp phone number to 08xxxxxxxx or 628xxxxxxxx format."""
    digits = re.sub(r"\D+", "", (raw or "").strip())
    if digits.startswith("62"):
        digits = "0" + digits[2:]
    if len(digits) < 9 or len(digits) > 15 or not digits.startswith("0"):
        raise ValueError("Nomor WhatsApp tidak valid. Gunakan format 08xxxxxxxxxx.")
    return digits


def phone_to_wa_number(phone: str) -> str:
    """Convert normalized 08xxx phone into 628xxx for wa.me links."""
    digits = re.sub(r"\D+", "", (phone or "").strip())
    if digits.startswith("0"):
        return "62" + digits[1:]
    if digits.startswith("62"):
        return digits
    return "62" + digits
