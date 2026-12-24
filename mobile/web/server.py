"""Private X video relay. All endpoints are mounted under /xvideo/."""

import hashlib
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from flask import Flask, Response, abort, g, jsonify, request, send_from_directory
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash

BASE = "/xvideo/"
COOKIE = "xv_session"
LIFE = 7 * 86400
DATA = Path(os.environ["XV_DATA"])
HASH = os.environ["XV_PASSWORD_HASH"]
origin = os.environ["XV_ORIGIN"]
tickets = URLSafeTimedSerializer(os.environ["XV_SECRET"], salt="video-v1")
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 16384
assets = Path(__file__).parent / "static"


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DATA / "state.sqlite3", timeout=6, isolation_level=None)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close(_exc):
    if "db" in g:
        g.db.close()


with app.app_context():
    db().executescript("""
    CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, expires INTEGER);
    CREATE TABLE IF NOT EXISTS attempts(ip TEXT, stamp INTEGER);
    CREATE TABLE IF NOT EXISTS videos(post TEXT, n INTEGER, name TEXT, state TEXT,
        size INTEGER, note TEXT, updated INTEGER, device TEXT, PRIMARY KEY(post,n));
    """)


def fail(msg, code=400):
    return jsonify(error=msg), code


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@app.before_request
def guard():
    if not request.path.startswith(BASE + "api/"):
        return
    if request.method == "POST":
        if (
            not request.is_json
            or request.headers.get("X-XV") != "1"
            or request.headers.get("Origin", origin) != origin
        ):
            abort(403)
        if not isinstance(request.get_json(), dict):
            abort(400)
    if request.path == BASE + "api/login":
        return
    g.sid = digest(request.cookies.get(COOKIE, ""))
    if (
        not db()
        .execute(
            "SELECT 1 FROM sessions WHERE id=? AND expires>?", (g.sid, time.time())
        )
        .fetchone()
    ):
        return fail("请先登录", 401)


@app.after_request
def policy(r):
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self' https://video.twimg.com; img-src 'self' data:; media-src blob:; style-src 'self' 'unsafe-inline'",
        }
    )
    return r


@app.get(BASE)
@app.get(BASE + "harmony/")
def index():
    return send_from_directory(assets, "index.html")


@app.get(BASE + "static/<name>")
def asset(name):
    return send_from_directory(assets, name)


@app.post(BASE + "api/login")
def login():
    now = int(time.time())
    ip = digest(request.headers.get("X-Real-IP", request.remote_addr or "unknown"))
    db().execute("DELETE FROM attempts WHERE stamp < ?", (now - 600,))
    db().execute("DELETE FROM sessions WHERE expires <= ?", (now,))
    if (
        db().execute("SELECT count(*) FROM attempts WHERE ip=?", (ip,)).fetchone()[0]
        >= 8
    ):
        return fail("尝试过多，请 10 分钟后再试", 429)
    passwd = request.json.get("password")
    if (
        not isinstance(passwd, str)
        or len(passwd) > 256
        or not check_password_hash(HASH, passwd)
    ):
        db().execute("INSERT INTO attempts VALUES (?,?)", (ip, now))
        return fail("访问密码不正确", 403)
    token = secrets.token_urlsafe(32)
    db().execute("INSERT INTO sessions VALUES(?,?)", (digest(token), now + LIFE))
    db().execute("DELETE FROM attempts WHERE ip=?", (ip,))
    r = jsonify(ok=True)
    r.set_cookie(
        COOKIE,
        token,
        path=BASE,
        max_age=LIFE,
        secure=origin.startswith("https:"),
        httponly=True,
        samesite="Strict",
    )
    return r


@app.post(BASE + "api/logout")
def logout():
    db().execute("DELETE FROM sessions WHERE id=?", (g.sid,))
    r = jsonify(ok=True)
    r.delete_cookie(COOKIE, path=BASE)
    return r


@app.get(BASE + "api/history")
def history():
    return jsonify(
        items=[
            dict(r) for r in db().execute("SELECT * FROM videos ORDER BY updated DESC")
        ]
    )


def key():
    post, n = request.json.get("post"), request.json.get("n", 0)
    if (
        not isinstance(post, str)
        or not re.fullmatch("[0-9]{1,24}", post)
        or type(n) is not int
        or not 0 <= n <= 99
    ):
        abort(400)
    return post, n


