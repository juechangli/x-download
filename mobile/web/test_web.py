"""Offline checks with a temporary database and simulated upstream responses."""

import importlib.util
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import generate_password_hash


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = tempfile.TemporaryDirectory()
        cls.addClassCleanup(data.cleanup)
        cls.password = secrets.token_urlsafe(24)
        cls.origin = "https://example.invalid"
        with patch.dict(os.environ, XV_DATA=data.name, XV_ORIGIN=cls.origin,
                        XV_PASSWORD_HASH=generate_password_hash(cls.password),
                        XV_SECRET=secrets.token_urlsafe(48)):
            spec = importlib.util.spec_from_file_location(
                "test_server", Path(__file__).with_name("server.py")
            )
            cls.server = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.server)
        cls.server.app.testing = True

    def setUp(self):
        self.client = self.server.app.test_client()

    def post(self, route, **payload):
        return self.client.post("/xvideo/api/" + route, json=payload,
                                base_url=self.origin,
                                headers={"X-XV": "1", "Origin": self.origin})

    def login(self):
        self.assertEqual(self.post("login", password=self.password).status_code, 200)

    def history(self):
        return self.client.get("/xvideo/api/history", base_url=self.origin)

    def test_pages(self):
        for path in ("", "harmony/", "static/app.js", "static/fflate.js",
                     "static/style.css", "static/icon.svg"):
            with self.client.get("/xvideo/" + path) as response:
                self.assertEqual(response.status_code, 200, path)

    def test_session_and_retry(self):
        self.assertEqual(self.history().status_code, 401)
        self.login()
        item = dict(post="123", n=2)
        self.assertEqual(self.post("record", **item, state="failed").status_code, 200)
        self.assertEqual(self.history().json["items"][0]["state"], "failed")
        saved = self.post("record", **item, state="saved", name="sample.mp4", size=42)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual([v["state"] for v in self.history().json["items"]], ["saved"])
        self.assertEqual(self.post("logout").status_code, 200)
        self.assertEqual(self.history().status_code, 401)

    def test_resolve_and_relay(self):
        self.login()
        video = "https://video.twimg.com/demo/1920x1080/a.mp4"
        media = [{"type": "video", "url": "https://video.twimg.com/demo/640x360/a.mp4",
                  "variants": [{"url": video}]}, {"type": "video", "url": video}]
        with patch.object(self.server.requests, "get") as get:
            upstream = get.return_value
            upstream.__enter__.return_value = upstream
            upstream.status_code = 200
            upstream.json.return_value = {"tweet": {"id": "123", "media": {"all": media}}}
            items = self.post("resolve", post="123").json["items"]
            self.assertEqual([v["n"] for v in items], [1, 2])
            self.assertEqual(items[0]["url"], video)
            upstream.headers = {"Content-Type": "video/mp4"}
            upstream.iter_content.return_value = [b"sample"]
            with self.post("relay", ticket=items[0]["ticket"]) as response:
                self.assertEqual(response.data, b"sample")
            self.assertEqual(get.call_args.args[0], video)


if __name__ == "__main__":
    unittest.main()
