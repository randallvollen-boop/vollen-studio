"""The ordered recipes the operator may save for later."""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel, ConfigDict, Field

from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import (
    OFFBOX_PRIVACY_CLASSES,
    RecipeCard,
    RecipeCreate,
    RecipeListResponse,
    RecipePublic,
    RecipeSummary,
    RecipeUpdate,
    validate_recipe,
)
from studio_mac.repositories import RecipeRecord

router = APIRouter()


#: The state of a card that belongs to the server: a client never sends it.
RUNTIME_FIELDS = frozenset({
    "status",
    "job_id",
    "output",
    "error",
    "started_at",
    "takes",
    "selected_take_id",
})
#: What a card makes. Whether the recipe waits after it is a choice of the
#: operator, not a change of the card, so it never throws a result away.
CARD_FIELDS = RUNTIME_FIELDS | {"pause_after"}


class RecipeRunRequest(BaseModel):
    from_card_id: str | None = None
    consent: bool = False
    model_config = ConfigDict(extra="forbid")


class RecipeKeepRequest(BaseModel):
    take_id: str = Field(min_length=1, max_length=200)
    model_config = ConfigDict(extra="forbid")


def _public(record: RecipeRecord, *, running: bool = False) -> RecipePublic:
    """The complete recipe document, including the server-owned card state."""

    return RecipePublic(
        recipe_id=record.recipe_id,
        name=record.name,
        created_at=record.created_at,
        updated_at=record.updated_at,
        running=running,
        **record.document,
    )


def _definition(card: RecipeCard, previous: RecipeCard | None = None) -> dict[str, Any]:
    """Keep saved runtime state; a client only changes a card definition."""

    data = card.model_dump(mode="json", exclude=RUNTIME_FIELDS)
    if previous is None:
        data.update(
            status="waiting",
            job_id=None,
            output=None,
            error=None,
            started_at=None,
            takes=[],
            selected_take_id=None,
        )
    else:
        data.update(
            status=previous.status,
            job_id=previous.job_id,
            output=previous.output,
            error=previous.error,
            started_at=previous.started_at.isoformat() if previous.started_at else None,
            takes=[take.model_dump(mode="json") for take in previous.takes],
            selected_take_id=previous.selected_take_id,
        )
    return data


def _what_it_makes(card: RecipeCard) -> dict[str, Any]:
    """The client-owned part of one card, without the pause choice."""

    return card.model_dump(mode="json", exclude=CARD_FIELDS)


def _review_cursor(
    existing: RecipePublic, cards: list[RecipeCard], reset_from: int
) -> str | None:
    """Where the recipe still waits for the operator.

    Turning the pause on or off does not move the wait, and neither does a
    change to a card that comes after the one it waits at. A card that
    waits and is changed, or is taken away, has no result to wait about.
    """

    cursor = existing.paused_after_card_id
    if cursor is None:
        return None
    index = next(
        (number for number, card in enumerate(cards) if card.card_id == cursor),
        None,
    )
    if index is None or index >= reset_from:
        return None
    return cursor


def _offbox_services(request: Request, cards: list[RecipeCard]) -> list[str]:
    labels: list[str] = []
    for card in cards:
        if card.type in ("save", "frame", "add_sound"):
            continue
        connector_id = str(
            card.request.get("connector_id")
            or card.request.get("service")
            or ("local_ffmpeg" if card.type == "join" else "")
        )
        if not connector_id:
            continue
        try:
            spec = request.app.state.registry.spec(connector_id)
        except StudioMacError:
            continue
        if spec.privacy_class not in OFFBOX_PRIVACY_CLASSES:
            continue
        if spec.label not in labels:
            labels.append(spec.label)
    return labels


def _refuse_while_running(recipe_id: str, request: Request) -> None:
    if request.app.state.recipe_driver.is_running(recipe_id):
        raise StudioMacError(
            "recipe_running", friendly_message("recipe_running"), status=409
        )


def _not_found() -> StudioMacError:
    return StudioMacError(
        "recipe_not_found", friendly_message("recipe_not_found"), status=404
    )


@router.get("/api/recipes", response_model=RecipeListResponse)
async def list_recipes(request: Request) -> RecipeListResponse:
    """The saved recipes, newest change first."""

    items = request.app.state.recipes.list()
    return RecipeListResponse(
        items=[
            RecipeSummary(
                recipe_id=item.recipe_id,
                name=item.name,
                revision=item.document["revision"],
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
            for item in items
        ]
    )


@router.post("/api/recipes", status_code=201, response_model=RecipePublic)
async def create_recipe(payload: RecipeCreate, request: Request) -> RecipePublic:
    """Save a new recipe with empty server-owned card state."""

    validate_recipe(payload.cards, complete=False)
    record = request.app.state.recipes.create(
        name=payload.name,
        cards=[_definition(card) for card in payload.cards],
    )
    return _public(record)


@router.post("/api/recipes/import", status_code=201, response_model=RecipePublic)
async def import_recipe_project(request: Request) -> RecipePublic:
    """Stream a project to its own scratch folder, then keep its recipe."""

    from studio_mac.recipe_projects import MAX_PROJECT_BYTES, import_project

    runtime = request.app.state.settings.data_root / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="recipe-import-", dir=runtime) as folder:
        scratch = Path(folder)
        source = scratch / "project.zip"
        size = 0
        with source.open("wb") as handle:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_PROJECT_BYTES:
                    raise StudioMacError("payload_too_large", "That project is too large.", status=413, public=True)
                handle.write(chunk)
        record = import_project(request.app, source, scratch)
    return _public(record)


