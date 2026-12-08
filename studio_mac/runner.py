"""The job runner: submit, poll, fetch, cancel - and restart recovery.

The state machine is fixed:

    queued -> submitted -> running -> fetching -> completed

Any exception that is not a cancellation ends the job as ``failed`` with a
code and a message that says nothing private. There is no cross-connector
fallback: a job either runs on the connector it was sent to, or it fails.

A connector that needs reference pictures finds them next to the job, in
``<artifacts_root>/<job_id>/``, named ``<role>-001``, ``<role>-002`` and so on, in the
order the request lists them.

The local services of this Mac share one queue lane. A job is admitted,
keeps its place in that lane, and waits until the lane reaches it. One
dispatcher keeps the Mac one thing at a time, and the place of a waiting
job is kept across a restart.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from studio_mac import ffmpeg_tools
from studio_mac import host
from studio_mac import refusal_log
from studio_mac import sizes
from studio_mac.characters import characters_of
from studio_mac.config import Settings
from studio_mac.connectors.base import (
    Connector,
    PollResult,
    StagedInput,
    SubmitContext,
)
from studio_mac.db import transaction
from studio_mac.errors import StudioMacError, friendly_message, sanitize_exception
from studio_mac.families import (
    effective_max_refs,
    family_of,
    pose_megapixels_of,
)
from studio_mac.logging_setup import get_logger
from studio_mac.loras import (
    LORA_FAMILIES,
    LoraRecord,
    LoraRepository,
    loras_of_request,
    prompt_with_triggers,
)
from studio_mac.models import (
    OFFBOX_PRIVACY_CLASSES,
    CharacterUse,
    ConnectorKind,
    ConnectorState,
    JobInput,
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    LoraUse,
    MediaType,
    Operation,
    ReferenceInput,
    parse_gallery_picture_id,
)
from studio_mac.covers import (
    COVER_KIND_PROMPT,
    COVER_TOOL_IDS,
    COVER_TOOL_ID_SET,
    PresetCoverStore,
    save_cover,
)
from studio_mac.pose_maker import POSE_MAKER_TOOL_ID, save_pose_picture
from studio_mac.registry import (
    ConnectorRegistry,
    ConnectorSpec,
    IMAGE_ROLES,
    RoleError,
    role_media,
    slot_counts,
    validate_input_roles,
)
from studio_mac.repositories import (
    ArtifactsRepository,
    AssetsRepository,
    CostLedgerRepository,
    JobRecord,
    MAC_LANE,
    lane_of,
    JobsRepository,
    ProviderRequestsRepository,
)
from studio_mac.videos import ReferenceVideosRepository
from studio_mac.video_costs import (
    DEFAULT_PROVIDER_JOB_CAP_TICKS,
    DEFAULT_PROVIDER_MONTH_CAP_TICKS,
    DEFAULT_VIDEO_DURATION_S,
    DEFAULT_VIDEO_RESOLUTION,
    resolved_caps,
)

LOGGER = get_logger("studio_mac.runner")

#: Clean voice accepts a two-gigabyte source and may make a correspondingly
#: large WAV. Other connectors retain the repository's ordinary artifact cap.
CLEAN_VOICE_ARTIFACT_MAX_BYTES = 2 * 1024 * 1024 * 1024

#: The states a job may still move on from.
ACTIVE_STATES = frozenset(
    {JobState.QUEUED, JobState.SUBMITTED, JobState.RUNNING, JobState.FETCHING}
)

#: The longest the runner waits between two polls.
MAX_POLL_INTERVAL_S = 5.0

#: The longest the operator may make the runner wait between two polls.
MAX_CONFIGURED_POLL_INTERVAL_S = 60.0

#: The fields of a submit request. Anything else in a stored request is a
#: note this product keeps for itself.
REQUEST_FIELDS = frozenset(JobSubmitRequest.model_fields.keys())

#: What the Mac says when a size is outside the bounds it can draw.
LOCAL_SIZE_MESSAGE = (
    "That size is not one this Mac can make. Use a width and a height "
    "that are multiples of 32, between 256 and 2048."
)

#: The mark in the result of a job that says that its pose picture is in
#: the Pose library.
POSE_SAVED_KEY = "pose_saved"

#: The mark in the result of a job that says that its picture is the
#: cover of a saved prompt.
COVER_SAVED_KEY = "cover_saved"

#: How a kind of media is named in a plain sentence.
_MEDIA_ARTICLE: dict[str, str] = {
    "image": "an image",
    "video": "a video",
    "audio": "an audio file",
}


def _media_class(mime_type: str | None, path: Path | None = None) -> str:
    """What kind of media a file is: image, video or audio.

    The type the row says comes first; the bytes of the file settle it
    when the row says nothing.
    """

    text = str(mime_type or "").split(";")[0].strip().lower()
    if text.startswith("image/"):
        return "image"
    if text.startswith("video/"):
        return "video"
    if text.startswith("audio/"):
        return "audio"
    if path is None:
        return "unknown"
    try:
        with path.open("rb") as handle:
            head = handle.read(32)
    except OSError:
        return "unknown"
    return _sniffed_media(head)


async def _video_facts(path: Path) -> Any:
    """What ffprobe says about a fetched clip, or None when it cannot say."""

    try:
        return await ffmpeg_tools.probe_video(path)
    except Exception:  # noqa: BLE001 - a clip without a length is still a clip
        return None


def _artifact_media(mime_type: str | None, fallback: MediaType) -> MediaType:
    """The kind of media one artifact is, from the type of its file.

    A job may carry more than one kind: the cleaned voice of a clip is a
    sound and a clip at the same time. The type of the file says what
    each one of them is, and the kind of the job is the answer only when
    the file says nothing.
    """

    text = str(mime_type or "").split(";")[0].strip().lower()
    if text.startswith("image/"):
        return MediaType.IMAGE
    if text.startswith("video/"):
        return MediaType.VIDEO
    if text.startswith("audio/"):
        return MediaType.AUDIO
    if text.startswith("text/"):
        return MediaType.TEXT
    return fallback


def _sniffed_media(head: bytes) -> str:
    """What the first bytes of a file say it is."""

    if head.startswith(b"\x89PNG") or head.startswith(b"\xff\xd8\xff"):
        return "image"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image"
    if head[:4] == b"RIFF":
        # RIFF is a container: the name inside says what it holds.
        name = head[8:12]
        if name == b"WAVE":
            return "audio"
        if name == b"WEBP":
            return "image"
    if head[4:8] == b"ftyp":
        return "video"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "video"
    if head[:3] == b"ID3":
        return "audio"
    if len(head) > 1 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return "audio"
    return "unknown"


def _safe_suffix(path: Path) -> str:
    """The suffix of a file, when it is a plain one.

    Only a short word of letters and digits is kept: the name of a
    staged file never carries anything else.
    """

    suffix = path.suffix.lower()
    if len(suffix) < 2 or len(suffix) > 9:
        return ""
    if not suffix[1:].isalnum():
        return ""
    return suffix


def _place(source: Path, destination: Path) -> None:
    """Put a file next to the job.

    A link when the disk allows it, and a copy when it does not.
    """

    if destination.is_file():
        return
    try:
        os.link(source, destination)
        return
    except OSError:
        pass
    shutil.copyfile(source, destination)


def _file_sha256(path: Path) -> str:
    """The hash of the bytes of a file, read in pieces."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _place_and_hash(source: Path, destination: Path) -> str:
    """Copy one staged input and hash its complete durable bytes."""

    _place(source, destination)
    return _file_sha256(destination)


def _safe_message(exc: StudioMacError) -> str | None:
    """The message of a failure, when this studio wrote it itself.

    The words of the studio are safe to show: they name a role, a
    length or a file type, and nothing else. The words of a provider
    are not: they may carry the prompt back, so they are never shown.
    """

    return exc.message if exc.public else None


def _quote_failed(spec: ConnectorSpec) -> StudioMacError:
    """The failure a price that could not be had deserves.

    The job is refused before it is reserved: the words are the words
    of this studio, and nothing of the provider is in them.
    """

    name = str(spec.label or spec.id)
    return StudioMacError(
        "connector_unavailable",
        f"Could not get a price from {name} right now. Try again.",
        status=409,
        public=True,
    )


