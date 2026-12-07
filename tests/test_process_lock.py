import pytest

from bot.services import process_lock


class FakeConnection:
    def __init__(self, acquired=True):
        self.acquired = acquired
        self.queries = []
        self.closed = False

    async def fetchval(self, query, lock_id):
        self.queries.append((query, lock_id))
        if "pg_try_advisory_lock" in query:
            return self.acquired
        return True

    async def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_process_lock_acquires_and_releases_same_session(monkeypatch):
    connection = FakeConnection()
    calls = {}

    async def fake_connect(*, dsn, timeout):
        calls.update(dsn=dsn, timeout=timeout)
        return connection

    monkeypatch.setattr(process_lock.asyncpg, "connect", fake_connect)
    lock = process_lock.PostgresProcessLock("postgres://user:pass@host/db")

    await lock.acquire()
    assert calls == {
        "dsn": "postgresql://user:pass@host/db",
        "timeout": 10,
    }
    assert connection.queries[0][0] == "SELECT pg_try_advisory_lock($1)"

    await lock.release()
    assert connection.queries[1][0] == "SELECT pg_advisory_unlock($1)"
    assert connection.closed is True


@pytest.mark.asyncio
async def test_process_lock_rejects_second_polling_instance(monkeypatch):
    connection = FakeConnection(acquired=False)

    async def fake_connect(*, dsn, timeout):
        return connection

    monkeypatch.setattr(process_lock.asyncpg, "connect", fake_connect)
    lock = process_lock.PostgresProcessLock("postgresql://user:pass@host/db")

    with pytest.raises(RuntimeError, match="Another CR7-DZ polling instance"):
        await lock.acquire()

    assert connection.closed is True


def test_process_lock_rejects_non_postgres_url():
    with pytest.raises(ValueError, match="PostgreSQL"):
        process_lock.PostgresProcessLock("sqlite:///local.db")
