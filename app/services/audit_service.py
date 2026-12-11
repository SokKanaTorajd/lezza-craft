"""Audit log service for recording admin actions."""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.constants import utcnow_naive


def record_audit(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_ref: Optional[str],
    summary: str,
    ip_address: Optional[str] = None,
    category: Optional[str] = None,
    level: str = "INFO",
) -> None:
    db.add(
        AuditLog(
            category=(category or entity_type).upper()[:30],
            level=level,
            action=action,
            entity_type=entity_type,
            entity_ref=entity_ref,
            summary=summary,
            ip_address=ip_address,
            created_at=utcnow_naive(),
        )
    )
    db.flush()
