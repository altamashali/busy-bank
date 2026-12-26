import os
import secrets
from pathlib import Path

from flask import Flask

from . import db, routes


def _secret_key(instance_dir):
    """Return a persistent random key so logins survive server restarts."""
    path = instance_dir / "secret_key"
    if not path.exists():
        # Several workers can start at once. Each writes its own finished file, and
        # link() lets only the first one take the real name, so all share one key.
        draft = instance_dir / f"secret_key.{secrets.token_hex(8)}"
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_hex(32))
        try:
            os.link(draft, path)
        except FileExistsError:
            pass
        finally:
            draft.unlink()
    return path.read_text()


def create_app(config=None):
    app = Flask(__name__, instance_path=str(Path(__file__).parent.parent / "instance"))
    instance_dir = Path(app.instance_path)
    app.config.update(
        DATABASE=os.environ.get("BUSY_BANK_DB", str(instance_dir / "busybank.db")),
        ADMIN_PASSWORD=os.environ.get("BUSY_BANK_ADMIN_PASSWORD"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Set on the public site. Sign-in then works over HTTPS only.
        SESSION_COOKIE_SECURE=os.environ.get("BUSY_BANK_HTTPS") == "1",
        MAX_CONTENT_LENGTH=64 * 1024,
        TEMPLATES_AUTO_RELOAD=True,
        SEND_FILE_MAX_AGE_DEFAULT=0,
    )
    app.config.update(config or {})
    if not app.config.get("SECRET_KEY"):
        instance_dir.mkdir(exist_ok=True)
        app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or _secret_key(instance_dir)

    db.init(app)
    app.register_blueprint(routes.bp)
    return app
