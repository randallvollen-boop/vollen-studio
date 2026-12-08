"""The local queue: the places, the estimates, the lane and the restart.

Nothing here reaches the network: the local connector is a fake that
answers with a small picture, and it counts how many renders run at once.
"""

from __future__ import annotations

import asyncio
import struct
import zlib
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from studio_mac.db import connect, migrate, transaction, SCHEMA_VERSION
from tests.conftest import migrate_to
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.connectors.base import FetchResult, PollResult, SubmitResult
from studio_mac.models import ConnectorKind, JobState, JobSubmitRequest, MediaType
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import (
    ArtifactsRepository,
    AssetsRepository,
    JobsRepository,
    JobRecord,
)
from studio_mac.runner import JobRunner


def png_bytes(width: int = 2, height: int = 2) -> bytes:
    """A small valid picture."""

    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (12, 34, 56)).save(buffer, format="PNG")
    return buffer.getvalue()


class CountingConnector:
    """A local connector that counts the renders that run at once."""

    def __init__(self, spec: Any) -> None:
        self.spec = spec
        self.submitted: list[str] = []
        self.finished: list[str] = []
        self.cancelled: list[str] = []
        self.in_flight: set[str] = set()
        self.max_active = 0

    async def submit(self, context: Any) -> SubmitResult:
        external_id = "ext-" + context.job_id
        self.in_flight.add(external_id)
        self.max_active = max(self.max_active, len(self.in_flight))
        self.submitted.append(context.job_id)
        return SubmitResult(external_id=external_id)

    async def poll(self, external_id: str) -> PollResult:
        await asyncio.sleep(0.01)
        return PollResult(state=JobState.COMPLETED, result={"fake": True})

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(png_bytes())
        self.finished.append(external_id)
        self.in_flight.discard(external_id)
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        self.cancelled.append(external_id)
        self.in_flight.discard(external_id)


class SlowConnector(CountingConnector):
    """A local connector that answers only when it is let go."""

    def __init__(self, spec: Any) -> None:
        super().__init__(spec)
        self.release = asyncio.Event()
        self.polling = asyncio.Event()

    async def poll(self, external_id: str) -> PollResult:
        self.polling.set()
        await self.release.wait()
        return PollResult(state=JobState.COMPLETED, result={"fake": True})


class GuardedConnector(CountingConnector):
    """A local connector whose guard refuses every render."""

    def __init__(self, spec: Any) -> None:
        super().__init__(spec)
        self.preflights = 0

    async def preflight(self, request: Any) -> None:
        self.preflights += 1
        raise StudioMacError("low_disk", friendly_message("low_disk"), status=507)


@dataclass
class Lane:
    """The local lane of a test Mac."""

    runner: JobRunner
    jobs: JobsRepository
    artifacts: ArtifactsRepository
    local: Any


def build_lane(settings: Any, connector: Any) -> tuple[Lane, Any]:
    """A runner, a repository and a connector, ready to be used."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    assets = AssetsRepository(conn, assets_root=settings.assets_root)
    registry = ConnectorRegistry([connector], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        assets=assets,
    )
    return (
        Lane(runner=runner, jobs=jobs, artifacts=artifacts, local=connector),
        conn,
    )


@pytest.fixture
async def lane(settings, specs) -> Lane:
    built, conn = build_lane(settings, CountingConnector(specs["local"]()))
    await built.runner.start()
    yield built
    await built.runner.stop()
    conn.close()


@pytest.fixture
async def slow_lane(settings, specs) -> Lane:
    built, conn = build_lane(settings, SlowConnector(specs["local"]()))
    await built.runner.start()
    yield built
    await built.runner.stop()
    conn.close()


def local_record(job_id: str, **overrides: Any) -> JobRecord:
    """A job of this Mac, waiting for its turn."""

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    fields: dict[str, Any] = dict(
        job_id=job_id,
        tool_id="quick",
        capability="t2i",
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
        state=JobState.QUEUED,
        external_id=None,
        request={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "t2i",
            "prompt": "a quiet portrait",
            "engine_id": "turbo",
            "width": 1024,
            "height": 1024,
            "seed": None,
            "references": [],
            "speed_lora": True,
            "parent_job_id": None,
            "offbox_consent": False,
        },
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=None,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
    )
    fields.update(overrides)
    return JobRecord(**fields)


# --------------------------------------------------------------------------
# the repository
# --------------------------------------------------------------------------


async def test_a_batch_takes_consecutive_places(lane, local_submit) -> None:
    first = await lane.runner.submit(JobSubmitRequest(**local_submit))
    second = await lane.runner.submit(JobSubmitRequest(**local_submit))

    assert first.queue_seq == 1
    assert second.queue_seq == 2
    snapshot = lane.jobs.queue_snapshot()
    assert snapshot.positions[first.job_id] == 1
    assert snapshot.positions[second.job_id] == 2
    assert snapshot.waiting == 2
    assert snapshot.max_waiting == 12


async def test_the_local_services_share_one_lane(
    settings, specs, local_submit
) -> None:
    """The Mac is one thing at a time: the second service waits its turn."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    assets = AssetsRepository(conn, assets_root=settings.assets_root)
    local = SlowConnector(specs["local"]())
    other = SlowConnector(
        replace(specs["local"](), id="pictures_elsewhere", label="Pictures elsewhere")
    )
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([local, other], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
        assets=assets,
    )
    await runner.start()
    try:
        local_request = JobSubmitRequest(**local_submit)
        other_payload = dict(local_submit)
        other_payload["connector_id"] = "pictures_elsewhere"
        other_request = JobSubmitRequest(**other_payload)
        await runner.submit(local_request)
        await runner.submit(other_request)

        # The first service renders; the second one waits for the lane.
        await asyncio.wait_for(local.polling.wait(), timeout=2)
        await asyncio.sleep(0.05)
        assert runner.busy_connectors() == {"local_comfy": 1}
        assert other.submitted == []

        local.release.set()
        await asyncio.wait_for(other.polling.wait(), timeout=2)
        assert runner.busy_connectors() == {"pictures_elsewhere": 1}

        other.release.set()
        assert await runner.wait_local_idle(5)
    finally:
        await runner.stop()
        conn.close()


