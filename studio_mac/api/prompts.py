"""Administrator prompt catalog and its small preferences-backed override map."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from studio_mac import advisor
from studio_mac.api.preferences import read_preferences, read_prompt_overrides, write_prompt_overrides
from studio_mac.editable_prompts import catalog, effective_prompt
from studio_mac.errors import StudioMacError

router = APIRouter()
MAX_PROMPT_CHARS = 12_000
MAX_MAP_BYTES = 256 * 1024


class PromptChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, str]


def _preview(request: Request, overrides: dict[str, str]) -> str:
    settings = read_preferences(request.app.state.db).advisor
    return advisor.build_system_prompt(
        mode="edit", style=settings.style, max_words=settings.max_words,
        extra_guidance=settings.extra_guidance, level=settings.level,
        details={"shape": {"width": 832, "height": 1216}, "capability": "edit",
                 "references": [{"n": 1, "role": "character"}, {"n": 2, "role": "pose"}]},
        custom=overrides,
    )


def _response(request: Request, overrides: dict[str, str]) -> dict:
    return {"prompts": [
        {"id": item.id, "group": item.group, "label": item.label, "default": item.default,
         "value": effective_prompt(overrides, item.id), "changed": item.id in overrides,
         **({"hint": item.hint} if item.hint else {})}
        for item in catalog()
    ], "advisor_preview": _preview(request, overrides),
        "fixed_note": "Answer formats, Agent tools/routes/schemas, and required graph triggers remain fixed."}


@router.get("/api/settings/prompts")
async def get_prompts(request: Request) -> dict:
    return _response(request, read_prompt_overrides(request.app.state.db))


@router.patch("/api/settings/prompts")
async def patch_prompts(payload: PromptChanges, request: Request) -> dict:
    known = {item.id for item in catalog()}
    for prompt_id, text in payload.changes.items():
        if prompt_id not in known or not isinstance(text, str):
            raise StudioMacError("invalid_request", "That prompt is not known.", status=422)
        if "\x00" in text or len(text) > MAX_PROMPT_CHARS:
            raise StudioMacError("invalid_request", "That prompt text is not accepted.", status=422)
    overrides = write_prompt_overrides(request.app.state.db, payload.changes, max_bytes=MAX_MAP_BYTES)
    return _response(request, overrides)
