"""The Meta Muse service: pictures, SAM cut-outs, and words from a sound.

The older Muse picture routes retain their existing assumed schema.  The
``cutout`` capability is separate and follows Meta's documented SAM 3.1
Responses API schema and the official Meta-SAM mask codec.

The service stays off until it has BOTH a key and an explicit switch. The
key comes from one environment variable only, and it never travels in a log
line or in an error message.

There are two ways of asking for a picture:

* from words alone: a JSON body to ``/images/generations``;
* with reference pictures: a multipart body to ``/images/edits``, where every
  reference travels under the field name ``image``.

The service also reads a sound and answers with its words: a multipart body
to ``/asr/transcribe``, carrying the sound of the job and the model that
reads it. The sound is read on this Mac first - one channel of 24 kHz, as a
wav - and a sound that is longer than the service reads is refused before
anything is sent.

The pictures leave this Mac, and so do the sounds: this connector is in the
off-box class: the runner asks the operator before anything is sent.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import json
import os
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

import httpx
from pydantic import SecretStr

from studio_mac.config import Settings
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    StagedInput,
    SubmitContext,
    SubmitResult,
    provider_error,
)
from studio_mac.connectors.images import as_png
from studio_mac.connectors.sam_mask_codec import (
    InvalidSegmentationMaskError,
    SegmentationMask,
    decode_mask_to_raster,
)
from studio_mac.errors import StudioMacError, friendly_message, sanitize_exception
from studio_mac.ffmpeg_tools import (
    FFMPEG_TIMEOUT_S,
    TRANSCRIBE_SAMPLE_RATE,
    ffmpeg_binary,
    run_ffmpeg,
    sound_arguments,
    wav_duration_s,
)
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
    EngineSpec,
    InputSlot,
    ModelSpec,
    SubmissionMode,
)
from studio_mac.safe_http import UnsafeTarget, pinned_send
from studio_mac.sizes import PROVEN_ALL, table_sizes
from studio_mac.video_costs import usd_to_ticks

LOGGER = get_logger("studio_mac.connectors.meta_muse")

#: The one environment variable the key may come from.
API_KEY_ENV = "MODEL_API_KEY"

#: The reason a Mac without a key or without the switch gives.
DISABLED_REASON = "Needs a Muse (Meta) key"

#: The most reference pictures one edit may carry. It is the limit of the
#: studio itself.
MAX_REFERENCES = 3

#: The field every reference picture travels under. The field is repeated
#: once per picture, and the provider reads them in that order.
REFERENCE_FIELD = "image"

#: The media type of the reference pictures, by the name they are staged
#: under. A picture the studio does not know is sent as a PNG.
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

#: The documented SAM request and the engine id this studio publishes.
SAM_MODEL = "sam-3.1"
SAM_ENGINE_ID = "sam_3_1"
SAM_PATH = "/responses"

#: SAM is $2.50 per 1,000 images: $0.0025, in ten-billionths of a dollar.
CUTOUT_FIXED_TICKS = 25_000_000

#: Mask replies can be much larger than ordinary JSON, while remaining bounded.
MAX_SAM_RESPONSE_BYTES = 128 * 1024 * 1024

#: A noun phrase is deliberately short; this is not a general prompt box.
MAX_CUTOUT_PHRASE_CHARS = 200


@dataclass(frozen=True, slots=True)
class SamMaskRecord:
    """One object mask and its place in the source picture."""

    object_id: str
    left: int
    top: int
    right: int
    bottom: int
    source_width: int
    source_height: int
    mask: SegmentationMask


#: The route that turns a sound into words.
TRANSCRIBE_PATH = "/asr/transcribe"

#: The model that reads a sound.
TRANSCRIBE_MODEL = "muse-voice-transcribe-1.0"

#: The name of the engine that reads a sound.
TRANSCRIBE_ENGINE = "muse_voice_transcribe"

#: The name of the capability that reads a sound.
TRANSCRIBE_CAPABILITY = "speech_to_text"

#: The name of the file the sound of the job is read into.
SOUND_NAME = "sound.wav"

#: The name of the file the words of the job are written to.
WORDS_NAME = ".incoming-0.txt"

#: The longest sound the service reads, in seconds.
MAX_SOUND_S = 600

#: What an hour of sound costs, in dollars.
PRICE_PER_HOUR_USD = 0.18

#: What the screen says when the sound is longer than the service reads.
#: The sound is refused before it is sent, and it is said in plain words.
TOO_LONG = "Words works on up to 10 minutes of sound."

#: What the longest sound costs, in ticks. The guard holds this much
#: before the sound is sent.
MAX_SOUND_TICKS = usd_to_ticks(
    str(Decimal(str(PRICE_PER_HOUR_USD)) * Decimal(MAX_SOUND_S) / Decimal(3600))
)


class MetaMuseConnector:
    """The Meta Muse service: pictures, and the words of a sound."""

    #: Where the service lives. The picture routes hang under it.
    BASE_URL = "https://api.meta.ai/v1"

    #: The model that draws.
    MODEL = "muse-image-1.0"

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
        ffmpeg: str | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._api_key = api_key
        self._enabled = bool(enabled)
        self._base = (base_url or self.BASE_URL).strip().rstrip("/")
        self._model = (model or self.MODEL).strip()
        self._timeout_s = float(timeout_s) if timeout_s else 1800.0
        self._ffmpeg = ffmpeg or ffmpeg_binary() or ""
        self._pictures: dict[str, str] = {}
        self._cutouts: dict[str, tuple[Path, Path]] = {}
        #: The words of each job, by job id.
        self._words: dict[str, dict[str, Any]] = {}
        self._spec = _muse_spec(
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
        self._spec = _muse_spec(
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
        """Ask the provider for a picture, or for the words of a sound."""

        self._require_configured()
        if str(context.request.capability) == "cutout":
            return await self._submit_cutout(context)
        if str(context.request.capability) == TRANSCRIBE_CAPABILITY:
            return await self._transcribe(context)
        key = self._key()
        references = [
            item.path
            for item in context.inputs
            if item.role
            in (JobInputRole.REFERENCE_IMAGE, JobInputRole.REFERENCE_IMAGES)
        ][:MAX_REFERENCES]
        try:
            if references:
                response = await pinned_send(
                    self._client,
                    "POST",
                    f"{self._base}{self.EDITS_PATH}",
                    data=_build_assumed_muse_edit_fields(context.request, self._model),
                    files=_reference_files_for_upload(references),
                    headers={"Authorization": f"Bearer {key}"},
                    timeout_s=self._timeout_s,
                )
            else:
                response = await pinned_send(
                    self._client,
                    "POST",
                    f"{self._base}{self.GENERATIONS_PATH}",
                    json_body=_build_assumed_muse_request(context.request, self._model),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {key}",
                    },
                    timeout_s=self._timeout_s,
                )
        except UnsafeTarget as exc:
            LOGGER.error("muse image call refused: reason=%s", exc.kind)
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except httpx.TimeoutException as exc:
            LOGGER.error("muse image call timed out: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error("muse image call failed: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        document = _document_of(response)
        if response.status_code >= 400:
            LOGGER.error(
                "muse image call refused: status=%s", response.status_code
            )
            raise provider_error(response.status_code, document)
        if document is None:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        try:
            picture = _parse_assumed_muse_response(document)
        except ValueError as exc:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            ) from exc
        if not picture:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        self._pictures[context.job_id] = picture
        return SubmitResult(external_id=context.job_id)

    async def _submit_cutout(self, context: SubmitContext) -> SubmitResult:
        """Ask SAM 3.1 for masks, then make the two local PNG results."""

        phrase = _cutout_phrase(context.request.prompt)
        sources = [
            item.path
            for item in context.inputs
            if item.role
            in (JobInputRole.REFERENCE_IMAGE, JobInputRole.REFERENCE_IMAGES)
        ]
        if len(sources) != 1:
            raise StudioMacError(
                "reference_count",
                friendly_message("reference_count"),
                status=422,
                field="inputs",
            )
        picture = await asyncio.to_thread(_picture_as_png, sources[0])
        body = _build_sam_request(phrase, picture)
        try:
            response = await pinned_send(
                self._client,
                "POST",
                f"{self._base}{SAM_PATH}",
                json_body=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._key()}",
                },
                timeout_s=self._timeout_s,
                max_response_bytes=MAX_SAM_RESPONSE_BYTES,
            )
        except UnsafeTarget as exc:
            LOGGER.error("muse cut-out call refused: reason=%s", exc.kind)
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except httpx.TimeoutException as exc:
            LOGGER.error("muse cut-out call timed out: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error("muse cut-out call failed: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc

        document = _document_of(response)
        if response.status_code >= 400:
            LOGGER.error("muse cut-out call refused: status=%s", response.status_code)
            raise provider_error(response.status_code, document)
        if document is None:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        try:
            output = _sam_output_text(document)
            records = _parse_sam_masks(output)
        except (InvalidSegmentationMaskError, ValueError) as exc:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            ) from exc
        if not records:
            raise StudioMacError(
                "nothing_found",
                friendly_message("nothing_found"),
                status=422,
                public=True,
            )
        files = await asyncio.to_thread(
            _write_cutout_results, picture, records, context.artifact_dir
        )
        self._cutouts[context.job_id] = files
        return SubmitResult(external_id=context.job_id)

    # -- the words ----------------------------------------------------------

    async def _transcribe(self, context: SubmitContext) -> SubmitResult:
        """Read the sound of the job and answer with its words.

        The sound is read on this Mac first: the service takes one
        channel of 24 kHz, and a sound that is longer than it reads is
        refused here, before anything is sent.
        """

        if not self._ffmpeg:
            raise StudioMacError(
                "connector_not_configured",
                "This Mac has no ffmpeg, so the sound cannot be read.",
                status=409,
                public=True,
            )
        source = self._one_sound(context)
        folder = Path(context.artifact_dir)
        folder.mkdir(parents=True, exist_ok=True)
        sound = folder / SOUND_NAME
        code = await run_ffmpeg(
            sound_arguments(
                self._ffmpeg,
                Path(source.path),
                sound,
                sample_rate=TRANSCRIBE_SAMPLE_RATE,
                # The sound is cut one second past the limit: a sound
                # that is too long is known by the length of the file
                # that was made, and nothing longer is ever written.
                limit_s=MAX_SOUND_S + 1,
            ),
            timeout_s=FFMPEG_TIMEOUT_S,
        )
        if code != 0 or not sound.is_file():
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        length_s = wav_duration_s(sound)
        if length_s is None:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        if length_s > MAX_SOUND_S:
            raise StudioMacError(
                "invalid_request", TOO_LONG, status=422, field="inputs", public=True
            )
        key = self._key()
        try:
            response = await pinned_send(
                self._client,
                "POST",
                f"{self._base}{TRANSCRIBE_PATH}",
                files=_transcribe_files(sound),
                headers={"Authorization": f"Bearer {key}"},
                timeout_s=self._timeout_s,
            )
        except UnsafeTarget as exc:
            LOGGER.error("muse words call refused: reason=%s", exc.kind)
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except httpx.TimeoutException as exc:
            LOGGER.error("muse words call timed out: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            LOGGER.error("muse words call failed: %s", sanitize_exception(exc))
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        document = _document_of(response)
        if response.status_code >= 400:
            LOGGER.error("muse words call refused: status=%s", response.status_code)
            raise provider_error(response.status_code, document)
        if document is None:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            )
        try:
            words = _parse_words(document)
        except ValueError as exc:
            raise StudioMacError(
                "provider_schema_error",
                friendly_message("provider_schema_error"),
                status=422,
            ) from exc
        if not words["duration_ms"]:
            # The service did not say how long the sound it read was. This
            # Mac measured it, and the price is the price of the sound.
            words["duration_ms"] = int(length_s * 1000)
        self._words[context.job_id] = words
        return SubmitResult(external_id=context.job_id)

    def _one_sound(self, context: SubmitContext) -> StagedInput:
        """The one sound or one clip of the job."""

        items = [
            item
            for item in context.inputs
            if item.role in (JobInputRole.AUDIO, JobInputRole.SOURCE_VIDEO)
        ]
        if len(items) != 1:
            raise StudioMacError(
                "invalid_request",
                "Words takes one sound or one clip.",
                status=422,
                field="inputs",
                public=True,
            )
        return items[0]

    # -- the poll -----------------------------------------------------------

    async def poll(self, external_id: str) -> PollResult:
        """The provider answered in one go: the answer is already here."""

        if self._cutouts.get(external_id):
            return PollResult(state=JobState.COMPLETED, result={"pictures": 2})
        words = self._words.get(external_id)
        if words is not None:
            ticks = words_ticks(words.get("duration_ms"))
            return PollResult(
                state=JobState.COMPLETED,
                result={
                    "text": words_text(words),
                    "transcript": words.get("transcript"),
                    "turns": words.get("turns"),
                    "duration_ms": words.get("duration_ms"),
                },
                # The service says what the sound cost: it says how long
                # the sound it read was.
                usage_cost_ticks=ticks,
                provider_cost_in_usd_ticks=ticks,
                cost_source="provider",
            )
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
        """The answer of the provider, written into the job's own folder."""

        cutout = self._cutouts.pop(external_id, None)
        if cutout is not None:
            return FetchResult(
                files=cutout,
                mime_types=("image/png", "image/png"),
                result=dict(result or {}),
            )
        words = self._words.pop(external_id, None)
        if words is not None:
            # The words are a text file: the operator may keep them.
            destination.mkdir(parents=True, exist_ok=True)
            path = destination / WORDS_NAME
            path.write_text(words_text(words), encoding="utf-8")
            return FetchResult(
                files=(path,), mime_types=("text/plain",), result=dict(result or {})
            )
        picture = self._pictures.pop(external_id, "")
        if not picture:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        try:
            data = base64.b64decode(picture, validate=False)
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
        self._cutouts.pop(external_id, None)
        self._words.pop(external_id, None)

    def _require_configured(self) -> None:
        """Refuse a call to a service this Mac has not turned on."""

        if not self._configured():
            raise StudioMacError(
                "connector_not_configured",
                friendly_message("connector_not_configured"),
                status=409,
            )


