"""The connector that runs a provider definition.

A provider that is described by data needs no code of its own: this
connector reads the definition, builds the request, asks the provider
how the job is doing, takes the result down and says what it cost.

The rules it holds to are the rules of every provider of this studio and
they are not negotiable here:

* **HTTPS for public services, and no user name in the address.** An
  explicitly private provider may use plain HTTP only when every resolved
  address is private. The name is resolved again for every request, every
  answer is checked, and the connection is pinned. Redirects are refused.
* **The key goes into one header and nowhere else.** The templates have
  no placeholder for it, and the request is looked at once more before
  it is sent: the key may not be in the address, in the body or in any
  other header.
* **A result is taken from an exact list of hosts, over https, within a
  size, and it is streamed to the disk and not held in memory.**
* **Nothing is logged but the name of the provider, the operation and a
  safe kind of failure.** The key, the body, the address and the answer
  of the provider never reach the log.

The templates are JSON data. A placeholder is the whole of a string,
and the list of placeholders is closed: there is no expression here and
no way to reach the key. A role that takes several inputs may be asked
for as a whole: the placeholder is then the list of them, in the order
they were picked.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import mimetypes
import os
import re
import time
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import quote, urlencode, urlsplit

import httpx
from pydantic import SecretStr

from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    StagedInput,
    SubmitContext,
    SubmitResult,
    provider_error,
    provider_refused,
    refusal_code_of,
)
from studio_mac.connectors.images import as_png, data_url
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.ffmpeg_tools import ffmpeg_binary, probe_video, trim_clip
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInputRole,
    JobState,
    JobSubmitRequest,
    PrivacyClass,
)
from studio_mac.providers.schema import (
    INPUT_PLACEHOLDERS,
    JOB_ID_PLACEHOLDER,
    VOICE_PLACEHOLDER,
    ModelCatalog,
    ModelDefinition,
    OperationDefinition,
    ProviderDefinition,
    QuoteDefinition,
    placeholder_of,
)
from studio_mac.registry import (
    IMAGE_ROLES,
    VIDEO_ROLES,
    CapabilitySpec,
    ConnectorSpec,
    DownloadPolicy as RegistryDownloadPolicy,
    EngineSpec,
    InputSlot,
    ModelSpec,
    ModerationInfo,
    SubmissionMode,
)
from studio_mac.safe_http import (
    UnsafeTarget,
    pinned_send,
    pinned_stream,
)
from studio_mac.sizes import SizeSpec
from studio_mac.video_costs import (
    DEFAULT_VIDEO_DURATION_S,
    DEFAULT_VIDEO_RESOLUTION,
    usd_to_ticks,
)

LOGGER = get_logger("studio_mac.connectors.declarative")

#: The name a provider may give its work. It goes into a path, so only
#: a plain token is accepted.
REQUEST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")

#: A picture resolution a declarative provider names directly. Video
#: resolutions such as ``720p`` deliberately do not match.
PICTURE_RESOLUTION = re.compile(r"([1-9][0-9]{0,4})x([1-9][0-9]{0,4})")

#: The size of a picture of a provider that names no size at all.
DEFAULT_PICTURE_SIZE = (1024, 1024)

#: The reason a service without a key or without the switch gives.
DISABLED_REASON = "Disabled or key missing"

#: The extension a media kind is written with. The name of the file
#: never comes from the address of the provider.
EXTENSIONS: dict[str, str] = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}

#: The extension a media kind falls back to.
FALLBACK_EXTENSION = ".bin"

#: The name a file that is still being written carries. A file that
#: carries it is not a finished answer and is never taken for one.
PART_SUFFIX = ".part"

#: The marker of a member that is left out of a body.
_OMIT = object()

#: The kinds of picture that may be carried inside an answer. The bytes
#: of the answer say which one it is: nothing else is believed, and a
#: kind that is not here is not a picture this studio takes.
INLINE_IMAGE_TYPES: tuple[str, ...] = ("image/png", "image/jpeg", "image/webp")


def _secret_of(api_key: SecretStr | str | None) -> str:
    """The key, as text, when there is one."""

    if isinstance(api_key, SecretStr):
        return str(api_key.get_secret_value() or "").strip()
    if isinstance(api_key, str):
        return api_key.strip()
    return ""


def _text_of(value: Any) -> str:
    """The text of a value, when it is text."""

    return value.strip() if isinstance(value, str) else ""


def _document_of(
    response: httpx.Response, *, decimal_numbers: bool = False
) -> Mapping[str, Any] | None:
    """The answer of the provider, when it is a document at all.

    The document is read to tell a refusal from another answer, and to
    say why an ordinary failure happened. The words of a refusal are
    never answered to anybody: a provider may repeat the prompt in the
    body of a refusal.
    """

    try:
        document = (
            json.loads(response.content, parse_float=Decimal)
            if decimal_numbers
            else response.json()
        )
    except ValueError:
        return None
    return document if isinstance(document, Mapping) else None


def _document_of_bytes(raw: bytes) -> Mapping[str, Any] | None:
    """The answer of the provider, read from bytes that were streamed.

    Only a failure answer is read this way: the words of it are used to
    tell a refusal from another answer, and to say why an ordinary
    failure happened.
    """

    try:
        document = json.loads(bytes(raw).decode("utf-8", "replace"))
    except ValueError:
        return None
    return document if isinstance(document, Mapping) else None


def select_value(document: Mapping[str, Any] | None, selector: str) -> Any:
    """One value of the answer of the provider.

    The selector names keys and non-negative indexes, and nothing else.
    A step that is not there is a value that is not there.
    """

    current: Any = document
    for step in str(selector or "").split("."):
        if isinstance(current, Mapping):
            if step not in current:
                return None
            current = current[step]
            continue
        if isinstance(current, list):
            if not step.isdigit():
                return None
            index = int(step)
            if index >= len(current):
                return None
            current = current[index]
            continue
        return None
    return current


@dataclass(frozen=True)
class _PollAnswer:
    """What a question about a job was answered with.

    Either a document, or the file itself: a provider that sends the
    clip as the body of the answer needs no address to fetch it from.
    """

    document: Mapping[str, Any] | None = None
    media_path: Path | None = None
    content_type: str = ""


def _request_capability(request: JobSubmitRequest) -> str:
    """The operation a request asks for, in the words of the registry.

    The old names are read here as well: a request that says
    ``video_generation`` is a clip from words or a clip from a picture,
    and the registry knows both by their own names.
    """

    name = str(request.capability)
    if name == "video_generation":
        return "i2v" if request.inputs or request.references else "t2v"
    if name == "image_generation":
        return "edit" if request.inputs or request.references else "t2i"
    return name



#: The most of a JSON or error answer that is read. A clip is streamed to
#: disk; an answer about a clip is small, and a larger one is cut off.
MAX_ANSWER_BYTES = 1_000_000


async def _read_capped(response: httpx.Response) -> bytes:
    """The body of a small answer, never more than ``MAX_ANSWER_BYTES``."""

    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        chunks.append(chunk)
        total += len(chunk)
        if total > MAX_ANSWER_BYTES:
            break
    return b"".join(chunks)[:MAX_ANSWER_BYTES]

def _price_of(value: Any) -> Decimal | None:
    """The price a provider named, as the text of a number.

    The money is never a float here: the text is read as a decimal and
    the price is worth a whole number of ticks.
    """

    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (Decimal, int, str)):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        amount = Decimal(text)
    except ArithmeticError:
        return None
    if not amount.is_finite():
        return None
    if amount < 0:
        return None
    return amount


def _ratio_value(name: str) -> float | None:
    """What a shape like ``16:9`` is worth, when it may be read."""

    text = str(name or "").strip()
    if ":" not in text:
        return None
    left, _, right = text.partition(":")
    try:
        width = float(left)
        height = float(right)
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return width / height


def _nearest_ratio(size: tuple[int, int], shapes: tuple[str, ...]) -> str | None:
    """The shape that is nearest to a picture of that size."""

    width, height = size
    if not width or not height:
        return None
    ratio = float(width) / float(height)
    best: str | None = None
    distance: float | None = None
    for shape in shapes:
        value = _ratio_value(shape)
        if value is None:
            continue
        gap = abs(ratio - value)
        if distance is None or gap < distance:
            best = shape
            distance = gap
    return best


def _picture_size(path: Path) -> tuple[int, int] | None:
    """The size of a picture, when this Mac may read it."""

    try:
        from PIL import Image

        with Image.open(path) as picture:
            width, height = picture.size
    except Exception:  # noqa: BLE001 - a picture this Mac cannot read
        return None
    if not width or not height:
        return None
    return int(width), int(height)


def _extension_for(content_type: str) -> str:
    """The extension a media kind is written with."""

    return EXTENSIONS.get(str(content_type or "").strip().lower(), FALLBACK_EXTENSION)


def _sniffed_picture(raw: bytes) -> str | None:
    """What the first bytes of a picture say it is.

    Only the three kinds a provider may send are named: a PNG, a JPEG and
    a WebP. The name of the file is not believed, and the kind of the
    answer is not believed either: the bytes say what this is.
    """

    head = bytes(raw[:16])
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


class DeclarativeHttpConnector:
    """A provider that is described by a definition and not by code."""

    def __init__(
        self,
        *,
        definition: ProviderDefinition,
        client: httpx.AsyncClient,
        api_key: SecretStr | str | None,
        custom: bool,
        prompt_overrides_provider: Callable[[], Mapping[str, str]] | None = None,
    ) -> None:
        self._definition = definition
        self._client = client
        self._custom = bool(custom)
        self._prompt_overrides_provider = prompt_overrides_provider
        self._secret = _secret_of(api_key)
        self._operations: dict[str, OperationDefinition] = {
            operation.operation.value: operation for operation in definition.operations
        }
        #: The jobs of this provider that are on their way.
        self._states: dict[str, dict[str, Any]] = {}
        self._spec = _spec_of(definition, self._secret, self._custom)

    # -- the public state ---------------------------------------------------

    @property
    def spec(self) -> ConnectorSpec:
        return self._spec

    def use_key(self, key: str | None) -> None:
        """Take the key Settings just saved, or forget it, at once."""

        self._secret = _secret_of(key)
        self._spec = _spec_of(self._definition, self._secret, self._custom)

    def use_enabled(self, on: bool) -> None:
        """Take the Enabled switch Settings just saved, at once: a service
        switched on after the start becomes usable without a restart."""

        self._definition = self._definition.model_copy(update={"enabled": bool(on)})
        self._spec = _spec_of(self._definition, self._secret, self._custom)

    async def check_key(self) -> str | None:
        """Whether the key works, in plain words; None when it cannot be told.

        One free request the definition names. Nothing of the answer is
        kept or shown but its status.
        """

        path = self._definition.key_check_path
        if not path:
            return None
        if not self._secret:
            return "No key is saved."
        url = self._url(path)
        headers = self._headers(json_body=False)
        self._assert_key_is_isolated(url, None, headers)
        try:
            response = await pinned_send(
                self._client,
                "GET",
                url,
                headers=headers,
                timeout_s=20.0,
                allow_private=self._definition.allow_private_network,
                max_response_bytes=MAX_ANSWER_BYTES,
            )
        except Exception as exc:  # noqa: BLE001 - a check that fails says so
            LOGGER.warning(
                "key check failed: provider=%s error=%s",
                self._definition.id,
                type(exc).__name__,
            )
            return "Could not reach the service to check. Try again."
        if response.status_code == 200:
            return "Key works."
        if response.status_code in (401, 403):
            return "The service refused this key."
        return "Could not check the key right now. Try again."

    @property
    def definition(self) -> ProviderDefinition:
        """The definition this connector runs."""

        return self._definition

    async def list_models(self) -> list[dict[str, Any]]:
        """The live list of the models of this provider.

        The list is read from the free endpoint the definition names.
        The key goes into the one header it belongs to, the answer is
        read to the size of an ordinary answer, and nothing of it is
        logged: a name and a price are not secrets, but they are not
        the log either.

        Every entry says the name the provider knows a model by, the
        label it shows, whether the model may be used and what it costs
        in whole ticks. A price that is not there is None: the price of
        the manifest is used then.
        """

        catalogs = self._definition.model_catalogs
        if not catalogs:
            raise StudioMacError(
                "invalid_request",
                "That service does not publish a list of models.",
                status=422,
            )
        if not self._secret:
            raise StudioMacError(
                "connector_not_configured",
                friendly_message("connector_not_configured"),
                status=409,
            )
        found: list[dict[str, Any]] = []
        seen: set[str] = set()
        for catalog in catalogs:
            entries = await self._list_catalog(catalog)
            for entry in entries:
                model_id = str(entry["id"])
                if model_id in seen:
                    raise StudioMacError(
                        "provider_schema_error",
                        friendly_message("provider_schema_error"),
                        status=422,
                    )
                seen.add(model_id)
                found.append(entry)
        return found

    async def _list_catalog(self, catalog: ModelCatalog) -> list[dict[str, Any]]:
        """One kind of model from the live list of the provider."""

        url = self._url(catalog.path)
        if catalog.query:
            url = url + "?" + urlencode(catalog.query)
        headers = self._headers(json_body=False)
        self._assert_key_is_isolated(url, None, headers)
        try:
            response = await pinned_send(
                self._client,
                "GET",
                url,
                headers=headers,
                timeout_s=60.0,
                allow_private=self._definition.allow_private_network,
                max_response_bytes=MAX_ANSWER_BYTES,
            )
        except httpx.TimeoutException as exc:
            LOGGER.error("model list timed out: provider=%s", self._definition.id)
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error(
                "model list failed: provider=%s error=%s",
                self._definition.id,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        except UnsafeTarget as exc:
            LOGGER.error(
                "model list refused: provider=%s reason=%s",
                self._definition.id,
                exc.kind,
            )
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        if 300 <= response.status_code < 400:
            LOGGER.error("model list redirected: provider=%s", self._definition.id)
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        if response.status_code < 200 or response.status_code >= 400:
            LOGGER.error(
                "model list refused: provider=%s status=%s",
                self._definition.id,
                response.status_code,
            )
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            )
        document = _document_of(response, decimal_numbers=True)
        if document is None:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        return _catalog_entries(document, catalog)

    # -- the submit ---------------------------------------------------------

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """Ask the provider for the job."""

        capability = str(context.request.capability)
        if capability == "video_generation":
            capability = "i2v" if context.inputs else "t2v"
        operation = self._operation_for(capability)
        self._validate_inputs(operation, context)
        model = self._model_of(operation, context.request)
        self._validate_prompt(model, self._provider_prompt(operation, context.request))
        self._validate_source_duration(model, context)
        context, note = await self._shortened_inputs(operation, context)
        body = self._render(operation, context, model)
        url = self._url(operation.submit_path)
        headers = self._headers(json_body=True)
        binary_media: tuple[Path, str] | None = None
        if operation.response == "binary":
            response = await self._call_response(
                operation,
                operation.submit_method,
                url,
                body=body,
                headers=headers,
                max_response_bytes=operation.download_policy.max_bytes,
            )
            content_type = (
                response.headers.get("content-type", "")
                .split(";")[0]
                .strip()
                .lower()
            )
            binary_media = (
                await self._write_media(
                    response,
                    {"artifact_dir": context.artifact_dir},
                    operation,
                    content_type,
                ),
                content_type,
            )
            document: Mapping[str, Any] = {}
        else:
            document = await self._call(
                operation,
                operation.submit_method,
                url,
                body=body,
                headers=headers,
                max_response_bytes=self._answer_cap(operation),
            )
        request_id = ""
        if operation.request_id_selector:
            request_id = _text_of(self._select(document, operation.request_id_selector))
            if not REQUEST_ID.fullmatch(request_id):
                raise StudioMacError(
                    "provider_schema_error",
                    friendly_message("provider_schema_error"),
                    status=422,
                )
        state = {
            "operation": operation,
            "request_id": request_id,
            "model": model.id,
            "duration": self._duration_of(model, context.request),
            "resolution": self._resolution_for(model, context),
            "started": time.monotonic(),
            "document": None,
            "url": "",
            #: The folder of the job: a provider that sends the clip as
            #: the body of its answer writes it here.
            "artifact_dir": context.artifact_dir,
            #: The address the answer of the submission named, when it
            #: named one.
            "download_url": self._download_url_of(operation, document),
            "media_path": None,
            "media_content_type": "",
            #: What the studio did to the clips of the job, when it did
            #: something to them: a line for the operator.
            "note": note,
        }
        if operation.inline_base64_selector is not None:
            # The answer carries the picture itself: it is written into
            # the folder of the job now, the way a downloaded one is.
            path, kind = self._write_inline_picture(
                operation, document, context.artifact_dir
            )
            state["media_path"] = path
            state["media_content_type"] = kind
        if binary_media is not None:
            state["media_path"] = binary_media[0]
            state["media_content_type"] = binary_media[1]
        if operation.submission_mode is SubmissionMode.SYNC:
            # The provider answered at once: the job is already made.
            state["document"] = dict(document or {})
            self._states[context.job_id] = state
            return SubmitResult(external_id=context.job_id)
        self._states[request_id] = state
        return SubmitResult(external_id=request_id, provider_request_id=request_id)

    async def _shortened_inputs(
        self, operation: OperationDefinition, context: SubmitContext
    ) -> tuple[SubmitContext, str]:
        """The inputs of the job, with every overlong clip shortened.

        A provider that declares a limit on the length of a clip takes
        only the first seconds of it. The clip that goes to the provider
        is a new file in the folder of the job: the one the operator
        picked is never touched.

        The second part of the answer is the line the operator is told
        about, and it is empty when no clip was shortened.
        """

        limits = {
            binding.role: float(binding.max_seconds)
            for binding in operation.inputs
            if binding.max_seconds is not None and binding.role in VIDEO_ROLES
        }
        if not limits:
            return context, ""
        shortened: list[StagedInput] = []
        note = ""
        for item in context.inputs:
            limit = limits.get(item.role)
            if limit is None or item.media_type != "video":
                shortened.append(item)
                continue
            seconds = item.duration_s
            if seconds is None:
                # The length of this clip was never written down: it is
                # measured now, and only a measured clip is shortened.
                probe = await probe_video(Path(item.path))
                seconds = (
                    float(probe.duration_ms) / 1000.0
                    if probe is not None and probe.duration_ms is not None
                    else None
                )
            if seconds is None or float(seconds) <= limit:
                shortened.append(item)
                continue
            shortened.append(
                await self._shortened_clip(item, limit, context, float(seconds))
            )
            if not note:
                shown = int(limit) if float(limit).is_integer() else float(limit)
                note = (
                    f"The clip was shortened to its last {shown} s."
                    if context.request.clip_keep == "end"
                    else f"The clip was shortened to {shown} s."
                )
        if not note:
            return context, ""
        return replace(context, inputs=tuple(shortened)), note

    async def _shortened_clip(
        self,
        item: StagedInput,
        limit: float,
        context: SubmitContext,
        seconds: float | None = None,
    ) -> StagedInput:
        """The first seconds of a clip, as a new file of the job.

        A clip that cannot be shortened is never sent whole: the job
        fails and says so.
        """

        binary = ffmpeg_binary()
        if not binary:
            raise self._clip_too_long()
        source = Path(item.path)
        folder = context.artifact_dir
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{item.role.value}-{item.ordinal:03d}-short.mp4"
        end = limit
        facts = await probe_video(source)
        if facts is not None and facts.fps:
            numerator, denominator = facts.fps
            frames = math.floor(limit * numerator / denominator)
            # Keep whole frames inside the limit. The trim helper writes
            # milliseconds, so round down there too, never up to a new frame.
            end = math.floor(frames * denominator / numerator * 1000) / 1000
        try:
            # The operator may keep the end of the clip instead of its start.
            start = 0.0
            if context.request.clip_keep == "end" and seconds:
                start = max(0.0, math.ceil((float(seconds) - end) * 1000) / 1000)
            code = await trim_clip(
                binary=binary,
                source=source,
                target=target,
                start=start,
                end=start + end,
                root=folder,
            )
        except ValueError as exc:
            # The clip does not lie in the folder of the job, or the
            # length asked for is not a length at all.
            raise self._clip_too_long() from exc
        if code != 0 or not target.is_file():
            _remove(target)
            raise self._clip_too_long()
        trimmed = await probe_video(target)
        if (
            trimmed is None
            or trimmed.duration_ms is None
            or trimmed.duration_ms > limit * 1000
        ):
            _remove(target)
            raise self._clip_too_long()
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        return replace(
            item,
            path=target,
            duration_s=trimmed.duration_ms / 1000,
            sha256=digest,
            # The address of the clip the operator picked is the address
            # of the whole clip: it is not sent to the provider.
            source_url=None,
        )

    @staticmethod
    def _clip_too_long() -> StudioMacError:
        """The failure of a clip that may not be sent whole."""

        return StudioMacError(
            "invalid_request",
            "That clip is too long for this service and could not be shortened.",
            status=422,
            field="inputs",
            public=True,
        )

    async def quote(
        self, request: JobSubmitRequest, context: SubmitContext
    ) -> int | None:
        """What the provider says this job will cost, in whole ticks.

        None when the provider has no price to give: it says nothing
        about what a job costs, and the estimate of the definition is
        used instead.

        The question is free, and it is asked before the job is
        reserved: the price it gives is the estimate of the job and,
        for a provider that reports no usage, the settled price as
        well.
        """

        try:
            operation = self._operation_for(_request_capability(request))
        except StudioMacError:
            return None
        definition = operation.quote
        if definition is None:
            return None
        model = self._model_of(operation, request)
        self._validate_inputs(operation, context)
        self._validate_source_duration(model, context)
        body = self._render_quote(operation, definition, request, model, context)
        document = await self._call(
            operation,
            "POST",
            self._url(definition.path),
            body=body,
            headers=self._headers(json_body=True),
            decimal_numbers=True,
        )
        amount = _price_of(self._select(document, definition.price_selector))
        if amount is None:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        return usd_to_ticks(amount)

    async def reattach(
        self,
        external_id: str,
        request: JobSubmitRequest,
        artifact_dir: Path | None = None,
    ) -> None:
        """Rebuild the state of a job after the Mac started again.

        The folder of the job is given again: a provider that sends the
        clip as the body of its answer writes it there, and the folder
        of a job that is picked up again is the same one.
        """

        if external_id in self._states:
            return
        try:
            capability = str(request.capability)
            if capability == "video_generation":
                capability = "i2v" if request.inputs or request.references else "t2v"
            operation = self._operation_for(capability)
        except StudioMacError:
            return
        model = self._model_of(operation, request)
        self._states[external_id] = {
            "operation": operation,
            "request_id": external_id,
            "model": model.id,
            "duration": self._duration_of(model, request),
            "resolution": self._resolution_of(model, request),
            "started": time.monotonic(),
            "document": None,
            "url": "",
            "artifact_dir": artifact_dir,
            "download_url": "",
            "media_path": None,
            "media_content_type": "",
        }
        # An answer that is already on this disk is taken again: the
        # provider may have taken its own copy away in the meantime.
        media = _incoming_media(artifact_dir)
        if media is not None:
            state = self._states[external_id]
            state["media_path"] = media[0]
            state["media_content_type"] = media[1]

    # -- the poll -----------------------------------------------------------

    async def poll(self, external_id: str) -> PollResult:
        """Ask the provider how the job is doing."""

        state = self._states.get(external_id)
        if state is None:
            return PollResult(
                state=JobState.FAILED,
                error_code="internal_error",
                error_message=friendly_message("internal_error"),
            )
        operation = state["operation"]
        if operation.submission_mode is SubmissionMode.SYNC:
            return self._completed(state, dict(state.get("document") or {}))
        # An answer that is already on this disk is taken again: the
        # provider may have taken its own copy away in the meantime, and
        # a paid result is never asked for twice.
        media = _incoming_media(state.get("artifact_dir"))
        if media is not None:
            return self._completed_with_media(state, media[0], media[1])
        poll = operation.poll
        if poll is None:
            return PollResult(
                state=JobState.FAILED,
                error_code="internal_error",
                error_message=friendly_message("internal_error"),
            )
        if poll.media_in_body:
            # The answer may be the clip itself. It is read as it comes
            # and never held in memory.
            answer = await self._poll_answer(state, operation, poll)
            if answer.media_path is not None:
                return self._completed_with_media(
                    state, answer.media_path, answer.content_type
                )
            document = dict(answer.document or {})
        else:
            body = self._poll_body(operation, poll, state)
            document = await self._call(
                operation,
                poll.method,
                self._poll_url(operation, poll, state),
                body=body,
                headers=self._headers(json_body=body is not None),
            )
        status = _text_of(self._select(document, poll.status_selector)).lower()
        mapped = poll.status_map.get(status)
        if mapped == "completed":
            return self._completed(state, dict(document or {}))
        if mapped in ("submitted", "running"):
            waited = time.monotonic() - float(state.get("started") or 0.0)
            if waited > poll.max_elapsed_s:
                return PollResult(
                    state=JobState.FAILED,
                    error_code="connector_timeout",
                    error_message=friendly_message("connector_timeout"),
                )
            return PollResult(
                state=(
                    JobState.SUBMITTED if mapped == "submitted" else JobState.RUNNING
                ),
                retry_after_s=max(
                    poll.retry_after_s, self._definition.poll_interval_s
                ),
            )
        # The provider says something else: the job was refused, it
        # expired, or it failed. The words of the answer are shown only
        # when the failure is an ordinary one and the provider said why
        # in a plain sentence.
        if mapped == "failed" or mapped == "connector_declined":
            # The definition says the job failed. A refusal is still a
            # refusal, whichever name the definition gave the state.
            code = (
                "connector_declined"
                if mapped == "connector_declined" or provider_refused(document)
                else poll.default_failure_code
            )
        else:
            code = poll.default_failure_code
            if provider_refused(document):
                code = "connector_declined"
        usage = self._usage(operation, document)
        source = "provider" if usage is not None else "estimate"
        message = friendly_message(code)
        if code != "connector_declined":
            said = self._provider_said(document)
            if said:
                message = f"{self._definition.display_name} said: {said}"
                if len(message) > 300:
                    message = message[:300]
        result: dict[str, Any] = {
            "provider_cost_in_usd_ticks": usage,
            "cost_in_usd_ticks": usage,
            "cost_source": source,
        }
        note = str(state.get("note") or "")
        if note:
            result["note"] = note
        return PollResult(
            state=JobState.FAILED,
            result=result,
            error_code=code,
            error_message=message,
            usage_cost_ticks=usage,
            provider_cost_in_usd_ticks=usage,
            cost_source=source,
            # A refusal keeps one private thing: the short code the
            # provider named. It is never shown and never stored in the
            # job; the runner writes it in the refusal log.
            provider_refusal_code=(
                refusal_code_of(document) if code == "connector_declined" else None
            ),
        )

    def _poll_url(
        self, operation: OperationDefinition, poll: Any, state: Mapping[str, Any]
    ) -> str:
        """The address the job is asked about."""

        path = poll.path
        if poll.append_request_id:
            path = _with_request_id(path, str(state.get("request_id") or ""))
        return self._url(path)

    def _poll_body(
        self, operation: OperationDefinition, poll: Any, state: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        """The body of the question about a job, when the question has one."""

        if poll.method != "POST" or poll.body_template is None:
            return None
        return self._render_poll(operation, poll, state)

    async def _poll_answer(
        self, state: dict[str, Any], operation: OperationDefinition, poll: Any
    ) -> _PollAnswer:
        """The answer of a question about a job, read without holding it.

        A provider that sends the clip as the body of the answer is
        asked with a streamed request: the file is written as it comes
        and is never held in memory.
        """

        url = self._poll_url(operation, poll, state)
        body = self._poll_body(operation, poll, state)
        headers = self._headers(json_body=body is not None)
        self._assert_key_is_isolated(url, body, headers)
        self._assert_body_size(body)
        try:
            async with pinned_stream(
                self._client,
                poll.method,
                url,
                headers=headers,
                json_body=body,
                timeout_s=self._definition.timeout_s,
                allow_private=self._definition.allow_private_network,
            ) as response:
                if 300 <= response.status_code < 400:
                    raise StudioMacError(
                        "connector_bad_response",
                        friendly_message("connector_bad_response"),
                        status=502,
                    )
                if response.status_code < 200 or response.status_code >= 400:
                    raw = await _read_capped(response)
                    document = _document_of_bytes(raw)
                    raise provider_error(
                        response.status_code,
                        document,
                        self._definition.error_map,
                        self._usage(operation, document),
                    )
                content_type = (
                    response.headers.get("content-type", "")
                    .split(";")[0]
                    .strip()
                    .lower()
                )
                if _media_is_allowed(
                    content_type, operation.download_policy.media_types
                ):
                    path = await self._write_media(
                        response, state, operation, content_type
                    )
                    return _PollAnswer(media_path=path, content_type=content_type)
                raw = await _read_capped(response)
                document = _document_of_bytes(raw)
                if document is None:
                    raise StudioMacError(
                        "provider_schema_error",
                        friendly_message("provider_schema_error"),
                        status=422,
                    )
                return _PollAnswer(document=document)
        except httpx.TimeoutException as exc:
            LOGGER.error(
                "declarative poll timed out: provider=%s operation=%s",
                self._definition.id,
                operation.operation.value,
            )
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error(
                "declarative poll failed: provider=%s operation=%s error=%s",
                self._definition.id,
                operation.operation.value,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        except UnsafeTarget as exc:
            LOGGER.error(
                "declarative poll refused: provider=%s operation=%s reason=%s",
                self._definition.id,
                operation.operation.value,
                exc.kind,
            )
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc

    async def _write_media(
        self,
        response: httpx.Response,
        state: Mapping[str, Any],
        operation: OperationDefinition,
        content_type: str,
    ) -> Path:
        """The clip of the answer, written into the folder of the job.

        The rules are the rules of a download: the size the definition
        allows, no more, and a half-written file is taken away.

        The file is written under a name that says it is not finished
        yet, and it takes the name it will be known by only when it is
        whole: a job that is picked up again finds the answer there and
        never has to ask the provider for it a second time.
        """

        policy = operation.download_policy
        if not _media_is_allowed(content_type, policy.media_types):
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        folder = state.get("artifact_dir")
        if not folder:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        destination = Path(str(folder))
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-0{_extension_for(content_type)}"
        part = destination / f".incoming-0{_extension_for(content_type)}{PART_SUFFIX}"
        written = 0
        try:
            declared = response.headers.get("content-length")
            if declared is not None:
                try:
                    declared_bytes = int(declared)
                except (TypeError, ValueError) as exc:
                    raise StudioMacError(
                        "connector_bad_response",
                        friendly_message("connector_bad_response"),
                        status=502,
                    ) from exc
                if declared_bytes < 0:
                    raise StudioMacError(
                        "connector_bad_response",
                        friendly_message("connector_bad_response"),
                        status=502,
                    )
                if declared_bytes > policy.max_bytes:
                    raise StudioMacError(
                        "payload_too_large",
                        friendly_message("payload_too_large"),
                        status=413,
                    )
            with part.open("wb") as handle:
                async for chunk in response.aiter_bytes():
                    written += len(chunk)
                    if written > policy.max_bytes:
                        raise StudioMacError(
                            "payload_too_large",
                            friendly_message("payload_too_large"),
                            status=413,
                        )
                    handle.write(chunk)
        except StudioMacError:
            _remove(part)
            raise
        except httpx.HTTPError as exc:
            _remove(part)
            LOGGER.error(
                "declarative media failed: provider=%s error=%s",
                self._definition.id,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        except OSError as exc:
            _remove(part)
            LOGGER.error(
                "declarative media failed: provider=%s error=%s",
                self._definition.id,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            ) from exc
        if not written:
            _remove(part)
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        os.replace(part, path)
        return path

    @staticmethod
    def _answer_cap(operation: OperationDefinition) -> int | None:
        """How much of an answer may be read, when the answer holds a file.

        A picture inside an answer is a third larger than the picture
        itself, and the JSON around it is a little more. The cap of the
        operation is the cap of the picture, and the answer may be that
        much again. Every other answer is small, and the ordinary cap
        holds it.
        """

        if operation.inline_base64_selector is None:
            return None
        limit = int(operation.download_policy.max_bytes)
        return (limit * 4) // 3 + 64 * 1024

    def _write_inline_picture(
        self,
        operation: OperationDefinition,
        document: Mapping[str, Any] | None,
        folder: Path | None,
    ) -> tuple[Path, str]:
        """The picture of the answer, written into the folder of the job.

        A service that answers at once may carry the picture inside its
        answer. The text is measured before it is decoded, so a huge
        answer never becomes a huge picture in memory, and the bytes
        say what the picture is: a kind that is not a picture is a
        refusal.

        The file is written the way a downloaded one is written: under a
        name that says it is not finished yet, and under its own name
        only when it is whole. The text of the picture is never kept: it
        is not in the result of the job, and it is never written to the
        log.
        """

        selector = operation.inline_base64_selector
        raw = self._select(document, selector) if selector else None
        if not isinstance(raw, str) or not raw:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        # Keep the text exactly as the provider sent it. In particular,
        # whitespace is not trimmed: strict base64 rejects it.
        text = raw
        policy = operation.download_policy
        # Four characters of text are three bytes of picture. The size is
        # known from the length of the text, and the picture is refused
        # before it is decoded.
        estimated = len(text) * 3 // 4
        padding = 2 if text.endswith("==") else (1 if text.endswith("=") else 0)
        if max(0, estimated - padding) > int(policy.max_bytes):
            raise StudioMacError(
                "payload_too_large",
                friendly_message("payload_too_large"),
                status=413,
            )
        try:
            picture = base64.b64decode(text, validate=True)
        except (binascii.Error, ValueError) as exc:
            LOGGER.error(
                "declarative answer was not a picture: provider=%s operation=%s",
                self._definition.id,
                operation.operation.value,
            )
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            ) from exc
        kind = _sniffed_picture(picture)
        if (
            kind is None
            or kind not in INLINE_IMAGE_TYPES
            or not _media_is_allowed(kind, policy.media_types)
        ):
            LOGGER.error(
                "declarative answer was not a picture: provider=%s operation=%s",
                self._definition.id,
                operation.operation.value,
            )
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        if not folder:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        destination = Path(str(folder))
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-0{_extension_for(kind)}"
        part = destination / f".incoming-0{_extension_for(kind)}{PART_SUFFIX}"
        try:
            with part.open("wb") as handle:
                handle.write(picture)
        except OSError as exc:
            _remove(part)
            LOGGER.error(
                "declarative picture failed: provider=%s error=%s",
                self._definition.id,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            ) from exc
        # The file is whole: it takes the name it will be known by.
        os.replace(part, path)
        return path, kind

    def _completed_with_media(
        self, state: dict[str, Any], path: Path, content_type: str
    ) -> PollResult:
        """The job is ready: the answer of the provider was the clip."""

        operation = state["operation"]
        result: dict[str, Any] = {
            "model": state.get("model"),
            "duration": state.get("duration"),
        }
        result.setdefault("resolution", state.get("resolution"))
        usage = self._usage(operation, None)
        source = "provider" if usage is not None else "estimate"
        result["provider_cost_in_usd_ticks"] = usage
        result["cost_in_usd_ticks"] = usage
        result["cost_source"] = source
        note = str(state.get("note") or "")
        if note:
            result["note"] = note
        state["media_path"] = path
        state["media_content_type"] = content_type
        return PollResult(
            state=JobState.COMPLETED,
            result=result,
            usage_cost_ticks=usage,
            provider_cost_in_usd_ticks=usage,
            cost_source=source,
        )

    def _completed(
        self, state: dict[str, Any], document: Mapping[str, Any]
    ) -> PollResult:
        """The job is ready: what it was, and what it cost."""

        operation = state["operation"]
        result: dict[str, Any] = {}
        for name, selector in operation.result_selectors.items():
            result[name] = self._select(document, selector)
        # The shape of the job is kept: the answer may not carry it.
        result.setdefault("resolution", state.get("resolution"))
        usage = self._usage(operation, document)
        source = "provider" if usage is not None else "estimate"
        result["provider_cost_in_usd_ticks"] = usage
        result["cost_in_usd_ticks"] = usage
        result["cost_source"] = source
        note = str(state.get("note") or "")
        if note:
            result["note"] = note
        address = self._download_url_of(operation, document)
        if not address:
            # The answer of the submission named the file, and the answer
            # of the question about the job did not.
            address = _text_of(state.get("download_url"))
        state["url"] = address
        return PollResult(
            state=JobState.COMPLETED,
            result=result,
            usage_cost_ticks=usage,
            provider_cost_in_usd_ticks=usage,
            cost_source=source,
        )

    def _download_url_of(
        self, operation: OperationDefinition, document: Mapping[str, Any] | None
    ) -> str:
        """The address of the result, when the answer names one."""

        if operation.download_url_selector is None:
            return ""
        return _text_of(self._select(document, operation.download_url_selector))

    # -- the fetch ----------------------------------------------------------

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """The result of the job, written into the job's own folder."""

        state = self._states.get(external_id)
        if state is None:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        operation = state["operation"]
        note = str(state.get("note") or "")
        media = state.get("media_path")
        if media:
            # The provider sent the clip as the body of its answer: it is
            # already in the folder of the job and is not fetched again.
            path = Path(str(media))
            content_type = str(state.get("media_content_type") or "")
            self._states.pop(external_id, None)
            payload = dict(result or {})
            if note:
                payload["note"] = note
            return FetchResult(
                files=(path,), mime_types=(content_type,), result=payload
            )
        address = _text_of(state.get("url"))
        if not address:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        path, content_type = await self._download(address, operation, destination)
        self._states.pop(external_id, None)
        payload = dict(result or {})
        if note:
            payload["note"] = note
        return FetchResult(
            files=(path,), mime_types=(content_type,), result=payload
        )

    async def _download(
        self, address: str, operation: OperationDefinition, destination: Path
    ) -> tuple[Path, str]:
        """The result, taken down from the host the provider named.

        Only an allowed scheme, only the hosts the definition names, never
        a redirect, never more than the declared size, and never the key.
        Plain HTTP inherits the provider's private-network proof rule.
        """

        policy = operation.download_policy
        parts = urlsplit(address)
        if (
            parts.scheme.lower() not in ("http", "https")
            or not parts.hostname
            or (
                parts.scheme.lower() == "http"
                and not self._definition.allow_private_network
            )
        ):
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        if parts.username is not None or parts.password is not None:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        host = parts.hostname.lower()
        if host not in policy.allowed_hosts:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        destination.mkdir(parents=True, exist_ok=True)
        part = destination / f".incoming-0{PART_SUFFIX}"
        path = destination / f".incoming-0{_extension_for('')}"
        written = 0
        content_type = ""
        try:
            async with pinned_stream(
                self._client,
                "GET",
                address,
                timeout_s=self._definition.timeout_s,
                allow_private=self._definition.allow_private_network,
            ) as response:
                if response.status_code < 200 or response.status_code >= 300:
                    raise StudioMacError(
                        "connector_bad_response",
                        friendly_message("connector_bad_response"),
                        status=502,
                    )
                content_type = (
                    response.headers.get("content-type", "")
                    .split(";")[0]
                    .strip()
                    .lower()
                )
                if not _media_is_allowed(content_type, policy.media_types):
                    raise StudioMacError(
                        "connector_bad_response",
                        friendly_message("connector_bad_response"),
                        status=502,
                    )
                declared = response.headers.get("content-length")
                if declared is not None:
                    try:
                        declared_bytes = int(declared)
                    except (TypeError, ValueError) as exc:
                        raise StudioMacError(
                            "connector_bad_response",
                            friendly_message("connector_bad_response"),
                            status=502,
                        ) from exc
                    if declared_bytes < 0:
                        raise StudioMacError(
                            "connector_bad_response",
                            friendly_message("connector_bad_response"),
                            status=502,
                        )
                    if declared_bytes > policy.max_bytes:
                        raise StudioMacError(
                            "payload_too_large",
                            friendly_message("payload_too_large"),
                            status=413,
                        )
                path = destination / f".incoming-0{_extension_for(content_type)}"
                with part.open("wb") as handle:
                    async for chunk in response.aiter_bytes():
                        written += len(chunk)
                        if written > policy.max_bytes:
                            raise StudioMacError(
                                "payload_too_large",
                                friendly_message("payload_too_large"),
                                status=413,
                            )
                        handle.write(chunk)
        except StudioMacError:
            _remove(part)
            raise
        except httpx.HTTPError as exc:
            _remove(part)
            LOGGER.error(
                "declarative download failed: provider=%s error=%s",
                self._definition.id,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        except UnsafeTarget as exc:
            _remove(part)
            LOGGER.error(
                "declarative download refused: provider=%s reason=%s",
                self._definition.id,
                exc.kind,
            )
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except OSError as exc:
            _remove(part)
            LOGGER.error(
                "declarative download failed: provider=%s error=%s",
                self._definition.id,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            ) from exc
        if not written:
            _remove(part)
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        # The file is whole: it takes the name it will be known by.
        os.replace(part, path)
        return path, content_type

    # -- the cancel ---------------------------------------------------------

    async def cancel(self, external_id: str) -> None:
        """Stop the job, when the provider can stop it."""

        state = self._states.pop(external_id, None)
        if state is None:
            return
        operation = state["operation"]
        poll = operation.poll
        if poll is None or poll.cancel_method is None or poll.cancel_path is None:
            return
        request_id = str(state.get("request_id") or "")
        path = poll.cancel_path
        if poll.append_request_id:
            path = _with_request_id(path, request_id)
        url = self._url(path)
        try:
            await self._call(
                operation,
                poll.cancel_method,
                url,
                body=None,
                headers=self._headers(json_body=False),
            )
        except StudioMacError:
            # The job is cancelled here either way: the provider may not
            # know how to stop it, and that is not a failure of the job.
            LOGGER.warning(
                "the job could not be stopped at the provider: provider=%s",
                self._definition.id,
            )

    # -- the request --------------------------------------------------------

    async def _call_response(
        self,
        operation: OperationDefinition,
        method: str,
        url: str,
        *,
        body: Any,
        headers: Mapping[str, str],
        max_response_bytes: int,
        decimal_numbers: bool = False,
    ) -> httpx.Response:
        """One checked request whose successful answer is left undecoded."""

        self._assert_key_is_isolated(url, body, headers)
        self._assert_body_size(body)
        try:
            response = await pinned_send(
                self._client,
                method,
                url,
                headers=headers,
                json_body=body,
                timeout_s=self._definition.timeout_s,
                allow_private=self._definition.allow_private_network,
                max_response_bytes=max_response_bytes,
            )
        except httpx.TimeoutException as exc:
            LOGGER.error(
                "declarative call timed out: provider=%s operation=%s",
                self._definition.id,
                operation.operation.value,
            )
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error(
                "declarative call failed: provider=%s operation=%s error=%s",
                self._definition.id,
                operation.operation.value,
                type(exc).__name__,
            )
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        except UnsafeTarget as exc:
            LOGGER.error(
                "declarative call refused: provider=%s operation=%s reason=%s",
                self._definition.id,
                operation.operation.value,
                exc.kind,
            )
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        if 300 <= response.status_code < 400:
            LOGGER.error(
                "declarative call redirected: provider=%s operation=%s",
                self._definition.id,
                operation.operation.value,
            )
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        if response.status_code < 200 or response.status_code >= 400:
            document = _document_of(response, decimal_numbers=decimal_numbers)
            LOGGER.error(
                "declarative call refused: provider=%s operation=%s status=%s",
                self._definition.id,
                operation.operation.value,
                response.status_code,
            )
            raise provider_error(
                response.status_code,
                document,
                self._definition.error_map,
                self._usage(operation, document),
            )
        return response

    async def _call(
        self,
        operation: OperationDefinition,
        method: str,
        url: str,
        *,
        body: Any,
        headers: Mapping[str, str],
        decimal_numbers: bool = False,
        max_response_bytes: int | None = None,
    ) -> Mapping[str, Any]:
        """One request to the provider, checked and answered safely."""

        response = await self._call_response(
            operation,
            method,
            url,
            body=body,
            headers=headers,
            max_response_bytes=(
                int(max_response_bytes)
                if max_response_bytes is not None
                else MAX_ANSWER_BYTES
            ),
            decimal_numbers=decimal_numbers,
        )
        document = _document_of(response, decimal_numbers=decimal_numbers)
        if document is None:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        return document

    def _headers(self, *, json_body: bool) -> dict[str, str]:
        """The headers the provider is called with.

        The headers of the definition, and the key in the one header the
        definition chose. Nothing else is added and nothing else is
        removed: the connection keeps the headers httpx gives it.
        """

        headers = {str(name): str(value) for name, value in self._definition.static_headers.items()}
        if json_body and not any(
            name.lower() == "content-type" for name in headers
        ):
            headers["Content-Type"] = "application/json"
        if self._secret:
            headers[self._definition.auth_header] = (
                self._definition.auth_prefix + self._secret
            )
        return headers

    def _assert_key_is_isolated(
        self, url: str, body: Any, headers: Mapping[str, str]
    ) -> None:
        """The key may be in the one header and nowhere else.

        The templates have no placeholder for the key, and the header
        that carries it is the only place it may be. The request is
        looked at once more before it goes out, because a mistake here
        would send the key of the operator to a place it does not belong.
        """

        secret = self._secret
        if not secret:
            return
        if secret in str(url):
            raise StudioMacError(
                "invalid_request",
                "The key of this provider may not travel in the address.",
                status=422,
            )
        text = ""
        if body is not None:
            try:
                text = json.dumps(body, ensure_ascii=False, default=str)
            except (TypeError, ValueError):
                text = ""
        if secret in text:
            raise StudioMacError(
                "invalid_request",
                "The key of this provider may not travel in the body.",
                status=422,
            )
        chosen = self._definition.auth_header.lower()
        for name, value in headers.items():
            if str(name).lower() == chosen:
                continue
            if secret in str(value):
                raise StudioMacError(
                    "invalid_request",
                    "The key of this provider may only travel in its own header.",
                    status=422,
                )

    def _assert_body_size(self, body: Any) -> None:
        """Refuse an encoded provider body above its declared cap."""

        limit = self._definition.max_request_body_bytes
        if limit is None or body is None:
            return
        try:
            encoded = json.dumps(
                body,
                ensure_ascii=False,
                separators=(",", ":"),
                default=str,
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise StudioMacError(
                "invalid_request",
                "That template of this provider is not right.",
                status=422,
            ) from exc
        if len(encoded) > int(limit):
            raise StudioMacError(
                "payload_too_large",
                f"That file is too large to send to {self._definition.display_name}.",
                status=413,
                field="inputs",
                public=True,
            )

    # -- the templates ------------------------------------------------------

    def _render(
        self,
        operation: OperationDefinition,
        context: SubmitContext,
        model: ModelDefinition,
    ) -> dict[str, Any]:
        """The body of the request, with the placeholders filled in."""

        resolve = self._resolver(operation, context, model)
        template = model.request_template or operation.request_template
        rendered = _render_value(template, resolve)
        return rendered if isinstance(rendered, dict) else {}

    def _render_poll(
        self,
        operation: OperationDefinition,
        poll: Any,
        state: Mapping[str, Any],
    ) -> dict[str, Any]:
        """The body of the question about a job."""

        def resolve(name: str) -> Any:
            if name == "prompt":
                return ""
            if name == "model":
                return str(state.get("model") or "")
            if name == "duration":
                return int(state.get("duration") or 0)
            if name == "duration_text":
                return f"{int(state.get('duration') or 0)}s"
            if name == "resolution":
                resolution = str(state.get("resolution") or "")
                return resolution or None
            if name == "aspect_ratio":
                return None
            if name in ("width", "height"):
                return None
            if name == "sound":
                # The question about a job carries no choice of its own.
                return None
            if name == VOICE_PLACEHOLDER:
                # The voices of a job are asked about with the job
                # itself, never on their own.
                return None
            if name == JOB_ID_PLACEHOLDER:
                return str(state.get("request_id") or "")
            return None

        rendered = _render_value(poll.body_template or {}, resolve)
        return rendered if isinstance(rendered, dict) else {}

    def _render_quote(
        self,
        operation: OperationDefinition,
        definition: QuoteDefinition,
        request: JobSubmitRequest,
        model: ModelDefinition,
        context: SubmitContext,
    ) -> dict[str, Any]:
        """The body of the question about the price.

        The question is asked before the job is reserved. Its context has
        read-only views of the already-resolved local input files, so a
        quote may carry the same data URLs submission will carry later.
        """

        def resolve(name: str) -> Any:
            if name == "prompt":
                return ""
            if name == "model":
                return model.id
            if name == "duration":
                return self._duration_of(model, request)
            if name == "duration_text":
                return f"{self._duration_of(model, request)}s"
            if name == "resolution":
                return self._resolution_of(model, request)
            if name == "aspect_ratio":
                return self._aspect_ratio_of(operation, request, model, None)
            if name in ("width", "height"):
                width, height = self._size_of(model, request)
                return width if name == "width" else height
            if name == "sound":
                # The soundtrack of the job, and only for a model that
                # may be asked for one.
                if not model.sound_choice:
                    return None
                return request.video_sound
            if name == VOICE_PLACEHOLDER:
                return self._voices_of(request)
            if name.startswith("input."):
                return self._input_placeholder(operation, name, context)
            raise StudioMacError(
                "invalid_request",
                "That template of this provider is not right.",
                status=422,
            )

        template = model.quote_template or definition.body_template
        rendered = _render_value(template, resolve)
        return rendered if isinstance(rendered, dict) else {}

    def _resolver(
        self,
        operation: OperationDefinition,
        context: SubmitContext,
        model: ModelDefinition,
    ) -> Callable[[str], Any]:
        """What a placeholder of this operation is worth."""

        request = context.request

        def resolve(name: str) -> Any:
            if name == "prompt":
                return self._provider_prompt(operation, request)
            if name == "model":
                return model.id
            if name == "duration":
                return self._duration_of(model, request)
            if name == "duration_text":
                return f"{self._duration_of(model, request)}s"
            if name == "resolution":
                return self._resolution_for(model, context)
            if name == "aspect_ratio":
                return self._aspect_ratio(operation, context, model)
            if name in ("width", "height"):
                width, height = self._size_of(model, request)
                return width if name == "width" else height
            if name == "sound":
                # The soundtrack the operator asked for, and only for a
                # model that may be asked for one. A request that says
                # nothing about it sends no flag at all.
                if not model.sound_choice:
                    return None
                return request.video_sound
            if name == VOICE_PLACEHOLDER:
                return self._voices_of(request)
            if name.startswith("input."):
                return self._input_placeholder(operation, name, context)
            raise StudioMacError(
                "invalid_request",
                "That template of this provider is not right.",
                status=422,
            )

        return resolve

    def _provider_prompt(self, operation: OperationDefinition, request: JobSubmitRequest) -> str:
        overrides = self._prompt_overrides_provider() if self._prompt_overrides_provider else None
        return _provider_prompt(operation, request, overrides)

    @staticmethod
    def _voices_of(request: JobSubmitRequest) -> list[dict[str, str]] | None:
        """The voices of the job, in the words of the provider.

        One object for each voice, in the order they were chosen: the
        first voice of the words is the first one of the list. None when
        the job chose no voice at all: the key that holds them is then
        dropped from the body, and no empty list is sent.
        """

        chosen = [str(voice) for voice in (request.video_voices or [])]
        if not chosen:
            return None
        return [{"voice_id": voice} for voice in chosen]

    def _input_placeholder(
        self, operation: OperationDefinition, name: str, context: SubmitContext
    ) -> Any:
        """What one input placeholder of a template is worth.

        The name says the role and the way the input is given: one data
        address, the whole list of them, or an address the provider may
        fetch.
        """

        parts = name.split(".")
        if len(parts) != 3 or parts[2] not in INPUT_PLACEHOLDERS:
            raise StudioMacError(
                "invalid_request",
                "That template of this provider is not right.",
                status=422,
            )
        try:
            role = JobInputRole(parts[1])
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That template of this provider is not right.",
                status=422,
            ) from exc
        binding = _binding_of(operation, role)
        if binding is None:
            raise StudioMacError(
                "invalid_request",
                "That template of this provider is not right.",
                status=422,
            )
        if not binding.required and not _staged_list_of(binding, context):
            return None
        if parts[2] == "data_url":
            return self._data_url(binding, context)
        if parts[2] == "data_urls":
            return self._data_urls(binding, context)
        if parts[2] == "base64":
            return self._base64(binding, context)
        if parts[2] in ("duration_s", "duration_text"):
            staged = _staged_of(binding, context)
            seconds = getattr(staged, "duration_s", None) if staged is not None else None
            if seconds is None or parts[2] == "duration_s":
                return seconds
            # The length as a provider writes it: whole seconds, rounded up.
            return f"{max(1, math.ceil(float(seconds)))}s"
        return self._https_url(binding, context)

    def _base64(self, binding: Any, context: SubmitContext) -> str:
        """The picture of an input, as the provider may read it.

        Some providers want the picture itself and not a data address:
        the bytes are then sent without the name of their kind around
        them.
        """

        staged = _staged_of(binding, context)
        if staged is None:
            raise StudioMacError(
                "invalid_request",
                "That input of the job is missing.",
                status=422,
                field="inputs",
                public=True,
            )
        self._assert_input_size(staged)
        try:
            data = Path(staged.path).read_bytes()
        except OSError as exc:
            raise StudioMacError(
                "artifact_not_found",
                friendly_message("artifact_not_found"),
                status=404,
            ) from exc
        if binding.normalize_image == "png":
            picture, _mime_type = as_png(data)
        else:
            picture = data
        return base64.b64encode(picture).decode("ascii")

    def _data_url(self, binding: Any, context: SubmitContext) -> str:
        """The picture of an input, as the provider may read it."""

        staged = _staged_of(binding, context)
        if staged is None:
            raise StudioMacError(
                "invalid_request",
                "That input of the job is missing.",
                status=422,
                field="inputs",
                public=True,
            )
        return self._data_url_of(binding, staged)

    def _data_urls(self, binding: Any, context: SubmitContext) -> list[Any]:
        """Every input of a role, as the provider may read them.

        The inputs come in the order they were picked. A provider that
        wants one object per input says so with the key of the binding:
        every input is then wrapped in an object with that key.
        """

        staged = _staged_list_of(binding, context)
        if not staged:
            raise StudioMacError(
                "invalid_request",
                "That input of the job is missing.",
                status=422,
                field="inputs",
                public=True,
            )
        addresses = [self._data_url_of(binding, item) for item in staged]
        key = str(getattr(binding, "as_object_list_key", "") or "")
        if key:
            return [{key: address} for address in addresses]
        return addresses

    def _data_url_of(self, binding: Any, staged: Any) -> str:
        """One staged input, as the provider may read it.

        The size of the file is looked at before it is read: the
        encoded address is a third larger than the file, and a file
        that may not be sent is refused before it is read at all.
        """

        self._assert_input_size(staged)
        if binding.normalize_image == "png":
            return data_url(staged.path)
        try:
            raw = Path(staged.path).read_bytes()
        except OSError as exc:
            raise StudioMacError(
                "artifact_not_found",
                friendly_message("artifact_not_found"),
                status=404,
            ) from exc
        kind = mimetypes.guess_type(str(staged.path))[0] or "application/octet-stream"
        return f"data:{kind};base64," + base64.b64encode(raw).decode("ascii")

    def _assert_input_size(self, staged: Any) -> None:
        """Refuse an input that may not be sent to this provider.

        The cap of the provider is on the encoded body. The address of
        a file is a third larger than the file itself, so the file is
        measured against the cap before it is read and encoded.
        """

        limit = self._definition.max_request_body_bytes
        if limit is None:
            return
        try:
            size = int(Path(staged.path).stat().st_size)
        except OSError:
            # A file that cannot be measured is read and refused by the
            # cap of the encoded body afterwards.
            return
        encoded_size = 4 * ((size + 2) // 3)
        if encoded_size > int(limit):
            raise StudioMacError(
                "payload_too_large",
                f"That file is too large to send to {self._definition.display_name}.",
                status=413,
                field="inputs",
                public=True,
            )

    def _https_url(self, binding: Any, context: SubmitContext) -> str:
        """The address of an input, when it has one this provider may read.

        The studio never invents an address of its own for a provider to
        fetch: a provider that needs an address gets one only when the
        input really has it.
        """

        staged = _staged_of(binding, context)
        source = str(getattr(staged, "source_url", "") or "") if staged else ""
        parts = urlsplit(source)
        if (
            not source
            or parts.scheme.lower() != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
        ):
            raise StudioMacError(
                "invalid_request",
                "That input of the job has no address this provider may read.",
                status=422,
                field="inputs",
                public=True,
            )
        return source

    def _aspect_ratio(
        self,
        operation: OperationDefinition,
        context: SubmitContext,
        model: ModelDefinition,
    ) -> str | None:
        """The shape of the job, in the words of the provider.

        The picture the clip is made of has the first word, and the
        shape the operator asked for has the second.
        """

        return self._aspect_ratio_of(operation, context.request, model, context)

    def _aspect_ratio_of(
        self,
        operation: OperationDefinition,
        request: JobSubmitRequest,
        model: ModelDefinition,
        context: SubmitContext | None,
    ) -> str | None:
        """The shape of the job, with or without a picture to read it from."""

        shapes = tuple(model.aspect_ratios)
        if not shapes:
            return None
        if context is not None:
            for binding in operation.inputs:
                if binding.role is not JobInputRole.START_FRAME:
                    continue
                staged = _staged_of(binding, context)
                if staged is None:
                    continue
                size = _picture_size(staged.path)
                if size is not None:
                    return _nearest_ratio(size, shapes)
        if request.width and request.height:
            return _nearest_ratio((int(request.width), int(request.height)), shapes)
        return model.default_aspect_ratio

    # -- the small things ---------------------------------------------------

    def _operation_for(self, capability: Any) -> OperationDefinition:
        """The operation a request asks for."""

        name = str(capability)
        operation = self._operations.get(name)
        if operation is None:
            raise StudioMacError(
                "unsupported_capability",
                friendly_message("unsupported_capability"),
                status=422,
                field="capability",
            )
        return operation

    @staticmethod
    def _model_of(
        operation: OperationDefinition, request: JobSubmitRequest
    ) -> ModelDefinition:
        """The model a request names, in the words of the provider."""

        engine = str(request.engine_id or "")
        for model in operation.models:
            if model.engine_id == engine:
                return model
        if engine and engine != "default":
            raise StudioMacError(
                "unsupported_capability",
                friendly_message("unsupported_capability"),
                status=422,
                field="engine_id",
            )
        return operation.models[0]

    @staticmethod
    def _duration_of(model: ModelDefinition, request: JobSubmitRequest) -> int:
        """The length of the job, in seconds."""

        if request.video_duration_s:
            duration = int(request.video_duration_s)
            if model.durations_s and duration not in model.durations_s:
                raise StudioMacError(
                    "invalid_request",
                    "That model does not support that clip length.",
                    status=422,
                    field="video_duration_s",
                    public=True,
                )
            return duration
        if DEFAULT_VIDEO_DURATION_S in model.durations_s:
            return int(DEFAULT_VIDEO_DURATION_S)
        if model.durations_s:
            return int(model.durations_s[0])
        return int(DEFAULT_VIDEO_DURATION_S)

    @staticmethod
    def _resolution_of(model: ModelDefinition, request: JobSubmitRequest) -> str | None:
        """The shape of the frame of the job.

        None when the model takes no shape: a provider that knows no
        resolution may not be sent one, and a resolution the model does
        not make is refused here.
        """

        if not model.resolutions:
            return None
        if request.video_resolution:
            resolution = str(request.video_resolution)
            if resolution not in model.resolutions:
                raise StudioMacError(
                    "invalid_request",
                    "That model does not support that resolution.",
                    status=422,
                    field="video_resolution",
                    public=True,
                )
            return resolution
        if request.width is not None and request.height is not None:
            resolution = f"{int(request.width)}x{int(request.height)}"
            if resolution not in model.resolutions:
                raise StudioMacError(
                    "invalid_request",
                    "That model does not support that picture size.",
                    status=422,
                    field="width",
                    public=True,
                )
            return resolution
        if DEFAULT_VIDEO_RESOLUTION in model.resolutions:
            return str(DEFAULT_VIDEO_RESOLUTION)
        return str(model.resolutions[0])

    @classmethod
    def _resolution_for(cls, model: ModelDefinition, context: SubmitContext) -> str | None:
        """The resolution of a job, with the shape of its picture when it
        names no size: an edit that follows its picture is sent at the
        model's size closest to that picture's shape, never the first one
        (a portrait came back square and stretched)."""

        request = context.request
        chosen = cls._resolution_of(model, request)
        if (not model.resolutions or request.video_resolution
                or (request.width is not None and request.height is not None)):
            return chosen
        shapes: list[tuple[str, float]] = []
        for name in model.resolutions:
            match = PICTURE_RESOLUTION.fullmatch(str(name))
            if match is not None and int(match.group(2)):
                shapes.append((str(name), int(match.group(1)) / int(match.group(2))))
        if not shapes:
            return chosen
        for item in context.inputs or ():
            path = getattr(item, "path", None)
            if not path:
                continue
            try:
                from PIL import Image

                with Image.open(path) as picture:
                    width, height = picture.size
            except Exception:  # noqa: BLE001 - not a picture: the next one
                continue
            if width and height:
                aim = width / height
                return min(shapes, key=lambda shape: abs(math.log(shape[1] / aim)))[0]
        return chosen

    @staticmethod
    def _size_of(
        model: ModelDefinition, request: JobSubmitRequest
    ) -> tuple[int, int]:
        """The size of the picture of the job, in pixels.

        A model that names its sizes gives them, and a request that
        names a size gives them. A job that names neither is made at
        the size the model may make.
        """

        resolution = DeclarativeHttpConnector._resolution_of(model, request)
        if resolution:
            match = PICTURE_RESOLUTION.fullmatch(resolution)
            if match is not None:
                return int(match.group(1)), int(match.group(2))
        if request.width and request.height:
            return int(request.width), int(request.height)
        return DEFAULT_PICTURE_SIZE

    def _url(self, path: str) -> str:
        """The address of a path of this provider."""

        return self._definition.base_url.rstrip("/") + path

    @staticmethod
    def _validate_prompt(model: ModelDefinition, prompt: str) -> None:
        """Refuse words longer than the selected provider model accepts."""

        limit = model.prompt_max_chars
        if limit is not None and len(prompt) > int(limit):
            raise StudioMacError(
                "invalid_request",
                f"The words may be at most {int(limit)} characters.",
                status=422,
                field="prompt",
                public=True,
            )

    @staticmethod
    def _validate_source_duration(
        model: ModelDefinition, context: SubmitContext
    ) -> None:
        """Apply model-specific bounds when the source length is known."""

        source = next(
            (
                item
                for item in context.inputs
                if item.role is JobInputRole.SOURCE_VIDEO
                and item.duration_s is not None
            ),
            None,
        )
        if source is None:
            return
        duration = float(source.duration_s)
        if (
            model.source_duration_min_s is not None
            and duration < float(model.source_duration_min_s)
        ):
            seconds = float(model.source_duration_min_s)
            shown = int(seconds) if seconds.is_integer() else seconds
            raise StudioMacError(
                "invalid_request",
                f"That source clip must be at least {shown} seconds long.",
                status=422,
                field="inputs",
                public=True,
            )
        if (
            model.source_duration_max_s is not None
            and duration > float(model.source_duration_max_s)
        ):
            seconds = float(model.source_duration_max_s)
            shown = int(seconds) if seconds.is_integer() else seconds
            raise StudioMacError(
                "invalid_request",
                f"That source clip must be at most {shown} seconds long.",
                status=422,
                field="inputs",
                public=True,
            )

    @staticmethod
    def _validate_inputs(
        operation: OperationDefinition, context: SubmitContext
    ) -> None:
        """The staged inputs match the roles and counts in the definition."""

        counts: dict[JobInputRole, int] = {}
        allowed = {binding.role: binding for binding in operation.inputs}
        for item in context.inputs:
            if item.role not in allowed:
                raise StudioMacError(
                    "invalid_request",
                    "That operation does not accept that input.",
                    status=422,
                    field="inputs",
                    public=True,
                )
            counts[item.role] = counts.get(item.role, 0) + 1
        for role, binding in allowed.items():
            count = counts.get(role, 0)
            if binding.required and count == 0:
                raise StudioMacError(
                    "invalid_request",
                    "That input of the job is missing.",
                    status=422,
                    field="inputs",
                    public=True,
                )
            if count > binding.max_count:
                raise StudioMacError(
                    "invalid_request",
                    "That operation has too many inputs of one kind.",
                    status=422,
                    field="inputs",
                    public=True,
                )
    def _usage(
        self, operation: OperationDefinition, document: Mapping[str, Any] | None
    ) -> int | None:
        """The price the provider reports, in whole ticks."""

        if operation.usage_cost_selector is None:
            return None
        if operation.cost_model is None:
            # A provider whose price is unknown reports nothing: the
            # money of this studio counts such a job as nothing.
            return None
        raw = self._select(document, operation.usage_cost_selector)
        if isinstance(raw, bool):
            return None
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return None
        return value if value >= 0 else None

    @staticmethod
    def _select(document: Mapping[str, Any] | None, selector: str) -> Any:
        """One value of the answer of the provider."""

        return select_value(document, selector)

    @staticmethod
    def _provider_said(document: Mapping[str, Any] | None) -> str:
        """What the provider said about the failure, in its own words.

        Only a plain sentence is taken. A list, a map or an empty value
        says nothing that may be shown, and is passed by.
        """

        for selector in ("error.message", "error", "failure_reason", "message"):
            value = select_value(document, selector)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""


# -- the helpers ---------------------------------------------------------------


def _flag_of(value: Any) -> bool | None:
    """What a value says about a thing, when it says anything at all.

    A switch may be written as a switch or as a word. A number says
    nothing here: it may be a count of something else. None means that
    the answer said nothing about it.
    """

    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "yes"):
            return True
        if text in ("false", "no"):
            return False
    return None


def _catalog_entries(
    document: Mapping[str, Any], catalog: ModelCatalog
) -> list[dict[str, Any]]:
    """The models of an answer, read and made plain.

    Every model has a name, and two models with the same name are a
    refusal: the studio would not know which one it is talking about.
    A price that is not a number is no price, and a model without one
    keeps the price of the manifest.
    """

    raw = select_value(document, catalog.collection_selector)
    if not isinstance(raw, list):
        raise StudioMacError(
            "provider_schema_error",
            friendly_message("provider_schema_error"),
            status=422,
        )
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, Mapping):
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        model_id = _text_of(select_value(item, catalog.id_selector))
        if not model_id or model_id in seen:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        seen.add(model_id)
        label = ""
        if catalog.label_selector is not None:
            label = _text_of(select_value(item, catalog.label_selector))
        kind = ""
        if catalog.type_selector is not None:
            kind = _text_of(select_value(item, catalog.type_selector))
        price: int | None = None
        for selector in catalog.price_selectors:
            amount = _price_of(select_value(item, selector))
            if amount is not None:
                price = usd_to_ticks(amount)
                break
        available = True
        if catalog.available_selector is not None:
            said = _flag_of(select_value(item, catalog.available_selector))
            if said is not None:
                available = said
        found.append(
            {
                "id": model_id,
                "label": label or model_id,
                "type": kind,
                "price_ticks": price,
                "available": available,
            }
        )
    return found


