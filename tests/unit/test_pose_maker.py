"""The pose maker: a plain mannequin in the pose of a picture.

The settings the tool obeys, the job it makes, and the picture it leaves
in the Pose library.
"""

from __future__ import annotations

import struct
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from studio_mac import pose_maker
from studio_mac.app import create_app
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.models import (
    AssetKind,
    ConnectorKind,
    ConnectorState,
    JobState,
    MediaType,
    PrivacyClass,
    ReferenceInput,
)
from studio_mac.registry import CapabilitySpec, ConnectorSpec, EngineSpec, SizeSpec
from studio_mac.repositories import JobRecord
from studio_mac.sizes import SIZE_TABLE
from studio_mac.workflows import EDIT_SET

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The origin of the page the test client talks to.
ORIGIN = {"Origin": "http://testserver", "X-Studio-Request": "1"}


def png_bytes(width: int = 8, height: int = 8) -> bytes:
    """A small valid picture, built without any library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x0c\x22\x38" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def library_picture(
    client: TestClient, kind: str, name: str, width: int = 8, height: int = 8
) -> str:
    """A library picture on this Mac, and its id."""

    record = client.app.state.assets.create_from_bytes(
        kind=AssetKind(kind),
        display_name=name,
        content=png_bytes(width, height),
        mime_type="image/png",
    )
    return record.asset_id


def wait_for_job(client: TestClient, job_id: str, timeout: float = 10.0) -> dict:
    """Wait until the job has reached its final state."""

    deadline = time.monotonic() + timeout
    body: dict = {}
    while time.monotonic() < deadline:
        body = client.get("/api/jobs/" + job_id).json()
        if body.get("state") in ("completed", "failed", "cancelled"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"the job did not finish: {body}")


def wait_for_pose(client: TestClient, timeout: float = 10.0) -> list:
    """Wait until the picture of a finished job is in the library.

    The job is settled a moment before its picture is put in the
    library, and the test must not race that moment.
    """

    deadline = time.monotonic() + timeout
    items: list = []
    while time.monotonic() < deadline:
        items = client.get("/api/assets?kind=pose").json()["items"]
        if items:
            return items
        time.sleep(0.02)
    return items


def wait_for_the_mark(client: TestClient, job_id: str, timeout: float = 10.0) -> bool:
    """Wait until the job says that its picture is in the library."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        record = client.app.state.jobs.get(job_id)
        if record is not None and (record.result or {}).get("pose_saved"):
            return True
        time.sleep(0.02)
    return False


# --------------------------------------------------------------------------
# a picture service of our own
# --------------------------------------------------------------------------


