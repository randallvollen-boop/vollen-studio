"""Set and remove the API key of a service, from Settings.

On a Mac the key goes straight into the macOS keychain (service
``opennanoclaw``, the same place the start script reads it from) and is
never stored, logged or sent back. It reaches the ``security`` tool on
its standard input only, never on the command line, so it does not show
in the process list.

On Windows the same key goes into the Windows Credential Manager under
the same service name and the same account names, and it is read and
written with the ``keyring`` package.

The key of a **custom provider** lives there too, under the account
that is derived from the name of the provider. A custom provider is
not a service of this product: it is one the operator wrote, and its
definition holds no key at all.

Some services carry a key and have no connector of their own yet. They
are saved the same way, and the screen says that the studio cannot send
work to them yet. Two of them publish a free check: one small request
that only asks whether the key is good. The others say that they cannot
be checked, and no request is made.

* PUT    /api/settings/services/{service_id}/key   {"key": "..."}
* DELETE /api/settings/services/{service_id}/key
* POST   /api/settings/services/{service_id}/check

Both answer {"present": bool, "saved_at": str | None, "restart_required": bool}.
A save says restart is required when it also turned the service on for the
next start, or when the running service could not take the key at once.
The request guard (api/security.py) already requires this page's header and
origin on every /api/settings change; these routes add their own slow rate
limit on top.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from studio_mac import editions
from studio_mac import host, keys, key_services, keystore
from studio_mac.api.settings import live_runtime_fields, patch_runtime, running_values
from studio_mac.config import (
    EDITABLE_SERVICE_FIELDS_BY_SERVICE,
    RUNTIME_FIELDS_BY_SERVICE,
    read_runtime_values,
    runtime_env_path,
)
from studio_mac.errors import StudioMacError
from studio_mac.logging_setup import get_logger
from studio_mac.models import RuntimeServiceChange, RuntimeUpdate
from studio_mac.providers import ProviderDefinitionError, load_custom_definitions
from studio_mac.registry import COMFY_CONNECTOR_ID
from studio_mac.safe_http import pinned_send

router = APIRouter()
LOGGER = get_logger("service_keys")

#: The keychain service every key of this Mac lives under.
KEYCHAIN_SERVICE = keystore.SERVICE

#: The keychain account (and environment name) of each service's key.
ACCOUNTS = keystore.ACCOUNTS

#: What a key may look like: printable, no spaces, a sensible length.
KEY_PATTERN = re.compile(r"^[\x21-\x7e]{8,512}$")

#: The security tool, by absolute path.
SECURITY = keystore.SECURITY

#: How long a free key check may take.
CHECK_TIMEOUT_S = 20.0

#: The most of an answer a free key check may hold in memory. The
#: answer is never read: only its status is.
CHECK_ANSWER_BYTES = 64 * 1024

#: Key changes are rare: five in a burst, then one a minute.
_CAPACITY = 5.0
_REFILL_PER_S = 1.0 / 60.0


class KeyRequest(BaseModel):
    key: str = Field(min_length=8, max_length=512)
    model_config = ConfigDict(extra="forbid")


def _account(service_id: str, data_root: Path) -> str:
    """The account the key of that service lives under.

    A service of this product has an account of its own. A custom
    provider has the account that is derived from its name, and only
    while it is stored on this Mac.
    """

    account = ACCOUNTS.get(service_id)
    if account is not None:
        return account
    try:
        stored = load_custom_definitions(data_root)
    except ProviderDefinitionError:
        stored = ()
    if any(definition.id == service_id for definition in stored):
        return keystore.custom_provider_account(service_id)
    raise StudioMacError(
        "invalid_request",
        f"That service has no key on {host.device_phrase()}.",
        status=404,
    )


def _is_custom(service_id: str) -> bool:
    """Whether this service is a custom provider of this Mac."""

    return service_id not in ACCOUNTS


def _store_failure(service_id: str, code: int) -> StudioMacError:
    """The one answer for a keystore that did not take the key."""

    LOGGER.warning("key save failed: service=%s code=%s", service_id, code)
    if host.is_macos():
        return StudioMacError(
            "internal_error", "The keychain did not take the key. Try again.", status=502
        )
    return StudioMacError(
        "internal_error",
        "The credential store did not take the key. Try again.",
        status=502,
    )


def _take(request: Request) -> None:
    """A slow bucket for key changes, shared by both routes."""

    state = request.app.state
    bucket = getattr(state, "key_bucket", None)
    now = time.monotonic()
    if bucket is None:
        bucket = {"tokens": _CAPACITY, "at": now}
        state.key_bucket = bucket
    bucket["tokens"] = min(_CAPACITY, bucket["tokens"] + (now - bucket["at"]) * _REFILL_PER_S)
    bucket["at"] = now
    if bucket["tokens"] < 1.0:
        raise StudioMacError(
            "queue_full", "Too many key changes. Wait a minute, then try again.", status=429
        )
    bucket["tokens"] -= 1.0


async def _security(*arguments: str, stdin: bytes | None = None) -> int:
    """Run the security tool with a fixed argument list. Its output is
    dropped unread: it may echo prompts, never anything worth keeping."""

    return await keystore.run_security(*arguments, stdin=stdin)


def _answer(
    request: Request,
    service_id: str,
    *,
    applied: bool = False,
    restart_required: bool | None = None,
) -> dict:
    status = keys.read_statuses(request.app.state.settings.data_root).get(service_id, {})
    # A key-only service has no running connector and no switch. Failing
    # to apply its key therefore does not mean that a restart can do
    # anything useful: the studio is only keeping the key for later.
    if key_services.service(service_id) is not None:
        needs_restart = False
    else:
        needs_restart = _switch_restart_required(request, service_id) or not applied
    return {
        "present": bool(status.get("present")),
        "saved_at": status.get("saved_at"),
        "restart_required": (
            needs_restart
            if restart_required is None or key_services.service(service_id) is not None
            else restart_required
        ),
    }


def _use_now(request: Request, service_id: str, key: str | None) -> bool:
    """Hand the key to the running service, so no restart is needed."""

    registry = getattr(request.app.state, "registry", None)
    if registry is None:
        return False
    return registry.use_key(service_id, key)


def _switch_restart_required(request: Request, service_id: str) -> bool:
    """Whether this service's saved switch differs from the running one.

    A switch is taken in while this Mac runs: the registry gives it to
    the connector at once, so a service the operator turned on works
    without a restart. A service this Mac never built cannot be built
    while it runs: that one needs a restart.
    """

    enabled = RUNTIME_FIELDS_BY_SERVICE.get(service_id, {}).get("enabled")
    if enabled is None:
        return False
    if enabled.name in live_runtime_fields(request.app):
        return False
    settings = request.app.state.settings
    saved = read_runtime_values(runtime_env_path(settings.data_root))
    running = running_values(settings)
    return saved.get(enabled.name, "0") != running.get(enabled.name, "0")


async def _turn_on(request: Request, service_id: str) -> bool:
    """Turn on a keyed built-in service through the runtime settings path."""

    if _is_custom(service_id):
        return False
    if service_id == COMFY_CONNECTOR_ID:
        # The picture service is not switched on by a token: an operator
        # who asked for the cloud only keeps the cloud only.
        return False
    fields = RUNTIME_FIELDS_BY_SERVICE.get(service_id, {})
    enabled = fields.get("enabled")
    if enabled is None or "enabled" not in EDITABLE_SERVICE_FIELDS_BY_SERVICE.get(
        service_id, ()
    ):
        return False
    settings = request.app.state.settings
    values = read_runtime_values(runtime_env_path(settings.data_root))
    if values.get(enabled.name, "0") == "1":
        return _switch_restart_required(request, service_id)
    await patch_runtime(
        RuntimeUpdate(services={service_id: RuntimeServiceChange(enabled=True)}),
        request,
    )
    return _switch_restart_required(request, service_id)


async def read_keychain_secret(account: str) -> str | None:
    """The value the keychain holds for one account, or None.

    The value is used and forgotten: it is never logged, never written
    down and never sent back to the browser.
    """

    return await keystore.read_keychain_secret(account)


@router.put("/api/settings/services/{service_id}/key")
async def set_key(service_id: str, payload: KeyRequest, request: Request) -> dict:
    editions.guard_service(request.app, service_id)
    data_root = request.app.state.settings.data_root
    account = _account(service_id, data_root)
    _take(request)
    key = payload.key.strip()
    if not KEY_PATTERN.match(key):
        raise StudioMacError(
            "invalid_request",
            "That does not look like a key: 8 to 512 characters, no spaces.",
            status=400,
            field="key",
        )
    if host.is_macos():
        code = await keystore.write_key(
            account, key, security_runner=_security
        )
    else:
        # The Credential Manager takes the key directly: there is no
        # command line and no process list to leak into.
        try:
            code = await keystore.write_key(account, key)
        except keystore.KeystoreError as exc:
            LOGGER.warning(
                "key save failed: service=%s error=%s", service_id, type(exc).__name__
            )
            raise StudioMacError(
                "internal_error",
                "The credential store did not take the key. Try again.",
                status=502,
            ) from exc
    if code != 0:
        raise _store_failure(service_id, code)
    if not _is_custom(service_id):
        # The services that read the key at call time see it at once; the
        # rest pick it up at the next restart. The key of a custom
        # provider is never put in the environment: the Mac reads it out
        # of the keystore when it starts.
        os.environ[account] = key
    keys.record_status(
        data_root,
        service_id,
        present=True,
        saved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    switch_restart_required = await _turn_on(request, service_id)
    applied = _use_now(request, service_id, key)
    LOGGER.info("key saved: service=%s", service_id)
    return _answer(
        request,
        service_id,
        applied=applied,
        restart_required=switch_restart_required or not applied,
    )


@router.delete("/api/settings/services/{service_id}/key")
async def remove_key(service_id: str, request: Request) -> dict:
    editions.guard_service(request.app, service_id)
    data_root = request.app.state.settings.data_root
    account = _account(service_id, data_root)
    _take(request)
    if host.is_macos():
        code = await keystore.delete_key(account, security_runner=_security)
    else:
        try:
            code = await keystore.delete_key(account)
        except keystore.KeystoreError as exc:
            LOGGER.warning(
                "key removal failed: service=%s error=%s",
                service_id,
                type(exc).__name__,
            )
            raise StudioMacError(
                "internal_error",
                "The credential store did not remove the key. Try again.",
                status=502,
            ) from exc
    # 44 is "not found": the key is gone either way.
    if code not in (0, 44):
        LOGGER.warning("key removal failed: service=%s code=%s", service_id, code)
        raise StudioMacError(
            "internal_error", "The keychain did not remove the key. Try again.", status=502
        )
    os.environ.pop(account, None)
    keys.record_status(data_root, service_id, present=False)
    applied = _use_now(request, service_id, None)
    LOGGER.info("key removed: service=%s", service_id)
    return _answer(request, service_id, applied=applied)


@router.post("/api/settings/services/{service_id}/check")
async def check_key(service_id: str, request: Request) -> dict:
    editions.guard_service(request.app, service_id)
    """Ask the service, with one free request, whether its key works.

    ``checked`` is false when the service has no such request; the
    screen then falls back to its ordinary test. The answer carries
    words, never the key and never anything of the answer of the
    service.
    """

    _take(request)
    registry = getattr(request.app.state, "registry", None)
    connector = registry.connector(service_id) if registry is not None and registry.has(service_id) else None
    check = getattr(connector, "check_key", None)
    message = await check() if check is not None else None
    if message is not None:
        return {"checked": True, "message": message}
    # A service that carries a key and has no connector of its own may
    # still be asked, when it publishes a free check.
    placeholder = key_services.service(service_id)
    if placeholder is None:
        return {"checked": False, "message": ""}
    checked, words = await _check_placeholder(placeholder, request)
    return {"checked": checked, "message": words}


async def _check_placeholder(
    service: key_services.KeyService, request: Request
) -> tuple[bool, str]:
    """Ask a key-only service, with one free request, whether its key works.

    Only the services that publish a free check are asked. The others
    say so, and no request is made at all: a request that may cost
    money is never made to check a key.
    """

    if not service.check_url:
        return False, "No free check for this service."
    secret = await _secret_of(service, request)
    if not secret:
        return False, "No key is saved."
    client = getattr(request.app.state, "client", None)
    if client is None:
        return False, "Could not check the key right now. Try again."
    try:
        response = await pinned_send(
            client,
            "GET",
            service.check_url,
            headers={"Authorization": f"Bearer {secret}", "Accept": "application/json"},
            timeout_s=CHECK_TIMEOUT_S,
            max_response_bytes=CHECK_ANSWER_BYTES,
        )
    except Exception as exc:  # noqa: BLE001 - a check that fails says so
        LOGGER.warning(
            "key check failed: service=%s error=%s", service.id, type(exc).__name__
        )
        return False, "Could not reach the service to check. Try again."
    if response.status_code == 200:
        return True, "Key works."
    if response.status_code in (401, 403):
        return True, "The service refused this key."
    return False, "Could not check the key right now. Try again."


async def _secret_of(
    service: key_services.KeyService, request: Request
) -> str | None:
    """The key of that service, and nothing else.

    The key is taken from the environment when it is there, and from the
    keystore otherwise. It is used for one request and forgotten: it is
    never logged and never put in an answer.
    """

    value = str(os.environ.get(service.account) or "").strip()
    if value:
        return value
    try:
        value = await keystore.read_key(service.account)
    except keystore.KeystoreError:
        return None
    return value or None
