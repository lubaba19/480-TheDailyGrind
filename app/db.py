"""MySQL connection helpers for The Daily Grind app."""
import os
from contextlib import contextmanager
from decimal import Decimal
from datetime import date, datetime

import mysql.connector
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "coffee_shop"),
}


def _clean(value):
    """Convert MySQL types that JSON cannot encode."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    return value


def _rows(cursor):
    return [{k: _clean(v) for k, v in row.items()} for row in cursor.fetchall()]


@contextmanager
def connect():
    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()


def query(sql, params=()):
    """Run a read-only query and return a list of dicts."""
    with connect() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params)
        return _rows(cur)


def query_one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    """Run a single write statement in its own transaction. Returns (rowcount, lastrowid)."""
    with connect() as conn:
        cur = conn.cursor()
        try:
            cur.execute(sql, params)
            conn.commit()
            return cur.rowcount, cur.lastrowid
        except Exception:
            conn.rollback()
            raise


@contextmanager
def transaction():
    """Yield a dictionary cursor; commit on success, roll back on any error."""
    with connect() as conn:
        conn.start_transaction()
        cur = conn.cursor(dictionary=True)
        try:
            yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
