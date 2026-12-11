"""Pydantic v2 schemas for Pop-Up Class workshop registration."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.constants import AGE_CATEGORIES
from app.schemas.common import normalize_id_phone


class WorkshopRegistrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: int = Field(..., ge=1)
    participant_name: str = Field(..., min_length=2, max_length=120)
    participant_phone: str = Field(..., min_length=9, max_length=30)
    participant_age_group: str = Field(..., max_length=60)
    seats: int = Field(default=1, ge=1, le=10)
    payment_method: Literal["TRANSFER_SEKARANG", "BAYAR_HARI_H"] = "TRANSFER_SEKARANG"
    promo_code: Optional[str] = Field(default=None, max_length=40)
    notes: Optional[str] = Field(default=None, max_length=400)
    website_url: Optional[str] = Field(default=None, max_length=200)  # honeypot

    @field_validator("participant_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        val = " ".join(v.split())
        if len(val) < 2:
            raise ValueError("Nama peserta minimal 2 karakter.")
        return val

    @field_validator("participant_phone")
    @classmethod
    def clean_phone(cls, v: str) -> str:
        return normalize_id_phone(v)

    @field_validator("participant_age_group")
    @classmethod
    def valid_age_category(cls, v: str) -> str:
        if v not in AGE_CATEGORIES:
            raise ValueError("Kategori usia tidak valid.")
        return v
