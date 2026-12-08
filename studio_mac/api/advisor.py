"""The Advisor route: better words for the same idea.

One request at a time: the Advisor thinks about one prompt at a time, and
a second request that arrives while the first one is still thinking is
refused with a plain answer rather than queued.

The words of the prompt leave this Mac, and only after the operator agreed
to it: the request says so, or it is refused.

The request may say how much of it goes with the words - the structure,
the details or the pictures. The Mac decides: the level takes away
everything it does not allow, so a client cannot send names or pictures
above the level the operator chose.

The custom service is the one the operator pointed the studio at: any
service that speaks the OpenAI chat format. Its models are read from the
service itself, and its key never comes back in an answer of this API.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Mapping

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from studio_mac.api.agent import KEY_PATTERNS, _asset_allowed
from studio_mac import advisor
from studio_mac import custom_chat
from studio_mac import editions
from studio_mac import provider_models
from studio_mac.api.preferences import read_preferences, read_prompt_overrides, save_custom_chat
from studio_mac.describe import downscale_jpeg
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.families import families
from studio_mac.models import AdviseRequest, AdviseResponse, CustomChatPreferences

router = APIRouter()


def _enabled_services(request: Request) -> dict[str, bool]:
    return {
        spec.id: spec.enabled for spec in request.app.state.registry.public_specs()
    }


def _allowed_services(request: Request) -> frozenset[str] | None:
    """The services this Mac has, when it has an edition.

    None means there is no edition: every provider is allowed, and
    nothing is filtered.
    """

    return editions.allowed_services(getattr(request.app.state, "edition", None))


def _lock(request: Request) -> asyncio.Lock:
    """The one lock of this Mac.

    It belongs to the application, so that every request of this Mac
    shares it and no request of another Mac is held up by it.
    """

    lock = getattr(request.app.state, "advisor_lock", None)
    if lock is None:
        lock = asyncio.Lock()
        request.app.state.advisor_lock = lock
    return lock


def _custom_of(settings) -> dict[str, str]:
    """The editable parts of the instruction, as the operator left them.

    An empty one means the text this Mac ships with: the Mac never sends
    a blank rule. The parts that are the best practice of a model are
    the ones the registry knows: a family that is added later is in the
    list at once.
    """

    custom = {
        "rules": settings.rules,
        "picture_rules": settings.picture_rules,
        "advanced_rules": settings.advanced_rules,
    }
    for family in families():
        key = family.advisor_rules_key
        if not key:
            continue
        custom[key] = settings.family_rules.get(key, "")
    return custom



def _provider_entry(
    item: advisor.Provider,
    visible: Mapping[str, Any] | None,
    enabled_services: Mapping[str, bool],
) -> dict:
    """One provider, as the screen needs it.

    The screen names none of the providers: the Mac names them, and it
    says why one of them may not be used. Only the models the operator
    has chosen are offered: a model that is hidden is not there.
    """

    models = advisor.visible_models(item, visible)
    keyed = bool(advisor.api_key(item.id))
    switched_off = not advisor.service_enabled(item, enabled_services)
    ready = not switched_off and keyed and bool(models)
    note = ""
    if switched_off:
        note = "(switched off)"
    elif not keyed:
        note = "(no key)"
    elif not models:
        note = "(no model chosen)"
    return {
        "id": item.id,
        "label": item.label,
        "short": item.short,
        "agent_only": item.agent_only,
        "available": ready,
        "default_model": models[0].id if models else "",
        "models": [
            {"id": model.id, "label": model.label}
            for model in models
        ],
        # The reason a provider cannot be used: the key of it is not
        # there, or every model of it was hidden. A provider that
        # carries no key of its own says nothing.
        "note": note,
    }


def _custom_entry(
    chat: custom_chat.CustomChat, visible: Mapping[str, Any] | None
) -> dict:
    """The custom service, as the screen needs it.

    It may always be picked: the operator sets it up here, and a service
    that is not set up yet says so in plain words. A key is optional:
    many of these services ask for none, and the screen says whether one
    is there without ever showing it.
    """

    provider = advisor.custom_provider(chat)
    models = advisor.visible_models(provider, visible)
    note = ""
    if not provider.endpoint:
        note = "(no address)"
    elif not models:
        note = "(no model yet)"
    return {
        "id": provider.id,
        "label": provider.label,
        "short": provider.short,
        "available": True,
        "default_model": models[0].id if models else "",
        "models": [
            {"id": model.id, "label": model.label}
            for model in models
        ],
        "note": note,
        # Whether a key is there. The key itself never comes back.
        "key_present": bool(advisor.api_key(provider.id)),
        # What the operator is told when a model has to see pictures.
        "vision_note": custom_chat.VISION_NOTE,
    }


def _agent_status(
    settings: Any,
    chat: custom_chat.CustomChat,
    allowed_services: frozenset[str] | None,
    agent_providers: list[str],
) -> dict:
    """The Agent's own provider: the one the operator saved, and whether
    this Mac may use it.

    The Agent never falls back to another provider: what is saved is what
    it uses. A saved provider that is not part of this edition is named,
    and it is named without looking at its key: the key of a service that
    is not here is of no use to this Mac.
    """

    saved = str(settings.agent.provider or "")
    provider = advisor.provider_of(saved, chat)
    known = provider.id == saved
    allowed = known and advisor.service_allowed(provider, allowed_services)
    entry: dict[str, Any] = {
        "provider": saved,
        "model": settings.agent.model,
        "label": provider.label if known else saved,
        "allowed_in_edition": allowed,
    }
    if not allowed:
        if agent_providers:
            entry["reason"] = f"{entry['label']} is not part of this edition."
        else:
            entry["reason"] = "No provider is allowed for the Agent in this edition."
    return entry


@router.get("/api/advisor/options")
async def advisor_options(request: Request) -> dict:
    """The providers the Advisor may use, named by the Mac, so the screens
    carry no provider names of their own.

    Every cloud provider carries the model it starts with, so that the
    screen may put the model of the new provider in the model box when
    the operator changes the provider. The custom service carries the
    models it published the last time they were read.
    """

    settings = read_preferences(request.app.state.db)
    visible = provider_models.visible_chat_map(
        provider_models.service_models_map(settings)
    )
    chat = custom_chat.chat_of(settings)
    enabled_services = _enabled_services(request)
    allowed_services = _allowed_services(request)
    advisor_provider, advisor_model = advisor.effective_choice(
        settings.advisor.provider,
        settings.advisor.model,
        visible,
        chat,
        enabled_services,
        allowed_services,
    )
    describe_provider, describe_model = advisor.effective_choice(
        settings.describe.provider,
        settings.describe.model,
        visible,
        chat,
        enabled_services,
        allowed_services,
    )
    providers = [
        _custom_entry(chat, visible)
        if item.id == advisor.CUSTOM_PROVIDER_ID
        else _provider_entry(item, visible, enabled_services)
        for item in advisor.PROVIDERS.values()
        if advisor.service_allowed(item, allowed_services)
    ]
    # The providers that may drive the Agent panel (they can ask for
    # actions), and whether the custom service stays on this network.
    agent_providers = [
        provider_id for provider_id in advisor.AGENT_PROVIDER_IDS
        if advisor.service_enabled(advisor.PROVIDERS[provider_id], enabled_services)
        and advisor.service_allowed(
            advisor.PROVIDERS[provider_id], allowed_services
        )
    ]
    return {
        "providers": providers,
        "default_model": advisor.PROVIDERS[advisor.DEFAULT_PROVIDER].default_model,
        "in_effect": {
            "advisor": {
                "provider": advisor_provider.id,
                "model": advisor_model,
            },
            "describe": {
                "provider": describe_provider.id,
                "model": describe_model,
            },
            # The agent never falls back: what is saved is what it uses.
            # A saved provider that this Mac may not use is named, and
            # the reason of it is named too.
            "agent": _agent_status(
                settings, chat, allowed_services, agent_providers
            ),
        },
        "agent": {
            "providers": agent_providers,
            "custom_local": advisor.may_use_private_network(
                advisor.provider_of(advisor.CUSTOM_PROVIDER_ID, chat)
            ),
            # What a key looks like: the panel stops such a message before
            # it is shown or sent. The same patterns guard the turn route.
            "key_patterns": list(KEY_PATTERNS),
        },
    }


def _names_of(app, details: Mapping[str, Any]) -> dict[int, str]:
    """The Mac's own names for the pictures the request carries.

    A name comes from the library record of the asset, or from nowhere:
    the name the client sent is never used.
    """

    names: dict[int, str] = {}
    for reference in details.get("references") or []:
        number = reference.get("n")
        if not isinstance(number, int):
            continue
        asset_id = str(reference.get("asset_id") or "").strip()
        if asset_id:
            asset = app.state.assets.metadata(asset_id)
            if asset is not None and asset.display_name:
                names[number] = asset.display_name
    return names


def _private_picture(app, reference: Mapping[str, Any]) -> bool:
    """Whether this reference comes from a Private picture."""

    asset_id = str(reference.get("asset_id") or "").strip()
    if asset_id:
        asset = app.state.assets.metadata(asset_id)
        return asset is not None and not _asset_allowed(app, asset)
    job = app.state.jobs.get(str(reference.get("job_id") or "").strip())
    return job is not None and job.hidden_private


def _picture_of(
    app, reference: Mapping[str, Any], *, include_private: bool = False
) -> tuple[Path | None, str]:
    """Where the bytes of one referenced picture are, and why not if they
    are not there.

    Private pictures go only when the operator chooses Send.
    """

    asset_id = str(reference.get("asset_id") or "").strip()
    if asset_id:
        asset = app.state.assets.metadata(asset_id)
        if asset is None:
            return None, "it is not available any more"
        if not include_private and not _asset_allowed(app, asset):
            return None, "it is private to this Mac"
        path = app.state.assets.resolve_read_path(asset)
        if not path.is_file():
            return None, "its file could not be found"
        return path, ""

    job_id = str(reference.get("job_id") or "").strip()
    if not job_id:
        return None, "it was not found"
    job = app.state.jobs.get(job_id)
    if job is None:
        return None, "it was not found"
    # The operator's Private tag is hidden_private; ``privacy`` is the same
    # value on every job and says nothing.
    if job.hidden_private and not include_private:
        return None, "it is private to this Mac"
    artifacts = app.state.artifacts.list_for_job(job_id)
    if not artifacts:
        return None, "it has no picture"
    artifact_id = str(reference.get("artifact_id") or "").strip()
    ordinal = reference.get("ordinal")
    artifact = None
    if artifact_id:
        artifact = next((item for item in artifacts if item.artifact_id == artifact_id), None)
    elif isinstance(ordinal, int) and 0 <= ordinal < len(artifacts):
        artifact = artifacts[ordinal]
    else:
        artifact = artifacts[0]
    if artifact is None:
        return None, "that output is not in the job any more"
    path = app.state.artifacts.resolve_read_path(artifact)
    if not path.is_file():
        return None, "its file could not be found"
    return path, ""


def _pictures_of(
    app, level: str, details: Mapping[str, Any], *, include_private: bool = False,
    skip_private: bool = False,
) -> tuple[list[bytes], list[str]]:
    """The pictures that go with the request, in the order of their numbers.

    Only the pictures level sends any. A picture that is not there is
    skipped and said so, so that the model does not talk about a picture
    it cannot see.
    """

    if level != "pictures":
        return [], []
    pictures: list[bytes] = []
    notes: list[str] = []
    total = 0
    references = sorted(
        details.get("references") or [],
        key=lambda reference: reference.get("n") or 0,
    )
    for reference in references:
        number = reference.get("n")
        if skip_private and _private_picture(app, reference):
            continue
        path, reason = _picture_of(app, reference, include_private=include_private)
        if path is None:
            notes.append("image {0} was not attached: {1}.".format(number, reason))
            continue
        try:
            data = path.read_bytes()
        except OSError:
            notes.append("image {0} was not attached: its file could not be read.".format(number))
            continue
        if not data:
            notes.append("image {0} was not attached: its file was empty.".format(number))
            continue
        small = downscale_jpeg(
            data,
            long_side=advisor.PICTURE_LONG_SIDE,
            quality=advisor.PICTURE_QUALITY,
        )
        if total + len(small) > advisor.MAX_IMAGE_BYTES:
            notes.append(
                "image {0} was not attached: the pictures were too big together.".format(
                    number
                )
            )
            continue
        total += len(small)
        pictures.append(small)
    return pictures, notes


@router.post("/api/advise", response_model=AdviseResponse)
async def advise(payload: AdviseRequest, request: Request) -> AdviseResponse:
    """Ask the Advisor for better words."""

    preferences = read_preferences(request.app.state.db)
    settings = preferences.advisor
    if not settings.enabled:
        raise StudioMacError(
            "advisor_off", friendly_message("advisor_off"), status=409
        )
    # The provider the operator picked, and the key of that provider. The
    # key is the one already saved for that service: the same one the
    # picture service of that provider uses. A model the operator has
    # hidden is not used: the first model that is still shown takes its
    # place.
    visible = provider_models.visible_chat_map(
        provider_models.service_models_map(preferences)
    )
    chat = custom_chat.chat_of(preferences)
    enabled_services = _enabled_services(request)
    chosen, model = advisor.effective_choice(
        settings.provider,
        settings.model,
        visible,
        chat,
        enabled_services,
        _allowed_services(request),
    )
    if not advisor.usable(chosen) or not model:
        raise StudioMacError(
            "advisor_not_configured",
            advisor.not_configured_message(chosen),
            status=503,
        )
    lock = _lock(request)
    if lock.locked():
        raise StudioMacError(
            "advisor_busy", friendly_message("advisor_busy"), status=409
        )
    app = request.app
    level = advisor.level_of(payload.level, settings.level)
    details = advisor.strip_details(
        level,
        payload.details.model_dump() if payload.details is not None else {},
    )
    if level == "pictures" and not payload.include_private and not payload.skip_private:
        private_count = sum(
            _private_picture(app, reference) for reference in details.get("references") or []
        )
        if private_count:
            return AdviseResponse(private_pictures=private_count)
    details = advisor.with_names(details, _names_of(app, details))
    pictures, notes = _pictures_of(
        app, level, details, include_private=payload.include_private,
        skip_private=payload.skip_private,
    )
    view = advisor.build_view(
        level=level,
        details=details,
        context=payload.context,
        notes=notes,
        images=pictures,
    )
    async with lock:
        answer = await advisor.suggest(
            client=app.state.client,
            provider=chosen,
            model=model,
            mode=payload.mode,
            style=settings.style,
            max_words=settings.max_words,
            extra_guidance=settings.extra_guidance,
            prompt=payload.prompt,
            level=level,
            view=view,
            custom={**_custom_of(settings), **read_prompt_overrides(request.app.state.db)},
        )
    return AdviseResponse(**answer)


class CustomModelsRequest(BaseModel):
    """The address the operator gave, when it is not saved yet."""

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(default="", max_length=400)


class CustomModelPublic(BaseModel):
    """One model of the custom service."""

    id: str
    label: str


class CustomModelsPublic(BaseModel):
    """The models the custom service published."""

    base_url: str = ""
    models: list[CustomModelPublic] = []


def _keep_custom_chat(conn, chat: custom_chat.CustomChat) -> None:
    """The custom service, kept as it stands now."""

    save_custom_chat(
        conn,
        CustomChatPreferences(
            base_url=chat.base_url,
            models_cached=list(chat.models),
        ),
    )


@router.post("/api/advisor/custom/models", response_model=CustomModelsPublic)
async def custom_models(
    request: Request, payload: CustomModelsRequest | None = None
) -> CustomModelsPublic:
    """The models of the custom service, read from the service itself.

    The address may be in the request: the operator may have typed it
    just now. It is kept, and the models that were found are kept with
    it, so that the screen may show them as chips.

    The key of the service is never in the answer: it goes out as a
    bearer token, and only that.
    """

    # A custom service is never part of an edition: refuse before the
    # address is kept, the key is read or the service is asked.
    editions.guard_service(request.app, None)

    conn = request.app.state.db
    chat = custom_chat.chat_of(read_preferences(conn))
    wanted = str((payload.base_url if payload is not None else "") or "").strip()
    if wanted:
        try:
            wanted = custom_chat.clean_base_url(wanted)
        except ValueError as exc:
            raise StudioMacError("invalid_request", str(exc), status=422) from exc
        if not wanted:
            raise StudioMacError(
                "invalid_request", "That is not an address.", status=422
            )
        chat = custom_chat.CustomChat(
            base_url=wanted,
            # Models belong to the address that published them. A new
            # address starts empty, even when it is slow or broken.
            models=chat.models if wanted == chat.base_url else (),
        )
    if not chat.base_url:
        raise StudioMacError(
            "invalid_request",
            "The custom service has no address yet.",
            status=422,
        )
    # The address is kept even when the service does not answer: it is
    # the address the operator meant.
    _keep_custom_chat(conn, chat)
    key = advisor.api_key(advisor.CUSTOM_PROVIDER_ID)
    models = await custom_chat.fetch_models(
        request.app.state.client, chat.base_url, key
    )
    chat = custom_chat.CustomChat(base_url=chat.base_url, models=tuple(models))
    _keep_custom_chat(conn, chat)
    return CustomModelsPublic(
        base_url=chat.base_url,
        models=[
            CustomModelPublic(id=item, label=item) for item in chat.models
        ],
    )
