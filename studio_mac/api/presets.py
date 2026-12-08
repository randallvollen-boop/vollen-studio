"""The saved prompts and the composition endpoints."""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response

from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import (
    ComposeRequest,
    MediaType,
    PresetCoverRequest,
    PresetCreateRequest,
    PresetListResponse,
    PresetPublic,
    PresetUpdateRequest,
    PromptResponse,
    StripRequest,
)
from studio_mac.repositories import PresetRecord
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter()


class PromptImportRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    model_config = ConfigDict(extra="forbid")


class PromptCandidate(BaseModel):
    name: str
    prompt: str


class PromptImportPreview(BaseModel):
    source: str
    method: str
    candidates: list[PromptCandidate]


class StarterPublic(BaseModel):
    """One starter of the studio: a prompt that may be used at once.

    The kind says what it makes - a picture or a clip - and the modes say
    which ways of making a clip may use it. A starter that names no mode
    is a prompt of the library only.
    """

    name: str
    prompt: str
    kind: str
    modes: list[str] = []
    note: str | None = None
    #: The prompt of the library that carries these words, when it is
    #: there. It is empty when the starter was not seeded.
    preset_id: str | None = None


class StarterListResponse(BaseModel):
    items: list[StarterPublic] = []


@router.post("/api/presets/import/preview", response_model=PromptImportPreview)
async def import_preview(payload: PromptImportRequest, request: Request) -> PromptImportPreview:
    """Read a public web page and list the prompts on it. Nothing is saved here."""

    from studio_mac import prompt_import

    settings = request.app.state.settings
    secret = getattr(settings, "minimax_api_key", None)
    key = secret.get_secret_value() if secret is not None else ""
    result = await prompt_import.preview(
        payload.url, client=request.app.state.client, key=key or "",
        data_root=settings.data_root,
    )
    return PromptImportPreview(**result)


def cover_thumb_url(app: Any, preset: PresetRecord) -> str | None:
    """The small copy of the picture that stands for this prompt.

    Nothing when the prompt has no picture, and nothing when the
    picture is gone: a cover that points at a picture that is not there
    any more is no cover at all, and a broken image is never shown.
    """

    job_id = str(preset.cover_job_id or "")
    artifact_id = str(preset.cover_artifact_id or "")
    if not job_id or not artifact_id:
        return None
    if app is None:
        return None
    if app.state.jobs.get(job_id) is None:
        return None
    if app.state.artifacts.get(job_id, artifact_id) is None:
        return None
    return f"/api/jobs/{job_id}/artifacts/{artifact_id}/thumbnail"


def public_preset(preset: PresetRecord, app: Any | None = None) -> PresetPublic:
    """The public view of a saved prompt."""

    return PresetPublic(
        preset_id=preset.preset_id,
        name=preset.name,
        prompt=preset.prompt,
        kind=preset.kind,
        created_at=preset.created_at,
        updated_at=preset.updated_at,
        cover_thumb_url=cover_thumb_url(app, preset),
        note=preset.note,
        show_chip=preset.show_chip,
    )


def _clear_dangling_covers(app: Any, items: list[PresetRecord]) -> None:
    """A cover whose picture is gone is no cover at all.

    The picture of a job is taken away with the job. The prompt is then
    left without a picture, and the sweep may make it a new one.
    """

    for item in items:
        if not item.cover_job_id:
            continue
        if cover_thumb_url(app, item) is None:
            app.state.presets.clear_cover(item.preset_id)


def _compose_module():
    """The composition service, when it is installed."""

    try:
        from studio_mac import compose as compose_module
    except ImportError as exc:
        raise StudioMacError(
            "internal_error",
            "Composing a prompt is not available on this Mac yet.",
            status=500,
        ) from exc
    return compose_module


def _selection(module: Any, data: dict[str, Any]):
    """The selection the screen sent, read into the composition model.

    Every field the screen may set is read here, the characters and
    their expressions among them: the selection is passed on as the
    screen sent it, and the model reads the single character of before
    as a list of one.
    """

    try:
        return module.QuickCreateSelection(**(data or {}))
    except Exception as exc:  # noqa: BLE001 - any shape error is one refusal
        raise StudioMacError(
            "invalid_request",
            "That selection is not valid.",
            status=400,
            field="selection",
        ) from exc


def _assets(module: Any, data: dict[str, Any]) -> dict[str, Any]:
    built: dict[str, Any] = {}
    for key, value in (data or {}).items():
        try:
            built[key] = module.QuickCreateAsset(**value)
        except Exception as exc:  # noqa: BLE001 - any shape error is one refusal
            raise StudioMacError(
                "invalid_request",
                "That selection is not valid.",
                status=400,
                field="assets",
            ) from exc
    return built


@router.get("/api/presets", response_model=PresetListResponse)
async def list_presets(request: Request) -> PresetListResponse:
    """The saved prompts."""

    app = request.app
    items = app.state.presets.list()
    _clear_dangling_covers(app, items)
    items = app.state.presets.list()
    return PresetListResponse(items=[public_preset(item, app) for item in items])


@functools.lru_cache(maxsize=1)
def _freefield_apps() -> dict[str, Any]:
    """The Freefield apps (MIT prompt recipes) and the Ads group, as shipped in vendor/."""

    vendor = Path(__file__).resolve().parent.parent / "vendor"
    freefield = json.loads((vendor / "freefield_recipes.json").read_text(encoding="utf-8"))
    ads = json.loads((vendor / "ads_apps.json").read_text(encoding="utf-8"))
    return {
        "photo": list(freefield.get("photo") or []) + list(ads.get("photo") or []),
        "video": list(freefield.get("video") or []) + list(ads.get("video") or []),
    }


