# Busy Bank

A demo bank built with Flask, SQLite and plain HTML, CSS and JavaScript. It doesn't handle real money.

## Run it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the packages, and Python if needed, the first time you run the app.

```bash
cp .env.example .env   # then set the admin password in .env
uv run run.py
```

Open <http://localhost:5050>. The server restarts when a Python file changes; refresh the page to see template, CSS or JS edits.

The first start creates `instance/busybank.db` and the admin account (username `admin`). Its password comes from `BUSY_BANK_ADMIN_PASSWORD` in `.env`, which git ignores. It is only read when the admin account is created, so editing it later does not change an existing password.

## Packages

- Add one: `uv add <package>`. For a development tool, use `uv add --dev <package>`.
- Update everything: `uv lock --upgrade`, then `uv sync`.

`pyproject.toml` lists what the app needs and `uv.lock` records the exact versions. Commit both.

## See the database

- In the app: sign in as admin and open **Database** (read-only).
- In a terminal: `sqlite3 -header -column instance/busybank.db "SELECT id, name, username, balance_cents FROM users"`

To start over, stop the server and delete the `instance` folder.

## How the money works

- Amounts are stored as whole cents, so `balance_cents = 2550` is $25.50.
- The admin's balance is the bank's own fund.
- Cash in stock is the bank fund plus all customer balances. Deposits raise it, withdrawals lower it, and transfers between customers don't change it.
- Withdrawals and transfers above the balance are refused with a warning.

## Code

| File | What it does |
| --- | --- |
| `busybank/bank.py` | Banking rules: every balance change happens here |
| `busybank/routes.py` | Pages and JSON endpoints |
| `busybank/db.py` | Tables and the admin account |
| `busybank/templates`, `busybank/static` | Pages, styles and scripts |
| `deploy` | Server setup: service file, Nginx config and guide |
| `tests/test_app.py` | Tests: `uv run pytest` |

## Put it online

`uv run run.py` starts a development server for your computer only. To run the public site at bank.altamashali.com, follow [deploy/README.md](deploy/README.md).
