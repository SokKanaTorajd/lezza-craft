"""Multi-page public storefront & magic tracking routes."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import get_db
from app.models.catalog import Category, Product
from app.models.constants import (
    COLLAB_MIN_LEAD_DAYS,
    WORKSHOP_STATUS_FULL,
    WORKSHOP_STATUS_OPEN,
)
from app.models.order import Order
from app.models.review import Review
from app.models.workshop import GalleryMoment, WorkshopRegistration, WorkshopSession
from app.security.sanitization import mask_name, mask_phone
from app.seed import load_faq_items
from app.services.site_service import get_site_contact
from app.services.workshop_service import get_booked_seats_map
from app.utils.formatting import WIB_TZ, today_wib
from app.utils.whatsapp import (
    build_collab_quick_wa_url,
    build_order_wa_url,
    build_product_quick_wa_url,
    build_workshop_registration_wa_url,
)
from app.web import templates

router = APIRouter(tags=["storefront"])


def _build_product_cards(products) -> list[dict]:
    cards = []
    for p in products:
        cards.append(
            {
                "id": p.id,
                "name": p.name,
                "slug": p.slug,
                "description": p.description,
                "price": p.price,
                "stock": p.stock,
                "is_sold_out": p.is_sold_out,
                "is_orderable": p.is_orderable,
                "image_url": p.image_url,
                "badge": p.badge,
                "category_slug": p.category.slug if p.category else "lainnya",
                "category_name": p.category.name if p.category else "Lainnya",
                "wa_url": build_product_quick_wa_url(p.name, p.price),
            }
        )
    return cards


def _build_session_cards(db: Session, sessions) -> list[dict]:
    booked_map = get_booked_seats_map(db, [s.id for s in sessions])
    cards = []
    for s in sessions:
        booked = booked_map.get(s.id, 0)
        remaining = max(0, s.max_participants - booked)
        cards.append(
            {
                "obj": s,
                "booked_seats": booked,
                "remaining_seats": remaining,
                "benefits_list": [line.strip() for line in (s.benefits or "").splitlines() if line.strip()],
            }
        )
    return cards


@router.get("/", response_class=HTMLResponse)
def storefront_home(request: Request, db: Session = Depends(get_db)):
    featured_products = db.execute(
        select(Product)
        .options(selectinload(Product.category))
        .where(Product.is_archived.is_(False), Product.is_available.is_(True), Product.is_featured.is_(True))
        .order_by(Product.sort_order, Product.id)
        .limit(6)
    ).scalars().all()
    if not featured_products:
        featured_products = db.execute(
            select(Product)
            .options(selectinload(Product.category))
            .where(Product.is_archived.is_(False), Product.is_available.is_(True))
            .order_by(Product.sort_order, Product.id)
            .limit(6)
        ).scalars().all()

    today = today_wib()
    upcoming_sessions = db.execute(
        select(WorkshopSession)
        .where(
            WorkshopSession.status.in_([WORKSHOP_STATUS_OPEN, WORKSHOP_STATUS_FULL]),
            WorkshopSession.session_date >= today,
        )
        .order_by(WorkshopSession.session_date, WorkshopSession.start_time)
        .limit(3)
    ).scalars().all()

    reviews = db.execute(
        select(Review)
        .where(Review.is_approved.is_(True))
        .order_by(Review.is_featured.desc(), Review.created_at.desc())
        .limit(6)
    ).scalars().all()

    return templates.TemplateResponse(
        request,
        "public/home.html",
        {
            "active_nav": "home",
            "featured_products": _build_product_cards(featured_products),
            "upcoming_sessions": _build_session_cards(db, upcoming_sessions),
            "reviews": reviews,
            "faqs": load_faq_items(),
            "site_contact": get_site_contact(db),
        },
    )


@router.get("/about", response_class=HTMLResponse)
def about_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(
        request,
        "public/about.html",
        {
            "active_nav": "about",
            "site_contact": get_site_contact(db),
        },
    )


@router.get("/products", response_class=HTMLResponse)
def products_page(
    request: Request,
    category: str = Query(default="semua"),
    q: str = Query(default=""),
    db: Session = Depends(get_db),
):
    categories = db.execute(select(Category).order_by(Category.sort_order, Category.id)).scalars().all()
    stmt = (
        select(Product)
        .options(selectinload(Product.category))
        .where(Product.is_archived.is_(False), Product.is_available.is_(True))
        .order_by(Product.sort_order, Product.id)
    )
    products = db.execute(stmt).scalars().all()
    cards = _build_product_cards(products)
    return templates.TemplateResponse(
        request,
        "public/products.html",
        {
            "active_nav": "products",
            "categories": categories,
            "products": cards,
            "initial_category": category,
            "initial_q": q,
            "site_contact": get_site_contact(db),
        },
    )


@router.get("/classes", response_class=HTMLResponse)
def classes_page(
    request: Request,
    session_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    today = today_wib()
    sessions = db.execute(
        select(WorkshopSession)
        .where(
            WorkshopSession.status.in_([WORKSHOP_STATUS_OPEN, WORKSHOP_STATUS_FULL]),
            WorkshopSession.session_date >= today,
        )
        .order_by(WorkshopSession.session_date, WorkshopSession.start_time)
    ).scalars().all()
    session_cards = _build_session_cards(db, sessions)
    open_cards = [c for c in session_cards if c["obj"].status == WORKSHOP_STATUS_OPEN and c["remaining_seats"] > 0]

    selected_id = session_id
    if not selected_id and open_cards:
        selected_id = open_cards[0]["obj"].id

    moments = db.execute(
        select(GalleryMoment)
        .where(GalleryMoment.is_visible.is_(True))
        .order_by(GalleryMoment.sort_order, GalleryMoment.id)
    ).scalars().all()

    return templates.TemplateResponse(
        request,
        "public/classes.html",
        {
            "active_nav": "classes",
            "sessions": session_cards,
            "open_sessions": open_cards,
            "selected_session_id": selected_id,
            "moments": moments,
            "site_contact": get_site_contact(db),
        },
    )


@router.get("/collaborate", response_class=HTMLResponse)
def collaborate_page(request: Request, db: Session = Depends(get_db)):
    min_date = (datetime.now(WIB_TZ) + timedelta(days=COLLAB_MIN_LEAD_DAYS)).strftime("%Y-%m-%d")
    collab_packages = [
        {
            "title": "Kafe & Coffee Shop",
            "icon": "coffee",
            "desc": "Hadirkan sesi Pop-Up Class kawat bulu yang interaktif di kafe Anda untuk menarik pengunjung baru dan menciptakan suasana akhir pekan yang hangat.",
            "wa_url": build_collab_quick_wa_url("Pop-Up Class di Kafe / Coffee Shop"),
        },
        {
            "title": "Komunitas & Event Lokal",
            "icon": "users",
            "desc": "Creative corner atau workshop seru untuk acara komunitas, festival UMKM, bazar kreatif, maupun gathering keluarga di Situbondo & sekitarnya.",
            "wa_url": build_collab_quick_wa_url("Acara Komunitas & Event Lokal"),
        },
        {
            "title": "Private Workshop & Ulang Tahun",
            "icon": "sparkles",
            "desc": "Sesi kelas privat yang dipersonalisasi untuk perayaan ulang tahun anak, acara sekolah, arisan, hingga bridal shower bersama orang terdekat.",
            "wa_url": build_collab_quick_wa_url("Private Workshop / Ulang Tahun"),
        },
        {
            "title": "Souvenir Acara & Brand Activation",
            "icon": "gift",
            "desc": "Custom gantungan kunci, buket mini, atau charm kawat bulu sesuai palet warna brand untuk hampers, wisuda, dan souvenir acara perusahaan.",
            "wa_url": build_collab_quick_wa_url("Souvenir Acara & Brand Activation"),
        },
    ]

    return templates.TemplateResponse(
        request,
        "public/collaborate.html",
        {
            "active_nav": "collaborate",
            "min_collab_date": min_date,
            "collab_packages": collab_packages,
            "collab_wa_url": build_collab_quick_wa_url("Kolaborasi Lezza Craft Situbondo"),
            "site_contact": get_site_contact(db),
        },
    )


@router.get("/order/{order_code}", response_class=HTMLResponse)
def order_tracking_page(order_code: str, request: Request, db: Session = Depends(get_db)):
    clean_code = order_code.strip().upper()
    order = db.execute(
        select(Order).options(selectinload(Order.items)).where(Order.order_code == clean_code)
    ).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Kode pesanan tidak ditemukan.")

    base = settings.BASE_URL or str(request.base_url).rstrip("/")
    tracking_url = f"{base}/order/{order.order_code}"

    return templates.TemplateResponse(
        request,
        "order_detail.html",
        {
            "order": order,
            "masked_name": mask_name(order.customer_name),
            "masked_phone": mask_phone(order.customer_phone),
            "wa_url": build_order_wa_url(order, tracking_url),
            "tracking_url": tracking_url,
            "site_contact": get_site_contact(db),
        },
    )


@router.get("/kelas/{reg_code}", response_class=HTMLResponse)
def workshop_pass_page(reg_code: str, request: Request, db: Session = Depends(get_db)):
    clean_code = reg_code.strip().upper()
    reg = db.execute(
        select(WorkshopRegistration)
        .options(selectinload(WorkshopRegistration.session))
        .where(WorkshopRegistration.reg_code == clean_code)
    ).scalar_one_or_none()
    if not reg or not reg.session:
        raise HTTPException(status_code=404, detail="Kode pendaftaran kelas tidak ditemukan.")

    base = settings.BASE_URL or str(request.base_url).rstrip("/")
    tracking_url = f"{base}/kelas/{reg.reg_code}"

    return templates.TemplateResponse(
        request,
        "workshop_pass.html",
        {
            "reg": reg,
            "session": reg.session,
            "masked_name": mask_name(reg.participant_name),
            "masked_phone": mask_phone(reg.participant_phone),
            "wa_url": build_workshop_registration_wa_url(reg, reg.session, tracking_url),
            "tracking_url": tracking_url,
            "site_contact": get_site_contact(db),
        },
    )


@router.get("/cek-status", response_class=HTMLResponse)
def check_status_page(
    request: Request,
    code: str = Query(default=""),
    db: Session = Depends(get_db),
):
    clean_code = code.strip().upper()
    order = None
    reg = None
    not_found = False

    if clean_code:
        if clean_code.startswith("CLS-"):
            reg = db.execute(
                select(WorkshopRegistration)
                .options(selectinload(WorkshopRegistration.session))
                .where(WorkshopRegistration.reg_code == clean_code)
            ).scalar_one_or_none()
        else:
            order = db.execute(
                select(Order).options(selectinload(Order.items)).where(Order.order_code == clean_code)
            ).scalar_one_or_none()
            if not order:
                reg = db.execute(
                    select(WorkshopRegistration)
                    .options(selectinload(WorkshopRegistration.session))
                    .where(WorkshopRegistration.reg_code == clean_code)
                ).scalar_one_or_none()
        if not order and not reg:
            not_found = True

    return templates.TemplateResponse(
        request,
        "cek_status.html",
        {
            "active_nav": "cek-status",
            "query_code": clean_code,
            "order": order,
            "reg": reg,
            "masked_name": mask_name(order.customer_name) if order else (mask_name(reg.participant_name) if reg else ""),
            "masked_phone": mask_phone(order.customer_phone) if order else (mask_phone(reg.participant_phone) if reg else ""),
            "not_found": not_found,
            "site_contact": get_site_contact(db),
        },
    )