def pose_local_spec(with_klein: bool = True, with_krea: bool = False) -> ConnectorSpec:
    """The picture service of this Mac, with the engines it may edit with.

    The Klein files may be here or not: the rule of this Mac picks the
    Klein engine when they are, and the Qwen edit engine when they are
    not. The Krea engine may be published as well: an engine whose files
    are not here is published, and it says why it may not run.
    """

    table = tuple(
        SizeSpec(width=width, height=height, proven=True, shape=shape, tier=tier)
        for (shape, tier), (width, height) in SIZE_TABLE.items()
    )
    engines = [
        EngineSpec(
            id="edit",
            label="Edit",
            capabilities=frozenset({"edit"}),
            sizes=table,
            size_table=table,
            min_refs=1,
            max_refs=16,
            speed_lora_options=(True, False),
            default_speed_lora=True,
        )
    ]
    if with_klein:
        engines.insert(
            0,
            EngineSpec(
                id="klein",
                label="Klein",
                capabilities=frozenset({"edit"}),
                sizes=table,
                size_table=table,
                min_refs=1,
                max_refs=3,
                speed_lora_options=(False,),
                default_speed_lora=False,
            ),
        )
    if with_krea:
        engines.append(
            EngineSpec(
                id="krea",
                label="Krea",
                capabilities=frozenset({"edit"}),
                sizes=table,
                size_table=table,
                min_refs=1,
                max_refs=3,
                speed_lora_options=(False,),
                default_speed_lora=False,
                proven=False,
                unavailable_reason="Download the Krea 2 files in Settings",
            ),
        )
    return ConnectorSpec(
        id="local_comfy",
        label="This Mac",
        kind=ConnectorKind.LOCAL,
        privacy_class=PrivacyClass.LOCAL_ONLY,
        capabilities=(
            CapabilitySpec(
                id="edit",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=16,
                engines=tuple(engines),
            ),
        ),
        configured=True,
        enabled=True,
        key_present=False,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint=None,
        latency_hint=None,
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


class PoseConnector:
    """A connector that answers without a network."""

    def __init__(self, spec: ConnectorSpec, *, fail: bool = False) -> None:
        self.spec = spec
        self.fail = fail

    async def submit(self, context: SubmitContext) -> SubmitResult:
        if self.fail:
            raise RuntimeError("the picture service refused the request")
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


def pose_client(
    settings,
    *,
    with_klein: bool = True,
    with_krea: bool = False,
    fail: bool = False,
) -> TestClient:
    """A client whose picture service answers as this test needs it."""

    spec = pose_local_spec(with_klein=with_klein, with_krea=with_krea)
    return TestClient(
        create_app(settings=settings, connectors=[PoseConnector(spec, fail=fail)])
    )


# --------------------------------------------------------------------------
# the settings of the tool
# --------------------------------------------------------------------------


def test_a_fresh_install_makes_pose_pictures_with_the_mannequin(
    client: TestClient,
) -> None:
    body = client.get("/api/preferences").json()
    assert body["defaults"]["pose_maker_method"] == "mannequin"
    assert body["defaults"]["pose_maker_engine"] is None
    assert body["defaults"]["pose_maker_prompt"] == ""


def test_the_settings_of_the_pose_maker_come_back(settings) -> None:
    with pose_client(settings) as client:
        answer = client.patch(
            "/api/preferences",
            json={"defaults": {
                "pose_maker_method": "mannequin",
                "pose_maker_engine": "klein",
                "pose_maker_prompt": "a plain grey mannequin in the same pose",
            }},
            headers=HEAD,
        )
        assert answer.status_code == 200, answer.text
        body = client.get("/api/preferences").json()["defaults"]
        assert body["pose_maker_method"] == "mannequin"
        assert body["pose_maker_engine"] == "klein"
        assert body["pose_maker_prompt"] == "a plain grey mannequin in the same pose"


def test_the_stick_figure_is_ignored(client: TestClient) -> None:
    """A pose picture is the mannequin. An old client that still sends
    the stick figure is not refused: the choice is ignored."""

    response = client.patch(
        "/api/preferences",
        json={"defaults": {"pose_maker_method": "skeleton"}},
        headers=HEAD,
    )
    assert response.status_code == 200, response.text
    assert response.json()["defaults"]["pose_maker_method"] == "mannequin"
    # The method that is stored did not move.
    stored = client.get("/api/preferences").json()["defaults"]
    assert stored["pose_maker_method"] == "mannequin"


def test_an_engine_that_is_not_known_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        json={"defaults": {"pose_maker_engine": "no-such-engine"}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "not_proven"
    stored = client.get("/api/preferences").json()["defaults"]
    assert stored["pose_maker_engine"] is None


def test_the_engine_of_the_pose_maker_may_be_put_back(settings) -> None:
    with pose_client(settings) as client:
        client.patch(
            "/api/preferences",
            json={"defaults": {"pose_maker_engine": "klein"}},
            headers=HEAD,
        )
        answer = client.patch(
            "/api/preferences",
            json={"defaults": {"pose_maker_engine": None}},
            headers=HEAD,
        )
        assert answer.status_code == 200, answer.text
        stored = client.get("/api/preferences").json()["defaults"]
        assert stored["pose_maker_engine"] is None


def test_an_engine_that_may_not_run_here_is_refused(settings) -> None:
    """An engine whose files are not here cannot be chosen."""

    with pose_client(settings, with_krea=True) as client:
        response = client.patch(
            "/api/preferences",
            json={"defaults": {"pose_maker_engine": "krea"}},
            headers=HEAD,
        )
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "not_proven"
        # The setting that is stored did not move.
        stored = client.get("/api/preferences").json()["defaults"]
        assert stored["pose_maker_engine"] is None


def test_a_prompt_of_nothing_puts_the_shipped_text_back(client: TestClient) -> None:
    client.patch(
        "/api/preferences",
        json={"defaults": {"pose_maker_prompt": "my own words"}},
        headers=HEAD,
    )
    client.patch(
        "/api/preferences",
        json={"defaults": {"pose_maker_prompt": ""}},
        headers=HEAD,
    )
    stored = client.get("/api/preferences").json()["defaults"]
    assert stored["pose_maker_prompt"] == ""
    # The words in force are the ones this Mac ships with.
    maker = client.get("/api/pose-maker").json()
    assert maker["prompt"] == ""
    assert maker["default_prompt"] == pose_maker.DEFAULT_POSE_PROMPT


def test_a_method_that_does_not_exist_is_never_read_back(
    client: TestClient,
) -> None:
    """A Mac that stored the stick figure before it was refused."""

    conn = client.app.state.db
    conn.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        ("defaults", '{"pose_maker_method": "skeleton"}', "2026-01-01T00:00:00+00:00"),
    )
    body = client.get("/api/preferences").json()["defaults"]
    assert body["pose_maker_method"] == "mannequin"


# --------------------------------------------------------------------------
# the rule of this Mac
# --------------------------------------------------------------------------


def test_the_default_engine_is_the_klein_one_when_it_is_here() -> None:
    assert pose_maker.default_pose_engine(["klein", "edit"]) == "klein"
    assert pose_maker.default_pose_engine(["edit", "klein"]) == "klein"


def test_the_default_engine_is_the_qwen_edit_one_without_the_klein_files() -> None:
    assert pose_maker.default_pose_engine(["edit"]) == "edit"
    assert pose_maker.default_pose_engine([]) is None


def test_the_default_engine_is_not_a_third_engine() -> None:
    """The rule names the Klein engine and the Qwen edit engine, and no
    other: an engine that is on this Mac by another name is not picked."""

    assert pose_maker.default_pose_engine(["krea"]) is None
    assert pose_maker.default_pose_engine(["krea", "edit"]) == "edit"
    assert pose_maker.default_pose_engine(["krea", "klein"]) == "klein"


def test_the_mac_picks_the_klein_engine_when_it_is_here(settings) -> None:
    with pose_client(settings) as client:
        maker = client.get("/api/pose-maker").json()
        assert maker["effective_engine"] == "klein"
        assert [engine["id"] for engine in maker["engines"]] == ["klein", "edit"]
        assert maker["engines"][0]["default"] is True


def test_the_mac_falls_back_to_the_qwen_edit_engine(settings) -> None:
    with pose_client(settings, with_klein=False) as client:
        maker = client.get("/api/pose-maker").json()
        assert maker["effective_engine"] == "edit"
        assert [engine["id"] for engine in maker["engines"]] == ["edit"]


def test_the_engine_the_operator_chose_is_the_one_that_is_used(settings) -> None:
    with pose_client(settings) as client:
        client.patch(
            "/api/preferences",
            json={"defaults": {"pose_maker_engine": "edit"}},
            headers=HEAD,
        )
        maker = client.get("/api/pose-maker").json()
        assert maker["engine"] == "edit"
        assert maker["effective_engine"] == "edit"


def test_a_chosen_engine_that_may_not_run_is_not_replaced_by_another_one(
    settings,
) -> None:
    """The engine the operator chose is the engine that draws.

    It may not run here, so no picture is made: a picture made with
    another engine would not be the picture that was asked for.
    """

    with pose_client(settings, with_krea=True) as client:
        # The engine was chosen while its files were here.
        client.app.state.db.execute(
            "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
            ("defaults", '{"pose_maker_engine": "krea"}', "2026-01-01T00:00:00+00:00"),
        )
        source = library_picture(client, "character", "Mara")
        response = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "not_proven"
        # No job was made, and no picture of another engine was made.
        assert client.get("/api/assets?kind=pose").json()["items"] == []


def test_the_screen_says_that_a_chosen_engine_may_not_run(settings) -> None:
    with pose_client(settings, with_krea=True) as client:
        client.app.state.db.execute(
            "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
            ("defaults", '{"pose_maker_engine": "krea"}', "2026-01-01T00:00:00+00:00"),
        )
        maker = client.get("/api/pose-maker").json()
        assert maker["engine"] == "krea"
        # No other engine is put in its place.
        assert maker["effective_engine"] is None
        row = [item for item in maker["engines"] if item["id"] == "krea"][0]
        assert row["available"] is False
        assert "Krea" in row["reason"]


# --------------------------------------------------------------------------
# the job the tool makes
# --------------------------------------------------------------------------


def test_the_job_of_the_tool_carries_one_picture_and_the_small_size() -> None:
    request = pose_maker.build_pose_request(
        engine_id="klein",
        connector_id="local_comfy",
        reference=ReferenceInput(asset_id="a-picture"),
        prompt="a plain grey mannequin",
    )
    assert request.tool_id == "pose-maker"
    assert request.capability == "edit"
    assert request.engine_id == "klein"
    assert request.connector_id == "local_comfy"
    # The size of the pose picture is set, not followed: a picture of
    # four thousand pixels must not make a pose picture of that size.
    assert request.edit_size == EDIT_SET
    assert request.seed is None
    assert len(request.references) == 1
    assert request.references[0].asset_id == "a-picture"
    assert (request.width, request.height) == (448, 576)
    # The picture the pose is copied from is read like any other picture:
    # the field is there, and it says nothing. A field that is not there
    # is filled in by the runner with the setting of the operator.
    assert "pose_megapixels" in request.model_fields_set
    assert request.pose_megapixels is None


# --------------------------------------------------------------------------
# the size of a pose picture
# --------------------------------------------------------------------------


def test_a_tall_picture_gives_a_portrait_pose() -> None:
    assert pose_maker.nearest_shape(900, 1200) == "portrait"
    assert pose_maker.pose_size(900, 1200) == (448, 576)


def test_a_wide_picture_gives_a_landscape_pose() -> None:
    assert pose_maker.nearest_shape(1200, 900) == "landscape"
    assert pose_maker.pose_size(1200, 900) == (576, 448)


def test_a_square_picture_gives_a_square_pose() -> None:
    assert pose_maker.nearest_shape(800, 800) == "square"
    assert pose_maker.pose_size(800, 800) == (512, 512)


def test_a_picture_of_sixteen_by_nine_gives_a_wide_pose() -> None:
    """A picture that is much wider than it is tall is wide."""

    assert pose_maker.nearest_shape(1920, 1080) == "wide"
    assert pose_maker.pose_size(1920, 1080) == (640, 352)


def test_the_shape_that_is_the_closest_to_the_picture_is_the_one_used() -> None:
    """Every shape of the table may be reached, and the nearest one wins."""

    assert pose_maker.nearest_shape(1000, 1000) == "square"
    assert pose_maker.nearest_shape(900, 1200) == "portrait"
    assert pose_maker.nearest_shape(1200, 900) == "landscape"
    assert pose_maker.nearest_shape(1920, 1080) == "wide"
    # The border between the landscape and the wide: the nearer one wins.
    assert pose_maker.nearest_shape(1500, 1000) == "landscape"
    assert pose_maker.nearest_shape(1600, 1000) == "wide"


def test_a_picture_of_four_thousand_pixels_still_gives_a_small_pose() -> None:
    """The size of the source does not become the size of the pose."""

    assert pose_maker.pose_size(4168, 3126) == (576, 448)
    assert pose_maker.pose_size(3126, 4168) == (448, 576)


def test_a_picture_without_a_size_keeps_the_shape_this_mac_uses() -> None:
    assert pose_maker.nearest_shape(None, None) == "portrait"
    assert pose_maker.nearest_shape(0, 0) == "portrait"
    assert pose_maker.pose_size(None, None) == (448, 576)


def test_a_tall_source_gives_the_small_portrait_size(settings) -> None:
    """The pose picture follows the picture the pose was copied from."""

    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara", 900, 1200)
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        record = client.app.state.jobs.get(answer.json()["job_id"])
        assert record is not None
        assert record.request["edit_size"] == EDIT_SET
        assert record.request["width"] == 448
        assert record.request["height"] == 576


def test_a_wide_source_gives_the_small_landscape_size(settings) -> None:
    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara", 1200, 900)
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        record = client.app.state.jobs.get(answer.json()["job_id"])
        assert record is not None
        assert record.request["edit_size"] == EDIT_SET
        assert record.request["width"] == 576
        assert record.request["height"] == 448


def test_a_source_of_sixteen_by_nine_gives_the_small_wide_size(settings) -> None:
    """The wide shape of the table is used for a wide picture."""

    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara", 1920, 1080)
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        record = client.app.state.jobs.get(answer.json()["job_id"])
        assert record is not None
        assert record.request["edit_size"] == EDIT_SET
        assert record.request["width"] == 640
        assert record.request["height"] == 352


def test_a_picture_of_the_gallery_gives_the_size_it_has(settings, tmp_path) -> None:
    """A source of the gallery is a row of the artifacts, and it knows."""

    with pose_client(settings) as client:
        jobs = client.app.state.jobs
        artifacts = client.app.state.artifacts
        job_id = "gallery-job"
        now = datetime.now(timezone.utc)
        jobs.create(
            JobRecord(
                job_id=job_id,
                tool_id="quick",
                capability="edit",
                connector_id="local_comfy",
                connector_kind=ConnectorKind.LOCAL,
                media_type=MediaType.IMAGE,
                state=JobState.COMPLETED,
                external_id=None,
                request={},
                result=None,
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
        incoming = tmp_path / "incoming.png"
        incoming.write_bytes(png_bytes(1200, 900))
        artifacts.create_owned_from_temp(
            job_id=job_id,
            temp_path=incoming,
            mime_type="image/png",
            media_type=MediaType.IMAGE,
            ordinal=0,
        )
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"job_id": job_id}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        record = client.app.state.jobs.get(answer.json()["job_id"])
        assert record is not None
        assert (record.request["width"], record.request["height"]) == (576, 448)


def test_the_prompt_of_the_tool_is_the_one_the_operator_wrote() -> None:
    written = {"defaults": {"pose_maker_prompt": "my own words"}}
    assert pose_maker.pose_prompt_of(written) == "my own words"
    empty = {"defaults": {"pose_maker_prompt": ""}}
    assert pose_maker.pose_prompt_of(empty) == pose_maker.DEFAULT_POSE_PROMPT
    assert pose_maker.pose_prompt_of(None) == pose_maker.DEFAULT_POSE_PROMPT


def test_the_job_the_tool_makes_carries_the_setting_of_the_operator(
    settings,
) -> None:
    with pose_client(settings) as client:
        client.patch(
            "/api/preferences",
            json={"defaults": {"pose_maker_prompt": "my own words"}},
            headers=HEAD,
        )
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        record = client.app.state.jobs.get(answer.json()["job_id"])
        assert record is not None
        assert record.tool_id == "pose-maker"
        assert record.request["prompt"] == "my own words"
        assert record.request["engine_id"] == "klein"
        assert record.request["edit_size"] == EDIT_SET
        assert len(record.request["inputs"]) == 1
        assert record.request["inputs"][0]["id"] == source


def test_a_pose_picture_needs_a_picture(client: TestClient) -> None:
    response = client.post(
        "/api/pose-maker", json={"reference": {}}, headers=HEAD
    )
    assert response.status_code == 400, response.text


def test_the_picture_the_pose_is_copied_from_is_not_shrunk(settings) -> None:
    """The shrink of the pose pictures is for the poses of the library.

    The picture a pose is made of is a person, and it is read like any
    other picture: the runner must not put the shrink of the operator
    into this job.
    """

    with pose_client(settings) as client:
        shrink = client.get("/api/preferences").json()["defaults"]
        assert shrink["shrink_pose_pictures"] is True
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        record = client.app.state.jobs.get(answer.json()["job_id"])
        assert record is not None
        assert record.request["pose_megapixels"] is None


def test_a_reference_names_one_picture_only() -> None:
    with pytest.raises(ValidationError):
        ReferenceInput(asset_id="a-picture", job_id="a-job")


def test_a_reference_that_names_two_pictures_is_refused(settings) -> None:
    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        response = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source, "job_id": "a-job"}},
            headers=HEAD,
        )
        assert response.status_code == 422, response.text
        # Nothing was made.
        assert client.get("/api/assets?kind=pose").json()["items"] == []


