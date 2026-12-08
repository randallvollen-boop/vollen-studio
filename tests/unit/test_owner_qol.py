"""Owner quality-of-life additions from the final UI sweep."""

from __future__ import annotations

from pathlib import Path


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def web_source(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def test_picker_length_badge_and_too_long_flag() -> None:
    """Both clip pickers show m:ss and flag a source over max_seconds."""

    components = web_source("components.js")
    animate = web_source("animate.js")
    css = web_source("app.css")

    assert "clipLength: function (milliseconds)" in components
    assert "durationMsOf: kind === 'video'" in components
    assert "durationMsOf: (video) => video.duration_ms" in components
    assert "durationMs > maximum * 1000" in components
    assert "picker-duration-badge--warn" in components
    assert "badge.setAttribute('data-too-long', 'yes')" in components
    assert "Too long: trim it" in components
    assert "intent: 'trim-video'" in components
    assert "maxSeconds: maxSeconds" in animate
    assert "maxSecondsFor(slot)" in animate
    assert ".picker-duration-badge--warn" in css
    assert "var(--studio-status-warn)" in css


def test_shortest_duration_note() -> None:
    """A model whose shortest clip exceeds one second says that plainly."""

    source = web_source("animate.js")

    assert "const shortest = Math.min.apply(null, durations);" in source
    assert "shortest > 1" in source
    assert "Shortest this model makes: " in source
    assert "data-testid', 'animate-shortest-duration'" in source
