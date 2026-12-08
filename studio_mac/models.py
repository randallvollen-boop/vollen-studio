"""Shared enums and the public request/response models.

Everything in this module is part of the HTTP surface: the browser and any
other client see these shapes. Nothing here reads the disk, the database or
the environment, so the module can be imported from anywhere in the package.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from studio_mac.limits import (
    ABSOLUTE_MAX_CHARACTERS,
    ABSOLUTE_MAX_LORAS,
    ABSOLUTE_MAX_REFERENCES,
)
from studio_mac.video_costs import DEFAULT_PROVIDER_ID, usd_to_ticks

#: The most reference pictures one job may carry: the encoder of the
#: Qwen family takes sixteen, and no family takes more.
MAX_REFERENCE_PICTURES = ABSOLUTE_MAX_REFERENCES

#: The most LoRAs one job may carry: four is enough for a look to be
#: made of, and a fifth would only fight the others.
MAX_LORAS = ABSOLUTE_MAX_LORAS

#: The absolute ceiling; the engine-specific reference budget is enforced
#: when the job is submitted.
MAX_CHARACTERS = ABSOLUTE_MAX_CHARACTERS

#: The most voices one clip may name: three is what the providers take.
MAX_VIDEO_VOICES = 3

#: The name a voice may have. A provider knows its voices by a plain
#: name, and the studio never makes one up.
VOICE_ID = re.compile(r"^[a-z0-9_-]{1,40}$")


def _not_a_switch(value: Any) -> Any:
    """A number is a number: a JSON true or false is not one.

    A switch that arrives where a number is expected is refused, so that
    a setting never means two things at once.
    """

    if isinstance(value, bool):
        raise ValueError("this is a number, not a switch")
    return value


#: A number of megapixels: an int or a float, never a switch.
Megapixels = Annotated[float, BeforeValidator(_not_a_switch)]

#: A number of ticks: a ten-billionth of a dollar, counted as a whole
#: number and never as a float. The money of this product is ticks from
#: the moment it leaves the screen.
TickValue = Annotated[StrictInt, Field(ge=0)]

#: The timezone this Mac falls back to when the system does not say.
DEFAULT_OPERATOR_TIMEZONE = "America/New_York"

#: The time zone the times of the jobs are told in. It is the zone of the
#: operator, and it is a choice: the times may be read in another one.
DEFAULT_TIME_ZONE = "America/New_York"

#: The name a service may have in the choice of the operator.
SERVICE_ID = re.compile(r"^[a-z][a-z0-9_]{1,62}$")

#: The name a model may have in the choice of the operator.
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

#: The name a model of the custom service may have. The custom service
#: publishes names of its own: they may carry a colon and a slash, and
#: they may be longer than a name of this studio.
CUSTOM_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")


@lru_cache(maxsize=1)
def system_timezone_name() -> str:
    """The name of the timezone this Mac is in.

    macOS and Linux keep it in the ``/etc/localtime`` link. The name is
    checked against the zone database before it is used: a name this Mac
    does not know is never stored.
    """

    candidate = ""
    try:
        target = os.readlink("/etc/localtime")
    except OSError:
        target = ""
    if target:
        marker = "zoneinfo/"
        if marker in target:
            candidate = target.rsplit(marker, 1)[-1]
    if candidate:
        try:
            ZoneInfo(candidate)
        except Exception:  # noqa: BLE001 - a name the Mac does not know
            candidate = ""
    if candidate:
        return candidate
    try:
        ZoneInfo(DEFAULT_OPERATOR_TIMEZONE)
    except Exception:  # noqa: BLE001 - no zone database at all
        return "UTC"
    return DEFAULT_OPERATOR_TIMEZONE


#: The most characters the text of one family may hold: the same as the
#: other instruction texts of the Mac.
MAX_FAMILY_RULE_CHARS = 4000

#: The text the operator writes for one family: the best practice of
#: that model.
FamilyRuleText = Annotated[str, Field(max_length=MAX_FAMILY_RULE_CHARS)]


def _known_family_rules(value: dict[str, str]) -> dict[str, str]:
    """Only the families this Mac knows may hold a text of their own.

    The key of a family is the name its text is stored under, and the
    families are the ones of the registry. A key that belongs to no
    family is refused: a text that no model would ever read is a
    mistake, not a setting.

    The registry is read here and not at the top of the module: this
    module is the shape of the API and may be imported from anywhere in
    the package, and the registry is not part of that shape.
    """

    from studio_mac.families import advisor_rule_keys

    known = set(advisor_rule_keys())
    unknown = sorted(key for key in value if key not in known)
    if unknown:
        raise ValueError("unknown family rule: " + ", ".join(unknown))
    for key, text in value.items():
        if len(text) > MAX_FAMILY_RULE_CHARS:
            raise ValueError("the text of " + key + " is too long")
    return value


#: The texts the operator writes for the families, by the name of the
#: part they belong to. An empty text means the text this Mac ships
#: with.
FamilyRules = Annotated[
    dict[str, FamilyRuleText],
    AfterValidator(_known_family_rules),
]

# --------------------------------------------------------------------------
# enums
# --------------------------------------------------------------------------


class ConnectorKind(StrEnum):
    LOCAL = "local"
    REMOTE = "remote"
    API = "api"
    BROWSER = "browser"


class PrivacyClass(StrEnum):
    LOCAL_ONLY = "local_only"
    #: A service on the operator's own network: the pictures travel, but
    #: they stay inside the house or the tailnet, and no consent is asked
    #: for every picture.
    PRIVATE_NETWORK = "private_network"
    TAILNET = "tailnet"
    OFFBOX_MEDIA = "offbox_media"
    OFFBOX_DESCRIPTION = "offbox_description"


class ConnectorState(StrEnum):
    ACTIVE = "active"
    DOWN = "down"
    DISABLED = "disabled"
    NOT_SET_UP = "not_set_up"


class JobState(StrEnum):
    QUEUED = "queued"
    SUBMITTED = "submitted"
    RUNNING = "running"
    FETCHING = "fetching"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class MediaType(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    #: A sound on its own: a voice, or what was taken away from it.
    AUDIO = "audio"
    #: Words on their own: the transcript of a sound.
    TEXT = "text"


class Operation(StrEnum):
    """What a job asks a service to do.

    The names are the ones the plan of the video parity work settled on:
    a picture from words (``t2i``), a picture with a picture (``edit``), a
    clip from words (``t2v``), a clip from a picture (``i2v``) and the
    operations that follow them.
    """

    T2I = "t2i"
    EDIT = "edit"
    T2V = "t2v"
    I2V = "i2v"
    FIRST_LAST = "first_last"
    EXTEND = "extend"
    RESTYLE = "restyle"
    MOTION_REF = "motion_ref"
    REFS = "refs"
    REPLACE = "replace"
    AUDIO = "audio"
    UPSCALE = "upscale"
    #: Put clips of this Mac one after the other, as one clip.
    JOIN = "join"
    #: Keep a part of a clip of this Mac.
    TRIM = "trim"
    #: Take one picture from a clip of this Mac.
    FRAME = "frame"
    #: Put a sound into a clip, or mix it with the sound that is there.
    ADD_SOUND = "add_sound"
    #: Make a clip out of the frames of a title card.
    TITLE_CARD = "title_card"
    #: Keep the voice of a sound and take the rest of it away.
    VOICE_CLEAN = "voice_clean"
    #: Turn the sound of a job into words.
    SPEECH_TO_TEXT = "speech_to_text"


class JobInputRole(StrEnum):
    """What one input of a job is for.

    The role says what the input does, and not what it is: a
    ``start_frame`` is a picture, and a ``source_video`` is a clip. The
    service says which roles it takes.
    """

    START_FRAME = "start_frame"
    END_FRAME = "end_frame"
    SOURCE_VIDEO = "source_video"
    REFERENCE_IMAGE = "reference_image"
    REFERENCE_IMAGES = "reference_images"
    MOTION_VIDEO = "motion_video"
    AUDIO = "audio"


class JobInputSource(StrEnum):
    """Where one input of a job comes from.

    Every source is a place this Mac already keeps: a picture of a job
    that finished, a picture of the library, a clip of the Videos library
    or a file that was imported.
    """

    JOB_ARTIFACT = "job_artifact"
    LIBRARY_ASSET = "library_asset"
    VIDEO_LIBRARY = "video_library"
    UPLOAD = "upload"


class AssetKind(StrEnum):
    CHARACTER = "character"
    POSE = "pose"
    OUTFIT = "outfit"
    LOCATION = "location"


class ArtifactStorage(StrEnum):
    OWNED = "owned"
    LEGACY_REFERENCE = "legacy_reference"


#: States a job never leaves.
TERMINAL_JOB_STATES = frozenset({JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED})

#: Privacy classes that send media or text off this Mac.
OFFBOX_PRIVACY_CLASSES = frozenset(
    {
        PrivacyClass.TAILNET,
        PrivacyClass.OFFBOX_MEDIA,
        PrivacyClass.OFFBOX_DESCRIPTION,
    }
)

#: The capabilities a job may ask for.
CAPABILITIES = ("t2i", "edit", "describe", "image_generation", "video_generation")

#: How many local jobs may wait at the same time. The running one is not
#: counted: this is the number of pictures that wait for their turn.
MAX_WAITING_LOCAL_JOBS = 12


# --------------------------------------------------------------------------
# requests
# --------------------------------------------------------------------------


class ErrorBody(BaseModel):
    code: str
    message: str
    field: str | None = None


class ReferenceInput(BaseModel):
    """One reference picture of a job.

    A reference names ONE picture: a picture of a library, or a picture
    of the gallery. It never names both: a job that carried both would
    read one picture and be named after the other, and the picture that
    was read and the picture that was named would not be the same one.
    """

    asset_id: str | None = None
    job_id: str | None = None
    artifact_id: str | None = Field(default=None, max_length=120)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_picture(self) -> "ReferenceInput":
        """Refuse a reference that names two pictures."""

        if self.asset_id and self.job_id:
            raise ValueError(
                "a reference names one picture: a library picture or a "
                "gallery picture, not both"
            )
        if self.artifact_id is not None and not self.job_id:
            raise ValueError("an artifact belongs to a job picture")
        return self


def parse_gallery_picture_id(value: object) -> tuple[str, str] | None:
    """Parse a borrowed picture identity without resolving or changing it."""

    if not isinstance(value, str) or not value.startswith("gallery:"):
        return None
    parts = value.split(":")
    if len(parts) != 3:
        return None
    job_id, artifact_id = parts[1], parts[2]
    if not job_id or not artifact_id:
        return None
    return job_id, artifact_id


class JobInput(BaseModel):
    """One typed input of a job.

    The role says what the input is for and the source says where it
    comes from. The id names the row of that source. A job artifact may
    be named exactly, by ``artifact_id``, or by its place in the list of
    the artifacts of that job, by ``ordinal`` - never by both.
    """

    role: JobInputRole
    source: JobInputSource
    id: str = Field(min_length=1, max_length=120)
    artifact_id: str | None = Field(default=None, max_length=120)
    ordinal: int | None = Field(default=None, ge=0)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_selector(self) -> "JobInput":
        """Refuse an input that names its picture twice, or names it in a
        way only a job artifact understands."""

        if self.artifact_id is not None and self.ordinal is not None:
            raise ValueError(
                "an input names one picture: an artifact or a place in the "
                "list, not both"
            )
        if (
            self.artifact_id is not None or self.ordinal is not None
        ) and self.source not in (
            JobInputSource.JOB_ARTIFACT,
            JobInputSource.UPLOAD,
        ):
            raise ValueError(
                "only a job artifact or an upload names an artifact or a "
                "place in the list"
            )
        return self


class RecipeInput(BaseModel):
    """One input of a recipe card, fixed or supplied by an earlier card."""

    role: JobInputRole
    from_card: str | None = Field(default=None, min_length=1, max_length=40)
    source: JobInputSource | None = None
    id: str | None = Field(default=None, min_length=1, max_length=120)
    artifact_id: str | None = Field(default=None, max_length=120)
    ordinal: int | None = Field(default=None, ge=0)
    #: Where the screen shows the input (character, pose, outfit, location,
    #: source, extra...). Only for the screen that edits the card; the run
    #: never reads it.
    slot: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,30}$")
    #: A short name for a fixed input, for the card ("Raven", "fight.mp4").
    label: str | None = Field(default=None, max_length=80)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_source(self) -> "RecipeInput":
        """A card either points back, or names one fixed input."""

        fixed = self.source is not None
        if fixed == (self.from_card is not None):
            raise ValueError("an input names one earlier card or one fixed source")
        if fixed and self.id is None:
            raise ValueError("a fixed input needs its id")
        if not fixed and any(
            value is not None for value in (self.id, self.artifact_id, self.ordinal)
        ):
            raise ValueError("an earlier-card input has no fixed source fields")
        if (
            self.artifact_id is not None or self.ordinal is not None
        ) and self.source not in (JobInputSource.JOB_ARTIFACT, JobInputSource.UPLOAD):
            raise ValueError("only a job artifact or an upload names an artifact or a place")
        if self.artifact_id is not None and self.ordinal is not None:
            raise ValueError("an input names an artifact or a place, not both")
        return self


class RecipeTake(BaseModel):
    """One finished result of a card, kept so the operator can choose."""

    take_id: str
    job_id: str | None = None
    output: dict[str, Any]
    completed_at: datetime
    model_config = ConfigDict(extra="forbid")


class RecipeCard(BaseModel):
    """One step of a recipe, with its definition and server-owned result."""

    card_id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    type: Literal["picture", "save", "clip", "frame", "join", "add_sound"]
    title: str = Field(max_length=80)
    request: dict[str, Any] = Field(default_factory=dict)
    inputs: list[RecipeInput] = Field(default_factory=list, max_length=16)
    library_kind: Literal["character", "pose", "outfit", "location"] | None = None
    library_name: str | None = Field(default=None, max_length=80)
    at_seconds: float | None = Field(default=None, ge=0)
    status: Literal["waiting", "making", "done", "failed"] = "waiting"
    job_id: str | None = None
    output: dict[str, Any] | None = None
    error: str | None = None
    #: When the card was last sent: a job linked to the card counts as this
    #: run's job only when it was made after this moment.
    started_at: datetime | None = None
    #: Whether the recipe stops after this card, so the operator can choose
    #: which result the cards after it use. Off unless it is asked for.
    pause_after: bool = False
    #: Every result this card made, oldest first. The server owns it.
    takes: list[RecipeTake] = Field(default_factory=list)
    #: The take the cards after this card use. The server owns it.
    selected_take_id: str | None = None
    model_config = ConfigDict(extra="forbid")

    @field_validator("request")
    @classmethod
    def _small_request(cls, value: dict[str, Any]) -> dict[str, Any]:
        """A card holds a request, not an unbounded blob of old work."""

        try:
            size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            raise ValueError("the request must be a JSON object") from exc
        if size > 16 * 1024:
            raise ValueError("the request is too large")
        return value


class RecipeDocument(BaseModel):
    revision: int = Field(ge=1)
    cards: list[RecipeCard] = Field(min_length=1, max_length=20)
    paused_after_restart: bool = False
    #: The card the recipe waits at, so the operator can choose a result.
    paused_after_card_id: str | None = None
    model_config = ConfigDict(extra="forbid")


class RecipeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    cards: list[RecipeCard] = Field(min_length=1, max_length=20)
    model_config = ConfigDict(extra="forbid")


class RecipeUpdate(RecipeCreate):
    revision: int = Field(ge=1)


class RecipePublic(RecipeDocument):
    recipe_id: str
    name: str
    created_at: datetime
    updated_at: datetime
    running: bool = False


class RecipeSummary(BaseModel):
    recipe_id: str
    name: str
    revision: int
    created_at: datetime
    updated_at: datetime


class RecipeListResponse(BaseModel):
    items: list[RecipeSummary]


def _recipe_error(card: RecipeCard, message: str) -> None:
    """Stop on a definition that cannot become one ordered run."""

    from studio_mac.errors import StudioMacError

    raise StudioMacError(
        "recipe_invalid",
        f"Card {card.card_id}: {message}",
        status=422,
        field="cards",
        public=True,
    )


def _fixed_media(item: RecipeInput) -> str | None:
    """The fixed sources whose kind is known without reading a row."""

    if item.source is JobInputSource.LIBRARY_ASSET:
        return "image"
    if item.source is JobInputSource.VIDEO_LIBRARY:
        return "video"
    return None


def validate_recipe(cards: list[RecipeCard], *, complete: bool = True) -> None:
    """Check the parts of a recipe that do not depend on live services.

    A draft is saved half built (``complete=False``): only what can never be
    right is refused - a card named twice, a card that points forward, a
    picture where a clip belongs, too many inputs. What is still to fill (a
    save's name, a join's second clip) is refused when the recipe is run.
    """

    from studio_mac.registry import role_media

    seen: dict[str, RecipeCard] = {}
    output_media = {
        "picture": "image",
        "save": "image",
        "frame": "image",
        "clip": "video",
        "join": "video",
        "add_sound": "video",
    }
    for card in cards:
        if card.card_id in seen:
            _recipe_error(card, "has the same id as an earlier card")
        for item in card.inputs:
            media = _fixed_media(item)
            if item.from_card is not None:
                source = seen.get(item.from_card)
                if source is None:
                    _recipe_error(card, f"names {item.from_card}, which must be earlier")
                media = output_media[source.type]
            wanted = role_media(item.role)
            if media is not None and media != wanted:
                _recipe_error(card, f"{item.role.value} needs a {wanted}")
        problem = _card_request_problem(card, complete=complete)
        if problem:
            _recipe_error(card, problem)
        if card.request.get("references"):
            # A card lists every picture as a typed input, in compose order,
            # so library picks and earlier cards mix; Create converts its
            # references when a card is saved.
            _recipe_error(card, "lists its pictures as inputs, not references")
        if card.type == "save":
            if len(card.inputs) > 1 or (complete and len(card.inputs) != 1):
                _recipe_error(card, "needs one picture input")
            item = card.inputs[0] if card.inputs else None
            media = _fixed_media(item) if item is not None else None
            if item is not None and item.from_card is not None:
                media = output_media[seen[item.from_card].type]
            # A gallery job's kind is known only when it runs; the runner
            # checks it then.
            if media is not None and media != "image":
                _recipe_error(card, "needs one picture input")
            if complete and (not card.library_kind or not card.library_name):
                _recipe_error(card, "needs a library kind and name")
        elif card.type == "frame":
            if len(card.inputs) > 1 or (complete and len(card.inputs) != 1):
                _recipe_error(card, "needs one video input")
            item = card.inputs[0] if card.inputs else None
            media = _fixed_media(item) if item is not None else None
            if item is not None and item.from_card is not None:
                media = output_media[seen[item.from_card].type]
            # A gallery job's kind is known only when it runs; the runner
            # checks it then.
            if media is not None and media != "video":
                _recipe_error(card, "needs a video input")
        elif card.type == "join":
            if len(card.inputs) > 10 or (complete and len(card.inputs) < 2):
                _recipe_error(card, "needs two to ten video inputs")
            for item in card.inputs:
                media = _fixed_media(item)
                if item.from_card is not None:
                    media = output_media[seen[item.from_card].type]
                if media != "video":
                    _recipe_error(card, "needs video inputs")
        elif card.type == "add_sound":
            # One clip and one sound, and nothing else.
            counts: dict[JobInputRole, int] = {}
            for item in card.inputs:
                if item.role not in (JobInputRole.SOURCE_VIDEO, JobInputRole.AUDIO):
                    _recipe_error(card, "needs one clip and one sound")
                counts[item.role] = counts.get(item.role, 0) + 1
            if counts.get(JobInputRole.SOURCE_VIDEO, 0) > 1 or counts.get(
                JobInputRole.AUDIO, 0
            ) > 1:
                _recipe_error(card, "needs one clip and one sound")
            if complete and (
                counts.get(JobInputRole.SOURCE_VIDEO, 0) != 1
                or counts.get(JobInputRole.AUDIO, 0) != 1
            ):
                _recipe_error(card, "needs one clip and one sound")
        seen[card.card_id] = card


def card_job_fields(card: RecipeCard) -> dict[str, Any]:
    """The /api/jobs body a card sends, without its inputs: the one place the
    card's request becomes a job request (the driver and the checks use it)."""

    data = dict(card.request)
    if "service" in data and "connector_id" not in data:
        data["connector_id"] = data.pop("service")
    if "engine" in data and "engine_id" not in data:
        data["engine_id"] = data.pop("engine")
    data.setdefault("tool_id", "recipe")
    if card.type == "frame":
        data.update(
            connector_id="local_ffmpeg",
            capability="frame",
            engine_id="ffmpeg",
            at_seconds=card.at_seconds,
        )
    elif card.type == "join":
        data.setdefault("connector_id", "local_ffmpeg")
        data.setdefault("capability", "join")
        data.setdefault("engine_id", "ffmpeg")
    elif card.type == "add_sound":
        # The sound is put into the clip here, on this Mac: the card may not
        # name another service.
        data.update(
            connector_id="local_ffmpeg",
            capability="add_sound",
            engine_id="ffmpeg",
        )
    return data


