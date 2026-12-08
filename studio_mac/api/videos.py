"""The reference video routes: the motion clips kept on this Mac.

* GET    /api/videos                  - the clips, the newest first.
* POST   /api/videos?name=...         - keep a clip that came from this device.
* GET    /api/videos/{id}/content     - the bytes of a clip.
* GET    /api/videos/{id}/poster      - the poster frame of a clip.
* POST   /api/videos/{id}/trim        - keep a shorter copy of a clip.
* PATCH  /api/videos/{id}             - give a clip another name.
* DELETE /api/videos/{id}             - take a clip away for good.
* POST   /api/videos/import/preview   - the videos on a public web page.
* POST   /api/videos/import           - keep some of them.

The bytes of a clip are served with range support, so that a phone can
seek in a clip instead of downloading all of it before it plays.
"""

from __future__ import annotations

import asyncio
import math
import re
import uuid
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from studio_mac import prompt_import
from studio_mac.api.uploads import read_body_limited
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.ffmpeg_tools import (
    ffmpeg_binary,
    ffprobe_binary,
    probe_video,
    trim_clip,
)
from studio_mac.logging_setup import get_logger
from studio_mac.models import MediaType, VideoListResponse, VideoPublic
from studio_mac.videos import (
    MAX_VIDEO_BYTES,
    VideoRecord,
    mime_for_url,
    page_videos,
    valid_id,
    video_public,
)

router = APIRouter()
LOGGER = get_logger("api.videos")

#: One byte range: bytes=start-end.
RANGE_PATTERN = re.compile(r"bytes=(\d*)-(\d*)")

#: How much of a clip is read at a time.
CHUNK_BYTES = 1024 * 1024


# --------------------------------------------------------------------------
# the bytes of a clip
# --------------------------------------------------------------------------


def _range_for(header: str, size: int) -> tuple[int, int] | None:
    """The bytes a Range header asks for, the first and the last included.

    None when the header is not one this Mac serves: the whole file is
    sent instead. A range that cannot be served raises ValueError, which
    the caller answers with the status the standard asks for.
    """

    match = RANGE_PATTERN.fullmatch((header or "").strip())
    if not match:
        return None
    first, last = match.group(1), match.group(2)
    if not first and not last:
        return None
    if not first:
        # The last few bytes of the file.
        count = int(last)
        if count <= 0:
            return None
        start = max(0, size - count)
        end = size - 1
    else:
        start = int(first)
        end = int(last) if last else size - 1
    if end > size - 1:
        end = size - 1
    if start > end or start >= size:
        raise ValueError("that range cannot be served")
    return start, end


def _file_range(path: Path, start: int, length: int) -> Iterator[bytes]:
    """The bytes of a clip, from the start to the end of the range."""

    remaining = length
    with path.open("rb") as handle:
        handle.seek(start)
        while remaining > 0:
            chunk = handle.read(min(CHUNK_BYTES, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def _file_response(path: Path, media_type: str, range_header: str | None) -> Response:
    """The bytes of a clip, with the range the client asked for."""

    size = path.stat().st_size
    if not range_header:
        return FileResponse(
            path, media_type=media_type, headers={"Accept-Ranges": "bytes"}
        )
    try:
        span = _range_for(range_header, size)
    except ValueError:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
        )
    if span is None:
        return FileResponse(
            path, media_type=media_type, headers={"Accept-Ranges": "bytes"}
        )
    start, end = span
    length = end - start + 1
    return StreamingResponse(
        _file_range(path, start, length),
        status_code=206,
        media_type=media_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Content-Length": str(length),
            "Accept-Ranges": "bytes",
        },
    )


# --------------------------------------------------------------------------
# the routes
# --------------------------------------------------------------------------


def _record(repository, video_id: str) -> VideoRecord:
    """The clip behind an id, or a refusal."""

    if not valid_id(video_id):
        raise StudioMacError("not_found", "That was not found.", status=404)
    record = repository.get(video_id)
    if record is None:
        raise StudioMacError("not_found", "That was not found.", status=404)
    return record


@router.get("/api/videos", response_model=VideoListResponse)
async def list_videos(request: Request) -> VideoListResponse:
    """The reference videos, the newest first."""

    records = request.app.state.videos.list()
    return VideoListResponse(items=[VideoPublic(**video_public(item)) for item in records])


