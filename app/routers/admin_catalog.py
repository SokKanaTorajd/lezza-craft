"""Admin Katalog Produk routes: tabs (all/active/out_of_stock/archived), search, dual pagination, object-storage upload."""

from __future__ import annotations

import secrets
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.catalog import Category, Product
from app.models.constants import utcnow_naive
from app.security.rate_limit import get_client_ip
from app.security.sanitization import clean_text, is_safe_image_url
from app.security.session import verify_csrf_token
from app.services.audit_service import record_audit
from app.services.pagination import paginate
from app.services.stats_service import products_kpis
from app.services.storage_service import store_image
from app.utils.formatting import slugify
from app.web import FLASH_MESSAGES, admin_redirect, require_admin_session, templates

router = APIRouter(prefix="/admin/products", tags=["admin-products"])


@router.get("", response_class=HTMLResponse)
def admin_products_list(
    request: Request,
    tab: str = Query(default="all"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    valid_tabs = {"all", "active", "out_of_stock", "archived"}
    active_tab = tab if tab in valid_tabs else "all"
    clean_q = q.strip()

    stmt = select(Product).options(selectinload(Product.category)).order_by(Product.sort_order, Product.id.desc())
    if active_tab == "all":
        stmt = stmt.where(Product.is_archived.is_(False))
    elif active_tab == "active":
        stmt = stmt.where(
            Product.is_archived.is_(False),
            Product.is_available.is_(True),
            (Product.stock.is_(None)) | (Product.stock > 0),
        )
    elif active_tab == "out_of_stock":
        stmt = stmt.where(Product.is_archived.is_(False), Product.stock.is_not(None), Product.stock <= 0)
    else:  # archived
        stmt = stmt.where(Product.is_archived.is_(True))

    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.description.ilike(like)))

    paged = paginate(db, stmt, page=page, per_page=9)
    categories = db.execute(select(Category).order_by(Category.sort_order, Category.id)).scalars().all()

    return templates.TemplateResponse(
        request,
        "admin/products.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "products",
            "page_title": "Katalog Produk",
            "page_subtitle": "Kelola katalog produk kawat bulu, stok, arsip, dan foto produk",
            "show_period_filter": False,
            "kpis": products_kpis(db),
            "active_tab": active_tab,
            "q": clean_q,
            "page_obj": paged,
            "categories": categories,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.post("/create")
async def admin_create_product(
    request: Request,
    name: str = Form(...),
    category_id: int = Form(...),
    price: int = Form(...),
    stock_raw: str = Form(default=""),
    description: str = Form(...),
    badge: str = Form(default=""),
    is_featured: str = Form(default=""),
    image_url: str = Form(default=""),
    image_file: Optional[UploadFile] = File(default=None),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/products", flash="csrf_error")

    final_url = image_url.strip()
    if image_file and image_file.filename:
        try:
            final_url = store_image(raw=await image_file.read(), folder="products")
        except ValueError as exc:
            return admin_redirect("/admin/products", err=str(exc))

    if not final_url:
        final_url = "/static/images/products/pita-coquette-pink.jpg"
    elif not is_safe_image_url(final_url):
        return admin_redirect("/admin/products", err="URL gambar tidak valid. Upload file atau gunakan URL https://.")

    stock_val: Optional[int] = None
    if stock_raw.strip().isdigit():
        stock_val = int(stock_raw.strip())

    slug = f"{slugify(name)}-{secrets.token_hex(2)}"
    prod = Product(
        category_id=category_id,
        name=clean_text(name, 120),
        slug=slug,
        description=clean_text(description, 1000),
        price=max(1000, price),
        stock=stock_val,
        image_url=final_url,
        badge=clean_text(badge, 60) or None,
        is_available=True,
        is_archived=False,
        is_featured=is_featured in ("1", "true", "on"),
        created_at=utcnow_naive(),
    )
    db.add(prod)
    record_audit(
        db,
        category="KATALOG",
        action="PRODUCT_CREATED",
        entity_type="product",
        entity_ref=slug,
        summary=f"Tambah produk {prod.name} (Rp {prod.price})",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/products", flash="product_saved")


@router.post("/{product_id}/update")
async def admin_update_product(
    product_id: int,
    request: Request,
    name: str = Form(...),
    category_id: int = Form(...),
    price: int = Form(...),
    stock_raw: str = Form(default=""),
    badge: str = Form(default=""),
    description: str = Form(...),
    is_featured: str = Form(default=""),
    image_file: Optional[UploadFile] = File(default=None),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/products", flash="csrf_error")

    prod = db.get(Product, product_id)
    if not prod:
        return admin_redirect("/admin/products", err="Produk tidak ditemukan.")

    if image_file and image_file.filename:
        try:
            prod.image_url = store_image(raw=await image_file.read(), folder="products")
        except ValueError as exc:
            return admin_redirect("/admin/products", err=str(exc))

    prod.name = clean_text(name, 120)
    prod.category_id = category_id
    prod.price = max(1000, price)
    prod.stock = int(stock_raw.strip()) if stock_raw.strip().isdigit() else None
    prod.badge = clean_text(badge, 60) or None
    prod.description = clean_text(description, 1000)
    prod.is_featured = is_featured in ("1", "true", "on")

    record_audit(
        db,
        category="KATALOG",
        action="PRODUCT_UPDATED",
        entity_type="product",
        entity_ref=prod.slug,
        summary=f"Update produk {prod.name}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/products", flash="product_saved")


@router.post("/{product_id}/toggle")
def admin_toggle_product(
    product_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/products", flash="csrf_error")

    prod = db.get(Product, product_id)
    if prod:
        prod.is_available = not prod.is_available
        db.commit()
    return admin_redirect("/admin/products", flash="product_saved")


@router.post("/{product_id}/archive")
def admin_archive_product(
    product_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/products", flash="csrf_error")

    prod = db.get(Product, product_id)
    if prod:
        prod.is_archived = not prod.is_archived
        if prod.is_archived:
            prod.is_available = False
        record_audit(
            db,
            category="KATALOG",
            action="PRODUCT_ARCHIVED" if prod.is_archived else "PRODUCT_RESTORED",
            entity_type="product",
            entity_ref=prod.slug,
            summary=f"{'Arsipkan' if prod.is_archived else 'Pulihkan'} produk {prod.name}",
            ip_address=get_client_ip(request),
        )
        db.commit()
    return admin_redirect("/admin/products", flash="product_archived")


@router.post("/{product_id}/delete")
def admin_delete_product(
    product_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/products", flash="csrf_error")

    prod = db.get(Product, product_id)
    if prod:
        record_audit(
            db,
            category="KATALOG",
            level="WARNING",
            action="PRODUCT_DELETED",
            entity_type="product",
            entity_ref=prod.slug,
            summary=f"Hapus produk {prod.name}",
            ip_address=get_client_ip(request),
        )
        db.delete(prod)
        db.commit()
    return admin_redirect("/admin/products", flash="product_deleted")