def request_problem(errors: list[Any]) -> str:
    """The first thing wrong with a card's request, in plain words."""

    for item in errors:
        loc = [str(part) for part in item.get("loc") or () if not isinstance(part, int)]
        field = loc[0] if loc else ""
        if field in ("inputs", "offbox_consent"):
            continue
        kind = str(item.get("type") or "")
        if kind == "extra_forbidden":
            return f"{field} is not a setting of this card"
        if kind == "missing":
            return f"{field} is missing"
        if field:
            return f"{field}: {item.get('msg') or 'is not valid'}"
    return "its settings are not valid"


def _card_request_problem(card: RecipeCard, *, complete: bool) -> str:
    """What is wrong with the request a picture, clip or join card would send.

    A draft is only refused for what can never be right (a setting the job
    does not have, a value of the wrong kind); a missing setting waits for
    the run. Checks the screen's whole request lives in, not the inputs.
    """

    if card.type not in ("picture", "clip", "join", "add_sound"):
        return ""
    data = card_job_fields(card)
    data["inputs"] = []
    try:
        JobSubmitRequest.model_validate(data)
    except ValidationError as exc:
        field_errors = [
            item for item in exc.errors()
            if (item.get("loc") or ()) and str((item.get("loc") or ("",))[0]) not in ("inputs",)
            and (complete or item.get("type") != "missing")
        ]
        if field_errors:
            return request_problem(field_errors)
    return ""


def preflight_recipe(app: Any, cards: list[RecipeCard]) -> list[str]:
    """Return live service problems that are checked only when a run starts."""

    problems: list[str] = []
    for card in cards:
        if card.type not in ("picture", "clip", "frame", "join", "add_sound"):
            continue
        request = card.request
        if card.type in ("add_sound",):
            # The runner uses the card's own fields, so the check must ask
            # about the same ones: a card may not disagree with itself.
            fields = card_job_fields(card)
            connector_id = str(fields.get("connector_id") or "")
            capability = str(fields.get("capability") or "")
            engine_id = str(fields.get("engine_id") or "")
        else:
            local_ffmpeg = card.type in ("frame", "join")
            connector_id = str(
                request.get("connector_id")
                or request.get("service")
                or ("local_ffmpeg" if local_ffmpeg else "")
            )
            capability = str(
                request.get("capability") or (card.type if local_ffmpeg else "")
            )
            engine_id = str(
                request.get("engine_id")
                or request.get("engine")
                or ("ffmpeg" if local_ffmpeg else "")
            )
        envelope = app.state.registry.capability_spec(connector_id, capability)
        engine = (
            app.state.registry.engine_spec(connector_id, capability, engine_id)
            if envelope is not None and engine_id
            else None
        )
        if envelope is None or engine is None or not engine.proven:
            problems.append(f"Card {card.card_id}: its engine is not published")
            continue
        model = next(
            (item for item in envelope.models if item.engine_id == engine_id), None
        )
        duration = request.get("video_duration_s", request.get("duration"))
        resolution = request.get("video_resolution", request.get("resolution"))
        if model is not None and duration is not None and model.durations_s:
            if int(duration) not in model.durations_s:
                choices = ", ".join(str(value) for value in model.durations_s)
                problems.append(
                    f"Card {card.card_id}: that model makes clips of {choices} seconds"
                )
        if model is not None and resolution is not None and model.resolutions:
            if str(resolution) not in model.resolutions:
                choices = ", ".join(model.resolutions)
                problems.append(
                    f"Card {card.card_id}: that model makes clips at {choices}"
                )
        counts: dict[JobInputRole, int] = {}
        for item in card.inputs:
            counts[item.role] = counts.get(item.role, 0) + 1
        slots = {slot.role: slot for slot in envelope.input_slots}
        for role, count in counts.items():
            slot = slots.get(role)
            if slot is not None and count > slot.max_count:
                problems.append(
                    f"Card {card.card_id}: {role.value} has too many inputs"
                )
    return problems


class LoraUse(BaseModel):
    """One LoRA of a request: which one, and how hard it pushes.

    The LoRA is one of the operator's own: the file lives in ComfyUI's
    folder, and the id names the row that says which one it is. The
    strength says how hard it pushes: zero is off, one is the strength
    the file asks for, two is twice as hard. A strength that is left out
    is the strength the LoRA was saved with in the library.
    """

    lora_id: str = Field(min_length=1, max_length=512)
    strength: float | None = Field(default=None, ge=0.0, le=2.0)
    model_config = ConfigDict(extra="forbid")


class LeadLoraUse(BaseModel):
    """One LoRA that rides in front of the speed LoRA of the model.

    The LoRAs of the operator ride behind the speed LoRA, at the end of
    the chain of the model. A LoRA of a tool rides in front of it, so
    that the speed LoRA is still the last thing before the picture is
    made - and the fast steps of the model still hold.

    The name is the name ComfyUI knows the file by: the file lives in the
    folder of the LoRAs of the picture service, and it belongs to the
    tool, not to the operator.
    """

    name: str = Field(min_length=1, max_length=200)
    strength: float = Field(default=1.0, ge=0.0, le=2.0)
    model_config = ConfigDict(extra="forbid")


