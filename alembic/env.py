"""Alembic environment.

The URL comes from APP_DATABASE_URL (falling back to alembic.ini's empty value
and then to a local SQLite file), so the same migration runs against SQLite for
a quick local check and against PostgreSQL 16 in deployment.
"""
from __future__ import annotations

import os
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.db.base import Base
from app.db.models import (  # noqa: F401  (imported for the metadata)
    CommissionRuleItem,
    CommissionRuleSet,
    CommissionRuleSetVersion,
)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

database_url = os.environ.get("APP_DATABASE_URL", "sqlite+pysqlite:///./.local/alembic.sqlite3")
# configparser treats "%" as interpolation syntax, so a URL carrying a
# percent-encoded password or a query option must be escaped before it is
# handed to alembic's config object.
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))


def _prepare_sqlite_dir(url: str) -> None:
    """Create the parent directory of a file backed SQLite database."""
    if not url.startswith("sqlite") or "///" not in url:
        return
    path = url.split("///", 1)[1]
    if not path or path == ":memory:" or path.startswith("file:"):
        return
    parent = Path(path).parent
    if str(parent) not in ("", "."):
        parent.mkdir(parents=True, exist_ok=True)


_prepare_sqlite_dir(database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=database_url.startswith("sqlite"),
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
