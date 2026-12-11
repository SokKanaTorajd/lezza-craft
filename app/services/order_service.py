"""Product order creation (strict server-side pricing) and lifecycle services."""

from __future__ import annotations

from typing import List, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.constants import (
    ACTIVE_PRODUCTION_FLOW,
    PAYMENT_DP_50,
    PAYMENT_DP_HANGUS,
    PAYMENT_LUNAS,
    PAYMENT_MENUNGGU_BAYAR,
    PAYMENT_REFUNDED,
    PROD_ANTRIAN_CRAFT,
    PROD_DIBATALKAN,
    PROD_MENUNGGU_KONFIRMASI,
    utcnow_naive,
)
from app.models.order import Order, OrderItem
from app.schemas.order import GuestOrderCreate, OrderItemInput
from app.security.sanitization import generate_secure_code
from app.services.customer_service import upsert_customer
from app.services.promo_service import claim_promo_quota, evaluate_promo, release_promo_quota


def compute_cart_items(db: Session, items: List[OrderItemInput]) -> Tuple[List[dict], int]:
    """Resolve products from DB and calculate subtotal strictly server-side."""
    product_ids = [item.product_id for item in items]
    products = db.execute(
        select(Product).where(
            Product.id.in_(product_ids), Product.is_available.is_(True), Product.is_archived.is_(False)
        )
    ).scalars().all()
    product_map = {p.id: p for p in products}

    resolved: List[dict] = []
    subtotal = 0
    for item in items:
        prod = product_map.get(item.product_id)
        if not prod:
            raise ValueError("Salah satu produk tidak ditemukan atau sedang tidak tersedia.")
        if prod.stock is not None and item.quantity > prod.stock:
            raise ValueError(f"Stok {prod.name} tersisa {max(prod.stock, 0)}.")
        line_total = prod.price * item.quantity
        subtotal += line_total
        resolved.append(
            {
                "product": prod,
                "quantity": item.quantity,
                "unit_price": prod.price,
                "subtotal": line_total,
            }
        )
    return resolved, subtotal


def create_guest_order(db: Session, payload: GuestOrderCreate) -> Order:
    resolved_items, subtotal = compute_cart_items(db, payload.items)

    applied_code = None
    discount_amount = 0
    if payload.promo_code and payload.promo_code.strip():
        promo, discount, err = evaluate_promo(
            db,
            payload.promo_code,
            kind="ORDER",
            subtotal=subtotal,
            product_lines=[(e["product"].id, e["subtotal"]) for e in resolved_items],
        )
        if err or not promo:
            raise ValueError(err or "Kode promo tidak valid.")
        if not claim_promo_quota(db, promo):
            raise ValueError("Kuota promo baru saja habis.")
        applied_code = promo.code
        discount_amount = discount

    total_amount = max(0, subtotal - discount_amount)
    dp_amount = int(round(total_amount * 0.5)) if payload.payment_option == "DP_50" else total_amount

    customer = upsert_customer(
        db,
        phone=payload.customer_phone,
        name=payload.customer_name,
        address=payload.delivery_address,
    )

    order_code = generate_secure_code("LZC", 6)
    while db.execute(select(Order).where(Order.order_code == order_code)).scalar_one_or_none():
        order_code = generate_secure_code("LZC", 6)

    now = utcnow_naive()
    order = Order(
        order_code=order_code,
        customer_id=customer.id,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        delivery_method=payload.delivery_method,
        delivery_address=(payload.delivery_address or "").strip() or None,
        target_date=(payload.target_date or "").strip() or None,
        notes=(payload.notes or "").strip() or None,
        payment_option=payload.payment_option,
        subtotal_amount=subtotal,
        promo_code=applied_code,
        discount_amount=discount_amount,
        total_amount=total_amount,
        dp_amount=dp_amount,
        paid_amount=0,
        remaining_amount=total_amount,
        refunded_amount=0,
        payment_status=PAYMENT_MENUNGGU_BAYAR,
        production_status=PROD_MENUNGGU_KONFIRMASI,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    for entry in resolved_items:
        prod = entry["product"]
        if prod.stock is not None:
            prod.stock = prod.stock - entry["quantity"]
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=prod.id,
                product_name=prod.name,
                unit_price=entry["unit_price"],
                quantity=entry["quantity"],
                subtotal=entry["subtotal"],
            )
        )
    db.flush()
    return order


def confirm_order_payment(db: Session, order: Order, mode: str) -> None:
    if order.production_status == PROD_DIBATALKAN:
        raise ValueError("Pesanan yang dibatalkan tidak dapat dikonfirmasi.")
    now = utcnow_naive()
    if mode == "DP_50":
        dp = order.dp_amount if order.dp_amount > 0 else int(round(order.total_amount * 0.5))
        order.paid_amount = dp
        order.remaining_amount = max(0, order.total_amount - dp)
        order.payment_status = PAYMENT_DP_50
    elif mode == "LUNAS":
        order.paid_amount = order.total_amount
        order.remaining_amount = 0
        order.payment_status = PAYMENT_LUNAS
        order.paid_at = now
    else:
        raise ValueError("Mode pembayaran tidak dikenal.")

    if order.production_status == PROD_MENUNGGU_KONFIRMASI:
        order.production_status = PROD_ANTRIAN_CRAFT
    order.updated_at = now
    db.flush()


def advance_order_production(db: Session, order: Order) -> str:
    if order.production_status == PROD_DIBATALKAN:
        raise ValueError("Pesanan sudah dibatalkan.")
    if order.payment_status == PAYMENT_MENUNGGU_BAYAR:
        raise ValueError("Konfirmasi DP 50% atau Lunas terlebih dahulu sebelum masuk antrean craft.")
    if order.production_status not in ACTIVE_PRODUCTION_FLOW:
        order.production_status = PROD_ANTRIAN_CRAFT
    else:
        idx = ACTIVE_PRODUCTION_FLOW.index(order.production_status)
        if idx < len(ACTIVE_PRODUCTION_FLOW) - 1:
            order.production_status = ACTIVE_PRODUCTION_FLOW[idx + 1]
    order.updated_at = utcnow_naive()
    db.flush()
    return order.production_status


def cancel_order(db: Session, order: Order, *, reason: str, refund_choice: str = "NONE") -> None:
    if order.production_status == PROD_DIBATALKAN:
        raise ValueError("Pesanan ini sudah dibatalkan.")
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 3:
        raise ValueError("Alasan pembatalan wajib diisi minimal 3 karakter.")

    now = utcnow_naive()
    if order.paid_amount > 0:
        if refund_choice == "REFUND":
            order.refunded_amount = order.paid_amount
            order.payment_status = PAYMENT_REFUNDED
        elif refund_choice == "DP_HANGUS":
            order.refunded_amount = 0
            order.payment_status = PAYMENT_DP_HANGUS
        else:
            raise ValueError("Pesanan sudah ada pembayaran masuk. Pilih Refund atau DP Hangus.")

    order.production_status = PROD_DIBATALKAN
    order.remaining_amount = 0
    order.cancel_reason = clean_reason
    order.cancelled_at = now
    order.updated_at = now

    if order.promo_code:
        release_promo_quota(db, order.promo_code)
    for it in order.items:
        prod = db.get(Product, it.product_id) if it.product_id else None
        if prod is not None and prod.stock is not None:
            prod.stock += it.quantity
    db.flush()
