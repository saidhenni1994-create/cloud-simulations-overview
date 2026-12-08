import os
import tempfile
import unittest
from pathlib import Path

from fixtures import generate
from probe import inspect, media_tracks, parse_playlist, report


class PlaylistTests(unittest.TestCase):
    def test_requires_hls_signature_and_local_segments(self):
        for invalid in ("nope", "#EXTM3U\n#EXTINF:2,\nhttps://example.org/segment.ts",
                        "#EXTM3U\nsegment000.ts"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_playlist(invalid)

    def test_ffmpeg_output_has_four_decodable_segments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root)
            segments, vod, _ = parse_playlist((root / "healthy/index.m3u8").read_text())
            self.assertTrue(vod)
            self.assertEqual(len(segments), 4)
            for segment in segments:
                self.assertEqual(media_tracks((root / "healthy" / segment).read_bytes()), ["audio", "video"])
            self.assertEqual(media_tracks((root / "corrupt-segment" / segments[0]).read_bytes()), [])

    def test_rejects_remote_base_and_unknown_scenario(self):
        with self.assertRaises(ValueError):
            inspect("https://example.org", "healthy")
        with self.assertRaises(ValueError):
            inspect("http://127.0.0.1", "other")

    @unittest.skipUnless(os.getenv("STREAMING_LAB_BASE"), "Set STREAMING_LAB_BASE for Docker integration")
    def test_nginx_scenarios_and_cache(self):
        base = os.environ["STREAMING_LAB_BASE"]
        self.assertEqual([row["status"] for row in report(base)],
                         ["healthy", "missing_segment", "invalid_mime", "invalid_media", "stale_live", "http_error"])
        warm = inspect(base, "healthy")
        self.assertEqual(warm["cache"], "BYPASS")
        self.assertEqual(warm["segment_cache"], "HIT")
        self.assertEqual(warm["tracks"], ["audio", "video"])
