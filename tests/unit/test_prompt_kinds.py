"""The kind carried by a saved prompt through the public API."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_preset_create_update_carry_kind(client: TestClient) -> None:
    created = client.post(
        "/api/presets",
        json={"name": "Moving portrait", "prompt": "A person turns.", "kind": "video"},
    )
    assert created.status_code == 201
    item = created.json()
    assert item["kind"] == "video"

    unchanged = client.patch(
        "/api/presets/" + item["preset_id"],
        json={"name": "Moving portrait", "prompt": "A person turns slowly."},
    )
    assert unchanged.status_code == 200
    assert unchanged.json()["kind"] == "video"

    changed = client.patch(
        "/api/presets/" + item["preset_id"],
        json={"name": "Still portrait", "prompt": "A person at rest.", "kind": "picture"},
    )
    assert changed.status_code == 200
    assert changed.json()["kind"] == "picture"

    defaulted = client.post(
        "/api/presets",
        json={"name": "Imported wording", "prompt": "A quiet landscape."},
    )
    assert defaulted.status_code == 201
    assert defaulted.json()["kind"] == "picture"


def test_preset_kind_rejects_other_values(client: TestClient) -> None:
    response = client.post(
        "/api/presets",
        json={"name": "Wrong kind", "prompt": "Words.", "kind": "sound"},
    )
    assert response.status_code == 422
