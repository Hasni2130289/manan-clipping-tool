"""Unit tests for per-clip auto-titles (v0.2.4).

Stdlib unittest only — no pytest needed:
    python -m unittest tests.test_titles -v
or directly:
    python tests/test_titles.py

Covers the local fallback (keyword sentence, empty transcript, long
transcript truncation, non-English transcript), the Pollinations tier
with a mocked HTTP layer, and one real Pollinations call (skipped
gracefully if the free service is unreachable from this machine).
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from clipper import titles  # noqa: E402


class TestLocalFallback(unittest.TestCase):
    def setUp(self):
        # Local-fallback tests must not touch the network.
        patcher = mock.patch.object(
            titles, "_pollinations_title", return_value=None
        )
        self.addCleanup(patcher.stop)
        patcher.start()

    def test_keyword_sentence_is_picked(self):
        text = (
            "We drove to the store that morning. "
            "That was insane, I have never seen anything like it! "
            "Then we went home and had lunch."
        )
        title = titles.generate_title(text)
        self.assertIn("Insane", title)
        self.assertLessEqual(len(title), titles.MAX_TITLE_CHARS)

    def test_no_keywords_first_substantive_sentence(self):
        text = "The meeting started at nine. We discussed the budget for an hour."
        title = titles.generate_title(text)
        self.assertTrue(title.startswith("The Meeting Started"))
        self.assertLessEqual(len(title), titles.MAX_TITLE_CHARS)

    def test_empty_transcript(self):
        self.assertEqual(titles.generate_title(""), "Untitled Clip")
        self.assertEqual(titles.generate_title("   "), "Untitled Clip")

    def test_none_input(self):
        self.assertEqual(titles.generate_title(None), "Untitled Clip")

    def test_long_transcript_truncated_to_70_chars(self):
        sentence = (
            "This is a very long sentence that keeps going and going with "
            "many many words about the most incredible thing that happened "
            "today in the game and nobody believed it at first."
        )
        title = titles.generate_title(sentence + " " + sentence)
        self.assertLessEqual(len(title), titles.MAX_TITLE_CHARS)
        self.assertTrue(title.endswith("…"))

    def test_non_english_transcript_still_sane(self):
        text = (
            "Yeh video bahut zabardast hai, aap ko dekh kar maza aayega. "
            "Aaj hum ne ek naya tareeqa try kiya aur woh kaam kar gaya."
        )
        title = titles.generate_title(text)
        self.assertTrue(title)
        self.assertLessEqual(len(title), titles.MAX_TITLE_CHARS)

    def test_acronyms_and_mixed_case_preserved(self):
        text = "We played GTA all night. The iPhone footage looked great."
        title = titles.generate_title(text)
        self.assertIn("GTA", title)

    def test_never_raises(self):
        for bad in ("", None, "   ", "!!!", "a"):
            self.assertIsInstance(titles.generate_title(bad), str)
            self.assertTrue(titles.generate_title(bad))


class TestPollinationsTier(unittest.TestCase):
    def _mock_response(self, body, status=200):
        response = mock.MagicMock()
        response.status = status
        response.read.return_value = body.encode("utf-8")
        cm = mock.MagicMock()
        cm.__enter__.return_value = response
        cm.__exit__.return_value = False
        return cm

    def test_mocked_success_returns_model_title(self):
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["request"] = request
            return self._mock_response("Insane Comeback Win!")

        with mock.patch.object(
            titles.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            self.assertEqual(
                titles.generate_title("we were losing then he scored"),
                "Insane Comeback Win!",
            )
        # The tier-(a) call is a POST with an OpenAI-style messages body.
        request = captured["request"]
        self.assertEqual(request.get_method(), "POST")
        import json

        body = json.loads(request.data.decode("utf-8"))
        self.assertIn("messages", body)
        self.assertIn("we were losing", body["messages"][0]["content"])

    def test_mocked_title_prefix_and_quotes_cleaned(self):
        with mock.patch.object(
            titles.urllib.request, "urlopen",
            return_value=self._mock_response('Title: "The Impossible Heist"'),
        ):
            self.assertEqual(
                titles.generate_title("he stole the car in broad daylight"),
                "The Impossible Heist",
            )

    def test_mocked_http_error_falls_back_to_local(self):
        import urllib.error

        with mock.patch.object(
            titles.urllib.request, "urlopen",
            side_effect=urllib.error.URLError("boom"),
        ):
            title = titles.generate_title(
                "We drove to the store. That was insane, I have never seen it!"
            )
            self.assertIn("Insane", title)

    def test_mocked_empty_reply_falls_back_to_local(self):
        with mock.patch.object(
            titles.urllib.request, "urlopen",
            return_value=self._mock_response("   "),
        ):
            title = titles.generate_title(
                "The meeting started at nine. We discussed the budget."
            )
            self.assertTrue(title.startswith("The Meeting Started"))


class TestRealPollinations(unittest.TestCase):
    def test_one_real_call(self):
        """One live call to the free API. Skipped (not failed) when the
        service is unreachable — the local fallback covers that case."""
        import urllib.error

        try:
            result = titles._pollinations_title(
                "He jumped the ramp at full speed and landed it perfectly "
                "while the crowd went wild."
            )
        except Exception as exc:  # noqa: BLE001 - network is best-effort
            raise unittest.SkipTest(f"Pollinations unreachable: {exc}")
        if result is None:
            raise unittest.SkipTest("Pollinations returned nothing usable")
        self.assertIsInstance(result, str)
        self.assertTrue(result)
        self.assertLessEqual(len(result), titles.MAX_TITLE_CHARS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
