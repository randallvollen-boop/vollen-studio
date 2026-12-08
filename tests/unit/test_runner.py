"""The runner: what it accepts, what it refuses and what it leaves behind."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pytest

from studio_mac import refusal_log
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    DefaultsPreferences,
    JobState,
    JobSubmitRequest,
    MediaType,
    Preferences,
)
from studio_mac.registry import ConnectorRegistry, EngineSpec, ModelSpec
from studio_mac.repositories import (
    ArtifactsRepository,
    AssetsRepository,
    JobsRepository,
    JobRecord,
)
from studio_mac.runner import JobRunner


@dataclass
class Parts:
    runner: JobRunner
    jobs: JobsRepository
    artifacts: ArtifactsRepository
    assets: AssetsRepository
    registry: ConnectorRegistry
    local: Any
    failing: Any


@pytest.fixture
async def parts(settings, specs, connector_factory, secret_value) -> Parts:
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    assets = AssetsRepository(conn, assets_root=settings.assets_root)
    local = connector_factory(specs["local"]())
    failing = connector_factory(
        specs["failing"](),
        fail_with=f"the service refused the key {secret_value}",
    )
    registry = ConnectorRegistry([local, failing], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        assets=assets,
    )
    await runner.start()
    yield Parts(
        runner=runner,
        jobs=jobs,
        artifacts=artifacts,
        assets=assets,
        registry=registry,
        local=local,
        failing=failing,
    )
    await runner.stop()
    conn.close()


def make_job(job_id: str, **overrides) -> JobRecord:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    fields = dict(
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


async def test_a_job_is_taken_and_stays_private(parts, local_submit) -> None:
    record = await parts.runner.submit(JobSubmitRequest(**local_submit))
    assert record.state is JobState.QUEUED
    assert record.privacy == "private"
    stored = parts.jobs.get(record.job_id)
    assert stored is not None
    assert stored.privacy == "private"
    assert stored.request["prompt"] == local_submit["prompt"]


async def test_an_unproven_engine_is_refused(parts, local_submit) -> None:
    with pytest.raises(StudioMacError) as caught:
        await parts.runner.submit(
            JobSubmitRequest(**{**local_submit, "engine_id": "standard"})
        )
    assert caught.value.code == "not_proven"
    assert caught.value.status == 422


def test_a_models_clip_choices_are_checked_before_submission(parts, local_submit) -> None:
    request = JobSubmitRequest(
        **{
            **local_submit,
            "capability": "t2v",
            "video_duration_s": 7,
            "video_resolution": "1080p",
        }
    )
    envelope = type(
        "Envelope", (),
        {"models": (ModelSpec(
            id="clip", engine_id=request.engine_id,
            durations_s=(5, 10, 15), resolutions=("480p", "720p"),
        ),)},
    )()
    with pytest.raises(StudioMacError) as caught:
        parts.runner._check_model_choice(request, envelope)
    assert caught.value.code == "invalid_request"
    assert caught.value.field == "video_duration_s"


async def test_a_size_outside_the_bounds_is_refused(parts, local_submit) -> None:
    with pytest.raises(StudioMacError) as caught:
        await parts.runner.submit(
            JobSubmitRequest(**{**local_submit, "width": 513, "height": 512})
        )
    assert caught.value.code == "invalid_size"
    assert caught.value.status == 422
    assert "256" in caught.value.message


async def test_a_size_this_mac_has_not_tried_is_allowed(parts, local_submit) -> None:
    record = await parts.runner.submit(
        JobSubmitRequest(**{**local_submit, "width": 512, "height": 512})
    )
    assert record.state is JobState.QUEUED
    assert record.request["width"] == 512
    assert record.request["height"] == 512


async def test_a_size_of_the_table_may_be_used_though_it_is_not_proven(
    parts, local_submit
) -> None:
    record = await parts.runner.submit(
        JobSubmitRequest(**{**local_submit, "width": 1280, "height": 720})
    )
    assert record.state is JobState.QUEUED


async def test_a_size_that_is_too_big_is_refused(parts, local_submit) -> None:
    with pytest.raises(StudioMacError) as caught:
        await parts.runner.submit(
            JobSubmitRequest(**{**local_submit, "width": 4096, "height": 4096})
        )
    assert caught.value.code == "invalid_size"


async def test_an_edit_with_a_size_of_its_own_needs_one(parts, local_submit) -> None:
    request = {
        **local_submit,
        "capability": "edit",
        "engine_id": "edit",
        "edit_size": "set",
        "width": None,
        "height": None,
        "references": [{"job_id": "0" * 32}],
    }
    with pytest.raises(StudioMacError) as caught:
        await parts.runner.submit(JobSubmitRequest(**request))
    assert caught.value.code == "invalid_size"


async def test_an_edit_with_a_size_of_its_own_is_allowed(parts, local_submit) -> None:
    parts.jobs.create(make_job("source-1"))
    record = await parts.runner.submit(
        JobSubmitRequest(
            **{
                **local_submit,
                "capability": "edit",
                "engine_id": "edit",
                "edit_size": "set",
                "width": 512,
                "height": 512,
                "references": [{"job_id": "source-1"}],
            }
        )
    )
    assert record.state is JobState.QUEUED
    assert record.request["edit_size"] == "set"
    assert record.request["width"] == 512


def test_a_cloud_default_uses_a_size_declared_by_its_selected_model(
    parts, monkeypatch
) -> None:
    """A saved named cloud size survives a submission without dimensions."""

    model = ModelSpec(
        id="cloud-picture", engine_id="failing", resolutions=("1024x1536",)
    )
    envelope = type("Envelope", (), {"models": (model,)})()
    engine = EngineSpec(
        id="failing",
        label="Cloud picture",
        capabilities=frozenset({"t2i"}),
        sizes=(),
    )
    monkeypatch.setattr(parts.registry, "capability_spec", lambda *_args: envelope)
    monkeypatch.setattr(parts.registry, "engine_spec", lambda *_args: engine)
    parts.runner._preferences_provider = lambda: Preferences(
        defaults=DefaultsPreferences(width=1024, height=1536)
    )

    request = JobSubmitRequest(
        tool_id="quick",
        connector_id="failing_connector",
        capability="t2i",
        prompt="a quiet portrait",
        engine_id="failing",
        width=None,
        height=None,
        offbox_consent=True,
    )
    prepared = parts.runner._with_saved_default(request)

    assert prepared.width == 1024
    assert prepared.height == 1536


async def test_an_offbox_job_needs_consent(parts) -> None:
    request = JobSubmitRequest(
        tool_id="describe",
        connector_id="failing_connector",
        capability="image_generation",
        prompt="",
        engine_id="failing",
    )
    with pytest.raises(StudioMacError) as caught:
        await parts.runner.submit(request)
    assert caught.value.code == "offbox_consent_required"
    assert caught.value.status == 400


async def test_a_second_local_picture_waits_its_turn(
    parts, local_submit
) -> None:
    """The local lane takes a second picture; it is not refused."""

    first = await parts.runner.submit(JobSubmitRequest(**local_submit))
    second = await parts.runner.submit(JobSubmitRequest(**local_submit))
    assert first.state is JobState.QUEUED
    assert second.state is JobState.QUEUED
    assert second.job_id != first.job_id

    snapshot = parts.jobs.queue_snapshot()
    assert snapshot.positions[first.job_id] == 1
    assert snapshot.positions[second.job_id] == 2


@pytest.mark.parametrize(
    "message", ["Grok said: The input clip is too long.", "provider output " * 30, None]
)
async def test_poll_failure_message_reaches_job(
    parts, local_submit, monkeypatch, message
) -> None:
    from studio_mac.connectors.base import PollResult
    from studio_mac.errors import friendly_message

    async def failed_poll(external_id):
        return PollResult(
            state=JobState.FAILED,
            error_code="video_failed",
            error_message=message,
            result={"note": "The clip was shortened to 8.7 s."},
        )

    monkeypatch.setattr(parts.local, "poll", failed_poll)
    record = await parts.runner.submit(JobSubmitRequest(**local_submit))
    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get(record.job_id)
    assert finished.state is JobState.FAILED
    assert finished.error_code == "video_failed"
    assert finished.result["note"] == "The clip was shortened to 8.7 s."
    assert finished.error_message == (
        message[:500] if message else friendly_message("video_failed")
    )


async def test_a_job_runs_to_completion(parts, local_submit) -> None:
    record = await parts.runner.submit(JobSubmitRequest(**local_submit))
    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get(record.job_id)
    assert finished is not None
    assert finished.state is JobState.COMPLETED
    assert finished.completed_at is not None
    assert len(parts.artifacts.list_for_job(record.job_id)) == 1
    assert parts.local.submitted == [record.job_id]


async def test_a_refusing_service_fails_the_job_without_leaking(
    parts, secret_value
) -> None:
    request = JobSubmitRequest(
        tool_id="quick",
        connector_id="failing_connector",
        capability="image_generation",
        prompt="make a picture",
        engine_id="failing",
        offbox_consent=True,
    )
    record = await parts.runner.submit(request)
    task = parts.runner.task_for(record.job_id)
    assert task is not None
    await task
    finished = parts.jobs.get(record.job_id)
    assert finished is not None
    assert finished.state is JobState.FAILED
    assert finished.error_code == "internal_error"
    assert secret_value not in (finished.error_message or "")
    assert secret_value not in str(finished.request)


async def test_a_decline_is_written_down_for_the_operator_only(
    parts, tmp_path, monkeypatch
) -> None:
    """The short code of a refusal goes to the refusal log, and nowhere
    else: the job row keeps the ordinary words of a refusal."""

    log_file = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: log_file)

    async def declining(context):
        raise StudioMacError(
            "connector_declined",
            "That service declined to make this picture.",
            status=422,
            provider_refusal_code="safety_violation",
        )

    monkeypatch.setattr(parts.failing, "submit", declining)
    request = JobSubmitRequest(
        tool_id="quick",
        connector_id="failing_connector",
        capability="image_generation",
        prompt="make a picture",
        engine_id="failing",
        offbox_consent=True,
    )
    record = await parts.runner.submit(request)
    task = parts.runner.task_for(record.job_id)
    assert task is not None
    await task

    finished = parts.jobs.get(record.job_id)
    assert finished is not None
    assert finished.state is JobState.FAILED
    assert finished.error_code == "connector_declined"
    assert "safety_violation" not in (finished.error_message or "")

    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    written = json.loads(lines[0])
    assert written["provider"] == "failing_connector"
    assert written["job_id"] == record.job_id
    assert written["code"] == "safety_violation"


async def test_a_failure_that_is_not_a_refusal_writes_nothing(
    parts, tmp_path, monkeypatch
) -> None:
    """Only a decline is written down. Every other failure is not."""

    log_file = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: log_file)

    request = JobSubmitRequest(
        tool_id="quick",
        connector_id="failing_connector",
        capability="image_generation",
        prompt="make a picture",
        engine_id="failing",
        offbox_consent=True,
    )
    record = await parts.runner.submit(request)
    task = parts.runner.task_for(record.job_id)
    assert task is not None
    await task

    finished = parts.jobs.get(record.job_id)
    assert finished is not None
    assert finished.error_code == "internal_error"
    assert not log_file.exists()


async def test_a_cancelled_job_ends_cancelled(parts, local_submit) -> None:
    record = await parts.runner.submit(JobSubmitRequest(**local_submit))
    updated = await parts.runner.cancel(record.job_id)
    assert updated.cancel_requested is True
    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get(record.job_id)
    assert finished is not None
    assert finished.state is JobState.CANCELLED


async def test_a_finished_job_cannot_be_cancelled(parts, local_submit) -> None:
    record = await parts.runner.submit(JobSubmitRequest(**local_submit))
    assert await parts.runner.wait_local_idle(10.0)
    with pytest.raises(StudioMacError) as caught:
        await parts.runner.cancel(record.job_id)
    assert caught.value.code == "invalid_state"


async def test_a_waiting_job_keeps_its_place_after_a_restart(parts) -> None:
    """A job that never reached the connector waits for its turn again."""

    parts.jobs.create(make_job("job-waiting"))
    await parts.runner.recover()
    waiting = parts.jobs.get("job-waiting")
    assert waiting is not None
    assert waiting.state is JobState.QUEUED

    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get("job-waiting")
    assert finished is not None
    assert finished.state is JobState.COMPLETED


async def test_a_submitted_job_resumes_after_a_restart(parts) -> None:
    parts.jobs.create(
        make_job("job-resumed", state=JobState.SUBMITTED, external_id="ext-old")
    )
    await parts.runner.recover()
    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get("job-resumed")
    assert finished is not None
    assert finished.state is JobState.COMPLETED
    assert len(parts.artifacts.list_for_job("job-resumed")) == 1


async def test_a_job_taken_but_not_submitted_waits_again(parts) -> None:
    """A job that was taken by the lane but never reached the connector."""

    parts.jobs.create(
        make_job("job-half", state=JobState.SUBMITTED, external_id=None)
    )
    await parts.runner.recover()
    requeued = parts.jobs.get("job-half")
    assert requeued is not None
    assert requeued.state is JobState.QUEUED

    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get("job-half")
    assert finished is not None
    assert finished.state is JobState.COMPLETED
    assert parts.local.submitted.count("job-half") == 1


async def test_a_failed_preferences_read_refuses_spend_caps(parts) -> None:
    def broken_preferences():
        raise OSError("database temporarily unavailable")

    parts.runner._preferences_provider = broken_preferences
    with pytest.raises(StudioMacError) as caught:
        parts.runner._caps()
    assert caught.value.code == "preferences_unavailable"


async def test_a_cloud_job_restarted_mid_submit_with_no_id_fails_not_hangs(parts) -> None:
    """Cloud jobs are marked submitted before the network call; a restart in
    that window, with no provider id, must end the job, not leave it stuck."""

    parts.jobs.create(
        make_job(
            "job-cloud-half",
            state=JobState.SUBMITTED,
            external_id=None,
            connector_id="failing_connector",
            connector_kind=ConnectorKind.API,
        )
    )
    await parts.runner.recover()
    ended = parts.jobs.get("job-cloud-half")
    assert ended is not None
    assert ended.state is JobState.FAILED
    assert ended.error_code == "restart_before_submit"