@router.post("/api/videos", status_code=201, response_model=VideoPublic)
async def create_video(request: Request, name: str = "") -> VideoPublic:
    """Keep a clip that came from this device."""

    content_type = (
        (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    )
    if not content_type.startswith("video/"):
        raise StudioMacError(
            "unsupported_media_type", "That file type is not supported.", status=415
        )
    declared = request.headers.get("content-length") or ""
    if declared.isdigit() and int(declared) > MAX_VIDEO_BYTES:
        # Refused before the body is read, so a huge file never fills memory.
        raise StudioMacError(
            "payload_too_large", "That file is too large (over 200 MB).", status=413
        )
    body = await read_body_limited(
        request, MAX_VIDEO_BYTES, "That file is too large (over 200 MB)."
    )
    if not body:
        raise StudioMacError("invalid_request", "The file was empty.", status=400)
    record = await request.app.state.videos.create_from_bytes(
        display_name=name, content=body, mime_type=content_type
    )
    return VideoPublic(**video_public(record))


class SaveVideoRequest(BaseModel):
    """The name a clip is kept under in the Videos library."""

    name: str = Field(min_length=1, max_length=60)
    model_config = ConfigDict(extra="forbid")


@router.post(
    "/api/jobs/{job_id}/save-to-videos", status_code=201, response_model=VideoPublic
)
async def save_to_videos(
    job_id: str, payload: SaveVideoRequest, request: Request
) -> VideoPublic:
    """Copy a finished clip into the Videos library.

    The clip of a job is copied, not moved: the gallery keeps it, and the
    library holds it too.
    """

    app = request.app
    if app.state.jobs.get(job_id) is None:
        raise StudioMacError(
            "job_not_found", friendly_message("job_not_found"), status=404
        )
    from studio_mac.recipe_projects import _private_job

    if _private_job(app, job_id):
        raise StudioMacError(
            "invalid_request", "A Private clip cannot go to the library.",
            status=409, public=True,
        )
    artifacts = [
        item
        for item in app.state.artifacts.list_for_job(job_id)
        if item.media_type is MediaType.VIDEO
    ]
    if not artifacts:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    source = app.state.artifacts.resolve_read_path(artifacts[0])
    if not source.is_file():
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    record = await app.state.videos.create_from_bytes(
        display_name=payload.name,
        content=await asyncio.to_thread(source.read_bytes),
        mime_type=artifacts[0].mime_type,
    )
    return VideoPublic(**video_public(record))


@router.get("/api/videos/{video_id}/content")
async def video_content(video_id: str, request: Request) -> Response:
    """The bytes of one clip."""

    repository = request.app.state.videos
    record = _record(repository, video_id)
    path = repository.safe_read_path(record)
    if path is None or not path.is_file():
        raise StudioMacError("not_found", "That was not found.", status=404)
    return _file_response(path, record.mime_type, request.headers.get("range"))


@router.get("/api/videos/{video_id}/poster")
async def video_poster(video_id: str, request: Request) -> FileResponse:
    """The poster frame of one clip."""

    repository = request.app.state.videos
    record = _record(repository, video_id)
    path = repository.safe_poster_path(record)
    if path is None or not path.is_file():
        raise StudioMacError("not_found", "That was not found.", status=404)
    return FileResponse(path, media_type="image/jpeg")


class VideoTrimRequest(BaseModel):
    """The seconds kept in a new copy of a library clip."""

    start_s: float
    end_s: float
    model_config = ConfigDict(extra="forbid")


@router.post(
    "/api/videos/{video_id}/trim", status_code=201, response_model=VideoPublic
)
async def trim_video(
    video_id: str, payload: VideoTrimRequest, request: Request
) -> VideoPublic:
    """Make a shorter library video and leave the original untouched."""

    repository = request.app.state.videos
    record = _record(repository, video_id)
    binary = ffmpeg_binary()
    if binary is None:
        raise StudioMacError(
            "invalid_request",
            "Trimming needs ffmpeg on this Mac.",
            status=503,
            public=True,
        )
    start = float(payload.start_s)
    end = float(payload.end_s)
    if not math.isfinite(start) or not math.isfinite(end) or start < 0:
        raise StudioMacError(
            "invalid_request",
            "Start and End must be ordinary positive numbers.",
            status=422,
            public=True,
        )
    if end <= start:
        raise StudioMacError(
            "invalid_request",
            "End must be after Start.",
            status=422,
            public=True,
        )
    source = repository.safe_read_path(record)
    if source is None or not source.is_file():
        raise StudioMacError("not_found", "That was not found.", status=404)
    duration_ms = record.duration_ms
    if duration_ms is None:
        facts = await probe_video(source, ffprobe=ffprobe_binary(binary))
        duration_ms = facts.duration_ms if facts is not None else None
    if duration_ms is not None and end * 1000 > duration_ms:
        raise StudioMacError(
            "invalid_request",
            "End must be inside this clip.",
            status=422,
            public=True,
        )

    target = request.app.state.settings.videos_root / f".trim-{uuid.uuid4().hex}.mp4"
    try:
        code = await trim_clip(
            binary=binary,
            source=source,
            target=target,
            start=start,
            end=end,
            root=request.app.state.settings.data_root,
        )
        if code != 0 or not target.is_file():
            raise StudioMacError(
                "video_failed",
                "That clip could not be trimmed.",
                status=422,
                public=True,
            )
        made = await repository.create_from_bytes(
            display_name=f"{record.display_name} (trimmed)",
            content=await asyncio.to_thread(target.read_bytes),
            mime_type="video/mp4",
        )
    except ValueError:
        raise StudioMacError(
            "invalid_request",
            "That trim range is not valid.",
            status=422,
            public=True,
        ) from None
    finally:
        try:
            target.unlink()
        except OSError:
            pass
    return VideoPublic(**video_public(made))


class VideoRenameRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=60)
    model_config = ConfigDict(extra="forbid")


