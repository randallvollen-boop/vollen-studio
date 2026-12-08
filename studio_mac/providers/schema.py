"""What a provider is, when it is described by data and not by code.

A provider definition is a small, strict document. It says where the
service lives, how it is authenticated, which operations it has, what a
request to it looks like, how its answer is read, where a result may be
taken from and what a job of it may cost.

Two rules shape everything here:

* **A template is JSON data.** A placeholder is the whole of a string,
  never a part of one. There is no expression, no filter, no loop and
  no way to reach the secret: the placeholders are a closed list, and
  the secret is not in it.
* **A list of inputs is data too.** A role that takes several inputs
  may be asked for as a whole. The placeholder is then the list of
  them, in the order they were picked, and the binding says whether
  the provider wants a list of addresses or one object per input.
* **The result comes from one place.** An operation says where the
  file of the job is: an address to fetch it from, or the answer
  itself, which carries the picture inside it. Only one of them may be
  named.
* **The money is whole ticks.** A tick is a ten-billionth of a dollar.
  The cost model converts into the registry's formula without losing
  anything: no float ever carries money.

Every model is strict: an unknown field is a refusal, and a field of
the wrong type is a refusal. A definition that is not exactly right is
not a definition that is nearly right.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from studio_mac.errors import FRIENDLY_MESSAGES
from studio_mac.models import (
    MAX_VIDEO_VOICES,
    VOICE_ID,
    JobInputRole,
    MediaType,
    Operation,
)
from studio_mac.registry import CostFormula, SubmissionMode

#: The version of the definition format this module reads.
SCHEMA_VERSION = 1

#: The placeholders a request template may use. The list is closed: a
#: placeholder that is not here is a refusal, and the secret is not here.
SCALAR_PLACEHOLDERS: tuple[str, ...] = (
    "prompt",
    "model",
    "duration",
    "duration_text",
    "resolution",
    "aspect_ratio",
    "sound",
    "width",
    "height",
)

#: The placeholder that names the work of the provider. It may be used
#: in the body of a question about a job and nowhere else: a request
#: that is sent has no work to name yet.
JOB_ID_PLACEHOLDER = "external_id"

#: The placeholder that names the voices of a job. It is not a scalar:
#: it renders to a list of objects, one for each voice the operator
#: chose. A job that chose no voice sends no key at all.
VOICE_PLACEHOLDER = "voices"

#: The ways an input may be given to a provider: one of them as a data
#: address, one of them as the bare bytes of the picture, one of them as
#: an address the provider may fetch, a whole list of them at once, or
#: the measured length of a clip.
INPUT_PLACEHOLDERS: tuple[str, ...] = (
    "data_url",
    "data_urls",
    "base64",
    "https_url",
    "duration_s",
    "duration_text",
)

#: The headers an operator may set by hand. Nothing else.
ALLOWED_STATIC_HEADERS: tuple[str, ...] = ("accept", "content-type")

#: The headers that may never be set by hand: they belong to the
#: connection, not to the provider.
FORBIDDEN_HEADERS: tuple[str, ...] = (
    "host",
    "content-length",
    "transfer-encoding",
    "cookie",
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "upgrade",
)

#: The states a provider may report for a job.
POLL_STATES: tuple[str, ...] = (
    "submitted",
    "running",
    "completed",
    "failed",
    "connector_declined",
)

#: The name a provider id may have.
PROVIDER_ID = re.compile(r"^[a-z][a-z0-9_]{1,62}$")

#: The name of a keystore account.
ACCOUNT_NAME = re.compile(r"^[A-Za-z0-9_]{1,120}$")

#: The name of a header.
HEADER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")

#: The name of a host.
HOST_NAME = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                       r"(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")

#: The name of a key in a result.
RESULT_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")

#: The name of the key one input of a list is wrapped in.
OBJECT_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

#: A whole placeholder.
_PLACEHOLDER = re.compile(r"^\{([^{}]*)\}$")

#: One step of a dotted selector: a name or a non-negative index. A name
#: may begin with a digit: a price table may name its sizes that way.
_SELECTOR_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_]*$")
_SELECTOR_INDEX = re.compile(r"^(0|[1-9][0-9]*)$")

#: The longest selector that is read.
_MAX_SELECTOR = 200


def _to_tuple(value: Any) -> Any:
    """A JSON list becomes a tuple, so that a manifest is read as it is."""

    if isinstance(value, list):
        return tuple(value)
    return value


def _to_float(value: Any) -> Any:
    """A whole number becomes a float; a boolean is not a number here."""

    if isinstance(value, bool):
        raise ValueError("that is not a number")
    if isinstance(value, int):
        return float(value)
    return value


def _to_enum(enum_cls: type):
    """A validator that reads the text of an enumeration."""

    def convert(value: Any) -> Any:
        if isinstance(value, enum_cls):
            return value
        if isinstance(value, str):
            try:
                return enum_cls(value)
            except ValueError as exc:
                raise ValueError(
                    f"that is not one of the known {enum_cls.__name__}"
                ) from exc
        return value

    return convert


OperationField = Annotated[Operation, BeforeValidator(_to_enum(Operation))]
MediaTypeField = Annotated[MediaType, BeforeValidator(_to_enum(MediaType))]
RoleField = Annotated[JobInputRole, BeforeValidator(_to_enum(JobInputRole))]
ModeField = Annotated[SubmissionMode, BeforeValidator(_to_enum(SubmissionMode))]

TupleOf = BeforeValidator(_to_tuple)


def selector_is_valid(selector: str) -> bool:
    """Whether a dotted selector may be read.

    A selector names keys and non-negative indexes, and nothing else:
    no ``$``, no brackets, no wildcards, no recursive descent, no
    negative index and no empty step.
    """

    text = str(selector or "")
    if not text or len(text) > _MAX_SELECTOR:
        return False
    for step in text.split("."):
        if not step:
            return False
        if _SELECTOR_NAME.match(step) or _SELECTOR_INDEX.match(step):
            continue
        return False
    return True


def placeholder_of(text: str) -> str | None:
    """The name of a whole placeholder, or None when the text is not one."""

    match = _PLACEHOLDER.match(str(text or ""))
    if match is None:
        return None
    return match.group(1)


def allowed_placeholders(operation: "OperationDefinition") -> set[str]:
    """The placeholders one operation may use."""

    names = set(SCALAR_PLACEHOLDERS)
    names.add(VOICE_PLACEHOLDER)
    for binding in operation.inputs:
        for kind in INPUT_PLACEHOLDERS:
            names.add(f"input.{binding.role.value}.{kind}")
    return names


def poll_placeholders(operation: "OperationDefinition") -> set[str]:
    """The placeholders the body of a question about a job may use.

    The name of the work of the provider may be used here and nowhere
    else: it is the one thing a question about a job knows that a
    request does not.
    """

    return allowed_placeholders(operation) | {JOB_ID_PLACEHOLDER}


def _check_template(value: Any, allowed: set[str]) -> None:
    """Walk a template and refuse everything that is not plain data.

    A string that holds a placeholder must be the placeholder and
    nothing else. A string that holds a brace in the middle of it is a
    refusal: there is no interpolation here.
    """

    if isinstance(value, str):
        if "{" not in value and "}" not in value:
            return
        name = placeholder_of(value)
        if name is None:
            raise ValueError("a placeholder must be the whole of a string")
        if name not in allowed:
            raise ValueError("that placeholder is not known")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("the keys of a template must be text")
            _check_template(item, allowed)
        return
    if isinstance(value, list):
        for item in value:
            _check_template(item, allowed)
        return
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        return
    raise ValueError("a template may only hold JSON data")


def _uses_data_url(value: Any) -> bool:
    """Whether a template carries an input as the media itself.

    A data address holds the media: it is read, encoded and made much
    larger before it is sent. The bare bytes of a picture are the same
    thing without the address around them. A provider that does this
    must say how large a request of its own may be.
    """

    if isinstance(value, str):
        name = placeholder_of(value)
        if name is None:
            return False
        return (
            name.endswith(".data_url")
            or name.endswith(".data_urls")
            or name.endswith(".base64")
        )
    if isinstance(value, dict):
        return any(_uses_data_url(item) for item in value.values())
    if isinstance(value, list):
        return any(_uses_data_url(item) for item in value)
    return False


def _check_relative_path(path: str, what: str) -> str:
    """A path that is a path, and not an address and not a template."""

    text = str(path or "")
    if not text or len(text) > 400:
        raise ValueError(f"the {what} is not a path")
    if not text.startswith("/"):
        raise ValueError(f"the {what} must start with a slash")
    if "://" in text:
        raise ValueError(f"the {what} may not be an address")
    if any(char in text for char in "?#{}"):
        raise ValueError(f"the {what} may not hold a query, a fragment or a placeholder")
    if ".." in text.split("/"):
        raise ValueError(f"the {what} may not step up")
    if any(char.isspace() for char in text):
        raise ValueError(f"the {what} may not hold a space")
    return text


class ModelDefinition(BaseModel):
    """One model a provider may be called with."""

    model_config = ConfigDict(strict=True, extra="forbid")

    #: The name the provider knows the model by.
    id: Annotated[str, Field(min_length=1, max_length=200)]
    #: The name this studio shows the model under.
    engine_id: Annotated[str, Field(min_length=1, max_length=64)]
    #: The name the operator reads.
    label: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    #: How the model does its job, in one or two words ("Seedance",
    #: "Prompted"): the flavor chip a change of a clip is chosen by.
    flavor: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    #: The lengths of a clip, in seconds.
    durations_s: Annotated[tuple[int, ...], TupleOf] = ()
    #: The shapes of the frame.
    resolutions: Annotated[tuple[str, ...], TupleOf] = ()
    #: The shapes of the picture.
    aspect_ratios: Annotated[tuple[str, ...], TupleOf] = ()
    #: The shape sent when the job names none and has no picture to read it
    #: from, for a provider that requires one. One of ``aspect_ratios``.
    default_aspect_ratio: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    #: The most prompt characters this model accepts. None means the
    #: studio-wide limit.
    prompt_max_chars: Annotated[StrictInt, Field(ge=1, le=6000)] | None = None
    #: Bounds on a measured source_video input for this model.
    source_duration_min_s: Annotated[float, Field(ge=0)] | None = None
    source_duration_max_s: Annotated[float, Field(gt=0)] | None = None
    #: A model-specific body when models of one operation use different
    #: provider fields. None uses the operation body.
    request_template: dict[str, Any] | None = None
    #: A model-specific quote body. None uses the operation quote body.
    quote_template: dict[str, Any] | None = None
    #: Whether this model may be asked for a soundtrack of its own. A
    #: model that may shows the operator a switch for it; a model that
    #: may not is sent no such flag at all.
    sound_choice: StrictBool = False
    #: Whether this model is shown to the operator when the operator has
    #: not chosen yet. A model that is not shown waits until it is
    #: picked: the picture of it may still be made.
    default_visible: StrictBool = True
    #: The most reference pictures this model takes. It may be tighter
    #: than the count of the operation, and it may be looser. None means
    #: that the count of the operation is the whole of it.
    max_reference_images: Annotated[StrictInt, Field(ge=1, le=64)] | None = None
    #: The voices this model speaks with, by the names the provider knows
    #: them by. A model that names none speaks with no voice at all.
    voices: Annotated[tuple[str, ...], TupleOf] = ()
    #: The most voices this model takes at once. It may not be more than
    #: the number of voices the model names.
    max_voices: Annotated[StrictInt, Field(ge=0, le=MAX_VIDEO_VOICES)] = 0
    #: How media names in a starter are written when it is inserted. The
    #: stored starter is never changed; this is presentation metadata from
    #: the provider manifest, not a model-name inference in the browser.
    prompt_reference_style: Literal[
        "as_written", "angle_brackets", "zero_tags"
    ] = "as_written"

    @model_validator(mode="after")
    def _default_shape(self) -> "ModelDefinition":
        if (
            self.default_aspect_ratio is not None
            and self.default_aspect_ratio not in self.aspect_ratios
        ):
            raise ValueError("the default shape must be one of the shapes")
        if (
            self.source_duration_min_s is not None
            and self.source_duration_max_s is not None
            and self.source_duration_min_s > self.source_duration_max_s
        ):
            raise ValueError("the shortest source may not exceed the longest")
        if self.max_voices > len(self.voices):
            raise ValueError("a model may not take more voices than it names")
        return self

    @field_validator("durations_s")
    @classmethod
    def _lengths(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        for item in value:
            if item < 1 or item > 3600:
                raise ValueError("a length must be between 1 and 3600 seconds")
        return value

    @field_validator("resolutions", "aspect_ratios")
    @classmethod
    def _names(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for item in value:
            if not item or len(item) > 40:
                raise ValueError("that choice has no name")
        return value

    @field_validator("voices")
    @classmethod
    def _voice_names(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for item in value:
            if not VOICE_ID.match(item):
                raise ValueError("that voice has no name the provider knows")
        return value


class InputBinding(BaseModel):
    """One role of input an operation takes.

    A role may take one input or a whole list of them. When it takes a
    list, the template may ask for the list at once: ``data_urls`` is
    every input of that role, in the order they were picked. A provider
    that wants one object per input says so with
    ``as_object_list_key``: every input is then wrapped in an object
    with that key, as ``{"url": ...}``.
    """

    model_config = ConfigDict(strict=True, extra="forbid")

    #: What the input is for.
    role: RoleField
    #: Whether the operation may do without it.
    required: StrictBool = True
    #: How many of them the operation may take.
    max_count: Annotated[StrictInt, Field(ge=1, le=64)] = 1
    #: The longest measured clip accepted by this input, in seconds.
    max_seconds: Annotated[float, Field(gt=0)] | None = None
    #: What happens to a picture before it is sent: kept as it is, or
    #: turned into a PNG.
    normalize_image: Literal["preserve", "png"] = "preserve"
    #: The name of the key each input of this role is wrapped in, when
    #: the provider wants a list of objects and not a list of addresses:
    #: ``{"url": ...}``. None for a plain list of addresses.
    as_object_list_key: Annotated[str, Field(min_length=1, max_length=64)] | None = None

    @field_validator("as_object_list_key")
    @classmethod
    def _object_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not OBJECT_KEY.match(value):
            raise ValueError("that key may only use letters, digits and underscores")
        return value

class DownloadPolicy(BaseModel):
    """Where a result may be taken from, and how big it may be."""

    model_config = ConfigDict(strict=True, extra="forbid")

    #: The exact hosts a result may come from. A name is a name: there
    #: is no wildcard and no suffix.
    allowed_hosts: Annotated[tuple[str, ...], TupleOf, Field(min_length=1)]
    #: The most a result may weigh.
    max_bytes: Annotated[StrictInt, Field(gt=0, le=2**31)]
    #: The kinds of media that may be taken.
    media_types: Annotated[tuple[str, ...], TupleOf, Field(min_length=1)]

    @field_validator("allowed_hosts")
    @classmethod
    def _hosts(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for host in value:
            if not isinstance(host, str) or not HOST_NAME.match(host):
                raise ValueError("a download host must be a plain host name")
            if host != host.lower():
                raise ValueError("a download host must be written in small letters")
        return value

    @field_validator("media_types")
    @classmethod
    def _media(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for kind in value:
            if kind not in ("video/*", "video/mp4", "image/*"):
                raise ValueError("a result may only be a video or a picture")
        return value


class CostModel(BaseModel):
    """What a job of this provider may cost, in whole ticks."""

    model_config = ConfigDict(strict=True, extra="forbid")

    #: The money of this studio is in dollars.
    currency: Literal["USD"] = "USD"
    #: The price of a job as a whole, by model.
    fixed_ticks_by_model: dict[str, StrictInt] = Field(default_factory=dict)
    #: The price of a second of a clip, by model and by resolution.
    ticks_per_second_by_model_resolution: dict[
        str, dict[str, StrictInt]
    ] = Field(
        default_factory=dict
    )
    #: The least a job of this provider may cost, in ticks. A clip is
    #: never cheaper than this, however short it is.
    min_billable_ticks: StrictInt = 0

    @field_validator("fixed_ticks_by_model")
    @classmethod
    def _fixed(cls, value: dict[str, int]) -> dict[str, int]:
        for ticks in value.values():
            if ticks < 0:
                raise ValueError("a price may not be negative")
        return value

    @field_validator("ticks_per_second_by_model_resolution")
    @classmethod
    def _rates(cls, value: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
        for rates in value.values():
            for ticks in rates.values():
                if ticks < 0:
                    raise ValueError("a price may not be negative")
        return value

    @field_validator("min_billable_ticks")
    @classmethod
    def _minimum(cls, value: int) -> int:
        if value < 0:
            raise ValueError("a price may not be negative")
        return value

    def to_cost_formula(self) -> CostFormula:
        """The formula the registry and the runner read.

        The conversion loses nothing: the ticks of the definition are the
        ticks of the formula, and the money is never a float.
        """

        return CostFormula(
            currency=self.currency,
            fixed_ticks_by_model=dict(self.fixed_ticks_by_model),
            ticks_per_second_by_model_resolution={
                model: dict(rates)
                for model, rates in self.ticks_per_second_by_model_resolution.items()
            },
            min_billable_ticks=int(self.min_billable_ticks),
        )


class QuoteDefinition(BaseModel):
    """What the provider says a job of it will cost.

    A provider that reports no usage may still be asked what a job will
    cost. The answer is a price and nothing else: it is free, it is
    asked before the job is reserved, and it settles the job as well,
    because there is nothing later that says what the job cost.
    """

    model_config = ConfigDict(strict=True, extra="forbid")

    #: The path the price is asked at.
    path: Annotated[str, Field(min_length=1, max_length=400)]
    #: The body of the question.
    body_template: dict[str, Any]
    #: Where the price is read.
    price_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)]
    #: The money the price is in. Only dollars are known here.
    price_unit: Literal["usd"] = "usd"

    @field_validator("path")
    @classmethod
    def _path(cls, value: str) -> str:
        return _check_relative_path(value, "quote path")

    @field_validator("price_selector")
    @classmethod
    def _price_selector(cls, value: str) -> str:
        if not selector_is_valid(value):
            raise ValueError("that price selector may not be read")
        return value


class ErrorDefinition(BaseModel):
    """What one answer of the provider means in this studio.

    The words are the words of this studio and never the words of the
    provider: an answer may carry the prompt of the operator back, and
    nothing of it is ever shown.
    """

    model_config = ConfigDict(strict=True, extra="forbid")

    #: The code of the failure this studio reports.
    code: Annotated[str, Field(min_length=1, max_length=64)]
    #: The words of this studio for it. The plain sentence of the code
    #: is used when the definition does not say anything else.
    message: Annotated[str, Field(min_length=1, max_length=300)] | None = None

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        if value not in FRIENDLY_MESSAGES:
            raise ValueError("that is not an error code of this studio")
        return value


class PollDefinition(BaseModel):
    """How a job of this provider is asked about."""

    model_config = ConfigDict(strict=True, extra="forbid")

    #: How the provider is asked. A GET is the ordinary way; a POST is
    #: for a provider that wants the name of the job in the body.
    method: Literal["GET", "POST"] = "GET"
    #: The path the job is asked about. The name of the job is added to
    #: it as one path step, unless the definition says it may not be.
    path: Annotated[str, Field(min_length=1, max_length=400)]
    #: The name of the job is added to the path.
    append_request_id: StrictBool = True
    #: The body of the question, when the question is a POST.
    body_template: dict[str, Any] | None = None
    #: Whether the answer of the provider may be the file itself. A
    #: provider that sends the clip as the body of the answer needs no
    #: address to fetch it from.
    media_in_body: StrictBool = False
    #: Where the state of the job is read.
    status_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)]
    #: What the states of the provider mean here.
    status_map: dict[
        str, Literal["submitted", "running", "completed", "failed", "connector_declined"]
    ]
    #: The error a state that is not in the map means.
    default_failure_code: Annotated[str, Field(min_length=1, max_length=64)]
    #: How long the provider is asked to wait before the next question.
    retry_after_s: Annotated[float, BeforeValidator(_to_float), Field(ge=0.5, le=600)]
    #: How long the job may take before it is given up on.
    max_elapsed_s: Annotated[float, BeforeValidator(_to_float), Field(ge=1, le=86400)]
    #: How the job is stopped, when the provider can stop it.
    cancel_method: Literal["POST", "DELETE"] | None = None
    #: The path the job is stopped at.
    cancel_path: Annotated[str, Field(min_length=1, max_length=400)] | None = None

    @field_validator("path")
    @classmethod
    def _path(cls, value: str) -> str:
        return _check_relative_path(value, "poll path")

    @field_validator("cancel_path")
    @classmethod
    def _cancel_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _check_relative_path(value, "cancel path")

    @field_validator("status_selector")
    @classmethod
    def _status_selector(cls, value: str) -> str:
        if not selector_is_valid(value):
            raise ValueError("that status selector may not be read")
        return value

    @field_validator("status_map")
    @classmethod
    def _status_map(cls, value: dict[str, str]) -> dict[str, str]:
        if not value:
            raise ValueError("a provider must say what its states mean")
        for state in value:
            if not state or len(state) > 80:
                raise ValueError("a state of the provider has no name")
        return value

    @field_validator("default_failure_code")
    @classmethod
    def _failure_code(cls, value: str) -> str:
        if value not in FRIENDLY_MESSAGES:
            raise ValueError("that is not an error code of this studio")
        return value

    @model_validator(mode="after")
    def _cancel_together(self) -> "PollDefinition":
        if (self.cancel_method is None) != (self.cancel_path is None):
            raise ValueError("a cancel needs both a method and a path")
        return self


class OperationDefinition(BaseModel):
    """One thing this provider can be asked to do."""

    model_config = ConfigDict(strict=True, extra="forbid")

    #: What the job asks for.
    operation: OperationField
    #: What the job makes.
    media_type: MediaTypeField
    #: Whether the provider answers at once or takes the job.
    submission_mode: ModeField
    #: The models the job may be made with.
    models: Annotated[tuple[ModelDefinition, ...], TupleOf, Field(min_length=1)]
    #: The roles of input the job may carry.
    inputs: Annotated[tuple[InputBinding, ...], TupleOf] = ()
    #: How the job is asked for.
    submit_method: Literal["POST", "PUT"]
    #: Where the job is asked for.
    submit_path: Annotated[str, Field(min_length=1, max_length=400)]
    #: The body of the question.
    request_template: dict[str, Any]
    #: The form of a successful answer. Most services answer with a JSON
    #: document; a synchronous service may instead answer with the media
    #: bytes themselves.
    response: Literal["json", "binary"] = "json"
    #: Where the name of the job is read. None for a provider that
    #: answers at once.
    request_id_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)] | None = None
    #: How the job is asked about.
    poll: PollDefinition | None = None
    #: What is read out of the answer, and under which name.
    result_selectors: dict[str, str] = Field(default_factory=dict)
    #: Where the address of the result is read. None for a provider that
    #: sends the file itself and needs no address.
    download_url_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)] | None = None
    #: Where the picture is read, when the answer carries it itself. A
    #: service that answers at once may send the picture inside its
    #: answer: it is decoded here and written to the disk. It is the
    #: alternative to ``download_url_selector``, and only one of the two
    #: may be declared.
    inline_base64_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)] | None = None
    #: Where the price the provider reports is read.
    usage_cost_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)] | None = None
    #: Where the result may be taken from, and how big it may be.
    download_policy: DownloadPolicy
    #: What the job may cost.
    cost_model: CostModel | None = None
    #: What the provider says the job will cost, when it may be asked.
    quote: QuoteDefinition | None = None
    #: Whether the job needs words. An operation that does not (the
    #: upscale of a clip) has no words box on the screen, and is made
    #: without them.
    prompt_required: StrictBool = True

    @field_validator("submit_path")
    @classmethod
    def _submit_path(cls, value: str) -> str:
        return _check_relative_path(value, "submit path")

    @field_validator("request_id_selector")
    @classmethod
    def _request_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not selector_is_valid(value):
            raise ValueError("that selector may not be read")
        return value

    @field_validator("download_url_selector")
    @classmethod
    def _download_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not selector_is_valid(value):
            raise ValueError("that selector may not be read")
        return value

    @field_validator("inline_base64_selector")
    @classmethod
    def _inline_base64(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not selector_is_valid(value):
            raise ValueError("that selector may not be read")
        return value

    @field_validator("usage_cost_selector")
    @classmethod
    def _usage_cost(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not selector_is_valid(value):
            raise ValueError("that selector may not be read")
        return value

    @field_validator("result_selectors")
    @classmethod
    def _result_selectors(cls, value: dict[str, str]) -> dict[str, str]:
        for name, selector in value.items():
            if not RESULT_NAME.match(name):
                raise ValueError("a result name may only use letters, digits and dots")
            if not selector_is_valid(selector):
                raise ValueError("that selector may not be read")
        return value

    @model_validator(mode="after")
    def _the_operation_holds_together(self) -> "OperationDefinition":
        allowed = allowed_placeholders(self)
        try:
            _check_template(self.request_template, allowed)
        except ValueError as exc:
            raise ValueError(f"the request template is not right: {exc}") from exc
        if self.poll is not None and self.poll.body_template is not None:
            try:
                _check_template(self.poll.body_template, poll_placeholders(self))
            except ValueError as exc:
                raise ValueError(f"the poll template is not right: {exc}") from exc
        if self.quote is not None:
            try:
                _check_template(self.quote.body_template, allowed)
            except ValueError as exc:
                raise ValueError(f"the quote template is not right: {exc}") from exc
        for model in self.models:
            if model.request_template is not None:
                try:
                    _check_template(model.request_template, allowed)
                except ValueError as exc:
                    raise ValueError(
                        f"the request template of {model.id} is not right: {exc}"
                    ) from exc
            if model.quote_template is not None:
                if self.quote is None:
                    raise ValueError("a model quote template needs a quote")
                try:
                    _check_template(model.quote_template, allowed)
                except ValueError as exc:
                    raise ValueError(
                        f"the quote template of {model.id} is not right: {exc}"
                    ) from exc
        if self.submission_mode is SubmissionMode.SYNC:
            if self.poll is not None:
                raise ValueError("a service that answers at once is not polled")
            if self.request_id_selector is not None:
                raise ValueError("a service that answers at once has no request name")
        else:
            if self.poll is None:
                raise ValueError("a service that takes the job must say how it is asked about")
            if self.request_id_selector is None:
                raise ValueError("a service that takes the job must name its work")
        if self.response == "binary" and self.submission_mode is not SubmissionMode.SYNC:
            raise ValueError("a binary answer must be synchronous")
        seen: set[str] = set()
        for binding in self.inputs:
            if binding.role.value in seen:
                raise ValueError("a role may be bound only once")
            seen.add(binding.role.value)
        if self.cost_model is not None:
            known = {model.id for model in self.models}
            for model in self.cost_model.fixed_ticks_by_model:
                if model not in known:
                    raise ValueError("a price names a model that is not declared")
            for model in self.cost_model.ticks_per_second_by_model_resolution:
                if model not in known:
                    raise ValueError("a price names a model that is not declared")
        return self

    @model_validator(mode="after")
    def _the_result_has_one_source(self) -> "OperationDefinition":
        """The result of a job comes from exactly one place.

        A service that answers at once may carry the picture in its
        answer (``inline_base64_selector``) or name an address for it
        (``download_url_selector``). A service that takes the job is
        asked about it, and the answer may be the picture itself
        (``poll.media_in_body``): that is the same file the address
        would have named, so it does not count as a second source.

        Two ways to the same result would leave the connector to guess
        which one the provider meant, so exactly one of them is declared.
        """

        sources: list[str] = []
        if self.response == "binary":
            sources.append("response")
        if self.inline_base64_selector is not None:
            sources.append("inline_base64_selector")
        if self.download_url_selector is not None:
            sources.append("download_url_selector")
        if self.poll is not None and self.poll.media_in_body and not sources:
            sources.append("poll.media_in_body")
        if len(sources) != 1:
            raise ValueError(
                "an operation must name exactly one source for its result"
            )
        if (
            self.inline_base64_selector is not None
            and self.media_type is not MediaType.IMAGE
        ):
            raise ValueError("only a picture may be carried inside an answer")
        if (
            self.inline_base64_selector is not None
            and self.submission_mode is not SubmissionMode.SYNC
        ):
            raise ValueError("an inline picture must be a synchronous answer")
        return self


class ModelCatalog(BaseModel):
    """Where the live list of the models of a provider is read.

    The list is a free request to the provider. It says which models
    exist now, what they are called and what they cost. It is not kept:
    it is read when the operator asks for it, and it is used to show the
    price of a model next to its name.

    The selectors say where each part of the answer is read. They are
    names and indexes only, and a price may be read in more than one
    place: the first one that holds a price wins.
    """

    model_config = ConfigDict(strict=True, extra="forbid")

    #: The path the list is read at.
    path: Annotated[str, Field(min_length=1, max_length=400)]
    #: The query the list is asked with.
    query: dict[str, str] = Field(default_factory=dict)
    #: Where the models are in the answer.
    collection_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)]
    #: Where the name a provider knows a model by is.
    id_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)]
    #: Where the label of a model is.
    label_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)] | None = None
    #: Where the kind of a model is.
    type_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)] | None = None
    #: Where the price of a model is. The first one that holds a price
    #: wins.
    price_selectors: Annotated[tuple[str, ...], TupleOf] = ()
    #: Where it says that a model may not be used.
    available_selector: Annotated[str, Field(min_length=1, max_length=_MAX_SELECTOR)] | None = None

    @field_validator("path")
    @classmethod
    def _path(cls, value: str) -> str:
        return _check_relative_path(value, "catalog path")

    @field_validator("collection_selector", "id_selector", "label_selector",
                     "type_selector", "available_selector")
    @classmethod
    def _selector(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not selector_is_valid(value):
            raise ValueError("that selector may not be read")
        return value

    @field_validator("price_selectors")
    @classmethod
    def _prices(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for selector in value:
            if not selector_is_valid(selector):
                raise ValueError("that selector may not be read")
        return value


class ProviderDefinition(BaseModel):
    """One provider, described by data."""

    model_config = ConfigDict(strict=True, extra="forbid")

    #: The version of this format.
    schema_version: Literal[1]
    #: The name of the provider. It is the name of the connector, and
    #: the name of its file.
    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,62}$")]
    #: The name the operator reads.
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    #: Where the service lives. Public services use HTTPS; plain HTTP is
    #: possible only with the private-network switch and request-time proof.
    #: Never with a user name, query or fragment.
    base_url: Annotated[str, Field(min_length=1, max_length=400)]
    #: The name of the keystore account the key of this provider lives
    #: under. It is a name and never a key.
    key_account: Annotated[str, Field(min_length=1, max_length=120)]
    #: The header the key is sent in.
    auth_header: Annotated[str, Field(min_length=1, max_length=64)]
    #: What is put in front of the key.
    auth_prefix: Annotated[str, Field(max_length=64)] = ""
    #: The headers the provider is called with, always.
    static_headers: dict[str, str] = Field(default_factory=dict)
    #: Whether the provider may be used at all.
    enabled: StrictBool = True
    #: Whether the provider may live on a private network. Off unless
    #: the operator says so.
    allow_private_network: StrictBool = False
    #: How long the provider may take.
    timeout_s: Annotated[float, BeforeValidator(_to_float), Field(ge=1, le=1800)] = 1800
    #: How often the provider is asked about a job.
    poll_interval_s: Annotated[float, BeforeValidator(_to_float), Field(ge=0.5, le=600)] = 5
    #: The largest encoded JSON request this provider accepts.
    max_request_body_bytes: Annotated[StrictInt, Field(ge=1)] | None = None
    #: Whether the price of this provider is unknown. A provider with an
    #: unknown price counts as nothing toward the spend limits, and the
    #: limits cannot hold it.
    cost_unknown: StrictBool = False
    #: How many jobs of this provider may be on their way at once. One
    #: is the plain way; a provider that takes several at once says so.
    max_parallel: Annotated[StrictInt, Field(ge=1, le=8)] = 1
    #: What the answers of this provider mean here. The key is the
    #: status of the answer and the value says what this studio makes
    #: of it. The words are the words of this studio.
    error_map: dict[str, ErrorDefinition] = Field(default_factory=dict)
    #: A free request that only says whether the key is good, for the
    #: Test button in Settings. Answered 200 when it is.
    key_check_path: Annotated[str, Field(min_length=1, max_length=400)] | None = None
    #: Where the live lists of the models of this provider are read. A
    #: provider may publish different lists for different kinds of work.
    model_catalogs: Annotated[tuple[ModelCatalog, ...], TupleOf] = ()
    #: What this provider can be asked to do.
    operations: Annotated[tuple[OperationDefinition, ...], TupleOf, Field(min_length=1)]

    @field_validator("key_check_path")
    @classmethod
    def _key_check_path(cls, value: str | None) -> str | None:
        return None if value is None else _check_relative_path(value, "key check path")

    @field_validator("base_url")
    @classmethod
    def _base_url(cls, value: str) -> str:
        text = str(value or "").strip()
        if not text or any(char.isspace() for char in text):
            raise ValueError("the address is not an address")
        parts = urlsplit(text)
        if parts.scheme.lower() not in ("http", "https"):
            raise ValueError("the address must be http or https")
        if not parts.hostname:
            raise ValueError("the address has no host")
        try:
            parts.port
        except ValueError as exc:
            raise ValueError("the address has an invalid port") from exc
        if parts.username is not None or parts.password is not None:
            raise ValueError("the address may not carry a user name")
        if parts.query or parts.fragment:
            raise ValueError("the address may not carry a query or a fragment")
        if not HOST_NAME.match(parts.hostname):
            raise ValueError("the address must name a plain host")
        return text.rstrip("/")

    @field_validator("key_account")
    @classmethod
    def _key_account(cls, value: str) -> str:
        if not ACCOUNT_NAME.match(value):
            raise ValueError("the key account may only use letters, digits and underscores")
        return value

    @field_validator("auth_header")
    @classmethod
    def _auth_header(cls, value: str) -> str:
        if not HEADER_NAME.match(value):
            raise ValueError("the authentication header has no name")
        if value.lower() in FORBIDDEN_HEADERS or value.lower().startswith("proxy-"):
            raise ValueError("that header may not be chosen")
        return value

    @field_validator("auth_prefix")
    @classmethod
    def _auth_prefix(cls, value: str) -> str:
        if "\n" in value or "\r" in value:
            raise ValueError("the authentication prefix may not hold a line break")
        return value

    @field_validator("static_headers")
    @classmethod
    def _static_headers(cls, value: dict[str, str]) -> dict[str, str]:
        for name, text in value.items():
            if name.lower() not in ALLOWED_STATIC_HEADERS:
                raise ValueError("only Accept and Content-Type may be set by hand")
            if name.lower() in FORBIDDEN_HEADERS or name.lower().startswith("proxy-"):
                raise ValueError("that header may not be set")
            if "{" in text or "}" in text:
                raise ValueError("a header set by hand must be a plain value")
            if "\r" in text or "\n" in text:
                raise ValueError("a header set by hand may not hold a line break")
            if len(text) > 512:
                raise ValueError("that header value is too long")
        return value

    @field_validator("error_map")
    @classmethod
    def _error_map(cls, value: dict[str, ErrorDefinition]) -> dict[str, ErrorDefinition]:
        for status in value:
            if not status.isdigit() or not 100 <= int(status) <= 599:
                raise ValueError("that is not a status of a service")
        return value

    @model_validator(mode="after")
    def _the_provider_holds_together(self) -> "ProviderDefinition":
        if urlsplit(self.base_url).scheme.lower() == "http" and not self.allow_private_network:
            raise ValueError(
                "plain http requires the private-network switch"
            )
        chosen = self.auth_header.lower()
        for name in self.static_headers:
            if name.lower() == chosen:
                raise ValueError(
                    "the authentication header may not also be set by hand"
                )
        seen: set[str] = set()
        for operation in self.operations:
            key = operation.operation.value
            if key in seen:
                raise ValueError("an operation may be declared only once")
            seen.add(key)
        return self

    @model_validator(mode="after")
    def _a_provider_that_carries_media_says_how_large_a_request_may_be(
        self,
    ) -> "ProviderDefinition":
        """A provider that carries media in the request must have a cap.

        The media is read, encoded and made much larger before it is
        sent. Without a declared cap there is nothing to hold it down,
        and one big input may take this Mac apart.
        """

        if self.max_request_body_bytes is not None:
            return self
        for operation in self.operations:
            templates: list[Any] = [operation.request_template]
            for model in operation.models:
                templates.append(model.request_template)
                templates.append(model.quote_template)
            if operation.quote is not None:
                templates.append(operation.quote.body_template)
            if operation.poll is not None:
                templates.append(operation.poll.body_template)
            for template in templates:
                if template is not None and _uses_data_url(template):
                    raise ValueError(
                        "a provider that carries media in the request must say "
                        "how large a request of its own may be"
                    )
        return self

    # -- what the rest of the studio reads --------------------------------

    @property
    def provider_id(self) -> str:
        """The name of the provider."""

        return self.id

    def operation(self, name: str) -> OperationDefinition | None:
        """The operation of that name, when this provider has it."""

        for operation in self.operations:
            if operation.operation.value == str(name):
                return operation
        return None

    def to_document(self) -> dict[str, Any]:
        """The definition as the JSON document that is written down."""

        return self.model_dump(mode="json")
