import unittest
import x_video_downloader as app


class DownloadTests(unittest.TestCase):
    def test_only(self):
        self.assertEqual(app.parse_link("https://x.com/demo/status/123/video/2?s=20"), ("123", 2))

    def test_batch(self):
        lines = "https://x.com/a/status/1\nhttps://twitter.com/a/status/1/video/2\ninvalid"
        posts, invalid, repeats = app.batch(lines)
        self.assertEqual((list(posts), repeats, invalid[0][0]), (["1"], 1, 3))

    def test_quality(self):
        root = "https://video.twimg.com/"
        media = {"variants": [
            {"url": root + "640x360/a.mp4", "bitrate": 900},
            {"url": root + "1280x720/b.mp4", "bitrate": 100},
            {"url": root + "1280x720/c.mp4", "bitrate": 200},
        ]}
        self.assertEqual(app.best_mp4(media), (root + "1280x720/c.mp4", "1280 × 720"))

    def test_unsupported(self):
        self.assertIsNone(app.best_mp4({"url": "https://example.org/other.mp4"})[0])