# --------------------------------------------------------------------------
# the guard on the route
# --------------------------------------------------------------------------


def test_a_pose_picture_may_not_be_made_without_the_mark(settings) -> None:
    """A render is a change of this Mac: it comes from the page."""

    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        response = client.post(
            "/api/pose-maker", json={"reference": {"asset_id": source}}
        )
        assert response.status_code == 403, response.text
        assert response.json()["code"] == "invalid_request"
        assert client.get("/api/assets?kind=pose").json()["items"] == []


def test_a_pose_picture_from_another_origin_is_refused(settings) -> None:
    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        headers = {"Origin": "http://somewhere-else.example", "X-Studio-Request": "1"}
        response = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=headers,
        )
        assert response.status_code == 403, response.text
        assert client.get("/api/assets?kind=pose").json()["items"] == []


def test_a_pose_picture_from_another_site_is_refused(settings) -> None:
    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        headers = dict(HEAD)
        headers["Sec-Fetch-Site"] = "cross-site"
        response = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=headers,
        )
        assert response.status_code == 403, response.text
        assert client.get("/api/assets?kind=pose").json()["items"] == []


def test_a_pose_picture_from_this_page_is_allowed(settings) -> None:
    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        headers = dict(ORIGIN)
        headers["Sec-Fetch-Site"] = "same-origin"
        response = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=headers,
        )
        assert response.status_code == 202, response.text


