"""Small, shared ffmpeg operations used by Studio-owned clip tools.

The command is always an argv list.  Request text never reaches it, paths are
resolved and confined to the caller's working root, and ffmpeg output is sent
to ``DEVNULL``.  Callers get only the process exit code.

The binary is found here and nowhere else: the ffmpeg the operator named in
``STUDIO_MAC_FFMPEG`` is the ffmpeg this product uses, and the ffprobe that
sits beside it is the ffprobe it measures clips with.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from studio_mac.logging_setup import get_logger

LOGGER = get_logger("ffmpeg_tools")

FFMPEG_ENV = "STUDIO_MAC_FFMPEG"
FFMPEG_TIMEOUT_S = 600.0

#: How long ffprobe and the poster may take before they are given up on.
TOOL_TIMEOUT_S = 20.0

#: The width of the poster frame, in pixels.
POSTER_WIDTH = 480

#: The rate the voice model of this Mac reads a sound at.
VOICE_SAMPLE_RATE = 48000

#: The rate the cloud service reads a sound at.
TRANSCRIBE_SAMPLE_RATE = 24000


def ffmpeg_binary() -> str | None:
    """Return an absolute executable path, or ``None`` when ffmpeg is absent."""

    named = str(os.environ.get(FFMPEG_ENV) or "").strip()
    if named:
        path = Path(named).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.resolve())
        LOGGER.warning("the ffmpeg named in %s is not there", FFMPEG_ENV)
        return None
    found = shutil.which("ffmpeg")
    return str(Path(found).resolve()) if found else None


def ffprobe_binary(ffmpeg: str | None = None) -> str | None:
    """Return the matching ffprobe path when this Mac has one."""

    if ffmpeg:
        sibling = Path(ffmpeg).resolve().with_name("ffprobe")
        if sibling.is_file() and os.access(sibling, os.X_OK):
            return str(sibling)
    found = shutil.which("ffprobe")
    if found:
        return str(Path(found).resolve())
    return None


def inside_root(root: Path, path: Path) -> Path:
    """Resolve one file path and require it to stay below ``root``."""

    base = Path(root).resolve()
    target = Path(path).resolve()
    if target == base or base not in target.parents:
        raise ValueError("the ffmpeg path is outside its working folder")
    return target


def seconds_text(value: float) -> str:
    """Format a finite, non-negative number supplied by validated code."""

    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("trim seconds must be finite and non-negative")
    return f"{number:.3f}"


def trim_arguments(
    binary: str,
    source: Path,
    start: float,
    end: float,
    target: Path,
    *,
    root: Path,
) -> list[str]:
    """Build the safe argv for an H.264/AAC trim."""

    start_text = seconds_text(start)
    end_text = seconds_text(end)
    if float(end) <= float(start):
        raise ValueError("trim end must be after trim start")
    source_path = inside_root(root, source)
    target_path = inside_root(root, target)
    return [
        str(Path(binary).resolve()),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        start_text,
        "-to",
        end_text,
        "-i",
        str(source_path),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(target_path),
    ]


async def run_ffmpeg(
    arguments: Sequence[str],
    *,
    timeout_s: float = FFMPEG_TIMEOUT_S,
    process_started: Callable[[asyncio.subprocess.Process], None] | None = None,
) -> int:
    """Run an argv-only ffmpeg call and return only its exit code."""

    try:
        process = await asyncio.create_subprocess_exec(
            *arguments,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        LOGGER.error("ffmpeg could not be started: %s", type(exc).__name__)
        return 1
    if process_started is not None:
        process_started(process)
    try:
        await asyncio.wait_for(process.communicate(), timeout=float(timeout_s))
    except asyncio.CancelledError:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        await process.wait()
        raise
    except asyncio.TimeoutError:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        await process.wait()
        LOGGER.error("ffmpeg timed out with exit code %s", process.returncode)
        return 1
    code = int(process.returncode or 0)
    LOGGER.info("ffmpeg finished with exit code %s", code)
    return code


def sound_arguments(
    binary: str,
    source: Path,
    target: Path,
    *,
    sample_rate: int,
    channels: int = 1,
    limit_s: float | None = None,
) -> list[str]:
    """The ffmpeg call that reads a sound or a clip as one mono wav.

    The picture of a clip is left behind, the sound is one channel of
    the rate the reader wants, and the words the file carries are taken
    away with it: nothing of the source travels with the sound.

    ``limit_s`` stops the sound at that many seconds. The file that is
    written is then never longer than that, and a sound that is too
    long is known by the length of the file that was made.
    """

    arguments = [
        str(binary),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        str(int(channels)),
        "-ar",
        str(int(sample_rate)),
        "-c:a",
        "pcm_s16le",
        "-map_metadata",
        "-1",
    ]
    if limit_s is not None:
        arguments.extend(["-t", f"{float(limit_s):.3f}"])
    arguments.append(str(target))
    return arguments


def wav_duration_s(path: Path) -> float | None:
    """The length of a wav file, in seconds, when it can be read.

    The header of the file says the rate and the size of the sound, so
    the length is known without reading the sound itself. None when the
    file is not a wav this Mac can read.
    """

    try:
        with Path(path).open("rb") as handle:
            head = handle.read(12)
            if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                return None
            rate = 0
            channels = 0
            bits = 0
            while True:
                chunk = handle.read(8)
                if len(chunk) < 8:
                    return None
                name = chunk[:4]
                try:
                    size = int.from_bytes(chunk[4:8], "little")
                except ValueError:
                    return None
                if name == b"fmt ":
                    body = handle.read(size)
                    if len(body) < 16:
                        return None
                    channels = int.from_bytes(body[2:4], "little")
                    rate = int.from_bytes(body[4:8], "little")
                    bits = int.from_bytes(body[14:16], "little")
                elif name == b"data":
                    if not rate or not channels or not bits:
                        return None
                    return size / float(rate * channels * bits // 8)
                else:
                    handle.seek(size + (size % 2), 1)
    except OSError:
        return None


async def trim_clip(
    *,
    binary: str,
    source: Path,
    target: Path,
    start: float,
    end: float,
    root: Path,
    timeout_s: float = FFMPEG_TIMEOUT_S,
    process_started: Callable[[asyncio.subprocess.Process], None] | None = None,
) -> int:
    """Re-encode one range of one clip without a shell or captured stderr."""

    arguments = trim_arguments(binary, source, start, end, target, root=root)
    return await run_ffmpeg(
        arguments, timeout_s=timeout_s, process_started=process_started
    )


# -- the tools that read a clip ----------------------------------------------


@dataclass(frozen=True, slots=True)
class Probe:
    """What the local tools say about a clip."""

    duration_ms: int | None = None
    width: int | None = None
    height: int | None = None
    has_video: bool = True
    #: Whether the clip carries a sound of its own. A clip without one is
    #: given a silent sound when it is joined with others.
    has_audio: bool = False
    #: The decoded count and rational cadence of the first video stream.
    frame_count: int | None = None
    fps: tuple[int, int] | None = None
    #: The sample rate of the first audio stream, when it has one.
    sample_rate: int | None = None


async def run_tool(
    arguments: Sequence[str],
    *,
    timeout_s: float = TOOL_TIMEOUT_S,
) -> tuple[int | None, bytes]:
    """Run one argv-only tool and keep what it printed.

    The exit code and the standard output are the only things that come
    back. A code of None says that the tool could not be run at all: it
    may not be there, or it took too long.
    """

    try:
        process = await asyncio.create_subprocess_exec(
            *arguments,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        LOGGER.warning("the tool could not be started: %s", type(exc).__name__)
        return None, b""
    try:
        stdout, _stderr = await asyncio.wait_for(
            process.communicate(), timeout=float(timeout_s)
        )
    except asyncio.TimeoutError:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        await process.wait()
        LOGGER.warning("the tool took too long")
        return None, b""
    return int(process.returncode or 0), bytes(stdout or b"")


async def probe_video(path: Path, *, ffprobe: str | None = None) -> Probe | None:
    """What ffprobe says about a clip.

    None when this Mac has no ffprobe: the clip is then kept without any
    measurements. A probe with ``has_video`` false means the file holds no
    video stream and is refused.
    """

    tool = ffprobe or ffprobe_binary(ffmpeg_binary())
    if not tool:
        return None
    arguments = [
        tool,
        "-v",
        "error",
        "-count_frames",
        "-show_entries",
        "format=duration:stream=codec_type,width,height,nb_read_frames,nb_frames,avg_frame_rate,r_frame_rate,sample_rate",
        "-of",
        "json",
        str(path),
    ]
    code, stdout = await run_tool(arguments, timeout_s=TOOL_TIMEOUT_S)
    if code is None:
        return None
    if code != 0:
        return Probe(has_video=False)
    try:
        document = json.loads(stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        return Probe(has_video=False)
    if not isinstance(document, dict):
        return Probe(has_video=False)
    streams = document.get("streams")
    streams = streams if isinstance(streams, list) else []
    video_streams = [
        stream
        for stream in streams
        if isinstance(stream, dict) and stream.get("codec_type") == "video"
    ]
    if not video_streams:
        return Probe(has_video=False)
    first = video_streams[0]
    audio_streams = [
        stream
        for stream in streams
        if isinstance(stream, dict) and stream.get("codec_type") == "audio"
    ]
    has_audio = bool(audio_streams)
    duration_ms: int | None = None
    container = document.get("format")
    if isinstance(container, dict):
        raw_duration = container.get("duration")
        try:
            seconds = float(raw_duration)
        except (TypeError, ValueError):
            seconds = None
        if seconds is not None and seconds > 0:
            duration_ms = int(round(seconds * 1000))
    width = first.get("width")
    height = first.get("height")
    frame_count = _probe_int(first.get("nb_read_frames"))
    if frame_count is None:
        frame_count = _probe_int(first.get("nb_frames"))
    fps = _probe_fraction(first.get("avg_frame_rate"))
    if fps is None:
        fps = _probe_fraction(first.get("r_frame_rate"))
    sample_rate = _probe_int(audio_streams[0].get("sample_rate")) if audio_streams else None
    return Probe(
        duration_ms=duration_ms,
        width=int(width) if isinstance(width, int) else None,
        height=int(height) if isinstance(height, int) else None,
        has_video=True,
        has_audio=has_audio,
        frame_count=frame_count,
        fps=fps,
        sample_rate=sample_rate,
    )


def _probe_int(value: object) -> int | None:
    """A positive ffprobe count or rate, when it is one."""

    try:
        number = int(str(value))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _probe_fraction(value: object) -> tuple[int, int] | None:
    """An exact ffprobe frame rate, when it is one."""

    text = str(value or "")
    if "/" not in text:
        return None
    numerator, denominator = text.split("/", 1)
    top = _probe_int(numerator)
    bottom = _probe_int(denominator)
    return (top, bottom) if top is not None and bottom is not None else None


async def make_poster(source: Path, target: Path, duration_ms: int | None) -> bool:
    """The poster frame of a clip.

    The frame is taken one second in, or at the start when the clip is
    shorter than that. False when ffmpeg could not make one: a clip with
    no poster is still a good clip.
    """

    tool = ffmpeg_binary()
    if not tool:
        return False
    offset = 1.0 if (duration_ms is None or duration_ms > 1000) else 0.0
    arguments = [
        tool,
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{offset:.3f}",
        "-i",
        str(source),
        "-frames:v",
        "1",
        "-vf",
        f"scale={POSTER_WIDTH}:-2",
        "-q:v",
        "4",
        str(target),
    ]
    code = await run_ffmpeg(arguments, timeout_s=TOOL_TIMEOUT_S)
    made = (
        code == 0
        and target.is_file()
        and target.stat().st_size > 0
    )
    if not made:
        try:
            target.unlink()
        except OSError:
            pass
    return made
