"""The custom providers of this Mac: what they are, and whether they answer.

A custom provider is described by a document that the operator wrote in
Settings. The document is held to strict rules: HTTPS for public services,
plain HTTP only for verified private-network targets, no user name in an
address, a closed placeholder list, exact result hosts, and one key header.

The key of a custom provider is never in the document and never in an
answer of this API: it lives in the keystore, under a name that is
derived from the name of the provider.

* GET    /api/settings/providers
* POST   /api/settings/providers
* PUT    /api/settings/providers/{provider_id}
* DELETE /api/settings/providers/{provider_id}
* POST   /api/settings/providers/test

A change is applied when the Mac starts again: the registry and the
runner are never swapped while the product runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, ValidationError

from studio_mac import editions
from studio_mac import keys, keystore
from studio_mac.errors import StudioMacError
from studio_mac.logging_setup import get_logger
from studio_mac.providers import (
    BUILTIN_PROVIDER_IDS,
    ProviderDefinitionError,
    custom_provider_path,
    definition_category,
    delete_custom_definition,
    load_custom_definitions,
    load_shipped_definitions,
    save_custom_definition,
)
from studio_mac.providers.schema import ProviderDefinition
from studio_mac.safe_http import UnsafeTarget, pinned_send

router = APIRouter()
LOGGER = get_logger("studio_mac.api.providers")

#: How long the test of an address may take.
PROBE_TIMEOUT_S = 15.0

#: The place of the trouble, and what is said about it.
_FIELD_MESSAGES: dict[str, str] = {
    "base_url": "Use https, or enable private networking for a private http address; user names are not allowed.",
    "id": "The name may only use small letters, digits and underscores.",
    "key_account": "The key account is derived from the name of the provider.",
    "auth_header": "That header may not carry the key.",
    "auth_prefix": "The prefix of the key may not hold a line break.",
    "static_headers": "Only Accept and Content-Type may be set by hand.",
    "operations": "The operations of the provider are not right.",
    "poll": "The way the provider is asked about a job is not right.",
    "request_template": "The request template is not right.",
    "result_selectors": "The result selectors are not right.",
    "download_policy": "The download policy is not right.",
    "download_url_selector": "The address of the result is not right.",
    "cost_model": "The cost model is not right.",
    "timeout_s": "The timeout must be between 1 and 1800 seconds.",
    "poll_interval_s": "The poll interval must be at least half a second.",
    "models": "The models of the provider are not right.",
    "inputs": "The inputs of the operation are not right.",
}


class ProviderPublic(BaseModel):
    """One custom provider, as the browser reads it."""

    model_config = ConfigDict(extra="forbid")

    #: The definition of the provider, as the operator wrote it.
    definition: dict[str, Any]
    #: The name of the keystore account the key lives under.
    key_account: str = ""
    #: Whether a key is there. The key itself is never published.
    key_present: bool = False
    #: Whether the Mac must start again before the change is in force.
    restart_required: bool = True


class ProviderListPublic(BaseModel):
    """The custom providers of this Mac."""

    model_config = ConfigDict(extra="forbid")

    providers: list[ProviderPublic] = []
    restart_required: bool = True


class ProbePublic(BaseModel):
    """What the test of an address found."""

    model_config = ConfigDict(extra="forbid")

    ok: bool = False
    status: int | None = None
    message: str = ""


class ProviderRemovedPublic(BaseModel):
    """One custom provider that was taken away."""

    model_config = ConfigDict(extra="forbid")

    id: str
    restart_required: bool = True


def _refuse(message: str, status: int = 422) -> StudioMacError:
    """A plain sentence for the operator."""

    return StudioMacError("invalid_request", message, status=status)


def _short_message(exc: ValidationError) -> str:
    """One short sentence about a definition that may not be used.

    The place of the trouble is named and the kind of it is said; the
    value that was refused is not, because a template may hold the
    words of a prompt.
    """

    category = definition_category(exc)
    place = category.split(":", 1)[0].strip()
    said = _FIELD_MESSAGES.get(place)
    if said:
        return said
    if ": " in category:
        detail = category.split(": ", 1)[1].strip()
        if detail:
            return detail[0].upper() + detail[1:] + "."
    return "That provider definition is not valid."


def checked_definition(payload: Any) -> ProviderDefinition:
    """The definition of a request, checked.

    The key account is derived from the name of the provider, and the
    document itself is held to the schema of a provider. A document that
    is not right is refused with one plain sentence.
    """

    if not isinstance(payload, dict):
        raise _refuse("A provider definition must be a document.")
    document = dict(payload)
    try:
        account = keystore.custom_provider_account(str(document.get("id") or ""))
    except ValueError as exc:
        raise _refuse("That is not a name of a provider.") from exc
    supplied_account = document.get("key_account")
    if supplied_account not in (None, "", account):
        raise _refuse("The key account is derived from the name of the provider.")
    document["key_account"] = account
    try:
        return ProviderDefinition.model_validate(document)
    except ValidationError as exc:
        raise _refuse(_short_message(exc)) from exc


def _with_derived_account(definition: ProviderDefinition) -> ProviderDefinition:
    """The definition with the key account it may have.

    The account is derived from the name of the provider: a client may
    not choose where the key of its own provider is kept.
    """

    try:
        account = keystore.custom_provider_account(definition.id)
    except ValueError as exc:
        raise _refuse("That is not a name of a provider.") from exc
    if definition.key_account == account:
        return definition
    return definition.model_copy(update={"key_account": account})


def _not_shadowing(definition: ProviderDefinition) -> None:
    """A custom provider may not take the name of another one."""

    if definition.id in BUILTIN_PROVIDER_IDS:
        raise _refuse(
            "That name belongs to a service of this studio. Choose another one."
        )
    for shipped in load_shipped_definitions():
        if shipped.id == definition.id:
            raise _refuse(
                "That name belongs to a provider that came with this studio. "
                "Choose another one."
            )


def checked_new_name(definition: ProviderDefinition, data_root: Path) -> None:
    """The name of a new provider: it may not take the name of another.

    A service of this studio, a provider that came with the studio and a
    provider that is already on this Mac all keep their names. A draft
    that clashes with one of them is refused here, before the operator
    ever sees it.
    """

    _not_shadowing(definition)
    if custom_provider_path(data_root, definition.id).exists():
        raise StudioMacError(
            "duplicate_name",
            "A provider with that name is already on this Mac.",
            status=409,
        )


def _public(definition: ProviderDefinition, data_root) -> ProviderPublic:
    """One provider, as the browser reads it."""

    account = definition.key_account
    status = keys.read_statuses(data_root).get(definition.id, {})
    return ProviderPublic(
        definition=definition.to_document(),
        key_account=account,
        key_present=bool(status.get("present")),
        restart_required=True,
    )


@router.get("/api/settings/providers")
async def list_providers(request: Request) -> ProviderListPublic:
    """The custom providers of this Mac."""

    data_root = request.app.state.settings.data_root
    try:
        found = load_custom_definitions(data_root)
    except ProviderDefinitionError as exc:
        LOGGER.error("a custom provider may not be read: %s", exc.message)
        raise _refuse(
            "A provider of this Mac is not right and may not be used."
        ) from exc
    return ProviderListPublic(
        providers=[_public(definition, data_root) for definition in found],
        restart_required=True,
    )


@router.post("/api/settings/providers", status_code=201)
async def create_provider(payload: dict[str, Any], request: Request) -> ProviderPublic:
    """Write one custom provider down."""

    editions.guard_service(request.app, None)

    data_root = request.app.state.settings.data_root
    definition = _with_derived_account(checked_definition(payload))
    _not_shadowing(definition)
    path = custom_provider_path(data_root, definition.id)
    if path.exists():
        raise StudioMacError(
            "duplicate_name",
            "A provider with that name is already on this Mac.",
            status=409,
        )
    save_custom_definition(data_root, definition)
    return _public(definition, data_root)


@router.put("/api/settings/providers/{provider_id}")
async def replace_provider(
    provider_id: str, payload: dict[str, Any], request: Request
) -> ProviderPublic:
    """Write one custom provider down again, with a new definition."""

    editions.guard_service(request.app, None)

    data_root = request.app.state.settings.data_root
    definition = _with_derived_account(checked_definition(payload))
    if definition.id != provider_id:
        raise _refuse("The name of the provider and the name in the document differ.")
    _not_shadowing(definition)
    path = custom_provider_path(data_root, provider_id)
    if not path.exists():
        raise StudioMacError(
            "not_found", "That provider is not on this Mac.", status=404
        )
    save_custom_definition(data_root, definition)
    return _public(definition, data_root)


@router.delete("/api/settings/providers/{provider_id}")
async def remove_provider(provider_id: str, request: Request) -> ProviderRemovedPublic:
    """Take one custom provider away.

    The key goes first: a definition without its key would leave a key
    behind that nobody may reach again.
    """

    editions.guard_service(request.app, None)

    data_root = request.app.state.settings.data_root
    try:
        path = custom_provider_path(data_root, provider_id)
        account = keystore.custom_provider_account(provider_id)
    except (ProviderDefinitionError, ValueError) as exc:
        raise _refuse("That is not a name of a provider.") from exc
    if not path.exists():
        raise StudioMacError(
            "not_found", "That provider is not on this Mac.", status=404
        )
    try:
        code = await keystore.delete_key(account)
    except keystore.KeystoreError as exc:
        LOGGER.warning(
            "the key of a custom provider could not be removed: provider=%s error=%s",
            provider_id,
            type(exc).__name__,
        )
        raise StudioMacError(
            "internal_error",
            "The key of that provider could not be taken away. Try again.",
            status=502,
        ) from exc
    if code not in (0, keystore.NOT_FOUND):
        LOGGER.warning(
            "the key of a custom provider could not be removed: provider=%s code=%s",
            provider_id,
            code,
        )
        raise StudioMacError(
            "internal_error",
            "The key of that provider could not be taken away. Try again.",
            status=502,
        )
    delete_custom_definition(data_root, provider_id)
    keys.record_status(data_root, provider_id, present=False)
    return ProviderRemovedPublic(id=provider_id, restart_required=True)


@router.post("/api/settings/providers/test")
async def test_provider(payload: dict[str, Any], request: Request) -> ProbePublic:
    """Try one address, without making a job and without paying for one.

    Only the address of the provider is asked for: no media is asked
    for, and nothing is sent but the address itself.
    """

    editions.guard_service(request.app, None)

    definition = checked_definition(payload)
    url = definition.base_url.rstrip("/") + "/"
    client: httpx.AsyncClient = request.app.state.client
    try:
        response = await pinned_send(
            client,
            "GET",
            url,
            headers={"Accept": "application/json"},
            timeout_s=PROBE_TIMEOUT_S,
            allow_private=definition.allow_private_network,
        )
    except UnsafeTarget as exc:
        LOGGER.warning(
            "the address of a provider was refused: reason=%s", exc.kind
        )
        return ProbePublic(
            ok=False,
            status=None,
            message="That address may not be reached from this Mac.",
        )
    except httpx.TimeoutException:
        return ProbePublic(
            ok=False,
            status=None,
            message="That address did not answer in time.",
        )
    except httpx.HTTPError as exc:
        LOGGER.warning("the address of a provider could not be reached: %s", type(exc).__name__)
        return ProbePublic(
            ok=False,
            status=None,
            message="That address could not be reached.",
        )
    status = int(response.status_code)
    if 300 <= status < 400:
        return ProbePublic(
            ok=False,
            status=status,
            message="That address answers with a redirect, which is not followed.",
        )
    return ProbePublic(
        ok=True,
        status=status,
        message="That address answered.",
    )
