"""Pydantic v2 schemas for guest product checkout (strict server-side pricing)."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import normalize_id_phone


class OrderItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(..., ge=1)
    quantity: int = Field(..., ge=1, le=100)


class GuestOrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_name: str = Field(..., min_length=2, max_length=120)
    customer_phone: str = Field(..., min_length=9, max_length=30)
    delivery_method: Literal["AMBIL_SENDIRI", "KURIR_SITUBONDO", "EKSPEDISI"] = "AMBIL_SENDIRI"
    delivery_address: Optional[str] = Field(default=None, max_length=400)
    target_date: Optional[str] = Field(default=None, max_length=20)
    notes: Optional[str] = Field(default=None, max_length=500)
    payment_option: Literal["DP_50", "LUNAS"] = "LUNAS"
    promo_code: Optional[str] = Field(default=None, max_length=40)
    items: List[OrderItemInput] = Field(..., min_length=1, max_length=30)
    website_url: Optional[str] = Field(default=None, max_length=200)  # Honeypot

    @field_validator("customer_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        val = v.strip()
        if len(val) < 2:
            raise ValueError("Nama pemesan minimal 2 karakter.")
        return val

    @field_validator("customer_phone")
    @classmethod
    def clean_phone(cls, v: str) -> str:
        return normalize_id_phone(v)
