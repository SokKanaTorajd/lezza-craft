"""Admin Pop-Up Class routes: urgency tabs, search, dual pagination, class detail, participants, moments."""

from __future__ import annotations

import secrets
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.constants import (
    REG_PAY_MENUNGGU,
    REG_STATUS_DIBATALKAN,
    REG_STATUS_RESCHEDULED,
    WORKSHOP_STATUS_CANCELLED,
    WORKSHOP_STATUS_DONE,
    WORKSHOP_STATUS_DRAFT,
    WORKSHOP_STATUS_FULL,
    WORKSHOP_STATUS_OPEN,
    utcnow_naive,
)
from app.models.workshop import GalleryMoment, WorkshopRegistration, WorkshopSession
from app.security.rate_limit import get_client_ip
from app.security.sanitization import clean_text, is_safe_image_url
from app.security.session import verify_csrf_token
from app.services.audit_service import record_audit
from app.services.pagination import paginate
from app.services.stats_service import classes_kpis
from app.services.storage_service import store_image
from app.services.workshop_service import (
    cancel_registration,
    confirm_registration_payment,
    get_booked_seats_map,
    mark_registration_attendance,
    reschedule_registration,
    set_session_status,
)
from app.utils.formatting import slugify, today_wib
from app.utils.whatsapp import build_workshop_reminder_wa_url
from app.web import FLASH_MESSAGES, admin_redirect, require_admin_session, templates

router = APIRouter(prefix="/admin/classes", tags=["admin-classes"])


