"""The Private mark of a picture carries to the results made from it.

The operator may turn that rule off in Settings. The rule is read at the
moment the job is made: a result that was made keeps its mark, whatever
happens to the setting or to the source afterwards.

Nothing here reaches a real service: the picture service of this Mac and
the paid one are the fakes of the test bench.
"""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.models import ConnectorState, JobSubmitRequest, MediaType
from studio_mac.registry import CapabilitySpec, ConnectorSpec, EngineSpec
from tests.conftest import FakeConnector

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The head of an mp4 is enough for a test that never plays the clip.
MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isommp42"


# --------------------------------------------------------------------------
# the service that does the work
# --------------------------------------------------------------------------


def _cloud_spec(specs) -> ConnectorSpec:
    """A paid service that edits, animates, changes a clip and cuts out."""

    def capability(capability_id: str, media_type: MediaType) -> CapabilitySpec:
        return CapabilitySpec(
            id=capability_id,
            media_type=media_type,
            min_refs=1,
            max_refs=4,
            engines=(
                EngineSpec(
                    id=capability_id,
                    label=capability_id,
                    capabilities=frozenset({capability_id}),
                    sizes=(),
                    min_refs=1,
                    max_refs=4,
                ),
            ),
        )

    return dataclasses.replace(
        specs["meta_muse"](),
        id="studio_cloud",
        label="Studio Cloud",
        capabilities=(
            capability("cutout", MediaType.IMAGE),
            capability("upscale", MediaType.IMAGE),
            capability("t2v", MediaType.VIDEO),
            capability("replace", MediaType.VIDEO),
        ),
        configured=True,
        enabled=True,
        key_present=True,
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


@pytest.fixture
def studio(settings, specs, fake_connectors):
    """A Mac with a picture service of its own and one paid service."""

    connectors = list(fake_connectors) + [FakeConnector(_cloud_spec(specs))]
    app = create_app(settings=settings, connectors=connectors)
    with TestClient(app, headers={"X-Studio-Request": "1"}) as client:
        yield client


# --------------------------------------------------------------------------
# the sources of a job
# --------------------------------------------------------------------------


def _import_picture(client: TestClient, picture_bytes: bytes) -> dict:
    """A picture of the gallery."""

    answer = client.post(
        "/api/jobs/import",
        content=picture_bytes,
        headers={"Content-Type": "image/png", "X-Studio-Tool": "gallery-upload"},
    )
    assert answer.status_code == 201, answer.text
    return answer.json()


def _import_clip(client: TestClient) -> dict:
    """A clip of the gallery."""

    answer = client.post(
        "/api/jobs/import",
        content=MP4,
        headers={
            "Content-Type": "video/mp4",
            "X-Studio-Tool": "browser-upscale-clip",
        },
    )
    assert answer.status_code == 201, answer.text
    return answer.json()


def _gallery_pick(client: TestClient, job: dict) -> str:
    """The name a gallery picture is picked by."""

    artifact = job["artifacts"][0]
    return f"gallery:{job['job_id']}:{artifact['artifact_id']}"


def _library_pick(client: TestClient, job: dict) -> str:
    """A library picture that was made from a job of the gallery."""

    answer = client.post(
        f"/api/jobs/{job['job_id']}/save-to-assets",
        json={"kind": "character", "name": "Mara"},
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["asset_id"]


def _turn_off(client: TestClient) -> None:
    """The operator turns the rule off in Settings."""

    answer = client.patch(
        "/api/preferences",
        json={"private_carries_to_edits": False},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text


def _mark_private(client: TestClient, job_id: str) -> None:
    """The operator marks a job Private by hand."""

    client.app.state.jobs.set_private(job_id, True)


# --------------------------------------------------------------------------
# the requests that are checked
# --------------------------------------------------------------------------

#: The kinds of work that carry the mark: a picture edited on this Mac,
#: and the paid services that animate, change a clip, make a picture
#: bigger and cut one out.
KINDS = ("photo edit", "animation", "video edit", "upscale", "cutout")

#: The kinds that are made of a picture. The others are made of a clip.
PICTURE_KINDS = ("photo edit", "upscale", "cutout")


def _payload(kind: str, local_submit: dict, source_job_id: str) -> dict:
    """The request of one kind, with one source."""

    if kind == "photo edit":
        return dict(
            local_submit,
            capability="edit",
            engine_id="edit",
            references=[],
            inputs=[
                {
                    "role": "reference_image",
                    "source": "job_artifact",
                    "id": source_job_id,
                }
            ],
        )
    capability = {
        "animation": "t2v",
        "video edit": "replace",
        "upscale": "upscale",
        "cutout": "cutout",
    }[kind]
    role = "reference_image" if kind in PICTURE_KINDS else "source_video"
    return {
        "tool_id": "quick",
        "connector_id": "studio_cloud",
        "capability": capability,
        "engine_id": capability,
        "prompt": "a quiet room in the afternoon",
        "inputs": [{"role": role, "source": "job_artifact", "id": source_job_id}],
        "offbox_consent": True,
    }


def _source(client: TestClient, picture_bytes: bytes, kind: str) -> dict:
    """The source of one kind of work: a picture or a clip."""

    if kind in PICTURE_KINDS:
        return _import_picture(client, picture_bytes)
    return _import_clip(client)


# --------------------------------------------------------------------------
# the rule itself
# --------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_a_private_source_makes_a_private_result(
    studio: TestClient, local_submit: dict, picture_bytes: bytes, kind: str
) -> None:
    """A result of a Private picture is Private as well."""

    source = _source(studio, picture_bytes, kind)
    _mark_private(studio, source["job_id"])

    answer = studio.post("/api/jobs", json=_payload(kind, local_submit, source["job_id"]))

    assert answer.status_code == 202, answer.text
    assert answer.json()["private"] is True
    assert studio.app.state.jobs.get(answer.json()["job_id"]).hidden_private is True


@pytest.mark.parametrize("kind", KINDS)
def test_a_public_source_makes_a_public_result(
    studio: TestClient, local_submit: dict, picture_bytes: bytes, kind: str
) -> None:
    """A result of a picture that is not Private is not Private."""

    source = _source(studio, picture_bytes, kind)

    answer = studio.post("/api/jobs", json=_payload(kind, local_submit, source["job_id"]))

    assert answer.status_code == 202, answer.text
    assert answer.json()["private"] is False


@pytest.mark.parametrize("kind", KINDS)
def test_the_rule_off_leaves_the_result_alone(
    studio: TestClient, local_submit: dict, picture_bytes: bytes, kind: str
) -> None:
    """With the rule turned off, a Private source does not mark the result."""

    source = _source(studio, picture_bytes, kind)
    _mark_private(studio, source["job_id"])
    _turn_off(studio)

    answer = studio.post("/api/jobs", json=_payload(kind, local_submit, source["job_id"]))

    assert answer.status_code == 202, answer.text
    assert answer.json()["private"] is False
    assert studio.app.state.jobs.get(answer.json()["job_id"]).hidden_private is False


@pytest.mark.parametrize("kind", KINDS)
def test_the_mark_of_the_source_at_the_moment_of_the_job_wins(
    studio: TestClient, local_submit: dict, picture_bytes: bytes, kind: str
) -> None:
    """The source is read when the job is made, not when it was picked."""

    source = _source(studio, picture_bytes, kind)
    payload = _payload(kind, local_submit, source["job_id"])

    _mark_private(studio, source["job_id"])
    studio.app.state.jobs.set_private(source["job_id"], False)
    answer = studio.post("/api/jobs", json=payload)

    assert answer.status_code == 202, answer.text
    assert answer.json()["private"] is False


@pytest.mark.parametrize("kind", KINDS)
def test_a_result_keeps_its_mark(
    studio: TestClient, local_submit: dict, picture_bytes: bytes, kind: str
) -> None:
    """A result that was made is never touched again."""

    source = _source(studio, picture_bytes, kind)
    _mark_private(studio, source["job_id"])
    answer = studio.post("/api/jobs", json=_payload(kind, local_submit, source["job_id"]))
    assert answer.status_code == 202, answer.text
    job_id = answer.json()["job_id"]

    _turn_off(studio)
    studio.app.state.jobs.set_private(source["job_id"], False)

    assert studio.app.state.jobs.get(job_id).hidden_private is True


def test_any_private_source_wins(
    studio: TestClient, local_submit: dict, picture_bytes: bytes
) -> None:
    """One Private picture among the sources is enough."""

    first = _import_picture(studio, picture_bytes)
    second = _import_picture(studio, picture_bytes)
    _mark_private(studio, second["job_id"])

    answer = studio.post(
        "/api/jobs",
        json=dict(
            local_submit,
            capability="edit",
            engine_id="edit",
            references=[],
            inputs=[
                {
                    "role": "reference_image",
                    "source": "job_artifact",
                    "id": first["job_id"],
                },
                {
                    "role": "reference_image",
                    "source": "job_artifact",
                    "id": second["job_id"],
                },
            ],
        ),
    )

    assert answer.status_code == 202, answer.text
    assert answer.json()["private"] is True


def test_a_job_of_this_mac_and_a_job_of_the_cloud_are_marked_the_same(
    studio: TestClient, local_submit: dict, picture_bytes: bytes
) -> None:
    """This Mac and the paid service answer the same question the same."""

    picture = _import_picture(studio, picture_bytes)
    clip = _import_clip(studio)
    _mark_private(studio, picture["job_id"])
    _mark_private(studio, clip["job_id"])

    local = studio.post(
        "/api/jobs", json=_payload("photo edit", local_submit, picture["job_id"])
    )
    cloud = studio.post(
        "/api/jobs", json=_payload("animation", local_submit, clip["job_id"])
    )

    assert local.status_code == 202, local.text
    assert cloud.status_code == 202, cloud.text
    assert local.json()["private"] is True
    assert cloud.json()["private"] is True


# --------------------------------------------------------------------------
# the ways a source may be named
# --------------------------------------------------------------------------

#: The ways a picture may be named: as a typed input of a job, as a typed
#: input of the library, as a gallery pick, as a library pick, as an old
#: reference, as a character, and as an uploaded file.
SHAPES = (
    "typed job",
    "typed gallery",
    "typed library",
    "legacy reference",
    "character",
    "upload",
)


def _shaped_request(local_submit: dict, shape: str, source: dict, pick: str) -> dict:
    """The request of one shape of a source."""

    if shape == "typed job":
        return dict(
            local_submit,
            capability="edit",
            engine_id="edit",
            references=[],
            inputs=[
                {
                    "role": "reference_image",
                    "source": "job_artifact",
                    "id": source["job_id"],
                }
            ],
        )
    if shape in ("typed gallery", "typed library"):
        return dict(
            local_submit,
            capability="edit",
            engine_id="edit",
            references=[],
            inputs=[
                {"role": "reference_image", "source": "library_asset", "id": pick}
            ],
        )
    if shape == "legacy reference":
        return dict(
            local_submit,
            capability="edit",
            engine_id="edit",
            inputs=[],
            references=[{"job_id": source["job_id"]}],
        )
    if shape == "character":
        # A character rides in its own list: it is not a typed input.
        return dict(local_submit, characters=[{"asset_id": pick}])
    if shape == "upload":
        return dict(
            local_submit,
            capability="edit",
            engine_id="edit",
            references=[],
            inputs=[
                {"role": "reference_image", "source": "upload", "id": source["job_id"]}
            ],
        )
    raise AssertionError(f"no such shape: {shape}")


def _pick_of(client: TestClient, source: dict, shape: str) -> str:
    """The name the picture is picked by, for the shapes that name one."""

    if shape == "typed gallery":
        return _gallery_pick(client, source)
    if shape in ("typed library", "character"):
        return _library_pick(client, source)
    return ""


@pytest.mark.parametrize("shape", SHAPES)
def test_every_shape_of_a_source_is_read(
    studio: TestClient, local_submit: dict, picture_bytes: bytes, shape: str
) -> None:
    """A Private source marks the result however it was named."""

    source = _import_picture(studio, picture_bytes)
    pick = _pick_of(studio, source, shape)
    payload = _shaped_request(local_submit, shape, source, pick)

    _mark_private(studio, source["job_id"])
    answer = studio.post("/api/jobs", json=payload)

    assert answer.status_code == 202, answer.text
    assert answer.json()["private"] is True


@pytest.mark.parametrize("shape", SHAPES)
def test_every_shape_of_a_source_is_read_with_the_rule_off(
    studio: TestClient, local_submit: dict, picture_bytes: bytes, shape: str
) -> None:
    """With the rule turned off, no shape of a source marks the result."""

    source = _import_picture(studio, picture_bytes)
    pick = _pick_of(studio, source, shape)
    payload = _shaped_request(local_submit, shape, source, pick)

    _mark_private(studio, source["job_id"])
    _turn_off(studio)
    answer = studio.post("/api/jobs", json=payload)

    assert answer.status_code == 202, answer.text
    assert answer.json()["private"] is False


# --------------------------------------------------------------------------
# the other ways a job is made
# --------------------------------------------------------------------------


def _block_request(local_submit: dict, source_job_id: str) -> JobSubmitRequest:
    """The request of one picture of a block."""

    return JobSubmitRequest.model_validate(
        dict(
            local_submit,
            capability="edit",
            engine_id="edit",
            references=[],
            inputs=[
                {
                    "role": "reference_image",
                    "source": "job_artifact",
                    "id": source_job_id,
                }
            ],
        )
    )


def _take_a_block(client: TestClient, request: JobSubmitRequest, group_id: str) -> list:
    """The runner takes a block of jobs, on the loop of the Mac."""

    async def take() -> list:
        return await client.app.state.runner.submit_batch([request], group_id=group_id)

    return client.portal.call(take)


def test_a_block_of_jobs_carries_the_mark(
    studio: TestClient, local_submit: dict, picture_bytes: bytes
) -> None:
    """A block of jobs is made like any other job."""

    source = _import_picture(studio, picture_bytes)
    _mark_private(studio, source["job_id"])

    records = _take_a_block(
        studio, _block_request(local_submit, source["job_id"]), "block-1"
    )

    assert records, "the block was not taken"
    assert all(record.hidden_private is True for record in records)


def test_a_block_of_jobs_carries_the_mark_with_the_rule_off(
    studio: TestClient, local_submit: dict, picture_bytes: bytes
) -> None:
    """With the rule turned off, a block of jobs is not marked."""

    source = _import_picture(studio, picture_bytes)
    _mark_private(studio, source["job_id"])
    _turn_off(studio)

    records = _take_a_block(
        studio, _block_request(local_submit, source["job_id"]), "block-2"
    )

    assert records, "the block was not taken"
    assert all(record.hidden_private is False for record in records)


def test_a_refused_request_keeps_the_mark_of_its_source(
    studio: TestClient, local_submit: dict, picture_bytes: bytes
) -> None:
    """A failed request is a log, not a result: the log stays careful."""

    source = _import_picture(studio, picture_bytes)
    _mark_private(studio, source["job_id"])
    payload = dict(
        local_submit,
        capability="edit",
        engine_id="an-engine-this-mac-does-not-have",
        references=[],
        inputs=[
            {
                "role": "reference_image",
                "source": "job_artifact",
                "id": source["job_id"],
            }
        ],
    )

    answer = studio.post("/api/jobs", json=payload)

    assert answer.status_code >= 400, answer.text
    rows = studio.app.state.db.execute(
        "SELECT job_id FROM jobs WHERE state = 'failed'"
    ).fetchall()
    assert rows, "the refused request was not kept"
    kept = studio.app.state.jobs.get(rows[0][0])
    assert kept.hidden_private is True


@pytest.mark.parametrize("source", ["job_artifact", "upload"])
def test_a_source_that_is_not_there_marks_nothing(
    studio: TestClient, source: str
) -> None:
    """An unknown job or upload name is not a Private source."""

    answer = studio.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "studio_cloud",
            "capability": "upscale",
            "engine_id": "upscale",
            "inputs": [
                {
                    "role": "reference_image",
                    "source": source,
                    "id": "a-job-that-is-not-there",
                }
            ],
            "offbox_consent": True,
        },
    )

    assert answer.status_code >= 400
    rows = studio.app.state.db.execute(
        "SELECT job_id FROM jobs WHERE state = 'failed'"
    ).fetchall()
    assert rows, "the refused request was not kept"
    assert studio.app.state.jobs.get(rows[0][0]).hidden_private is False
