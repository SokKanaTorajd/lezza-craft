"""Pop-Up Class services: seat calculation, registration (with promo), attendance, reschedule, refund, lifecycle."""

from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.constants import (
    REG_PAY_BAYAR_HARI_H,
    REG_PAY_LUNAS,
    REG_PAY_MENUNGGU,
    REG_PAY_REFUNDED,
    REG_STATUS_DIBATALKAN,
    REG_STATUS_HADIR,
    REG_STATUS_RESCHEDULED,
    REG_STATUS_TERDAFTAR,
    REG_STATUS_TIDAK_HADIR,
    WORKSHOP_PAY_METHOD_ONSITE,
    WORKSHOP_SETTABLE_STATUSES,
    WORKSHOP_STATUS_FULL,
    WORKSHOP_STATUS_OPEN,
    utcnow_naive,
)
from app.models.workshop import WorkshopRegistration, WorkshopSession
from app.schemas.workshop import WorkshopRegistrationCreate
from app.security.sanitization import clean_text, generate_secure_code
from app.services.customer_service import upsert_customer
from app.services.promo_service import claim_promo_quota, evaluate_promo, release_promo_quota

INACTIVE_REG_STATUSES = (REG_STATUS_DIBATALKAN, REG_STATUS_RESCHEDULED)


def get_booked_seats_map(db: Session, session_ids: List[int]) -> Dict[int, int]:
    """Active booked seats per session (cancelled/rescheduled registrations excluded)."""
    if not session_ids:
        return {}
    rows = db.execute(
        select(WorkshopRegistration.session_id, func.coalesce(func.sum(WorkshopRegistration.seats), 0))
        .where(
            WorkshopRegistration.session_id.in_(session_ids),
            WorkshopRegistration.attendance_status.notin_(INACTIVE_REG_STATUSES),
        )
        .group_by(WorkshopRegistration.session_id)
    ).all()
    return {int(sid): int(cnt) for sid, cnt in rows}


def get_session_booked_seats(db: Session, session_id: int) -> int:
    return get_booked_seats_map(db, [session_id]).get(session_id, 0)


def sync_session_status(db: Session, session: WorkshopSession) -> None:
    if session.status not in (WORKSHOP_STATUS_OPEN, WORKSHOP_STATUS_FULL):
        return
    booked = get_session_booked_seats(db, session.id)
    session.status = WORKSHOP_STATUS_FULL if booked >= session.max_participants else WORKSHOP_STATUS_OPEN
    db.flush()


def quote_registration(db: Session, session: WorkshopSession, seats: int, promo_code: Optional[str]):
    """Return (subtotal, discount, promo, error)."""
    subtotal = session.price * seats
    if promo_code and promo_code.strip():
        promo, discount, err = evaluate_promo(
            db, promo_code, kind="CLASS", subtotal=subtotal, session_id=session.id
        )
        return subtotal, discount, promo, err
    return subtotal, 0, None, None


def register_for_workshop(db: Session, payload: WorkshopRegistrationCreate) -> WorkshopRegistration:
    session = db.get(WorkshopSession, payload.session_id)
    if not session:
        raise ValueError("Jadwal Pop-Up Class tidak ditemukan.")
    if session.status != WORKSHOP_STATUS_OPEN:
        raise ValueError("Maaf, pendaftaran untuk kelas ini sudah penuh atau ditutup.")

    remaining = max(0, session.max_participants - get_session_booked_seats(db, session.id))
    if payload.seats > remaining:
        raise ValueError(f"Sisa kuota hanya {remaining} kursi untuk kelas ini.")

    subtotal, discount, promo, err = quote_registration(db, session, payload.seats, payload.promo_code)
    if err:
        raise ValueError(err)
    if promo is not None and not claim_promo_quota(db, promo):
        raise ValueError("Kuota promo baru saja habis.")

    customer = upsert_customer(db, phone=payload.participant_phone, name=payload.participant_name)

    reg_code = generate_secure_code("CLS", 6)
    while db.execute(select(WorkshopRegistration).where(WorkshopRegistration.reg_code == reg_code)).scalar_one_or_none():
        reg_code = generate_secure_code("CLS", 6)

    now = utcnow_naive()
    reg = WorkshopRegistration(
        reg_code=reg_code,
        session_id=session.id,
        customer_id=customer.id,
        participant_name=payload.participant_name,
        participant_phone=payload.participant_phone,
        participant_age_group=payload.participant_age_group,
        seats=payload.seats,
        notes=clean_text(payload.notes, 400) or None,
        payment_method=payload.payment_method,
        subtotal_amount=subtotal,
        promo_code=promo.code if promo else None,
        discount_amount=discount,
        total_amount=max(0, subtotal - discount),
        paid_amount=0,
        refunded_amount=0,
        payment_status=REG_PAY_BAYAR_HARI_H if payload.payment_method == WORKSHOP_PAY_METHOD_ONSITE else REG_PAY_MENUNGGU,
        attendance_status=REG_STATUS_TERDAFTAR,
        created_at=now,
        updated_at=now,
    )
    db.add(reg)
    db.flush()
    sync_session_status(db, session)
    return reg


