"""The pictures that stand for the saved prompts.

The data (the cover of a prompt), the setting (how the shelf is read)
and the sweep that makes the pictures: one at a time, only while the
studio is quiet, and never in front of a picture the operator asked for.

Every prompt in this file is a synthetic one: nothing here is taken
from the operator's own shelf.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac.covers import (
    COVER_ENGINE_KLEIN,
    COVER_ENGINE_TURBO,
    PROMPT_COVER_TOOL_ID,
    CoverRunner,
    PromptCoverRunsRepository,
    build_cover_request,
    cover_engine,
    save_prompt_cover,
)
from studio_mac import covers as covers_module
from studio_mac.db import connect, migrate
from tests.conftest import migrate_to
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import (
    ArtifactsRepository,
    JobsRepository,
    JobRecord,
    PresetsRepository,
)
from studio_mac.runner import JobRunner

#: The header every change carries.
HEAD = {
    "Origin": "http://testserver",
    "Sec-Fetch-Site": "same-origin",
    "X-Studio-Request": "1",
}

#: The prompts of this file. They are made up, and they say so.
SYNTHETIC_PROMPTS = (
    ("Lantern on a table", "a lantern on a table in the evening"),
    ("Red bicycle", "a red bicycle leaning on a wall"),
    ("Window seat", "a window seat in the morning light"),
)


# --------------------------------------------------------------------------
# the helpers
# --------------------------------------------------------------------------


def make_preset(client: TestClient, name: str, prompt: str) -> str:
    """A saved prompt on this Mac, and its id."""

    answer = client.post(
        "/api/presets", json={"name": name, "prompt": prompt}, headers=HEAD
    )
    assert answer.status_code == 201, answer.text
    return str(answer.json()["preset_id"])


def preset_of(client: TestClient, preset_id: str) -> dict:
    """The public view of one saved prompt."""

    for item in client.get("/api/presets").json()["items"]:
        if item["preset_id"] == preset_id:
            return item
    raise AssertionError("the prompt is not on this Mac")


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


def cover_jobs(client: TestClient) -> list:
    """The jobs that made a prompt picture, oldest first."""

    rows = client.app.state.db.execute(
        "SELECT job_id FROM jobs WHERE tool_id = ? ORDER BY created_at ASC, job_id ASC",
        (PROMPT_COVER_TOOL_ID,),
    ).fetchall()
    return [client.app.state.jobs.get(str(row["job_id"])) for row in rows]


# --------------------------------------------------------------------------
# the migration
# --------------------------------------------------------------------------


def test_the_migration_gives_a_prompt_a_picture(settings) -> None:
    conn = connect(settings)
    try:
        migrate(conn)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(presets)")]
        assert "cover_job_id" in columns
        assert "cover_artifact_id" in columns
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "cover_runs" in names
        assert "cover_links" in names
    finally:
        conn.close()


def test_the_migration_keeps_every_prompt(settings) -> None:
    """A database of the older build keeps its shelf of words."""

    conn = connect(settings)
    try:
        migrate_to(conn, 8)
        conn.execute(
            "INSERT INTO presets (preset_id, name, prompt, created_at, updated_at)"
            " VALUES ('p1', 'Lantern', 'a lantern on a table',"
            " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )
        migrate(conn)
        row = conn.execute(
            "SELECT name, prompt, cover_job_id, cover_artifact_id FROM presets"
            " WHERE preset_id = 'p1'"
        ).fetchone()
        assert row["name"] == "Lantern"
        assert row["prompt"] == "a lantern on a table"
        # The picture is empty until one is made.
        assert row["cover_job_id"] is None
        assert row["cover_artifact_id"] is None
    finally:
        conn.close()


# --------------------------------------------------------------------------
# the setting
# --------------------------------------------------------------------------


def test_the_shelf_is_read_by_name_out_of_the_box(client: TestClient) -> None:
    body = client.get("/api/preferences").json()
    assert body["defaults"]["prompt_view"] == "name"


def test_the_way_the_shelf_is_read_comes_back(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences", json={"defaults": {"prompt_view": "picture"}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["defaults"]["prompt_view"] == "picture"
    body = client.get("/api/preferences").json()
    assert body["defaults"]["prompt_view"] == "picture"

    answer = client.patch(
        "/api/preferences", json={"defaults": {"prompt_view": "name"}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["prompt_view"] == "name"


def test_a_way_of_reading_the_shelf_that_does_not_exist_is_refused(
    client: TestClient,
) -> None:
    response = client.patch(
        "/api/preferences", json={"defaults": {"prompt_view": "colour"}}, headers=HEAD
    )
    assert response.status_code == 422, response.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["prompt_view"] == "name"


# --------------------------------------------------------------------------
# the picture that stands for a prompt
# --------------------------------------------------------------------------


def test_a_prompt_without_a_picture_has_none(client: TestClient) -> None:
    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    assert preset_of(client, preset_id)["cover_thumb_url"] is None


def test_the_picture_of_a_job_stands_for_the_prompt(client: TestClient) -> None:
    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    job_id = make_picture(client)

    response = client.patch(
        f"/api/presets/{preset_id}/cover", json={"job_id": job_id}, headers=HEAD
    )
    assert response.status_code == 200, response.text
    thumb = response.json()["cover_thumb_url"]
    assert thumb is not None
    assert thumb.startswith(f"/api/jobs/{job_id}/artifacts/")
    assert thumb.endswith("/thumbnail")
    assert preset_of(client, preset_id)["cover_thumb_url"] == thumb


def test_the_picture_of_a_prompt_may_be_taken_away(client: TestClient) -> None:
    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    job_id = make_picture(client)
    client.patch(
        f"/api/presets/{preset_id}/cover", json={"job_id": job_id}, headers=HEAD
    )

    response = client.patch(
        f"/api/presets/{preset_id}/cover", json={"clear": True}, headers=HEAD
    )
    assert response.status_code == 200, response.text
    assert response.json()["cover_thumb_url"] is None
    assert preset_of(client, preset_id)["cover_thumb_url"] is None


def test_making_one_picture_replaces_the_picture_of_that_prompt(
    client: TestClient,
) -> None:
    """A direct Make picture is the operator's choice, not a sweep."""

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    old_job_id = make_picture(client)
    response = client.patch(
        f"/api/presets/{preset_id}/cover",
        json={"job_id": old_job_id},
        headers=HEAD,
    )
    assert response.status_code == 200, response.text

    response = client.post(
        f"/api/covers/prompt/{preset_id}", json={}, headers=HEAD
    )
    assert response.status_code == 202, response.text
    new_job_id = str(response.json()["job_id"])
    wait_for_the_job(client, new_job_id)

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        record = client.app.state.presets.get(preset_id)
        if record is not None and record.cover_job_id == new_job_id:
            break
        time.sleep(0.02)
    record = client.app.state.presets.get(preset_id)
    assert record is not None
    assert record.cover_job_id == new_job_id


