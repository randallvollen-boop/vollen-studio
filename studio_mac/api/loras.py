"""The LoRA routes: the operator's own LoRAs, kept for this Mac.

* GET    /api/loras                  - the LoRAs, by name.
* GET    /api/loras/picker           - the LoRAs of one service and engine.
* POST   /api/loras/inspect          - what the header of a file says.
* POST   /api/loras?name=...         - keep a LoRA that came from this device.
* GET    /api/loras/{id}             - one LoRA.
* PATCH  /api/loras/{id}             - give it another name, strength or words.
* DELETE /api/loras/{id}             - take it away for good.

The bytes of a LoRA go up in one piece and are written to a ``.part`` file
first: the file is only given its real name when every byte is here. A
file that is not a safetensors file is refused, and nothing is ever
unpickled.

A LoRA lives in the models folder of ComfyUI. When that ComfyUI is on
another machine the folder here is not the one the renders read, so a
LoRA may not be put in or taken away from here: it is installed on the
ComfyUI machine instead.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response

from studio_mac import host
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.families import family_of as family_of_engine
from studio_mac.loras import (
    LORA_SUFFIX,
    MAX_LORA_BYTES,
    LoraRecord,
    family_label,
    family_of_choices,
    guess_family,
    known_family,
    parse_safetensors_header,
)
from studio_mac.models import (
    LoraFamilyPublic,
    LoraInspectResponse,
    LoraListResponse,
    LoraPickerItem,
    LoraPickerResponse,
    LoraPublic,
    LoraUpdateRequest,
)
from studio_mac.registry import (
    COMFY_CONNECTOR_ID,
    ConnectorSpec,
    EngineSpec,
)

router = APIRouter()

#: The name of the temporary file a LoRA is written to while it comes in.
PART_SUFFIX = ".part"

#: What the operator is told when a file is not a LoRA this Mac reads.
NOT_A_LORA_MESSAGE = (
    "Only .safetensors LoRA files are read. A .ckpt, a .pt or a .bin is not."
)

#: The biggest header this Mac reads from an upload.
MAX_INSPECT_BYTES = 64 * 1024 * 1024


def public_lora(record: LoraRecord) -> LoraPublic:
    """The public view of one LoRA.

    The file the LoRA lives in is never published: the name is the
    operator's own label for it.
    """

    return LoraPublic(
        lora_id=record.lora_id,
        name=record.name,
        family_id=record.family_id,
        family_label=family_label(record.family_id),
        size_bytes=record.size_bytes,
        sha256=record.sha256,
        trigger_words=record.trigger_words,
        default_strength=record.default_strength,
        created_at=record.created_at,
        note=record.note,
    )


def _repository(request: Request):
    """The LoRA library of this Mac."""

    return request.app.state.loras


def _refuse_remote(request: Request) -> None:
    """Refuse a change of the LoRA library when ComfyUI is elsewhere.

    The files of a LoRA live in the models folder of ComfyUI. A folder
    here is not read by a ComfyUI on another machine, so nothing is
    written into it: the LoRA is installed on that machine instead.
    """

    if not request.app.state.settings.comfy_is_remote:
        return
    raise StudioMacError(
        "lora_remote_unsupported",
        friendly_message("lora_remote_unsupported"),
        status=409,
    )


def _record(request: Request, lora_id: str) -> LoraRecord:
    """The LoRA behind an id, or a refusal."""

    record = _repository(request).get(lora_id)
    if record is None:
        raise StudioMacError(
            "lora_not_found", friendly_message("lora_not_found"), status=404
        )
    return record


@router.get("/api/loras", response_model=LoraListResponse)
async def list_loras(request: Request, family: str | None = None) -> LoraListResponse:
    """The LoRAs of the operator's own library."""

    family_id = None
    if family:
        family_id = known_family(family)
        if family_id is None:
            raise StudioMacError(
                "invalid_request",
                "That family is not known on this Mac.",
                status=400,
                field="family",
            )
    records = _repository(request).list(family_id=family_id)
    return LoraListResponse(items=[public_lora(item) for item in records])


@router.post("/api/loras/inspect", response_model=LoraInspectResponse)
async def inspect_lora(request: Request) -> LoraInspectResponse:
    """What the header of a LoRA says about it.

    The body is the first bytes of the file: the eight that say how long
    the header is, and the header itself. Only the header is read, and
    nothing in it is ever executed.

    The family is guessed from the names of the tensors. A header that
    says neither leaves the answer empty: the operator is then asked which
    model the LoRA is for.
    """

    body = await request.body()
    if not body:
        raise StudioMacError("invalid_request", "The file was empty.", status=400)
    if len(body) > MAX_INSPECT_BYTES:
        raise StudioMacError(
            "payload_too_large", "That file is too large.", status=413
        )
    header = parse_safetensors_header(body)
    family = guess_family(header)
    return LoraInspectResponse(
        family_id=family,
        family_label=family_label(family) if family else "",
        families=[
            LoraFamilyPublic(id=item["id"], label=item["label"])
            for item in family_of_choices()
        ],
    )


