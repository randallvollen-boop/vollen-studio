"""The job routes: submit, list, read, cancel, delete, serve and import."""

from __future__ import annotations

import os
import uuid
import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse
from pydantic import ValidationError

from studio_mac import estimates
from studio_mac import sizes
from studio_mac.characters import characters_of
from studio_mac.db import transaction
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.api.uploads import read_body_limited
from studio_mac.videos import MAX_VIDEO_BYTES
from studio_mac.models import (
    ArtifactPublic,
    ConnectorKind,
    ErrorBody,
    JobListResponse,
    JobInputThumbPublic,
    JobInputSummaryPublic,
    JobPrivateRequest,
    JobPublic,
    JobRecipe,
    JobState,
    JobSubmitRequest,
    MediaType,
    QueueItemPublic,
    QueueResponse,
    RecipeCharacterPublic,
    RecipeLoraPublic,
    RecipeInputPublic,
    RecipeReferencePublic,
)
from studio_mac.covers import COVER_TOOL_IDS
from studio_mac.pose_cards import PANEL_TOOL_ID
from studio_mac.registry import tool_label
from studio_mac.repositories import ArtifactRecord, JobRecord, QueueSnapshot
from studio_mac.ffmpeg_tools import make_poster, probe_video
from studio_mac.thumbnails import thumbnail

router = APIRouter()

#: The largest file the interface may upload.
MAX_UPLOAD_BYTES = 100 * 1024 * 1024

#: The longest side of a generated thumbnail.
THUMBNAIL_EDGE = 512

#: The longest a "Download, no pauses" cut may take before it is stopped.
NO_PAUSES_TIMEOUT_S = 120

#: The tools that may bring a picture into the gallery.
IMPORT_TOOLS = {
    "gallery-upload": "gallery",
    "crop": "crop",
    "frame": "frame",
    "browser-upscale": "upscale",
    "browser-upscale-clip": "animate",
}

#: The file types the gallery accepts.
IMPORT_MIME_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "video/mp4": ".mp4",
}

#: The connector an imported picture belongs to. Nothing rendered it.
IMPORT_CONNECTOR_ID = "browser_import"

#: The tool of a job that holds the bytes of an input of another job.
#: Such a job is not a gallery picture: it is a file that rides a job.
INPUT_TOOL_ID = "job-input"

#: The capability of such a job. It is not one of the studio's own: the
#: job holds a file and makes nothing.
INPUT_CAPABILITY = "input"

#: The kinds of file an input upload accepts. Only a sound may be
#: uploaded this way: a picture comes in through the gallery, and a clip
#: through the Videos library.

#: The sound types an input upload accepts, as the browser names them. A
#: provider that takes a sound takes a WAV or an MP3, and nothing else;
#: the tool that cleans a voice takes an M4A and a FLAC as well.
INPUT_MIME_TYPES = frozenset({
    "audio/wav", "audio/x-wav", "audio/wave",
    "audio/mpeg", "audio/mp3",
    "audio/mp4", "audio/m4a", "audio/x-m4a",
    "audio/flac", "audio/x-flac",
})

#: The most a sound file may weigh. The words that say so are the
#: studio's own: the file is refused before it is kept.
INPUT_MAX_BYTES = 15 * 1024 * 1024

#: Clean voice alone takes large audio and video files. Its dedicated
#: endpoint streams them to disk; the shared Animate sound endpoint keeps
#: the smaller limit above.
CLEAN_VOICE_INPUT_MAX_BYTES = 2 * 1024 * 1024 * 1024

#: Clean voice takes any sound or video ffmpeg can read: a phone may name
#: its type in a way no short list foresees, so the type only has to be a
#: well-formed audio or video type. ffmpeg decides the rest.
CLEAN_VOICE_INPUT_TYPE = re.compile(r"^(audio|video)/[a-z0-9][a-z0-9.+-]{0,60}$")

#: The type of a file whose type was not given, by its name.
CLEAN_VOICE_SUFFIX_MIME_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
    ".caf": "audio/x-caf",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".qta": "audio/mp4",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".m4v": "video/x-m4v",
    ".3gp": "video/3gpp",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
}

CLEAN_VOICE_INPUT_TYPES_MESSAGE = (
    "That file is not a sound or a video. Use a sound or video file, "
    "such as WAV, MP3, M4A, MP4 or MOV."
)

#: The connector the pictures of the old profile carry.
LEGACY_CONNECTOR_ID = "legacy_import"

#: The source label of a picture that came out of the folder of ComfyUI.
COMFY_SOURCE = "comfyui"

#: The states a job may still move on from. A job in one of them is still
#: being made: it cannot be deleted yet, only cancelled.
ACTIVE_STATES = frozenset(
    {JobState.QUEUED, JobState.SUBMITTED, JobState.RUNNING, JobState.FETCHING}
)

#: The states of the jobs that did not finish: they failed, or they were
#: stopped. They are not pictures, so they do not take a tile.
UNFINISHED_STATES = ("failed", "cancelled")

#: The view of the gallery that holds only the pictures.
PICTURES_VIEW = "pictures"

#: The view of the gallery that holds only the jobs that did not finish.
UNFINISHED_VIEW = "unfinished"

#: The marker the old importer writes into the request of a job.
LEGACY_REQUEST_SOURCE = "legacy_import"

#: How much of a prompt the queue sheet shows.
PROMPT_PREVIEW_CHARS = 60



#: How much of a prompt the tile of a job on its way shows.
TILE_PROMPT_CHARS = 200


