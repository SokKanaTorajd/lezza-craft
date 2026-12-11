"""Pydantic v2 schemas for promo validation and public reviews."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.order import OrderItemInput


class PromoValidateRequest(BaseModel):
    """Validate a promo for either a product cart (items) or a class registration (session_id + seats)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=2, max_length=40)
    items: List[OrderItemInput] = Field(default_factory=list, max_length=30)
    session_id: Optional[int] = Field(default=None, ge=1)
    seats: int = Field(default=1, ge=1, le=10)

    @model_validator(mode="after")
    def need_target(self):
        if not self.items and not self.session_id:
            raise ValueError("Pilih produk atau kelas terlebih dahulu.")
        return self


class PublicReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer_name: str = Field(..., min_length=2, max_length=80)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(..., min_length=5, max_length=600)
    context_label: str = Field(default="Produk Kawat Bulu", max_length=60)
    reference_code: Optional[str] = Field(default=None, max_length=20)
    website_url: Optional[str] = Field(default=None, max_length=200)  # honeypot
