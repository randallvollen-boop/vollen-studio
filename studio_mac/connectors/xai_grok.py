"""The Grok Imagine service: pictures, off unless the operator turns it on.

The provider's picture schema was NOT established by the inspected
repository: there is no Grok Imagine picture implementation there to
reuse. The functions below are therefore an ASSUMED schema, and they are
the only places in this package that understand this provider's HTTP.
Replace them after the provider's current official API documentation has
been checked.

The clips of this provider are not here any more: they are described by
the manifest ``providers/manifests/xai.json`` and are run by the
declarative connector, which checks every address it reaches and keeps
the key in one header.

The service stays off until it has BOTH a key and an explicit switch. The
key comes from one environment variable only, and it never travels in a log
line or in an error message.

There are two ways of asking for a picture, and both are JSON bodies:

* from words alone: a body to ``/images/generations``, carrying the shape
  of the picture as ``aspect_ratio``;
* with reference pictures: a body to ``/images/edits``, carrying the
  pictures as data addresses.

The provider may answer with the picture itself, or with an address it put
the picture at. The address is only followed when the picture itself did
not come, and only over https.

Every call this connector makes goes through ``studio_mac.safe_http``:
the name is resolved again for every request, every answer is looked at,
and the connection is pinned to the address that was checked.

The pictures leave this Mac, so this connector is in the off-box class:
the runner asks the operator before anything is sent.
"""

from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from studio_mac.config import Settings
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
    provider_error,
)
from studio_mac.connectors.images import as_png
from studio_mac.errors import StudioMacError, friendly_message, sanitize_exception
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInputRole,
    JobState,
    JobSubmitRequest,
    MediaType,
    Operation,
    PrivacyClass,
)
from studio_mac.registry import (
    CapabilitySpec,
    ConnectorSpec,
    CostFormula,
    DownloadPolicy,
    EngineSpec,
    ModelSpec,
    ModerationInfo,
)
from studio_mac.safe_http import UnsafeTarget, pinned_send, pinned_stream
from studio_mac.sizes import PROVEN_ALL, table_sizes
from studio_mac.video_costs import IMAGE_FIXED_TICKS

LOGGER = get_logger("studio_mac.connectors.xai_grok")

#: The one environment variable the key may come from.
API_KEY_ENV = "XAI_API_KEY"

#: The reason a Mac without a key or without the switch gives.
DISABLED_REASON = "Disabled or key missing"

#: The most reference pictures one edit may carry. It is the limit of the
#: studio itself.
MAX_REFERENCES = 3

#: The most a picture at an address may weigh. It is the same cap every
#: other picture of this studio is bound by.
MAX_PICTURE_BYTES = 20 * 1024 * 1024

#: The shapes the provider takes, and the ratio of each one.
ASPECT_RATIOS: tuple[tuple[str, float], ...] = (
    ("1:1", 1.0),
    ("3:4", 3.0 / 4.0),
    ("4:3", 4.0 / 3.0),
    ("9:16", 9.0 / 16.0),
    ("16:9", 16.0 / 9.0),
)


