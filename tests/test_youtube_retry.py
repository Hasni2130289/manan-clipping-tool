"""Unit tests for YouTube client rotation + transient retries (v0.2.14).

Stdlib unittest only, yt-dlp fully mocked (no network):
    python -m unittest tests.test_youtube_retry -v

Background: 11 Dec 2026 the public video zkCo-DqQsgQ failed in the
live tool as "This video is not available". Reproduced locally:
android client returns "Requested format is not available" for it,
tv_embedded/visionos return full formats. The fix rotates player
clients on transient failures and stops mislabelling public videos
as removed/private.
"""

import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from clipper import download  # noqa: E402

URL = "https://youtu.be/zkCo-DqQsgQ"
ARGS = ["--dump-json", "--no-playlist", "--no-warnings", URL]


def _result(rc, stderr="", stdout=""):
    return subprocess.CompletedProcess(
        args=["yt-dlp"], returncode=rc, stdout=stdout, stderr=stderr
    )


def _clients_used(run_mock):
    clients = []
    for call in run_mock.call_args_list:
        argv = call[0][0]
        for a in argv:
            if a.startswith("youtube:player_client="):
                clients.append(a.split("=", 1)[1])
    return clients


class TestClientRotation(unittest.TestCase):
    def _run(self, side_effect, **kwargs):
        with mock.patch.object(
            download.subprocess, "run", side_effect=side_effect
        ) as run_mock, mock.patch.object(download.time, "sleep") as sleep_mock:
            result = download._run_yt_dlp(
                ARGS, timeout=60, player_client="android", **kwargs
            )
        return result, run_mock, sleep_mock

    def test_format_error_rotates_to_tv_embedded(self):
        result, run_mock, _ = self._run([
            _result(1, "ERROR: [youtube] zkCo-DqQsgQ: Requested format "
                       "is not available. Use --list-formats"),
            _result(0, stdout='{"title": "x"}'),
        ])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(_clients_used(run_mock), ["android", "tv_embedded"])

    def test_bot_check_and_unavailable_rotate_through_clients(self):
        result, run_mock, sleep_mock = self._run([
            _result(1, "Sign in to confirm you're not a bot"),
            _result(1, "ERROR: [youtube] x: Video unavailable"),
            _result(1, "ERROR: Unable to download webpage: HTTP Error 403"),
            _result(0, stdout="{}"),
        ])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            _clients_used(run_mock),
            ["android", "tv_embedded", "visionos", "android_vr"],
        )
        # Backoff between attempts, increasing.
        delays = [c[0][0] for c in sleep_mock.call_args_list]
        self.assertEqual(delays, sorted(delays))
        self.assertEqual(len(delays), 3)

    def test_private_video_not_retried(self):
        result, run_mock, _ = self._run([
            _result(1, "ERROR: [youtube] x: Private video. Sign in if "
                       "you've been granted access"),
        ])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(run_mock.call_count, 1)

    def test_removed_video_not_retried(self):
        result, run_mock, _ = self._run([
            _result(1, "ERROR: [youtube] x: This video has been removed "
                       "by the uploader"),
        ])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(run_mock.call_count, 1)

    def test_exhausts_rotation_then_returns_failure(self):
        fails = [_result(1, "Video unavailable")] * 10
        result, run_mock, _ = self._run(fails)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(run_mock.call_count, download.YOUTUBE_BOT_RETRIES + 1)
        self.assertEqual(
            _clients_used(run_mock), list(download.YOUTUBE_CLIENT_ROTATION)
        )

    def test_section_retries_fewer(self):
        fails = [_result(1, "Video unavailable")] * 10
        result, run_mock, _ = self._run(
            fails, bot_retries=download.YOUTUBE_BOT_RETRIES_SECTION
        )
        self.assertEqual(run_mock.call_count, 3)
        self.assertEqual(
            _clients_used(run_mock), ["android", "tv_embedded", "visionos"]
        )

    def test_timeout_retries_metadata(self):
        timeout = subprocess.TimeoutExpired(cmd="yt-dlp", timeout=60)
        result, run_mock, _ = self._run([timeout, _result(0, stdout="{}")])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(run_mock.call_count, 2)

    def test_security_args_present(self):
        _, run_mock, _ = self._run([_result(0, stdout="{}")])
        argv = run_mock.call_args_list[0][0][0]
        self.assertIn("--no-config", argv)
        self.assertEqual(argv[-2:], ["--", URL])

    def test_non_youtube_single_attempt(self):
        with mock.patch.object(
            download.subprocess, "run",
            return_value=_result(1, "Video unavailable"),
        ) as run_mock, mock.patch.object(download.time, "sleep"):
            download._run_yt_dlp(
                ["--dump-json", "https://www.tiktok.com/@x/video/1"],
                timeout=60, player_client="android",
            )
        self.assertEqual(run_mock.call_count, 1)


class TestFriendlyError(unittest.TestCase):
    def test_unavailable_not_labelled_removed_private(self):
        msg = download._friendly_error(
            "ERROR: [youtube] zkCo-DqQsgQ: Video unavailable", URL
        )
        self.assertNotIn("removed", msg)
        self.assertNotIn("private", msg)
        self.assertIn("try the same link again", msg)

    def test_format_error_honest_message(self):
        msg = download._friendly_error(
            "ERROR: Requested format is not available", URL
        )
        self.assertIn("try the same link again", msg)

    def test_private_and_removed_specific(self):
        self.assertIn(
            "private",
            download._friendly_error("Private video. Sign in", URL),
        )
        self.assertIn(
            "removed",
            download._friendly_error(
                "This video has been removed by the uploader", URL
            ),
        )

    def test_bot_check_message(self):
        msg = download._friendly_error(
            "Sign in to confirm you're not a bot", URL
        )
        self.assertIn("bot check", msg)


class TestTransientDetection(unittest.TestCase):
    def test_transient_markers(self):
        for err in (
            "Video unavailable",
            "Requested format is not available",
            "HTTP Error 429: Too Many Requests",
            "Unable to download webpage: Connection reset by peer",
            "The page needs to be reloaded.",
        ):
            self.assertTrue(
                download._is_transient_youtube_error(err), err
            )

    def test_non_transient_markers(self):
        for err in (
            "Private video",
            "This video has been removed by the uploader",
            "The uploader has not made this video available in your country",
        ):
            self.assertFalse(
                download._is_transient_youtube_error(err), err
            )


if __name__ == "__main__":
    unittest.main()
