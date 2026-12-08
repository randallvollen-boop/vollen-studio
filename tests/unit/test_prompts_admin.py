"""The administrator prompt catalog persists only known text overrides."""

from __future__ import annotations

from fastapi.testclient import TestClient

from studio_mac import advisor
from studio_mac.editable_prompts import catalog

HEAD = {"X-Studio-Request": "1"}


def _items(client: TestClient) -> dict[str, dict]:
    response = client.get("/api/settings/prompts")
    assert response.status_code == 200, response.text
    return {item["id"]: item for item in response.json()["prompts"]}


def test_get_publishes_every_catalog_item_once_in_the_required_groups(client: TestClient) -> None:
    body = client.get("/api/settings/prompts").json()
    assert [item["id"] for item in body["prompts"]] == [item.id for item in catalog()]
    assert {item["group"] for item in body["prompts"]} == {
        "Advisor", "Describe", "Agent", "Recipes"
    }
    assert "ANSWER_FORMAT" not in " ".join(item["id"] for item in body["prompts"])
    assert advisor.ANSWER_FORMAT in body["advisor_preview"]


def test_patch_is_atomic_and_blank_or_default_resets(client: TestClient) -> None:
    saved = client.patch("/api/settings/prompts", headers=HEAD, json={"changes": {
        "advisor.rules": "A custom rule.\n",
        "agent.system": "A custom agent system.",
    }})
    assert saved.status_code == 200, saved.text
    items = {item["id"]: item for item in saved.json()["prompts"]}
    assert items["advisor.rules"]["value"] == "A custom rule.\n"
    assert items["advisor.rules"]["changed"] is True
    assert items["agent.system"]["changed"] is True

    reset = client.patch("/api/settings/prompts", headers=HEAD, json={"changes": {
        "advisor.rules": " \n\t", "agent.system": items["agent.system"]["default"],
    }})
    assert reset.status_code == 200, reset.text
    items = {item["id"]: item for item in reset.json()["prompts"]}
    assert items["advisor.rules"]["changed"] is False
    assert items["agent.system"]["changed"] is False


def test_patch_refuses_unknown_nul_and_overlong_text(client: TestClient) -> None:
    for changes in (
        {"not.a.prompt": "x"}, {"advisor.rules": "x\x00y"},
        {"advisor.rules": "x" * 12_001},
    ):
        response = client.patch("/api/settings/prompts", headers=HEAD, json={"changes": changes})
        assert response.status_code == 422


def test_legacy_advisor_text_is_migrated_on_first_prompt_patch(client: TestClient) -> None:
    legacy = "The earlier custom Advisor text."
    response = client.patch("/api/preferences", headers=HEAD, json={"advisor": {"rules": legacy}})
    assert response.status_code == 200, response.text
    assert _items(client)["advisor.rules"]["value"] == legacy

    saved = client.patch("/api/settings/prompts", headers=HEAD, json={"changes": {"agent.system": "Agent text"}})
    assert saved.status_code == 200, saved.text
    assert {item["id"]: item for item in saved.json()["prompts"]}["advisor.rules"]["value"] == legacy


def test_reset_of_a_legacy_advisor_prompt_uses_the_shipped_default(client: TestClient) -> None:
    legacy = "The old custom Advisor rule."
    assert client.patch("/api/preferences", headers=HEAD, json={"advisor": {"rules": legacy}}).status_code == 200
    default = _items(client)["advisor.rules"]["default"]
    reset = client.patch(
        "/api/settings/prompts", headers=HEAD, json={"changes": {"advisor.rules": default}}
    )
    item = {entry["id"]: entry for entry in reset.json()["prompts"]}["advisor.rules"]
    assert item["value"] == default
    assert item["changed"] is False
