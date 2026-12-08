from __future__ import annotations

import json
import math
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from studio_mac.connectors.local_ffmpeg import add_sound_arguments

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
pytestmark = pytest.mark.skipif(
    not FFMPEG or not FFPROBE, reason="ffmpeg and ffprobe are required"
)


def run(*args: str) -> None:
    subprocess.run(
        list(args), check=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def probe(path: Path) -> dict:
    result = subprocess.run(
        [
            FFPROBE, "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,codec_name",
            "-of", "json", str(path),
        ],
        check=True, text=True, capture_output=True,
    )
    return json.loads(result.stdout)


def rms_segment(source: Path, target: Path, start: float) -> float:
    run(
        FFMPEG, "-nostdin", "-y", "-ss", str(start), "-t", "0.5",
        "-i", str(source), "-map", "0:a:0", "-ac", "1", "-ar", "8000",
        "-c:a", "pcm_s16le", str(target),
    )
    with wave.open(str(target), "rb") as audio:
        raw = audio.readframes(audio.getnframes())
    samples = [
        int.from_bytes(raw[i:i + 2], "little", signed=True)
        for i in range(0, len(raw), 2)
    ]
    return math.sqrt(sum(value * value for value in samples) / len(samples))


@pytest.mark.parametrize("mode", ["replace", "mix"])
def test_add_sound_preserves_video_length_and_applies_offset(
    tmp_path: Path, mode: str
) -> None:
    clip = tmp_path / "clip.mp4"
    sound = tmp_path / "master.wav"
    output = tmp_path / f"{mode}.mp4"

    run(
        FFMPEG, "-nostdin", "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=64x48:r=12:d=3",
        "-f", "lavfi", "-i", "sine=frequency=220:duration=3",
        "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(clip),
    )
    run(
        FFMPEG, "-nostdin", "-y",
        "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
        "-c:a", "pcm_s16le", str(sound),
    )

    clip_before = clip.read_bytes()
    master_before = sound.read_bytes()

    argv = add_sound_arguments(
        FFMPEG,
        clip,
        sound,
        output,
        root=tmp_path,
        start_s=1.0,
        volume=0.5,
        mode=mode,
        clip_has_audio=True,
    )
    assert isinstance(argv, list)
    assert argv[0] == FFMPEG
    run(*argv)

    assert clip.read_bytes() == clip_before
    assert sound.read_bytes() == master_before

    facts = probe(output)
    streams = facts["streams"]
    assert [s["codec_type"] for s in streams].count("video") == 1
    assert [s["codec_type"] for s in streams].count("audio") == 1
    assert next(s for s in streams if s["codec_type"] == "audio")["codec_name"] == "aac"
    assert 2.9 <= float(facts["format"]["duration"]) <= 3.1

    before = rms_segment(output, tmp_path / f"{mode}-before.wav", 0.1)
    during = rms_segment(output, tmp_path / f"{mode}-during.wav", 1.1)

    if mode == "replace":
        assert before < 300
        assert during > 800
    else:
        assert before > 800
        assert during > before * 1.03
