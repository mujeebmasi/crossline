# ruff: noqa: E501  (SVG markup reads best on one line)
"""Draws docs/architecture-detailed.svg: Crossline's architecture as layered groups with
logos and labelled arrows. The logos (web/public/logos) are embedded, so the
SVG works on its own (README, website, slides).

Run from the repo root:  uv run python scripts/draw_architecture.py
"""

import base64
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
LOGOS = ROOT / "web" / "public" / "logos"
OUT = ROOT / "docs" / "architecture-detailed.svg"

W, H = 1560, 900
BG, GROUP_FILL, GROUP_LINE = "#121212", "#1b1b1b", "#a88a3d"
NODE_FILL, NODE_LINE = "#222222", "#3d3d3d"
TEXT, SUB = "#ececec", "#9b9b9b"
CONTROL, TE, EN = "#bdbdbd", "#3b8eff", "#ff7a2f"
FONT = "Inter, Segoe UI, Helvetica, Arial, sans-serif"

parts: list[str] = []


def logo(name: str, x: float, y: float, size: float = 30) -> None:
    """A logo on a small white tile, so dark and light logos both show."""
    data = base64.b64encode((LOGOS / f"{name}.svg").read_bytes()).decode()
    pad = size * 0.18
    parts.append(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="7" fill="#fff"/>')
    parts.append(
        f'<image x="{x + pad}" y="{y + pad}" width="{size - 2 * pad}" height="{size - 2 * pad}" '
        f'href="data:image/svg+xml;base64,{data}"/>'
    )


def text(x, y, s, size=13, fill=TEXT, weight=400, anchor="middle"):
    parts.append(
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}" dominant-baseline="central">{escape(s)}</text>'
    )


def group(x, y, w, h, tag, logos=()):
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{GROUP_FILL}" '
        f'stroke="{GROUP_LINE}" stroke-width="1.2"/>'
    )
    tw = len(tag) * 7 + 22
    parts.append(
        f'<rect x="{x + 10}" y="{y + 10}" width="{tw}" height="22" rx="5" fill="#2a2a2a" stroke="{GROUP_LINE}" stroke-width="0.8"/>'
    )
    text(x + 10 + tw / 2, y + 21, tag, size=10.5, fill=TEXT, weight=600)
    for i, name in enumerate(logos):
        logo(name, x + w - 36 - i * 34, y + 8, 26)


def node(x, y, w, h, title, sub=None, logo_name=None, icon=None, accent=None):
    stroke = accent or NODE_LINE
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{NODE_FILL}" stroke="{stroke}" stroke-width="1"/>'
    )
    cx = x + w / 2
    top = y + 14
    if logo_name:
        logo(logo_name, cx - 15, top, 30)
        top += 40
    elif icon:
        icon(cx, top + 15)
        top += 40
    lines = [sub] if isinstance(sub, str) else (sub or [])
    block = 17 + 15 * len(lines)
    start = top if (logo_name or icon) else y + (h - block) / 2 + 8
    text(cx, start, title, size=13.5, weight=600)
    for i, line in enumerate(lines):
        text(cx, start + 17 + i * 15, line, size=11.5, fill=SUB)


def wave_icon(cx, cy):
    for i, h in enumerate((8, 18, 26, 14, 22, 10, 16)):
        x = cx - 21 + i * 7
        parts.append(
            f'<rect x="{x}" y="{cy - h / 2}" width="3.5" height="{h}" rx="1.5" fill="{TE if i < 4 else EN}"/>'
        )


def badge(x, y, n):
    parts.append(
        f'<circle cx="{x}" cy="{y}" r="11" fill="#2a2a2a" stroke="{GROUP_LINE}" stroke-width="1.2"/>'
    )
    text(x, y + 0.5, str(n), size=11.5, weight=700)


def phone_icon(cx, cy):
    parts.append(
        f'<rect x="{cx - 10}" y="{cy - 16}" width="20" height="32" rx="4" fill="none" stroke="{TEXT}" stroke-width="1.6"/>'
    )
    parts.append(f'<circle cx="{cx}" cy="{cy + 11}" r="1.8" fill="{TEXT}"/>')


def headset_icon(cx, cy):
    parts.append(
        f'<path d="M{cx - 13} {cy + 4} v-4 a13 13 0 0 1 26 0 v4" fill="none" stroke="{TEXT}" stroke-width="1.6"/>'
    )
    parts.append(f'<rect x="{cx - 16}" y="{cy + 2}" width="7" height="12" rx="2" fill="{TEXT}"/>')
    parts.append(f'<rect x="{cx + 9}" y="{cy + 2}" width="7" height="12" rx="2" fill="{TEXT}"/>')


