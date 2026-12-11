"""Formatting helpers for IDR currency, WIB dates, slugs, and status metadata."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

WIB_TZ = timezone(timedelta(hours=7))

ID_MONTHS = [
    "", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
]


def format_idr(amount: int) -> str:
    val = int(amount or 0)
    return f"Rp {val:,}".replace(",", ".")


def format_wib_datetime(dt: Optional[datetime]) -> str:
    if not dt:
        return "-"
    utc_dt = dt.replace(tzinfo=timezone.utc)
    wib = utc_dt.astimezone(WIB_TZ)
    return f"{wib.day:02d} {ID_MONTHS[wib.month]} {wib.year}, {wib.strftime('%H:%M')} WIB"


def format_id_date(date_str: Optional[str]) -> str:
    if not date_str:
        return "-"
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
        return f"{dt.day:02d} {ID_MONTHS[dt.month]} {dt.year}"
    except ValueError:
        return date_str


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower().strip())
    return s.strip("-") or "item"


PAYMENT_STATUS_META: Dict[str, Dict[str, str]] = {
    "MENUNGGU_BAYAR": {"label": "Menunggu Bayar", "cls": "bg-amber-100 text-amber-800 border-amber-200"},
    "DP_50": {"label": "DP 50% Masuk", "cls": "bg-sky-100 text-sky-800 border-sky-200"},
    "LUNAS": {"label": "Lunas", "cls": "bg-emerald-100 text-emerald-800 border-emerald-200"},
    "REFUNDED": {"label": "Refunded", "cls": "bg-rose-100 text-rose-800 border-rose-200"},
    "DP_HANGUS": {"label": "DP Hangus", "cls": "bg-rose-100 text-rose-800 border-rose-200"},
    "BAYAR_HARI_H": {"label": "Bayar Hari-H", "cls": "bg-violet-100 text-violet-800 border-violet-200"},
}

PROD_STATUS_META: Dict[str, Dict[str, str]] = {
    "MENUNGGU_KONFIRMASI": {"label": "Menunggu Konfirmasi", "cls": "bg-amber-100 text-amber-800 border-amber-200"},
    "ANTRIAN_CRAFT": {"label": "Antrean Craft", "cls": "bg-pink-100 text-pink-800 border-pink-200"},
    "PROSES_CRAFT": {"label": "Sedang Dirangkai", "cls": "bg-fuchsia-100 text-fuchsia-800 border-fuchsia-200"},
    "PACKING_QC": {"label": "Packing & QC", "cls": "bg-sky-100 text-sky-800 border-sky-200"},
    "SIAP_KIRIM": {"label": "Siap Diambil / Kirim", "cls": "bg-indigo-100 text-indigo-800 border-indigo-200"},
    "SELESAI": {"label": "Selesai", "cls": "bg-emerald-100 text-emerald-800 border-emerald-200"},
    "DIBATALKAN": {"label": "Dibatalkan", "cls": "bg-rose-100 text-rose-800 border-rose-200"},
}

ATTENDANCE_STATUS_META: Dict[str, Dict[str, str]] = {
    "TERDAFTAR": {"label": "Terdaftar", "cls": "bg-sky-100 text-sky-800 border-sky-200"},
    "HADIR": {"label": "Hadir (Check-in)", "cls": "bg-emerald-100 text-emerald-800 border-emerald-200"},
    "TIDAK_HADIR": {"label": "Tidak Hadir", "cls": "bg-amber-100 text-amber-800 border-amber-200"},
    "GANTI_JADWAL": {"label": "Ganti Jadwal", "cls": "bg-violet-100 text-violet-800 border-violet-200"},
    "DIBATALKAN": {"label": "Dibatalkan", "cls": "bg-rose-100 text-rose-800 border-rose-200"},
}

COLLAB_STATUS_META: Dict[str, Dict[str, str]] = {
    "BARU": {"label": "Baru Masuk", "cls": "bg-amber-100 text-amber-800 border-amber-200"},
    "DIHUBUNGI": {"label": "Sedang Diskusi", "cls": "bg-sky-100 text-sky-800 border-sky-200"},
    "DISETUJUI": {"label": "Disetujui", "cls": "bg-emerald-100 text-emerald-800 border-emerald-200"},
    "SELESAI": {"label": "Terlaksana", "cls": "bg-pink-100 text-pink-800 border-pink-200"},
    "DITOLAK": {"label": "Belum Cocok", "cls": "bg-rose-100 text-rose-800 border-rose-200"},
}

AUDIENCE_LABELS: Dict[str, str] = {
    "kids": "Anak-anak (Maks. 20)",
    "adult": "Dewasa (8–12 Orang)",
    "mixed": "Campur (Anak & Dewasa)",
}


# ---------------------------------------------------------------------------
# Additional helpers (iteration 1)
# ---------------------------------------------------------------------------

def today_wib() -> str:
    """Today's date in WIB as YYYY-MM-DD."""
    return datetime.now(WIB_TZ).strftime("%Y-%m-%d")


def format_wa_display(number: str) -> str:
    """6287835215265 -> +62 878-3521-5265"""
    digits = "".join(ch for ch in (number or "") if ch.isdigit())
    if digits.startswith("62") and len(digits) > 6:
        rest = digits[2:]
        return f"+62 {rest[:3]}-{rest[3:7]}-{rest[7:]}".rstrip("-")
    return f"+{digits}" if digits else "-"


def mask_account_number(number: str) -> str:
    n = (number or "").strip()
    return n if len(n) <= 4 else f"{'•' * (len(n) - 4)}{n[-4:]}"


SESSION_STATUS_META: Dict[str, Dict[str, str]] = {
    "DRAFT": {"label": "Draft", "cls": "bg-gray-100 text-gray-700 border-gray-200"},
    "OPEN": {"label": "Pendaftaran Dibuka", "cls": "bg-emerald-100 text-emerald-800 border-emerald-200"},
    "FULL": {"label": "Kuota Penuh", "cls": "bg-amber-100 text-amber-800 border-amber-200"},
    "SELESAI": {"label": "Selesai", "cls": "bg-pink-100 text-pink-800 border-pink-200"},
    "DIBATALKAN": {"label": "Dibatalkan", "cls": "bg-rose-100 text-rose-800 border-rose-200"},
}

PROMO_STATUS_META: Dict[str, Dict[str, str]] = {
    "AKTIF": {"label": "Aktif", "cls": "bg-emerald-100 text-emerald-800 border-emerald-200"},
    "TERJADWAL": {"label": "Terjadwal", "cls": "bg-sky-100 text-sky-800 border-sky-200"},
    "KEDALUWARSA": {"label": "Kedaluwarsa", "cls": "bg-rose-100 text-rose-800 border-rose-200"},
    "NONAKTIF": {"label": "Nonaktif", "cls": "bg-gray-100 text-gray-700 border-gray-200"},
}

PROMO_SCOPE_LABELS: Dict[str, str] = {
    "GLOBAL": "Semua Produk & Kelas",
    "PRODUCTS": "Produk Tertentu",
    "CLASSES": "Pop-Up Class Tertentu",
}

COLLAB_SLOT_LABELS: Dict[str, str] = {
    "PAGI": "Pagi (09:00 – 12:00 WIB)",
    "SIANG": "Siang (13:00 – 15:00 WIB)",
    "SORE": "Sore (15:30 – 18:00 WIB)",
}
