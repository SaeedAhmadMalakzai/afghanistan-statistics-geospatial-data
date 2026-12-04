"""Database connections. Sync psycopg for the pipeline; the API uses a pool."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from .config import DB_URL


def connect(autocommit: bool = False) -> psycopg.Connection:
    if not DB_URL:
        raise RuntimeError("NAQSHA_DB_URL is not set (see .env)")
    return psycopg.connect(DB_URL, autocommit=autocommit, row_factory=dict_row)


@contextmanager
def transaction() -> Iterator[psycopg.Connection]:
    conn = connect()
    try:
        with conn.transaction():
            yield conn
    finally:
        conn.close()
