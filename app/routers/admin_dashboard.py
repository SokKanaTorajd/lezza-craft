"""Admin Dashboard Summary & CSV Export routes."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.order import Order
from app.security.sanitization import sanitize_csv_cell
from app.services.date_filter import resolve_period
from app.services.stats_service import dashboard_summary
from app.utils.formatting import format_wib_datetime
from app.web import FLASH_MESSAGES, require_admin_session, templates

router = APIRouter(prefix="/admin", tags=["admin-dashboard"])


@router.get("", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    period: str = Query(default="30d"),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    resolved_period = resolve_period(period, date_from, date_to)
    summary = dashboard_summary(db, resolved_period)

    return templates.TemplateResponse(
        request,
        "admin/dashboard.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "dashboard",
            "page_title": "Dashboard Ringkasan",
            "page_subtitle": f"Ringkasan performa toko & Pop-Up Class • Periode: {resolved_period.label}",
            "show_period_filter": True,
            "period_action": "/admin",
            "period": resolved_period,
            "kpis": summary["kpis"],
            "todo": summary["todo"],
            "reg_trend": summary["reg_trend"],
            "order_trend": summary["order_trend"],
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.get("/export-csv")
def export_orders_csv(request: Request, db: Session = Depends(get_db)):
    if not require_admin_session(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    orders = db.execute(select(Order).order_by(Order.created_at.desc())).scalars().all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["Kode Order", "Tanggal WIB", "Pelanggan", "WhatsApp", "Total", "Terbayar", "Refund", "Status Bayar", "Status Craft"]
    )
    for o in orders:
        writer.writerow(
            [
                sanitize_csv_cell(o.order_code),
                sanitize_csv_cell(format_wib_datetime(o.created_at)),
                sanitize_csv_cell(o.customer_name),
                sanitize_csv_cell(o.customer_phone),
                sanitize_csv_cell(o.total_amount),
                sanitize_csv_cell(o.paid_amount),
                sanitize_csv_cell(o.refunded_amount),
                sanitize_csv_cell(o.payment_status),
                sanitize_csv_cell(o.production_status),
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="lezza-craft-orders.csv"'},
    )