# -- the words ----------------------------------------------------------------


def _transcribe_files(sound: Path) -> list[tuple[str, Any]]:
    """The two parts of the body: the request and the sound.

    The request travels as a part of its own, with the type of JSON, and
    the sound travels as the file it is. The key never travels here: it
    is in the head of the call, and nowhere else.
    """

    request = json.dumps(
        {"model": TRANSCRIBE_MODEL, "mode": "PUSH_TO_TALK", "audioEncoding": "WAV"}
    ).encode("utf-8")
    return [
        ("request", (None, request, "application/json")),
        ("audio", (sound.name, sound.read_bytes(), "audio/wav")),
    ]


def _parse_words(document: Mapping[str, Any]) -> dict[str, Any]:
    """The words of the answer, and the turns they are in.

    Only the words are read: the answer of the service is never shown
    as it is, and a refusal is told apart by its code.
    """

    turns: list[dict[str, Any]] = []
    raw_turns = document.get("turns")
    for item in raw_turns if isinstance(raw_turns, list) else []:
        if not isinstance(item, Mapping):
            continue
        text = _text_of(item.get("transcript"))
        if not text:
            continue
        turns.append(
            {
                "start_ms": _whole_number(item.get("startMs")),
                "end_ms": _whole_number(item.get("endMs")),
                "speaker": _text_of(item.get("speaker")),
                "text": text,
            }
        )
    transcript = _text_of(document.get("transcript"))
    if not transcript and not turns:
        raise ValueError("the provider answered without words")
    return {
        "transcript": transcript,
        "turns": turns,
        "duration_ms": _whole_number(document.get("audioDurationMs")),
    }


