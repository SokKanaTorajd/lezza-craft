"""Per-menu KPI cards and the executive dashboard summary."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.collaboration import CollaborationInquiry
from app.models.constants import (
    COLLAB_STATUS_BARU,
    COLLAB_STATUS_DISETUJUI,
    COLLAB_STATUS_SELESAI,
    PAYMENT_MENUNGGU_BAYAR,
    PROD_ANTRIAN_CRAFT,
    PROD_DIBATALKAN,
    PROD_PROSES_CRAFT,
    PROD_SELESAI,
    REG_PAY_MENUNGGU,
    REG_STATUS_DIBATALKAN,
    REG_STATUS_HADIR,
    REG_STATUS_RESCHEDULED,
    REG_STATUS_TIDAK_HADIR,
    WORKSHOP_STATUS_CANCELLED,
    WORKSHOP_STATUS_DONE,
    WORKSHOP_STATUS_FULL,
    WORKSHOP_STATUS_OPEN,
)
from app.models.customer import Customer
from app.models.order import Order, OrderItem
from app.models.promo import Promo
from app.models.review import Review
from app.models.workshop import WorkshopRegistration, WorkshopSession
from app.services.date_filter import WIB_TZ, Period
from app.services.promo_service import promo_status
from app.utils.formatting import format_idr, today_wib

INACTIVE = (REG_STATUS_DIBATALKAN, REG_STATUS_RESCHEDULED)


def kpi(label: str, value: Any, hint: str = "", tone: str = "berry") -> Dict[str, Any]:
    return {"label": label, "value": value, "hint": hint, "tone": tone}


def _pct(part: float, whole: float) -> str:
    return f"{(part / whole * 100):.0f}%" if whole else "0%"


def _count(db: Session, stmt) -> int:
    return int(db.execute(stmt).scalar_one() or 0)


def _order_period(period: Period) -> list:
    conds = []
    if period.start_utc:
        conds.append(Order.created_at >= period.start_utc)
    if period.end_utc:
        conds.append(Order.created_at <= period.end_utc)
    return conds


def _reg_period(period: Period) -> list:
    conds = []
    if period.start_utc:
        conds.append(WorkshopRegistration.created_at >= period.start_utc)
    if period.end_utc:
        conds.append(WorkshopRegistration.created_at <= period.end_utc)
    return conds


def _session_period(period: Period) -> list:
    conds = []
    if period.start_date:
        conds.append(WorkshopSession.session_date >= period.start_date)
    if period.end_date:
        conds.append(WorkshopSession.session_date <= period.end_date)
    return conds


# ---------------------------------------------------------------- per-menu KPIs

def orders_kpis(db: Session, period: Period) -> List[Dict[str, Any]]:
    c = _order_period(period)
    total = _count(db, select(func.count(Order.id)).where(*c))
    waiting = _count(db, select(func.count(Order.id)).where(*c, Order.payment_status == PAYMENT_MENUNGGU_BAYAR, Order.production_status != PROD_DIBATALKAN))
    crafting = _count(db, select(func.count(Order.id)).where(*c, Order.production_status.in_([PROD_ANTRIAN_CRAFT, PROD_PROSES_CRAFT])))
    done = _count(db, select(func.count(Order.id)).where(*c, Order.production_status == PROD_SELESAI))
    cancelled = _count(db, select(func.count(Order.id)).where(*c, Order.production_status == PROD_DIBATALKAN))
    cash = _count(db, select(func.coalesce(func.sum(Order.paid_amount - Order.refunded_amount), 0)).where(*c))
    return [
        kpi("Total Pesanan", total, period.label),
        kpi("Menunggu Pembayaran", waiting, "perlu diverifikasi", "amber"),
        kpi("Sedang Dikerjakan", crafting, "antrean & proses craft"),
        kpi("Pesanan Selesai", done, _pct(done, total) + " dari total", "emerald"),
        kpi("Dibatalkan", cancelled, _pct(cancelled, total) + " dari total", "rose"),
        kpi("Kas Masuk Bersih", format_idr(cash), "setelah refund", "berry"),
    ]


def classes_kpis(db: Session) -> List[Dict[str, Any]]:
    today = today_wib()
    upcoming = db.execute(
        select(WorkshopSession).where(
            WorkshopSession.status.in_([WORKSHOP_STATUS_OPEN, WORKSHOP_STATUS_FULL]),
            WorkshopSession.session_date >= today,
        )
    ).scalars().all()
    ids = [s.id for s in upcoming]
    booked = 0
    if ids:
        booked = _count(db, select(func.coalesce(func.sum(WorkshopRegistration.seats), 0)).where(
            WorkshopRegistration.session_id.in_(ids), WorkshopRegistration.attendance_status.notin_(INACTIVE)))
    capacity = sum(s.max_participants for s in upcoming)
    waiting = _count(db, select(func.count(WorkshopRegistration.id)).where(
        WorkshopRegistration.payment_status == REG_PAY_MENUNGGU, WorkshopRegistration.attendance_status.notin_(INACTIVE)))
    full = sum(1 for s in upcoming if s.status == WORKSHOP_STATUS_FULL)
    return [
        kpi("Kelas Aktif", len(upcoming), "jadwal mendatang"),
        kpi("Peserta Terdaftar", booked, "kursi terisi (kelas mendatang)"),
        kpi("Okupansi Kursi", _pct(booked, capacity), f"{booked} dari {capacity} kursi", "emerald"),
        kpi("Menunggu Pembayaran", waiting, "perlu dikonfirmasi", "amber"),
        kpi("Kelas Penuh", full, "kuota terpenuhi", "rose"),
    ]


def collab_kpis(db: Session) -> List[Dict[str, Any]]:
    cnt = lambda *conds: _count(db, select(func.count(CollaborationInquiry.id)).where(*conds))  # noqa: E731
    return [
        kpi("Total Pengajuan", cnt()),
        kpi("Baru Masuk", cnt(CollaborationInquiry.status == COLLAB_STATUS_BARU), "perlu ditindaklanjuti", "amber"),
        kpi("Disetujui", cnt(CollaborationInquiry.status == COLLAB_STATUS_DISETUJUI), "siap dijadwalkan", "emerald"),
        kpi("Terlaksana", cnt(CollaborationInquiry.status == COLLAB_STATUS_SELESAI), "kolaborasi selesai"),
    ]


def products_kpis(db: Session) -> List[Dict[str, Any]]:
    live = [Product.is_archived.is_(False)]
    active = _count(db, select(func.count(Product.id)).where(*live, Product.is_available.is_(True), (Product.stock.is_(None)) | (Product.stock > 0)))
    low = _count(db, select(func.count(Product.id)).where(*live, Product.stock.is_not(None), Product.stock > 0, Product.stock <= 5))
    out = _count(db, select(func.count(Product.id)).where(*live, Product.stock.is_not(None), Product.stock <= 0))
    top = db.execute(
        select(OrderItem.product_name, func.sum(OrderItem.quantity).label("q"))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.production_status != PROD_DIBATALKAN)
        .group_by(OrderItem.product_name).order_by(func.sum(OrderItem.quantity).desc()).limit(1)
    ).first()
    return [
        kpi("Produk Aktif", active, "tampil & bisa dipesan"),
        kpi("Stok Menipis", low, "sisa ≤ 5 pcs", "amber"),
        kpi("Stok Habis", out, "perlu restock", "rose"),
        kpi("Terlaris", top[0] if top else "-", f"{int(top[1])} terjual" if top else "belum ada penjualan", "emerald"),
    ]


def promos_kpis(db: Session) -> List[Dict[str, Any]]:
    promos = db.execute(select(Promo)).scalars().all()
    statuses = [promo_status(p) for p in promos]
    return [
        kpi("Promo Aktif", statuses.count("AKTIF"), "bisa dipakai sekarang", "emerald"),
        kpi("Terjadwal", statuses.count("TERJADWAL"), "belum dimulai"),
        kpi("Kedaluwarsa", statuses.count("KEDALUWARSA"), "berakhir / kuota habis", "rose"),
        kpi("Total Pemakaian", sum(p.used_count for p in promos), "kali digunakan"),
    ]


def customers_kpis(db: Session) -> List[Dict[str, Any]]:
    total = _count(db, select(func.count(Customer.id)))
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
    order_ids = select(Order.customer_id, func.count(Order.id).label("n")).where(Order.customer_id.is_not(None), Order.production_status != PROD_DIBATALKAN).group_by(Order.customer_id).subquery()
    reg_ids = select(WorkshopRegistration.customer_id, func.count(WorkshopRegistration.id).label("n")).where(WorkshopRegistration.customer_id.is_not(None), WorkshopRegistration.attendance_status != REG_STATUS_DIBATALKAN).group_by(WorkshopRegistration.customer_id).subquery()
    counts: Dict[int, int] = {}
    for cid, n in db.execute(select(order_ids.c.customer_id, order_ids.c.n)).all():
        counts[cid] = counts.get(cid, 0) + int(n)
    for cid, n in db.execute(select(reg_ids.c.customer_id, reg_ids.c.n)).all():
        counts[cid] = counts.get(cid, 0) + int(n)
    repeat = sum(1 for n in counts.values() if n >= 2)
    active_ids = set()
    active_ids.update(r[0] for r in db.execute(select(Order.customer_id).where(Order.created_at >= since, Order.customer_id.is_not(None)).distinct()).all())
    active_ids.update(r[0] for r in db.execute(select(WorkshopRegistration.customer_id).where(WorkshopRegistration.created_at >= since, WorkshopRegistration.customer_id.is_not(None)).distinct()).all())
    new_30 = _count(db, select(func.count(Customer.id)).where(Customer.created_at >= since))
    return [
        kpi("Total Pelanggan", total),
        kpi("Pelanggan Berulang", repeat, "transaksi ≥ 2 kali", "emerald"),
        kpi("Aktif 30 Hari", len(active_ids), "bertransaksi bulan ini"),
        kpi("Pelanggan Baru", new_30, "30 hari terakhir", "amber"),
    ]


def reviews_kpis(db: Session) -> List[Dict[str, Any]]:
    total = _count(db, select(func.count(Review.id)))
    pending = _count(db, select(func.count(Review.id)).where(Review.is_approved.is_(False)))
    featured = _count(db, select(func.count(Review.id)).where(Review.is_featured.is_(True)))
    avg = db.execute(select(func.avg(Review.rating)).where(Review.is_approved.is_(True))).scalar_one()
    return [
        kpi("Total Ulasan", total, "semua ulasan masuk"),
        kpi("Menunggu Persetujuan", pending, "perlu dimoderasi", "amber"),
        kpi("Rata-rata Rating", f"{float(avg):.1f} / 5.0" if avg else "-", "ulasan tampil", "emerald"),
        kpi("Ulasan Unggulan", featured, "di-highlight di beranda"),
    ]


# ---------------------------------------------------------------- dashboard summary

def _daily_counts(db: Session, column, days: int = 14) -> List[Dict[str, Any]]:
    today = datetime.now(WIB_TZ).date()
    start = today - timedelta(days=days - 1)
    start_utc = datetime(start.year, start.month, start.day, tzinfo=WIB_TZ).astimezone(timezone.utc).replace(tzinfo=None)
    rows = db.execute(select(column).where(column >= start_utc)).scalars().all()
    buckets = {start + timedelta(days=i): 0 for i in range(days)}
    for ts in rows:
        d = ts.replace(tzinfo=timezone.utc).astimezone(WIB_TZ).date()
        if d in buckets:
            buckets[d] += 1
    peak = max(buckets.values()) or 1
    return [{"label": d.strftime("%d/%m"), "count": n, "pct": int(n / peak * 100)} for d, n in buckets.items()]


def dashboard_summary(db: Session, period: Period) -> Dict[str, Any]:
    oc, rc, sc = _order_period(period), _reg_period(period), _session_period(period)

    orders_total = _count(db, select(func.count(Order.id)).where(*oc))
    orders_cancelled = _count(db, select(func.count(Order.id)).where(*oc, Order.production_status == PROD_DIBATALKAN))
    orders_done = _count(db, select(func.count(Order.id)).where(*oc, Order.production_status == PROD_SELESAI))
    order_cash = _count(db, select(func.coalesce(func.sum(Order.paid_amount - Order.refunded_amount), 0)).where(*oc))
    class_cash = _count(db, select(func.coalesce(func.sum(WorkshopRegistration.paid_amount - WorkshopRegistration.refunded_amount), 0)).where(*rc))

    regs_total = _count(db, select(func.count(WorkshopRegistration.id)).where(*rc))
    regs_cancelled = _count(db, select(func.count(WorkshopRegistration.id)).where(*rc, WorkshopRegistration.attendance_status == REG_STATUS_DIBATALKAN))
    hadir = _count(db, select(func.coalesce(func.sum(WorkshopRegistration.seats), 0)).where(*rc, WorkshopRegistration.attendance_status == REG_STATUS_HADIR))
    absent = _count(db, select(func.coalesce(func.sum(WorkshopRegistration.seats), 0)).where(*rc, WorkshopRegistration.attendance_status == REG_STATUS_TIDAK_HADIR))

    sessions_done = _count(db, select(func.count(WorkshopSession.id)).where(*sc, WorkshopSession.status == WORKSHOP_STATUS_DONE))
    sessions_cancelled = _count(db, select(func.count(WorkshopSession.id)).where(*sc, WorkshopSession.status == WORKSHOP_STATUS_CANCELLED))

    pending_orders = _count(db, select(func.count(Order.id)).where(Order.payment_status == PAYMENT_MENUNGGU_BAYAR, Order.production_status != PROD_DIBATALKAN))
    pending_regs = _count(db, select(func.count(WorkshopRegistration.id)).where(WorkshopRegistration.payment_status == REG_PAY_MENUNGGU, WorkshopRegistration.attendance_status.notin_(INACTIVE)))
    new_collabs = _count(db, select(func.count(CollaborationInquiry.id)).where(CollaborationInquiry.status == COLLAB_STATUS_BARU))
    pending_reviews = _count(db, select(func.count(Review.id)).where(Review.is_approved.is_(False)))

    kpis = [
        kpi("Pendapatan Bersih", format_idr(order_cash + class_cash), f"produk {format_idr(order_cash)} • kelas {format_idr(class_cash)}", "berry"),
        kpi("Tingkat Kehadiran", _pct(hadir, hadir + absent), f"{hadir} hadir • {absent} tidak hadir", "emerald"),
        kpi("Drop Rate Pendaftaran", _pct(regs_cancelled, regs_total), f"{regs_cancelled} dari {regs_total} pendaftaran batal", "rose"),
        kpi("Kelas Selesai", sessions_done, f"{sessions_cancelled} kelas dibatalkan", "berry"),
        kpi("Pesanan Berhasil", orders_done, f"dari {orders_total} pesanan", "emerald"),
        kpi("Pesanan Dibatalkan", orders_cancelled, _pct(orders_cancelled, orders_total) + " dari total", "rose"),
    ]
    todo = [
        {"label": "Pesanan menunggu pembayaran", "value": pending_orders, "href": "/admin/orders?status=MENUNGGU_BAYAR"},
        {"label": "Pendaftaran kelas menunggu pembayaran", "value": pending_regs, "href": "/admin/classes?tab=pending_payment"},
        {"label": "Pengajuan kolaborasi baru", "value": new_collabs, "href": "/admin/collaborations?status=BARU"},
        {"label": "Ulasan menunggu persetujuan", "value": pending_reviews, "href": "/admin/reviews?filter=pending"},
    ]
    return {
        "kpis": kpis,
        "todo": todo,
        "reg_trend": _daily_counts(db, WorkshopRegistration.created_at),
        "order_trend": _daily_counts(db, Order.created_at),
    }
