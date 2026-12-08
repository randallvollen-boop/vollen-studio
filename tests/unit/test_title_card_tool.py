"""The Title card tool: the Tools screen carries the tile, and the Mac
publishes it as a tool that runs here.

The card is drawn in the browser of the operator, and the frames of it are
made into a clip on this Mac. This file guards the publication of the tool:
the catalog of the registry, the answer of ``/api/bootstrap``, and the place
of the tile on the Tools screen.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.connectors.local_ffmpeg import LocalFfmpegConnector
from studio_mac.models import MediaType
from studio_mac.registry import TOOL_CATALOG, tool_roles

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "studio_mac" / "web"

#: The clip tools of this Mac need ffmpeg. Where it is not there, the tile
#: is published but may not run.
FFMPEG = shutil.which("ffmpeg")


def _web(name: str) -> str:
    """One file of the web folder, as text."""

    return (WEB / name).read_text(encoding="utf-8")


def _mac(settings) -> TestClient:
    """A client for a Mac that has ffmpeg on it."""

    assert FFMPEG is not None
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=str(FFMPEG))
    app = create_app(settings=settings, connectors=[connector])
    return TestClient(app, headers={"X-Studio-Request": "1"})


# --------------------------------------------------------------------------
# the catalog
# --------------------------------------------------------------------------


def test_the_catalog_carries_the_title_card() -> None:
    found = [item for item in TOOL_CATALOG if item.id == "title-card"]

    assert len(found) == 1
    card = found[0]
    assert card.label == "Title card"
    assert card.route == "#title-card"
    assert card.capability == "title_card"
    # The card becomes a clip, so it is a tool of pictures that are clips.
    assert card.media_type is MediaType.VIDEO
    assert card.hint


def test_the_title_card_takes_one_clip() -> None:
    """The frames of the card ride the job as the clip it is made of."""

    card = next(item for item in TOOL_CATALOG if item.id == "title-card")

    assert tool_roles(card) == ("source_video",)


# --------------------------------------------------------------------------
# the bootstrap
# --------------------------------------------------------------------------


def test_the_bootstrap_publishes_the_title_card(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()
    tools = {item["id"]: item for item in body["tools"]}

    assert "title-card" in tools
    assert tools["title-card"]["route"] == "#title-card"
    assert tools["title-card"]["label"] == "Title card"
    assert tools["title-card"]["capability"] == "title_card"


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_title_card_may_run_on_this_mac(settings) -> None:
    """The clip of the card is made here, so the tile says so."""

    with _mac(settings) as client:
        body = client.get("/api/bootstrap").json()

    tools = {item["id"]: item for item in body["tools"]}
    card = tools["title-card"]

    assert card["available"] is True
    assert card["reason"] is None
    assert card["connector_ids"] == ["local_ffmpeg"]


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_title_card_is_published_as_a_free_service_of_this_mac(
    settings,
) -> None:
    """The pill of the tile reads where the tool runs, and it reads here.

    The Tools screen reads the place of a tool out of the service that
    publishes it: a service of this Mac that keeps everything local and
    says no price is on this Mac.
    """

    with _mac(settings) as client:
        body = client.get("/api/bootstrap").json()

    listed = next(
        item for item in body["connectors"] if item["id"] == "local_ffmpeg"
    )

    assert listed["kind"] == "local"
    assert listed["privacy_class"] == "local_only"
    assert "$" not in str(listed["cost_hint"] or "")
    assert "paid" not in str(listed["cost_hint"] or "").lower()

    capability = next(
        one for one in listed["capabilities"] if one["id"] == "title_card"
    )
    assert capability["free"] is True


# --------------------------------------------------------------------------
# the tile on the Tools screen
# --------------------------------------------------------------------------


def test_the_title_card_is_a_tile_of_the_video_group() -> None:
    """The Tools screen groups the tiles by what you work on."""

    tools = _web("tools.js")
    groups = tools.split("const GROUPS = [", 1)[1].split("];", 1)[0]
    sections = re.findall(r"tools: \[([^\]]*)\]", groups)

    titles = re.findall(r"title: '([^']+)'", groups)
    named = dict(zip(titles, sections))

    assert "title-card" in re.findall(r"'([^']+)'", named["Video"])


def test_the_tile_of_the_title_card_carries_its_own_icon() -> None:
    app = _web("app.js")

    icons = app.split("TOOL_ICON", 1)[1].split("};", 1)[0]
    assert "'title-card': 'play'" in icons

    routes = app.split("TAB_OF_ROUTE", 1)[1].split("};", 1)[0]
    assert "'#title-card': '#tools'" in routes
