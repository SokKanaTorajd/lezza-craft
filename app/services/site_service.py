"""Resolve the active bank account and the single active WhatsApp CS contact."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.site import BankAccount, WhatsAppContact
from app.utils.formatting import format_wa_display


@dataclass(frozen=True)
class SiteContact:
    wa_number: str
    wa_display: str
    wa_url: str
    bank_name: str
    account_number: str
    holder_name: str

    @property
    def bank_line(self) -> str:
        return f"{self.bank_name} {self.account_number} a.n. {self.holder_name}"


def get_site_contact(db: Session) -> SiteContact:
    wa = db.execute(select(WhatsAppContact).where(WhatsAppContact.is_active.is_(True))).scalars().first()
    bank = db.execute(select(BankAccount).where(BankAccount.is_active.is_(True))).scalars().first()
    number = wa.number if wa else settings.DEFAULT_WA_NUMBER
    return SiteContact(
        wa_number=number,
        wa_display=format_wa_display(number),
        wa_url=f"https://wa.me/{number}",
        bank_name=bank.bank_name if bank else settings.DEFAULT_BANK_NAME,
        account_number=bank.account_number if bank else settings.DEFAULT_BANK_ACCOUNT,
        holder_name=bank.holder_name if bank else settings.DEFAULT_BANK_HOLDER,
    )


def load_site_contact() -> SiteContact:
    """Open a short-lived session (used by template context & WhatsApp link builders)."""
    with SessionLocal() as db:
        return get_site_contact(db)


def activate_bank_account(db: Session, account_id: int) -> Optional[BankAccount]:
    acc = db.get(BankAccount, account_id)
    if not acc:
        return None
    db.execute(update(BankAccount).values(is_active=False))
    acc.is_active = True
    db.flush()
    return acc


def activate_whatsapp_contact(db: Session, contact_id: int) -> Optional[WhatsAppContact]:
    contact = db.get(WhatsAppContact, contact_id)
    if not contact:
        return None
    db.execute(update(WhatsAppContact).values(is_active=False))
    contact.is_active = True
    db.flush()
    return contact
