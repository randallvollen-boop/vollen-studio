"""The Recipe editor enters each real screen without making a job."""

from __future__ import annotations

from pathlib import Path


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def web(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def block(text: str, start: str, end: str) -> str:
    found = text.find(start)
    assert found >= 0, start
    tail = text[found + len(start):]
    stop = tail.find(end)
    assert stop >= 0, end
    return tail[:stop]


def test_recipe_card_handoff_returns_from_both_real_screens() -> None:
    for name in ("create.js", "animate.js"):
        screen = web(name)
        assert "intent === 'recipe-card'" in screen
        assert "intent: 'recipe-card-saved'" in screen
        assert "intent: 'recipe-open'" in screen
        assert "StudioMac.router.go('#recipe')" in screen


def test_recipe_export_and_make_share_one_request_builder() -> None:
    create = web("create.js")
    animate = web("animate.js")

    assert "function buildPictureRequest(consent)" in create
    assert "const body = buildPictureRequest(consent);" in create
    assert "const request = buildPictureRequest(false);" in create

    assert "function buildVideoRequest(consent)" in animate
    assert "const request = buildVideoRequest(consent);" in animate
    assert "const request = buildVideoRequest(false);" in animate


def test_recipe_edit_mode_does_not_write_normal_drafts() -> None:
    create = web("create.js")
    animate = web("animate.js")

    assert "if (model.recipeEdit) return;\n        writeDraft(draftNow());" in create
    write = block(animate, "function writeDraft(key, model) {", "function clearDraft(")
    assert "if (model && model.recipeEdit) return;" in write
