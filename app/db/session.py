"""Engine / session wiring.

The URL comes from APP_DATABASE_URL.  SQLite is only a convenience for a local
run and for the interface tests; PostgreSQL 16 is the deployment target and the
Alembic migration in alembic/versions is written for it.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings


def _ensure_sqlite_dir(url: str) -> None:
    if not url.startswith("sqlite"):
        return
    marker = "///"
    if marker not in url:
        return
    db_path = url.split(marker, 1)[1]
    if not db_path or db_path == ":memory:":
        return
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)


def build_engine(settings: Settings | None = None) -> Engine:
    settings = settings or Settings.from_env()
    _ensure_sqlite_dir(settings.database_url)
    kwargs: dict = {"future": True, "echo": settings.echo_sql}
    if settings.database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if _is_memory_sqlite(settings.database_url):
            # one shared connection, otherwise every checkout gets its own
            # empty in-memory database
            kwargs["poolclass"] = StaticPool
            kwargs["pool_pre_ping"] = False
        else:
            kwargs["pool_pre_ping"] = True
    else:
        kwargs["pool_pre_ping"] = True
    return create_engine(settings.database_url, **kwargs)


def _is_memory_sqlite(url: str) -> bool:
    return url.startswith("sqlite") and (url.rstrip("/").endswith(":memory:") or url.endswith("sqlite+pysqlite://"))


engine: Engine | None = None
SessionLocal: sessionmaker[Session] | None = None


def configure(settings: Settings | None = None) -> None:
    """(Re)bind the module level engine; used by the app factory and by tests."""
    global engine, SessionLocal
    engine = build_engine(settings)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    if SessionLocal is None:  # pragma: no cover - defensive
        configure()
    assert SessionLocal is not None
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