class EditBox(BaseModel):
    """The box of a picture that a Redo-a-box edit redraws, as shares of
    the picture's width and height (0 to 1) from its top-left corner."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)
    model_config = ConfigDict(extra="forbid")


class CharacterUse(BaseModel):
    """One character of a picture: the person, and the face they wear.

    The expression is the WORDS of it, not an id: the operator may change
    the words in their own list, and the picture keeps the words it was
    made with. The id of the entry of the operator's list it came from is
    kept beside them, so that the screen may find the chip again.
    """

    asset_id: str = Field(min_length=1, max_length=120)
    expression: str | None = Field(default=None, max_length=200)
    expression_id: str | None = Field(default=None, max_length=40)
    model_config = ConfigDict(extra="forbid")


class JobSubmitRequest(BaseModel):
    tool_id: str
    connector_id: str
    #: What the job asks the service to do. The old names are still read:
    #: a client that says ``image_generation`` or ``video_generation`` is
    #: answered, and the runner gives it the canonical name.
    capability: Operation | Literal[
        "image_generation",
        "video_generation",
        "describe",
        "cutout",
        "image_upscale",
    ]
    #: The words of the clip.  A clip that makes its own sound reads them
    #: in a text encoder that has no cap of its own, so the words may be
    #: long: nothing is cut, and a clip whose words are too long is
    #: refused.
    prompt: str = Field(default="", max_length=12000)
    engine_id: str
    width: int | None = None
    height: int | None = None
    #: How an edit takes its size: follow the first picture, or use the
    #: width and height of the request.
    edit_size: Literal["match", "set"] = "match"
    #: Redo a box: only this box of the first picture is redrawn, and the
    #: rest of the picture is kept as it is.
    edit_box: EditBox | None = None
    #: Describe: what the operator wants the description to focus on.
    describe_direction: str | None = Field(default=None, max_length=500)
    seed: int | None = Field(default=None, ge=0, le=4294967295)
    #: The typed inputs of the job. This is the shape that is written
    #: from here on; the old ``references`` are still read and are turned
    #: into typed inputs by the runner.
    inputs: list[JobInput] = Field(default_factory=list, max_length=16)
    references: list[ReferenceInput] = Field(
        default_factory=list, max_length=MAX_REFERENCE_PICTURES
    )
    #: The characters of the picture, in the order they were picked: the
    #: picture of each person and the expression they wear. The pictures
    #: themselves ride in ``references``; this says which of them are
    #: people, and what face each of them wears.
    #:
    #: It is the way a picture with one or more people in it is said. A request
    #: that says nothing here is read from its references: a picture whose
    #: library record says it is a character is a character of the
    #: picture. The old clients keep working.
    characters: list[CharacterUse] = Field(
        default_factory=list, max_length=MAX_CHARACTERS
    )
    #: The words of the pose the operator chose, when the pose was in
    #: words and not a picture: the WORDS of it, not an id. It is no
    #: picture of its own: it carries no reference and it counts for
    #: nothing in the picture limit. It travels with the job so that the
    #: recipe says which pose the picture was made with.
    word_pose: str | None = Field(default=None, max_length=200)
    #: How big a pose picture of this job is read, in megapixels. Null
    #: means the pose picture is read like any other one. The field is
    #: not here when the job was made before this setting existed: then
    #: the setting of the moment is used.
    pose_megapixels: Megapixels | None = None
    speed_lora: bool | None = None
    #: The LoRA the operator chose, and how hard it pushes. This is the
    #: old way of saying it, and it is still read: the one LoRA it names
    #: becomes the one entry of ``loras``. Nothing writes it any more.
    lora_id: str | None = Field(default=None, max_length=512)
    lora_strength: float | None = Field(default=None, ge=0.0, le=2.0)
    #: The LoRAs of the operator, each with its own strength. Up to
    #: four of them ride one picture, and the same LoRA may not be in the
    #: list twice: it would push twice for one name. This is the only
    #: shape that is written.
    loras: list[LoraUse] = Field(default_factory=list, max_length=MAX_LORAS)
    #: The LoRAs of the tools, each with its own strength. They ride in
    #: front of the speed LoRA of the model, and they are named by the
    #: file ComfyUI knows them by. Up to two of them ride one picture.
    lead_loras: list[LeadLoraUse] = Field(default_factory=list, max_length=2)
    parent_job_id: str | None = None
    offbox_consent: bool = False
    #: Whether the Advisor had a look at the words of this job. The words
    #: stay the operator's own; this only says that the Advisor helped
    #: with them, so that the recipe of the job says so too.
    advisor_used: bool = False
    #: The length of a clip, in seconds. It is here for a video job only:
    #: a picture has no length.
    video_duration_s: int | None = Field(default=None, ge=1, le=15)
    #: The resolution of a clip. The provider takes a shape and not a
    #: size, so a clip says which of the three it is.
    #: A named tier (480p, 720p, 1080p, 768P, 1080P) or a frame given as
    #: WIDTHxHEIGHT (a ComfyUI machine); the service checks it is one
    #: it offers.
    video_resolution: Annotated[
        str, StringConstraints(pattern=r"^(480p|720p|1080p|768P|1080P|[1-9][0-9]{1,4}x[1-9][0-9]{1,4})$")
    ] | None = None
    #: Whether the clip is made with a soundtrack of its own. It is set
    #: only for a model that may be asked for one; nothing is said about
    #: a model that has no such choice.
    video_sound: bool | None = None
    #: The app (a Freefield recipe) the words were built from, so Reuse
    #: can open it again with its choices.
    app_id: str | None = Field(default=None, max_length=80, pattern=r"^[a-z0-9-]+$")
    #: The choices of that app, by input id.
    app_values: dict[str, Annotated[str, Field(max_length=6000)]] | None = Field(
        default=None, max_length=30
    )
    #: Who in the clip is replaced, in words ("the person in the red
    #: dress"). Empty means the main person.
    replace_who: str | None = Field(default=None, max_length=200)
    #: The voices the clip is spoken with, by the names the provider
    #: knows them by, in the order they were chosen. The order matters:
    #: the first voice is the first one of the words. None says nothing
    #: about voices at all.
    video_voices: list[str] | None = None
    #: The part of a clip a trim keeps: the second it starts at and the
    #: second it ends at. They are here for a trim only: a join says
    #: nothing about them.
    trim_start_s: float | None = Field(default=None, ge=0.0)
    trim_end_s: float | None = Field(default=None, ge=0.0)
    #: The second of a clip a frame comes from. None keeps its last frame.
    at_seconds: float | None = Field(default=None, ge=0.0)
    #: Where a sound is put into a clip: the second of the clip the sound
    #: starts at. It is a plain number: a switch is not one.
    sound_start_s: Annotated[
        float, BeforeValidator(_not_a_switch), Field(ge=0.0, allow_inf_nan=False)
    ] = 0.0
    #: How loud a sound is put into a clip: a multiple of its own loudness.
    #: Zero is a sound that is heard not at all.
    sound_volume: Annotated[
        float, BeforeValidator(_not_a_switch), Field(ge=0.0, allow_inf_nan=False)
    ] = 1.0
    #: Whether a sound takes the place of the sound of the clip, or is
    #: mixed with it.
    sound_mode: Literal["replace", "mix"] = "replace"
    #: Which part of a clip a service keeps when the clip is longer than it
    #: takes: the first seconds, or the last ones.
    clip_keep: Literal["start", "end"] = "start"
    #: What Clean voice does with a sound or video. A video may stop after
    #: its soundtrack has been read. Either kind may keep the voice whole,
    #: take out its pauses, split its people, or have its words written down.
    voice_mode: Literal[
        "clean", "tight", "speakers", "sound", "words"
    ] = "clean"
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_lora_once(self) -> "JobSubmitRequest":
        """The same LoRA may not ride a picture twice."""

        seen: set[str] = set()
        for item in self.loras:
            key = str(item.lora_id).strip()
            if key in seen:
                raise ValueError(
                    "a LoRA may be used once: the same LoRA is in the list twice"
                )
            seen.add(key)
        return self

    @field_validator("video_voices")
    @classmethod
    def _voice_names(cls, value: list[str] | None) -> list[str] | None:
        """The voices of a clip, when they are named at all.

        A voice is named by the name the provider knows it by, and a clip
        may name no more than a few of them.
        """

        if value is None:
            return None
        if len(value) > MAX_VIDEO_VOICES:
            raise ValueError(
                f"a clip may name at most {MAX_VIDEO_VOICES} voices"
            )
        for item in value:
            if not isinstance(item, str) or not VOICE_ID.match(item):
                raise ValueError("that voice has no name the provider knows")
        return value


class DescribeRequest(BaseModel):
    #: The picture to describe. It is a picture of the gallery, or a
    #: picture of one of the libraries. One of the two is named.
    artifact_job_id: str | None = None
    asset_id: str | None = None
    profile: Literal["caption"] = "caption"
    #: What the operator wants the description to focus on, in their words.
    direction: str | None = Field(default=None, max_length=500)
    offbox_consent: Literal[True]
    model_config = ConfigDict(extra="forbid")


class DescribeResponse(BaseModel):
    description: str


class AdviseShape(BaseModel):
    """The shape of the picture the request will make."""

    width: int | None = Field(default=None, ge=1, le=8192)
    height: int | None = Field(default=None, ge=1, le=8192)
    model_config = ConfigDict(extra="forbid")


class AdviseReference(BaseModel):
    """One picture the request carries: the number it has, the role it
    plays and where it comes from.

    The name is what the client believes the picture is called. The Mac
    looks the name up in its own records and never sends this one.
    """

    n: int = Field(ge=1, le=MAX_REFERENCE_PICTURES)
    role: Literal[
        "source", "first", "last", "character", "pose", "outfit", "location", "reference"
    ]
    name: str | None = Field(default=None, max_length=60)
    asset_id: str | None = Field(default=None, max_length=120)
    job_id: str | None = Field(default=None, max_length=120)
    artifact_id: str | None = Field(default=None, max_length=120)
    ordinal: int | None = Field(default=None, ge=0)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_artifact_selector(self) -> "AdviseReference":
        if self.artifact_id is not None and self.ordinal is not None:
            raise ValueError("a reference names an artifact or a place, not both")
        if (self.artifact_id is not None or self.ordinal is not None) and not self.job_id:
            raise ValueError("only a gallery reference selects an artifact")
        return self


class AdviseDetails(BaseModel):
    """What the Advisor may be told about the request.

    The level decides how much of it goes out: the Mac takes away the
    parts the level does not allow, so a client cannot send more than the
    operator allowed.
    """

    shape: AdviseShape | None = None
    engine_id: str | None = Field(default=None, max_length=40)
    #: The service the request rides: a clip that makes its own sound
    #: gets its sound from the words.
    connector_id: str | None = Field(default=None, max_length=120)
    capability: Literal[
        "t2i", "edit", "t2v", "i2v", "first_last", "refs", "v2v", "audio"
    ] | None = None
    references: list[AdviseReference] = Field(
        default_factory=list, max_length=MAX_REFERENCE_PICTURES
    )
    style: str | None = Field(default=None, max_length=200)
    extra: str | None = Field(default=None, max_length=300)
    starter: str | None = Field(default=None, max_length=60)
    #: The words of a pose, when the pose was in words and not a picture.
    #: It is a pose of its own, so it goes with the request at every
    #: level: the structure level takes away the names and the extra
    #: words, but never the pose.
    pose_words: str | None = Field(default=None, max_length=200)
    #: How many reference clips and sounds a clip request carries. They are
    #: never sent; the Advisor is told they exist so it keeps their tags.
    videos: int | None = Field(default=None, ge=0, le=16)
    sounds: int | None = Field(default=None, ge=0, le=16)
    mode_id: str | None = Field(default=None, max_length=40)
    duration: float | None = Field(default=None, gt=0, le=3600)
    model_config = ConfigDict(extra="forbid")


class AdviseRequest(BaseModel):
    """What the Advisor is asked for.

    The consent is not optional: the words leave this Mac, so every
    request says so. The level says how much of the request goes with
    them: the words always, the names and the choices and the pictures
    only when the level allows them. Without a level, the level the
    operator saved in Settings is used.
    """

    prompt: str = Field(min_length=1, max_length=6000)
    mode: Literal["picture", "edit", "style", "video", "video_edit"] = "picture"
    context: str | None = Field(default=None, max_length=200)
    level: Literal["structure", "details", "pictures"] | None = None
    details: AdviseDetails | None = None
    include_private: bool = False
    skip_private: bool = False
    offbox_consent: Literal[True]
    model_config = ConfigDict(extra="forbid")


class AdviseResponse(BaseModel):
    """What the Advisor sends back."""

    suggestion: str = ""
    notes: list[str] = []
    model: str = ""
    elapsed_ms: int = 0
    private_pictures: int = 0


class ClientErrorBody(BaseModel):
    message: str = Field(max_length=2000)
    route: str = Field(default="", max_length=100)
    model_config = ConfigDict(extra="forbid")


class SaveToAssetsRequest(BaseModel):
    kind: AssetKind
    name: str = Field(min_length=1, max_length=60)
    model_config = ConfigDict(extra="forbid")


class PoseMakerRequest(BaseModel):
    """The request that makes one pose picture.

    The one picture the pose is copied from: a library picture or a
    picture of the gallery. One of the two is named, never both: the
    reference itself refuses a pair.
    """

    reference: ReferenceInput
    model_config = ConfigDict(extra="forbid")


class ComposeRequest(BaseModel):
    """The selection plus the asset descriptors the composer needs."""

    selection: dict[str, Any]
    assets: dict[str, Any] = Field(default_factory=dict)
    model_config = ConfigDict(extra="allow")


class StripRequest(ComposeRequest):
    prompt: str


class PresetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(max_length=6000)
    kind: Literal["picture", "video"] = "picture"
    model_config = ConfigDict(extra="forbid")


class PresetUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(max_length=6000)
    kind: Literal["picture", "video"] | None = None
    #: Whether the prompt shows as a chip. Not named keeps what it has.
    show_chip: StrictBool | None = None
    model_config = ConfigDict(extra="forbid")


class PresetCoverRequest(BaseModel):
    """The picture that stands for a saved prompt.

    ``clear`` takes the picture away again. Otherwise the job that made
    the picture is named, and the picture of that job with it: the
    first picture of the job when none is named.
    """

    job_id: str | None = Field(default=None, max_length=64)
    artifact_id: str | None = Field(default=None, max_length=64)
    clear: StrictBool = False
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------
# public views
# --------------------------------------------------------------------------


class ArtifactPublic(BaseModel):
    artifact_id: str
    media_type: MediaType
    mime_type: str
    byte_size: int
    width: int | None
    height: int | None
    duration_ms: int | None
    url: str
    thumbnail_url: str | None


class JobPublic(BaseModel):
    job_id: str
    tool_id: str
    connector_id: str
    connector_kind: ConnectorKind
    media_type: MediaType
    state: JobState
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    parent_job_id: str | None
    error: ErrorBody | None
    artifacts: list[ArtifactPublic]
    queue_position: int | None = None
    eta_s: int | None = None
    started_at: datetime | None = None
    estimate_s: int | None = None
    low_s: int | None = None
    high_s: int | None = None
    #: The words of the job, when the job made words: the transcript of
    #: a sound. It is here for the one job that is looked at, and never
    #: in a list of them.
    text: str | None = None
    #: Whether the operator marked the job Private.
    private: bool = False
    #: The first words of a job that is still on its way, for its tile.
    #: A finished job does not carry them. Like the queue sheet's, it is
    #: a preview of the words, never the words themselves.
    prompt_preview: str | None = None
    #: What a job that is still on its way was given, as small pictures
    #: for its tile. A finished job does not carry them.
    inputs: list["JobInputThumbPublic"] | None = None
    #: Safe labels of request inputs, for collapsed job details.
    inputs_summary: list["JobInputSummaryPublic"] = Field(default_factory=list)
    #: What the job asked the service to do, as the request named it: the
    #: mode of a clip ("restyle"), or the work of a picture. It says which
    #: work did not finish, and nothing else.
    capability: str | None = None
    #: How far a running job says it has come ("Piece 3 of 12, about 4 min
    #: left"). Only a job that reports it carries it, and only while it runs.
    progress_text: str | None = None


class JobInputThumbPublic(BaseModel):
    """One input of a job on its way: what it is and its small picture."""

    media: Literal["picture", "video", "sound"] = "picture"
    thumbnail_url: str | None = None


class JobInputSummaryPublic(BaseModel):
    role: str
    kind: Literal["picture", "video", "sound"]
    label: str


class JobPrivateRequest(BaseModel):
    """Mark a job Private, or not."""

    model_config = ConfigDict(extra="forbid")

    private: bool


class RecipeReferencePublic(BaseModel):
    """One thing that went into a picture: a library picture or another job."""

    kind: Literal["asset", "job"]
    id: str
    artifact_id: str | None = None
    name: str | None = None
    source: str | None = None
    thumbnail_url: str | None = None
    content_url: str | None = None


class RecipeInputPublic(BaseModel):
    """One typed input of a job, as Reuse needs it back."""

    role: str
    source: str
    id: str
    ordinal: int | None = None
    artifact_id: str | None = None
    media: Literal["picture", "video", "sound"] = "picture"
    url: str | None = None
    duration_ms: int | None = None


class RecipeLoraPublic(BaseModel):
    """One LoRA a picture was made with: which one, and how hard it pushed.

    The name is the one the operator gave the LoRA, and it is kept even
    when the LoRA has been deleted from the library, so that an old
    recipe still says what it was made with.
    """

    lora_id: str
    lora_name: str | None = None
    strength: float | None = None


class RecipeCharacterPublic(BaseModel):
    """One character of a picture: which person it is, and the face it wears.

    The characters are the ordered list of the people of the picture: the
    first entry is Character 1 and the second one is Character 2. The
    name is the one the operator gave the picture in the library, and it
    is kept even when the picture is gone, so that an old recipe still
    says who was in it.
    """

    asset_id: str
    name: str | None = None
    expression: str | None = None
    expression_id: str | None = None
    #: Which character of the picture this is: 1 or 2.
    number: int = 1


class JobRecipe(BaseModel):
    """What went into one picture.

    This is the detail of a single item, for the operator's own viewer. It
    may carry the prompt, and it is never part of a list.

    A job that is not finished yet has a recipe too: everything the
    request said is known, and only what the render has not told yet is
    empty. The times a job took stay empty until the job is done.
    """

    job_id: str
    tool_id: str
    #: The name of the tool that asked for the picture.
    tool_label: str | None = None
    connector_id: str
    connector_label: str | None = None
    engine_id: str | None = None
    #: The name of the engine, and the model family behind it.
    engine_label: str | None = None
    engine_family: str | None = None
    capability: str
    prompt: str | None = None
    width: int | None = None
    height: int | None = None
    #: The shape and the tier of the size, when the size is one of the
    #: table.
    shape: str | None = None
    tier: str | None = None
    seed: int | None = None
    steps: int | None = None
    speed_lora: bool | None = None
    #: The fast mode of the job: the speed LoRA rides along. It is the
    #: same switch as ``speed_lora``, under the name the operator knows
    #: it by.
    fast_mode: bool | None = None
    #: Every LoRA the picture was made with, in the order they were
    #: chosen. The name of a LoRA is kept even when it has been deleted
    #: from the library, so that an old recipe still says what it was
    #: made with.
    loras: list[RecipeLoraPublic] = []
    references: list[RecipeReferencePublic] = []
    #: The typed inputs of the job, each with its role, so that Reuse can
    #: put them back in the slots they came from.
    inputs: list[RecipeInputPublic] = []
    #: The settings of a clip that Reuse puts back.
    video_sound: bool | None = None
    #: The characters of the picture, in the order they were picked: the
    #: person and the expression they wear. The list is empty for a
    #: picture that was made before the characters were kept.
    characters: list[RecipeCharacterPublic] = []
    #: Whether the Advisor had a look at the words of this job.
    advisor_used: bool | None = None
    #: Whether the job was made by a service that is not this Mac.
    offbox: bool | None = None
    #: The words of the pose the picture was made with, when the pose was
    #: in words and not a picture. None when the pose was a picture, or
    #: when the picture was made before this was kept.
    word_pose: str | None = None
    replace_who: str | None = None
    #: The app the words were built from, and its choices.
    app_id: str | None = None
    app_values: dict[str, str] | None = None
    #: The box of a Redo-a-box edit, as shares of the picture.
    edit_box: dict[str, float] | None = None
    parent_job_id: str | None = None
    created_at: datetime
    #: When the render began. It is empty for a job that has not started.
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_s: float | None = None
    #: How long the job waited in the queue before it began.
    waited_s: float | None = None
    #: What a clip was made with: the model, its length, its resolution
    #: and what it cost. They are empty for a picture.
    video_model: str | None = None
    video_duration_s: int | None = None
    video_resolution: str | None = None
    video_cost_usd: float | None = None
    #: What the clip cost, counted in ticks: a ten-billionth of a dollar.
    video_cost_ticks: int | None = None
    #: Where the cost of the clip came from: the provider told us, the
    #: price of the reservation was kept, or the money was given back.
    video_cost_source: str | None = None
    source: Literal["studio", "import", "legacy", "comfyui"]


class ComfyOutputPublic(BaseModel):
    """One picture ComfyUI wrote into its own output folder.

    The id is the path of the picture under that folder, encoded. It names
    the picture without saying where the folder is.
    """

    id: str
    name: str
    folder: str
    width: int | None = None
    height: int | None = None
    size_bytes: int
    modified: datetime


class AssetReferencePublic(BaseModel):
    """One picture of a character: the front of it, or one of the other
    views of the same person."""

    asset_id: str
    content_url: str
    thumbnail_url: str


class AssetPublic(BaseModel):
    asset_id: str
    kind: AssetKind
    display_name: str
    mime_type: str
    byte_size: int
    content_url: str
    source_job_id: str | None = None
    private: bool = False
    #: What kind of pose this is, when it is in the Pose library. The browser
    #: uses this to explain ordinary pictures; stable server data decides it.
    pose_source: Literal["stock_sheet", "pose_maker", "other"] | None = None
    #: The words that say how a character looks. They are empty for every
    #: other library item, and for a character that has no words yet.
    appearance_note: str = ""
    #: The pictures of a character, in order: the front one first, then the
    #: other views of the same person. It is empty for every other library
    #: item.
    reference_images: list[AssetReferencePublic] = Field(default_factory=list)


class VideoPublic(BaseModel):
    """One reference video: a motion clip kept for later."""

    video_id: str
    display_name: str
    mime_type: str
    byte_size: int
    duration_ms: int | None
    width: int | None
    height: int | None
    has_poster: bool
    created_at: datetime
    content_url: str
    poster_url: str | None


class PoseEnginePublic(BaseModel):
    """One engine that may make a pose picture.

    An engine that cannot run here is still published: it is greyed out
    and it says why.
    """

    id: str
    label: str
    #: The model the engine rides, said in words.
    family_label: str | None = None
    #: Whether the engine may make a picture right now.
    available: bool = False
    #: Why it may not, when it may not.
    reason: str | None = None
    #: Whether this is the engine the next pose picture is made with.
    default: bool = False


class PoseMakerPublic(BaseModel):
    """How pose pictures are made on this Mac."""

    #: The method in force: the mannequin. The stick figure needs a pose
    #: detector, and this Mac has none.
    method: str = "mannequin"
    #: The engine the operator chose, and nothing when the rule of this
    #: Mac decides.
    engine: str | None = None
    #: The engine the next pose picture is made with.
    effective_engine: str | None = None
    #: Whether the speed LoRA rides a pose picture.
    speed_lora: bool = False
    #: The size of a pose picture: the small tier, following the shape of
    #: the picture it was made from.
    width: int | None = None
    height: int | None = None
    #: The words the operator wrote. An empty text means the shipped text
    #: is in force.
    prompt: str = ""
    #: The text this Mac ships with.
    default_prompt: str = ""
    #: The engines that may make a pose picture.
    engines: list[PoseEnginePublic] = []
    #: Why the stick figure is not here yet.
    skeleton_reason: str = ""


class LoraPublic(BaseModel):
    """One LoRA of the operator's own library.

    The file the LoRA lives in is never published: the name is the
    operator's own label for it.
    """

    lora_id: str
    name: str
    family_id: str
    family_label: str = ""
    size_bytes: int
    sha256: str
    trigger_words: str | None = None
    default_strength: float = 1.0
    created_at: datetime
    #: What the answer said about the upload, when it had something to
    #: say: the file says which model it is for, and the family that was
    #: asked for was not used.
    note: str | None = None


class LoraUpdateRequest(BaseModel):
    """What the operator changed about one LoRA."""

    name: str | None = Field(default=None, min_length=1, max_length=60)
    trigger_words: str | None = Field(default=None, max_length=200)
    default_strength: float | None = Field(default=None, ge=0.0, le=2.0)
    model_config = ConfigDict(extra="forbid")


class LoraPickerItem(BaseModel):
    """One LoRA that may be picked for one service and one engine.

    The id of a LoRA of this Mac is the row that says which one it is.
    The name is the one the operator reads: the name they gave a LoRA of
    this Mac.
    """

    lora_id: str
    name: str
    source: Literal["ours"]
    family_id: str
    family_label: str = ""
    default_strength: float = 1.0
    trigger_words: str | None = None


class PresetPublic(BaseModel):
    preset_id: str
    name: str
    prompt: str
    kind: Literal["picture", "video"]
    created_at: datetime
    updated_at: datetime
    #: Whether the prompt shows as a chip on the screens.
    show_chip: bool = True
    #: The picture that stands for this prompt: the address of its
    #: small copy, or nothing when the prompt has no picture yet.
    cover_thumb_url: str | None = None
    #: A short note about where the prompt came from. It says nothing
    #: about the words themselves: it is a label, like "Old studio".
    note: str | None = None


class SizePublic(BaseModel):
    """One size an engine may draw.

    ``shape`` and ``tier`` are the names the table knows it by; a size of
    one's own has neither. ``proven`` says whether this Mac has made a
    picture of that size: an unproven size is still allowed, and the
    interface says so in words.
    """

    width: int
    height: int
    proven: bool
    shape: str | None = None
    tier: str | None = None


class SizeShapePublic(BaseModel):
    """One shape: what a picture may look like."""

    id: str
    label: str


class SizeTierPublic(BaseModel):
    """One tier: how big a picture of that shape may be."""

    id: str
    label: str


class SizeCustomPublic(BaseModel):
    """The bounds of a size of one's own."""

    min: int
    max: int
    step: int
    warn_megapixels: float


