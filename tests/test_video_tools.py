import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import video_tools as vt
import x_video_downloader as app


class ToolsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.stop = threading.Event()
        self.events = []
        mock_setup = patch.object(vt.runtime, "prepare")
        mock_setup.start()
        self.addCleanup(mock_setup.stop)

    def emit(self, name, data):
        self.events.append((name, data))

    def test_missing_engine_not_a_negative(self):
        sample = {
            "format": {"duration": "1"},
            "streams": [{"codec_type": "video", "tags": {"handler_name": "X-Qaptuur muxer"}}],
        }
        with (
            patch.object(vt, "probe", return_value=sample),
            patch.object(vt, "decoder", return_value=[]),
            patch.object(vt, "PYTHON", self.folder / "none"),
        ):
            summary, report, failed = vt.inspect_video(Path("local.mp4"), self.folder, self.stop)
        self.assertTrue(failed)
        self.assertIn("部分未检测", summary)
        self.assertIn("含 X 封装标记", summary)
        self.assertNotIn("未确认水印", report.read_text(encoding="utf-8"))

    def test_local_batch_independent_of_history(self):
        files = [Path("one.mp4"), Path("two.mp4")]
        with (
            patch.object(app, "history", side_effect=AssertionError),
            patch.object(
                vt, "inspect_video", side_effect=[RuntimeError("bad"), ("OK", Path("report.txt"), False)]
            ) as scan,
        ):
            result = app.run_tasks("", self.folder, False, self.stop, self.emit, local=files, scan=True)
        self.assertEqual(result, 1)
        self.assertEqual(scan.call_count, 2)
        self.assertIn("artifact", [k for k, _ in self.events])

    def test_auto_only_new_files_and_retry(self):
        def fake_get(url, target, stop, progress):
            target.write_bytes(b"".join((8).to_bytes(4, "big") + k for k in (b"ftyp", b"moov", b"mdat")))
            return target, target.stat().st_size

        params = ("https://x.com/demo/status/123", self.folder, False, self.stop, self.emit)
        jobs = [(1, "a.mp4", "a", "720p"), (2, "b.mp4", "b", "720p")]
        with (
            patch.object(app, "HISTORY_FILE", self.folder / "history.db"),
            patch.object(app, "DEFAULT_DIR", self.folder),
            patch.object(app, "resolve", return_value=jobs),
            patch.object(app, "download", side_effect=fake_get),
            patch.object(vt, "inspect_video", side_effect=RuntimeError("scan failed")) as scan,
            patch.object(vt, "clean_copy", return_value=Path("copy.mp4")) as clean,
        ):
            self.assertEqual(app.run_tasks(*params, scan=True, clean=True), 1)
            self.assertEqual(scan.call_count, 2)
            self.assertEqual(clean.call_count, 2)
            with app.history() as db:
                self.assertEqual(app.pending(db), [])
                self.assertTrue(app.saved(db, "123", 1))
            self.assertEqual(app.run_tasks(*params, scan=True, clean=True), 0)
            self.assertEqual(scan.call_count, 2)
            (self.folder / "a.mp4").unlink()
            self.assertEqual(app.run_tasks(*params, retry_keys=[("123", 1)], clean=True), 0)
            self.assertEqual(clean.call_count, 3)

    def test_cancel_before_processing(self):
        self.stop.set()
        with self.assertRaises(vt.Stopped):
            vt.process_files([Path("file")], self.folder, self.stop, self.emit, True, True)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_clean_copy_is_lossless_and_private(self):
        path = self.folder / "author-123-1.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=size=64x64:duration=1",
                "-metadata:s:v",
                "handler_name=X-Qaptuur muxer",
                "-metadata",
                "title=secret",
                "-metadata",
                "comment=private",
                "-c:v",
                "mpeg4",
                str(path),
            ],
            check=True,
        )
        before = path.read_bytes()
        cleaned = vt.clean_copy(path, self.folder, self.stop)
        self.assertEqual(path.read_bytes(), before)
        self.assertRegex(cleaned.name, r"^video-[0-9a-f]{16}\.mp4$")
        self.assertNotIn(b"X-Qaptuur", cleaned.read_bytes())
        self.assertNotIn("secret", json.dumps(vt.metadata(vt.probe(cleaned, self.stop))))
        self.assertEqual(vt.fingerprint(path, self.stop), vt.fingerprint(cleaned, self.stop))
        with patch.object(vt, "fingerprint", side_effect=[b"one", b"two"]):
            with self.assertRaises(ValueError):
                vt.clean_copy(path, self.folder, self.stop)
        self.assertEqual(len(list(self.folder.glob("*.mp4"))), 2)
