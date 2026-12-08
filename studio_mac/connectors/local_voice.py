"""The voice of a sound on its own: the rest of it taken away.

One sound or one video goes in. A sound makes the voice alone and what
was taken away. A video first makes its soundtrack, then makes those
same two cleaned sounds unless the job asks for just the soundtrack.

The work is made on this Mac, in a venv of its own: the model it needs
is heavy, and the venv of the studio stays small. The venv is beside the
venv of the studio, under the data root of this Mac:

    <data root>/voice-venv

``scripts/install_voice_isolator.sh`` makes it. Until it is there the
soundtrack-only choice still works, while cleaning explains how to add
the isolator.

Nothing is ever handed to a shell. Every call is a list of arguments,
and every path in it is a file of the job's own folder or the file that
is written. What the programs say is never kept: only the exit code is
logged, and the files are the only thing that is written.

A failure is said in the words of this studio, including the plain
"This video has no sound." for a video without an audio stream.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from studio_mac import host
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
    VOICE_SAMPLE_RATE,
    ffmpeg_binary,
    sound_arguments,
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

LOGGER = get_logger("studio_mac.connectors.local_voice")

#: The name of the connector.
CONNECTOR_ID = "local_voice"

#: The name the operator reads.
LABEL = "Clean voice (this Mac)"

#: The name of the tool.
CAPABILITY_ID = "voice_clean"

#: The name of the engine that does the work.
ENGINE_ID = "voice_isolator"

#: How long the work may take before the job is given up on.
TIMEOUT_S = 3600.0

#: The rate every sound is read at.
SAMPLE_RATE = VOICE_SAMPLE_RATE

#: How many channels every sound is read with.
CHANNELS = 1

#: The name of the file the sound of the job is read into.
SOURCE_NAME = "in.wav"

#: The name of the file the voice alone is written to.
VOICE_NAME = "voice.wav"

#: The name of the file what was taken away is written to.
BACKGROUND_NAME = "background.wav"

#: The voice with its long pauses taken out, before it takes the voice's place.
TIGHT_NAME = "voice-tight.wav"

#: The words a cleaning job shows when the voice venv is not there.
NOT_SET_UP = "Run scripts/install_voice_isolator.sh to set up Clean voice."

#: The words the tile shows when this Mac has no ffmpeg.
NO_FFMPEG = "This Mac has no ffmpeg, so Clean voice cannot run."

#: The words said when the sound of the job could not be read.
NOT_READ = "That sound could not be read."

#: The words said when a video carries no sound track.
NO_SOUND = "This video has no sound."

#: The words said when the voice could not be taken out of the sound.
NOT_CLEANED = "That sound could not be cleaned."

#: The words said when the people in a sound could not be found.
NO_SPEAKERS = "No one was heard speaking."

#: The words said when finding each person has not been set up.
SPEAKERS_NOT_SET_UP = "One track per person is not set up on this Mac yet."


def voice_venv_path(settings: Settings) -> Path:
    """Where the venv of the voice of this Mac is.

    It sits beside the venv of the studio: both live under the data root
    of this Mac, and the studio never puts a torch into its own venv.
    """

    return Path(settings.data_root) / "voice-venv"


def voice_binary(venv: Path) -> Path:
    """The program that takes the voice out of a sound."""

    if host.is_windows():
        return Path(venv) / "Scripts" / "voice-isolate.exe"
    return Path(venv) / "bin" / "voice-isolate"


def speakers_ready(venv: Path) -> bool:
    """Whether finding each person is ready in the voice venv."""

    packages = Path(venv) / "lib"
    pyannote = any(
        (site / "pyannote" / "audio").is_dir()
        for site in packages.glob("python3*/site-packages")
    )
    if not pyannote:
        return False
    cache = os.environ.get("HF_HUB_CACHE")
    if cache:
        hub = Path(cache).expanduser()
    else:
        home = os.environ.get("HF_HOME")
        hub = Path(home).expanduser() / "hub" if home else (
            Path.home() / ".cache" / "huggingface" / "hub"
        )
    return (
        hub / "models--pyannote--speaker-diarization-community-1"
    ).is_dir()


class LocalVoiceConnector:
    """A soundtrack or cleaned voice, made on this Mac."""

    def __init__(
        self,
        *,
        settings: Settings,
        ffmpeg: str | None = None,
        venv: Path | None = None,
    ) -> None:
        self._settings = settings
        self._ffmpeg = ffmpeg or ffmpeg_binary() or ""
        self._venv = Path(venv) if venv is not None else voice_venv_path(settings)
        #: The files each job made, by job id.
        self._outputs: dict[str, list[tuple[Path, str]]] = {}
        #: What each job made, by job id.
        self._results: dict[str, dict[str, Any]] = {}
        #: The program of each job that is running, by job id.
        self._processes: dict[str, Any] = {}

    # -- the public state ---------------------------------------------------

    @property
    def spec(self) -> ConnectorSpec:
        """The public state of the cleaned voice of this Mac."""

        reason = self._missing_ffmpeg()
        ready = reason is None
        return ConnectorSpec(
            id=CONNECTOR_ID,
            label=LABEL,
            kind=ConnectorKind.LOCAL,
            privacy_class=PrivacyClass.LOCAL_ONLY,
            capabilities=(_voice_capability(),),
            configured=ready,
            enabled=ready,
            key_present=False,
            concurrency=1,
            poll_timeout_s=TIMEOUT_S,
            cost_hint="Free · on this Mac",
            latency_hint="A minute or two",
            health=ConnectorState.ACTIVE if ready else ConnectorState.NOT_SET_UP,
            health_reason=reason,
            speakers_ready=speakers_ready(self._venv),
        )

    def _missing_ffmpeg(self) -> str | None:
        """Why even a soundtrack cannot be read on this Mac."""

        if not self._ffmpeg:
            return NO_FFMPEG
        return None

    # -- the four methods a service has -------------------------------------

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """Take the voice out of the sound of the job."""

        reason = self._missing_ffmpeg()
        if reason is not None:
            raise StudioMacError(
                "connector_not_configured", reason, status=409, public=True
            )
        source = self._one_input(context)
        folder = Path(context.artifact_dir)
        folder.mkdir(parents=True, exist_ok=True)
        sound = folder / SOURCE_NAME
        voice = folder / VOICE_NAME
        background = folder / BACKGROUND_NAME
        sound_only = (
            source.media_type == "video" and context.request.voice_mode == "sound"
        )
        split_people = context.request.voice_mode == "speakers"
        if split_people and not speakers_ready(self._venv):
            raise StudioMacError(
                "connector_not_configured",
                SPEAKERS_NOT_SET_UP,
                status=409,
                public=True,
            )
        if not sound_only and not voice_binary(self._venv).is_file():
            raise StudioMacError(
                "connector_not_configured", NOT_SET_UP, status=409, public=True
            )

        # Every sound is read the same way: one channel, 48 kHz, a wav.
        # A video is read without its picture, and a sound that is not a
        # wav yet is read as one.
        code = await self._run(
            extract_arguments(self._ffmpeg, self._inside(context, source), sound),
            context.job_id,
        )
        if code != 0:
            raise _failed(NO_SOUND if source.media_type == "video" else NOT_READ)

        if sound_only:
            made = [(sound, "audio/wav")]
            result = {
                "operation": CAPABILITY_ID,
                "source_ids": [source.source_id],
                "source_artifacts": [source.artifact_id],
                "files": [sound.name],
            }
            self._outputs[context.job_id] = made
            self._results[context.job_id] = result
            return SubmitResult(external_id=context.job_id)

        code = await self._run(
            isolate_arguments(
                voice_binary(self._venv), sound, voice, background
            ),
            context.job_id,
        )
        if code != 0:
            raise _failed(NOT_CLEANED)

        if context.request.voice_mode == "tight":
            tight = folder / TIGHT_NAME
            code = await self._run(
                pauses_arguments(self._ffmpeg, voice, tight), context.job_id
            )
            if code != 0:
                raise _failed(NOT_CLEANED)
            tight.replace(voice)

        people: list[Path] = []
        if split_people:
            helper = Path(__file__).resolve().parent.parent / "voice_speakers.py"
            code = await self._run(
                speakers_arguments(
                    self._venv / "bin" / "python", helper, voice, folder
                ),
                context.job_id,
            )
            if code != 0:
                raise _failed(NOT_CLEANED)
            people = [
                folder / f"person-{number}.wav"
                for number in range(1, 9)
                if (folder / f"person-{number}.wav").is_file()
            ]
            for working in (voice, sound):
                try:
                    working.unlink()
                except OSError:
                    pass
            if not people:
                raise _failed(NO_SPEAKERS)

        made: list[tuple[Path, str]] = []
        if split_people:
            made.extend((person, "audio/wav") for person in people)
        elif source.media_type == "video":
            made.append((sound, "audio/wav"))
        else:
            # For an audio input the converted working copy is not a
            # result: the two established cleaned sounds remain the only
            # outputs.
            try:
                sound.unlink()
            except OSError:
                pass
        if not split_people:
            made.append((voice, "audio/wav"))
        made.append((background, "audio/wav"))

        result = {
            "operation": CAPABILITY_ID,
            "source_ids": [source.source_id],
            "source_artifacts": [source.artifact_id],
            # Job results are stored as JSON. Keep only portable file names
            # there; the full paths remain in the connector's transient
            # output table until fetch moves the files into owned storage.
            "files": [path.name for path, _mime in made],
        }
        self._outputs[context.job_id] = made
        self._results[context.job_id] = result
        return SubmitResult(external_id=context.job_id)

    async def poll(self, external_id: str) -> PollResult:
        """The sound is made when it is made: there is nothing to wait for."""

        result = self._results.get(external_id)
        if result is None:
            return PollResult(
                state=JobState.FAILED,
                error_code="voice_failed",
                error_message=friendly_message("voice_failed"),
            )
        return PollResult(state=JobState.COMPLETED, result=result)

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """The files of the job, taken into the job's own folder."""

        made = self._outputs.pop(external_id, None)
        if not made:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        destination.mkdir(parents=True, exist_ok=True)
        files: list[Path] = []
        mimes: list[str] = []
        for index, (path, mime) in enumerate(made):
            target = destination / f".incoming-{index}{path.suffix}"
            if target.exists():
                target.unlink()
            shutil.move(str(path), str(target))
            files.append(target)
            mimes.append(mime)
        return FetchResult(
            files=tuple(files), mime_types=tuple(mimes), result=dict(result or {})
        )

    async def cancel(self, external_id: str) -> None:
        """Stop the program of a job that was called off."""

        process = self._processes.pop(external_id, None)
        if process is None:
            return
        try:
            process.terminate()
        except (ProcessLookupError, OSError):
            return

    # -- the helpers --------------------------------------------------------

    def _one_input(self, context: SubmitContext) -> StagedInput:
        """The one sound or one clip of the job."""

        items = [
            item
            for item in context.inputs
            if item.role in (JobInputRole.AUDIO, JobInputRole.SOURCE_VIDEO)
        ]
        if len(items) != 1:
            raise StudioMacError(
                "invalid_request",
                "Clean voice takes one sound or one clip.",
                status=422,
                field="inputs",
                public=True,
            )
        return items[0]

    def _inside(self, context: SubmitContext, item: StagedInput) -> Path:
        """The path of a staged input, when it is a file of the job.

        A sound of another job is never read: every file of a call is
        inside the folder of the job that asked for it.
        """

        target = Path(item.path).resolve()
        root = Path(context.artifact_dir).resolve()
        if target == root or root not in target.parents:
            raise StudioMacError(
                "invalid_request",
                "That sound is not part of this job.",
                status=422,
                field="inputs",
                public=True,
            )
        return target

    async def _run(self, arguments: list[str], job_id: str) -> int:
        """One call, and the code it ended with.

        What the program says goes nowhere: only the exit code is kept,
        and it is logged. The files are the only thing that is written.
        """

        def remember(process: Any) -> None:
            self._processes[job_id] = process

        try:
            return await run_program(
                arguments, timeout_s=TIMEOUT_S, process_started=remember
            )
        finally:
            self._processes.pop(job_id, None)


