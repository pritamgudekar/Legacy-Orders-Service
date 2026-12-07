"""Database helpers: plain sqlite3, no ORM."""
import os
import sqlite3

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    ensure_schema(conn)
    return conn


def ensure_schema(conn):
    """Creates the tables if they are missing. Safe to call on every connect."""
    with open(SCHEMA_PATH) as f:
        conn.executescript(f.read())
    conn.commit()


def row_to_dict(row):
    if row is None:
        return None
    return dict(row)


def fetch_one(conn, sql, params=()):
    return row_to_dict(conn.execute(sql, params).fetchone())


def fetch_all(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]
