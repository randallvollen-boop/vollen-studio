"""The edges of recipe takes: forged state, a pause-only edit, bad keeps."""

from __future__ import annotations

import time

from tests.unit.test_recipe_driver import _wait_client_recipe, recipe_client


def _cards() -> list[dict]:
    return [
        {
            "card_id": "source",
            "type": "picture",
            "title": "Source",
            "pause_after": True,
            "request": {
                "connector_id": "recipe_fake",
                "capability": "t2i",
                "engine_id": "fake",
            },
            "inputs": [],
        },
        {
            "card_id": "downstream",
            "type": "picture",
            "title": "Uses source",
            "request": {
                "connector_id": "recipe_fake",
                "capability": "edit",
                "engine_id": "fake",
            },
            "inputs": [{"role": "reference_image", "from_card": "source"}],
        },
    ]


def _create(client, cards=None) -> str:
    response = client.post(
        "/api/recipes", json={"name": "Takes", "cards": cards or _cards()}
    )
    assert response.status_code == 201, response.text
    return response.json()["recipe_id"]


def _run(client, recipe_id, **payload):
    response = client.post(f"/api/recipes/{recipe_id}/run", json=payload)
    assert response.status_code == 200, response.text
    return _wait_client_recipe(client, recipe_id)


def test_a_client_cannot_forge_the_state_of_a_card(recipe_client) -> None:
    client, connector, _, _ = recipe_client
    cards = _cards()
    cards[0]["takes"] = [
        {
            "take_id": "made-up",
            "job_id": "made-up",
            "output": {"job_id": "made-up"},
            "completed_at": "2026-01-01T00:00:00Z",
        }
    ]
    cards[0]["selected_take_id"] = "made-up"
    cards[0]["status"] = "done"
    cards[0]["job_id"] = "made-up"
    cards[0]["output"] = {"job_id": "made-up"}
    recipe_id = _create(client, cards)

    card = client.get(f"/api/recipes/{recipe_id}").json()["cards"][0]
    assert card["takes"] == []
    assert card["selected_take_id"] is None
    assert card["status"] == "waiting"
    assert card["job_id"] is None
    assert card["output"] is None

    done = _run(client, recipe_id)
    history = done["cards"][0]["takes"]
    done["cards"][0]["takes"] = cards[0]["takes"]
    done["cards"][0]["selected_take_id"] = "made-up"
    done["cards"][0]["output"] = {"job_id": "made-up"}
    updated = client.put(f"/api/recipes/{recipe_id}", json={
        "name": done["name"], "revision": done["revision"], "cards": done["cards"]})
    assert updated.status_code == 200, updated.text
    assert updated.json()["cards"][0]["takes"] == history
    assert updated.json()["cards"][0]["output"] == history[0]["output"]


def test_a_pause_only_edit_keeps_the_result_and_the_wait(recipe_client) -> None:
    client, connector, _, _ = recipe_client
    recipe_id = _create(client)
    paused = _run(client, recipe_id)
    source = paused["cards"][0]
    assert paused["paused_after_card_id"] == "source"

    cards = [dict(card) for card in paused["cards"]]
    cards[0]["pause_after"] = False
    response = client.put(
        f"/api/recipes/{recipe_id}",
        json={
            "name": paused["name"],
            "revision": paused["revision"],
            "cards": cards,
        },
    )
    assert response.status_code == 200, response.text
    toggled = response.json()
    assert toggled["paused_after_card_id"] == "source"
    assert toggled["cards"][0]["status"] == "done"
    assert toggled["cards"][0]["output"] == source["output"]
    assert toggled["cards"][0]["takes"] == source["takes"]
    assert toggled["cards"][0]["selected_take_id"] == source["selected_take_id"]