def words_text(words: Mapping[str, Any]) -> str:
    """The words of a job, as they are shown and as they are saved.

    One line per turn, with the time it began, when the service found
    more than one turn: a sound with two people in it is read as two
    lines and not as one wall of words.
    """

    turns = words.get("turns")
    turns = turns if isinstance(turns, list) else []
    if len(turns) < 2:
        return str(words.get("transcript") or "").strip()
    return "\n".join(_turn_line(turn) for turn in turns)


def words_ticks(duration_ms: Any) -> int:
    """What the words cost, in ticks: the price of the sound that was read.

    The service charges for the sound it heard, and it says how long
    that sound was.
    """

    hours = Decimal(_whole_number(duration_ms)) / Decimal(3_600_000)
    return usd_to_ticks(str(hours * Decimal(str(PRICE_PER_HOUR_USD))))


def _turn_line(turn: Any) -> str:
    """One turn of the sound, as one line."""

    if not isinstance(turn, Mapping):
        return ""
    stamp = _stamp_of(turn.get("start_ms"))
    speaker = str(turn.get("speaker") or "").strip()
    text = str(turn.get("text") or "").strip()
    if speaker:
        return f"[{stamp}] {speaker}: {text}"
    return f"[{stamp}] {text}"


def _stamp_of(milliseconds: Any) -> str:
    """The time of a turn, as minutes and seconds."""

    seconds = _whole_number(milliseconds) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def _whole_number(value: Any) -> int:
    """A whole number, or nothing."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(0, int(value))


def _text_of(value: Any) -> str:
    """A piece of text, or nothing."""

    return value.strip() if isinstance(value, str) else ""


# -- the assumed schema ------------------------------------------------------


def _build_assumed_muse_request(
    request: JobSubmitRequest, model: str
) -> dict[str, Any]:
    """The body this connector sends when there is no reference picture."""

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    body: dict[str, Any] = {
        "model": model,
        "prompt": request.prompt,
        "n": 1,
    }
    if request.width is not None and request.height is not None:
        body["size"] = f"{int(request.width)}x{int(request.height)}"
    return body


def _build_assumed_muse_edit_fields(
    request: JobSubmitRequest, model: str
) -> dict[str, str]:
    """The text fields of the multipart body that carries reference pictures."""

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    fields: dict[str, str] = {
        "model": model,
        "prompt": request.prompt,
        "n": "1",
    }
    if request.width is not None and request.height is not None:
        fields["size"] = f"{int(request.width)}x{int(request.height)}"
    return fields


def _parse_assumed_muse_response(data: Mapping[str, Any]) -> str:
    """The picture out of the provider's answer."""

    # ASSUMED PROVIDER SCHEMA: replace only this function after verifying
    # the provider's current official API documentation.
    items = data.get("data")
    if not isinstance(items, list) or not items:
        raise ValueError("the provider answered without a picture")
    first = items[0]
    if not isinstance(first, Mapping):
        raise ValueError("the provider answered without a picture")
    picture = first.get("b64_json")
    if not isinstance(picture, str) or not picture.strip():
        raise ValueError("the provider answered without a picture")
    return picture.strip()


