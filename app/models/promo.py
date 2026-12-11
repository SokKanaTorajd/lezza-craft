"""Promo / voucher model with scope (global, specific products, specific classes)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.catalog import Product
from app.models.constants import DISCOUNT_TYPE_PERCENT, PROMO_SCOPE_GLOBAL, utcnow_naive
from app.models.workshop import WorkshopSession

promo_products = Table(
    "promo_products",
    Base.metadata,
    Column("promo_id", Integer, ForeignKey("promos.id", ondelete="CASCADE"), primary_key=True),
    Column("product_id", Integer, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
)

promo_sessions = Table(
    "promo_sessions",
    Base.metadata,
    Column("promo_id", Integer, ForeignKey("promos.id", ondelete="CASCADE"), primary_key=True),
    Column("session_id", Integer, ForeignKey("workshop_sessions.id", ondelete="CASCADE"), primary_key=True),
)


class Promo(Base):
    __tablename__ = "promos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    scope: Mapped[str] = mapped_column(String(12), default=PROMO_SCOPE_GLOBAL, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(20), default=DISCOUNT_TYPE_PERCENT, nullable=False)
    discount_value: Mapped[int] = mapped_column(Integer, nullable=False)
    min_order_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_discount_amount: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    usage_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    starts_on: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # YYYY-MM-DD
    ends_on: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)

    products: Mapped[list[Product]] = relationship("Product", secondary=promo_products)
    sessions: Mapped[list[WorkshopSession]] = relationship("WorkshopSession", secondary=promo_sessions)
