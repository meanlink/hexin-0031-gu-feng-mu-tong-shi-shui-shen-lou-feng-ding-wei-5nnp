from contextlib import contextmanager
from queue import Empty, Full, LifoQueue

import psycopg
from psycopg.rows import dict_row

from core.config import DATABASE_URL

POOL_SIZE = 8
_pool = LifoQueue(POOL_SIZE)


def _checkout():
    try:
        conn = _pool.get_nowait()
    except Empty:
        conn = None
    if conn is None or conn.closed or conn.broken:
        return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=5)
    return conn


def _checkin(conn):
    if conn.closed or conn.broken:
        return
    try:
        _pool.put_nowait(conn)
    except Full:
        conn.close()


@contextmanager
def transaction():
    conn = _checkout()
    try:
        yield conn
        if not conn.closed:
            conn.commit()
    except BaseException:
        if not conn.closed:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        _checkin(conn)
