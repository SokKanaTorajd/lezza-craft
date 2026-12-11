"""Pop-Up Class sessions, participant registrations, and moment gallery models."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.constants import (
    AUDIENCE_MIXED,
    REG_PAY_MENUNGGU,
    REG_STATUS_TERDAFTAR,
    WORKSHOP_PAY_METHOD_TRANSFER,
    WORKSHOP_STATUS_OPEN,
    utcnow_naive,
)


class WorkshopSession(Base):
    __tablename__ = "workshop_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    theme_craft: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    benefits: Mapped[str] = mapped_column(Text, nullable=False)  # newline-separated

    session_date: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    start_time: Mapped[str] = mapped_column(String(10), default="15:00", nullable=False)
    duration_hours: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

    venue_name: Mapped[str] = mapped_column(String(140), nullable=False)
    venue_address: Mapped[Optional[str]] = mapped_column(String(250), nullable=True)
    partner_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    audience_type: Mapped[str] = mapped_column(String(20), default=AUDIENCE_MIXED, nullable=False)
    age_note: Mapped[str] = mapped_column(String(160), default="Terbuka untuk pemula", nullable=False)
    max_participants: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    price: Mapped[int] = mapped_column(Integer, default=40000, nullable=False)
    cover_image_url: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)

    status: Mapped[str] = mapped_column(String(20), default=WORKSHOP_STATUS_OPEN, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)

    registrations: Mapped[list["WorkshopRegistration"]] = relationship(
        "WorkshopRegistration", back_populates="session", cascade="all, delete-orphan"
    )


class WorkshopRegistration(Base):
    __tablename__ = "workshop_registrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    reg_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("workshop_sessions.id"), nullable=False, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("customers.id"), nullable=True, index=True)

    participant_name: Mapped[str] = mapped_column(String(120), nullable=False)
    participant_phone: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    participant_age_group: Mapped[str] = mapped_column(String(60), nullable=False)  # age category only
    seats: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    payment_method: Mapped[str] = mapped_column(String(30), default=WORKSHOP_PAY_METHOD_TRANSFER, nullable=False)
    subtotal_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    promo_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    discount_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    paid_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    refunded_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    payment_status: Mapped[str] = mapped_column(String(30), default=REG_PAY_MENUNGGU, nullable=False, index=True)
    attendance_status: Mapped[str] = mapped_column(String(30), default=REG_STATUS_TERDAFTAR, nullable=False, index=True)

    cancel_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rescheduled_from_session_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    checked_in_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)

    session: Mapped["WorkshopSession"] = relationship("WorkshopSession", back_populates="registrations")


class GalleryMoment(Base):
    __tablename__ = "gallery_moments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    caption: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[str] = mapped_column(String(120), default="Situbondo, Jawa Timur", nullable=False)
    event_date: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    image_url: Mapped[str] = mapped_column(String(400), nullable=False)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
