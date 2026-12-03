"""Run a script with the settings Render runs: render.yaml's plain values win over .env."""

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render_settings() -> dict[str, str]:
    """The plain (non-secret) CROSSLINE_ values render.yaml gives the server."""
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    pairs = re.findall(r"-\s*key:\s*(\S+)[^\n]*\n\s*value:\s*\"?([^\"\n]*)\"?", text)
    return {key: value.strip() for key, value in pairs if key.startswith("CROSSLINE_")}


def use_render_settings() -> None:
    """Environment variables win over .env in Settings, so set them."""
    os.environ.update(render_settings())
