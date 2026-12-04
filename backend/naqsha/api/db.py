"""Connection pool for the API (sync psycopg; FastAPI runs sync endpoints in its thread pool)."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from ..core.config import DB_URL, PUBLIC

_pool: ConnectionPool | None = None

PUBLIC_POOL_WAIT = 5.0   # seconds


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if not DB_URL:
            raise RuntimeError("NAQSHA_DB_URL is not set")
        if PUBLIC:
            # A hosted database behind a connection pooler, reached from short-lived server instances: few
            # connections, each tested before use (the instance may have been frozen, or the database asleep),
            # and no server-side prepared statements, which a transaction pooler cannot keep.
            # A request waits a few seconds for a connection, not the pool's default 30: the function itself
            # is stopped at 30, and a caller is better served by a quick "busy" than by a request that hangs.
            _pool = ConnectionPool(DB_URL, min_size=1, max_size=6, max_idle=120, timeout=PUBLIC_POOL_WAIT,
                                   check=ConnectionPool.check_connection,
                                   kwargs={"row_factory": dict_row, "autocommit": True, "prepare_threshold": None},
                                   open=True, name="naqsha-public")
        else:
            _pool = ConnectionPool(DB_URL, min_size=2, max_size=12, kwargs={"row_factory": dict_row, "autocommit": True},
                                   open=True, name="naqsha")
    return _pool


def close() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def conn() -> Iterator[psycopg.Connection]:
    with pool().connection() as c:
        yield c


def rows(sql: str, params: Any = None) -> list[dict]:
    with conn() as c:
        return c.execute(sql, params).fetchall()


def one(sql: str, params: Any = None) -> dict | None:
    with conn() as c:
        return c.execute(sql, params).fetchone()
