"""Animate: a picture becomes a clip, with Grok Imagine.

Every call is mocked at the HTTP layer: no test of this file ever reaches
the network. The tests say what the studio sends, what it reads back, what
it refuses before it spends anything, and what the screen is told.

The money is the other half of the story: a clip that would cost more than
the operator allows is refused before it is sent, and what the cloud has
cost this month is added up from the clips that were made.
"""

from __future__ import annotations

import json
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.config import Settings
from studio_mac.connectors.base import (
    Connector,
    OperationRouterConnector,
    StagedInput,
    SubmitContext,
)
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.connectors.xai_grok import XaiGrokConnector
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    JobState,
    JobInput,
    JobInputRole,
    JobInputSource,
    JobSubmitRequest,
    MediaType,
    Operation,
    Preferences,
    PrivacyClass,
    SpendPreferences,
)
from studio_mac.registry import ConnectorRegistry
from studio_mac.providers import load_shipped_definitions
from studio_mac.repositories import (
    ArtifactsRepository,
    CostLedgerRepository,
    JobRecord,
    JobsRepository,
)
from studio_mac.runner import JobRunner
from studio_mac.video_costs import ticks_per_second, ticks_to_decimal

PROMPT = "her hair lifts gently in the wind"
KEY = "a-key"

#: The bytes of a clip. The studio never looks inside them: it keeps
#: what the provider sent.
CLIP = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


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


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings.from_env({"STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac")})


@pytest.fixture(autouse=True)
def no_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("XAI_API_KEY", "SEEDANCE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def video_request(**overrides: Any) -> JobSubmitRequest:
    """The request of a clip that leaves this Mac."""

    fields: dict[str, Any] = {
        "tool_id": "animate",
        "connector_id": "xai_grok",
        "capability": "video_generation",
        "prompt": PROMPT,
        "engine_id": "lite",
        "video_duration_s": 4,
        "video_resolution": "480p",
        "offbox_consent": True,
    }
    fields.update(overrides)
    return JobSubmitRequest(**fields)


def grok(
    settings: Settings,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    preferences: Preferences | None = None,
    picture_model: str | None = None,
    max_video_bytes: int | None = None,
) -> Connector:
    """The Grok service, turned on, with the money the operator set."""

    provider = None
    if preferences is not None:
        provider = lambda: preferences  # noqa: E731 - a small local reader
    client = make_client(handler)
    picture = XaiGrokConnector(
        settings=settings,
        client=client,
        api_key=KEY,
        enabled=True,
        model=picture_model,
        preferences_provider=provider,
    )
    definition = next(
        item for item in load_shipped_definitions() if item.id == "xai_grok"
    )
    if max_video_bytes is not None:
        definition = definition.model_copy(
            update={
                "operations": tuple(
                    operation.model_copy(
                        update={
                            "download_policy": operation.download_policy.model_copy(
                                update={"max_bytes": max_video_bytes}
                            )
                        }
                    )
                    for operation in definition.operations
                )
            }
        )
    video = DeclarativeHttpConnector(
        definition=definition,
        client=client,
        api_key=KEY,
        custom=False,
    )
    return OperationRouterConnector([picture, video])


def answering(
    seen: list[httpx.Request] | None = None,
    *,
    state: str = "done",
    url: str = "https://vidgen.x.ai/clips/one.mp4",
    ticks: int = 300_000_000,
) -> Callable[[httpx.Request], httpx.Response]:
    """A provider that makes a clip."""

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "req-1"})
        if request.headers.get("host") == "vidgen.x.ai":
            return httpx.Response(
                200, content=CLIP, headers={"Content-Type": "video/mp4"}
            )
        return httpx.Response(
            200,
            json={
                "status": state,
                "progress": 100 if state == "done" else 40,
                "model": "grok-imagine-video-1.5-lite",
                "video": {
                    "url": url,
                    "duration": 4,
                    "respect_moderation": True,
                },
                "usage": {"cost_in_usd_ticks": ticks},
            },
        )

    return handler


