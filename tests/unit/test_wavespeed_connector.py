"""The WaveSpeed manifest, end to end, against a mocked WaveSpeed.

Every answer of the service and every name it is reached under in this
module is synthetic: the service is a ``httpx.MockTransport`` and the
name is resolved to a fixed public address. No test here can reach
api.wavespeed.ai.
"""

from __future__ import annotations

import base64
import json
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from studio_mac.config import Settings
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.db import connect, migrate
from studio_mac.models import (
    ConnectorKind,
    JobState,
    JobSubmitRequest,
    MediaType,
    ReferenceInput,
)
from studio_mac.providers import load_shipped_definitions
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import ArtifactsRepository, JobRecord, JobsRepository
from studio_mac.runner import JobRunner

KEY = "test-key"
HOST = "api.wavespeed.ai"
T2I_PATH = "/api/v3/google/nano-banana-2.1/text-to-image"
EDIT_PATH = "/api/v3/google/nano-banana-2.1/edit"


# --------------------------------------------------------------------------
# the fixtures
# --------------------------------------------------------------------------


def _png(width: int = 4, height: int = 4) -> bytes:
    """A small valid picture, built without any library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x11\x22\x33" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _definition() -> Any:
    """The shipped WaveSpeed manifest, switched on for this test only."""

    definition = next(
        item for item in load_shipped_definitions() if item.id == "wavespeed"
    )
    return definition.model_copy(update={"enabled": True})


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False
    )


def _connector(
    handler: Callable[[httpx.Request], httpx.Response],
) -> DeclarativeHttpConnector:
    return DeclarativeHttpConnector(
        definition=_definition(),
        client=_client(handler),
        api_key=KEY,
        custom=False,
    )


def _public_dns(
    monkeypatch: pytest.MonkeyPatch, address: str = "93.184.216.34"
) -> None:
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, (address, 0))
        ],
    )


def _studio(
    tmp_path: Path,
) -> tuple[Settings, Any, JobsRepository, ArtifactsRepository]:
    """A Mac that lives in a temporary folder, with its books empty."""

    settings = Settings.from_env({"STUDIO_MAC_DATA_ROOT": str(tmp_path / "data")})
    settings.ensure_directories()
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    return settings, conn, jobs, artifacts


def _parent_picture(
    jobs: JobsRepository,
    artifacts: ArtifactsRepository,
    tmp_path: Path,
    name: str,
    picture: bytes,
) -> str:
    """A finished job that owns one picture, to be used as a reference."""

    now = datetime.now(timezone.utc)
    record = JobRecord(
        job_id=f"wavespeed-parent-{name}",
        tool_id="upload",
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
        privacy="public",
        offbox_consent_at=None,
    )
    jobs.create(record)
    temp = tmp_path / f"{name}.png"
    temp.write_bytes(picture)
    artifacts.create_owned_from_temp(
        job_id=record.job_id,
        temp_path=temp,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
    )
    return record.job_id


def _request(**changes: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "quick",
        "connector_id": "wavespeed",
        "capability": "t2i",
        "prompt": "a paper boat on a quiet pond",
        "engine_id": "nano_banana_21",
        "offbox_consent": True,
    }
    fields.update(changes)
    return JobSubmitRequest(**fields)


async def _run(
    runner: JobRunner, jobs: JobsRepository, request: JobSubmitRequest
) -> JobRecord:
    """Take a job and wait for it to reach its final state."""

    submitted = await runner.submit(request)
    task = runner.task_for(submitted.job_id)
    assert task is not None
    await task
    finished = jobs.get(submitted.job_id)
    assert finished is not None
    return finished


# --------------------------------------------------------------------------
# 1. a picture from words
# --------------------------------------------------------------------------


async def test_wavespeed_text_to_image_completes_and_writes_a_png(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One picture from words: the key, the body, and the picture on disk."""

    _public_dns(monkeypatch)
    picture = _png(5, 4)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "code": 200,
                "message": "success",
                "data": {
                    "id": "p1",
                    "status": "completed",
                    "outputs": [base64.b64encode(picture).decode("ascii")],
                },
            },
        )

    settings, conn, jobs, artifacts = _studio(tmp_path)
    connector = _connector(handler)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        finished = await _run(runner, jobs, _request())

        # The one request the service got: the key in its own header, and
        # a body that asks for the answer at once and inside it.
        assert len(seen) == 1
        assert seen[0].method == "POST"
        assert seen[0].headers["host"] == HOST
        assert seen[0].url.path == T2I_PATH
        assert seen[0].headers["authorization"] == f"Bearer {KEY}"
        body = json.loads(seen[0].content)
        assert body["prompt"] == "a paper boat on a quiet pond"
        assert body["enable_sync_mode"] is True
        assert body["enable_base64_output"] is True

        # The job is done, and the picture is on the disk as a picture.
        assert finished.state is JobState.COMPLETED
        assert finished.error_code is None
        written = artifacts.list_for_job(finished.job_id)
        assert len(written) == 1
        assert written[0].mime_type == "image/png"
        assert artifacts.resolve_read_path(written[0]).read_bytes() == picture
        # The text of the picture is nowhere in the row of the job.
        assert base64.b64encode(picture).decode("ascii") not in json.dumps(
            finished.result or {}
        )
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()