# -- SAM 3.1 cut out ---------------------------------------------------------


_FRAME_PATTERN = re.compile(r"^<(?P<frame>[0-9]+)f(?:;[^>]*)?>")
_OBJECT_PATTERN = re.compile(r"[0-9]+")
_TOKEN_PATTERN = re.compile(
    r"<\|(?P<name>[A-Za-z][A-Za-z0-9_.-]*)(?:;(?P<body>[^<>|]*))?\|>"
)


def _cutout_phrase(value: str) -> str:
    """A short noun phrase fit for the SAM text prompt."""

    phrase = str(value or "").strip()
    if not phrase or len(phrase) > MAX_CUTOUT_PHRASE_CHARS or "\n" in phrase:
        raise StudioMacError(
            "invalid_request",
            "Say what to cut out in a short phrase.",
            status=422,
            field="prompt",
            public=True,
        )
    return phrase


def _picture_as_png(path: Path) -> bytes:
    """Read the staged source once, orient it, and make the documented data PNG."""

    from PIL import Image, ImageOps

    try:
        with Image.open(path) as opened:
            picture = ImageOps.exif_transpose(opened).convert("RGBA")
        output = io.BytesIO()
        picture.save(output, format="PNG")
        return output.getvalue()
    except Exception as exc:  # noqa: BLE001 - an unreadable staged picture
        raise StudioMacError(
            "unsupported_media_type",
            friendly_message("unsupported_media_type"),
            status=415,
        ) from exc


