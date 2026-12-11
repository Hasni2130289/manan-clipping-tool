#!/usr/bin/env python3
"""Build the LIVE mixed purple+green theme for the Manan Clipping Tool.

Reads web/style-green.css, re-skins the palette to purple-dominant with
green secondary accents and gold highlights (the Mr King style from the
user's purple + green screenshots), and writes web/style-mixed.css.
Also re-skins the standalone login page (web/login.html), which carries
its own inline copy of the same :root variables, and leaves the green
files untouched so the green theme can be restored by flipping the
stylesheet link back. Run:
python3 build_mixed_theme.py

After running, web/index.html and web/about.html must reference
style-mixed.css (not style-green.css).
"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
CSS_SRC = ROOT / "web" / "style-green.css"
CSS_OUT = ROOT / "web" / "style-mixed.css"
LOGIN_HTML = ROOT / "web" / "login.html"

# ---- Palette swap: green theme -> MIXED purple (dominant) + green (secondary) + gold ----
# Same mapping as build_preview_mixed.py (the approved demo preview).
# Purple runs the page, headings, primary buttons and tabs. Green (#22c55e /
# #16a34a / #dcfce7) is the secondary accent: success states, progress,
# secondary buttons, section accents. Gold (#f59e0b / #fbbf24) is the shared
# accent: score pills, borders. Keys must match style-green.css exactly.
REPLACEMENTS = [
    # Status badges first: they contain "background: #e8f5e9;" which the
    # generic logo-tile replacement below would otherwise rewrite first.
    (".badge-queued { color: #33691e; border-color: #c5e1a5; background: #e8f5e9; }",
     ".badge-queued { color: #4c1d95; border-color: #ddd6fe; background: #ede9fe; }"),
    (".badge-ready { color: #2e7d32; border-color: #a5d6a7; background: rgba(67, 160, 71, 0.10); }",
     ".badge-ready { color: #15803d; border-color: #86efac; background: #dcfce7; }"),
    (".badge-done { color: #06281a; background: #34c77b; border-color: #34c77b; }",
     ".badge-done { color: #451a03; background: linear-gradient(135deg, #fbbf24, #f59e0b); border-color: #f59e0b; }"),
    # :root variables
    ("--bg: #eef7e6;", "--bg: #f3e8ff;"),
    ("--bg-soft: #f4faf0;", "--bg-soft: #faf5ff;"),
    ("--border: rgba(46, 125, 50, 0.18);", "--border: rgba(124, 58, 237, 0.20);"),
    ("--border-soft: rgba(46, 125, 50, 0.10);", "--border-soft: rgba(124, 58, 237, 0.10);"),
    ("--text: #1c2b1e;", "--text: #2d1b4e;"),
    ("--muted: #4c6350;", "--muted: #5b4a7a;"),
    ("--muted-2: #6f8272;", "--muted-2: #7e6ba3;"),
    ("--accent: #43a047;", "--accent: #7c3aed;"),
    ("--accent-2: #2e7d32;", "--accent-2: #6d28d9;"),
    ("--accent-grad: linear-gradient(135deg, #43a047 0%, #66bb6a 55%, #2e7d32 100%);",
     "--accent-grad: linear-gradient(135deg, #7c3aed 0%, #a855f7 45%, #d63384 100%);"),
    ("--accent-hover: #388e3c;", "--accent-hover: #6d28d9;"),
    ("--accent-glow: 0 10px 28px rgba(67, 160, 71, 0.35);",
     "--accent-glow: 0 10px 28px rgba(124, 58, 237, 0.35);"),
    ("--brand-purple: #a78bfa;", "--brand-purple: #c084fc;"),
    ("--brand-blue: #60a5fa;", "--brand-blue: #e879f9;"),
    ("--brand-accent: #8b7cf6;", "--brand-accent: #d63384;"),
    ("--success: #34c77b;", "--success: #22c55e;"),
    ("--warning: #f9a825;", "--warning: #f59e0b;"),
    # Page background: green gradient -> lavender / pink / pale gold
    ("linear-gradient(180deg, #ddf4cf 0%, #bfe8a8 45%, #83c980 100%)",
     "linear-gradient(180deg, #ede9fe 0%, #f3e8ff 35%, #fce7f3 70%, #fef3c7 100%)"),
    # (Logo tile backgrounds removed 11 Dec 2026: green boy logo is
    # transparent, no tile background in style-green.css any more.)
    # Green hover tints -> purple
    ("color: #1b5e20;", "color: #4c1d95;"),
    ("background: rgba(67, 160, 71, 0.12);", "background: rgba(124, 58, 237, 0.12);"),
    ("box-shadow: 0 14px 32px rgba(67, 160, 71, 0.45);",
     "box-shadow: 0 14px 32px rgba(124, 58, 237, 0.45);"),
    # Comments that name the old colours
    ("/* Gradient text for the key word in a heading (green gradient). */",
     "/* Gradient text for the key word in a heading (purple-to-pink gradient). */"),
    ("/* Green brand bar above the section. */",
     "/* Purple-to-pink brand bar above the section. */"),
    ("/* Platform picker: four pill buttons; the selected one is the green\n   gradient, the rest are quiet ghosts. */",
     "/* Platform picker: four pill buttons; the selected one is the purple\n   gradient, the rest are quiet ghosts. */"),
]

# :root replacements shared by style-green.css and login.html's inline CSS.
# (Subset of REPLACEMENTS above, minus rules that only exist in the main CSS.)
LOGIN_REPLACEMENTS = [
    ("--bg: #eef7e6;", "--bg: #f3e8ff;"),
    ("--bg-soft: #f4faf0;", "--bg-soft: #faf5ff;"),
    ("--border: rgba(46, 125, 50, 0.18);", "--border: rgba(124, 58, 237, 0.20);"),
    ("--border-soft: rgba(46, 125, 50, 0.10);", "--border-soft: rgba(124, 58, 237, 0.10);"),
    ("--text: #1c2b1e;", "--text: #2d1b4e;"),
    ("--muted: #4c6350;", "--muted: #5b4a7a;"),
    ("--muted-2: #6f8272;", "--muted-2: #7e6ba3;"),
    ("--accent: #43a047;", "--accent: #7c3aed;"),
    ("--accent-2: #2e7d32;", "--accent-2: #6d28d9;"),
    ("--accent-grad: linear-gradient(135deg, #43a047 0%, #66bb6a 55%, #2e7d32 100%);",
     "--accent-grad: linear-gradient(135deg, #7c3aed 0%, #a855f7 45%, #d63384 100%);"),
    ("--accent-hover: #388e3c;", "--accent-hover: #6d28d9;"),
    ("--accent-glow: 0 10px 28px rgba(67, 160, 71, 0.35);",
     "--accent-glow: 0 10px 28px rgba(124, 58, 237, 0.35);"),
    ("linear-gradient(180deg, #ddf4cf 0%, #bfe8a8 45%, #83c980 100%)",
     "linear-gradient(180deg, #ede9fe 0%, #f3e8ff 35%, #fce7f3 70%, #fef3c7 100%)"),
    ("background: rgba(67, 160, 71, 0.12);", "background: rgba(124, 58, 237, 0.12);"),
    ("box-shadow: 0 14px 32px rgba(67, 160, 71, 0.45);",
     "box-shadow: 0 14px 32px rgba(124, 58, 237, 0.45);"),
    ("/* Gradient text for the key word in the heading (green). */",
     "/* Gradient text for the key word in the heading (purple-to-pink). */"),
]

GREEN_HEADER = """/* Manan Clipping Tool — GREEN theme (manansmm.com / Manan Prompts style),
   plain CSS, no frameworks. Generated from style.css by build_green_theme.py —
   do NOT hand-edit; change style.css and re-run the script instead.
   Light green gradient background, white cards, dark bold headings,
   green gradient primary buttons, ~18px corners. */"""

MIXED_HEADER = """/* Manan Clipping Tool — MIXED PURPLE + GREEN theme (Mr King SMM Panel
   style, purple + green screenshots blended),
   plain CSS, no frameworks. Generated from style-green.css by
   build_mixed_theme.py — do NOT hand-edit; re-run the script instead.
   Purple-dominant lavender gradient background, white cards,
   deep-purple headings, purple-to-pink gradient buttons, green
   secondary accents (success, progress, secondary buttons), gold
   highlights, ~18px corners. */"""

GREEN_BG_COMMENT = """  /* Light green gradient, manansmm.com / Manan Prompts green-theme style:
     pale green at the top fading to a deeper green at the bottom. */"""

MIXED_BG_COMMENT = """  /* Light lavender gradient, Mr King style: pale lavender at the top
     fading through soft pink to a pale gold at the bottom. */"""

# Live-theme extras (same as the approved preview-mixed.html, minus the
# demo-only bits: .demo-banner, .job-thumb-placeholder, .clip-thumb).
LIVE_EXTRAS = """
/* ---------- Mixed purple + green theme extras ---------- */

