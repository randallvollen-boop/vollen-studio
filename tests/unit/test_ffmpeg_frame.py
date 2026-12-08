"""A picture taken from a clip with the local ffmpeg connector."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image
import pytest

from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.local_ffmpeg import (
    LocalFfmpegConnector,
    maybe_ffmpeg_connector,
)
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    JobInputRole,
    JobInputSource,
    JobSubmitRequest,
    MediaType,
    Operation,
)


FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")


def _request(*, at_seconds: float | None = None) -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="animate",
        connector_id="local_ffmpeg",
        capability="frame",
        engine_id="ffmpeg",
        at_seconds=at_seconds,
    )


def _clip(path: Path) -> StagedInput:
    return StagedInput(
        role=JobInputRole.SOURCE_VIDEO,
        source=JobInputSource.JOB_ARTIFACT,
        source_id="source-job",
        artifact_id="source-artifact",
        ordinal=0,
        path=path,
        media_type="video",
        sha256="0" * 64,
    )


def _colors_clip(path: Path, colours: list[tuple[str, float]], frames: int) -> None:
    """Make a tiny clip whose ordered sections are solid colours."""

    assert FFMPEG is not None
    arguments = [FFMPEG, "-nostdin", "-loglevel", "error", "-y"]
    for colour, duration in colours:
        arguments.extend(
            ["-f", "lavfi", "-i", f"color=c={colour}:s=64x48:r=30:d={duration}"]
        )
    joined = "".join(f"[{index}:v]" for index in range(len(colours)))
    arguments.extend(
        [
            "-filter_complex",
            f"{joined}concat=n={len(colours)}:v=1:a=0[out]",
            "-map",
            "[out]",
            "-frames:v",
            str(frames),
            "-pix_fmt",
            "yuv420p",
            str(path),
        ]
    )
    subprocess.run(
        arguments,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _pixel(path: Path) -> tuple[int, int, int]:
    with Image.open(path) as picture:
        picture = picture.convert("RGB")
        return picture.getpixel((picture.width // 2, picture.height // 2))


def _is_red(pixel: tuple[int, int, int]) -> bool:
    return pixel[0] > 180 and pixel[1] < 80 and pixel[2] < 80


def _is_green(pixel: tuple[int, int, int]) -> bool:
    return pixel[0] < 80 and pixel[1] > 80 and pixel[2] < 80


async def test_frame_keeps_the_last_decoded_picture(settings, tmp_path: Path) -> None:
    job = tmp_path / "job"
    job.mkdir()
    source = job / "source.mp4"
    _colors_clip(source, [("blue", 59 / 30), ("red", 1 / 30)], 60)
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=str(Path(FFMPEG or "").resolve()))

    await connector.submit(
        SubmitContext(
            job_id="last-frame",
            request=_request(),
            artifact_dir=job,
            inputs=(_clip(source),),
        )
    )

    assert _is_red(_pixel(connector._outputs["last-frame"]))


async def test_frame_at_seconds_takes_that_picture(settings, tmp_path: Path) -> None:
    job = tmp_path / "job"
    job.mkdir()
    source = job / "source.mp4"
    _colors_clip(source, [("green", 1), ("blue", 1)], 60)
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=str(Path(FFMPEG or "").resolve()))

    await connector.submit(
        SubmitContext(
            job_id="green-frame",
            request=_request(at_seconds=0.5),
            artifact_dir=job,
            inputs=(_clip(source),),
        )
    )

    assert _is_green(_pixel(connector._outputs["green-frame"]))


async def test_frame_from_a_short_clip_keeps_its_last_picture(
    settings, tmp_path: Path
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    source = job / "source.mp4"
    _colors_clip(source, [("red", 0.4)], 12)
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=str(Path(FFMPEG or "").resolve()))

    await connector.submit(
        SubmitContext(
            job_id="short-frame",
            request=_request(),
            artifact_dir=job,
            inputs=(_clip(source),),
        )
    )

    assert _is_red(_pixel(connector._outputs["short-frame"]))


async def test_frame_past_the_end_is_refused_before_ffmpeg_runs(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    source = job / "source.mp4"
    _colors_clip(source, [("green", 1)], 30)
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=str(Path(FFMPEG or "").resolve()))
    called = False

    async def should_not_run(_arguments, _job_id):
        nonlocal called
        called = True
        return 0

    monkeypatch.setattr(connector, "_run", should_not_run)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="past-frame",
                request=_request(at_seconds=2),
                artifact_dir=job,
                inputs=(_clip(source),),
            )
        )

    assert caught.value.message == "That time is past the end of the clip."
    assert called is False


async def test_frame_fetches_a_png_picture(settings, tmp_path: Path) -> None:
    job = tmp_path / "job"
    job.mkdir()
    source = job / "source.mp4"
    _colors_clip(source, [("red", 0.4)], 12)
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=str(Path(FFMPEG or "").resolve()))
    await connector.submit(
        SubmitContext(
            job_id="png-frame",
            request=_request(),
            artifact_dir=job,
            inputs=(_clip(source),),
        )
    )

    fetched = await connector.fetch(
        "png-frame", connector._results["png-frame"], tmp_path / "incoming"
    )

    assert fetched.files[0].suffix == ".png"
    assert fetched.mime_types == ("image/png",)


def test_frame_capability_is_a_free_picture_and_needs_one_clip(settings) -> None:
    connector = LocalFfmpegConnector(settings=settings, ffmpeg="/usr/bin/ffmpeg")
    capability = next(item for item in connector.spec.capabilities if item.id == "frame")

    assert capability.operation is Operation.FRAME
    assert capability.media_type is MediaType.IMAGE
    assert capability.free is True
    assert capability.prompt_required is False
    assert capability.input_slots[0].role is JobInputRole.SOURCE_VIDEO
    assert capability.input_slots[0].required is True
    assert capability.input_slots[0].max_count == 1
    assert capability.engines[0].id == "ffmpeg"


def test_frame_capability_is_absent_without_ffmpeg(settings, monkeypatch) -> None:
    monkeypatch.setattr("studio_mac.connectors.local_ffmpeg.ffmpeg_binary", lambda: None)
    assert maybe_ffmpeg_connector(settings) is None
