"""Tests for TikTok clipping (v0.2.5).

Bug 1: the Clipping tab rejected TikTok links — validate_url only
allowed YouTube/Facebook hosts. validate_url must now accept TikTok
hosts (tiktok.com, www/m/vt/vm) and still reject Instagram and garbage
for the clipper (Instagram stays downloader-only).

Bug 2: a video downloaded in the Video Downloader tab never appeared
under "Previous videos" — POST /api/download only wrote to the
in-memory downloads dict, while Previous videos renders GET /api/jobs.
A single clip-eligible download must now also register a clipping job
(and start its pipeline), so it appears in GET /api/jobs; playlist
(zips) and Instagram downloads must not.

The download itself is mocked (no yt-dlp, no network): the mock writes
a real small file into the download dir so the endpoint's stat/zip code
runs for real.

Needs fastapi + httpx (TestClient). Run inside the test venv:
    ~/workspace/clipping-tool-test-venv/bin/python -m unittest tests.test_tiktok_clipping -v
Skips cleanly when fastapi is not installed. Uses throwaway JOB_DIR /
DOWNLOADS_DIR so no real job or download on disk is ever touched.
"""

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMP_JOBS = tempfile.mkdtemp(prefix="clip-test-jobs-")
_TMP_DOWNLOADS = tempfile.mkdtemp(prefix="clip-test-downloads-")
os.environ["JOB_DIR"] = _TMP_JOBS
os.environ["DOWNLOADS_DIR"] = _TMP_DOWNLOADS

try:
    import server
    from clipper.download import validate_download_url, validate_url
    from fastapi.testclient import TestClient
    _FASTAPI = True
except ImportError:
    _FASTAPI = False

TIKTOK_URL = "https://www.tiktok.com/@gta.edge.hub/video/7711996865113296150"


def _fake_download_files(url, out_dir, *args, **kwargs):
    """Stand-in for download_files: writes one real small file."""
    os.makedirs(out_dir, exist_ok=True)
    path = Path(out_dir) / "Wait for the drift.mp4"
    path.write_bytes(b"fake-video-bytes")
    return [str(path)], "Wait for the drift"


def _fake_download_playlist(url, out_dir, *args, **kwargs):
    """Stand-in for a 2-video playlist download."""
    os.makedirs(out_dir, exist_ok=True)
    files = []
    for name in ("Video one.mp4", "Video two.mp4"):
        path = Path(out_dir) / name
        path.write_bytes(b"fake-video-bytes")
        files.append(str(path))
    return files, "A playlist"


@unittest.skipUnless(_FASTAPI, "fastapi not installed")
class TestTikTokUrlValidation(unittest.TestCase):
    def test_validate_url_accepts_tiktok_forms(self):
        for url in (
            "https://www.tiktok.com/@gta.edge.hub/video/7711996865113296150",
            "https://tiktok.com/@user/video/1234567890123456789",
            "https://m.tiktok.com/@user/video/1234567890123456789",
            "https://vm.tiktok.com/AbCdEfGh/",
            "https://vt.tiktok.com/AbCdEfGh/",
        ):
            self.assertEqual(validate_url(url), url)

    def test_validate_url_still_accepts_youtube_facebook(self):
        self.assertEqual(
            validate_url("https://www.youtube.com/watch?v=VQRLujxTm3c"),
            "https://www.youtube.com/watch?v=VQRLujxTm3c",
        )
        self.assertEqual(
            validate_url("https://youtu.be/VQRLujxTm3c"),
            "https://youtu.be/VQRLujxTm3c",
        )
        self.assertEqual(
            validate_url("https://www.facebook.com/watch?v=123"),
            "https://www.facebook.com/watch?v=123",
        )

    def test_validate_url_still_rejects_non_clipper_hosts(self):
        for bad in (
            "https://example.com/video/123",
            "https://www.instagram.com/reel/AbCdEfGh/",
            "https://tiktok.com/",
            "not a url",
            "ftp://www.tiktok.com/@user/video/123",
            "",
        ):
            with self.assertRaises(ValueError, msg=bad):
                validate_url(bad)

    def test_validate_download_url_still_accepts_instagram(self):
        self.assertEqual(
            validate_download_url("https://www.instagram.com/reel/AbCdEfGh/"),
            "https://www.instagram.com/reel/AbCdEfGh/",
        )