/* Header rule: the mix in one line — purple, green, gold (Mr King swirl). */
header.site-header {
  border-bottom: 3px solid transparent;
  border-image: linear-gradient(90deg, #7c3aed, #22c55e, #f59e0b) 1;
}

/* GREEN secondary accents ----------------------------------------------- */

/* Secondary buttons: green outline + green text, light-green hover. */
.btn-secondary {
  border-color: #22c55e;
  color: #15803d;
}
.btn-secondary:hover:not(:disabled) {
  background: #dcfce7;
  border-color: #16a34a;
  color: #166534;
}

/* Green underline bar under every card heading — the section accent. */
.card h2::after {
  content: "";
  display: block;
  width: 44px;
  height: 4px;
  margin-top: 6px;
  border-radius: 999px;
  background: linear-gradient(90deg, #22c55e, #86efac);
}

/* Suggested-clip cards: green top edge so the green reads at a glance. */
.highlight-card { border-top: 3px solid #22c55e; }

/* Gold score pills on highlight cards (Mr King gold accent). */
.highlight-score strong {
  background: linear-gradient(135deg, #fbbf24, #f59e0b);
  color: #451a03;
  padding: 1px 9px;
  border-radius: 999px;
}

/* Gold left border for generated-clip rows. */
.generated-clip { border-left: 4px solid #f59e0b; }
"""


def apply_replacements(text: str, replacements) -> str:
    missing = []
    for old, new in replacements:
        if old not in text:
            missing.append(old)
        text = text.replace(old, new)
    if missing:
        raise SystemExit(f"Replacements not found: {missing!r}")
    return text


def main() -> None:
    css = CSS_SRC.read_text(encoding="utf-8")
    css = apply_replacements(css, REPLACEMENTS)
    if GREEN_HEADER not in css:
        raise SystemExit("Green header comment not found in style-green.css")
    css = css.replace(GREEN_HEADER, MIXED_HEADER)
    if GREEN_BG_COMMENT not in css:
        raise SystemExit("Green background comment not found in style-green.css")
    css = css.replace(GREEN_BG_COMMENT, MIXED_BG_COMMENT)
    css += LIVE_EXTRAS
    CSS_OUT.write_text(css, encoding="utf-8")
    print(f"Wrote {CSS_OUT} ({CSS_OUT.stat().st_size} bytes)")

    login = LOGIN_HTML.read_text(encoding="utf-8")
    if "--bg: #f3e8ff;" in login:
        print(f"{LOGIN_HTML} already mixed palette — skipped")
        return
    login = apply_replacements(login, LOGIN_REPLACEMENTS)
    LOGIN_HTML.write_text(login, encoding="utf-8")
    print(f"Re-skinned {LOGIN_HTML} (inline :root, same mixed palette)")


if __name__ == "__main__":
    main()
