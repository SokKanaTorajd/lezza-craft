"""DB-backed rate limiting for admin login and public submission endpoints."""

from __future__ import annotations

from datetime import timedelta

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.auth import LoginAttempt, RateLimitEvent
from app.models.constants import utcnow_naive


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return "unknown"


def is_login_rate_limited(db: Session, ip_address: str) -> bool:
    cutoff = utcnow_naive() - timedelta(minutes=settings.LOGIN_WINDOW_MINUTES)
    failed_count = db.execute(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.ip_address == ip_address,
            LoginAttempt.success.is_(False),
            LoginAttempt.attempted_at >= cutoff,
        )
    ).scalar_one()
    return int(failed_count or 0) >= settings.LOGIN_MAX_ATTEMPTS


def record_login_attempt(db: Session, ip_address: str, *, success: bool) -> None:
    db.add(LoginAttempt(ip_address=ip_address, success=success, attempted_at=utcnow_naive()))
    db.commit()


def is_public_rate_limited(
    db: Session,
    *,
    bucket: str,
    ip_address: str,
    max_requests: int = 10,
    window_minutes: int = 15,
) -> bool:
    cutoff = utcnow_naive() - timedelta(minutes=window_minutes)
    count = db.execute(
        select(func.count(RateLimitEvent.id)).where(
            RateLimitEvent.bucket == bucket,
            RateLimitEvent.ip_address == ip_address,
            RateLimitEvent.created_at >= cutoff,
        )
    ).scalar_one()
    return int(count or 0) >= max_requests


def record_public_rate_event(db: Session, *, bucket: str, ip_address: str) -> None:
    db.add(RateLimitEvent(bucket=bucket, ip_address=ip_address, created_at=utcnow_naive()))
    db.flush()