@router.get("/api/apps")
async def list_apps() -> dict[str, Any]:
    """The apps of Photo edits and Animate: prompt recipes with their inputs."""

    return _freefield_apps()


@router.get("/api/starters", response_model=StarterListResponse)
async def list_starters(request: Request) -> StarterListResponse:
    """The starters of the studio: the prompts that may be used at once.

    They are the starters of the old studio, word for word. The picture
    ones are starters of Quick Create, and the clip ones are starters of
    the clip tool, for the modes they name.
    """

    from studio_mac.examples import OLD_STUDIO_NOTE, old_studio_examples

    app = request.app
    by_name = {
        str(item.name).strip().lower(): item
        for item in app.state.presets.list()
        if item.note == OLD_STUDIO_NOTE
    }
    items: list[StarterPublic] = []
    for entry in old_studio_examples():
        record = by_name.get(str(entry["name"]).strip().lower())
        items.append(
            StarterPublic(
                name=str(entry["name"]),
                prompt=str(entry["prompt"]),
                kind=str(entry["kind"]),
                modes=[str(mode) for mode in entry["modes"]],
                note=record.note if record is not None else OLD_STUDIO_NOTE,
                preset_id=record.preset_id if record is not None else None,
            )
        )
    return StarterListResponse(items=items)


@router.post("/api/presets", status_code=201, response_model=PresetPublic)
async def create_preset(payload: PresetCreateRequest, request: Request) -> PresetPublic:
    """Save a prompt for later."""

    app = request.app
    record = app.state.presets.create(
        name=payload.name, prompt=payload.prompt, kind=payload.kind
    )
    return public_preset(record, app)


@router.patch("/api/presets/{preset_id}", response_model=PresetPublic)
async def update_preset(
    preset_id: str, payload: PresetUpdateRequest, request: Request
) -> PresetPublic:
    """Change a saved prompt."""

    app = request.app
    record = app.state.presets.update(
        preset_id,
        name=payload.name,
        prompt=payload.prompt,
        kind=payload.kind,
        show_chip=payload.show_chip,
    )
    return public_preset(record, app)


@router.patch("/api/presets/{preset_id}/cover", response_model=PresetPublic)
async def update_preset_cover(
    preset_id: str, payload: PresetCoverRequest, request: Request
) -> PresetPublic:
    """Set the picture that stands for a saved prompt, or take it away.

    The picture is a picture of the gallery: the job that made it is
    named, and the picture of that job with it. The first picture of the
    job is used when none is named.
    """

    app = request.app
    presets = app.state.presets
    if presets.get(preset_id) is None:
        raise StudioMacError(
            "preset_not_found", friendly_message("preset_not_found"), status=404
        )
    if payload.clear:
        presets.clear_cover(preset_id)
    else:
        job_id = str(payload.job_id or "").strip()
        if not job_id:
            raise StudioMacError(
                "invalid_request",
                "Choose the picture to show for this prompt.",
                status=400,
                field="job_id",
            )
        if app.state.jobs.get(job_id) is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        artifact_id = str(payload.artifact_id or "").strip()
        if artifact_id:
            artifact = app.state.artifacts.get(job_id, artifact_id)
            if artifact is None or artifact.media_type is not MediaType.IMAGE:
                raise StudioMacError(
                    "artifact_not_found",
                    "That job has no such picture to show.",
                    status=404,
                )
        else:
            pictures = [
                item
                for item in app.state.artifacts.list_for_job(job_id)
                if item.media_type is MediaType.IMAGE
            ]
            if not pictures:
                raise StudioMacError(
                    "artifact_not_found",
                    "That job has no picture to show.",
                    status=404,
                )
            artifact_id = pictures[0].artifact_id
        presets.set_cover(preset_id, job_id=job_id, artifact_id=artifact_id)
    record = presets.get(preset_id)
    assert record is not None
    return public_preset(record, app)


@router.delete("/api/presets/{preset_id}", status_code=204)
async def delete_preset(preset_id: str, request: Request) -> Response:
    """Forget a saved prompt."""

    if not request.app.state.presets.delete(preset_id):
        raise StudioMacError(
            "preset_not_found", friendly_message("preset_not_found"), status=404
        )
    return Response(status_code=204)


@router.post("/api/compose", response_model=PromptResponse)
async def compose_prompt(payload: ComposeRequest, request: Request) -> PromptResponse:
    """Build a prompt from a selection and the pictures it names."""

    module = _compose_module()
    selection = _selection(module, payload.selection)
    assets = _assets(module, payload.assets)
    try:
        prompt = module.compose(selection, assets)
    except Exception as exc:  # noqa: BLE001 - a composition failure is a bad prompt
        raise StudioMacError(
            "invalid_request", "That selection is not valid.", status=400
        ) from exc
    return PromptResponse(prompt=prompt)


@router.post("/api/compose/strip", response_model=PromptResponse)
async def strip_prompt(payload: StripRequest, request: Request) -> PromptResponse:
    """Take the generated sentences back out of a prompt."""

    module = _compose_module()
    selection = _selection(module, payload.selection)
    assets = _assets(module, payload.assets)
    try:
        prompt = module.strip_quick_sentences(payload.prompt, selection, assets)
    except Exception as exc:  # noqa: BLE001 - a strip failure is a bad request
        raise StudioMacError(
            "invalid_request", "That selection is not valid.", status=400
        ) from exc
    return PromptResponse(prompt=prompt)
