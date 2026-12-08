"""Recipes: their document migration, API, and the checks before a run."""

from __future__ import annotations

import dataclasses
import json

from fastapi.testclient import TestClient

from studio_mac.db import SCHEMA_VERSION, connect, migrate
from tests.conftest import migrate_to
from studio_mac.models import RecipeCard, preflight_recipe
from studio_mac.registry import CapabilitySpec, InputSlot
from studio_mac.models import JobInputRole


def _request(engine: str = "turbo") -> dict[str, str]:
    return {
        "connector_id": "local_comfy",
        "capability": "t2i",
        "engine_id": engine,
    }


def _picture(card_id: str, **extra: object) -> dict[str, object]:
    card: dict[str, object] = {
        "card_id": card_id,
        "type": "picture",
        "title": card_id,
        "request": _request(),
        "inputs": [],
    }
    card.update(extra)
    return card


def _recipe(name: str, cards: list[dict[str, object]]) -> dict[str, object]:
    return {"name": name, "cards": cards}


def test_recipe_migration_applies_to_fresh_and_v18_databases(settings) -> None:
    fresh = connect(dataclasses.replace(settings, db_path=settings.data_root / "fresh.db"))
    try:
        migrate(fresh)
        assert fresh.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'recipes'"
        ).fetchone()[0] == "recipes"
        assert "recipe_card" in {
            row[1] for row in fresh.execute("PRAGMA table_info(jobs)")
        }
        assert fresh.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND name = 'jobs_recipe_card_idx'"
        ).fetchone()[0] == "jobs_recipe_card_idx"
    finally:
        fresh.close()

    older = connect(settings)
    try:
        migrate_to(older, 18)
        older.execute(
            "INSERT INTO presets (preset_id, name, prompt, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("old-preset", "Old prompt", "still here", "2026-01-01", "2026-01-01"),
        )
        migrate(older)
        assert older.execute("SELECT name FROM presets WHERE preset_id = 'old-preset'").fetchone()[0] == "Old prompt"
        assert older.execute("SELECT MAX(version) FROM migrations").fetchone()[0] == SCHEMA_VERSION
    finally:
        older.close()


def test_recipe_crud_round_trip_list_order_and_delete(client: TestClient) -> None:
    first = client.post("/api/recipes", json=_recipe("First", [_picture("first")]))
    second = client.post("/api/recipes", json=_recipe("Second", [_picture("second")]))
    assert first.status_code == second.status_code == 201
    first_id = first.json()["recipe_id"]
    second_id = second.json()["recipe_id"]
    listed = client.get("/api/recipes")
    assert listed.status_code == 200
    assert [item["recipe_id"] for item in listed.json()["items"]][:2] == [second_id, first_id]
    found = client.get(f"/api/recipes/{first_id}")
    assert found.status_code == 200
    assert found.json()["name"] == "First"
    assert client.delete(f"/api/recipes/{first_id}").status_code == 204
    missing = client.get(f"/api/recipes/{first_id}")
    assert missing.status_code == 404
    assert missing.json()["code"] == "recipe_not_found"


def test_recipe_update_rejects_stale_revision_and_keeps_runtime_fields(
    client: TestClient,
) -> None:
    created = client.post("/api/recipes", json=_recipe("One", [_picture("one")])).json()
    recipe_id = created["recipe_id"]
    document = {"revision": 1, "cards": created["cards"]}
    document["cards"][0].update(
        status="done", job_id="kept-job", output={"job_id": "kept-job"}, error=None
    )
    client.app.state.db.execute(
        "UPDATE recipes SET document_json = ? WHERE recipe_id = ?",
        (json.dumps(document, ensure_ascii=False, sort_keys=True), recipe_id),
    )
    changed = _recipe("Changed", [_picture("one", status="failed", job_id="new-job", output={"job_id": "new-job"}, error="no")])
    changed["revision"] = 1
    updated = client.put(f"/api/recipes/{recipe_id}", json=changed)
    assert updated.status_code == 200
    card = updated.json()["cards"][0]
    assert card["status"] == "done"
    assert card["job_id"] == "kept-job"
    assert card["output"] == {"job_id": "kept-job"}
    stale = client.put(f"/api/recipes/{recipe_id}", json=changed)
    assert stale.status_code == 409
    assert stale.json()["code"] == "recipe_revision_conflict"


