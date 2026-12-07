#!/usr/bin/env python3
"""Build the green (manansmm.com / Manan Prompts) theme for the Manan Clipping Tool.

Reads web/style.css (the live dark+orange theme) and writes
web/style-green.css — a full drop-in replacement with the green palette
from the blog's green theme (light green gradient #ddf4cf -> #83c980,
white cards, green #43a047 buttons, dark headings).

The live style.css is NEVER modified by this script. To apply the green
theme on the live tool: point index.html + login.html at style-green.css,
flip their color-scheme meta from "dark" to "light", and push to GitHub
(Railway auto-deploys from main).

Also builds preview-green.html — a standalone preview page (CSS inlined,
logo embedded) that shows the tool's main screens in the green theme.
Run:  python3 build_green_theme.py
"""
import base64
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / "web" / "style.css"
DST = ROOT / "web" / "style-green.css"
PREVIEW = ROOT / "preview-green.html"
LOGO = ROOT / "web" / "assets" / "logo.jpg"

# (old, new) — every replacement must be found exactly once, or the
# script fails loudly instead of silently shipping a half-themed file.
REPLACEMENTS = [
    ("""/* Manan Clipping Tool — premium dark theme, plain CSS, no frameworks.
   Matches the Manan Digital Store look: near-black background with a
   subtle grid texture, big bold white headings with an orange-to-gold
   gradient on the key words, orange-gradient primary buttons with a
   soft glow, dark cards with ~18px corners and a thin light border. */""",
     """/* Manan Clipping Tool — GREEN theme (manansmm.com / Manan Prompts style),
   plain CSS, no frameworks. Generated from style.css by build_green_theme.py —
   do NOT hand-edit; change style.css and re-run the script instead.
   Light green gradient background, white cards, dark bold headings,
   green gradient primary buttons, ~18px corners. */"""),
    ("  --bg: #050507;", "  --bg: #eef7e6;"),
    ("  --bg-soft: #0c0c11;", "  --bg-soft: #f4faf0;"),
    ("  --card: #121218;", "  --card: #ffffff;"),
    ("  --card-hover: #1a1a22;", "  --card-hover: #e9f4df;"),
    ("  --border: rgba(255, 255, 255, 0.09);", "  --border: rgba(46, 125, 50, 0.18);"),
    ("  --border-soft: rgba(255, 255, 255, 0.06);", "  --border-soft: rgba(46, 125, 50, 0.10);"),
    ("  --text: #f5f5f4;", "  --text: #1c2b1e;"),
    ("  --muted: #a1a1aa;", "  --muted: #4c6350;"),
    ("  --muted-2: #71717a;", "  --muted-2: #6f8272;"),
    ("  --accent: #f97316;", "  --accent: #43a047;"),
    ("  --accent-2: #fbbf24;", "  --accent-2: #2e7d32;"),
    ("  --accent-grad: linear-gradient(135deg, #f97316 0%, #f59e0b 55%, #fbbf24 100%);",
     "  --accent-grad: linear-gradient(135deg, #43a047 0%, #66bb6a 55%, #2e7d32 100%);"),
    ("  --accent-hover: #ea580c;", "  --accent-hover: #388e3c;"),
    ("  --accent-text: #221100;", "  --accent-text: #ffffff;"),
    ("  --accent-glow: 0 10px 28px rgba(249, 115, 22, 0.35);",
     "  --accent-glow: 0 10px 28px rgba(67, 160, 71, 0.35);"),
    ("  --warning: #fbbf24;", "  --warning: #f9a825;"),
    ("""  /* Near-black with a subtle grid texture (like the store homepage)
     plus a faint warm glow at the top. */
  background-color: var(--bg);
  background-image:
    radial-gradient(640px 320px at 50% -8%, rgba(249, 115, 22, 0.13), transparent 70%),
    linear-gradient(rgba(255, 255, 255, 0.025) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.025) 1px, transparent 1px);
  background-size: auto, 48px 48px, 48px 48px;""",
     """  /* Light green gradient, manansmm.com / Manan Prompts green-theme style:
     pale green at the top fading to a deeper green at the bottom. */
  background-color: var(--bg);
  background-image: linear-gradient(180deg, #ddf4cf 0%, #bfe8a8 45%, #83c980 100%);
  background-size: auto;"""),
    ("/* Gradient text for the key word in a heading (orange → gold). */",
     "/* Gradient text for the key word in a heading (green gradient). */"),
    ("/* Orange-to-gold brand bar above the section. */",
     "/* Green brand bar above the section. */"),
    ("  box-shadow: 0 14px 32px rgba(249, 115, 22, 0.45);",
     "  box-shadow: 0 14px 32px rgba(67, 160, 71, 0.45);"),
    ("  background: rgba(249, 115, 22, 0.12);",
     "  background: rgba(67, 160, 71, 0.12);"),
    ("  color: #ffffff;\n  border-color: var(--accent);",
     "  color: #1b5e20;\n  border-color: var(--accent);"),
    (".error {\n  color: #f87171;", ".error {\n  color: #d32f2f;"),
    (".badge-queued { color: #c7ccd6; border-color: #3a4152; background: #1c212b; }",
     ".badge-queued { color: #33691e; border-color: #c5e1a5; background: #e8f5e9; }"),
    (".badge-downloading { color: #8ec2ff; border-color: #274a7a; background: rgba(91, 157, 255, 0.08); }",
     ".badge-downloading { color: #1565c0; border-color: #90caf9; background: rgba(21, 101, 192, 0.08); }"),
    (".badge-transcribing { color: #c4a5ff; border-color: #4b3670; background: rgba(160, 120, 255, 0.08); }",
     ".badge-transcribing { color: #5e35b1; border-color: #b39ddb; background: rgba(94, 53, 177, 0.08); }"),
    (".badge-ready { color: #7be0a8; border-color: #1f5a3a; background: rgba(52, 199, 123, 0.08); }",
     ".badge-ready { color: #2e7d32; border-color: #a5d6a7; background: rgba(67, 160, 71, 0.10); }"),
    (".badge-rendering { color: #ffd479; border-color: #5a4a1f; background: rgba(245, 166, 35, 0.08); }",
     ".badge-rendering { color: #e65100; border-color: #ffcc80; background: rgba(245, 166, 35, 0.10); }"),
    (".badge-error { color: #ff8a8e; border-color: #6e2a2d; background: rgba(229, 72, 77, 0.1); }",
     ".badge-error { color: #c62828; border-color: #ef9a9a; background: rgba(229, 72, 77, 0.08); }"),
    ('.progress-bar[data-status="downloading"] .progress-fill { background: #5b9dff; }',
     '.progress-bar[data-status="downloading"] .progress-fill { background: #42a5f5; }'),
    ('.progress-bar[data-status="transcribing"] .progress-fill { background: #a078ff; }',
     '.progress-bar[data-status="transcribing"] .progress-fill { background: #7e57c2; }'),
    (".clip-length.over { color: #ff8a8e; }", ".clip-length.over { color: #d32f2f; }"),
    ("""  border-radius: 12px;
  border: 1px solid var(--border);
  background: #000;
}""",
     """  border-radius: 12px;
  border: 1px solid var(--border);
  background: #e8f5e9;
}"""),
    ("""  border-radius: 24px;
  border: 1px solid var(--border);
  background: #000;
}""",
     """  border-radius: 24px;
  border: 1px solid var(--border);
  background: #e8f5e9;
}"""),
    ("""/* Platform picker: four pill buttons; the selected one is the orange
   gradient, the rest are quiet ghosts. */""",
     """/* Platform picker: four pill buttons; the selected one is the green
   gradient, the rest are quiet ghosts. */"""),
]