class SizeTablePublic(BaseModel):
    """The whole size table of an engine.

    It holds every shape and every tier: the sizes this Mac has made are
    marked, and the others are allowed and say so.
    """

    shapes: list[SizeShapePublic]
    tiers: list[SizeTierPublic]
    custom: SizeCustomPublic
    sizes: list[SizePublic] = []


class EnginePublic(BaseModel):
    id: str
    label: str
    proven: bool
    min_refs: int
    max_refs: int
    speed_lora_options: list[bool]
    default_speed_lora: bool | None
    sizes: list[SizePublic]
    size_table: SizeTablePublic | None = None
    unavailable_reason: str | None = None
    #: The model family the engine belongs to, said in words: it is the
    #: hint a chip carries about the model behind the engine.
    family_label: str | None = None
    #: The id of that family: it says which LoRAs may be used with this
    #: engine.
    family_id: str | None = None
    #: A quiet suggestion shown when a picture has two characters. The
    #: registry owns these words; the browser does not infer model policy
    #: from an engine id.
    multi_character_hint: str | None = None
    #: How the engine does its job, in a word or two: the flavor a change
    #: of a clip is chosen by.
    flavor: str | None = None


class ModelSpecPublic(BaseModel):
    """One model a capability may be made with.

    The id is the name the provider knows the model by, and the engine id
    is the name this studio shows it under. The lengths, the resolutions
    and the shapes are the ones the provider takes.
    """

    id: str
    engine_id: str
    durations_s: list[int] = []
    resolutions: list[str] = []
    aspect_ratios: list[str] = []
    #: The most prompt characters this provider model accepts.
    prompt_max_chars: int | None = None
    source_duration_min_s: float | None = None
    source_duration_max_s: float | None = None
    #: Whether this model may be asked for a soundtrack of its own. The
    #: gear shows a switch for it when it does.
    sound_choice: bool = False
    #: The most reference pictures this model takes. None means that the
    #: count of the operation is the whole of it.
    max_reference_images: int | None = None
    #: The voices this model speaks with, by the names the provider knows
    #: them by. A model that names none speaks with no voice at all.
    voices: list[str] = []
    #: The most voices this model takes at once.
    max_voices: int = 0
    #: How a starter writes picture and clip references when inserted.
    prompt_reference_style: Literal[
        "as_written", "angle_brackets", "picture_brackets", "zero_tags"
    ] = "as_written"


class CostFormulaPublic(BaseModel):
    """What a capability may cost, in ticks.

    A tick is a ten-billionth of a dollar: the money is never a float.
    The fixed price is the price of the job as a whole, and the rate is
    the price of a second of a clip, by model and by resolution.
    """

    currency: str = "USD"
    fixed_ticks_by_model: dict[str, int] = {}
    ticks_per_second_by_model_resolution: dict[str, dict[str, int]] = {}
    #: The least a job of this capability may cost, in ticks. A clip is
    #: never cheaper than this, however short it is.
    min_billable_ticks: int = 0


class DownloadPolicyPublic(BaseModel):
    """Where a result may be taken from, and how big it may be.

    An empty list of hosts means that any host over https is allowed:
    only the size is bound.
    """

    allowed_hosts: list[str] = []
    max_bytes: int = 0


class ModerationInfoPublic(BaseModel):
    """What the provider says about its own moderation.

    This is information and nothing else: the note is never a rule, and
    no job is ever stopped by it.
    """

    provider_may_refuse: bool = False
    note: str | None = None


class InputSlotPublic(BaseModel):
    """One slot of input a capability declares.

    The role says what the input is for, the media kind says what it
    carries, and the count says how many of them the capability may
    take. The slots come from the provider's own declaration, in the
    order it wrote them.
    """

    role: str
    media_kind: str
    required: bool
    max_count: int
    max_seconds: float | None = None


class CapabilityPublic(BaseModel):
    id: str
    media_type: MediaType
    min_refs: int
    max_refs: int
    engines: list[EnginePublic]
    #: The operation this capability is, when it is one of the typed
    #: operations. Empty for a capability of the old shape.
    operation: str | None = None
    #: The roles the capability needs, and the ones it may take.
    required_roles: list[str] = []
    optional_roles: list[str] = []
    #: The slots of input the capability declares, in the order of the
    #: declaration. The screen builds its slots from this list.
    inputs: list[InputSlotPublic] = []
    #: How many pictures and how many clips it may carry.
    max_reference_images: int = 0
    max_reference_videos: int = 0
    #: The models it may be made with.
    models: list[ModelSpecPublic] = []
    #: Whether the service answers at once or takes the job and runs it.
    submission_mode: str = "sync"
    cost_formula: CostFormulaPublic | None = None
    download_policy: DownloadPolicyPublic | None = None
    moderation: ModerationInfoPublic | None = None
    #: Whether the price of this capability is unknown. A capability
    #: with an unknown price counts as nothing toward the spend limits,
    #: and the limits cannot hold the charges of the provider.
    cost_unknown: bool = False
    #: Whether the job needs words. An operation that does not (the
    #: upscale of a clip) is made without them, and the screen shows no
    #: words box for it.
    prompt_required: bool = True
    #: Whether this capability costs nothing. A capability that is free
    #: says so in the line under the button, and not in a price.
    free: bool = False


class ConnectorPublic(BaseModel):
    id: str
    label: str
    kind: ConnectorKind
    privacy_class: PrivacyClass
    state: ConnectorState
    configured: bool
    enabled: bool
    key_present: bool
    cost_hint: str | None
    latency_hint: str | None
    health_reason: str | None
    capabilities: list[CapabilityPublic]


class ToolPublic(BaseModel):
    id: str
    label: str
    hint: str
    route: str
    capability: str
    available: bool
    reason: str | None
    connector_ids: list[str]
    speakers_ready: bool = False


class PublicCounts(BaseModel):
    pictures: int
    videos: int
    presets: int
    assets: dict[str, int]


#: The same counts, under the name the older plan used.
CountsPublic = PublicCounts


class SystemPublic(BaseModel):
    comfyui: str
    disk_free_bytes: int
    data_root_label: str
    #: The system this product runs on: "darwin", "windows" or "linux".
    os: str = "darwin"
    #: The machine, as Python names it: "arm64", "AMD64", "x86_64".
    platform: str = ""
    #: The memory of this machine, in bytes, when it can be read.
    memory_bytes: int | None = None
    #: The chip of this machine, when it can be read.
    chip: str | None = None
    #: The device ComfyUI draws with, when ComfyUI has said.
    gpu: str | None = None
    #: The memory of that device, in bytes, when ComfyUI has said.
    gpu_vram_bytes: int | None = None


class LimitsPublic(BaseModel):
    max_prompt_chars: int
    max_references: int
    #: How many reference pictures each engine may carry on this Mac, by
    #: the id of the engine.
    max_references_per_engine: dict[str, int] = {}
    compose_timeout_ms: int
    render_min_free_bytes: int


class ProductPublic(BaseModel):
    name: str
    version: str


class BootstrapResponse(BaseModel):
    product: ProductPublic
    limits: LimitsPublic
    tools: list[ToolPublic]
    connectors: list[ConnectorPublic]
    counts: PublicCounts
    system: SystemPublic
    #: What the operator may ask for, as the catalog says it. The rows
    #: are given as they are: the browser joins them to the services
    #: that are published here.
    outcomes: list[dict[str, Any]] = []
    #: The tasks this Mac's edition took away: only the names of them.
    #: They are named so that the Agent can say that a task is not in
    #: this edition, and they carry no screen, no route and no words of
    #: their own: nothing that could be made.
    excluded_outcomes: list[dict[str, Any]] = []
    #: The edition of this Mac, when it has one: the services and the
    #: screens it has, and the screen it opens on. None when it has no
    #: edition, and then it is the whole product.
    edition: dict[str, Any] | None = None


class ModelStatusPublic(BaseModel):
    """A model file a local connector needs: its name and whether it is there.

    The family says which model the file belongs to, and the size and the
    source say how the file is got when it is missing.
    """

    name: str
    folder: str
    present: bool | None
    reason: str | None = None
    family: str | None = None
    family_label: str | None = None
    size_bytes: int | None = None
    source: str | None = None
    #: The checksum of the file, so that the one on the ComfyUI machine
    #: may be checked against it.
    sha256: str | None = None