def _remove(path: Path) -> None:
    """Take a half-written file away."""

    try:
        Path(path).unlink()
    except OSError:
        pass


def _content_type_for(path: Path) -> str:
    """The kind of media a file holds, by the name it was written with."""

    suffix = Path(path).suffix.lower()
    for kind, extension in EXTENSIONS.items():
        if extension == suffix:
            return kind
    return "application/octet-stream"


def _incoming_media(folder: object) -> tuple[Path, str] | None:
    """The answer a finished job already wrote, when it is there.

    The file is named ``.incoming-0`` and the extension says what it
    holds. A file that is still being written carries the name of a
    part and is never taken for a finished answer.
    """

    if not folder:
        return None
    try:
        candidates = sorted(Path(str(folder)).glob(".incoming-*"))
    except OSError:
        return None
    for path in candidates:
        if path.name.endswith(PART_SUFFIX):
            continue
        try:
            if not path.is_file() or path.stat().st_size <= 0:
                continue
        except OSError:
            continue
        return path, _content_type_for(path)
    return None


def _media_is_allowed(content_type: str, kinds: tuple[str, ...]) -> bool:
    """Whether a kind of media may be taken."""

    kind = str(content_type or "").strip().lower()
    if not kind:
        return False
    for allowed in kinds:
        wanted = str(allowed or "").strip().lower()
        if wanted.endswith("/*") and kind.startswith(wanted[:-1]):
            return True
        if kind == wanted:
            return True
    return False


