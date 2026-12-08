"""Acceptance coverage for typed video inputs and capability roles."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
from typing import Any, Mapping
import zlib

import httpx
import pytest

from studio_mac.config import Settings
from studio_mac.connectors.base import FetchResult, PollResult, SubmitContext, SubmitResult
from studio_mac.connectors.xai_grok import XaiGrokConnector
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    AssetKind,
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
    ReferenceInput,
)
from studio_mac.registry import CapabilitySpec, ConnectorRegistry, ConnectorSpec, EngineSpec
from studio_mac.repositories import ArtifactsRepository, AssetsRepository, JobsRepository
from studio_mac.runner import JobRunner


def png_bytes() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"\x00\x0c\x22\x38"
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    )


class RecordingConnector:
    def __init__(self, capabilities: tuple[CapabilitySpec, ...]) -> None:
        self.contexts: list[SubmitContext] = []
        self.spec = ConnectorSpec(
            id="recording",
            label="Recording",
            kind=ConnectorKind.API,
            privacy_class=PrivacyClass.OFFBOX_MEDIA,
            capabilities=capabilities,
            configured=True,
            enabled=True,
            key_present=True,
            concurrency=1,
            poll_timeout_s=5.0,
            cost_hint=None,
            latency_hint=None,
            health=ConnectorState.ACTIVE,
        )

    async def submit(self, context: SubmitContext) -> SubmitResult:
        self.contexts.append(context)
        return SubmitResult(external_id="provider-1", provider_request_id="provider-1")

    async def poll(self, external_id: str) -> PollResult:
        return PollResult(state=JobState.COMPLETED, usage_cost_ticks=0)

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        path = destination / ".incoming-0.png"
        path.write_bytes(png_bytes())
        return FetchResult(files=(path,), mime_types=("image/png",), result={})

    async def cancel(self, external_id: str) -> None:
        return None


def _engine(capability: str, *, minimum: int, maximum: int) -> EngineSpec:
    return EngineSpec(
        id="default",
        label="Default",
        capabilities=frozenset({capability}),
        sizes=(),
        min_refs=minimum,
        max_refs=maximum,
    )


def _capability(
    operation: Operation,
    *,
    media_type: MediaType,
    required: frozenset[JobInputRole] = frozenset(),
    optional: frozenset[JobInputRole] = frozenset(),
    max_images: int = 0,
    max_videos: int = 0,
) -> CapabilitySpec:
    count = max(max_images, max_videos)
    return CapabilitySpec(
        id=operation.value,
        media_type=media_type,
        min_refs=len(required),
        max_refs=count,
        engines=(_engine(operation.value, minimum=len(required), maximum=count),),
        operation=operation,
        required_roles=required,
        optional_roles=optional,
        max_reference_images=max_images,
        max_reference_videos=max_videos,
    )


def _runner(settings: Settings, connector: RecordingConnector) -> tuple[JobRunner, Any]:
    conn = connect(settings)
    migrate(conn)
    return (
        JobRunner(
            settings=settings,
            registry=ConnectorRegistry([connector], settings=settings),
            jobs=JobsRepository(conn),
            artifacts=ArtifactsRepository(conn, artifacts_root=settings.artifacts_root),
        ),
        conn,
    )


def test_each_input_role_stages_expected_media_and_role_name(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connector = RecordingConnector((_capability(Operation.T2V, media_type=MediaType.VIDEO),))
    runner, conn = _runner(settings, connector)
    try:
        roles = list(JobInputRole)
        media = {
            JobInputRole.START_FRAME: "image",
            JobInputRole.END_FRAME: "image",
            JobInputRole.REFERENCE_IMAGE: "image",
            JobInputRole.REFERENCE_IMAGES: "image",
            JobInputRole.SOURCE_VIDEO: "video",
            JobInputRole.MOTION_VIDEO: "video",
            JobInputRole.AUDIO: "audio",
        }
        suffix = {"image": ".png", "video": ".mp4", "audio": ".wav"}
        paths: dict[str, Path] = {}
        for role in roles:
            path = tmp_path / f"source-{role.value}{suffix[media[role]]}"
            path.write_bytes(role.value.encode("utf-8"))
            paths[role.value] = path

        def resolve(item: JobInput) -> tuple[Path, str]:
            return paths[item.role.value], media[item.role]

        monkeypatch.setattr(runner, "_resolve_one", resolve)
        request = JobSubmitRequest(
            tool_id="typed",
            connector_id="recording",
            capability="t2v",
            engine_id="default",
            inputs=[
                JobInput(
                    role=role,
                    source=JobInputSource.LIBRARY_ASSET,
                    id=role.value,
                )
                for role in roles
            ],
        )
        staged = runner._stage_inputs(tmp_path / "staged", request)
        assert [item.role for item in staged] == roles
        assert [item.media_type for item in staged] == [media[role] for role in roles]
        assert [item.path.name for item in staged] == [
            f"{role.value}-001{suffix[media[role]]}" for role in roles
        ]
        assert all(len(item.sha256) == 64 for item in staged)
    finally:
        conn.close()


def test_a_join_may_take_the_same_clip_twice(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A join of a clip with itself is a join, and it is allowed."""

    connector = RecordingConnector(
        (_capability(Operation.JOIN, media_type=MediaType.VIDEO),)
    )
    runner, conn = _runner(settings, connector)
    try:
        clip = tmp_path / "one.mp4"
        clip.write_bytes(b"one")
        monkeypatch.setattr(runner, "_resolve_one", lambda _item: (clip, "video"))
        request = JobSubmitRequest(
            tool_id="animate",
            connector_id="recording",
            capability="join",
            engine_id="default",
            inputs=[
                JobInput(
                    role=JobInputRole.SOURCE_VIDEO,
                    source=JobInputSource.LIBRARY_ASSET,
                    id="one",
                ),
                JobInput(
                    role=JobInputRole.SOURCE_VIDEO,
                    source=JobInputSource.LIBRARY_ASSET,
                    id="one",
                ),
            ],
        )
        staged = runner._input_views(request)
        assert [item.ordinal for item in staged] == [1, 2]
        assert [item.source_id for item in staged] == ["one", "one"]
    finally:
        conn.close()