@router.patch("/api/videos/{video_id}", response_model=VideoPublic)
async def rename_video(
    video_id: str, payload: VideoRenameRequest, request: Request
) -> VideoPublic:
    """Give one clip another name."""

    record = request.app.state.videos.rename(video_id, payload.display_name)
    return VideoPublic(**video_public(record))


@router.delete("/api/videos/{video_id}", status_code=204)
async def delete_video(video_id: str, request: Request) -> Response:
    """Remove one clip for good."""

    if not request.app.state.videos.delete(video_id):
        raise StudioMacError("not_found", "That was not found.", status=404)
    return Response(status_code=204)


# --------------------------------------------------------------------------
# the videos on a web page
# --------------------------------------------------------------------------


class VideoImportPreviewRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    #: RedGifs: take the copy with sound instead of the "-silent" one.
    with_sound: bool = True
    model_config = ConfigDict(extra="forbid")


class VideoCandidate(BaseModel):
    url: str
    name: str


class VideoImportPreview(BaseModel):
    source: str
    candidates: list[VideoCandidate]


class VideoImportRequest(BaseModel):
    items: list[VideoCandidate] = Field(min_length=1, max_length=10)
    model_config = ConfigDict(extra="forbid")


class VideoImportResult(BaseModel):
    saved: int
    failed: list[str]


@router.post("/api/videos/import/preview", response_model=VideoImportPreview)
async def import_videos_preview(
    payload: VideoImportPreviewRequest, request: Request,
) -> VideoImportPreview:
    """The videos on a public page, for the operator to pick from."""

    final_url, raw = await prompt_import.fetch_page(
        payload.url, data_root=request.app.state.settings.data_root
    )
    candidates = page_videos(raw, final_url, sound=payload.with_sound)
    return VideoImportPreview(
        source=urlsplit(final_url).hostname or "",
        candidates=[VideoCandidate(**item) for item in candidates],
    )


@router.post("/api/videos/import", response_model=VideoImportResult)
async def import_videos(payload: VideoImportRequest, request: Request) -> VideoImportResult:
    """Keep some of the videos on a public page."""

    repository = request.app.state.videos
    saved = 0
    failed: list[str] = []
    for item in payload.items:
        name = (item.name or "").strip() or "Reference video"
        try:
            final_url, body, kind, _encoding = await prompt_import.fetch_bytes(
                item.url,
                kinds=("video/",),
                max_bytes=MAX_VIDEO_BYTES,
                what="a video",
                data_root=request.app.state.settings.data_root,
            )
            mime = kind or mime_for_url(final_url) or mime_for_url(item.url) or ""
            await repository.create_from_bytes(
                display_name=name,
                content=body,
                mime_type=mime,
                source_url=final_url,
            )
            saved += 1
        except StudioMacError as exc:
            failed.append(f"{name}: {exc.body().message}")
        except Exception as exc:  # noqa: BLE001 - one bad clip never stops the rest
            LOGGER.warning("video import failed: %s", type(exc).__name__)
            failed.append(f"{name}: could not be saved")
    return VideoImportResult(saved=saved, failed=failed)
