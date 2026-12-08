"""The settings of an edition: the rows of the services it has.

An edition says which services this Mac has. The settings screen shows
the rows of those and of no other, and a picture service that is not
among them is not asked anything at all: its section is left out and
no probe of it is made.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from studio_mac import app as app_module
from studio_mac.models import ConnectorKind, ConnectorState, MediaType, PrivacyClass
from studio_mac.registry import CapabilitySpec, ConnectorSpec, EngineSpec

EDITIONS_DIR = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "editions"

#: The edition of the ChatGPT picture edits.
PICTURE_EDITS = EDITIONS_DIR / "chatgpt-picture-edits.json"

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}


class ComfyConnector:
    """The picture service of this Mac, and the probes it was asked for."""

    def __init__(self, spec: ConnectorSpec) -> None:
        self.spec = spec
        self.probed: int = 0

    async def models_status(self) -> list[dict[str, Any]]:
        self.probed += 1
        return []


def _spec(connector_id: str, label: str, *, enabled: bool = True) -> ConnectorSpec:
    """A picture service, on or off."""

    return ConnectorSpec(
        id=connector_id,
        label=label,
        kind=ConnectorKind.LOCAL if connector_id.endswith("comfy") else ConnectorKind.API,
        privacy_class=PrivacyClass.LOCAL_ONLY,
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
        cost_hint="This Mac",
        latency_hint=None,
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


def _client(settings, connectors) -> TestClient:
    app = app_module.create_app(settings=settings, connectors=list(connectors))
    return TestClient(app, headers=HEAD)


def _edition(settings, path: Path):
    """The settings of a Mac that has an edition."""

    return dataclasses.replace(settings, edition_path=str(path))


# -- the rows ----------------------------------------------------------------


def test_the_service_rows_are_the_ones_of_the_edition(settings) -> None:
    """A service that is not among them has no row at all."""

    connectors = [
        ComfyConnector(_spec("local_comfy", "This Mac")),
        ComfyConnector(_spec("openai", "OpenAI")),
    ]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/settings").json()

    rows = body["services"]
    assert [row["id"] for row in rows] == ["openai"]
    assert all(not row["key_only"] for row in rows)


def test_the_runtime_rows_are_the_ones_of_the_edition(settings) -> None:
    """The runtime file is published for the services that are there."""

    connectors = [
        ComfyConnector(_spec("local_comfy", "This Mac")),
        ComfyConnector(_spec("openai", "OpenAI")),
    ]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/settings").json()

    assert [row["id"] for row in body["runtime"]["services"]] == ["openai"]


def test_the_model_catalogs_are_the_ones_of_the_edition(settings) -> None:
    """The models of a service that is not there are not published."""

    connectors = [
        ComfyConnector(_spec("local_comfy", "This Mac")),
        ComfyConnector(_spec("openai", "OpenAI")),
    ]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/settings").json()

    for row in body["service_models"]:
        assert row["service_id"] == "openai", row["service_id"]


def test_without_an_edition_every_row_is_published(settings) -> None:
    """A Mac with no edition is the whole product."""

    connectors = [
        ComfyConnector(_spec("local_comfy", "This Mac")),
        ComfyConnector(_spec("openai", "OpenAI")),
    ]
    with _client(settings, connectors) as client:
        body = client.get("/api/settings").json()

    rows = {row["id"] for row in body["services"]}
    assert "local_comfy" in rows
    assert "openai" in rows
    # The services that carry a key and have no service of their own are
    # published too, as they always were.
    assert any(row["key_only"] for row in body["services"])
    assert body["comfy"] is not None
    assert body["machine"] is not None


# -- the picture service ----------------------------------------------------


def test_the_sections_of_an_excluded_picture_service_are_left_out(settings) -> None:
    """The picture service that is not there is not asked anything."""

    comfy = ComfyConnector(_spec("local_comfy", "This Mac"))
    connectors = [comfy, ComfyConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        body = client.get("/api/settings").json()

    assert body["comfy"] is None
    assert body["machine"] is None
    assert body["models"] == []
    assert comfy.probed == 0, "the picture service was asked for its files"


def test_without_an_edition_the_picture_service_is_asked(settings) -> None:
    """Without an edition the picture service is asked, as it always was."""

    comfy = ComfyConnector(_spec("local_comfy", "This Mac"))
    connectors = [comfy, ComfyConnector(_spec("openai", "OpenAI"))]
    with _client(settings, connectors) as client:
        body = client.get("/api/settings").json()

    assert comfy.probed == 1
    assert body["comfy"] is not None


def test_the_edition_of_the_settings_is_the_one_of_the_file(settings, tmp_path: Path) -> None:
    """A file of the operator's own is read the way it is written."""

    path = tmp_path / "edition.json"
    path.write_text(
        json.dumps(
            {
                "services": ["xai_grok"],
                "screens": ["create", "settings"],
                "start_screen": "create",
            }
        ),
        encoding="utf-8",
    )
    connectors = [
        ComfyConnector(_spec("local_comfy", "This Mac")),
        ComfyConnector(_spec("xai_grok", "Grok Imagine (xAI)")),
    ]
    with _client(_edition(settings, path), connectors) as client:
        body = client.get("/api/settings").json()

    assert [row["id"] for row in body["services"]] == ["xai_grok"]
    assert [row["id"] for row in body["runtime"]["services"]] == ["xai_grok"]