def _with_request_id(path: str, request_id: str) -> str:
    """The path of a job, with its name at the end of it.

    The name of the job is a plain token, and it is put into the path
    as one step that is escaped.
    """

    return str(path).rstrip("/") + "/" + quote(str(request_id or ""), safe="")


def _render_value(value: Any, resolve: Callable[[str], Any]) -> Any:
    """Fill in the placeholders of a template.

    A placeholder is the whole of a string. A string that holds a brace
    in the middle of it is a refusal: there is no interpolation here.
    A value that is not there takes its member with it.
    """

    if isinstance(value, str):
        name = placeholder_of(value)
        if name is None:
            if "{" in value or "}" in value:
                raise StudioMacError(
                    "invalid_request",
                    "That template of this provider is not right.",
                    status=422,
                )
            return value
        resolved = resolve(name)
        return _OMIT if resolved is None else resolved
    if isinstance(value, dict):
        rendered: dict[str, Any] = {}
        for key, item in value.items():
            found = _render_value(item, resolve)
            if found is _OMIT:
                continue
            rendered[str(key)] = found
        return rendered
    if isinstance(value, list):
        items: list[Any] = []
        for item in value:
            found = _render_value(item, resolve)
            if found is _OMIT:
                continue
            items.append(found)
        return items
    return value