# --------------------------------------------------------------------------
# 2. a picture changed by two pictures
# --------------------------------------------------------------------------


async def test_wavespeed_edit_sends_two_reference_pictures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An edit carries both pictures of the operator, as data addresses."""

    _public_dns(monkeypatch)
    picture = _png(6, 6)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "code": 200,
                "message": "success",
                "data": {
                    "id": "p3",
                    "status": "completed",
                    "outputs": [base64.b64encode(picture).decode("ascii")],
                },
            },
        )

    settings, conn, jobs, artifacts = _studio(tmp_path)
    first = _parent_picture(jobs, artifacts, tmp_path, "first", _png(2, 2))
    second = _parent_picture(jobs, artifacts, tmp_path, "second", _png(3, 3))
    connector = _connector(handler)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        finished = await _run(
            runner,
            jobs,
            _request(
                capability="edit",
                prompt="make the sky purple",
                engine_id="nano_banana_21_edit",
                references=[
                    ReferenceInput(job_id=first),
                    ReferenceInput(job_id=second),
                ],
            ),
        )

        assert len(seen) == 1
        assert seen[0].url.path == EDIT_PATH
        body = json.loads(seen[0].content)
        assert body["prompt"] == "make the sky purple"
        assert body["enable_sync_mode"] is True
        assert body["enable_base64_output"] is True
        # Two pictures, in the order they were picked, and nothing else.
        assert isinstance(body["images"], list)
        assert len(body["images"]) == 2
        assert all(
            isinstance(item, str) and item.startswith("data:image/png;base64,")
            for item in body["images"]
        )
        # The two pictures are the two of the operator, in that order.
        assert body["images"] == [
            "data:image/png;base64,"
            + base64.b64encode(_png(2, 2)).decode("ascii"),
            "data:image/png;base64,"
            + base64.b64encode(_png(3, 3)).decode("ascii"),
        ]

        # The answer is a picture, and it is a picture on the disk.
        assert finished.state is JobState.COMPLETED
        written = artifacts.list_for_job(finished.job_id)
        assert len(written) == 1
        assert written[0].mime_type == "image/png"
        assert artifacts.resolve_read_path(written[0]).read_bytes() == picture
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()


# --------------------------------------------------------------------------
# 3. the service says the job failed
# --------------------------------------------------------------------------


async def test_wavespeed_failed_answer_fails_the_job_without_an_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An answer with no picture in it ends the job, and says nothing else."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "code": 200,
                "data": {
                    "id": "p2",
                    "status": "failed",
                    "error": "content refused",
                    "outputs": [],
                },
            },
        )

    settings, conn, jobs, artifacts = _studio(tmp_path)
    connector = _connector(handler)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        finished = await _run(runner, jobs, _request())

        assert len(seen) == 1
        assert finished.state is JobState.FAILED
        assert finished.error_code is not None
        # Nothing was written: no picture came back, so no picture exists.
        assert artifacts.list_for_job(finished.job_id) == []
        # The key is nowhere in what the operator is told, and neither is
        # the words of the service.
        message = str(finished.error_message or "")
        assert KEY not in message
        assert "content refused" not in message
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()


# --------------------------------------------------------------------------
# 4. the service refuses this Mac
# --------------------------------------------------------------------------


async def test_wavespeed_http_403_says_the_mac_may_be_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 403 is answered in the words of the manifest, not of the studio."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(403, json={"code": 403, "message": "forbidden"})

    settings, conn, jobs, artifacts = _studio(tmp_path)
    connector = _connector(handler)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        finished = await _run(runner, jobs, _request())

        assert len(seen) == 1
        assert finished.state is JobState.FAILED
        assert finished.error_message == (
            "WaveSpeed refused this Mac: check the key's IP limits."
        )
        assert artifacts.list_for_job(finished.job_id) == []
        assert KEY not in str(finished.error_message or "")
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()
