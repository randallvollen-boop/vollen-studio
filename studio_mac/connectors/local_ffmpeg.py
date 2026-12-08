"""ffmpeg on this Mac: clips joined, trimmed and made into pictures.

Four operations live here, and all of them are made on this Mac, with
the ffmpeg that is on it:

* **join** puts two to ten clips one after the other, as one clip;
* **trim** keeps the part of a clip between two seconds;
* **frame** takes the last picture of a clip, or one at a second;
* **title_card** makes the clip of a title card from the clip of its
  pictures.

The connector is here only when this Mac has ffmpeg. Without it the two
modes do not appear at all: the studio never shows a tool it cannot
run.

Nothing is ever handed to a shell. Every call is a list of arguments,
and every path in it is a file of the job's own folder or the file that
is written. The words of a job never reach a command line: the only
numbers that do are the seconds of a trim or frame, and this code writes
them.

The answer of ffmpeg is never kept: it goes to nothing, and only the
exit code is logged. A failure is said in the words of this studio:
"That clip could not be joined.", "That clip could not be trimmed.",
"That frame could not be taken." or "That title card could not be made."
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence

from studio_mac.config import Settings
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    StagedInput,
    SubmitContext,
    SubmitResult,
)
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.ffmpeg_tools import (
    FFMPEG_TIMEOUT_S,
    Probe,
    ffmpeg_binary,
    ffprobe_binary,
    inside_root,
    probe_video,
    run_ffmpeg,
    seconds_text,
    trim_arguments as trim_arguments,
    trim_clip,
)
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInputRole,
    JobState,
    MediaType,
    Operation,
    PrivacyClass,
)
from studio_mac.registry import (
    CapabilitySpec,
    ConnectorSpec,
    EngineSpec,
    InputSlot,
    ModelSpec,
    SubmissionMode,
)

LOGGER = get_logger("studio_mac.connectors.local_ffmpeg")

#: The name of the connector.
CONNECTOR_ID = "local_ffmpeg"

#: The name the operator reads.
LABEL = "This Mac (ffmpeg)"

#: The fewest clips one join may carry.
MIN_JOIN_CLIPS = 2

#: The most clips one join may carry.
MAX_JOIN_CLIPS = 10

#: How long ffmpeg may take before the clip is given up on.
TIMEOUT_S = FFMPEG_TIMEOUT_S

#: The rate every joined clip is made in.
JOIN_FPS = 24

#: The sound every clip of a join carries.
AUDIO_RATE = 48000

#: The name the clip of a title card is written under.
TITLE_CARD_NAME = "title-card.mp4"


class LocalFfmpegConnector:
    """The clip tools of this Mac: joins, trims and frames."""

    def __init__(self, *, settings: Settings, ffmpeg: str | None = None) -> None:
        self._settings = settings
        self._ffmpeg = ffmpeg or ffmpeg_binary() or ""
        self._ffprobe = ffprobe_binary(self._ffmpeg)
        #: The file each job wrote, by job id.
        self._outputs: dict[str, Path] = {}
        #: What each job made, by job id.
        self._results: dict[str, dict[str, Any]] = {}
        #: The ffmpeg of each job that is running, by job id.
        self._processes: dict[str, Any] = {}

    # -- the public state ---------------------------------------------------

    @property
    def spec(self) -> ConnectorSpec:
        """The public state of the clip tools of this Mac."""

        return _ffmpeg_spec()

    # -- the four methods a service has -------------------------------------

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """Make the clip or picture: join, trim, or take a frame."""
        async def stop_when_cancelled() -> None:
            while not context.cancelled():
                await asyncio.sleep(0.05)
            await self.cancel(context.job_id)

        watcher = asyncio.create_task(stop_when_cancelled())
        try:
            operation = str(context.request.capability)
            if operation == Operation.JOIN:
                return await self._join(context)
            if operation == Operation.TRIM:
                return await self._trim(context)
            if operation == Operation.FRAME:
                return await self._frame(context)
            if operation == Operation.ADD_SOUND:
                return await self._add_sound(context)
            if operation == Operation.TITLE_CARD:
                return await self._title_card(context)
            raise StudioMacError(
                "unsupported_capability",
                friendly_message("unsupported_capability"),
                status=422,
                field="capability",
            )
        finally:
            watcher.cancel()

    async def poll(self, external_id: str) -> PollResult:
        """The clip is made when it is made: there is nothing to wait for."""

        result = self._results.get(external_id)
        if result is None:
            return PollResult(
                state=JobState.FAILED,
                error_code="video_failed",
                error_message=friendly_message("video_failed"),
            )
        return PollResult(state=JobState.COMPLETED, result=result)

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """The finished clip or picture, taken into the job's own folder."""

        source = self._outputs.pop(external_id, None)
        if source is None or not source.is_file():
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        destination.mkdir(parents=True, exist_ok=True)
        picture = str(result.get("operation") or "") == Operation.FRAME
        target = destination / (".incoming-0.png" if picture else ".incoming-0.mp4")
        if target.exists():
            target.unlink()
        shutil.move(str(source), str(target))
        return FetchResult(
            files=(target,),
            mime_types=("image/png" if picture else "video/mp4",),
            result=dict(result or {}),
        )

    async def cancel(self, external_id: str) -> None:
        """Stop the ffmpeg of a job that was called off."""

        process = self._processes.pop(external_id, None)
        if process is None:
            return
        try:
            process.terminate()
        except (ProcessLookupError, OSError):
            return
        try:
            await asyncio.wait_for(process.wait(), timeout=5.0)
        except (asyncio.TimeoutError, ProcessLookupError, OSError):
            pass

    # -- the join -----------------------------------------------------------

    async def _join(self, context: SubmitContext) -> SubmitResult:
        """Put the clips of the job one after the other."""

        clips = self._clips(context)
        if not MIN_JOIN_CLIPS <= len(clips) <= MAX_JOIN_CLIPS:
            raise StudioMacError(
                "invalid_request",
                f"A join takes {MIN_JOIN_CLIPS} to {MAX_JOIN_CLIPS} clips.",
                status=422,
                field="inputs",
                public=True,
            )
        facts = [await self._facts(clip) for clip in clips]
        sources = [self._inside(context, clip.path) for clip in clips]
        target = self._output_path(context, "joined.mp4")
        code = await self._run(
            join_arguments(self._ffmpeg, sources, facts, target), context.job_id
        )
        if code != 0:
            raise _failed("join")
        result = {
            "operation": "join",
            "source_ids": [clip.source_id for clip in clips],
            "source_artifacts": [clip.artifact_id for clip in clips],
            "duration": await self._duration_s(target),
        }
        self._outputs[context.job_id] = target
        self._results[context.job_id] = result
        return SubmitResult(external_id=context.job_id)

    # -- the trim -----------------------------------------------------------

    async def _trim(self, context: SubmitContext) -> SubmitResult:
        """Keep the part of a clip between two seconds."""

        clips = self._clips(context)
        if len(clips) != 1:
            raise StudioMacError(
                "invalid_request",
                "A trim takes one clip.",
                status=422,
                field="inputs",
                public=True,
            )
        request = context.request
        start = request.trim_start_s
        end = request.trim_end_s
        if start is None or end is None:
            raise StudioMacError(
                "invalid_request",
                "A trim needs a start and an end.",
                status=422,
                field="trim_end_s",
                public=True,
            )
        if end <= start:
            raise StudioMacError(
                "invalid_request",
                "The end of a trim must be after its start.",
                status=422,
                field="trim_end_s",
                public=True,
            )
        facts = await self._facts(clips[0])
        if facts is not None and facts.duration_ms:
            length = facts.duration_ms / 1000.0
            if end > length:
                raise StudioMacError(
                    "invalid_request",
                    "The end of a trim must be inside the clip.",
                    status=422,
                    field="trim_end_s",
                    public=True,
                )
        source = self._inside(context, clips[0].path)
        target = self._output_path(context, "trimmed.mp4")
        try:
            code = await trim_clip(
                binary=self._ffmpeg,
                source=source,
                target=target,
                start=start,
                end=end,
                root=context.artifact_dir,
                timeout_s=TIMEOUT_S,
                process_started=lambda process: self._processes.__setitem__(
                    context.job_id, process
                ),
            )
        except ValueError:
            raise StudioMacError(
                "invalid_request",
                "The trim range is not valid.",
                status=422,
                field="trim_end_s",
                public=True,
            ) from None
        finally:
            self._processes.pop(context.job_id, None)
        if code != 0:
            raise _failed("trim")
        result = {
            "operation": "trim",
            "source_ids": [clips[0].source_id],
            "source_artifacts": [clips[0].artifact_id],
            "duration": await self._duration_s(target),
        }
        self._outputs[context.job_id] = target
        self._results[context.job_id] = result
        return SubmitResult(external_id=context.job_id)

    # -- the frame ----------------------------------------------------------

    async def _frame(self, context: SubmitContext) -> SubmitResult:
        """Take the last picture of one clip, or a picture at a second."""

        clips = self._clips(context)
        if len(clips) != 1:
            raise StudioMacError(
                "invalid_request",
                "A frame takes one clip.",
                status=422,
                field="inputs",
                public=True,
            )
        at_seconds = context.request.at_seconds
        facts = await self._facts(clips[0])
        if (
            at_seconds is not None
            and facts is not None
            and facts.duration_ms
            and at_seconds > facts.duration_ms / 1000.0
        ):
            raise StudioMacError(
                "invalid_request",
                "That time is past the end of the clip.",
                status=422,
                field="at_seconds",
                public=True,
            )
        source = self._inside(context, clips[0].path)
        target = self._output_path(context, "frame.png")
        try:
            arguments = frame_arguments(
                self._ffmpeg,
                source,
                target,
                at_seconds=at_seconds,
                root=context.artifact_dir,
            )
        except ValueError:
            raise StudioMacError(
                "invalid_request",
                "The frame time is not valid.",
                status=422,
                field="at_seconds",
                public=True,
            ) from None
        code = await self._run(arguments, context.job_id)
        if code != 0:
            raise _failed("frame")
        result = {
            "operation": "frame",
            "source_ids": [clips[0].source_id],
            "source_artifacts": [clips[0].artifact_id],
        }
        self._outputs[context.job_id] = target
        self._results[context.job_id] = result
        return SubmitResult(external_id=context.job_id)

    # -- add sound --------------------------------------------------------

    async def _add_sound(self, context: SubmitContext) -> SubmitResult:
        """Put one sound into one clip, keeping the picture stream intact."""

        clips = self._clips(context)
        sounds = [item for item in context.inputs if item.role is JobInputRole.AUDIO]
        if len(clips) != 1 or len(sounds) != 1:
            raise StudioMacError(
                "invalid_request",
                "Adding sound needs one clip and one sound.",
                status=422,
                field="inputs",
                public=True,
            )
        clip = self._inside(context, clips[0].path)
        sound = self._inside(context, sounds[0].path)
        facts = await self._facts(clips[0])
        if facts is None:
            raise _failed("add_sound")
        target = self._output_path(context, "soundtrack.mp4")
        request = context.request
        try:
            arguments = add_sound_arguments(
                self._ffmpeg,
                clip,
                sound,
                target,
                root=context.artifact_dir,
                start_s=request.sound_start_s,
                volume=request.sound_volume,
                mode=request.sound_mode,
                clip_has_audio=facts.has_audio,
            )
        except ValueError:
            raise _failed("add_sound") from None
        code = await self._run(arguments, context.job_id)
        if code != 0:
            raise _failed("add_sound")
        result = {
            "operation": "add_sound",
            "source_ids": [clips[0].source_id, sounds[0].source_id],
            "source_artifacts": [clips[0].artifact_id, sounds[0].artifact_id],
            "sound_mode": request.sound_mode,
            "sound_start_s": request.sound_start_s,
            "sound_volume": request.sound_volume,
            "duration": await self._duration_s(target),
        }
        self._outputs[context.job_id] = target
        self._results[context.job_id] = result
        return SubmitResult(external_id=context.job_id)

    # -- the title card ------------------------------------------------------

    async def _title_card(self, context: SubmitContext) -> SubmitResult:
        """Make the clip of a title card.

        The clip that rides the job is the lossless one, made of the
        pictures of the card. This makes the clip the gallery shows.
        """

        clips = self._clips(context)
        if len(clips) != 1:
            raise StudioMacError(
                "invalid_request",
                "A title card takes one clip.",
                status=422,
                field="inputs",
                public=True,
            )
        source = self._inside(context, clips[0].path)
        facts = await self._facts(clips[0])
        target = self._output_path(context, TITLE_CARD_NAME)
        code = await self._run(
            title_card_arguments(
                self._ffmpeg,
                source,
                target,
                root=context.artifact_dir,
            ),
            context.job_id,
        )
        if code != 0:
            raise _failed("title_card")
        result = {
            "operation": "title_card",
            "source_ids": [clips[0].source_id],
            "source_artifacts": [clips[0].artifact_id],
            "frames": facts.frame_count if facts is not None else None,
            "duration": await self._duration_s(target),
        }
        self._outputs[context.job_id] = target
        self._results[context.job_id] = result
        return SubmitResult(external_id=context.job_id)

    # -- the helpers --------------------------------------------------------

    def _clips(self, context: SubmitContext) -> list[StagedInput]:
        """The clips of the job, in the order they were picked."""

        clips = [
            item for item in context.inputs if item.role is JobInputRole.SOURCE_VIDEO
        ]
        clips.sort(key=lambda item: item.ordinal)
        return clips

    def _inside(self, context: SubmitContext, path: Path) -> Path:
        """The path of a staged input, when it is a file of the job.

        A clip of another job is never read: every file of a call is
        inside the folder of the job that asked for it.
        """

        target = Path(path).resolve()
        root = Path(context.artifact_dir).resolve()
        if target == root or root not in target.parents:
            raise StudioMacError(
                "invalid_request",
                "That clip is not part of this job.",
                status=422,
                field="inputs",
                public=True,
            )
        return target

    def _output_path(self, context: SubmitContext, name: str) -> Path:
        """The file the clip is written to: in the job's own folder."""

        folder = Path(context.artifact_dir)
        folder.mkdir(parents=True, exist_ok=True)
        return (folder / name).resolve()

    async def _facts(self, clip: StagedInput) -> Probe | None:
        """What this Mac knows about a clip of the job."""

        facts = await probe_video(clip.path, ffprobe=self._ffprobe)
        return facts if facts is not None and facts.has_video else None

    async def _duration_s(self, path: Path) -> int | None:
        """The length of a made clip, when this Mac can measure it."""

        facts = await probe_video(path, ffprobe=self._ffprobe)
        if facts is None or not facts.duration_ms:
            return None
        return int(round(float(facts.duration_ms) / 1000.0))

    async def _run(self, arguments: list[str], job_id: str) -> int:
        """The ffmpeg call, and the code it ended with.

        What ffmpeg says goes nowhere: only the exit code is kept, and
        it is logged. The clip is the only thing that is written.
        """

        def remember(process: Any) -> None:
            self._processes[job_id] = process

        try:
            return await run_ffmpeg(
                arguments, timeout_s=TIMEOUT_S, process_started=remember
            )
        finally:
            self._processes.pop(job_id, None)


