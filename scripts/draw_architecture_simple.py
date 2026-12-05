# ruff: noqa: E501  (SVG markup reads best on one line)
"""Draws web/public/architecture.svg (the website's diagram): the simple picture of
Crossline. Six boxes in a line, Bolna above, Sarvam below, four numbered steps.
The README shows the same picture as assets/architecture.png.

Run from the repo root:  uv run python scripts/draw_architecture_simple.py
"""

import base64
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
LOGOS = ROOT / "web" / "public" / "logos"
OUT = ROOT / "web" / "public" / "architecture.svg"

W, H = 1400, 700
BG, BOX, LINE, GOLD = "#121212", "#1e1e1e", "#3d3d3d", "#a88a3d"
TEXT, SUB = "#ececec", "#a3a3a3"
CONTROL, TE, EN = "#c4c4c4", "#3b8eff", "#ff7a2f"
FONT = "Inter, Segoe UI, Helvetica, Arial, sans-serif"

parts: list[str] = []


def text(x, y, s, size=15, fill=TEXT, weight=400, anchor="middle"):
    parts.append(
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" dominant-baseline="central">{escape(s)}</text>'
    )


def logo(name, x, y, size=40):
    data = base64.b64encode((LOGOS / f"{name}.svg").read_bytes()).decode()
    pad = size * 0.18
    parts.append(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="9" fill="#fff"/>')
    parts.append(
        f'<image x="{x + pad}" y="{y + pad}" width="{size - 2 * pad}" height="{size - 2 * pad}" href="data:image/svg+xml;base64,{data}"/>'
    )


def box(x, y, w, h, title, sub, logo_name=None, icon=None, main=False):
    stroke, width = (GOLD, 2) if main else (LINE, 1.2)
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{BOX}" stroke="{stroke}" stroke-width="{width}"/>'
    )
    cx = x + w / 2
    top = y + 22
    if logo_name:
        logo(logo_name, cx - 20, top)
    elif icon:
        icon(cx, top + 20)
    text(cx, top + 66, title, size=18 if main else 16, weight=700)
    for i, line in enumerate(sub):
        text(cx, top + 90 + i * 19, line, size=13, fill=SUB)


def phone(cx, cy):
    parts.append(
        f'<rect x="{cx - 12}" y="{cy - 20}" width="24" height="40" rx="5" fill="none" stroke="{TEXT}" stroke-width="2"/>'
    )
    parts.append(f'<circle cx="{cx}" cy="{cy + 13}" r="2.2" fill="{TEXT}"/>')


def headset(cx, cy):
    parts.append(
        f'<path d="M{cx - 16} {cy + 4} v-4 a16 16 0 0 1 32 0 v4" fill="none" stroke="{TEXT}" stroke-width="2"/>'
    )
    parts.append(f'<rect x="{cx - 20}" y="{cy + 2}" width="9" height="15" rx="3" fill="{TEXT}"/>')
    parts.append(f'<rect x="{cx + 11}" y="{cy + 2}" width="9" height="15" rx="3" fill="{TEXT}"/>')


def crossline_mark(cx, cy):
    parts.append(
        f'<circle cx="{cx}" cy="{cy}" r="20" fill="none" stroke="{GOLD}" stroke-width="2"/>'
    )
    parts.append(
        f'<path d="M{cx - 11} {cy - 6} h22 M{cx + 11} {cy + 6} h-22" stroke="{TEXT}" stroke-width="2" fill="none"/>'
    )
    parts.append(
        f'<path d="M{cx + 6} {cy - 10} l5 4 -5 4 M{cx - 6} {cy + 2} l-5 4 5 4" stroke="{TEXT}" stroke-width="2" fill="none"/>'
    )


def arrow(points, color=CONTROL, dashed=False, both=False):
    d = "M" + " L".join(f"{px} {py}" for px, py in points)
    m = {CONTROL: "c", TE: "t", EN: "e"}[color]
    parts.append(
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2"'
        + (' stroke-dasharray="7 5"' if dashed else "")
        + f' marker-end="url(#{m})"'
        + (f' marker-start="url(#{m})"' if both else "")
        + "/>"
    )


