"""Tests for multi-page public storefront, copywriting, FAQ, collaboration validation, and security headers."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from app.database import SessionLocal
from app.models.constants import WORKSHOP_STATUS_OPEN
from app.models.workshop import WorkshopSession
from app.utils.formatting import WIB_TZ


def test_multipage_storefront_and_security_headers(client):
    home = client.get("/")
    assert home.status_code == 200
    html = home.text
    assert "Lezza Craft" in html
    assert "tiny craft, sweet moment." in html
    assert "Situbondo, Jawa Timur" in html
    assert "https://instagram.com/lezza.craf" in html
    assert "Frequently Asked Questions" in html
    assert "biasanya dimulai pukul 15.00" not in html.lower()

    # OWASP headers
    assert home.headers.get("X-Content-Type-Options") == "nosniff"
    assert home.headers.get("X-Frame-Options") == "DENY"
    assert home.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    # Dedicated sub-pages
    assert client.get("/about").status_code == 200
    assert "Why — Mengapa Kami Berkarya" in client.get("/about").text
    assert client.get("/products").status_code == 200
    assert client.get("/classes").status_code == 200
    assert client.get("/collaborate").status_code == 200
    assert client.get("/cek-status").status_code == 200


def test_classes_auto_select_from_query_param(client):
    with SessionLocal() as db:
        sessions = db.execute(
            select(WorkshopSession).where(WorkshopSession.status == WORKSHOP_STATUS_OPEN).order_by(WorkshopSession.id)
        ).scalars().all()
        assert len(sessions) >= 2
        target = sessions[1]

    resp = client.get(f"/classes?session_id={target.id}")
    assert resp.status_code == 200
    assert f"selectedId: {target.id}" in resp.text


def test_collaboration_date_and_timeslot_validation(client):
    too_soon = (datetime.now(WIB_TZ) + timedelta(days=1)).strftime("%Y-%m-%d")
    bad = client.post(
        "/api/collaborations",
        json={
            "contact_name": "Dina",
            "organization_name": "Kafe Bintang",
            "phone": "081398765432",
            "collab_type": "Kafe / Coffee Shop",
            "estimated_participants": 15,
            "preferred_date": too_soon,
            "preferred_time_slot": "SORE",
            "message": "Mau kolaborasi Pop-Up Class akhir pekan.",
        },
    )
    assert bad.status_code == 422

    valid_date = (datetime.now(WIB_TZ) + timedelta(days=5)).strftime("%Y-%m-%d")
    good = client.post(
        "/api/collaborations",
        json={
            "contact_name": "Dina",
            "organization_name": "Kafe Bintang",
            "phone": "081398765432",
            "collab_type": "Kafe / Coffee Shop",
            "estimated_participants": 15,
            "preferred_date": valid_date,
            "preferred_time_slot": "SORE",
            "message": "Mau kolaborasi Pop-Up Class akhir pekan.",
        },
    )
    assert good.status_code == 201
    assert good.json()["inquiry_code"].startswith("CLB-")
