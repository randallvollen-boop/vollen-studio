"""The library routes: character, pose, outfit and location pictures."""

from __future__ import annotations

import hashlib
import io
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from fastapi.responses import FileResponse

from studio_mac.api.jobs import MAX_UPLOAD_BYTES
from studio_mac import pose_maker, pose_sheets
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import (
    AssetKind,
    AssetListResponse,
    AssetPublic,
    AssetReferencePublic,
    SaveToAssetsRequest,
)
from studio_mac.repositories import AssetRecord
from studio_mac.thumbnails import thumbnail

router = APIRouter()

#: The picture types this Mac reads. The same ones the gallery accepts.
SUPPORTED_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "GIF"})


def _verify_picture(body: bytes) -> None:
    """Refuse bytes that are not a picture this Mac can read.

    The bytes are opened and checked, and then opened again for the size: a
    file that only looks like a picture does not pass.
    """

    from PIL import Image

    try:
        with Image.open(io.BytesIO(body)) as image:
            image.verify()
        with Image.open(io.BytesIO(body)) as image:
            width, height = image.size
            image_format = (image.format or "").upper()
    except Exception as exc:  # noqa: BLE001 - not a picture we can read
        raise StudioMacError(
            "unsupported_media_type",
            "That file could not be read as a picture.",
            status=415,
        ) from exc
    if image_format not in SUPPORTED_FORMATS:
        raise StudioMacError(
            "unsupported_media_type",
            "That file could not be read as a picture.",
            status=415,
        )
    if width < 1 or height < 1:
        raise StudioMacError(
            "unsupported_media_type",
            "That file could not be read as a picture.",
            status=415,
        )


def _pose_source(asset: AssetRecord, jobs=None) -> str | None:
    """The useful origin of a pose, from stable records held by the server."""

    if asset.kind is not AssetKind.POSE:
        return None
    if pose_sheets.is_stock_sheet(asset):
        return "stock_sheet"
    if asset.source_job_id and jobs is not None:
        job = jobs.get(asset.source_job_id)
        if job is not None and job.tool_id == pose_maker.POSE_MAKER_TOOL_ID:
            return "pose_maker"
    return "other"


def _content_url(asset: AssetRecord) -> str:
    """Where the bytes of a library item are.

    The mark of the picture is in the address: a picture that moved to
    another place in the set of its character is a different picture, and
    the browser must not show the old one.
    """

    return f"/api/assets/{asset.asset_id}/content?v={asset.sha256}"


def _thumbnail_url(asset: AssetRecord) -> str:
    """Where the small copy of a library item is."""

    return f"/api/assets/{asset.asset_id}/thumbnail?v={asset.sha256}"


def public_asset(asset: AssetRecord, jobs=None, assets=None) -> AssetPublic:
    """The public view of a library item. It carries no stored file name.

    A character carries its other views with it: the front picture first,
    then the other views of the same person. The other libraries carry
    none: they are one picture each.
    """

    references: list[AssetReferencePublic] = []
    if (
        assets is not None
        and asset.kind is AssetKind.CHARACTER
        and asset.character_parent_id is None
    ):
        for row in assets.character_set(asset.asset_id):
            references.append(
                AssetReferencePublic(
                    asset_id=row.asset_id,
                    content_url=_content_url(row),
                    thumbnail_url=_thumbnail_url(row),
                )
            )
    source_job = jobs.get(asset.source_job_id) if jobs is not None and asset.source_job_id else None
    return AssetPublic(
        asset_id=asset.asset_id,
        kind=asset.kind,
        display_name=asset.display_name,
        mime_type=asset.mime_type,
        byte_size=asset.byte_size,
        content_url=_content_url(asset),
        source_job_id=source_job.job_id if source_job is not None else None,
        private=source_job.hidden_private if source_job is not None else False,
        pose_source=_pose_source(asset, jobs),
        appearance_note=asset.appearance_note,
        reference_images=references,
    )


def _kind(value: str | None) -> AssetKind | None:
    if not value:
        return None
    try:
        return AssetKind(value.strip().lower())
    except ValueError as exc:
        raise StudioMacError(
            "invalid_request",
            "That library is not known on this Mac.",
            status=400,
            field="kind",
        ) from exc


