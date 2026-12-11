"""Tests for scoped promos (global/products/classes), server-side pricing, stock tracking, and order lifecycle."""

from __future__ import annotations

from sqlalchemy import select

from app.database import SessionLocal
from app.models.catalog import Product
from app.models.constants import WORKSHOP_STATUS_OPEN
from app.models.order import Order
from app.models.promo import Promo
from app.models.workshop import WorkshopSession
from tests.conftest import login_admin


def test_scoped_promos_for_products_and_classes(client):
    with SessionLocal() as db:
        non_buket = db.execute(select(Product).where(Product.slug == "kura-kura-mini-kawat-bulu")).scalar_one()
        buket = db.execute(select(Product).where(Product.slug == "buket-wisuda-kawat-bulu")).scalar_one()
        target_class = db.execute(select(WorkshopSession).where(WorkshopSession.slug == "sweet-charm-sore-ini")).scalar_one()
        other_class = db.execute(
            select(WorkshopSession).where(WorkshopSession.slug == "intimate-adult-craft")
        ).scalar_one()

    # Product-scoped promo BUKET15K rejects non-target product
    r_bad = client.post(
        "/api/promos/validate",
        json={"code": "BUKET15K", "items": [{"product_id": non_buket.id, "quantity": 2}]},
    )
    assert r_bad.status_code == 400

    # BUKET15K succeeds on target product
    r_ok = client.post(
        "/api/promos/validate",
        json={"code": "BUKET15K", "items": [{"product_id": buket.id, "quantity": 1}]},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["discount_amount"] == 15000

    # Class-scoped promo KELASSORE5K rejects product cart and non-target class, accepts target class
    assert client.post(
        "/api/promos/validate",
        json={"code": "KELASSORE5K", "items": [{"product_id": buket.id, "quantity": 1}]},
    ).status_code == 400

    if other_class:
        assert client.post(
            "/api/promos/validate",
            json={"code": "KELASSORE5K", "session_id": other_class.id, "seats": 1},
        ).status_code == 400

    c_ok = client.post(
        "/api/promos/validate",
        json={"code": "KELASSORE5K", "session_id": target_class.id, "seats": 1},
    )
    assert c_ok.status_code == 200
    assert c_ok.json()["discount_amount"] == 5000


def test_order_checkout_stock_masking_and_admin_lifecycle(client):
    with SessionLocal() as db:
        prod = db.execute(select(Product).where(Product.slug == "daisy-pink-bell-keychain")).scalar_one()
        prod_id = prod.id
        initial_stock = prod.stock
        assert initial_stock is not None and initial_stock >= 2
        promo_before = db.execute(select(Promo.used_count).where(Promo.code == "LEZZA10")).scalar_one()

    # Tampered unit_price rejected
    assert client.post(
        "/api/orders",
        json={
            "customer_name": "Siti Rahma",
            "customer_phone": "081234567890",
            "items": [{"product_id": prod_id, "quantity": 1, "unit_price": 1}],
        },
    ).status_code == 422

    # Valid order with DP 50%
    res = client.post(
        "/api/orders",
        json={
            "customer_name": "Siti Rahma",
            "customer_phone": "081234567890",
            "delivery_method": "AMBIL_SENDIRI",
            "payment_option": "DP_50",
            "promo_code": "LEZZA10",
            "items": [{"product_id": prod_id, "quantity": 2}],
        },
    )
    assert res.status_code == 201
    order_code = res.json()["order_code"]

    with SessionLocal() as db:
        assert db.execute(select(Product.stock).where(Product.id == prod_id)).scalar_one() == initial_stock - 2

    # Public tracking masks PII
    track = client.get(f"/order/{order_code}")
    assert track.status_code == 200
    assert "Siti ***" in track.text
    assert "0812****890" in track.text
    assert "081234567890" not in track.text

    # Admin confirms DP, advances craft, cancels with refund -> stock & promo quota restored
    csrf = login_admin(client)
    with SessionLocal() as db:
        order_id = db.execute(select(Order.id).where(Order.order_code == order_code)).scalar_one()

    assert client.post(
        f"/admin/orders/{order_id}/confirm-payment",
        data={"mode": "DP_50", "csrf_token": csrf},
        follow_redirects=False,
    ).status_code == 303

    assert client.post(
        f"/admin/orders/{order_id}/advance",
        data={"csrf_token": csrf},
        follow_redirects=False,
    ).status_code == 303

    assert client.post(
        f"/admin/orders/{order_id}/cancel",
        data={"reason": "Batal via WA", "refund_choice": "REFUND", "csrf_token": csrf},
        follow_redirects=False,
    ).status_code == 303

    with SessionLocal() as db:
        o = db.get(Order, order_id)
        assert o.production_status == "DIBATALKAN"
        assert o.payment_status == "REFUNDED"
        assert db.execute(select(Product.stock).where(Product.id == prod_id)).scalar_one() == initial_stock
        assert db.execute(select(Promo.used_count).where(Promo.code == "LEZZA10")).scalar_one() == promo_before