# -- the service --------------------------------------------------------------


def test_the_service_publishes_the_clip_capability(settings: Settings) -> None:
    connector = grok(settings, answering())
    capabilities = {item.id: item for item in connector.spec.capabilities}
    capability = capabilities["i2v"]

    assert list(capabilities) == [
        "t2i", "edit", "t2v", "i2v", "first_last", "extend", "restyle", "refs"
    ]
    assert capability.media_type is MediaType.VIDEO
    assert capability.min_refs == 1
    assert capability.max_refs == 1
    assert [engine.id for engine in capability.engines] == ["lite", "standard"]
    assert connector.spec.privacy_class is PrivacyClass.OFFBOX_MEDIA


# -- the request --------------------------------------------------------------


async def test_the_lite_clip_is_asked_for_without_a_picture(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []
    connector = grok(settings, answering(seen))

    await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=tmp_path
        )
    )

    request = seen[0]
    assert request.method == "POST"
    assert request.url.path == "/v1/videos/generations"
    assert request.headers["host"] == "api.x.ai"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(request.content)
    assert body == {
        "model": "grok-imagine-video-1.5-lite",
        "prompt": PROMPT,
        "duration": 4,
        "resolution": "480p",
    }


async def test_the_standard_clip_is_asked_for(settings: Settings, tmp_path: Path) -> None:
    seen: list[httpx.Request] = []
    connector = grok(
        settings,
        answering(seen),
        # Ten seconds of 1080p is more than the shipped limit allows: the
        # operator raised it for this clip.
        preferences=Preferences(spend=SpendPreferences(max_video_usd=5.0)),
    )

    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=video_request(
                engine_id="standard", video_duration_s=10, video_resolution="1080p"
            ),
            artifact_dir=tmp_path,
        )
    )

    body = json.loads(seen[0].content)
    assert body["model"] == "grok-imagine-video-1.5"
    assert body["duration"] == 10
    assert body["resolution"] == "1080p"


async def test_a_clip_may_carry_one_picture(settings: Settings, tmp_path: Path) -> None:
    seen: list[httpx.Request] = []
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "start_frame-001.png"
    path.write_bytes(png_bytes(8, 8))
    connector = grok(settings, answering(seen))

    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=video_request(
                capability="i2v",
                inputs=[
                    JobInput(
                        role=JobInputRole.START_FRAME,
                        source=JobInputSource.LIBRARY_ASSET,
                        id="picture-1",
                    )
                ],
            ),
            artifact_dir=tmp_path,
            inputs=(
                StagedInput(
                    role=JobInputRole.START_FRAME,
                    source=JobInputSource.LIBRARY_ASSET,
                    source_id="picture-1",
                    artifact_id=None,
                    ordinal=1,
                    path=path,
                    media_type="image",
                    sha256="0" * 64,
                ),
            ),
        )
    )

    body = json.loads(seen[0].content)
    assert body["image"]["url"].startswith("data:image/png;base64,")
    # The shape of the picture rides with it.
    assert body["aspect_ratio"] == "1:1"


async def test_a_clip_that_is_too_sharp_for_its_quality_is_refused(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []
    connector = grok(settings, answering(seen))

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1",
                request=video_request(video_resolution="1080p"),
                artifact_dir=tmp_path,
            )
        )
    assert caught.value.code == "invalid_request"
    assert caught.value.status == 422
    assert not seen


# -- the polling --------------------------------------------------------------


async def test_the_clip_is_polled_until_it_is_done(
    settings: Settings, tmp_path: Path
) -> None:
    connector = grok(settings, answering())
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)

    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=destination
        )
    )
    assert submitted.external_id == "req-1"

    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.COMPLETED
    assert polled.result == {
        "model": "grok-imagine-video-1.5-lite",
        "duration": 4,
        "resolution": "480p",
        "cost_in_usd_ticks": 300_000_000,
        "provider_cost_in_usd_ticks": 300_000_000,
        "cost_source": "provider",
        "respect_moderation": True,
    }