def test_recipe_validation_names_the_bad_card(client: TestClient) -> None:
    forward = _recipe(
        "Forward",
        [
            _picture("first", inputs=[{"role": "reference_image", "from_card": "later"}]),
            _picture("later"),
        ],
    )
    video_into_picture = _recipe(
        "Wrong kind",
        [
            {"card_id": "clip", "type": "clip", "title": "clip", "request": _request(), "inputs": []},
            _picture("picture", inputs=[{"role": "reference_image", "from_card": "clip"}]),
        ],
    )
    join_one = _recipe(
        "Join", [{"card_id": "join", "type": "join", "title": "join", "request": _request(), "inputs": [{"role": "source_video", "source": "video_library", "id": "clip"}]}],
    )
    frame_picture = _recipe(
        "Frame", [_picture("picture"), {"card_id": "frame", "type": "frame", "title": "frame", "request": {}, "inputs": [{"role": "source_video", "from_card": "picture"}]}],
    )
    save_without_name = _recipe(
        "Save", [_picture("picture"), {"card_id": "save", "type": "save", "title": "save", "request": {}, "library_kind": "character", "inputs": [{"role": "reference_image", "from_card": "picture"}]}],
    )
    for payload, card_id in (
        (forward, "first"),
        (video_into_picture, "picture"),
        (frame_picture, "frame"),
    ):
        response = client.post("/api/recipes", json=payload)
        assert response.status_code == 422
        assert response.json()["code"] == "recipe_invalid"
        assert f"Card {card_id}:" in response.json()["message"]
    # A draft is saved half built; it is refused only when it is run.
    for payload, card_id in ((join_one, "join"), (save_without_name, "save")):
        saved = client.post("/api/recipes", json=payload)
        assert saved.status_code == 201, saved.text
        run = client.post(f"/api/recipes/{saved.json()['recipe_id']}/run", json={"consent": True})
        assert run.status_code == 422
        assert run.json()["code"] == "recipe_invalid"
        assert f"Card {card_id}:" in run.json()["message"]


def test_the_worked_recipe_validates(client: TestClient) -> None:
    cards = [
        _picture("picture"),
        {"card_id": "save", "type": "save", "title": "Save Raven", "request": {}, "library_kind": "character", "library_name": "Raven", "inputs": [{"role": "reference_image", "from_card": "picture"}]},
        {"card_id": "refs", "type": "clip", "title": "Refs", "request": _request(), "inputs": [{"role": "reference_image", "from_card": "picture"}]},
        {"card_id": "replace", "type": "clip", "title": "Replace", "request": _request(), "inputs": [{"role": "source_video", "source": "upload", "id": "video-upload"}, {"role": "reference_image", "from_card": "picture"}]},
        {"card_id": "frame", "type": "frame", "title": "Last frame", "request": {}, "at_seconds": None, "inputs": [{"role": "source_video", "from_card": "replace"}]},
        {"card_id": "first-last", "type": "clip", "title": "First last", "request": _request(), "inputs": [{"role": "start_frame", "from_card": "frame"}, {"role": "end_frame", "source": "library_asset", "id": "end-picture"}]},
        {"card_id": "join", "type": "join", "title": "Join", "request": _request(), "inputs": [{"role": "source_video", "from_card": "refs"}, {"role": "source_video", "from_card": "replace"}, {"role": "source_video", "from_card": "first-last"}]},
    ]
    response = client.post("/api/recipes", json=_recipe("Worked", cards))
    assert response.status_code == 201