# --------------------------------------------------------------------------
# the picture that lands in the library
# --------------------------------------------------------------------------


def test_a_finished_pose_picture_is_kept_in_the_pose_library(settings) -> None:
    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        job_id = answer.json()["job_id"]
        finished = wait_for_job(client, job_id)
        assert finished["state"] == "completed", finished

        items = wait_for_pose(client)
        assert len(items) == 1
        assert items[0]["display_name"] == "Mara pose"
        assert items[0]["pose_source"] == "pose_maker"
        # The entry keeps the job as its parent.
        record = client.app.state.assets.get(items[0]["asset_id"])
        assert record is not None
        assert record.source_job_id == job_id
        assert record.kind is AssetKind.POSE


def test_a_failed_pose_picture_leaves_the_library_alone(settings) -> None:
    with pose_client(settings, fail=True) as client:
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        finished = wait_for_job(client, answer.json()["job_id"])
        assert finished["state"] == "failed", finished
        assert client.get("/api/assets?kind=pose").json()["items"] == []
        # The picture it was made from is untouched.
        assert client.app.state.assets.get(source) is not None


def test_a_pose_job_keeps_one_entry_of_the_library(settings) -> None:
    """One job makes one entry, however often the job is saved."""

    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        job_id = answer.json()["job_id"]
        wait_for_job(client, job_id)
        record = client.app.state.jobs.get(job_id)
        assert record is not None

        # The job is saved again, the way a restart would do it.
        again = pose_maker.save_pose_picture(
            client.app.state.artifacts, client.app.state.assets, record
        )
        assert again is not None
        items = wait_for_pose(client)
        assert len(items) == 1
        assert items[0]["asset_id"] == again.asset_id
        # The name was not given a number.
        assert items[0]["display_name"] == "Mara pose"


