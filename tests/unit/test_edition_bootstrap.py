"""An edition cuts the studio down: what it builds, what it says.

The services of an edition are built and the others are not: the
factory of a service that is not among them is never called. The
catalog of outcomes is cut down with it, the tools of the screens that
are not there are not published, and the edition itself is published
with the bootstrap, so that the browser knows what this Mac is.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import app as app_module
from studio_mac.models import ConnectorKind, ConnectorState, MediaType, PrivacyClass
from studio_mac.registry import TOOL_CATALOG, CapabilitySpec, ConnectorSpec, EngineSpec

CATALOG = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "outcomes.json"
EDITIONS_DIR = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "editions"

#: The edition of the ChatGPT picture edits.
PICTURE_EDITS = EDITIONS_DIR / "chatgpt-picture-edits.json"


class FakeConnector:
    """A connector that answers without a network."""

    def __init__(self, spec: ConnectorSpec) -> None:
        self.spec = spec


def _spec(connector_id: str, label: str, *, enabled: bool = True) -> ConnectorSpec:
    """A picture service, on or off."""

    return ConnectorSpec(
        id=connector_id,
        label=label,
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=(
            CapabilitySpec(
                id="t2i",
                media_type=MediaType.IMAGE,
                min_refs=0,
                max_refs=0,
                engines=(
                    EngineSpec(
                        id="image",
                        label="Image",
                        capabilities=frozenset({"t2i"}),
                        sizes=(),
                        min_refs=0,
                        max_refs=0,
                    ),
                ),
            ),
        ),
        configured=True,
        enabled=enabled,
        key_present=True,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="Paid provider",
        latency_hint=None,
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


def _client(settings, connectors=None) -> TestClient:
    """A client of a Mac with the given connectors.

    ``None`` for the connectors means that this Mac builds its own.
    """

    app = app_module.create_app(
        settings=settings,
        connectors=list(connectors) if connectors is not None else None,
    )
    return TestClient(app, headers={"X-Studio-Request": "1"})


def _edition(settings, path: Path):
    """The settings of a Mac that has an edition."""

    return dataclasses.replace(settings, edition_path=str(path))


def _write_edition(tmp_path: Path, document: dict[str, Any]) -> Path:
    path = tmp_path / "edition.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


# -- what is built ----------------------------------------------------------


async def test_the_factory_of_an_excluded_service_is_never_called(
    settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The factory is not called at all: the service is not there."""

    called: list[str] = []

    def sentinel():
        called.append("local_comfy")
        raise AssertionError("the factory of an excluded service was called")

    def factories(settings, client, preferences_provider, lora_lookup, **kwargs):
        return {"local_comfy": sentinel}

    async def no_secrets(definitions):
        return {}

    monkeypatch.setattr(app_module, "_factories", factories)
    monkeypatch.setattr(app_module, "definition_secrets", no_secrets)

    app = app_module.create_app(settings=_edition(settings, PICTURE_EDITS))
    async with app.router.lifespan_context(app):
        held = [spec.id for spec in app.state.registry.public_specs()]

    assert called == [], "the factory of an excluded service was called"
    assert "local_comfy" not in held


