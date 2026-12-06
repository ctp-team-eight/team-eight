"""Open one connection per request and share the application SQL across engines."""

import sqlite3
from collections.abc import Iterator, Sequence
from typing import Any

import psycopg
from psycopg.rows import dict_row

from . import config

Row = sqlite3.Row | dict[str, Any]


class Database:
    def __init__(self, connection: sqlite3.Connection | psycopg.Connection):
        self.connection = connection
        self.is_postgres = isinstance(connection, psycopg.Connection)

    def execute(self, sql: str, params: Sequence[Any] = ()):
        # App queries use ? for parameters in both engines. Values stay bound.
        if self.is_postgres:
            return self.connection.execute(sql.replace("?", "%s"), params or None)
        return self.connection.execute(sql, params)


def connect() -> sqlite3.Connection | psycopg.Connection:
    if config.DATABASE_URL:
        return psycopg.connect(config.DATABASE_URL, row_factory=dict_row, client_encoding="UTF8")
    if not config.DB_PATH.exists():
        raise RuntimeError(
            f"Database not found at {config.DB_PATH}. Run: python database/seeds/seed_demo.py"
        )
    con = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def get_db() -> Iterator[Database]:
    con = connect()
    try:
        with con:
            yield Database(con)
    finally:
        con.close()