def _prompt_preview(prompt: str | None, limit: int = PROMPT_PREVIEW_CHARS) -> str:
    """The first words of a job, for the queue sheet or a tile."""

    text = str(prompt or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def public_artifact(
    job_id: str,
    artifact: ArtifactRecord,
    *,
    video_duration_s: int | None = None,
) -> ArtifactPublic:
    """The public view of one artifact. It carries no path."""

    thumbnail: str | None = None
    duration_ms = artifact.duration_ms
    if artifact.media_type is MediaType.IMAGE:
        thumbnail = f"/api/jobs/{job_id}/artifacts/{artifact.artifact_id}/thumbnail"
    elif artifact.media_type is MediaType.VIDEO:
        # The poster frame of a clip: the small picture a tile shows.
        thumbnail = f"/api/jobs/{job_id}/artifacts/{artifact.artifact_id}/poster"
        # Generated artifacts predate the reference-video probe and may not
        # carry measured media metadata. The provider's settled result still
        # gives the tile its duration without exposing the rest of the result.
        if duration_ms is None and video_duration_s is not None:
            duration_ms = max(0, video_duration_s) * 1000
    return ArtifactPublic(
        artifact_id=artifact.artifact_id,
        media_type=artifact.media_type,
        mime_type=artifact.mime_type,
        byte_size=artifact.byte_size,
        width=artifact.width,
        height=artifact.height,
        duration_ms=duration_ms,
        url=f"/api/jobs/{job_id}/artifacts/{artifact.artifact_id}",
        thumbnail_url=thumbnail,
    )


def job_estimate(
    app,
    record: JobRecord,
    known: dict[tuple[Any, ...], Any] | None = None,
) -> dict[str, Any] | None:
    """How long this kind of render takes on this Mac.

    Only a render made on this Mac has a time to speak of: a service that
    runs elsewhere keeps its own words.
    """

    if record.connector_kind is not ConnectorKind.LOCAL:
        return None
    # Only a picture is counted here: a clip has no time to speak of.
    if record.media_type is MediaType.VIDEO:
        return None
    # A stored job is counted by the pictures it really carries: the
    # limit of this moment says nothing about a render that was made
    # with more. The job itself is told to the estimator: a job that is
    # running is not the job before itself, and it may still be paying
    # the load of a model that changed.
    return estimates.job_estimate(
        app.state.db,
        record.request,
        estimates.MAX_REFERENCE_PICTURES,
        connector_id=record.connector_id,
        job_id=record.job_id,
        known=known,
    )


def _details_record(record: JobRecord) -> JobRecord:
    """Keep rejected field values in storage, not in typed detail widgets."""

    if record.started_at is None and record.state is JobState.FAILED and record.external_id is None:
        try:
            JobSubmitRequest.model_validate(record.request)
        except ValidationError as error:
            invalid = {item["loc"][0] for item in error.errors() if item.get("loc")}
            return replace(record, request={
                key: value for key, value in record.request.items() if key not in invalid
            })
    return record


def _progress_of(app, record: JobRecord) -> str | None:
    """What a running job says about how far it has come, if anything."""

    if record.state not in ACTIVE_STATES:
        return None
    reader = getattr(app.state.runner, "progress_text", None)
    return reader(record.job_id) if callable(reader) else None


def public_job(
    app,
    record: JobRecord,
    queue: QueueSnapshot | None = None,
    known: dict[tuple[Any, ...], Any] | None = None,
    with_text: bool = False,
) -> JobPublic:
    """The public view of one job. It carries no prompt and no file name.

    The words of a job are only in the view of the one job that is
    looked at: a list of jobs does not carry the transcript of a sound.
    """

    record = _details_record(record)
    artifacts = app.state.artifacts.list_for_job(record.job_id)
    error = None
    if record.error_code:
        error = ErrorBody(
            code=record.error_code,
            message=record.error_message or friendly_message(record.error_code),
        )
    snapshot = queue if queue is not None else app.state.jobs.queue_snapshot()
    estimate = job_estimate(app, record, known)
    result = record.result or {}
    video_duration_s = _as_int(result.get("duration"))
    # A job on its way has no picture of its own yet: its tile shows its
    # words and what it was given instead.
    active = record.state in ACTIVE_STATES
    return JobPublic(
        job_id=record.job_id,
        tool_id=record.tool_id,
        connector_id=record.connector_id,
        connector_kind=record.connector_kind,
        media_type=record.media_type,
        state=record.state,
        created_at=record.created_at,
        updated_at=record.updated_at,
        completed_at=record.completed_at,
        parent_job_id=record.parent_job_id,
        error=error,
        artifacts=[
            public_artifact(
                record.job_id, item, video_duration_s=video_duration_s
            )
            for item in artifacts
        ],
        queue_position=snapshot.positions.get(record.job_id),
        eta_s=snapshot.etas.get(record.job_id),
        started_at=record.started_at,
        estimate_s=estimate["estimate_s"] if estimate else None,
        low_s=estimate["low_s"] if estimate else None,
        high_s=estimate["high_s"] if estimate else None,
        text=_as_text(result.get("text")) if with_text else None,
        private=record.hidden_private,
        prompt_preview=(
            _prompt_preview(record.request.get("prompt"), TILE_PROMPT_CHARS) or None
            if active and isinstance(record.request, dict) else None
        ),
        # The one job looked at shows what was attached, whatever its state.
        inputs=_input_thumbs(app, record) if active or with_text else None,
        inputs_summary=_inputs_summary(app, record),
        capability=record.capability,
        progress_text=_progress_of(app, record),
    )


def record_submit_failure(
    app, payload: JobSubmitRequest | dict[str, Any], error: StudioMacError
) -> None:
    """Keep an unsuccessful Make without queueing it or staging its inputs."""

    data = payload.model_dump(mode="json") if isinstance(payload, JobSubmitRequest) else payload
    tool_id = data.get("tool_id") if isinstance(data.get("tool_id"), str) else "unknown"
    connector_id = data.get("connector_id") if isinstance(data.get("connector_id"), str) else "unknown"
    operation = data.get("capability") if isinstance(data.get("capability"), str) else "unknown"
    registry = app.state.registry
    spec = registry.spec(connector_id) if registry.has(connector_id) else None
    capability = registry.capability_spec(connector_id, operation)
    now = app.state.runner.now()
    hidden_private = False
    if isinstance(payload, JobSubmitRequest):
        hidden_private = app.state.runner._inputs_are_private(payload)
    # Read only the ownership of inputs, never the files. This also covers
    # older clients and requests that could not pass model validation.
    for field in ("inputs", "references"):
        items = data.get(field)
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            source_id = item.get("job_id")
            asset_id = item.get("asset_id")
            if item.get("source") == "job_artifact":
                source_id = item.get("id")
            elif item.get("source") == "library_asset":
                asset_id = item.get("id")
            if isinstance(asset_id, str):
                if asset_id.startswith("gallery:"):
                    source_id = asset_id.split(":")[1]
                else:
                    asset = app.state.assets.metadata(asset_id)
                    source_id = asset.source_job_id if asset else None
            source = app.state.jobs.get(source_id) if isinstance(source_id, str) else None
            hidden_private = hidden_private or bool(source and source.hidden_private)
    app.state.jobs.create(JobRecord(
        job_id=uuid.uuid4().hex,
        tool_id=tool_id,
        capability=operation,
        connector_id=connector_id,
        connector_kind=spec.kind if spec else ConnectorKind.API,
        media_type=capability.media_type if capability else MediaType.IMAGE,
        state=JobState.FAILED,
        external_id=None,
        request=data,
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=now,
        error_code=error.code,
        error_message=error.message,
        parent_job_id=data.get("parent_job_id") if isinstance(data.get("parent_job_id"), str) else None,
        privacy="private",
        offbox_consent_at=now if data.get("offbox_consent") is True else None,
        hidden_private=hidden_private,
    ))


@router.post("/api/jobs", status_code=202, response_model=JobPublic)
async def submit_job(payload: JobSubmitRequest, request: Request) -> JobPublic:
    """Take a job. It runs in the background; this answers at once."""

    app = request.app
    if payload.lead_loras:
        # Tool LoRAs are chosen by server-side tools. A browser or API caller
        # may choose library LoRAs, but may not name an arbitrary model file.
        raise StudioMacError(
            "invalid_request",
            "Tool LoRAs may only be chosen by a tool of this Mac.",
            status=422,
            field="lead_loras",
        )
    try:
        record = await app.state.runner.submit(payload)
    except StudioMacError as error:
        if (400 <= error.status < 500 and error.status not in (401, 403)
                and error.code != "connector_declined"):
            record_submit_failure(app, payload, error)
        raise
    return public_job(app, record)


@router.get("/api/jobs", response_model=JobListResponse)
async def list_jobs(
    request: Request,
    limit: int = 60,
    before: str | None = None,
    media_type: str | None = None,
    page: int | None = None,
    view: str | None = None,
    tool_id: str | None = None,
    show_private: bool = False,
) -> JobListResponse:
    """The gallery: the newest jobs first, with a cursor for the next page.

    A page number turns the gallery into pages: the answer then says how
    many jobs there are and how many pages they take. Without one the
    answer is the pictures and the cursor, as it always was, and the
    page fields are empty.

    The pictures this Mac made for itself - the covers of the saved
    prompts - are left out of the gallery. A filter that names the tool
    brings them back. The panels of a cut are never in the gallery, not
    even when the filter names their tool.
    """

    app = request.app
    cursor: datetime | None = None
    if before:
        try:
            cursor = datetime.fromisoformat(before)
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That page marker is not valid.",
                status=400,
                field="before",
            ) from exc
        if cursor.tzinfo is None:
            cursor = cursor.replace(tzinfo=timezone.utc)
    kind: MediaType | None = None
    if media_type:
        try:
            kind = MediaType(media_type)
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That media type is not known on this Mac.",
                status=400,
                field="media_type",
            ) from exc
    states: tuple[str, ...] | None = None
    exclude_states: tuple[str, ...] = ()
    if view:
        if view == PICTURES_VIEW:
            exclude_states = UNFINISHED_STATES
        elif view == UNFINISHED_VIEW:
            states = UNFINISHED_STATES
        elif view != "all":
            raise StudioMacError(
                "invalid_request",
                "That view is not known on this Mac.",
                status=400,
                field="view",
            )
    size = max(1, min(int(limit), 200))
    offset = 0
    number: int | None = None
    if page is not None:
        number = max(1, int(page))
        offset = (number - 1) * size
    # The pictures this Mac made for itself are not gallery pictures:
    # they stand for a saved prompt. A filter that names the tool shows
    # them and only them.
    tool_ids: tuple[str, ...] = ()
    exclude_tool_ids: tuple[str, ...] = ()
    if view == "all":
        # Jobs are rows, not pictures: internal jobs belong here too.
        kind = None
    elif tool_id:
        tool_ids = (str(tool_id),)
        # A cut panel is a piece of a card and never a picture of the
        # gallery: not even when the filter names its tool.
        if str(tool_id) == PANEL_TOOL_ID:
            exclude_tool_ids = (PANEL_TOOL_ID,)
    else:
        # The pictures this Mac made for itself are not gallery pictures:
        # a cover stands for a saved prompt, a pose in words or an
        # expression, and a cut panel is a piece of a card. A file that
        # rides a job is not a gallery item either. A filter that names
        # the tool brings them back.
        exclude_tool_ids = (
            tuple(COVER_TOOL_IDS.values()) + (PANEL_TOOL_ID, INPUT_TOOL_ID)
        )
    records, next_cursor = app.state.jobs.list_gallery(
        limit=size,
        before=cursor,
        media_type=kind,
        offset=offset,
        states=states,
        exclude_states=exclude_states,
        tool_ids=tool_ids,
        exclude_tool_ids=exclude_tool_ids,
        include_private=show_private,
        include_internal=view == "all",
    )
    queue = app.state.jobs.queue_snapshot()
    known: dict[tuple[Any, ...], Any] = {}
    if number is None:
        return JobListResponse(
            items=[public_job(app, record, queue, known) for record in records],
            next=next_cursor,
        )
    total = app.state.jobs.count_gallery(
        media_type=kind,
        states=states,
        exclude_states=exclude_states,
        tool_ids=tool_ids,
        exclude_tool_ids=exclude_tool_ids,
        include_private=show_private,
        include_internal=view == "all",
    )
    pages = (total + size - 1) // size
    return JobListResponse(
        items=[public_job(app, record, queue, known) for record in records],
        next=next_cursor,
        total=total,
        page=number,
        pages=pages,
    )


