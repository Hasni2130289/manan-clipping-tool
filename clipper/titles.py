"""Per-clip auto-titles (v0.2.4).

Every rendered clip gets its own short catchy ENGLISH title (TikTok
style, max 70 chars), derived from that clip's own transcript.

Two tiers, in order:
1. Pollinations text API — free, no key (POST with OpenAI-style
   messages, the documented API the Studio already uses). A short
   prompt asks for ONE title for the clip's transcript. The free tier
   is capped at 100 replies/day per IP and 503s under load, so this
   tier is best-effort.
2. Local fallback — no network, no model, always works: pick the most
   title-like sentence from the transcript (excitement keywords win),
   clean it up and Title Case it.

`generate_title()` never raises and never returns empty: on ANY error
it falls back, and with no usable transcript at all it returns
"Untitled Clip". Title generation must never fail a clip job.
"""

from __future__ import annotations

import json
import re
import urllib.request

from clipper.highlights import EXCITEMENT_KEYWORDS

MAX_TITLE_CHARS = 70
_DEFAULT_TITLE = "Untitled Clip"
_POLLINATIONS_URL = "https://text.pollinations.ai/"
# Transcript budget for the prompt: keeps the GET URL short.
_PROMPT_TRANSCRIPT_CHARS = 1200

_FILLERS = ("um", "uh", "er", "so", "well", "like", "you know", "okay", "ok")
_SMALL_WORDS = {
    "a", "an", "the", "and", "but", "or", "nor", "for", "so", "of",
    "to", "in", "on", "at", "by", "with", "from", "as",
}

_TIMESTAMP_RE = re.compile(r"\[\d{1,2}:\d{2}(?::\d{2})?\]")
_LEADING_TIMESTAMP_RE = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?\s*")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _clean_sentence(sentence: str) -> str:
    """Strip timestamps, leading fillers and stray punctuation."""
    text = _TIMESTAMP_RE.sub("", sentence or "")
    text = _LEADING_TIMESTAMP_RE.sub("", text.strip())
    text = " ".join(text.split())
    # Drop leading filler words ("um", "so", "well", ...) one by one.
    changed = True
    while changed:
        changed = False
        lowered = text.lower()
        for filler in _FILLERS:
            if lowered.startswith(filler + " ") or lowered.startswith(filler + ","):
                text = text[len(filler):].lstrip(" ,").strip()
                lowered = text.lower()
                changed = True
    return text.strip(" \"'“”‘’()[]{}")


def _split_sentences(text: str) -> list[str]:
    return [
        cleaned
        for raw in _SENTENCE_SPLIT_RE.split(text or "")
        for cleaned in [_clean_sentence(raw)]
        if cleaned
    ]


def _title_case(text: str) -> str:
    """Light Title Case: keeps acronyms (GTA) and mixed-case words
    (iPhone) as-is; small words stay lowercase unless first/last."""
    words = text.split()
    out: list[str] = []
    for i, word in enumerate(words):
        if word.isupper() and len(word) > 1:
            out.append(word)  # acronym: GTA, USA
        elif any(ch.isupper() for ch in word[1:]):
            out.append(word)  # mixed case: iPhone, McDonald
        elif word.lower() in _SMALL_WORDS and 0 < i < len(words) - 1:
            out.append(word.lower())
        else:
            out.append(word[:1].upper() + word[1:])
    return " ".join(out)


def _truncate(text: str, limit: int = MAX_TITLE_CHARS) -> str:
    """Cut to `limit` chars at a word boundary, with an ellipsis."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return (cut or text[:limit]).rstrip(" ,;:") + "…"


def _score_sentence(sentence: str) -> float:
    lowered = sentence.lower()
    score = 0.0
    score += 3.0 * sum(lowered.count(kw) for kw in EXCITEMENT_KEYWORDS)
    words = sentence.split()
    if 4 <= len(words) <= 12:
        score += 1.0
    elif len(words) < 3 or len(words) > 20:
        score -= 2.0
    if sentence.endswith(("!", "?")):
        score += 1.0
    if lowered.startswith(_FILLERS):
        score -= 1.0
    return score


def _local_title(text: str) -> str:
    """Best-effort title from the transcript alone. Never empty."""
    sentences = _split_sentences(text or "")
    if not sentences:
        return _DEFAULT_TITLE
    best = max(sentences, key=_score_sentence)
    return _truncate(_title_case(best))


def _clean_model_title(raw: str) -> str | None:
    """Validate + normalise one line of model output, or None."""
    stripped = (raw or "").strip()
    if not stripped:
        return None
    line = stripped.splitlines()[0].strip()
    line = re.sub(r"^(title|heading)\s*:\s*", "", line, flags=re.IGNORECASE)
    line = line.strip(" `\"'“”‘’").strip()
    if not line or line.startswith("<") or len(line) > 200:
        return None
    if line.lower().startswith(("error", "sorry", "i can't", "i cannot")):
        return None
    return _truncate(_title_case(line))


def _pollinations_title(text: str) -> str | None:
    """One title from the free Pollinations text API, or None.

    POST with OpenAI-style messages to https://text.pollinations.ai/
    (the documented API; the Studio uses the same call). No key. Two
    attempts: 15 s, then a shorter 10 s retry. The free tier is capped
    at 100 replies/day per IP and 503s under load — any failure
    (timeout, HTTP error, empty/garbled reply) returns None and the
    caller falls back to the local title.
    """
    payload = json.dumps({
        "messages": [
            {
                "role": "user",
                "content": (
                    "Write ONE short catchy English video title (max 8 words) "
                    "for this short video clip. Reply with ONLY the title, "
                    "no quotes, no explanation.\n\nTranscript:\n"
                    + text[:_PROMPT_TRANSCRIPT_CHARS]
                ),
            }
        ],
    }).encode("utf-8")
    for timeout in (15, 10):
        try:
            request = urllib.request.Request(
                _POLLINATIONS_URL,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "text/plain",
                    "User-Agent": "MananClippingTool",
                },
            )
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                if resp.status != 200:
                    continue
                raw = resp.read().decode("utf-8", "replace")
            title = _clean_model_title(raw)
            if title:
                return title
        except Exception:
            continue
    return None


def generate_title(text: str | None) -> str:
    """Short catchy English title for one clip's transcript.

    Pollinations first (best titles), local fallback on any failure.
    Never raises, never returns empty.
    """
    try:
        cleaned = (text or "").strip()
        if cleaned:
            model_title = _pollinations_title(cleaned)
            if model_title:
                return model_title
        return _local_title(cleaned)
    except Exception:
        try:
            return _local_title(text or "")
        except Exception:
            return _DEFAULT_TITLE
