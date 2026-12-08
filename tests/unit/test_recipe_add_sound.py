"""Recipes make a sound, and put a sound into a clip."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    JobState,
    MediaType,
    RecipeCard,
    card_job_fields,
    validate_recipe,
)
from studio_mac.repositories import JobRecord
from tests.unit.test_recipe_driver import (  # noqa: F401 - fixtures
    _wait_client_recipe,
    recipe_client,
)


def _clip(card_id: str = "clip") -> dict[str, Any]:
    """One card that makes a clip of this Mac."""

    return {
        "card_id": card_id,
        "type": "clip",
        "title": card_id,
        "request": {
            "connector_id": "recipe_fake",
            "capability": "refs",
            "engine_id": "fake",
        },
        "inputs": [],
    }


def _picture(card_id: str = "picture") -> dict[str, Any]:
    """One card that makes a picture of this Mac."""

    return {
        "card_id": card_id,
        "type": "picture",
        "title": card_id,
        "request": {
            "connector_id": "recipe_fake",
            "capability": "t2i",
            "engine_id": "fake",
        },
        "inputs": [],
    }


def _add_sound(
    card_id: str = "add-sound",
    inputs: list[dict[str, Any]] | None = None,
    request: dict[str, Any] | None = None,
    **changes: Any,
) -> dict[str, Any]:
    """One card that puts a sound into a clip."""

    body: dict[str, Any] = {
        "connector_id": "local_ffmpeg",
        "capability": "add_sound",
        "engine_id": "ffmpeg",
        "sound_start_s": 0,
        "sound_volume": 1,
        "sound_mode": "replace",
    }
    body.update(request or {})
    card: dict[str, Any] = {
        "card_id": card_id,
        "type": "add_sound",
        "title": card_id,
        "request": body,
        "inputs": inputs if inputs is not None else [],
    }
    card.update(changes)
    return card


def _seed_media(
    client: TestClient,
    *,
    media_type: MediaType,
    mime_type: str,
    content: bytes,
    suffix: str,
) -> str:
    """A finished job that holds one piece of media of this Mac."""

    job_id = f"seed-{media_type.value}-{len(client.app.state.jobs.list_recoverable())}"
    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="test",
            capability="audio" if media_type is MediaType.AUDIO else "t2v",
            connector_id="recipe_fake",
            connector_kind=ConnectorKind.LOCAL,
            media_type=media_type,
            state=JobState.COMPLETED,
            external_id=None,
            request={},
            result={},
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=None,
        )
    )
    temp = client.app.state.settings.data_root / "runtime" / f"{job_id}{suffix}"
    temp.parent.mkdir(parents=True, exist_ok=True)
    temp.write_bytes(content)
    client.app.state.artifacts.create_owned_from_temp(
        job_id=job_id,
        temp_path=temp,
        mime_type=mime_type,
        media_type=media_type,
    )
    return job_id


def test_the_new_card_types_are_admitted() -> None:
    assert RecipeCard.model_validate(_add_sound()).type == "add_sound"


def test_a_draft_add_sound_card_is_saved(recipe_client) -> None:
    client, _main, _ffmpeg, _events = recipe_client
    created = client.post(
        "/api/recipes",
        json={
            "name": "Sound",
            "cards": [
                _clip(),
                _add_sound(inputs=[{"role": "source_video", "from_card": "clip"}]),
            ],
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["cards"][1]["type"] == "add_sound"


def test_a_complete_add_sound_card_needs_a_clip_and_a_sound(recipe_client) -> None:
    client, _main, _ffmpeg, _events = recipe_client
    created = client.post(
        "/api/recipes",
        json={
            "name": "Sound",
            "cards": [
                _clip(),
                _add_sound(inputs=[{"role": "source_video", "from_card": "clip"}]),
            ],
        },
    )
    assert created.status_code == 201, created.text
    recipe_id = created.json()["recipe_id"]
    refused = client.post(f"/api/recipes/{recipe_id}/run", json={})
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "recipe_invalid"


def test_add_sound_takes_one_clip_and_one_sound(recipe_client) -> None:
    client, _main, _ffmpeg, _events = recipe_client
    two_clips = client.post(
        "/api/recipes",
        json={
            "name": "Sound",
            "cards": [
                _clip("clip-1"),
                _clip("clip-2"),
                _add_sound(
                    inputs=[
                        {"role": "source_video", "from_card": "clip-1"},
                        {"role": "source_video", "from_card": "clip-2"},
                    ]
                ),
            ],
        },
    )
    assert two_clips.status_code == 422, two_clips.text
    assert two_clips.json()["code"] == "recipe_invalid"

    wrong_role = client.post(
        "/api/recipes",
        json={
            "name": "Sound",
            "cards": [
                _picture(),
                _add_sound(inputs=[{"role": "reference_image", "from_card": "picture"}]),
            ],
        },
    )
    assert wrong_role.status_code == 422, wrong_role.text
    assert wrong_role.json()["code"] == "recipe_invalid"


@pytest.mark.parametrize("value", [-1, True, float("inf")])
def test_the_sound_controls_must_be_numbers(value: Any) -> None:
    card = RecipeCard.model_validate(_add_sound(request={"sound_volume": value}))
    with pytest.raises(StudioMacError) as caught:
        validate_recipe([card], complete=False)
    assert "sound_volume" in caught.value.message


def test_an_uploaded_sound_feeds_the_sound_of_an_add_sound_card() -> None:
    cards = [
        RecipeCard.model_validate(
            _add_sound(
                "add-sound",
                inputs=[
                    {"role": "source_video", "source": "upload", "id": "clip-1"},
                    {"role": "audio", "source": "upload", "id": "sound-1"},
                ],
            )
        ),
    ]
    validate_recipe(cards, complete=True)


def test_a_picture_is_not_the_clip_of_an_add_sound_card() -> None:
    cards = [
        RecipeCard.model_validate(_picture("picture")),
        RecipeCard.model_validate(
            _add_sound("add-sound", inputs=[{"role": "source_video", "from_card": "picture"}])
        ),
    ]
    with pytest.raises(StudioMacError) as caught:
        validate_recipe(cards, complete=False)
    assert caught.value.code == "recipe_invalid"


def test_the_add_sound_card_always_runs_on_this_mac() -> None:
    card = RecipeCard.model_validate(
        _add_sound(
            request={
                "connector_id": "somewhere_else",
                "engine_id": "another_engine",
                "sound_start_s": 2.5,
                "sound_volume": 0,
                "sound_mode": "mix",
            }
        )
    )
    fields = card_job_fields(card)
    assert fields["connector_id"] == "local_ffmpeg"
    assert fields["capability"] == "add_sound"
    assert fields["engine_id"] == "ffmpeg"
    assert fields["sound_start_s"] == 2.5
    assert fields["sound_volume"] == 0
    assert fields["sound_mode"] == "mix"


def test_the_driver_makes_a_sound_in_a_clip_and_waits_for_the_operator(
    recipe_client,
) -> None:
    client, _main, _ffmpeg, events = recipe_client
    video_job_id = _seed_media(
        client,
        media_type=MediaType.VIDEO,
        mime_type="video/mp4",
        content=b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16,
        suffix=".mp4",
    )
    audio_job_id = _seed_media(
        client,
        media_type=MediaType.AUDIO,
        mime_type="audio/wav",
        content=b"RIFF" + b"\0" * 40,
        suffix=".wav",
    )
    created = client.post(
        "/api/recipes",
        json={
            "name": "Sound",
            "cards": [
                _add_sound(
                    inputs=[
                        {"role": "source_video", "source": "upload", "id": video_job_id},
                        {"role": "audio", "source": "upload", "id": audio_job_id},
                    ],
                    pause_after=True,
                ),
                {
                    "card_id": "frame",
                    "type": "frame",
                    "title": "Last frame",
                    "request": {},
                    "at_seconds": None,
                    "inputs": [{"role": "source_video", "from_card": "add-sound"}],
                },
            ],
        },
    )
    assert created.status_code == 201, created.text
    recipe_id = created.json()["recipe_id"]
    started = client.post(f"/api/recipes/{recipe_id}/run", json={})
    assert started.status_code == 200, started.text
    paused = _wait_client_recipe(client, recipe_id)
    assert paused["paused_after_card_id"] == "add-sound"
    assert [card["status"] for card in paused["cards"]] == ["done", "waiting"]
    assert events == ["add_sound"]
    made = paused["cards"][0]["job_id"]
    assert made

    kept = client.post(
        f"/api/recipes/{recipe_id}/cards/add-sound/keep", json={"take_id": made}
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["cards"][0]["selected_take_id"] == made

    resumed = client.post(f"/api/recipes/{recipe_id}/run", json={})
    assert resumed.status_code == 200, resumed.text
    finished = _wait_client_recipe(client, recipe_id)
    assert [card["status"] for card in finished["cards"]] == ["done", "done"]
    assert events == ["add_sound", "frame"]
    frame_job = client.app.state.jobs.get(finished["cards"][1]["job_id"])
    assert frame_job is not None
    assert [
        (item["role"], item["source"], item["id"]) for item in frame_job.request["inputs"]
    ] == [("source_video", "job_artifact", made)]
