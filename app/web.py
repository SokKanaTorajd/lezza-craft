"""Shared Jinja2Templates instance, template globals/filters, flash messages, and admin auth helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import settings
from app.models.constants import AGE_CATEGORIES, COLLAB_TIME_SLOTS
from app.security.session import get_admin_session
from app.services.date_filter import PERIOD_PRESETS
from app.services.site_service import load_site_contact
from app.utils.formatting import (
    ATTENDANCE_STATUS_META,
    AUDIENCE_LABELS,
    COLLAB_SLOT_LABELS,
    COLLAB_STATUS_META,
    PAYMENT_STATUS_META,
    PROD_STATUS_META,
    PROMO_SCOPE_LABELS,
    PROMO_STATUS_META,
    SESSION_STATUS_META,
    format_id_date,
    format_idr,
    format_wib_datetime,
    mask_account_number,
    today_wib,
)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

templates.env.globals["settings"] = settings
templates.env.globals["get_site_contact"] = load_site_contact
templates.env.globals["PAYMENT_STATUS_META"] = PAYMENT_STATUS_META
templates.env.globals["PROD_STATUS_META"] = PROD_STATUS_META
templates.env.globals["ATTENDANCE_STATUS_META"] = ATTENDANCE_STATUS_META
templates.env.globals["COLLAB_STATUS_META"] = COLLAB_STATUS_META
templates.env.globals["SESSION_STATUS_META"] = SESSION_STATUS_META
templates.env.globals["PROMO_STATUS_META"] = PROMO_STATUS_META
templates.env.globals["PROMO_SCOPE_LABELS"] = PROMO_SCOPE_LABELS
templates.env.globals["COLLAB_SLOT_LABELS"] = COLLAB_SLOT_LABELS
templates.env.globals["COLLAB_TIME_SLOTS"] = COLLAB_TIME_SLOTS
templates.env.globals["AUDIENCE_LABELS"] = AUDIENCE_LABELS
templates.env.globals["AGE_CATEGORIES"] = AGE_CATEGORIES
templates.env.globals["PERIOD_PRESETS"] = PERIOD_PRESETS
templates.env.globals["today_wib"] = today_wib

templates.env.filters["idr"] = format_idr
templates.env.filters["wib"] = format_wib_datetime
templates.env.filters["id_date"] = format_id_date
templates.env.filters["mask_acct"] = mask_account_number

FLASH_MESSAGES: Dict[str, str] = {
    "payment_confirmed": "Pembayaran berhasil dikonfirmasi.",
    "status_updated": "Status berhasil diperbarui.",
    "order_cancelled": "Pesanan berhasil dibatalkan.",
    "product_saved": "Produk berhasil disimpan.",
    "product_archived": "Status arsip produk berhasil diperbarui.",
    "product_deleted": "Produk berhasil dihapus.",
    "session_saved": "Jadwal Pop-Up Class berhasil disimpan.",
    "session_updated": "Jadwal Pop-Up Class berhasil diperbarui.",
    "reg_paid": "Pembayaran peserta kelas berhasil dikonfirmasi Lunas.",
    "reg_attendance": "Status kehadiran peserta berhasil diperbarui.",
    "reg_rescheduled": "Peserta berhasil dipindahkan ke jadwal kelas baru.",
    "reg_cancelled": "Pendaftaran peserta berhasil dibatalkan.",
    "moment_saved": "Foto momen Pop-Up Class berhasil ditambahkan.",
    "moment_deleted": "Foto momen berhasil dihapus.",
    "collab_updated": "Status pengajuan kolaborasi berhasil diperbarui.",
    "promo_saved": "Kode promo berhasil disimpan.",
    "promo_toggled": "Status promo berhasil diubah.",
    "promo_deleted": "Kode promo berhasil dihapus.",
    "review_created": "Ulasan baru berhasil ditambahkan.",
    "review_updated": "Ulasan berhasil diperbarui.",
    "review_approved": "Ulasan disetujui & ditampilkan di web.",
    "review_hidden": "Ulasan disembunyikan dari halaman publik.",
    "review_featured": "Status ulasan unggulan diperbarui.",
    "review_deleted": "Ulasan berhasil dihapus.",
    "bank_saved": "Data rekening bank berhasil diperbarui.",
    "bank_activated": "Rekening bank aktif berhasil diganti.",
    "bank_deleted": "Rekening bank berhasil dihapus.",
    "wa_saved": "Nomor WhatsApp CS berhasil disimpan.",
    "wa_activated": "Nomor WhatsApp CS aktif berhasil diganti.",
    "wa_deleted": "Nomor WhatsApp berhasil dihapus.",
    "pin_updated": "PIN Admin berhasil diperbarui dan dienkripsi.",
    "csrf_error": "Sesi keamanan tidak valid. Silakan muat ulang halaman.",
    "action_error": "Gagal memproses aksi. Periksa kembali data yang dimasukkan.",
}


def require_admin_session(request: Request) -> Optional[Dict[str, Any]]:
    return get_admin_session(request)


def admin_redirect(
    path: str = "/admin",
    *,
    flash: Optional[str] = None,
    err: Optional[str] = None,
    params: Optional[Dict[str, str]] = None,
) -> RedirectResponse:
    query: Dict[str, str] = dict(params or {})
    if flash:
        query["flash"] = flash
    if err:
        query["err"] = err
    qs = f"?{urlencode(query)}" if query else ""
    return RedirectResponse(url=f"{path}{qs}", status_code=303)
