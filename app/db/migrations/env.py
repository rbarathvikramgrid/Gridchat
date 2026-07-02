"""
env.py — Alembic migration environment for async SQLAlchemy.

WHY ALEMBIC?
  You can't just ALTER TABLE in production by hand. Problems:
  - No version history: "which state is the DB in right now?"
  - Can't roll back: made a mistake? No undo.
  - Can't reproduce: new developer sets up → what schema version?

  Alembic solves this by tracking migrations as versioned Python files.
  `alembic upgrade head` → applies all unapplied migrations in order.
  `alembic downgrade -1`  → reverses the last migration.
  `alembic history`        → shows all migration versions.
  The DB has an `alembic_version` table that tracks current version.

ASYNC MIGRATION:
  Standard Alembic is synchronous. Since we use asyncpg (async), we need
  run_async_migrations() which creates a sync connection from our async engine.
  This is Alembic's recommended pattern for async SQLAlchemy.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

# Import Base so Alembic can discover all models via Base.metadata
from app.db.base import Base
import app.models  # noqa: F401 — importing triggers model registration with Base.metadata

# Alembic Config object with .ini file values
config = context.config

# Set up Python logging from alembic.ini
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Override the hardcoded URL in alembic.ini with the value from app settings
# (which reads DATABASE_URL from .env or the environment)
from app.core.config import settings  # noqa: E402
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

# target_metadata tells Alembic what the CURRENT model schema looks like.
# `alembic revision --autogenerate` compares this to the DB and generates
# the migration code automatically.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """
    Run migrations in 'offline' mode — generates SQL script without connecting.
    Useful when you want to review SQL before applying it.
    `alembic upgrade head --sql` → prints all SQL to stdout
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    """Runs migrations against an actual DB connection (synchronous call)."""
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """
    Runs migrations asynchronously (required for asyncpg driver).
    Creates a sync connection from the async engine for Alembic compatibility.
    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,  # NullPool: don't pool connections during migrations
    )
    async with connectable.connect() as connection:
        # run_sync() runs a sync function inside an async context
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Called by Alembic for normal migration execution."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
