"""The bootstrap carries the catalog, and a broken catalog stops the studio.

The catalog is read once, at the start of the product, and published
with the bootstrap: the browser routes with the table of the studio and
not with a copy of its own. A catalog that is not exactly right stops
the studio before it writes anything.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio_mac import app as app_module
from studio_mac import outcomes as outcomes_module
from studio_mac.models import ConnectorKind, ConnectorState, MediaType, PrivacyClass
from studio_mac.registry import CapabilitySpec, ConnectorSpec, EngineSpec

CATALOG = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "outcomes.json"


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


def _client(settings, connectors) -> TestClient:
    app = app_module.create_app(settings=settings, connectors=list(connectors))
    return TestClient(app, headers={"X-Studio-Request": "1"})


def test_outcomes_load_once_and_round_trip(settings, monkeypatch) -> None:
    """The catalog is read once, and every bootstrap says the same."""

    read = []
    loader = app_module.load_outcomes

    def counted(*args, **kwargs):
        read.append(1)
        return loader(*args, **kwargs)

    monkeypatch.setattr(app_module, "load_outcomes", counted)
    with _client(settings, [FakeConnector(_spec("meta_muse", "Muse (Meta)"))]) as client:
        first = client.get("/api/bootstrap").json()
        second = client.get("/api/bootstrap").json()

    assert len(read) == 1, "the catalog is read once, at the start"
    shipped = json.loads(CATALOG.read_text(encoding="utf-8"))
    assert first["outcomes"] == shipped, "the catalog is published as it is"
    assert second["outcomes"] == first["outcomes"]
    for outcome in first["outcomes"]:
        assert outcome["id"]
        assert outcome["default"] in outcome["capabilities"]


def test_publication_keeps_existing_service_semantics(settings) -> None:
    """The rules of the services are the ones of before: a service that is
    off is not published, and the catalog is not touched by it."""

    connectors = [
        FakeConnector(_spec("meta_muse", "Muse (Meta)")),
        FakeConnector(_spec("seedance", "Seedance video", enabled=False)),
    ]
    with _client(settings, connectors) as client:
        body = client.get("/api/bootstrap").json()

    published = [item["id"] for item in body["connectors"]]
    assert "meta_muse" in published
    assert "seedance" not in published
    assert body["outcomes"] == json.loads(CATALOG.read_text(encoding="utf-8"))


async def test_invalid_outcomes_abort_before_runtime_setup(
    settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A catalog that is not exactly right is never started with."""

    broken = tmp_path / "broken-outcomes.json"
    broken.write_text(json.dumps([{"id": "one"}]), encoding="utf-8")
    monkeypatch.setattr(outcomes_module, "SHIPPED_OUTCOMES_PATH", broken)

    app = app_module.create_app(
        settings=settings,
        connectors=[FakeConnector(_spec("meta_muse", "Muse (Meta)"))],
    )
    with pytest.raises(ValueError) as caught:
        async with app.router.lifespan_context(app):
            pass

    message = str(caught.value)
    assert message.startswith("outcomes.json"), message
    assert "name" in message, message
    # Nothing was made before the catalog was read: no folders, no
    # database, no connectors.
    assert not settings.data_root.exists()
