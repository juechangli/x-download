"""Per-user, on-demand tools. Only verified, versioned artifacts are activated."""

import hashlib
import os
from pathlib import Path
import platform
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from contextlib import contextmanager

from watermark_worker import WEIGHTS

ROOT = (
    Path.home()
    / ("Library/Application Support" if sys.platform == "darwin" else ".local/share")
    / "XVideoDownloader"
    / "detection"
)
LOCK = Path(__file__).with_name("detection.lock")
FF_DIR = ROOT / "ffmpeg-8.1.3-2"
RUNTIME = ROOT / "python-3.12.16-1"
PY_REL = "python.exe" if os.name == "nt" else "bin/python3"
FF_BASE = (
    "https://github.com/jellyfin/jellyfin-ffmpeg/releases/download/v8.1.3-2/jellyfin-ffmpeg_8.1.3-2_portable_"
)
PY_BASE = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-"
ARTIFACTS = {
    "mac": (
        ("macarm64-gpl.tar.xz", "d898cc819e7c4e9219d6410ddbdaada0838f14bec6ff89e283639915394cb43f"),
        ("aarch64-apple-darwin", "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"),
    ),
    "win": (
        ("win64-clang-gpl.zip", "b65dd5011a80b5abec08bd559489cf188217238c8e38b5bf553504c974f5694d"),
        ("x86_64-pc-windows-msvc", "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da"),
    ),
}


class Stopped(Exception):
    pass


def check(stop):
    if stop.is_set():
        raise Stopped()


def target():
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine == "arm64":
        return "mac"
    if sys.platform == "win32" and machine in ("amd64", "x86_64", "arm64") and sys.maxsize > 2**32:
        return "win"
    return None


def binary(name):
    return FF_DIR / (name + (".exe" if os.name == "nt" else ""))


def download(url, digest, path, title, stop, emit):
    for attempt in range(3):
        check(stop)
        emit("status", f"正在下载 {title}" + (" · 重试中" if attempt else ""))
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "XVideoDownloader/1.2"})
            with urllib.request.urlopen(request, timeout=35) as response, path.open("wb") as out:
                if not response.geturl().startswith("https://"):
                    raise ValueError("组件下载必须使用 HTTPS")
                total = int(response.headers.get("Content-Length", 0))
                count, last = 0, 0
                h = hashlib.sha256()
                while True:
                    check(stop)
                    part = response.read(256 * 1024)
                    if not part:
                        break
                    count += len(part)
                    if count > 320 * 1024**2:
                        raise ValueError("组件超过预期大小")
                    out.write(part)
                    h.update(part)
                    if time.monotonic() - last > 0.25:
                        last = time.monotonic()
                        suffix = f" / {total / 1048576:.1f} MB" if total else " MB"
                        emit("status", f"下载 {title} · {count / 1048576:.1f}{suffix}")
            if h.hexdigest() != digest:
                raise ValueError(f"{title} 校验不通过，未安装，请重试")
            return
        except OSError as exc:
            if attempt == 2:
                raise RuntimeError(f"{title} 下载失败，请检查网络和磁盘后重试 · {exc}") from exc
            stop.wait(attempt + 1)


@contextmanager
def installation_lock(stop, emit):
    # The OS releases the lock even if another copy of the app crashes.
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / ".setup.lock").open("a+b") as handle:
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        while True:
            check(stop)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (BlockingIOError, PermissionError):
                emit("status", "正在等待另一项组件安装完成…")
                stop.wait(1)
        yield


def activate(staged, destination, stop):
    check(stop)
    backup = staged.parent / "previous"
    if destination.exists():
        destination.rename(backup)
    try:
        staged.rename(destination)
    except Exception:
        if backup.exists():
            backup.rename(destination)
        raise


def ensure_ff(key, stop, emit, execute):
    if all(binary(n).is_file() for n in ("ffprobe", "ffmpeg")):
        return
    suffix, sha = ARTIFACTS[key][0]
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        archive = Path(work) / "ff.download"
        download(FF_BASE + suffix, sha, archive, "FFmpeg 和 ffprobe", stop, emit)
        emit("status", "正在校验视频工具…")
        staging = Path(work) / "tools"
        staging.mkdir()
        with zipfile.ZipFile(archive) if key == "win" else tarfile.open(archive) as bundle:
            for name in ("ffmpeg", "ffprobe"):
                file = binary(name).name
                src = bundle.open(file) if key == "win" else bundle.extractfile(file)
                with src, (staging / file).open("wb") as out:
                    shutil.copyfileobj(src, out)
                (staging / file).chmod(0o755)
                execute([str(staging / file), "-version"], stop)
        activate(staging, FF_DIR, stop)


def ensure_runtime(key, stop, emit, execute):
    stamp = hashlib.sha256(LOCK.read_bytes()).hexdigest()
    marker = RUNTIME / ".ready"
    if (RUNTIME / PY_REL).is_file() and marker.is_file() and marker.read_text(encoding="ascii") == stamp:
        return
    arch, sha = ARTIFACTS[key][1]
    with tempfile.TemporaryDirectory(dir=ROOT) as work:
        archive = Path(work) / "py.download"
        download(PY_BASE + arch + "-install_only_stripped.tar.gz", sha, archive, "独立运行环境", stop, emit)
        emit("status", "正在解压运行环境…")
        with tarfile.open(archive) as bundle:
            bundle.extractall(work, filter="data")
        staging = Path(work) / "python"
        python = str(staging / PY_REL)
        emit("status", "正在安装检测依赖，首次下载可能需要几分钟…")
        execute(
            [
                python,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-input",
                "--no-compile",
                "--disable-pip-version-check",
                "--no-cache-dir",
                "--only-binary=:all:",
                "--require-hashes",
                "--no-deps",
                "--timeout",
                "60",
                "--index-url",
                "https://pypi.org/simple",
                "-r",
                str(LOCK),
            ],
            stop,
        )
        execute([python, "-I", "-c", "import numpy, torch, audioseal, c2pa"], stop)
        (staging / ".ready").write_text(stamp, encoding="ascii")
        activate(staging, RUNTIME, stop)


def prepare(stop, emit, execute, models=False):
    check(stop)
    key = target()
    if not key:
        return
    with installation_lock(stop, emit):
        ensure_ff(key, stop, emit, execute)
        if not models:
            return
        ensure_runtime(key, stop, emit, execute)
        for name, (url, sha) in WEIGHTS.items():
            check(stop)
            dest = ROOT / name
            if dest.is_file():
                with dest.open("rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() == sha:
                        continue
            with tempfile.TemporaryDirectory(dir=ROOT) as work:
                tmp = Path(work) / name
                download(url, sha, tmp, "VideoSeal" if name == "video.jit" else "AudioSeal", stop, emit)
                check(stop)
                tmp.replace(dest)
