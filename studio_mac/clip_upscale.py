"""The ffmpeg calls of the clip upscale: split, join and mux.

A clip is made bigger in chunks (see ``workflows_upscale``). Three ffmpeg
calls bracket the work of ComfyUI:

* **split** cuts the clip into video-only chunks of an exact number of
  frames. One call writes them all, with the segment muxer. The clip is
  re-encoded with a key frame every ``frames`` frames (``-g``, no scene
  cuts), and ``-segment_frames`` cuts at those frame numbers, so a chunk
  boundary is a frame number and never a time. A cut by time on a clip
  with uneven time stamps may lose or repeat a frame; a cut by frame
  number cannot.
* **join** puts the bigger chunks one after the other. The chunks were
  all written by the same encoder with the same settings, so the stream is
  copied and nothing is encoded twice.
* **mux** puts the sound of the original clip back, copied, and ends at
  the shorter of the picture and the sound.

Nothing is handed to a shell: every call is a list of arguments, and every
path in it is checked to be inside the folder of the job. What ffmpeg says
is never kept (``run_ffmpeg`` keeps only the exit code).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

from studio_mac.ffmpeg_tools import inside_root

#: The names the files of the chunks have, in the work folder of the job.
CHUNK_PATTERN = "chunk-%04d.mp4"
CHUNK_GLOB = "chunk-*.mp4"

#: The quality of a chunk before ComfyUI reads it: high, because the
#: chunk is made bigger and the loss would be made bigger with it.
SPLIT_CRF = "12"

#: The quality of the finished clip, where this studio encodes it itself.
FINAL_CRF = "18"


def _binary(binary: str) -> str:
    return str(Path(binary).resolve())


def _rate(fps: tuple[int, int]) -> str:
    numerator, denominator = fps
    if numerator <= 0 or denominator <= 0:
        raise ValueError("the frame rate is not valid")
    return f"{numerator}/{denominator}"


def chunk_count(total_frames: int, frames: int) -> int:
    """How many chunks a clip of that many frames is cut into."""

    if total_frames <= 0 or frames <= 0:
        raise ValueError("a clip and a chunk have at least one frame")
    return -(-int(total_frames) // int(frames))


def split_arguments(
    binary: str,
    source: Path,
    folder: Path,
    *,
    frames: int,
    total_frames: int,
    fps: tuple[int, int],
    root: Path,
) -> list[str]:
    """The ffmpeg call that cuts a clip into chunks of ``frames`` frames.

    The last chunk holds what is left. The sound is dropped (``-an``): it
    is put back from the original clip at the end.
    """

    count = chunk_count(total_frames, frames)
    source_path = inside_root(root, source)
    target = inside_root(root, folder / CHUNK_PATTERN)
    cuts = ",".join(str(index * int(frames)) for index in range(1, count))
    arguments = [
        _binary(binary),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source_path),
        "-an",
        "-map",
        "0:v:0",
        # An odd side cannot be yuv420p: it loses one pixel, never more.
        "-vf",
        "crop=trunc(iw/2)*2:trunc(ih/2)*2",
        "-fps_mode",
        "cfr",
        "-r",
        _rate(fps),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "veryfast",
        "-crf",
        SPLIT_CRF,
        "-g",
        str(int(frames)),
        "-keyint_min",
        str(int(frames)),
        "-sc_threshold",
        "0",
        "-f",
        "segment",
    ]
    if cuts:
        arguments += ["-segment_frames", cuts]
    else:
        arguments += ["-segment_time", "100000"]
    arguments += ["-reset_timestamps", "1", str(target)]
    return arguments


def join_list(chunks: Sequence[Path], listing: Path, *, root: Path) -> list[str]:
    """The lines of the list file the concat demuxer reads."""

    lines = []
    for chunk in chunks:
        path = inside_root(root, chunk)
        text = str(path)
        if "'" in text or "\n" in text:
            raise ValueError("a chunk path may not hold a quote or a new line")
        lines.append(f"file '{text}'")
    inside_root(root, listing)
    return lines


def join_arguments(
    binary: str, listing: Path, target: Path, *, root: Path
) -> list[str]:
    """The ffmpeg call that puts the bigger chunks one after the other."""

    return [
        _binary(binary),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(inside_root(root, listing)),
        "-map",
        "0:v:0",
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(inside_root(root, target)),
    ]


def mux_arguments(
    binary: str,
    picture: Path,
    original: Path,
    target: Path,
    *,
    root: Path,
    reencode_sound: bool = False,
) -> list[str]:
    """The ffmpeg call that puts the sound of the original clip back.

    The sound is copied. A sound that an mp4 cannot hold as it is (the
    caller asks for it after a failed copy) is made AAC instead.
    """

    sound = (
        ["-c:a", "aac", "-b:a", "192k"] if reencode_sound else ["-c:a", "copy"]
    )
    return [
        _binary(binary),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(inside_root(root, picture)),
        "-i",
        str(inside_root(root, original)),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        *sound,
        "-shortest",
        "-movflags",
        "+faststart",
        str(inside_root(root, target)),
    ]


def progress_words(piece: int, pieces: int, finished_s: list[float]) -> str:
    """Say which piece is being made and, once one is done, the time left.

    ``piece`` is the one now in ComfyUI (counted from 1) and ``finished_s``
    holds how long every finished piece took. The time left is the average
    of the finished pieces times the pieces still to make, this one
    included. Nothing is promised before the first piece has finished.
    """

    words = f"Piece {piece} of {pieces}"
    times = [value for value in finished_s if value >= 0]
    left = pieces - piece + 1
    if not times or left < 1:
        return words
    remaining = sum(times) / len(times) * left
    if remaining < 60:
        return f"{words}, under a minute left"
    return f"{words}, about {math.ceil(remaining / 60)} min left"
