"""The libraries of this Mac, said in numbers.

The answer behind the cards that Libraries opens with: how much each
library holds, and a few of the newest pictures of each one. The saved
prompts are counted with them: the prompts are a card of the same
screen. Nothing else is published: no name, no prompt, no file name.
"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image

from studio_mac import examples


def _png() -> bytes:
    """A small valid picture."""

    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), (30, 60, 90)).save(buffer, "PNG")
    return buffer.getvalue()


def _upload(client: TestClient, kind: str, name: str) -> str:
    """A picture in a library, and its id."""

    response = client.post(
        f"/api/assets?kind={kind}&name={name}",
        content=_png(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["asset_id"])


def _summary(client: TestClient) -> dict:
    """The summary of the libraries, by kind."""

    response = client.get("/api/libraries/summary")
    assert response.status_code == 200, response.text
    body = response.json()
    return {item["kind"]: item for item in body["items"]}


def _shipped_prompt_count() -> int:
    """The prompts a fresh Mac holds, as many as this build ships.

    The example prompts, the prompts of the cards and the poses, the
    starters of the old studio - the last ones only when the build ships
    the file of the old studio - and the Shorts shelf.
    """

    return (
        len(examples.EXAMPLE_PROMPTS)
        + len(examples.CARD_POSE_EXAMPLE_PROMPTS)
        + len(examples.old_studio_examples())
        + len(examples.SHORTS_PROMPTS)
    )


def test_every_library_is_counted(client: TestClient) -> None:
    _upload(client, "character", "Mara")
    _upload(client, "character", "Ana")
    _upload(client, "pose", "standing")
    found = _summary(client)
    assert found["character"]["count"] == 2
    assert found["pose"]["count"] == 1
    assert found["outfit"]["count"] == 0
    assert found["location"]["count"] == 0
    assert found["expression"]["count"] == 12
    assert found["video"]["count"] == 0
    assert found["lora"]["count"] == 0
    # A fresh app includes the shipped prompt starters and the starters
    # of the old studio, as many of them as this build ships.
    assert found["prompts"]["count"] == _shipped_prompt_count()


def test_the_word_poses_are_counted_inside_the_pose_library(client: TestClient) -> None:
    """The poses in words are poses: they are counted with the poses."""

    found = _summary(client)
    assert found["pose"]["word_count"] == 12
    assert found["character"]["word_count"] == 0


def test_the_newest_pictures_are_shown(client: TestClient) -> None:
    first = _upload(client, "character", "First")
    second = _upload(client, "character", "Second")
    found = _summary(client)
    assert found["character"]["thumbnails"] == [
        f"/api/assets/{second}/thumbnail",
        f"/api/assets/{first}/thumbnail",
    ]


def test_a_card_shows_at_most_three_pictures(client: TestClient) -> None:
    for index in range(5):
        _upload(client, "outfit", f"Coat {index}")
    found = _summary(client)
    assert found["outfit"]["count"] == 5
    assert len(found["outfit"]["thumbnails"]) == 3


def test_a_library_of_words_has_no_pictures_to_show(client: TestClient) -> None:
    found = _summary(client)
    assert found["expression"]["thumbnails"] == []
    assert found["lora"]["thumbnails"] == []


def test_the_saved_prompts_are_counted_with_the_libraries(client: TestClient) -> None:
    """The prompts are a card of the Libraries screen, so they are
    counted with the other libraries."""

    found = _summary(client)
    initial_count = found["prompts"]["count"]
    assert initial_count == _shipped_prompt_count()
    assert found["prompts"]["thumbnails"] == []

    answer = client.post(
        "/api/presets", json={"name": "Lantern", "prompt": "a brass lantern"}
    )
    assert answer.status_code == 201, answer.text

    found = _summary(client)
    assert found["prompts"]["count"] == initial_count + 1


def test_the_prompts_card_shows_the_pictures_that_stand_for_them(
    client: TestClient, completed_private_job
) -> None:
    """The card of the prompts shows the newest pictures of the shelf."""

    initial_count = _summary(client)["prompts"]["count"]
    answer = client.post(
        "/api/presets", json={"name": "Lantern", "prompt": "a brass lantern"}
    )
    assert answer.status_code == 201, answer.text
    preset_id = str(answer.json()["preset_id"])

    cover = client.patch(
        f"/api/presets/{preset_id}/cover",
        json={"job_id": completed_private_job.job_id},
    )
    assert cover.status_code == 200, cover.text
    thumb = cover.json()["cover_thumb_url"]
    assert thumb, "the prompt has no picture of its own"

    found = _summary(client)
    assert found["prompts"]["count"] == initial_count + 1
    assert found["prompts"]["thumbnails"] == [thumb]


def test_the_answer_carries_no_name_and_no_prompt(client: TestClient) -> None:
    """The cards are drawn from numbers: the words stay where they are."""

    _upload(client, "character", "Mara in a red coat")
    answer = client.post(
        "/api/presets", json={"name": "Lantern", "prompt": "a brass lantern"}
    )
    assert answer.status_code == 201, answer.text
    body = client.get("/api/libraries/summary").text
    assert "Mara" not in body
    assert "red coat" not in body
    assert "Lantern" not in body
    assert "brass lantern" not in body
    assert "display_name" not in body
    # The card of the prompts is named; the words of a prompt are not.
    assert '"prompt"' not in body


def test_a_library_picture_can_be_renamed(client: TestClient) -> None:
    asset_id = _upload(client, "character", "Old")
    response = client.patch(f"/api/assets/{asset_id}", json={"display_name": "  Ada  "})
    assert response.status_code == 200, response.text
    assert response.json()["display_name"] == "Ada"
    names = [item["display_name"] for item in client.get("/api/assets?kind=character").json()["items"]]
    assert names == ["Ada"]

    assert client.patch(f"/api/assets/{asset_id}", json={"display_name": "   "}).status_code == 400
    assert client.patch(f"/api/assets/{asset_id}", json={"display_name": "x" * 61}).status_code in (400, 422)
    assert client.patch("/api/assets/nope", json={"display_name": "Ada"}).status_code == 404
