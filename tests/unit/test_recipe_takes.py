"""Recipe review acceptance against temporary stores and fake jobs."""
from __future__ import annotations

import asyncio
import inspect

from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.recipe_driver import RecipeDriver
from studio_mac.models import JobState
from tests.unit.test_recipe_driver import (
    RecordingConnector,
    _picture_card,
    _picture_request,
    _recording_spec,
    _wait_client_recipe,
    _wait_recipe,
    recipe_client,
    runner_parts,
)


def _takes_cards():
    return [
        {"card_id": "source", "type": "picture", "title": "Source",
         "pause_after": True, "request": {"connector_id": "recipe_fake",
         "capability": "t2i", "engine_id": "fake"}, "inputs": []},
        {"card_id": "downstream", "type": "picture", "title": "Uses source",
         "request": {"connector_id": "recipe_fake", "capability": "edit",
         "engine_id": "fake"},
         "inputs": [{"role": "reference_image", "from_card": "source"}]},
    ]


def _create(client, cards):
    response = client.post("/api/recipes", json={"name": "Takes", "cards": cards})
    assert response.status_code == 201, response.text
    return response.json()["recipe_id"]


def _run(client, recipe_id, **payload):
    response = client.post(f"/api/recipes/{recipe_id}/run", json=payload)
    assert response.status_code == 200, response.text
    return _wait_client_recipe(client, recipe_id)


def test_pause_remake_keep_old_take_then_continue_downstream(recipe_client):
    client, connector, _, _ = recipe_client
    recipe_id = _create(client, _takes_cards())
    first = _run(client, recipe_id)
    source = first["cards"][0]
    old_take_id, old_output = source["selected_take_id"], source["output"]
    assert first["paused_after_card_id"] == "source"
    assert len(connector.contexts) == 1
    assert source["takes"][0]["take_id"] == old_take_id

    completed = _run(client, recipe_id)
    downstream_takes = completed["cards"][1]["takes"]
    remade = _run(client, recipe_id, from_card_id="source")
    source, downstream = remade["cards"]
    assert remade["paused_after_card_id"] == "source"
    assert source["selected_take_id"] != old_take_id
    assert len(source["takes"]) == 2
    assert downstream["status"] == "waiting"
    assert downstream["takes"] == downstream_takes

    response = client.post(f"/api/recipes/{recipe_id}/cards/source/keep",
                           json={"take_id": old_take_id})
    assert response.status_code == 200, response.text
    kept = response.json()
    assert kept["paused_after_card_id"] == "source"
    assert kept["cards"][0]["selected_take_id"] == old_take_id
    assert kept["cards"][0]["output"] == old_output
    assert kept["cards"][1]["status"] == "waiting"
    assert kept["cards"][1]["takes"] == downstream_takes
    resumed = _run(client, recipe_id)
    assert resumed["paused_after_card_id"] is None
    assert resumed["cards"][1]["status"] == "done"
    assert connector.contexts[-1].request.inputs[0].id == old_output["job_id"]


def test_pause_cursor_takes_and_choice_survive_toggle_and_restart(settings):
    connector = RecordingConnector(_recording_spec())
    app = create_app(settings=settings, connectors=[connector])
    with TestClient(app, headers={"X-Studio-Request": "1"}) as client:
        app.state.recipe_driver._poll_interval_s = 0.01
        recipe_id = _create(client, _takes_cards())
        first = _run(client, recipe_id)
        source_before = first["cards"][0]
        remade = _run(client, recipe_id, from_card_id="source")
        response = client.post(f"/api/recipes/{recipe_id}/cards/source/keep",
                               json={"take_id": source_before["selected_take_id"]})
        assert response.status_code == 200, response.text
        kept = response.json()
        kept["cards"][0]["pause_after"] = False
        response = client.put(f"/api/recipes/{recipe_id}", json={
            "name": kept["name"], "revision": kept["revision"], "cards": kept["cards"]})
        assert response.status_code == 200, response.text
        toggled = response.json()
        assert toggled["paused_after_card_id"] == "source"
        assert toggled["cards"][0]["takes"] == remade["cards"][0]["takes"]
        assert toggled["cards"][0]["output"] == source_before["output"]

    next_connector = RecordingConnector(_recording_spec())
    restarted_app = create_app(settings=settings, connectors=[next_connector])
    with TestClient(restarted_app, headers={"X-Studio-Request": "1"}) as restarted:
        restarted_app.state.recipe_driver._poll_interval_s = 0.01
        persisted = restarted.get(f"/api/recipes/{recipe_id}").json()
        assert persisted["paused_after_card_id"] == "source"
        assert persisted["cards"][0]["takes"] == toggled["cards"][0]["takes"]
        assert persisted["cards"][0]["selected_take_id"] == source_before["selected_take_id"]
        assert not next_connector.contexts
        finished = _run(restarted, recipe_id)
        assert finished["paused_after_card_id"] is None
        assert finished["cards"][0]["takes"] == toggled["cards"][0]["takes"]
        assert finished["cards"][1]["status"] == "done"
        assert len(next_connector.contexts) == 1
        assert next_connector.contexts[0].request.inputs[0].id == source_before["output"]["job_id"]