def test_recipe_preflight_checks_engines_and_slot_counts(client: TestClient) -> None:
    valid = RecipeCard.model_validate(_picture("valid"))
    assert preflight_recipe(client.app, [valid]) == []
    unknown = RecipeCard.model_validate(_picture("unknown", request=_request("missing")))
    assert "Card unknown" in preflight_recipe(client.app, [unknown])[0]

    spec = client.app.state.registry.spec("local_comfy")
    capability = next(item for item in spec.capabilities if item.id == "t2i")
    limited = dataclasses.replace(
        capability,
        input_slots=(InputSlot(JobInputRole.REFERENCE_IMAGES, max_count=1),),
    )
    client.app.state.registry.connector("local_comfy").spec = dataclasses.replace(
        spec,
        capabilities=tuple(limited if item.id == "t2i" else item for item in spec.capabilities),
    )
    many = RecipeCard.model_validate(
        _picture(
            "many",
            inputs=[
                {"role": "reference_images", "source": "library_asset", "id": "one"},
                {"role": "reference_images", "source": "library_asset", "id": "two"},
            ],
        )
    )
    assert "Card many: reference_images has too many inputs" in preflight_recipe(client.app, [many])


def test_recipe_update_resets_the_changed_card_and_its_tail(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/recipes",
        json=_recipe("Tail", [_picture(f"card-{number}") for number in range(1, 5)]),
    ).json()
    recipe_id = created["recipe_id"]
    for number in range(1, 5):
        job_id = f"job-{number}"
        client.app.state.recipes.set_card_runtime(
            recipe_id,
            f"card-{number}",
            status="done",
            job_id=job_id,
            output={"job_id": job_id},
            error=None,
        )
    before = client.get(f"/api/recipes/{recipe_id}").json()
    before["cards"][2]["request"]["prompt"] = "changed prompt"
    updated = client.put(
        f"/api/recipes/{recipe_id}",
        json={
            "name": before["name"],
            "revision": before["revision"],
            "cards": before["cards"],
        },
    )
    assert updated.status_code == 200, updated.text
    cards = updated.json()["cards"]
    assert [card["status"] for card in cards] == [
        "done",
        "done",
        "waiting",
        "waiting",
    ]
    assert [card["job_id"] for card in cards] == [
        "job-1",
        "job-2",
        None,
        None,
    ]


def test_a_picture_card_mixes_library_picks_and_earlier_cards_as_inputs() -> None:
    from studio_mac.errors import StudioMacError
    from studio_mac.models import RecipeCard, validate_recipe

    place = RecipeCard.model_validate({
        "card_id": "place", "type": "picture", "title": "Courtyard",
        "request": {"connector_id": "x", "capability": "t2i", "engine_id": "e"}, "inputs": []})
    # A library character in the place an earlier card made, in compose order.
    scene = RecipeCard.model_validate({
        "card_id": "scene", "type": "picture", "title": "Raven in the courtyard",
        "request": {"connector_id": "x", "capability": "edit", "engine_id": "e",
                    "characters": [{"asset_id": "raven"}]},
        "inputs": [{"role": "reference_image", "source": "library_asset", "id": "raven"},
                   {"role": "reference_image", "from_card": "place"}]})
    validate_recipe([place, scene])
    old = RecipeCard.model_validate({
        "card_id": "old", "type": "picture", "title": "Old",
        "request": {"connector_id": "x", "capability": "edit", "engine_id": "e",
                    "references": [{"asset_id": "a1"}]}, "inputs": []})
    try:
        validate_recipe([old])
    except StudioMacError as exc:
        assert "Card old: lists its pictures as inputs, not references" in exc.message
    else:
        raise AssertionError("a card with references was accepted")


def test_a_card_setting_the_job_does_not_have_is_named_at_save(client: TestClient) -> None:
    payload = _recipe(
        "Typo",
        [{"card_id": "clip", "type": "clip", "title": "Clip",
          "request": dict(_request(), video_duration=5), "inputs": []}],
    )
    response = client.post("/api/recipes", json=payload)
    assert response.status_code == 422
    assert response.json()["code"] == "recipe_invalid"
    assert "Card clip: video_duration is not a setting of this card" in response.json()["message"]