async def test_a_finished_pose_job_without_its_picture_gets_it_again(
    settings,
) -> None:
    """The Mac stopped between the end of the job and the library.

    The job is settled, and it is not recovered - but its picture is put
    back in the library all the same.
    """

    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        job_id = answer.json()["job_id"]
        wait_for_job(client, job_id)
        items = wait_for_pose(client)
        assert len(items) == 1
        assert wait_for_the_mark(client, job_id)

        # The Mac stopped before the picture was put in the library: the
        # entry is not there, and the job does not say that it is.
        client.app.state.assets.delete(items[0]["asset_id"])
        client.app.state.db.execute(
            "UPDATE jobs SET result_json = ? WHERE job_id = ?",
            ('{"fake": true}', job_id),
        )
        assert client.get("/api/assets?kind=pose").json()["items"] == []

        # The Mac starts again.
        await client.app.state.runner.recover()

        again = client.get("/api/assets?kind=pose").json()["items"]
        assert len(again) == 1
        assert again[0]["display_name"] == "Mara pose"
        record = client.app.state.assets.get(again[0]["asset_id"])
        assert record is not None
        assert record.source_job_id == job_id


async def test_a_pose_picture_saved_before_its_mark_is_marked_again(
    settings,
) -> None:
    """The Mac stopped between the picture and the mark that says it is saved.

    The picture is in the library, and the job does not say that it is.
    The Mac starts again: the picture is not made twice, and the job is
    marked. A picture that is taken away on purpose afterwards stays
    away.
    """

    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        assert answer.status_code == 202, answer.text
        job_id = answer.json()["job_id"]
        wait_for_job(client, job_id)
        items = wait_for_pose(client)
        assert len(items) == 1
        assert wait_for_the_mark(client, job_id)

        # The Mac stopped between the picture and the mark: the picture
        # is in the library, and the job does not say that it is.
        client.app.state.db.execute(
            "UPDATE jobs SET result_json = ? WHERE job_id = ?",
            ('{"fake": true}', job_id),
        )

        # The Mac starts again: the picture is not made twice.
        await client.app.state.runner.recover()

        again = client.get("/api/assets?kind=pose").json()["items"]
        assert len(again) == 1
        assert again[0]["asset_id"] == items[0]["asset_id"]

        # The job says now that its picture is in the library.
        record = client.app.state.jobs.get(job_id)
        assert record is not None
        assert (record.result or {}).get("pose_saved") is True

        # The operator takes the picture out of the library: it stays away.
        client.app.state.assets.delete(again[0]["asset_id"])
        await client.app.state.runner.recover()
        assert client.get("/api/assets?kind=pose").json()["items"] == []


async def test_a_pose_picture_that_was_taken_away_stays_away(settings) -> None:
    """A picture the operator deleted is not put back by a restart."""

    with pose_client(settings) as client:
        source = library_picture(client, "character", "Mara")
        answer = client.post(
            "/api/pose-maker",
            json={"reference": {"asset_id": source}},
            headers=HEAD,
        )
        job_id = answer.json()["job_id"]
        wait_for_job(client, job_id)
        items = wait_for_pose(client)
        assert len(items) == 1
        assert wait_for_the_mark(client, job_id)

        # The operator takes the picture out of the library.
        client.app.state.assets.delete(items[0]["asset_id"])
        await client.app.state.runner.recover()

        assert client.get("/api/assets?kind=pose").json()["items"] == []
