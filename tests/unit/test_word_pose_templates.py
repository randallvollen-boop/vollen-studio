"""The templates made of poses in words: a whole template made of them."""

from __future__ import annotations

from fastapi.testclient import TestClient

from studio_mac import cards as cards_module

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The poses in words this Mac ships with.
WORD_POSES: list[dict[str, str]] = [
    {"id": "standing", "label": "Standing",
     "phrase": "standing upright, weight on one leg, arms relaxed at the sides"},
    {"id": "walking", "label": "Walking",
     "phrase": "walking toward the camera mid-stride, arms swinging naturally"},
    {"id": "sitting", "label": "Sitting",
     "phrase": "sitting on a chair, back straight, hands resting on the thighs"},
    {"id": "cross-legged", "label": "Cross-legged",
     "phrase": "sitting cross-legged on the floor, hands resting on the knees"},
    {"id": "leaning", "label": "Leaning",
     "phrase": "leaning one shoulder against a wall, arms loosely crossed"},
    {"id": "over-the-shoulder", "label": "Over the shoulder",
     "phrase": "standing turned away, looking back over the left shoulder"},
    {"id": "arms-crossed", "label": "Arms crossed",
     "phrase": "standing facing the camera with arms crossed"},
    {"id": "hands-in-pockets", "label": "Hands in pockets",
     "phrase": "standing relaxed with both hands in the pockets"},
    {"id": "hand-on-hip", "label": "Hand on hip",
     "phrase": "standing with one hand on the hip, the other arm relaxed"},
    {"id": "kneeling", "label": "Kneeling",
     "phrase": "kneeling on one knee, the other foot flat on the ground"},
    {"id": "lying", "label": "Lying",
     "phrase": "lying on the side, head propped on one hand"},
    {"id": "running", "label": "Running",
     "phrase": "running toward the camera, mid-stride, arms pumping"},
]


# --------------------------------------------------------------------------
# a whole template
# --------------------------------------------------------------------------


def test_a_template_made_of_four_word_poses(client: TestClient) -> None:
    answer = client.post(
        "/api/card-standards/word-poses/template",
        json={"word_pose_ids": ["standing", "walking", "sitting", "leaning"]},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["layout"] == "2x2"
    assert body["mode"] == "per_pose"
    assert len(body["cells"]) == 4
    assert [cell["label"] for cell in body["cells"]] == [
        "Standing",
        "Walking",
        "Sitting",
        "Leaning",
    ]
    assert body["cells"][0]["prompt"] == (
        "standing upright, weight on one leg, arms relaxed at the sides"
    )
    # The name is one the operator may change.
    assert body["name"] == "Word poses 1"
    assert body["background"].startswith("Plain light grey studio background")


def test_a_template_made_of_nine_word_poses(client: TestClient) -> None:
    answer = client.post(
        "/api/card-standards/word-poses/template",
        json={"word_pose_ids": [entry["id"] for entry in WORD_POSES[:9]]},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["layout"] == "3x3"
    assert len(body["cells"]) == 9
    assert [cell["label"] for cell in body["cells"]] == [
        entry["label"] for entry in WORD_POSES[:9]
    ]


def test_the_cells_no_word_pose_filled_keep_the_shipped_text(
    client: TestClient,
) -> None:
    """Seven word poses fill seven cells: the other two keep their text."""

    answer = client.post(
        "/api/card-standards/word-poses/template",
        json={"word_pose_ids": [entry["id"] for entry in WORD_POSES[:7]]},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["layout"] == "3x3"
    assert len(body["cells"]) == 9
    assert [cell["label"] for cell in body["cells"]][7:] == [
        "Sitting",
        "Walking",
    ]


def test_a_template_of_too_few_word_poses_is_refused(client: TestClient) -> None:
    answer = client.post(
        "/api/card-standards/word-poses/template",
        json={"word_pose_ids": ["standing", "walking", "sitting"]},
        headers=HEAD,
    )
    assert answer.status_code == 400, answer.text
    assert answer.json()["field"] == "word_pose_ids"


def test_a_template_of_a_pose_that_is_not_known_is_refused(
    client: TestClient,
) -> None:
    answer = client.post(
        "/api/card-standards/word-poses/template",
        json={
            "word_pose_ids": [
                "standing",
                "walking",
                "sitting",
                "no-such-pose",
            ]
        },
        headers=HEAD,
    )
    assert answer.status_code == 404, answer.text
    assert answer.json()["field"] == "word_pose_ids"


def test_the_second_template_of_word_poses_gets_another_name(
    client: TestClient,
) -> None:
    first = client.post(
        "/api/card-standards/word-poses/template",
        json={"word_pose_ids": [entry["id"] for entry in WORD_POSES[:4]]},
        headers=HEAD,
    )
    assert first.json()["name"] == "Word poses 1"

    saved = client.post(
        "/api/card-standards",
        json={
            "name": first.json()["name"],
            "layout": first.json()["layout"],
            "mode": first.json()["mode"],
            "background": first.json()["background"],
            "cells": first.json()["cells"],
        },
        headers=HEAD,
    )
    assert saved.status_code == 201, saved.text

    second = client.post(
        "/api/card-standards/word-poses/template",
        json={"word_pose_ids": [entry["id"] for entry in WORD_POSES[4:8]]},
        headers=HEAD,
    )
    assert second.json()["name"] == "Word poses 2"


def test_the_link_of_a_template_is_a_copy(client: TestClient) -> None:
    """A word pose that is edited later does not change the template."""

    draft = client.post(
        "/api/card-standards/word-poses/template",
        json={"word_pose_ids": [entry["id"] for entry in WORD_POSES[:4]]},
        headers=HEAD,
    ).json()
    saved = client.post(
        "/api/card-standards",
        json={
            "name": draft["name"],
            "layout": draft["layout"],
            "mode": draft["mode"],
            "background": draft["background"],
            "cells": draft["cells"],
        },
        headers=HEAD,
    )
    assert saved.status_code == 201, saved.text
    standard_id = saved.json()["standard_id"]

    client.patch(
        "/api/preferences",
        json={
            "word_poses": {
                "items": [
                    dict(entry, phrase="something else entirely")
                    for entry in WORD_POSES
                ]
            }
        },
        headers=HEAD,
    )

    standard = client.get("/api/card-standards").json()["items"]
    kept = [item for item in standard if item["standard_id"] == standard_id][0]
    assert kept["cells"][0]["prompt"] == (
        "standing upright, weight on one leg, arms relaxed at the sides"
    )


def test_the_shipped_text_is_the_text_this_mac_ships_with() -> None:
    """The default cells of a template are the cells of the shipped one."""

    assert cards_module.word_pose_layout(4) == "2x2"
    assert cards_module.word_pose_layout(9) == "3x3"
    assert cards_module.SHIPPED_CELLS["2x2"][0] == (
        "Front",
        "Full body, facing the camera, standing straight, arms relaxed",
    )
    assert len(cards_module.SHIPPED_CELLS["3x3"]) == 9
