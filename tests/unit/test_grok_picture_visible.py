"""Grok's pictures stay on when the operator hides a Grok clip model.

Grok is one service made of two parts: the built-in picture part and the
manifest's clip part. Only engines the manifest declares may be hidden;
the picture part's own engine is not one of them.
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx

from studio_mac.config import Settings
from studio_mac.connectors.base import OperationRouterConnector
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.connectors.xai_grok import XaiGrokConnector
from studio_mac.providers import load_shipped_definitions
from studio_mac.registry import ConnectorRegistry


def _registry(settings: Settings, chosen: list[str] | None) -> ConnectorRegistry:
    definition = next(
        item for item in load_shipped_definitions() if item.id == "xai_grok"
    )
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(500))
    )
    pictures = XaiGrokConnector(
        settings=settings,
        client=client,
        api_key="fixture-key",
        base_url="https://api.x.ai/v1",
        model="grok-imagine-image-2.0",
        timeout_s=60,
        enabled=True,
    )
    clips = DeclarativeHttpConnector(
        definition=definition, client=client, api_key="fixture-key", custom=False
    )
    preferences = SimpleNamespace(
        service_models=None if chosen is None else {"xai_grok": chosen}
    )
    return ConnectorRegistry(
        [OperationRouterConnector([pictures, clips])],
        settings=settings,
        preferences_provider=lambda: preferences,
        definitions=[definition],
    )


def _capabilities(registry: ConnectorRegistry) -> dict[str, list[str]]:
    grok = next(item for item in registry.public_connectors() if item.id == "xai_grok")
    return {
        capability.id: [engine.id for engine in capability.engines]
        for capability in grok.capabilities
    }


def test_hiding_a_clip_model_keeps_the_pictures(settings: Settings) -> None:
    published = _capabilities(_registry(settings, ["standard"]))

    assert "t2i" in published
    assert "edit" in published
    # The manifest's own engines are still filtered as chosen.
    assert "lite" not in published["t2v"]
    assert "standard" in published["t2v"]


def test_nothing_chosen_shows_pictures_and_clips(settings: Settings) -> None:
    published = _capabilities(_registry(settings, None))

    assert {"t2i", "edit", "t2v", "refs"} <= set(published)


def test_the_picture_engine_is_visible(settings: Settings) -> None:
    registry = _registry(settings, ["standard"])

    assert "default" in (registry.visible_engines("xai_grok") or set())


def test_switching_grok_on_after_start_reaches_both_parts(settings: Settings) -> None:
    """Grok is a picture part and a clip part held by one router: the
    Enabled switch flipped in Settings reaches both, without a restart."""

    definition = next(
        item for item in load_shipped_definitions() if item.id == "xai_grok"
    )
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(500))
    )
    pictures = XaiGrokConnector(
        settings=settings, client=client, api_key="fixture-key",
        base_url="https://api.x.ai/v1", model="grok-imagine-image-2.0",
        timeout_s=60, enabled=False,
    )
    clips = DeclarativeHttpConnector(
        definition=definition.model_copy(update={"enabled": False}),
        client=client, api_key="fixture-key", custom=False,
    )
    router = OperationRouterConnector([pictures, clips])
    assert router.spec.configured is False
    router.use_enabled(True)
    assert router.spec.enabled is True
    assert router.spec.configured is True
    router.use_enabled(False)
    assert router.spec.configured is False