def test_a_cover_whose_picture_is_deleted_is_cleared(client: TestClient) -> None:
    """A picture that is taken away with its job leaves no broken image."""

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    job_id = make_picture(client)
    client.patch(
        f"/api/presets/{preset_id}/cover", json={"job_id": job_id}, headers=HEAD
    )
    assert preset_of(client, preset_id)["cover_thumb_url"] is not None

    response = client.delete(f"/api/jobs/{job_id}", headers=HEAD)
    assert response.status_code == 204, response.text

    assert preset_of(client, preset_id)["cover_thumb_url"] is None
    record = client.app.state.presets.get(preset_id)
    assert record is not None
    assert record.cover_job_id is None


def test_a_cover_of_a_picture_that_is_gone_is_never_shown(client: TestClient) -> None:
    """The picture is gone without the job being deleted.

    The shelf must not show an image that cannot be fetched.
    """

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    job_id = make_picture(client)
    client.patch(
        f"/api/presets/{preset_id}/cover", json={"job_id": job_id}, headers=HEAD
    )

    # The picture is taken away, and the row of the job is left behind.
    client.app.state.db.execute(
        "DELETE FROM artifacts WHERE job_id = ?", (job_id,)
    )

    assert preset_of(client, preset_id)["cover_thumb_url"] is None


def test_a_cover_of_a_picture_that_does_not_exist_is_refused(
    client: TestClient,
) -> None:
    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    response = client.patch(
        f"/api/presets/{preset_id}/cover",
        json={"job_id": "no-such-job"},
        headers=HEAD,
    )
    assert response.status_code == 404, response.text
    assert response.json()["code"] == "job_not_found"


