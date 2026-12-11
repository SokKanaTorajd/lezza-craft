"""Admin authentication routes (PIN login with rate limit + HttpOnly cookie + CSRF logout)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.security.pin import verify_admin_pin
from app.security.rate_limit import get_client_ip, is_login_rate_limited, record_login_attempt
from app.security.session import create_admin_session_token, verify_csrf_token
from app.services.audit_service import record_audit
from app.web import require_admin_session, templates

router = APIRouter(prefix="/admin", tags=["admin-auth"])


@router.get("/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    if require_admin_session(request):
        return RedirectResponse(url="/admin", status_code=303)
    return templates.TemplateResponse(request, "admin_login.html", {"error": None})


@router.post("/login")
def admin_login_submit(
    request: Request,
    pin: str = Form(...),
    db: Session = Depends(get_db),
):
    ip = get_client_ip(request)
    if is_login_rate_limited(db, ip):
        return templates.TemplateResponse(
            request,
            "admin_login.html",
            {"error": "Terlalu banyak percobaan PIN salah. Silakan tunggu 15 menit lagi."},
            status_code=429,
        )

    if not verify_admin_pin(pin, db):
        record_login_attempt(db, ip, success=False)
        return templates.TemplateResponse(
            request,
            "admin_login.html",
            {"error": "PIN Admin salah. Silakan coba lagi."},
            status_code=401,
        )

    record_login_attempt(db, ip, success=True)
    record_audit(db, action="ADMIN_LOGIN", entity_type="auth", entity_ref=None, summary="Admin login berhasil", ip_address=ip)
    db.commit()

    signed_token, _ = create_admin_session_token()
    resp = RedirectResponse(url="/admin", status_code=303)
    resp.set_cookie(
        key=settings.ADMIN_COOKIE_NAME,
        value=signed_token,
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.IS_PRODUCTION,
    )
    return resp


@router.post("/logout")
def admin_logout(request: Request, csrf_token: str = Form(default="")):
    sess = require_admin_session(request)
    if sess and not verify_csrf_token(sess, csrf_token):
        return RedirectResponse(url="/admin?flash=csrf_error", status_code=303)
    resp = RedirectResponse(url="/admin/login", status_code=303)
    resp.delete_cookie(settings.ADMIN_COOKIE_NAME)
    return resp