def test_keeping_a_result_that_is_not_there_is_refused(recipe_client) -> None:
    client, connector, _, _ = recipe_client
    recipe_id = _create(client)
    paused = _run(client, recipe_id)
    take_id = paused["cards"][0]["selected_take_id"]

    missing = client.post(
        f"/api/recipes/{recipe_id}/cards/source/keep", json={"take_id": "no-such-take"}
    )
    assert missing.status_code == 422, missing.text
    assert missing.json()["code"] == "recipe_invalid"

    no_card = client.post(
        f"/api/recipes/{recipe_id}/cards/nowhere/keep", json={"take_id": take_id}
    )
    assert no_card.status_code == 422, no_card.text
    assert no_card.json()["code"] == "recipe_invalid"

    no_recipe = client.post(
        "/api/recipes/no-such-recipe/cards/source/keep", json={"take_id": take_id}
    )
    assert no_recipe.status_code == 404, no_recipe.text
    assert no_recipe.json()["code"] == "recipe_not_found"

    extra = client.post(
        f"/api/recipes/{recipe_id}/cards/source/keep",
        json={"take_id": take_id, "output": {"job_id": "made-up"}},
    )
    assert extra.status_code == 422, extra.text


def test_a_running_recipe_takes_no_keep(recipe_client) -> None:
    client, connector, _, _ = recipe_client
    connector.hold = True
    recipe_id = _create(client)
    client.post(f"/api/recipes/{recipe_id}/run", json={})
    for _ in range(200):
        if connector.contexts:
            break
        time.sleep(0.01)
    refused = client.post(
        f"/api/recipes/{recipe_id}/cards/source/keep", json={"take_id": "job-1"}
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "recipe_running"
    connector.hold = False
    _wait_client_recipe(client, recipe_id)


def test_an_old_result_is_kept_as_a_take_when_the_card_is_made_again(
    recipe_client,
) -> None:
    client, connector, _, _ = recipe_client
    recipe_id = _create(client)
    _run(client, recipe_id)

    # An older recipe: the card is done, but no take was kept for it.
    recipes = client.app.state.recipes
    record = recipes.get(recipe_id)
    document = dict(record.document)
    cards = [dict(card) for card in document["cards"]]
    cards[0].update(
        status="done", job_id="old-job", output={"job_id": "old-job"}, takes=[]
    )
    document["cards"] = cards
    recipes._write_document(recipe_id, document)

    remade = _run(client, recipe_id, from_card_id="source")
    source = remade["cards"][0]
    assert len(source["takes"]) == 2
    assert source["takes"][0]["take_id"] == "old-job"
    assert source["takes"][0]["output"] == {"job_id": "old-job"}
    assert source["takes"][1]["take_id"] == source["selected_take_id"]
    assert source["selected_take_id"] != "old-job"


def test_a_result_that_comes_again_leaves_the_choice_alone(recipe_client) -> None:
    client, connector, _, _ = recipe_client
    recipe_id = _create(client)
    paused = _run(client, recipe_id)
    old_take = paused["cards"][0]["takes"][0]["take_id"]
    kept = client.post(
        f"/api/recipes/{recipe_id}/cards/source/keep", json={"take_id": old_take}
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["cards"][0]["selected_take_id"] == old_take

    # A restart finds the card making again and records its job a second time.
    client.app.state.recipes.set_card_runtime(
        recipe_id, "source", status="making", job_id=old_take, output=None, error=None
    )
    client.portal.call(client.app.state.recipe_driver.reconcile)
    again = client.get(f"/api/recipes/{recipe_id}").json()
    assert again["cards"][0]["selected_take_id"] == old_take
    assert len(again["cards"][0]["takes"]) == 1
    assert again["paused_after_card_id"] == "source"


def test_a_stopped_card_keeps_its_history_and_gains_no_failed_take(
    recipe_client,
) -> None:
    client, connector, _, _ = recipe_client
    recipe_id = _create(client)
    first = _run(client, recipe_id)
    history = first["cards"][0]["takes"]
    connector.hold = True
    client.post(f"/api/recipes/{recipe_id}/run", json={"from_card_id": "source"})
    for _ in range(200):
        if len(connector.contexts) > 1:
            break
        time.sleep(0.01)
    stopped = client.post(f"/api/recipes/{recipe_id}/stop", json={})
    assert stopped.status_code == 200, stopped.text
    card = stopped.json()["cards"][0]
    assert card["status"] == "failed"
    assert card["takes"] == history