def test_a_cover_of_a_prompt_that_is_not_known_is_refused(
    client: TestClient,
) -> None:
    response = client.patch(
        "/api/presets/no-such-prompt/cover", json={"clear": True}, headers=HEAD
    )
    assert response.status_code == 404, response.text
    assert response.json()["code"] == "preset_not_found"


def test_the_cover_may_not_be_changed_without_the_mark(client: TestClient) -> None:
    """A cover is a change of this Mac: it comes from the page."""

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    bare = TestClient(client.app)
    response = bare.patch(
        f"/api/presets/{preset_id}/cover", json={"clear": True}
    )
    assert response.status_code == 403, response.text


# --------------------------------------------------------------------------
# the engine of the picture
# --------------------------------------------------------------------------


class _SpecOnly:
    """A connector that is only here to be published."""

    def __init__(self, spec: Any) -> None:
        self.spec = spec


def _registry_with(engine_ids: tuple[str, ...]) -> Any:
    """A picture service with the engines it is given."""

    from studio_mac.models import ConnectorState, PrivacyClass
    from studio_mac.registry import CapabilitySpec, ConnectorSpec, EngineSpec

    engines = tuple(
        EngineSpec(
            id=engine_id,
            label=engine_id,
            capabilities=frozenset({"t2i"}),
            sizes=(),
            size_table=(),
            min_refs=0,
            max_refs=0,
        )
        for engine_id in engine_ids
    )
    spec = ConnectorSpec(
        id="local_comfy",
        label="This Mac",
        kind=ConnectorKind.LOCAL,
        privacy_class=PrivacyClass.LOCAL_ONLY,
        capabilities=(
            CapabilitySpec(
                id="t2i",
                media_type=MediaType.IMAGE,
                min_refs=0,
                max_refs=0,
                engines=engines,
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
    return ConnectorRegistry([_SpecOnly(spec)], settings=None)


def test_the_engine_is_the_klein_one_when_its_files_are_here() -> None:
    assert cover_engine(_registry_with(("klein", "turbo"))) == COVER_ENGINE_KLEIN


def test_the_engine_is_the_turbo_one_without_the_klein_files() -> None:
    assert cover_engine(_registry_with(("turbo",))) == COVER_ENGINE_TURBO


def test_no_engine_at_all_means_no_picture() -> None:
    assert cover_engine(_registry_with(())) is None


def test_an_engine_that_is_not_known_is_refused(client: TestClient) -> None:
    """A name that this Mac does not publish is refused, not ignored."""

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    response = client.post(
        f"/api/covers/prompt/{preset_id}",
        json={"engine_id": "no-such-engine"},
        headers=HEAD,
    )
    assert response.status_code in (400, 422), response.text
    assert response.json()["code"] == "not_proven"
    assert response.json()["field"] == "engine_id"


def test_an_engine_that_may_not_run_here_is_refused(client: TestClient) -> None:
    """The engine that is published but not proven here is refused too."""

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    response = client.post(
        f"/api/covers/prompt/{preset_id}",
        json={"engine_id": "standard"},
        headers=HEAD,
    )
    assert response.status_code in (400, 422), response.text
    assert response.json()["code"] == "not_proven"


def test_the_engine_of_the_picture_may_be_named(client: TestClient) -> None:
    """The operator may say which engine draws this one picture."""

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    response = client.post(
        f"/api/covers/prompt/{preset_id}",
        json={"engine_id": "turbo"},
        headers=HEAD,
    )
    assert response.status_code == 202, response.text
    job_id = str(response.json()["job_id"])
    record = client.app.state.jobs.get(job_id)
    assert record is not None
    assert record.request["engine_id"] == "turbo"


def test_without_a_name_the_rule_of_the_mac_decides(client: TestClient) -> None:
    """No name is the same picture as before: the Turbo engine here."""

    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    response = client.post(
        f"/api/covers/prompt/{preset_id}", json={}, headers=HEAD
    )
    assert response.status_code == 202, response.text
    job_id = str(response.json()["job_id"])
    record = client.app.state.jobs.get(job_id)
    assert record is not None
    assert record.request["engine_id"] == COVER_ENGINE_TURBO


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
    runner: Any
    conn: Any


@pytest.fixture
async def sweep(settings, specs, connector_factory, monkeypatch) -> Sweep:
    """A Mac of its own, with a picture service that answers."""

    monkeypatch.setattr(covers_module, "QUEUE_WAIT_S", 0.01)
    monkeypatch.setattr(covers_module, "JOB_WAIT_S", 0.01)
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    presets = PresetsRepository(conn)
    local = connector_factory(specs["local"]())
    registry = ConnectorRegistry([local], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        presets=presets,
    )
    await runner.start()
    covers = CoverRunner(
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        presets=presets,
        runner=runner,
        runs=PromptCoverRunsRepository(conn),
    )
    yield Sweep(
        covers=covers,
        jobs=jobs,
        artifacts=artifacts,
        presets=presets,
        runner=runner,
        conn=conn,
    )
    await covers.shutdown()
    await runner.stop()
    conn.close()


def busy_covers(sweep: Sweep) -> list:
    """The prompt pictures that are waiting or being made right now."""

    jobs = sweep.jobs.list_queued_local() + sweep.jobs.list_local_inflight()
    return [job for job in jobs if job.tool_id == PROMPT_COVER_TOOL_ID]


def all_covers(sweep: Sweep) -> list:
    """Every prompt picture this Mac has made."""

    rows = sweep.conn.execute(
        "SELECT job_id FROM jobs WHERE tool_id = ? ORDER BY created_at ASC, job_id ASC",
        (PROMPT_COVER_TOOL_ID,),
    ).fetchall()
    return [sweep.jobs.get(str(row["job_id"])) for row in rows]


def covers_set(sweep: Sweep, count: int) -> bool:
    """Whether the given number of prompts have a picture now."""

    return len([row for row in sweep.presets.list() if row.cover_job_id]) >= count


def a_waiting_job(sweep: Sweep, job_id: str = "waiting-job") -> None:
    """A job that waits in the queue and is never taken.

    The lane is asleep: it looks for work when it is woken, and nothing
    wakes it while the sweep waits.
    """

    now = datetime.now(timezone.utc)
    sweep.jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="quick",
            capability="t2i",
            connector_id="local_comfy",
            connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.IMAGE,
            state=JobState.QUEUED,
            external_id=None,
            request={},
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=None,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=None,
            queue_seq=999,
        )
    )


async def wait_until(predicate, timeout: float = 10.0) -> bool:
    """Wait for something to become true."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.02)
    return bool(predicate())


async def test_the_sweep_makes_a_picture_for_every_prompt_without_one(
    sweep: Sweep,
) -> None:
    for name, prompt in SYNTHETIC_PROMPTS:
        sweep.presets.create(name=name, prompt=prompt)

    await sweep.covers.start()
    assert await wait_until(lambda: covers_set(sweep, 3))

    for record in sweep.presets.list():
        assert record.cover_job_id is not None
        assert record.cover_artifact_id is not None
    # The pictures are of the small portrait, and the words are the ones
    # the operator wrote.
    for job in all_covers(sweep):
        assert job is not None
        assert job.request["width"] == 448
        assert job.request["height"] == 576
        assert job.request["prompt"] in [prompt for _, prompt in SYNTHETIC_PROMPTS]
        # The seed is left to this Mac: every picture is a new one.
        assert job.request["seed"] is None


async def test_start_keeps_the_running_sweep_and_old_cleanup_keeps_its_job(
    sweep: Sweep, monkeypatch,
) -> None:
    preset = sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    a_waiting_job(sweep)

    first = await sweep.covers.start()
    run = sweep.covers.runs.current()
    task = sweep.covers.task
    second = await sweep.covers.start()

    assert first == second
    assert sweep.covers.runs.current().run_id == run.run_id
    assert sweep.covers.task is task

    await sweep.covers.stop()

    async def submit(_preset):
        return SimpleNamespace(job_id="old-job")

    async def await_job(_job_id):
        sweep.covers.current_job_id = "new-job"

    async def cover_appears(_preset_id):
        return True

    monkeypatch.setattr(sweep.covers, "_submit", submit)
    monkeypatch.setattr(sweep.covers, "_await_job", await_job)
    monkeypatch.setattr(sweep.covers, "_cover_appears", cover_appears)
    await sweep.covers._make(run, preset.preset_id)

    assert sweep.covers.current_job_id == "new-job"


async def test_the_sweep_skips_the_prompts_that_have_a_picture(
    sweep: Sweep,
) -> None:
    for name, prompt in SYNTHETIC_PROMPTS:
        sweep.presets.create(name=name, prompt=prompt)
    # One prompt has a picture already: it is not made again.
    ready = sweep.presets.list()[0]
    # A real picture, made by the studio: a link to a job that is not
    # there is no picture, so the old one has to be a true one.
    await sweep.covers.make_one(ready.preset_id)
    assert await wait_until(lambda: covers_set(sweep, 1))
    old_job = sweep.presets.get(ready.preset_id).cover_job_id

    await sweep.covers.start()
    assert await wait_until(lambda: covers_set(sweep, 3))

    # The prompt that had a picture keeps the one it had.
    assert sweep.presets.get(ready.preset_id).cover_job_id == old_job
    # The other two have one of their own now.
    made = [
        record
        for record in sweep.presets.list()
        if record.preset_id != ready.preset_id
    ]
    assert all(record.cover_job_id for record in made)


async def test_the_sweep_waits_for_an_empty_queue(sweep: Sweep) -> None:
    """The sweep is low priority: it waits while the studio is busy."""

    sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    a_waiting_job(sweep)

    await sweep.covers.start()
    # The queue is not empty, so no picture is made.
    assert sweep.covers.state()["running"] is True
    assert all_covers(sweep) == []

    # The studio falls quiet: the sweep goes on.
    sweep.conn.execute("DELETE FROM jobs WHERE job_id = 'waiting-job'")
    assert await wait_until(lambda: covers_set(sweep, 1))


async def test_the_sweep_makes_one_picture_at_a_time(sweep: Sweep) -> None:
    for name, prompt in SYNTHETIC_PROMPTS:
        sweep.presets.create(name=name, prompt=prompt)

    highest = 0
    stop = False

    async def watch() -> None:
        nonlocal highest
        while not stop:
            highest = max(highest, len(busy_covers(sweep)))
            await asyncio.sleep(0.005)

    watcher = asyncio.create_task(watch())
    await sweep.covers.start()
    assert await wait_until(lambda: covers_set(sweep, 3))
    stop = True
    await watcher
    assert highest <= 1


async def test_the_sweep_saves_each_picture_once(sweep: Sweep) -> None:
    sweep.presets.create(name="Lantern", prompt="a lantern on a table")

    await sweep.covers.start()
    assert await wait_until(lambda: covers_set(sweep, 1))
    job = all_covers(sweep)[0]
    assert job is not None

    record = sweep.presets.list()[0]
    assert record.cover_job_id == job.job_id
    assert record.cover_artifact_id is not None

    # The job says that its picture is the cover of the prompt.
    def marked() -> bool:
        current = sweep.jobs.get(job.job_id)
        return current is not None and (current.result or {}).get("cover_saved") is True

    assert await wait_until(marked)

    # The picture is saved again, the way a restart would do it: the
    # cover does not move.
    save_prompt_cover(sweep.presets, sweep.artifacts, job)
    again = sweep.presets.list()[0]
    assert again.cover_job_id == record.cover_job_id
    assert again.cover_artifact_id == record.cover_artifact_id


async def test_a_cover_set_by_hand_is_not_replaced(sweep: Sweep) -> None:
    """The choice of the operator stands against a picture that arrives later."""

    sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    record = sweep.presets.list()[0]
    sweep.presets.set_cover(
        record.preset_id, job_id="hand-picked", artifact_id="hand-picked-artifact"
    )

    request = build_cover_request(
        preset=record, engine_id="turbo", connector_id="local_comfy"
    )
    jobs = await sweep.runner.submit_batch(
        [request], notes=[{"preset_id": record.preset_id}]
    )
    job_id = jobs[0].job_id

    def finished() -> bool:
        job = sweep.jobs.get(job_id)
        return job is not None and job.state is JobState.COMPLETED

    assert await wait_until(finished)
    # The picture the operator chose is still the cover.
    assert sweep.presets.get(record.preset_id).cover_job_id == "hand-picked"


async def test_a_direct_cover_only_replaces_the_cover_seen_at_enqueue(
    sweep: Sweep, monkeypatch,
) -> None:
    preset = sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    sweep.presets.set_cover(
        preset.preset_id, job_id="old-job", artifact_id="old-artifact"
    )
    preset = sweep.presets.get(preset.preset_id)
    captured = {}

    async def submit_batch(_requests, *, notes):
        captured.update(notes[0])
        return [SimpleNamespace(job_id="new-job")]

    monkeypatch.setattr(sweep.runner, "submit_batch", submit_batch)
    await sweep.covers._submit(preset, replace=True)
    sweep.presets.set_cover(
        preset.preset_id, job_id="hand-picked", artifact_id="hand-artifact"
    )
    monkeypatch.setattr(
        sweep.artifacts,
        "list_for_job",
        lambda _job_id: [
            SimpleNamespace(media_type=MediaType.IMAGE, artifact_id="new-artifact")
        ],
    )

    saved = save_prompt_cover(
        sweep.presets,
        sweep.artifacts,
        SimpleNamespace(job_id="new-job", request=captured),
    )

    assert saved is False
    assert sweep.presets.get(preset.preset_id).cover_job_id == "hand-picked"


async def test_reconcile_marks_a_job_that_is_already_the_cover(sweep: Sweep) -> None:
    sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    await sweep.covers.start()
    assert await wait_until(lambda: covers_set(sweep, 1))
    job = all_covers(sweep)[0]
    sweep.jobs.set_result(job.job_id, {})

    sweep.runner._save_cover(sweep.jobs.get(job.job_id))

    reconciled = sweep.jobs.get(job.job_id)
    assert reconciled.result["cover_saved"] is True


async def test_the_sweep_stops_when_the_operator_stops_it(sweep: Sweep) -> None:
    sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    a_waiting_job(sweep)

    await sweep.covers.start()
    state = await sweep.covers.stop()
    assert state["running"] is False
    assert sweep.covers.task is None or sweep.covers.task.done()

    # The queue falls quiet, and the sweep makes nothing.
    sweep.conn.execute("DELETE FROM jobs WHERE job_id = 'waiting-job'")
    await asyncio.sleep(0)
    assert all_covers(sweep) == []


async def test_the_sweep_comes_back_after_a_restart_only_when_it_was_running(
    sweep: Sweep,
) -> None:
    sweep.presets.create(name="Lantern", prompt="a lantern on a table")

    # A sweep that was running when the Mac stopped.
    run = sweep.covers.runs.start([sweep.presets.list()[0].preset_id])
    assert run.state == "running"
    await sweep.covers.restore()
    assert await wait_until(lambda: covers_set(sweep, 1))


async def test_a_sweep_that_was_stopped_does_not_come_back(sweep: Sweep) -> None:
    sweep.presets.create(name="Lantern", prompt="a lantern on a table")

    run = sweep.covers.runs.start([sweep.presets.list()[0].preset_id])
    sweep.covers.runs.set_state(run.run_id, "stopped")
    await sweep.covers.restore()
    assert sweep.covers.task is None
    assert all_covers(sweep) == []


async def test_the_sweep_says_how_far_it_has_come(sweep: Sweep) -> None:
    sweep.presets.create(name="Lantern", prompt="a lantern on a table")
    sweep.presets.create(name="Bicycle", prompt="a red bicycle")

    state = await sweep.covers.start()
    assert state["total"] == 2
    assert state["running"] is True
    assert await wait_until(lambda: covers_set(sweep, 2))
    assert await wait_until(lambda: sweep.covers.state()["done"] == 2)


# --------------------------------------------------------------------------
# the pictures of the prompts in the gallery
# --------------------------------------------------------------------------


def test_the_prompt_pictures_are_kept_out_of_the_gallery(client: TestClient) -> None:
    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    answer = client.post(f"/api/covers/prompt/{preset_id}", json={}, headers=HEAD)
    assert answer.status_code == 202, answer.text
    job_id = str(answer.json()["job_id"])
    wait_for_the_job(client, job_id)

    # The job is tagged with the tool that made it.
    assert job_id in [job.job_id for job in cover_jobs(client)]

    gallery = client.get("/api/jobs?view=pictures").json()["items"]
    assert job_id not in [job["job_id"] for job in gallery]

    # The filter that asks for them brings them back.
    filtered = client.get("/api/jobs?tool_id=prompt-cover").json()["items"]
    assert job_id in [job["job_id"] for job in filtered]


def test_the_state_of_the_sweep_is_asked_for(client: TestClient) -> None:
    answer = client.get("/api/covers")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["running"] is False
    assert body["done"] == 0
    assert body["total"] == 0


def test_a_prompt_picture_may_not_be_made_without_the_mark(
    client: TestClient,
) -> None:
    preset_id = make_preset(client, *SYNTHETIC_PROMPTS[0])
    bare = TestClient(client.app)
    response = bare.post(f"/api/covers/prompt/{preset_id}", json={})
    assert response.status_code == 403, response.text
    assert client.get("/api/covers").json()["running"] is False
