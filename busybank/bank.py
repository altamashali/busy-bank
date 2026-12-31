"""Banking rules. Every change to a balance happens in this file.

The admin account's balance is the bank's own fund. "Cash in stock" is that
fund plus everything customers hold, so deposits raise it, withdrawals lower
it, and transfers between customers leave it unchanged.
"""

import re
import sqlite3
from contextlib import contextmanager

from werkzeug.security import check_password_hash, generate_password_hash

MAX_AMOUNT_CENTS = 1_000_000_00  # per transaction

_AMOUNT = re.compile(r"(?P<dollars>[0-9]{1,3}(?:,[0-9]{3})+|[0-9]*)(?:\.(?P<cents>[0-9]{0,2}))?")
_USERNAME = re.compile(r"[a-z0-9_.]{3,20}")


class BankError(Exception):
    """A problem the user can fix. The message is shown to them."""


def money(cents):
    return f"${cents // 100:,}.{cents % 100:02d}"


def parse_amount(value):
    text = str(value if value is not None else "").strip().removeprefix("$").strip()
    match = _AMOUNT.fullmatch(text)
    if not match or not (match["dollars"] or match["cents"]):
        raise BankError("Enter an amount in dollars and cents, like 25 or 25.50.")
    dollars = match["dollars"].replace(",", "")
    if len(dollars.lstrip("0")) > 9:
        raise BankError(f"The most you can move at once is {money(MAX_AMOUNT_CENTS)}.")
    cents = int(dollars or 0) * 100 + int((match["cents"] or "").ljust(2, "0"))
    if cents == 0:
        raise BankError("Enter an amount greater than $0.00.")
    if cents > MAX_AMOUNT_CENTS:
        raise BankError(f"The most you can move at once is {money(MAX_AMOUNT_CENTS)}.")
    return cents


@contextmanager
def _atomic(db):
    """Run everything in the block, or nothing. Locks out other writers."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def _record(db, kind, user_id, cents=0, recipient_id=None):
    db.execute(
        "INSERT INTO transactions (type, user_id, recipient_id, amount_cents) VALUES (?, ?, ?, ?)",
        (kind, user_id, recipient_id, cents),
    )


def _credit(db, user_id, cents):
    db.execute(
        "UPDATE users SET balance_cents = balance_cents + ? WHERE id = ?", (cents, user_id)
    )


def _debit(db, user_id, cents, verb):
    balance = db.execute(
        "SELECT balance_cents FROM users WHERE id = ?", (user_id,)
    ).fetchone()["balance_cents"]
    if cents > balance:
        raise BankError(
            f"You can't {verb} {money(cents)}. That would overdraw your account by"
            f" {money(cents - balance)}. Your balance is {money(balance)}."
        )
    _credit(db, user_id, -cents)


# Accounts


def create_user(db, name, username, password):
    name = " ".join((name or "").split())
    username = (username or "").strip().lower()
    password = password or ""
    if not 1 <= len(name) <= 60:
        raise BankError("Enter your name, up to 60 characters.")
    if not _USERNAME.fullmatch(username):
        raise BankError(
            "Usernames are 3 to 20 characters: letters, numbers, dots and underscores."
        )
    if not 8 <= len(password) <= 128:
        raise BankError("Choose a password of 8 to 128 characters.")
    password_hash = generate_password_hash(password)
    with _atomic(db):
        try:
            user_id = db.execute(
                "INSERT INTO users (name, username, password_hash) VALUES (?, ?, ?)",
                (name, username, password_hash),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise BankError(f"The username “{username}” is taken. Try another.") from None
        _record(db, "signup", user_id)
    return user_id


def authenticate(db, username, password):
    user = db.execute(
        "SELECT * FROM users WHERE username = ?", ((username or "").strip(),)
    ).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password or ""):
        raise BankError("That username and password don't match. Check both and try again.")
    return user


def find_recipient(db, typed, sender_id):
    """Find the one customer whose full name or username was typed.

    Only whole matches count: money should never go to a near miss. Several
    people can share a name, so "@john" always means the username.
    """
    typed = " ".join((typed or "").split())
    username = typed.removeprefix("@")
    if not username:
        raise BankError("Enter the name or username of the person to send to.")
    matches = db.execute(
        """SELECT id, name FROM users
           WHERE is_admin = 0
             AND (username = :username OR (:by_name AND name = :typed COLLATE NOCASE))""",
        {"username": username, "typed": typed, "by_name": username == typed},
    ).fetchall()
    others = [row for row in matches if row["id"] != sender_id]
    if len(others) == 1:
        return others[0]
    if others:
        raise BankError(
            f"More than one customer matches “{typed}”. Enter their username with an @, like @jane."
        )
    if matches:
        raise BankError("You can't send money to yourself.")
    raise BankError(f"No customer matches “{typed}”. Enter their full name or username.")


# Moving money


def deposit(db, user_id, cents):
    with _atomic(db):
        _credit(db, user_id, cents)
        _record(db, "deposit", user_id, cents)


def withdraw(db, user_id, cents):
    with _atomic(db):
        _debit(db, user_id, cents, "withdraw")
        _record(db, "withdraw", user_id, cents)


def transfer(db, sender_id, to, cents):
    with _atomic(db):
        recipient = find_recipient(db, to, sender_id)
        _debit(db, sender_id, cents, "send")
        _credit(db, recipient["id"], cents)
        _record(db, "transfer", sender_id, cents, recipient["id"])
    return recipient["name"]


def add_to_fund(db, admin_id, cents):
    with _atomic(db):
        _credit(db, admin_id, cents)
        _record(db, "fund", admin_id, cents)


# Reading activity and totals

_ACTIVITY = """
    SELECT t.id, t.type, t.amount_cents, t.created_at, t.user_id, t.recipient_id,
           u.name AS user_name, u.username AS user_username,
           r.name AS recipient_name, r.username AS recipient_username
    FROM transactions t
    JOIN users u ON u.id = t.user_id
    LEFT JOIN users r ON r.id = t.recipient_id
