"""The pictures ComfyUI wrote into its own output folder.

The gallery holds the pictures this studio made. ComfyUI writes into a
folder of its own, and what it puts there that this studio did not make
is a picture the operator may want to keep. This module reads that
folder: it never writes in it, it never follows a link out of it, and the
folder of this studio is left out - those pictures are already gallery
jobs.

One picture may be brought into the gallery, and it comes in by the same
path as an upload from the phone: the bytes are copied into the folder
this Mac owns and a finished job is made of them.

When ComfyUI is on another machine there is no folder here to read: the
pictures of that machine are fetched through ``/view`` when a job needs
them, and the folder itself is cleaned up on that machine.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from studio_mac.api.jobs import (
    COMFY_SOURCE,
    MAX_UPLOAD_BYTES,
    import_picture_bytes,
    public_job,
)
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import ComfyOutputListResponse, ComfyOutputPublic, JobPublic
from studio_mac.thumbnails import thumbnail

router = APIRouter()

#: The picture types the ComfyUI view shows.
COMFY_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})

#: The media type of each of them.
COMFY_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

#: The longest side of a ComfyUI thumbnail: small enough for a tile.
COMFY_THUMBNAIL_EDGE = 192

#: How many pictures one page holds, when the operator has not said.
DEFAULT_LIMIT = 30

#: The most pictures one page may hold.
MAX_LIMIT = 100

#: The tool the gallery uses for a picture that comes from outside.
GALLERY_TOOL = "gallery-upload"


def _not_found() -> StudioMacError:
    """The refusal of a picture this Mac may not show."""

    return StudioMacError("not_found", friendly_message("not_found"), status=404)


def _remote(request: Request) -> bool:
    """Whether the picture service is somewhere else than this Mac.

    A ComfyUI on another machine keeps its own output folder: there is
    nothing here to browse.
    """

    return bool(request.app.state.settings.comfy_is_remote)


def _no_folder(request: Request) -> StudioMacError:
    """The refusal of a request about the folder of another machine."""

    return StudioMacError(
        "comfyui_output_unavailable",
        friendly_message("comfyui_output_unavailable"),
        status=409,
    )


def _encode_id(relative: str) -> str:
    """The name of a picture under the output folder, in one safe word."""

    raw = relative.encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_id(value: str) -> str:
    """The path under the output folder that an id names."""

    padded = value + "=" * (-len(value) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, ValueError) as exc:
        raise _not_found() from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _not_found() from exc


def _real_root(request: Request) -> Path | None:
    """The output folder of ComfyUI, resolved.

    None when the folder is not set or is not there: the view is then
    empty, and that is not an error.
    """

    raw = request.app.state.settings.comfy_output_root
    if not raw or str(raw) in ("", "."):
        return None
    try:
        root = Path(raw).expanduser().resolve()
    except OSError:
        return None
    if not root.is_dir():
        return None
    return root


def _real_owned(request: Request) -> Path | None:
    """The folder of ComfyUI that this studio owns, resolved."""

    raw = request.app.state.settings.comfy_owned_output_root
    if not raw or str(raw) in ("", "."):
        return None
    try:
        return Path(raw).expanduser().resolve()
    except OSError:
        return None


def _owned_parts(root: Path, owned: Path | None) -> tuple[str, ...] | None:
    """The parts of the owned folder under the output folder.

    None when this studio owns no folder under it: nothing is left out
    then. The empty tuple when the output folder itself is the owned one,
    or when the owned folder holds it: everything in it is left out.
    """

    if owned is None:
        return None
    try:
        relative = owned.relative_to(root)
    except ValueError:
        if owned == root or owned in root.parents:
            return ()
        return None
    return tuple(relative.parts)


def _is_owned(parts: tuple[str, ...], owned: tuple[str, ...] | None) -> bool:
    """Whether a path under the output folder belongs to this studio."""

    if owned is None:
        return False
    return parts[: len(owned)] == owned


def _walk(root: Path, owned: Path | None) -> list[tuple[float, int, Path, str]]:
    """Every picture under the output folder, newest first.

    Only the pictures themselves are found, under names that are not
    hidden. A link is never followed: a link may point anywhere, and this
    folder is not this studio's to follow. The folder of this studio is
    left out: those pictures are gallery jobs already.
    """

    found: list[tuple[float, int, Path, str]] = []
    owned_parts = _owned_parts(root, owned)
    stack: list[tuple[Path, tuple[str, ...]]] = [(root, ())]
    while stack:
        current, parts = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            if name.startswith("."):
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError:
                continue
            here = parts + (name,)
            if is_dir:
                if _is_owned(here, owned_parts):
                    continue
                stack.append((Path(entry.path), here))
                continue
            if not is_file:
                continue
            if Path(name).suffix.lower() not in COMFY_EXTENSIONS:
                continue
            if _is_owned(here, owned_parts):
                continue
            try:
                stat = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            found.append(
                (stat.st_mtime, stat.st_size, Path(entry.path), "/".join(here))
            )
    found.sort(key=lambda row: row[0], reverse=True)
    return found


def _size_of(path: Path) -> tuple[int | None, int | None]:
    """The width and the height of a picture, when this Mac can read them."""

    try:
        from PIL import Image

        with Image.open(path) as image:
            return int(image.width), int(image.height)
    except Exception:  # noqa: BLE001 - a picture we cannot read has no size
        return None, None


def _public_item(
    relative: str, path: Path, size_bytes: int, mtime: float
) -> ComfyOutputPublic:
    """The public view of one picture in the output folder."""

    if "/" in relative:
        folder, name = relative.rsplit("/", 1)
    else:
        folder, name = "", relative
    width, height = _size_of(path)
    return ComfyOutputPublic(
        id=_encode_id(relative),
        name=name,
        folder=folder,
        width=width,
        height=height,
        size_bytes=size_bytes,
        modified=datetime.fromtimestamp(mtime, tz=timezone.utc),
    )


def _resolve(request: Request, comfy_id: str) -> Path:
    """The file an id names, when it is a picture this Mac may show.

    The path must stay inside the output folder, must not be a link, must
    not belong to this studio, and must be a picture of a kind the gallery
    shows. Anything else is refused the same way: as something that is
    not there.
    """

    root = _real_root(request)
    if root is None:
        raise _not_found()
    relative = _decode_id(comfy_id)
    parts = [part for part in relative.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." or "\x00" in part for part in parts):
        raise _not_found()
    current = root
    for part in parts:
        current = current / part
        is_junction = getattr(current, "is_junction", lambda: False)
        try:
            reparse = bool(current.lstat().st_file_attributes & 0x400)
        except (AttributeError, FileNotFoundError, OSError):
            reparse = False
        if current.is_symlink() or is_junction() or reparse:
            raise _not_found()
    if root not in current.parents:
        raise _not_found()
    if current.suffix.lower() not in COMFY_EXTENSIONS:
        raise _not_found()
    owned = _real_owned(request)
    if owned is not None and (current == owned or owned in current.parents):
        raise _not_found()
    if not current.is_file():
        raise _not_found()
    try:
        resolved_root = root.resolve(strict=True)
        resolved_current = current.resolve(strict=True)
    except (OSError, RuntimeError):
        raise _not_found() from None
    if resolved_current != resolved_root and resolved_root not in resolved_current.parents:
        raise _not_found()
    return current


def _media_type(path: Path) -> str:
    """The media type of a picture, by its name."""

    return COMFY_MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")


def _cache_name(comfy_id: str, mtime: float, size_bytes: int) -> str:
    """The name of the cached thumbnail: the id, the time and the size.

    A picture that is written again has a new time or a new size, so the
    old copy is never shown for the new one.
    """

    safe = re.sub(r"[^A-Za-z0-9_-]", "-", comfy_id)[:48]
    digest = hashlib.sha256(comfy_id.encode("utf-8")).hexdigest()[:8]
    return f"{safe}-{digest}-{int(mtime)}-{size_bytes}"


@router.get("/api/comfy-outputs", response_model=ComfyOutputListResponse)
async def list_comfy_outputs(
    request: Request, page: int = 1, limit: int = DEFAULT_LIMIT
) -> ComfyOutputListResponse:
    """The pictures ComfyUI wrote, newest first, one page at a time.

    An output folder that is not set, or not there, is an empty answer
    and not an error: there is nothing to show, and that is all.
    """

    root = _real_root(request)
    if root is None or _remote(request):
        return ComfyOutputListResponse(items=[], total=0, page=1, pages=1)
    size = max(1, min(int(limit), MAX_LIMIT))
    number = max(1, int(page))
    found = _walk(root, _real_owned(request))
    total = len(found)
    pages = max(1, (total + size - 1) // size)
    start = (number - 1) * size
    items = [
        _public_item(relative, path, size_bytes, mtime)
        for mtime, size_bytes, path, relative in found[start : start + size]
    ]
    return ComfyOutputListResponse(
        items=items, total=total, page=number, pages=pages
    )


@router.get("/api/comfy-outputs/{comfy_id}/file")
async def comfy_output_file(comfy_id: str, request: Request) -> FileResponse:
    """The picture itself, as it lies in the output folder."""

    if _remote(request):
        raise _no_folder(request)
    path = _resolve(request, comfy_id)
    return FileResponse(
        path,
        media_type=_media_type(path),
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/api/comfy-outputs/{comfy_id}/thumbnail")
async def comfy_output_thumbnail(comfy_id: str, request: Request) -> FileResponse:
    """A tiny copy of one picture, made once and kept."""

    if _remote(request):
        raise _no_folder(request)
    path = _resolve(request, comfy_id)
    try:
        stat = path.stat()
    except OSError as exc:
        raise _not_found() from exc
    made = thumbnail(
        path,
        request.app.state.settings.runtime_root
        / "thumbnails"
        / "comfy"
        / _cache_name(comfy_id, stat.st_mtime, stat.st_size),
        COMFY_THUMBNAIL_EDGE,
    )
    if made is None:
        return FileResponse(path, media_type=_media_type(path))
    return FileResponse(
        made[0],
        media_type=made[1],
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.post(
    "/api/comfy-outputs/{comfy_id}/import", status_code=201, response_model=JobPublic
)
async def import_comfy_output(comfy_id: str, request: Request) -> JobPublic:
    """Bring one picture out of the output folder into the gallery.

    The bytes are copied into the folder this Mac owns, and a finished
    job is made of them: the same picture of the gallery an upload from
    the phone makes. Nothing is written in the output folder.
    """

    app = request.app
    if _remote(request):
        raise _no_folder(request)
    path = _resolve(request, comfy_id)
    try:
        size_bytes = path.stat().st_size
    except OSError as exc:
        raise _not_found() from exc
    if size_bytes > MAX_UPLOAD_BYTES:
        raise StudioMacError(
            "payload_too_large", friendly_message("payload_too_large"), status=413
        )
    try:
        body = path.read_bytes()
    except OSError as exc:
        raise _not_found() from exc
    record = import_picture_bytes(
        app,
        body,
        _media_type(path),
        GALLERY_TOOL,
        source=COMFY_SOURCE,
    )
    return public_job(app, record)
