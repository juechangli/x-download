#!/usr/bin/env python3
"""X 视频下载器。图形界面需要 PySide6，命令行模式仅需 Python 3.9+。
python3 x_video_downloader.py
python3 x_video_downloader.py 'https://x.com/name/status/123' -o ~/Downloads
可传入多条链接，或粘贴到窗口中，每行一条。单条链接加 --only 只下载链接 /video/N 指向的单个视频。
"""

__author__ = "GodLin"
__version__ = "1.2.0"


import argparse
import sqlite3
from contextlib import contextmanager
from datetime import datetime
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import video_tools
import repair

if getattr(sys, "frozen", False):
    # A Finder launch must not depend on the build machine's Homebrew paths.
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())

DEFAULT_DIR = Path.home() / "Downloads"
NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)


class Cancelled(Exception):
    pass


def parse_link(text):
    text = text.strip()
    u = urllib.parse.urlsplit(text if "://" in text else "https://" + text)
    if u.scheme not in ("http", "https") or not re.fullmatch(
        r"(?:(?:www|mobile|m)\.)?(?:x|twitter)\.com", u.hostname or ""
    ):
        raise ValueError("请粘贴 x.com 或 twitter.com 的推文链接")
    m = re.fullmatch(
        r"/(?:[\w]{1,30}|i/web)/status(?:es)?/([0-9]{1,24})(?:/video/([1-9][0-9]?)|/photo/\d+|/analytics)?/?",
        u.path,
    )
    if not m:
        raise ValueError("需要包含 /status/ 和推文编号的完整链接")
    return m[1], int(m[2]) if m[2] else None


def request(url):
    return urllib.request.urlopen(
        urllib.request.Request(
            url, headers={"User-Agent": f"XVideoDownloader/{__version__}", "Accept-Encoding": "identity"}
        ),
        timeout=20,
    )


def best_mp4(media):
    choices = {}
    for item in [media] + (media.get("formats") or []) + (media.get("variants") or []):
        url = item.get("url") or ""
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or u.hostname != "video.twimg.com" or not u.path.lower().endswith(".mp4"):
            continue
        dims = re.search(r"/(\d+)x(\d+)/", u.path)
        w, h = (
            map(int, dims.groups()) if dims else (int(item.get("width") or 0), int(item.get("height") or 0))
        )
        rank = w * h, int(item.get("bitrate") or 0), w, h
        choices[url] = max(choices.get(url, rank), rank)
    if not choices:
        return None, "无 MP4"
    url = max(choices, key=choices.get)
    _, _, w, h = choices[url]
    return url, f"{w} × {h}" if w * h else "MP4"


def resolve(post_id, index=None):
    # 只发送公开推文编号，不发送分享参数或 Cookie。
    with request(f"https://api.fxtwitter.com/i/status/{post_id}") as r:
        data = json.load(r)
    tweet = data.get("tweet") or {}
    if str(tweet.get("id")) != post_id:
        raise ValueError("无法读取该推文，请检查链接及公开状态")
    name = re.sub(r"[^a-zA-Z0-9_]", "", (tweet.get("author") or {}).get("screen_name") or "")[:30] or "X"
    media = tweet.get("media") or {}
    entries = media.get("all") or media.get("videos") or []
    jobs = []
    for n, item in enumerate(entries, 1):
        if item.get("type") not in ("video", "gif", "animated_gif") or (index and n != index):
            continue
        url, quality = best_mp4(item)
        jobs.append((n, f"{name}-{post_id}-{n}.mp4", url, quality))
    if not jobs:
        raise ValueError(f"第 {index} 个媒体不是可下载的视频" if index else "这条推文没有可下载的视频")
    return jobs


def retry(action, stop):
    for attempt in range(3):
        if stop.is_set():
            raise Cancelled
        try:
            return action()
        except NETWORK_ERRORS as exc:
            if attempt == 2 or (
                isinstance(exc, urllib.error.HTTPError) and exc.code < 500 and exc.code not in (408, 429)
            ):
                raise
            if stop.wait(1.5 * (attempt + 1)):
                raise Cancelled