# Nothing orange / dark-theme-only may survive in the green file.
FORBIDDEN = ["#f97316", "#f59e0b", "#fbbf24", "#ea580c", "249, 115, 22",
             "#f87171", "#ff8a8e", "#c7ccd6", "#1c212b", "#050507",
             "#0c0c11", "#121218", "#f5f5f4", "#a1a1aa", "#71717a"]


def build_css() -> str:
    css = SRC.read_text()
    for old, new in REPLACEMENTS:
        count = css.count(old)
        assert count == 1, f"replacement found {count}x (expected 1x): {old[:70]!r}"
        css = css.replace(old, new)
    for bad in FORBIDDEN:
        assert bad not in css, f"leftover dark/orange value in green CSS: {bad}"
    DST.write_text(css)
    return css


PREVIEW_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>Manan Clipping Tool — Green Theme Preview</title>
<style>
__CSS__
/* Preview-only notice bar (not part of the theme). */
.preview-note {
  background: #1b5e20; color: #fff; border-radius: 12px;
  padding: 12px 16px; margin: 16px 0 4px; font-size: 0.95rem;
}
.preview-note strong { color: #c8e6c9; }
</style>
</head>
<body>
<div class="container">
  <p class="preview-note"><strong>PREVIEW — Green theme</strong> (manansmm.com / Manan Prompts style).
  Live tool abhi dark+orange theme par hai — ye sirf preview hai, kuch change nahi hua.</p>

  <header class="site-header">
    <div class="brand">
      <img class="brand-logo" src="__LOGO__" alt="Manan Clipping Tool logo" width="52" height="52">
      <h1>Manan <span class="grad-text">Clipping</span> Tool</h1>
      <button type="button" class="btn btn-secondary btn-small logout-btn">Log out</button>
    </div>
    <p class="subtitle">Make short vertical clips from a video link &mdash; or download the video itself (TikTok, Facebook, YouTube, Instagram).</p>
    <div class="hero-stats">
      <div class="stat"><strong>1080p</strong><span>Max quality</span></div>
      <div class="stat"><strong>60s</strong><span>Max clip</span></div>
      <div class="stat"><strong>&minus;15</strong><span>LUFS audio</span></div>
    </div>
  </header>

  <main>
    <nav class="tabs" aria-label="Tool sections">
      <button type="button" class="tab-btn active">Clipping tool</button>
      <button type="button" class="tab-btn">Video downloader</button>
    </nav>

    <section class="info-box">
      <h2>What to know</h2>
      <ul>
        <li>YouTube usually works for public videos, but age-restricted, login-required or bot-blocked videos can fail.</li>
        <li>TikTok usually works, but some links are blocked &mdash; try another platform's link instead.</li>
      </ul>
      <p><strong>Copyright:</strong> clipping other creators&rsquo; content can draw Content ID claims or strikes &mdash; only clip content you own or have permission to use.</p>
    </section>

    <section class="card">
      <h2>Fetch a video</h2>
      <form class="url-form">
        <input type="url" placeholder="https://www.youtube.com/watch?v=... or https://www.tiktok.com/@user/video/..." value="https://www.tiktok.com/@gta.edge.hub/video/7715009274191138070">
        <button type="button" class="btn">Fetch video</button>
      </form>
      <p class="hint">Supported sites: youtube.com, youtu.be, tiktok.com, facebook.com, fb.watch</p>
    </section>

    <section class="card">
      <h2>Job status — badges in the green theme</h2>
      <div class="job-row">
        <span class="badge badge-queued">Queued</span>
        <span class="badge badge-downloading">Downloading</span>
        <span class="badge badge-transcribing">Transcribing</span>
        <span class="badge badge-ready">Ready</span>
        <span class="badge badge-rendering">Rendering</span>
        <span class="badge badge-done">Done</span>
        <span class="badge badge-error">Error</span>
      </div>
      <div class="job-head" style="margin-top:14px">
        <img class="job-thumb" src="__LOGO__" alt="Video thumbnail">
        <div class="job-meta">
          <h2 class="job-title">I Survived 100 Hours In GTA 6 — clip preview</h2>
          <p class="job-url">https://www.tiktok.com/@gta.edge.hub/video/7715009274191138070</p>
          <div class="job-row">
            <span class="badge badge-ready">Ready</span>
            <span class="job-duration">0:55</span>
          </div>
          <div class="progress-wrap">
            <div class="progress-bar" data-status="ready"><div class="progress-fill" style="width:100%"></div></div>
            <div class="progress-label"><span class="progress-message">Transcript ready — 24 segments</span><span>100%</span></div>
          </div>
        </div>
      </div>
    </section>

    <section class="card">
      <h2>Transcript</h2>
      <div class="transcript-list">
        <button type="button" class="segment"><span class="segment-time">0:00</span><span class="segment-text">Wait for the twist — this heist went wrong in the first ten seconds.</span></button>
        <button type="button" class="segment"><span class="segment-time">0:12</span><span class="segment-text">Three stars already, and we haven&rsquo;t even left the parking lot.</span></button>
      </div>
    </section>

    <section class="card">
      <h2>Clip editor</h2>
      <div class="editor-grid">
        <div class="field">
          <label>Start (seconds)</label>
          <div class="range-row"><input type="range" value="30"><input type="number" value="0.0"></div>
        </div>
        <div class="field">
          <label>End (seconds)</label>
          <div class="range-row"><input type="range" value="70"><input type="number" value="30.0"></div>
        </div>
      </div>
      <p class="clip-length">Clip length: 30.0s</p>
      <div class="editor-grid generate-grid">
        <div class="field"><label>Number of clips</label><input type="number" value="3"></div>
        <div class="field"><label>Clip length (seconds)</label><input type="number" value="30"></div>
      </div>
      <div class="editor-actions">
        <button type="button" class="btn btn-secondary">Generate clips</button>
        <button type="button" class="btn">Render clip</button>
      </div>
    </section>

    <section class="card">
      <h2>Video downloader</h2>
      <div class="platform-btns">
        <button type="button" class="platform-btn active">TikTok Download</button>
        <button type="button" class="platform-btn">YouTube Download</button>
        <button type="button" class="platform-btn">Facebook Download</button>
        <button type="button" class="platform-btn">Instagram Download</button>
      </div>
      <form class="url-form">
        <input type="url" placeholder="https://www.tiktok.com/...">
        <button type="button" class="btn">Download</button>
      </form>
    </section>

    <section class="login-view" style="padding-top:16px">
      <div class="login-card">
        <img class="login-logo" src="__LOGO__" alt="Manan Clipping Tool logo" width="96" height="96">
        <h1>Manan Clipping Tool</h1>
        <p class="subtitle">Enter your password to continue.</p>
        <form>
          <label>Password</label>
          <input type="password" placeholder="••••••••">
          <button type="button" class="btn">Log in</button>
        </form>
      </div>
    </section>
  </main>

  <footer class="site-footer">
    <section class="social-links">
      <p class="social-brand-line">MANAN AUTOMATION</p>
      <p class="social-tagline">Automation &bull; AI &bull; Digital Services</p>
      <ul class="social-links-list">
        <li><a href="#">WhatsApp</a></li>
        <li><a href="#">TikTok</a></li>
        <li><a href="#">Facebook</a></li>
        <li><a href="#">Instagram</a></li>
        <li><a href="#">YouTube</a></li>
      </ul>
    </section>
    <p>Clips are rendered 1080&times;1920 vertical, max 60 s, H.264 + AAC, loudness about &minus;15 LUFS.</p>
  </footer>
</div>
</body>
</html>
"""


def build_preview(css: str) -> None:
    logo_b64 = base64.b64encode(LOGO.read_bytes()).decode()
    logo_uri = f"data:image/jpeg;base64,{logo_b64}"
    html = PREVIEW_TEMPLATE.replace("__CSS__", css).replace("__LOGO__", logo_uri)
    PREVIEW.write_text(html)


if __name__ == "__main__":
    css = build_css()
    build_preview(css)
    print(f"OK: {DST} ({len(css)} chars, {css.count(chr(10)) + 1} lines)")
    print(f"OK: {PREVIEW} ({PREVIEW.stat().st_size} bytes)")
    print("Live style.css untouched:", SRC.stat().st_mtime)
