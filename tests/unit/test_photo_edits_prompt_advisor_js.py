"""Photo edits: the Improve button of "Edit prompt" shows after a repaint.

The button starts hidden and the preferences load runs once, so a prompt
section painted after that load must read the preferences itself.
"""

from __future__ import annotations

from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_edit_prompt_improve_reads_preferences_when_painted() -> None:
    text = (WEB / "photo-edits.js").read_text(encoding="utf-8")
    start = text.index("function paintPrompt()")
    body = text[start:text.index("details.addEventListener('toggle'", start)]
    assert "const advisorShown = advisorOn(state.preferences());" in body
    assert "improve.hidden = !advisorShown;" in body
    assert "levelChip.hidden = !advisorShown;" in body


def test_hand_written_prompt_counts_as_what_to_change() -> None:
    text = (WEB / "photo-edits.js").read_text(encoding="utf-8")
    assert "function ownPrompt()" in text
    assert "!model.fixSpot && model.promptEdited" in text
    assert text.count("recipe.text.required && !choice && !ownPrompt()") == 2