def confirm_registration_payment(db: Session, reg: WorkshopRegistration) -> None:
    if reg.attendance_status == REG_STATUS_DIBATALKAN:
        raise ValueError("Pendaftaran yang sudah dibatalkan tidak bisa dikonfirmasi.")
    now = utcnow_naive()
    reg.paid_amount = reg.total_amount
    reg.payment_status = REG_PAY_LUNAS
    reg.paid_at = now
    reg.updated_at = now
    db.flush()


def mark_registration_attendance(db: Session, reg: WorkshopRegistration, status: str) -> None:
    if reg.attendance_status in INACTIVE_REG_STATUSES:
        raise ValueError("Pendaftaran ini sudah dibatalkan / dipindahkan.")
    if status not in (REG_STATUS_TERDAFTAR, REG_STATUS_HADIR, REG_STATUS_TIDAK_HADIR):
        raise ValueError("Status kehadiran tidak valid.")
    now = utcnow_naive()
    reg.attendance_status = status
    if status == REG_STATUS_HADIR:
        reg.checked_in_at = now
    reg.updated_at = now
    db.flush()


def reschedule_registration(db: Session, reg: WorkshopRegistration, target_session_id: int) -> WorkshopSession:
    if reg.attendance_status in INACTIVE_REG_STATUSES:
        raise ValueError("Pendaftaran ini tidak dapat diganti jadwal.")
    if reg.session_id == target_session_id:
        raise ValueError("Pilih jadwal Pop-Up Class lain untuk ganti jadwal.")

    old_session = db.get(WorkshopSession, reg.session_id)
    target = db.get(WorkshopSession, target_session_id)
    if not target:
        raise ValueError("Jadwal tujuan tidak ditemukan.")
    if target.status != WORKSHOP_STATUS_OPEN:
        raise ValueError("Jadwal tujuan sudah penuh atau tidak aktif.")
    if reg.seats > target.max_participants - get_session_booked_seats(db, target.id):
        raise ValueError("Kuota kursi pada jadwal tujuan tidak mencukupi.")

    reg.rescheduled_from_session_id = reg.session_id
    reg.session_id = target.id
    reg.attendance_status = REG_STATUS_TERDAFTAR
    reg.updated_at = utcnow_naive()
    db.flush()
    if old_session:
        sync_session_status(db, old_session)
    sync_session_status(db, target)
    return target


def cancel_registration(db: Session, reg: WorkshopRegistration, *, reason: str, do_refund: bool = True) -> None:
    if reg.attendance_status == REG_STATUS_DIBATALKAN:
        raise ValueError("Pendaftaran ini sudah dibatalkan.")
    clean_reason = clean_text(reason, 300)
    if len(clean_reason) < 3:
        raise ValueError("Alasan pembatalan wajib diisi minimal 3 karakter.")

    if reg.paid_amount > 0 and do_refund:
        reg.refunded_amount = reg.paid_amount
        reg.payment_status = REG_PAY_REFUNDED
    reg.attendance_status = REG_STATUS_DIBATALKAN
    reg.cancel_reason = clean_reason
    reg.updated_at = utcnow_naive()
    if reg.promo_code:
        release_promo_quota(db, reg.promo_code)
    db.flush()
    session = db.get(WorkshopSession, reg.session_id)
    if session:
        sync_session_status(db, session)


def set_session_status(db: Session, session: WorkshopSession, status: str) -> None:
    if status not in WORKSHOP_SETTABLE_STATUSES:
        raise ValueError("Status kelas tidak valid.")
    session.status = status
    db.flush()
    if status == WORKSHOP_STATUS_OPEN:
        sync_session_status(db, session)
