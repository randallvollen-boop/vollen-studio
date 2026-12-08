"""Slice 8: safe local joining and trimming with ffmpeg."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from studio_mac import ffmpeg_tools
from studio_mac.app import _connector_plan
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.local_ffmpeg import (
    LocalFfmpegConnector,
    join_arguments,
    maybe_ffmpeg_connector,
)
from studio_mac.errors import StudioMacError
from studio_mac.ffmpeg_tools import Probe
from studio_mac.models import (
    JobInput,
    JobInputRole,
    JobInputSource,
    JobSubmitRequest,
)
from studio_mac.runner import JobRunner


def _request(capability: str, *, start: float | None = None, end: float | None = None):
    return JobSubmitRequest(
        tool_id="animate",
        connector_id="local_ffmpeg",
        capability=capability,
        engine_id="ffmpeg",
        trim_start_s=start,
        trim_end_s=end,
    )


def _clip(path: Path, source_id: str, ordinal: int) -> StagedInput:
    return StagedInput(
        role=JobInputRole.SOURCE_VIDEO,
        source=JobInputSource.JOB_ARTIFACT,
        source_id=source_id,
        artifact_id=f"artifact-{source_id}",
        ordinal=ordinal,
        path=path,
        media_type="video",
        sha256="0" * 64,
    )


def test_ffmpeg_connector_absent_without_binary(settings, monkeypatch) -> None:
    monkeypatch.delenv("STUDIO_MAC_FFMPEG", raising=False)
    monkeypatch.setattr(ffmpeg_tools.shutil, "which", lambda _name: None)
    assert maybe_ffmpeg_connector(settings) is None


async def test_join_argv_has_no_shell_and_only_job_paths(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    first = job / "source_video-001.mp4"
    second = job / "source_video-002.mp4"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    connector = LocalFfmpegConnector(settings=settings, ffmpeg="/usr/bin/ffmpeg")
    seen: list[str] = []

    async def facts(_clip):
        return Probe(duration_ms=1000, width=64, height=48, has_audio=False)

    async def run(arguments, _job_id):
        seen.extend(arguments)
        return 0

    monkeypatch.setattr(connector, "_facts", facts)
    monkeypatch.setattr(connector, "_run", run)
    await connector.submit(
        SubmitContext(
            job_id="join-job",
            request=_request("join"),
            artifact_dir=job,
            inputs=(_clip(second, "second", 1), _clip(first, "first", 0)),
        )
    )

    assert isinstance(seen, list)
    assert seen[0] == "/usr/bin/ffmpeg"
    input_paths = [Path(seen[index + 1]) for index, value in enumerate(seen) if value == "-i"]
    output_path = Path(seen[-1])
    assert input_paths == [first.resolve(), second.resolve()]
    assert output_path == (job / "joined.mp4").resolve()
    assert all(path.is_absolute() and job.resolve() in path.parents for path in input_paths + [output_path])


async def test_trim_validates_range_plainly(settings, tmp_path: Path) -> None:
    job = tmp_path / "job"
    job.mkdir()
    source = job / "source_video-001.mp4"
    source.write_bytes(b"clip")
    connector = LocalFfmpegConnector(settings=settings, ffmpeg="/usr/bin/ffmpeg")
    context = SubmitContext(
        job_id="trim-job",
        request=_request("trim", start=4, end=2),
        artifact_dir=job,
        inputs=(_clip(source, "source", 0),),
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context)
    assert caught.value.status == 422
    assert caught.value.public is True
    assert caught.value.message == "The end of a trim must be after its start."


async def test_join_orders_inputs_and_sets_lineage(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    first = job / "first.mp4"
    second = job / "second.mp4"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    connector = LocalFfmpegConnector(settings=settings, ffmpeg="/usr/bin/ffmpeg")

    async def facts(_clip):
        return Probe(duration_ms=1000, width=64, height=48, has_audio=False)

    async def run(_arguments, _job_id):
        return 0

    monkeypatch.setattr(connector, "_facts", facts)
    monkeypatch.setattr(connector, "_run", run)
    await connector.submit(
        SubmitContext(
            job_id="ordered",
            request=_request("join"),
            artifact_dir=job,
            inputs=(_clip(second, "second-job", 1), _clip(first, "first-job", 0)),
        )
    )
    assert connector._results["ordered"]["source_ids"] == ["first-job", "second-job"]
    inputs = [
        JobInput(
            role=JobInputRole.SOURCE_VIDEO,
            source=JobInputSource.JOB_ARTIFACT,
            id="first-job",
            ordinal=0,
        ),
        JobInput(
            role=JobInputRole.SOURCE_VIDEO,
            source=JobInputSource.JOB_ARTIFACT,
            id="second-job",
            ordinal=0,
        ),
    ]
    assert JobRunner._parent_of(inputs) == "first-job"


async def test_ffmpeg_failure_message_is_plain_and_stderr_not_stored(
    settings, tmp_path: Path, monkeypatch, caplog
) -> None:
    class FailedProcess:
        returncode = 17

        async def communicate(self):
            return b"", b"private ffmpeg diagnostic"

    seen = {}

    async def create(*arguments, **options):
        seen["arguments"] = arguments
        seen["options"] = options
        return FailedProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", create)
    job = tmp_path / "job"
    job.mkdir()
    source = job / "source.mp4"
    source.write_bytes(b"clip")
    connector = LocalFfmpegConnector(settings=settings, ffmpeg="/usr/bin/ffmpeg")

    async def no_facts(_clip):
        return None

    monkeypatch.setattr(connector, "_facts", no_facts)
    context = SubmitContext(
        job_id="failed",
        request=_request("trim", start=0, end=1),
        artifact_dir=job,
        inputs=(_clip(source, "source", 0),),
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context)
    assert caught.value.message == "That clip could not be trimmed."
    assert seen["options"]["stderr"] is asyncio.subprocess.DEVNULL
    assert "private ffmpeg diagnostic" not in caplog.text
    assert connector._results == {}


async def test_join_and_trim_modes_hidden_without_connector(
    settings, monkeypatch
) -> None:
    monkeypatch.setattr("studio_mac.app.maybe_ffmpeg_connector", lambda _settings: None)
    async with httpx.AsyncClient() as client:
        ids = [item[0] for item in _connector_plan(settings, client)]
    assert "local_ffmpeg" not in ids
    source = (Path(__file__).resolve().parents[2] / "studio_mac/web/animate.js").read_text()
    assert "Boolean(state.capability(connector.id, mode.id))" in source


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="this Mac has no ffmpeg")
async def test_real_ffmpeg_joins_two_tiny_clips_and_trims_one(
    settings, tmp_path: Path
) -> None:
    binary = str(Path(shutil.which("ffmpeg") or "").resolve())
    job = tmp_path / "join"
    job.mkdir()
    clips = [job / "first.mp4", job / "second.mp4"]
    for index, path in enumerate(clips):
        subprocess.run(
            [
                binary,
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={'red' if index == 0 else 'blue'}:s=64x48:d=0.6:r=10",
                "-pix_fmt",
                "yuv420p",
                str(path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=binary)
    await connector.submit(
        SubmitContext(
            job_id="real-join",
            request=_request("join"),
            artifact_dir=job,
            inputs=(_clip(clips[0], "first", 0), _clip(clips[1], "second", 1)),
        )
    )
    joined = connector._outputs["real-join"]
    assert joined.is_file() and joined.stat().st_size > 0

    trim_job = tmp_path / "trim"
    trim_job.mkdir()
    trim_source = trim_job / "source.mp4"
    shutil.copyfile(joined, trim_source)
    await connector.submit(
        SubmitContext(
            job_id="real-trim",
            request=_request("trim", start=0.1, end=0.5),
            artifact_dir=trim_job,
            inputs=(_clip(trim_source, "real-join", 0),),
        )
    )
    trimmed = connector._outputs["real-trim"]
    assert trimmed.is_file() and trimmed.stat().st_size > 0


def test_join_argument_builder_is_an_argv_list(tmp_path: Path) -> None:
    """A small direct guard against accidentally replacing argv with a command."""

    job = tmp_path.resolve()
    sources = [job / "one.mp4", job / "two.mp4"]
    target = job / "joined.mp4"
    arguments = join_arguments(
        "/usr/bin/ffmpeg",
        sources,
        [Probe(width=64, height=48), Probe(width=64, height=48)],
        target,
    )
    assert isinstance(arguments, list)
    assert str(sources[0]) in arguments and str(sources[1]) in arguments
    assert arguments[-1] == str(target)