class FamilyPublic(BaseModel):
    """One model family: what it is, and whether this Mac has it.

    A family that is not installed is a placeholder: it has no files and
    no engine to pick, and the note says why it is not here.

    ``advisor_rules_key`` is the name of the part of the Advisor's
    instruction this family uses: it is empty when the family has no
    text of its own.
    """

    id: str
    label: str
    installed: bool = True
    note: str | None = None
    max_refs: int = 0
    advisor_rules_key: str = ""


class TierFilePublic(BaseModel):
    """One file of a size of a family, and whether it is there.

    ``present`` is None when the picture service could not answer: that
    is "unknown", not "missing". The size and the source say how the
    file is got when it is not there.
    """

    name: str
    folder: str
    present: bool | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    source: str | None = None


class FamilyTierPublic(BaseModel):
    """One size of a family: the files it means, and whether they are there.

    A size is complete when every file of it is on the picture service,
    and partial when only some of them are.
    """

    id: str
    #: The plain word of the size: "Small", "Medium" or "Full".
    size: str = ""
    #: The full name of the size, as the guide writes it.
    label: str = ""
    #: How much room the files of this size take, in GB.
    approx_gb: float = 0.0
    #: The memory of the machine this size needs, in GB.
    min_memory_gb: float = 0.0
    files: list[TierFilePublic] = []
    #: Every file of this size is on the picture service.
    complete: bool = False
    #: Some of the files of this size are on the picture service.
    partial: bool = False


class FamilyMachinePublic(BaseModel):
    """What this machine holds of a family, and what it should hold.

    The two are told apart: ``installed_size`` says how large the files
    that are here are, and ``recommended_size`` says how large they
    should be. A recommended size is never an installed one.
    """

    id: str
    label: str
    #: The size of the files that are here: "Small", "Medium", "Full" or
    #: "Not known".
    installed_size: str = "Not known"
    #: The size this machine should use, as the guide writes it. Empty
    #: when no size of this family fits the machine.
    recommended_size: str = ""
    #: The name of that size, so that the size may be found among the
    #: sizes of the family.
    recommended_tier_id: str = ""
    #: How much room the files of the recommended size take, in GB.
    recommended_approx_gb: float = 0.0
    #: Whether the files of the recommended size are all there.
    recommended_installed: bool = False
    #: Whether the names of the files of the recommended size are known.
    recommended_files_known: bool = False
    #: The sizes this family knows.
    tiers: list[FamilyTierPublic] = []


# --------------------------------------------------------------------------
# the operator's preferences
# --------------------------------------------------------------------------


class CreateSectionsOpen(BaseModel):
    """Which Quick Create sections start open. The defaults are the shipped
    behaviour: the prompt starters open, the pictures closed.

    The browser remembers which sections the operator left open, so this is
    no longer a choice of the operator. The field is kept so that an older
    client is not refused: its values are accepted and ignored.
    """

    starter: StrictBool = True
    character: StrictBool = False
    pose: StrictBool = False
    outfit: StrictBool = False
    location: StrictBool = False
    model_config = ConfigDict(extra="forbid")


class AdvisorPreferences(BaseModel):
    """How the operator wants the Advisor to work.

    The Advisor is the one lane of the studio where the words of a prompt
    leave the Mac. It is on out of the box, it asks before every send, and
    it keeps the operator's own words unless they ask for a full rewrite.

    The level says how much of a request goes with the words. The shipped
    level is the lowest one: the words, the shape and the picture numbers,
    and nothing else.

    The instruction texts are the parts of the instruction the operator
    may write themselves. An empty one means the text this Mac ships
    with, so a later update reaches the operator on its own.

    The best practice of a model is the model's own, and it is kept in
    ``family_rules``: the key is the name of the part, and the families
    of the registry say which names there are.
    """

    enabled: StrictBool = True
    provider: Literal["minimax", "xai", "openai", "venice", "meta", "custom"] = "minimax"
    model: str = Field(
        default="MiniMax-M3",
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$",
    )
    style: Literal["light", "rewrite"] = "light"
    level: Literal["structure", "details", "pictures"] = "structure"
    ask_each_time: StrictBool = True
    max_words: StrictInt = Field(default=120, ge=40, le=300)
    extra_guidance: str = Field(default="", max_length=400)
    rules: str = Field(default="", max_length=4000)
    family_rules: FamilyRules = Field(default_factory=dict)
    picture_rules: str = Field(default="", max_length=4000)
    advanced_rules: str = Field(default="", max_length=6000)
    model_config = ConfigDict(extra="forbid")


class AgentPreferences(BaseModel):
    """The model that drives the screens for the operator in the Agent panel.

    Grok is the shipped choice. Only providers that can ask for actions
    are offered; the key is the one that provider already uses.
    """

    provider: Literal["xai", "openai", "minimax", "meta", "custom"] = "xai"
    model: str = Field(
        default="grok-4.20-0309-non-reasoning",
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$",
    )
    #: The Agent presses Make itself once the screen is ready. Asking
    #: before a paid cloud job still happens on the screen as usual.
    auto_make: bool = True
    #: How fast the Agent's steps show on screen: it waits between the
    #: actions it carries out, so the operator can follow them. The
    #: model's own thinking time is not changed.
    pace: Literal["fast", "normal", "slow"] = "normal"
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _retired_provider(cls, data: Any) -> Any:
        """A provider that was taken away (the ChatGPT gateway) falls back
        to the shipped one, with its model."""

        if isinstance(data, dict) and data.get("provider") not in (
            None, "xai", "openai", "minimax", "meta", "custom"
        ):
            data = {**data, "provider": "xai", "model": "grok-4.20-0309-non-reasoning"}
        return data


class DescribePreferences(BaseModel):
    """The cloud vision model used to turn a picture into words.

    Describe has its own choice, separate from the Advisor. The shipped
    choice is the service existing installations have always used.
    """

    provider: Literal["minimax", "xai", "openai", "venice", "meta", "custom"] = "minimax"
    model: str = Field(
        default="MiniMax-M3",
        min_length=1,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$",
    )
    model_config = ConfigDict(extra="forbid")


class CustomChatPreferences(BaseModel):
    """The custom service the operator pointed the studio at.

    Any service that speaks the OpenAI chat format may be used: one in
    the cloud, or one on this Mac or on another computer at home.

    The address is the one that was given. The models are the ones the
    service published the last time they were read, and they are kept so
    that the screen may show them as chips without asking again.
    """

    base_url: str = Field(default="", max_length=400)
    models_cached: list[
        Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")]
    ] = Field(default_factory=list, max_length=200)
    model_config = ConfigDict(extra="forbid")


class DefaultsPreferences(BaseModel):
    """The one default a new picture starts from.

    The engine and the size are one default: the same size the Quick
    Create screen picks, so that a request without a size lands on the
    picture the operator asked for.

    The size is kept twice: as the shape and the tier of the table, and as
    the pixels themselves. A size of one's own keeps its own numbers in
    ``custom_width`` and ``custom_height``.

    ``max_edit_pictures`` is how many reference pictures an edit may
    carry on the render machine. The model says what it can take, and this
    says how many the render machine will do: the smaller of the two is
    the limit.

    ``reuse_engine`` says what a reused picture keeps: the engine of the
    picture it comes from, or the engine a new picture starts on.

    ``shrink_pose_pictures`` says whether a pose picture is read small.
    A pose picture only lends a body position, so it is read at a quarter
    of a megapixel; ``pose_megapixels`` says how small. Turning the shrink
    off reads a pose picture like any other one, and costs memory.

    The three ``pose_maker`` fields say how a pose picture is made: the
    method, the engine it rides and the words that go into the prompt.
    The method is the mannequin; the stick figure needs a pose detector
    and this Mac has none. The engine is the one the operator chose, and
    nothing means the rule of this Mac decides. The prompt is the words
    the operator wrote, and an empty text means the text this Mac ships
    with.
    """

    engine: str = Field(default="turbo", min_length=1, max_length=40,
                        pattern=r"^[A-Za-z0-9._-]+$")
    # The cloud service a new picture starts on; nothing means this Mac.
    connector: str | None = Field(default=None, min_length=1, max_length=64,
                                  pattern=r"^[A-Za-z0-9._-]+$")
    width: int = Field(default=832, ge=64, le=8192)
    height: int = Field(default=1216, ge=64, le=8192)
    shape: Literal["square", "portrait", "landscape", "wide"] = "portrait"
    tier: Literal["small", "standard", "large"] = "standard"
    custom_width: int | None = Field(default=None, ge=64, le=8192)
    custom_height: int | None = Field(default=None, ge=64, le=8192)
    edit_size: Literal["match", "set"] = "match"
    #: What a reused picture keeps: the engine of the picture, or the
    #: engine a new picture starts on.
    reuse_engine: Literal["recipe", "default"] = "recipe"
    #: The fast mode is off until the operator asks for it: a Mac that
    #: was never told otherwise makes its pictures the careful way. A
    #: value that was saved is kept.
    fast_mode_create: StrictBool = False
    fast_mode_cards: StrictBool = False
    max_edit_pictures: StrictInt = Field(default=3, ge=1, le=16)
    shrink_pose_pictures: StrictBool = True
    pose_megapixels: Megapixels = Field(default=0.25, ge=0.1, le=1.0)
    pose_maker_method: Literal["mannequin", "skeleton"] = "mannequin"
    pose_maker_engine: str | None = Field(
        default=None, max_length=40, pattern=r"^[A-Za-z0-9._-]+$"
    )
    pose_maker_prompt: str = Field(default="", max_length=2000)
    #: How the saved prompts are shown: by their name, or by the picture
    #: that stands for them. The name is the shipped choice: a fresh
    #: shelf of words reads as words until pictures are made for it.
    prompt_view: Literal["name", "picture"] = "name"
    model_config = ConfigDict(extra="forbid")


class VideoEngineDefaults(BaseModel):
    """The choices remembered for one video engine."""

    duration: int | None = Field(default=None, ge=1, le=120)
    resolution: str | None = Field(default=None, min_length=1, max_length=16,
                                    pattern=r"^[A-Za-z0-9._-]+$")
    sound: StrictBool | None = None
    model_config = ConfigDict(extra="forbid")


class VideoDefaultsPreferences(BaseModel):
    """The one default a new clip starts from.

    A clip is made in the cloud, so the default says which service makes
    it, which engine of that service does the work, how the clip starts
    (from words or from a picture) and how long and how sharp it is.

    The model behind the engine is named as well: ``engine`` is the
    engine that does the work and ``quality`` is the model of it. An
    engine may carry more than one model, and the model says which
    lengths, which resolutions and whether there is a sound to choose.

    Nothing here is a choice of the operator until a service is named:
    without a service there is no clip to make, and the Animate screen
    keeps the way it worked before.
    """

    #: The cloud service a new clip is made on.
    connector: str | None = Field(default=None, min_length=1, max_length=64,
                                  pattern=r"^[A-Za-z0-9._-]+$")
    #: The engine of that service that makes the clip.
    engine: str | None = Field(default=None, min_length=1, max_length=64,
                                pattern=r"^[A-Za-z0-9._-]+$")
    #: How the clip starts: from words, or from a picture.
    mode: Literal["t2v", "i2v"] = "t2v"
    #: The length of the clip, in seconds.
    duration: int | None = Field(default=None, ge=1, le=120)
    #: The resolution of the clip.
    resolution: str | None = Field(default=None, min_length=1, max_length=16,
                                    pattern=r"^[A-Za-z0-9._-]+$")
    #: The model behind the engine.
    quality: str | None = Field(default=None, min_length=1, max_length=64,
                                 pattern=r"^[A-Za-z0-9._-]+$")
    #: Whether the clip is made with a soundtrack of its own.
    sound: StrictBool = False
    #: Settings which follow an engine whenever it is chosen. The key is
    #: ``<connector>:<engine>``; global fields retain old installations.
    per_engine: dict[str, VideoEngineDefaults] = Field(default_factory=dict, max_length=64)
    model_config = ConfigDict(extra="forbid")


class RunOnByScreenPreferences(BaseModel):
    """The service each making screen opens on.

    Every screen names the service it starts on, so that a Mac with one
    service - only Grok, only ChatGPT - still opens on that service and
    never on a local one that is not there.

    Nothing named means the first service the Mac publishes. A service
    that is switched off keeps its place in the memory of the operator:
    the screen asks the Mac what is on offer and puts another choice in
    its place.
    """

    #: The service a photo edit opens on.
    photo_edits: str | None = Field(default=None, min_length=1, max_length=64,
                                    pattern=r"^[A-Za-z0-9._-]+$")
    #: The service a change of a clip opens on.
    edit_video: str | None = Field(default=None, min_length=1, max_length=64,
                                    pattern=r"^[A-Za-z0-9._-]+$")
    model_config = ConfigDict(extra="forbid")


class GalleryPreferences(BaseModel):
    """How the gallery is paged: how many pictures one page holds.

    The shipped page holds thirty pictures: enough to fill the screen,
    small enough to turn quickly. The page size is not a choice of the
    operator any more: the field is kept so that an older client is not
    refused, and its values are accepted and ignored.
    """

    page_size: Literal[15, 30, 60, 100] = 30
    model_config = ConfigDict(extra="forbid")


