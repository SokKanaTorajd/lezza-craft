"""Admin Ulasan routes (matching cinnamon-cookies-web flow + edit & featured)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.constants import utcnow_naive
from app.models.review import Review
from app.security.rate_limit import get_client_ip
from app.security.sanitization import clean_text
from app.security.session import verify_csrf_token
from app.services.audit_service import record_audit
from app.services.pagination import paginate
from app.services.stats_service import reviews_kpis
from app.web import FLASH_MESSAGES, admin_redirect, require_admin_session, templates

router = APIRouter(prefix="/admin/reviews", tags=["admin-reviews"])


@router.get("", response_class=HTMLResponse)
def admin_reviews_list(
    request: Request,
    filter: str = Query(default="all"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    flash: str = Query(default=""),
    err: str = Query(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)

    active_filter = filter if filter in ("all", "pending", "approved", "featured") else "all"
    clean_q = q.strip()

    stmt = select(Review).order_by(Review.created_at.desc())
    if active_filter == "pending":
        stmt = stmt.where(Review.is_approved.is_(False))
    elif active_filter == "approved":
        stmt = stmt.where(Review.is_approved.is_(True))
    elif active_filter == "featured":
        stmt = stmt.where(Review.is_featured.is_(True))

    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.where(
            or_(Review.reviewer_name.ilike(like), Review.comment.ilike(like), Review.item_name.ilike(like))
        )

    paged = paginate(db, stmt, page=page, per_page=10)

    return templates.TemplateResponse(
        request,
        "admin/reviews.html",
        {
            "csrf_token": sess["csrf"],
            "active_menu": "reviews",
            "page_title": "Ulasan Pelanggan",
            "page_subtitle": "Moderasi ulasan masuk, tambah testimoni WhatsApp/Instagram, dan kelola ulasan unggulan",
            "show_period_filter": False,
            "kpis": reviews_kpis(db),
            "active_filter": active_filter,
            "q": clean_q,
            "page_obj": paged,
            "flash_msg": FLASH_MESSAGES.get(flash, ""),
            "err_msg": err,
        },
    )


@router.post("/create")
def admin_create_review(
    request: Request,
    csrf_token: str = Form(default=""),
    reviewer_name: str = Form(...),
    reviewer_location: str = Form(default=""),
    context_label: str = Form(default="Produk Kawat Bulu"),
    item_name: str = Form(default=""),
    rating: int = Form(default=5),
    comment: str = Form(...),
    publish_now: Optional[str] = Form(default="1"),
    is_featured: Optional[str] = Form(default=""),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/reviews", flash="csrf_error")

    clean_name = clean_text(reviewer_name, 80)
    clean_comment = clean_text(comment, 600)
    if len(clean_name) < 2 or len(clean_comment) < 5 or rating < 1 or rating > 5:
        return admin_redirect("/admin/reviews", err="Nama minimal 2 karakter, komentar minimal 5 karakter, rating 1–5.")

    approved = publish_now in ("1", "true", "on", "yes")
    featured = is_featured in ("1", "true", "on", "yes")
    now = utcnow_naive()
    rev = Review(
        reviewer_name=clean_name,
        reviewer_location=clean_text(reviewer_location, 80) or None,
        context_label=clean_text(context_label, 60) or "Produk Kawat Bulu",
        item_name=clean_text(item_name, 150) or None,
        rating=int(rating),
        comment=clean_comment,
        is_approved=approved,
        is_featured=featured,
        created_at=now,
        approved_at=now if approved else None,
    )
    db.add(rev)
    record_audit(
        db,
        category="REVIEW",
        action="REVIEW_CREATED",
        entity_type="review",
        entity_ref=None,
        summary=f"Tambah ulasan manual dari '{clean_name}'",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/reviews", flash="review_created", params={"filter": "approved" if approved else "pending"})


@router.post("/{review_id}/update")
def admin_update_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    reviewer_name: str = Form(...),
    reviewer_location: str = Form(default=""),
    context_label: str = Form(default="Produk Kawat Bulu"),
    item_name: str = Form(default=""),
    rating: int = Form(default=5),
    comment: str = Form(...),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/reviews", flash="csrf_error")

    rev = db.get(Review, review_id)
    if not rev:
        return admin_redirect("/admin/reviews", err="Ulasan tidak ditemukan.")

    clean_name = clean_text(reviewer_name, 80)
    clean_comment = clean_text(comment, 600)
    if len(clean_name) < 2 or len(clean_comment) < 5 or rating < 1 or rating > 5:
        return admin_redirect("/admin/reviews", err="Data ulasan tidak valid.")

    rev.reviewer_name = clean_name
    rev.reviewer_location = clean_text(reviewer_location, 80) or None
    rev.context_label = clean_text(context_label, 60) or "Produk Kawat Bulu"
    rev.item_name = clean_text(item_name, 150) or None
    rev.rating = int(rating)
    rev.comment = clean_comment

    record_audit(
        db,
        category="REVIEW",
        action="REVIEW_UPDATED",
        entity_type="review",
        entity_ref=f"review#{rev.id}",
        summary=f"Edit ulasan dari '{rev.reviewer_name}'",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/reviews", flash="review_updated")


@router.post("/{review_id}/approve")
def admin_approve_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    return_filter: str = Form(default="all"),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/reviews", flash="csrf_error")

    rev = db.get(Review, review_id)
    if not rev:
        return admin_redirect("/admin/reviews", err="Ulasan tidak ditemukan.")

    rev.is_approved = True
    rev.approved_at = utcnow_naive()
    record_audit(
        db,
        category="REVIEW",
        action="REVIEW_APPROVED",
        entity_type="review",
        entity_ref=f"review#{rev.id}",
        summary=f"Ulasan dari '{rev.reviewer_name}' disetujui & ditampilkan.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/reviews", flash="review_approved", params={"filter": return_filter})


@router.post("/{review_id}/unapprove")
def admin_unapprove_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    return_filter: str = Form(default="all"),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/reviews", flash="csrf_error")

    rev = db.get(Review, review_id)
    if not rev:
        return admin_redirect("/admin/reviews", err="Ulasan tidak ditemukan.")

    rev.is_approved = False
    rev.is_featured = False
    record_audit(
        db,
        category="REVIEW",
        level="WARNING",
        action="REVIEW_HIDDEN",
        entity_type="review",
        entity_ref=f"review#{rev.id}",
        summary=f"Ulasan dari '{rev.reviewer_name}' disembunyikan.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect("/admin/reviews", flash="review_hidden", params={"filter": return_filter})


@router.post("/{review_id}/feature")
def admin_toggle_featured_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    return_filter: str = Form(default="all"),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/reviews", flash="csrf_error")

    rev = db.get(Review, review_id)
    if rev:
        rev.is_featured = not rev.is_featured
        if rev.is_featured and not rev.is_approved:
            rev.is_approved = True
            rev.approved_at = utcnow_naive()
        db.commit()
    return admin_redirect("/admin/reviews", flash="review_featured", params={"filter": return_filter})


@router.post("/{review_id}/delete")
def admin_delete_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    return_filter: str = Form(default="all"),
    db: Session = Depends(get_db),
):
    sess = require_admin_session(request)
    if not sess:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not verify_csrf_token(sess, csrf_token):
        return admin_redirect("/admin/reviews", flash="csrf_error")

    rev = db.get(Review, review_id)
    if rev:
        name = rev.reviewer_name
        db.delete(rev)
        record_audit(
            db,
            category="REVIEW",
            level="WARNING",
            action="REVIEW_DELETED",
            entity_type="review",
            entity_ref=f"review#{review_id}",
            summary=f"Ulasan dari '{name}' dihapus permanen.",
            ip_address=get_client_ip(request),
        )
        db.commit()
    return admin_redirect("/admin/reviews", flash="review_deleted", params={"filter": return_filter})
