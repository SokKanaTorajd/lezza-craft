"""Admin Data Pelanggan routes: directory with search & dual pagination + customer history detail."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.constants import PROD_DIBATALKAN, REG_STATUS_DIBATALKAN
from app.models.customer import Customer
from app.models.order import Order
from app.models.workshop import WorkshopRegistration
from app.services.customer_service import get_customer_profile
from app.services.pagination import paginate
from app.services.stats_service import customers_kpis
from app.web import FLASH_MESSAGES, admin_redirect, require_admin_session, templates

router = APIRouter(prefix="/admin/customers", tags=["admin-customers"])


@router.get("", response_class=HTMLResponse)
def admin_customers_list(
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

    clean_q = q.strip()
    stmt = select(Customer).order_by(Customer.updated_at.desc())
    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.where(or_(Customer.name.ilike(like), Customer.phone.ilike(like), Customer.last_address.ilike(like)))

    paged = paginate(db, stmt, page=page, per_page=10)
    cids = [c.id for c in paged.items]

    order_counts = {}
    class_counts = {}
    if cids:
        for cid, cnt in db.execute(
            select(Order.customer_id, func.count(Order.id))
            .where(Order.customer_id.in_(cids), Order.production_status != PROD_DIBATALKAN)
            .group_by(Order.customer_id)
        ).all():
            order_counts[cid] = int(cnt)
        for cid, cnt in db.execute(
            select(WorkshopRegistration.customer_id, func.count(WorkshopRegistration.id))
            .where(WorkshopRegistration.customer_id.in_(cids), WorkshopRegistration.attendance_status != REG_STATUS_DIBATALKAN)
            .group_by(WorkshopRegistration.customer_id)
        ).all():
            class_counts[cid] = int(cnt)

    return templates.TemplateResponse(
        request,
        "admin/customers.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "customers",
            "page_title": "Data Pelanggan",
            "page_subtitle": "Direktori pelanggan produk & peserta Pop-Up Class beserta riwayat keikutsertaan",
            "show_period_filter": False,
            "kpis": customers_kpis(db),
            "page_obj": paged,
            "order_counts": order_counts,
            "class_counts": class_counts,
            "q": clean_q,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.get("/{customer_id}", response_class=HTMLResponse)
def admin_customer_detail(
    customer_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    profile = get_customer_profile(db, customer_id)
    if not profile:
        return admin_redirect("/admin/customers", err="Data pelanggan tidak ditemukan.")

    return templates.TemplateResponse(
        request,
        "admin/customer_detail.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "customers",
            "page_title": f"Profil Pelanggan: {profile['customer'].name}",
            "page_subtitle": "Riwayat pembelian produk, keikutsertaan Pop-Up Class, serta ulasan yang diberikan",
            "show_period_filter": False,
            "profile": profile,
        },
    )