#: The failures of the request itself. A price that could not be had
#: because the request is wrong is not a failure of the price: the
#: request keeps its own words.
REQUEST_FAILURES: frozenset[str] = frozenset(
    {
        "invalid_request",
        "artifact_not_found",
        "payload_too_large",
        "unsupported_capability",
    }
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobRunner:
    """Runs the jobs and keeps their state."""

    def __init__(
        self,
        *,
        settings: Settings,
        registry: ConnectorRegistry,
        jobs: JobsRepository,
        artifacts: ArtifactsRepository,
        clock: Callable[[], datetime] = utc_now,
        assets: AssetsRepository | None = None,
        loras: LoraRepository | None = None,
        presets: Any | None = None,
        cover_stores: dict[str, Any] | None = None,
        preferences_provider: Callable[[], Any] | None = None,
        videos: ReferenceVideosRepository | None = None,
        provider_requests: ProviderRequestsRepository | None = None,
        cost_ledger: CostLedgerRepository | None = None,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._jobs = jobs
        self._artifacts = artifacts
        self._assets = assets
        # The saved prompts: the cover of a prompt is set when the job
        # that made it ends.
        self._presets = presets
        # Where the pictures of the other kinds of thing are kept: the
        # poses in words and the expressions.
        self._cover_stores = dict(cover_stores or {})
        # The operator's own LoRAs: the rows that say which file it is.
        self._loras = loras
        self._preferences_provider = preferences_provider
        # The clips of the Videos library: one of them may be the
        # source of a job.
        self._videos = videos
        # The requests that were given to a provider and the money that was
        # reserved for them.
        # Every runner over a migrated jobs database gets the durable
        # repositories, including focused tests and small embedded callers.
        self._provider_requests = provider_requests or ProviderRequestsRepository(
            jobs._conn, clock=clock
        )
        self._cost_ledger = cost_ledger or CostLedgerRepository(
            jobs._conn, clock=clock
        )
        self._clock = clock
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        # What a running job says about how far it has come, by job id. In
        # memory only: a job that is picked up again starts without words.
        self._progress: dict[str, str] = {}
        self._semaphores: dict[str, tuple[Any, asyncio.Semaphore]] = {}
        self._active: dict[str, int] = {}
        #: The prices the services named for the jobs of this Mac, by
        #: job. A service that reports no usage is asked what a job
        #: will cost, and the answer settles the job.
        self._quotes: dict[str, int] = {}
        # One durable FIFO lane for this Mac, so the Mac stays one thing
        # at a time.
        local_ids = tuple(
            sorted(
                {
                    lane_of(spec.id)
                    for spec in self._registry.public_specs()
                    if spec.kind is ConnectorKind.LOCAL
                }
                | {MAC_LANE}
            )
        )
        self._local_tasks: dict[str, asyncio.Task[None]] = {}
        self._local_wakes: dict[str, asyncio.Event] = {
            connector_id: asyncio.Event() for connector_id in local_ids
        }
        self._local_job_ids: dict[str, str | None] = {
            connector_id: None for connector_id in local_ids
        }
        self._reattached: dict[str, list[str]] = {
            connector_id: [] for connector_id in local_ids
        }

    # -- the slots ---------------------------------------------------------

    def reserve_slot(self, connector_id: str) -> None:
        """Mark a connector slot as taken."""

        self._active[connector_id] = self._active.get(connector_id, 0) + 1

    def release_slot(self, connector_id: str) -> None:
        """Give a connector slot back."""

        remaining = self._active.get(connector_id, 0) - 1
        if remaining > 0:
            self._active[connector_id] = remaining
        else:
            self._active.pop(connector_id, None)

    def busy_connectors(self) -> dict[str, int]:
        return dict(self._active)

    def _semaphore(self, connector_id: str, concurrency: int) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        entry = self._semaphores.get(connector_id)
        if entry is None or entry[0] is not loop:
            entry = (loop, asyncio.Semaphore(max(1, concurrency)))
            self._semaphores[connector_id] = entry
        return entry[1]

    # -- the lifecycle -----------------------------------------------------

    async def start(self) -> None:
        await self.recover()
        for lane in self._local_wakes:
            self._local_tasks[lane] = asyncio.create_task(self._dispatch_local(lane))

    async def stop(self) -> None:
        lanes = list(self._local_tasks.values())
        self._local_tasks.clear()
        for lane in lanes:
            lane.cancel()
        if lanes:
            await asyncio.gather(*lanes, return_exceptions=True)
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._cancel_events.clear()

    def task_for(self, job_id: str) -> asyncio.Task[None] | None:
        """The task that runs a job, when there is one."""

        return self._tasks.get(job_id)

    def local_job_id(self, connector_id: str = "local_comfy") -> str | None:
        """The job the lane of this service is busy with, when there is one."""

        return self._local_job_ids.get(lane_of(connector_id))

    def local_busy(self) -> bool:
        """Whether the local lane is busy with a job right now."""
        return any(job_id is not None for job_id in self._local_job_ids.values())

    def _poll_interval_s(self) -> float:
        """The shortest wait between two polls of a running job."""

        try:
            interval = float(self._settings.poll_interval_s)
        except (AttributeError, TypeError, ValueError):
            interval = MAX_POLL_INTERVAL_S
        return max(0.5, min(interval, MAX_CONFIGURED_POLL_INTERVAL_S))

    async def wait_local_idle(self, timeout: float = 10.0) -> bool:
        """Wait until the local lane has nothing left to do.

        It answers whether the lane fell quiet before the time was up.
        """

        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(0.0, timeout)
        while loop.time() < deadline:
            if not self.local_busy() and not self._jobs.list_local_inflight():
                if not self._jobs.list_queued_local():
                    return True
            await asyncio.sleep(0.01)
        return False

    # -- submitting --------------------------------------------------------

    async def _validate(
        self, request: JobSubmitRequest
    ) -> tuple[ConnectorSpec, MediaType]:
        """Check a request against the registry. Raises on any refusal."""

        if not self._registry.has(request.connector_id):
            raise StudioMacError(
                "invalid_request",
                f"That service is not known on {host.device_phrase()}.",
                status=400,
                field="connector_id",
            )
        spec = self._registry.spec(request.connector_id)
        if not spec.enabled or not spec.configured:
            raise StudioMacError(
                "connector_not_configured",
                friendly_message("connector_not_configured"),
                status=409,
                field="connector_id",
            )
        if spec.health is not ConnectorState.ACTIVE:
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
                field="connector_id",
            )
        if spec.privacy_class in OFFBOX_PRIVACY_CLASSES and not request.offbox_consent:
            raise StudioMacError(
                "offbox_consent_required",
                friendly_message("offbox_consent_required"),
                status=400,
            )
        if spec.kind is ConnectorKind.BROWSER:
            raise StudioMacError(
                "unsupported_capability",
                friendly_message("unsupported_capability"),
                status=422,
                field="connector_id",
            )
        envelope = self._registry.capability_spec(spec.id, str(request.capability))
        if envelope is None:
            raise StudioMacError(
                "unsupported_capability",
                friendly_message("unsupported_capability"),
                status=422,
                field="capability",
            )
        # The roles are checked against what the service declares, and
        # not only counted: a picture that does not fit the operation is
        # refused before anything is sent. The model is asked first: a
        # model that takes fewer pictures than the operation says is
        # the one that refuses them.
        self._check_model_choice(request, envelope)
        self._check_roles(request, envelope)
        refs = len(request.inputs)
        if not envelope.min_refs <= refs <= envelope.max_refs:
            raise StudioMacError(
                "reference_count",
                friendly_message("reference_count"),
                status=422,
                field="inputs",
                public=True,
            )
        if envelope.engines:
            engine = self._registry.engine_spec(
                spec.id, str(request.capability), request.engine_id
            )
            if engine is None:
                raise StudioMacError(
                    "unsupported_capability",
                    friendly_message("unsupported_capability"),
                    status=422,
                    field="engine_id",
                )
            if not engine.proven:
                raise StudioMacError(
                    "not_proven",
                    friendly_message("not_proven"),
                    status=422,
                    field="engine_id",
                )
            # The picture-edit preference limits local/image workflows.
            # Remote video slots already publish their provider count and
            # may legitimately take more character references.
            limit = engine.max_refs
            if envelope.media_type is not MediaType.VIDEO:
                limit = effective_max_refs(
                    request.engine_id, self._preferences(), engine.max_refs
                )
            if not engine.min_refs <= refs <= limit:
                raise StudioMacError(
                    "reference_count",
                    friendly_message("reference_count"),
                    status=422,
                    field="inputs",
                    public=True,
                )
            if spec.kind is ConnectorKind.LOCAL:
                # This Mac may draw any size inside its bounds: a size it
                # has not made yet is allowed, and the interface says so in
                # words rather than refusing the picture.
                self._check_local_size(request)
            elif request.width is not None and request.height is not None:
                size = next(
                    (
                        item
                        for item in engine.sizes
                        if item.width == request.width and item.height == request.height
                    ),
                    None,
                )
                if size is None:
                    raise StudioMacError(
                        "invalid_size",
                        friendly_message("invalid_size"),
                        status=422,
                        field="width",
                    )
                if not size.proven:
                    raise StudioMacError(
                        "not_proven",
                        friendly_message("not_proven"),
                        status=422,
                        field="width",
                    )
        if request.loras:
            await self._check_loras(request)
        if request.parent_job_id and self._jobs.get(request.parent_job_id) is None:
            raise StudioMacError(
                "job_not_found",
                friendly_message("job_not_found"),
                status=404,
                field="parent_job_id",
            )
        for character in request.characters:
            if (
                character.asset_id
                and self._assets is not None
                and self._assets.get(character.asset_id) is None
            ):
                raise StudioMacError(
                    "asset_not_found",
                    friendly_message("asset_not_found"),
                    status=404,
                    field="characters",
                )
        # Active borrowed inputs must still exist. Ownership checks used by
        # failure history deliberately do not require their files.
        if self._assets is not None:
            for item in request.inputs:
                if item.source is JobInputSource.LIBRARY_ASSET and item.id.startswith("gallery:"):
                    self._assets.get(item.id)
        self._check_trim(request)
        self._check_frame(request)
        return spec, envelope.media_type

    def _check_trim(self, request: JobSubmitRequest) -> None:
        """The part of a clip a trim keeps: plain words when it does not fit.

        The range is the operator's own, so it is checked here and said
        in the words of this studio: an end that is not after the start,
        or an end that is outside the clip, is refused before the job is
        made. The length of the clip is known only when this Mac has
        measured it: a clip of the library has one, and a clip that a
        job made has none.
        """

        start = request.trim_start_s
        end = request.trim_end_s
        if request.capability is not Operation.TRIM:
            if start is None and end is None:
                return
            raise StudioMacError(
                "invalid_request",
                "Only a trim uses Start and End.",
                status=422,
                field="trim_start_s",
                public=True,
            )
        if start is None and end is None:
            raise StudioMacError(
                "invalid_request",
                "A trim needs a start and an end.",
                status=422,
                field="trim_end_s",
                public=True,
            )
        if start is None or end is None:
            raise StudioMacError(
                "invalid_request",
                "A trim needs a start and an end.",
                status=422,
                field="trim_end_s",
                public=True,
            )
        if not math.isfinite(start) or not math.isfinite(end):
            raise StudioMacError(
                "invalid_request",
                "The trim range must use ordinary numbers.",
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
        length = self._clip_length_s(request)
        if length is not None and end > length:
            raise StudioMacError(
                "invalid_request",
                "The end of a trim must be inside the clip.",
                status=422,
                field="trim_end_s",
                public=True,
            )

    def _clip_length_s(self, request: JobSubmitRequest) -> float | None:
        """The length of the clip of a request, when this Mac knows it."""

        for item in request.inputs:
            if item.role is not JobInputRole.SOURCE_VIDEO:
                continue
            length = self._input_duration_s(item)
            if length is not None:
                return length
        return None

    def _check_frame(self, request: JobSubmitRequest) -> None:
        """The second of a clip a frame comes from, when one was picked."""

        at_seconds = request.at_seconds
        if request.capability is not Operation.FRAME:
            if at_seconds is None:
                return
            raise StudioMacError(
                "invalid_request",
                "Only a frame uses its time.",
                status=422,
                field="at_seconds",
                public=True,
            )
        if at_seconds is None:
            return
        if not math.isfinite(at_seconds):
            raise StudioMacError(
                "invalid_request",
                "The frame time must be an ordinary number.",
                status=422,
                field="at_seconds",
                public=True,
            )
        length = self._clip_length_s(request)
        if length is not None and at_seconds > length:
            raise StudioMacError(
                "invalid_request",
                "That time is past the end of the clip.",
                status=422,
                field="at_seconds",
                public=True,
            )

    def _check_roles(self, request: JobSubmitRequest, envelope: Any) -> None:
        """The roles of a request against what the service declares.

        A service that declares an operation is judged by its own
        rules. A service of the old shape is judged by the rules of the
        operation it stands for, and a service that is not an operation
        at all is judged by the number of pictures it takes.
        """

        roles = [item.role for item in request.inputs]
        if envelope.operation is not None:
            required = envelope.required_roles
            optional = envelope.optional_roles
            pictures = envelope.max_reference_images
            clips = envelope.max_reference_videos
        else:
            # A legacy capability has only its established count contract.
            # Its min/max checks below remain authoritative; typed provider
            # declarations use the role matrix above.
            return
        try:
            validate_input_roles(
                request.capability,
                roles,
                required=required,
                optional=optional,
                max_reference_images=pictures,
                max_reference_videos=clips,
                max_counts=slot_counts(envelope),
            )
        except RoleError as exc:
            raise StudioMacError(
                "invalid_request",
                str(exc),
                status=422,
                field="inputs",
                public=True,
            ) from exc

    def _check_model_choice(self, request: JobSubmitRequest, envelope: Any) -> None:
        """The choices of the request against the model it names.

        A model may take fewer pictures than the operation allows, and it
        may speak with only some of the voices there are. A request that
        asks for more than the model takes is refused here, before the
        job is made and before any money is taken.
        """

        model = self._chosen_model(envelope, request)
        if model is None:
            return
        if request.video_duration_s is not None and model.durations_s:
            if int(request.video_duration_s) not in model.durations_s:
                choices = ", ".join(str(value) for value in model.durations_s)
                raise StudioMacError(
                    "invalid_request",
                    f"That model makes clips of {choices} seconds.",
                    status=422,
                    field="video_duration_s",
                    public=True,
                )
        if request.video_resolution is not None and model.resolutions:
            if str(request.video_resolution) not in model.resolutions:
                choices = ", ".join(model.resolutions)
                raise StudioMacError(
                    "invalid_request",
                    f"That model makes clips at {choices}.",
                    status=422,
                    field="video_resolution",
                    public=True,
                )
        cap = model.max_reference_images
        if cap is not None:
            pictures = sum(
                1 for item in request.inputs if item.role in IMAGE_ROLES
            )
            if pictures > int(cap):
                raise StudioMacError(
                    "reference_count",
                    friendly_message("reference_count"),
                    status=422,
                    field="inputs",
                    public=True,
                )
        voices = [str(voice) for voice in (request.video_voices or [])]
        if not voices:
            return
        limit = int(model.max_voices)
        if len(voices) > limit:
            raise StudioMacError(
                "invalid_request",
                f"That model takes at most {limit} voices.",
                status=422,
                field="video_voices",
                public=True,
            )
        allowed = tuple(model.voices)
        for voice in voices:
            if voice not in allowed:
                raise StudioMacError(
                    "invalid_request",
                    "That model does not speak with that voice.",
                    status=422,
                    field="video_voices",
                    public=True,
                )

    @staticmethod
    def _chosen_model(envelope: Any, request: JobSubmitRequest) -> Any:
        """The model a request names, as the registry declares it.

        The engine the operator chose is the model: an engine may carry
        more than one, and the one that was named is the one that counts.
        An engine that is not one of the models is nobody's model: the
        refusal of such an engine is the engine's own, and not a rule
        about pictures or voices.
        """

        engine = str(request.engine_id or "")
        for model in envelope.models:
            if model.engine_id == engine:
                return model
        if engine and engine != "default":
            return None
        return envelope.models[0] if envelope.models else None

    async def submit(
        self,
        request: JobSubmitRequest,
        *,
        recipe_card: str | None = None,
        prepared: bool = False,
        group_id: str | None = None,
        group_order: int | None = None,
        request_notes: dict[str, Any] | None = None,
    ) -> JobRecord:
        """Take a job.

        A local job waits in the queue until the lane reaches it. A job
        for another service starts at once, as it always did.

        The group says which block of jobs this one belongs to, and the
        place in it. The notes say what the job is part of. A job that
        waits in the queue is found through the queue, and the group of
        the queue is its own. A job that goes straight out - a pose of a
        card on a cloud service - keeps the group and the notes it was
        given, so that the card is found again after a restart.

        """

        # A retry already carries its settings and prompt. Do not apply
        # today's defaults or newly edited LoRA trigger words to it.
        if not prepared:
            request = self._prepared(request)
        request = self._normalized(request)
        notes: dict[str, Any] | None = None
        if request_notes:
            notes = {**(notes or {}), **request_notes}
        spec, media_type = await self._validate(request)
        record = self._new_record(
            request,
            spec,
            media_type,
            notes=notes,
            recipe_card=recipe_card,
            hidden_private=self._marks_private(request),
            group_id=group_id,
            group_order=group_order,
        )
        if spec.kind is ConnectorKind.LOCAL:
            stored = self._jobs.enqueue_local_batch([record])
            if record.tool_id not in COVER_TOOL_ID_SET:
                # A picture the operator asked for is made before a
                # picture this Mac made for itself: the cover jobs that
                # are still waiting go to the back of the queue.
                self._push_covers_to_back()
            self._wake_local(lane_of(spec.id))
            return stored[0]
        # The pictures are found before the job is made: a picture that
        # is not there is refused before any money is taken.
        self._resolve_inputs(request)
        self.reserve_slot(spec.id)
        try:
            estimate = await self._quoted_ticks(spec, record, request)
            self._create_with_reservation(record, spec, estimate=estimate)
        except BaseException:
            self._quotes.pop(record.job_id, None)
            self.release_slot(spec.id)
            raise
        self._start_task(record.job_id)
        return record

    def _normalized(self, request: JobSubmitRequest) -> JobSubmitRequest:
        """The request as this Mac will run it.

        The old shape is read once, here: a request that names its
        pictures the old way gets typed inputs, and the old capability
        names get the canonical ones. Only the canonical shape is kept
        from here on.
        """

        if request.inputs and request.references:
            raise StudioMacError(
                "invalid_request",
                "A job carries its pictures one way or the other, not both.",
                status=422,
                field="inputs",
                public=True,
            )
        capability = str(request.capability)
        legacy_references = bool(request.references)
        if legacy_references:
            inputs = [self._typed_input(reference) for reference in request.references]
        else:
            inputs = list(request.inputs)
        if capability == "image_generation":
            operation: Any = Operation.EDIT if inputs else Operation.T2I
        elif capability == "video_generation":
            operation = Operation.I2V if inputs else Operation.T2V
        else:
            try:
                operation = Operation(capability)
            except ValueError:
                operation = capability
        if legacy_references and operation is Operation.I2V and inputs:
            # The clip that was made from a picture: the picture is the
            # first frame of the clip.
            inputs = [
                item.model_copy(update={"role": JobInputRole.START_FRAME})
                for item in inputs
            ]
        parent = request.parent_job_id or self._parent_of(inputs)
        if parent is None and capability == "image_upscale":
            # An upscaled picture is a bigger version of its source, as the
            # browser upscale is: the gallery shows it as that picture's
            # version. The other picture tools keep the source as an input only.
            parent = next(
                (
                    str(item.id)
                    for item in inputs
                    if item.role is JobInputRole.REFERENCE_IMAGE
                    and item.source is JobInputSource.JOB_ARTIFACT
                    and item.id
                ),
                None,
            )
        return request.model_copy(
            update={
                "capability": operation,
                "inputs": inputs,
                "references": [],
                "parent_job_id": parent,
            }
        )

    @staticmethod
    def _parent_of(inputs: list[JobInput]) -> str | None:
        """The job a request was made from, when it says so itself.

        A clip that was made from another job keeps that job as its
        parent: the gallery then says where the clip came from. Only a
        picture or a clip of a job counts: a picture of the library, a
        clip of the Videos library and an uploaded file are not a job
        this Mac made, and they claim nothing.
        """

        for wanted in (JobInputRole.SOURCE_VIDEO, JobInputRole.START_FRAME):
            for item in inputs:
                if item.role is not wanted:
                    continue
                if item.source is not JobInputSource.JOB_ARTIFACT:
                    continue
                if item.id:
                    return str(item.id)
        return None

    def _typed_input(self, reference: ReferenceInput) -> JobInput:
        """One old reference, as a typed input."""

        if reference.asset_id:
            return JobInput(
                role=JobInputRole.REFERENCE_IMAGE,
                source=JobInputSource.LIBRARY_ASSET,
                id=reference.asset_id,
            )
        if reference.job_id:
            return JobInput(
                role=JobInputRole.REFERENCE_IMAGE,
                source=JobInputSource.JOB_ARTIFACT,
                id=reference.job_id,
                artifact_id=reference.artifact_id,
            )
        raise StudioMacError(
            "invalid_request",
            "That picture is not named.",
            status=400,
            field="references",
            public=True,
        )

    def _loras_of(self, request: JobSubmitRequest) -> list[LoraRecord]:
        """The LoRAs a request names, in the order they were chosen.

        The rows this Mac holds. A LoRA that is not here is not in the
        list: the request is refused before it ever reaches a render.
        """

        if self._loras is None:
            return []
        found: list[LoraRecord] = []
        for entry in request.loras:
            record = self._loras.get(str(entry.lora_id))
            if record is not None:
                found.append(record)
        return found

    async def _check_loras(self, request: JobSubmitRequest) -> None:
        """Refuse a LoRA this Mac does not hold, or one that does not fit.

        A LoRA of another family would not fit the model the engine draws
        with: the words say so, and the picture is not made. A LoRA on an
        engine that draws somewhere else is refused as well: the weights
        of this Mac do not go with it, and nothing is recorded about a
        picture that was never made.

        Every LoRA of the request is held to the same rule: one LoRA of
        another family is enough to refuse the whole request.
        """

        if self._loras is None:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
                field="lora_id",
            )
        family = family_of(request.engine_id)
        if family is None or family.id not in LORA_FAMILIES:
            raise StudioMacError(
                "lora_not_supported",
                friendly_message("lora_not_supported"),
                status=422,
                field="lora_id",
            )
        for entry in request.loras:
            lora_id = str(entry.lora_id)
            record = self._loras.get(lora_id)
            if record is None:
                raise StudioMacError(
                    "lora_not_found",
                    friendly_message("lora_not_found"),
                    status=404,
                    field="lora_id",
                )
            if str(record.family_id) != family.id:
                raise StudioMacError(
                    "invalid_request",
                    "That LoRA does not fit this engine.",
                    status=400,
                    field="lora_id",
                )

    def _preferences(self) -> Any | None:
        """The operator's own settings, or None when they cannot be read."""

        provider = self._preferences_provider
        if provider is None:
            return None
        try:
            return provider()
        except Exception:  # noqa: BLE001 - a missing setting must not stop a job
            return None

    def _spend_preferences(self) -> Any | None:
        """Read limits for paid work; a read failure must refuse that work."""

        provider = self._preferences_provider
        if provider is None:
            return None
        try:
            preferences = provider()
        except Exception as exc:  # noqa: BLE001 - refuse spending on uncertainty
            raise StudioMacError(
                "preferences_unavailable",
                "Spending limits could not be read. Try again.",
                status=503,
            ) from exc
        if preferences is not None and not hasattr(preferences, "spend"):
            raise StudioMacError(
                "preferences_unavailable",
                "Spending limits could not be read. Try again.",
                status=503,
            )
        return preferences

    # -- the money ----------------------------------------------------------

    def _caps(self) -> tuple[dict[str, int], dict[str, int], int, str]:
        """The caps the operator has, and the timezone the months follow.

        The old limit of one clip becomes the cap of one job of the
        service, and the caps that are not there yet get the shipped
        ones.
        """

        spend = getattr(self._spend_preferences(), "spend", None)
        per_job, per_month, global_cap = resolved_caps(
            spend, self._registry.priced_ids()
        )
        timezone_name = str(getattr(spend, "operator_timezone", "") or "UTC")
        return per_job, per_month, global_cap, timezone_name

    async def _quoted_ticks(
        self, spec: ConnectorSpec, record: JobRecord, request: JobSubmitRequest
    ) -> int | None:
        """What the service says the job will cost, when it says it.

        A service that reports no usage may be asked what a job will
        cost. The answer is the estimate of the job and, when the
        service says nothing later, the settled price as well.

        None means the service declared no price at all: the formula of
        the definition may be used then, and only then. A price that was
        declared and could not be had is a failure of the job, and the
        job is refused before any money is reserved: a stale lower
        estimate may never stand in for the price of today.
        """

        try:
            connector = self._registry.connector(spec.id)
        except StudioMacError:
            return None
        quote = getattr(connector, "quote", None)
        if not callable(quote):
            return None
        try:
            # The durable job folder is not created until reservation, but
            # every input has already been resolved to a local file. Give
            # the quote a read-only staged view of those same bytes.
            context = SubmitContext(
                job_id=record.job_id,
                request=request,
                artifact_dir=self._artifact_dir(record.job_id),
                inputs=self._input_views(request),
            )
            ticks = await quote(request, context)
        except StudioMacError as exc:
            if exc.code in REQUEST_FAILURES:
                # The request itself is wrong: it keeps its own words.
                raise
            LOGGER.warning(
                "the price of a job could not be asked for: service=%s code=%s",
                spec.id,
                exc.code,
            )
            raise _quote_failed(spec) from exc
        except Exception as exc:  # noqa: BLE001 - a price is not a job
            LOGGER.warning(
                "the price of a job could not be asked for: service=%s error=%s",
                spec.id,
                type(exc).__name__,
            )
            raise _quote_failed(spec) from exc
        if ticks is None:
            return None
        try:
            value = int(ticks)
        except (TypeError, ValueError) as exc:
            LOGGER.warning(
                "the price of a job was not a number: service=%s", spec.id
            )
            raise _quote_failed(spec) from exc
        if value < 0:
            LOGGER.warning(
                "the price of a job was not a number: service=%s", spec.id
            )
            raise _quote_failed(spec)
        self._quotes[record.job_id] = value
        return value

    def _estimate_ticks(
        self, spec: ConnectorSpec, request: JobSubmitRequest
    ) -> int:
        """What a job may cost, in ticks.

        The estimate comes from the formula the service declares, and
        from nowhere else: the screen and the guard read the same
        numbers.

        A service that must say what it costs and does not is refused
        here, before the job is made and before any money is taken: the
        spend limits cannot hold a price that nobody knows.
        """

        envelope = self._registry.capability_spec(spec.id, str(request.capability))
        formula = envelope.cost_formula if envelope is not None else None
        if formula is None or envelope is None:
            if (
                envelope is not None
                and envelope.cost_model_required
                and not envelope.cost_unknown
            ):
                raise StudioMacError(
                    "spend_limit_exceeded",
                    "This service has no price, so it cannot be kept under "
                    "the spend limits. Give it a cost model, or say that "
                    "its cost is unknown.",
                    status=422,
                    field="capability",
                )
            return 0
        model = self._model_of(envelope, request)
        if envelope.media_type is MediaType.VIDEO:
            duration = request.video_duration_s or DEFAULT_VIDEO_DURATION_S
            resolution = request.video_resolution or DEFAULT_VIDEO_RESOLUTION
            rate = formula.ticks_per_second_by_model_resolution.get(model, {}).get(
                resolution
            )
            if rate is None:
                rate = formula.fixed_ticks_by_model.get(model)
                duration = 1
        else:
            rate = formula.fixed_ticks_by_model.get(model)
            duration = 1
        if rate is None:
            # A priced service without a price for this choice: the caps
            # cannot hold, so the job is refused rather than counted as free.
            raise StudioMacError(
                "spend_limit_exceeded",
                "This service has no price for that choice, so it cannot be "
                "kept under the spend limits.",
                status=422,
                field="engine_id",
            )
        # A job is never cheaper than the least the service bills: a clip
        # of one second is not free when the provider charges for the
        # clip as a whole.
        return max(
            int(rate) * int(duration), int(formula.min_billable_ticks or 0)
        )

    @staticmethod
    def _model_of(envelope: Any, request: JobSubmitRequest) -> str:
        """The model a request names, in the words of the provider."""

        for model in envelope.models:
            if model.engine_id == request.engine_id:
                return model.id
        if envelope.models:
            return envelope.models[0].id
        return ""

    def _create_with_reservation(
        self, record: JobRecord, spec: ConnectorSpec, estimate: int | None = None
    ) -> None:
        """The row of the job and the money it takes, in one transaction.

        The estimate is taken out of the room that is left before the
        job is sent, so that two jobs made at the same moment may never
        both take the same room. A job that is refused leaves nothing
        behind: the row and the reservation go together.

        The estimate is the price the service named, when it named one,
        and the formula of the definition otherwise.
        """

        request = JobSubmitRequest.model_validate(
            {
                key: value
                for key, value in (record.request or {}).items()
                if key in REQUEST_FIELDS
            }
        )
        if estimate is None:
            estimate = self._estimate_ticks(spec, request)
        per_job, per_month, global_cap, timezone_name = self._caps()
        with transaction(self._jobs._conn):
            self._jobs.create(record)
            if self._cost_ledger is None:
                return
            self._cost_ledger.reserve(
                job_id=record.job_id,
                provider=spec.id,
                operation=str(record.capability),
                estimated_ticks=estimate,
                per_job_cap_ticks=per_job.get(
                    spec.id, DEFAULT_PROVIDER_JOB_CAP_TICKS
                ),
                provider_month_cap_ticks=per_month.get(
                    spec.id, DEFAULT_PROVIDER_MONTH_CAP_TICKS
                ),
                global_month_cap_ticks=global_cap,
                timezone_name=timezone_name,
            )

    def _prepared(self, request: JobSubmitRequest) -> JobSubmitRequest:
        """The request as this Mac will make it.

        The size the operator saved and the pose setting are put in here,
        so that the job carries them: a render that waits in the queue is
        made the way it was asked for, and not the way the setting is
        when it starts.
        """

        return self._with_lora_words(
            self._with_pose_setting(
                self._with_saved_default(self._with_loras(self._with_characters(request)))
            )
        )

    def _with_characters(self, request: JobSubmitRequest) -> JobSubmitRequest:
        """The characters of the request, as one ordered list.

        This is the one place the list is made: a request that names its
        characters is taken as it is, and a request that names none is
        read from its references - a picture whose library record says it
        is a character is a character of the picture. The old clients keep
        working, and the job carries the list either way.
        """

        found = characters_of(
            {
                "characters": [
                    {
                        "asset_id": item.asset_id,
                        "expression": item.expression,
                        "expression_id": item.expression_id,
                    }
                    for item in request.characters
                ],
                "references": [
                    {"asset_id": ref.asset_id, "job_id": ref.job_id}
                    for ref in request.references
                ],
            },
            self._is_character_asset,
        )
        listed = [
            CharacterUse(
                asset_id=item["asset_id"],
                expression=item["expression"],
                expression_id=item["expression_id"],
            )
            for item in found
        ]
        if listed == request.characters:
            return request
        return request.model_copy(update={"characters": listed})

    def _is_character_asset(self, asset_id: str) -> bool:
        """Whether a library picture is a character.

        The other views of a character are pictures of the same person,
        never characters of the picture of their own.
        """

        if self._assets is None:
            return False
        asset = self._assets.get(asset_id)
        return (
            asset is not None
            and str(asset.kind) == "character"
            and asset.character_parent_id is None
        )

    def _with_loras(self, request: JobSubmitRequest) -> JobSubmitRequest:
        """The LoRAs of the request, as one list.

        This is the one place the old pair of fields is read: a client
        that knows one LoRA sends ``lora_id`` and ``lora_strength``, and
        they become the one entry of the list. The list is the only shape
        that is written from here on.
        """

        entries = loras_of_request(request)
        if not entries and not request.lora_id:
            return request
        return request.model_copy(
            update={
                "loras": [
                    LoraUse(lora_id=str(entry["lora_id"]), strength=entry["strength"])
                    for entry in entries
                ],
            }
        )

    def _with_lora_words(self, request: JobSubmitRequest) -> JobSubmitRequest:
        """The trigger words of the LoRAs go in front of the prompt.

        The words are put there once: a prompt that already carries them is
        left exactly as it is. The job keeps the prompt it will really be
        made with, so that the recipe says what was really used.
        """

        records = self._loras_of(request)
        words = [record.trigger_words for record in records]
        prompt = prompt_with_triggers(request.prompt, words)
        if prompt == request.prompt:
            return request
        return request.model_copy(update={"prompt": prompt})

    def _with_pose_setting(self, request: JobSubmitRequest) -> JobSubmitRequest:
        """The pose setting of a job is stored with the job.

        A pose picture only lends a body position, so it is read small.
        How small is the operator's choice, and the job keeps the choice
        it was made with. A job that was made before this setting
        existed carries none, and falls back to the setting of the
        moment.
        """

        if "pose_megapixels" in request.model_fields_set:
            return request
        return request.model_copy(
            update={"pose_megapixels": pose_megapixels_of(self._preferences())}
        )

    def _check_local_size(self, request: JobSubmitRequest) -> None:
        """The size of a picture made on this Mac.

        Any size the model can take is allowed, proven or not: a size this
        Mac has never drawn is allowed, and the interface says so in words.
        A size outside the bounds, or not on the step of 32 pixels, is
        refused with a plain sentence.
        """

        width = request.width
        height = request.height
        if width is None or height is None:
            if request.edit_size == "set":
                # The picture was asked to have a size of its own, and it
                # was not given one.
                raise StudioMacError(
                    "invalid_size",
                    LOCAL_SIZE_MESSAGE,
                    status=422,
                    field="width",
                )
            return
        if not sizes.valid(width, height):
            raise StudioMacError(
                "invalid_size",
                LOCAL_SIZE_MESSAGE,
                status=422,
                field="width",
            )

    def _with_saved_default(self, request: JobSubmitRequest) -> JobSubmitRequest:
        """A request without a size gets the one default the operator saved.

        The default is only used when the engine of the request really has
        that size: a request that asks for nothing may not fall back to a
        size that cannot be made.
        """

        if request.capability not in (Operation.T2I, Operation.EDIT):
            return request
        if request.width is not None and request.height is not None:
            return request
        provider = self._preferences_provider
        if provider is None:
            return request
        try:
            defaults = provider().defaults
        except Exception:  # noqa: BLE001 - a missing default must not stop a job
            return request
        engine = self._registry.engine_spec(
            request.connector_id, request.capability, request.engine_id
        )
        if engine is None:
            return request
        spec = self._registry.spec(request.connector_id)
        if spec.kind is ConnectorKind.LOCAL:
            # This Mac may draw any size inside its bounds, proven or not.
            if not sizes.valid(defaults.width, defaults.height):
                return request
        else:
            proven = any(
                size.width == defaults.width
                and size.height == defaults.height
                and size.proven
                for size in engine.sizes
            )
            envelope = self._registry.capability_spec(
                request.connector_id, str(request.capability)
            )
            model = (
                self._chosen_model(envelope, request)
                if envelope is not None
                else None
            )
            declared = f"{defaults.width}x{defaults.height}"
            if not proven and (model is None or declared not in model.resolutions):
                return request
        return request.model_copy(
            update={"width": defaults.width, "height": defaults.height}
        )

    async def submit_batch(
        self,
        requests: Iterable[JobSubmitRequest],
        *,
        group_id: str | None = None,
        notes: list[dict[str, Any]] | None = None,
    ) -> list[JobRecord]:
        """Take a block of local jobs at once, one place each.

        The whole block is admitted or none of it is: a card that does not
        fit in the queue is not taken at all. The notes are kept with the
        job, so that the block may be found again after a restart.
        """

        records: list[JobRecord] = []
        for index, request in enumerate(requests):
            request = self._prepared(request)
            request = self._normalized(request)
            spec, media_type = await self._validate(request)
            if spec.kind is not ConnectorKind.LOCAL:
                raise StudioMacError(
                    "invalid_request",
                    f"Only pictures made on {host.device_phrase()} may wait in a block.",
                    status=400,
                    field="connector_id",
                )
            note = notes[index] if notes and index < len(notes) else None
            records.append(
                self._new_record(
                    request,
                    spec,
                    media_type,
                    notes=note,
                    hidden_private=self._marks_private(request),
                )
            )
        if not records:
            return []
        stored = self._jobs.enqueue_local_batch(records, group_id=group_id)
        if any(record.tool_id not in COVER_TOOL_ID_SET for record in records):
            # A block the operator asked for has the same precedence as
            # one ordinary job: the cover work that is still waiting
            # moves behind the whole block.
            self._push_covers_to_back()
        for lane in {lane_of(record.connector_id) for record in stored}:
            self._wake_local(lane)
        return stored

    def _new_record(
        self,
        request: JobSubmitRequest,
        spec: ConnectorSpec,
        media_type: MediaType,
        *,
        notes: dict[str, Any] | None = None,
        recipe_card: str | None = None,
        hidden_private: bool = False,
        group_id: str | None = None,
        group_order: int | None = None,
    ) -> JobRecord:
        """The row of a job that has not started yet."""

        now = self._clock()
        payload = request.model_dump(mode="json")
        if notes:
            payload.update(notes)
        return JobRecord(
            job_id=uuid.uuid4().hex,
            tool_id=request.tool_id,
            capability=request.capability,
            connector_id=spec.id,
            connector_kind=spec.kind,
            media_type=media_type,
            state=JobState.QUEUED,
            external_id=None,
            request=payload,
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=None,
            error_code=None,
            error_message=None,
            parent_job_id=request.parent_job_id,
            privacy="private",
            offbox_consent_at=now if request.offbox_consent else None,
            cancel_requested=False,
            queue_group_id=group_id,
            queue_group_order=group_order,
            hidden_private=hidden_private,
            recipe_card=recipe_card,
        )

    def now(self) -> datetime:
        """The time of this runner's clock: the one its jobs are stamped with."""

        return self._clock()

    def private_carries_to_edits(self) -> bool:
        """Whether a new result keeps the Private mark of its input.

        This is the operator's own setting. A Mac that cannot be asked,
        or that answers with something that is not a switch, carries the
        mark: the mark is the safe answer.
        """

        preferences = self._preferences()
        if preferences is None:
            return True
        value = getattr(preferences, "private_carries_to_edits", True)
        if value is None:
            return True
        return bool(value)

    def _marks_private(self, request: JobSubmitRequest) -> bool:
        """Whether this new job is Private, by the operator's setting.

        The mark is read from the sources at the moment the job is made:
        a source that was made private after the operator picked it still
        gives a Private result, and a source that was made public does
        not. The mark of a job that was made is never touched again.
        """

        if not self.private_carries_to_edits():
            return False
        return self._inputs_are_private(request)

    def _inputs_are_private(self, request: JobSubmitRequest) -> bool:
        """Whether any input came from a job already marked Private."""

        for item in request.inputs:
            source_job_id: str | None = None
            if item.source is JobInputSource.JOB_ARTIFACT:
                source_job_id = item.id
            elif item.source is JobInputSource.UPLOAD:
                # An imported file is a job of this Mac: the mark of that
                # job is the mark of the file.
                source_job_id = item.id
            elif item.source is JobInputSource.LIBRARY_ASSET and self._assets is not None:
                if item.id.startswith("gallery:"):
                    picture = parse_gallery_picture_id(item.id)
                    source_job_id = picture[0] if picture else None
                else:
                    asset = self._assets.metadata(item.id)
                    source_job_id = asset.source_job_id if asset is not None else None
            if source_job_id:
                source = self._jobs.get(source_job_id)
                if source is not None and source.hidden_private:
                    return True
        # Character slots and older reference requests can name an asset
        # before it has become a typed input.
        asset_ids = [item.asset_id for item in request.characters]
        asset_ids.extend(item.asset_id for item in request.references if item.asset_id)
        source_ids = [item.job_id for item in request.references if item.job_id]
        if self._assets is not None:
            for asset_id in asset_ids:
                if asset_id.startswith("gallery:"):
                    picture = parse_gallery_picture_id(asset_id)
                    source_ids.append(picture[0] if picture else "")
                else:
                    asset = self._assets.metadata(asset_id)
                    if asset is not None and asset.source_job_id:
                        source_ids.append(asset.source_job_id)
        for source_id in source_ids:
            source = self._jobs.get(source_id)
            if source is not None and source.hidden_private:
                return True
        return False

    def _wake_local(self, lane: str | None = None) -> None:
        """Tell one lane, or every lane, that work is waiting."""

        if lane is not None:
            wake = self._local_wakes.get(lane)
            if wake is not None:
                wake.set()
            return
        for wake in self._local_wakes.values():
            wake.set()

    def _start_task(self, job_id: str) -> asyncio.Task[None]:
        task = asyncio.create_task(self.run_job(job_id))
        self._tasks[job_id] = task

        def _finished(finished: asyncio.Task[None], identifier: str = job_id) -> None:
            self._tasks.pop(identifier, None)

        task.add_done_callback(_finished)
        return task

    # -- cancelling --------------------------------------------------------

    async def cancel(self, job_id: str) -> JobRecord:
        """Ask a job to stop.

        A job that is still waiting leaves the queue at once and is never
        handed to the connector. A job that is already running is stopped
        the way it was before, and it stays cancelled even when the
        connector answers with a picture afterwards.
        """

        record = self._jobs.get(job_id)
        if record is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        if record.state not in ACTIVE_STATES:
            raise StudioMacError(
                "invalid_state", friendly_message("invalid_state"), status=409
            )
        updated = self._jobs.request_cancel(job_id)
        if updated.state is JobState.QUEUED:
            # Still waiting: it leaves the queue now and is never submitted.
            cancelled = self._jobs.cancel_queued(job_id)
            if cancelled is not None:
                self._quotes.pop(job_id, None)
                settled = self._settle_cost(
                    job_id, usage_ticks=None, accepted=False, release=True
                )
                self._finish_provider_request(job_id, status="cancelled")
                return cancelled
            updated = self._jobs.get(job_id) or updated
        event = self._cancel_events.get(job_id)
        if event is not None:
            event.set()
        if (
            self._tasks.get(job_id) is None
            and job_id not in self._local_job_ids.values()
        ):
            # Nothing is running it, so it is cancelled outright.
            updated = self._jobs.transition(
                job_id,
                expected=ACTIVE_STATES,
                state=JobState.CANCELLED,
                completed_at=self._clock(),
            )
            self._quotes.pop(job_id, None)
            accepted = self._provider_may_have_accepted(
                job_id, updated.external_id
            )
            settled = self._settle_cost(
                job_id,
                usage_ticks=None,
                accepted=accepted,
                release=not accepted,
            )
            self._finish_provider_request(job_id, status="cancelled")
        return updated

    async def retry(self, job_id: str) -> JobRecord:
        """Submit the stored request as a new job, leaving the old one alone."""

        record = self._jobs.get(job_id)
        if record is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        if record.state not in {JobState.FAILED, JobState.CANCELLED}:
            raise StudioMacError(
                "invalid_state",
                "Only failed or stopped jobs can be tried again.",
                status=409,
                public=True,
            )
        request = self._request_for(record)
        # Resolve the originals, not the failed job's staged copies. This
        # also checks local inputs before the new job enters the queue.
        for number, item in enumerate(request.inputs, start=1):
            try:
                self._resolve_inputs(request.model_copy(update={"inputs": [item]}))
            except StudioMacError as exc:
                if exc.status != 404:
                    raise
                role = (item.role.value.replace("_", " ")
                        .replace("image", "picture")
                        .replace("video", "clip")
                        .replace("audio", "sound"))
                raise StudioMacError(
                    "retry_input_missing",
                    f"Input {number} ({role}, {item.id}) is no longer available.",
                    status=409,
                    field="inputs",
                    public=True,
                ) from exc
        # No recipe card is passed: this is a standalone job, admitted in
        # exactly the same way as a new submission.
        return await self.submit(request, prepared=True)

    async def check_again(self, job_id: str) -> JobRecord:
        """Check one unreachable or timed-out provider job without resubmitting it."""

        record = self._jobs.get(job_id)
        if record is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        if (
            record.state is not JobState.FAILED
            or not record.external_id
            or record.error_code not in {"comfyui_unreachable", "connector_timeout"}
        ):
            raise StudioMacError(
                "invalid_state", friendly_message("invalid_state"), status=409
            )
        connector = self._registry.connector(record.connector_id)
        request = self._request_for(record)
        artifact_dir = self._artifact_dir(job_id)
        reattach = getattr(connector, "reattach", None)
        if callable(reattach):
            await reattach(record.external_id, request, artifact_dir)
        polled = await connector.poll(record.external_id)
        if polled.state is not JobState.COMPLETED:
            return record
        record = self._jobs.transition(
            job_id,
            expected={JobState.FAILED},
            state=JobState.FETCHING,
            error_code=None,
            error_message=None,
            completed_at=None,
        )
        self._jobs.clear_failure(job_id)
        fetched = await connector.fetch(
            record.external_id, dict(polled.result or {}), artifact_dir
        )
        mime_types = list(fetched.mime_types)
        for index, item in enumerate(fetched.files):
            path = Path(item)
            mime_type = mime_types[index] if index < len(mime_types) else "image/png"
            media = _artifact_media(mime_type, record.media_type)
            facts = await _video_facts(path) if media is MediaType.VIDEO else None
            self._artifacts.create_owned_from_temp(
                job_id=job_id,
                temp_path=path,
                mime_type=mime_type,
                media_type=media,
                ordinal=index,
                duration_ms=facts.duration_ms if facts else None,
                video_size=(facts.width, facts.height) if facts else None,
            )
        result = dict(polled.result or {})
        result.update(dict(fetched.result or {}))
        completed = self._jobs.transition(
            job_id,
            expected={JobState.FETCHING},
            state=JobState.COMPLETED,
            result=result,
            completed_at=self._clock(),
        )
        await self._finalize(connector, record.external_id)
        return completed

    async def _cancel_job(
        self, job_id: str, connector: Connector, external_id: str | None
    ) -> None:
        if external_id:
            try:
                await connector.cancel(external_id)
            except Exception as exc:  # noqa: BLE001 - a cancel may not fail the job
                LOGGER.error("cancel failed: %s", sanitize_exception(exc))
        try:
            accepted = self._provider_may_have_accepted(job_id, external_id)
            settled = self._settle_cost(
                job_id,
                usage_ticks=None,
                accepted=accepted,
                release=not accepted,
            )
            cancelled = self._jobs.transition(
                job_id,
                expected=ACTIVE_STATES,
                state=JobState.CANCELLED,
                completed_at=self._clock(),
            )
            self._finish_provider_request(job_id, status="cancelled")
        except StudioMacError:
            pass

    # -- recovery ----------------------------------------------------------

    async def recover(self) -> None:
        """Pick up the jobs that were running when the product stopped."""

        for record in self._jobs.list_recoverable():
            if record.connector_kind is ConnectorKind.BROWSER:
                # A browser job never enters recovery: an import finishes
                # it in one go.
                continue
            if not self._registry.has(record.connector_id):
                self._fail(record.job_id, "connector_not_configured")
                continue
            if record.cancel_requested:
                connector = self._registry.connector(record.connector_id)
                reattach = getattr(connector, "reattach", None)
                if record.external_id and callable(reattach):
                    await reattach(
                        record.external_id,
                        self._request_for(record),
                        self._artifact_dir(record.job_id),
                    )
                await self._cancel_job(record.job_id, connector, record.external_id)
                continue
            if record.connector_kind is ConnectorKind.LOCAL:
                self._recover_local(record)
                continue
            if record.state in (JobState.QUEUED, JobState.SUBMITTED) and not record.external_id:
                # The job never reached its connector, or its answer was lost
                # with the restart. It is not replayed.
                self._fail(record.job_id, "restart_before_submit")
                continue
            if record.external_id:
                self._start_task(record.job_id)
        # A job that finished keeps its picture: the pose library is made
        # whole again here, so that a picture is never lost between the
        # end of a job and the library it belongs to.
        self._reconcile_pose_pictures()
        # The same for the covers of the things the operator keeps: a
        # picture that was made before the Mac stopped is still the
        # cover of its thing.
        self._reconcile_covers()
        # The lane may have work waiting: a render that is picked up again,
        # or a picture that was admitted while the product was down.
        self._wake_local()

    def _reconcile_pose_pictures(self) -> None:
        """A pose job that finished without its picture gets it now.

        A finished job is not recovered - it is settled - so a pose job
        whose picture was not saved before the product stopped would lose
        its entry of the library for good. Every finished pose job is
        looked at here, and the one that has no entry gets it.

        A job that says that its picture is in the library is left
        alone: that picture was taken away on purpose.

        A job whose picture is in the library but whose mark was not
        written is saved again: the picture that is already there is the
        one that is kept, and the job is marked. A picture that is taken
        away on purpose afterwards then stays away.
        """

        if self._assets is None:
            return
        for record in self._jobs.list_finished_by_tool(POSE_MAKER_TOOL_ID):
            if (record.result or {}).get(POSE_SAVED_KEY):
                continue
            self._save_pose_picture(record)

    def _reconcile_covers(self) -> None:
        """A cover job that finished without its cover gets it now.

        A finished job is not recovered - it is settled - so a cover job
        whose picture was not set before the product stopped would leave
        its thing without a picture for good. Every finished cover job
        is looked at here, and the one whose thing has no cover gets
        it.

        A job that says that its picture is the cover is left alone:
        that picture was taken away on purpose, and the thing may have
        been given another one since.
        """

        for tool_id in COVER_TOOL_IDS.values():
            for record in self._jobs.list_finished_by_tool(tool_id):
                if (record.result or {}).get(COVER_SAVED_KEY):
                    continue
                self._save_cover(record)

    def _push_covers_to_back(self) -> None:
        """The cover jobs that are waiting go to the back of the queue.

        A picture the operator asked for is made before a picture this
        Mac made for itself.
        """

        for tool_id in COVER_TOOL_IDS.values():
            self._jobs.push_tool_to_back(tool_id)

    def _recover_local(self, record: JobRecord) -> None:
        """What happens to a local job after the product stopped."""

        if record.state is JobState.QUEUED:
            # Still waiting: it keeps its place in the queue.
            return
        if not record.external_id:
            # The lane had taken it, but it never reached the connector: it
            # goes back to waiting, so that it is not rendered twice.
            self._jobs.requeue(record.job_id)
            return
        # The connector still knows the render: it is picked up again and
        # settles before the lane takes the next job.
        self._reattached.setdefault(lane_of(record.connector_id), []).append(record.job_id)

    # -- the local lane ----------------------------------------------------

    async def _dispatch_local(self, lane: str) -> None:
        """One lane: one job at a time, in FIFO order.

        A render that was still running when the product stopped settles
        first, so that the lane never starts a second render beside it.
        """

        while True:
            try:
                reattached = self._reattached.setdefault(lane, [])
                while reattached:
                    job_id = reattached.pop(0)
                    await self._safe_run_local(job_id)
                wake = self._local_wakes[lane]
                wake.clear()
                record = self._jobs.claim_next_queued_local(lane)
                if record is None:
                    await wake.wait()
                    continue
                await self._safe_run_local(record.job_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - retry transient queue failures
                LOGGER.error("local lane failed: %s", sanitize_exception(exc))
                await asyncio.sleep(3)

    async def _safe_run_local(self, job_id: str) -> None:
        """Run one local job. A broken job never stops the lane."""

        try:
            await self._run_local_job(job_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one job never stops the lane
            LOGGER.error("local job failed: %s", sanitize_exception(exc))
            self._fail(job_id, "internal_error")

    async def _run_local_job(self, job_id: str) -> None:
        """Run one local job from its current state to its final one."""

        record = self._jobs.get(job_id)
        if record is None:
            return
        if not self._registry.has(record.connector_id):
            self._fail(job_id, "connector_not_configured")
            return
        connector = self._registry.connector(record.connector_id)
        spec = connector.spec
        cancel_event = asyncio.Event()
        self._cancel_events[job_id] = cancel_event
        self._local_job_ids[lane_of(record.connector_id)] = job_id
        self.reserve_slot(record.connector_id)
        try:
            await self._run_states(
                record,
                connector,
                spec,
                cancel_event,
                self._artifact_dir(job_id),
            )
        except asyncio.CancelledError:
            raise
        except StudioMacError as exc:
            self._fail(
                job_id,
                exc.code,
                message=_safe_message(exc),
                refusal_code=exc.provider_refusal_code,
            )
        except Exception as exc:  # noqa: BLE001 - a job never breaks the product
            LOGGER.error("job failed: %s", sanitize_exception(exc))
            self._fail(job_id, "internal_error")
        finally:
            self.release_slot(record.connector_id)
            self._local_job_ids[lane_of(record.connector_id)] = None
            self._cancel_events.pop(job_id, None)
            self._release_job(connector, job_id)

    # -- running one job ---------------------------------------------------

    def _artifact_dir(self, job_id: str) -> Path:
        return self._settings.artifacts_root / job_id

    def _request_for(self, record: JobRecord) -> JobSubmitRequest:
        """The request of a job, without the notes this product keeps.

        A job that was made before the typed inputs are read the old
        way: its old capability names and its old references become the
        canonical shape here.
        """

        data = record.request or {}
        clean = {key: value for key, value in data.items() if key in REQUEST_FIELDS}
        request = JobSubmitRequest.model_validate(clean)
        return self._normalized(request)

    # -- the inputs of a job ------------------------------------------------

    def _resolve_inputs(
        self, request: JobSubmitRequest, staged_dir: Path | None = None
    ) -> list[tuple[JobInput, Path, str]]:
        """The inputs of a request, found on this Mac.

        Every input is found before the job is made: a picture that is
        not there is refused, and so is a picture that is not what the
        role says it is. A job that already placed its own copy of an
        input (it is picked up again after a restart) uses that copy, so
        deleting the original meanwhile does not break it.
        """

        found: list[tuple[JobInput, Path, str]] = []
        counters: dict[JobInputRole, int] = {}
        pictures: dict[tuple, tuple[Path, str]] = {}
        for item in request.inputs:
            ordinal = counters.get(item.role, 0) + 1
            counters[item.role] = ordinal
            identity = (item.source, item.id, item.artifact_id, item.ordinal)
            if item.source is JobInputSource.LIBRARY_ASSET and item.id.startswith("gallery:"):
                picture = parse_gallery_picture_id(item.id)
                if picture is not None:
                    identity = (JobInputSource.JOB_ARTIFACT, picture[0], picture[1], None)
            if item.role is JobInputRole.REFERENCE_IMAGE and identity in pictures:
                path, media = pictures[identity]
                found.append((item, path, media))
                continue
            stem = f"{item.role.value}-{ordinal:03d}"
            own = (
                sorted(staged_dir.glob(f"{stem}*"))
                if staged_dir is not None and staged_dir.is_dir()
                else []
            )
            own = [
                one for one in own
                if one.is_file() and (one.name == stem or one.name.startswith(stem + "."))
            ]
            if own:
                media = role_media(item.role)
                found.append((item, own[0], media))
                if item.role is JobInputRole.REFERENCE_IMAGE:
                    pictures[identity] = own[0], media
                continue
            path, media = self._resolve_one(item)
            wanted = role_media(item.role)
            if media != wanted:
                raise StudioMacError(
                    "invalid_request",
                    f"{item.role.value} must be {_MEDIA_ARTICLE.get(wanted, wanted)}.",
                    status=422,
                    field="inputs",
                    public=True,
                )
            found.append((item, path, media))
            if item.role is JobInputRole.REFERENCE_IMAGE:
                pictures[identity] = path, media
        return found

    def _resolve_one(self, item: JobInput) -> tuple[Path, str]:
        """One input, and the kind of media it really is."""

        if item.source in (JobInputSource.JOB_ARTIFACT, JobInputSource.UPLOAD):
            return self._resolve_artifact(item)
        if item.source is JobInputSource.LIBRARY_ASSET:
            return self._resolve_asset(item)
        if item.source is JobInputSource.VIDEO_LIBRARY:
            return self._resolve_video(item)
        raise StudioMacError(
            "invalid_request",
            "That input is not one this Mac knows.",
            status=422,
            field="inputs",
            public=True,
        )

    def _resolve_artifact(self, item: JobInput) -> tuple[Path, str]:
        """The picture of a job, by its name or by its place in the list."""

        if self._jobs.get(item.id) is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404,
                field="inputs",
            )
        artifacts = self._artifacts.list_for_job(item.id)
        if not artifacts:
            raise StudioMacError(
                "artifact_not_found",
                friendly_message("artifact_not_found"),
                status=404,
                field="inputs",
            )
        chosen: Any = None
        if item.artifact_id:
            chosen = next(
                (one for one in artifacts if one.artifact_id == item.artifact_id),
                None,
            )
        else:
            wanted = item.ordinal if item.ordinal is not None else 0
            chosen = next((one for one in artifacts if one.ordinal == wanted), None)
        if chosen is None:
            raise StudioMacError(
                "artifact_not_found",
                friendly_message("artifact_not_found"),
                status=404,
                field="inputs",
            )
        path = self._artifacts.safe_read_path(chosen)
        if path is None or not path.is_file():
            raise StudioMacError(
                "artifact_not_found",
                friendly_message("artifact_not_found"),
                status=404,
                field="inputs",
            )
        return path, _media_class(chosen.mime_type, path)

    def _resolve_asset(self, item: JobInput) -> tuple[Path, str]:
        """The picture of the library."""

        if self._assets is None:
            raise StudioMacError(
                "invalid_request",
                "That input is not one this Mac knows.",
                status=422,
                field="inputs",
                public=True,
            )
        asset = self._assets.get(item.id)
        if asset is None:
            raise StudioMacError(
                "asset_not_found", friendly_message("asset_not_found"), status=404,
                field="inputs",
            )
        path = self._assets.safe_read_path(asset)
        if path is None or not path.is_file():
            raise StudioMacError(
                "asset_not_found", friendly_message("asset_not_found"), status=404,
                field="inputs",
            )
        return path, _media_class(asset.mime_type, path)

    def _resolve_video(self, item: JobInput) -> tuple[Path, str]:
        """The clip of the Videos library."""

        if self._videos is None:
            raise StudioMacError(
                "invalid_request",
                "That input is not one this Mac knows.",
                status=422,
                field="inputs",
                public=True,
            )
        video = self._videos.get(item.id)
        if video is None:
            raise StudioMacError(
                "not_found", friendly_message("not_found"), status=404, field="inputs"
            )
        path = self._videos.safe_read_path(video)
        if path is None or not path.is_file():
            raise StudioMacError(
                "not_found", friendly_message("not_found"), status=404, field="inputs"
            )
        return path, _media_class(video.mime_type, path)

    def _stage_inputs(
        self, artifact_dir: Path, request: JobSubmitRequest
    ) -> tuple[StagedInput, ...]:
        """The inputs of a job, staged next to it and hashed.

        The name of a staged file says what it is: the role and the
        place of the input in its list. The place is the order the
        operator picked the inputs in: the ordinal of a request names
        an artifact of a job, and is not a place in this list.
        """

        return self._input_views(request, artifact_dir=artifact_dir)

    async def _stage_inputs_async(
        self, artifact_dir: Path, request: JobSubmitRequest
    ) -> tuple[StagedInput, ...]:
        """Stage inputs without moving repository reads onto a worker thread."""

        if not request.inputs:
            return ()
        artifact_dir.mkdir(parents=True, exist_ok=True)
        resolved = self._resolve_inputs(request, staged_dir=artifact_dir)
        staged: list[StagedInput] = []
        counters: dict[JobInputRole, int] = {}
        pictures: dict[Path, tuple[Path, str]] = {}
        named: set[tuple[JobInputRole, str, str, str | None]] = set()
        repeats = request.capability is Operation.JOIN
        for item, source, media in resolved:
            ordinal = counters.get(item.role, 0) + 1
            counters[item.role] = ordinal
            identity = (item.role, item.source.value, item.id, item.artifact_id)
            if identity in named and not repeats and item.role is not JobInputRole.REFERENCE_IMAGE:
                raise StudioMacError(
                    "invalid_request",
                    f"{item.role.value} is named twice.",
                    status=422,
                    field="inputs",
                    public=True,
                )
            named.add(identity)
            if item.role is JobInputRole.REFERENCE_IMAGE and source in pictures:
                destination, sha256 = pictures[source]
            else:
                suffix = _safe_suffix(source)
                destination = artifact_dir / f"{item.role.value}-{ordinal:03d}{suffix}"
                sha256 = await asyncio.to_thread(_place_and_hash, source, destination)
                if item.role is JobInputRole.REFERENCE_IMAGE:
                    pictures[source] = destination, sha256
            staged.append(
                StagedInput(
                    role=item.role,
                    source=item.source,
                    source_id=item.id,
                    artifact_id=item.artifact_id,
                    ordinal=ordinal,
                    path=destination,
                    media_type=media,
                    sha256=sha256,
                    is_pose=self._is_pose(item),
                    duration_s=self._input_duration_s(item),
                )
            )
        return tuple(staged)

    def _input_views(
        self,
        request: JobSubmitRequest,
        *,
        artifact_dir: Path | None = None,
    ) -> tuple[StagedInput, ...]:
        """Resolved inputs for quoting, or durable copies for submission.

        A quote reads the resolved local files directly. Submission places
        those same bytes in the job folder. Both paths share ordering,
        duplicate detection, hashes and measured duration metadata. Repeated
        reference pictures keep their places but share one staged file.
        """

        if not request.inputs:
            return ()
        if artifact_dir is not None:
            artifact_dir.mkdir(parents=True, exist_ok=True)
        resolved = self._resolve_inputs(request, staged_dir=artifact_dir)
        staged: list[StagedInput] = []
        counters: dict[JobInputRole, int] = {}
        pictures: dict[Path, tuple[Path, str]] = {}
        named: set[tuple[JobInputRole, str, str, str | None]] = set()
        # A join puts clips one after the other, and the same clip may be
        # put in twice: it is a decision of the operator, and the join
        # makes it as it was asked.
        repeats = request.capability is Operation.JOIN
        for item, source, media in resolved:
            ordinal = counters.get(item.role, 0) + 1
            counters[item.role] = ordinal
            identity = (item.role, item.source.value, item.id, item.artifact_id)
            if identity in named and not repeats and item.role is not JobInputRole.REFERENCE_IMAGE:
                raise StudioMacError(
                    "invalid_request",
                    f"{item.role.value} is named twice.",
                    status=422,
                    field="inputs",
                    public=True,
                )
            named.add(identity)
            if item.role is JobInputRole.REFERENCE_IMAGE and source in pictures:
                destination, sha256 = pictures[source]
            else:
                destination = source
                if artifact_dir is not None:
                    suffix = _safe_suffix(source)
                    destination = artifact_dir / f"{item.role.value}-{ordinal:03d}{suffix}"
                    _place(source, destination)
                sha256 = _file_sha256(destination)
                if item.role is JobInputRole.REFERENCE_IMAGE:
                    pictures[source] = destination, sha256
            staged.append(
                StagedInput(
                    role=item.role,
                    source=item.source,
                    source_id=item.id,
                    artifact_id=item.artifact_id,
                    ordinal=ordinal,
                    path=destination,
                    media_type=media,
                    sha256=sha256,
                    is_pose=self._is_pose(item),
                    duration_s=self._input_duration_s(item),
                )
            )
        return tuple(staged)

    def _input_duration_s(self, item: JobInput) -> float | None:
        """The measured length of a clip input, when its record knows it."""

        duration_ms: int | None = None
        if item.source is JobInputSource.VIDEO_LIBRARY and self._videos is not None:
            video = self._videos.get(item.id)
            duration_ms = video.duration_ms if video is not None else None
        elif item.source in (JobInputSource.JOB_ARTIFACT, JobInputSource.UPLOAD):
            artifacts = self._artifacts.list_for_job(item.id)
            if item.artifact_id:
                chosen = next(
                    (one for one in artifacts if one.artifact_id == item.artifact_id),
                    None,
                )
            else:
                wanted = item.ordinal if item.ordinal is not None else 0
                chosen = next(
                    (one for one in artifacts if one.ordinal == wanted), None
                )
            duration_ms = chosen.duration_ms if chosen is not None else None
        if duration_ms is None:
            return None
        return float(duration_ms) / 1000.0

    def _is_pose(self, item: JobInput) -> bool:
        """Whether an input is a pose picture of the library."""

        if item.source is not JobInputSource.LIBRARY_ASSET or self._assets is None:
            return False
        asset = self._assets.get(item.id)
        return asset is not None and str(asset.kind) in ("pose", "depth_pose")

    # -- provider trace and cost settlement --------------------------------

    def _provider_request(self, job_id: str) -> Any | None:
        if self._provider_requests is None:
            return None
        records = self._provider_requests.for_job(job_id)
        return records[-1] if records else None

    def _ensure_provider_request(
        self,
        record: JobRecord,
        spec: ConnectorSpec,
        request: JobSubmitRequest,
    ) -> Any | None:
        """Return the durable provider request, creating it once."""

        current = self._provider_request(record.job_id)
        if current is not None:
            return current
        if self._provider_requests is None:
            return None
        envelope = self._registry.capability_spec(spec.id, str(request.capability))
        model = self._model_of(envelope, request) if envelope is not None else ""
        return self._provider_requests.create_submitting(
            job_id=record.job_id,
            provider=spec.id,
            operation=str(request.capability),
            model=model,
        )

    def _settle_cost(
        self,
        job_id: str,
        *,
        usage_ticks: int | None,
        accepted: bool,
        release: bool = False,
    ) -> int | None:
        """Reconcile a reservation exactly once and return settled ticks."""

        if self._cost_ledger is None:
            return usage_ticks
        ledger = self._cost_ledger.get(job_id)
        if ledger is None:
            return usage_ticks
        if ledger.state != "reserved":
            return ledger.settled_ticks
        if usage_ticks is not None:
            settled = max(0, int(usage_ticks))
            state = "reconciled"
        elif release or not accepted:
            settled = 0
            state = "released"
        else:
            # The provider accepted the work but did not report usage. The
            # conservative settlement is the estimate that was reserved.
            settled = ledger.estimated_ticks
            state = "reconciled"
        return self._cost_ledger.reconcile(
            job_id,
            settled_ticks=settled,
            state=state,
        ).settled_ticks

    def _provider_may_have_accepted(
        self, job_id: str, external_id: str | None = None
    ) -> bool:
        """Whether a paid request reached the point where acceptance is possible.

        A provider-request row is created immediately before ``submit``. If
        that call then times out or loses its answer, the provider may have
        accepted the work even though no provider id reached this Mac. Only a
        job that never reached that point may safely be released to zero.
        """

        return bool(external_id) or self._provider_request(job_id) is not None

    @staticmethod
    def _cost_source(polled: PollResult, quote: int | None = None) -> str:
        """Where the settled figure of a job came from.

        ``provider`` when the provider told us what it charged,
        ``quote`` when it named a price before the job was made and
        reported no usage, ``estimate`` when it did not and the
        reservation was kept, and ``released`` when the money was given
        back.
        """

        said = str(polled.cost_source or "").strip()
        if said == "released":
            return "released"
        if said == "quote":
            return "quote"
        if (
            polled.provider_cost_in_usd_ticks is not None
            or polled.usage_cost_ticks is not None
        ):
            return "provider"
        if quote is not None:
            return "quote"
        return "estimate"

    @staticmethod
    def _settled_ticks(polled: PollResult, quote: int | None) -> int | None:
        """What the job cost: what the provider said, or what it quoted."""

        if polled.usage_cost_ticks is not None:
            return polled.usage_cost_ticks
        return quote

    @classmethod
    def _cost_result(
        cls, polled: PollResult, settled: int | None, quote: int | None = None
    ) -> dict[str, Any]:
        """The money of a job, as the job carries it.

        The figure of the provider and the settled figure are kept side
        by side, and the source of the settled one is said, so that the
        operator may see an estimate as an estimate.
        """

        provider_cost = polled.provider_cost_in_usd_ticks
        if provider_cost is None:
            provider_cost = polled.usage_cost_ticks
        answer: dict[str, Any] = {
            "provider_cost_in_usd_ticks": provider_cost,
            "cost_source": cls._cost_source(polled, quote),
        }
        if polled.error_code != "connector_declined" and polled.result:
            note = polled.result.get("note")
            if note:
                answer["note"] = note
        if settled is not None:
            answer["cost_in_usd_ticks"] = settled
        return answer

    def _finish_provider_request(
        self, job_id: str, *, status: str, error_code: str | None = None
    ) -> None:
        if self._provider_requests is None:
            return
        current = self._provider_request(job_id)
        if current is None or current.status in ("completed", "failed", "cancelled"):
            return
        self._provider_requests.finish(
            current.request_id, status=status, error_code=error_code
        )

    async def run_job(self, job_id: str) -> None:
        """Take one job from its current state to its final one."""

        record = self._jobs.get(job_id)
        if record is None:
            return
        connector = self._registry.connector(record.connector_id)
        spec = connector.spec
        cancel_event = asyncio.Event()
        self._cancel_events[job_id] = cancel_event
        artifact_dir = self._artifact_dir(job_id)
        try:
            async with self._semaphore(spec.id, spec.concurrency):
                await self._run_states(record, connector, spec, cancel_event, artifact_dir)
        except asyncio.CancelledError:
            raise
        except StudioMacError as exc:
            self._fail(
                job_id,
                exc.code,
                settled_cost_ticks=exc.settled_cost_ticks,
                message=_safe_message(exc),
                refusal_code=exc.provider_refusal_code,
            )
        except Exception as exc:  # noqa: BLE001 - a job never breaks the product
            LOGGER.error("job failed: %s", sanitize_exception(exc))
            self._fail(job_id, "internal_error")
        finally:
            self.release_slot(record.connector_id)
            self._cancel_events.pop(job_id, None)
            self._release_job(connector, job_id)

    async def _run_states(
        self,
        record: JobRecord,
        connector: Connector,
        spec: ConnectorSpec,
        cancel_event: asyncio.Event,
        artifact_dir: Path,
    ) -> None:
        job_id = record.job_id
        request = self._request_for(record)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        staged = await self._stage_inputs_async(artifact_dir, request)
        provider_request = self._provider_request(job_id)
        if not record.external_id:
            # The job has not reached its connector yet. The request is read
            # again here, so that a cancel that arrived in the meantime is
            # never missed.
            current = self._jobs.get(job_id)
            if current is None:
                return
            if current.cancel_requested or cancel_event.is_set():
                await self._cancel_job(job_id, connector, None)
                return
            # The disk room and the nodes are checked here, right before
            # the render starts: a picture that waits a long time may find
            # a different amount of free disk than the one that waited.
            preflight = getattr(connector, "preflight", None)
            if callable(preflight):
                await preflight(request)
            provider_request = self._ensure_provider_request(
                current, spec, request
            )
            context = SubmitContext(
                job_id=job_id,
                request=request,
                artifact_dir=artifact_dir,
                inputs=staged,
                cancelled=lambda: cancel_event.is_set() or self._cancel_requested(job_id),
                report_progress=lambda text: self._set_progress(job_id, text),
            )
            # Once the connector call begins the provider may accept work.
            # It is no longer a queued job that can be cancelled without
            # reaching the provider.
            record = self._jobs.transition(
                job_id,
                expected={JobState.QUEUED, JobState.SUBMITTED},
                state=JobState.SUBMITTED,
            )
            try:
                submitted = await connector.submit(context)
            except StudioMacError:
                # A connector that stopped because the job was cancelled
                # ends it as cancelled, not failed.
                if cancel_event.is_set() or self._cancel_requested(job_id):
                    await self._cancel_job(job_id, connector, None)
                    return
                raise
            if self._provider_requests is not None and provider_request is not None:
                provider_request = self._provider_requests.mark_submitted(
                    provider_request.request_id,
                    provider_request_id=(
                        submitted.provider_request_id or submitted.external_id
                    ),
                )
            record = self._jobs.transition(
                job_id,
                expected={JobState.SUBMITTED},
                state=submitted.initial_state,
                external_id=submitted.external_id,
            )
        else:
            # A fresh connector instance has none of the transient state of
            # the process that submitted this durable job. Connectors that
            # need it rebuild it from the stored request and provider id.
            reattach = getattr(connector, "reattach", None)
            if callable(reattach):
                await reattach(record.external_id, request, artifact_dir)
            provider_request = self._ensure_provider_request(record, spec, request)
            if (
                self._provider_requests is not None
                and provider_request is not None
                and provider_request.status == "submitting"
            ):
                provider_request = self._provider_requests.mark_submitted(
                    provider_request.request_id,
                    provider_request_id=record.external_id,
                )

        deadline = time.monotonic() + spec.poll_timeout_s
        cancel_tries = 0
        while True:
            if cancel_event.is_set() or self._cancel_requested(job_id):
                await self._cancel_job(job_id, connector, record.external_id)
                return
            polled = await connector.poll(record.external_id)
            if self._provider_requests is not None and provider_request is not None:
                provider_request = self._provider_requests.mark_polled(
                    provider_request.request_id,
                    status=(
                        "running"
                        if polled.state is JobState.RUNNING
                        else provider_request.status
                    ),
                )
            if polled.state is JobState.FAILED:
                # A refusal keeps one private thing: the short code the
                # provider named. It goes to the refusal log of the
                # operator, and nowhere else.
                if (
                    polled.error_code == "connector_declined"
                    and polled.provider_refusal_code
                ):
                    refusal_log.append(
                        provider=record.connector_id,
                        job_id=job_id,
                        code=polled.provider_refusal_code,
                    )
                quote = self._quotes.pop(job_id, None)
                settled = self._settle_cost(
                    job_id,
                    usage_ticks=self._settled_ticks(polled, quote),
                    accepted=True,
                )
                failed = self._jobs.transition(
                    job_id,
                    expected=ACTIVE_STATES,
                    state=JobState.FAILED,
                    result=self._cost_result(polled, settled, quote),
                    error_code=polled.error_code or "internal_error",
                    error_message=(
                        polled.error_message[:500]
                        if polled.error_message
                        and polled.error_code != "connector_declined"
                        else friendly_message(polled.error_code or "internal_error")
                    ),
                    completed_at=self._clock(),
                )
                self._finish_provider_request(
                    job_id,
                    status="failed",
                    error_code=polled.error_code or "internal_error",
                )
                return
            if polled.state is JobState.COMPLETED:
                break
            if polled.state is not record.state:
                record = self._jobs.transition(
                    job_id, expected=ACTIVE_STATES, state=polled.state
                )
            if time.monotonic() > deadline:
                try:
                    await connector.cancel(record.external_id)
                except Exception as exc:
                    # A few tries while the engine answers; after that the
                    # lane is released so one lost engine never blocks it.
                    cancel_tries += 1
                    LOGGER.error(
                        "timed-out render cancel not confirmed (try %d): %s",
                        cancel_tries,
                        sanitize_exception(exc),
                    )
                    if cancel_tries < 5:
                        deadline = time.monotonic() + self._poll_interval_s()
                        await asyncio.sleep(self._poll_interval_s())
                        continue
                self._quotes.pop(job_id, None)
                settled = self._settle_cost(
                    job_id, usage_ticks=None, accepted=True
                )
                failed = self._jobs.transition(
                    job_id,
                    expected=ACTIVE_STATES,
                    state=JobState.FAILED,
                    error_code="connector_timeout",
                    error_message=friendly_message("connector_timeout"),
                    completed_at=self._clock(),
                )
                self._finish_provider_request(
                    job_id, status="failed", error_code="connector_timeout"
                )
                return
            await asyncio.sleep(
                max(0.0, min(polled.retry_after_s, self._poll_interval_s()))
            )

        # The job was stopped while the picture was coming back: it stays
        # cancelled, and the late result does not change that.
        if cancel_event.is_set() or self._cancel_requested(job_id):
            await self._cancel_job(job_id, connector, record.external_id)
            return
        try:
            record = self._jobs.transition(
                job_id, expected=ACTIVE_STATES, state=JobState.FETCHING
            )
        except StudioMacError:
            return
        artifact_dir.mkdir(parents=True, exist_ok=True)
        fetched = await connector.fetch(
            record.external_id, dict(polled.result or {}), artifact_dir
        )
        files = [Path(item) for item in fetched.files]
        mime_types = list(fetched.mime_types)
        result: dict[str, Any] = dict(polled.result or {})
        result.update(dict(fetched.result or {}))
        try:
            for index, path in enumerate(files):
                mime_type = (
                    mime_types[index] if index < len(mime_types) else "image/png"
                )
                media = _artifact_media(mime_type, record.media_type)
                # A clip is measured as it comes in: the gallery shows
                # its length. A clip that cannot be measured keeps none.
                facts = await _video_facts(path) if media is MediaType.VIDEO else None
                self._artifacts.create_owned_from_temp(
                    job_id=job_id,
                    temp_path=path,
                    mime_type=mime_type,
                    media_type=media,
                    ordinal=index,
                    duration_ms=facts.duration_ms if facts else None,
                    video_size=(facts.width, facts.height) if facts else None,
                    max_bytes=(
                        CLEAN_VOICE_ARTIFACT_MAX_BYTES
                        if record.tool_id == "clean-voice"
                        else None
                    ),
                )
        except StudioMacError:
            self._remove_incoming(artifact_dir)
            raise
        current = self._jobs.get(job_id)
        if (
            current is None
            or current.state is JobState.CANCELLED
            or cancel_event.is_set()
            or self._cancel_requested(job_id)
        ):
            # The job was cancelled while the picture came back. It stays
            # cancelled: a late result never overwrites that.
            if current is not None and current.state is not JobState.CANCELLED:
                await self._cancel_job(job_id, connector, record.external_id)
            await self._finalize(connector, record.external_id)
            return
        quote = self._quotes.pop(job_id, None)
        settled = self._settle_cost(
            job_id,
            usage_ticks=self._settled_ticks(polled, quote),
            accepted=True,
        )
        if settled is not None:
            result["cost_in_usd_ticks"] = settled
        # The figure of the provider is kept beside the settled one, and
        # it is said where the settled one came from: the provider told
        # us, it named a price before the job was made, the reservation
        # was kept, or the money was given back.
        provider_cost = polled.provider_cost_in_usd_ticks
        if provider_cost is None:
            provider_cost = polled.usage_cost_ticks
        result["provider_cost_in_usd_ticks"] = provider_cost
        result["cost_source"] = self._cost_source(polled, quote)
        try:
            finished_record = self._jobs.transition(
                job_id,
                expected=ACTIVE_STATES,
                state=JobState.COMPLETED,
                result=result,
                completed_at=self._clock(),
            )
        except StudioMacError:
            return
        self._finish_provider_request(job_id, status="completed")
        self._save_pose_picture(finished_record)
        self._save_cover(finished_record)
        await self._finalize(connector, record.external_id)

    def _cover_store(self, record: JobRecord) -> Any | None:
        """Where the picture of this cover job is kept.

        The job says which kind of thing it belongs to. A Mac that does
        not know that kind has no place to keep the picture, and the
        job is left alone.
        """

        request = getattr(record, "request", None) or {}
        kind = str(request.get("cover_kind") or COVER_KIND_PROMPT)
        store = self._cover_stores.get(kind)
        if store is not None:
            return store
        if kind == COVER_KIND_PROMPT and self._presets is not None:
            return PresetCoverStore(self._presets)
        return None

    def _save_cover(self, record: JobRecord) -> None:
        """A job that made a picture sets the cover of its thing.

        The job is tagged: the picture of a job that made a cover becomes
        the cover of the thing it belongs to, and the job keeps that as
        its parent. Every other job is left alone, and a cover job that
        failed never gets here: the shelf keeps exactly what it had.
        """

        if record.tool_id not in COVER_TOOL_ID_SET:
            return
        store = self._cover_store(record)
        if store is None:
            return
        try:
            with transaction(self._jobs._conn):
                saved = save_cover(store, self._artifacts, record)
                if saved:
                    result = dict(record.result or {})
                    result[COVER_SAVED_KEY] = True
                    self._jobs.set_result(record.job_id, result)
        except Exception as exc:  # noqa: BLE001 - the picture is made either way
            LOGGER.error(
                "the cover could not be saved: %s", sanitize_exception(exc)
            )
            return

    def _save_pose_picture(self, record: JobRecord) -> None:
        """A job that made a pose picture puts it in the Pose library.

        The job is tagged: the picture of a job that made a pose is kept
        in the library, with the job as its parent. Every other job is
        left alone, and a pose job that failed never gets here: the
        library keeps exactly what it had.

        The job says afterwards that its picture is in the library: a
        picture that is taken away on purpose is not put back again.
        """

        if record.tool_id != POSE_MAKER_TOOL_ID:
            return
        try:
            saved = save_pose_picture(self._artifacts, self._assets, record)
        except Exception as exc:  # noqa: BLE001 - the picture is made either way
            LOGGER.error(
                "the pose picture could not be saved: %s", sanitize_exception(exc)
            )
            return
        if saved is None:
            return
        result = dict(record.result or {})
        result[POSE_SAVED_KEY] = True
        try:
            self._jobs.set_result(record.job_id, result)
        except Exception as exc:  # noqa: BLE001 - the mark is not the picture
            LOGGER.error(
                "the pose picture could not be marked: %s", sanitize_exception(exc)
            )

    def _set_progress(self, job_id: str, text: str | None) -> None:
        """Keep the words a running job says about how far it has come."""

        words = " ".join(str(text or "").split())[:120]
        if words:
            self._progress[job_id] = words
        else:
            self._progress.pop(job_id, None)

    def progress_text(self, job_id: str) -> str | None:
        """The words of a running job about how far it has come, if any."""

        return self._progress.get(job_id)

    def _release_job(self, connector: Connector, job_id: str) -> None:
        """A job ended any way at all: its progress words go, and the
        connector may remove what it put on its machine for the job."""

        self._progress.pop(job_id, None)
        release = getattr(connector, "release_job", None)
        if not callable(release):
            return
        try:
            release(job_id)
        except Exception as exc:  # noqa: BLE001 - a cleanup must not fail the job
            LOGGER.error("release failed: %s", sanitize_exception(exc))

    @staticmethod
    async def _finalize(connector: Connector, external_id: str | None) -> None:
        """Let the connector clean up after a finished job.

        A connector that keeps its own copies of the output deletes them
        here, once the job's own artifacts are stored. A connector without
        the hook is left alone.
        """

        finalize = getattr(connector, "finalize", None)
        if not callable(finalize) or not external_id:
            return
        try:
            await finalize(external_id)
        except Exception as exc:  # noqa: BLE001 - a cleanup must not fail the job
            LOGGER.error("finalize failed: %s", sanitize_exception(exc))

    def _cancel_requested(self, job_id: str) -> bool:
        current = self._jobs.get(job_id)
        return bool(current and current.cancel_requested)

    @staticmethod
    def _remove_incoming(artifact_dir: Path) -> None:
        try:
            for item in artifact_dir.glob(".incoming-*"):
                item.unlink()
        except OSError:
            pass

    def _fail(
        self,
        job_id: str,
        code: str,
        *,
        settled_cost_ticks: int | None = None,
        message: str | None = None,
        refusal_code: str | None = None,
    ) -> None:
        """The job failed, and the row says why.

        The words of the row are the friendly words of the code, unless
        the studio wrote the message itself: a validation the operator
        can act on is shown as it is. The answer of a provider is never
        shown: it may carry the prompt back.

        A refusal keeps one private thing: the short code the provider
        named. It is written down in the refusal log of the operator and
        nowhere else, and only when the job failed because the provider
        declined it.
        """

        try:
            current = self._jobs.get(job_id)
            if current is None:
                return
            if code == "connector_declined" and refusal_code:
                refusal_log.append(
                    provider=current.connector_id,
                    job_id=job_id,
                    code=refusal_code,
                )
            self._quotes.pop(job_id, None)
            provider_request = self._provider_request(job_id)
            # A request the provider never accepted has no provider id: it
            # cost nothing, whatever the reason it was refused.
            attempted = bool(current.external_id) or provider_request is not None
            # A provider id is the durable proof that the provider accepted
            # the request: after that, nothing turns the reservation into a
            # zero charge. Without one, a plain refusal cost nothing; only a
            # timeout or a lost answer may have been accepted unseen.
            definite_no_charge = not current.external_id and code in {
                "connector_not_configured",
                "connector_declined",
                "connector_unauthorized",
                "connector_busy",
                "invalid_request",
                "unsupported_capability",
                "restart_before_submit",
            }
            settled = self._settle_cost(
                job_id,
                usage_ticks=settled_cost_ticks,
                accepted=attempted and not definite_no_charge,
                release=definite_no_charge or not attempted,
            )
            failed = self._jobs.transition(
                job_id,
                expected=ACTIVE_STATES,
                state=JobState.FAILED,
                error_code=code,
                error_message=message or friendly_message(code),
                completed_at=self._clock(),
            )
            self._finish_provider_request(
                job_id, status="failed", error_code=code
            )
        except StudioMacError:
            pass