async def test_the_places_close_up_after_a_cancel(lane, local_submit) -> None:
    jobs = [
        await lane.runner.submit(JobSubmitRequest(**local_submit)) for _ in range(3)
    ]
    await lane.runner.cancel(jobs[1].job_id)

    snapshot = lane.jobs.queue_snapshot()
    assert snapshot.positions[jobs[0].job_id] == 1
    assert snapshot.positions[jobs[2].job_id] == 2
    assert snapshot.waiting == 2


async def test_the_queue_refuses_more_than_twelve_waiting(
    lane, local_submit
) -> None:
    for _ in range(12):
        await lane.runner.submit(JobSubmitRequest(**local_submit))

    with pytest.raises(StudioMacError) as caught:
        await lane.runner.submit(JobSubmitRequest(**local_submit))
    assert caught.value.code == "queue_full"
    assert caught.value.status == 429
    assert "12 pictures waiting" in caught.value.message


async def test_a_refused_batch_is_not_taken_at_all(lane, local_submit) -> None:
    for _ in range(11):
        await lane.runner.submit(JobSubmitRequest(**local_submit))

    records = [local_record("card-pose-1"), local_record("card-pose-2")]
    with pytest.raises(StudioMacError) as caught:
        lane.jobs.enqueue_local_batch(records, group_id="card-1")
    assert caught.value.code == "queue_full"

    assert lane.jobs.get("card-pose-1") is None
    assert lane.jobs.get("card-pose-2") is None
    assert lane.jobs.queue_snapshot().waiting == 11


async def test_the_estimate_grows_with_the_queue(lane, local_submit) -> None:
    first = await lane.runner.submit(JobSubmitRequest(**local_submit))
    second = await lane.runner.submit(JobSubmitRequest(**local_submit))
    third = await lane.runner.submit(JobSubmitRequest(**local_submit))

    snapshot = lane.jobs.queue_snapshot()
    # A Turbo picture on this Mac takes about four minutes.
    assert snapshot.etas[first.job_id] == 0
    assert snapshot.etas[second.job_id] == 245
    assert snapshot.etas[third.job_id] == 490


# --------------------------------------------------------------------------
# the lane
# --------------------------------------------------------------------------


async def test_three_pictures_run_one_at_a_time_in_order(
    lane, local_submit
) -> None:
    """The lane never runs two local renders, and keeps the order."""

    jobs = [
        await lane.runner.submit(JobSubmitRequest(**local_submit)) for _ in range(3)
    ]
    assert await lane.runner.wait_local_idle(20.0)

    assert lane.local.max_active == 1
    assert lane.local.finished == ["ext-" + job.job_id for job in jobs]
    for job in jobs:
        stored = lane.jobs.get(job.job_id)
        assert stored is not None
        assert stored.state is JobState.COMPLETED


async def test_a_waiting_picture_is_cancelled_and_never_submitted(
    lane, local_submit
) -> None:
    first = await lane.runner.submit(JobSubmitRequest(**local_submit))
    second = await lane.runner.submit(JobSubmitRequest(**local_submit))

    updated = await lane.runner.cancel(second.job_id)
    assert updated.state is JobState.CANCELLED
    assert await lane.runner.wait_local_idle(20.0)

    assert second.job_id not in lane.local.submitted
    assert first.job_id in lane.local.submitted


async def test_a_cancelled_render_stays_cancelled(
    slow_lane, local_submit
) -> None:
    """A picture that is stopped while it runs never becomes a picture."""

    record = await slow_lane.runner.submit(JobSubmitRequest(**local_submit))
    await asyncio.wait_for(slow_lane.local.polling.wait(), 10.0)

    await slow_lane.runner.cancel(record.job_id)
    slow_lane.local.release.set()
    assert await slow_lane.runner.wait_local_idle(20.0)

    finished = slow_lane.jobs.get(record.job_id)
    assert finished is not None
    assert finished.state is JobState.CANCELLED
    assert slow_lane.local.finished == []


