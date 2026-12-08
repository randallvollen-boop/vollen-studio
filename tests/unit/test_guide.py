"""The in-app guide: the pages under docs/guide, served as HTML.

Every test here is about one rule:

* the guide answers, and a page answers with a heading;
* a name that is not a page name never finds a file;
* a page is text, never markup: a script in the Markdown stays text.
"""

from __future__ import annotations

from pathlib import Path
import re

import pytest
from fastapi.testclient import TestClient

from studio_mac.api import guide

#: The guide pages of this checkout.
GUIDE_ROOT = Path(__file__).resolve().parents[2] / "docs" / "guide"


@pytest.fixture(autouse=True)
def use_this_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    """The guide of this checkout, wherever the package is installed."""

    if GUIDE_ROOT.is_dir():
        monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(GUIDE_ROOT))


def test_guide_index_answers(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert re.search(r"<h1[ >]", response.text)


def test_guide_page_answers_with_a_heading(client: TestClient) -> None:
    response = client.get("/guide/quick-create")

    assert response.status_code == 200
    assert re.search(r"<h1[ >]", response.text)
    assert "Quick Create" in response.text


def test_guide_page_links_to_the_other_pages(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    assert "/guide/photo-tools" in response.text


def test_a_name_that_is_not_a_page_name_is_not_found(client: TestClient) -> None:
    for name in ("UPPER", "with.dot", "with%20space", "under_score"):
        response = client.get("/guide/" + name)
        assert response.status_code == 404, name


def test_a_page_name_may_only_be_lowercase_words_and_dashes() -> None:
    """The name is checked before any file is looked for."""

    assert guide.PAGE_NAME.match("quick-create")
    assert guide.PAGE_NAME.match("index")
    for name in ("../secrets", "..", "a/b", "UPPER", "with space", "with.dot", ""):
        assert not guide.PAGE_NAME.match(name), name


def test_a_name_cannot_walk_out_of_the_guide(client: TestClient) -> None:
    response = client.get("/guide/sub%2F..%2Fsecret")

    assert response.status_code == 404


def test_a_missing_page_is_not_found(client: TestClient) -> None:
    response = client.get("/guide/no-such-page")

    assert response.status_code == 404


def test_raw_html_in_a_page_stays_text(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "risky.md").write_text(
        "# A page\n\n<script>alert('x')</script>\n\n"
        "Before <b>bold</b> after.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(tmp_path))

    response = client.get("/guide/risky")

    assert response.status_code == 200
    assert "<script>" not in response.text
    assert "&lt;script&gt;" in response.text
    assert "<b>bold</b>" not in response.text


def test_a_script_in_the_guide_itself_is_escaped(client: TestClient) -> None:
    response = client.get("/guide/")

    assert "<script>alert" not in response.text
