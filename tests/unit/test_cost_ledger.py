"""Acceptance coverage for atomic tick reservations and settlement."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from studio_mac.config import Settings
from studio_mac.connectors.base import FetchResult, PollResult, SubmitContext, SubmitResult
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobState,
    JobSubmitRequest,
    MediaType,
    Operation,
    Preferences,
    PrivacyClass,
    SpendPreferences,
)
from studio_mac.registry import (
    CapabilitySpec,
    ConnectorRegistry,
    ConnectorSpec,
    CostFormula,
    EngineSpec,
    ModelSpec,
    SubmissionMode,
)
from studio_mac.repositories import (
    ArtifactsRepository,
    CostLedgerRepository,
    JobRecord,
    JobsRepository,
)
from studio_mac.runner import JobRunner


def _job(job_id: str, now: datetime) -> JobRecord:
    return JobRecord(
        job_id=job_id,
        tool_id="animate",
        capability="t2v",
        connector_id="xai_grok",
        connector_kind=ConnectorKind.API,
        media_type=MediaType.VIDEO,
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
        offbox_consent_at=now,
    )


def test_concurrent_reservations_cannot_exceed_caps(settings: Settings) -> None:
    first = connect(settings)
    migrate(first)
    second = connect(settings)
    now = datetime(2026, 11, 23, tzinfo=timezone.utc)
    JobsRepository(first).create(_job("job-a", now))
    JobsRepository(second).create(_job("job-b", now))
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def reserve(conn, job_id: str) -> None:
        ledger = CostLedgerRepository(conn, clock=lambda: now)
        barrier.wait()
        try:
            ledger.reserve(
                job_id=job_id,
                provider="xai_grok",
                operation="t2v",
                estimated_ticks=80,
                per_job_cap_ticks=100,
                provider_month_cap_ticks=100,
                global_month_cap_ticks=100,
                timezone_name="America/New_York",
            )
            outcomes.append("reserved")
        except StudioMacError as exc:
            outcomes.append(exc.code)

    threads = [
        threading.Thread(target=reserve, args=(first, "job-a")),
        threading.Thread(target=reserve, args=(second, "job-b")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    try:
        assert sorted(outcomes) == ["reserved", "spend_limit_exceeded"]
    finally:
        first.close()
        second.close()


class UsageConnector:
    def __init__(self, *, state: JobState, usage_ticks: int) -> None:
        self._state = state
        self._usage_ticks = usage_ticks
        engine = EngineSpec(
            id="lite",
            label="Lite",
            capabilities=frozenset({"t2v"}),
            sizes=(),
            min_refs=0,
            max_refs=0,
        )
        self.spec = ConnectorSpec(
            id="xai_grok",
            label="xAI",
            kind=ConnectorKind.API,
            privacy_class=PrivacyClass.OFFBOX_MEDIA,
            capabilities=(
                CapabilitySpec(
                    id="t2v",
                    media_type=MediaType.VIDEO,
                    min_refs=0,
                    max_refs=0,
                    engines=(engine,),
                    operation=Operation.T2V,
                    models=(ModelSpec(id="video-lite", engine_id="lite"),),
                    submission_mode=SubmissionMode.ASYNC,
                    cost_formula=CostFormula(
                        ticks_per_second_by_model_resolution={
                            "video-lite": {"480p": 200}
                        }
                    ),
                ),
            ),
            configured=True,
            enabled=True,
            key_present=True,
            concurrency=1,
            poll_timeout_s=2.0,
            cost_hint=None,
            latency_hint=None,
            health=ConnectorState.ACTIVE,
        )

    async def submit(self, context: SubmitContext) -> SubmitResult:
        return SubmitResult(external_id="request-1", provider_request_id="request-1")

    async def poll(self, external_id: str) -> PollResult:
        return PollResult(
            state=self._state,
            error_code="video_failed" if self._state is JobState.FAILED else None,
            usage_cost_ticks=self._usage_ticks,
            result={"cost_in_usd_ticks": self._usage_ticks},
        )

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        path = destination / ".incoming-0.mp4"
        path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16)
        return FetchResult(files=(path,), mime_types=("video/mp4",), result={})

    async def cancel(self, external_id: str) -> None:
        return None


class AcceptedFailureConnector(UsageConnector):
    """A provider that accepted the request, then returned a safe failure."""

    def __init__(self) -> None:
        super().__init__(state=JobState.RUNNING, usage_ticks=0)

    async def poll(self, external_id: str) -> PollResult:
        raise StudioMacError(
            "connector_declined",
            "provider words that must not be stored",
            status=422,
        )


class AmbiguousSubmitFailureConnector(UsageConnector):
    """A submit whose answer was lost after the paid request could be accepted."""

    def __init__(self) -> None:
        super().__init__(state=JobState.RUNNING, usage_ticks=0)

    async def submit(self, context: SubmitContext) -> SubmitResult:
        raise StudioMacError(
            "connector_unavailable",
            "the provider answer was lost",
            status=409,
        )


async def _run_usage_job(
    settings: Settings,
    *,
    state: JobState = JobState.COMPLETED,
    usage_ticks: int = 0,
    connector: UsageConnector | None = None,
) -> tuple[JobRecord, Any, Any]:
    conn = connect(settings)
    migrate(conn)
    connector = connector or UsageConnector(state=state, usage_ticks=usage_ticks)
    jobs = JobsRepository(conn)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=ArtifactsRepository(conn, artifacts_root=settings.artifacts_root),
        preferences_provider=lambda: Preferences(
            spend=SpendPreferences(
                provider_job_cap_ticks={"xai_grok": 10_000},
                provider_month_cap_ticks={"xai_grok": 100_000},
                global_month_cap_ticks=100_000,
                operator_timezone="America/New_York",
            )
        ),
    )
    record = await runner.submit(
        JobSubmitRequest(
            tool_id="animate",
            connector_id="xai_grok",
            capability="t2v",
            prompt="move",
            engine_id="lite",
            video_duration_s=2,
            video_resolution="480p",
            offbox_consent=True,
        )
    )
    task = runner.task_for(record.job_id)
    assert task is not None
    await task
    return jobs.get(record.job_id), runner, conn


async def test_completion_reconciles_to_xai_usage_ticks(settings: Settings) -> None:
    record, runner, conn = await _run_usage_job(
        settings, state=JobState.COMPLETED, usage_ticks=333
    )
    try:
        assert record is not None
        assert record.settled_cost_ticks == 333
        assert record.result["cost_in_usd_ticks"] == 333
        assert runner._cost_ledger.get(record.job_id).state == "reconciled"
    finally:
        await runner.stop()
        conn.close()


async def test_failed_job_records_provider_reported_charge(settings: Settings) -> None:
    record, runner, conn = await _run_usage_job(
        settings, state=JobState.FAILED, usage_ticks=77
    )
    try:
        assert record is not None and record.state is JobState.FAILED
        assert record.settled_cost_ticks == 77
        assert runner._cost_ledger.get(record.job_id).settled_ticks == 77
    finally:
        await runner.stop()
        conn.close()


async def test_an_accepted_provider_failure_never_releases_to_zero(
    settings: Settings,
) -> None:
    """After acceptance, an unknown charge conservatively keeps the estimate."""

    record, runner, conn = await _run_usage_job(
        settings, connector=AcceptedFailureConnector()
    )
    try:
        assert record is not None and record.state is JobState.FAILED
        ledger = runner._cost_ledger.get(record.job_id)
        assert ledger.estimated_ticks == 400
        assert ledger.settled_ticks == 400
        assert ledger.state == "reconciled"
        assert record.error_message == "That service declined to make this picture."
    finally:
        await runner.stop()
        conn.close()


async def test_an_ambiguous_submit_failure_never_releases_to_zero(
    settings: Settings,
) -> None:
    """A lost submit answer is not proof that the provider charged nothing."""

    record, runner, conn = await _run_usage_job(
        settings, connector=AmbiguousSubmitFailureConnector()
    )
    try:
        assert record is not None and record.state is JobState.FAILED
        ledger = runner._cost_ledger.get(record.job_id)
        assert ledger.estimated_ticks == 400
        assert ledger.settled_ticks == 400
        assert ledger.state == "reconciled"
    finally:
        await runner.stop()
        conn.close()


def test_new_york_month_boundary_resets_on_local_first(settings: Settings) -> None:
    conn = connect(settings)
    migrate(conn)
    moments = [
        datetime(2026, 11, 1, 3, 30, tzinfo=timezone.utc),
        datetime(2026, 11, 1, 4, 30, tzinfo=timezone.utc),
    ]
    clock = lambda: moments[0]
    jobs = JobsRepository(conn, clock=clock)
    ledger = CostLedgerRepository(conn, clock=clock)
    jobs.create(_job("october", moments[0]))
    first = ledger.reserve(
        job_id="october", provider="xai_grok", operation="t2v",
        estimated_ticks=100, per_job_cap_ticks=100,
        provider_month_cap_ticks=100, global_month_cap_ticks=100,
        timezone_name="America/New_York",
    )
    moments[0] = moments[1]
    jobs.create(_job("november", moments[1]))
    second = ledger.reserve(
        job_id="november", provider="xai_grok", operation="t2v",
        estimated_ticks=100, per_job_cap_ticks=100,
        provider_month_cap_ticks=100, global_month_cap_ticks=100,
        timezone_name="America/New_York",
    )
    try:
        assert first.month_key == "2026-10"
        assert second.month_key == "2026-11"
    finally:
        conn.close()