async def test_a_clip_that_is_still_made_is_running(
    settings: Settings, tmp_path: Path
) -> None:
    connector = grok(settings, answering(state="pending"))
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=tmp_path
        )
    )

    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.RUNNING
    assert polled.retry_after_s == 5.0


async def test_the_meter_of_the_provider_is_displayed_without_money_floats(
    settings: Settings, tmp_path: Path
) -> None:
    """Ten thousand million ticks make a dollar."""

    assert ticks_to_decimal(300_000_000) == "0.03"
    assert ticks_to_decimal(10_000_000_000) == "1.00"
    assert ticks_to_decimal(0) == "0.00"
    assert ticks_to_decimal(None) == "0.00"
    assert ticks_to_decimal(1_234_567_890, places=4) == "0.1235"


# -- the fetch ----------------------------------------------------------------


async def test_the_clip_is_taken_down_and_kept(
    settings: Settings, tmp_path: Path
) -> None:
    connector = grok(settings, answering())
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=destination
        )
    )
    polled = await connector.poll(submitted.external_id)

    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), destination
    )

    assert len(fetched.files) == 1
    assert fetched.mime_types == ("video/mp4",)
    assert Path(fetched.files[0]).read_bytes() == CLIP
    assert Path(fetched.files[0]).name == ".incoming-0.mp4"


async def test_a_clip_is_only_taken_from_the_host_of_the_provider(
    settings: Settings, tmp_path: Path
) -> None:
    connector = grok(
        settings,
        answering(url="https://clips.example.com/one.mp4"),
    )
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=destination
        )
    )
    await connector.poll(submitted.external_id)

    with pytest.raises(StudioMacError) as caught:
        await connector.fetch(submitted.external_id, {}, destination)
    assert caught.value.code == "connector_bad_response"


async def test_a_clip_is_never_taken_over_plain_http(
    settings: Settings, tmp_path: Path
) -> None:
    connector = grok(
        settings,
        answering(url="http://vidgen.x.ai/clips/one.mp4"),
    )
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=destination
        )
    )
    await connector.poll(submitted.external_id)

    with pytest.raises(StudioMacError) as caught:
        await connector.fetch(submitted.external_id, {}, destination)
    assert caught.value.code == "connector_bad_response"


async def test_a_clip_larger_than_the_download_cap_is_refused(
    settings: Settings, tmp_path: Path
) -> None:
    connector = grok(settings, answering(), max_video_bytes=len(CLIP) - 1)
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=destination
        )
    )
    polled = await connector.poll(submitted.external_id)

    with pytest.raises(StudioMacError) as caught:
        await connector.fetch(submitted.external_id, dict(polled.result or {}), destination)
    assert caught.value.code == "payload_too_large"


async def test_picture_and_video_model_defaults_are_independent(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/images/generations"):
            return httpx.Response(200, json={"data": [{"b64_json": "cGljdHVyZQ=="}]})
        return httpx.Response(200, json={"request_id": "req-video"})

    connector = grok(settings, handler, picture_model="picture-model-only")
    picture = JobSubmitRequest(
        tool_id="quick",
        connector_id="xai_grok",
        capability="image_generation",
        prompt=PROMPT,
        engine_id="default",
        width=1024,
        height=1024,
        offbox_consent=True,
    )
    await connector.submit(
        SubmitContext(job_id="picture-job", request=picture, artifact_dir=tmp_path)
    )
    await connector.submit(
        SubmitContext(job_id="video-job", request=video_request(), artifact_dir=tmp_path)
    )

    bodies = [json.loads(request.content) for request in seen]
    assert bodies[0]["model"] == "picture-model-only"
    assert bodies[1]["model"] == "grok-imagine-video-1.5-lite"


# -- the money ----------------------------------------------------------------


def test_the_estimates_are_one_table() -> None:
    """The rates the screen shows are the rates the guard uses."""

    assert ticks_per_second("lite", "480p") * 4 == 800_000_000
    assert ticks_per_second("lite", "720p") * 4 == 1_600_000_000
    assert ticks_per_second("standard", "480p") * 4 == 3_200_000_000
    assert ticks_per_second("standard", "720p") * 4 == 5_600_000_000
    assert ticks_per_second("standard", "1080p") * 4 == 10_000_000_000


async def test_the_connector_leaves_spend_enforcement_to_the_runner(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []
    connector = grok(
        settings,
        answering(seen),
        preferences=Preferences(spend=SpendPreferences(max_video_usd=0.05)),
    )

    await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=tmp_path
        )
    )
    assert seen