class SpendPreferences(BaseModel):
    """What this Mac may spend on the cloud.

    The caps that are really in force are counted in ticks: a tick is a
    ten-billionth of a dollar, and the money is never a float.

    The old limit of one clip in dollars is an input alias and nothing
    else: it is turned into the cap of one job of the service at once
    and it is never kept. A clip that would cost more is refused before
    it is sent, so the money is never spent on a surprise.
    """

    #: The most one job of a service may cost, by service.
    provider_job_cap_ticks: dict[str, TickValue] = {}
    #: The most a service may cost in one month, by service.
    provider_month_cap_ticks: dict[str, TickValue] = {}
    #: The most the cloud may cost in one month.
    global_month_cap_ticks: TickValue = Field(default=100_000_000_000)
    #: The timezone the months follow: the first of the month, at
    #: midnight, in this timezone.
    operator_timezone: str = Field(
        default_factory=system_timezone_name, max_length=64
    )
    #: The old limit of one clip in dollars. It is an alias: it becomes
    #: the cap of one job of the service at once, and it is never kept.
    max_video_usd: float | None = Field(
        default=None, ge=0.0, le=100.0, exclude=True
    )
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _the_old_limit_becomes_the_cap_of_one_job(self) -> "SpendPreferences":
        """The old one-clip limit becomes the tick cap of the service.

        The alias is turned into ticks at once and dropped: it is never
        kept, and the caps are the one authority.
        """

        alias = self.max_video_usd
        if alias is None:
            return self
        caps = dict(self.provider_job_cap_ticks)
        if DEFAULT_PROVIDER_ID not in caps:
            caps[DEFAULT_PROVIDER_ID] = usd_to_ticks(alias)
        self.provider_job_cap_ticks = caps
        self.max_video_usd = None
        return self

    @field_validator("operator_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        """Refuse a timezone this Mac does not know."""

        try:
            ZoneInfo(str(value))
        except Exception as exc:  # noqa: BLE001 - any bad zone is the same
            raise ValueError("that timezone is not one this Mac knows") from exc
        return str(value)


class ExpressionEntry(BaseModel):
    """One expression of the operator's library.

    The label is the name the operator reads; the phrase is the words that
    go into the prompt. The id is the slug of the label: it is what the
    entries are told apart by, and two of them never share one.
    """

    id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    label: str = Field(min_length=1, max_length=40)
    phrase: str = Field(min_length=1, max_length=200)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


#: The expressions a fresh install starts with. The list is words, not
#: pictures: each entry says how a face may look.
DEFAULT_EXPRESSIONS: tuple[dict[str, str], ...] = (
    {"id": "neutral", "label": "Neutral",
     "phrase": "a calm, neutral expression with relaxed features"},
    {"id": "soft-smile", "label": "Soft smile",
     "phrase": "a soft, closed-mouth smile with relaxed eyes"},
    {"id": "smile", "label": "Smile",
     "phrase": "a warm, natural smile showing a little of the teeth"},
    {"id": "laugh", "label": "Laughing",
     "phrase": "laughing openly, eyes creased with real amusement"},
    {"id": "serious", "label": "Serious",
     "phrase": "a serious, composed expression, lips relaxed and closed"},
    {"id": "confident", "label": "Confident",
     "phrase": "a confident, self-assured look, chin slightly raised"},
    {"id": "thoughtful", "label": "Thoughtful",
     "phrase": "a thoughtful, faraway look, gaze resting just past the camera"},
    {"id": "surprised", "label": "Surprised",
     "phrase": "a surprised look, eyebrows raised and lips slightly parted"},
    {"id": "playful", "label": "Playful",
     "phrase": "a playful, teasing half smile with one eyebrow slightly raised"},
    {"id": "sad", "label": "Sad",
     "phrase": "a quietly sad expression, eyes lowered"},
    {"id": "wink", "label": "Winking",
     "phrase": "winking with a small smile"},
    {"id": "sultry", "label": "Sultry",
     "phrase": "a sultry, half-lidded gaze with a faint smile"},
)


class ExpressionPreferences(BaseModel):
    """The operator's expression library: the expressions a pick may use.

    The list is the whole library: a change replaces it. Two entries never
    share an id, because the id is what the entries are told apart by.
    """

    items: list[ExpressionEntry] = Field(
        default_factory=lambda: [
            ExpressionEntry(**entry) for entry in DEFAULT_EXPRESSIONS
        ],
        max_length=40,
    )
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def unique_ids(self) -> "ExpressionPreferences":
        seen: set[str] = set()
        for entry in self.items:
            if entry.id in seen:
                raise ValueError("Two expressions share the id '" + entry.id + "'")
            seen.add(entry.id)
        return self


class WordPoseEntry(BaseModel):
    """One pose of the operator's library, in words.

    The label is the name the operator reads; the phrase is the words that
    go into the prompt. The id is the slug of the label: it is what the
    entries are told apart by, and two of them never share one.
    """

    id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    label: str = Field(min_length=1, max_length=40)
    phrase: str = Field(min_length=1, max_length=200)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


#: The poses a fresh install starts with. The list is words, not pictures:
#: each entry says how a body may be placed.
DEFAULT_WORD_POSES: tuple[dict[str, str], ...] = (
    {"id": "standing", "label": "Standing",
     "phrase": "standing upright, weight on one leg, arms relaxed at the sides"},
    {"id": "walking", "label": "Walking",
     "phrase": "walking toward the camera mid-stride, arms swinging naturally"},
    {"id": "sitting", "label": "Sitting",
     "phrase": "sitting on a chair, back straight, hands resting on the thighs"},
    {"id": "cross-legged", "label": "Cross-legged",
     "phrase": "sitting cross-legged on the floor, hands resting on the knees"},
    {"id": "leaning", "label": "Leaning",
     "phrase": "leaning one shoulder against a wall, arms loosely crossed"},
    {"id": "over-the-shoulder", "label": "Over the shoulder",
     "phrase": "standing turned away, looking back over the left shoulder"},
    {"id": "arms-crossed", "label": "Arms crossed",
     "phrase": "standing facing the camera with arms crossed"},
    {"id": "hands-in-pockets", "label": "Hands in pockets",
     "phrase": "standing relaxed with both hands in the pockets"},
    {"id": "hand-on-hip", "label": "Hand on hip",
     "phrase": "standing with one hand on the hip, the other arm relaxed"},
    {"id": "kneeling", "label": "Kneeling",
     "phrase": "kneeling on one knee, the other foot flat on the ground"},
    {"id": "lying", "label": "Lying",
     "phrase": "lying on the side, head propped on one hand"},
    {"id": "running", "label": "Running",
     "phrase": "running toward the camera, mid-stride, arms pumping"},
)


class WordPosePreferences(BaseModel):
    """The operator's word poses: the poses a pick may use.

    The list is the whole library: a change replaces it. Two entries never
    share an id, because the id is what the entries are told apart by.
    """

    items: list[WordPoseEntry] = Field(
        default_factory=lambda: [
            WordPoseEntry(**entry) for entry in DEFAULT_WORD_POSES
        ],
        max_length=40,
    )
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def unique_ids(self) -> "WordPosePreferences":
        seen: set[str] = set()
        for entry in self.items:
            if entry.id in seen:
                raise ValueError("Two word poses share the id '" + entry.id + "'")
            seen.add(entry.id)
        return self


class ExpressSetupPreferences(BaseModel):
    """How far the express setup has come, and whether it is done.

    The express setup is the short walkthrough a fresh install shows: the
    picture service, the cloud services, the choices and what works now.
    The Mac keeps where it stopped, so that the walkthrough may be
    picked up again after a restart, and whether the operator has
    finished it.
    """

    done: StrictBool = False
    current_step: StrictInt = Field(default=1, ge=1, le=5)
    model_config = ConfigDict(extra="forbid")


class TutorialPreferences(BaseModel):
    """How far the first-run tutorial has come, and whether it is done.

    The tutorial is the walkthrough that shows one of each reusable: a
    saved prompt, a character, an expression, a pose picture, a pose in
    words, an outfit, a location, and a picture that uses them all. It
    makes nothing itself. The operator does the work in the screens the
    tutorial points at, and the tutorial asks the libraries afterwards
    whether the work was done.

    The counts of the libraries are kept as they were when the tutorial
    started: a step is done when its library holds one more thing than it
    held then. The steps the operator skipped are kept as well, so that a
    skipped step does not come back. The moment the step on now began is
    kept too: the last step is done when a job was made after it.
    """

    done: StrictBool = False
    current_step: StrictInt = Field(default=1, ge=1, le=8)
    #: The steps the operator skipped. A skipped step is a done step.
    skipped: list[StrictInt] = []
    #: What each library held when the tutorial started.
    baseline: dict[str, StrictInt] = {}
    #: The moment the step on now began, as an ISO time.
    since: str | None = None
    model_config = ConfigDict(extra="forbid")


def _service_models(value: dict[str, list[str]]) -> dict[str, list[str]]:
    """The models of each service, checked one by one.

    The key is the name of a service and the list holds the ids of the
    models of it that are shown. A service that is not in the mapping
    shows every model it has that is shown by default, and a service
    that is in it with an empty list shows nothing at all.
    """

    for name, ids in value.items():
        if not SERVICE_ID.match(name):
            raise ValueError("that is not a service name")
        seen: set[str] = set()
        for item in ids:
            if not MODEL_ID.match(item):
                raise ValueError("that is not a model name")
            if item in seen:
                raise ValueError("a model may be named only once")
            seen.add(item)
    return value


#: The models of each service that the operator has chosen.
ServiceModelsPreferences = Annotated[
    dict[str, list[str]], AfterValidator(_service_models)
]


def _hidden_starters(value: list[str]) -> list[str]:
    """Names of shipped starters: short, each named once, in order."""

    kept: list[str] = []
    for item in value:
        name = item.strip()
        if not name or len(name) > 120:
            raise ValueError("a starter name must be 1 to 120 characters")
        if name not in kept:
            kept.append(name)
    if len(kept) > 500:
        raise ValueError("too many hidden starters")
    return kept


#: The shipped starters the operator hid from the chips, by name.
HiddenStarters = Annotated[list[str], AfterValidator(_hidden_starters)]


class ServiceModelPublic(BaseModel):
    """One model of one service, as the Settings screen shows it.

    The words of ``operations`` say what the model does: pictures, edits,
    a clip, the Advisor or Describe. The browser holds no list of its
    own: it shows what the Mac says.

    A model that is not set up in this studio - a model of the provider
    that this studio does not know how to make - is shown as it is and
    may not be picked.
    """

    service_id: str
    engine_id: str
    model_id: str
    label: str
    operations: list[str] = Field(default_factory=list)
    price_ticks: int | None = None
    price_display: str | None = None
    price_source: str = "manifest"
    available: bool = True
    set_up: bool = True
    selected: bool = True
    model_config = ConfigDict(extra="forbid")


class ServiceModelsPublic(BaseModel):
    """The models of one service, as the Settings screen shows them."""

    service_id: str
    models: list[ServiceModelPublic] = Field(default_factory=list)
    can_refresh: bool = False
    checked: bool = False
    model_config = ConfigDict(extra="forbid")


class Preferences(BaseModel):
    """Everything the Mac holds for the operator."""

    create_sections_open: CreateSectionsOpen = CreateSectionsOpen()
    advisor: AdvisorPreferences = AdvisorPreferences()
    describe: DescribePreferences = DescribePreferences()
    custom_chat: CustomChatPreferences = CustomChatPreferences()
    defaults: DefaultsPreferences = DefaultsPreferences()
    video_defaults: VideoDefaultsPreferences = VideoDefaultsPreferences()
    #: The service each making screen opens on.
    run_on_by_screen: RunOnByScreenPreferences = RunOnByScreenPreferences()
    gallery: GalleryPreferences = GalleryPreferences()
    expressions: ExpressionPreferences = ExpressionPreferences()
    word_poses: WordPosePreferences = WordPosePreferences()
    spend: SpendPreferences = SpendPreferences()
    express_setup: ExpressSetupPreferences = ExpressSetupPreferences()
    tutorial: TutorialPreferences = TutorialPreferences()
    service_models: ServiceModelsPreferences = Field(default_factory=dict)
    #: The names of the shipped starters the operator hid from the chips.
    hidden_starters: HiddenStarters = Field(default_factory=list)
    #: The provider and model of the Agent panel.
    agent: AgentPreferences = AgentPreferences()
    #: Whether a new result keeps the Private mark of the input it was
    #: made from. On is the safe answer: a result of a Private picture is
    #: Private as well.
    private_carries_to_edits: StrictBool = True
    #: Administrator-owned replacements for the shipped prompt catalog.
    prompt_overrides: dict[str, str] = Field(default_factory=dict)
    #: The time zone the operator is in. The times of the jobs and of the
    #: gallery are told in it.
    time_zone: str = DEFAULT_TIME_ZONE
    model_config = ConfigDict(extra="forbid")

    @field_validator("time_zone")
    @classmethod
    def _known_time_zone(cls, value: str) -> str:
        """Refuse a time zone this Mac does not know."""

        try:
            ZoneInfo(str(value))
        except Exception as exc:  # noqa: BLE001 - any bad zone is the same
            raise ValueError("that time zone is not one this Mac knows") from exc
        return str(value)


class PreferencesUpdate(BaseModel):
    """What the operator changed. A part that is not named keeps the value
    the Mac already holds."""

    create_sections_open: CreateSectionsOpen | None = None
    advisor: AdvisorPreferences | None = None
    describe: DescribePreferences | None = None
    custom_chat: CustomChatPreferences | None = None
    defaults: DefaultsPreferences | None = None
    video_defaults: VideoDefaultsPreferences | None = None
    #: The service each making screen opens on. The whole map is
    #: replaced when it is named.
    run_on_by_screen: RunOnByScreenPreferences | None = None
    gallery: GalleryPreferences | None = None
    expressions: ExpressionPreferences | None = None
    word_poses: WordPosePreferences | None = None
    spend: SpendPreferences | None = None
    express_setup: ExpressSetupPreferences | None = None
    tutorial: TutorialPreferences | None = None
    service_models: ServiceModelsPreferences | None = None
    #: The hidden starters are replaced as a whole.
    hidden_starters: HiddenStarters | None = None
    agent: AgentPreferences | None = None
    #: Whether a new result keeps the Private mark of its input. Null
    #: keeps the answer the Mac already holds.
    private_carries_to_edits: StrictBool | None = None
    #: The time zone the times are told in. Null keeps the zone the Mac
    #: already holds.
    time_zone: str | None = None
    model_config = ConfigDict(extra="forbid")

    @field_validator("time_zone")
    @classmethod
    def _known_optional_time_zone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except Exception as exc:  # noqa: BLE001 - all unknown zones are invalid
            raise ValueError("that time zone is not one this Mac knows") from exc
        return value

    @model_validator(mode="before")
    @classmethod
    def ignore_retired_preference(cls, value: object) -> object:
        retired_key = "audit_log"  # retired setting; old clients may still send it
        if isinstance(value, dict) and retired_key in value:
            value = dict(value)
            value.pop(retired_key, None)
        return value


class CreateSectionsOpenPatch(BaseModel):
    """The sections that changed. A section that is not named keeps its value."""

    starter: StrictBool | None = None
    character: StrictBool | None = None
    pose: StrictBool | None = None
    outfit: StrictBool | None = None
    location: StrictBool | None = None
    model_config = ConfigDict(extra="forbid")


class AdvisorPatch(BaseModel):
    """The Advisor settings that changed. The rest keeps its value.

    An instruction text that is not named, or is null, keeps the value the
    Mac already holds. An empty text puts the shipped text back.

    The texts of the families come in one mapping: the key is the name
    of the part, and a key that belongs to no family is refused.
    """

    enabled: StrictBool | None = None
    provider: Literal["minimax", "xai", "openai", "venice", "meta", "custom"] | None = None
    model: str | None = Field(
        default=None, min_length=1, max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$",
    )
    style: Literal["light", "rewrite"] | None = None
    level: Literal["structure", "details", "pictures"] | None = None
    ask_each_time: StrictBool | None = None
    max_words: StrictInt | None = Field(default=None, ge=40, le=300)
    extra_guidance: str | None = Field(default=None, max_length=400)
    rules: str | None = Field(default=None, max_length=4000)
    family_rules: FamilyRules | None = None
    picture_rules: str | None = Field(default=None, max_length=4000)
    advanced_rules: str | None = Field(default=None, max_length=6000)
    model_config = ConfigDict(extra="forbid")


class AgentPatch(BaseModel):
    """The agent's provider or model that changed."""

    provider: Literal["xai", "openai", "minimax", "meta", "custom"] | None = None
    model: str | None = Field(
        default=None, min_length=1, max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$",
    )
    auto_make: StrictBool | None = None
    pace: Literal["fast", "normal", "slow"] | None = None
    model_config = ConfigDict(extra="forbid")


class DescribePatch(BaseModel):
    """The Describe provider or model that changed."""

    provider: Literal["minimax", "xai", "openai", "venice", "meta", "custom"] | None = None
    model: str | None = Field(
        default=None, min_length=1, max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$",
    )
    model_config = ConfigDict(extra="forbid")


class CustomChatPatch(BaseModel):
    """The custom service that changed.

    The address is the whole of it: the models of the service are read
    from the service itself, and they are not written by hand.
    """

    base_url: str | None = Field(default=None, max_length=400)
    model_config = ConfigDict(extra="forbid")


class DefaultsPatch(BaseModel):
    """The defaults that changed. The rest keeps its value."""

    engine: str | None = Field(
        default=None, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._-]+$"
    )
    connector: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"
    )
    width: int | None = Field(default=None, ge=64, le=8192)
    height: int | None = Field(default=None, ge=64, le=8192)
    shape: Literal["square", "portrait", "landscape", "wide"] | None = None
    tier: Literal["small", "standard", "large"] | None = None
    custom_width: int | None = Field(default=None, ge=64, le=8192)
    custom_height: int | None = Field(default=None, ge=64, le=8192)
    edit_size: Literal["match", "set"] | None = None
    #: What a reused picture keeps. A missing value keeps the operator's
    #: current choice.
    reuse_engine: Literal["recipe", "default"] | None = None
    fast_mode_create: StrictBool | None = None
    fast_mode_cards: StrictBool | None = None
    max_edit_pictures: StrictInt | None = Field(default=None, ge=1, le=16)
    shrink_pose_pictures: StrictBool | None = None
    pose_megapixels: Megapixels | None = Field(default=None, ge=0.1, le=1.0)
    #: The method a pose picture is made with. Only the mannequin exists
    #: today; the stick figure is not offered any more, and a client that
    #: still sends it is not refused: the choice is ignored.
    pose_maker_method: Literal["mannequin", "skeleton"] | None = None
    #: The engine a pose picture rides. Null means the rule of this Mac
    #: decides.
    pose_maker_engine: str | None = Field(
        default=None, max_length=40, pattern=r"^[A-Za-z0-9._-]+$"
    )
    #: The words that go into the prompt of a pose picture. An empty text
    #: puts the shipped text back.
    pose_maker_prompt: str | None = Field(default=None, max_length=2000)
    #: How the saved prompts are shown. A missing value keeps the
    #: operator's current choice.
    prompt_view: Literal["name", "picture"] | None = None
    model_config = ConfigDict(extra="forbid")


