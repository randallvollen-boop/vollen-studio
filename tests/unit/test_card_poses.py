"""A reference card made from pose pictures: the person of the card is
drawn in the pose of each picture.

Nothing here reaches the network: the local connector is a fake that
answers with a small picture.
"""

from __future__ import annotations

import io
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import cards as cards_module
from studio_mac.app import create_app
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.models import AssetKind, JobState

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}


def png_bytes(width: int = 8, height: int = 8) -> bytes:
    """A small valid picture, built without any library."""

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 180, 160)).save(out, format="PNG")
    return out.getvalue()


class LocalConnector:
    """A local connector that answers without a network."""

    def __init__(self, spec: Any) -> None:
        self.spec = spec
        self.submitted: list[SubmitContext] = []

    async def submit(self, context: SubmitContext) -> SubmitResult:
        self.submitted.append(context)
        return SubmitResult(external_id=f"ext-{context.job_id}")

    async def poll(self, external_id: str) -> PollResult:
        return PollResult(state=JobState.COMPLETED, result={"fake": True})

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(png_bytes())
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        return None


@pytest.fixture
def make_client(settings, specs):
    """A client with the routes of the card and one local connector."""

    def build() -> TestClient:
        connector = LocalConnector(specs["local"]())
        app = create_app(settings=settings, connectors=[connector])
        return TestClient(app, headers=HEAD)

    return build


def library_picture(client: TestClient, kind: str, name: str) -> str:
    """A library picture on this Mac, and its id."""

    record = client.app.state.assets.create_from_bytes(
        kind=AssetKind(kind),
        display_name=name,
        content=png_bytes(),
        mime_type="image/png",
    )
    return record.asset_id


def wait_for_card(client: TestClient, card_id: str, timeout: float = 30.0) -> dict:
    """Wait until the card reaches a state that will not change."""

    deadline = time.monotonic() + timeout
    progress: dict = {}
    while time.monotonic() < deadline:
        response = client.get("/api/cards/" + card_id)
        assert response.status_code == 200, response.text
        progress = response.json()
        if progress["state"] in ("completed", "failed", "cancelled"):
            return progress
        time.sleep(0.02)
    raise AssertionError(f"the card did not finish: {progress}")


# --------------------------------------------------------------------------
# the layout
# --------------------------------------------------------------------------


def test_the_layout_follows_the_number_of_poses() -> None:
    assert cards_module.layout_for_count(2) == "2x1"
    assert cards_module.layout_for_count(3) == "2x2"
    assert cards_module.layout_for_count(4) == "2x2"
    assert cards_module.layout_for_count(5) == "3x2"
    assert cards_module.layout_for_count(6) == "3x2"
    assert cards_module.layout_for_count(7) == "3x3"
    assert cards_module.layout_for_count(9) == "3x3"


def test_the_sheet_holds_two_across_for_a_row_of_two() -> None:
    assert cards_module.columns_of("2x1") == 2
    assert cards_module.columns_of("2x2") == 2
    assert cards_module.columns_of("3x2") == 3
    assert cards_module.columns_of("3x3") == 3


# --------------------------------------------------------------------------
# the card
# --------------------------------------------------------------------------


def test_a_card_from_pose_pictures_makes_one_job_for_every_pose(
    make_client, monkeypatch
) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        poses = [
            library_picture(client, "pose", "Mara pose 1"),
            library_picture(client, "pose", "Mara pose 2"),
            library_picture(client, "pose", "Mara pose 3"),
            library_picture(client, "pose", "Mara pose 4"),
        ]
        started = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "pose_references": [{"asset_id": item} for item in poses],
            },
        )
        assert started.status_code == 202, started.text
        answer = started.json()
        assert answer["total"] == 4

        progress = wait_for_card(client, answer["card_id"])
        assert progress["state"] == "completed", progress
        assert len(progress["cell_job_ids"]) == 4

        # Every panel is the card pose job with the pose picture as its
        # second picture: the person first, the pose second.
        for job_id in progress["cell_job_ids"]:
            record = client.app.state.jobs.get(job_id)
            inputs = record.request["inputs"]
            assert len(inputs) == 2
            assert inputs[0]["id"] == person
            assert inputs[1]["id"] in poses

        # The sheet says which layout it was laid out in.
        sheet = client.app.state.jobs.get(progress["job_id"])
        assert sheet.request["layout"] == "2x2"