@unittest.skipUnless(_FASTAPI, "fastapi not installed")
class TestDownloadRegistersClipJob(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)
        self.token = server._issue_token()
        self.owner = hashlib.sha256(self.token.encode("utf-8")).hexdigest()[:32]
        self.auth = {"Authorization": f"Bearer {self.token}"}
        # Point the server at throwaway dirs even when another test
        # module imported it first (env vars only apply at import).
        self._orig_job_dir = server.JOB_DIR
        self._orig_downloads_dir = server.DOWNLOADS_DIR
        server.JOB_DIR = Path(_TMP_JOBS)
        server.DOWNLOADS_DIR = Path(_TMP_DOWNLOADS)
        self._created_job_ids = []
        self._created_download_ids = []

    def tearDown(self):
        for job_id in self._created_job_ids:
            server.jobs.pop(job_id, None)
            # server.JOB_DIR is still the patched temp dir here (it is
            # restored below), so this removes the job files this test
            # wrote — wherever the module under test pointed it.
            shutil.rmtree(Path(server.JOB_DIR) / job_id, ignore_errors=True)
        for download_id in self._created_download_ids:
            server._delete_download(download_id)
        server.JOB_DIR = self._orig_job_dir
        server.DOWNLOADS_DIR = self._orig_downloads_dir
        # Restore the heavy slot: the mocked pipeline never releases it.
        if not server._HEAVY_JOB_SEMAPHORE.acquire(blocking=False):
            server._HEAVY_JOB_SEMAPHORE.release()
        else:
            server._HEAVY_JOB_SEMAPHORE.release()

    def _post_download(self, url, fake_download):
        """POST /api/download with download_files + pipeline mocked."""
        pipeline_calls = []
        def _fake_pipeline(job_id):
            pipeline_calls.append(job_id)
            # The real pipeline's finally releases the heavy slot.
            server._HEAVY_JOB_SEMAPHORE.release()
        with mock.patch("server.download_files", side_effect=fake_download), \
                mock.patch("server._run_pipeline_guarded", side_effect=_fake_pipeline):
            resp = self.client.post(
                "/api/download",
                json={"url": url, "limit": 0, "quality": "best", "max_size_mb": None},
                headers=self.auth,
            )
        return resp, pipeline_calls

    def test_tiktok_download_registers_clip_job(self):
        resp, pipeline_calls = self._post_download(TIKTOK_URL, _fake_download_files)
        self.assertEqual(resp.status_code, 201, resp.text)
        data = resp.json()
        job_id = data.get("job_id")
        self.assertTrue(job_id, "download response must carry job_id")
        self._created_job_ids.append(job_id)
        self._created_download_ids.append(data["id"])
        self.assertEqual(pipeline_calls, [job_id])
        # The video now appears under Previous videos (GET /api/jobs).
        jobs = self.client.get("/api/jobs", headers=self.auth).json()
        mine = [j for j in jobs if j["id"] == job_id]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["url"], TIKTOK_URL)
        self.assertEqual(mine[0]["title"], "Wait for the drift")
        self.assertEqual(mine[0]["status"], "queued")

    def test_instagram_download_registers_no_job(self):
        resp, pipeline_calls = self._post_download(
            "https://www.instagram.com/reel/AbCdEfGh/", _fake_download_files
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        self.assertIsNone(resp.json().get("job_id"))
        self._created_download_ids.append(resp.json()["id"])
        self.assertEqual(pipeline_calls, [])
        jobs = self.client.get("/api/jobs", headers=self.auth).json()
        self.assertEqual(
            [j for j in jobs if j.get("url") == "https://www.instagram.com/reel/AbCdEfGh/"],
            [],
        )

    def test_playlist_download_registers_no_job(self):
        resp, pipeline_calls = self._post_download(
            "https://www.youtube.com/playlist?list=PL123",
            _fake_download_playlist,
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        self.assertEqual(resp.json()["items"], 2)
        self.assertIsNone(resp.json().get("job_id"))
        self._created_download_ids.append(resp.json()["id"])
        self.assertEqual(pipeline_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