@router.post("/api/loras", status_code=201, response_model=LoraPublic)
async def create_lora(
    request: Request, name: str = "", family: str | None = None,
    file_name: str = "",
) -> LoraPublic:
    """Keep a LoRA that came from this device.

    The bytes are written to a ``.part`` file while they come in, and the
    file is given its real name when every byte is here. Nothing is ever
    overwritten: a name that is taken gets a number beside it.

    What the file says about the model wins. The family that was asked
    for is used only when the file says nothing, and the answer says so
    when the two do not agree.
    """

    repository = _repository(request)
    _refuse_remote(request)
    original = str(file_name or name or "").strip()
    if not original.lower().endswith(LORA_SUFFIX):
        raise StudioMacError(
            "unsupported_media_type", NOT_A_LORA_MESSAGE, status=415
        )
    asked = None
    if family:
        asked = known_family(family)
        if asked is None:
            raise StudioMacError(
                "invalid_request",
                "That family is not known on this Mac.",
                status=400,
                field="family",
            )
    display = str(name or "").strip() or original[: -len(LORA_SUFFIX)]
    folder = repository.folder
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f".upload-{uuid.uuid4().hex}{PART_SUFFIX}"
    size = 0
    try:
        with part.open("wb") as handle:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_LORA_BYTES:
                    raise StudioMacError(
                        "payload_too_large",
                        "That file is too large (over 2 GB).",
                        status=413,
                    )
                handle.write(chunk)
        if size == 0:
            raise StudioMacError("invalid_request", "The file was empty.", status=400)
        record = repository.create_from_path(
            name=display,
            file_name=original,
            source=part,
            family_id=asked,
        )
    finally:
        # The file has been given its real name by now: this only takes
        # away what is left of a refused upload.
        part.unlink(missing_ok=True)
    return public_lora(record)


@router.get("/api/loras/picker", response_model=LoraPickerResponse)
async def lora_picker(
    request: Request, connector_id: str, engine_id: str
) -> LoraPickerResponse:
    """The LoRAs that may be picked for one service and one engine.

    The server says which family the engine is of: a client never sends
    one. On this Mac the LoRAs of the library are offered, of the family
    of the engine.

    A service that keeps no library of its own has nothing to offer: the
    answer is an empty list, and not an error. The screen says so by
    itself.
    """

    registry = request.app.state.registry
    if not registry.has(connector_id):
        raise StudioMacError(
            "invalid_request",
            f"That service is not known on {host.device_phrase()}.",
            status=400,
            field="connector_id",
        )
    spec = registry.spec(connector_id)
    if _engine_of(spec, engine_id) is None:
        raise StudioMacError(
            "invalid_request",
            "That engine is not known on this Mac.",
            status=400,
            field="engine_id",
        )
    family = family_of_engine(engine_id)
    if family is None:
        return LoraPickerResponse(items=[])
    if connector_id == COMFY_CONNECTOR_ID:
        return LoraPickerResponse(items=_ours_items(request, family.id))
    return LoraPickerResponse(items=[])


def _engine_of(spec: ConnectorSpec, engine_id: str) -> EngineSpec | None:
    """The engine of a service, when that service has one with that id."""

    wanted = str(engine_id or "").strip()
    for capability in spec.capabilities:
        for engine in capability.engines:
            if engine.id == wanted:
                return engine
    return None


def _ours_items(request: Request, family_id: str) -> list[LoraPickerItem]:
    """The LoRAs of the library of this Mac that fit one family."""

    records = _repository(request).list(family_id=family_id)
    items = [
        LoraPickerItem(
            lora_id=record.lora_id,
            name=record.name,
            source="ours",
            family_id=str(record.family_id),
            family_label=family_label(record.family_id),
            default_strength=float(record.default_strength),
            trigger_words=record.trigger_words,
        )
        for record in records
    ]
    items.sort(key=_by_name)
    return items


def _by_name(item: LoraPickerItem) -> tuple[str, str]:
    """The order the rows are read in: by name, as a person reads them."""

    return (item.name.lower(), item.lora_id)


@router.get("/api/loras/{lora_id}", response_model=LoraPublic)
async def get_lora(lora_id: str, request: Request) -> LoraPublic:
    """One LoRA of the operator's own library."""

    return public_lora(_record(request, lora_id))


@router.patch("/api/loras/{lora_id}", response_model=LoraPublic)
async def update_lora(
    lora_id: str, payload: LoraUpdateRequest, request: Request
) -> LoraPublic:
    """Give a LoRA another name, another strength or other trigger words."""

    repository = _repository(request)
    record = repository.update(
        lora_id,
        name=payload.name,
        trigger_words=payload.trigger_words,
        default_strength=payload.default_strength,
    )
    if record is None:
        raise StudioMacError(
            "lora_not_found", friendly_message("lora_not_found"), status=404
        )
    return public_lora(record)


@router.delete("/api/loras/{lora_id}", status_code=204)
async def delete_lora(lora_id: str, request: Request) -> Response:
    """Take a LoRA away for good: the row, and that one file."""

    _refuse_remote(request)
    if not _repository(request).delete(lora_id):
        raise StudioMacError(
            "lora_not_found", friendly_message("lora_not_found"), status=404
        )
    return Response(status_code=204)