@router.get("/api/assets", response_model=AssetListResponse)
async def list_assets(request: Request, kind: str | None = None) -> AssetListResponse:
    """The library items, optionally of one kind only."""

    app = request.app
    items = app.state.assets.list(kind=_kind(kind))
    return AssetListResponse(
        items=[public_asset(item, app.state.jobs, app.state.assets) for item in items]
    )


@router.post("/api/assets", status_code=201, response_model=AssetPublic)
async def create_asset(
    request: Request, kind: str, name: str
) -> AssetPublic:
    """Take the bytes of a picture and put it in a library."""

    app = request.app
    asset_kind = _kind(kind)
    if asset_kind is None:
        raise StudioMacError(
            "invalid_request",
            "That library is not known on this Mac.",
            status=400,
            field="kind",
        )
    content_type = (
        (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    )
    if not content_type.startswith("image/"):
        raise StudioMacError(
            "unsupported_media_type",
            "That file type is not supported.",
            status=415,
        )
    body = await request.body()
    if not body:
        raise StudioMacError("invalid_request", "The file was empty.", status=400)
    if len(body) > MAX_UPLOAD_BYTES:
        raise StudioMacError(
            "payload_too_large", "That file is too large.", status=413
        )
    _verify_picture(body)
    record = app.state.assets.create_from_bytes(
        kind=asset_kind,
        display_name=name,
        content=body,
        mime_type=content_type,
    )
    return public_asset(record, app.state.jobs, app.state.assets)


@router.get("/api/assets/{asset_id}/content")
async def asset_content(asset_id: str, request: Request) -> FileResponse:
    """The bytes of one library item."""

    app = request.app
    asset = app.state.assets.get(asset_id)
    if asset is None:
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    path = app.state.assets.resolve_read_path(asset)
    if not path.is_file():
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    return FileResponse(path, media_type=asset.mime_type)


#: The longest side of a library thumbnail: small enough for a chip.
ASSET_THUMBNAIL_EDGE = 192


@router.get("/api/assets/{asset_id}/thumbnail")
async def asset_thumbnail(asset_id: str, request: Request) -> FileResponse:
    """A tiny copy of one library picture, made once and kept."""

    app = request.app
    asset = app.state.assets.get(asset_id)
    if asset is None:
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    path = app.state.assets.resolve_read_path(asset)
    if not path.is_file():
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    # The id comes from the database, never from the address, so the cache
    # name cannot point outside the thumbnails folder. The mark of the
    # picture is in the name too: a picture that moved to another place in
    # the set of its character is a different picture, and its small copy
    # must not be the one of the picture that was there before.
    cache_id = (hashlib.sha256(asset.asset_id.encode()).hexdigest()
                if asset.asset_id.startswith("gallery:") else asset.asset_id)
    made = thumbnail(
        path,
        app.state.settings.runtime_root / "thumbnails" / "assets"
        / f"{cache_id}-{asset.sha256}-{ASSET_THUMBNAIL_EDGE}",
        ASSET_THUMBNAIL_EDGE,
    )
    if made is None:
        return FileResponse(path, media_type=asset.mime_type)
    # Older pickers use an unversioned address. Recheck it because the
    # front picture can change while the character keeps the same id.
    cache_control = (
        "private, no-cache"
        if asset.kind is AssetKind.CHARACTER and not request.query_params.get("v")
        else "private, max-age=86400"
    )
    return FileResponse(made[0], media_type=made[1],
                        headers={"Cache-Control": cache_control})


class AssetUpdateRequest(BaseModel):
    """What may be changed about a library item.

    A field that is not there keeps the value it has. A field that is
    there and null is refused. A note may be empty: an empty note says
    that the character has no words yet.
    """

    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    appearance_note: str | None = None
    reference_asset_ids: list[str] | None = None
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _no_empty_field(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for field in (
                "display_name",
                "appearance_note",
                "reference_asset_ids",
            ):
                if field in data and data[field] is None:
                    raise ValueError(f"{field} may not be empty.")
        return data


@router.patch("/api/assets/{asset_id}", response_model=AssetPublic)
async def update_asset(
    asset_id: str, payload: AssetUpdateRequest, request: Request
) -> AssetPublic:
    """Change one library item: its name, and for a character its note
    and the order of its pictures."""

    app = request.app
    app.state.assets.require_library_item(asset_id)
    record = app.state.assets.get(asset_id)
    if record is None:
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    if record.kind is not AssetKind.CHARACTER or record.character_parent_id is not None:
        if payload.appearance_note is not None or payload.reference_asset_ids is not None:
            raise StudioMacError(
                "invalid_request",
                "That is not a character.",
                status=400,
                field="asset_id",
            )
        if payload.display_name is None:
            raise StudioMacError(
                "invalid_request",
                "There was nothing to change.",
                status=400,
                field="display_name",
            )
        record = app.state.assets.rename(asset_id, payload.display_name)
        return public_asset(record, app.state.jobs, app.state.assets)
    record = app.state.assets.update_character(
        asset_id,
        display_name=payload.display_name,
        appearance_note=payload.appearance_note,
        reference_asset_ids=payload.reference_asset_ids,
    )
    return public_asset(record, app.state.jobs, app.state.assets)


@router.post(
    "/api/assets/{asset_id}/references", status_code=201, response_model=AssetPublic
)
async def add_asset_reference(asset_id: str, request: Request) -> AssetPublic:
    """Add one more picture to a character."""

    app = request.app
    app.state.assets.require_library_item(asset_id)
    record = app.state.assets.get(asset_id)
    if record is None:
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    content_type = (
        (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    )
    if not content_type.startswith("image/"):
        raise StudioMacError(
            "unsupported_media_type",
            "That file type is not supported.",
            status=415,
        )
    body = await request.body()
    if not body:
        raise StudioMacError("invalid_request", "The file was empty.", status=400)
    if len(body) > MAX_UPLOAD_BYTES:
        raise StudioMacError(
            "payload_too_large", "That file is too large.", status=413
        )
    _verify_picture(body)
    app.state.assets.append_character_picture(
        asset_id, content=body, mime_type=content_type
    )
    fresh = app.state.assets.get(asset_id)
    assert fresh is not None
    return public_asset(fresh, app.state.jobs, app.state.assets)


@router.delete("/api/assets/{asset_id}/references/{reference_id}", response_model=AssetPublic)
async def delete_asset_reference(
    asset_id: str, reference_id: str, request: Request
) -> AssetPublic:
    """Take one picture out of a character."""

    app = request.app
    app.state.assets.require_library_item(asset_id)
    record = app.state.assets.get(asset_id)
    if record is None:
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    if record.kind is not AssetKind.CHARACTER or record.character_parent_id is not None:
        raise StudioMacError(
            "invalid_request",
            "That is not a character.",
            status=400,
            field="asset_id",
        )
    record = app.state.assets.remove_character_picture(asset_id, reference_id)
    return public_asset(record, app.state.jobs, app.state.assets)


@router.delete("/api/assets/{asset_id}", status_code=204)
async def delete_asset(asset_id: str, request: Request) -> Response:
    """Remove a library item for good."""

    app = request.app
    if not app.state.assets.delete(asset_id):
        raise StudioMacError(
            "asset_not_found", friendly_message("asset_not_found"), status=404
        )
    return Response(status_code=204)


@router.post("/api/jobs/{job_id}/save-to-assets", status_code=201, response_model=AssetPublic)
async def save_to_assets(
    job_id: str, payload: SaveToAssetsRequest, request: Request
) -> AssetPublic:
    """Copy a finished picture into one of the libraries."""

    record = save_job_to_assets(
        request.app, job_id, kind=payload.kind, name=payload.name
    )
    return public_asset(record, request.app.state.jobs, request.app.state.assets)


def save_job_to_assets(
    app: Any, job_id: str, *, kind: AssetKind, name: str
) -> AssetRecord:
    """Copy one finished job picture into a library."""

    from studio_mac.recipe_projects import _private_job

    if app.state.jobs.get(job_id) is None:
        raise StudioMacError(
            "job_not_found", friendly_message("job_not_found"), status=404
        )
    if _private_job(app, job_id):
        raise StudioMacError(
            "invalid_request", "A Private picture cannot go to the library.",
            status=409, public=True,
        )
    artifacts = app.state.artifacts.list_for_job(job_id)
    if not artifacts:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    source = app.state.artifacts.resolve_read_path(artifacts[0])
    if not source.is_file():
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    record = app.state.assets.create_from_bytes(
        kind=kind,
        display_name=name,
        content=source.read_bytes(),
        mime_type=artifacts[0].mime_type,
        source_job_id=job_id,
    )
    return record
