"""Two characters in one picture.

The characters of a picture are an ordered list: the first character and
the second one, each with the expression they wear. The list is made in
one place, and a client of before - one that says nothing about its
characters - keeps working: its character pictures are read from its
references.

Nothing here reaches the network: the picture service is a fake, and the
library is the one of a temporary Mac.
"""

from __future__ import annotations

import io
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image

from studio_mac.characters import characters_of
from studio_mac.limits import ABSOLUTE_MAX_CHARACTERS, ABSOLUTE_MAX_REFERENCES


def png_bytes(width: int = 8, height: int = 8) -> bytes:
    """A small valid picture."""

    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(buffer, "PNG")
    return buffer.getvalue()


def library_picture(client: TestClient, kind: str, name: str) -> str:
    """A library picture on this Mac, and its id."""

    response = client.post(
        f"/api/assets?kind={kind}&name={name}",
        content=png_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    return response.json()["asset_id"]


def edit_body(local_submit: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """A request for an edit of this Mac."""

    body = dict(local_submit)
    body["capability"] = "edit"
    body["engine_id"] = "edit"
    body["width"] = None
    body["height"] = None
    body.update(extra)
    return body


# --------------------------------------------------------------------------
# the list of the characters
# --------------------------------------------------------------------------


def test_the_job_carries_the_characters_as_an_ordered_list(
    client: TestClient, local_submit: dict
) -> None:
    """The job says who is in the picture, and in which order."""

    first = library_picture(client, "character", "Mara")
    second = library_picture(client, "character", "Ben")
    body = edit_body(
        local_submit,
        references=[{"asset_id": first}, {"asset_id": second}],
        characters=[
            {"asset_id": first, "expression": "a warm, natural smile",
             "expression_id": "smile"},
            {"asset_id": second, "expression": "a serious, composed expression"},
        ],
    )
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    record = client.app.state.jobs.get(job_id)
    assert record is not None
    assert record.request["characters"] == [
        {"asset_id": first, "expression": "a warm, natural smile",
         "expression_id": "smile"},
        {"asset_id": second, "expression": "a serious, composed expression",
         "expression_id": None},
    ]


def test_the_recipe_names_both_characters(
    client: TestClient, local_submit: dict
) -> None:
    """The recipe of a picture with two people in it says who they are."""

    first = library_picture(client, "character", "Mara")
    second = library_picture(client, "character", "Ben")
    body = edit_body(
        local_submit,
        references=[{"asset_id": first}, {"asset_id": second}],
        characters=[
            {"asset_id": first, "expression": "a warm, natural smile"},
            {"asset_id": second},
        ],
    )
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    recipe = client.get("/api/jobs/" + job_id + "/recipe")
    assert recipe.status_code == 200, recipe.text
    characters = recipe.json()["characters"]
    assert [entry["number"] for entry in characters] == [1, 2]
    assert [entry["name"] for entry in characters] == ["Mara", "Ben"]
    assert [entry["asset_id"] for entry in characters] == [first, second]
    assert characters[0]["expression"] == "a warm, natural smile"
    assert characters[1]["expression"] is None


def test_a_job_of_an_older_client_names_its_character(
    client: TestClient, local_submit: dict
) -> None:
    """A request that says nothing about its characters is read from them.

    The pictures of the request are read in order, and a picture whose
    library record says it is a character is a character of the picture.
    """

    character = library_picture(client, "character", "Mara")
    pose = library_picture(client, "pose", "Standing")
    body = edit_body(
        local_submit,
        references=[{"asset_id": character}, {"asset_id": pose}],
    )
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    recipe = client.get("/api/jobs/" + job_id + "/recipe")
    assert recipe.status_code == 200, recipe.text
    characters = recipe.json()["characters"]
    assert len(characters) == 1
    assert characters[0]["asset_id"] == character
    assert characters[0]["name"] == "Mara"
    assert characters[0]["number"] == 1


def test_a_job_without_a_character_carries_no_characters(
    client: TestClient, local_submit: dict
) -> None:
    """A picture of a place is not a picture of a person."""

    place = library_picture(client, "location", "Beach")
    body = edit_body(local_submit, references=[{"asset_id": place}])
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    recipe = client.get("/api/jobs/" + job_id + "/recipe")
    assert recipe.status_code == 200, recipe.text
    assert recipe.json()["characters"] == []


def test_the_absolute_character_limit_matches_the_reference_limit() -> None:
    """Characters have no lower product-wide limit than pictures."""

    assert ABSOLUTE_MAX_CHARACTERS == ABSOLUTE_MAX_REFERENCES


def test_a_three_picture_engine_refuses_three_characters_and_a_pose(
    client: TestClient, local_submit: dict
) -> None:
    """The engine budget, not a character cap, rejects a fourth picture."""

    first = library_picture(client, "character", "Mara")
    second = library_picture(client, "character", "Ben")
    third = library_picture(client, "character", "Clea")
    body = edit_body(
        local_submit,
        references=[
            {"asset_id": first}, {"asset_id": second}, {"asset_id": third},
            {"asset_id": library_picture(client, "pose", "Standing")},
        ],
        characters=[
            {"asset_id": first},
            {"asset_id": second},
            {"asset_id": third},
        ],
    )
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "reference_count"
    assert response.json()["message"] == (
        "The number of reference pictures is not right for that choice."
    )


def test_a_character_that_is_not_in_the_library_is_refused(
    client: TestClient, local_submit: dict
) -> None:
    """A character that is not here is not a person of the picture."""

    place = library_picture(client, "location", "Beach")
    body = edit_body(
        local_submit,
        references=[{"asset_id": place}],
        characters=[{"asset_id": "0" * 32}],
    )
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 404, response.text
    assert response.json()["code"] == "asset_not_found"


# --------------------------------------------------------------------------
# the picture limit
# --------------------------------------------------------------------------


def test_a_request_may_not_carry_more_pictures_than_the_limit(
    client: TestClient, local_submit: dict
) -> None:
    """Four pictures do not fit: this Mac allows three.

    The Mac says it in words, and the word is the same one the screen
    shows.
    """

    body = edit_body(
        local_submit,
        references=[{"asset_id": f"asset-{number}"} for number in range(4)],
    )
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "reference_count"
    assert response.json()["message"] == (
        "The number of reference pictures is not right for that choice."
    )


def test_three_pictures_still_fit(client: TestClient, local_submit: dict) -> None:
    """The limit of this Mac is three pictures, and three are taken."""

    first = library_picture(client, "character", "Mara")
    second = library_picture(client, "character", "Ben")
    third = library_picture(client, "pose", "Standing")
    body = edit_body(
        local_submit,
        references=[
            {"asset_id": first},
            {"asset_id": second},
            {"asset_id": third},
        ],
    )
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text


# --------------------------------------------------------------------------
# the normaliser
# --------------------------------------------------------------------------


def test_the_list_of_the_request_wins_over_the_references() -> None:
    """A request that names its characters is taken as it is."""

    found = characters_of(
        {
            "characters": [{"asset_id": "one", "expression": "a smile"}],
            "references": [{"asset_id": "two"}],
        },
        lambda asset_id: True,
    )
    assert found == [
        {"asset_id": "one", "expression": "a smile", "expression_id": None}
    ]


def test_the_references_are_read_when_the_request_names_nothing() -> None:
    """A request of an older client is read from its references."""

    found = characters_of(
        {"references": [{"asset_id": "one"}, {"asset_id": "two"}, {"job_id": "x"}]},
        lambda asset_id: asset_id == "two",
    )
    assert found == [
        {"asset_id": "two", "expression": None, "expression_id": None}
    ]


def test_the_list_holds_the_product_wide_reference_ceiling() -> None:
    """The normaliser leaves room for every picture a supported engine can take."""

    found = characters_of(
        {
            "characters": [
                {"asset_id": "one"},
                {"asset_id": "two"},
                {"asset_id": "three"},
            ]
        },
        lambda asset_id: True,
    )
    assert [entry["asset_id"] for entry in found] == ["one", "two", "three"]
