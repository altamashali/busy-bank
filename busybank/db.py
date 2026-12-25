"""SQLite connection, schema and the first admin account."""

import sqlite3
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash

ADMIN_OPENING_BALANCE = 1_000_000_00  # cents

# Money is stored as whole cents: floats cannot represent amounts like 0.10.
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    name          TEXT    NOT NULL,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,
    balance_cents INTEGER NOT NULL DEFAULT 0 CHECK (balance_cents >= 0),
    is_admin      INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY,
    type         TEXT    NOT NULL
                 CHECK (type IN ('signup', 'deposit', 'withdraw', 'transfer', 'fund')),
    user_id      INTEGER NOT NULL REFERENCES users (id),
    recipient_id INTEGER REFERENCES users (id),
    amount_cents INTEGER NOT NULL DEFAULT 0 CHECK (amount_cents >= 0),
    created_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_transactions_user      ON transactions (user_id);
CREATE INDEX IF NOT EXISTS idx_transactions_recipient ON transactions (recipient_id);
"""


def connect(path):
    # isolation_level=None: transactions are opened explicitly with BEGIN.
    conn = sqlite3.connect(path, isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def _close(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init(app):
    path = Path(app.config["DATABASE"])
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        if not conn.execute("SELECT 1 FROM users WHERE is_admin = 1").fetchone():
            if not app.config["ADMIN_PASSWORD"]:
                raise RuntimeError(
                    "Set BUSY_BANK_ADMIN_PASSWORD in the .env file to create the admin account."
                    " Copy .env.example to get started."
                )
            conn.execute(
                "INSERT OR IGNORE INTO users (name, username, password_hash, balance_cents, is_admin)"
                " VALUES ('Admin', 'admin', ?, ?, 1)",
                (generate_password_hash(app.config["ADMIN_PASSWORD"]), ADMIN_OPENING_BALANCE),
            )
    finally:
        conn.close()
    app.teardown_appcontext(_close)
