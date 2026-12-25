import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import repair
import runtime_setup as setup


class AutoTests(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.events = []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def emit(self, kind, message):
        self.events.append(message)

    def test_no_download_for_cached_components_and_repair_only(self):
        with (
            patch.object(setup, "ROOT", self.root),
            patch.object(setup, "target", return_value="mac"),
            patch.object(setup, "ensure_ff") as ff,
            patch.object(setup, "ensure_runtime") as runtime,
            patch.object(setup, "download") as fetch,
            patch.object(setup, "WEIGHTS", {"video.jit": ("unused", hashlib.sha256(b"model").hexdigest())}),
        ):
            setup.prepare(self.stop, self.emit, None)
            ff.assert_called_once()
            runtime.assert_not_called()
            (self.root / "video.jit").write_bytes(b"model")
            setup.prepare(self.stop, self.emit, None, True)
            runtime.assert_called_once()
            fetch.assert_not_called()

    def test_reject_invalid_hash(self):
        class Reply(BytesIO):
            headers = {}

            def geturl(self):
                return "https://example.org"

        with patch.object(setup.urllib.request, "urlopen", return_value=Reply(b"data")):
            with self.assertRaises(ValueError):
                setup.download(
                    "https://example.org", "bad", self.root / "stage", "sample", self.stop, self.emit
                )

    def test_cancel_preserves_previous(self):
        self.stop.set()
        dest = self.root / "current"
        dest.write_text("ok")
        with self.assertRaises(setup.Stopped):
            setup.activate(self.root / "new", dest, self.stop)
        self.assertEqual(dest.read_text(), "ok")

    def test_multiple_regions_and_bounds(self):
        self.assertEqual(repair.filters([(1, 2, 4, 5), (8, 9, 23, 24)]).count("delogo="), 2)
        for coords in [[(0, 0, 20, 20)], [(1, 1, 3, 5)], [(1, 2, "5", 6)], [(2, 2, 6, 6)] * 7]:
            with self.assertRaises(ValueError):
                repair.filters(coords)
