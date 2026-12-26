import hmac
import secrets
import sqlite3
from functools import wraps
from pathlib import Path

from flask import (
    Blueprint, abort, current_app, g, jsonify, redirect, render_template, request, session, url_for,
)

from . import bank
from .db import get_db

bp = Blueprint("bank", __name__)

ACTIVITY_TYPES = ("deposit", "withdraw", "transfer", "signup", "fund")
ROWS_PER_PAGE = 50


# Request setup


@bp.before_app_request
def load_user_and_check_csrf():
    g.user = None
    if "user_id" in session:
        g.user = get_db().execute(
            "SELECT * FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if g.user is None:
            session.clear()
    if request.method == "POST":
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
        if not hmac.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
            message = "This page expired. Refresh it and try again."
            if request.path.startswith("/api/"):
                return jsonify(error=message), 400
            return landing(error=message, status=400)


@bp.app_context_processor
def template_helpers():
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    return {"csrf_token": csrf_token, "money": bank.money}


@bp.after_app_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; frame-ancestors 'self'; "
        "base-uri 'none'; form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    # Keeps the site out of search results. Don't also block crawlers in robots.txt:
    # they have to load a page to see this.
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


@bp.errorhandler(bank.BankError)
def show_bank_error(error):
    return jsonify(error=str(error)), 400


def requires(role):
    """Allow only signed-in customers, or only the admin."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            is_api = request.path.startswith("/api/")
            if g.user is None:
                if is_api:
                    return jsonify(error="You've been signed out. Sign in again."), 401
                return redirect(url_for("bank.home"))
            if bool(g.user["is_admin"]) != (role == "admin"):
                if is_api:
                    abort(403)
                return redirect(url_for("bank.home"))
            return view(*args, **kwargs)

        return wrapped

    return decorator


# Landing page, sign in, sign up


def landing(mode="login", error=None, status=200):
    return render_template("landing.html", mode=mode, error=error, form=request.form), status


def start_session(user_id):
    session.clear()
    session["user_id"] = user_id
    return redirect(url_for("bank.home"))


@bp.get("/")
def home():
    if g.user is None:
        return landing("signup" if request.args.get("mode") == "signup" else "login")
    if g.user["is_admin"]:
        return redirect(url_for("bank.admin"))
    return redirect(url_for("bank.account"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return redirect(url_for("bank.home"))
    try:
        user = bank.authenticate(
            get_db(), request.form.get("username"), request.form.get("password")
        )
    except bank.BankError as error:
        return landing("login", str(error), 401)
    return start_session(user["id"])


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return redirect(url_for("bank.home", mode="signup"))
    try:
        user_id = bank.create_user(
            get_db(),
            request.form.get("name"),
            request.form.get("username"),
            request.form.get("password"),
        )
    except bank.BankError as error:
        return landing("signup", str(error), 400)
    return start_session(user_id)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("bank.home"))


# Customer


def account_state():
    db = get_db()
    balance = db.execute(
        "SELECT balance_cents FROM users WHERE id = ?", (g.user["id"],)
    ).fetchone()["balance_cents"]
    return {"balance_cents": balance, "activity": bank.customer_activity(db, g.user["id"])}


def body_field(name):
    data = request.get_json(silent=True)
    value = data.get(name) if isinstance(data, dict) else None
    return str(value) if value is not None else ""


@bp.get("/account")
@requires("customer")
def account():
    return render_template("account.html", state=account_state())


@bp.get("/api/account")
@requires("customer")
def api_account():
    return jsonify(account_state())


@bp.get("/api/customers")
@requires("customer")
def api_customers():
    return jsonify(bank.search_customers(get_db(), request.args.get("q"), g.user["id"]))


@bp.post("/api/deposit")
@requires("customer")
def api_deposit():
    cents = bank.parse_amount(body_field("amount"))
    bank.deposit(get_db(), g.user["id"], cents)
    return jsonify(message=f"Deposited {bank.money(cents)}.", state=account_state())


@bp.post("/api/withdraw")
@requires("customer")
def api_withdraw():
    cents = bank.parse_amount(body_field("amount"))
    bank.withdraw(get_db(), g.user["id"], cents)
    return jsonify(message=f"Withdrew {bank.money(cents)}.", state=account_state())


@bp.post("/api/send")
@requires("customer")
def api_send():
    cents = bank.parse_amount(body_field("amount"))
    name = bank.transfer(get_db(), g.user["id"], body_field("to"), cents)
    return jsonify(message=f"Sent {name} {bank.money(cents)}.", state=account_state())


# Admin


def admin_state():
    kind = request.args.get("type", "")
    if kind not in ACTIVITY_TYPES:
        kind = ""
    db = get_db()
    return {"summary": bank.bank_summary(db), "activity": bank.bank_activity(db, kind)}


@bp.get("/admin")
@requires("admin")
def admin():
    return render_template("admin.html", state=admin_state(), page="overview")


@bp.get("/admin/activity")
@requires("admin")
def admin_activity():
    return render_template("activity.html", state=admin_state(), page="activity")


@bp.get("/api/admin")
@requires("admin")
def api_admin():
    return jsonify(admin_state())


@bp.post("/api/admin/fund")
@requires("admin")
def api_fund():
    cents = bank.parse_amount(body_field("amount"))
    bank.add_to_fund(get_db(), g.user["id"], cents)
    return jsonify(message=f"Added {bank.money(cents)} to the bank fund.", state=admin_state())


@bp.get("/admin/database")
@requires("admin")
def database():
    """Browse the raw tables. The connection is read-only, so nothing can change here."""
    path = Path(current_app.config["DATABASE"]).resolve()
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        tables = {
            name: conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for (name,) in conn.execute(
                "SELECT name FROM sqlite_master"
                " WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name DESC"
            ).fetchall()
        }
        table = request.args.get("table", "users")
        if table not in tables:  # also keeps unknown names out of the SQL below
            abort(404)
        pages = max(1, -(-tables[table] // ROWS_PER_PAGE))
        page = min(max(request.args.get("page", 1, type=int), 1), pages)
        cursor = conn.execute(
            f'SELECT * FROM "{table}" ORDER BY id DESC LIMIT ? OFFSET ?',
            (ROWS_PER_PAGE, (page - 1) * ROWS_PER_PAGE),
        )
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
    finally:
        conn.close()
    return render_template(
        "database.html", page="database", tables=tables, table=table, columns=columns,
        rows=rows, page_number=page, pages=pages, path=path,
    )