def test_the_identity_of_the_person_is_locked(make_client, monkeypatch) -> None:
    """The person is image 1, and the pose lends the body and nothing else."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        pose = library_picture(client, "pose", "Mara pose")
        started = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "pose_references": [{"asset_id": pose}, {"asset_id": pose}],
            },
        )
        assert started.status_code == 202, started.text
        progress = wait_for_card(client, started.json()["card_id"])
        assert progress["state"] == "completed", progress

        record = client.app.state.jobs.get(progress["cell_job_ids"][0])
        prompt = record.request["prompt"]
        assert "Use the person in image 1 as the subject." in prompt
        assert "Keep their face, hairstyle, skin tone and body shape" in prompt
        assert "Change only the body position to match the pose in image 2." in prompt
        assert "Do not take the face, hair, clothing or background from image 2." in prompt
        assert "Plain light grey studio background" in prompt


def test_the_pose_picture_is_read_small_and_is_marked(make_client, monkeypatch) -> None:
    """A pose picture lends a body position, so it is read small."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        pose = library_picture(client, "pose", "Mara pose")
        other = library_picture(client, "pose", "Mara pose 2")
        started = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "pose_references": [{"asset_id": pose}, {"asset_id": other}],
            },
        )
        assert started.status_code == 202, started.text
        progress = wait_for_card(client, started.json()["card_id"])
        assert progress["state"] == "completed", progress

        record = client.app.state.jobs.get(progress["cell_job_ids"][0])
        # The shrink of the pose pictures rides the job: the setting of
        # the operator is kept with it.
        assert record.request["pose_megapixels"] == 0.25

        # Typed staged names stay role based. The pose marker travels as
        # connector metadata, so Local Comfy can still mark its upload and
        # the graph reads only that picture small.
        connector = client.app.state.registry.connector(record.connector_id)
        context = next(
            item for item in connector.submitted if item.job_id == record.job_id
        )
        assert [item.path.name for item in context.inputs] == [
            "reference_image-001.png",
            "reference_image-002.png",
        ]
        assert [item.is_pose for item in context.inputs] == [False, True]


def test_the_sheet_of_a_card_from_pose_pictures(make_client, monkeypatch) -> None:
    """The finished panels are laid out on the sheet as they are."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        poses = [
            library_picture(client, "pose", "One"),
            library_picture(client, "pose", "Two"),
        ]
        started = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "pose_references": [{"asset_id": item} for item in poses],
            },
        )
        progress = wait_for_card(client, started.json()["card_id"])
        assert progress["state"] == "completed", progress

        sheet = client.app.state.jobs.get(progress["job_id"])
        assert sheet.request["layout"] == "2x1"

        from PIL import Image

        detail = client.get("/api/jobs/" + progress["job_id"]).json()
        picture = client.get(detail["artifacts"][0]["url"])
        with Image.open(io.BytesIO(picture.content)) as image:
            # Two panels across, and the room for the label under them.
            assert image.size[0] == 2 * 8 + cards_module.GUTTER_PX
            assert image.size[1] == 8 + max(
                cards_module.LABEL_HEIGHT_PX, 8 // 16
            )


def test_a_picture_that_is_not_a_pose_is_refused(make_client) -> None:
    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        outfit = library_picture(client, "outfit", "Coat")
        answer = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "pose_references": [
                    {"asset_id": outfit},
                    {"asset_id": outfit},
                ],
            },
        )
        assert answer.status_code == 400, answer.text
        assert answer.json()["field"] == "pose_references"


def test_too_few_or_too_many_pose_pictures_are_refused(make_client) -> None:
    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        one = library_picture(client, "pose", "One")
        too_many = [
            library_picture(client, "pose", "Pose " + str(index))
            for index in range(10)
        ]
        answer = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "pose_references": [{"asset_id": one}],
            },
        )
        assert answer.status_code == 400, answer.text
        assert answer.json()["field"] == "pose_references"

        answer = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "pose_references": [{"asset_id": item} for item in too_many],
            },
        )
        assert answer.status_code == 400, answer.text
        assert answer.json()["field"] == "pose_references"


def test_a_card_without_a_standard_or_a_pose_is_refused(make_client) -> None:
    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/cards",
            json={"source": {"asset_id": person}},
        )
        assert answer.status_code == 422, answer.text
        assert answer.json()["code"] == "invalid_request"


def test_a_card_names_one_way_of_making_it(make_client) -> None:
    """A card is made either from a standard or from pose pictures."""

    with make_client() as client:
        person = library_picture(client, "character", "Mara")
        pose = library_picture(client, "pose", "One")
        both = client.post(
            "/api/cards",
            json={
                "source": {"asset_id": person},
                "standard_id": "std-2x2",
                "pose_references": [{"asset_id": pose}],
            },
        )
        assert both.status_code == 422, both.text
        assert both.json()["code"] == "invalid_request"

        neither = client.post(
            "/api/cards",
            json={"source": {"asset_id": person}},
        )
        assert neither.status_code == 422, neither.text
        assert neither.json()["code"] == "invalid_request"