def browser_icon(cx, cy):
    parts.append(
        f'<rect x="{cx - 16}" y="{cy - 12}" width="32" height="24" rx="3" fill="none" stroke="{TEXT}" stroke-width="1.6"/>'
    )
    parts.append(
        f'<line x1="{cx - 16}" y1="{cy - 5}" x2="{cx + 16}" y2="{cy - 5}" stroke="{TEXT}" stroke-width="1.4"/>'
    )


def arrow(
    points, color=CONTROL, dashed=False, both=False, label=None, label_at=None, anchor="middle"
):
    d = "M" + " L".join(f"{px} {py}" for px, py in points)
    mid = {CONTROL: "c", TE: "t", EN: "e"}[color]
    parts.append(
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.5"'
        + (' stroke-dasharray="6 4"' if dashed else "")
        + f' marker-end="url(#a{mid})"'
        + (f' marker-start="url(#a{mid})"' if both else "")
        + "/>"
    )
    if label:
        lx, ly = label_at
        for i, line in enumerate(label.split("\n")):
            text(
                lx,
                ly + i * 14,
                line,
                size=11,
                fill=SUB if color == CONTROL else color,
                anchor=anchor,
            )


# ---------------------------------------------------------------- canvas
parts.append(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
text(W / 2, 40, "Crossline: live phone interpreter for AI-to-human hand-offs", size=22, weight=700)
text(
    W / 2,
    66,
    "The caller speaks any of 10 Indian languages. The support agent hears and speaks English.",
    size=13,
    fill=SUB,
)

# ---------------------------------------------------------------- groups
group(40, 300, 160, 230, "CALLER")
node(
    55, 345, 130, 170, "Caller", ["any of 10 Indian", "languages", "(e.g. Tamil)"], icon=phone_icon
)

group(250, 100, 200, 150, "VOICE AI LAYER")
node(265, 140, 170, 98, "Bolna AI agent", ["talks first, then hands over"], logo_name="bolna")

group(250, 300, 200, 330, "CALLER LEG", logos=("twilio",))
node(265, 345, 170, 100, "Crossline's number", ["Bolna transfers here"], logo_name="twilio")
node(
    265, 470, 170, 140, "Media Stream", ["WebSocket, 8 kHz", "μ-law, 20 ms frames"], icon=wave_icon
)

group(530, 100, 580, 540, "CROSSLINE SERVER", logos=("fastapi", "python"))
node(
    550,
    145,
    540,
    54,
    "HTTP routes (FastAPI)",
    "/bolna/pre-transfer   /twilio/voice   /twilio/call-status   /twilio/stream (WS)   /bridge/start   /agent",
)
node(550, 225, 160, 70, "Briefing store", ["Bolna's summary,", "kept 2 min"])
node(730, 225, 160, 70, "Bridge", ["pairs the two calls,", "hold msg, briefing"])
node(910, 225, 160, 70, "CallLanguage", ["follows the caller", "(summary, then speech)"])
node(550, 330, 115, 84, "PhoneLeg", ["caller's line", "echo guard"], accent="#4a4a4a")
node(685, 330, 115, 84, "Turn detector", ["0.5 s pause,", "early at 0.2 s"])
node(820, 330, 115, 84, "Interpreter ×2", ["one per direction,", "timed per stage"])
node(955, 330, 115, 84, "PhoneLeg", ["agent's line", "barge-in"], accent="#4a4a4a")
node(550, 445, 520, 92, "", None)
text(810, 465, "Chained pipeline", size=13.5, weight=600)
text(570, 492, "●", size=12, fill=TE, anchor="start")
text(
    586,
    492,
    "caller → agent:   Saaras (their speech → English text)  →  Bulbul (English voice)",
    size=12,
    fill=TEXT,
    anchor="start",
)
text(570, 514, "●", size=12, fill=EN, anchor="start")
text(
    586,
    514,
    "agent → caller:   Saaras (English text)  →  Mayura (→ their language)  →  Bulbul (voice)",
    size=12,
    fill=TEXT,
    anchor="start",
)
node(550, 565, 250, 56, "Sarvam client", "one shared HTTPS connection pool")
node(820, 565, 250, 56, "Timing log", "p50 / p90 per stage, per call")

group(530, 690, 580, 170, "SPEECH AI", logos=("sarvam",))
node(
    550,
    735,
    165,
    110,
    "Saaras v4",
    ["speech to text, or", "straight to English"],
    logo_name="sarvam",
)
node(
    737,
    735,
    165,
    110,
    "Mayura",
    ["English to the caller's", "everyday language"],
    logo_name="sarvam",
)
node(
    924, 735, 166, 110, "Bulbul v4 Flash", ["voice, streamed as", "phone audio"], logo_name="sarvam"
)

group(1160, 300, 200, 330, "AGENT LEG", logos=("twilio",))
node(
    1175,
    345,
    170,
    100,
    "Agent's call",
    ["placed by Crossline,", "rings up to 30 s"],
    logo_name="twilio",
)
node(
    1175,
    470,
    170,
    140,
    "Media Stream",
    ["WebSocket, second", "stream (role: agent)"],
    icon=wave_icon,
)

group(1400, 300, 130, 330, "SUPPORT AGENT")
node(1410, 345, 110, 120, "Agent", ["hears and", "speaks English"], icon=headset_icon)
node(
    1410, 485, 110, 125, "Browser", ["console with", "Voice SDK", "(or a phone)"], icon=browser_icon
)

group(40, 690, 440, 170, "BUILD AND TEST")
node(55, 735, 128, 110, "pytest", ["206 tests,", "all with fakes"], logo_name="pytest")
node(
    196,
    735,
    128,
    110,
    "GitHub Actions",
    ["tests and lint", "on every push"],
    logo_name="githubactions",
)
node(337, 735, 128, 110, "ngrok", ["public URL for", "the dev server"], logo_name="ngrok")

group(1160, 100, 370, 180, "STEPS AT A HAND-OFF")
for i, line in enumerate(
    [
        "The caller asks Bolna's AI agent for a person",
        "Bolna sends Crossline the call summary",
        "Bolna transfers the call to Crossline's number",
        "Twilio asks Crossline what to do (TwiML)",
        "The caller's live audio streams in",
        "Crossline phones the support agent",
        "The agent's live audio streams in, then the briefing",
    ]
):
    text(1180, 148 + i * 18.5, f"{i + 1}", size=11.5, fill=GROUP_LINE, weight=700, anchor="start")
    text(1196, 148 + i * 18.5, line, size=12, fill=TEXT, anchor="start")

group(1160, 690, 370, 170, "LEGEND")
for i, (color, dashed, label) in enumerate(
    [
        (TE, False, "audio: caller → agent (their language → English)"),
        (EN, False, "audio: agent → caller (English → their language)"),
        (CONTROL, True, "control: webhooks and REST calls"),
        (CONTROL, False, "inside Crossline"),
    ]
):
    y = 750 + i * 26
    arrow([(1180, y), (1230, y)], color=color, dashed=dashed)
    text(1242, y, label, size=12, fill=TEXT, anchor="start")

# ---------------------------------------------------------------- arrows
# 1  caller talks to Bolna
arrow([(120, 343), (120, 175), (262, 175)], both=True)
badge(120, 255, 1)
# 2  Bolna sends the summary
arrow([(437, 172), (547, 172)], dashed=True)
badge(490, 172, 2)
# 3  Bolna transfers the call
arrow([(405, 240), (405, 342)], dashed=True)
badge(405, 290, 3)
# caller's phone line into Twilio
arrow([(187, 430), (262, 430)], color=TE, both=True)
# 4  Twilio asks Crossline what to do
arrow([(437, 380), (495, 380), (495, 190), (547, 190)], dashed=True)
badge(495, 300, 4)
# 5  the caller's media stream
arrow([(437, 540), (512, 540), (512, 372), (547, 372)], color=TE, both=True)
badge(512, 470, 5)
# 6  Crossline calls the agent
arrow([(1093, 165), (1137, 165), (1137, 395), (1172, 395)], dashed=True)
badge(1137, 250, 6)
# 7  the agent's media stream
arrow([(1173, 540), (1125, 540), (1125, 372), (1073, 372)], color=EN, both=True)
badge(1125, 470, 7)
# agent's phone / browser line
arrow([(1347, 405), (1407, 405)], color=EN, both=True)
# inside Crossline
arrow([(630, 202), (630, 222)])
arrow([(713, 260), (727, 260)])
arrow([(907, 260), (893, 260)])
arrow([(668, 372), (682, 372)], color=TE)
arrow([(803, 372), (817, 372)], color=TE)
arrow([(860, 298), (860, 327)])
arrow([(877, 417), (877, 442)])
arrow([(1012, 442), (1012, 417)], color=TE)
arrow([(675, 540), (675, 562)])
arrow(
    [(700, 624), (700, 732)],
    label="speech, text and voice requests",
    label_at=(710, 660),
    anchor="start",
)

markers = "".join(
    f'<marker id="a{k}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
    f'orient="auto-start-reverse"><path d="M1 1L9 5L1 9z" fill="{c}"/></marker>'
    for k, c in (("c", CONTROL), ("t", TE), ("e", EN))
)
svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
    f'font-family="{FONT}" role="img" aria-label="Crossline architecture">'
    f"<defs>{markers}</defs>" + "".join(parts) + "</svg>"
)
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(svg, encoding="utf-8")
print(f"wrote {OUT} ({len(svg) // 1024} KB)")
