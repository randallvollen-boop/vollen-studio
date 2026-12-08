"""The pictures of a character: one person, several views.

A character keeps its id and its name, and its other views are rows of
their own that the libraries never show. The picture behind an id moves
with its own origin, so a job that made a picture still says where the
picture came from.

Nothing here reaches the network: the library is the one of a temporary
Mac, and the pictures are made here.
"""

from __future__ import annotations

import io
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image

from studio_mac.models import AssetKind


def png_bytes(color: str = "red") -> bytes:
    """A small valid picture."""

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, "PNG")
    return buffer.getvalue()


def make_character(client: TestClient, name: str = "Mara") -> str:
    """A character in the library, and its id."""

    response = client.post(
        f"/api/assets?kind=character&name={name}",
        content=png_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    return response.json()["asset_id"]


def add_picture(client: TestClient, root: str, color: str = "green") -> str:
    """One more picture of a character, and its id."""

    response = client.post(
        f"/api/assets/{root}/references",
        content=png_bytes(color),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    return response.json()["reference_images"][-1]["asset_id"]


def test_the_origin_of_a_picture_goes_with_the_picture(
    client: TestClient, local_submit: dict[str, Any]
) -> None:
    """The job that made a picture is the origin of the picture, not of
    the row that holds it."""

    job = client.post("/api/jobs", json=local_submit, headers={"X-Agent-Origin": "claude"})
    assert job.status_code == 202, job.text
    job_id = job.json()["job_id"]

    assets = client.app.state.assets
    root = assets.create_from_bytes(
        kind=AssetKind.CHARACTER,
        display_name="Mara",
        content=png_bytes("red"),
        mime_type="image/png",
        source_job_id=job_id,
    )
    child = assets.append_character_picture(
        root.asset_id, content=png_bytes("green"), mime_type="image/png"
    )
    assert assets.get(root.asset_id).source_job_id == job_id
    assert assets.get(child.asset_id).source_job_id is None

    # The picture of the child comes first: the rows keep their place,
    # and the picture moves.
    response = client.patch(
        f"/api/assets/{root.asset_id}",
        json={"reference_asset_ids": [child.asset_id, root.asset_id]},
    )
    assert response.status_code == 200, response.text
    assert assets.get(root.asset_id).source_job_id is None
    assert assets.get(child.asset_id).source_job_id == job_id

    # The front picture is taken out: the next one takes its place, and
    # the origin of the picture that is in front is the origin of the
    # character now.
    response = client.delete(
        f"/api/assets/{root.asset_id}/references/{root.asset_id}"
    )
    assert response.status_code == 200, response.text
    assert assets.get(root.asset_id).source_job_id == job_id
    assert assets.get(child.asset_id) is None


def test_the_front_of_a_character_keeps_its_id_and_its_import_key(
    client: TestClient,
) -> None:
    """The id of a character is the front of it: the name and the key of
    the import stay where they are when the pictures change."""

    assets = client.app.state.assets
    root = assets.create_from_bytes(
        kind=AssetKind.CHARACTER,
        display_name="Mara",
        content=png_bytes("red"),
        mime_type="image/png",
        legacy_import_key="mara-from-the-web",
    )
    child = assets.append_character_picture(
        root.asset_id, content=png_bytes("green"), mime_type="image/png"
    )
    response = client.patch(
        f"/api/assets/{root.asset_id}",
        json={
            "reference_asset_ids": [child.asset_id, root.asset_id],
            "appearance_note": "Dark hair, green eyes.",
        },
    )
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["asset_id"] == root.asset_id
    assert answer["appearance_note"] == "Dark hair, green eyes."
    assert answer["reference_images"][0]["asset_id"] == root.asset_id
    assert assets.get(root.asset_id).legacy_import_key == "mara-from-the-web"
    assert assets.get(child.asset_id).legacy_import_key is None


def test_the_words_of_a_character_may_be_cleared(client: TestClient) -> None:
    """An empty note says that the character has no words yet."""

    root = make_character(client)
    response = client.patch(
        f"/api/assets/{root}", json={"appearance_note": "Green eyes."}
    )
    assert response.status_code == 200, response.text
    assert response.json()["appearance_note"] == "Green eyes."

    add_picture(client, root, "blue")
    listed = client.get("/api/assets?kind=character").json()["items"]
    assert listed[0]["appearance_note"] == "Green eyes."

    response = client.patch(f"/api/assets/{root}", json={"appearance_note": ""})
    assert response.status_code == 200, response.text
    assert response.json()["appearance_note"] == ""


def test_the_other_views_are_not_library_items_of_their_own(
    client: TestClient,
) -> None:
    """A view of a character is a picture of it, never a character of the
    library."""

    root = make_character(client)
    child = add_picture(client, root, "blue")
    assets = client.app.state.assets

    assert [row.asset_id for row in assets.list(kind=AssetKind.CHARACTER)] == [root]
    assert assets.counts()[AssetKind.CHARACTER] == 1
    newest = assets.newest(kind=AssetKind.CHARACTER, limit=5)
    assert [row.asset_id for row in newest] == [root]
    assert assets.find_by_name(AssetKind.CHARACTER, "Mara").asset_id == root

    listed = client.get("/api/assets?kind=character").json()["items"]
    assert [item["asset_id"] for item in listed] == [root]
    assert len(listed[0]["reference_images"]) == 2

    answer = client.get(f"/api/agent/library/{child}")
    assert answer.status_code == 404, answer.text
    answer = client.get(f"/api/agent/library/{root}")
    assert answer.status_code == 200, answer.text


def test_a_picture_of_another_library_may_not_take_a_note_or_a_view(
    client: TestClient,
) -> None:
    """Only a character has a set of pictures."""

    pose = client.post(
        "/api/assets?kind=pose&name=A%20pose",
        content=png_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert pose.status_code == 201, pose.text
    pose_id = pose.json()["asset_id"]

    response = client.patch(
        f"/api/assets/{pose_id}", json={"appearance_note": "Green eyes."}
    )
    assert response.status_code == 400, response.text

    response = client.post(
        f"/api/assets/{pose_id}/references",
        content=png_bytes("blue"),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 400, response.text

    response = client.delete(f"/api/assets/{pose_id}/references/{pose_id}")
    assert response.status_code == 400, response.text
