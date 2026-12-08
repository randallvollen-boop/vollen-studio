"""The toy's night adventure: the guide, the prompt and the search.

The recipe is taught in three places, and this file keeps them together:
a help section a parent can read, a line in the Agent's prompt, and a
search that finds the section when the question is asked in words.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from studio_mac.api.agent import SYSTEM_PROMPT, find_help

#: This checkout: the guide page and the Agent's own module.
REPO = Path(__file__).resolve().parents[2]
GUIDE_PAGE = REPO / "docs" / "guide" / "gallery-and-recipes.md"
AGENT_MODULE = REPO / "studio_mac" / "api" / "agent.py"

#: The name of the section, as the heading of the guide reads it.
HEADING = "A toy's night adventure"


@pytest.fixture(autouse=True)
def use_this_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    """The guide of this checkout, wherever the package is installed."""

    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(REPO / "docs" / "guide"))


def _section(text: str) -> str:
    """The words of the section, without the sections that follow it."""

    body = text.split("## " + HEADING, 1)[1]
    return body.split("\n## ", 1)[0]


def test_the_agent_prompt_names_the_toy_adventure() -> None:
    assert "toy's night adventure" in SYSTEM_PROMPT
    assert "first_last" in SYSTEM_PROMPT


def test_the_agent_prompt_names_the_caught_in_the_act_variant() -> None:
    assert "caught-in-the-act" in SYSTEM_PROMPT
    assert "first_last" in SYSTEM_PROMPT


def test_the_guide_has_a_section_for_the_toy_adventure() -> None:
    text = GUIDE_PAGE.read_text(encoding="utf-8")

    assert "## " + HEADING in text
    section = _section(text)
    assert "First + last" in section
    assert "Join" in section


def test_the_guide_has_the_caught_in_the_act_variant() -> None:
    text = GUIDE_PAGE.read_text(encoding="utf-8")

    section = _section(text)
    assert "caught in the act" in section
    assert "openai_26s_medium" in section


def test_neither_file_names_the_trademark() -> None:
    for path in (GUIDE_PAGE, AGENT_MODULE):
        text = path.read_text(encoding="utf-8").lower()
        assert "elf on the shelf" not in text, path.name


def test_the_search_finds_the_section_for_the_question() -> None:
    result = find_help("toy's night adventure")

    headings = [item["heading"] for item in result["matches"]]
    assert HEADING in headings, headings
    pages = [item["page"] for item in result["matches"]]
    assert "gallery-and-recipes" in pages, pages
