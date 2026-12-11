"""Promo validation (scope-aware), status calculation, atomic quota claim and release."""

from __future__ import annotations

from typing import Iterable, Optional, Tuple

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.models.constants import (
    DISCOUNT_TYPE_FIXED,
    DISCOUNT_TYPE_PERCENT,
    PROMO_SCOPE_CLASSES,
    PROMO_SCOPE_GLOBAL,
    PROMO_SCOPE_PRODUCTS,
)
from app.models.promo import Promo
from app.utils.formatting import format_idr, today_wib

KIND_ORDER = "ORDER"
KIND_CLASS = "CLASS"


def promo_status(promo: Promo, today: Optional[str] = None) -> str:
    """AKTIF | TERJADWAL | KEDALUWARSA | NONAKTIF"""
    today = today or today_wib()
    if not promo.is_active:
        return "NONAKTIF"
    if promo.starts_on and promo.starts_on > today:
        return "TERJADWAL"
    if promo.ends_on and promo.ends_on < today:
        return "KEDALUWARSA"
    if promo.usage_limit is not None and promo.used_count >= promo.usage_limit:
        return "KEDALUWARSA"
    return "AKTIF"


def evaluate_promo(
    db: Session,
    code: str,
    *,
    kind: str,
    subtotal: int,
    product_lines: Optional[Iterable[Tuple[int, int]]] = None,  # (product_id, line_subtotal)
    session_id: Optional[int] = None,
) -> Tuple[Optional[Promo], int, Optional[str]]:
    """Return (promo, discount, error). Discount is computed only on the eligible amount."""
    clean_code = (code or "").strip().upper()
    if not clean_code:
        return None, 0, "Kode promo tidak boleh kosong."

    promo = db.execute(
        select(Promo)
        .options(selectinload(Promo.products), selectinload(Promo.sessions))
        .where(Promo.code == clean_code)
    ).scalar_one_or_none()
    if not promo:
        return None, 0, "Kode promo tidak ditemukan."

    status = promo_status(promo)
    if status == "NONAKTIF":
        return None, 0, "Kode promo sudah tidak aktif."
    if status == "TERJADWAL":
        return None, 0, "Promo ini belum dimulai."
    if status == "KEDALUWARSA":
        return None, 0, "Promo ini sudah berakhir atau kuotanya habis."
    if subtotal < promo.min_order_amount:
        return None, 0, f"Minimal transaksi untuk promo ini {format_idr(promo.min_order_amount)}."

    eligible = 0
    if promo.scope == PROMO_SCOPE_GLOBAL:
        eligible = subtotal
    elif promo.scope == PROMO_SCOPE_PRODUCTS:
        if kind != KIND_ORDER:
            return None, 0, "Promo ini khusus untuk pembelian produk."
        allowed = {p.id for p in promo.products}
        eligible = sum(amount for pid, amount in (product_lines or []) if pid in allowed)
    elif promo.scope == PROMO_SCOPE_CLASSES:
        if kind != KIND_CLASS:
            return None, 0, "Promo ini khusus untuk pendaftaran Pop-Up Class."
        allowed = {s.id for s in promo.sessions}
        eligible = subtotal if session_id in allowed else 0

    if eligible <= 0:
        return None, 0, "Promo ini tidak berlaku untuk item yang dipilih."

    if promo.discount_type == DISCOUNT_TYPE_PERCENT:
        discount = int(round(eligible * promo.discount_value / 100))
        if promo.max_discount_amount:
            discount = min(discount, promo.max_discount_amount)
    elif promo.discount_type == DISCOUNT_TYPE_FIXED:
        discount = promo.discount_value
    else:
        discount = 0
    return promo, max(0, min(discount, eligible)), None


def claim_promo_quota(db: Session, promo: Promo) -> bool:
    stmt = update(Promo).where(Promo.id == promo.id, Promo.is_active.is_(True)).values(used_count=Promo.used_count + 1)
    if promo.usage_limit is not None:
        stmt = stmt.where(Promo.used_count < promo.usage_limit)
    return db.execute(stmt).rowcount > 0


def release_promo_quota(db: Session, promo_code: Optional[str]) -> None:
    if not promo_code:
        return
    db.execute(
        update(Promo).where(Promo.code == promo_code.upper(), Promo.used_count > 0).values(used_count=Promo.used_count - 1)
    )
