"""FastAPI application assembly for Lezza Craft (Layered Modular Monolith)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import init_db
from app.routers import (
    admin_auth,
    admin_catalog,
    admin_classes,
    admin_collab_settings,
    admin_customers,
    admin_dashboard,
    admin_orders,
    admin_promos,
    admin_reviews,
    public_api,
    storefront,
)
from app.security.headers import SecurityHeadersMiddleware


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=f"{settings.BRAND_NAME} — {settings.BRAND_TAGLINE}",
    docs_url=None if settings.IS_PRODUCTION else "/docs",
    redoc_url=None if settings.IS_PRODUCTION else "/redoc",
    openapi_url=None if settings.IS_PRODUCTION else "/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(storefront.router)
app.include_router(public_api.router)
app.include_router(admin_auth.router)
app.include_router(admin_dashboard.router)
app.include_router(admin_orders.router)
app.include_router(admin_classes.router)
app.include_router(admin_catalog.router)
app.include_router(admin_promos.router)
app.include_router(admin_customers.router)
app.include_router(admin_reviews.router)
app.include_router(admin_collab_settings.router)