def maybe_voice_connector(settings: Settings) -> LocalVoiceConnector:
    """The cleaned voice of this Mac.

    The connector is here even when the venv of the voice is not: the
    studio then shows the tile with the words that say how to make it.
    """

    return LocalVoiceConnector(settings=settings)


def extract_arguments(binary: str, source: Path, target: Path) -> list[str]:
    """The ffmpeg call that reads a sound or a clip as a mono wav.

    The picture of a clip is left behind, and the sound is one channel
    of 48 kHz: that is what the model of the voice reads.
    """

    return sound_arguments(
        binary,
        source,
        target,
        sample_rate=SAMPLE_RATE,
        channels=CHANNELS,
    )


def pauses_arguments(binary: str, voice: Path, target: Path) -> list[str]:
    """The ffmpeg call that takes the long pauses out of a clean voice.

    A gap longer than 0.6 s is cut down to a quarter of a second, so the
    sentences still breathe. The voice is clean already, so -40 dB is quiet.
    """

    return [
        str(binary), "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(voice),
        "-af", "silenceremove=stop_periods=-1:stop_duration=0.6"
        ":stop_threshold=-40dB:stop_silence=0.25",
        str(target),
    ]


def isolate_arguments(
    binary: Path, source: Path, voice: Path, background: Path
) -> list[str]:
    """The call that takes the voice out of the sound.

    The words are never in it: only the four files of the job are, and
    the program is called with them in the order it expects.
    """

    return [
        str(binary),
        str(source),
        str(voice),
        "--background",
        str(background),
    ]


