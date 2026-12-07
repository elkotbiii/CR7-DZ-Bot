"""Async PostgreSQL connection helpers. Schema changes are Alembic-only."""
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bot.config import get_settings


def normalize_database_url(value: str) -> str:
    value = value.strip()
    if value.startswith("postgres://"):
        value = "postgresql+asyncpg://" + value[len("postgres://"):]
    elif value.startswith("postgresql://"):
        value = "postgresql+asyncpg://" + value[len("postgresql://"):]
    if not value.startswith("postgresql+asyncpg://"):
        raise ValueError("DATABASE_URL must be a PostgreSQL URL")
    return value


def normalize_sync_database_url(value: str) -> str:
    """Return a PostgreSQL URL for Alembic's synchronous SQLAlchemy engine."""
    return normalize_database_url(value).replace(
        "postgresql+asyncpg://", "postgresql+psycopg://", 1
    )


@lru_cache(maxsize=1)
def get_engine():
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    return create_async_engine(normalize_database_url(settings.database_url), pool_pre_ping=True, pool_size=5, max_overflow=5)


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)
