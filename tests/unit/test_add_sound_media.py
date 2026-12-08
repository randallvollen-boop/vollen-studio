"""Add sound preserves the clip and places real samples at the chosen time."""

from __future__ import annotations

import array
import inspect
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.local_ffmpeg import LocalFfmpegConnector
from studio_mac.models import JobInputRole, JobInputSource, JobSubmitRequest

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg is not installed")


def _run(*arguments: str) -> bytes:
    return subprocess.run(
        [str(FFMPEG), "-nostdin", "-v", "error", "-y", *arguments],
        check=True, capture_output=True, timeout=20,
    ).stdout


def _input(path: Path, role: JobInputRole, kind: str) -> StagedInput:
    return StagedInput(
        role=role, source=JobInputSource.JOB_ARTIFACT,
        source_id="source-" + kind, artifact_id="artifact-" + kind,
        ordinal=0, path=path, media_type=kind, sha256="0" * 64,
    )


def _strength(samples: array.array, start: float, end: float, frequency: int) -> float:
    segment = samples[int(start * 8000):int(end * 8000)]
    real = sum(value * math.cos(2 * math.pi * frequency * i / 8000)
               for i, value in enumerate(segment))
    imag = sum(value * math.sin(2 * math.pi * frequency * i / 8000)
               for i, value in enumerate(segment))
    return 2 * math.hypot(real, imag) / len(segment)


def test_soundtrack_builder_keeps_its_keyword_only_controls() -> None:
    from studio_mac.connectors.local_ffmpeg import add_sound_arguments

    parameters = inspect.signature(add_sound_arguments).parameters
    assert list(parameters) == [
        "binary", "clip", "sound", "target", "root", "start_s", "volume", "mode",
        "clip_has_audio",
    ]
    for name in ("root", "start_s", "volume", "mode", "clip_has_audio"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY


@pytest.mark.parametrize("mode,has_original", [
    ("replace", True), ("mix", True), ("mix", False),
])
async def test_add_sound_places_and_scales_sound_without_shortening_clip(
    settings, tmp_path: Path, mode: str, has_original: bool,
) -> None:
    source = tmp_path / "source.mp4"
    sound = tmp_path / "sound.wav"
    arguments = ["-f", "lavfi", "-i", "color=c=blue:s=64x48:r=24:d=2"]
    if has_original:
        arguments += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2"]
    arguments += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if has_original:
        arguments += ["-af", "pan=stereo|c0=c0|c1=c0", "-c:a", "aac"]
    _run(*arguments, str(source))
    _run("-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=1",
         "-af", "pan=stereo|c0=c0|c1=c0", "-c:a", "pcm_s16le", str(sound))
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=FFMPEG)
    request = JobSubmitRequest(
        tool_id="add-sound", connector_id="local_ffmpeg", capability="add_sound",
        engine_id="ffmpeg", sound_start_s=0.5, sound_volume=0.5, sound_mode=mode,
    )
    await connector.submit(SubmitContext(
        job_id="soundtrack", request=request, artifact_dir=tmp_path,
        inputs=(_input(source, JobInputRole.SOURCE_VIDEO, "video"),
                _input(sound, JobInputRole.AUDIO, "audio")),
    ))
    result = (await connector.poll("soundtrack")).result
    fetched = await connector.fetch("soundtrack", result, tmp_path / "fetched")
    assert fetched.mime_types == ("video/mp4",)
    output = fetched.files[0]
    # The encoded picture stream is copied, not resized or re-encoded.
    assert _run("-i", str(output), "-map", "0:v:0", "-c", "copy", "-f", "md5", "-") == _run(
        "-i", str(source), "-map", "0:v:0", "-c", "copy", "-f", "md5", "-")
    samples = array.array("h", _run("-i", str(output), "-vn", "-ar", "8000", "-ac", "1",
                                    "-f", "s16le", "-"))
    assert 1.95 <= len(samples) / 8000 <= 2.1
    assert _strength(samples, 0.1, 0.35, 880) < 40
    assert 1700 < _strength(samples, 0.75, 1.25, 880) < 2300
    assert _strength(samples, 1.7, 1.9, 880) < 40
    original = _strength(samples, 0.75, 1.25, 440)
    if mode == "mix" and has_original:
        assert original > 3500
    else:
        assert original < 40


@pytest.mark.parametrize("mode,volume,start", [
    ("replace", 1, 0), ("mix", 1, 0), ("mix", 0, 0), ("mix", 1, 3),
    ("replace", 0, 0), ("replace", 1, 3),
])
async def test_stereo_channels_survive_replace_mix_and_silent_additions(
    settings, tmp_path: Path, mode: str, volume: float, start: float,
) -> None:
    source = tmp_path / "stereo.mp4"
    sound = tmp_path / "master.wav"
    _run("-f", "lavfi", "-i", "color=c=blue:s=64x48:r=24:d=1",
         "-f", "lavfi", "-i",
         "aevalsrc=0.1*sin(2*PI*220*t)|0.1*sin(2*PI*440*t):s=48000:d=1",
         "-c:v", "libx264", "-c:a", "aac", str(source))
    _run("-f", "lavfi", "-i",
         "aevalsrc=0.1*sin(2*PI*660*t)|0.1*sin(2*PI*880*t):s=48000:d=2",
         "-c:a", "pcm_s16le", str(sound))
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=FFMPEG)
    await connector.submit(SubmitContext(
        job_id="stereo", artifact_dir=tmp_path,
        request=JobSubmitRequest(
            tool_id="add-sound", connector_id="local_ffmpeg", capability="add_sound",
            engine_id="ffmpeg", sound_start_s=start, sound_volume=volume, sound_mode=mode,
        ),
        inputs=(_input(source, JobInputRole.SOURCE_VIDEO, "video"),
                _input(sound, JobInputRole.AUDIO, "audio")),
    ))
    samples = array.array("h", _run(
        "-i", str(connector._outputs["stereo"]), "-vn", "-ar", "8000", "-ac", "2",
        "-f", "s16le", "-",
    ))
    assert 0.95 <= len(samples) / 16000 <= 1.1
    left, right = samples[::2], samples[1::2]
    for channel, original_tone, added_tone, wrong_tone in (
        (left, 220, 660, 880), (right, 440, 880, 660),
    ):
        original = _strength(channel, 0.25, 0.75, original_tone)
        added = _strength(channel, 0.25, 0.75, added_tone)
        assert original > 2800 if mode == "mix" else original < 60
        assert added > 2800 if volume and not start else added < 60
        assert _strength(channel, 0.25, 0.75, wrong_tone) < 60