class XaiGrokConnector:
    """The Grok Imagine service: pictures.

    The clips of this provider are run by the declarative connector,
    which reads them out of the manifest of this provider.
    """

    #: Where the service lives. The picture routes hang under it.
    BASE_URL = "https://api.x.ai/v1"

    #: The model that draws.
    MODEL = "grok-imagine-image-2.0"

    #: The route that draws from words.
    GENERATIONS_PATH = "/images/generations"

    #: The route that draws with reference pictures.
    EDITS_PATH = "/images/edits"

    def __init__(
        self,
        *,
        settings: Settings,
        client: httpx.AsyncClient,
        api_key: SecretStr | str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_s: float | None = None,
        enabled: bool = False,
        preferences_provider: Callable[[], Any] | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._api_key = api_key
        self._enabled = bool(enabled)
        self._base = (base_url or self.BASE_URL).strip().rstrip("/")
        self._model = (model or self.MODEL).strip()
        self._timeout_s = float(timeout_s) if timeout_s else 1800.0
        self._pictures: dict[str, tuple[str, str]] = {}
        # The operator's own settings: the money a clip may cost.
        self._preferences_provider = preferences_provider
        self._spec = _grok_spec(
            self._configured(), bool(self._key()), self._timeout_s
        )

    # -- the public state ---------------------------------------------------

    @property
    def spec(self) -> ConnectorSpec:
        return self._spec


    def use_enabled(self, on: bool) -> None:
        """Take the Enabled switch Settings just saved, at once: a service
        switched on after the start becomes usable without a restart."""

        self._enabled = bool(on)
        self.use_key(self._key() or None)

    def use_key(self, key: str | None) -> None:
        """Take the key Settings just saved, or forget it, at once."""

        self._api_key = SecretStr(key) if key else None
        self._spec = _grok_spec(
            self._configured(), bool(self._key()), self._timeout_s
        )

    def _key(self) -> str:
        """The key, from the injected settings or the one environment variable."""

        injected = self._api_key
        if isinstance(injected, SecretStr):
            return str(injected.get_secret_value() or "").strip()
        if isinstance(injected, str):
            return injected.strip()
        return (os.environ.get(API_KEY_ENV) or "").strip()

    def _configured(self) -> bool:
        """Whether the service may be used: a key AND an explicit switch."""

        return bool(self._enabled) and bool(self._key())

    # -- the submit ---------------------------------------------------------

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """Ask the provider for a picture.

        The clips of this provider are asked for by the declarative
        connector, which reads them out of the manifest.
        """

        return await self._submit_picture(context)

    async def _submit_picture(self, context: SubmitContext) -> SubmitResult:
        """Ask the provider for a picture."""

        self._require_configured()
        key = self._key()
        references = _paths_for_roles(
            context,
            {JobInputRole.REFERENCE_IMAGE, JobInputRole.REFERENCE_IMAGES},
        )
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        }
        try:
            if references:
                response = await pinned_send(
                    self._client,
                    "POST",
                    f"{self._base}{self.EDITS_PATH}",
                    json_body=_build_assumed_grok_edit_request(
                        context.request, self._model, references
                    ),
                    headers=headers,
                    timeout_s=self._timeout_s,
                )
            else:
                response = await pinned_send(
                    self._client,
                    "POST",
                    f"{self._base}{self.GENERATIONS_PATH}",
                    json_body=_build_assumed_grok_request(context.request, self._model),
                    headers=headers,
                    timeout_s=self._timeout_s,
                )
        except UnsafeTarget as exc:
            LOGGER.error("grok image call refused: reason=%s", exc.kind)
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except httpx.TimeoutException as exc:
            LOGGER.error("grok image call timed out: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error("grok image call failed: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        document = _document_of(response)
        if response.status_code >= 400:
            LOGGER.error(
                "grok image call refused: status=%s", response.status_code
            )
            raise provider_error(response.status_code, document)
        if document is None:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        try:
            kind, value = _parse_assumed_grok_response(document)
        except ValueError as exc:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            ) from exc
        if not value:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        self._pictures[context.job_id] = (kind, value)
        return SubmitResult(external_id=context.job_id)

    # -- the poll -----------------------------------------------------------

    async def poll(self, external_id: str) -> PollResult:
        """Ask how it is going, or say that the picture is already here."""

        if not self._pictures.get(external_id):
            return PollResult(
                state=JobState.FAILED,
                error_code="internal_error",
                error_message=friendly_message("internal_error"),
            )
        return PollResult(state=JobState.COMPLETED, result={"picture": True})

    # -- the fetch ----------------------------------------------------------

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """What the provider sent, written into the job's own folder."""

        kind, value = self._pictures.pop(external_id, ("", ""))
        if not value:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        if kind == "url":
            data = await self._download(value)
        else:
            try:
                data = base64.b64decode(value, validate=False)
            except (binascii.Error, ValueError) as exc:
                raise StudioMacError(
                    "provider_schema_error",
                    friendly_message("provider_schema_error"),
                    status=422,
                ) from exc
        if not data:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        data, mime_type = as_png(data)
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / ".incoming-0.png"
        path.write_bytes(data)
        return FetchResult(
            files=(path,), mime_types=(mime_type,), result=dict(result or {})
        )

    # -- the cancel ---------------------------------------------------------

    async def cancel(self, external_id: str) -> None:
        """Nothing runs at the provider: there is nothing to cancel."""

        self._pictures.pop(external_id, None)

    def _require_configured(self) -> None:
        """Refuse a call to a service this Mac has not turned on."""

        if not self._configured():
            raise StudioMacError(
                "connector_not_configured",
                friendly_message("connector_not_configured"),
                status=409,
            )

    # -- the picture at an address ------------------------------------------

    async def _download(self, address: str) -> bytes:
        """The picture at an address the provider gave.

        Only https is followed, and only up to the cap every other picture
        of this studio is bound by. The address is resolved again and
        every answer is looked at: a picture may not come from an
        address inside this network.
        """

        parts = urlsplit(address)
        if parts.scheme != "https" or not parts.hostname:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        body = bytearray()
        try:
            async with pinned_stream(
                self._client, "GET", address, timeout_s=self._timeout_s
            ) as response:
                if response.status_code != 200:
                    raise StudioMacError(
                        "connector_bad_response",
                        friendly_message("connector_bad_response"),
                        status=502,
                    )
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_PICTURE_BYTES:
                        raise StudioMacError(
                            "payload_too_large",
                            friendly_message("payload_too_large"),
                            status=413,
                        )
        except UnsafeTarget as exc:
            LOGGER.error("grok image download refused: reason=%s", exc.kind)
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except httpx.TimeoutException as exc:
            LOGGER.error("grok image download timed out: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error("grok image download failed: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        return bytes(body)


# -- the assumed schema ------------------------------------------------------


def _build_assumed_grok_request(
    request: JobSubmitRequest, model: str
) -> dict[str, Any]:
    """The body this connector sends when there is no reference picture."""

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    return {
        "model": model,
        "prompt": request.prompt,
        "n": 1,
        "response_format": "b64_json",
        "aspect_ratio": _aspect_ratio(request),
    }


def _build_assumed_grok_edit_request(
    request: JobSubmitRequest, model: str, references: list[Path]
) -> dict[str, Any]:
    """The body this connector sends when the job carries reference pictures."""

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    body: dict[str, Any] = {
        "model": model,
        "prompt": request.prompt,
        "n": 1,
        "response_format": "b64_json",
    }
    addresses = _reference_addresses(references)
    if len(addresses) == 1:
        body["image"] = {"url": addresses[0]}
    else:
        body["images"] = [{"url": address} for address in addresses]
    return body


def _parse_assumed_grok_response(data: Mapping[str, Any]) -> tuple[str, str]:
    """The picture out of the provider's answer: (kind, value).

    ``kind`` is ``b64`` when the provider sent the picture itself, and
    ``url`` when it sent an address it put the picture at.
    """

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    items = data.get("data")
    if not isinstance(items, list) or not items:
        raise ValueError("the provider answered without a picture")
    first = items[0]
    if not isinstance(first, Mapping):
        raise ValueError("the provider answered without a picture")
    picture = first.get("b64_json")
    if isinstance(picture, str) and picture.strip():
        return "b64", picture.strip()
    address = first.get("url")
    if isinstance(address, str) and address.strip():
        return "url", address.strip()
    raise ValueError("the provider answered without a picture")


def _aspect_ratio(request: JobSubmitRequest) -> str:
    """The shape of the picture the operator chose, in the provider's words.

    The provider takes a shape and not a size, so the nearest shape the
    size of the job is worth is the one that is sent.
    """

    if request.width is None or request.height is None:
        return "1:1"
    try:
        ratio = float(request.width) / float(request.height)
    except (TypeError, ValueError, ZeroDivisionError):
        return "1:1"
    if ratio <= 0:
        return "1:1"
    nearest = min(ASPECT_RATIOS, key=lambda item: abs(ratio - item[1]))
    return nearest[0]


# -- the helpers -------------------------------------------------------------


def _paths_for_roles(
    context: SubmitContext, roles: set[JobInputRole]
) -> list[Path]:
    """Staged inputs of the requested roles, in their declared order."""

    return [item.path for item in context.inputs if item.role in roles]


def _reference_addresses(references: list[Path]) -> list[str]:
    """The reference pictures as the data addresses the provider reads."""

    addresses: list[str] = []
    for path in references:
        try:
            data = path.read_bytes()
        except OSError as exc:
            LOGGER.error("reference read failed: %s", sanitize_exception(exc))
            raise StudioMacError(
                "artifact_not_found",
                friendly_message("artifact_not_found"),
                status=404,
            ) from exc
        picture, _mime_type = as_png(data)
        encoded = base64.b64encode(picture).decode("ascii")
        addresses.append(f"data:image/png;base64,{encoded}")
    return addresses


def _document_of(response: httpx.Response) -> Mapping[str, Any] | None:
    """The provider's answer, when it is a document at all.

    The document is only read to tell a refusal from another answer. Its
    words are never answered to anybody: a provider may repeat the prompt
    in the body of a refusal.
    """

    try:
        document = response.json()
    except ValueError:
        return None
    return document if isinstance(document, Mapping) else None


def _grok_spec(
    configured: bool, key_present: bool, timeout_s: float
) -> ConnectorSpec:
    """The public state of the service: pictures.

    The clips of this provider are published by the declarative
    connector, which reads them out of the manifest. Both children are
    held together by the operation router, and the registry sees one
    connector under the name ``xai_grok``.
    """

    # The service takes a shape and not a size, so every size of the
    # table is one it can draw. The table is published because the runner
    # refuses a size that the engine of the job does not publish.
    table = table_sizes(PROVEN_ALL)
    image_engine = EngineSpec(
        id="default",
        label="Default",
        capabilities=frozenset({"t2i", "edit"}),
        sizes=table,
        size_table=table,
        min_refs=0,
        max_refs=MAX_REFERENCES,
    )
    image_model = ModelSpec(
        id=XaiGrokConnector.MODEL,
        engine_id="default",
        aspect_ratios=tuple(item[0] for item in ASPECT_RATIOS),
    )
    moderation = ModerationInfo(
        provider_may_refuse=True,
        note="Provider refusals are reported as connector_declined.",
    )
    return ConnectorSpec(
        id="xai_grok",
        label="Grok Imagine (xAI)",
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=(
            CapabilitySpec(
                id="t2i",
                media_type=MediaType.IMAGE,
                min_refs=0,
                max_refs=0,
                engines=(image_engine,),
                operation=Operation.T2I,
                models=(image_model,),
                cost_formula=CostFormula(
                    fixed_ticks_by_model={XaiGrokConnector.MODEL: IMAGE_FIXED_TICKS}
                ),
                download_policy=DownloadPolicy(
                    allowed_hosts=frozenset(), max_bytes=MAX_PICTURE_BYTES
                ),
                moderation=moderation,
            ),
            CapabilitySpec(
                id="edit",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=MAX_REFERENCES,
                engines=(image_engine,),
                operation=Operation.EDIT,
                required_roles=frozenset({JobInputRole.REFERENCE_IMAGE}),
                optional_roles=frozenset({JobInputRole.REFERENCE_IMAGES}),
                max_reference_images=MAX_REFERENCES,
                models=(image_model,),
                cost_formula=CostFormula(
                    fixed_ticks_by_model={XaiGrokConnector.MODEL: IMAGE_FIXED_TICKS}
                ),
                download_policy=DownloadPolicy(
                    allowed_hosts=frozenset(), max_bytes=MAX_PICTURE_BYTES
                ),
                moderation=moderation,
            ),
        ),
        configured=configured,
        enabled=configured,
        key_present=key_present,
        concurrency=1,
        poll_timeout_s=timeout_s,
        cost_hint="$0.04 per picture",
        latency_hint=None,
        health=ConnectorState.ACTIVE if configured else ConnectorState.NOT_SET_UP,
        health_reason=None if configured else DISABLED_REASON,
    )
