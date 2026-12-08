"""The agent's help: the guide, searched for the operator's question.

Nothing here reaches a service, a database or a live Mac: the guide is
read from disk, and the endpoint is called with a router of its own.
"""

from __future__ import annotations

import inspect
import json
from html.parser import HTMLParser
from pathlib import Path

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from studio_mac.api import agent
from studio_mac.api.agent import AGENT_ROUTES, WHERE_IS, find_help
from studio_mac.api.guide import heading_anchor, render_markdown


# --- the five behaviour cases of the architect ----------------------------


def test_heading_ids_and_search_links_share_one_anchor() -> None:
    assert heading_anchor('The "and…" line') == "the-and-line"
    rendered = render_markdown(
        "## The seven photo edits\n\nChoose a picture, then choose the edit.",
        "photo-tools",
    )
    assert '<h2 id="the-seven-photo-edits">The seven photo edits</h2>' in rendered


def test_find_help_returns_three_bounded_ranked_paragraphs(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "photo-tools.md").write_text(
        """# Photo tools

## Change the style

Watercolour style is a Photo edits mode. Choose the picture, then choose Change the style.

A watercolour edit keeps the picture's framing.

The style words go in the style box.

A fourth watercolour paragraph must not be returned.
""",
        encoding="utf-8",
    )
    (tmp_path / "animation.md").write_text(
        """# Animation

## Making a clip

Animation uses a different screen and should rank below the watercolour paragraphs.
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    result = find_help("Where is the watercolour photo style mode?")

    assert 1 <= len(result["matches"]) <= 3
    assert result["matches"][0] == {
        "page": "photo-tools",
        "heading": "Change the style",
        "url": "/guide/photo-tools#change-the-style",
        "paragraph": (
            "Watercolour style is a Photo edits mode. Choose the picture, "
            "then choose Change the style."
        ),
    }
    assert all(len(item["paragraph"]) <= 600 for item in result["matches"])
    assert result["where_is"] == WHERE_IS


def test_excluded_page_is_skipped_before_any_read(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "photo-tools.md").write_text(
        "# Photo tools\n\nOrdinary searchable help.\n",
        encoding="utf-8",
    )
    (tmp_path / "creating-responsibly.md").write_text(
        "# Excluded\n\nsealedkeyword\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    original = Path.read_text

    def guarded_read_text(path: Path, *args, **kwargs) -> str:
        if path.name == "creating-responsibly.md":
            raise AssertionError("excluded page was read")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read_text)

    result = find_help("sealedkeyword")
    assert result["matches"] == []


def test_excluded_sections_never_enter_results(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "photo-tools.md").write_text(
        """# Photo tools

## Omitted section

rareword appears here in a section mentioning refusals.

## Visible section

Use rareword from the Photo edits screen.
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    result = find_help("rareword")
    encoded = json.dumps(result).lower()

    assert [item["heading"] for item in result["matches"]] == ["Visible section"]
    assert "refusal" not in encoded


def test_where_is_never_invents_a_supported_route() -> None:
    supported = {
        value for value in WHERE_IS.values()
        if value.startswith("#")
    }
    assert supported <= set(AGENT_ROUTES)
    assert not WHERE_IS["gallery"].startswith("#")
    assert not WHERE_IS["libraries"].startswith("#")
    assert not WHERE_IS["tools"].startswith("#")


# --- what the agent needs of it ------------------------------------------


def test_find_help_takes_a_question_and_answers_with_matches_and_a_map() -> None:
    signature = inspect.signature(find_help)

    assert list(signature.parameters) == ["question"]
    assert signature.parameters["question"].annotation in (str, "str")


def test_a_heading_that_answers_the_question_alone_is_still_found(
    tmp_path: Path, monkeypatch
) -> None:
    """The words of a heading count: a section is found by its title too."""

    (tmp_path / "animation.md").write_text(
        "# Animation\n\n## Redo a box\n\nDraw a rectangle on the picture.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    result = find_help("redo a box")

    assert result["matches"], "a heading that matches is a match"
    assert result["matches"][0]["heading"] == "Redo a box"
    assert result["matches"][0]["paragraph"] == "Draw a rectangle on the picture."
    assert result["matches"][0]["url"] == "/guide/animation#redo-a-box"


def test_two_headings_with_the_same_words_get_two_ids(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "photo-tools.md").write_text(
        "# Photo tools\n\n## Fix a spot\n\nOne thing.\n\n## Fix a spot\n\nAnother thing.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    result = find_help("fix a spot")

    urls = [item["url"] for item in result["matches"]]
    assert "/guide/photo-tools#fix-a-spot" in urls
    assert "/guide/photo-tools#fix-a-spot-2" in urls
    assert len(set(urls)) == len(urls), "every match has an anchor of its own"


def test_the_search_and_the_page_give_a_heading_the_same_id(
    tmp_path: Path, monkeypatch
) -> None:
    page = "# Photo tools\n\n## Fix a spot\n\nOne thing.\n\n## Fix a spot\n\nAnother thing.\n"
    (tmp_path / "photo-tools.md").write_text(page, encoding="utf-8")
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    rendered = render_markdown(page, "photo-tools")
    result = find_help("fix a spot")

    assert result["matches"]
    for item in result["matches"]:
        anchor = item["url"].split("#")[1]
        assert ('id="' + anchor + '"') in rendered


def test_a_question_the_guide_does_not_answer_finds_nothing(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "photo-tools.md").write_text(
        "# Photo tools\n\nWatercolour is a look of the style edit.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    result = find_help("xylophone zither")

    assert result["matches"] == []
    assert result["where_is"] == WHERE_IS


def test_a_question_without_a_word_of_meaning_finds_nothing(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "photo-tools.md").write_text(
        "# Photo tools\n\nWatercolour is a look of the style edit.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    for question in ("", "   ", "the of and"):
        assert find_help(question)["matches"] == [], question


def test_the_questions_the_operator_asks_find_the_page_that_answers() -> None:
    cases = {
        "where do I see failed jobs": "gallery-and-recipes",
            "how do I turn off the speed lora": "photo-tools",
    }
    for question, page in cases.items():
        result = find_help(question)
        pages = [item["page"] for item in result["matches"]]
        assert page in pages, (question, pages)
        assert all(len(item["paragraph"]) <= 600 for item in result["matches"])


def test_long_excerpts_and_colliding_headings_link_to_real_sections(tmp_path, monkeypatch) -> None:
    page = "# Guide\n\n" + "\n\n".join(
        f"## {heading}\n\n" + "watercolour " * 100
        for heading in ("Watercolour", "Watercolour", "Watercolour 2")
    )
    (tmp_path / "photo-tools.md").write_text(page, encoding="utf-8")
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    class Headings(HTMLParser):
        def __init__(self):
            super().__init__()
            self.ids = []

        def handle_starttag(self, tag, attrs):
            if tag in {"h1", "h2"}:
                self.ids.append(dict(attrs)["id"])

    headings = Headings()
    headings.feed(render_markdown(page))
    matches = find_help("watercolour")["matches"]
    assert len(matches) == 3
    assert len(headings.ids) == len(set(headings.ids))
    assert len({item["url"] for item in matches}) == 3
    assert all(0 < len(item["paragraph"]) <= 600 for item in matches)
    assert all(item["url"].split("#")[1] in headings.ids for item in matches)


def test_section_exclusion_includes_lists_and_nested_headings(tmp_path, monkeypatch) -> None:
    (tmp_path / "photo-tools.md").write_text(
        "# Guide\n\n## Omitted\n\n- refusals\n\n### Child\n\nsealedkeyword\n\n"
        "## Visible\n\nwatercolour\n", encoding="utf-8"
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))
    assert find_help("sealedkeyword")["matches"] == []
    assert find_help("watercolour")["matches"][0]["heading"] == "Visible"


# --- the endpoint ---------------------------------------------------------


def _router_app() -> FastAPI:
    """The agent's router alone: no app, no data, no service."""

    app = FastAPI()
    app.include_router(agent.router)
    return app


async def test_the_help_endpoint_answers_and_bounds_the_question() -> None:
    app = _router_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://studio.test") as client:
        answer = await client.get(
            "/api/agent/help", params={"question": "where do I see failed jobs"}
        )

        assert answer.status_code == 200
        body = answer.json()
        assert set(body) == {"matches", "where_is"}
        assert body["where_is"] == WHERE_IS
        for item in body["matches"]:
            assert set(item) == {"page", "heading", "url", "paragraph"}
            assert len(item["paragraph"]) <= 600

        assert (await client.get("/api/agent/help")).status_code == 422
        empty = await client.get("/api/agent/help", params={"question": ""})
        assert empty.status_code == 422
        long = await client.get("/api/agent/help", params={"question": "x" * 501})
        assert long.status_code == 422