@router.get("", response_class=HTMLResponse)
def admin_classes_list(
    request: Request,
    tab: str = Query(default="upcoming"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    valid_tabs = {"upcoming", "pending_payment", "completed", "draft_cancelled", "moments"}
    active_tab = tab if tab in valid_tabs else "upcoming"
    clean_q = q.strip()
    today = today_wib()

    session_page = None
    reg_page = None
    moment_page = None
    booked_map = {}
    open_sessions = db.execute(
        select(WorkshopSession).where(WorkshopSession.status == WORKSHOP_STATUS_OPEN).order_by(WorkshopSession.session_date)
    ).scalars().all()

    if active_tab in ("upcoming", "completed", "draft_cancelled"):
        stmt = select(WorkshopSession)
        if active_tab == "upcoming":
            stmt = stmt.where(
                WorkshopSession.status.in_([WORKSHOP_STATUS_OPEN, WORKSHOP_STATUS_FULL]),
                WorkshopSession.session_date >= today,
            ).order_by(WorkshopSession.session_date.asc(), WorkshopSession.start_time.asc())
        elif active_tab == "completed":
            stmt = stmt.where(
                or_(
                    WorkshopSession.status == WORKSHOP_STATUS_DONE,
                    (WorkshopSession.status.in_([WORKSHOP_STATUS_OPEN, WORKSHOP_STATUS_FULL]) & (WorkshopSession.session_date < today)),
                )
            ).order_by(WorkshopSession.session_date.desc())
        else:
            stmt = stmt.where(
                WorkshopSession.status.in_([WORKSHOP_STATUS_DRAFT, WORKSHOP_STATUS_CANCELLED])
            ).order_by(WorkshopSession.session_date.desc())

        if clean_q:
            like = f"%{clean_q}%"
            stmt = stmt.where(
                or_(WorkshopSession.title.ilike(like), WorkshopSession.venue_name.ilike(like), WorkshopSession.theme_craft.ilike(like))
            )
        session_page = paginate(db, stmt, page=page, per_page=6)
        booked_map = get_booked_seats_map(db, [s.id for s in session_page.items])

    elif active_tab == "pending_payment":
        stmt = (
            select(WorkshopRegistration)
            .options(selectinload(WorkshopRegistration.session))
            .where(
                WorkshopRegistration.payment_status == REG_PAY_MENUNGGU,
                WorkshopRegistration.attendance_status.notin_([REG_STATUS_DIBATALKAN, REG_STATUS_RESCHEDULED]),
            )
            .order_by(WorkshopRegistration.created_at.desc())
        )
        if clean_q:
            like = f"%{clean_q}%"
            stmt = stmt.where(
                or_(
                    WorkshopRegistration.reg_code.ilike(like),
                    WorkshopRegistration.participant_name.ilike(like),
                    WorkshopRegistration.participant_phone.ilike(like),
                )
            )
        reg_page = paginate(db, stmt, page=page, per_page=10)
        reg_page.items = [
            {"obj": r, "reminder_wa": build_workshop_reminder_wa_url(r, r.session) if r.session else "#"}
            for r in reg_page.items
        ]

    else:  # moments
        stmt = select(GalleryMoment).order_by(GalleryMoment.sort_order, GalleryMoment.id.desc())
        if clean_q:
            like = f"%{clean_q}%"
            stmt = stmt.where(or_(GalleryMoment.title.ilike(like), GalleryMoment.location.ilike(like)))
        moment_page = paginate(db, stmt, page=page, per_page=8)

    return templates.TemplateResponse(
        request,
        "admin/classes.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "classes",
            "page_title": "Pop-Up Class",
            "page_subtitle": "Kelola jadwal kelas, konfirmasi pembayaran peserta, absensi, dan galeri momen",
            "show_period_filter": False,
            "kpis": classes_kpis(db),
            "active_tab": active_tab,
            "q": clean_q,
            "session_page": session_page,
            "reg_page": reg_page,
            "moment_page": moment_page,
            "booked_map": booked_map,
            "open_sessions": open_sessions,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.get("/{session_id}", response_class=HTMLResponse)
def admin_class_detail(
    session_id: int,
    request: Request,
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    ws = db.get(WorkshopSession, session_id)
    if not ws:
        return admin_redirect("/admin/classes", err="Kelas tidak ditemukan.")

    clean_q = q.strip()
    stmt = (
        select(WorkshopRegistration)
        .where(WorkshopRegistration.session_id == session_id)
        .order_by(WorkshopRegistration.created_at.desc())
    )
    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                WorkshopRegistration.reg_code.ilike(like),
                WorkshopRegistration.participant_name.ilike(like),
                WorkshopRegistration.participant_phone.ilike(like),
            )
        )

    reg_page = paginate(db, stmt, page=page, per_page=10)
    reg_page.items = [
        {"obj": r, "reminder_wa": build_workshop_reminder_wa_url(r, ws)} for r in reg_page.items
    ]
    booked = get_booked_seats_map(db, [ws.id]).get(ws.id, 0)
    other_open = db.execute(
        select(WorkshopSession).where(
            WorkshopSession.status == WORKSHOP_STATUS_OPEN,
            WorkshopSession.id != ws.id,
        ).order_by(WorkshopSession.session_date)
    ).scalars().all()

    return templates.TemplateResponse(
        request,
        "admin/class_detail.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "classes",
            "page_title": f"Detail Kelas: {ws.title}",
            "page_subtitle": f"{ws.venue_name} • Kapasitas {booked}/{ws.max_participants} kursi",
            "show_period_filter": False,
            "ws": ws,
            "booked": booked,
            "reg_page": reg_page,
            "other_open_sessions": other_open,
            "q": clean_q,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.post("/sessions/create")
async def admin_create_session(
    request: Request,
    title: str = Form(...),
    theme_craft: str = Form(...),
    session_date: str = Form(...),
    start_time: str = Form(default="15:00"),
    duration_hours: int = Form(default=2),
    venue_name: str = Form(...),
    partner_name: str = Form(default=""),
    audience_type: str = Form(default="mixed"),
    age_note: str = Form(default="Terbuka untuk pemula"),
    max_participants: int = Form(default=15),
    price: int = Form(default=40000),
    status: str = Form(default=WORKSHOP_STATUS_OPEN),
    description: str = Form(...),
    benefits: str = Form(...),
    cover_file: Optional[UploadFile] = File(default=None),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/classes", flash="csrf_error")

    cover_url = "/static/images/classes/moment-kids-cafe.jpg"
    if cover_file and cover_file.filename:
        try:
            cover_url = store_image(raw=await cover_file.read(), folder="classes")
        except ValueError as exc:
            return admin_redirect("/admin/classes", err=str(exc))

    slug = f"{slugify(title)}-{secrets.token_hex(3)}"
    ws = WorkshopSession(
        title=clean_text(title, 140),
        slug=slug,
        theme_craft=clean_text(theme_craft, 100),
        description=clean_text(description, 1000),
        benefits=benefits.strip(),
        session_date=session_date.strip(),
        start_time=start_time.strip() or "15:00",
        duration_hours=max(1, min(8, duration_hours)),
        venue_name=clean_text(venue_name, 140),
        partner_name=clean_text(partner_name, 120) or None,
        audience_type=audience_type if audience_type in ("kids", "adult", "mixed") else "mixed",
        age_note=clean_text(age_note, 160) or "Terbuka untuk pemula",
        max_participants=max(1, min(50, max_participants)),
        price=max(0, price),
        cover_image_url=cover_url,
        status=status if status in (WORKSHOP_STATUS_OPEN, WORKSHOP_STATUS_DRAFT) else WORKSHOP_STATUS_OPEN,
        created_at=utcnow_naive(),
    )
    db.add(ws)
    record_audit(
        db,
        category="WORKSHOP",
        action="WORKSHOP_CREATED",
        entity_type="workshop",
        entity_ref=slug,
        summary=f"Jadwal baru: {ws.title} ({ws.session_date})",
        ip_address=get_client_ip(request),
    )
    db.commit()
    target_tab = "draft_cancelled" if ws.status == WORKSHOP_STATUS_DRAFT else "upcoming"
    return admin_redirect("/admin/classes", flash="session_saved", params={"tab": target_tab})


@router.post("/{session_id}/status")
def admin_update_session_status(
    session_id: int,
    request: Request,
    status: str = Form(...),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect(f"/admin/classes/{session_id}", flash="csrf_error")

    ws = db.get(WorkshopSession, session_id)
    if not ws:
        return admin_redirect("/admin/classes", err="Kelas tidak ditemukan.")
    try:
        set_session_status(db, ws, status)
        record_audit(
            db,
            category="WORKSHOP",
            action="WORKSHOP_STATUS_UPDATED",
            entity_type="workshop",
            entity_ref=ws.slug,
            summary=f"Status kelas {ws.title} -> {ws.status}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect(f"/admin/classes/{session_id}", err=str(exc))
    return admin_redirect(f"/admin/classes/{session_id}", flash="session_updated")


@router.post("/registrations/{reg_id}/confirm-payment")
def admin_confirm_reg_payment(
    reg_id: int,
    request: Request,
    return_to: str = Form(default="/admin/classes?tab=pending_payment"),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    safe_target = return_to if return_to.startswith("/admin/classes") else "/admin/classes"
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect(safe_target.split("?")[0], flash="csrf_error")

    reg = db.get(WorkshopRegistration, reg_id)
    if not reg:
        return admin_redirect("/admin/classes", err="Pendaftaran tidak ditemukan.")
    try:
        confirm_registration_payment(db, reg)
        record_audit(
            db,
            category="WORKSHOP",
            action="WORKSHOP_PAYMENT_CONFIRMED",
            entity_type="workshop_reg",
            entity_ref=reg.reg_code,
            summary=f"Pembayaran Lunas peserta {reg.participant_name} ({reg.reg_code})",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect(safe_target.split("?")[0], err=str(exc))
    return admin_redirect(f"/admin/classes/{reg.session_id}", flash="reg_paid")


@router.post("/registrations/{reg_id}/attendance")
def admin_update_reg_attendance(
    reg_id: int,
    request: Request,
    status: str = Form(...),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    reg = db.get(WorkshopRegistration, reg_id)
    if not reg:
        return admin_redirect("/admin/classes", err="Pendaftaran tidak ditemukan.")
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect(f"/admin/classes/{reg.session_id}", flash="csrf_error")
    try:
        mark_registration_attendance(db, reg, status)
        record_audit(
            db,
            category="WORKSHOP",
            action="WORKSHOP_ATTENDANCE_UPDATED",
            entity_type="workshop_reg",
            entity_ref=reg.reg_code,
            summary=f"Kehadiran {reg.reg_code} -> {status}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect(f"/admin/classes/{reg.session_id}", err=str(exc))
    return admin_redirect(f"/admin/classes/{reg.session_id}", flash="reg_attendance")


@router.post("/registrations/{reg_id}/reschedule")
def admin_reschedule_reg(
    reg_id: int,
    request: Request,
    target_session_id: int = Form(...),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    reg = db.get(WorkshopRegistration, reg_id)
    if not reg:
        return admin_redirect("/admin/classes", err="Pendaftaran tidak ditemukan.")
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect(f"/admin/classes/{reg.session_id}", flash="csrf_error")
    old_sid = reg.session_id
    try:
        target = reschedule_registration(db, reg, target_session_id)
        record_audit(
            db,
            category="WORKSHOP",
            action="WORKSHOP_RESCHEDULED",
            entity_type="workshop_reg",
            entity_ref=reg.reg_code,
            summary=f"Reschedule {reg.reg_code} ke {target.title} ({target.session_date})",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect(f"/admin/classes/{old_sid}", err=str(exc))
    return admin_redirect(f"/admin/classes/{old_sid}", flash="reg_rescheduled")


@router.post("/registrations/{reg_id}/cancel")
def admin_cancel_reg(
    reg_id: int,
    request: Request,
    reason: str = Form(...),
    do_refund: str = Form(default="1"),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    reg = db.get(WorkshopRegistration, reg_id)
    if not reg:
        return admin_redirect("/admin/classes", err="Pendaftaran tidak ditemukan.")
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect(f"/admin/classes/{reg.session_id}", flash="csrf_error")
    try:
        cancel_registration(db, reg, reason=reason, do_refund=(do_refund == "1"))
        record_audit(
            db,
            category="WORKSHOP",
            level="WARNING",
            action="WORKSHOP_REG_CANCELLED",
            entity_type="workshop_reg",
            entity_ref=reg.reg_code,
            summary=f"Batal kelas {reg.reg_code} (refund={do_refund == '1'}): {reason}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect(f"/admin/classes/{reg.session_id}", err=str(exc))
    return admin_redirect(f"/admin/classes/{reg.session_id}", flash="reg_cancelled")


@router.post("/moments/create")
async def admin_create_moment(
    request: Request,
    title: str = Form(...),
    caption: str = Form(...),
    location: str = Form(default="Situbondo, Jawa Timur"),
    event_date: str = Form(default="Pop-Up Class"),
    image_url: str = Form(default=""),
    image_file: Optional[UploadFile] = File(default=None),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/classes", flash="csrf_error", params={"tab": "moments"})

    final_url = image_url.strip()
    if image_file and image_file.filename:
        try:
            final_url = store_image(raw=await image_file.read(), folder="classes")
        except ValueError as exc:
            return admin_redirect("/admin/classes", err=str(exc), params={"tab": "moments"})

    if not is_safe_image_url(final_url):
        return admin_redirect("/admin/classes", err="Upload foto valid (JPEG/PNG/WebP) atau URL https://.", params={"tab": "moments"})

    db.add(
        GalleryMoment(
            title=clean_text(title, 120),
            caption=clean_text(caption, 400),
            location=clean_text(location, 120) or "Situbondo, Jawa Timur",
            event_date=clean_text(event_date, 40) or "Pop-Up Class",
            image_url=final_url,
            is_visible=True,
            created_at=utcnow_naive(),
        )
    )
    record_audit(
        db,
        category="WORKSHOP",
        action="MOMENT_CREATED",
        entity_type="gallery_moment",
        entity_ref=None,
        summary=f"Tambah foto momen: {clean_text(title, 120)}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/classes", flash="moment_saved", params={"tab": "moments"})


@router.post("/moments/{moment_id}/delete")
def admin_delete_moment(
    moment_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/classes", flash="csrf_error", params={"tab": "moments"})

    m = db.get(GalleryMoment, moment_id)
    if m:
        db.delete(m)
        db.commit()
    return admin_redirect("/admin/classes", flash="moment_deleted", params={"tab": "moments"})
