"""PostgreSQL-backed singleton lock for Telegram long polling."""
import asyncpg

from bot.db.engine import normalize_database_url

# Stable application-specific signed 64-bit key; shared by all CR7-DZ deployments.
POLLING_LOCK_ID = 0x435237445A


class PostgresProcessLock:
    """Hold a session-level PostgreSQL advisory lock for the process lifetime."""

    def __init__(self, database_url: str) -> None:
        normalized = normalize_database_url(database_url)
        self._dsn = normalized.replace("postgresql+asyncpg://", "postgresql://", 1)
        self._connection: asyncpg.Connection | None = None

    async def acquire(self) -> None:
        if self._connection is not None:
            raise RuntimeError("Polling process lock is already acquired")

        connection = await asyncpg.connect(dsn=self._dsn, timeout=10)
        try:
            acquired = await connection.fetchval(
                "SELECT pg_try_advisory_lock($1)", POLLING_LOCK_ID
            )
            if not acquired:
                raise RuntimeError(
                    "Another CR7-DZ polling instance already holds the database lock"
                )
        except Exception:
            await connection.close()
            raise

        self._connection = connection

    async def release(self) -> None:
        connection = self._connection
        if connection is None:
            return

        self._connection = None
        try:
            await connection.fetchval(
                "SELECT pg_advisory_unlock($1)", POLLING_LOCK_ID
            )
        finally:
            # Closing the same session also releases the lock if explicit unlock fails.
            await connection.close()
