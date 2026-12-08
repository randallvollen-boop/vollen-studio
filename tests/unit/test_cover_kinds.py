"""The pictures of the poses in words and of the expressions.

The same rules as the pictures of the saved prompts: one job sets one
picture, a picture that was set by hand is not replaced behind the
operator's back, a thing that is deleted has no picture, and the sweep
skips the things that have a picture already.

Every thing in this file is a synthetic one: the poses and the
expressions are the shipped ones, and the pictures are made by the
picture service of the test.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import covers as covers_module
from studio_mac.api.preferences import read_preferences
from studio_mac.covers import (
    COVER_KIND_EXPRESSION,
    COVER_KIND_PROMPT,
    COVER_KIND_WORD_POSE,
    COVER_KINDS,
    EXPRESSION_COVER_TOOL_ID,
    WORD_POSE_COVER_TOOL_ID,
    CoverRunner,
    CoverRunsRepository,
    build_kinds,
    cover_kind_of,
)
from studio_mac.db import connect, migrate
from studio_mac.models import JobState
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import (
    ArtifactsRepository,
    JobsRepository,
    PresetsRepository,
)
from studio_mac.runner import JobRunner

#: The header every change carries.
HEAD = {
    "Origin": "http://testserver",
    "Sec-Fetch-Site": "same-origin",
    "X-Studio-Request": "1",
}


# --------------------------------------------------------------------------
# the helpers
# --------------------------------------------------------------------------


def wait_for_the_job(client: TestClient, job_id: str, timeout: float = 10.0) -> None:
    """Wait until the job has reached its final state."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        record = client.app.state.jobs.get(job_id)
        if record is not None and record.state in (
            JobState.COMPLETED,
            JobState.FAILED,
            JobState.CANCELLED,
        ):
            return
        time.sleep(0.02)
    raise AssertionError("the job did not finish")


def links_of(client: TestClient, kind: str) -> dict:
    """The pictures that stand for the things of one kind."""

    answer = client.get(f"/api/covers/links?kind={kind}")
    assert answer.status_code == 200, answer.text
    found: dict[str, dict] = {}
    for item in answer.json()["items"]:
        found[str(item["item_id"])] = item
    return found