async def test_without_an_edition_the_factory_is_called(
    settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without an edition every service is built: the filter is the
    edition and nothing else."""

    called: list[str] = []

    def sentinel():
        called.append("local_comfy")
        raise AssertionError("the factory was called")

    def factories(settings, client, preferences_provider, lora_lookup, **kwargs):
        return {"local_comfy": sentinel}

    async def no_secrets(definitions):
        return {}

    monkeypatch.setattr(app_module, "_factories", factories)
    monkeypatch.setattr(app_module, "definition_secrets", no_secrets)

    app = app_module.create_app(settings=settings)
    with pytest.raises(AssertionError):
        async with app.router.lifespan_context(app):
            pass

    assert called == ["local_comfy"]


def test_an_excluded_service_is_absent_from_the_bootstrap(settings) -> None:
    """The service of an edition is not published: it is not here."""

    connectors = [
        FakeConnector(_spec("local_comfy", "This Mac")),
        FakeConnector(_spec("openai", "OpenAI")),
    ]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/bootstrap").json()

    published = [item["id"] for item in body["connectors"]]
    assert "local_comfy" not in published
    assert "openai" in published


def test_without_an_edition_every_service_is_published(settings) -> None:
    """A Mac with no edition is the whole product."""

    connectors = [
        FakeConnector(_spec("local_comfy", "This Mac")),
        FakeConnector(_spec("openai", "OpenAI")),
    ]
    with _client(settings, connectors) as client:
        body = client.get("/api/bootstrap").json()

    published = [item["id"] for item in body["connectors"]]
    assert "local_comfy" in published
    assert "openai" in published


# -- what is published ------------------------------------------------------


def test_the_edition_is_published_with_the_bootstrap(settings) -> None:
    """The browser is told what this Mac is."""

    connectors = [FakeConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/bootstrap").json()

    assert body["edition"] == {
        "services": ["openai"],
        "screens": ["photo-edits", "gallery", "settings"],
        "start_screen": "photo-edits",
    }


def test_without_an_edition_the_payload_is_the_one_of_before(settings) -> None:
    """Nothing is added but the field of the edition, and it is empty."""

    connectors = [
        FakeConnector(_spec("local_comfy", "This Mac")),
        FakeConnector(_spec("openai", "OpenAI")),
    ]
    with _client(settings, connectors) as client:
        body = client.get("/api/bootstrap").json()

    assert body["edition"] is None
    assert body["outcomes"] == json.loads(CATALOG.read_text(encoding="utf-8"))
    assert [item["id"] for item in body["tools"]] == [
        item.id for item in TOOL_CATALOG
    ]


def test_the_tools_of_the_screens_that_are_not_there_are_not_published(settings) -> None:
    """A tool is published when the screen of it is one of the screens."""

    connectors = [FakeConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/bootstrap").json()

    assert [item["id"] for item in body["tools"]] == ["gallery", "photo-edits"]
    assert {item["route"] for item in body["tools"]} == {"#gallery", "#photo-edits"}


# -- the catalog of outcomes -------------------------------------------------


def test_the_outcomes_are_the_ones_of_the_screens_of_the_edition(settings) -> None:
    """A row of a screen this Mac does not have is not published."""

    connectors = [FakeConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/bootstrap").json()

    screens = {row["screen"].lstrip("#") for row in body["outcomes"]}
    assert screens == {"photo-edits"}
    assert body["outcomes"], "the rows of the screens that are there are published"


def test_the_other_ways_of_a_row_are_the_ones_of_the_services(settings, tmp_path: Path) -> None:
    """A way of a row that is done on another service is not offered."""

    edition = _write_edition(
        tmp_path,
        {
            "services": ["seedance"],
            "screens": ["edit-video"],
            "start_screen": "edit-video",
        },
    )
    connectors = [FakeConnector(_spec("seedance", "Seedance video"))]
    with _client(_edition(settings, edition), connectors) as client:
        body = client.get("/api/bootstrap").json()

    kept = {row["id"]: row for row in body["outcomes"]}
    assert "character_swap" in kept, "the row of the screen that is there is kept"
    assert all(not row.get("also") for row in body["outcomes"])


def test_a_row_keeps_the_ways_of_the_services_that_are_there(settings, tmp_path: Path) -> None:
    """A way that is done on a service of the edition is still offered."""

    edition = _write_edition(
        tmp_path,
        {
            "services": ["seedance", "xai_grok"],
            "screens": ["edit-video"],
            "start_screen": "edit-video",
        },
    )
    connectors = [
        FakeConnector(_spec("seedance", "Seedance video")),
        FakeConnector(_spec("xai_grok", "Grok Imagine (xAI)")),
    ]
    with _client(_edition(settings, edition), connectors) as client:
        body = client.get("/api/bootstrap").json()

    kept = {row["id"]: row for row in body["outcomes"]}
    others = [
        other["connector"]
        for row in body["outcomes"]
        for other in row.get("also") or []
    ]
    assert others, "the other ways of the rows are still published"
    assert set(others) <= {"seedance", "xai_grok"}
    assert kept["character_swap"].get("also"), kept["character_swap"]


def test_the_catalog_itself_is_never_written_to(settings) -> None:
    """The rows that are published are copies: the catalog is whole."""

    before = CATALOG.read_text(encoding="utf-8")
    connectors = [FakeConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/bootstrap").json()

    assert CATALOG.read_text(encoding="utf-8") == before
    catalog_ids = {row["id"] for row in json.loads(before)}
    assert {row["id"] for row in body["outcomes"]} <= catalog_ids


# -- the tasks an edition took away -------------------------------------------


def test_a_task_of_a_screen_that_is_not_there_is_named_and_nothing_else(
    settings,
) -> None:
    """The task is named, so that the Agent can say it is not here.

    It carries nothing that could be made: no screen, no capabilities,
    no engines and no other way of doing it.
    """

    connectors = [FakeConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/bootstrap").json()

    gone = {row["id"]: row for row in body["excluded_outcomes"]}
    assert "picture_from_words" in gone, "the task of a screen that is not there"
    for row in body["excluded_outcomes"]:
        assert set(row) == {"id", "name", "words"}, row
        assert row["name"], row
        assert row["words"], row
    published = {row["id"] for row in body["outcomes"]}
    assert not published & set(gone), "a task that is not here is not published"


def test_a_task_of_a_screen_that_is_there_is_never_excluded(settings) -> None:
    """The tasks of the screens of this Mac are here, all of them."""

    connectors = [FakeConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/bootstrap").json()

    gone = {row["id"] for row in body["excluded_outcomes"]}
    published = {row["id"] for row in body["outcomes"]}
    assert published
    assert not published & gone


def test_a_way_of_a_task_on_a_service_that_is_not_there_does_not_exclude_it(
    settings, tmp_path: Path
) -> None:
    """The other way of a task is done on a service of its own.

    A service that this Mac does not have takes that way away, and not
    the task: the task is still done on the service that is here.
    """

    edition = _write_edition(
        tmp_path,
        {
            "services": ["seedance"],
            "screens": ["edit-video", "settings"],
            "start_screen": "edit-video",
        },
    )
    connectors = [FakeConnector(_spec("seedance", "Seedance video"))]
    with _client(_edition(settings, edition), connectors) as client:
        body = client.get("/api/bootstrap").json()

    gone = {row["id"] for row in body["excluded_outcomes"]}
    kept = {row["id"]: row for row in body["outcomes"]}
    assert "character_swap" in kept, "the task is still here"
    assert "character_swap" not in gone, "the task is not taken away"


def test_without_an_edition_no_task_is_excluded(settings) -> None:
    """A Mac with no edition is the whole product: nothing is taken away."""

    connectors = [FakeConnector(_spec("local_comfy", "This Mac"))]
    with _client(settings, connectors) as client:
        body = client.get("/api/bootstrap").json()

    assert body["excluded_outcomes"] == []
    assert body["outcomes"] == json.loads(CATALOG.read_text(encoding="utf-8"))
