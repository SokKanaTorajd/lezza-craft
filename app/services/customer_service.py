"""Customer CRM upsert and full customer profile aggregation (orders, classes, reviews)."""

from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.constants import REG_STATUS_DIBATALKAN, PROD_DIBATALKAN, utcnow_naive
from app.models.customer import Customer
from app.models.order import Order
from app.models.review import Review
from app.models.workshop import WorkshopRegistration


def upsert_customer(
    db: Session,
    *,
    phone: str,
    name: str,
    address: Optional[str] = None,
) -> Customer:
    existing = db.execute(select(Customer).where(Customer.phone == phone)).scalar_one_or_none()
    now = utcnow_naive()
    if existing:
        existing.name = name
        if address:
            existing.last_address = address
        existing.updated_at = now
        db.flush()
        return existing

    customer = Customer(
        phone=phone,
        name=name,
        last_address=address,
        created_at=now,
        updated_at=now,
    )
    db.add(customer)
    db.flush()
    return customer


def get_customer_profile(db: Session, customer_id: int) -> Optional[Dict[str, Any]]:
    customer = db.get(Customer, customer_id)
    if not customer:
        return None

    orders = db.execute(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.customer_id == customer_id)
        .order_by(Order.created_at.desc())
    ).scalars().all()

    registrations = db.execute(
        select(WorkshopRegistration)
        .options(selectinload(WorkshopRegistration.session))
        .where(WorkshopRegistration.customer_id == customer_id)
        .order_by(WorkshopRegistration.created_at.desc())
    ).scalars().all()

    order_codes = [o.order_code for o in orders]
    reg_codes = [r.reg_code for r in registrations]
    all_codes = order_codes + reg_codes

    rev_conds = [Review.customer_id == customer_id]
    if all_codes:
        rev_conds.append(Review.reference_code.in_(all_codes))
    if customer.name:
        rev_conds.append(func.lower(Review.reviewer_name) == customer.name.lower())

    reviews = db.execute(
        select(Review).where(or_(*rev_conds)).order_by(Review.created_at.desc())
    ).scalars().all()

    active_orders = [o for o in orders if o.production_status != PROD_DIBATALKAN]
    active_classes = [r for r in registrations if r.attendance_status != REG_STATUS_DIBATALKAN]
    total_spent = sum(max(0, o.paid_amount - o.refunded_amount) for o in orders) + sum(
        max(0, r.paid_amount - r.refunded_amount) for r in registrations
    )

    return {
        "customer": customer,
        "orders": orders,
        "registrations": registrations,
        "reviews": reviews,
        "active_order_count": len(active_orders),
        "active_class_count": len(active_classes),
        "review_count": len(reviews),
        "total_spent": total_spent,
    }
