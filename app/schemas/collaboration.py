"""Pydantic v2 schema for Collaboration Inquiries (date picker + time-slot dropdown)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.constants import COLLAB_MIN_LEAD_DAYS
from app.schemas.common import normalize_id_phone
from app.utils.formatting import WIB_TZ


class CollaborationInquiryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_name: str = Field(..., min_length=2, max_length=120)
    organization_name: str = Field(..., min_length=2, max_length=140)
    phone: str = Field(..., min_length=9, max_length=30)
    collab_type: str = Field(..., min_length=2, max_length=60)
    estimated_participants: Optional[int] = Field(default=None, ge=1, le=500)
    preferred_date: Optional[str] = Field(default=None, max_length=10)
    preferred_time_slot: Optional[Literal["PAGI", "SIANG", "SORE"]] = None
    location: Optional[str] = Field(default=None, max_length=140)
    message: str = Field(..., min_length=5, max_length=1000)
    website_url: Optional[str] = Field(default=None, max_length=200)  # honeypot

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, v: str) -> str:
        return normalize_id_phone(v)

    @field_validator("preferred_date")
    @classmethod
    def valid_future_date(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        try:
            chosen = datetime.strptime(v, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Format tanggal tidak valid.") from exc
        earliest = (datetime.now(WIB_TZ) + timedelta(days=COLLAB_MIN_LEAD_DAYS)).date()
        if chosen < earliest:
            raise ValueError(f"Pilih tanggal minimal H+{COLLAB_MIN_LEAD_DAYS} dari hari ini.")
        return v
