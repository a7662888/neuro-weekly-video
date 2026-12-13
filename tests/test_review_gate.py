import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("preview_select", ROOT / "scripts/select_friday_preview.py")
preview_select = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview_select)


class ApprovalGateTest(unittest.TestCase):
    def test_upload_guard_and_immutable_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory)
            video, captions, text, thumb = [p / f for f in ("a.mp4", "a.srt", "a.md", "a.jpg")]
            for f in (video, captions, thumb):
                f.write_bytes(b"fixture")
            text.write_text("Test title\n\nTest description", encoding="utf-8")
            cmd = [sys.executable, "-X", "utf8", str(ROOT / "scripts/05_upload_youtube.py"),
                   "--mp4", str(video), "--srt", str(captions), "--yt-doc", str(text),
                   "--thumb", str(thumb)]
            env = {k:v for k,v in os.environ.items() if not k.startswith("YOUTUBE_")}
            def invoke(*extra):
                return subprocess.run([*cmd, *extra], env=env, text=True, capture_output=True)
            rejected = invoke()
            self.assertEqual(rejected.returncode, 2)
            self.assertIn("No approval provided", rejected.stderr)
            review = invoke("--dry-run")
            self.assertEqual(review.returncode, 0, review.stderr)
            payload = json.loads(review.stdout)
            code = payload["approval_sha256"]
            self.assertTrue(payload["meta"]["status"]["containsSyntheticMedia"])
            self.assertEqual(len(code), 64)
            for f in (video, captions, text, thumb):
                original = f.read_bytes()
                f.write_bytes(original + b"changed")
                rejected = invoke("--approved-sha256", code)
                self.assertEqual(rejected.returncode, 2)
                self.assertIn("does not match", rejected.stderr)
                f.write_bytes(original)
            for flags in (["--privacy", "private"], ["--is-short"]):
                self.assertIn("does not match", invoke("--approved-sha256", code, *flags).stderr)

    def test_preview_selection_is_current_week_only(self):
        now = datetime.fromisoformat("2026-12-12T20:00:00+08:00")
        older = {"createdAt":"2026-12-04T12:00:00Z","databaseId": 1}
        early = {"createdAt":"2026-12-11T01:00:00Z","databaseId": 2}
        latest = {"createdAt":"2026-12-11T12:00:00Z","databaseId": 3}
        delayed = {"createdAt":"2026-12-11T17:00:00Z","databaseId": 4}
        self.assertEqual(preview_select.select([older, early, latest], now), 3)
        self.assertEqual(preview_select.select([latest, delayed], now), 4)
        with self.assertRaises(ValueError):
            preview_select.select([older, early], now)
        # GitHub schedule delayed ~17 hours: preview starts Saturday 12:54
        # Taipei and the render runs Sunday 12:05 Taipei.
        very_delayed = {"createdAt": "2026-12-12T04:54:00Z", "databaseId": 5}
        sunday = datetime.fromisoformat("2026-12-13T12:05:00+08:00")
        self.assertEqual(preview_select.select([older, very_delayed], sunday), 5)
        # A preview older than 72 hours is stale and must not be reused.
        wednesday = datetime.fromisoformat("2026-12-16T13:00:00+08:00")
        with self.assertRaises(ValueError):
            preview_select.select([very_delayed], wednesday)

    def test_saturday_never_has_youtube_credentials(self):
        workflow = (ROOT / ".github/workflows/weekly-video.yml").read_text(encoding="utf-8")
        runner = (ROOT / "scripts/run_weekly.py").read_text(encoding="utf-8")
        self.assertNotIn("YOUTUBE_", workflow)
        self.assertNotIn("05_upload_youtube", runner)
        self.assertIn("weekly-encrypted-review", workflow)
        self.assertIn("No files were shared or uploaded to YouTube", workflow)


if __name__ == "__main__":
    unittest.main()
