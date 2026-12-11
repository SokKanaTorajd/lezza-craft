"""Idempotent database seeder reading modular JSON datasets from data/seed/*.json."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.audit import AuditLog
from app.models.catalog import Category, Product
from app.models.collaboration import CollaborationInquiry
from app.models.constants import (
    AGE_CATEGORIES,
    PAYMENT_DP_50,
    PAYMENT_DP_HANGUS,
    PAYMENT_LUNAS,
    PAYMENT_REFUNDED,
    PROD_DIBATALKAN,
    PROMO_SCOPE_CLASSES,
    PROMO_SCOPE_PRODUCTS,
    REG_PAY_BAYAR_HARI_H,
    REG_PAY_LUNAS,
    REG_PAY_MENUNGGU,
    REG_STATUS_DIBATALKAN,
    REG_STATUS_HADIR,
    REG_STATUS_TERDAFTAR,
    REG_STATUS_TIDAK_HADIR,
    WORKSHOP_PAY_METHOD_ONSITE,
    WORKSHOP_PAY_METHOD_TRANSFER,
    WORKSHOP_STATUS_DONE,
    WORKSHOP_STATUS_FULL,
    WORKSHOP_STATUS_OPEN,
    utcnow_naive,
)
from app.models.customer import Customer
from app.models.order import Order, OrderItem
from app.models.promo import Promo
from app.models.review import Review
from app.models.site import BankAccount, WhatsAppContact
from app.models.workshop import GalleryMoment, WorkshopRegistration, WorkshopSession
from app.security.sanitization import generate_secure_code

SEED_DIR = Path(__file__).resolve().parent.parent / "data" / "seed"
CONTENT_DIR = Path(__file__).resolve().parent.parent / "data" / "content"


def _load_json(filename: str) -> Any:
    return json.loads((SEED_DIR / filename).read_text(encoding="utf-8"))


def load_faq_items() -> List[Dict[str, str]]:
    return json.loads((CONTENT_DIR / "faq.json").read_text(encoding="utf-8"))


def _seed_contacts(db: Session, commerce: Dict[str, Any]) -> None:
    if db.execute(select(func.count(BankAccount.id))).scalar_one() == 0:
        for row in commerce["bank_accounts"]:
            db.add(BankAccount(**row))
    if db.execute(select(func.count(WhatsAppContact.id))).scalar_one() == 0:
        for row in commerce["whatsapp_contacts"]:
            db.add(WhatsAppContact(**row))
    db.flush()


def _seed_catalog(db: Session) -> Dict[str, Product]:
    if db.execute(select(func.count(Category.id))).scalar_one() > 0:
        return {p.slug: p for p in db.execute(select(Product)).scalars().all()}

    data = _load_json("catalog.json")
    cat_map: Dict[str, Category] = {}
    for c in data["categories"]:
        cat = Category(name=c["name"], slug=c["slug"], sort_order=c["sort_order"])
        db.add(cat)
        cat_map[c["slug"]] = cat
    db.flush()

    prod_map: Dict[str, Product] = {}
    for idx, p in enumerate(data["products"], start=1):
        prod = Product(
            category_id=cat_map[p["category"]].id,
            name=p["name"],
            slug=p["slug"],
            description=p["description"],
            price=p["price"],
            image_url=f"/static/images/products/{p['image']}",
            badge=p.get("badge"),
            stock=p.get("stock"),
            is_available=not p.get("archived", False),
            is_archived=bool(p.get("archived", False)),
            is_featured=bool(p.get("featured", False)),
            sort_order=idx,
        )
        db.add(prod)
        prod_map[p["slug"]] = prod
    db.flush()
    return prod_map


def _seed_classes(db: Session) -> Dict[str, WorkshopSession]:
    today = utcnow_naive().date()
    data = _load_json("classes.json")

    if db.execute(select(func.count(GalleryMoment.id))).scalar_one() == 0:
        for idx, m in enumerate(data["moments"], start=1):
            db.add(
                GalleryMoment(
                    title=m["title"],
                    caption=m["caption"],
                    location=m["location"],
                    event_date=m["event_date"],
                    image_url=f"/static/images/classes/{m['image']}",
                    sort_order=idx,
                )
            )

    if db.execute(select(func.count(WorkshopSession.id))).scalar_one() > 0:
        return {s.slug: s for s in db.execute(select(WorkshopSession)).scalars().all()}

    session_map: Dict[str, WorkshopSession] = {}
    for s in data["sessions"]:
        dt = today + timedelta(days=int(s["day_offset"]))
        ws = WorkshopSession(
            title=s["title"],
            slug=s["slug"],
            theme_craft=s["theme_craft"],
            description=s["description"],
            benefits="\n".join(s["benefits"]),
            session_date=dt.strftime("%Y-%m-%d"),
            start_time="15:00" if s["audience"] != "adult" else "15:30",
            duration_hours=2,
            venue_name=s["venue"],
            venue_address="Situbondo, Jawa Timur",
            partner_name=s.get("partner"),
            audience_type=s["audience"],
            age_note=s["age_note"],
            max_participants=s["capacity"],
            price=s["price"],
            cover_image_url=f"/static/images/classes/{s['cover']}",
            status=s["status"],
        )
        db.add(ws)
        session_map[s["slug"]] = ws
    db.flush()
    return session_map


def _seed_demo_transactions(
    db: Session,
    commerce: Dict[str, Any],
    prod_map: Dict[str, Product],
    session_map: Dict[str, WorkshopSession],
) -> None:
    now = utcnow_naive()
    today = now.date()

    # Customers
    cust_map: Dict[str, Customer] = {c.phone: c for c in db.execute(select(Customer)).scalars().all()}
    if not cust_map:
        for idx, c in enumerate(commerce["customers"]):
            cust = Customer(
                name=c["name"],
                phone=c["phone"],
                last_address=c.get("last_address"),
                notes=c.get("notes"),
                created_at=now - timedelta(days=50 - idx * 3),
                updated_at=now - timedelta(days=max(0, 15 - idx)),
            )
            db.add(cust)
            cust_map[c["phone"]] = cust
        db.flush()

    # Promos (with product / class targets)
    if db.execute(select(func.count(Promo.id))).scalar_one() == 0:
        for pr in commerce["promos"]:
            promo = Promo(
                code=pr["code"],
                title=pr["title"],
                scope=pr["scope"],
                discount_type=pr["discount_type"],
                discount_value=pr["discount_value"],
                min_order_amount=pr["min_order_amount"],
                max_discount_amount=pr.get("max_discount_amount"),
                usage_limit=pr.get("usage_limit"),
                used_count=pr.get("used_count", 0),
                starts_on=(today + timedelta(days=pr["starts_offset"])).strftime("%Y-%m-%d"),
                ends_on=(today + timedelta(days=pr["ends_offset"])).strftime("%Y-%m-%d"),
                is_active=pr["is_active"],
                created_at=now - timedelta(days=30),
            )
            if pr["scope"] == PROMO_SCOPE_PRODUCTS:
                promo.products = [prod_map[slug] for slug in pr.get("target_slugs", []) if slug in prod_map]
            elif pr["scope"] == PROMO_SCOPE_CLASSES:
                promo.sessions = [session_map[slug] for slug in pr.get("target_slugs", []) if slug in session_map]
            db.add(promo)
        db.flush()

    # Orders
    if db.execute(select(func.count(Order.id))).scalar_one() == 0:
        for od in commerce["orders"]:
            cust = cust_map[od["phone"]]
            created = now - timedelta(days=od["days_ago"])
            items_data = []
            subtotal = 0
            for entry in od["items"]:
                prod = prod_map[entry["slug"]]
                sub = prod.price * entry["qty"]
                subtotal += sub
                items_data.append((prod, entry["qty"], sub))
            discount = 15000 if od["promo"] == "BUKET15K" else (int(round(subtotal * 0.1)) if od["promo"] == "LEZZA10" else 0)
            total = max(0, subtotal - discount)
            dp = int(round(total * 0.5)) if od["pay_opt"] == "DP_50" else total
            ps = od["pay_status"]
            paid = total if ps == PAYMENT_LUNAS else (dp if ps in (PAYMENT_DP_50, PAYMENT_DP_HANGUS, PAYMENT_REFUNDED) else 0)
            refunded = paid if ps == PAYMENT_REFUNDED else 0
            remaining = 0 if od["prod_status"] == PROD_DIBATALKAN else max(0, total - paid)
            order = Order(
                order_code=od["code"],
                customer_id=cust.id,
                customer_name=cust.name,
                customer_phone=cust.phone,
                delivery_method=od["delivery"],
                delivery_address=cust.last_address,
                notes=od.get("notes"),
                payment_option=od["pay_opt"],
                subtotal_amount=subtotal,
                promo_code=od.get("promo"),
                discount_amount=discount,
                total_amount=total,
                dp_amount=dp,
                paid_amount=paid,
                remaining_amount=remaining,
                refunded_amount=refunded,
                payment_status=ps,
                production_status=od["prod_status"],
                cancel_reason=od.get("cancel_reason"),
                cancelled_at=created + timedelta(hours=6) if od["prod_status"] == PROD_DIBATALKAN else None,
                paid_at=created + timedelta(hours=2) if ps == PAYMENT_LUNAS else None,
                created_at=created,
                updated_at=created,
            )
            db.add(order)
            db.flush()
            for prod, qty, sub in items_data:
                db.add(OrderItem(order_id=order.id, product_id=prod.id, product_name=prod.name, unit_price=prod.price, quantity=qty, subtotal=sub))

    # Workshop registrations across sessions (for attendance rate, drop rate, occupancy, and pagination)
    if db.execute(select(func.count(WorkshopRegistration.id))).scalar_one() == 0:
        customers_list = list(cust_map.values())
        classes_cfg = {s["slug"]: s for s in _load_json("classes.json")["sessions"]}
        idx_cursor = 0
        for slug, ws in session_map.items():
            cfg = classes_cfg.get(slug)
            if not cfg or cfg["fill"] <= 0:
                continue
            target_seats = max(1, int(round(ws.max_participants * cfg["fill"])))
            booked = 0
            while booked < target_seats:
                cust = customers_list[idx_cursor % len(customers_list)]
                idx_cursor += 1
                seats = 2 if (target_seats - booked) >= 3 and idx_cursor % 3 == 0 else 1
                booked += seats
                age_cat = AGE_CATEGORIES[0] if ws.audience_type == "kids" else AGE_CATEGORIES[(idx_cursor % 2) + 1]
                onsite = idx_cursor % 4 == 0
                pay_method = WORKSHOP_PAY_METHOD_ONSITE if onsite else WORKSHOP_PAY_METHOD_TRANSFER
                total = ws.price * seats

                if ws.status == WORKSHOP_STATUS_DONE:
                    att = REG_STATUS_TIDAK_HADIR if idx_cursor % 7 == 0 else REG_STATUS_HADIR
                    pay_st = REG_PAY_LUNAS
                    paid = total
                    refunded = 0
                elif ws.status == "DIBATALKAN":
                    att = REG_STATUS_DIBATALKAN
                    pay_st = PAYMENT_REFUNDED
                    paid = total
                    refunded = total
                else:
                    if idx_cursor % 9 == 0:
                        att = REG_STATUS_DIBATALKAN
                        pay_st = PAYMENT_REFUNDED
                        paid = total
                        refunded = total
                    elif onsite:
                        att = REG_STATUS_TERDAFTAR
                        pay_st = REG_PAY_BAYAR_HARI_H
                        paid = 0
                        refunded = 0
                    elif idx_cursor % 3 == 0:
                        att = REG_STATUS_TERDAFTAR
                        pay_st = REG_PAY_MENUNGGU
                        paid = 0
                        refunded = 0
                    else:
                        att = REG_STATUS_TERDAFTAR
                        pay_st = REG_PAY_LUNAS
                        paid = total
                        refunded = 0

                created = now - timedelta(days=max(1, 20 - (idx_cursor % 18)))
                db.add(
                    WorkshopRegistration(
                        reg_code=generate_secure_code("CLS", 6),
                        session_id=ws.id,
                        customer_id=cust.id,
                        participant_name=cust.name,
                        participant_phone=cust.phone,
                        participant_age_group=age_cat,
                        seats=seats,
                        payment_method=pay_method,
                        subtotal_amount=total,
                        total_amount=total,
                        paid_amount=paid,
                        refunded_amount=refunded,
                        payment_status=pay_st,
                        attendance_status=att,
                        paid_at=created + timedelta(hours=3) if paid > 0 else None,
                        created_at=created,
                        updated_at=created,
                    )
                )
            if ws.status == WORKSHOP_STATUS_OPEN and booked >= ws.max_participants:
                ws.status = WORKSHOP_STATUS_FULL

    # Collaborations
    if db.execute(select(func.count(CollaborationInquiry.id))).scalar_one() == 0:
        for cb in commerce["collaborations"]:
            dt = (today + timedelta(days=cb["day_offset"])).strftime("%Y-%m-%d")
            db.add(
                CollaborationInquiry(
                    inquiry_code=cb["code"],
                    contact_name=cb["contact"],
                    organization_name=cb["org"],
                    phone=cb["phone"],
                    collab_type=cb["type"],
                    estimated_participants=cb["pax"],
                    preferred_date=dt,
                    preferred_time_slot=cb["slot"],
                    location=cb["loc"],
                    message=cb["msg"],
                    status=cb["status"],
                    created_at=now - timedelta(days=max(0, 12 - cb["day_offset"] // 3)),
                    updated_at=now,
                )
            )

    # Reviews
    if db.execute(select(func.count(Review.id))).scalar_one() == 0:
        by_name = {c.name.lower(): c.id for c in cust_map.values()}
        for rv in commerce["reviews"]:
            created = now - timedelta(days=rv["days_ago"])
            cid = next((cid for cname, cid in by_name.items() if rv["name"].lower().split()[0] in cname), None)
            db.add(
                Review(
                    customer_id=cid,
                    reference_code=rv.get("ref"),
                    is_verified=bool(rv.get("verified")),
                    reviewer_name=rv["name"],
                    reviewer_location=rv.get("loc"),
                    context_label=rv["ctx"],
                    item_name=rv.get("item"),
                    rating=rv["rating"],
                    comment=rv["comment"],
                    is_approved=rv["approved"],
                    is_featured=rv["featured"],
                    created_at=created,
                    approved_at=created if rv["approved"] else None,
                )
            )

    # Initial audit logs
    if db.execute(select(func.count(AuditLog.id))).scalar_one() == 0:
        db.add_all([
            AuditLog(category="AUTH", level="INFO", action="ADMIN_LOGIN", entity_type="auth", entity_ref=None, summary="Admin masuk ke dashboard.", ip_address="127.0.0.1", created_at=now - timedelta(hours=5)),
            AuditLog(category="ORDER", level="INFO", action="ORDER_PAYMENT_CONFIRMED", entity_type="order", entity_ref="LZC-5C9Q3R", summary="Konfirmasi pembayaran Lunas untuk LZC-5C9Q3R.", ip_address="127.0.0.1", created_at=now - timedelta(hours=4)),
            AuditLog(category="WORKSHOP", level="INFO", action="WORKSHOP_CREATED", entity_type="workshop", entity_ref="sweet-charm-sore-ini", summary="Membuat jadwal Pop-Up Class Sweet Charm Sore.", ip_address="127.0.0.1", created_at=now - timedelta(days=2)),
            AuditLog(category="REVIEW", level="INFO", action="REVIEW_APPROVED", entity_type="review", entity_ref="review#1", summary="Menyetujui ulasan Nadia Rahmawati.", ip_address="127.0.0.1", created_at=now - timedelta(days=1)),
        ])


def seed_initial_data(db: Session) -> None:
    """Seed required configuration/catalog and, when SEED_DEMO_DATA is true, rich realistic dummy data."""
    commerce = _load_json("commerce.json")
    _seed_contacts(db, commerce)
    prod_map = _seed_catalog(db)
    session_map = _seed_classes(db)
    if settings.SEED_DEMO_DATA:
        _seed_demo_transactions(db, commerce, prod_map, session_map)
    db.commit()
