import re
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from busybank import bank, create_app, db as database  # noqa: E402

ADMIN_PASSWORD = "test-admin-pass"
PASSWORD = "test-user-pass"


@pytest.fixture
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "test.db"),
            "SECRET_KEY": "test",
            "ADMIN_PASSWORD": ADMIN_PASSWORD,
        }
    )


class Browser:
    """A signed-in (or not) visitor that sends the CSRF token like the pages do."""

    def __init__(self, app):
        self.client = app.test_client()

    def token(self):
        html = self.client.get("/", follow_redirects=True).text
        return re.search(r'csrf-token" content="([^"]+)"', html)[1]

    def form(self, url, **fields):
        return self.client.post(url, data={"csrf_token": self.token(), **fields})

    def api(self, url, **body):
        return self.client.post(url, json=body, headers={"X-CSRF-Token": self.token()})

    def state(self):
        return self.client.get("/api/account").json


@pytest.fixture
def join(app):
    def _join(name, username=None):
        browser = Browser(app)
        response = browser.form(
            "/signup", name=name, username=username or name.lower(), password=PASSWORD
        )
        assert response.status_code == 302
        return browser

    return _join


@pytest.fixture
def admin(app):
    browser = Browser(app)
    assert browser.form("/login", username="admin", password=ADMIN_PASSWORD).status_code == 302
    return browser


def test_admin_is_created_once_with_opening_balance(app):
    create_app(app.config)
    conn = sqlite3.connect(app.config["DATABASE"])
    rows = conn.execute("SELECT name, username, password_hash, balance_cents FROM users").fetchall()
    assert len(rows) == 1
    name, username, password_hash, balance = rows[0]
    assert (name, username, balance) == ("Admin", "admin", 100_000_000)
    assert ADMIN_PASSWORD not in password_hash


def test_first_start_needs_an_admin_password(tmp_path):
    config = {"DATABASE": str(tmp_path / "new.db"), "SECRET_KEY": "test", "ADMIN_PASSWORD": None}
    with pytest.raises(RuntimeError, match="BUSY_BANK_ADMIN_PASSWORD"):
        create_app(config)


def test_signup_then_login(app, join):
    join("John")
    assert Browser(app).form("/login", username="JOHN", password=PASSWORD).status_code == 302
    wrong = Browser(app).form("/login", username="john", password="wrong-password")
    assert wrong.status_code == 401 and "match" in wrong.text


@pytest.mark.parametrize(
    "fields",
    [
        {"name": "Other", "username": "John", "password": PASSWORD},  # taken, any case
        {"name": "Other", "username": "ADMIN", "password": PASSWORD},
        {"name": " ", "username": "other", "password": PASSWORD},
        {"name": "Other", "username": "a b", "password": PASSWORD},
        {"name": "Other", "username": "other", "password": "short"},
    ],
)
def test_signup_rejects_bad_details(app, join, fields):
    join("John")
    response = Browser(app).form("/signup", **fields)
    assert response.status_code == 400
    assert fields["password"] not in response.text


def test_deposit_withdraw_and_overdraw_warning(join):
    john = join("John")
    assert john.api("/api/deposit", amount="100.10").json["state"]["balance_cents"] == 10010
    assert john.api("/api/withdraw", amount="45").json["state"]["balance_cents"] == 5510
    refused = john.api("/api/withdraw", amount="55.11")
    assert refused.status_code == 400
    assert "overdraw your account by $0.01" in refused.json["error"]
    assert john.state()["balance_cents"] == 5510
    assert john.api("/api/withdraw", amount="55.10").json["state"]["balance_cents"] == 0


def test_send_money_updates_both_sides(join, admin):
    john, jane = join("John"), join("Jane")
    john.api("/api/deposit", amount="80")
    assert john.api("/api/send", to="jane", amount="50").status_code == 200
    assert john.state()["balance_cents"] == 3000
    assert jane.state()["balance_cents"] == 5000
    assert john.state()["activity"][0]["text"] == "You sent Jane $50.00"
    assert jane.state()["activity"][0]["text"] == "John sent you $50.00"
    assert admin.client.get("/api/admin").json["activity"][0]["text"] == "John sent Jane $50.00"


@pytest.mark.parametrize("to", ["john", "nobody", "admin", ""])
def test_send_rejects_bad_recipients(join, to):
    john = join("John")
    john.api("/api/deposit", amount="80")
    assert john.api("/api/send", to=to, amount="5").status_code == 400
    assert john.state()["balance_cents"] == 8000


def test_overdrawn_transfer_changes_nothing(join):
    john, jane = join("John"), join("Jane")
    john.api("/api/deposit", amount="10")
    assert "overdraw" in john.api("/api/send", to="jane", amount="10.01").json["error"]
    assert john.state()["balance_cents"] == 1000
    assert jane.state()["balance_cents"] == 0


