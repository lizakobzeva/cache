"""SQLite persistence layer."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from src.metrics import metrics

DB_PATH = Path(os.getenv("DB_PATH", "data/app.db"))


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.commit()


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def db_get(key: str) -> str | None:
    metrics.inc_db_read()
    with _connect() as conn:
        row = conn.execute("SELECT value FROM items WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def db_set(key: str, value: str) -> None:
    metrics.inc_db_write()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO items (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()


def db_delete(key: str) -> None:
    metrics.inc_db_write()
    with _connect() as conn:
        conn.execute("DELETE FROM items WHERE key = ?", (key,))
        conn.commit()


def db_clear() -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM items")
        conn.commit()


def db_seed(items: dict[str, str]) -> None:
    with _connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO items (key, value) VALUES (?, ?)",
            list(items.items()),
        )
        conn.commit()