async def test_a_clip_within_the_limit_is_sent(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []
    connector = grok(
        settings,
        answering(seen),
        preferences=Preferences(spend=SpendPreferences(max_video_usd=0.5)),
    )

    await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=tmp_path
        )
    )
    assert seen


async def test_the_mac_refuses_a_clip_over_the_limit(settings: Settings) -> None:
    """The job itself is refused, with a 422, before anything is sent."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    seen: list[httpx.Request] = []
    connector = grok(settings, answering(seen))
    registry = ConnectorRegistry([connector], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        preferences_provider=lambda: Preferences(
            spend=SpendPreferences(max_video_usd=0.05)
        ),
    )
    await runner.start()
    try:
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(video_request(video_duration_s=10))
        assert caught.value.code == "spend_limit_exceeded"
        assert caught.value.status == 422
        assert not seen
    finally:
        await runner.stop()
        conn.close()


def test_the_month_total_is_the_sum_of_the_clips_that_were_made(
    client: TestClient,
) -> None:
    """What the cloud has cost this month is what the clips cost."""

    jobs = client.app.state.jobs
    now = datetime.now(timezone.utc)
    ledger = CostLedgerRepository(client.app.state.db)
    for number, cost in enumerate((300_000_000, 400_000_000)):
        jobs.create(
            JobRecord(
                job_id=f"job-{number}",
                tool_id="animate",
                capability="t2v",
                connector_id="xai_grok",
                connector_kind=ConnectorKind.API,
                media_type=MediaType.VIDEO,
                state=JobState.COMPLETED,
                external_id=None,
                request={},
                result={"cost_in_usd_ticks": cost},
                created_at=now,
                updated_at=now,
                completed_at=now,
                error_code=None,
                error_message=None,
                parent_job_id=None,
                privacy="private",
                offbox_consent_at=now,
            )
        )
        ledger.reserve(
            job_id=f"job-{number}",
            provider="xai_grok",
            operation="t2v",
            estimated_ticks=cost,
            per_job_cap_ticks=5_000_000_000,
            provider_month_cap_ticks=50_000_000_000,
            global_month_cap_ticks=100_000_000_000,
            timezone_name="America/New_York",
        )
        ledger.reconcile(
            f"job-{number}", settled_ticks=cost, state="reconciled"
        )

    body = client.get("/api/spend").json()

    assert body["month_total_ticks"] == 700_000_000
    assert body["month_total_display"] == "0.07"
    assert body["by_connector_ticks"]["xai_grok"] == 700_000_000


# -- the refusals -------------------------------------------------------------


async def test_a_refused_key_says_so(settings: Settings, tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid api key"}})

    connector = grok(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=video_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_unauthorized"
    assert caught.value.status == 502


async def test_a_busy_service_says_so(settings: Settings, tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "slow down"}})

    connector = grok(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=video_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_busy"
    assert caught.value.status == 429


async def test_a_clip_the_service_declined_says_so(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": "content_policy_violation",
                    "message": f"the prompt {PROMPT} was refused",
                }
            },
        )

    connector = grok(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=video_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_declined"
    assert caught.value.status == 422
    assert PROMPT not in caught.value.message


async def test_a_clip_that_failed_says_so_and_never_says_the_prompt(
    settings: Settings, tmp_path: Path
) -> None:
    connector = grok(settings, answering(state="failed"))
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=video_request(), artifact_dir=tmp_path
        )
    )

    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.FAILED
    assert polled.error_code == "video_failed"
    assert polled.error_message
    assert PROMPT not in polled.error_message


# -- the whole job ------------------------------------------------------------


async def test_a_clip_job_runs_to_the_end(settings: Settings) -> None:
    """The job ends with a clip of its own, and the cost it came to."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    connector = grok(settings, answering())
    registry = ConnectorRegistry([connector], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        record = await runner.submit(video_request())
        task = runner.task_for(record.job_id)
        assert task is not None
        await task

        finished = jobs.get(record.job_id)
        assert finished is not None
        assert finished.state.value == "completed"
        assert finished.media_type is MediaType.VIDEO
        assert finished.result["cost_in_usd_ticks"] == 300_000_000
        assert finished.result["model"] == "grok-imagine-video-1.5-lite"
        stored = artifacts.list_for_job(record.job_id)
        assert len(stored) == 1
        assert stored[0].media_type is MediaType.VIDEO
        assert stored[0].mime_type == "video/mp4"
    finally:
        await runner.stop()
        conn.close()


async def test_a_running_clip_resumes_with_a_new_runner_after_restart(
    settings: Settings,
) -> None:
    """Only durable state survives: the submitting connector is gone."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    now = datetime.now(timezone.utc)
    jobs.create(
        JobRecord(
            job_id="job-restarted-video",
            tool_id="animate",
            capability="video_generation",
            connector_id="xai_grok",
            connector_kind=ConnectorKind.API,
            media_type=MediaType.VIDEO,
            state=JobState.RUNNING,
            external_id="req-before-restart",
            request=video_request().model_dump(mode="json"),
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
    )
    seen: list[httpx.Request] = []
    connector = grok(settings, answering(seen, ticks=900_000_000))
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )

    await runner.start()
    try:
        task = runner.task_for("job-restarted-video")
        assert task is not None
        await task
        finished = jobs.get("job-restarted-video")
        assert finished is not None
        assert finished.state is JobState.COMPLETED
        assert finished.external_id == "req-before-restart"
        assert finished.result == {
            "model": "grok-imagine-video-1.5-lite",
            "duration": 4,
            "resolution": "480p",
            "cost_in_usd_ticks": 900_000_000,
            "provider_cost_in_usd_ticks": 900_000_000,
            "cost_source": "provider",
            "respect_moderation": True,
        }
        stored = artifacts.list_for_job("job-restarted-video")
        assert len(stored) == 1
        assert stored[0].media_type is MediaType.VIDEO
        assert stored[0].mime_type == "video/mp4"
        assert all(request.method != "POST" for request in seen)
        assert any(
            request.url.path == "/v1/videos/req-before-restart" for request in seen
        )
    finally:
        await runner.stop()
        conn.close()


# -- the studio ---------------------------------------------------------------


def test_the_animate_tool_is_published(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()

    tools = {item["id"]: item for item in body["tools"]}
    assert "animate" in tools
    assert tools["animate"]["route"] == "#animate"
    assert tools["animate"]["capability"] == "t2v"


def test_the_tools_screen_carries_the_animate_tile() -> None:
    """The tile is on the Tools screen: the file says so."""

    root = Path(__file__).resolve().parents[2]
    tools = (root / "studio_mac" / "web" / "tools.js").read_text(encoding="utf-8")
    assert "'animate'" in tools

    animate = (root / "studio_mac" / "web" / "animate.js").read_text(encoding="utf-8")
    assert "StudioMac.screens['#animate'] = videoScreen('make');" in animate
    assert "StudioMac.screens['#edit-video'] = videoScreen('edit');" in animate
    # The mode of the clip is chosen on the screen, not worked out from
    # the media that happens to be attached.
    assert "capability: model.mode" in animate
    assert "return source ? 'i2v' : 't2v';" not in animate


def test_the_gallery_knows_a_clip_when_it_sees_one(
    client: TestClient, settings: Settings
) -> None:
    """A clip is a clip: the gallery says so, and gives it a poster."""

    jobs = client.app.state.jobs
    artifacts = client.app.state.artifacts
    now = datetime.now(timezone.utc)
    job_id = "job-clip"
    jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="animate",
            capability="video_generation",
            connector_id="xai_grok",
            connector_kind=ConnectorKind.API,
            media_type=MediaType.VIDEO,
            state=JobState.COMPLETED,
            external_id=None,
            request={},
            result={"duration": 4, "cost_usd": 0.03},
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=now,
        )
    )
    incoming = settings.artifacts_root / job_id / ".incoming-0.mp4"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(CLIP)
    artifacts.create_owned_from_temp(
        job_id=job_id,
        temp_path=incoming,
        mime_type="video/mp4",
        media_type=MediaType.VIDEO,
        ordinal=0,
    )

    body = client.get(f"/api/jobs/{job_id}").json()

    assert body["media_type"] == "video"
    artifact = body["artifacts"][0]
    assert artifact["media_type"] == "video"
    assert artifact["mime_type"] == "video/mp4"
    assert artifact["duration_ms"] == 4000
    # The small picture of a clip is its poster frame.
    assert artifact["thumbnail_url"].endswith("/poster")

    # The poster answers when this Mac can make one, and says so plainly
    # when it cannot: the tile then shows a film icon.
    poster = client.get(artifact["thumbnail_url"])
    assert poster.status_code in (200, 404)


def test_the_recipe_of_a_clip_says_what_it_cost(client: TestClient) -> None:
    jobs = client.app.state.jobs
    now = datetime.now(timezone.utc)
    jobs.create(
        JobRecord(
            job_id="job-clip",
            tool_id="animate",
            capability="video_generation",
            connector_id="xai_grok",
            connector_kind=ConnectorKind.API,
            media_type=MediaType.VIDEO,
            state=JobState.COMPLETED,
            external_id=None,
            request={
                "engine_id": "lite",
                "video_duration_s": 4,
                "video_resolution": "480p",
            },
            result={
                "model": "grok-imagine-video-1.5-lite",
                "duration": 4,
                "resolution": "480p",
                "cost_in_usd_ticks": 900_000_000,
            },
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=now,
        )
    )

    recipe = client.get("/api/jobs/job-clip/recipe").json()

    assert recipe["capability"] == "video_generation"
    assert recipe["video_model"] == "grok-imagine-video-1.5-lite"
    assert recipe["video_duration_s"] == 4
    assert recipe["video_resolution"] == "480p"
    assert recipe["video_cost_ticks"] == 900_000_000


def test_the_spend_of_this_month_is_published(client: TestClient) -> None:
    """The limit and the month's total are told to the screen."""

    body = client.get("/api/spend").json()

    assert body["provider_job_cap_ticks"]["xai_grok"] == 5_000_000_000
    assert body["provider_month_cap_ticks"]["xai_grok"] == 50_000_000_000
    assert body["global_month_cap_ticks"] == 100_000_000_000
    assert body["month_total_ticks"] == 0
    assert body["month_total_display"] == "0.00"


def test_the_spend_carries_no_catalog_of_clips(client: TestClient) -> None:
    """The old table of lengths, resolutions and prices is gone.

    The service says what it takes and what it costs: the screen asks the
    capability, and never the table this Mac used to keep.
    """

    body = client.get("/api/spend").json()

    assert "durations" not in body
    assert "resolutions" not in body
    assert "qualities" not in body


def test_the_models_of_a_clip_come_from_the_capability() -> None:
    """Grok declares a clip of one to fifteen seconds, and says what it costs."""

    definitions = {item.id: item for item in load_shipped_definitions()}
    capability = next(
        item
        for item in definitions["xai_grok"].operations
        if item.operation is Operation.T2V
    )
    models = {item.engine_id: item for item in capability.models}

    assert models["lite"].id == "grok-imagine-video-1.5-lite"
    assert list(models["lite"].durations_s) == list(range(1, 16))
    assert "1080p" not in models["lite"].resolutions
    assert "1080p" in models["standard"].resolutions
    formula = capability.cost_model
    assert formula is not None
    assert formula.ticks_per_second_by_model_resolution[
        "grok-imagine-video-1.5-lite"
    ]["480p"] == 200_000_000
    assert formula.ticks_per_second_by_model_resolution[
        "grok-imagine-video-1.5"
    ]["1080p"] == 2_500_000_000


def test_the_limit_may_be_changed(client: TestClient) -> None:
    answer = client.patch("/api/spend", json={"max_video_usd": 0.25})
    assert answer.status_code == 200
    assert answer.json()["provider_job_cap_ticks"]["xai_grok"] == 2_500_000_000
    again = client.get("/api/spend").json()
    assert again["provider_job_cap_ticks"]["xai_grok"] == 2_500_000_000


def test_venice_job_cap_default_four_dollars_and_editable(
    client: TestClient,
) -> None:
    before = client.get("/api/spend").json()
    assert before["provider_job_cap_ticks"]["venice"] == 40_000_000_000
    assert before["provider_job_cap_display"]["venice"] == "4.00"

    caps = dict(before["provider_job_cap_ticks"])
    caps["venice"] = 25_000_000_000
    changed = client.patch(
        "/api/spend", json={"provider_job_cap_ticks": caps}
    )
    assert changed.status_code == 200
    assert changed.json()["provider_job_cap_ticks"]["venice"] == 25_000_000_000
    assert client.get("/api/spend").json()["provider_job_cap_display"]["venice"] == "2.50"

    settings_source = (
        Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "settings.js"
    ).read_text(encoding="utf-8")
    assert "function paidEnabledProviders()" in settings_source
    assert "function pricedProviders()" in settings_source
    assert "service.enabled === true" in settings_source
    assert "Most per video — " in settings_source
    assert "Most per month — " in settings_source


def test_animate_words_only_submits_t2v_without_picture() -> None:
    source = (
        Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "animate.js"
    ).read_text(encoding="utf-8")
    # The mode of a clip from words is chosen on the screen.
    assert "{id: 't2v', label: 'From words'" in source
    assert "capability: model.mode" in source
    assert "inputs: jobInputs()" in source
    assert "references: references" not in source
    # The words are needed when the declared operation requires them.
    assert (
        "if (promptRequired() && !hasPick() &&" in source
    )
    assert (
        "!String(model.prompt || '').trim()) return false;" in source
    )


def test_animate_picture_submits_typed_i2v_start_frame() -> None:
    source = (
        Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "animate.js"
    ).read_text(encoding="utf-8")
    assert "{id: 'i2v', label: 'From picture'" in source
    # Every pick is sent with its role, its source and its place.
    assert "role: slot.role" in source
    assert "source: item.source" in source
    assert "input.ordinal = Number(item.ordinal || 0);" in source
    assert "source: 'job_artifact'" in source
    assert "source: 'library_asset'" in source
    assert "source: 'video_library'" in source
    assert "source: 'upload'" in source


def test_animate_reads_per_engine_defaults_when_the_engine_changes() -> None:
    source = (Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "animate.js").read_text(encoding="utf-8")
    assert "saved.per_engine" in source
    assert "function applyEngineDefaults()" in source
    assert "applyEngineDefaults();" in source


def test_a_clip_input_is_not_shown_as_an_empty_picture(client: TestClient) -> None:
    """A clip is listed with its poster among the inputs, never as a picture."""

    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(
        JobRecord(
            job_id="job-edit", tool_id="animate", capability="replace",
            connector_id="venice", connector_kind=ConnectorKind.API,
            media_type=MediaType.VIDEO, state=JobState.FAILED, external_id=None,
            request={"inputs": [
                {"role": "source_video", "source": "job_artifact", "id": "job-clip"},
                {"role": "reference_image", "source": "job_artifact", "id": "job-pic"},
            ]},
            result=None, created_at=now, updated_at=now, completed_at=None,
            error_code="connector_unavailable", error_message=None,
            parent_job_id=None, privacy="private", offbox_consent_at=None,
        )
    )

    recipe = client.get("/api/jobs/job-edit/recipe").json()

    assert [item["id"] for item in recipe["references"]] == ["job-pic"]