def test_send_finds_people_by_full_name_or_username(join):
    john = join("John")
    jane = join("Jane Lee", "jlee")
    john.api("/api/deposit", amount="100")
    for to in ("jlee", "JLEE", "@jlee", "Jane Lee", "  jane   lee "):
        assert john.api("/api/send", to=to, amount="1").status_code == 200, to
    assert jane.state()["balance_cents"] == 500
    for to in ("jane", "jle", "j%", "jl_e", "@Jane Lee"):  # near misses never match
        response = john.api("/api/send", to=to, amount="1")
        assert response.status_code == 400 and "No customer matches" in response.json["error"], to
    assert john.state()["balance_cents"] == 9500


def test_send_asks_for_a_username_when_a_name_is_shared(join):
    john = join("John")
    join("Sam", "sam1")
    sam = join("Sam", "sam")
    john.api("/api/deposit", amount="10")
    refused = john.api("/api/send", to="sam", amount="5")
    assert refused.status_code == 400 and "More than one customer" in refused.json["error"]
    assert john.api("/api/send", to="@sam", amount="5").status_code == 200
    assert sam.state()["balance_cents"] == 500


@pytest.mark.parametrize(
    ("text", "cents"),
    [("25", 2500), ("25.5", 2550), ("$1,000.05", 100005), (".50", 50), ("0.29", 29), ("1,234.", 123400), ("1000000", 100_000_000)],
)
def test_amounts_accepted(text, cents):
    assert bank.parse_amount(text) == cents


@pytest.mark.parametrize(
    "text",
    ["", "0", "-5", "1.234", "1,50", "abc", "1e5", "nan", ".", "1000000.01", "9" * 5000, None, "٣"],
)
def test_amounts_rejected(text):
    with pytest.raises(bank.BankError):
        bank.parse_amount(text)


def test_simultaneous_withdrawals_cannot_overdraw(app, join):
    join("John").api("/api/deposit", amount="100")
    outcomes = []

    def withdraw():
        conn = database.connect(app.config["DATABASE"])
        try:
            bank.withdraw(conn, 2, 3000)
            outcomes.append("ok")
        except bank.BankError:
            outcomes.append("refused")
        finally:
            conn.close()

    threads = [threading.Thread(target=withdraw) for _ in range(10)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(outcomes) == ["ok"] * 3 + ["refused"] * 7


def test_admin_totals(join, admin):
    john, jane = join("John"), join("Jane")
    john.api("/api/deposit", amount="300")
    jane.api("/api/deposit", amount="100")
    john.api("/api/send", to="jane", amount="250")
    jane.api("/api/withdraw", amount="50")
    summary = admin.api("/api/admin/fund", amount="500").json["state"]["summary"]
    assert summary["fund"] == 100_050_000
    assert summary["customers"] == 35_000
    assert summary["cash"] == 100_085_000
    assert summary["average"] == 17_500
    assert [customer["username"] for customer in summary["top"]] == ["jane", "john"]
    filtered = admin.client.get("/api/admin?type=withdraw").json["activity"]
    assert [item["text"] for item in filtered] == ["Jane withdrew $50.00"]


def test_admin_pages_are_admin_only(app, join, admin):
    john = join("John")
    for url in ("/admin", "/admin/activity", "/admin/database"):
        assert admin.client.get(url).status_code == 200
        assert john.client.get(url).status_code == 302
        assert Browser(app).client.get(url).status_code == 302
    assert john.client.get("/api/admin").status_code == 403
    assert john.api("/api/admin/fund", amount="5").status_code == 403
    assert Browser(app).client.get("/api/account").status_code == 401


def test_database_viewer(join, admin):
    join("<script>alert(1)</script>", "sneaky")
    users = admin.client.get("/admin/database?table=users").text
    assert "sneaky" in users and "<script>alert" not in users
    assert admin.client.get("/admin/database?table=transactions").status_code == 200
    assert admin.client.get("/admin/database?table=sqlite_master").status_code == 404


@pytest.mark.parametrize(("setting", "secure"), [("1", True), (None, False)])
def test_login_cookie_is_https_only_when_set(tmp_path, monkeypatch, setting, secure):
    monkeypatch.delenv("BUSY_BANK_HTTPS", raising=False)
    if setting:
        monkeypatch.setenv("BUSY_BANK_HTTPS", setting)
    app = create_app(
        {"DATABASE": str(tmp_path / "c.db"), "SECRET_KEY": "test", "ADMIN_PASSWORD": ADMIN_PASSWORD}
    )
    cookie = app.test_client().get("/").headers["Set-Cookie"]
    assert ("Secure" in cookie) == secure
    assert "HttpOnly" in cookie


@pytest.mark.parametrize("url", ["/", "/?mode=signup", "/account", "/static/logo.svg", "/missing"])
def test_search_engines_are_told_not_to_index(app, url):
    assert app.test_client().get(url).headers["X-Robots-Tag"] == "noindex, nofollow"


def test_posts_need_a_csrf_token(join):
    john = join("John")
    assert john.client.post("/api/deposit", json={"amount": "5"}).status_code == 400
    assert john.client.post("/logout").status_code == 400
    assert john.state()["balance_cents"] == 0