def download(url, target, stop, progress):
    if not url:
        raise ValueError("接口未提供 MP4 地址")
    tmp = None
    try:
        with request(url) as response:
            if response.status != 200:
                raise http.client.HTTPException("未返回完整文件")
            size = int(response.headers.get("Content-Length") or 0)
            with tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=".xvideo-", suffix=".part", delete=False
            ) as f:
                tmp = Path(f.name)
                count = 0
                last = 0
                while True:
                    if stop.is_set():
                        raise Cancelled
                    block = response.read(128 * 1024)
                    if not block:
                        break
                    if count == 0 and block[4:8] != b"ftyp":
                        raise ValueError("服务器返回的内容不是 MP4")
                    f.write(block)
                    count += len(block)
                    now = time.monotonic()
                    if now - last > 0.12:
                        progress(count, size)
                        last = now
                if not count or (size and count != size):
                    raise http.client.HTTPException("下载不完整")
        if stop.is_set():
            raise Cancelled
        # 同名文件绝不覆盖，先独占预留名称，再原子替换空文件。
        dest = target
        suffix = 1
        while True:
            try:
                dest.touch(exist_ok=False)
                break
            except FileExistsError:
                dest = target.with_name(f"{target.stem} ({suffix}).mp4")
                suffix += 1
        try:
            tmp.replace(dest)
        except OSError:
            dest.unlink(missing_ok=True)
            raise
        return dest, count
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def message(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return {
            403: "访问受限，请检查推文权限或网络",
            404: "推文或视频不存在，可能已删除",
            429: "请求过于频繁，请稍后重试",
        }.get(exc.code, f"服务暂不可用 (HTTP {exc.code})")
    if isinstance(exc, NETWORK_ERRORS):
        return "网络连接失败或中断，请检查网络或代理后重试"
    if isinstance(exc, PermissionError):
        return "没有该文件夹的写入权限，请换一个文件夹"
    if isinstance(exc, json.JSONDecodeError):
        return "解析服务暂时无法返回推文信息"
    return str(exc) or "发生未知错误"


def batch(text):
    """保留原始行号。同一推文不同分享参数、不同视频序号只请求一次。"""
    posts = {}
    invalid = []
    duplicates = 0
    for line, link in enumerate(text.splitlines(), 1):
        if not link.strip():
            continue
        try:
            post, index = parse_link(link)
        except ValueError as exc:
            invalid.append((line, str(exc)))
            continue
        if post in posts:
            duplicates += 1
        else:
            posts[post] = (line, index)
    return posts, invalid, duplicates


HISTORY_DIR = (
    Path.home() / "Library/Application Support" if sys.platform == "darwin" else Path.home() / ".local/share"
) / "XVideoDownloader"
HISTORY_FILE = HISTORY_DIR / "history.sqlite3"


def video_exists(path, size):
    """校验文件大小及 MP4 容器，避免将截断的文件误认为下载成功。"""
    if not path or not size:
        return False
    try:
        path = Path(path)
        if not path.is_file() or path.stat().st_size != size:
            return False
        with path.open("rb") as stream:
            seen = set()
            while stream.tell() < size:
                offset = stream.tell()
                header = stream.read(8)
                if len(header) != 8:
                    return False
                length = int.from_bytes(header[:4], "big")
                if length == 1:
                    length = int.from_bytes(stream.read(8), "big")
                elif length == 0:
                    length = size - offset
                if length < stream.tell() - offset or length + offset > size:
                    return False
                seen.add(header[4:])
                stream.seek(offset + length)
            return {b"ftyp", b"moov", b"mdat"} <= seen
    except OSError:
        return False


@contextmanager
def history():
    HISTORY_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(HISTORY_FILE, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS videos(
            post TEXT NOT NULL, idx INTEGER NOT NULL, path TEXT, size INTEGER,
            error TEXT, updated REAL NOT NULL, PRIMARY KEY(post, idx))""")
        yield db
    finally:
        db.close()


def record(db, post, n, path=None, size=None, error=None, when=None):
    db.execute(
        """INSERT OR REPLACE INTO videos(post,idx,path,size,error,updated)
                  VALUES(?,?,?,?,?,?)""",
        (post, n, str(path.absolute()) if path else None, size, error, when or time.time()),
    )


def saved(db, post, n):
    item = db.execute("SELECT path,size FROM videos WHERE post=? AND idx=?", (post, n)).fetchone()
    if item and video_exists(item["path"], item["size"]):
        return Path(item["path"])
    return None


def import_previous(db, folder):
    """旧版本没有数据库，只导入符合旧命名规则、结构完整的本地视频。"""
    try:
        files = list(folder.iterdir())
    except OSError:
        return
    for path in files:
        m = re.fullmatch(r"[A-Za-z0-9_]{1,30}-([0-9]{12,22})-([1-9][0-9]?)(?: \(\d+\))?\.mp4", path.name)
        if not m or path.is_symlink():
            continue
        post, n = m[1], int(m[2])
        existing = db.execute("SELECT path,size FROM videos WHERE post=? AND idx=?", (post, n)).fetchone()
        if existing and existing["path"]:
            if existing["path"] == str(path.absolute()) or video_exists(existing["path"], existing["size"]):
                continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if video_exists(path, stat.st_size):
            record(db, post, n, path, stat.st_size, when=stat.st_mtime)


def pending(db):
    return [
        (r["post"], r["idx"])
        for r in db.execute("SELECT post,idx FROM videos WHERE error IS NOT NULL ORDER BY updated")
    ]


def run(link, folder, only, stop, emit, retry_keys=None):
    try:
        with history() as db:
            return process(db, link, folder, only, stop, emit, retry_keys)
    except (OSError, sqlite3.Error) as exc:
        emit("error", f"无法读取或保存下载历史 · {message(exc)}")
        return 1


def process(db, link, folder, only, stop, emit, retry_keys):
    done = failures = skipped = 0
    try:
        retrying = retry_keys is not None
        targets = {}
        if retrying:
            # 0 表示上次未能解析整条推文。其他序号只重试指定视频。
            for post, n in retry_keys:
                targets.setdefault(post, set()).add(n)
            if not targets:
                emit("done", "没有需要重试的任务")
                return 0
            posts = {post: (i, None) for i, post in enumerate(targets, 1)}
            invalid, duplicates = [], 0
        else:
            posts, invalid, duplicates = batch(link)
            if not posts and not invalid:
                raise ValueError("请粘贴推文链接，每行一个")
            if only and (len(posts) != 1 or invalid or duplicates or not next(iter(posts.values()))[1]):
                raise ValueError("只下载指定视频时，请仅输入一条带 /video/序号 的链接")
            for line, reason in invalid:
                emit("problem", f"第 {line} 行 · {reason}")
            if not posts:
                raise ValueError("没有有效的推文链接，请检查输入")
        folder.mkdir(parents=True, exist_ok=True)
        if not folder.is_dir():
            raise ValueError("请选择有效的保存文件夹")
        for source_dir in {DEFAULT_DIR, folder}:
            import_previous(db, source_dir)
        unresolved = len(invalid)
        row = 0
        for pos, (post, (line, index)) in enumerate(posts.items(), 1):
            if stop.is_set():
                raise Cancelled
            prefix = f"{'重试' if retrying else '推文'} {pos}/{len(posts)}"
            source = f"重试 {line}" if retrying else f"第 {line} 行"
            wanted = targets.get(post, {index} if only else {0})
            if 0 not in wanted:
                remaining = set()
                for n in sorted(wanted):
                    path = saved(db, post, n)
                    if not path:
                        remaining.add(n)
                        continue
                    emit("list", [(source, n, "本地 MP4")])
                    emit("skipped", (row, path))
                    row += 1
                    skipped += 1
                if not remaining:
                    continue
                wanted = remaining
            emit("status", f"{prefix}   正在读取推文…")
            try:
                jobs = retry(lambda: resolve(post, index if only else None), stop)
            except Cancelled:
                raise
            except Exception as exc:
                unresolved += 1
                for n in wanted:
                    if not n or not saved(db, post, n):
                        record(db, post, n, error=message(exc))
                emit("problem", f"{source} · {message(exc)}")
                continue
            if stop.is_set():
                raise Cancelled
            if 0 not in wanted:
                jobs = [job for job in jobs if job[0] in wanted]
                for missing in wanted.difference(job[0] for job in jobs):
                    reason = "推文中找不到该视频"
                    if not saved(db, post, missing):
                        record(db, post, missing, error=reason)
                    emit("problem", f"{source} · 视频 {missing} · {reason}")
                    failures += 1
            emit("list", [(source, n, q) for n, _, _, q in jobs])
            for i, (n, name, url, _) in enumerate(jobs, 1):
                if stop.is_set():
                    raise Cancelled
                path = saved(db, post, n)
                if path:
                    skipped += 1
                    emit("skipped", (row, path))
                    row += 1
                    continue
                emit("status", f"{prefix}   视频 {i}/{len(jobs)}   已保存 {done} 个")

                def update(count, size):
                    emit("progress", (row, count, size))

                try:
                    path, size = retry(lambda: download(url, folder / name, stop, update), stop)
                except Cancelled:
                    raise
                except Exception as exc:
                    failures += 1
                    record(db, post, n, error=message(exc))
                    emit("failed", (row, f"{source} · 视频 {n} · {message(exc)}"))
                else:
                    record(db, post, n, path, size)
                    done += 1
                    emit("file", (row, path, size))
                row += 1
            if 0 in wanted:
                db.execute("DELETE FROM videos WHERE post=? AND idx=0", (post,))
        summary = [f"已保存 {done} 个视频"]
        if skipped:
            summary.append(f"已跳过 {skipped} 个已下载视频")
        if failures:
            summary.append(f"{failures} 个视频失败")
        if unresolved:
            summary.append(f"{unresolved} 条未下载")
        if duplicates:
            summary.append(f"已跳过 {duplicates} 条重复链接")
        errors = bool(failures or unresolved)
        emit("error" if errors else "done", " · ".join(summary))
        return int(errors)
    except Cancelled:
        emit("error", f"已取消，保留已保存的 {done} 个视频")
        return 1
    except Exception as exc:
        emit("error", message(exc))
        return 1


def run_tasks(link, folder, only, stop, emit, retry_keys=None, *, local=(), scan=False, clean=False,
              full=False, regions=(), setup=False):
    if setup or regions:
        try:
            video_tools.runtime.prepare(stop, emit, video_tools.execute, models=setup)
            if setup:
                emit("done", "视频工具和检测组件已就绪")
            else:
                emit("status", "正在修复画面并重新编码，请稍候…")
                output = repair.export(local[0], folder, regions, stop)
                emit("artifact", (local[0].name, "已修复 "+str(len(regions))+" 处", output))
                emit("done", "已导出修复副本，原视频未改动")
            return 0
        except video_tools.Stopped:
            emit("error", "任务已取消，原文件未改动")
        except Exception as exc:
            emit("error", message(exc)[:220])
        return 1
    """Preserve download history even when a subsequent check fails."""
    if not local and not (scan or clean):
        return run(link, folder, only, stop, emit, retry_keys)
    paths = list(local)
    summary = []
    failed = False

    def forward(kind, data):
        if kind in ("done", "error"):
            summary.append(data)
            return
        if kind == "file":
            paths.append(data[1])
        emit(kind, data)

    if not local:
        failed = bool(run(link, folder, only, stop, forward, retry_keys))
    try:
        if paths:
            result, issues = video_tools.process_files(paths, folder, stop, emit, scan, clean, full)
            summary.append(result)
            failed |= issues
    except video_tools.Stopped:
        failed = True
        summary.append("已取消后续处理，保留已完成的文件")
    emit("error" if failed else "done", " · ".join(summary))
    return int(failed)


def gui():
    if importlib.util.find_spec("PySide6") is None:
        sys.exit("图形界面需要 PySide6，请运行 python3 -m pip install PySide6")
    from repair_dialog import RepairDialog
    from PySide6.QtCore import Qt, QThread, Signal, QSettings, QUrl, QSize
    from PySide6.QtGui import QDesktopServices, QIcon, QPixmap, QPainter, QColor, QPen, QLinearGradient
    from PySide6.QtWidgets import (
        QApplication,
        QMainWindow,
        QDialog,
        QTableWidget,
        QTableWidgetItem,
        QHeaderView,
        QAbstractItemView,
        QWidget,
        QLineEdit,
        QPlainTextEdit,
        QScrollArea,
        QLabel,
        QPushButton,
        QHBoxLayout,
        QVBoxLayout,
        QFileDialog,
        QCheckBox,
        QProgressBar,
        QFrame,
    )

    class Worker(QThread):
        update_ui = Signal(str, object)

        def __init__(self, *args, **options):
            super().__init__()
            self.options = options
            self.args = args
            self.stop = threading.Event()

        def run(self):
            run_tasks(*self.args, self.stop, self.update_ui.emit, **self.options)

    def symbol(kind, color="#2855cf"):
        pix = QPixmap(128, 128)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(4, 4)
        if kind == "logo":
            gradient = QLinearGradient(3, 0, 25, 32)
            gradient.setColorAt(0, QColor("#548aff"))
            gradient.setColorAt(1, QColor("#2343c9"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(gradient)
            p.drawRoundedRect(0, 0, 32, 32, 8, 8)
            color = "#ffffff"
        pen = QPen(QColor(color), 2.3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        if kind == "folder":
            p.drawRoundedRect(3, 9, 26, 18, 3, 3)
            p.drawLine(4, 10, 4, 6)
            p.drawLine(4, 6, 13, 6)
            p.drawLine(13, 6, 16, 9)
        else:
            for coords in [(16, 7, 16, 20), (10, 14, 16, 20), (22, 14, 16, 20), (8, 25, 24, 25)]:
                p.drawLine(*coords)
        p.end()
        return QIcon(pix)

    class Option(QCheckBox):
        def paintEvent(self, event):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            y = (self.height() - 16) // 2
            checked = self.isChecked()
            p.setPen(QColor("#315ee2" if checked else "#9babca"))
            p.setBrush(QColor("#315ee2" if checked else "white"))
            p.drawRoundedRect(1, y, 16, 16, 4, 4)
            if checked:
                p.setPen(QPen(QColor("white"), 2))
                p.drawLine(5, y + 8, 8, y + 11)
                p.drawLine(8, y + 11, 14, y + 5)
            p.setPen(QColor("#506482"))
            p.drawText(25, 0, self.width() - 25, self.height(), Qt.AlignmentFlag.AlignVCenter, self.text())
            p.end()

    class Window(QMainWindow):
        def __init__(self):
            super().__init__()
            self.settings = QSettings("LocalTools", "XVideoDownloader")
            self.worker = None
            self.setWindowTitle(f"X 视频下载器 · {__version__}")
            self.setMinimumWidth(570)
            base = QWidget()
            self.setCentralWidget(base)
            layout = QVBoxLayout(base)
            layout.setContentsMargins(26, 24, 26, 22)
            layout.setSpacing(0)

            def row(parent, gap=10):
                line = QHBoxLayout()
                line.setSpacing(gap)
                parent.addLayout(line)
                return line

            def label(title, style=""):
                w = QLabel(title)
                w.setObjectName(style)
                w.setTextFormat(Qt.TextFormat.PlainText)
                return w

            def button(title, fn, style=""):
                b = QPushButton(title)
                b.setObjectName(style)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(fn)
                return b

            header = row(layout, 13)
            logo = label("")
            logo.setPixmap(symbol("logo").pixmap(44, 44))
            header.addWidget(logo)
            titles = QVBoxLayout()
            titles.setSpacing(3)
            brand = row(titles, 12)
            brand.addWidget(label("X 视频下载器", "title"))
            brand.addWidget(label(f"作者 {__author__}", "byline"))
            brand.addStretch()
            titles.addWidget(label("自动为每个视频选择最高画质的 MP4", "muted"))
            header.addLayout(titles)
            header.addStretch()
            self.retry_button = button("重试失败项", self.retry_all, "text")
            self.retry_button.setToolTip("将历史中的失败项重试到当前选择的保存文件夹")
            header.addWidget(self.retry_button)
            self.history_button = button("下载历史", self.show_history)
            header.addWidget(self.history_button)
            layout.addSpacing(22)
            panel = QFrame()
            panel.setObjectName("card")
            layout.addWidget(panel)
            form = QVBoxLayout(panel)
            form.setContentsMargins(20, 18, 20, 20)
            form.setSpacing(9)
            first = row(form, 12)
            first.addWidget(label("推文链接", "bold"))
            self.counter = label("每行一个", "muted")
            first.addWidget(self.counter)
            first.addStretch()
            self.link = QPlainTextEdit()
            self.link.setFixedHeight(112)
            self.link.setTabChangesFocus(True)
            self.link.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.link.setPlaceholderText("粘贴一个或多个 X 链接，每行一个\nhttps://x.com/用户名/status/…")
            self.link.textChanged.connect(self.changed)
            self.paste = button("粘贴", self.paste_links, "text")
            self.clear = button("清空", self.link.clear, "text")
            first.addWidget(self.paste)
            first.addWidget(self.clear)
            form.addWidget(self.link)
            self.only = Option()
            self.only.setMinimumHeight(22)
            self.only.setCursor(Qt.CursorShape.PointingHandCursor)
            self.only.hide()
            form.addWidget(self.only)
            form.addSpacing(7)
            form.addWidget(label("保存到", "bold"))
            second = row(form)
            self.folder = QLineEdit(self.settings.value("folder", str(DEFAULT_DIR)))
            self.folder.setReadOnly(True)
            self.folder.setCursorPosition(len(self.folder.text()))
            second.addWidget(self.folder, 1)
            self.choose = button("选择文件夹", self.select)
            self.choose.setIcon(symbol("folder"))
            self.choose.setIconSize(QSize(18, 18))
            second.addWidget(self.choose)
            form.addSpacing(11)
            self.go = button("开始下载", self.start, "primary")
            self.go.setIcon(symbol("download", "#ffffff"))
            self.go.setIconSize(QSize(22, 22))
            form.addWidget(self.go)
            layout.addSpacing(12)
            tools = QFrame()
            tools.setObjectName("card")
            layout.addWidget(tools)
            controls = QVBoxLayout(tools)
            controls.setContentsMargins(20, 14, 20, 14)
            controls.setSpacing(10)
            actions = row(controls)
            actions.addWidget(label("本地视频工具", "bold"))
            actions.addStretch()
            self.local_scan = button("检测本地视频", lambda: self.pick_local(True), "tool")
            self.local_clean = button("导出清理副本", lambda: self.pick_local(False), "tool")
            actions.addWidget(self.local_scan)
            actions.addWidget(self.local_clean)
            self.repair_button = button("去画面水印", self.repair_local, "tool")
            actions.addWidget(self.repair_button)
            options = row(controls, 16)

            def toggle(key, title, default=False):
                check = Option(title)
                check.setMinimumSize(check.fontMetrics().horizontalAdvance(title)+31, 22)
                check.setCursor(Qt.CursorShape.PointingHandCursor)
                check.setChecked(self.settings.value(key, default, type=bool))
                check.toggled.connect(lambda checked: self.settings.setValue(key, checked))
                options.addWidget(check)
                return check

            self.auto_scan = toggle("autoScan", "下载后检测水印", False)
            self.auto_clean = toggle("autoClean", "下载后另存清理副本")
            self.full_scan = toggle("fullScan", "逐帧检测（慢）")
            self.full_scan.setToolTip("默认最多抽查 24 帧。逐帧模式检查全部帧，长视频可能需较长时间。")
            options.addStretch()
            support = row(controls)
            tip = label("首次使用按需下载组件，视频只在本机处理。清理封装不会消除画面水印。", "muted")
            tip.setWordWrap(True)
            support.addWidget(tip, 1)
            self.setup_button = button("准备组件", lambda: self.start(setup=True), "text")
            self.setup_button.setToolTip("现在安装或检查 FFmpeg 和完整检测环境。首次下载数百 MB，建议预留 2 GB。")
            support.addWidget(self.setup_button)
            layout.addSpacing(12)
            footer = row(layout)
            self.state = label("支持公开推文，默认下载全部视频", "muted")
            self.state.setWordWrap(True)
            footer.addWidget(self.state, 1)
            self.open = button("打开文件夹", self.open_dir, "text")
            footer.addWidget(self.open)
            self.scroll = QScrollArea()
            self.scroll.setFrameShape(QFrame.Shape.NoFrame)
            self.scroll.setWidgetResizable(True)
            self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.scroll.hide()
            content = QWidget()
            self.results = QVBoxLayout(content)
            self.results.setContentsMargins(0, 6, 8, 2)
            self.results.setSpacing(4)
            self.results.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.scroll.setWidget(content)
            scroll_bar = self.scroll.verticalScrollBar()
            scroll_bar.rangeChanged.connect(lambda low, high: scroll_bar.setValue(high))
            layout.addWidget(self.scroll)
            layout.addStretch()
            self.rows = []
            self.link.setFocus()
            self.refresh_history(scan=True)
            self.resize(636, self.sizeHint().height())

        def refresh_history(self, scan=False):
            try:
                with history() as db:
                    if scan:
                        for folder in {DEFAULT_DIR, Path(self.folder.text())}:
                            import_previous(db, folder)
                    count = len(pending(db))
                self.retry_button.setText(f"重试失败项 ({count})")
                self.retry_button.setVisible(count > 0)
            except (OSError, sqlite3.Error) as exc:
                self.on_update("error", f"无法读取下载历史 · {message(exc)}")

        def retry_all(self):
            try:
                with history() as db:
                    keys = pending(db)
                self.start(retry_keys=keys)
            except (OSError, sqlite3.Error) as exc:
                self.on_update("error", message(exc))

        def show_history(self):
            try:
                with history() as db:
                    entries = db.execute("SELECT * FROM videos ORDER BY updated DESC").fetchall()
                    retry_list = pending(db)
            except (OSError, sqlite3.Error) as exc:
                self.on_update("error", message(exc))
                return
            dialog = QDialog(self)
            dialog.setWindowTitle("下载历史")
            dialog.resize(800, 456)
            dialog.setMinimumWidth(698)
            dialog.setStyleSheet("""
                QDialog {background:#f3f6fb}
                QTableWidget {background:#ffffff; alternate-background-color:#f9fbfe;
                  border:1px solid #dfe5ef; border-radius:8px; font-size:13px;
                  selection-background-color:#e5edff; selection-color:#192842}
                QHeaderView::section {background:#eaf0fb; color:#506482; border:0;
                  padding:7px 2px; font-size:13px; font-weight:600}
                QPushButton#action {min-height:28px; padding:0 9px; font-size:13px}
            """)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(20, 18, 20, 18)
            layout.setSpacing(12)
            top = QHBoxLayout()
            title = QLabel("下载历史")
            title.setObjectName("title")
            top.addWidget(title)
            top.addStretch()
            retry_button = QPushButton(f"一键重试失败项 ({len(retry_list)})")
            retry_button.setEnabled(bool(retry_list))
            retry_button.setCursor(Qt.CursorShape.PointingHandCursor)
            top.addWidget(retry_button)
            layout.addLayout(top)
            selected = []

            def choose(keys):
                selected.extend(keys)
                dialog.accept()

            retry_button.clicked.connect(lambda: choose(retry_list))
            table = QTableWidget(len(entries), 5)
            table.setHorizontalHeaderLabels(["时间", "视频 / 推文", "状态", "文件大小 / 原因", "操作"])
            table.verticalHeader().hide()
            table.verticalHeader().setDefaultSectionSize(43)
            table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            for col, width in [(0, 128), (2, 82), (3, 164), (4, 98)]:
                table.setColumnWidth(col, width)
            table.setShowGrid(False)
            table.setAlternatingRowColors(True)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
            layout.addWidget(table)
            missing = 0
            for row, item in enumerate(entries):
                post, n = item["post"], item["idx"]
                path = Path(item["path"]) if item["path"] else None
                ok = video_exists(path, item["size"])
                failed = bool(item["error"])
                if not ok and not failed:
                    missing += 1
                status = "已下载" if ok else ("失败" if failed else "文件缺失")
                name = path.name if path else f"{post}  ·  " + (f"视频 {n}" if n else "整条推文")
                reason = f"{item['size'] / 1048576:.1f} MB" if ok else item["error"] or "已移走、删除或损坏"
                date = datetime.fromtimestamp(item["updated"]).strftime("%y-%m-%d %H:%M")
                for col, value in enumerate((date, name, status, reason)):
                    cell = QTableWidgetItem(value)
                    cell.setToolTip(str(path) if col == 1 and path else value)
                    if col != 1:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if col == 2:
                        cell.setForeground(QColor("#087959" if ok else ("#c44236" if failed else "#90621a")))
                    table.setItem(row, col, cell)
                action = QPushButton("打开目录" if ok else ("重试" if failed else "重新下载"))
                action.setObjectName("action")
                action.setCursor(Qt.CursorShape.PointingHandCursor)
                if ok:
                    action.clicked.connect(
                        lambda checked=False, p=path: QDesktopServices.openUrl(
                            QUrl.fromLocalFile(str(p.parent))
                        )
                    )
                else:
                    action.clicked.connect(lambda checked=False, k=(post, n): choose([k]))
                box = QWidget()
                line = QHBoxLayout(box)
                line.setContentsMargins(4, 5, 4, 5)
                line.addWidget(action)
                table.setCellWidget(row, 4, box)
            summary = QLabel(
                f"共 {len(entries)} 条记录   ·   失败 {len(retry_list)}   ·   文件缺失 {missing}"
                if entries
                else "还没有下载记录"
            )
            summary.setObjectName("muted")
            layout.addWidget(summary)
            note = QLabel()
            note.setTextFormat(Qt.TextFormat.PlainText)
            note.setObjectName("muted")
            note.setWordWrap(True)
            note.setText("重试和重新下载将保存到  " + self.folder.text())
            layout.addWidget(note)
            dialog.exec()
            dialog.deleteLater()
            if selected:
                self.start(retry_keys=selected)

        def paste_links(self):
            text = QApplication.clipboard().text().strip()
            if text:
                self.link.appendPlainText(text)
                self.link.setFocus()

        def reset_results(self):
            self.rows.clear()
            while self.results.count():
                self.results.takeAt(0).widget().deleteLater()
            self.scroll.hide()

        def show_results(self):
            self.scroll.setFixedHeight(min(196, self.results.count() * 32 + 10))
            self.scroll.show()
            self.fit()

        def select(self):
            path = QFileDialog.getExistingDirectory(self, "选择视频保存文件夹", self.folder.text())
            if path:
                self.folder.setText(path)
                self.folder.setCursorPosition(len(path))
                self.settings.setValue("folder", path)
                self.refresh_history(scan=True)

        def open_dir(self):
            path = Path(self.folder.text())
            if not path.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                self.on_update("error", "无法打开，请重新选择文件夹")

        def changed(self):
            if self.worker:
                return
            posts, invalid, duplicates = batch(self.link.toPlainText())
            self.reset_results()
            self.state.setStyleSheet("color:#61708b")
            total = len(posts) + len(invalid) + duplicates
            self.counter.setText(f"{len(posts)} 条推文" if total else "每行一个")
            notes = []
            if duplicates:
                notes.append(f"{duplicates} 条重复链接将跳过")
            if invalid:
                notes.append(f"{len(invalid)} 行格式有误")
            if not notes:
                notes.append("每条推文的全部视频都会下载" if total > 1 else "支持公开推文，默认下载全部视频")
            self.state.setText(" · ".join(notes))
            n = next(iter(posts.values()))[1] if total == 1 and posts else None
            self.only.setChecked(False)
            self.only.setVisible(bool(n))
            if n:
                self.only.setText(f"仅下载链接指定的第 {n} 个视频")
            self.go.setText("批量下载" if total > 1 else "开始下载")
            self.fit()

        def fit(self):
            self.centralWidget().layout().activate()
            self.resize(self.width(), self.centralWidget().sizeHint().height())

        def repair_local(self):
            path, _ = QFileDialog.getOpenFileName(
                self, "选择有权编辑的视频", self.folder.text(),
                "视频文件 (*.mp4 *.mov *.m4v *.mkv *.webm *.avi *.ts *.flv);;所有文件 (*)"
            )
            if path:
                editor = RepairDialog(self, Path(path))
                if editor.exec() and editor.canvas.boxes:
                    self.start(local=[Path(path)], regions=list(editor.canvas.boxes))
                editor.deleteLater()

        def pick_local(self, scan):
            files, _ = QFileDialog.getOpenFileNames(
                self, "选择视频（可多选）", self.folder.text(),
                "视频文件 (*.mp4 *.mov *.m4v *.mkv *.webm *.avi *.ts *.flv);;所有文件 (*)"
            )
            if files:
                self.start(local=[Path(f) for f in files], scan=scan, clean=not scan)

        def start(self, checked=False, *, retry_keys=None, local=(), scan=None, clean=None, regions=(), setup=False):
            if self.worker:
                self.worker.stop.set()
                self.go.setEnabled(False)
                self.go.setText("正在取消…")
                return
            self.reset_results()
            text = self.link.toPlainText()
            if not setup and not local and retry_keys is None and not text.strip():
                self.on_update("error", "请粘贴推文链接，每行一个")
                self.link.setFocus()
                return
            self.on_update("status", "准备本地组件…" if local or setup else "正在读取推文…")
            self.busy(True)
            self.worker = Worker(
                text,
                Path(self.folder.text()),
                self.only.isChecked() and retry_keys is None,
                retry_keys=retry_keys, local=local,
                scan=self.auto_scan.isChecked() if scan is None else scan,
                clean=self.auto_clean.isChecked() if clean is None else clean,
                full=self.full_scan.isChecked(), regions=regions, setup=setup,
            )
            self.worker.update_ui.connect(self.on_update)
            self.worker.finished.connect(self.finished)
            self.worker.start()

        def finished(self):
            self.worker.deleteLater()
            self.worker = None
            self.busy(False)
            self.refresh_history()
            for bar, info in self.rows:
                if bar.value() < 100 and not info.toolTip():
                    bar.setRange(0, 100)
                    bar.setValue(0)
                    info.setText("已取消")
            self.fit()

        def busy(self, yes):
            for w in (
                self.link,
                self.paste,
                self.clear,
                self.folder,
                self.choose,
                self.only,
                self.retry_button,
                self.history_button,
                self.auto_scan, self.auto_clean, self.full_scan,
                self.local_scan, self.local_clean, self.repair_button, self.setup_button,
            ):
                w.setEnabled(not yes)
            self.go.setEnabled(True)
            if yes:
                self.start_text = self.go.text()
            self.go.setText("取消任务" if yes else self.start_text)
            self.go.setIcon(QIcon() if yes else symbol("download", "#ffffff"))

        def on_update(self, kind, data):
            if kind == "artifact":
                name, status, path = data
                item = QWidget()
                line = QHBoxLayout(item)
                line.setContentsMargins(0, 0, 0, 0)
                caption = QLabel()
                caption.setTextFormat(Qt.TextFormat.PlainText)
                caption.setText((name if len(name) <= 17 else name[:15] + "…") + "  ·  " + status)
                caption.setToolTip(name)
                caption.setMinimumWidth(0)
                line.addWidget(caption, 1)
                action = QPushButton("查看报告" if path.suffix == ".txt" else "打开副本")
                action.setObjectName("text")
                action.setToolTip(str(path))
                action.setCursor(Qt.CursorShape.PointingHandCursor)
                action.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.absolute()))))
                line.addWidget(action)
                self.results.addWidget(item)
                self.show_results()
                return
            if kind == "problem":
                problem = QLabel()
                problem.setTextFormat(Qt.TextFormat.PlainText)
                problem.setText(data if len(data) <= 60 else data[:58] + "…")
                problem.setMinimumWidth(0)
                problem.setToolTip(data)
                problem.setFixedHeight(28)
                problem.setStyleSheet("color:#b93429; font-size:13px")
                self.results.addWidget(problem)
                self.show_results()
                return
            if kind == "list":
                for source, n, q in data:
                    item = QWidget()
                    line = QHBoxLayout(item)
                    line.setContentsMargins(0, 4, 0, 4)
                    name = QLabel(f"{source}   ·   视频 {n}     {q}")
                    name.setMinimumWidth(217)
                    item.setFixedHeight(28)
                    line.addWidget(name)
                    bar = QProgressBar()
                    bar.setTextVisible(False)
                    bar.setValue(0)
                    line.addWidget(bar, 1)
                    info = QLabel("等待中")
                    info.setMinimumWidth(126)
                    info.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    line.addWidget(info)
                    self.results.addWidget(item)
                    self.rows.append((bar, info))
                self.show_results()
                return
            elif kind in ("file", "progress", "failed", "skipped"):
                bar, info = self.rows[data[0]]
                if kind == "skipped":
                    bar.setValue(100)
                    bar.setStyleSheet("QProgressBar::chunk {background:#9cacc6}")
                    info.setText("已下载 · 跳过")
                    info.setToolTip(str(data[1]))
                    info.setStyleSheet("color:#61708b")
                elif kind == "progress":
                    _, count, size = data
                    if size:
                        pct = min(99, int(count * 100 / size))
                        bar.setValue(pct)
                        info.setText(f"{count / 1048576:.1f} MB   {pct}%")
                    else:
                        bar.setRange(0, 0)
                        info.setText(f"{count / 1048576:.1f} MB")
                else:
                    bar.setRange(0, 100)
                    ok = kind == "file"
                    bar.setValue(100 if ok else 0)
                    info.setStyleSheet("color: " + ("#087959" if ok else "#c44236"))
                    info.setText(f"已完成   {data[2] / 1048576:.1f} MB" if ok else "下载失败")
                    info.setToolTip(str(data[1]))
                    if not ok:
                        self.on_update("problem", data[1])
                return
            else:
                color = {"error": "#c44236", "done": "#087959"}.get(kind, "#41506b")
                self.state.setStyleSheet("color: " + color)
                self.state.setText(data)
            self.fit()

        def closeEvent(self, ev):
            if self.worker:
                self.worker.stop.set()
                self.go.setEnabled(False)
                self.go.setText("正在取消…")
                self.worker.finished.connect(self.close)
                ev.ignore()
            else:
                ev.accept()

    app = QApplication([sys.argv[0]])
    app.setApplicationName("X 视频下载器")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(symbol("logo"))
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QWidget {font-size:14px; color:#192842; background:transparent}
        QMainWindow {background:#f3f6fb}
        QFrame#card {background:white; border:1px solid #dfe5ef; border-radius:16px}
        QLabel#title {font-size:22px; font-weight:700}
        QLabel#byline {font-size:13px; color:#33579b; font-weight:600}
        QLabel#bold {font-weight:600}
        QLabel#muted, QCheckBox {font-size:13px; color:#61708b}
        QPlainTextEdit, QLineEdit {background:#fafbfe; padding:0 10px; min-height:38px; border:1px solid #d6deec; border-radius:8px; selection-background-color:#3365e3; selection-color:white}
        QPlainTextEdit {padding:6px 8px; font-size:13px}
        QPlainTextEdit:focus, QLineEdit:focus {border:1px solid #386bf0; background:#fff}
        QPushButton {background:#edf2ff; border:none; color:#2855cf; border-radius:8px; font-weight:600; padding:0 15px; min-height:40px}
        QPushButton:hover {background:#dfe8ff}
        QPushButton:pressed {background:#d1deff}
        QPushButton#tool {min-height:32px; font-size:13px; padding:0 12px}
        QPushButton#primary {background:#315ee2; color:white; min-height:45px; font-size:15px}
        QPushButton#primary:hover {background:#244ec9}
        QPushButton#primary:pressed {background:#2044ac}
        QPushButton#text {background:transparent; padding:0 3px; min-height:23px; font-size:13px}
        QPushButton#text:hover {color:#193ba8}
        QPushButton:disabled, QPlainTextEdit:disabled, QLineEdit:disabled {color:#8593ab}
        QProgressBar {background:#dce4f3; border:none; border-radius:4px; height:8px; max-height:8px}
        QProgressBar::chunk {background:#386bf0; border-radius:4px}
        QScrollBar:vertical {background:transparent; width:10px; margin:0}
        QScrollBar::handle:vertical {background:#b5c4df; border-radius:4px; min-height:24px}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:transparent}
        QToolTip {background:white; color:#233450; padding:5px; border:1px solid #dce4f3}
    """)
    window = Window()
    window.show()
    return app.exec()


def main():
    parser = argparse.ArgumentParser(epilog=f"作者 {__author__}", description="从公开 X 推文下载最高画质 MP4。省略链接打开图形界面。")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("link", nargs="*", help="推文链接，可提供多个")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_DIR, help="保存目录")
    parser.add_argument("--only", action="store_true", help="只下载 /video/N 指定的视频")
    parser.add_argument(
        "--retry-failed", action="store_true", help="重试历史中的失败任务，保存到当前指定目录"
    )
    parser.add_argument("--local", nargs="+", type=Path, help="直接处理一个或多个本地视频，默认检测")
    parser.add_argument("--scan", action="store_true", help="下载后检测水印")
    parser.add_argument("--full", action="store_true", help="逐帧检测，自动启用 --scan")
    parser.add_argument("--clean", action="store_true", help="另存随机命名、已清理封装标签的 MP4 副本")
    parser.add_argument("--prepare", action="store_true", help="一次准备本地视频工具和模型")
    parser.add_argument("--repair", action="append", metavar="X,Y,W,H", help="按像素修复固定区域，可重复指定")
    args = parser.parse_args()
    if args.prepare and (args.link or args.local or args.repair or args.retry_failed or args.scan or args.clean or args.only or args.full):
        parser.error("--prepare 请单独使用")
    regions = []
    if args.repair:
        if len(args.local or []) != 1 or args.scan or args.clean or args.full:
            parser.error("--repair 请搭配 --local 的单个文件单独使用")
        try:
            regions = [tuple(map(int, box.split(","))) for box in args.repair]
            repair.filters(regions)
        except ValueError:
            parser.error("区域应为 X,Y,W,H，离画面边缘至少 1 像素，宽高至少 4 像素")
    if args.local and (args.link or args.only or args.retry_failed):
        parser.error("--local 不能与推文链接、--only 或 --retry-failed 同用")
    if args.retry_failed and (args.link or args.only):
        parser.error("--retry-failed 请单独使用，可搭配 -o")
    if not args.prepare and not args.local and not args.link and not args.retry_failed:
        return gui()

    def log(kind, data):
        if kind == "file":
            print("已保存", data[1], flush=True)
        elif kind == "skipped":
            print("已跳过", data[1])
        elif kind == "artifact":
            print(data[0], data[1], data[2], flush=True)
        elif kind == "problem":
            print(data, file=sys.stderr)
        elif kind == "failed":
            print("失败", data[1], file=sys.stderr)
        elif kind != "progress":
            print(data, flush=True)

    keys = None
    if args.retry_failed:
        with history() as db:
            keys = pending(db)
    return run_tasks("\n".join(args.link), args.output.expanduser(), args.only, threading.Event(), log, keys,
                     local=[p.expanduser() for p in (args.local or [])],
                     scan=args.scan or args.full or bool(args.local and not args.clean),
                     clean=args.clean, full=args.full, regions=regions, setup=args.prepare)


if __name__ == "__main__":
    sys.exit(main())
