"""Public JSON APIs: guest orders, scope-aware promo validation, Pop-Up Class booking, collaborations, reviews."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.collaboration import CollaborationInquiry
from app.models.constants import COLLAB_STATUS_BARU, COLLAB_TIME_SLOTS, utcnow_naive
from app.models.review import Review
from app.models.workshop import WorkshopSession
from app.schemas.collaboration import CollaborationInquiryCreate
from app.schemas.order import GuestOrderCreate
from app.schemas.promo_review import PromoValidateRequest, PublicReviewCreate
from app.schemas.workshop import WorkshopRegistrationCreate
from app.security.rate_limit import get_client_ip, is_public_rate_limited, record_public_rate_event
from app.security.sanitization import clean_text, generate_secure_code
from app.services.order_service import compute_cart_items, create_guest_order
from app.services.promo_service import KIND_CLASS, KIND_ORDER, evaluate_promo
from app.services.workshop_service import register_for_workshop
from app.utils.formatting import format_id_date
from app.utils.whatsapp import build_wa_url

router = APIRouter(prefix="/api", tags=["public-api"])


@router.post("/promos/validate")
def api_validate_promo(payload: PromoValidateRequest, db: Session = Depends(get_db)):
    if payload.session_id is not None:
        session = db.get(WorkshopSession, payload.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Jadwal Pop-Up Class tidak ditemukan.")
        subtotal = session.price * payload.seats
        promo, discount, err = evaluate_promo(
            db,
            payload.code,
            kind=KIND_CLASS,
            subtotal=subtotal,
            session_id=session.id,
        )
    else:
        try:
            resolved, subtotal = compute_cart_items(db, payload.items)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        promo, discount, err = evaluate_promo(
            db,
            payload.code,
            kind=KIND_ORDER,
            subtotal=subtotal,
            product_lines=[(e["product"].id, e["subtotal"]) for e in resolved],
        )

    if err or not promo:
        raise HTTPException(status_code=400, detail=err or "Kode promo tidak valid.")

    return {
        "valid": True,
        "code": promo.code,
        "title": promo.title,
        "subtotal": subtotal,
        "discount_amount": discount,
        "final_total": max(0, subtotal - discount),
    }


@router.post("/orders", status_code=201)
def api_create_order(payload: GuestOrderCreate, request: Request, db: Session = Depends(get_db)):
    if payload.website_url:
        raise HTTPException(status_code=400, detail="Permintaan tidak valid.")

    ip = get_client_ip(request)
    if is_public_rate_limited(db, bucket="orders", ip_address=ip, max_requests=10, window_minutes=15):
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan. Coba lagi beberapa menit lagi.")

    try:
        order = create_guest_order(db, payload)
        record_public_rate_event(db, bucket="orders", ip_address=ip)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "order_code": order.order_code,
        "total_amount": order.total_amount,
        "dp_amount": order.dp_amount,
        "redirect_url": f"/order/{order.order_code}",
    }


@router.post("/workshops/register", status_code=201)
def api_register_workshop(
    payload: WorkshopRegistrationCreate, request: Request, db: Session = Depends(get_db)
):
    if payload.website_url:
        raise HTTPException(status_code=400, detail="Permintaan tidak valid.")

    ip = get_client_ip(request)
    if is_public_rate_limited(db, bucket="workshops", ip_address=ip, max_requests=10, window_minutes=15):
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan pendaftaran. Coba lagi sebentar lagi.")

    try:
        reg = register_for_workshop(db, payload)
        record_public_rate_event(db, bucket="workshops", ip_address=ip)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "reg_code": reg.reg_code,
        "total_amount": reg.total_amount,
        "payment_status": reg.payment_status,
        "redirect_url": f"/kelas/{reg.reg_code}",
    }


@router.post("/collaborations", status_code=201)
def api_create_collaboration(
    payload: CollaborationInquiryCreate, request: Request, db: Session = Depends(get_db)
):
    if payload.website_url:
        raise HTTPException(status_code=400, detail="Permintaan tidak valid.")

    ip = get_client_ip(request)
    if is_public_rate_limited(db, bucket="collaborations", ip_address=ip, max_requests=5, window_minutes=15):
        raise HTTPException(status_code=429, detail="Terlalu banyak pengajuan kolaborasi. Coba lagi nanti.")

    code = generate_secure_code("CLB", 6)
    while db.execute(
        select(CollaborationInquiry).where(CollaborationInquiry.inquiry_code == code)
    ).scalar_one_or_none():
        code = generate_secure_code("CLB", 6)

    now = utcnow_naive()
    inquiry = CollaborationInquiry(
        inquiry_code=code,
        contact_name=clean_text(payload.contact_name, 120),
        organization_name=clean_text(payload.organization_name, 140),
        phone=payload.phone,
        collab_type=clean_text(payload.collab_type, 60),
        estimated_participants=payload.estimated_participants,
        preferred_date=payload.preferred_date,
        preferred_time_slot=payload.preferred_time_slot,
        location=clean_text(payload.location, 140) or None,
        message=clean_text(payload.message, 1000),
        status=COLLAB_STATUS_BARU,
        created_at=now,
        updated_at=now,
    )
    db.add(inquiry)
    record_public_rate_event(db, bucket="collaborations", ip_address=ip)
    db.commit()

    slot_label = COLLAB_TIME_SLOTS.get(inquiry.preferred_time_slot or "", "-")
    date_label = format_id_date(inquiry.preferred_date) if inquiry.preferred_date else "Fleksibel"
    wa_msg = (
        f"Halo Kak Admin {settings.BRAND_NAME}!\n"
        f"Saya baru saja mengirim pengajuan kolaborasi *{code}*:\n"
        f"- Nama: {inquiry.contact_name}\n"
        f"- Instansi/Kafe/Komunitas: {inquiry.organization_name}\n"
        f"- Jenis: {inquiry.collab_type}\n"
        f"- Rencana Jadwal: {date_label} ({slot_label})\n"
        f"- Pesan: {inquiry.message}"
    )

    return {
        "inquiry_code": code,
        "message": "Pengajuan kolaborasi berhasil terkirim! Tim Lezza Craft akan segera menghubungi Anda.",
        "wa_url": build_wa_url(wa_msg),
    }


@router.post("/reviews", status_code=201)
def api_create_review(payload: PublicReviewCreate, request: Request, db: Session = Depends(get_db)):
    if payload.website_url:
        raise HTTPException(status_code=400, detail="Permintaan tidak valid.")

    ip = get_client_ip(request)
    if is_public_rate_limited(db, bucket="reviews", ip_address=ip, max_requests=5, window_minutes=15):
        raise HTTPException(status_code=429, detail="Terlalu banyak kiriman ulasan. Coba lagi nanti.")

    review = Review(
        reviewer_name=clean_text(payload.reviewer_name, 80),
        rating=payload.rating,
        comment=clean_text(payload.comment, 600),
        context_label=clean_text(payload.context_label, 60) or "Produk Kawat Bulu",
        reference_code=clean_text(payload.reference_code, 20).upper() or None,
        is_approved=False,
        is_featured=False,
        created_at=utcnow_naive(),
    )
    db.add(review)
    record_public_rate_event(db, bucket="reviews", ip_address=ip)
    db.commit()

    return {
        "ok": True,
        "message": "Terima kasih atas ulasannya! Ulasan akan tampil setelah disetujui oleh Admin Lezza Craft.",
    }
