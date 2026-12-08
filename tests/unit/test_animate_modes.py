"""Slice 4: the simple Animate modes.

The slots of the clip come from the declaration of the service that was
chosen, the modes come from the services of this Mac, the cost of a clip
never goes under the least a service bills, and the words of this studio
reach the operator while the words of a provider never do.

Every call is mocked at the HTTP layer: no test of this file ever
reaches the network.
"""

from __future__ import annotations

import json
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.config import Settings
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInput,
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    MediaType,
    Operation,
    PrivacyClass,
)
from studio_mac.providers import load_shipped_definitions
from studio_mac.providers.schema import ProviderDefinition
from studio_mac.registry import (
    CapabilitySpec,
    ConnectorRegistry,
    ConnectorSpec,
    CostFormula,
    EngineSpec,
    InputSlot,
    ModelSpec,
    public_capability,
)
from studio_mac.repositories import ArtifactsRepository, JobRecord, JobsRepository
from studio_mac.runner import JobRunner

ROOT = Path(__file__).resolve().parents[2]


def web_source(name: str) -> str:
    """The source of one file of the browser."""

    return (ROOT / "studio_mac" / "web" / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# the helpers
# --------------------------------------------------------------------------


def provider_document(**operation_changes: Any) -> dict[str, Any]:
    """A provider that takes a picture, a clip and a sound."""

    operation: dict[str, Any] = {
        "operation": "first_last",
        "media_type": "video",
        "submission_mode": "async",
        "models": [
            {
                "id": "fixture-1",
                "engine_id": "standard",
                "label": "Standard",
                "durations_s": [1, 2],
                "resolutions": ["480p"],
            }
        ],
        "inputs": [
            {
                "role": "start_frame",
                "required": True,
                "max_count": 1,
                "normalize_image": "png",
            },
            {
                "role": "end_frame",
                "required": True,
                "max_count": 1,
                "normalize_image": "png",
            },
            {"role": "source_video", "required": False, "max_count": 2},
            {"role": "audio", "required": False, "max_count": 1},
        ],
        "submit_method": "POST",
        "submit_path": "/videos",
        "request_template": {"model": "{model}", "prompt": "{prompt}"},
        "request_id_selector": "request_id",
        "poll": {
            "method": "GET",
            "path": "/videos",
            "append_request_id": True,
            "body_template": None,
            "status_selector": "status",
            "status_map": {"pending": "running", "done": "completed"},
            "default_failure_code": "video_failed",
            "retry_after_s": 5,
            "max_elapsed_s": 600,
            "cancel_method": None,
            "cancel_path": None,
        },
        "result_selectors": {},
        "download_url_selector": "video.url",
        "download_policy": {
            "allowed_hosts": ["vidgen.x.ai"],
            "max_bytes": 1048576,
            "media_types": ["video/*"],
        },
    }
    operation.update(operation_changes)
    return {
        "schema_version": 1,
        "id": "fixture",
        "display_name": "Fixture",
        "base_url": "https://fixture.example.com/v1",
        "key_account": "FIXTURE_KEY",
        "auth_header": "Authorization",
        "auth_prefix": "Bearer ",
        "operations": [operation],
    }


def declarative_connector(definition: ProviderDefinition) -> DeclarativeHttpConnector:
    """A connector that is described by a definition and not by code."""

    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    )
    return DeclarativeHttpConnector(
        definition=definition, client=client, api_key="a-key", custom=False
    )


class RefusingConnector:
    """A service that refuses a job with a message of its own."""

    def __init__(self, spec: ConnectorSpec, error: StudioMacError) -> None:
        self.spec = spec
        self.error = error

    async def submit(self, context: SubmitContext) -> SubmitResult:
        raise self.error

    async def poll(self, external_id: str) -> PollResult:
        return PollResult(state=JobState.FAILED, error_code="internal_error")

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        return FetchResult(files=(), mime_types=(), result={})