def test_any_other_operation_still_refuses_the_same_input_twice(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same picture twice is still a mistake everywhere but a join."""

    connector = RecordingConnector(
        (_capability(Operation.T2V, media_type=MediaType.VIDEO),)
    )
    runner, conn = _runner(settings, connector)
    try:
        clip = tmp_path / "one.mp4"
        clip.write_bytes(b"one")
        monkeypatch.setattr(runner, "_resolve_one", lambda _item: (clip, "video"))
        request = JobSubmitRequest(
            tool_id="animate",
            connector_id="recording",
            capability="t2v",
            engine_id="default",
            inputs=[
                JobInput(
                    role=JobInputRole.SOURCE_VIDEO,
                    source=JobInputSource.LIBRARY_ASSET,
                    id="one",
                ),
                JobInput(
                    role=JobInputRole.SOURCE_VIDEO,
                    source=JobInputSource.LIBRARY_ASSET,
                    id="one",
                ),
            ],
        )
        with pytest.raises(StudioMacError) as caught:
            runner._input_views(request)
        assert caught.value.status == 422
        assert caught.value.message == "source_video is named twice."
    finally:
        conn.close()


async def test_role_or_media_mismatch_is_422_before_submit(settings: Settings) -> None:
    connector = RecordingConnector((_capability(Operation.T2V, media_type=MediaType.VIDEO),))
    runner, conn = _runner(settings, connector)
    try:
        request = JobSubmitRequest(
            tool_id="animate",
            connector_id="recording",
            capability="t2v",
            engine_id="default",
            offbox_consent=True,
            inputs=[
                JobInput(
                    role=JobInputRole.START_FRAME,
                    source=JobInputSource.JOB_ARTIFACT,
                    id="unused",
                )
            ],
        )
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(request)
        assert caught.value.status == 422
        assert caught.value.field == "inputs"
        assert caught.value.message == "t2v does not accept start_frame."
        assert connector.contexts == []
    finally:
        conn.close()


def test_registry_eligibility_uses_operation_and_actual_roles(settings: Settings) -> None:
    t2v = RecordingConnector((_capability(Operation.T2V, media_type=MediaType.VIDEO),))
    i2v_capability = _capability(
        Operation.I2V,
        media_type=MediaType.VIDEO,
        required=frozenset({JobInputRole.START_FRAME}),
        max_images=1,
    )
    i2v = RecordingConnector((i2v_capability,))
    i2v.spec = replace(i2v.spec, id="i2v-only")
    registry = ConnectorRegistry([t2v, i2v], settings=settings)
    assert [item.id for item in registry.eligible(
        operation="t2v", input_roles=(), media_type=MediaType.VIDEO
    )] == ["recording"]
    assert [item.id for item in registry.eligible(
        operation="i2v", input_roles=("start_frame",), media_type=MediaType.VIDEO
    )] == ["i2v-only"]
    assert registry.eligible(
        operation="i2v", input_roles=(), media_type=MediaType.VIDEO
    ) == ()


async def test_legacy_references_normalize_and_still_run(settings: Settings) -> None:
    capability = _capability(
        Operation.EDIT,
        media_type=MediaType.IMAGE,
        required=frozenset({JobInputRole.REFERENCE_IMAGE}),
        optional=frozenset({JobInputRole.REFERENCE_IMAGES}),
        max_images=3,
    )
    connector = RecordingConnector((capability,))
    conn = connect(settings)
    migrate(conn)
    assets = AssetsRepository(conn, assets_root=settings.assets_root)
    asset = assets.create_from_bytes(
        kind=AssetKind.CHARACTER,
        display_name="Legacy",
        content=png_bytes(),
        mime_type="image/png",
    )
    jobs = JobsRepository(conn)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=ArtifactsRepository(conn, artifacts_root=settings.artifacts_root),
        assets=assets,
    )
    try:
        record = await runner.submit(
            JobSubmitRequest(
                tool_id="quick",
                connector_id="recording",
                capability="image_generation",
                engine_id="default",
                references=[ReferenceInput(asset_id=asset.asset_id)],
                offbox_consent=True,
            )
        )
        task = runner.task_for(record.job_id)
        assert task is not None
        await task
        stored = jobs.get(record.job_id)
        assert stored is not None and stored.state is JobState.COMPLETED
        assert stored.capability == "edit"
        assert stored.request["references"] == []
        assert stored.request["inputs"][0]["role"] == "reference_image"
        assert connector.contexts[0].inputs[0].path.name == "reference_image-001.png"
    finally:
        await runner.stop()
        conn.close()


async def test_xai_code_connector_declares_only_picture_operations(settings: Settings) -> None:
    connector = XaiGrokConnector(
        settings=settings,
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda _request: httpx.Response(500))),
        api_key="test-key",
        enabled=True,
    )
    try:
        assert [item.id for item in connector.spec.capabilities] == ["t2i", "edit"]
    finally:
        await connector._client.aclose()


def test_a_restarted_job_uses_its_own_copy_when_the_original_is_gone(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connector = RecordingConnector((_capability(Operation.T2V, media_type=MediaType.VIDEO),))
    runner, conn = _runner(settings, connector)
    try:
        original = tmp_path / "picture.png"
        original.write_bytes(b"the picture")
        monkeypatch.setattr(runner, "_resolve_one", lambda item: (original, "image"))
        request = JobSubmitRequest(
            tool_id="typed",
            connector_id="recording",
            capability="t2v",
            engine_id="default",
            inputs=[JobInput(role=JobInputRole.START_FRAME, source=JobInputSource.JOB_ARTIFACT, id="gone")],
        )
        folder = tmp_path / "job"
        first = runner._stage_inputs(folder, request)
        original.unlink()

        def missing(item: JobInput) -> tuple[Path, str]:
            raise AssertionError("the original was looked up again")

        monkeypatch.setattr(runner, "_resolve_one", missing)
        again = runner._stage_inputs(folder, request)
        assert again[0].path == first[0].path
        assert again[0].sha256 == first[0].sha256
        assert again[0].media_type == "image"
    finally:
        conn.close()
