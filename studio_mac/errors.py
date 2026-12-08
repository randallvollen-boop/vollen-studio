"""The one error type and the stable HTTP error-code mapping.

Every failure a client can see carries a stable ``code``. The codes and their
statuses are fixed by the build contract; nothing else may invent a code.

The sanitizers here are the last line of defence for privacy: a key, a
prompt, a base64 blob or a filesystem path must never reach an error
response, the error log or a job row.
"""

from __future__ import annotations

import re

from studio_mac.models import ErrorBody

#: The stable error codes and the status each one answers with.
ERROR_STATUS: dict[str, int] = {
    "invalid_request": 400,
    "offbox_consent_required": 400,
    "invalid_remote_url": 400,
    "job_not_found": 404,
    "artifact_not_found": 404,
    "asset_not_found": 404,
    "preset_not_found": 404,
    "recipe_not_found": 404,
    "recipe_revision_conflict": 409,
    "recipe_running": 409,
    "recipe_needs_consent": 409,
    "recipe_invalid": 422,
    "lora_not_found": 404,
    "lora_not_supported": 422,
    "not_found": 404,
    "mac_busy": 409,
    "invalid_state": 409,
    "connector_not_configured": 409,
    "connector_unavailable": 409,
    "connector_unauthorized": 502,
    "connector_busy": 429,
    "machine_short_of_memory": 503,
    "render_failed": 502,
    "connector_declined": 422,
    "advisor_off": 409,
    "advisor_busy": 409,
    "duplicate_name": 409,
    "payload_too_large": 413,
    "unsupported_media_type": 415,
    "queue_full": 429,
    "not_proven": 422,
    "unsupported_capability": 422,
    "reference_count": 422,
    "invalid_seed": 422,
    "invalid_size": 422,
    "provider_schema_error": 422,
    "nothing_found": 422,
    "lora_family_unknown": 422,
    "internal_error": 500,
    "lora_write_failed": 500,
    "lora_delete_failed": 500,
    "connector_bad_response": 502,
    "comfyui_unavailable": 503,
    "comfyui_unreachable": 503,
    "comfyui_lost_job": 503,
    "comfyui_unauthorized": 502,
    "comfyui_incompatible": 502,
    "comfyui_missing_nodes": 503,
    "comfyui_output_unavailable": 409,
    "lora_remote_unsupported": 409,
    "advisor_not_configured": 503,
    "agent_not_configured": 409,
    "agent_settings_changed": 409,
    "key_in_message": 422,
    "connector_timeout": 504,
    "low_disk": 507,
    "spend_limit_exceeded": 422,
    "video_failed": 422,
    "voice_failed": 422,
}

#: A short, human sentence per code. Job rows and error responses show this
#: instead of a provider message, so nothing private can leak through them.
FRIENDLY_MESSAGES: dict[str, str] = {
    "invalid_request": "That request was not accepted.",
    "offbox_consent_required": "This service needs permission for each request.",
    "invalid_remote_url": "That address is not an allowed tailnet address.",
    "job_not_found": "That job is not known on this Mac.",
    "artifact_not_found": "That picture is not known on this Mac.",
    "asset_not_found": "That library item is not known on this Mac.",
    "preset_not_found": "That saved prompt is not known on this Mac.",
    "recipe_not_found": "That recipe is not known on this Mac.",
    "recipe_revision_conflict": "That recipe changed. Load it again before saving.",
    "recipe_running": "That recipe is already running.",
    "recipe_needs_consent": "That recipe needs permission for its off-Mac services.",
    "recipe_invalid": "That recipe is not valid.",
    "lora_not_found": "That LoRA is not known on this Mac.",
    "lora_not_supported": "That engine cannot use the LoRAs of this Mac.",
    "not_found": "That was not found.",
    "mac_busy": "This Mac makes one picture at a time.",
    "invalid_state": "That cannot be done while the job is in that state.",
    "connector_not_configured": "That service is not set up on this Mac.",
    "connector_unavailable": "That service is not ready right now.",
    "connector_unauthorized": "That service refused the key. Check the key in Settings.",
    "connector_busy": "That service is busy right now. Try again in a moment.",
    "machine_short_of_memory": (
        "The picture service did not have enough free memory for the "
        "job, so it was stopped. Try again when nothing else "
        "is running there."
    ),
    "render_failed": "The picture service ran into an error with that job. Try again.",
    "connector_declined": "That service declined to make this picture.",
    "advisor_off": "The Advisor is off. Turn it on in Settings.",
    "advisor_busy": "The Advisor is still thinking.",
    "duplicate_name": "That name is already used.",
    "payload_too_large": "That file is too large.",
    "unsupported_media_type": "That file type is not supported.",
    "queue_full": (
        "This Mac already has 12 pictures waiting. "
        "Cancel one or let one finish, then try again."
    ),
    "not_proven": "That choice has not been proven on this Mac yet.",
    "unsupported_capability": "That service cannot do that.",
    "reference_count": "The number of reference pictures is not right for that choice.",
    "invalid_seed": "That seed is out of range.",
    "invalid_size": "That size is not available.",
    "provider_schema_error": "That service answered in a way this Mac did not expect.",
    "nothing_found": "Nothing matching that was found.",
    "lora_family_unknown": "This Mac could not tell which model that LoRA is for.",
    "internal_error": "Something went wrong on this Mac.",
    "lora_write_failed": "That LoRA could not be saved on this Mac.",
    "lora_delete_failed": "That LoRA could not be taken away on this Mac.",
    "connector_bad_response": "That service sent back something unexpected.",
    "comfyui_unavailable": "The picture service on this Mac is not ready.",
    "comfyui_unreachable": "The picture service could not be reached.",
    "comfyui_lost_job": "The machine running this lost it, most likely in a restart. Run it again.",
    "comfyui_unauthorized": "The picture service refused the token.",
    "comfyui_incompatible": "That address is not a ComfyUI picture service.",
    "comfyui_missing_nodes": (
        "The picture service is missing the nodes or the models this Mac needs."
    ),
    "comfyui_output_unavailable": (
        "The ComfyUI output folder is not on this Mac."
    ),
    "lora_remote_unsupported": (
        "Install or take the LoRA away on the ComfyUI machine."
    ),
    "connector_timeout": "That service took too long.",
    "low_disk": "There is not enough free disk space.",
    "spend_limit_exceeded": (
        "That clip would cost more than the limit you set. Make a shorter "
        "clip, or raise the limit in Settings."
    ),
    "video_failed": "That clip could not be made. Try again.",
    "voice_failed": "That sound could not be cleaned. Try again.",
    "advisor_not_configured": (
        "The Advisor needs a MiniMax key: see the guide, Connectors and keys."
    ),
    "agent_not_configured": (
        "The agent's service is not ready: add its key in Settings, or choose another."
    ),
    "agent_settings_changed": (
        "The agent's service changed in Settings. Start the agent again."
    ),
    "key_in_message": (
        "That looks like a key. Paste it into its own field in Settings, not here."
    ),
    "restart_before_submit": "That job did not survive the last restart.",
}

