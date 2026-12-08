from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from studio_mac import provider_models
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.models import Preferences
from studio_mac.providers import load_shipped_definitions
from studio_mac.registry import ConnectorRegistry


def _venice_registry(selection: dict[str, list[str]] | None = None) -> ConnectorRegistry:
    """A registry with one service: the one of the Venice manifest."""

    # The manifest ships Venice switched off, and since 453174c9 a switched-off
    # service is not published at all: this test is about its models, so it
    # is switched on here.
    definition = next(
        item for item in load_shipped_definitions() if item.id == "venice"
    ).model_copy(update={"enabled": True})
    connector = DeclarativeHttpConnector(
        definition=definition,
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={})
            )
        ),
        api_key="fixture-key",
        custom=False,
    )
    connector.use_enabled(True)
    preferences = Preferences(service_models=selection or {})
    return ConnectorRegistry(
        [connector],
        preferences_provider=lambda: preferences,
        definitions=[definition],
    )


def _capabilities(registry: ConnectorRegistry) -> dict:
    """The published capabilities of the Venice service."""

    venice = [
        item for item in registry.public_connectors() if item.id == "venice"
    ][0]
    return {
        item["id"]: item
        for item in venice.model_dump(mode="json")["capabilities"]
    }


def test_registry_is_bootstrap_authority(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()
    connectors = {item["id"]: item for item in body["connectors"]}
    tools = {item["id"]: item for item in body["tools"]}

    assert connectors["local_comfy"]["kind"] == "local"
    assert connectors["browser_upscale"]["kind"] == "browser"
    assert tools["quick"]["available"] is True
    assert tools["upscale"]["connector_ids"] == ["browser_upscale"]


def test_standard_is_visible_but_greyed(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()
    local = next(c for c in body["connectors"] if c["id"] == "local_comfy")
    t2i = next(c for c in local["capabilities"] if c["id"] == "t2i")
    standard = next(e for e in t2i["engines"] if e["id"] == "standard")

    assert standard["proven"] is False
    assert standard["unavailable_reason"]


def test_turbo_proven_sizes_are_exact(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()
    local = next(c for c in body["connectors"] if c["id"] == "local_comfy")
    t2i = next(c for c in local["capabilities"] if c["id"] == "t2i")
    turbo = next(e for e in t2i["engines"] if e["id"] == "turbo")

    assert {
        (s["width"], s["height"], s["proven"])
        for s in turbo["sizes"]
    } == {
        (832, 1216, True),
        (1024, 1024, True),
        (1216, 832, True),
    }


def test_bootstrap_contains_no_keys_prompts_or_filenames(client: TestClient) -> None:
    text = json.dumps(client.get("/api/bootstrap").json()).lower()
    for forbidden in (
        "minimax_api_key",
        "authorization",
        "bearer ",
        "positive_prompt",
        "negative_prompt",
        "filename",
    ):
        assert forbidden not in text


def test_web_has_no_engine_or_provider_authority() -> None:
    web = Path(__file__).resolve().parents[2] / "studio_mac" / "web"
    exempt = {"upscale-quick.js", "README.md"}
    forbidden = (
        "qwen", "gguf", "minimax", "gemini", "seedance",
        "api.minimax.io", "ws-01",
        # The providers and the models of the manifests: the browser is
        # told what they are, and it holds none of them.
        "venice", "openai", "flux-2", "seedream", "krea-2", "recraft",
        "ideogram", "nano-banana", "venice_sd35", "gpt-image",
    )

    violations: list[str] = []
    for path in web.rglob("*"):
        if not path.is_file() or path.name in exempt:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        for needle in forbidden:
            if needle in text:
                violations.append(f"{path.name}: {needle}")

    assert violations == []


def test_only_the_chosen_models_are_published() -> None:
    capabilities = _capabilities(_venice_registry({"venice": ["venice_sd35"]}))

    pictures = capabilities["t2i"]
    assert [engine["id"] for engine in pictures["engines"]] == ["venice_sd35"]
    assert "edit" not in capabilities
    # A work whose every engine was hidden is not published at all.
    assert "t2v" not in capabilities
    assert "i2v" not in capabilities


def test_every_model_is_published_when_nothing_is_chosen() -> None:
    capabilities = _capabilities(_venice_registry())

    pictures = capabilities["t2i"]
    assert "venice_sd35" in [engine["id"] for engine in pictures["engines"]]
    assert "nano_banana_2" in [engine["id"] for engine in pictures["engines"]]
    clips = capabilities["t2v"]
    assert clips["engines"]


def test_the_engine_ids_do_not_move_when_the_prices_change() -> None:
    definitions = load_shipped_definitions()
    before = provider_models.catalog_for_service("venice", definitions, {})
    live = [
        {
            "id": "venice-sd35",
            "label": "Venice SD 3.5",
            "price_ticks": 200000000,
            "available": True,
        }
    ]
    after = provider_models.catalog_for_service("venice", definitions, {}, live)

    assert [item.engine_id for item in before] == [
        item.engine_id for item in after
    ]
    sd35 = [item for item in after if item.engine_id == "venice_sd35"][0]
    assert sd35.price_display == "$0.02"
    assert sd35.price_source == "live"
