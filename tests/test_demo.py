"""The demo runs end to end with fake providers and saves both audio files."""

import sys

from crossline import demo
from crossline.providers import fake  # noqa: F401


def test_demo_with_fake_providers(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "demo",
            "--say",
            "naa order inka raaledu",
            "--stt",
            "fake",
            "--translator",
            "fake",
            "--tts",
            "fake",
            "--out-dir",
            str(tmp_path),
        ],
    )
    assert demo.main() == 0
    out = capsys.readouterr().out
    assert "my order hasn't arrived yet" in out and "Run 1:" in out
    assert (tmp_path / "input.wav").exists() and (tmp_path / "output.wav").exists()


def test_repeat_reports_a_median(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "demo",
            "--say",
            "x",
            "--stt",
            "fake",
            "--translator",
            "fake",
            "--tts",
            "fake",
            "--out-dir",
            str(tmp_path),
            "--repeat",
            "3",
        ],
    )
    assert demo.main() == 0
    out = capsys.readouterr().out
    assert "Run 3:" in out and "Median total:" in out