REDACTED = "<redacted>"


class StudioMacError(Exception):
    """A failure with a stable code, a safe message and an HTTP status.

    ``settled_cost_ticks`` says what the provider charged, in ticks, when
    a request that was sent failed. It is the only thing of the answer
    that is kept: the words of the provider never are.

    ``public`` says that the message was written by this studio and may
    be shown to the operator as it is. Only the studio's own validation
    words are public: the answer of a provider never is.

    ``provider_refusal_code`` is the short code a provider named its
    refusal with. It is private: it is never in the body of an error, in
    a job row or in the log. It is only ever written
    down in the refusal log of the operator, and only for a refusal.
    """

    code: str
    message: str
    status: int
    field: str | None
    settled_cost_ticks: int | None
    public: bool
    provider_refusal_code: str | None

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 400,
        field: str | None = None,
        settled_cost_ticks: int | None = None,
        public: bool = False,
        provider_refusal_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.field = field
        self.settled_cost_ticks = settled_cost_ticks
        self.public = public
        self.provider_refusal_code = provider_refusal_code

    def body(self) -> ErrorBody:
        return ErrorBody(code=self.code, message=self.message, field=self.field)


def friendly_message(code: str) -> str:
    """A short sentence for a code, safe to show to a person."""

    return FRIENDLY_MESSAGES.get(code, FRIENDLY_MESSAGES["internal_error"])


# --------------------------------------------------------------------------
# sanitizing
# --------------------------------------------------------------------------

_BEARER_RE = re.compile(r"(?i)\bbearer\b\s*[^\s,;]+")
_AUTH_RE = re.compile(r"(?i)\b(?:proxy-)?authorization\b\s*[:=]?\s*[^\s,;]+")
_SECRET_RE = re.compile(
    r"(?i)\b(?:api[-_ ]?key|access[-_ ]?key|secret[-_ ]?key|secret|password|passwd|token|credential)\b"
    r"\s*[:=]?\s*[^\s,;]+"
)
_PROMPT_RE = re.compile(
    r"(?i)\b(?:positive_prompt|negative_prompt|prompt|text)\b\s*[:=]\s*[^\n\r]*"
)
_QUERY_RE = re.compile(r"(?i)(https?://[^\s?]+)\?[^\s]*")
_BASE64_RE = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")
_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/)[\w.\\/-]{4,}")


def sanitize_text(value: str, *, limit: int = 2000) -> str:
    """Strip keys, tokens, prompts, query strings, base64 and paths.

    The result is safe to write to the error log or to show in an error
    response.
    """

    text = str(value or "")
    text = _BEARER_RE.sub(REDACTED, text)
    text = _AUTH_RE.sub(REDACTED, text)
    text = _SECRET_RE.sub(REDACTED, text)
    text = _PROMPT_RE.sub(REDACTED, text)
    text = _QUERY_RE.sub(r"\1?" + REDACTED, text)
    text = _BASE64_RE.sub(REDACTED, text)
    text = _PATH_RE.sub("<path>", text)
    if limit > 0 and len(text) > limit:
        text = text[:limit]
    return text


def sanitize_exception(exc: BaseException) -> str:
    """A safe one-line description of an exception."""

    return sanitize_text(f"{type(exc).__name__}: {exc}", limit=300)
