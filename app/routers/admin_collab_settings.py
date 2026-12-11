"""Admin Kolaborasi, Pengaturan (Rekening Bank, WhatsApp CS, PIN), and dedicated Log Aktivitas routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.audit import AuditLog
from app.models.collaboration import CollaborationInquiry
from app.models.constants import COLLAB_STATUSES, utcnow_naive
from app.models.site import BankAccount, WhatsAppContact
from app.schemas.common import phone_to_wa_number
from app.security.pin import set_admin_pin, verify_admin_pin
from app.security.rate_limit import get_client_ip
from app.security.sanitization import clean_text
from app.security.session import verify_csrf_token
from app.services.audit_service import record_audit
from app.services.pagination import paginate
from app.services.site_service import activate_bank_account, activate_whatsapp_contact
from app.services.stats_service import collab_kpis
from app.utils.whatsapp import build_wa_url
from app.web import FLASH_MESSAGES, admin_redirect, require_admin_session, templates

router = APIRouter(prefix="/admin", tags=["admin-collab-settings"])


# ---------------------------------------------------------------- Kolaborasi

@router.get("/collaborations", response_class=HTMLResponse)
def admin_collaborations_list(
    request: Request,
    status: str = Query(default="all"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    clean_status = status.strip().upper()
    clean_q = q.strip()
    stmt = select(CollaborationInquiry).order_by(CollaborationInquiry.created_at.desc())
    if clean_status in COLLAB_STATUSES:
        stmt = stmt.where(CollaborationInquiry.status == clean_status)
    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                CollaborationInquiry.organization_name.ilike(like),
                CollaborationInquiry.contact_name.ilike(like),
                CollaborationInquiry.inquiry_code.ilike(like),
            )
        )

    paged = paginate(db, stmt, page=page, per_page=10)
    paged.items = [
        {
            "obj": c,
            "reply_wa": build_wa_url(
                f"Halo Kak {c.contact_name} dari {c.organization_name}! Terima kasih sudah mengajukan kolaborasi {c.collab_type} bersama Lezza Craft. Yuk kita bahas detailnya!",
                phone=c.phone,
            ),
        }
        for c in paged.items
    ]

    return templates.TemplateResponse(
        request,
        "admin/collaborations.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "collaborations",
            "page_title": "Kolaborasi & Event",
            "page_subtitle": "Kelola pengajuan kerja sama kafe, komunitas, private workshop, dan souvenir acara",
            "show_period_filter": False,
            "kpis": collab_kpis(db),
            "page_obj": paged,
            "status_filter": status,
            "q": clean_q,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.post("/collaborations/{collab_id}/status")
def admin_update_collab_status(
    collab_id: int,
    request: Request,
    status: str = Form(...),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/collaborations", flash="csrf_error")

    collab = db.get(CollaborationInquiry, collab_id)
    if collab and status in COLLAB_STATUSES:
        collab.status = status
        collab.updated_at = utcnow_naive()
        record_audit(
            db,
            category="KOLABORASI",
            action="COLLAB_STATUS_UPDATED",
            entity_type="collaboration",
            entity_ref=collab.inquiry_code,
            summary=f"Kolaborasi {collab.organization_name} -> {status}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    return admin_redirect("/admin/collaborations", flash="collab_updated")


# ---------------------------------------------------------------- Pengaturan (Bank, WA CS, PIN)

@router.get("/settings", response_class=HTMLResponse)
def admin_settings_page(
    request: Request,
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    banks = db.execute(select(BankAccount).order_by(BankAccount.is_active.desc(), BankAccount.id)).scalars().all()
    wa_contacts = db.execute(select(WhatsAppContact).order_by(WhatsAppContact.is_active.desc(), WhatsAppContact.id)).scalars().all()

    return templates.TemplateResponse(
        request,
        "admin/settings.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "settings",
            "page_title": "Pengaturan Toko & Keamanan",
            "page_subtitle": "Kelola rekening bank aktif, nomor WhatsApp Customer Service utama, dan PIN Admin",
            "show_period_filter": False,
            "banks": banks,
            "wa_contacts": wa_contacts,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.post("/settings/banks/create")
def admin_create_bank(
    request: Request,
    bank_name: str = Form(...),
    account_number: str = Form(...),
    holder_name: str = Form(...),
    make_active: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    clean_num = "".join(ch for ch in account_number if ch.isdigit())
    if len(clean_num) < 5:
        return admin_redirect("/admin/settings", err="Nomor rekening minimal 5 digit angka.")

    acc = BankAccount(
        bank_name=clean_text(bank_name, 60).upper(),
        account_number=clean_num,
        holder_name=clean_text(holder_name, 120),
        is_active=False,
    )
    db.add(acc)
    db.flush()
    if make_active in ("1", "true", "on") or db.execute(select(func.count(BankAccount.id))).scalar_one() == 1:
        activate_bank_account(db, acc.id)
    record_audit(
        db,
        category="PENGATURAN",
        action="BANK_CREATED",
        entity_type="bank_account",
        entity_ref=f"{acc.bank_name}-{clean_num[-4:]}",
        summary=f"Tambah rekening {acc.bank_name} a.n. {acc.holder_name}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/settings", flash="bank_saved")


@router.post("/settings/banks/{bank_id}/update")
def admin_update_bank(
    bank_id: int,
    request: Request,
    bank_name: str = Form(...),
    account_number: str = Form(...),
    holder_name: str = Form(...),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    acc = db.get(BankAccount, bank_id)
    if not acc:
        return admin_redirect("/admin/settings", err="Rekening tidak ditemukan.")

    clean_num = "".join(ch for ch in account_number if ch.isdigit())
    if len(clean_num) < 5:
        return admin_redirect("/admin/settings", err="Nomor rekening minimal 5 digit angka.")

    acc.bank_name = clean_text(bank_name, 60).upper()
    acc.account_number = clean_num
    acc.holder_name = clean_text(holder_name, 120)
    record_audit(
        db,
        category="PENGATURAN",
        action="BANK_UPDATED",
        entity_type="bank_account",
        entity_ref=f"bank#{bank_id}",
        summary=f"Perbarui rekening {acc.bank_name} a.n. {acc.holder_name}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/settings", flash="bank_saved")


@router.post("/settings/banks/{bank_id}/activate")
def admin_activate_bank(
    bank_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    acc = activate_bank_account(db, bank_id)
    if not acc:
        return admin_redirect("/admin/settings", err="Rekening tidak ditemukan.")
    record_audit(
        db,
        category="PENGATURAN",
        action="BANK_ACTIVATED",
        entity_type="bank_account",
        entity_ref=f"bank#{bank_id}",
        summary=f"Aktifkan rekening utama: {acc.bank_name} a.n. {acc.holder_name}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/settings", flash="bank_activated")


@router.post("/settings/banks/{bank_id}/delete")
def admin_delete_bank(
    bank_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    total = db.execute(select(func.count(BankAccount.id))).scalar_one()
    if total <= 1:
        return admin_redirect("/admin/settings", err="Minimal harus ada 1 rekening bank tersimpan.")

    acc = db.get(BankAccount, bank_id)
    if acc:
        was_active = acc.is_active
        db.delete(acc)
        db.flush()
        if was_active:
            fallback = db.execute(select(BankAccount).order_by(BankAccount.id)).scalars().first()
            if fallback:
                fallback.is_active = True
        record_audit(
            db,
            category="PENGATURAN",
            level="WARNING",
            action="BANK_DELETED",
            entity_type="bank_account",
            entity_ref=f"bank#{bank_id}",
            summary="Hapus rekening bank",
            ip_address=get_client_ip(request),
        )
        db.commit()
    return admin_redirect("/admin/settings", flash="bank_deleted")


@router.post("/settings/wa/create")
def admin_create_wa(
    request: Request,
    label: str = Form(...),
    number: str = Form(...),
    make_active: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    normalized = phone_to_wa_number(number)
    if len(normalized) < 10 or len(normalized) > 15:
        return admin_redirect("/admin/settings", err="Nomor WhatsApp tidak valid.")

    contact = WhatsAppContact(
        label=clean_text(label, 60) or "CS Lezza Craft",
        number=normalized,
        is_active=False,
    )
    db.add(contact)
    db.flush()
    if make_active in ("1", "true", "on") or db.execute(select(func.count(WhatsAppContact.id))).scalar_one() == 1:
        activate_whatsapp_contact(db, contact.id)
    record_audit(
        db,
        category="PENGATURAN",
        action="WA_CREATED",
        entity_type="whatsapp_contact",
        entity_ref=normalized,
        summary=f"Tambah kontak WA CS: {contact.label}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/settings", flash="wa_saved")


@router.post("/settings/wa/{contact_id}/activate")
def admin_activate_wa(
    contact_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    contact = activate_whatsapp_contact(db, contact_id)
    if not contact:
        return admin_redirect("/admin/settings", err="Kontak WhatsApp tidak ditemukan.")
    record_audit(
        db,
        category="PENGATURAN",
        action="WA_ACTIVATED",
        entity_type="whatsapp_contact",
        entity_ref=contact.number,
        summary=f"Aktifkan nomor WA CS utama: {contact.label}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/settings", flash="wa_activated")


@router.post("/settings/wa/{contact_id}/delete")
def admin_delete_wa(
    contact_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    total = db.execute(select(func.count(WhatsAppContact.id))).scalar_one()
    if total <= 1:
        return admin_redirect("/admin/settings", err="Minimal harus ada 1 nomor WhatsApp CS aktif.")

    contact = db.get(WhatsAppContact, contact_id)
    if contact:
        was_active = contact.is_active
        db.delete(contact)
        db.flush()
        if was_active:
            fallback = db.execute(select(WhatsAppContact).order_by(WhatsAppContact.id)).scalars().first()
            if fallback:
                fallback.is_active = True
        db.commit()
    return admin_redirect("/admin/settings", flash="wa_deleted")


@router.post("/settings/pin")
def admin_update_pin(
    request: Request,
    current_pin: str = Form(...),
    new_pin: str = Form(...),
    confirm_pin: str = Form(...),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/settings", flash="csrf_error")

    if not verify_admin_pin(current_pin, db):
        return admin_redirect("/admin/settings", err="PIN saat ini salah.")
    if len(new_pin.strip()) < 4 or new_pin.strip() != confirm_pin.strip():
        return admin_redirect("/admin/settings", err="PIN baru minimal 4 karakter dan harus cocok dengan konfirmasi.")

    set_admin_pin(db, new_pin.strip())
    record_audit(
        db,
        category="KEAMANAN",
        action="ADMIN_PIN_CHANGED",
        entity_type="setting",
        entity_ref="admin_pin_hash",
        summary="PIN Admin diperbarui dengan hash PBKDF2-HMAC-SHA256",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/settings", flash="pin_updated")


# ---------------------------------------------------------------- Log Aktivitas (Dedicated Menu)

@router.get("/audit-logs", response_class=HTMLResponse)
def admin_audit_logs(
    request: Request,
    category: str = Query(default="all"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    clean_cat = category.strip().upper()
    clean_q = q.strip()
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if clean_cat and clean_cat != "ALL":
        stmt = stmt.where(AuditLog.category == clean_cat)
    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.where(or_(AuditLog.action.ilike(like), AuditLog.summary.ilike(like)))

    paged = paginate(db, stmt, page=page, per_page=15)

    return templates.TemplateResponse(
        request,
        "admin/audit_logs.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "audit_logs",
            "page_title": "Log Aktivitas Sistem",
            "page_subtitle": "Jejak audit keamanan, perubahan data, dan aktivitas admin",
            "show_period_filter": False,
            "page_obj": paged,
            "category_filter": category,
            "q": clean_q,
        },
    )