@router.get("/api/queue", response_model=QueueResponse)
async def queue_state(request: Request) -> QueueResponse:
    """The local queue: what runs now and what waits for its turn."""

    app = request.app
    snapshot = app.state.jobs.queue_snapshot()
    items: list[QueueItemPublic] = []
    for item in snapshot.items:
        # A Private job is counted, but its words and picture are not
        # listed in the queue sheet.
        owner = app.state.jobs.get(item.job_id)
        if owner is not None and owner.hidden_private:
            continue
        thumbnail = None
        for artifact in app.state.artifacts.list_for_job(item.job_id):
            if artifact.media_type is MediaType.IMAGE:
                thumbnail = (
                    f"/api/jobs/{item.job_id}/artifacts/"
                    f"{artifact.artifact_id}/thumbnail"
                )
                break
        # What the job was asked for, and the engine it rode: the queue
        # sheet tells the clip edits apart from the pictures.
        capability = None
        engine_id = None
        if owner is not None:
            capability = owner.capability or None
            request_data = owner.request or {}
            engine_id = str(request_data.get("engine_id") or "") or None
        items.append(
            QueueItemPublic(
                job_id=item.job_id,
                tool_id=item.tool_id,
                state=item.state,
                position=item.position,
                eta_s=item.eta_s,
                started_at=item.started_at,
                created_at=item.created_at,
                prompt_preview=_prompt_preview(item.prompt),
                thumbnail_url=thumbnail,
                estimate_s=item.estimate_s,
                low_s=item.low_s,
                high_s=item.high_s,
                capability=capability,
                engine_id=engine_id,
                progress_text=(
                    _progress_of(app, owner) if owner is not None else None
                ),
            )
        )
    return QueueResponse(
        running=snapshot.running,
        waiting=snapshot.waiting,
        max_waiting=snapshot.max_waiting,
        items=items,
    )


