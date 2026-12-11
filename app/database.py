"""Database engine, session management, and serverless-safe initialization for Neon PostgreSQL."""

from __future__ import annotations

import logging
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all ORM models."""


def _build_engine(url: str, *, use_pool: bool = False):
    """Create a SQLAlchemy engine: warm small pool for Neon PgBouncer runtime, NullPool for DDL/SQLite."""
    if url.startswith("sqlite"):
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=NullPool,
            future=True,
        )

    connect_args = {}
    if "sslmode=" not in url:
        connect_args["sslmode"] = "require"

    if use_pool:
        return create_engine(
            url,
            pool_size=2,
            max_overflow=3,
            pool_recycle=180,
            pool_pre_ping=True,
            connect_args=connect_args,
            future=True,
        )

    return create_engine(
        url,
        poolclass=NullPool,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )


engine = _build_engine(settings.DATABASE_URL, use_pool=True)
migration_engine = (
    _build_engine(settings.DATABASE_URL_UNPOOLED, use_pool=False)
    if settings.DATABASE_URL_UNPOOLED != settings.DATABASE_URL
    else _build_engine(settings.DATABASE_URL, use_pool=False)
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_initialized = False


def init_db(force: bool = False) -> None:
    """Create tables if missing and seed initial data idempotently."""
    global _initialized
    if _initialized and not force:
        return

    from app import models  # noqa: F401
    from app.seed import seed_initial_data

    Base.metadata.create_all(bind=migration_engine)

    with SessionLocal() as db:
        seed_initial_data(db)

    _initialized = True