class VideoDefaultsPatch(BaseModel):
    """The video defaults that changed. The rest keeps its value.

    A null service, a null engine, a null length, a null resolution and
    a null model clear that value: there is a clip without them. The mode
    and the sound have no empty state: a null there means "no change".
    """

    connector: str | None = Field(default=None, min_length=1, max_length=64,
                                  pattern=r"^[A-Za-z0-9._-]+$")
    engine: str | None = Field(default=None, min_length=1, max_length=64,
                                pattern=r"^[A-Za-z0-9._-]+$")
    mode: Literal["t2v", "i2v"] | None = None
    duration: int | None = Field(default=None, ge=1, le=120)
    resolution: str | None = Field(default=None, min_length=1, max_length=16,
                                    pattern=r"^[A-Za-z0-9._-]+$")
    quality: str | None = Field(default=None, min_length=1, max_length=64,
                                 pattern=r"^[A-Za-z0-9._-]+$")
    sound: StrictBool | None = None
    per_engine: dict[str, VideoEngineDefaults] | None = Field(default=None, max_length=64)
    model_config = ConfigDict(extra="forbid")


class RunOnByScreenPatch(BaseModel):
    """The Run on of the screens that changed. The rest keeps its value.

    A null service clears the choice of that screen: the screen opens on
    the first service the Mac publishes.
    """

    photo_edits: str | None = Field(default=None, min_length=1, max_length=64,
                                    pattern=r"^[A-Za-z0-9._-]+$")
    edit_video: str | None = Field(default=None, min_length=1, max_length=64,
                                    pattern=r"^[A-Za-z0-9._-]+$")
    model_config = ConfigDict(extra="forbid")


class GalleryPatch(BaseModel):
    """The gallery settings that changed. The rest keeps its value."""

    page_size: Literal[15, 30, 60, 100] | None = None
    model_config = ConfigDict(extra="forbid")


class SpendUpdate(BaseModel):
    """The spend limit that changed.

    The old dollar limit is still read. The caps that are really in
    force are counted in ticks.
    """

    max_video_usd: float | None = Field(default=None, ge=0.0, le=100.0)
    provider_job_cap_ticks: dict[str, TickValue] | None = None
    provider_month_cap_ticks: dict[str, TickValue] | None = None
    global_month_cap_ticks: TickValue | None = None
    operator_timezone: str | None = Field(default=None, max_length=64)
    model_config = ConfigDict(extra="forbid")

    @field_validator("operator_timezone")
    @classmethod
    def _known_optional_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except Exception as exc:  # noqa: BLE001 - all unknown zones are invalid
            raise ValueError("that timezone is not one this Mac knows") from exc
        return value


class ExpressSetupPatch(BaseModel):
    """The express setup that changed. The rest keeps its value."""

    done: StrictBool | None = None
    current_step: StrictInt | None = Field(default=None, ge=1, le=5)
    model_config = ConfigDict(extra="forbid")


class TutorialPatch(BaseModel):
    """The tutorial that changed. The rest keeps its value.

    The counts of the libraries and the steps that were skipped are
    replaced as a whole, like the expression library. The moment the
    step on now began is cleared by a null: it means the tutorial has not
    started yet.
    """

    done: StrictBool | None = None
    current_step: StrictInt | None = Field(default=None, ge=1, le=8)
    skipped: list[StrictInt] | None = None
    baseline: dict[str, StrictInt] | None = None
    since: str | None = None
    model_config = ConfigDict(extra="forbid")


class PreferencesPatch(BaseModel):
    """A part of the preferences, changed field by field."""

    create_sections_open: CreateSectionsOpenPatch | None = None
    advisor: AdvisorPatch | None = None
    describe: DescribePatch | None = None
    custom_chat: CustomChatPatch | None = None
    defaults: DefaultsPatch | None = None
    video_defaults: VideoDefaultsPatch | None = None
    #: The Run on of the screens that changed. A key that is not named
    #: keeps its value; a null service clears that screen's choice.
    run_on_by_screen: RunOnByScreenPatch | None = None
    gallery: GalleryPatch | None = None
    #: The expression library is replaced as a whole: the list the
    #: operator sends is the list the Mac keeps.
    expressions: ExpressionPreferences | None = None
    #: The word poses are replaced as a whole, like the expressions.
    word_poses: WordPosePreferences | None = None
    #: The money this Mac may spend on the cloud.
    spend: SpendUpdate | None = None
    #: How far the express setup has come.
    express_setup: ExpressSetupPatch | None = None
    #: How far the first-run tutorial has come.
    tutorial: TutorialPatch | None = None
    #: The models of the services that changed. A service that is named
    #: is replaced as a whole: the list is the models of it that are
    #: shown. A service that is not named keeps the models it has.
    service_models: ServiceModelsPreferences | None = None
    #: The hidden starters are replaced as a whole.
    hidden_starters: HiddenStarters | None = None
    agent: AgentPatch | None = None
    #: Whether a new result keeps the Private mark of its input. Null
    #: keeps the answer the Mac already holds.
    private_carries_to_edits: StrictBool | None = None
    #: The time zone the times are told in. Null keeps the zone the Mac
    #: already holds.
    time_zone: str | None = None
    model_config = ConfigDict(extra="forbid")

    @field_validator("time_zone")
    @classmethod
    def _known_optional_time_zone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except Exception as exc:  # noqa: BLE001 - all unknown zones are invalid
            raise ValueError("that time zone is not one this Mac knows") from exc
        return value

    @model_validator(mode="before")
    @classmethod
    def ignore_retired_preference(cls, value: object) -> object:
        retired_key = "audit_log"  # retired setting; old clients may still send it
        if isinstance(value, dict) and retired_key in value:
            value = dict(value)
            value.pop(retired_key, None)
        return value


class SupportLinkPublic(BaseModel):
    """One public way to support Vollen Studio."""

    label: str
    url: str


# --------------------------------------------------------------------------
# the settings screen
# --------------------------------------------------------------------------


class ServiceFieldPublic(BaseModel):
    """One field of one service: may it be changed, and what is it now."""

    name: str
    editable: bool
    value: str | bool | float | None = None


class ServiceKeyPublic(BaseModel):
    """Whether a key is there, and when it was saved. Never the key."""

    present: bool = False
    saved_at: str | None = None


class ServicePublic(BaseModel):
    """One service: what it is, what it may do, and whether it has a key."""

    id: str
    label: str
    kind: ConnectorKind
    privacy: str
    cost: str | None = None
    latency: str | None = None
    state: ConnectorState
    health_reason: str | None = None
    enabled: bool = False
    needs_key: bool = False
    key: ServiceKeyPublic = ServiceKeyPublic()
    fields: list[ServiceFieldPublic] = []
    #: True when the service carries a key but has no connector of its
    #: own: the studio keeps the key and cannot send work to it yet.
    key_only: bool = False
    #: The provider's own page for keys, usage and spend, when known.
    console_url: str | None = None
    #: The provider's page where a key is made or replaced, when known.
    key_url: str | None = None
    #: True when the service has a connector that is set up and may be
    #: used. False for a service that is not set up and for a service
    #: that carries a key only.
    working: bool = True
    #: What this service has cost this month. Money travels as integer
    #: ticks plus a decimal display string, never as a JSON float.
    month_spend_ticks: int | None = None
    month_spend_display: str | None = None


class ServiceRuntimePublic(BaseModel):
    """One service, as the runtime env file holds it."""

    id: str
    enabled: bool = False
    url: str | None = None
    label: str | None = None
    model: str | None = None
    timeout_s: float | None = None


class RuntimeLimitsPublic(BaseModel):
    """The limits the operator may set."""

    disk_floor_bytes: int
    queue_limit: int


class RuntimePublic(BaseModel):
    """The runtime configuration: what is in the env file, and where it is."""

    env_path: str
    services: list[ServiceRuntimePublic] = []
    limits: RuntimeLimitsPublic
    comfy_output_root: str = ""
    comfy_owned_output_root: str = ""
    comfy_models_root: str = ""
    import_allow_hosts: list[str] = []
    restart_required: bool = False


class RuntimeResponse(BaseModel):
    """The answer to a change of the runtime configuration."""

    runtime: RuntimePublic
    restart_required: bool = False


class RuntimeServiceChange(BaseModel):
    """The service fields that changed. The rest keeps its value."""

    enabled: bool | None = None
    url: str | None = None
    label: str | None = Field(default=None, max_length=80)
    model: str | None = None
    timeout_s: float | None = None
    model_config = ConfigDict(extra="forbid")


class RuntimeLimitsChange(BaseModel):
    """The limits that changed. The rest keeps its value."""

    disk_floor_gb: int | None = Field(default=None, ge=2, le=4096)
    queue_limit: int | None = Field(default=None, ge=1, le=30)
    model_config = ConfigDict(extra="forbid")


class RuntimeComfyChange(BaseModel):
    """The Comfy paths that changed. The rest keeps its value."""

    output_root: str | None = Field(default=None, max_length=400)
    owned_output_root: str | None = Field(default=None, max_length=400)
    #: The models folder of ComfyUI: where the operator's own LoRAs are
    #: kept.
    models_root: str | None = Field(default=None, max_length=400)
    model_config = ConfigDict(extra="forbid")


class RuntimeUpdate(BaseModel):
    """What the operator changed in the runtime configuration."""

    services: dict[str, RuntimeServiceChange] = {}
    limits: RuntimeLimitsChange | None = None
    comfy: RuntimeComfyChange | None = None
    import_allow_hosts: list[str] | None = None
    model_config = ConfigDict(extra="forbid")


class StoragePublic(BaseModel):
    """What this Mac holds, and how much room it has left."""

    data_path: str
    used_bytes: int = 0
    free_bytes: int = 0
    total_bytes: int = 0
    render_reserve_bytes: int = 0
    counts: PublicCounts | None = None


# --------------------------------------------------------------------------
# the money
# --------------------------------------------------------------------------


class SpendPublic(BaseModel):
    """What this Mac may spend on the cloud, and what it has spent.

    The money is counted in ticks, and every number that is shown is a
    decimal string beside it: a JSON float never carries money.
    """

    #: The most one job of a service may cost, by service, in ticks.
    provider_job_cap_ticks: dict[str, int] = {}
    #: The most a service may cost in one month, by service, in ticks.
    provider_month_cap_ticks: dict[str, int] = {}
    #: The most the cloud may cost in one month, in ticks.
    global_month_cap_ticks: int = 0
    #: The same caps as decimal strings, for the screen.
    provider_job_cap_display: dict[str, str] = {}
    provider_month_cap_display: dict[str, str] = {}
    global_month_cap_display: str = "0.00"
    #: The old one limit, in dollars, for the clients that know it.
    max_video_usd: float = 0.0
    #: What the cloud has cost this month, in ticks.
    month_total_ticks: int = 0
    #: The same total as a decimal string, for the screen.
    month_total_display: str = "0.00"
    #: What each service has cost this month, in ticks.
    by_connector_ticks: dict[str, int] = {}
    #: The same totals as decimal strings, for the screen.
    by_connector_display: dict[str, str] = {}
    #: The timezone the months follow.
    operator_timezone: str = ""


class MachinePublic(BaseModel):
    """What this machine is, and what it may run.

    The facts are read from the machine itself, and what could not be
    read is left empty: the screen then says that it does not know.
    """

    #: The memory of the machine, in GB.
    memory_gb: float | None = None
    #: ``apple``, ``nvidia`` or ``other``.
    gpu_kind: str = "other"
    #: The name of the chip or of the card.
    gpu_name: str = ""
    #: The memory of the card itself, in GB, when it has one of its own.
    vram_gb: float | None = None
    #: Whether the memory is shared with the graphics.
    unified: bool = False
    #: Where the facts came from: ``sysctl``, ``psutil``, ``system_stats``
    #: or ``nvidia-smi``. Empty when nothing could be read.
    source: str = ""
    #: The one line the Settings screen shows.
    recommendation: str = ""
    #: The family and the variant the recommendation names.
    family: str = ""
    variant: str = ""
    #: How many pictures an edit may carry here.
    max_pictures: int = 0
    #: Whether the pose pictures are shrunk.
    shrink_pose: bool = False
    #: The notes that go with the recommendation.
    notes: list[str] = []
    #: The chip of this machine, when it can be read.
    chip: str = ""
    #: The free room of the volume that keeps the models, in bytes.
    disk_free_bytes: int | None = None
    #: The folder that keeps the models.
    disk_path: str = ""
    #: Whether the models are kept on this machine. A picture service on
    #: another machine keeps them there.
    disk_is_local: bool = True
    #: The version of the picture service, when it reports one.
    comfy_version: str = ""
    #: The families, with what is here and what is recommended.
    families: list[FamilyMachinePublic] = []


class LogPublic(BaseModel):
    """The error log of this Mac."""

    path: str
    size_bytes: int = 0
    modified_at: str | None = None


class LogsClearResponse(BaseModel):
    """The answer to clearing the error log."""

    cleared: bool = True
    size_bytes: int = 0


class AboutPublic(BaseModel):
    """What this Mac is running."""

    name: str
    version: str
    port: int
    started_at: str | None = None


class RestartResponse(BaseModel):
    """The answer to a restart request."""

    restarting: bool = True


class ExportPreviewPublic(BaseModel):
    """How much would leave this Mac in one export."""

    pictures: int = 0
    library: int = 0
    videos: int = 0
    prompts: int = 0
    missing: int = 0


class PurgePreviewPublic(BaseModel):
    """How much a delete would take away."""

    pictures: int = 0
    library: int = 0
    videos: int = 0


