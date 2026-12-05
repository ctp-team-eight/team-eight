"""Database connection. One SQLite connection per request."""

import sqlite3
from collections.abc import Iterator

from . import config


def connect() -> sqlite3.Connection:
    if not config.DB_PATH.exists():
        raise RuntimeError(
            f"Database not found at {config.DB_PATH}. Run: python database/seeds/seed_demo.py"
        )
    con = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def get_db() -> Iterator[sqlite3.Connection]:
    con = connect()
    try:
        yield con
        con.commit()
    finally:
        con.close()