def _build_sam_request(phrase: str, picture: bytes) -> dict[str, Any]:
    """The documented non-streaming SAM 3.1 Responses request."""

    encoded = base64.b64encode(picture).decode("ascii")
    return {
        "model": SAM_MODEL,
        "stream": False,
        "input": [
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": phrase},
                    {
                        "type": "input_image",
                        "image_url": f"data:image/png;base64,{encoded}",
                    },
                ],
            }
        ],
        "metadata": {"mask_encoding": "lossless"},
    }


def _sam_output_text(document: Mapping[str, Any]) -> str:
    """The one output-text lane of a non-streaming Responses answer."""

    output = document.get("output")
    if not isinstance(output, list):
        raise ValueError("the provider answered without output")
    texts: list[str] = []
    found = False
    for item in output:
        if not isinstance(item, Mapping):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, Mapping) or part.get("type") != "output_text":
                continue
            text = part.get("text")
            if not isinstance(text, str):
                raise ValueError("the output text was not text")
            found = True
            texts.append(text)
    if not found:
        raise ValueError("the provider answered without output text")
    return "".join(texts)


def _fields_of(body: str) -> dict[str, str]:
    """Token fields by key; payload values are never treated as patterns."""

    fields: dict[str, str] = {}
    for part in body.split(";"):
        if not part:
            continue
        key, separator, value = part.partition("=")
        key = key.strip()
        if not separator or not key or key in fields:
            raise ValueError("a SAM token field was malformed")
        fields[key] = value.strip()
    return fields


