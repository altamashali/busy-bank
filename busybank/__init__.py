import os
import secrets
from pathlib import Path

from flask import Flask

from . import db, routes


def _secret_key(instance_dir):
    """Return a persistent random key so logins survive server restarts."""
    path = instance_dir / "secret_key"
    try:
        # O_EXCL: only one process creates the file, the rest read it.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_text()
    with os.fdopen(fd, "w") as f:
        key = secrets.token_hex(32)
        f.write(key)
    return key


def create_app(config=None):
    app = Flask(__name__, instance_path=str(Path(__file__).parent.parent / "instance"))
    instance_dir = Path(app.instance_path)
    app.config.update(
        DATABASE=os.environ.get("BUSY_BANK_DB", str(instance_dir / "busybank.db")),
        ADMIN_PASSWORD=os.environ.get("BUSY_BANK_ADMIN_PASSWORD"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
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
