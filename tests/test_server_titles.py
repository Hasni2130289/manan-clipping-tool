"""Server-level smoke tests for per-clip auto-titles (v0.2.4).

Needs fastapi + httpx (TestClient). Run inside the test venv:
    ~/workspace/clipping-tool-test-venv/bin/python -m unittest tests.test_server_titles -v
Skips cleanly when fastapi is not installed. Uses a throwaway JOB_DIR
so no real job on disk is ever touched.
"""

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMP_JOBS = tempfile.mkdtemp(prefix="clip-test-jobs-")
os.environ["JOB_DIR"] = _TMP_JOBS

try:
    import server
    from fastapi.testclient import TestClient
    _FASTAPI = True
except ImportError:
    _FASTAPI = False


@unittest.skipUnless(_FASTAPI, "fastapi not installed")
class TestServerTitles(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)
        self.token = server._issue_token()
        self.owner = hashlib.sha256(self.token.encode("utf-8")).hexdigest()[:32]
        self.auth = {"Authorization": f"Bearer {self.token}"}

    def test_health_reports_version(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["version"], server.VERSION)
        self.assertEqual(resp.json()["status"], "ok")

    def test_title_for_clip_uses_clip_window(self):
        job = {
            "transcript": [
                {"start": 0.0, "end": 5.0, "text": "We drove to the store."},
                {"start": 6.0, "end": 12.0, "text": "That was insane, I have never seen it!"},
                {"start": 20.0, "end": 25.0, "text": "Then we went home."},
            ]
        }
        # Force the local tier so the test never touches the network.
        with mock.patch("clipper.titles._pollinations_title", return_value=None):
            title = server._title_for_clip(job, 5.0, 15.0)
        self.assertIn("Insane", title)

    def test_title_for_clip_empty_transcript(self):
        self.assertEqual(server._title_for_clip({"transcript": []}, 0.0, 30.0), "Untitled Clip")

    def test_job_detail_includes_title(self):
        job = {
            "id": "t1", "url": "https://example.com/v", "title": "V",
            "status": "done", "progress": 100, "message": "",
            "created_at": "2026-11-30T00:00:00",
            "transcript": [], "highlights": [],
            "clips": [{"id": "c1", "title": "Insane Comeback Win!", "hook_text": "x"}],
        }
        detail = server._job_detail(job)
        self.assertEqual(detail["clips"][0]["title"], "Insane Comeback Win!")

    def test_history_lists_title(self):
        job_id = "hist1"
        clip_id = "clip1"
        clip_dir = Path(server.JOB_DIR) / job_id / "clips"
        clip_dir.mkdir(parents=True, exist_ok=True)
        (clip_dir / f"{clip_id}.mp4").write_bytes(b"fake")
        server.jobs[job_id] = {
            "id": job_id, "url": "https://example.com/v", "title": "V",
            "owner": self.owner, "status": "done",
            "clips": [{
                "id": clip_id, "start": 0.0, "end": 30.0,
                "hook_text": "h", "title": "Insane Comeback Win!",
                "cta_text": "", "captions": True, "theme": "", "background": "",
                "filename": f"{clip_id}.mp4", "size": 4, "duration": 30.0,
                "created_at": "2026-11-30T00:00:00",
            }],
        }
        try:
            resp = self.client.get("/api/clips", headers=self.auth)
            self.assertEqual(resp.status_code, 200)
            rows = [r for r in resp.json() if r["id"] == clip_id]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "Insane Comeback Win!")
        finally:
            server.jobs.pop(job_id, None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