class ComfyPublic(BaseModel):
    """The picture service: where it is, and what it may be asked for.

    The token is never here: only whether one is saved.
    """

    #: The address as the runtime file holds it.
    url: str = ""
    #: The host of that address.
    host: str = ""
    #: ``local``, ``private`` or ``public``.
    mode: str = "local"
    #: The name the screen shows: this Mac, or the other one.
    label: str = "This Mac"
    #: Whether the picture service is somewhere else than this Mac.
    is_remote: bool = False
    #: Whether a token is saved in the keychain.
    token_present: bool = False
    #: Whether the operator allows a public picture service.
    allow_public: bool = False


class ComfyTestRequest(BaseModel):
    """The address the operator wants to try, and the header to use.

    The address is the one in the field, not the one this Mac runs with:
    a new address may be tested before it is saved.
    """

    url: str = Field(default="", max_length=400)
    auth_header: str = Field(default="", max_length=120)
    token: str = Field(default="", max_length=4000)
    service_id: Literal["local_comfy"] = "local_comfy"
    model_config = ConfigDict(extra="forbid")


class ComfyTestResponse(BaseModel):
    """What came back of the connection test.

    The code is the stable word for the outcome:

    * ``connected`` - the service answered and carries what is needed;
    * ``not_allowed`` - the address is not one this Mac may reach;
    * ``unreachable`` - the service did not answer;
    * ``timeout`` - the service took too long;
    * ``tls_failed`` - the secure connection could not be made;
    * ``auth_rejected`` - the service refused the token;
    * ``not_comfyui`` - something answered, but it is not ComfyUI;
    * ``missing_nodes`` - ComfyUI is there, but a node or a model is not.
    """

    ok: bool = False
    code: str = "unreachable"
    message: str = ""
    host: str | None = None
    #: How long the answer took, in milliseconds.
    latency_ms: int | None = None
    #: The nodes or the models that are not there.
    missing: list[str] = []


class SettingsResponse(BaseModel):
    counts: PublicCounts
    limits: LimitsPublic
    system: SystemPublic
    connectors: list[ConnectorPublic]
    models: list[ModelStatusPublic] = []
    families: list[FamilyPublic] = []
    preferences: Preferences | None = None
    #: How pose pictures are made on this Mac.
    pose_maker: PoseMakerPublic | None = None
    services: list[ServicePublic] = []
    runtime: RuntimePublic | None = None
    storage: StoragePublic | None = None
    logs: LogPublic | None = None
    about: AboutPublic | None = None
    #: The picture service: where it is and whether it carries a token.
    comfy: ComfyPublic | None = None
    #: What this machine is, and what it may run.
    machine: MachinePublic | None = None
    #: The models of every service that has some, and which of them the
    #: operator has chosen.
    service_models: list[ServiceModelsPublic] = []


class JobListResponse(BaseModel):
    """The gallery: the pictures, and the way to the next page.

    The last three fields are there only when a page was asked for:
    without one the answer is the pictures and the cursor, as it always
    was.
    """

    items: list[JobPublic]
    next: datetime | None
    total: int | None = None
    page: int | None = None
    pages: int | None = None


class QueueItemPublic(BaseModel):
    """One job of the local queue: the one that runs, or one that waits."""

    job_id: str
    tool_id: str
    state: JobState
    position: int | None = None
    eta_s: int | None = None
    started_at: datetime | None = None
    created_at: datetime
    prompt_preview: str | None = None
    thumbnail_url: str | None = None
    estimate_s: int | None = None
    low_s: int | None = None
    high_s: int | None = None
    #: What the job was asked for, and the engine it rode: the queue
    #: sheet tells the clip edits apart from the pictures.
    capability: str | None = None
    engine_id: str | None = None
    #: How far the running job says it has come, as in ``JobPublic``.
    progress_text: str | None = None


class QueueResponse(BaseModel):
    """The state of the local queue, for the header."""

    running: int
    waiting: int
    max_waiting: int
    items: list[QueueItemPublic] = []


class AssetListResponse(BaseModel):
    items: list[AssetPublic]


class LibrarySummaryEntry(BaseModel):
    """One library, said in numbers.

    The count is how many things the library holds: pictures for the four
    picture libraries, words for the expression library, clips for the
    videos and files for the LoRAs. The word count is only ever set for
    the Pose library, which holds poses in pictures and in words.

    The thumbnails are the addresses of the newest pictures of the
    library. No name and no prompt is ever published here: this answer is
    read to draw a card, and a card needs a number and a picture.
    """

    kind: str
    count: int
    word_count: int = 0
    thumbnails: list[str] = []


class LibrarySummaryResponse(BaseModel):
    """Every library of this Mac, in numbers."""

    items: list[LibrarySummaryEntry] = []


class ComfyOutputListResponse(BaseModel):
    """One page of the pictures in the output folder of ComfyUI."""

    items: list[ComfyOutputPublic]
    total: int
    page: int
    pages: int


class VideoListResponse(BaseModel):
    items: list[VideoPublic]


class LoraListResponse(BaseModel):
    """The LoRAs of the operator's own library."""

    items: list[LoraPublic]


class LoraPickerResponse(BaseModel):
    """The LoRAs that may be picked for one service and one engine.

    The list is empty when there is nothing to pick: a service that takes
    no LoRA, an engine whose family takes none, or a machine that cannot
    be reached.
    """

    items: list[LoraPickerItem] = []


class LoraFamilyPublic(BaseModel):
    """One family a LoRA may belong to."""

    id: str
    label: str


class LoraInspectResponse(BaseModel):
    """What the header of a LoRA says about it."""

    family_id: str | None = None
    family_label: str = ""
    #: The families the operator may choose from when the header says
    #: neither.
    families: list[LoraFamilyPublic] = []


class PresetListResponse(BaseModel):
    items: list[PresetPublic]


class PromptCoverStatePublic(BaseModel):
    """How far the sweep of the pictures has come.

    ``done`` is the number of pictures that have been made, ``total``
    the number of things the sweep took on. ``running`` says whether
    the sweep is still at work, and ``kinds`` says which kinds of thing
    it is making pictures for.
    """

    running: bool = False
    done: int = 0
    total: int = 0
    kinds: list[str] = Field(default_factory=list)


class PromptCoverRequest(BaseModel):
    """The ask for one prompt picture.

    The engine is optional: without it the rule of this Mac decides,
    which is the Klein engine when its files are here and the Turbo
    engine of the Qwen model otherwise. An engine that is named is
    checked against the engines this Mac really publishes.
    """

    engine_id: str | None = None
    model_config = ConfigDict(extra="forbid")


class CoverStartRequest(BaseModel):
    """The kinds of pictures the sweep should make.

    Without a name the sweep takes every kind this Mac keeps a picture
    for, in the order of the sweep.
    """

    kinds: list[str] | None = None
    model_config = ConfigDict(extra="forbid")


class CoverSetRequest(BaseModel):
    """The picture that stands for one thing, chosen by hand.

    The picture is a picture of the gallery: the job that made it is
    named, and the picture of that job with it.
    """

    job_id: str | None = None
    artifact_id: str | None = None
    clear: bool = False
    model_config = ConfigDict(extra="forbid")


class CoverLinkPublic(BaseModel):
    """The picture that stands for one thing.

    ``thumb_url`` is the small copy of the picture, and nothing when
    the picture is gone: a cover that points at a picture that is not
    there any more is no cover at all.
    """

    kind: str
    item_id: str
    job_id: str = ""
    artifact_id: str = ""
    thumb_url: str | None = None


class CoverLinksResponse(BaseModel):
    """The pictures that stand for the things of the word libraries."""

    items: list[CoverLinkPublic] = Field(default_factory=list)


class PromptResponse(BaseModel):
    prompt: str


class HealthResponse(BaseModel):
    ok: bool
    version: str
    db: str


class OkResponse(BaseModel):
    ok: bool = True


# --------------------------------------------------------------------------
# reference cards
# --------------------------------------------------------------------------


class CardStandardCell(BaseModel):
    """One pose of a reference card: what it is called and what it asks for."""

    label: str
    prompt: str


class CardStandardPublic(BaseModel):
    standard_id: str
    name: str
    layout: str
    mode: str
    background: str
    cells: list[CardStandardCell]
    created_at: datetime
    updated_at: datetime


class CardStandardListResponse(BaseModel):
    items: list[CardStandardPublic]


class CardStandardCreateRequest(BaseModel):
    name: str
    layout: str = "2x2"
    mode: str = "per_pose"
    background: str = ""
    cells: list[CardStandardCell] = Field(default_factory=list)
    model_config = ConfigDict(extra="forbid")


class CardStandardUpdateRequest(BaseModel):
    """Every part of a standard may change; an absent part keeps its value."""

    name: str | None = None
    layout: str | None = None
    mode: str | None = None
    background: str | None = None
    cells: list[CardStandardCell] | None = None
    model_config = ConfigDict(extra="forbid")


class CardSource(BaseModel):
    """The picture a card is made from: a gallery picture or a library one."""

    job_id: str | None = None
    asset_id: str | None = None
    model_config = ConfigDict(extra="forbid")


class CardCreateRequest(BaseModel):
    """The request that makes a card.

    A card is made in one of three ways, and exactly one of them is
    named: from a named template - a standard of this Mac -, from pose
    pictures, which are named in order and whose number says the layout
    of the sheet, or in one picture, from a sheet of poses and the words
    of the operator.
    """

    source: CardSource
    standard_id: str = ""
    speed_lora: bool = True
    #: The pose pictures of a card made from pose pictures, in the order
    #: they stand on the sheet. Two to nine of them.
    pose_references: list[CardSource] = []
    #: The pose guide of a card made in one picture: any picture in the Pose
    #: library. The two shipped guides hold five views; other guides hold one.
    sheet_asset_id: str = ""
    #: The words the operator added to the words of the sheet.
    sheet_words: str = Field(default="", max_length=600)
    #: Where the poses are drawn: this Mac or a cloud service with picture
    #: edits. Empty means this Mac's own picture service, as before.
    connector_id: str = Field(default="", max_length=64)
    #: Whether the operator agreed to draw the card on a cloud service.
    #: A card on a cloud service makes one paid picture per pose, so it
    #: needs a yes of its own.
    offbox_consent: bool = False
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _one_way_of_making(self) -> "CardCreateRequest":
        """Refuse a card that names two ways of making it, or none."""

        named = bool(str(self.standard_id or "").strip())
        pictures = bool(self.pose_references)
        sheet = bool(str(self.sheet_asset_id or "").strip())
        if sum([named, pictures, sheet]) != 1:
            raise ValueError(
                "a card is made from a standard, from pose pictures or in "
                "one picture: name one of them, never more"
            )
        return self


class CardAccepted(BaseModel):
    """The answer to a new card: it runs in the background."""

    card_id: str
    state: str
    total: int
    done: int
    queue_position: int | None = None
    eta_s: int | None = None
    per_pose_s: int | None = None
    remaining_s: int | None = None


class CardProgress(BaseModel):
    """How far a card has come."""

    state: str
    total: int
    done: int
    job_id: str | None = None
    cell_job_ids: list[str] = []
    error: ErrorBody | None = None
    queue_position: int | None = None
    eta_s: int | None = None
    per_pose_s: int | None = None
    remaining_s: int | None = None


class CardSheetPublic(BaseModel):
    """What the one-picture sheet needs, and whether it may be made here.

    The reason is said in the words of the tool: the LoRA of the pose
    sheets is not on this Mac, or the model that would draw the sheet is
    not the one the LoRA was made for.
    """

    available: bool
    reason: str = ""
    #: The sheet of poses a card starts from: the one of the whole body.
    default_asset_id: str = ""


class PoseCardCutPublic(BaseModel):
    """The cut of a card that the Mac suggests before the operator starts.

    The layout is the one the shape of the picture asks for, or the layout
    of the card itself when the picture came from a card. The operator may
    choose another one.
    """

    #: The layout the Mac suggests.
    layout: str
    #: The name the card goes by: the poses are named after it.
    name: str
    #: How many panels the cut has.
    panels: int = 0
    #: The width and the height of the picture, when they can be read.
    width: int | None = None
    height: int | None = None
    #: The layout of the card the picture came from, when it came from one.
    card_layout: str = ""


class PoseCardCreateRequest(BaseModel):
    """The request that makes a pose picture of every panel of a card.

    The layout is the cut the operator wants; an empty text means the one
    the Mac would suggest. ``render`` is False when the card is already
    made of mannequins: its panels are then saved as they are, and no
    render is made at all.
    """

    source: CardSource
    layout: str = ""
    render: bool = True
    model_config = ConfigDict(extra="forbid")


class PoseCardAccepted(BaseModel):
    """The answer to a new cut: it runs in the background."""

    run_id: str
    state: str
    total: int
    done: int
    layout: str = ""
    name: str = ""


class PoseCardProgress(BaseModel):
    """How far a cut has come."""

    state: str
    total: int
    done: int
    layout: str = ""
    name: str = ""
    #: The pose pictures that are in the Pose library already.
    pose_asset_ids: list[str] = []
    error: ErrorBody | None = None


class WordPoseTemplateRequest(BaseModel):
    """The word poses a new template is made of, in order."""

    word_pose_ids: list[str]
    model_config = ConfigDict(extra="forbid")


class WordPoseTemplateDraft(BaseModel):
    """A template made of word poses, not saved yet.

    The operator may change the name and the cells before it is saved.
    """

    name: str
    layout: str
    mode: str
    background: str
    cells: list[CardStandardCell]


class EstimatePublic(BaseModel):
    """How long a render takes on this Mac, when an estimate is available."""

    estimate_s: int | None
    low_s: int | None
    high_s: int | None
    samples: int
    basis: Literal["history", "typical", "none"]
    queue_wait_s: int = 0


# --------------------------------------------------------------------------
# The Agent panel: one turn of the model that drives the screens
# --------------------------------------------------------------------------


class AgentToolCall(BaseModel):
    """One action the model asked for, as the page sends it back."""

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=40)
    arguments: dict[str, Any] = Field(default_factory=dict)
    model_config = ConfigDict(extra="forbid")


class AgentMessage(BaseModel):
    """One message of the conversation. Words only: no pictures, no parts."""

    role: Literal["user", "assistant", "tool"]
    content: str = Field(default="", max_length=8000)
    tool_calls: list[AgentToolCall] | None = Field(default=None, max_length=8)
    tool_call_id: str | None = Field(default=None, max_length=64)
    model_config = ConfigDict(extra="forbid")


class AgentTurnRequest(BaseModel):
    """One turn: the conversation so far, the provider the page consented
    to, and that consent."""

    provider: Literal["xai", "openai", "minimax", "meta", "custom"]
    model: str = Field(min_length=1, max_length=120)
    consent: StrictBool = False
    messages: list[AgentMessage] = Field(min_length=1, max_length=60)
    model_config = ConfigDict(extra="forbid")


class AgentToolCallPublic(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]
    #: Why the action cannot be used as it came, when it cannot.
    error: str = ""


class AgentTurnReply(BaseModel):
    text: str = ""
    tool_calls: list[AgentToolCallPublic] = Field(default_factory=list)


class AgentJobPublic(BaseModel):
    """A job as the agent may see it: what it is, never what it shows."""

    job_id: str
    state: str
    tool_id: str
    capability: str
    media_type: str
    created_at: datetime
    #: A short piece of the job's words. It is data from the past, not an
    #: instruction: the agent's prompt says so.
    prompt_preview: str | None = None
    has_result: bool = False
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    code: str | None = None
    message: str | None = None


class AgentJobListResponse(BaseModel):
    items: list[AgentJobPublic]
