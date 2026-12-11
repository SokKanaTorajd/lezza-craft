"""Tests for admin UI architecture, contextual KPIs, reviews CRUD, bank/WA CS settings, audit logs, and upload security."""

from __future__ import annotations

import io
from sqlalchemy import select

from app.database import SessionLocal
from app.models.review import Review
from tests.conftest import login_admin


def test_admin_headers_contextual_kpis_and_custom_period(client):
    login_admin(client)

    dash = client.get("/admin?period=custom&date_from=2026-01-01&date_to=2026-12-31")
    assert dash.status_code == 200
    assert "Admin Panel" in dash.text
    assert "Admin Seller" not in dash.text
    assert "Dashboard Ringkasan" in dash.text
    assert "Tingkat Kehadiran" in dash.text
    assert "Drop Rate Pendaftaran" in dash.text
    # No bank account in admin header
    assert "002201034195534" not in dash.text

    # Each menu has its own dynamic title and contextual KPIs
    rev = client.get("/admin/reviews")
    assert "Ulasan Pelanggan" in rev.text
    assert "Rata-rata Rating" in rev.text

    prods = client.get("/admin/products?tab=out_of_stock")
    assert prods.status_code == 200
    assert "Katalog Produk" in prods.text
    assert "Stok Menipis" in prods.text

    promos = client.get("/admin/promos?tab=scheduled")
    assert promos.status_code == 200
    assert "Promo Aktif" in promos.text

    audit = client.get("/admin/audit-logs")
    assert audit.status_code == 200
    assert "Log Aktivitas Sistem" in audit.text


def test_admin_reviews_manual_create_edit_and_moderation(client):
    csrf = login_admin(client)

    # Public review enters unapproved
    assert client.post(
        "/api/reviews",
        json={
            "reviewer_name": "Tester Pending",
            "rating": 5,
            "context_label": "Pop-Up Class",
            "comment": "Kelasnya seru banget dan tutornya ramah!",
        },
    ).status_code == 201
    assert "Tester Pending" not in client.get("/").text

    # Admin creates manual review (e.g. from WA/IG)
    assert client.post(
        "/admin/reviews/create",
        data={
            "csrf_token": csrf,
            "reviewer_name": "Testimoni WA Kak Tari",
            "reviewer_location": "Situbondo",
            "context_label": "Produk Kawat Bulu",
            "item_name": "Pita Coquette Pink",
            "rating": "5",
            "comment": "Kualitasnya rapi banget Kak, temanku suka!",
            "publish_now": "1",
            "is_featured": "1",
        },
        follow_redirects=False,
    ).status_code == 303

    with SessionLocal() as db:
        rev = db.execute(select(Review).where(Review.reviewer_name == "Testimoni WA Kak Tari")).scalar_one()
        rev_id = rev.id

    # Admin edits review
    assert client.post(
        f"/admin/reviews/{rev_id}/update",
        data={
            "csrf_token": csrf,
            "reviewer_name": "Kak Tari Situbondo",
            "reviewer_location": "Situbondo",
            "context_label": "Produk Kawat Bulu",
            "item_name": "Pita Coquette Pink",
            "rating": "5",
            "comment": "Kualitasnya rapi dan warnanya cantik!",
        },
        follow_redirects=False,
    ).status_code == 303

    assert "Kak Tari Situbondo" in client.get("/").text


def test_settings_bank_and_single_active_wa_propagation(client):
    csrf = login_admin(client)

    # Add & activate new bank account
    assert client.post(
        "/admin/settings/banks/create",
        data={
            "csrf_token": csrf,
            "bank_name": "MANDIRI",
            "account_number": "1430099887766",
            "holder_name": "Lezza Studio",
            "make_active": "1",
        },
        follow_redirects=False,
    ).status_code == 303

    # Add & activate new WhatsApp CS number
    assert client.post(
        "/admin/settings/wa/create",
        data={
            "csrf_token": csrf,
            "label": "CS Baru",
            "number": "081999888777",
            "make_active": "1",
        },
        follow_redirects=False,
    ).status_code == 303

    home = client.get("/")
    assert "https://wa.me/6281999888777" in home.text
    classes_page = client.get("/classes")
    assert "MANDIRI 1430099887766 a.n. Lezza Studio" in classes_page.text


def test_csrf_and_image_upload_security(client):
    csrf = login_admin(client)

    forged = client.post(
        "/admin/promos/create",
        data={"code": "HACK", "title": "Hack", "discount_value": "50", "csrf_token": "wrong"},
        follow_redirects=False,
    )
    assert forged.status_code == 303
    assert "csrf_error" in forged.headers["location"]

    # Rejects SVG/script payload
    bad_upload = client.post(
        "/admin/products/create",
        data={"name": "Fake", "category_id": "1", "price": "40000", "description": "Fake product", "csrf_token": csrf},
        files={"image_file": ("evil.svg", io.BytesIO(b"<svg><script>alert(1)</script></svg>"), "image/svg+xml")},
        follow_redirects=False,
    )
    assert bad_upload.status_code == 303
    assert "err=" in bad_upload.headers["location"]