async def test_a_picture_asked_for_after_a_cancel_waits_for_the_lane(
    slow_lane, local_submit
) -> None:
    """A cancel and a new picture at the same time: the lane stays single."""

    first = await slow_lane.runner.submit(JobSubmitRequest(**local_submit))
    await asyncio.wait_for(slow_lane.local.polling.wait(), 10.0)

    await slow_lane.runner.cancel(first.job_id)
    second = await slow_lane.runner.submit(JobSubmitRequest(**local_submit))
    slow_lane.local.release.set()
    assert await slow_lane.runner.wait_local_idle(20.0)

    assert slow_lane.local.max_active == 1
    finished = slow_lane.jobs.get(first.job_id)
    assert finished is not None
    assert finished.state is JobState.CANCELLED
    later = slow_lane.jobs.get(second.job_id)
    assert later is not None
    assert later.state is JobState.COMPLETED


async def test_the_disk_guard_is_checked_when_the_render_starts(
    settings, specs, local_submit
) -> None:
    """The guard runs at the start of the render, not when it is asked for."""

    guarded = GuardedConnector(specs["local"]())
    built, conn = build_lane(settings, guarded)
    try:
        await built.runner.start()
        first = await built.runner.submit(JobSubmitRequest(**local_submit))
        second = await built.runner.submit(JobSubmitRequest(**local_submit))
        assert await built.runner.wait_local_idle(20.0)

        assert guarded.preflights == 2
        assert guarded.submitted == []
        for job in (first, second):
            stored = built.jobs.get(job.job_id)
            assert stored is not None
            assert stored.state is JobState.FAILED
            assert stored.error_code == "low_disk"
            assert stored.error_message == friendly_message("low_disk")
    finally:
        await built.runner.stop()
        conn.close()


async def test_a_render_that_was_running_is_picked_up_again(
    settings, specs, local_submit
) -> None:
    """A render the connector still knows settles before the next job."""

    connector = CountingConnector(specs["local"]())
    built, conn = build_lane(settings, connector)
    try:
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        built.jobs.create(
            local_record(
                "job-running",
                state=JobState.SUBMITTED,
                external_id="ext-old",
                created_at=now,
            )
        )
        await built.runner.start()
        await built.runner.submit(JobSubmitRequest(**local_submit))
        assert await built.runner.wait_local_idle(20.0)

        # The old render was not sent again: it was picked up where it was.
        assert "job-running" not in connector.submitted
        finished = built.jobs.get("job-running")
        assert finished is not None
        assert finished.state is JobState.COMPLETED
    finally:
        await built.runner.stop()
        conn.close()


# --------------------------------------------------------------------------
# the migration
# --------------------------------------------------------------------------


def test_the_queue_migration_puts_the_old_jobs_back_in_order(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 4)
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        assert "queue_seq" not in columns

        conn.execute(
            "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
            " connector_kind, media_type, state, request_json, created_at,"
            " updated_at, privacy) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "job-late",
                "quick",
                "t2i",
                "local_comfy",
                "local",
                "image",
                "queued",
                "{}",
                "2026-01-02T00:00:00+00:00",
                "2026-01-02T00:00:00+00:00",
                "private",
            ),
        )
        conn.execute(
            "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
            " connector_kind, media_type, state, request_json, created_at,"
            " updated_at, privacy) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "job-early",
                "quick",
                "t2i",
                "local_comfy",
                "local",
                "image",
                "queued",
                "{}",
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
                "private",
            ),
        )
        conn.execute(
            "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
            " connector_kind, media_type, state, request_json, created_at,"
            " updated_at, privacy) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "job-remote",
                "quick",
                "t2i",
                "remote_service",
                "remote",
                "image",
                "queued",
                "{}",
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
                "private",
            ),
        )

        migrate(conn)

        rows = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT job_id, queue_seq FROM jobs ORDER BY job_id"
            ).fetchall()
        }
        assert rows["job-early"] == 1
        assert rows["job-late"] == 2
        assert rows["job-remote"] is None

        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
        assert "jobs_queue_idx" in indexes
        assert "jobs_queue_group_idx" in indexes
    finally:
        conn.close()


def test_the_queue_migration_may_be_run_twice(settings) -> None:
    conn = connect(settings)
    try:
        migrate(conn)
        migrate(conn)
        version = conn.execute(
            "SELECT MAX(version) FROM migrations"
        ).fetchone()[0]
        assert version == SCHEMA_VERSION
        count = conn.execute(
            "SELECT COUNT(*) FROM migrations WHERE version = 5"
        ).fetchone()[0]
        assert count == 1
    finally:
        conn.close()