def speakers_arguments(
    python: Path, helper: Path, voice: Path, outdir: Path
) -> list[str]:
    """The call that gives each person their own track."""

    return [str(python), str(helper), str(voice), str(outdir)]


async def run_program(
    arguments: Sequence[str],
    *,
    timeout_s: float = TIMEOUT_S,
    process_started: Callable[[asyncio.subprocess.Process], None] | None = None,
) -> int:
    """Run one argv-only program and return only its exit code.

    Nothing is handed to a shell, and what the program prints goes
    nowhere: only the code it ended with comes back.
    """

    try:
        process = await asyncio.create_subprocess_exec(
            *arguments,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        LOGGER.error("the program could not be started: %s", type(exc).__name__)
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
        LOGGER.error("the program took too long")
        return 1
    code = int(process.returncode or 0)
    LOGGER.info("the program finished with exit code %s", code)
    return code


# -- internals ---------------------------------------------------------------


def _failed(words: str) -> StudioMacError:
    """One public refusal from the local sound work."""

    return StudioMacError("voice_failed", words, status=422, public=True)


def _voice_capability() -> CapabilitySpec:
    """The cleaned voice: one sound or one video."""

    return CapabilitySpec(
        id=CAPABILITY_ID,
        media_type=MediaType.AUDIO,
        min_refs=1,
        max_refs=1,
        engines=(
            EngineSpec(
                id=ENGINE_ID,
                label="Voice isolator",
                capabilities=frozenset({CAPABILITY_ID}),
                sizes=(),
                min_refs=1,
                max_refs=1,
            ),
        ),
        operation=Operation.VOICE_CLEAN,
        # The job takes a sound or a video, never both: the tool says so
        # in the screen, and the connector says it again in plain words.
        required_roles=frozenset(),
        optional_roles=frozenset({JobInputRole.AUDIO, JobInputRole.SOURCE_VIDEO}),
        input_slots=(
            InputSlot(role=JobInputRole.AUDIO, required=False, max_count=1),
            InputSlot(role=JobInputRole.SOURCE_VIDEO, required=False, max_count=1),
        ),
        max_reference_images=0,
        max_reference_videos=1,
        models=(ModelSpec(id=ENGINE_ID, engine_id=ENGINE_ID),),
        submission_mode=SubmissionMode.ASYNC,
        prompt_required=False,
        free=True,
    )
