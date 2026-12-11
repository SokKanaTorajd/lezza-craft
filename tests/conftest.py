"""Shared pytest fixtures for Lezza Craft test suite."""

from __future__ import annotations

import os
import shutil
import tempfile

_tmp_db = tempfile.NamedTemporaryFile(prefix="lezza_test_", suffix=".db", delete=False)
_tmp_db.close()
_tmp_uploads = tempfile.mkdtemp(prefix="lezza_uploads_")

os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["DATABASE_URL_UNPOOLED"] = f"sqlite:///{_tmp_db.name}"
os.environ["UPLOAD_DIR"] = _tmp_uploads
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["ADMIN_PIN"] = "1234"
os.environ["SECRET_KEY"] = "test-secret-key-for-lezza-craft-suite-123456"
os.environ["ENV"] = "development"

import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    init_db(force=True)
    yield
    try:
        os.remove(_tmp_db.name)
    except OSError:
        pass
    shutil.rmtree(_tmp_uploads, ignore_errors=True)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def login_admin(client: TestClient, pin: str = "1234") -> str:
    """Log in as admin and return the CSRF token extracted from dashboard HTML."""
    resp = client.post("/admin/login", data={"pin": pin}, follow_redirects=True)
    assert resp.status_code == 200
    marker = 'name="csrf_token" value="'
    idx = resp.text.find(marker)
    assert idx != -1, "CSRF token not found in admin dashboard"
    start = idx + len(marker)
    end = resp.text.find('"', start)
    return resp.text[start:end]