def video_spec(
    connector_id: str = "floor_service",
    *,
    min_billable_ticks: int = 0,
    rate: int = 200_000_000,
    with_picture: bool = False,
) -> ConnectorSpec:
    """A video service that says what a clip costs."""

    models = (
        ModelSpec(
            id="fixture-1",
            engine_id="standard",
            durations_s=(1, 2, 3, 4, 5),
            resolutions=("480p",),
        ),
    )
    formula = CostFormula(
        ticks_per_second_by_model_resolution={"fixture-1": {"480p": int(rate)}},
        min_billable_ticks=int(min_billable_ticks),
    )
    capabilities = [
        CapabilitySpec(
            id="t2v",
            media_type=MediaType.VIDEO,
            min_refs=0,
            max_refs=0,
            engines=(
                EngineSpec(
                    id="standard",
                    label="Standard",
                    capabilities=frozenset({"t2v"}),
                    sizes=(),
                ),
            ),
            operation=Operation.T2V,
            models=models,
            cost_formula=formula,
        )
    ]
    if with_picture:
        capabilities.append(
            CapabilitySpec(
                id="i2v",
                media_type=MediaType.VIDEO,
                min_refs=1,
                max_refs=1,
                engines=(
                    EngineSpec(
                        id="standard",
                        label="Standard",
                        capabilities=frozenset({"i2v"}),
                        sizes=(),
                        min_refs=1,
                        max_refs=1,
                    ),
                ),
                operation=Operation.I2V,
                required_roles=frozenset({JobInputRole.START_FRAME}),
                models=models,
                cost_formula=formula,
            )
        )
    return ConnectorSpec(
        id=connector_id,
        label="Fixture video",
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=tuple(capabilities),
        configured=True,
        enabled=True,
        key_present=True,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="Paid provider",
        latency_hint=None,
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


def make_runner(
    settings: Settings, connector: Any
) -> tuple[JobRunner, JobsRepository, ArtifactsRepository, Any]:
    """A runner over a temporary database, with one service in it."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    registry = ConnectorRegistry([connector], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
    )
    return runner, jobs, artifacts, conn


def png_bytes(width: int = 2, height: int = 2) -> bytes:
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


def picture_job(
    jobs: JobsRepository, artifacts: ArtifactsRepository, settings: Settings
) -> str:
    """A finished job with one picture, the way the gallery holds it."""

    job_id = "job-parent"
    incoming = settings.artifacts_root / job_id / ".incoming-0.png"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(png_bytes())
    now = datetime.now(timezone.utc)
    jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="quick",
            capability="t2i",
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
            offbox_consent_at=now,
        )
    )
    artifacts.create_owned_from_temp(
        job_id=job_id,
        temp_path=incoming,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
        ordinal=0,
    )
    return job_id


# --------------------------------------------------------------------------
# the declared slots
# --------------------------------------------------------------------------


def test_public_capability_preserves_declared_input_slots() -> None:
    """Every declared input is published, in the order it was declared."""

    definition = ProviderDefinition.model_validate(provider_document())
    connector = declarative_connector(definition)

    capability = connector.spec.capabilities[0]
    public = public_capability(capability)

    assert [slot.role for slot in public.inputs] == [
        "start_frame",
        "end_frame",
        "source_video",
        "audio",
    ]
    assert [slot.media_kind for slot in public.inputs] == [
        "picture",
        "picture",
        "video",
        "sound",
    ]
    assert [slot.required for slot in public.inputs] == [True, True, False, False]
    assert [slot.max_count for slot in public.inputs] == [1, 1, 2, 1]
    # The old fields are still there: nothing that read them is broken.
    assert public.required_roles == ["end_frame", "start_frame"]
    assert public.optional_roles == ["audio", "source_video"]


def test_the_capability_of_a_service_carries_its_own_slots() -> None:
    """The slots of the registry are the ones the declaration names."""

    definition = ProviderDefinition.model_validate(provider_document())
    connector = declarative_connector(definition)

    capability = connector.spec.capabilities[0]

    assert capability.input_slots == (
        InputSlot(role=JobInputRole.START_FRAME, required=True, max_count=1),
        InputSlot(role=JobInputRole.END_FRAME, required=True, max_count=1),
        InputSlot(role=JobInputRole.SOURCE_VIDEO, required=False, max_count=2),
        InputSlot(role=JobInputRole.AUDIO, required=False, max_count=1),
    )


# --------------------------------------------------------------------------
# the screen
# --------------------------------------------------------------------------


def test_animate_slots_follow_declared_picture_video_and_sound_inputs() -> None:
    """The slots of the clip are the ones the service declares."""

    source = web_source("animate.js")

    # The slots come from the declaration of the chosen service.
    assert "capability.inputs" in source
    assert "slot.media_kind" in source
    assert "slot.max_count" in source
    assert "slot.required" in source

    # A picture comes from the gallery, the library or an upload.
    assert "ui.pickJob({title: 'Choose a picture to animate'})" in source
    assert "ui.pickAssets('', {title: 'Choose from the library'" in source
    assert "'image/*'" in source
    # A clip comes from the gallery, the Videos library or an upload.
    assert "mediaType: 'video'" in source
    assert "video = await ui.pickVideo({" in source
    assert "maxSeconds: maxSeconds" in source
    assert "'/api/videos?name='" in source
    # A sound is uploaded: it has no gallery and no library of its own.
    assert "'audio/*'" in source
    assert "'/api/jobs/input'" in source
    assert "source: 'upload'" in source

    # Every pick of every slot is sent with its role, source and source
    # artifact place. Library rows need no artifact selector.
    assert "role: slot.role" in source
    assert "source: item.source" in source
    assert "input.ordinal = Number(item.ordinal || 0);" in source


def test_animate_hides_mode_without_declaring_provider() -> None:
    """A mode is shown when a service of this Mac does it."""

    source = web_source("animate.js")

    # The five modes of the plan, in the words the operator reads.
    for operation, label in (
        ("t2v", "From words"),
        ("i2v", "From picture"),
        ("first_last", "First + last"),
        ("extend", "Extend"),
    ):
        assert "{id: '%s', label: '%s'" % (operation, label) in source

    # The modes that are shown are the ones an enabled service publishes.
    assert "connector.enabled === true" in source
    assert "Boolean(state.capability(connector.id, mode.id))" in source
    # A mode that no service does any more is not kept.
    assert "return found || modes[0] || null;" in source


def test_animate_notes_clip_longer_than_max_seconds() -> None:
    source = web_source("animate.js")
    assert "slot.max_seconds" in source
    assert "declared.source_duration_max_s" in source
    assert "This clip is " in source
    assert "Save it to Videos to trim it." in source
    assert "intent: 'trim-video', videoId: item.id" in source
    assert "duration_ms: artifact.duration_ms" in source
    assert "duration_ms: video.duration_ms" in source
def test_cloud_clip_edits_use_declared_duration_limits() -> None:
    definitions = {item.id: item for item in load_shipped_definitions()}
    xai = definitions["xai_grok"]
    for operation, maximum in ((Operation.EXTEND, 15), (Operation.RESTYLE, 8.7)):
        declared = next(item for item in xai.operations if item.operation is operation)
        assert declared.inputs[0].max_seconds == maximum

    venice = definitions["venice"]
    motion = next(
        item for item in venice.operations if item.operation is Operation.MOTION_REF
    )
    assert next(
        item for item in motion.inputs if item.role is JobInputRole.MOTION_VIDEO
    ).max_seconds == 15
    replace = next(
        item for item in venice.operations if item.operation is Operation.REPLACE
    )
    assert next(
        item for item in replace.inputs if item.role is JobInputRole.SOURCE_VIDEO
    ).max_seconds == 15
    seedance = [item for item in replace.models if item.id.startswith("seedance-2-5")]
    assert seedance and {item.source_duration_max_s for item in seedance} == {30.0}


def test_animate_run_on_is_filtered_by_selected_mode() -> None:
    """The services of the gear are the ones that do the mode of the clip."""

    from tests.unit.test_now_screens_regressions import run_video_node

    run_video_node("#animate", r"""
        BOOTSTRAP.connectors.push({
          id: 'pictures', label: 'Pictures', kind: 'cloud', state: 'active',
          enabled: true, configured: true, capabilities: [capability('i2v', false)]
        });
        BOOTSTRAP.connectors.push({
          id: 'browser', label: 'Browser', kind: 'browser', state: 'active',
          enabled: true, configured: true, capabilities: [capability('t2v', true)]
        });
        /* The picture the operator puts in a box of Create. The harness has
           no browser Image: the size of a picked picture is not needed here. */
        context.Image = class {};
        window.StudioMac.ui.pickJob = async () => ({
          job_id: 'job-a', media_type: 'image', private: false,
          artifacts: [{artifact_id: 'source-a', media_type: 'image', url: '/p/job-a.png'}]
        });
        const screen = mountScreen(); await flush();
        await screen.controller.setMode('t2v'); await flush();
        /* Words alone: the clip is made from words, and this Mac is the
           service that does that. */
        assert.equal(screen.controller.readState().mode, 't2v');
        assert.deepEqual(Array.from(screen.controller.readState().controls.service.choices,
          choice => choice.id), ['local']);
        /* A start frame in its box: the clip is made from a picture, and the
           services that do that mode are the ones on offer. The box is one
           tap target: the tap opens the sheet that says where the picture
           comes from, and the row is in the sheet, not in the screen. */
        const box = screen.root.querySelector('[data-testid="animate-slot-start_frame-open"]');
        assert.ok(box, 'the start frame box is not a tap target');
        box.click();
        await flush();
        const sheet = document.getElementById('overlay-root');
        const gallery = sheet.querySelector('[data-testid="animate-slot-start_frame-gallery"]');
        assert.ok(gallery, 'the sheet of the start frame has no Gallery row');
        gallery.click();
        await flush();
        assert.equal(screen.controller.readState().mode, 'i2v');
        assert.deepEqual(Array.from(screen.controller.readState().controls.service.choices,
          choice => choice.id), ['pictures']);
    """)


def test_refs_mode_and_motion_mode_chips_follow_declarations() -> None:
    source = web_source("animate.js")
    assert "Boolean(state.capability(connector.id, mode.id))" in source

    definitions = {item.id: item for item in load_shipped_definitions()}
    assert any(op.operation is Operation.REFS for op in definitions["xai_grok"].operations)
    assert any(
        op.operation is Operation.MOTION_REF
        for op in definitions["venice"].operations
    )


def test_replace_mode_venice_only() -> None:
    source = web_source("animate.js")
    assert (
        "Name them like: Replace the person in <Video 1> with the person in <Image 1>."
        in source
    )

    definitions = {item.id: item for item in load_shipped_definitions()}
    providers = {
        provider_id
        for provider_id, definition in definitions.items()
        if any(op.operation is Operation.REPLACE for op in definition.operations)
    }
    assert providers == {"venice"}


def test_animate_estimates_manifest_provider_from_public_cost_formula() -> None:
    """A service outside the xAI table still shows its declared estimate."""

    source = web_source("animate.js")

    assert "formula.ticks_per_second_by_model_resolution" in source
    assert "byModel[declared.id]" in source
    assert "Math.max(rate * model.duration, minBillableTicks())" in source
    assert "return 'About $'" in source


def test_job_detail_shows_made_from_parent() -> None:
    """The details of a job say which job it was made from."""

    source = web_source("job-detail.js")

    assert "parent_job_id" in source
    assert "'Made from'" in source
    assert "job-detail-made-from" in source


# --------------------------------------------------------------------------
# the sound that rides a job
# --------------------------------------------------------------------------


def test_audio_job_input_upload_accepts_only_capped_audio(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sound is taken, a picture is not, and a big file is refused."""

    monkeypatch.setattr("studio_mac.api.jobs.MAX_UPLOAD_BYTES", 64)

    sound = client.post(
        "/api/jobs/input",
        content=b"RIFF\x00\x00\x00\x00WAVEfmt ",
        headers={"Content-Type": "audio/wav"},
    )
    assert sound.status_code == 201
    body = sound.json()
    assert body["job_id"]

    # The file is kept, and it may be found again.
    answer = client.get(f"/api/jobs/{body['job_id']}")
    assert answer.status_code == 200
    artifact = answer.json()["artifacts"][0]
    assert artifact["mime_type"] == "audio/wav"

    # The holder of a file is not a picture of the gallery.
    gallery = client.get("/api/jobs?view=pictures&limit=50")
    assert body["job_id"] not in {item["job_id"] for item in gallery.json()["items"]}

    # A picture is not an input of this kind.
    picture = client.post(
        "/api/jobs/input",
        content=b"\x89PNG\r\n\x1a\n",
        headers={"Content-Type": "image/png"},
    )
    assert picture.status_code == 415
    unknown = client.post(
        "/api/jobs/input",
        content=b"not labelled as sound",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert unknown.status_code == 415

    # An empty file is refused.
    empty = client.post(
        "/api/jobs/input",
        content=b"",
        headers={"Content-Type": "audio/wav"},
    )
    assert empty.status_code == 400

    # A file over the cap is refused before it is kept.
    big = client.post(
        "/api/jobs/input",
        content=b"x" * 65,
        headers={"Content-Type": "audio/mpeg"},
    )
    assert big.status_code == 413


def test_sound_file_type_and_size_refused_plainly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("studio_mac.api.jobs.INPUT_MAX_BYTES", 8)
    monkeypatch.setattr("studio_mac.api.jobs.MAX_UPLOAD_BYTES", 4)

    wrong_type = client.post(
        "/api/jobs/input",
        content=b"not an mp3",
        headers={"Content-Type": "audio/ogg"},
    )
    assert wrong_type.status_code == 415
    assert wrong_type.json()["message"] == (
        "That sound type is not supported. "
        "Use a WAV, an MP3, an M4A or a FLAC file."
    )

    too_large = client.post(
        "/api/jobs/input",
        content=b"x" * 9,
        headers={"Content-Type": "audio/mpeg"},
    )
    assert too_large.status_code == 413
    assert too_large.json()["message"] == (
        "That sound file is too large. It may be 15 MB at most."
    )


# --------------------------------------------------------------------------
# the manifest that waits
# --------------------------------------------------------------------------


def test_xai_declares_the_live_tested_video_modes() -> None:
    """The Grok video modes: five live-tested, and the reference one."""

    loaded = load_shipped_definitions()
    loaded_xai = next(item for item in loaded if item.id == "xai_grok")
    assert [item.operation.value for item in loaded_xai.operations] == [
        "t2v",
        "i2v",
        "first_last",
        "extend",
        "restyle",
        "refs",
    ]


async def test_public_studio_error_message_is_stored(settings: Settings) -> None:
    """The words of this studio reach the operator as they are."""

    spec = video_spec()
    error = StudioMacError(
        "invalid_request",
        "That model does not support that clip length.",
        status=422,
        field="video_duration_s",
        public=True,
    )
    runner, jobs, _artifacts, _conn = make_runner(settings, RefusingConnector(spec, error))

    await runner.start()
    try:
        record = await runner.submit(
            JobSubmitRequest(
                tool_id="animate",
                connector_id=spec.id,
                capability="t2v",
                prompt="her hair lifts in the wind",
                engine_id="standard",
                video_duration_s=4,
                video_resolution="480p",
                offbox_consent=True,
            )
        )
        task = runner.task_for(record.job_id)
        assert task is not None
        await task
        finished = jobs.get(record.job_id)
        assert finished is not None
        assert finished.state is JobState.FAILED
        assert finished.error_code == "invalid_request"
        assert finished.error_message == "That model does not support that clip length."
    finally:
        await runner.stop()


async def test_provider_error_text_is_never_stored(settings: Settings) -> None:
    """The words of a provider never reach the row of a job."""

    spec = video_spec()
    secret = "the prompt about the red bicycle was refused"
    error = StudioMacError("connector_declined", secret, status=422)
    runner, jobs, _artifacts, _conn = make_runner(settings, RefusingConnector(spec, error))

    await runner.start()
    try:
        record = await runner.submit(
            JobSubmitRequest(
                tool_id="animate",
                connector_id=spec.id,
                capability="t2v",
                prompt="her hair lifts in the wind",
                engine_id="standard",
                video_duration_s=4,
                video_resolution="480p",
                offbox_consent=True,
            )
        )
        task = runner.task_for(record.job_id)
        assert task is not None
        await task
        finished = jobs.get(record.job_id)
        assert finished is not None
        assert finished.state is JobState.FAILED
        assert finished.error_code == "connector_declined"
        assert secret not in (finished.error_message or "")
        assert finished.error_message == "That service declined to make this picture."
    finally:
        await runner.stop()


# --------------------------------------------------------------------------
# the money
# --------------------------------------------------------------------------


def test_cost_estimate_honors_min_billable_ticks(settings: Settings) -> None:
    """A clip is never cheaper than the least the service bills."""

    spec = video_spec(min_billable_ticks=300_000_000)
    runner, _jobs, _artifacts, _conn = make_runner(
        settings, RefusingConnector(spec, _refusal())
    )

    request = JobSubmitRequest(
        tool_id="animate",
        connector_id=spec.id,
        capability="t2v",
        prompt="her hair lifts in the wind",
        engine_id="standard",
        video_duration_s=1,
        video_resolution="480p",
    )

    # One second at the rate of the service is less than the least it
    # bills: the least is what is taken.
    assert runner._estimate_ticks(spec, request) == 300_000_000

    # A longer clip is priced by its own length.
    longer = request.model_copy(update={"video_duration_s": 4})
    assert runner._estimate_ticks(spec, longer) == 800_000_000


def _refusal() -> StudioMacError:
    return StudioMacError("internal_error", "the provider said no")


# --------------------------------------------------------------------------
# the parent of a job
# --------------------------------------------------------------------------


async def test_source_job_input_sets_parent_lineage(settings: Settings) -> None:
    """A clip made from another job keeps that job as its parent."""

    spec = video_spec(with_picture=True)
    runner, jobs, artifacts, conn = make_runner(
        settings, RefusingConnector(spec, _refusal())
    )
    parent = picture_job(jobs, artifacts, settings)

    await runner.start()
    try:
        record = await runner.submit(
            JobSubmitRequest(
                tool_id="animate",
                connector_id=spec.id,
                capability="i2v",
                prompt="her hair lifts in the wind",
                engine_id="standard",
                video_duration_s=4,
                video_resolution="480p",
                offbox_consent=True,
                inputs=[
                    JobInput(
                        role=JobInputRole.START_FRAME,
                        source=JobInputSource.JOB_ARTIFACT,
                        id=parent,
                    )
                ],
            )
        )
        assert record.parent_job_id == parent
        stored = jobs.get(record.job_id)
        assert stored is not None
        assert stored.parent_job_id == parent
    finally:
        await runner.stop()
        conn.close()


def test_a_library_picture_claims_no_parent(settings: Settings) -> None:
    """A picture of the library is not a job, and it claims nothing."""

    spec = video_spec(with_picture=True)
    runner, _jobs, _artifacts, _conn = make_runner(
        settings, RefusingConnector(spec, _refusal())
    )

    request = JobSubmitRequest(
        tool_id="animate",
        connector_id=spec.id,
        capability="i2v",
        prompt="her hair lifts in the wind",
        engine_id="standard",
        inputs=[
            JobInput(
                role=JobInputRole.START_FRAME,
                source=JobInputSource.LIBRARY_ASSET,
                id="a-library-picture",
            )
        ],
    )

    assert runner._normalized(request).parent_job_id is None


def test_change_modes_are_chosen_by_flavor() -> None:
    """A change of a clip shows one chip per service and way of doing it."""

    source = web_source("animate.js")
    assert "return String(engine.flavor || engine.label || engine.id);" in source
    assert "const id = connector.id + '|' + flavor;" in source
    assert "'animate-flavor', pickFlavor" in source
    assert "title: 'Flavor'," in source
    # A flavor with one model in it has no model row.
    assert "if (!flavorId || shown.length > 1) groups.push({" in source

    definitions = {item.id: item for item in load_shipped_definitions()}
    venice = definitions["venice"]
    replace = next(op for op in venice.operations if op.operation is Operation.REPLACE)
    assert {model.flavor for model in replace.models} == {"Recast", "Seedance"}
    motion = next(op for op in venice.operations if op.operation is Operation.MOTION_REF)
    assert {model.flavor for model in motion.models} == {"Kling"}
    restyle = next(
        op for op in definitions["xai_grok"].operations if op.operation is Operation.RESTYLE
    )
    assert {model.flavor for model in restyle.models} == {"Grok edit"}