def maybe_ffmpeg_connector(settings: Settings) -> LocalFfmpegConnector | None:
    """The clip tools of this Mac, when this Mac has ffmpeg.

    None when there is no ffmpeg: the studio then shows no join and no
    trim, rather than a tool it cannot run.
    """

    binary = ffmpeg_binary()
    if not binary:
        return None
    return LocalFfmpegConnector(settings=settings, ffmpeg=binary)


def join_arguments(
    binary: str,
    sources: Sequence[Path],
    facts: Sequence[Probe | None],
    target: Path,
) -> list[str]:
    """The ffmpeg call that joins clips, as a list of arguments.

    Every clip is made the same way, so that they may be put one after
    the other: the size of the first clip with padding, one rate, one
    picture format and one sound. A clip without a sound is given a
    silent one of its own length.

    Nothing here is a shell: the arguments are a list, and the only
    paths in it are the clips of the job and the file that is written.
    """

    first = facts[0] if facts else None
    width = _even(first.width) if first is not None else None
    height = _even(first.height) if first is not None else None
    parts: list[str] = []
    for index, source in enumerate(sources):
        chain: list[str] = []
        if width and height:
            chain.append(
                f"scale={width}:{height}:force_original_aspect_ratio=decrease"
            )
            chain.append(f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
        chain.append("setsar=1")
        chain.append(f"fps={JOIN_FPS}")
        chain.append("format=yuv420p")
        parts.append(f"[{index}:v]{','.join(chain)}[v{index}]")
        parts.append(_audio_chain(index, facts[index]))
    labels = "".join(f"[v{index}][a{index}]" for index in range(len(sources)))
    parts.append(f"{labels}concat=n={len(sources)}:v=1:a=1[vout][aout]")
    arguments = [binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
    for source in sources:
        arguments.extend(["-i", str(source)])
    arguments.extend(["-filter_complex", ";".join(parts)])
    arguments.extend(
        [
            "-map",
            "[vout]",
            "-map",
            "[aout]",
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
            "-ar",
            str(AUDIO_RATE),
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(target),
        ]
    )
    return arguments


def frame_arguments(
    binary: str,
    source: Path,
    target: Path,
    *,
    at_seconds: float | None,
    root: Path,
) -> list[str]:
    """The ffmpeg call that takes one PNG picture from a clip."""

    source_path = inside_root(root, source)
    target_path = inside_root(root, target)
    arguments = [
        str(Path(binary).resolve()),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
    ]
    if at_seconds is None:
        arguments.extend(
            ["-sseof", "-1", "-i", str(source_path), "-update", "1", "-q:v", "1"]
        )
    else:
        arguments.extend(
            ["-ss", seconds_text(at_seconds), "-i", str(source_path), "-frames:v", "1"]
        )
    arguments.append(str(target_path))
    return arguments


def add_sound_arguments(
    binary: str,
    clip: Path,
    sound: Path,
    target: Path,
    *,
    root: Path,
    start_s: float,
    volume: float,
    mode: Literal["replace", "mix"],
    clip_has_audio: bool,
) -> list[str]:
    """Build the confined ffmpeg call that makes a clip's new soundtrack."""

    clip_path = inside_root(root, clip)
    sound_path = inside_root(root, sound)
    target_path = inside_root(root, target)
    delay_ms = int(round(float(seconds_text(start_s)) * 1000))
    gain = seconds_text(volume)
    if mode not in ("replace", "mix"):
        raise ValueError("the sound mode is not valid")
    new_sound = (
        f"[1:a:0]aresample={AUDIO_RATE},"
        "aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"volume={gain},adelay={delay_ms}:all=1,apad[new]"
    )
    filters = [new_sound]
    output = "[new]"
    if mode == "mix" and clip_has_audio:
        filters.insert(
            0,
            f"[0:a:0]aresample={AUDIO_RATE},"
            "aformat=sample_fmts=fltp:channel_layouts=stereo,apad[original]",
        )
        filters.append("[original][new]amix=inputs=2:duration=longest:normalize=0[mix]")
        output = "[mix]"
    return [
        binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(clip_path), "-i", str(sound_path),
        "-filter_complex", ";".join(filters),
        "-map", "0:v:0", "-map", output,
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
        "-ar", str(AUDIO_RATE), "-ac", "2", "-shortest", "-movflags", "+faststart",
        str(target_path),
    ]


def title_card_arguments(
    binary: str,
    source: Path,
    target: Path,
    *,
    root: Path,
) -> list[str]:
    """The ffmpeg call that makes the clip of a title card.

    The clip that rides the job is the lossless one, made of the pictures
    of the card. This makes the clip the gallery shows: H.264, yuv420p,
    and no sound. A title card has no sound.
    """

    source_path = inside_root(root, source)
    target_path = inside_root(root, target)
    return [
        str(Path(binary).resolve()),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source_path),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-an",
        "-movflags",
        "+faststart",
        str(target_path),
    ]


# -- internals ---------------------------------------------------------------


def _failed(operation: str) -> StudioMacError:
    """The one refusal of a clip or picture that could not be made."""

    if operation == "join":
        message = "That clip could not be joined."
    elif operation == "trim":
        message = "That clip could not be trimmed."
    elif operation == "add_sound":
        message = "That sound could not be added to the clip."
    elif operation == "title_card":
        message = "That title card could not be made."
    else:
        message = "That frame could not be taken."
    return StudioMacError(
        "video_failed",
        message,
        status=422,
        public=True,
    )


def _even(value: int | None) -> int | None:
    """A size that H.264 can carry: the even part of it."""

    if value is None:
        return None
    number = int(value)
    return number - (number % 2)


def _audio_chain(index: int, facts: Probe | None) -> str:
    """The sound of one clip of a join, as a piece of the graph.

    A clip with a sound keeps it. A clip without one is given a silent
    sound of its own length, so that the clips may be put one after the
    other.
    """

    if facts is not None and not facts.has_audio and facts.duration_ms:
        length = facts.duration_ms / 1000.0
        return (
            f"anullsrc=r={AUDIO_RATE}:cl=stereo:d={length:.3f},"
            "aformat=sample_fmts=fltp:channel_layouts=stereo"
            f"[a{index}]"
        )
    return (
        f"[{index}:a]aresample={AUDIO_RATE},"
        "aformat=sample_fmts=fltp:channel_layouts=stereo"
        f"[a{index}]"
    )


def _join_capability() -> CapabilitySpec:
    """The join: two to ten clips, one after the other."""

    return CapabilitySpec(
        id="join",
        media_type=MediaType.VIDEO,
        min_refs=MIN_JOIN_CLIPS,
        max_refs=MAX_JOIN_CLIPS,
        engines=(
            EngineSpec(
                id="ffmpeg",
                label="ffmpeg",
                capabilities=frozenset({"join"}),
                sizes=(),
                min_refs=MIN_JOIN_CLIPS,
                max_refs=MAX_JOIN_CLIPS,
            ),
        ),
        operation=Operation.JOIN,
        required_roles=frozenset({JobInputRole.SOURCE_VIDEO}),
        optional_roles=frozenset(),
        input_slots=(
            InputSlot(
                role=JobInputRole.SOURCE_VIDEO,
                required=True,
                max_count=MAX_JOIN_CLIPS,
            ),
        ),
        max_reference_images=0,
        max_reference_videos=MAX_JOIN_CLIPS,
        models=(ModelSpec(id="ffmpeg", engine_id="ffmpeg"),),
        submission_mode=SubmissionMode.ASYNC,
        prompt_required=False,
        free=True,
    )


def _trim_capability() -> CapabilitySpec:
    """The trim: the part of one clip between two seconds."""

    return CapabilitySpec(
        id="trim",
        media_type=MediaType.VIDEO,
        min_refs=1,
        max_refs=1,
        engines=(
            EngineSpec(
                id="ffmpeg",
                label="ffmpeg",
                capabilities=frozenset({"trim"}),
                sizes=(),
                min_refs=1,
                max_refs=1,
            ),
        ),
        operation=Operation.TRIM,
        required_roles=frozenset({JobInputRole.SOURCE_VIDEO}),
        optional_roles=frozenset(),
        input_slots=(
            InputSlot(role=JobInputRole.SOURCE_VIDEO, required=True, max_count=1),
        ),
        max_reference_images=0,
        max_reference_videos=1,
        models=(ModelSpec(id="ffmpeg", engine_id="ffmpeg"),),
        submission_mode=SubmissionMode.ASYNC,
        prompt_required=False,
        free=True,
    )


def _frame_capability() -> CapabilitySpec:
    """The frame: one picture from one clip."""

    return CapabilitySpec(
        id="frame",
        media_type=MediaType.IMAGE,
        min_refs=1,
        max_refs=1,
        engines=(
            EngineSpec(
                id="ffmpeg",
                label="ffmpeg",
                capabilities=frozenset({"frame"}),
                sizes=(),
                min_refs=1,
                max_refs=1,
            ),
        ),
        operation=Operation.FRAME,
        required_roles=frozenset({JobInputRole.SOURCE_VIDEO}),
        optional_roles=frozenset(),
        input_slots=(
            InputSlot(role=JobInputRole.SOURCE_VIDEO, required=True, max_count=1),
        ),
        max_reference_images=0,
        max_reference_videos=1,
        models=(ModelSpec(id="ffmpeg", engine_id="ffmpeg"),),
        submission_mode=SubmissionMode.ASYNC,
        prompt_required=False,
        free=True,
    )


def _add_sound_capability() -> CapabilitySpec:
    """Add or mix one sound into one finished clip."""

    return CapabilitySpec(
        id="add_sound",
        media_type=MediaType.VIDEO,
        min_refs=2,
        max_refs=2,
        engines=(
            EngineSpec(
                id="ffmpeg",
                label="ffmpeg",
                capabilities=frozenset({"add_sound"}),
                sizes=(),
                min_refs=2,
                max_refs=2,
            ),
        ),
        operation=Operation.ADD_SOUND,
        required_roles=frozenset({JobInputRole.SOURCE_VIDEO, JobInputRole.AUDIO}),
        optional_roles=frozenset(),
        input_slots=(
            InputSlot(role=JobInputRole.SOURCE_VIDEO, required=True, max_count=1),
            InputSlot(role=JobInputRole.AUDIO, required=True, max_count=1),
        ),
        max_reference_images=0,
        max_reference_videos=1,
        models=(ModelSpec(id="ffmpeg", engine_id="ffmpeg"),),
        submission_mode=SubmissionMode.ASYNC,
        prompt_required=False,
        free=True,
    )


def _title_card_capability() -> CapabilitySpec:
    """The title card: one clip made of the frames of a card."""

    return CapabilitySpec(
        id="title_card",
        media_type=MediaType.VIDEO,
        min_refs=1,
        max_refs=1,
        engines=(
            EngineSpec(
                id="ffmpeg",
                label="ffmpeg",
                capabilities=frozenset({"title_card"}),
                sizes=(),
                min_refs=1,
                max_refs=1,
            ),
        ),
        operation=Operation.TITLE_CARD,
        required_roles=frozenset({JobInputRole.SOURCE_VIDEO}),
        optional_roles=frozenset(),
        input_slots=(
            InputSlot(role=JobInputRole.SOURCE_VIDEO, required=True, max_count=1),
        ),
        max_reference_images=0,
        max_reference_videos=1,
        models=(ModelSpec(id="ffmpeg", engine_id="ffmpeg"),),
        submission_mode=SubmissionMode.ASYNC,
        prompt_required=False,
        free=True,
    )


def _ffmpeg_spec() -> ConnectorSpec:
    """The public state of the clip tools of this Mac."""

    return ConnectorSpec(
        id=CONNECTOR_ID,
        label=LABEL,
        kind=ConnectorKind.LOCAL,
        privacy_class=PrivacyClass.LOCAL_ONLY,
        capabilities=(
            _join_capability(), _trim_capability(), _frame_capability(),
            _add_sound_capability(), _title_card_capability(),
        ),
        configured=True,
        enabled=True,
        key_present=False,
        concurrency=1,
        poll_timeout_s=TIMEOUT_S,
        cost_hint="Free · on this Mac",
        latency_hint="A few seconds",
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )
