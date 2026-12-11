"""Admin Pesanan Produk routes: list with search/period/dual pagination, confirm, advance, cancel."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.order import Order
from app.security.rate_limit import get_client_ip
from app.security.session import verify_csrf_token
from app.services.audit_service import record_audit
from app.services.date_filter import resolve_period
from app.services.order_service import advance_order_production, cancel_order, confirm_order_payment
from app.services.pagination import paginate
from app.services.stats_service import orders_kpis
from app.web import FLASH_MESSAGES, admin_redirect, require_admin_session, templates

router = APIRouter(prefix="/admin/orders", tags=["admin-orders"])


@router.get("", response_class=HTMLResponse)
def admin_orders_list(
    request: Request,
    period: str = Query(default="30d"),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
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

    resolved_period = resolve_period(period, date_from, date_to)
    stmt = select(Order).options(selectinload(Order.items)).order_by(Order.created_at.desc())

    if resolved_period.start_utc:
        stmt = stmt.where(Order.created_at >= resolved_period.start_utc)
    if resolved_period.end_utc:
        stmt = stmt.where(Order.created_at <= resolved_period.end_utc)

    clean_status = status.strip().upper()
    if clean_status and clean_status != "ALL":
        if clean_status in ("MENUNGGU_BAYAR", "DP_50", "LUNAS", "REFUNDED", "DP_HANGUS"):
            stmt = stmt.where(Order.payment_status == clean_status)
        else:
            stmt = stmt.where(Order.production_status == clean_status)

    clean_q = q.strip()
    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.where(
            or_(Order.order_code.ilike(like), Order.customer_name.ilike(like), Order.customer_phone.ilike(like))
        )

    paged = paginate(db, stmt, page=page, per_page=10)
    kpis = orders_kpis(db, resolved_period)

    return templates.TemplateResponse(
        request,
        "admin/orders.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "orders",
            "page_title": "Pesanan Produk",
            "page_subtitle": f"Kelola verifikasi transfer, antrean craft, dan pembatalan • {resolved_period.label}",
            "show_period_filter": True,
            "period_action": "/admin/orders",
            "period": resolved_period,
            "kpis": kpis,
            "page_obj": paged,
            "status_filter": status,
            "q": clean_q,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.post("/{order_id}/confirm-payment")
def admin_confirm_order_payment(
    order_id: int,
    request: Request,
    mode: str = Form(...),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/orders", flash="csrf_error")

    order = db.get(Order, order_id)
    if not order:
        return admin_redirect("/admin/orders", err="Pesanan tidak ditemukan.")
    try:
        confirm_order_payment(db, order, mode)
        record_audit(
            db,
            category="ORDER",
            action="ORDER_PAYMENT_CONFIRMED",
            entity_type="order",
            entity_ref=order.order_code,
            summary=f"Konfirmasi pembayaran {mode} untuk {order.order_code}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect("/admin/orders", err=str(exc))
    return admin_redirect("/admin/orders", flash="payment_confirmed")


@router.post("/{order_id}/advance")
def admin_advance_order(
    order_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/orders", flash="csrf_error")

    order = db.get(Order, order_id)
    if not order:
        return admin_redirect("/admin/orders", err="Pesanan tidak ditemukan.")
    try:
        new_status = advance_order_production(db, order)
        record_audit(
            db,
            category="ORDER",
            action="ORDER_STATUS_ADVANCED",
            entity_type="order",
            entity_ref=order.order_code,
            summary=f"Status craft {order.order_code} -> {new_status}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect("/admin/orders", err=str(exc))
    return admin_redirect("/admin/orders", flash="status_updated")


@router.post("/{order_id}/cancel")
def admin_cancel_order(
    order_id: int,
    request: Request,
    reason: str = Form(...),
    refund_choice: str = Form(default="NONE"),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/orders", flash="csrf_error")

    order = db.get(Order, order_id)
    if not order:
        return admin_redirect("/admin/orders", err="Pesanan tidak ditemukan.")
    try:
        cancel_order(db, order, reason=reason, refund_choice=refund_choice)
        record_audit(
            db,
            category="ORDER",
            level="WARNING",
            action="ORDER_CANCELLED",
            entity_type="order",
            entity_ref=order.order_code,
            summary=f"Batal {order.order_code} ({refund_choice}): {reason}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        return admin_redirect("/admin/orders", err=str(exc))
    return admin_redirect("/admin/orders", flash="order_cancelled")
