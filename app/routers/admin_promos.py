"""Admin Promo & Diskon routes: tabs (active/scheduled/expired), scoped targets (global/products/classes)."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.catalog import Product
from app.models.constants import (
    DISCOUNT_TYPE_FIXED,
    DISCOUNT_TYPE_PERCENT,
    PROMO_SCOPE_CLASSES,
    PROMO_SCOPE_GLOBAL,
    PROMO_SCOPE_PRODUCTS,
    utcnow_naive,
)
from app.models.promo import Promo
from app.models.workshop import WorkshopSession
from app.security.rate_limit import get_client_ip
from app.security.sanitization import clean_text
from app.security.session import verify_csrf_token
from app.services.audit_service import record_audit
from app.services.promo_service import promo_status
from app.services.stats_service import promos_kpis
from app.utils.formatting import today_wib
from app.web import FLASH_MESSAGES, admin_redirect, require_admin_session, templates

router = APIRouter(prefix="/admin/promos", tags=["admin-promos"])


@router.get("", response_class=HTMLResponse)
def admin_promos_list(
    request: Request,
    tab: str = Query(default="active"),
    q: str = Query(default=""),
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    valid_tabs = {"active", "scheduled", "expired"}
    active_tab = tab if tab in valid_tabs else "active"
    clean_q = q.strip().lower()
    today = today_wib()

    all_promos = db.execute(
        select(Promo)
        .options(selectinload(Promo.products), selectinload(Promo.sessions))
        .order_by(Promo.created_at.desc())
    ).scalars().all()

    filtered = []
    for pr in all_promos:
        st = promo_status(pr, today)
        if active_tab == "active" and st != "AKTIF":
            continue
        if active_tab == "scheduled" and st != "TERJADWAL":
            continue
        if active_tab == "expired" and st not in ("KEDALUWARSA", "NONAKTIF"):
            continue
        if clean_q and clean_q not in pr.code.lower() and clean_q not in pr.title.lower():
            continue
        filtered.append({"obj": pr, "status": st})

    products = db.execute(
        select(Product).where(Product.is_archived.is_(False)).order_by(Product.name)
    ).scalars().all()
    sessions = db.execute(
        select(WorkshopSession).order_by(WorkshopSession.session_date.desc())
    ).scalars().all()

    return templates.TemplateResponse(
        request,
        "admin/promos.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "promos",
            "page_title": "Promo & Diskon",
            "page_subtitle": "Kelola voucher global, promo khusus produk, maupun promo Pop-Up Class tertentu",
            "show_period_filter": False,
            "kpis": promos_kpis(db),
            "active_tab": active_tab,
            "q": q.strip(),
            "promos": filtered,
            "products": products,
            "sessions": sessions,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.post("/create")
def admin_create_promo(
    request: Request,
    code: str = Form(...),
    title: str = Form(...),
    scope: str = Form(default=PROMO_SCOPE_GLOBAL),
    product_ids: List[int] = Form(default=[]),
    session_ids: List[int] = Form(default=[]),
    discount_type: str = Form(default=DISCOUNT_TYPE_PERCENT),
    discount_value: int = Form(...),
    min_order_amount: int = Form(default=0),
    max_discount_amount: Optional[int] = Form(default=None),
    usage_limit: Optional[int] = Form(default=None),
    starts_on: str = Form(default=""),
    ends_on: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/promos", flash="csrf_error")

    clean_code = clean_text(code, 40).upper().replace(" ", "")
    if len(clean_code) < 2:
        return admin_redirect("/admin/promos", err="Kode promo minimal 2 karakter.")
    if db.execute(select(Promo).where(Promo.code == clean_code)).scalar_one_or_none():
        return admin_redirect("/admin/promos", err="Kode promo sudah digunakan.")

    clean_scope = scope if scope in (PROMO_SCOPE_GLOBAL, PROMO_SCOPE_PRODUCTS, PROMO_SCOPE_CLASSES) else PROMO_SCOPE_GLOBAL
    if clean_scope == PROMO_SCOPE_PRODUCTS and not product_ids:
        return admin_redirect("/admin/promos", err="Pilih minimal 1 produk untuk promo khusus produk.")
    if clean_scope == PROMO_SCOPE_CLASSES and not session_ids:
        return admin_redirect("/admin/promos", err="Pilih minimal 1 Pop-Up Class untuk promo khusus kelas.")

    dtype = discount_type if discount_type in (DISCOUNT_TYPE_PERCENT, DISCOUNT_TYPE_FIXED) else DISCOUNT_TYPE_PERCENT
    promo = Promo(
        code=clean_code,
        title=clean_text(title, 120),
        scope=clean_scope,
        discount_type=dtype,
        discount_value=max(1, min(100, discount_value) if dtype == DISCOUNT_TYPE_PERCENT else discount_value),
        min_order_amount=max(0, min_order_amount),
        max_discount_amount=max_discount_amount if (max_discount_amount and max_discount_amount > 0) else None,
        usage_limit=usage_limit if (usage_limit and usage_limit > 0) else None,
        starts_on=starts_on.strip()[:10] or None,
        ends_on=ends_on.strip()[:10] or None,
        is_active=True,
        created_at=utcnow_naive(),
    )
    if clean_scope == PROMO_SCOPE_PRODUCTS:
        promo.products = db.execute(select(Product).where(Product.id.in_(product_ids))).scalars().all()
    elif clean_scope == PROMO_SCOPE_CLASSES:
        promo.sessions = db.execute(select(WorkshopSession).where(WorkshopSession.id.in_(session_ids))).scalars().all()

    db.add(promo)
    record_audit(
        db,
        category="PROMO",
        action="PROMO_CREATED",
        entity_type="promo",
        entity_ref=clean_code,
        summary=f"Buat promo {clean_code} ({clean_scope})",
        ip_address=get_client_ip(request),
    )
    db.commit()
    st = promo_status(promo)
    target_tab = "scheduled" if st == "TERJADWAL" else ("expired" if st in ("KEDALUWARSA", "NONAKTIF") else "active")
    return admin_redirect("/admin/promos", flash="promo_saved", params={"tab": target_tab})


@router.post("/{promo_id}/toggle")
def admin_toggle_promo(
    promo_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/promos", flash="csrf_error")

    promo = db.get(Promo, promo_id)
    if promo:
        promo.is_active = not promo.is_active
        db.commit()
    return admin_redirect("/admin/promos", flash="promo_toggled")


@router.post("/{promo_id}/delete")
def admin_delete_promo(
    promo_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/promos", flash="csrf_error")

    promo = db.get(Promo, promo_id)
    if promo:
        record_audit(
            db,
            category="PROMO",
            level="WARNING",
            action="PROMO_DELETED",
            entity_type="promo",
            entity_ref=promo.code,
            summary=f"Hapus promo {promo.code}",
            ip_address=get_client_ip(request),
        )
        db.delete(promo)
        db.commit()
    return admin_redirect("/admin/promos", flash="promo_deleted")
