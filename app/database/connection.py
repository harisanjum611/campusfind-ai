"""SQLite connection management.

Every query in the application goes through these helpers and uses
parameter binding (``?`` placeholders) — string formatting of SQL with user
input is never used, which prevents SQL injection.
"""
from __future__ import annotations

try:
    import sqlite3
except ImportError:
    import pysqlite3 as sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

from flask import current_app, g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=10, detect_types=0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def connect_standalone(path: str | Path | None = None) -> sqlite3.Connection:
    """Open a connection outside the request context (background threads, CLI)."""
    return _connect(path or current_app.config["DATABASE"])


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = _connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(conn: sqlite3.Connection | None = None) -> None:
    conn = conn or get_db()
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------
def query_one(sql: str, params: Iterable[Any] = (), conn: sqlite3.Connection | None = None):
    return (conn or get_db()).execute(sql, tuple(params)).fetchone()


def query_all(sql: str, params: Iterable[Any] = (), conn: sqlite3.Connection | None = None):
    return (conn or get_db()).execute(sql, tuple(params)).fetchall()


def query_value(sql: str, params: Iterable[Any] = (), conn: sqlite3.Connection | None = None, default=None):
    row = query_one(sql, params, conn)
    if row is None:
        return default
    value = row[0]
    return default if value is None else value


def execute(sql: str, params: Iterable[Any] = (), conn: sqlite3.Connection | None = None, commit: bool = True) -> int:
    """Execute a write statement; returns lastrowid."""
    db = conn or get_db()
    cur = db.execute(sql, tuple(params))
    if commit:
        db.commit()
    return cur.lastrowid


@contextmanager
def transaction(conn: sqlite3.Connection | None = None) -> Iterator[sqlite3.Connection]:
    """Run several statements atomically (BEGIN IMMEDIATE … COMMIT/ROLLBACK)."""
    db = conn or get_db()
    if db.in_transaction:
        # Nested use: participate in the outer transaction.
        yield db
        return
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    else:
        db.commit()


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