def step(x, y, n, label, anchor="start"):
    parts.append(
        f'<circle cx="{x}" cy="{y}" r="13" fill="#2a2a2a" stroke="{GOLD}" stroke-width="1.5"/>'
    )
    text(x, y + 0.5, str(n), size=13, weight=700)
    dx = 20 if anchor == "start" else -20
    text(x + dx, y, label, size=13.5, fill=TEXT, anchor=anchor)


parts.append(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
text(W / 2, 44, "How Crossline works", size=26, weight=700)
text(
    W / 2,
    74,
    "The caller speaks their language. The support agent hears English. Crossline sits in the middle.",
    size=15,
    fill=SUB,
)

# the main line: caller, Twilio, Crossline, Twilio, agent
Y, BH = 290, 190
box(50, Y, 190, BH, "Caller", ["speaks Tamil, Hindi,", "Telugu or 7 more"], icon=phone)
box(320, Y, 190, BH, "Twilio", ["the caller's call"], logo_name="twilio")
box(
    590,
    Y - 10,
    230,
    BH + 20,
    "Crossline",
    ["sits between the two calls,", "translates every sentence"],
    icon=crossline_mark,
    main=True,
)
box(900, Y, 190, BH, "Twilio", ["the agent's call"], logo_name="twilio")
box(1170, Y, 190, BH, "Support agent", ["hears and speaks", "English"], icon=headset)

# Bolna, above the start of the line
box(320, 100, 190, 150, "Bolna AI agent", ["talks first, hands over"], logo_name="bolna")

# Sarvam, below Crossline
box(560, 545, 290, 135, "Sarvam AI", ["hears, translates and speaks"], logo_name="sarvam")

# audio both ways along the line (blue: caller's words, orange: agent's words)
for x1, x2 in ((240, 320), (510, 590), (820, 900), (1090, 1170)):
    arrow([(x1 + 4, Y + 82), (x2 - 6, Y + 82)], color=TE)
    arrow([(x2 - 4, Y + 108), (x1 + 6, Y + 108)], color=EN)

# 1 caller talks to Bolna, 2 summary, 3 transfer, 4 Crossline calls the agent
arrow([(145, Y - 2), (145, 175), (316, 175)], both=True)
step(145, 230, 1, "asks for a person")
arrow([(512, 150), (705, 150), (705, Y - 14)], dashed=True)
step(705, 215, 2, "sends a summary of the call")
arrow([(415, 244), (415, Y - 4)], dashed=True)
step(415, 265, 3, "transfers the call", anchor="end")
arrow([(790, Y - 14), (790, 245), (995, 245), (995, Y - 4)], dashed=True)
step(995, 210, 4, "calls the agent, reads them the summary")
# Crossline uses Sarvam
arrow([(705, Y + BH + 14), (705, 541)], both=True)

# legend
for i, (color, dashed, label) in enumerate(
    (
        (TE, False, "the caller's words, in their language, become English"),
        (EN, False, "the agent's English becomes the caller's language"),
        (CONTROL, True, "messages that set up the call"),
    )
):
    y = 565 + i * 30
    arrow([(60, y), (110, y)], color=color, dashed=dashed)
    text(124, y, label, size=13.5, fill=TEXT, anchor="start")

markers = "".join(
    f'<marker id="{k}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M1 1L9 5L1 9z" fill="{c}"/></marker>'
    for k, c in (("c", CONTROL), ("t", TE), ("e", EN))
)
svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}" role="img" aria-label="How Crossline works">'
    f"<defs>{markers}</defs>" + "".join(parts) + "</svg>"
)
OUT.write_text(svg, encoding="utf-8")
print(f"wrote {OUT} ({len(svg) // 1024} KB)")