def _binding_of(operation: OperationDefinition, role: JobInputRole) -> Any | None:
    """The binding of a role, when the operation has one."""

    for binding in operation.inputs:
        if binding.role is role:
            return binding
    return None


def _staged_of(binding: Any, context: SubmitContext) -> Any | None:
    """The staged input of a binding, when there is one."""

    for item in context.inputs:
        if item.role is binding.role:
            return item
    return None


def _staged_list_of(binding: Any, context: SubmitContext) -> list[Any]:
    """The staged inputs of a binding, in the order they were picked."""

    found = [item for item in context.inputs if item.role is binding.role]
    return sorted(found, key=lambda item: int(item.ordinal))


def _ref_bounds(operation: OperationDefinition) -> tuple[int, int]:
    """How many inputs a job of this operation may carry."""

    minimum = 0
    maximum = 0
    for binding in operation.inputs:
        maximum += int(binding.max_count)
        if binding.required:
            minimum += 1
    return minimum, maximum


def _picture_sizes_of(
    operation: OperationDefinition, engine_id: str
) -> tuple[SizeSpec, ...]:
    """The exact picture sizes declared by one provider engine.

    The existing picture picker understands sizes as a shape and a tier.
    A provider that names one square, portrait and landscape resolution
    can therefore use the ordinary shape row: its three exact sizes are
    marked proven because the provider declared that it accepts them.

    A declaration that cannot be represented without guessing (a video
    name, or two resolutions of the same shape) stays out of the picture
    picker and keeps the previous provider-specific controls.
    """

    if operation.media_type.value != "image":
        return ()
    rows: list[SizeSpec] = []
    seen_pixels: set[tuple[int, int]] = set()
    seen_shapes: set[str] = set()
    for model in operation.models:
        if model.engine_id != engine_id:
            continue
        for name in model.resolutions:
            match = PICTURE_RESOLUTION.fullmatch(name)
            if match is None:
                return ()
            width, height = (int(match.group(1)), int(match.group(2)))
            pixels = (width, height)
            if pixels in seen_pixels:
                continue
            shape = (
                "square"
                if width == height
                else ("portrait" if height > width else "landscape")
            )
            if shape in seen_shapes:
                return ()
            seen_pixels.add(pixels)
            seen_shapes.add(shape)
            rows.append(
                SizeSpec(
                    width=width,
                    height=height,
                    proven=True,
                    shape=shape,
                    tier="standard",
                )
            )
    return tuple(rows)


