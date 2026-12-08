"""The Seedance video service: disabled unless the operator turns it on.

The provider's HTTP schema was NOT established by the inspected repository:
there is no Seedance implementation there to reuse. The two functions below
are therefore an ASSUMED schema, and they are the only two places in this
package that understand this provider's JSON. Replace them after the
provider's current official API documentation has been checked.

The service stays off until it has BOTH a key and an explicit switch. The
key comes from one environment variable only, and it never travels in a log
line or in an error message.
"""

from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path
from typing import Any, Mapping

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
from studio_mac.errors import StudioMacError, friendly_message, sanitize_exception
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobState,
    JobSubmitRequest,
    MediaType,
    PrivacyClass,
)
from studio_mac.registry import CapabilitySpec, ConnectorSpec, EngineSpec
from studio_mac.safe_http import UnsafeTarget, pinned_send

LOGGER = get_logger("studio_mac.connectors.seedance")

#: The one environment variable the key may come from.
API_KEY_ENV = "SEEDANCE_API_KEY"

#: The reason a Mac without a key or without the switch gives. It names
#: no service: the tile that says it is the tile of every video service.
DISABLED_REASON = "Video is off: it needs a key and its switch turned on (guide: Connectors and keys)."

#: A ten-second base64 clip may be much larger than an ordinary JSON answer,
#: but the provider still may not make this process buffer without a ceiling.
MAX_RESPONSE_BYTES = 280 * 1024 * 1024


class SeedanceConnector:
    """The Seedance video service."""

    #: Where the prompt goes.
    ENDPOINT = "https://api.seedance.ai/v1/videos"

    #: The model that draws.
    MODEL = "seedance-1.0-pro"

    def __init__(
        self,
        *,
        settings: Settings,
        client: httpx.AsyncClient,
        api_key: SecretStr | str | None = None,
        endpoint: str | None = None,
        model: str | None = None,
        timeout_s: float | None = None,
        enabled: bool = False,
    ) -> None:
        self._settings = settings
        self._client = client
        self._api_key = api_key
        self._enabled = bool(enabled)
        self._endpoint = (endpoint or self.ENDPOINT).strip()
        self._model = (model or self.MODEL).strip()
        self._timeout_s = float(timeout_s) if timeout_s else 1800.0
        self._clips: dict[str, str] = {}
        self._spec = _video_spec(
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
        self._spec = _video_spec(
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
        """Ask the provider for a clip."""

        self._require_configured()
        key = self._key()
        body = _build_assumed_seedance_request(context.request, self._model)
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
        try:
            response = await pinned_send(
                self._client,
                "POST",
                self._endpoint,
                json_body=body,
                headers=headers,
                timeout_s=self._timeout_s,
                max_response_bytes=MAX_RESPONSE_BYTES,
            )
        except UnsafeTarget as exc:
            LOGGER.error("seedance call refused: reason=%s", exc.kind)
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except httpx.TimeoutException as exc:
            LOGGER.error("seedance call timed out: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_timeout", friendly_message("connector_timeout"), status=504
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error("seedance call failed: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        try:
            document = response.json()
        except ValueError as exc:
            if response.status_code >= 400:
                raise provider_error(response.status_code, None) from exc
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            ) from exc
        if response.status_code >= 400:
            raise provider_error(
                response.status_code, document if isinstance(document, Mapping) else None
            )
        if not isinstance(document, Mapping):
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        try:
            clip = _parse_assumed_seedance_response(document)
        except ValueError as exc:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            ) from exc
        if not clip:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        self._clips[context.job_id] = clip
        return SubmitResult(external_id=context.job_id)

    # -- the poll -----------------------------------------------------------

    async def poll(self, external_id: str) -> PollResult:
        """The provider answered in one go: the clip is already here."""

        if not self._clips.get(external_id):
            return PollResult(
                state=JobState.FAILED,
                error_code="internal_error",
                error_message=friendly_message("internal_error"),
            )
        return PollResult(state=JobState.COMPLETED, result={"clip": True})

    # -- the fetch ----------------------------------------------------------

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """The clip the provider sent, written into the job's own folder."""

        clip = self._clips.pop(external_id, "")
        if not clip:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        try:
            data = base64.b64decode(clip, validate=False)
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
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / ".incoming-0.mp4"
        path.write_bytes(data)
        return FetchResult(
            files=(path,), mime_types=("video/mp4",), result=dict(result or {})
        )

    # -- the cancel ---------------------------------------------------------

    async def cancel(self, external_id: str) -> None:
        """Nothing runs at the provider: there is nothing to cancel."""

        self._clips.pop(external_id, None)

    def _require_configured(self) -> None:
        """Refuse a call to a service this Mac has not turned on."""

        if not self._configured():
            raise StudioMacError(
                "connector_not_configured",
                friendly_message("connector_not_configured"),
                status=409,
            )


def _build_assumed_seedance_request(
    request: JobSubmitRequest, model: str
) -> dict[str, Any]:
    """The body this connector sends to the video provider."""

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    body: dict[str, Any] = {
        "model": model,
        "prompt": request.prompt,
        "response_format": "b64_json",
    }
    if request.width is not None and request.height is not None:
        body["resolution"] = f"{int(request.width)}x{int(request.height)}"
    return body


def _parse_assumed_seedance_response(data: Mapping[str, Any]) -> str:
    """The clip out of the provider's answer."""

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    items = data.get("data")
    if not isinstance(items, list) or not items:
        raise ValueError("the provider answered without a clip")
    first = items[0]
    if not isinstance(first, Mapping):
        raise ValueError("the provider answered without a clip")
    clip = first.get("b64_json")
    if not isinstance(clip, str) or not clip.strip():
        raise ValueError("the provider answered without a clip")
    return clip.strip()


def _video_spec(
    configured: bool, key_present: bool, timeout_s: float
) -> ConnectorSpec:
    """The public state of the video service."""

    return ConnectorSpec(
        id="seedance",
        label="Seedance video",
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=(
            CapabilitySpec(
                id="video_generation",
                media_type=MediaType.VIDEO,
                min_refs=0,
                max_refs=0,
                engines=(
                    EngineSpec(
                        id="default",
                        label="Default",
                        capabilities=frozenset({"video_generation"}),
                        sizes=(),
                        min_refs=0,
                        max_refs=0,
                    ),
                ),
            ),
        ),
        configured=configured,
        enabled=configured,
        key_present=key_present,
        concurrency=1,
        poll_timeout_s=timeout_s,
        cost_hint="Paid provider",
        latency_hint=None,
        health=ConnectorState.ACTIVE if configured else ConnectorState.NOT_SET_UP,
        health_reason=None if configured else DISABLED_REASON,
    )
