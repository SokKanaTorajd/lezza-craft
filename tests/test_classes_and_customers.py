"""Tests for Pop-Up Class registration, tabs, detail view, reschedule/refund, and customer history."""

from __future__ import annotations

from sqlalchemy import select

from app.database import SessionLocal
from app.models.constants import AGE_CATEGORIES, WORKSHOP_STATUS_OPEN
from app.models.customer import Customer
from app.models.workshop import WorkshopRegistration, WorkshopSession
from tests.conftest import login_admin


def test_class_registration_lifecycle_and_admin_detail(client):
    with SessionLocal() as db:
        sessions = db.execute(
            select(WorkshopSession).where(WorkshopSession.status == WORKSHOP_STATUS_OPEN).order_by(WorkshopSession.id)
        ).scalars().all()
        assert len(sessions) >= 2
        s1, s2 = sessions[0], sessions[1]

    # Exact age string rejected; category accepted
    bad_age = client.post(
        "/api/workshops/register",
        json={
            "session_id": s1.id,
            "participant_name": "Nabila Putri",
            "participant_phone": "085712345678",
            "participant_age_group": "19 tahun",
            "seats": 1,
            "payment_method": "BAYAR_HARI_H",
        },
    )
    assert bad_age.status_code == 422

    res = client.post(
        "/api/workshops/register",
        json={
            "session_id": s1.id,
            "participant_name": "Nabila Putri",
            "participant_phone": "085712345678",
            "participant_age_group": AGE_CATEGORIES[2],
            "seats": 2,
            "payment_method": "BAYAR_HARI_H",
            "notes": "Datang bareng adik",
        },
    )
    assert res.status_code == 201
    reg_code = res.json()["reg_code"]

    # Public pass masks PII
    pass_resp = client.get(f"/kelas/{reg_code}")
    assert pass_resp.status_code == 200
    assert "Nabila ***" in pass_resp.text
    assert "0857****678" in pass_resp.text

    csrf = login_admin(client)

    # Admin class tabs & class detail page
    for tab in ("upcoming", "pending_payment", "completed", "draft_cancelled", "moments"):
        r = client.get(f"/admin/classes?tab={tab}")
        assert r.status_code == 200
    assert client.get(f"/admin/classes/{s1.id}").status_code == 200

    with SessionLocal() as db:
        reg_id = db.execute(
            select(WorkshopRegistration.id).where(WorkshopRegistration.reg_code == reg_code)
        ).scalar_one()

    assert client.post(
        f"/admin/classes/registrations/{reg_id}/confirm-payment",
        data={"csrf_token": csrf},
        follow_redirects=False,
    ).status_code == 303

    assert client.post(
        f"/admin/classes/registrations/{reg_id}/attendance",
        data={"status": "HADIR", "csrf_token": csrf},
        follow_redirects=False,
    ).status_code == 303

    assert client.post(
        f"/admin/classes/registrations/{reg_id}/reschedule",
        data={"target_session_id": str(s2.id), "csrf_token": csrf},
        follow_redirects=False,
    ).status_code == 303

    assert client.post(
        f"/admin/classes/registrations/{reg_id}/cancel",
        data={"reason": "Sakit di hari-H", "do_refund": "1", "csrf_token": csrf},
        follow_redirects=False,
    ).status_code == 303

    with SessionLocal() as db:
        reg = db.get(WorkshopRegistration, reg_id)
        assert reg.session_id == s2.id
        assert reg.attendance_status == "DIBATALKAN"
        assert reg.payment_status == "REFUNDED"


def test_customer_directory_and_profile_detail(client):
    login_admin(client)
    list_resp = client.get("/admin/customers")
    assert list_resp.status_code == 200
    assert "Data Pelanggan" in list_resp.text
    assert "Pelanggan CRM" not in list_resp.text

    with SessionLocal() as db:
        cust = db.execute(select(Customer).order_by(Customer.id)).scalars().first()
        assert cust is not None

    detail = client.get(f"/admin/customers/{cust.id}")
    assert detail.status_code == 200
    assert cust.name in detail.text
    assert "Riwayat Pop-Up Class" in detail.text
    assert "Riwayat Pesanan Produk" in detail.text
    assert "Ulasan & Feedback" in detail.text
