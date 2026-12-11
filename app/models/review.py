"""Customer review / testimonial model (same flow as cinnamon-cookies-web, plus featured flag)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.constants import utcnow_naive


class Review(Base):
    """Submitted publicly (pending approval) or added manually by admin (e.g. from WhatsApp/Instagram)."""

    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    reference_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)  # LZC-/CLS- code
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    reviewer_location: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    context_label: Mapped[str] = mapped_column(String(60), default="Produk Kawat Bulu", nullable=False)
    item_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    rating: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False, index=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
