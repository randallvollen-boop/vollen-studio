"""The reference card routes: the standards, and the cards themselves.

A standard says how a sheet is built. A card takes one picture and makes
the poses of one standard. The card runs in the background; this answers at
once and the browser asks how far it has come.

A card may also be made in one picture, from a sheet of poses and the words
of the operator. The route that says whether this Mac may draw it is here
too, and the LoRA of the pose sheets is named on this side of the wire: the
browser holds no name of a file and no name of a model.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from studio_mac import cards
from studio_mac import character_sheet
from studio_mac import pose_sheets
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    AssetKind,
    CardAccepted,
    CardCreateRequest,
    CardProgress,
    CardSheetPublic,
    CardStandardCell,
    CardStandardCreateRequest,
    CardStandardListResponse,
    CardStandardPublic,
    CardStandardUpdateRequest,
    ConnectorKind,
    ReferenceInput,
    WordPoseTemplateDraft,
    WordPoseTemplateRequest,
)

router = APIRouter()


def public_standard(record: cards.CardStandardRecord) -> CardStandardPublic:
    """The public view of a standard."""

    return CardStandardPublic(
        standard_id=record.standard_id,
        name=record.name,
        layout=record.layout,
        mode=record.mode,
        background=record.background,
        cells=[
            CardStandardCell(label=cell.label, prompt=cell.prompt)
            for cell in record.cells
        ],
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def public_progress(run: cards.CardRun) -> CardProgress:
    """How far a card has come."""

    return CardProgress(
        state=run.state,
        total=run.total,
        done=run.done,
        job_id=run.job_id,
        cell_job_ids=list(run.cell_job_ids),
        error=run.error,
        queue_position=run.queue_position,
        eta_s=run.eta_s,
        per_pose_s=run.per_pose_s,
        remaining_s=run.remaining_s,
    )


# --------------------------------------------------------------------------
# the standards
# --------------------------------------------------------------------------


@router.get("/api/card-standards", response_model=CardStandardListResponse)
async def list_standards(request: Request) -> CardStandardListResponse:
    """The standards a card may use."""

    standards = cards.ensure_card_state(request.app)
    return CardStandardListResponse(
        items=[public_standard(item) for item in standards.list()]
    )


@router.post(
    "/api/card-standards", status_code=201, response_model=CardStandardPublic
)
async def create_standard(
    payload: CardStandardCreateRequest, request: Request
) -> CardStandardPublic:
    """Save a new standard."""

    standards = cards.ensure_card_state(request.app)
    record = standards.create(
        name=payload.name,
        layout=payload.layout,
        mode=payload.mode,
        background=payload.background,
        cells=payload.cells,
    )
    return public_standard(record)


@router.patch(
    "/api/card-standards/{standard_id}", response_model=CardStandardPublic
)
async def update_standard(
    standard_id: str,
    payload: CardStandardUpdateRequest,
    request: Request,
) -> CardStandardPublic:
    """Change a standard."""

    standards = cards.ensure_card_state(request.app)
    record = standards.update(
        standard_id,
        name=payload.name,
        layout=payload.layout,
        mode=payload.mode,
        background=payload.background,
        cells=payload.cells,
    )
    return public_standard(record)


@router.delete("/api/card-standards/{standard_id}", status_code=204)
async def delete_standard(standard_id: str, request: Request) -> Response:
    """Forget a standard."""

    standards = cards.ensure_card_state(request.app)
    if not standards.delete(standard_id):
        raise StudioMacError(
            "not_found",
            "That reference standard is not known on this Mac.",
            status=404,
        )
    return Response(status_code=204)


@router.post(
    "/api/card-standards/{standard_id}/copy",
    status_code=201,
    response_model=CardStandardPublic,
)
async def copy_standard(standard_id: str, request: Request) -> CardStandardPublic:
    """Save a copy of a standard."""

    standards = cards.ensure_card_state(request.app)
    return public_standard(standards.copy(standard_id))


# --------------------------------------------------------------------------
# the cards
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# the templates made of word poses
# --------------------------------------------------------------------------


def _word_poses(request: Request) -> list[Any]:
    """The poses in words of the operator."""

    from studio_mac.api.preferences import read_preferences

    preferences = read_preferences(request.app.state.db)
    return list(preferences.word_poses.items)


@router.post(
    "/api/card-standards/word-poses/template", response_model=WordPoseTemplateDraft
)
async def word_pose_template(
    payload: WordPoseTemplateRequest, request: Request
) -> WordPoseTemplateDraft:
    """A template made of poses in words, in the order they were picked.

    The template is not saved yet: the operator may change the name and
    the cells before it is. The cells the word poses do not fill keep the
    text of the shipped standard of that layout.
    """

    app = request.app
    standards = cards.ensure_card_state(app)
    draft = cards.template_from_word_poses(
        standards, _word_poses(request), payload.word_pose_ids
    )
    draft["name"] = cards.free_template_name(standards)
    return WordPoseTemplateDraft(
        name=draft["name"],
        layout=draft["layout"],
        mode=draft["mode"],
        background=draft["background"],
        cells=[
            CardStandardCell(label=cell.label, prompt=cell.prompt)
            for cell in draft["cells"]
        ],
    )


@router.post("/api/cards", status_code=202, response_model=CardAccepted)
async def create_card(payload: CardCreateRequest, request: Request) -> CardAccepted:
    """Start a card. It runs in the background; this answers at once.

    A card is made from a named template, from pose pictures - the pose
    pictures are named in order, and the layout of the sheet follows how
    many there are - or in one picture, from a sheet of poses and the
    words of the operator. The poses of the card wait in the queue behind
    the work that is already there. A card that does not fit in the queue
    is refused.

    A card may be drawn on a cloud service as well: its pictures leave
    this Mac and every one of them is paid for, so it needs the
    agreement of the operator first.
    """

    app = request.app
    engine = cards.engine_for(app)
    source = cards.source_reference(app, payload.source)
    if payload.sheet_asset_id:
        # The sheet in one picture rides a pose-sheet LoRA of this Mac:
        # this Mac draws it.
        if payload.connector_id and payload.connector_id != "local_comfy":
            raise StudioMacError(
                "invalid_request",
                "A card in one picture is drawn on this Mac.",
                status=422,
                field="connector_id",
            )
        available, reason = await _sheet_is_possible(app)
        if not available:
            raise StudioMacError(
                "not_proven", reason, status=422, field="sheet_asset_id"
            )
        pose_asset = _pose_asset(app, payload.sheet_asset_id)
        run = await engine.start_sheet(
            source=source,
            sheet=ReferenceInput(asset_id=str(pose_asset.asset_id)),
            words=payload.sheet_words,
            stock_sheet=pose_sheets.is_stock_sheet(pose_asset),
            fast=payload.speed_lora,
        )
    elif payload.pose_references:
        run = await engine.start_from_poses(
            source=source,
            poses=_pose_pictures(app, payload.pose_references),
            speed_lora=payload.speed_lora,
            connector_id=payload.connector_id,
            offbox_consent=payload.offbox_consent,
        )
    else:
        standard = engine.standards.get(payload.standard_id)
        if standard is None:
            raise StudioMacError(
                "not_found",
                "That reference standard is not known on this Mac.",
                status=404,
            )
        run = await engine.start(
            source=source,
            standard=standard,
            speed_lora=payload.speed_lora,
            connector_id=payload.connector_id,
            offbox_consent=payload.offbox_consent,
        )
    return CardAccepted(
        card_id=run.card_id,
        state=run.state,
        total=run.total,
        done=run.done,
        queue_position=run.queue_position,
        eta_s=run.eta_s,
        per_pose_s=run.per_pose_s,
        remaining_s=run.remaining_s,
    )


# --------------------------------------------------------------------------
# the card made in one picture
# --------------------------------------------------------------------------


async def _lora_files(registry: Any) -> list[str] | None:
    """The LoRA files the picture service holds, or None when it did not
    say.

    A service that did not answer is not a service without the files: the
    studio does not say that the LoRA is missing when it does not know.
    """

    for spec in registry.public_specs():
        if spec.kind is not ConnectorKind.LOCAL:
            continue
        connector = registry.connector(spec.id)
        probe = getattr(connector, "model_files", None)
        if not callable(probe):
            continue
        try:
            answer = await probe()
        except Exception:  # noqa: BLE001 - the screen must render without it
            return None
        if not isinstance(answer, dict):
            return None
        names = answer.get(character_sheet.LORA_FOLDER)
        if names is None:
            return None
        return [str(name) for name in names]
    return None


async def _sheet_is_possible(app: Any) -> tuple[bool, str]:
    """Whether a sheet may be made on this Mac, and why it may not."""

    engine = cards.engine_for(app)
    names = await _lora_files(app.state.registry)
    return character_sheet.availability(engine.default_engine(), names)


def _pose_asset(app: Any, asset_id: str) -> Any:
    """The pose guide of a card made in one picture.

    It is any picture of the Pose library: a shipped sheet, a Pose Maker
    picture or an ordinary picture the operator put there.
    """

    asset = app.state.assets.get(str(asset_id))
    if asset is None or str(asset.kind) != str(AssetKind.POSE):
        raise StudioMacError(
            "invalid_request",
            "Choose the sheet of poses from the Pose library.",
            status=400,
            field="sheet_asset_id",
        )
    return asset


@router.get("/api/cards/sheet", response_model=CardSheetPublic)
async def sheet_choices(request: Request) -> CardSheetPublic:
    """What the card made in one picture needs, and whether it may be made.

    The sheet is drawn by the model of this Mac with the LoRA of the pose
    sheets. Both must be here: the LoRA is not on this Mac, or the model
    is not the one the LoRA was made for, and the screen says which.

    A Mac with no picture service of its own cannot draw a sheet: the
    screen is told that it may not, and nothing is asked of it.
    """

    app = request.app
    try:
        available, reason = await _sheet_is_possible(app)
        default = app.state.assets.find_by_legacy_import_key(
            pose_sheets.SHEET_KEYS[pose_sheets.FULL_BODY_NAME]
        )
    except StudioMacError:
        return CardSheetPublic(
            available=False,
            reason="Not available with your services.",
            default_asset_id="",
        )
    return CardSheetPublic(
        available=available,
        reason=reason,
        default_asset_id="" if default is None else str(default.asset_id),
    )


def _pose_pictures(app: Any, wanted: Any) -> list[tuple[Any, str]]:
    """The pose pictures of a card, in the order they were named.

    Every one of them is a picture of the Pose library: a mannequin or
    any other pose. The name of the picture is the label under the
    panel it becomes.
    """

    poses: list[tuple[Any, str]] = []
    for item in wanted:
        reference = cards.source_reference(app, item)
        asset = app.state.assets.get(reference.asset_id or "")
        if asset is None or str(asset.kind) != str(AssetKind.POSE):
            raise StudioMacError(
                "invalid_request",
                "Choose the pose pictures from the Pose library.",
                status=400,
                field="pose_references",
            )
        poses.append((reference, str(getattr(asset, "display_name", "") or "")))
    if not cards.MIN_CARD_POSES <= len(poses) <= cards.MAX_CARD_POSES:
        raise StudioMacError(
            "invalid_request",
            f"Choose between {cards.MIN_CARD_POSES} and "
            f"{cards.MAX_CARD_POSES} pose pictures.",
            status=400,
            field="pose_references",
        )
    return poses


@router.get("/api/cards/{card_id}", response_model=CardProgress)
async def get_card(card_id: str, request: Request) -> CardProgress:
    """How far a card has come."""

    engine = cards.engine_for(request.app)
    run = engine.run(card_id)
    if run is None:
        raise StudioMacError(
            "not_found",
            "That reference card is not known on this Mac.",
            status=404,
        )
    return public_progress(run)


@router.post("/api/cards/{card_id}/cancel", response_model=CardProgress)
async def cancel_card(card_id: str, request: Request) -> CardProgress:
    """Stop a card."""

    engine = cards.engine_for(request.app)
    run = await engine.cancel(card_id)
    return public_progress(run)