@app.post(BASE + "api/record")
def record():
    post, n = key()
    d = request.json
    state = d.get("state")
    if state == "resolved" and not n:
        db().execute("DELETE FROM videos WHERE post=? AND n=0", (post,))
        return jsonify(ok=True)
    if state not in ("saved", "sent", "failed") or (not n and state != "failed"):
        abort(400)
    size = d.get("size", 0)
    name = d.get("name", "")
    if (
        type(size) is not int
        or not 0 <= size < 2**44
        or not isinstance(name, str)
        or (name and not re.fullmatch(r"[\w-]{1,100}(?: \(\d+\))?\.mp4", name))
    ):
        abort(400)
    if state != "failed" and (not name or not size):
        abort(400)
    db().execute(
        "INSERT OR REPLACE INTO videos VALUES (?,?,?,?,?,?,?,?)",
        (
            post,
            n,
            name,
            state,
            size,
            str(d.get("note", ""))[:140],
            int(time.time() * 1000),
            str(d.get("device", ""))[:50],
        ),
    )
    return jsonify(ok=True)


def allowed(url):
    if (
        not isinstance(url, str)
        or len(url) > 4096
        or not url.startswith("https://video.twimg.com/")
    ):
        return False
    u = urlsplit(url)
    return (
        u.netloc == "video.twimg.com"
        and u.path.lower().endswith(".mp4")
        and not u.fragment
    )


def best(media):
    choices = []
    for it in [media] + (media.get("formats") or []) + (media.get("variants") or []):
        url = it.get("url")
        if not allowed(url):
            continue
        m = re.search(r"/(\d+)x(\d+)/", urlsplit(url).path)
        w, h = (
            map(int, m.groups())
            if m
            else (int(it.get("width") or 0), int(it.get("height") or 0))
        )
        choices.append((w * h, int(it.get("bitrate") or 0), w, h, url))
    if not choices:
        return "", "无 MP4"
    _, _, w, h, url = max(choices)
    return url, f"{w} × {h}" if w * h else "MP4"


def lookup(post):
    with requests.get(
        "https://api.fxtwitter.com/i/status/" + post,
        timeout=(5, 14),
        allow_redirects=False,
    ) as r:
        if r.status_code != 200:
            raise ValueError(
                {
                    403: "推文访问受限",
                    404: "未找到公开推文",
                    429: "解析请求过多，请稍后重试",
                }.get(r.status_code, "解析服务暂时不可用")
            )
        t = r.json().get("tweet") or {}
    if str(t.get("id")) != post:
        raise ValueError("无法读取公开推文")
    name = (
        re.sub(r"[^a-zA-Z0-9_]", "", (t.get("author") or {}).get("screen_name") or "")[
            :30
        ]
        or "X"
    )
    media = t.get("media") or {}
    out = []
    for n, m in enumerate(media.get("all") or media.get("videos") or [], 1):
        if m.get("type") not in ("video", "gif", "animated_gif"):
            continue
        url, quality = best(m)
        out.append(
            dict(
                post=post,
                n=n,
                name=f"{name}-{post}-{n}.mp4",
                quality=quality,
                url=url,
                ticket=tickets.dumps([g.sid, url]) if url else "",
            )
        )
    if not out:
        raise ValueError("这条推文没有视频")
    return out


@app.post(BASE + "api/resolve")
def resolve():
    post, _ = key()
    try:
        return jsonify(items=lookup(post))
    except (requests.RequestException, KeyError, TypeError, AttributeError):
        return fail("解析服务未响应，请稍后重试", 502)
    except ValueError as e:
        return fail(str(e), 422)


@app.post(BASE + "api/relay")
def relay():
    try:
        sid, url = tickets.loads(request.json.get("ticket", ""), max_age=3600)
    except (BadSignature, ValueError, TypeError, AttributeError):
        return fail("视频授权已过期，请重试", 403)
    if sid != g.sid or not allowed(url):
        abort(403)
    try:
        upstream = requests.get(
            url,
            stream=True,
            allow_redirects=False,
            timeout=(6, 25),
            headers={"Accept-Encoding": "identity"},
        )
    except requests.RequestException:
        return fail("中转连接失败", 502)
    if upstream.status_code != 200 or not upstream.headers.get(
        "Content-Type", ""
    ).startswith("video/mp4"):
        upstream.close()
        return fail("中转未获取到完整视频", 502)

    def stream():
        with upstream:
            yield from upstream.iter_content(128 * 1024)

    r = Response(stream(), mimetype="video/mp4", headers={"X-Accel-Buffering": "no"})
    if upstream.headers.get("Content-Length", "").isdigit():
        r.content_length = int(upstream.headers["Content-Length"])
    r.call_on_close(upstream.close)
    return r