@router.get("/api/recipes/{recipe_id}/export")
async def export_recipe_project(recipe_id: str, request: Request) -> FileResponse:
    """Download the recipe and its chosen results in one project."""

    from studio_mac.recipe_projects import export_project

    _refuse_while_running(recipe_id, request)
    record = request.app.state.recipes.get(recipe_id)
    if record is None:
        raise _not_found()
    runtime = request.app.state.settings.data_root / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    target = runtime / f"recipe-{uuid.uuid4().hex}.zip"
    await asyncio.to_thread(export_project, request.app, record, target)
    return FileResponse(target, media_type="application/zip", filename="recipe-project.zip",
                        background=BackgroundTask(target.unlink, missing_ok=True))


@router.get("/api/recipes/{recipe_id}", response_model=RecipePublic)
async def get_recipe(recipe_id: str, request: Request) -> RecipePublic:
    """One recipe and every card it holds."""

    record = request.app.state.recipes.get(recipe_id)
    if record is None:
        raise _not_found()
    return _public(
        record, running=request.app.state.recipe_driver.is_running(recipe_id)
    )


@router.put("/api/recipes/{recipe_id}", response_model=RecipePublic)
async def update_recipe(
    recipe_id: str, payload: RecipeUpdate, request: Request
) -> RecipePublic:
    """Replace a recipe definition while retaining its current card results."""

    _refuse_while_running(recipe_id, request)
    validate_recipe(payload.cards, complete=False)
    existing = request.app.state.recipes.get(recipe_id)
    if existing is None:
        raise _not_found()
    existing_public = RecipePublic(
            recipe_id=existing.recipe_id,
            name=existing.name,
            created_at=existing.created_at,
            updated_at=existing.updated_at,
            **existing.document,
        )
    previous = {card.card_id: card for card in existing_public.cards}
    reset_from = len(payload.cards)
    for index, card in enumerate(payload.cards):
        old = previous.get(card.card_id)
        old_at_index = (
            existing_public.cards[index]
            if index < len(existing_public.cards)
            else None
        )
        if (
            old is None
            or old_at_index is None
            or old_at_index.card_id != card.card_id
            or _what_it_makes(card) != _what_it_makes(old)
        ):
            reset_from = index
            break
    record = request.app.state.recipes.update(
        recipe_id,
        name=payload.name,
        cards=[
            _definition(
                card,
                previous.get(card.card_id) if index < reset_from else None,
            )
            for index, card in enumerate(payload.cards)
        ],
        expected_revision=payload.revision,
        paused_after_card_id=_review_cursor(existing_public, payload.cards, reset_from),
    )
    return _public(record)


@router.post("/api/recipes/{recipe_id}/cards/{card_id}/keep", response_model=RecipePublic)
async def keep_recipe_take(
    recipe_id: str, card_id: str, payload: RecipeKeepRequest, request: Request
) -> RecipePublic:
    """Choose one result of a card; the cards after it start again.

    Only a result this card made may be chosen: the request names one of
    the takes the card holds, and nothing else.
    """

    _refuse_while_running(recipe_id, request)
    if request.app.state.recipes.get(recipe_id) is None:
        raise _not_found()
    record = request.app.state.recipes.select_card_take(
        recipe_id, card_id, payload.take_id
    )
    return _public(record, running=False)


@router.delete("/api/recipes/{recipe_id}", status_code=204)
async def delete_recipe(recipe_id: str, request: Request) -> Response:
    """Forget a saved recipe."""

    _refuse_while_running(recipe_id, request)
    if not request.app.state.recipes.delete(recipe_id):
        raise _not_found()
    return Response(status_code=204)


@router.post("/api/recipes/{recipe_id}/run", response_model=RecipePublic)
async def run_recipe(
    recipe_id: str, payload: RecipeRunRequest, request: Request
) -> RecipePublic:
    """Begin or repeat the unfinished tail of a recipe."""

    record = request.app.state.recipes.get(recipe_id)
    if record is None:
        raise _not_found()
    cards = [RecipeCard.model_validate(card) for card in record.document["cards"]]
    # The driver says where the run begins: a card that was asked for, or
    # the card after the one the recipe waits at.
    start = request.app.state.recipe_driver.start_index(recipe_id, payload.from_card_id)
    services = _offbox_services(request, cards[start:])
    if services and not payload.consent:
        raise StudioMacError(
            "recipe_needs_consent",
            "This recipe uses " + ", ".join(services) + ".",
            status=409,
            public=True,
        )
    await request.app.state.recipe_driver.start(
        recipe_id, payload.from_card_id, consent=payload.consent
    )
    updated = request.app.state.recipes.get(recipe_id)
    assert updated is not None
    return _public(
        updated, running=request.app.state.recipe_driver.is_running(recipe_id)
    )


@router.post("/api/recipes/{recipe_id}/stop", response_model=RecipePublic)
async def stop_recipe(recipe_id: str, request: Request) -> RecipePublic:
    """Stop the card the recipe is making."""

    if request.app.state.recipes.get(recipe_id) is None:
        raise _not_found()
    await request.app.state.recipe_driver.stop(recipe_id)
    updated = request.app.state.recipes.get(recipe_id)
    assert updated is not None
    return _public(
        updated, running=request.app.state.recipe_driver.is_running(recipe_id)
    )