def _integer_field(fields: Mapping[str, str], name: str, *, unsigned: bool) -> int:
    value = fields.get(name)
    pattern = r"[0-9]+" if unsigned else r"-?[0-9]+"
    if not isinstance(value, str) or re.fullmatch(pattern, value) is None:
        raise ValueError("a SAM integer field was malformed")
    return int(value)


def _record_of(object_id: str, tokens: Mapping[str, str]) -> SamMaskRecord:
    """One box and mask pair from the token grammar."""

    if set(tokens) != {"box", "mask"}:
        raise ValueError("a SAM object needs one box and one mask")
    box = _fields_of(tokens["box"])
    mask_fields = _fields_of(tokens["mask"])
    left = _integer_field(box, "x1", unsigned=False)
    top = _integer_field(box, "y1", unsigned=False)
    inclusive_right = _integer_field(box, "x2", unsigned=False)
    inclusive_bottom = _integer_field(box, "y2", unsigned=False)
    source_width = _integer_field(box, "w", unsigned=True)
    source_height = _integer_field(box, "h", unsigned=True)
    if (
        source_width <= 0
        or source_height <= 0
        or left < 0
        or top < 0
        or inclusive_right < left
        or inclusive_bottom < top
        or inclusive_right >= source_width
        or inclusive_bottom >= source_height
    ):
        raise ValueError("a SAM box was outside the source picture")
    if _integer_field(mask_fields, "x", unsigned=False) != 0:
        raise ValueError("a SAM mask had a nonzero x offset")
    if _integer_field(mask_fields, "y", unsigned=False) != 0:
        raise ValueError("a SAM mask had a nonzero y offset")
    data = mask_fields.get("data")
    if not isinstance(data, str):
        raise ValueError("a SAM mask had no data")
    dimensions = data.split(",", 2)
    if len(dimensions) != 3:
        raise ValueError("a SAM mask tuple was malformed")
    if re.fullmatch(r"[0-9]+", dimensions[0]) is None:
        raise ValueError("a SAM mask height was malformed")
    if re.fullmatch(r"[0-9]+", dimensions[1]) is None:
        raise ValueError("a SAM mask width was malformed")
    mask_height = int(dimensions[0])
    mask_width = int(dimensions[1])
    payload = dimensions[2]
    right = inclusive_right + 1
    bottom = inclusive_bottom + 1
    if mask_width != right - left or mask_height != bottom - top:
        raise ValueError("a SAM mask did not fit its box")
    if not payload or payload[0] not in ("~", "!"):
        raise ValueError("a SAM mask encoding was not supported")
    mask = SegmentationMask(
        encoding="lossless" if payload[0] == "~" else "one_bit",
        payload=payload,
        width=mask_width,
        height=mask_height,
    )
    # Decode now as structural validation; composition decodes the same record.
    decode_mask_to_raster(mask)
    return SamMaskRecord(
        object_id=object_id,
        left=left,
        top=top,
        right=right,
        bottom=bottom,
        source_width=source_width,
        source_height=source_height,
        mask=mask,
    )