def _provider_prompt(
    operation: OperationDefinition,
    request: JobSubmitRequest,
    overrides: Mapping[str, str] | None = None,
) -> str:
    """The words the provider is sent.

    A cloud Replace has no mask of its own, so the person to replace is
    named in the words: the sentence leads them when the operator said
    who. The browser sends who and the words apart; only here are they
    joined.
    """

    prompt = str(request.prompt or "")
    who = str(request.replace_who or "").strip()
    if not who or operation.operation.value != "replace":
        return prompt
    from studio_mac.editable_prompts import effective_prompt, render
    return render(effective_prompt(overrides, "recipe.cloud_replace"), target=who, prompt=prompt).strip()


def _capability_of(
    definition: ProviderDefinition, operation: OperationDefinition, custom: bool
) -> CapabilitySpec:
    """The capability of one operation, as the registry reads it."""

    models = tuple(
        ModelSpec(
            id=model.id,
            engine_id=model.engine_id,
            durations_s=tuple(model.durations_s),
            resolutions=tuple(model.resolutions),
            aspect_ratios=tuple(model.aspect_ratios),
            prompt_max_chars=model.prompt_max_chars,
            source_duration_min_s=model.source_duration_min_s,
            source_duration_max_s=model.source_duration_max_s,
            sound_choice=model.sound_choice,
            max_reference_images=model.max_reference_images,
            voices=tuple(model.voices),
            max_voices=model.max_voices,
            prompt_reference_style=model.prompt_reference_style,
        )
        for model in operation.models
    )
    minimum, maximum = _ref_bounds(operation)
    engines: list[EngineSpec] = []
    seen: set[str] = set()
    for model in operation.models:
        if model.engine_id in seen:
            continue
        seen.add(model.engine_id)
        engines.append(
            EngineSpec(
                id=model.engine_id,
                label=model.label or model.engine_id,
                capabilities=frozenset({operation.operation.value}),
                sizes=_picture_sizes_of(operation, model.engine_id),
                min_refs=minimum,
                max_refs=maximum,
                flavor=model.flavor,
            )
        )
    return CapabilitySpec(
        id=operation.operation.value,
        media_type=operation.media_type,
        min_refs=minimum,
        max_refs=maximum,
        engines=tuple(engines),
        operation=operation.operation,
        required_roles=frozenset(
            binding.role for binding in operation.inputs if binding.required
        ),
        optional_roles=frozenset(
            binding.role for binding in operation.inputs if not binding.required
        ),
        input_slots=tuple(
            InputSlot(
                role=binding.role,
                required=bool(binding.required),
                max_count=int(binding.max_count),
                max_seconds=binding.max_seconds,
            )
            for binding in operation.inputs
        ),
        max_reference_images=sum(
            int(binding.max_count)
            for binding in operation.inputs
            if binding.role in IMAGE_ROLES
        ),
        max_reference_videos=sum(
            int(binding.max_count)
            for binding in operation.inputs
            if binding.role in VIDEO_ROLES
        ),
        models=models,
        submission_mode=operation.submission_mode,
        cost_formula=(
            operation.cost_model.to_cost_formula()
            if operation.cost_model is not None
            else None
        ),
        download_policy=RegistryDownloadPolicy(
            allowed_hosts=frozenset(operation.download_policy.allowed_hosts),
            max_bytes=int(operation.download_policy.max_bytes),
        ),
        moderation=ModerationInfo(
            provider_may_refuse=True,
            note="Provider refusals are reported as connector_declined.",
        ),
        cost_model_required=custom,
        cost_unknown=bool(
            definition.cost_unknown and operation.cost_model is None
        ),
        prompt_required=operation.prompt_required,
    )


def _spec_of(
    definition: ProviderDefinition, secret: str, custom: bool
) -> ConnectorSpec:
    """The public state of the provider."""

    capabilities = tuple(
        _capability_of(definition, operation, custom)
        for operation in definition.operations
    )
    configured = bool(secret) and definition.enabled
    return ConnectorSpec(
        id=definition.id,
        label=definition.display_name,
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=capabilities,
        configured=configured,
        enabled=definition.enabled,
        key_present=bool(secret),
        concurrency=int(definition.max_parallel),
        poll_timeout_s=float(definition.timeout_s),
        cost_hint=(
            "Cost unknown — counted as $0 toward spend caps."
            if any(capability.cost_unknown for capability in capabilities)
            else None
        ),
        latency_hint=None,
        health=ConnectorState.ACTIVE if configured else ConnectorState.NOT_SET_UP,
        health_reason=None if configured else DISABLED_REASON,
    )