@router.post("/api/jobs/import", status_code=201, response_model=JobPublic)
async def import_picture(request: Request) -> JobPublic:
    """Keep a picture or a clip upscaled by the page as a finished job."""

    app = request.app
    content_type = (
        (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    )
    if content_type not in IMPORT_MIME_TYPES:
        raise StudioMacError(
            "unsupported_media_type",
            "That file type is not supported.",
            status=415,
        )
    tool = (request.headers.get("x-studio-tool") or "").strip().lower()
    if tool not in IMPORT_TOOLS:
        raise StudioMacError(
            "invalid_request",
            "That import is not known on this Mac.",
            status=400,
            field="X-Studio-Tool",
        )
    is_video = content_type == "video/mp4"
    if is_video != (tool == "browser-upscale-clip"):
        raise StudioMacError(
            "unsupported_media_type", "That file type does not match this tool.", status=415,
        )
    mode = (request.headers.get("x-studio-upscale-mode") or "balanced").strip().lower()
    if tool.startswith("browser-upscale") and mode not in {"balanced", "best"}:
        raise StudioMacError(
            "invalid_request", "Choose Balanced or Best.", status=400,
            field="X-Studio-Upscale-Mode",
        )
    body = await read_body_limited(
        request, MAX_VIDEO_BYTES if is_video else MAX_UPLOAD_BYTES, "That file is too large.",
    )
    if not body:
        raise StudioMacError("invalid_request", "The file was empty.", status=400)

    parent_job_id = (request.headers.get("x-studio-parent-job") or "").strip() or None
    if is_video and (len(body) < 16 or body[4:8] != b"ftyp"
                     or not 16 <= int.from_bytes(body[:4], "big") <= len(body)):
        raise StudioMacError(
            "unsupported_media_type", "That file is not an MP4 clip.", status=415,
        )
    source_video_id = (request.headers.get("x-studio-source-video") or "").strip() or None
    if source_video_id and (not is_video or app.state.videos.get(source_video_id) is None):
        raise StudioMacError("not_found", "That source clip was not found.", status=404)
    record = import_picture_bytes(
        app, body, content_type, tool, parent_job_id=parent_job_id,
        upscale_mode=mode if tool.startswith("browser-upscale") else None,
        source_video_id=source_video_id,
        source_artifact_id=(request.headers.get("x-studio-source-artifact") or "").strip() or None,
    )
    if is_video:
        artifact = app.state.artifacts.list_for_job(record.job_id)[0]
        facts = await probe_video(app.state.artifacts.resolve_read_path(artifact))
        if facts is not None and facts.has_video:
            app.state.artifacts.set_video_facts(
                artifact.artifact_id, duration_ms=facts.duration_ms,
                width=facts.width, height=facts.height,
            )
    return public_job(app, record)


def import_picture_bytes(
    app,
    body: bytes,
    content_type: str,
    tool: str,
    parent_job_id: str | None = None,
    source: str | None = None,
    *,
    upscale_mode: str | None = None,
    source_video_id: str | None = None,
    source_artifact_id: str | None = None,
) -> JobRecord:
    """Make a finished job of the bytes of a picture.

    This is the one path every import takes: the upload of the gallery,
    the crop, the upscale of the browser, and a picture that comes out of
    the folder of ComfyUI. The bytes are copied into the folder this Mac
    owns, and a job is made of them: a picture of the gallery, ready to be
    edited, shared or deleted. ``source`` says where the picture came
    from, when that is worth remembering.
    """

    from studio_mac.recipe_projects import _private_job

    hidden_private = False
    if parent_job_id:
        if app.state.jobs.get(parent_job_id) is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404,
                field="X-Studio-Parent-Job",
            )
        # A result of a Private picture is Private as well, unless the
        # operator turned that rule off. The lineage of the import is
        # kept either way: the parent is still the parent.
        hidden_private = (
            _private_job(app, parent_job_id)
            and app.state.runner.private_carries_to_edits()
        )
    if source_artifact_id:
        artifacts = app.state.artifacts.list_for_job(parent_job_id) if parent_job_id else []
        artifact = next((item for item in artifacts if item.artifact_id == source_artifact_id), None)
        if content_type != "video/mp4" or artifact is None or artifact.media_type is not MediaType.VIDEO:
            raise StudioMacError(
                "invalid_request", "That source clip was not found in this job.", status=400,
                field="X-Studio-Source-Artifact",
            )

    job_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    job_dir = app.state.settings.artifacts_root / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    incoming = job_dir / ".incoming-import"
    incoming.write_bytes(body)
    request_body: dict[str, Any] = {"tool": tool}
    if source:
        request_body["source"] = source
    is_video = content_type == "video/mp4"
    media_type = MediaType.VIDEO if is_video else MediaType.IMAGE
    if upscale_mode:
        label, network = ("Best", "gan-m") if upscale_mode == "best" else ("Balanced", "gan-s")
        request_body.update(
            prompt=f"Upscaled on this Mac · {label} (WebSR {network}) 2x",
            engine_id=upscale_mode,
        )
    if is_video:
        if parent_job_id:
            request_body["inputs"] = [{"role": "source_video", "source": "job_artifact", "id": parent_job_id}]
            if source_artifact_id:
                request_body["inputs"][0]["artifact_id"] = source_artifact_id
        elif source_video_id:
            request_body["inputs"] = [{"role": "source_video", "source": "video_library", "id": source_video_id}]
    record = JobRecord(
        job_id=job_id,
        tool_id=IMPORT_TOOLS[tool],
        capability="upscale" if is_video else "t2i",
        connector_id=IMPORT_CONNECTOR_ID,
        connector_kind=ConnectorKind.BROWSER,
        media_type=media_type,
        state=JobState.COMPLETED,
        external_id=None,
        request=request_body,
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=now,
        error_code=None,
        error_message=None,
        parent_job_id=parent_job_id,
        hidden_private=hidden_private,
        privacy="private",
        offbox_consent_at=None,
        cancel_requested=False,
    )
    try:
        with transaction(app.state.db):
            app.state.jobs.create(record)
            app.state.artifacts.create_owned_from_temp(
                job_id=job_id,
                temp_path=incoming,
                mime_type=content_type,
                media_type=media_type,
                max_bytes=MAX_VIDEO_BYTES if is_video else MAX_UPLOAD_BYTES,
                ordinal=0,
            )
    except StudioMacError as exc:
        _clean_dir(job_dir)
        raise StudioMacError(
            "unsupported_media_type",
            "That file cannot be read on this Mac.",
            status=415,
        ) from exc
    return record


