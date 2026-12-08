"""Independent acceptance of Add sound through the real recipe driver."""

from studio_mac.api.jobs import import_input_bytes
from studio_mac.models import MediaType
from tests.unit.test_recipe_driver import recipe_client, _seed_artifact, _wait_client_recipe


def test_add_sound_pauses_then_feeds_its_kept_clip(recipe_client):
    client, _main, ffmpeg, events = recipe_client
    clip_job = _seed_artifact(client, media_type=MediaType.VIDEO)
    sound_job = import_input_bytes(client.app, b"RIFF" + b"\0" * 64, "audio/wav")
    cards = [
        {"card_id": "clip", "type": "clip", "title": "Clip",
         "request": {"connector_id": "recipe_fake", "capability": "refs", "engine_id": "fake"}, "inputs": []},
        {"card_id": "mix", "type": "add_sound", "title": "Mix",
         "request": {"sound_start_s": 0.25, "sound_volume": 0, "sound_mode": "mix"}, "pause_after": True,
         "inputs": [{"role": "source_video", "from_card": "clip"},
                    {"role": "audio", "source": "upload", "id": sound_job.job_id, "ordinal": 0}]},
        {"card_id": "frame", "type": "frame", "title": "Frame", "request": {},
         "inputs": [{"role": "source_video", "from_card": "mix"}]},
    ]
    response = client.post("/api/recipes", json={"name": "Sound", "cards": cards})
    assert response.status_code == 201, response.text
    recipe_id = response.json()["recipe_id"]
    client.app.state.recipes.set_card_runtime(recipe_id, "clip", status="done", job_id=clip_job,
                                              output={"job_id": clip_job}, error=None)
    assert client.post(f"/api/recipes/{recipe_id}/run", json={"from_card_id": "mix"}).status_code == 200
    paused = _wait_client_recipe(client, recipe_id)
    mixed = paused["cards"][1]
    assert paused["paused_after_card_id"] == "mix", paused
    assert mixed["selected_take_id"] == mixed["job_id"]
    assert paused["cards"][2]["status"] == "waiting"
    request = ffmpeg.contexts[-1].request
    assert str(request.capability) == "add_sound"
    assert (request.sound_start_s, request.sound_volume, request.sound_mode) == (0.25, 0, "mix")
    assert [(str(i.role), str(i.source), i.id) for i in request.inputs] == [
        ("source_video", "job_artifact", clip_job), ("audio", "upload", sound_job.job_id),
    ]
    first_id = mixed["job_id"]
    assert client.post(f"/api/recipes/{recipe_id}/run", json={"from_card_id": "mix"}).status_code == 200
    repeated = _wait_client_recipe(client, recipe_id)
    assert len(repeated["cards"][1]["takes"]) == 2
    assert repeated["cards"][1]["job_id"] != first_id
    assert client.post(f"/api/recipes/{recipe_id}/cards/mix/keep", json={"take_id": first_id}).status_code == 200
    assert client.post(f"/api/recipes/{recipe_id}/run", json={}).status_code == 200
    finished = _wait_client_recipe(client, recipe_id)
    assert finished["cards"][2]["status"] == "done", finished
    assert ffmpeg.contexts[-1].request.inputs[0].id == first_id
    assert events[-3:] == ["add_sound", "add_sound", "frame"]

