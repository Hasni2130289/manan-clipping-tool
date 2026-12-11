"""URL validation, metadata fetching and video download via yt-dlp.

The clipper accepts YouTube, TikTok and Facebook hosts. The Video
Downloader accepts those PLUS Instagram (see DOWNLOAD_ALLOWED_HOSTS).
All yt-dlp failures are translated into short, human-readable messages
— tracebacks are never surfaced to API callers.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from urllib.parse import urlparse

ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vt.tiktok.com",
    "vm.tiktok.com",
    "facebook.com",
    "www.facebook.com",
    "fb.watch",
    "www.fb.watch",
}

# The Video Downloader accepts the same hosts as the clipper PLUS
# Instagram (the Termux Manan Downloader's menu is TikTok / Facebook
# / YouTube Shorts; Instagram was added as a fourth platform). The
# clipper's ALLOWED_HOSTS is intentionally Instagram-free — Instagram
# links are downloader-only, because clipping Instagram links is not
# part of the clipper's job flow.
DOWNLOAD_ALLOWED_HOSTS = ALLOWED_HOSTS | {
    "instagram.com",
    "www.instagram.com",
}

# At most this many playlist items per download. Free-tier disks are
# small and ephemeral — a whole channel/playlist must not fill them.
MAX_PLAYLIST_ITEMS = 10

# Video extensions a completed yt-dlp download can have (we merge to
# mp4, but keep the others as a safety net when a merge is unavailable).
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}

# yt-dlp format: 1080p-or-below mp4 video + m4a audio, with fallbacks.
FORMAT_SELECTOR = (
    "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]"
    "/bestvideo[height<=1080]+bestaudio"
    "/best[height<=1080]/best"
)

# Downloader quality choices (dropdown value -> max video height).
# "best" is the same as the default FORMAT_SELECTOR above: best quality
# up to 1080p.
QUALITY_HEIGHTS = {"best": 1080, "1080": 1080, "720": 720, "480": 480, "360": 360}

# YouTube player client: "android" again.
# History:
# * 25 Nov 2026 (yt-dlp 2026.11.23, datacenter IP): android-only
#   passed 4/4 — metadata + a full 270 s download — while every other
#   combination failed (see the old notes below). So android was pinned.
# * 8 Dec 2026 (yt-dlp 2026.12.6, same Railway IP): android is now
#   bot-checked on EVERY attempt (verified live: fetch_metadata fails
#   with "YouTube blocked this request (bot check)" after all retries).
# * 8 Dec 2026, v0.2.8: switched to yt-dlp's default set
#   (tv_samsung + visionos) — ALSO bot-checked on every attempt
#   (verified live twice: user's video 1IkKph7ryFE at 03:42:05 and
#   test video hRGzfqYAgbo at 03:43:16, both Error at 10%).
# * 8 Dec 2026, v0.2.9: tried "ios" — WRONG client. iOS returns
#   "Requested format is not available" even for public videos
#   (verified 8 Dec from this VM: ios fails on hRGzfqYAgbo, android
#   returns full metadata for the same video). The friendly-error
#   mapping then mislabelled it "video not available" because the
#   phrase contains "not available" — the user was right, the videos
#   ARE available; the tool's client was broken. v0.2.11 also fixes
#   that mapping order (format errors are checked before the generic
#   "not available" check).
# * 8 Dec 2026, v0.2.10: YTDLP_PROXY env var added; user's HTTP proxy
#   set in Railway. NOTE: the proxy timed out from this VM (unreachable
#   here — may be IP-restricted or dead); whether it works from Railway
#   is still unproven. android + proxy is the combination to test now:
#   if it works, the proxy is fine; a proxy error means the proxy is
#   dead from Railway too.
# The old android-only notes, kept for the record:
#   * "android,ios,tv_embedded" + player_skip=webpage (the 0.2.1 fix):
#     FAILED — the live tool hit the bot check on Railway with it, and
#     the tool's own fetch_metadata failed with it locally too.
#   * player_skip=webpage on its own: FAILED even with android alone.
#     Skipping the webpage client breaks the android path — the webpage
#     download is what establishes the session (visitor data) that the
#     API calls then ride on. The 0.2.1 assumption was backwards.
#   * web client, with or without a bgutil PO token (bgutil-ytdlp-pot-
#     provider 2.0.2 + its token server on :4416): FAILED from a
#     datacenter IP, and adding web to the client list poisoned the
#     android path too. So no token server is needed or used — the
#     Dockerfile stays Node-free.
# The flags are ignored by non-YouTube extractors, so every call passes
# them.
YOUTUBE_PLAYER_CLIENTS = "android"

# Client rotation (11 Dec 2026): android alone is no longer enough.
# Verified that day from this VM with yt-dlp 2026.12.6: the public
# videos zkCo-DqQsgQ and hRGzfqYAgbo fail on android with
# "Requested format is not available" (android returns no usable
# formats for them), while tv_embedded and visionos return full
# formats (1080p video + audio) for the same videos, and android_vr
# returns a small format set. On Railway + the rotating proxy the
# same failure surfaced to the user as "This video is not
# available" for a public video. So a failed YouTube attempt now
# rotates to the next player client instead of repeating the same
# broken one: android first (best track record through the proxy),
# then tv_embedded / visionos / android_vr, then android and
# tv_embedded again (a fresh proxy egress IP on the repeat).
YOUTUBE_CLIENT_ROTATION = (
    "android",
    "tv_embedded",
    "visionos",
    "android_vr",
    "android",
    "tv_embedded",
)

# A YouTube call that fails transiently (bot check, "Video
# unavailable" from a distrusted proxy IP, no formats from that
# client, 403/429/5xx, network/proxy hiccup) is retried this many
# extra times, rotating client each attempt with backoff between
# attempts. 5 retries = 6 attempts covering the full rotation.
YOUTUBE_BOT_RETRIES = 5
YOUTUBE_RETRY_DELAYS_S = (3, 6, 12, 20, 30)
YOUTUBE_BOT_RETRY_DELAY_S = 10  # legacy name; delays now per-attempt

# Section downloads (the render path) get fewer retries (3 attempts:
# android, tv_embedded, visionos): a section is one of up to 4
# yt-dlp calls per render already, and each retry is a sleep + a
# fresh attempt holding the single heavy-job slot.
YOUTUBE_BOT_RETRIES_SECTION = 2


def format_selector(quality: str = "best", max_size_mb: float | None = None) -> str:
    """Build a yt-dlp format selector for a quality + optional size cap.

    `quality` is one of "best" / "1080" / "720" / "480" / "360" (max
    video height). `max_size_mb` caps each format's filesize
    (`[filesize<50M]`); if no format fits the cap, yt-dlp fails with
    "Requested format is not available" and the caller turns that into
    a clear "no format fits" message. Unknown quality values fall back
    to "best".

    The bare `/best` last resort is kept ONLY for an unconstrained
    "best" request (the historical behaviour — e.g. a 4K-only video
    still downloads). Whenever a quality or size cap is requested the
    cap must be real, so no uncapped fallback is appended: a cap that
    nothing satisfies must fail loudly instead of silently returning
    a file that ignores the cap.
    """
    height = QUALITY_HEIGHTS.get((quality or "best").strip().lower(), 1080)
    size_pred = f"[filesize<{max_size_mb:g}M]" if max_size_mb else ""
    selector = (
        f"bestvideo[height<={height}]{size_pred}[ext=mp4]+bestaudio{size_pred}[ext=m4a]"
        f"/bestvideo[height<={height}]{size_pred}+bestaudio{size_pred}"
        f"/best[height<={height}]{size_pred}"
    )
    if (quality or "best").strip().lower() == "best" and not max_size_mb:
        selector += "/best"
    return selector


def _validate_host_url(url: str, allowed_hosts: set, message: str) -> str:
    """Strict shared URL check (11 Dec 2026 security hardening).

    Hostname comes from urlparse().hostname (userinfo-safe, so
    https://youtube.com@evil.example/ is rejected), embedded
    credentials and non-standard ports are refused, and the URL is
    length-capped. Only allowlisted platform hosts pass, so the
    downloader can never be pointed at localhost / private /
    cloud-metadata addresses (SSRF) or file:// style schemes."""
    if not url or not isinstance(url, str):
        raise ValueError("Please provide a video URL.")
    url = url.strip()
    if not url:
        raise ValueError("Please provide a video URL.")
    if len(url) > 2048:
        raise ValueError("That link is too long.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("URL must start with http:// or https://.")
    if parsed.username or parsed.password:
        raise ValueError("That link is not a supported video URL.")
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("That link is not a supported video URL.")
    if port not in (None, 80, 443):
        raise ValueError("That link is not a supported video URL.")
    host = (parsed.hostname or "").lower()
    if host not in allowed_hosts:
        raise ValueError(message)
    if not parsed.path or parsed.path in ("/",):
        raise ValueError("That link does not point to a video.")
    return url


def validate_url(url: str) -> str:
    """Validate a source URL. Returns the stripped URL.

    Raises ValueError with a clear reason for anything invalid or blocked.
    """
    return _validate_host_url(
        url,
        ALLOWED_HOSTS,
        "Only YouTube, TikTok and Facebook video links are supported "
        "(youtube.com, youtu.be, tiktok.com, facebook.com, fb.watch).",
    )


def _friendly_error(stderr: str, url: str) -> str:
    """Map yt-dlp stderr to a short human-readable message."""
    text = (stderr or "").lower()
    if _is_bot_check(stderr) or "sign in to confirm" in text:
        return (
            "YouTube blocked this attempt (bot check on the server). "
            "Please try the same link again in a few minutes — it "
            "often works on a later attempt."
        )
    if ("available in your country" in text or "blocked in your country" in text
            or "geo-block" in text or "geo-restricted" in text
            or "geo restricted" in text):
        # e.g. "[youtube] <id>: The uploader has not made this video
        # available in your country" — the video is geo-blocked for the
        # country the server runs in. Must come before the generic
        # "not available" check below, which would hide the real cause.
        return "This video isn't available in the server's country — try a different link."
    if "instagram" in url.lower() and ("login" in text or "log in" in text
            or "sign in" in text or "cookies" in text or "private" in text):
        # Instagram only works for public posts/reels; anything that
        # needs an account (or is private) fails in yt-dlp with a
        # login/cookies error. Say so plainly instead of the generic
        # "needs login" message.
        return "This Instagram post needs login or is private — only public posts and reels can be downloaded."
    if "tiktok" in url.lower() and ("unsupported url" in text or "unable to" in text):
        return "TikTok blocked this download — TikTok restricts most downloads. Try a different video link."
    # Only genuinely private/removed videos get that label. A bare
    # "Video unavailable" is YouTube's generic answer to a distrusted
    # server/proxy IP and must NOT be reported as removed/private
    # (11 Dec 2026: public video zkCo-DqQsgQ was mislabelled that way).
    if "private video" in text or "this video is private" in text:
        return "This video is private."
    if ("video has been removed" in text or "removed by the uploader" in text
            or "account associated with this video has been terminated" in text):
        return "This video has been removed."
    if "age" in text and ("confirm" in text or "restricted" in text):
        return "This video is age-restricted and needs login."
    if "login" in text or "log in" in text or "cookies" in text or "sign in" in text:
        return "This video needs login or is private."
    # NOTE: format errors MUST come before the generic "not
    # available" check — "Requested format is not available"
    # contains "not available" and happens for public videos when a
    # player client returns no formats (android, 11 Dec 2026). By
    # the time this message is shown, client rotation is exhausted.
    if "no video formats" in text or "requested format" in text:
        return (
            "YouTube did not give a downloadable format for this "
            "video on this attempt. Please try the same link again "
            "in a few minutes."
        )
    if "unsupported url" in text:
        return "That link is not a supported video URL."
    if "video unavailable" in text or "not available" in text or "unavailable" in text:
        return (
            "YouTube blocked this attempt (the video shows as "
            "unavailable from the server, even if it is public). "
            "Please try the same link again in a few minutes."
        )
    if "timed out" in text or "timeout" in text or "connection" in text:
        return "The connection to the platform failed. Please try again."
    if "404" in text:
        return "That video was not found (404)."
    if "403" in text or "429" in text:
        return (
            "The platform blocked this attempt (403/429). Please "
            "try the same link again in a few minutes."
        )
    # Fall back to the last non-empty stderr line, trimmed, without leaking
    # a traceback or a stack of internal detail.
    # Generic fallback only — raw yt-dlp stderr is never returned to
    # the client (it can echo internal detail / proxy credentials);
    # the scrubbed tail is already in the server logs.
    return "Could not download this video. Please check the link and try again."


def _yt_dlp_cmd() -> list[str]:
    """Resolve the yt-dlp command to run.

    Prefer a `yt-dlp` binary on PATH; if there is none (e.g. the server
    was started without .venv/bin on PATH), fall back to running the
    installed yt_dlp package with the current Python interpreter.
    """
    binary = shutil.which("yt-dlp")
    if binary:
        return [binary]
    return [sys.executable, "-m", "yt_dlp"]


def _is_bot_check(stderr: str) -> bool:
    """True when yt-dlp stderr says YouTube challenged the request as a
    bot. Kept deliberately strict ("not a bot", "bot check") — a loose
    "bot" substring would also match words like "both"."""
    text = (stderr or "").lower()
    return (
        "not a bot" in text
        or "bot check" in text
        or "are a bot" in text
        or "not a robot" in text
    )


def _is_transient_youtube_error(stderr: str) -> bool:
    """True when a failed YouTube call is worth retrying with the
    next player client / a fresh proxy egress IP.

    Transient: bot check; "Video unavailable" (YouTube's generic
    answer to a distrusted IP — the same public video passes later
    from a clean IP); "Requested format is not available" / no
    formats (that CLIENT returned no formats — another client often
    has them; verified 11 Dec 2026, android vs tv_embedded on
    zkCo-DqQsgQ); HTTP 403/429/5xx; network/proxy failures; and
    extractor hiccups ("page needs to be reloaded", precondition
    failed). NOT transient: genuinely private/removed/age-gated/
    geo-blocked videos — retrying those only burns time.
    """
    text = (stderr or "").lower()
    if any(marker in text for marker in (
        "private video",
        "this video is private",
        "video has been removed",
        "removed by the uploader",
        "available in your country",
        "geo-block",
        "geo-restricted",
    )):
        return False
    if _is_bot_check(stderr):
        return True
    return any(marker in text for marker in (
        "video unavailable",
        "this video is unavailable",
        "requested format",
        "no video formats",
        "sign in to confirm",
        "http error 403",
        "http error 429",
        "http error 500",
        "http error 502",
        "http error 503",
        "unable to download webpage",
        "unable to extract",
        "failed to extract",
        "page needs to be reloaded",
        "precondition check failed",
        "connection reset",
        "connection aborted",
        "connection refused",
        "timed out",
        "timeout",
        "proxy",
        "tunnel",
        "temporary failure",
        "network is unreachable",
    ))


def _scrub_secret(text: str) -> str:
    """Remove the proxy credential from text before it is logged.
    The proxy URL (with password) is passed to yt-dlp as an argument
    and its errors can echo it back; never let it reach the logs."""
    proxy = _youtube_proxy()
    if not proxy:
        return text
    out = text.replace(proxy, "[proxy]")
    try:
        parsed = urlparse(proxy)
        if parsed.username:
            creds = parsed.username
            if parsed.password:
                creds += ":" + parsed.password
            out = out.replace(creds, "[proxy-auth]")
    except Exception:
        pass
    return out


# Optional proxy for YouTube calls, from the YTDLP_PROXY env var.
# Set on Railway (Variables) to the full proxy URL, e.g.
#   http://USER:PASS@host:port   (HTTP proxy)
#   socks5://USER:PASS@host:port  (SOCKS5 proxy)
# It must be a RESIDENTIAL proxy — a datacenter proxy is flagged by
# YouTube exactly like Railway's own IP. The value is a secret: it is
# never logged, never returned by any endpoint, and never committed.
# It applies to YouTube calls only; TikTok/Facebook/Instagram stay on
# the direct connection (they are not bot-checked). Added 8 Dec 2026
# (v0.2.10) after android/default/ios all failed with the bot check on
# Railway's flagged IP.
def _youtube_proxy() -> str | None:
    proxy = (os.environ.get("YTDLP_PROXY") or "").strip()
    return proxy or None


def _run_yt_dlp(args: list[str], timeout: int, player_client: str | None = None,
                bot_retries: int | None = None) -> subprocess.CompletedProcess:
    """Run yt-dlp with YouTube client rotation + transient retries.

    player_client is the FIRST client tried (callers pass "android");
    on a transient failure (bot check, "Video unavailable" from a
    distrusted/rotating proxy IP, no formats from that client,
    403/429/5xx, network/proxy hiccup) the next attempt rotates to
    the next client in YOUTUBE_CLIENT_ROTATION with backoff — each
    attempt also gets a fresh proxy egress IP when YTDLP_PROXY
    rotates. Genuinely private/removed/geo-blocked videos are not
    retried. Failed attempts are logged (proxy credential scrubbed)
    so Railway logs show the real yt-dlp error and which client
    failed. Security: --no-config always, "--" before the URL arg
    (argument-injection defense), proxy only for YouTube hosts.
    """
    url = args[-1] if args else ""
    host = (urlparse(url).hostname or "").lower()
    is_youtube = host in ("youtube.com", "www.youtube.com",
                          "m.youtube.com", "youtu.be")
    base_cmd = _yt_dlp_cmd() + ["--no-config"]
    if is_youtube:
        proxy = _youtube_proxy()
        if proxy:
            base_cmd = base_cmd + ["--proxy", proxy]
    retries = YOUTUBE_BOT_RETRIES if bot_retries is None else bot_retries
    if is_youtube and player_client:
        # Rotation starts at the requested client, then continues
        # through the rotation list (wrapping for repeat attempts).
        rotation = list(YOUTUBE_CLIENT_ROTATION)
        if player_client in rotation:
            i = rotation.index(player_client)
            rotation = rotation[i:] + rotation[:i]
        else:
            rotation = [player_client] + rotation
        attempts = retries + 1
        clients = [rotation[i % len(rotation)] for i in range(attempts)]
    else:
        attempts = 1
        clients = [player_client]
    result: subprocess.CompletedProcess | None = None
    for attempt in range(attempts):
        client = clients[attempt]
        cmd = list(base_cmd)
        if client:
            cmd = cmd + [
                "--extractor-args", f"youtube:player_client={client}",
            ]
        try:
            run_args = cmd + args[:-1] + ["--", args[-1]] if args else cmd
            result = subprocess.run(
                run_args,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError:
            raise RuntimeError("yt-dlp is not installed on this server.")
        except subprocess.TimeoutExpired:
            # A stalled proxy/client is transient for the cheap calls
            # (metadata 60 s): rotate and retry. Long
            # downloads (1800 s) are not retried on timeout — that
            # would hold the heavy-job slot for another half hour.
            print(f"[ytdlp] TIMEOUT attempt {attempt + 1}/{attempts} "
                  f"client={client} timeout={timeout}s", flush=True)
            if attempt < attempts - 1 and timeout <= 90:
                time.sleep(_retry_delay(attempt))
                continue
            raise RuntimeError(
                "The connection to the platform timed out. "
                "Please try the same link again in a few minutes."
            )
        if result.returncode != 0:
            tail = "\n".join(
                [l for l in _scrub_secret(result.stderr or "").splitlines()
                 if l.strip()][-3:]
            )
            print(f"[ytdlp] FAILED attempt {attempt + 1}/{attempts} "
                  f"client={client} rc={result.returncode}: {tail}",
                  flush=True)
        if (
            result.returncode == 0
            or attempt == attempts - 1
            or not _is_transient_youtube_error(result.stderr)
        ):
            return result
        time.sleep(_retry_delay(attempt))
    assert result is not None
    return result


def _retry_delay(attempt: int) -> int:
    """Backoff before retry number attempt+1 (seconds)."""
    delays = YOUTUBE_RETRY_DELAYS_S
    return delays[min(attempt, len(delays) - 1)]

def platform_for_url(url: str) -> str:
    """Human-readable platform label for a URL (YouTube / TikTok / Facebook)."""
    try:
        host = (urlparse(url).netloc or "").lower().split(":")[0]
    except Exception:
        return "Video"
    if "tiktok" in host:
        return "TikTok"
    if "instagram" in host:
        return "Instagram"
    if "facebook" in host or host.endswith("fb.watch"):
        return "Facebook"
    if "youtube" in host or host == "youtu.be":
        return "YouTube"
    return "Video"


def validate_download_url(url: str) -> str:
    """Validate a downloader URL. Same rules as validate_url, plus Instagram.

    Raises ValueError with a clear reason for anything invalid or blocked.
    """
    return _validate_host_url(
        url,
        DOWNLOAD_ALLOWED_HOSTS,
        "Only YouTube, TikTok, Facebook and Instagram video links "
        "are supported (youtube.com, youtu.be, tiktok.com, "
        "facebook.com, fb.watch, instagram.com).",
    )


def _is_playlist_url(url: str) -> bool:
    """True for a YouTube /playlist link (the only playlist shape we treat
    as a multi-video download). A /watch link with a list= parameter is
    treated as a single video — paste the /playlist link to get the list."""
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower().split(":")[0]
    return "youtube" in host and parsed.path.rstrip("/") == "/playlist"


def download_files(
    url: str,
    out_dir: str,
    limit: int = 0,
    max_file_mb: int = 2048,
    max_duration: float | None = None,
    quality: str = "best",
    max_size_mb: float | None = None,
) -> tuple[list[str], str | None]:
    """Download a video (or a playlist's first items) into out_dir.

    Mirrors the Termux Manan Downloader: best quality (capped at 1080p
    here, where the Termux tool used unbounded 'best'), file named after
    the video title, playlist capped by `limit` (0 = all, up to
    MAX_PLAYLIST_ITEMS). Returns (file paths, title or None).

    `quality` picks the max resolution ("best" / "1080" / "720" / "480"
    / "360"); `max_size_mb` caps each format's filesize in the format
    selector — if no format fits the cap at that quality, a clear
    "no format fits" error is raised instead of a generic download
    failure. The download is always the COMPLETE video for a single
    link (a playlist's items are each complete videos).

    YouTube is fetched with the android player client only (see
    YOUTUBE_PLAYER_CLIENTS) — tested 25 Nov 2026: android-only passed
    4/4 from a datacenter IP while the three-client set and the web
    client (with or without a PO token) all failed. A bot-check failure
    is retried up to YOUTUBE_BOT_RETRIES times with a sleep between
    attempts. The flags are ignored for TikTok/Facebook.

    Raises ValueError for over-long sources and RuntimeError with a
    human-readable message on any yt-dlp failure or over-size result.
    """
    url = validate_download_url(url)
    os.makedirs(out_dir, exist_ok=True)
    player_client = YOUTUBE_PLAYER_CLIENTS
    fmt = format_selector(quality, max_size_mb)

    if _is_playlist_url(url):
        cap = limit if 0 < limit <= MAX_PLAYLIST_ITEMS else MAX_PLAYLIST_ITEMS
        title: str | None = None
        args = [
            "-f", fmt,
            "--merge-output-format", "mp4",
            "--playlist-end", str(cap),
            "--no-warnings",
            "-o", os.path.join(out_dir, "%(title)s.%(ext)s"),
            url,
        ]
    else:
        # Single video: check duration first (same cap as clipping jobs),
        # then download just this video even if the URL carries a list=.
        if max_duration is not None:
            meta = fetch_metadata(
                url, player_client=player_client,
                validator=validate_download_url,
            )
            duration = meta.get("duration")
            if duration is not None and duration > max_duration:
                raise ValueError(
                    f"This video is {duration / 3600:.1f} hours long, "
                    f"over the {max_duration / 3600:.1f} hour limit."
                )
            title = meta.get("title")
        else:
            title = None
        args = [
            "-f", fmt,
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--no-warnings",
            "-o", os.path.join(out_dir, "%(title)s.%(ext)s"),
            url,
        ]

    result = _run_yt_dlp(args, timeout=1800, player_client=player_client)
    if result.returncode != 0:
        err_text = (result.stderr or "").lower()
        if ("requested format is not available" in err_text
                or "no video formats" in err_text):
            if quality != "best" or max_size_mb:
                # The failure IS the cap: no format satisfies the
                # requested quality / size. Say so plainly instead of
                # the generic "no format" message.
                parts = []
                if quality != "best":
                    parts.append(f"{quality}p quality")
                if max_size_mb:
                    parts.append(f"{max_size_mb:g} MB size cap")
                raise RuntimeError(
                    "No format fits " + " and ".join(parts) +
                    " — try Best (up to 1080p) or a higher size limit."
                )
        raise RuntimeError(_friendly_error(result.stderr, url))

    files = sorted(
        str(p)
        for p in _iter_downloaded_files(out_dir)
    )
    if not files:
        raise RuntimeError("Download finished but no video file was found.")
    total_mb = sum(os.path.getsize(f) for f in files) / (1024 * 1024)
    if total_mb > max_file_mb:
        for f in files:
            try:
                os.remove(f)
            except OSError:
                pass
        raise RuntimeError(
            f"Downloaded files total {total_mb:.0f} MB, over the {max_file_mb} MB limit."
        )
    return files, title


def _iter_downloaded_files(out_dir: str):
    """Yield completed video files in out_dir (skip .part/.ytdl leftovers)."""
    from pathlib import Path

    for path in Path(out_dir).iterdir():
        if not path.is_file():
            continue
        if path.suffix.lower() in VIDEO_EXTENSIONS:
            yield path


def fetch_metadata(url: str, timeout: int = 60, player_client: str | None = YOUTUBE_PLAYER_CLIENTS,
                   validator=None) -> dict:
    """Fetch title / duration / thumbnail / uploader via yt-dlp --dump-json.

    Returns {"title": str|None, "duration": float|None,
             "thumbnail": str|None, "uploader": str|None}.
    Raises RuntimeError with a human-readable message on failure.
    `validator` overrides the URL check (the downloader passes
    validate_download_url so TikTok links are accepted here too).
    """
    (validator or validate_url)(url)
    result = _run_yt_dlp(
        ["--dump-json", "--no-playlist", "--no-warnings", url],
        timeout=timeout,
        player_client=player_client,
    )
    if result.returncode != 0:
        raise RuntimeError(_friendly_error(result.stderr, url))
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError("Could not read the video information. Please try again.")
    return {
        "title": data.get("title"),
        "duration": data.get("duration"),
        "thumbnail": data.get("thumbnail"),
        "uploader": data.get("uploader"),
    }


def download_audio(url: str, out_path: str, player_client: str | None = YOUTUBE_PLAYER_CLIENTS) -> str:
    """Download audio-only for a clipping job (small, fast).

    Used by the clipping pipeline: the Whisper transcript and the
    loudness curve only need audio, so the full video is never
    downloaded for a clipping job. The audio is extracted to m4a
    (transcoded by ffmpeg when the source audio is another codec).
    Returns out_path. Raises RuntimeError with a human-readable
    message on any yt-dlp failure.
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    result = _run_yt_dlp(
        [
            "-f", "bestaudio/best",
            "--extract-audio", "--audio-format", "m4a",
            "--no-playlist",
            "--no-warnings",
            "-o", out_path,
            url,
        ],
        # 300 s, not 1800: a ~4 MB audio file should download in well
        # under a minute even through a slow proxy. The old 1800 s let
        # a stalled proxy download hold the single heavy-job slot (and
        # the whole tool) for up to 30 min (seen 8 Dec 2026: a job sat
        # in "downloading" for 6+ min). Fail fast instead.
        timeout=300,
        player_client=player_client,
    )
    if result.returncode != 0:
        raise RuntimeError(_friendly_error(result.stderr, url))
    if not os.path.exists(out_path):
        candidates = [out_path + ".m4a"]
        found = next((c for c in candidates if os.path.exists(c)), None)
        if found is None:
            raise RuntimeError("Audio download finished but no audio file was found.")
        out_path = found
    return out_path


def download_section(
    url: str, start: float, end: float, out_path: str,
    player_client: str | None = YOUTUBE_PLAYER_CLIENTS,
) -> str:
    """Download ONLY the video section [start, end] for one clip.

    Uses yt-dlp `--download-sections`, which fetches just the requested
    range (verified: a 20 s section of a 55 s video downloads in ~6 s
    at ~1.5 MB instead of ~49 s / ~3.8 MB for the full video), and the
    section file starts exactly at `start` (frame-verified), so the
    caller renders it from offset 0. The video is never downloaded in
    full for a clipping job. Raises RuntimeError with a human-readable
    message on any yt-dlp failure (including when the platform does not
    support section downloads — the caller falls back to a full
    download in that case).
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    section = f"*{float(start):.1f}-{float(end):.1f}"
    result = _run_yt_dlp(
        [
            "-f", FORMAT_SELECTOR,
            "--merge-output-format", "mp4",
            "--download-sections", section,
            "--no-playlist",
            "--no-warnings",
            "-o", out_path,
            url,
        ],
        timeout=1800,
        player_client=player_client,
        bot_retries=YOUTUBE_BOT_RETRIES_SECTION,
    )
    if result.returncode != 0:
        raise RuntimeError(_friendly_error(result.stderr, url))
    if not os.path.exists(out_path):
        candidates = [out_path + ".mp4"]
        found = next((c for c in candidates if os.path.exists(c)), None)
        if found is None:
            raise RuntimeError("Section download finished but no video file was found.")
        out_path = found
    return out_path


def download_video(url: str, out_path: str, max_file_mb: int, max_duration: float | None = None,
                   player_client: str | None = YOUTUBE_PLAYER_CLIENTS) -> str:
    """Download the video to out_path (mp4, <=1080p). Returns out_path.

    Raises ValueError if the video exceeds max_duration (when given), and
    RuntimeError with a human-readable message on any yt-dlp failure.
    Raises RuntimeError if the downloaded file exceeds max_file_mb.
    """
    validate_url(url)
    if max_duration is not None:
        meta = fetch_metadata(url, player_client=player_client)
        duration = meta.get("duration")
        if duration is not None and duration > max_duration:
            raise ValueError(
                f"This video is {duration / 3600:.1f} hours long, "
                f"over the {max_duration / 3600:.1f} hour limit."
            )
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    # yt-dlp writes to a template; use the exact path via -o.
    result = _run_yt_dlp(
        [
            "-f", FORMAT_SELECTOR,
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--no-warnings",
            "-o", out_path,
            url,
        ],
        timeout=1800,
        player_client=player_client,
    )
    if result.returncode != 0:
        raise RuntimeError(_friendly_error(result.stderr, url))
    if not os.path.exists(out_path):
        # yt-dlp may append an extension if the template lacked one.
        candidates = [out_path + ".mp4"]
        found = next((c for c in candidates if os.path.exists(c)), None)
        if found is None:
            raise RuntimeError("Download finished but the video file was not found.")
        out_path = found
    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    if size_mb > max_file_mb:
        try:
            os.remove(out_path)
        except OSError:
            pass
        raise RuntimeError(
            f"Downloaded file is {size_mb:.0f} MB, over the {max_file_mb} MB limit."
        )
    return out_path