def _parse_sam_masks(output: str) -> tuple[SamMaskRecord, ...]:
    """Parse the documented one-frame SAM object grammar."""

    text = str(output or "").strip()
    if not text:
        return ()
    frame = _FRAME_PATTERN.match(text)
    if frame is None or int(frame.group("frame")) != 0:
        raise ValueError("an image SAM answer needs frame zero")
    position = frame.end()
    records: list[SamMaskRecord] = []
    while position < len(text):
        if text[position] == ",":
            position += 1
        object_match = _OBJECT_PATTERN.match(text, position)
        if object_match is None:
            raise ValueError("a SAM object id was malformed")
        object_id = object_match.group(0)
        position = object_match.end()
        tokens: dict[str, str] = {}
        while position < len(text) and text.startswith("<|", position):
            token = _TOKEN_PATTERN.match(text, position)
            if token is None:
                raise ValueError("a SAM token was malformed")
            name = token.group("name")
            if name in ("box", "mask"):
                if name in tokens or token.group("body") is None:
                    raise ValueError("a SAM token was repeated")
                tokens[name] = token.group("body")
            position = token.end()
        records.append(_record_of(object_id, tokens))
        if position < len(text) and text[position] != ",":
            raise ValueError("text followed a SAM object")
    return tuple(records)


def _write_cutout_results(
    picture_png: bytes,
    records: tuple[SamMaskRecord, ...],
    destination: Path,
) -> tuple[Path, Path]:
    """Write the transparent picture and the union mask as PNG files."""

    from PIL import Image, ImageChops

    try:
        with Image.open(io.BytesIO(picture_png)) as opened:
            picture = opened.convert("RGBA")
        union = Image.new("L", picture.size, 0)
        for record in records:
            if (record.source_width, record.source_height) != picture.size:
                raise ValueError("the SAM source size did not match the picture")
            raster = decode_mask_to_raster(record.mask)
            local = Image.frombytes(
                "L",
                (record.mask.width, record.mask.height),
                bytes(255 if value else 0 for value in raster),
            )
            box = (record.left, record.top, record.right, record.bottom)
            union.paste(ImageChops.lighter(union.crop(box), local), box)
        transparent = picture.copy()
        transparent.putalpha(ImageChops.multiply(picture.getchannel("A"), union))
        destination.mkdir(parents=True, exist_ok=True)
        cutout_path = destination / ".incoming-0.png"
        mask_path = destination / ".incoming-1.png"
        transparent.save(cutout_path, format="PNG")
        union.save(mask_path, format="PNG")
        return cutout_path, mask_path
    except (InvalidSegmentationMaskError, StudioMacError):
        raise
    except Exception as exc:  # noqa: BLE001 - malformed provider geometry or image
        raise StudioMacError(
            "provider_schema_error",
            friendly_message("provider_schema_error"),
            status=422,
        ) from exc


# -- the helpers -------------------------------------------------------------


