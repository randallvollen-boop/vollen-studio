"""All of this Mac's media at once: export to a zip, purge, and picture import.

* GET  /api/export.zip        — every gallery picture, every library picture,
                                 every reference video and the prompts, in one
                                 zip (built in runtime/, then streamed and
                                 removed).
* POST /api/purge             — delete every finished job and its owned files;
                                 optionally the Character/Pose/Outfit/Location
                                 libraries and the reference videos.
                                 Needs {"confirm": "DELETE"}; refused while a job
                                 is running. Legacy pictures referenced from the
                                 old profile are left on disk (never deleted).
* POST /api/assets/import/preview, /api/assets/import
                               — pictures from a public web page into a library.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from studio_mac import prompt_import
from studio_mac.errors import StudioMacError
from studio_mac.logging_setup import get_logger
from studio_mac.models import AssetKind, ExportPreviewPublic, PurgePreviewPublic

router = APIRouter()
LOGGER = get_logger("media")

ACTIVE_STATES = ("queued", "submitted", "running", "fetching")
_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif",
        "video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm"}


def _safe(text: str, limit: int = 60) -> str:
    return (re.sub(r"[^A-Za-z0-9._ -]+", "", text or "").strip().replace(" ", "-") or "item")[:limit]


def _job_ids(conn, where: str = "", params: tuple = ()) -> list[str]:
    return [row[0] for row in conn.execute(f"SELECT job_id FROM jobs {where}", params).fetchall()]


# ── export ────────────────────────────────────────────────────────────────────


def _write_zip(target: Path, entries: list[tuple[Path, str]], prompts: list[dict[str, str]]) -> None:
    """Write the export archive. It runs off the event loop: it can take a while."""

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as archive:
        for path, name in entries:
            archive.write(path, name)
        archive.writestr("prompts.json", json.dumps(prompts, indent=2, ensure_ascii=False))


def _export_plan(app) -> tuple[list[tuple[Path, str]], dict[str, int], list[dict[str, str]]]:
    """What an export would hold: the files, the counts and the prompts."""

    jobs, artifacts, assets, presets = app.state.jobs, app.state.artifacts, app.state.assets, app.state.presets
    videos = app.state.videos
    counts = {"pictures": 0, "library": 0, "videos": 0, "missing": 0}
    entries: list[tuple[Path, str]] = []
    for job_id in _job_ids(jobs._conn, "WHERE state = 'completed' ORDER BY created_at"):
        job = jobs.get(job_id)
        for artifact in artifacts.list_for_job(job_id):
            path = artifacts.resolve_read_path(artifact)
            if not path.is_file():
                counts["missing"] += 1
                continue
            created = job.created_at.strftime("%Y%m%d-%H%M%S") if job and job.created_at else "undated"
            ext = _EXT.get(artifact.mime_type, path.suffix.lstrip(".") or "bin")
            entries.append((path, f"gallery/{created}_{job_id[:8]}_{artifact.ordinal}.{ext}"))
            counts["pictures"] += 1
    # Every picture leaves the Mac: the other views of a character are
    # pictures of it too.
    for asset in assets.list_all():
        path = assets.resolve_read_path(asset)
        if not path.is_file():
            counts["missing"] += 1
            continue
        ext = _EXT.get(asset.mime_type, path.suffix.lstrip(".") or "bin")
        entries.append((path, f"libraries/{asset.kind}/{_safe(asset.display_name)}_{asset.asset_id[:8]}.{ext}"))
        counts["library"] += 1
    for video in videos.list():
        path = videos.resolve_read_path(video)
        if not path.is_file():
            counts["missing"] += 1
            continue
        ext = _EXT.get(video.mime_type, path.suffix.lstrip(".") or "bin")
        entries.append((path, f"videos/{_safe(video.display_name)}_{video.video_id[:8]}.{ext}"))
        counts["videos"] += 1
    prompts = [{"name": p.name, "prompt": p.prompt} for p in presets.list()]
    return entries, counts, prompts


@router.post("/api/settings/storage/export-preview", response_model=ExportPreviewPublic)
async def export_preview(request: Request) -> ExportPreviewPublic:
    """How much would leave this Mac in one export."""

    entries, counts, prompts = _export_plan(request.app)
    return ExportPreviewPublic(
        pictures=counts["pictures"],
        library=counts["library"],
        videos=counts["videos"],
        prompts=len(prompts),
        missing=counts["missing"],
    )


@router.post("/api/settings/storage/delete-preview", response_model=PurgePreviewPublic)
async def delete_preview(request: Request) -> PurgePreviewPublic:
    """How much a delete would take away."""

    app = request.app
    jobs, assets, videos = app.state.jobs, app.state.assets, app.state.videos
    return PurgePreviewPublic(
        pictures=len(_job_ids(jobs._conn, "WHERE state = 'completed'")),
        library=len(assets.list()),
        videos=len(videos.list()),
    )


@router.get("/api/export.zip")
async def export_all(request: Request) -> FileResponse:
    app = request.app
    settings = app.state.settings
    runtime = settings.data_root / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    # Two exports in the same second must not write over each other.
    target = runtime / f"export-{stamp}-{uuid.uuid4().hex[:6]}.zip"
    entries, counts, prompts = _export_plan(app)
    await asyncio.to_thread(_write_zip, target, entries, prompts)
    LOGGER.info("export built: %s", counts)
    return FileResponse(target, media_type="application/zip", filename=f"studio-mac-{stamp}.zip",
                        background=BackgroundTask(target.unlink, missing_ok=True))


# ── purge ─────────────────────────────────────────────────────────────────────


class PurgeRequest(BaseModel):
    confirm: str
    include_libraries: bool = False
    model_config = ConfigDict(extra="forbid")


class PurgeResponse(BaseModel):
    jobs_deleted: int
    library_deleted: int
    videos_deleted: int = 0


@router.post("/api/purge", response_model=PurgeResponse)
async def purge_all(payload: PurgeRequest, request: Request) -> PurgeResponse:
    if payload.confirm != "DELETE":
        raise StudioMacError("invalid_request", 'Type DELETE to confirm.', status=400, field="confirm")
    app = request.app
    jobs, artifacts, assets = app.state.jobs, app.state.artifacts, app.state.assets
    videos = app.state.videos
    placeholders = ", ".join("?" for _ in ACTIVE_STATES)
    if _job_ids(jobs._conn, f"WHERE state IN ({placeholders})", ACTIVE_STATES):
        raise StudioMacError("mac_busy", "A picture is still being made. Purge once it finishes.", status=409)
    deleted = 0
    for job_id in _job_ids(jobs._conn):
        artifacts.delete_owned_for_job(job_id)
        if jobs.delete(job_id):
            deleted += 1
    # Every job is gone, so every job folder goes too: posters, thumbnails
    # and inputs kept beside an output were left behind before.
    import shutil

    root = app.state.settings.artifacts_root
    if root.is_dir():
        for folder in root.iterdir():
            if folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)
    # The pictures that stood for the saved prompts are gone with their
    # jobs: no prompt is left pointing at a picture that is not there.
    app.state.presets.clear_all_covers()
    # The poses in words and the expressions keep their pictures apart:
    # they go too.
    for spec in (app.state.covers.kinds or {}).values():
        if hasattr(spec.store, "clear_all"):
            spec.store.clear_all()
    removed = 0
    clips = 0
    if payload.include_libraries:
        for asset in assets.list():
            if assets.delete(asset.asset_id):
                removed += 1
        for video in videos.list():
            if videos.delete(video.video_id):
                clips += 1
    return PurgeResponse(jobs_deleted=deleted, library_deleted=removed, videos_deleted=clips)


# ── pictures from a web page into a library ──────────────────────────────────


class ImageImportPreviewRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    model_config = ConfigDict(extra="forbid")


class ImageCandidate(BaseModel):
    url: str
    name: str


class ImageImportPreview(BaseModel):
    source: str
    candidates: list[ImageCandidate]


class ImageImportRequest(BaseModel):
    kind: AssetKind
    items: list[ImageCandidate] = Field(min_length=1, max_length=30)
    model_config = ConfigDict(extra="forbid")


class ImageImportResult(BaseModel):
    saved: int
    failed: list[str]


@router.post("/api/assets/import/preview", response_model=ImageImportPreview)
async def import_images_preview(
    payload: ImageImportPreviewRequest, request: Request
) -> ImageImportPreview:
    return ImageImportPreview(**await prompt_import.preview_images(
        payload.url, data_root=request.app.state.settings.data_root
    ))


@router.post("/api/assets/import", response_model=ImageImportResult)
async def import_images(payload: ImageImportRequest, request: Request) -> ImageImportResult:
    assets = request.app.state.assets
    saved, failed = 0, []
    for item in payload.items:
        try:
            body, mime = await prompt_import.fetch_image(
                item.url, data_root=request.app.state.settings.data_root
            )
            assets.create_from_bytes(kind=payload.kind, display_name=(item.name or "Imported")[:60].strip() or "Imported",
                                     content=body, mime_type=mime)
            saved += 1
        except StudioMacError as exc:
            failed.append(f"{item.name}: {exc.body().message}")
        except Exception as exc:  # noqa: BLE001 - one bad picture never stops the rest
            LOGGER.warning("picture import failed: %s", type(exc).__name__)
            failed.append(f"{item.name}: could not be saved")
    return ImageImportResult(saved=saved, failed=failed)