def wait_for_the_link(
    client: TestClient, kind: str, item_id: str, timeout: float = 5.0
) -> dict:
    """Wait for the picture of a job to land on the thing."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = links_of(client, kind)
        if item_id in found:
            return found[item_id]
        time.sleep(0.02)
    raise AssertionError("the picture did not land on the thing")


def make_picture(client: TestClient) -> str:
    """A picture of the gallery, and the job that made it."""

    answer = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "t2i",
            "prompt": "a lantern on a table",
            "engine_id": "turbo",
            "width": 1024,
            "height": 1024,
            "references": [],
        },
        headers=HEAD,
    )
    assert answer.status_code == 202, answer.text
    job_id = str(answer.json()["job_id"])
    wait_for_the_job(client, job_id)
    return job_id


def shipped_poses(client: TestClient) -> list[dict]:
    """The poses in words this Mac holds."""

    body = client.get("/api/preferences").json()
    return list(body["word_poses"]["items"])


def shipped_expressions(client: TestClient) -> list[dict]:
    """The expressions this Mac holds."""

    body = client.get("/api/preferences").json()
    return list(body["expressions"]["items"])


# --------------------------------------------------------------------------
# the picture of a pose in words
# --------------------------------------------------------------------------


def test_a_pose_in_words_gets_a_picture(client: TestClient) -> None:
    response = client.post("/api/covers/word_pose/standing", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    job_id = str(response.json()["job_id"])
    wait_for_the_job(client, job_id)

    # The job is tagged with the tool of its kind.
    record = client.app.state.jobs.get(job_id)
    assert record is not None
    assert record.tool_id == WORD_POSE_COVER_TOOL_ID

    link = wait_for_the_link(client, COVER_KIND_WORD_POSE, "standing")
    assert link["job_id"] == job_id
    assert link["thumb_url"]


def test_the_picture_of_a_pose_in_words_is_a_mannequin(client: TestClient) -> None:
    """The picture is the grey mannequin of the Make pose picture."""

    response = client.post("/api/covers/word_pose/standing", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    job_id = str(response.json()["job_id"])
    record = client.app.state.jobs.get(job_id)
    assert record is not None
    prompt = str(record.request["prompt"])
    assert "mannequin" in prompt
    # The words of the pose are the last thing of the sentence.
    assert prompt.rstrip().endswith(".")
    pose = [
        entry for entry in shipped_poses(client) if entry["id"] == "standing"
    ][0]
    assert pose["phrase"] in prompt
    # The picture is the small portrait.
    assert record.request["width"] == 448
    assert record.request["height"] == 576


def test_the_picture_of_an_expression_is_a_clay_head(client: TestClient) -> None:
    response = client.post("/api/covers/expression/neutral", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    job_id = str(response.json()["job_id"])
    record = client.app.state.jobs.get(job_id)
    assert record is not None
    assert record.tool_id == EXPRESSION_COVER_TOOL_ID
    prompt = str(record.request["prompt"])
    assert "clay" in prompt
    expression = [
        entry for entry in shipped_expressions(client) if entry["id"] == "neutral"
    ][0]
    assert expression["phrase"] in prompt
    # The small square: the one of the small tier closest to a square.
    assert record.request["width"] == 512
    assert record.request["height"] == 512


def test_the_picture_of_a_pose_in_words_goes_when_the_pose_goes(
    client: TestClient,
) -> None:
    """A thing that is not in the library any more has no picture."""

    response = client.post("/api/covers/word_pose/standing", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    wait_for_the_link(client, COVER_KIND_WORD_POSE, "standing")

    kept = [
        entry for entry in shipped_poses(client) if entry["id"] != "standing"
    ]
    answer = client.patch(
        "/api/preferences", json={"word_poses": {"items": kept}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    assert "standing" not in links_of(client, COVER_KIND_WORD_POSE)


def test_the_picture_of_a_pose_in_words_stays_when_the_id_stays(
    client: TestClient,
) -> None:
    """The shipped list keeps the id of a pose, and the picture with it."""

    response = client.post("/api/covers/word_pose/standing", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    wait_for_the_link(client, COVER_KIND_WORD_POSE, "standing")

    answer = client.patch(
        "/api/preferences",
        json={"word_poses": {"items": shipped_poses(client)}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    found = links_of(client, COVER_KIND_WORD_POSE)
    assert "standing" in found


def test_the_picture_of_an_expression_goes_when_the_expression_goes(
    client: TestClient,
) -> None:
    response = client.post("/api/covers/expression/neutral", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    wait_for_the_link(client, COVER_KIND_EXPRESSION, "neutral")

    kept = [
        entry for entry in shipped_expressions(client) if entry["id"] != "neutral"
    ]
    answer = client.patch(
        "/api/preferences", json={"expressions": {"items": kept}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    assert "neutral" not in links_of(client, COVER_KIND_EXPRESSION)


def test_a_picture_of_the_gallery_may_stand_for_a_pose(client: TestClient) -> None:
    job_id = make_picture(client)
    response = client.patch(
        "/api/covers/word_pose/standing", json={"job_id": job_id}, headers=HEAD
    )
    assert response.status_code == 200, response.text
    found = links_of(client, COVER_KIND_WORD_POSE)
    assert found["standing"]["job_id"] == job_id


def test_a_picture_of_a_pose_may_be_taken_away(client: TestClient) -> None:
    job_id = make_picture(client)
    client.patch(
        "/api/covers/word_pose/standing", json={"job_id": job_id}, headers=HEAD
    )
    response = client.patch(
        "/api/covers/word_pose/standing", json={"clear": True}, headers=HEAD
    )
    assert response.status_code == 200, response.text
    assert "standing" not in links_of(client, COVER_KIND_WORD_POSE)


def test_a_pose_that_is_not_known_is_refused(client: TestClient) -> None:
    response = client.post("/api/covers/word_pose/no-such-pose", json={}, headers=HEAD)
    assert response.status_code == 404, response.text


def test_a_kind_that_is_not_known_is_refused(client: TestClient) -> None:
    response = client.post("/api/covers/no-such-kind/standing", json={}, headers=HEAD)
    assert response.status_code == 404, response.text


def test_the_pictures_of_the_word_poses_are_kept_out_of_the_gallery(
    client: TestClient,
) -> None:
    response = client.post("/api/covers/word_pose/standing", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    job_id = str(response.json()["job_id"])
    wait_for_the_job(client, job_id)

    gallery = client.get("/api/jobs?view=pictures").json()["items"]
    assert job_id not in [job["job_id"] for job in gallery]

    # The filter that asks for them brings them back.
    filtered = client.get("/api/jobs?tool_id=word-pose-cover").json()["items"]
    assert job_id in [job["job_id"] for job in filtered]


def test_the_pictures_of_the_expressions_are_kept_out_of_the_gallery(
    client: TestClient,
) -> None:
    response = client.post("/api/covers/expression/neutral", json={}, headers=HEAD)
    assert response.status_code == 202, response.text
    job_id = str(response.json()["job_id"])
    wait_for_the_job(client, job_id)

    gallery = client.get("/api/jobs?view=pictures").json()["items"]
    assert job_id not in [job["job_id"] for job in gallery]


def test_the_picture_of_a_pose_may_not_be_made_without_the_mark(
    client: TestClient,
) -> None:
    bare = TestClient(client.app)
    response = bare.post("/api/covers/word_pose/standing", json={})
    assert response.status_code == 403, response.text


# --------------------------------------------------------------------------
# the sweep
# --------------------------------------------------------------------------


@dataclass
class Sweep:
    """The pieces the sweep is made of."""

    covers: CoverRunner
    jobs: JobsRepository
    artifacts: ArtifactsRepository
    presets: PresetsRepository
    conn: Any

    def store(self, kind: str) -> Any:
        """Where the pictures of one kind are kept."""

        return self.covers.kinds[kind].store


@pytest.fixture
async def sweep(settings, specs, connector_factory, monkeypatch) -> Sweep:
    """A Mac of its own, with a picture service that answers."""

    # The sweep waits a moment between two looks at the queue and at the
    # job it made. The wait is short here: the test is about the rules,
    # not about the patience.
    monkeypatch.setattr(covers_module, "JOB_WAIT_S", 0.01)
    monkeypatch.setattr(covers_module, "QUEUE_WAIT_S", 0.01)
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    presets = PresetsRepository(conn)
    local = connector_factory(specs["local"]())
    registry = ConnectorRegistry([local], settings=settings)
    kinds = build_kinds(
        presets=presets,
        conn=conn,
        preferences=lambda: read_preferences(conn),
    )
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        presets=presets,
        cover_stores={kind: spec.store for kind, spec in kinds.items()},
    )
    await runner.start()
    covers = CoverRunner(
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        presets=presets,
        runner=runner,
        runs=CoverRunsRepository(conn),
        kinds=kinds,
    )
    yield Sweep(
        covers=covers,
        jobs=jobs,
        artifacts=artifacts,
        presets=presets,
        conn=conn,
    )
    await covers.shutdown()
    await runner.stop()
    conn.close()


async def wait_until(predicate, timeout: float = 10.0) -> bool:
    """Wait for something to become true."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.02)
    return bool(predicate())