def test_final_paused_save_records_asset_take_and_continue_is_noop(recipe_client):
    client, connector, _, _ = recipe_client
    cards = _takes_cards()[:1]
    cards[0]["pause_after"] = False
    cards.append({"card_id": "save", "type": "save", "title": "Keep picture",
                  "pause_after": True, "library_kind": "character", "library_name": "Take",
                  "inputs": [{"role": "reference_image", "from_card": "source"}]})
    recipe_id = _create(client, cards)
    paused = _run(client, recipe_id)
    save = paused["cards"][1]
    count = len(connector.contexts)
    assert paused["paused_after_card_id"] == "save"
    assert save["status"] == "done"
    assert save["selected_take_id"] == save["output"]["asset_id"]
    assert len(save["takes"]) == 1
    assert save["takes"][0]["take_id"] == save["output"]["asset_id"]
    assert save["takes"][0]["output"] == save["output"]
    assert save["output"]["source_job_id"]
    response = client.post(f"/api/recipes/{recipe_id}/run", json={})
    assert response.status_code == 200, response.text
    assert response.json()["running"] is False
    finished = _wait_client_recipe(client, recipe_id)
    assert finished["paused_after_card_id"] is None
    assert finished["cards"][1]["takes"] == save["takes"]
    assert finished["cards"][1]["output"] == save["output"]
    assert len(connector.contexts) == count


def test_unattended_default_and_driver_call_contract(recipe_client):
    signature = inspect.signature(RecipeDriver.start)
    assert signature.parameters["consent"].kind is inspect.Parameter.KEYWORD_ONLY
    assert signature.parameters["from_card_id"].default is None
    client, connector, _, _ = recipe_client
    routes = [(method, route.path) for route in client.app.routes
              if route.path.startswith("/api/recipes") for method in route.methods]
    assert len(routes) == len(set(routes))
    assert ("POST", "/api/recipes/{recipe_id}/cards/{card_id}/keep") in routes
    cards = _takes_cards()
    cards[0].pop("pause_after")
    recipe_id = _create(client, cards)
    finished = _run(client, recipe_id)
    assert finished["paused_after_card_id"] is None
    assert [c["status"] for c in finished["cards"]] == ["done", "done"]
    assert len(connector.contexts) == 2
    assert connector.contexts[-1].request.inputs[0].id == finished["cards"][0]["output"]["job_id"]


async def test_recovered_completion_keeps_planned_pause_and_one_take(runner_parts):
    parts = runner_parts
    recipe = parts.recipes.create(name="Recovered review", cards=[
        _picture_card("source", pause_after=True, status="making",
                      started_at=parts.runner.now().isoformat()),
        _picture_card("later"),
    ])
    job = await parts.runner.submit(_picture_request(),
                                   recipe_card=f"{recipe.recipe_id}:source")
    for _ in range(100):
        if parts.jobs.get(job.job_id).state is JobState.COMPLETED:
            break
        await asyncio.sleep(0.01)
    assert parts.jobs.get(job.job_id).state is JobState.COMPLETED
    await parts.driver.reconcile()
    await _wait_recipe(parts, recipe.recipe_id)
    restored = parts.recipes.get(recipe.recipe_id).document
    assert restored["paused_after_card_id"] == "source"
    assert restored["paused_after_restart"] is True
    assert restored["cards"][1].get("status", "waiting") == "waiting"
    assert [take["take_id"] for take in restored["cards"][0]["takes"]] == [job.job_id]
    await parts.driver.reconcile()
    assert parts.recipes.get(recipe.recipe_id).document == restored


def test_keep_old_picture_after_pause_reuses_its_saved_asset(recipe_client):
    client, _, _, _ = recipe_client
    cards = _takes_cards()[:1]
    cards.append({"card_id": "save", "type": "save", "title": "Save",
                  "library_kind": "character", "library_name": "Same picture",
                  "inputs": [{"role": "reference_image", "from_card": "source"}]})
    recipe_id = _create(client, cards)
    first = _run(client, recipe_id)
    old_take = first["cards"][0]["selected_take_id"]
    saved = _run(client, recipe_id)["cards"][1]["output"]
    _run(client, recipe_id, from_card_id="source")
    response = client.post(f"/api/recipes/{recipe_id}/cards/source/keep",
                           json={"take_id": old_take})
    assert response.status_code == 200, response.text
    finished = _run(client, recipe_id)
    assert finished["cards"][1]["output"] == saved
    assert len(client.app.state.assets.list()) == 1
    finished["cards"][1]["library_name"] = "Different name"
    response = client.put(f"/api/recipes/{recipe_id}", json={
        "name": finished["name"], "revision": finished["revision"], "cards": finished["cards"]})
    assert response.status_code == 200, response.text
    renamed = _run(client, recipe_id)
    asset = client.app.state.assets.get(renamed["cards"][1]["output"]["asset_id"])
    assert asset.display_name == "Different name"
    assert asset.asset_id != saved["asset_id"]