def _reference_files_for_upload(references: list[Path]) -> list[tuple[str, Any]]:
    """The reference pictures as the fields of a multipart body.

    Every picture travels under the same field name: the field is repeated
    once per picture, and the provider reads them in that order.
    """

    fields: list[tuple[str, Any]] = []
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
        media_type = MEDIA_TYPES.get(path.suffix.lower(), "image/png")
        fields.append((REFERENCE_FIELD, (path.name, data, media_type)))
    return fields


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


def _muse_spec(
    configured: bool, key_present: bool, timeout_s: float
) -> ConnectorSpec:
    """The public state of the service: pictures, and the words of a sound."""

    # The service reduces every size to a shape, so every size of the
    # table is one it can draw. The table is published because the runner
    # refuses a size that the engine of the job does not publish.
    table = table_sizes(PROVEN_ALL)
    return ConnectorSpec(
        id="meta_muse",
        label="Muse (Meta)",
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=(
            CapabilitySpec(
                id="image_generation",
                media_type=MediaType.IMAGE,
                min_refs=0,
                max_refs=MAX_REFERENCES,
                engines=(
                    EngineSpec(
                        id="default",
                        label="Default",
                        capabilities=frozenset({"image_generation"}),
                        sizes=table,
                        size_table=table,
                        min_refs=0,
                        max_refs=MAX_REFERENCES,
                    ),
                ),
            ),
            CapabilitySpec(
                id="cutout",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=1,
                engines=(
                    EngineSpec(
                        id=SAM_ENGINE_ID,
                        label="SAM 3.1",
                        capabilities=frozenset({"cutout"}),
                        sizes=(),
                        min_refs=1,
                        max_refs=1,
                    ),
                ),
                models=(ModelSpec(id=SAM_MODEL, engine_id=SAM_ENGINE_ID),),
                cost_formula=CostFormula(
                    fixed_ticks_by_model={SAM_MODEL: CUTOUT_FIXED_TICKS}
                ),
            ),
            CapabilitySpec(
                id=TRANSCRIBE_CAPABILITY,
                media_type=MediaType.AUDIO,
                min_refs=1,
                max_refs=1,
                engines=(
                    EngineSpec(
                        id=TRANSCRIBE_ENGINE,
                        label="Muse voice transcribe",
                        capabilities=frozenset({TRANSCRIBE_CAPABILITY}),
                        sizes=(),
                        min_refs=1,
                        max_refs=1,
                    ),
                ),
                operation=Operation.SPEECH_TO_TEXT,
                # The job takes a sound or a video, never both: the tool
                # says so in the screen, and the connector says it again
                # in plain words.
                required_roles=frozenset(),
                optional_roles=frozenset(
                    {JobInputRole.AUDIO, JobInputRole.SOURCE_VIDEO}
                ),
                input_slots=(
                    InputSlot(role=JobInputRole.AUDIO, required=False, max_count=1),
                    InputSlot(
                        role=JobInputRole.SOURCE_VIDEO, required=False, max_count=1
                    ),
                ),
                max_reference_images=0,
                max_reference_videos=1,
                models=(
                    ModelSpec(id=TRANSCRIBE_MODEL, engine_id=TRANSCRIBE_ENGINE),
                ),
                submission_mode=SubmissionMode.SYNC,
                prompt_required=False,
                # The price of the sound that is read. The longest sound
                # the service takes is held back before the sound is
                # sent; the price of the sound that was read is settled
                # after it.
                cost_formula=CostFormula(
                    fixed_ticks_by_model={TRANSCRIBE_MODEL: MAX_SOUND_TICKS}
                ),
            ),
        ),
        configured=configured,
        enabled=configured,
        key_present=key_present,
        concurrency=1,
        poll_timeout_s=timeout_s,
        cost_hint="$0.01 per picture · $0.18 per hour of sound",
        latency_hint=None,
        health=ConnectorState.ACTIVE if configured else ConnectorState.NOT_SET_UP,
        health_reason=None if configured else DISABLED_REASON,
    )
