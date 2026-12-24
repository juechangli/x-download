"""Run a loopback-only development server with a private local database."""

import os
import secrets
from getpass import getpass
from pathlib import Path

from werkzeug.security import generate_password_hash


def main():
    password = getpass("设置本次试用的访问密码（输入不回显） ")
    if not password.strip() or len(password) > 256:
        raise SystemExit("请输入 1 到 256 个字符，不能全为空白。")
    data = Path(__file__).resolve().parent / "data"
    data.mkdir(mode=0o700, exist_ok=True)
    os.environ.update(
        XV_DATA=str(data),
        XV_PASSWORD_HASH=generate_password_hash(password),
        XV_SECRET=secrets.token_urlsafe(48),
        XV_ORIGIN="http://127.0.0.1:18796",
    )
    from server import app, db

    with app.app_context():
        db().execute("DELETE FROM sessions")
    print("请打开 http://127.0.0.1:18796/xvideo/")
    app.run(host="127.0.0.1", port=18796, debug=False)


if __name__ == "__main__":
    main()