"""


def _describe(row, viewer_id=None):
    """One sentence about an activity, written for whoever is reading it."""
    amount = money(row["amount_cents"])
    who = "You" if row["user_id"] == viewer_id else row["user_name"]
    to = "you" if row["recipient_id"] == viewer_id else row["recipient_name"]
    return {
        "signup": f"{who} opened an account",
        "deposit": f"{who} deposited {amount}",
        "withdraw": f"{who} withdrew {amount}",
        "transfer": f"{who} sent {to} {amount}",
        "fund": f"{who} added {amount} to the bank fund",
    }[row["type"]]


def customer_activity(db, user_id, limit=30):
    rows = db.execute(
        _ACTIVITY + " WHERE t.user_id = :id OR t.recipient_id = :id ORDER BY t.id DESC LIMIT :limit",
        {"id": user_id, "limit": limit},
    )
    items = []
    for row in rows:
        received = row["recipient_id"] == user_id
        other = row["user_username"] if received else row["recipient_username"]
        items.append(
            {
                "id": row["id"],
                "type": "receive" if received else row["type"],
                "text": _describe(row, user_id),
                "detail": f"@{other}" if other else "",
                "at": row["created_at"],
            }
        )
    return items


def bank_activity(db, kind="", limit=100):
    where = " WHERE t.type = :kind" if kind else ""
    rows = db.execute(
        _ACTIVITY + where + " ORDER BY t.id DESC LIMIT :limit", {"kind": kind, "limit": limit}
    )
    items = []
    for row in rows:
        detail = f"@{row['user_username']}"
        if row["recipient_username"]:
            detail += f" to @{row['recipient_username']}"
        items.append(
            {
                "id": row["id"],
                "type": row["type"],
                "text": _describe(row),
                "detail": detail,
                "at": row["created_at"],
            }
        )
    return items


def bank_summary(db, top=10):
    totals = db.execute(
        """SELECT COALESCE(SUM(balance_cents), 0) AS cash,
                  COALESCE(SUM(balance_cents) FILTER (WHERE is_admin = 1), 0) AS fund,
                  COALESCE(SUM(balance_cents) FILTER (WHERE is_admin = 0), 0) AS customers,
                  COUNT(*) FILTER (WHERE is_admin = 0) AS accounts,
                  COUNT(*) FILTER (WHERE is_admin = 0 AND balance_cents = 0) AS empty_accounts
           FROM users"""
    ).fetchone()
    volume = {
        row["type"]: {"count": row["n"], "cents": row["cents"]}
        for row in db.execute(
            "SELECT type, COUNT(*) AS n, SUM(amount_cents) AS cents FROM transactions GROUP BY type"
        )
    }
    none = {"count": 0, "cents": 0}
    accounts = totals["accounts"]
    return {
        **dict(totals),
        "average": totals["customers"] // accounts if accounts else 0,
        "deposits": volume.get("deposit", none),
        "withdrawals": volume.get("withdraw", none),
        "transfers": volume.get("transfer", none),
        "top": [
            dict(row)
            for row in db.execute(
                "SELECT name, username, balance_cents FROM users WHERE is_admin = 0"
                " ORDER BY balance_cents DESC, name LIMIT ?",
                (top,),
            )
        ],
    }