@router.post("/api/jobs/input", status_code=201, response_model=JobPublic)
async def import_input(request: Request) -> JobPublic:
    """Take the bytes of a file that rides a job, and keep them.

    A sound file is the one kind of input this Mac had no home for: it
    is kept here, as the artifact of a job of its own, and the job that
    uses it names that job. Only a sound is taken this way: a picture
    comes in through the gallery, and a clip through the Videos library.
    """

    app = request.app
    content_type = (
        (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    )
    if content_type not in INPUT_MIME_TYPES:
        raise StudioMacError(
            "unsupported_media_type",
            "That sound type is not supported. Use a WAV, an MP3, an M4A or a FLAC file.",
            status=415,
            public=True,
        )
    body = await read_body_limited(
        request,
        min(INPUT_MAX_BYTES, MAX_UPLOAD_BYTES),
        "That sound file is too large. It may be 15 MB at most.",
        public=True,
    )
    if not body:
        raise StudioMacError("invalid_request", "The file was empty.", status=400)
    record = import_input_bytes(app, body, content_type)
    return public_job(app, record)


@router.post(
    "/api/jobs/clean-voice/input", status_code=201, response_model=JobPublic
)
async def import_clean_voice_input(request: Request, name: str = "") -> JobPublic:
    """Stream one Clean voice sound or video into owned storage.

    This is separate from the small shared sound upload so Animate keeps
    its own cap. At no point is the complete upload held in memory.
    """

    app = request.app
    content_type = (
        (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    )
    file_name = str(name or "")
    suffix = Path(file_name).suffix.lower()
    if not CLEAN_VOICE_INPUT_TYPE.match(content_type) and suffix:
        content_type = CLEAN_VOICE_SUFFIX_MIME_TYPES.get(suffix, content_type)
    if not CLEAN_VOICE_INPUT_TYPE.match(content_type):
        raise StudioMacError(
            "unsupported_media_type",
            CLEAN_VOICE_INPUT_TYPES_MESSAGE,
            status=415,
            public=True,
        )
    declared = request.headers.get("content-length") or ""
    if declared.isdigit() and int(declared) > CLEAN_VOICE_INPUT_MAX_BYTES:
        raise StudioMacError(
            "payload_too_large",
            "That file is too large. It may be 2 GB at most.",
            status=413,
            public=True,
        )

    job_id = uuid.uuid4().hex
    job_dir = app.state.settings.artifacts_root / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    incoming = job_dir / ".incoming-input"
    size = 0
    try:
        with incoming.open("wb") as handle:
            async for chunk in request.stream():
                size += len(chunk)
                if size > CLEAN_VOICE_INPUT_MAX_BYTES:
                    raise StudioMacError(
                        "payload_too_large",
                        "That file is too large. It may be 2 GB at most.",
                        status=413,
                        public=True,
                    )
                handle.write(chunk)
        if size == 0:
            raise StudioMacError("invalid_request", "The file was empty.", status=400)
        media_type = (
            MediaType.VIDEO if content_type.startswith("video/") else MediaType.AUDIO
        )
        record = import_input_path(
            app,
            incoming,
            content_type,
            media_type,
            job_id=job_id,
            max_bytes=CLEAN_VOICE_INPUT_MAX_BYTES,
            source_tool="clean-voice",
        )
    except Exception:
        _clean_dir(job_dir)
        raise
    return public_job(app, record)


def import_input_bytes(app, body: bytes, content_type: str) -> JobRecord:
    """Make a job that holds the bytes of an input of another job.

    The bytes are copied into the folder this Mac owns, and the job that
    made them is finished: it is a file, not a render.
    """

    job_id = uuid.uuid4().hex
    job_dir = app.state.settings.artifacts_root / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    incoming = job_dir / ".incoming-input"
    incoming.write_bytes(body)
    return import_input_path(
        app,
        incoming,
        content_type,
        MediaType.AUDIO,
        job_id=job_id,
        source_tool=INPUT_TOOL_ID,
    )


def import_input_path(
    app,
    incoming: Path,
    content_type: str,
    media_type: MediaType,
    *,
    job_id: str,
    max_bytes: int | None = None,
    source_tool: str = INPUT_TOOL_ID,
) -> JobRecord:
    """Make a finished holder job from an input already streamed to disk."""

    job_dir = app.state.settings.artifacts_root / job_id
    now = datetime.now(timezone.utc)
    request_body: dict[str, Any] = {
        "tool": source_tool,
        "mime_type": content_type,
    }
    record = JobRecord(
        job_id=job_id,
        tool_id=INPUT_TOOL_ID,
        capability=INPUT_CAPABILITY,
        connector_id=IMPORT_CONNECTOR_ID,
        connector_kind=ConnectorKind.BROWSER,
        media_type=media_type,
        state=JobState.COMPLETED,
        external_id=None,
        request=request_body,
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=now,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
        cancel_requested=False,
    )
    try:
        with transaction(app.state.db):
            app.state.jobs.create(record)
            app.state.artifacts.create_owned_from_temp(
                job_id=job_id,
                temp_path=incoming,
                mime_type=content_type,
                media_type=media_type,
                ordinal=0,
                max_bytes=max_bytes,
            )
    except StudioMacError as exc:
        _clean_dir(job_dir)
        raise StudioMacError(
            "unsupported_media_type",
            "That file is not a file this Mac can read.",
            status=415,
        ) from exc
    return record


#: Set on a job the operator made public by hand: the Private ancestry
#: check stops at it.
OPERATOR_PUBLIC_KEY = "operator_public"


@router.patch("/api/jobs/{job_id}", response_model=JobPublic)
async def set_job_private(
    job_id: str, payload: JobPrivateRequest, request: Request
) -> JobPublic:
    """Mark a job Private, or not. A Private job leaves the gallery unless
    the gallery is asked to show Private jobs."""

    app = request.app
    if not app.state.jobs.set_private(job_id, payload.private):
        raise StudioMacError(
            "job_not_found", "That job is not known on this Mac.", status=404
        )
    record = app.state.jobs.get(job_id)
    # The operator has the last word on their own picture. Unticking
    # Private here is their choice, and it stands even when the picture
    # was made from a Private one: the ancestry check stops at it.
    # Ticking it again takes that choice back.
    result = dict(record.result) if isinstance(record.result, dict) else {}
    if payload.private:
        result.pop(OPERATOR_PUBLIC_KEY, None)
    else:
        result[OPERATOR_PUBLIC_KEY] = True
    record = app.state.jobs.set_result(job_id, result)
    return public_job(app, record)


@router.get("/api/jobs/{job_id}", response_model=JobPublic)
async def get_job(job_id: str, request: Request) -> JobPublic:
    app = request.app
    record = app.state.jobs.get(job_id)
    if record is None:
        raise StudioMacError(
            "job_not_found", friendly_message("job_not_found"), status=404
        )
    # The one job that is looked at carries its words: a list of jobs
    # does not.
    return public_job(app, record, with_text=True)


@router.get("/api/jobs/{job_id}/recipe", response_model=JobRecipe)
async def get_recipe(job_id: str, request: Request) -> JobRecipe:
    """What went into one picture.

    This is the detail of a single item, for the operator's own viewer. It
    may carry the prompt, and it never appears in a list.
    """

    app = request.app
    record = app.state.jobs.get(job_id)
    if record is None:
        raise StudioMacError(
            "job_not_found", friendly_message("job_not_found"), status=404
        )
    return _recipe(app, record)


@router.post("/api/jobs/{job_id}/cancel", response_model=JobPublic)
async def cancel_job(job_id: str, request: Request) -> JobPublic:
    app = request.app
    record = await app.state.runner.cancel(job_id)
    return public_job(app, record)


@router.post("/api/jobs/{job_id}/retry", status_code=202, response_model=JobPublic)
async def retry_job(job_id: str, request: Request) -> JobPublic:
    app = request.app
    record = await app.state.runner.retry(job_id)
    return public_job(app, record)


@router.post("/api/jobs/{job_id}/check-again", response_model=JobPublic)
async def check_job_again(job_id: str, request: Request) -> JobPublic:
    app = request.app
    record = await app.state.runner.check_again(job_id)
    return public_job(app, record)


@router.delete("/api/jobs/{job_id}", status_code=204)
async def delete_job(job_id: str, request: Request) -> Response:
    """Delete a job for good. The files this Mac owns go with it.

    A job that is still being made is not deleted: it is cancelled first.
    """

    app = request.app
    record = app.state.jobs.get(job_id)
    if record is None:
        raise StudioMacError(
            "job_not_found", friendly_message("job_not_found"), status=404
        )
    if record.state in ACTIVE_STATES:
        raise StudioMacError(
            "mac_busy",
            "This picture is still being made. Cancel it first.",
            status=409,
        )
    app.state.artifacts.delete_owned_for_job(job_id)
    app.state.jobs.delete(job_id)
    # A picture that stands for a saved prompt is taken away with its
    # job: the prompt is left without a picture, and no broken image is
    # ever shown for it. The same goes for the poses in words and the
    # expressions.
    app.state.presets.clear_cover_for_job(job_id)
    app.state.covers.clear_for_job(job_id)
    return Response(status_code=204)


@router.get("/api/jobs/{job_id}/artifacts/{artifact_id}")
async def get_artifact(job_id: str, artifact_id: str, request: Request) -> FileResponse:
    """The bytes of one artifact."""

    app = request.app
    if app.state.jobs.get(job_id) is None:
        raise StudioMacError(
            "job_not_found", friendly_message("job_not_found"), status=404
        )
    artifact = app.state.artifacts.get(job_id, artifact_id)
    if artifact is None:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    path = app.state.artifacts.resolve_read_path(artifact)
    if not path.is_file():
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    return FileResponse(path, media_type=artifact.mime_type)


@router.get("/api/jobs/{job_id}/artifacts/{artifact_id}/no-pauses")
async def get_without_pauses(
    job_id: str, artifact_id: str, request: Request
) -> FileResponse:
    """A sound with its dead space taken out, to download.

    Every gap longer than 0.6 s is cut to a quarter of a second, the same
    cut as "Voice, no pauses". Each download is made fresh in a file of
    its own, deleted once it is sent: two downloads at once never share a
    half-written file.
    """

    import asyncio
    import tempfile

    from starlette.background import BackgroundTask

    from studio_mac.connectors.local_voice import pauses_arguments
    from studio_mac.ffmpeg_tools import ffmpeg_binary

    app = request.app
    artifact = app.state.artifacts.get(job_id, artifact_id)
    if artifact is None or artifact.media_type is not MediaType.AUDIO:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    path = app.state.artifacts.resolve_read_path(artifact)
    binary = ffmpeg_binary()
    if not path.is_file() or binary is None:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    folder = app.state.settings.runtime_root / "no-pauses"
    folder.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(suffix=".wav", dir=folder)
    os.close(handle)
    made = Path(name)
    failure = StudioMacError(
        "invalid_state", "The pauses could not be taken out of that sound.",
        status=500,
    )
    process = await asyncio.create_subprocess_exec(
        *pauses_arguments(binary, path, made),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        code = await asyncio.wait_for(process.wait(), timeout=NO_PAUSES_TIMEOUT_S)
    except asyncio.TimeoutError:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        await process.wait()
        made.unlink(missing_ok=True)
        raise failure from None
    if code != 0 or not made.is_file() or made.stat().st_size == 0:
        made.unlink(missing_ok=True)
        raise failure
    return FileResponse(
        made,
        media_type="audio/wav",
        filename=f"{Path(path).stem}-no-pauses.wav",
        background=BackgroundTask(made.unlink, missing_ok=True),
    )


@router.get("/api/jobs/{job_id}/artifacts/{artifact_id}/thumbnail")
async def get_thumbnail(
    job_id: str, artifact_id: str, request: Request
) -> FileResponse:
    """A small copy of a picture, made once and kept."""

    app = request.app
    artifact = app.state.artifacts.get(job_id, artifact_id)
    if artifact is None:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    if artifact.media_type is not MediaType.IMAGE:
        raise StudioMacError(
            "unsupported_media_type",
            "That file type is not supported.",
            status=415,
        )
    path = app.state.artifacts.resolve_read_path(artifact)
    if not path.is_file():
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    made = thumbnail(
        path,
        app.state.settings.runtime_root / "thumbnails" / artifact.artifact_id,
        THUMBNAIL_EDGE,
        quality=82,
    )
    if made is not None:
        return FileResponse(made[0], media_type=made[1])
    return FileResponse(path, media_type=artifact.mime_type)


@router.get("/api/jobs/{job_id}/artifacts/{artifact_id}/poster")
async def get_poster(
    job_id: str, artifact_id: str, request: Request
) -> FileResponse:
    """The poster frame of a clip: the picture a tile shows.

    The frame is taken from the clip with ffmpeg, once, and kept. A Mac
    without ffmpeg has no poster: the tile then shows a film icon, and
    the clip still plays.
    """

    app = request.app
    artifact = app.state.artifacts.get(job_id, artifact_id)
    if artifact is None:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    if artifact.media_type is not MediaType.VIDEO:
        raise StudioMacError(
            "unsupported_media_type",
            "That file type is not supported.",
            status=415,
        )
    path = app.state.artifacts.resolve_read_path(artifact)
    if not path.is_file():
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    duration_ms = artifact.duration_ms
    if duration_ms is None:
        # A clip made before clips were measured: it is measured once,
        # here, and the gallery shows its length from then on.
        try:
            facts = await probe_video(path)
        except Exception:  # noqa: BLE001 - the poster does not need it
            facts = None
        if facts is not None and facts.duration_ms is not None:
            duration_ms = facts.duration_ms
            app.state.artifacts.set_video_facts(
                artifact.artifact_id,
                duration_ms=facts.duration_ms,
                width=facts.width,
                height=facts.height,
            )
    cached = app.state.settings.runtime_root / "thumbnails" / f"{artifact.artifact_id}.jpg"
    if not cached.is_file():
        cached.parent.mkdir(parents=True, exist_ok=True)
        await make_poster(path, cached, duration_ms)
    if cached.is_file():
        return FileResponse(cached, media_type="image/jpeg")
    raise StudioMacError(
        "artifact_not_found", friendly_message("artifact_not_found"), status=404
    )


def _clean_dir(path: Path) -> None:
    try:
        for item in path.glob("*"):
            item.unlink()
        path.rmdir()
    except OSError:
        pass


# -- the recipe ---------------------------------------------------------------


def _as_int(value: Any) -> int | None:
    """A whole number, or nothing."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _as_text(value: Any) -> str | None:
    """A piece of text, or nothing."""

    if isinstance(value, str) and value:
        return value
    return None


def _as_float(value: Any) -> float | None:
    """A number, or nothing."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _as_bool(value: Any) -> bool | None:
    """A switch, or nothing."""

    if isinstance(value, bool):
        return value
    return None


def _recipe_source(record: JobRecord) -> str:
    """Where the picture came from: this studio, an import, or the old one."""

    request = record.request or {}
    if request.get("source") == COMFY_SOURCE:
        return COMFY_SOURCE
    if (
        record.connector_id == LEGACY_CONNECTOR_ID
        or request.get("source") == LEGACY_REQUEST_SOURCE
    ):
        return "legacy"
    if (
        record.connector_id == IMPORT_CONNECTOR_ID
        or request.get("tool") in IMPORT_TOOLS
    ):
        return "import"
    return "studio"


def _recipe_references(app, record: JobRecord) -> list[RecipeReferencePublic]:
    """The things that went into the picture, in the order they were used."""

    references: list[RecipeReferencePublic] = []
    request_data = record.request or {}
    items = list(request_data.get("references") or [])
    if not items:
        for typed in request_data.get("inputs") or []:
            if not isinstance(typed, dict):
                continue
            source = typed.get("source")
            source_id = typed.get("id")
            # A clip or a sound is listed with the typed inputs, with its
            # own poster: as a picture it had none, and showed an empty tile.
            if typed.get("role") in ("source_video", "motion_video", "audio"):
                continue
            if source == "library_asset":
                items.append({"asset_id": source_id})
            elif source in ("job_artifact", "upload"):
                items.append({"job_id": source_id, "artifact_id": typed.get("artifact_id"),
                              "ordinal": typed.get("ordinal")})
    for item in items:
        if not isinstance(item, dict):
            continue
        asset_id = item.get("asset_id")
        job_id = item.get("job_id")
        if asset_id:
            asset = app.state.assets.metadata(str(asset_id))
            references.append(
                RecipeReferencePublic(
                    kind="asset",
                    id=str(asset_id),
                    name=(asset.display_name if asset is not None else
                          "Gallery picture, no longer there" if str(asset_id).startswith("gallery:") else None),
                    source=asset.kind.value if asset is not None and asset.kind is not None else None,
                    thumbnail_url=f"/api/assets/{asset_id}/thumbnail",
                    content_url=f"/api/assets/{asset_id}/content",
                )
            )
        elif job_id:
            artifacts = app.state.artifacts.list_for_job(str(job_id))
            picture = next((artifact for artifact in artifacts if (
                artifact.media_type is MediaType.IMAGE and (
                    artifact.artifact_id == item["artifact_id"] if item.get("artifact_id")
                    else artifact.ordinal == (item.get("ordinal") or 0)
                )
            )), None)
            thumbnail_url = None
            content_url = None
            if picture is not None:
                thumbnail_url = (
                    f"/api/jobs/{job_id}/artifacts/{picture.artifact_id}/thumbnail"
                )
                content_url = f"/api/jobs/{job_id}/artifacts/{picture.artifact_id}"
            references.append(
                RecipeReferencePublic(
                    kind="job",
                    id=str(job_id),
                    artifact_id=picture.artifact_id if picture is not None else item.get("artifact_id"),
                    name="Uploaded picture",
                    thumbnail_url=thumbnail_url,
                    content_url=content_url,
                )
            )
    return references


_MEDIA_OF = {MediaType.IMAGE: "picture", MediaType.VIDEO: "video", MediaType.AUDIO: "sound"}


def _inputs_summary(app, record: JobRecord) -> list[JobInputSummaryPublic]:
    """Safe names of typed inputs; paths and URLs never leave here."""

    summary: list[JobInputSummaryPublic] = []
    for item in _recipe_inputs(app, record):
        kind = item.media if item.media in ("picture", "video", "sound") else "picture"
        if item.source == "video_library":
            video = app.state.videos.get(item.id)
            label = video.display_name if video is not None else "Gallery clip"
        elif item.source == "library_asset":
            asset = app.state.assets.metadata(item.id)
            label = (asset.display_name if asset is not None else
                     "Gallery picture, no longer there" if item.id.startswith("gallery:") else "From the gallery")
        elif item.source == "job_artifact":
            label = "Gallery clip" if kind == "video" else "Gallery picture"
        else:
            label = "Sound" if kind == "sound" else ("Gallery clip" if kind == "video" else "Gallery picture")
        summary.append(JobInputSummaryPublic(role=item.role, kind=kind, label=label))
    return summary


def _input_thumbs(app, record: JobRecord) -> list[JobInputThumbPublic]:
    """The inputs of a job on its way, as small pictures for its tile.

    A sound has no picture: it is listed so the count is right.
    """

    thumbs: list[JobInputThumbPublic] = []
    for item in _recipe_inputs(app, record):
        thumbnail = None
        if item.source in ("job_artifact", "upload") and item.url:
            if item.media == "picture":
                thumbnail = item.url + "/thumbnail"
            elif item.media == "video":
                thumbnail = item.url + "/poster"
        elif item.source == "library_asset":
            thumbnail = f"/api/assets/{item.id}/thumbnail"
        elif item.source == "video_library":
            thumbnail = f"/api/videos/{item.id}/poster"
        thumbs.append(JobInputThumbPublic(media=item.media, thumbnail_url=thumbnail))
    return thumbs


def _recipe_inputs(app, record: JobRecord) -> list[RecipeInputPublic]:
    """The typed inputs of the job, in order, with where to show them."""

    found: list[RecipeInputPublic] = []
    for typed in (record.request or {}).get("inputs") or []:
        if not isinstance(typed, dict):
            continue
        role, source, source_id = typed.get("role"), typed.get("source"), typed.get("id")
        if not (role and source and source_id):
            continue
        item = RecipeInputPublic(
            role=str(role), source=str(source), id=str(source_id),
            ordinal=_as_int(typed.get("ordinal")),
            artifact_id=_as_text(typed.get("artifact_id")),
        )
        if source in ("job_artifact", "upload"):
            artifacts = app.state.artifacts.list_for_job(str(source_id))
            wanted = item.artifact_id
            artifact = next(
                (a for a in artifacts if wanted and a.artifact_id == wanted), None
            ) or next(
                (a for a in artifacts if a.ordinal == (item.ordinal or 0)), None
            ) or (artifacts[0] if artifacts else None)
            if artifact is not None:
                item.media = _MEDIA_OF.get(artifact.media_type, "picture")
                item.url = f"/api/jobs/{source_id}/artifacts/{artifact.artifact_id}"
                item.duration_ms = artifact.duration_ms
        elif source == "library_asset":
            item.url = f"/api/assets/{source_id}/content"
        elif source == "video_library":
            item.media = "video"
            item.url = f"/api/videos/{source_id}/content"
            video = app.state.videos.get(str(source_id))
            item.duration_ms = getattr(video, "duration_ms", None) if video else None
        found.append(item)
    return found


def _recipe_characters(app, record: JobRecord) -> list[RecipeCharacterPublic]:
    """The characters of the picture, in the order they were picked.

    The list is the one of the job: the characters the request names, or
    - for a job of an older client - the characters among its
    references. The name is the one the library holds, and it is kept
    even when the picture is gone.
    """

    def is_character(asset_id: str) -> bool:
        asset = app.state.assets.metadata(asset_id)
        # The other views of a character are pictures of the same person,
        # never characters of the picture of their own.
        return (
            asset is not None
            and str(asset.kind) == "character"
            and asset.character_parent_id is None
        )

    found = characters_of(record.request or {}, is_character)
    characters: list[RecipeCharacterPublic] = []
    for number, item in enumerate(found, start=1):
        asset = app.state.assets.metadata(item["asset_id"])
        characters.append(
            RecipeCharacterPublic(
                asset_id=item["asset_id"],
                name=(asset.display_name if asset is not None else
                      "Gallery picture, no longer there" if item["asset_id"].startswith("gallery:") else None),
                expression=item["expression"],
                expression_id=item["expression_id"],
                number=number,
            )
        )
    return characters


def _recipe_size(app, record: JobRecord) -> tuple[int | None, int | None]:
    """The size of the picture: what the render made, then what was asked."""

    request = record.request or {}
    result = record.result or {}
    width = _as_int(result.get("width"))
    height = _as_int(result.get("height"))
    if width is None:
        width = _as_int(request.get("width"))
    if height is None:
        height = _as_int(request.get("height"))
    if width is None or height is None:
        artifacts = app.state.artifacts.list_for_job(record.job_id)
        if artifacts:
            if width is None:
                width = artifacts[0].width
            if height is None:
                height = artifacts[0].height
    return width, height


def _recipe_engine(app, record: JobRecord) -> tuple[str | None, str | None]:
    """The name of the engine, and the model family behind it.

    The registry is the only authority for what an engine is called. A
    job of a service this Mac does not know, or of an engine that is gone
    since, says nothing about it.
    """

    request = record.request or {}
    engine_id = _as_text(request.get("engine_id"))
    registry = getattr(app.state, "registry", None)
    if not engine_id or registry is None:
        return None, None
    lookup = getattr(registry, "engine_spec", None)
    if lookup is None:
        return None, None
    spec = lookup(record.connector_id, record.capability, engine_id)
    if spec is None:
        return None, None
    return (
        _as_text(getattr(spec, "label", None)),
        _as_text(getattr(spec, "family_label", None)),
    )


def _recipe_shape_tier(
    width: int | None, height: int | None
) -> tuple[str | None, str | None]:
    """The shape and the tier of the size, when the size is one of the table.

    A size of one's own has neither: the numbers of the size are then all
    that is known.
    """

    if width is None or height is None:
        return None, None
    return sizes.shape_of(width, height), sizes.tier_of(width, height)


def _recipe(app, record: JobRecord) -> JobRecipe:
    """The recipe of one picture, from what was stored about it.

    A job that is not finished yet has a recipe too: everything the
    request said is known - the tool, the service, the engine, the size,
    the seed, the references, the LoRAs - and only what the render has
    not told yet is empty. The times a job took stay empty until the job
    is done.
    """

    record = _details_record(record)
    request = record.request or {}
    result = record.result or {}
    width, height = _recipe_size(app, record)
    label = None
    if app.state.registry.has(record.connector_id):
        label = app.state.registry.spec(record.connector_id).label
    engine_label, engine_family = _recipe_engine(app, record)
    shape, tier = _recipe_shape_tier(width, height)
    # The render time counts from when the Mac took the job up, not from
    # when it joined the queue; the wait in the queue is told apart. Both
    # are known only when the job is done.
    duration = None
    waited = None
    began = record.started_at or record.created_at
    if record.completed_at:
        if began:
            duration = round((record.completed_at - began).total_seconds(), 3)
        if record.started_at and record.created_at:
            waited = round(
                max(0.0, (record.started_at - record.created_at).total_seconds()), 3
            )
    speed_lora = request.get("speed_lora")
    loras = _recipe_loras(app, record)
    seed = _as_int(result.get("seed"))
    if seed is None:
        # A job that is not finished yet still knows the seed it was
        # asked for.
        seed = _as_int(request.get("seed"))
    video = _recipe_video(record)
    return JobRecipe(
        job_id=record.job_id,
        tool_id=record.tool_id,
        tool_label=tool_label(record.tool_id),
        connector_id=record.connector_id,
        connector_label=label,
        engine_id=_as_text(request.get("engine_id")),
        engine_label=engine_label,
        engine_family=engine_family,
        capability=record.capability,
        prompt=_as_text(request.get("prompt")),
        width=width,
        height=height,
        shape=shape,
        tier=tier,
        seed=seed,
        steps=_as_int(result.get("steps")),
        speed_lora=speed_lora if isinstance(speed_lora, bool) else None,
        fast_mode=speed_lora if isinstance(speed_lora, bool) else None,
        loras=loras,
        references=_recipe_references(app, record),
        inputs=_recipe_inputs(app, record),
        video_sound=_as_bool((record.request or {}).get("video_sound")),
        characters=_recipe_characters(app, record),
        advisor_used=_as_bool(request.get("advisor_used")),
        offbox=record.connector_kind in (ConnectorKind.REMOTE, ConnectorKind.API),
        word_pose=_as_text(request.get("word_pose")),
        replace_who=_as_text(request.get("replace_who")),
        app_id=_as_text(request.get("app_id")),
        app_values=(
            {str(k): str(v) for k, v in request["app_values"].items()}
            if isinstance(request.get("app_values"), dict)
            else None
        ),
        edit_box=request.get("edit_box") if isinstance(request.get("edit_box"), dict) else None,
        parent_job_id=record.parent_job_id,
        created_at=record.created_at,
        started_at=record.started_at,
        completed_at=record.completed_at,
        duration_s=duration,
        waited_s=waited,
        video_model=video["model"],
        video_duration_s=video["duration_s"],
        video_resolution=video["resolution"],
        video_cost_usd=video["cost_usd"],
        video_cost_ticks=video["cost_ticks"],
        video_cost_source=video["cost_source"],
        source=_recipe_source(record),
    )


def _recipe_video(record: JobRecord) -> dict[str, Any]:
    """What a clip was made with: the model, the length, the shape of the
    frame and what it cost.

    A picture says nothing here: the fields belong to a clip, and a clip
    that has not finished yet knows only what it was asked for.
    """

    empty: dict[str, Any] = {
        "model": None,
        "duration_s": None,
        "resolution": None,
        "cost_usd": None,
        "cost_ticks": None,
        "cost_source": None,
    }
    media_type = getattr(record, "media_type", None)
    if media_type is not MediaType.VIDEO and record.capability not in (
        "video_generation", "t2v", "i2v"
    ):
        return empty
    request = record.request or {}
    result = record.result or {}
    length = _as_int(result.get("duration"))
    if length is None:
        length = _as_int(request.get("video_duration_s"))
    return {
        "model": _as_text(result.get("model")) or _as_text(request.get("engine_id")),
        "duration_s": length,
        "resolution": _as_text(result.get("resolution"))
        or _as_text(request.get("video_resolution")),
        "cost_usd": _as_float(result.get("cost_usd")),
        "cost_ticks": (
            getattr(record, "settled_cost_ticks", None)
            if getattr(record, "settled_cost_ticks", None) is not None
            else _as_int(result.get("cost_in_usd_ticks"))
        ),
        "cost_source": _as_text(result.get("cost_source")) or None,
    }


def _recipe_loras(app, record: JobRecord) -> list[RecipeLoraPublic]:
    """The LoRAs a picture was made with: which ones, their names, their
    strengths.

    The list is the one of the request, in the order the operator chose
    the LoRAs in. A job made before the list existed carries its one
    LoRA in the old pair of fields, and it is read here too.

    The name is the one the operator gave, and it is kept even when the
    LoRA has been deleted from the library, so that an old recipe still
    says what it was made with. The name of the file is never published.
    """

    request = record.request or {}
    result = record.result or {}
    entries = request.get("loras")
    if not isinstance(entries, list):
        entries = []
    if not entries:
        # A job made before the list existed carries one LoRA.
        lora_id = _as_text(request.get("lora_id"))
        if not lora_id:
            return []
        entries = [{"lora_id": lora_id}]
    said = result.get("loras")
    if not isinstance(said, list):
        said = []
    loras = getattr(app.state, "loras", None)
    found: list[RecipeLoraPublic] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            continue
        lora_id = _as_text(entry.get("lora_id"))
        if not lora_id:
            continue
        said_of_lora = said[index] if index < len(said) else None
        if not isinstance(said_of_lora, Mapping):
            said_of_lora = {}
        strength = _as_float(entry.get("strength"))
        if strength is None:
            strength = _as_float(said_of_lora.get("lora_strength"))
        if strength is None and index == 0:
            strength = _as_float(result.get("lora_strength"))
        if strength is None and index == 0:
            strength = _as_float(request.get("lora_strength"))
        name = None
        record_of_lora = loras.get(lora_id) if loras is not None else None
        if record_of_lora is not None:
            name = record_of_lora.name
        else:
            raw = _as_text(said_of_lora.get("lora_name"))
            if not raw and index == 0:
                raw = _as_text(result.get("lora_name"))
            # A name with a folder in it is the name of a file: it is not
            # published.
            if raw and "/" not in raw:
                name = raw
        found.append(
            RecipeLoraPublic(lora_id=lora_id, lora_name=name, strength=strength)
        )
    return found