# -- the guards of the write endpoints --------------------------------------


def test_a_change_outside_the_edition_is_refused_before_anything_is_written(
    settings, monkeypatch
) -> None:
    """Runtime, key and custom-provider writes for a service outside the
    edition answer 400 and never reach the file or the keystore."""

    from studio_mac import keystore

    touched: list[str] = []

    async def no_key_access(*args, **kwargs):
        touched.append("keystore")
        return None

    for name in ("read_key", "write_key", "delete_key"):
        if hasattr(keystore, name):
            monkeypatch.setattr(keystore, name, no_key_access)

    connectors = [ComfyConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        before = client.get("/api/settings").json()
        refused = [
            client.patch("/api/settings/runtime",
                         json={"services": {"xai_grok": {"enabled": True}}}),
            client.patch("/api/settings/runtime",
                         json={"services": {"openai": {"enabled": True},
                                            "xai_grok": {"enabled": True}}}),
            client.put("/api/settings/services/xai_grok/key", json={"key": "k" * 20}),
            client.delete("/api/settings/services/xai_grok/key"),
            client.post("/api/settings/services/xai_grok/check"),
            client.post("/api/settings/providers", json={"id": "mine"}),
            client.post("/api/settings/providers/test", json={"base_url": "https://x"}),
        ]
        after = client.get("/api/settings").json()

    for response in refused:
        assert response.status_code == 400, response.text
        assert "Not part of this edition." in response.text
    assert touched == []
    # The mixed request changed nothing, not even the allowed half.
    assert before["runtime"] == after["runtime"]


def test_no_edition_leaves_the_writes_alone(settings) -> None:
    connectors = [ComfyConnector(_spec("openai", "OpenAI"))]
    with _client(settings, connectors) as client:
        response = client.patch("/api/settings/runtime",
                                json={"services": {"openai": {"enabled": True}}})
    assert response.status_code == 200, response.text


def test_custom_chat_discovery_and_comfy_test_are_refused_outside_the_edition(settings) -> None:
    connectors = [ComfyConnector(_spec("openai", "OpenAI"))]
    with _client(_edition(settings, PICTURE_EDITS), connectors) as client:
        for response in (
            client.post("/api/advisor/custom/models", json={"base_url": "https://example.com"}),
            client.post("/api/settings/comfy/test", json={"service_id": "local_comfy", "url": "http://127.0.0.1:8188"}),
        ):
            assert response.status_code == 400, response.text
            assert "Not part of this edition." in response.text