async def test_the_sweep_of_every_kind_takes_the_kinds_in_order(
    sweep: Sweep,
) -> None:
    """The saved prompts, then the poses in words, then the expressions."""

    sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    # One pose has a picture already (a real one): the sweep does not
    # take it on.
    await sweep.covers.make_one("word_pose:standing")
    assert await wait_until(
        lambda: sweep.store(COVER_KIND_WORD_POSE).get("standing")[0]
    )

    state = await sweep.covers.start()
    assert state["kinds"] == [
        COVER_KIND_PROMPT,
        COVER_KIND_WORD_POSE,
        COVER_KIND_EXPRESSION,
    ]

    run = sweep.covers.runs.current()
    assert run is not None
    kinds = [cover_kind_of(target) for target in run.targets]
    assert kinds == sorted(kinds, key=lambda kind: COVER_KINDS.index(kind))
    # The pose that has a picture is not in the list of things to make.
    assert "word_pose:standing" not in run.targets
    # The prompt is the first thing of the sweep.
    assert run.targets[0] == sweep.presets.list()[0].preset_id

    await sweep.covers.stop()


async def test_the_sweep_skips_the_poses_that_have_a_picture(
    sweep: Sweep,
) -> None:
    poses = read_preferences(sweep.conn).word_poses.items
    await sweep.covers.make_one("word_pose:standing")
    assert await wait_until(
        lambda: sweep.store(COVER_KIND_WORD_POSE).get("standing")[0]
    )
    old = sweep.store(COVER_KIND_WORD_POSE).get("standing")

    state = await sweep.covers.start([COVER_KIND_WORD_POSE])
    assert state["total"] == len(poses) - 1

    assert await wait_until(
        lambda: sweep.covers.state()["done"] == len(poses) - 1
    )
    # The pose that had a picture keeps the one it had.
    assert sweep.store(COVER_KIND_WORD_POSE).get("standing") == old


async def test_the_sweep_makes_a_picture_for_every_pose_without_one(
    sweep: Sweep,
) -> None:
    poses = read_preferences(sweep.conn).word_poses.items
    await sweep.covers.start([COVER_KIND_WORD_POSE])

    assert await wait_until(lambda: sweep.covers.state()["done"] == len(poses))
    for pose in poses:
        current = sweep.store(COVER_KIND_WORD_POSE).get(pose.id)
        assert current is not None
        assert current[0]


async def test_the_sweep_takes_a_dead_link_as_no_picture_and_clears_it(
    sweep: Sweep,
) -> None:
    """A cover whose job was deleted is no picture: the sweep takes the
    thing on, and the dead row is cleared."""

    sweep.store(COVER_KIND_WORD_POSE).set(
        "standing", job_id="a-deleted-job", artifact_id="a-deleted-artifact"
    )
    poses = read_preferences(sweep.conn).word_poses.items
    # The dead link is not a picture, before and after the sweep looks.
    assert sweep.covers._targets([COVER_KIND_WORD_POSE]).count("word_pose:standing") == 1
    row = sweep.conn.execute(
        "SELECT 1 FROM cover_links WHERE kind = 'word_pose' AND item_id = 'standing'"
    ).fetchone()
    assert row is None

    sweep.store(COVER_KIND_WORD_POSE).set(
        "standing", job_id="a-deleted-job", artifact_id="a-deleted-artifact"
    )
    state = await sweep.covers.start([COVER_KIND_WORD_POSE])
    assert state["total"] == len(poses)
    assert await wait_until(lambda: sweep.covers.state()["done"] == len(poses))
    current = sweep.store(COVER_KIND_WORD_POSE).get("standing")
    assert current is not None and current[0] != "a-deleted-job"
