"""Collaboration inquiry model for cafes, communities, brand activations, and private workshops."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.constants import COLLAB_STATUS_BARU, utcnow_naive


class CollaborationInquiry(Base):
    __tablename__ = "collaboration_inquiries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    inquiry_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    organization_name: Mapped[str] = mapped_column(String(140), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    collab_type: Mapped[str] = mapped_column(String(60), nullable=False)
    estimated_participants: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    preferred_date: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # YYYY-MM-DD
    preferred_time_slot: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # PAGI|SIANG|SORE
    location: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default=COLLAB_STATUS_BARU, nullable=False, index=True)
    admin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
