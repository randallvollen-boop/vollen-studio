"""The registry: what this Mac can do, and the only authority for it.

The registry holds the connector specs, projects them into the public shape
the browser reads, and builds the bootstrap payload. A tool, a connector, an
engine, a size or a route is available because the registry says so - never
because a screen decided so.
"""

from __future__ import annotations

import dataclasses
import shutil
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Callable, Iterable, Literal, Mapping, Sequence

from studio_mac import __version__
from studio_mac import host
from studio_mac import sizes
from studio_mac.config import (
    DATA_ROOT_LABEL,
    RUNTIME_FIELDS_BY_SERVICE,
    Settings,
    read_runtime_values,
    runtime_env_path,
)
from studio_mac.connectors.base import Connector
from studio_mac.errors import StudioMacError, sanitize_exception
from studio_mac.families import effective_max_refs
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    BootstrapResponse,
    CapabilityPublic,
    ConnectorKind,
    ConnectorPublic,
    ConnectorState,
    CostFormulaPublic,
    DownloadPolicyPublic,
    EnginePublic,
    InputSlotPublic,
    JobInputRole,
    LimitsPublic,
    MediaType,
    ModelSpecPublic,
    ModerationInfoPublic,
    Operation,
    PrivacyClass,
    ProductPublic,
    PublicCounts,
    SizeCustomPublic,
    SizePublic,
    SizeShapePublic,
    SizeTablePublic,
    SizeTierPublic,
    SystemPublic,
    ToolPublic,
)
from studio_mac.sizes import SizeSpec

#: The prompt length the interface accepts.
MAX_PROMPT_CHARS = 6000

#: The number of reference pictures a job may carry.
MAX_REFERENCES = 3

#: The engine an edit rides when nothing else is chosen. Its limit is the
#: one the bootstrap publishes as the limit of the studio.
DEFAULT_EDIT_ENGINE = "edit"

#: How long the interface waits for a composition.
COMPOSE_TIMEOUT_MS = 30000

#: The bytes the interface refuses to render below.
DEFAULT_RENDER_MIN_FREE_BYTES = 8 * 1024 * 1024 * 1024

#: The name of the picture service. It is found by this name: a ComfyUI
#: on another machine is still the picture service of this product.
COMFY_CONNECTOR_ID = "local_comfy"

def no_service_reason() -> str:
    """The reason a tool shows when nothing on this machine can run it."""

    return f"No service on {host.device_phrase()} can do this right now."

LOGGER = get_logger("studio_mac.registry")


@dataclass(frozen=True, slots=True)
class EngineSpec:
    id: str
    label: str
    capabilities: frozenset[str]
    #: The sizes this engine has proven at. A size that is not in this
    #: list is not refused on this Mac: the size table says what is
    #: allowed, and the interface says what has not been tried.
    sizes: tuple[SizeSpec, ...]
    #: The whole size table of the engine, when it has one.
    size_table: tuple[SizeSpec, ...] = ()
    min_refs: int = 0
    max_refs: int = 0
    speed_lora_options: tuple[bool, ...] = ()
    default_speed_lora: bool | None = None
    proven: bool = True
    unavailable_reason: str | None = None
    #: The model family the engine belongs to, said in words: it is the
    #: hint the interface gives about the model behind the engine.
    family_label: str | None = None
    #: The id of that family: it says which of the operator's own LoRAs
    #: may be used with this engine.
    family_id: str | None = None
    #: A quiet suggestion for a picture with two characters, when this
    #: engine benefits from steering the operator toward another model.
    multi_character_hint: str | None = None
    #: How the engine does its job, in a word or two: the flavor a change
    #: of a clip is chosen by.
    flavor: str | None = None


class SubmissionMode(StrEnum):
    """Whether a service answers at once or takes the job and runs it.

    A synchronous service is done when it answers; an asynchronous one
    answers with the name of the work, and the job is polled until it is
    finished.
    """

    SYNC = "sync"
    ASYNC = "async"


@dataclass(frozen=True, slots=True)
class ModelSpec:
    """One model a capability may be made with.

    The id is the name the provider knows the model by; the engine id is
    the name this studio shows it under, and it is the engine a request
    names.
    """

    id: str
    engine_id: str
    durations_s: tuple[int, ...] = ()
    resolutions: tuple[str, ...] = ()
    aspect_ratios: tuple[str, ...] = ()
    prompt_max_chars: int | None = None
    #: Bounds on a measured source clip for this particular model.
    source_duration_min_s: float | None = None
    source_duration_max_s: float | None = None
    #: Whether this model may be asked for a soundtrack of its own. A
    #: model that may shows the operator a switch for it.
    sound_choice: bool = False
    #: The most reference pictures this model takes. It may be tighter
    #: than the count of the operation, and it may be looser. None means
    #: that the count of the operation is the whole of it.
    max_reference_images: int | None = None
    #: The voices this model speaks with, by the names the provider knows
    #: them by. A model that names none speaks with no voice at all.
    voices: tuple[str, ...] = ()
    #: The most voices this model takes at once.
    max_voices: int = 0
    #: How a starter writes media references when it is inserted.
    prompt_reference_style: Literal[
        "as_written", "angle_brackets", "picture_brackets", "zero_tags"
    ] = "as_written"


@dataclass(frozen=True, slots=True)
class CostFormula:
    """What a capability may cost, in ticks.

    A tick is a ten-billionth of a dollar. The fixed price is the price
    of the job as a whole; the rate is the price of a second of a clip,
    by model and by resolution.
    """

    currency: Literal["USD"] = "USD"
    fixed_ticks_by_model: Mapping[str, int] = field(default_factory=dict)
    ticks_per_second_by_model_resolution: Mapping[str, Mapping[str, int]] = field(
        default_factory=dict
    )
    #: The least a job of this capability may cost, in ticks. A clip is
    #: never cheaper than this, however short it is.
    min_billable_ticks: int = 0


@dataclass(frozen=True, slots=True)
class DownloadPolicy:
    """Where a result may be taken from, and how big it may be.

    An empty set of hosts means that any host over https is allowed:
    only the size is bound.
    """

    allowed_hosts: frozenset[str]
    max_bytes: int


@dataclass(frozen=True, slots=True)
class ModerationInfo:
    """What the provider says about its own moderation.

    This is information and nothing else. The note is never a rule, and
    no job is ever stopped by it.
    """

    provider_may_refuse: bool
    note: str | None = None


@dataclass(frozen=True, slots=True)
class InputSlot:
    """One slot of input a capability declares.

    The role says what the input is for, and the count says how many of
    them the capability may take. The kind of media the slot carries is
    not written here: it follows from the role, so there is one rule and
    not two.
    """

    role: JobInputRole
    required: bool = True
    max_count: int = 1
    #: The longest measured clip accepted in this slot, when declared.
    max_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    id: str
    media_type: MediaType
    min_refs: int
    max_refs: int
    engines: tuple[EngineSpec, ...]
    #: The operation this capability is. None for a capability of the
    #: old shape, which only counts pictures.
    operation: Operation | None = None
    #: The roles the capability needs, and the ones it may take.
    required_roles: frozenset[JobInputRole] = frozenset()
    optional_roles: frozenset[JobInputRole] = frozenset()
    #: The slots of input the capability declares, in the order of the
    #: declaration. The screen builds its slots from this list.
    input_slots: tuple[InputSlot, ...] = ()
    #: How many pictures and how many clips one job of it may carry.
    max_reference_images: int = 0
    max_reference_videos: int = 0
    #: The models it may be made with.
    models: tuple[ModelSpec, ...] = ()
    #: Whether the service answers at once or takes the job and runs it.
    submission_mode: SubmissionMode = SubmissionMode.SYNC
    #: What it may cost, in ticks.
    cost_formula: CostFormula | None = None
    #: Where its results may be taken from.
    download_policy: DownloadPolicy | None = None
    #: What the provider says about its own moderation.
    moderation: ModerationInfo | None = None
    #: Whether a price is required for this capability. A custom
    #: provider must say what it costs, or say that it does not know:
    #: the spend limits may not hold a provider that has no price.
    cost_model_required: bool = False
    #: Whether the price of this capability is unknown. A capability
    #: with an unknown price counts as nothing toward the spend limits,
    #: and the limits cannot hold it.
    cost_unknown: bool = False
    #: Whether the job needs words. An operation that does not (the
    #: upscale of a clip) is made without them, and the screen shows no
    #: words box for it.
    prompt_required: bool = True
    #: Whether this capability costs nothing. A capability that is free
    #: says so in the line under the button, and not in a price.
    free: bool = False


# --------------------------------------------------------------------------
# the roles of the inputs
# --------------------------------------------------------------------------

#: The roles that carry a picture.
IMAGE_ROLES: frozenset[JobInputRole] = frozenset(
    {
        JobInputRole.START_FRAME,
        JobInputRole.END_FRAME,
        JobInputRole.REFERENCE_IMAGE,
        JobInputRole.REFERENCE_IMAGES,
    }
)

#: The roles that carry a clip.
VIDEO_ROLES: frozenset[JobInputRole] = frozenset(
    {JobInputRole.SOURCE_VIDEO, JobInputRole.MOTION_VIDEO}
)

#: The roles that carry a sound.
AUDIO_ROLES: frozenset[JobInputRole] = frozenset({JobInputRole.AUDIO})

#: The roles that are one thing and never more: a job has one first
#: frame, one last frame, one source clip and one sound.
SINGULAR_ROLES: frozenset[JobInputRole] = frozenset(
    {
        JobInputRole.START_FRAME,
        JobInputRole.END_FRAME,
        JobInputRole.SOURCE_VIDEO,
        JobInputRole.MOTION_VIDEO,
        JobInputRole.AUDIO,
    }
)

#: What each operation needs, what it may take, and how many pictures
#: and clips it accepts: the rules of the studio, and the ones a
#: provider may tighten by declaring its own.
OPERATION_REQUIREMENTS: dict[
    Operation,
    tuple[frozenset[JobInputRole], frozenset[JobInputRole], int, int],
] = {
    Operation.T2I: (frozenset(), frozenset(), 0, 0),
    Operation.EDIT: (
        frozenset({JobInputRole.REFERENCE_IMAGE}),
        frozenset({JobInputRole.REFERENCE_IMAGES}),
        3,
        0,
    ),
    Operation.T2V: (frozenset(), frozenset(), 0, 0),
    Operation.I2V: (
        frozenset({JobInputRole.START_FRAME}),
        frozenset(),
        1,
        0,
    ),
    Operation.FIRST_LAST: (
        frozenset({JobInputRole.START_FRAME, JobInputRole.END_FRAME}),
        frozenset(),
        2,
        0,
    ),
    Operation.EXTEND: (
        frozenset({JobInputRole.SOURCE_VIDEO}),
        frozenset(),
        0,
        1,
    ),
    Operation.RESTYLE: (
        frozenset({JobInputRole.SOURCE_VIDEO}),
        frozenset({JobInputRole.REFERENCE_IMAGE, JobInputRole.REFERENCE_IMAGES}),
        3,
        1,
    ),
    Operation.MOTION_REF: (
        frozenset({JobInputRole.REFERENCE_IMAGE, JobInputRole.MOTION_VIDEO}),
        frozenset(),
        1,
        1,
    ),
    Operation.REFS: (
        frozenset({JobInputRole.REFERENCE_IMAGES}),
        frozenset(),
        7,
        0,
    ),
    Operation.REPLACE: (
        frozenset({JobInputRole.SOURCE_VIDEO, JobInputRole.REFERENCE_IMAGES}),
        frozenset(),
        7,
        1,
    ),
    Operation.AUDIO: (
        frozenset({JobInputRole.SOURCE_VIDEO, JobInputRole.AUDIO}),
        frozenset(),
        0,
        1,
    ),
    Operation.UPSCALE: (
        frozenset({JobInputRole.SOURCE_VIDEO}),
        frozenset(),
        0,
        1,
    ),
    Operation.JOIN: (
        frozenset({JobInputRole.SOURCE_VIDEO}),
        frozenset(),
        0,
        10,
    ),
    Operation.TRIM: (
        frozenset({JobInputRole.SOURCE_VIDEO}),
        frozenset(),
        0,
        1,
    ),
    Operation.FRAME: (
        frozenset({JobInputRole.SOURCE_VIDEO}),
        frozenset(),
        0,
        1,
    ),
    Operation.ADD_SOUND: (
        frozenset({JobInputRole.SOURCE_VIDEO, JobInputRole.AUDIO}),
        frozenset(),
        0,
        1,
    ),
    Operation.SPEECH_TO_TEXT: (
        frozenset(),
        frozenset({JobInputRole.AUDIO, JobInputRole.SOURCE_VIDEO}),
        0,
        1,
    ),
}


class RoleError(ValueError):
    """The roles of a request do not fit the operation.

    The message is a plain sentence, fit to show to the operator: it
    names the operation and the role, and never the internals of the
    request.
    """


def role_media(role: JobInputRole | str) -> str:
    """What kind of media a role carries: image, video or audio."""

    try:
        found = JobInputRole(str(role))
    except ValueError:
        return "image"
    if found in IMAGE_ROLES:
        return "image"
    if found in VIDEO_ROLES:
        return "video"
    return "audio"


#: The names the screen gives the kinds of media. The roles carry an
#: image, a video or a sound; the screen says a picture, a video or a
#: sound.
MEDIA_KIND_NAMES: dict[str, str] = {
    "image": "picture",
    "video": "video",
    "audio": "sound",
}


def media_kind(role: JobInputRole | str) -> str:
    """What kind of media a role carries, in the words the screen uses.

    The kind follows from the role, so there is one rule and not two.
    """

    return MEDIA_KIND_NAMES.get(role_media(role), "picture")


def validate_input_roles(
    operation: Operation | str,
    roles: Iterable[JobInputRole | str],
    *,
    required: Iterable[JobInputRole] = (),
    optional: Iterable[JobInputRole] = (),
    max_reference_images: int = 0,
    max_reference_videos: int = 0,
    max_counts: Mapping[JobInputRole, int] | None = None,
) -> tuple[JobInputRole, ...]:
    """The roles of a request, when they fit the operation.

    The same rule is used by the registry and by the runner: a role the
    operation does not take is refused, a role it needs and does not
    have is refused, and so is one picture too many.

    ``max_counts`` says how many of a role the service declares it
    takes. A role that is one thing by default - a source clip is - may
    be more than one when the service says so: the clips of a join are
    one after the other.

    Raises ``RoleError`` with a plain sentence when they do not fit.
    """

    name = str(operation)
    names: list[JobInputRole] = []
    for role in roles:
        try:
            names.append(JobInputRole(str(role)))
        except ValueError as exc:
            raise RoleError(f"{name} does not accept {role}.") from exc
    needed = frozenset(required)
    allowed = needed | frozenset(optional)
    counts: dict[JobInputRole, int] = {}
    for role in names:
        counts[role] = counts.get(role, 0) + 1
    for role in sorted(counts, key=lambda item: item.value):
        if role not in allowed:
            raise RoleError(f"{name} does not accept {role.value}.")
    missing = [role for role in sorted(needed, key=lambda item: item.value)
               if counts.get(role, 0) < 1]
    if missing:
        wanted = " and ".join(
            f"one {role.value} {role_media(role)}" for role in missing
        )
        raise RoleError(f"{name} needs {wanted}.")
    for role in sorted(counts, key=lambda item: item.value):
        if counts[role] > 1 and role in SINGULAR_ROLES:
            if _allowed_count(role, max_counts) > 1:
                continue
            raise RoleError(f"{name} takes one {role.value} {role_media(role)}.")
    pictures = sum(count for role, count in counts.items() if role in IMAGE_ROLES)
    clips = sum(count for role, count in counts.items() if role in VIDEO_ROLES)
    if max_reference_images and pictures > max_reference_images:
        raise RoleError(
            f"{name} takes at most {max_reference_images} reference images."
        )
    if max_reference_videos and clips > max_reference_videos:
        raise RoleError(
            f"{name} takes at most {max_reference_videos} reference videos."
        )
    return tuple(names)


def _allowed_count(
    role: JobInputRole, max_counts: Mapping[JobInputRole, int] | None
) -> int:
    """How many of a role the service declares it takes.

    One is the answer for every role that is not declared: a source clip
    is one clip unless the service says it takes more.
    """

    if not max_counts:
        return 1
    try:
        return int(max_counts.get(role, 1))
    except (TypeError, ValueError):
        return 1


@dataclass(frozen=True, slots=True)
class ConnectorSpec:
    id: str
    label: str
    kind: ConnectorKind
    privacy_class: PrivacyClass
    capabilities: tuple[CapabilitySpec, ...]
    configured: bool
    enabled: bool
    key_present: bool
    concurrency: int
    poll_timeout_s: float
    cost_hint: str | None
    latency_hint: str | None
    health: ConnectorState
    health_reason: str | None = None
    speakers_ready: bool = False


def slot_counts(capability: CapabilitySpec) -> dict[JobInputRole, int]:
    """How many of each role the slots of a capability declare.

    The slots are the declaration of the service: a slot says how many
    of its role the service takes. A join takes ten source clips, and a
    trim takes one.
    """

    counts: dict[JobInputRole, int] = {}
    for slot in capability.input_slots:
        try:
            count = int(slot.max_count)
        except (TypeError, ValueError):
            count = 1
        if count > counts.get(slot.role, 0):
            counts[slot.role] = count
    return counts


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """A tool of the studio, as the Tools screen shows it."""

    id: str
    label: str
    hint: str
    route: str
    capability: str
    #: None for a tool that runs on this Mac and needs no service.
    media_type: MediaType | None = None
    refs: int = 0
    #: The roles the tool takes, when they are not the roles of a
    #: picture. A tool that takes a sound says so here.
    roles: tuple[str, ...] = ()


#: The tools of this studio, in the order the registry publishes them.
#: The Tools screen picks the ones that are not Create, Gallery or
#: Libraries out of this list.
TOOL_CATALOG: tuple[ToolDefinition, ...] = (
    ToolDefinition(
        id="quick",
        label="Quick Create",
        hint="Build and make a picture",
        route="#create",
        capability="t2i",
        media_type=MediaType.IMAGE,
        refs=0,
    ),
    # Amendment A1 (corrected 2026-11-21, owner): like the original Hub, these
    # open the library to pick from; the picks then go to Quick Create, where
    # the edit engine takes them as reference pictures.
    ToolDefinition(
        id="outfits",
        label="Outfits",
        hint="Put a person in an outfit",
        route="#libraries",
        capability="edit",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="poses",
        label="Poses",
        hint="Copy a pose from a picture",
        route="#libraries",
        capability="edit",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="locations",
        label="Locations",
        hint="Places and backgrounds",
        route="#libraries",
        capability="edit",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="gallery",
        label="Gallery",
        hint="View, upload and reuse pictures",
        route="#gallery",
        capability="gallery",
    ),
    ToolDefinition(
        id="prompts",
        label="Prompts",
        hint="Save and reuse prompt starters",
        route="#prompts",
        capability="presets",
    ),
    ToolDefinition(
        id="crop",
        label="Crop and resize",
        hint="Crop a picture on this device",
        route="#crop",
        capability="browser_crop",
    ),
    ToolDefinition(
        id="frame",
        label="Frame from a video",
        hint="Save one frame of a clip as a picture",
        route="#frame",
        capability="browser_frame",
    ),
    ToolDefinition(
        id="photo-edits",
        label="Photo edits",
        hint="Change a picture",
        route="#photo-edits",
        capability="edit",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="cutout",
        label="Cut out",
        hint="Keep one thing and clear the rest",
        route="#cutout",
        capability="cutout",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="describe",
        label="Describe a picture",
        hint="Turn a picture into words",
        route="#describe",
        capability="describe",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="animate",
        label="Animate",
        hint="Make a short clip from words or pictures",
        route="#animate",
        capability="t2v",
        media_type=MediaType.VIDEO,
        refs=0,
    ),
    ToolDefinition(
        id="edit-video",
        label="Edit video",
        hint="Change a clip you have",
        route="#edit-video",
        capability="replace",
    ),
    ToolDefinition(
        id="title-card",
        label="Title card",
        hint="Make a short card with words and motion",
        route="#title-card",
        capability="title_card",
        media_type=MediaType.VIDEO,
        refs=0,
        roles=("source_video",),
    ),
    ToolDefinition(
        id="upscale",
        label="Upscale picture",
        hint="Make a picture larger on this device",
        route="#upscale",
        capability="browser_upscale",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="ref-card",
        label="Reference card",
        hint="New poses of one person",
        route="#ref-card",
        capability="edit",
        media_type=MediaType.IMAGE,
        refs=1,
    ),
    ToolDefinition(
        id="card-builder",
        label="Card builder",
        hint="Arrange your pictures on a card",
        route="#card-builder",
        capability="browser_card",
    ),
    ToolDefinition(
        id="libraries",
        label="Libraries",
        hint="Pictures and reference videos",
        route="#libraries",
        capability="assets",
    ),
    ToolDefinition(
        id="clean-voice",
        label="Clean voice",
        hint="Keep the voice and take the noise away",
        route="#clean-voice",
        capability="voice_clean",
        media_type=MediaType.AUDIO,
        refs=1,
        roles=("audio",),
    ),
    ToolDefinition(
        id="add-sound",
        label="Add sound",
        hint="Add or mix sound into a finished clip",
        route="#add-sound",
        capability="add_sound",
        media_type=MediaType.VIDEO,
        refs=0,
        roles=("source_video", "audio"),
    ),
)


def tool_label(tool_id: str) -> str | None:
    """The name of a tool, as the Tools screen shows it.

    A tool that is not in the catalog - a cover of a saved prompt, a panel
    of a card - has no name of its own here: the caller says what it
    knows instead.
    """

    for definition in TOOL_CATALOG:
        if definition.id == str(tool_id or ""):
            return definition.label
    return None


def tool_roles(definition: ToolDefinition) -> tuple[str, ...]:
    """The roles a tool of the catalog asks for.

    A tool that draws from words asks for nothing; a tool that carries a
    picture asks for one reference picture for each picture it names; a
    tool that takes a sound of its own says which sound it takes.
    """

    if definition.roles:
        return tuple(definition.roles)
    if definition.capability in ("t2i", "t2v"):
        return ()
    if definition.refs:
        return tuple("reference_image" for _ in range(definition.refs))
    return ()


def outcome_capability_ids() -> frozenset[str]:
    """The names of the capabilities the product declares.

    These are the names a service may publish, and the names the
    catalog of outcomes may ask for. They are the names of the
    declarations and not of the machines: a capability that this Mac
    cannot run right now is still a declared one, and a cloud-only
    studio must not refuse to start over it.

    The names are read from the places that declare them: the
    operations of the studio and the tools of the catalog. A declared
    name is a word the catalog may use, not a capability the service
    offers: the picture service publishes the two picture capabilities,
    and the Real-ESRGAN upscale when its files are there, and nothing else.
    """

    from studio_mac.connectors.local_comfy import UPSCALE_CAPABILITY

    names = {str(operation.value) for operation in Operation}
    names.update(str(definition.capability) for definition in TOOL_CATALOG)
    names.add(str(UPSCALE_CAPABILITY))
    return frozenset(names)


def public_size(size: SizeSpec) -> SizePublic:
    return SizePublic(
        width=size.width,
        height=size.height,
        proven=size.proven,
        shape=size.shape,
        tier=size.tier,
    )


def public_size_table(engine: EngineSpec) -> SizeTablePublic | None:
    """The size table of an engine, when the engine has one.

    An engine that draws on this Mac offers the shapes, the tiers, the
    bounds of a size of one's own and every size of the table. An engine
    that keeps its own sizes offers nothing here: its sizes are the only
    ones it has.
    """

    table = [size for size in engine.size_table if size.shape]
    if not table:
        return None
    return SizeTablePublic(
        shapes=[
            SizeShapePublic(id=shape, label=label)
            for shape, label in sizes.SHAPE_LABELS.items()
        ],
        tiers=[
            SizeTierPublic(id=tier, label=label)
            for tier, label in sizes.TIER_LABELS.items()
        ],
        custom=SizeCustomPublic(
            min=sizes.CUSTOM_MIN,
            max=sizes.CUSTOM_MAX,
            step=sizes.CUSTOM_STEP,
            warn_megapixels=sizes.WARN_MEGAPIXELS,
        ),
        sizes=[public_size(size) for size in table],
    )


def public_engine(engine: EngineSpec) -> EnginePublic:
    return EnginePublic(
        id=engine.id,
        label=engine.label,
        proven=engine.proven,
        min_refs=engine.min_refs,
        max_refs=engine.max_refs,
        speed_lora_options=list(engine.speed_lora_options),
        default_speed_lora=engine.default_speed_lora,
        sizes=[public_size(size) for size in engine.sizes],
        size_table=public_size_table(engine),
        unavailable_reason=host.for_machine(engine.unavailable_reason),
        family_label=engine.family_label,
        family_id=engine.family_id,
        multi_character_hint=engine.multi_character_hint,
        flavor=engine.flavor,
    )


def public_capability(
    capability: CapabilitySpec, visible: set[str] | None = None
) -> CapabilityPublic:
    engines = list(capability.engines)
    if visible is not None:
        engines = [engine for engine in engines if engine.id in visible]
    return CapabilityPublic(
        id=capability.id,
        media_type=capability.media_type,
        min_refs=capability.min_refs,
        max_refs=capability.max_refs,
        engines=[public_engine(engine) for engine in engines],
        operation=str(capability.operation) if capability.operation else None,
        required_roles=sorted(role.value for role in capability.required_roles),
        optional_roles=sorted(role.value for role in capability.optional_roles),
        inputs=[
            InputSlotPublic(
                role=slot.role.value,
                media_kind=media_kind(slot.role),
                required=bool(slot.required),
                max_count=int(slot.max_count),
                max_seconds=slot.max_seconds,
            )
            for slot in capability.input_slots
        ],
        max_reference_images=capability.max_reference_images,
        max_reference_videos=capability.max_reference_videos,
        models=[
            ModelSpecPublic(
                id=model.id,
                engine_id=model.engine_id,
                durations_s=list(model.durations_s),
                resolutions=list(model.resolutions),
                aspect_ratios=list(model.aspect_ratios),
                prompt_max_chars=model.prompt_max_chars,
                source_duration_min_s=model.source_duration_min_s,
                source_duration_max_s=model.source_duration_max_s,
                sound_choice=model.sound_choice,
                max_reference_images=model.max_reference_images,
                voices=list(model.voices),
                max_voices=model.max_voices,
                prompt_reference_style=model.prompt_reference_style,
            )
            for model in capability.models
        ],
        submission_mode=str(capability.submission_mode),
        cost_formula=(
            CostFormulaPublic(
                currency=capability.cost_formula.currency,
                fixed_ticks_by_model=dict(
                    capability.cost_formula.fixed_ticks_by_model
                ),
                ticks_per_second_by_model_resolution={
                    model: dict(rates)
                    for model, rates in (
                        capability.cost_formula.ticks_per_second_by_model_resolution.items()
                    )
                },
                min_billable_ticks=int(capability.cost_formula.min_billable_ticks),
            )
            if capability.cost_formula is not None
            else None
        ),
        download_policy=(
            DownloadPolicyPublic(
                allowed_hosts=sorted(capability.download_policy.allowed_hosts),
                max_bytes=capability.download_policy.max_bytes,
            )
            if capability.download_policy is not None
            else None
        ),
        moderation=(
            ModerationInfoPublic(
                provider_may_refuse=capability.moderation.provider_may_refuse,
                note=capability.moderation.note,
            )
            if capability.moderation is not None
            else None
        ),
        cost_unknown=capability.cost_unknown,
        prompt_required=capability.prompt_required,
        free=capability.free,
    )


#: The canonical name of a picture from words, and the one of an edit. A
#: provider that says ``image_generation`` does both.
CANONICAL_IMAGE_CAPABILITIES = ("t2i", "edit")

#: The canonical name of a clip from words. A provider that says
#: ``video_generation`` does that.
CANONICAL_VIDEO_CAPABILITIES = ("t2v",)


def _canonical_capability(
    spec: ConnectorSpec, capability_id: str
) -> CapabilitySpec | None:
    """The canonical capability of a connector, when it has one.

    A provider that publishes ``image_generation`` draws a picture from
    words and an edit. A provider that publishes ``video_generation``
    makes a clip from words. The canonical names of those are derived
    here, once, so that the browser reads the same names the registry
    answers with.
    """

    if capability_id in CANONICAL_IMAGE_CAPABILITIES:
        for capability in spec.capabilities:
            if capability.id != "image_generation":
                continue
            return dataclasses.replace(
                capability,
                id=capability_id,
                min_refs=0 if capability_id == "t2i" else 1,
                max_refs=0 if capability_id == "t2i" else capability.max_refs,
            )
        return None
    if capability_id in CANONICAL_VIDEO_CAPABILITIES:
        for capability in spec.capabilities:
            if capability.id != "video_generation":
                continue
            return dataclasses.replace(
                capability,
                id=capability_id,
                min_refs=0,
                max_refs=0,
            )
    return None


def canonical_capabilities(spec: ConnectorSpec) -> tuple[CapabilitySpec, ...]:
    """The capabilities a connector publishes, the canonical ones included."""

    published = list(spec.capabilities)
    known = {capability.id for capability in published}
    for capability_id in CANONICAL_IMAGE_CAPABILITIES:
        if capability_id in known:
            continue
        canonical = _canonical_capability(spec, capability_id)
        if canonical is None:
            continue
        published.append(canonical)
        known.add(capability_id)
    for capability_id in CANONICAL_VIDEO_CAPABILITIES:
        if capability_id in known:
            continue
        canonical = _canonical_capability(spec, capability_id)
        if canonical is None:
            continue
        published.append(canonical)
        known.add(capability_id)
    return tuple(published)


def public_connector(
    spec: ConnectorSpec, visible: set[str] | None = None
) -> ConnectorPublic:
    """The public view of a connector. It never carries a key or a path.

    The engines the operator has chosen are the ones that are published.
    A work whose every engine was hidden is not published at all: the
    service may not do it, and the screen must not offer it.
    """

    capabilities: list[CapabilityPublic] = []
    for item in canonical_capabilities(spec):
        published = public_capability(item, visible)
        if visible is not None and item.engines and not published.engines:
            continue
        capabilities.append(published)
    return ConnectorPublic(
        id=spec.id,
        label=spec.label,
        kind=spec.kind,
        privacy_class=spec.privacy_class,
        state=spec.health,
        configured=spec.configured,
        enabled=spec.enabled,
        key_present=spec.key_present,
        cost_hint=spec.cost_hint,
        latency_hint=spec.latency_hint,
        health_reason=host.for_machine(spec.health_reason),
        capabilities=capabilities,
    )


class ConnectorRegistry:
    """The connectors this Mac has, and what they may be asked to do."""

    def __init__(
        self,
        connectors: Iterable[Connector],
        *,
        settings: Settings | None = None,
        preferences_provider: Callable[[], Any] | None = None,
        definitions: Sequence[Any] = (),
        edition: Any | None = None,
    ) -> None:
        self._connectors: dict[str, Connector] = {}
        self._specs: dict[str, ConnectorSpec] = {}
        self._settings = settings
        self._preferences_provider = preferences_provider
        #: The providers that are described by data. Their manifests say
        #: which engines a service has and which of them are shown.
        self._definitions = tuple(definitions)
        #: The edition of this Mac, when it has one. It says which
        #: screens the tools of this Mac are published for.
        self._edition = edition
        for connector in connectors:
            spec = connector.spec
            self._connectors[spec.id] = connector
            self._specs[spec.id] = spec

    # -- the connectors ----------------------------------------------------

    def connector(self, connector_id: str) -> Connector:
        connector = self._connectors.get(connector_id)
        if connector is None:
            raise StudioMacError(
                "invalid_request",
                f"That service is not known on {host.device_phrase()}.",
                status=400,
                field="connector_id",
            )
        return connector

    def has(self, connector_id: str) -> bool:
        return connector_id in self._connectors

    def use_key(self, connector_id: str, key: str | None) -> bool:
        """Give a connector the key Settings just saved, or forget it.

        The answer says whether the connector took it at once; one that
        cannot picks it up at the next restart.
        """

        use = getattr(self._connectors.get(connector_id), "use_key", None)
        if use is None:
            return False
        use(key)
        # A new key is a new state: the health an old probe found no
        # longer holds.
        self._specs[connector_id] = self._connectors[connector_id].spec
        return True

    def _refresh(self) -> None:
        """Take the fresh state of every connector that can change.

        A local connector knows which model files it holds, and that may
        change while the product runs. The health that a probe found is
        kept: only the rest of the state is taken again.
        """

        enabled: dict[str, bool] = {}
        if self._settings is not None:
            path = runtime_env_path(self._settings.data_root)
            if path.is_file():
                values = read_runtime_values(path)
                for service_id, fields in RUNTIME_FIELDS_BY_SERVICE.items():
                    field = fields.get("enabled")
                    if field is not None:
                        enabled[service_id] = values[field.name] == "1"

        for connector_id, connector in self._connectors.items():
            # A switch flipped in Settings reaches the connector itself, so
            # its own checks (key AND switch) follow without a restart.
            if (
                connector_id in enabled
                and hasattr(connector, "use_enabled")
                and bool(connector.spec.enabled) != enabled[connector_id]
            ):
                connector.use_enabled(enabled[connector_id])
            current = self._specs.get(connector_id)
            if current is None:
                continue
            try:
                fresh = connector.spec
            except Exception as exc:  # noqa: BLE001 - a broken connector keeps its state
                LOGGER.error(
                    "the state of %s could not be read: %s",
                    connector_id,
                    sanitize_exception(exc),
                )
                continue
            if connector_id in enabled:
                fresh = dataclasses.replace(fresh, enabled=enabled[connector_id])
            # A connector whose live configuration changed owns its new
            # health too. Describe does this when its saved provider changes
            # or the chosen provider gains or loses a key. Otherwise keep the
            # result of an explicit health probe.
            if (
                fresh.configured != current.configured
                or fresh.enabled != current.enabled
                or fresh.key_present != current.key_present
                or fresh.cost_hint != current.cost_hint
            ):
                self._specs[connector_id] = fresh
            else:
                self._specs[connector_id] = dataclasses.replace(
                    fresh,
                    health=current.health,
                    health_reason=current.health_reason,
                )

    def spec(self, connector_id: str) -> ConnectorSpec:
        self._refresh()
        spec = self._specs.get(connector_id)
        if spec is None:
            raise StudioMacError(
                "invalid_request",
                f"That service is not known on {host.device_phrase()}.",
                status=400,
                field="connector_id",
            )
        return spec

    def public_specs(self) -> tuple[ConnectorSpec, ...]:
        self._refresh()
        return tuple(self._specs.values())

    def priced_ids(self) -> tuple[str, ...]:
        """The services that have a price, and that the caps must hold.

        A service that says what its jobs cost is a service the
        operator may set a limit for, and a service that says nothing
        costs nothing and needs no limit. A custom provider counts
        when it declares a price, and it is in this list like any other.
        """

        found: list[str] = []
        for spec in self.public_specs():
            priced = any(
                capability.cost_formula is not None
                and not capability.cost_unknown
                for capability in spec.capabilities
            )
            if priced:
                found.append(spec.id)
        return tuple(found)

    def public_connectors(self) -> list[ConnectorPublic]:
        self._refresh()
        selection = self._service_models()
        return [
            public_connector(spec, self._visible_engines(spec.id, selection))
            for spec in self._specs.values()
            if spec.enabled
        ]

    def _service_models(self) -> dict[str, list[str]]:
        """The models the operator has chosen, by service.

        The module is imported here and not at the top: the schema of a
        provider reads this module, and the two would not load.
        """

        from studio_mac import provider_models

        return provider_models.service_models_map(self.preferences())

    def visible_engines(self, connector_id: str) -> set[str] | None:
        """The engines of one service that the operator has chosen.

        None means that every engine of it is shown: the service is not
        one that is described by a manifest, or the operator has not
        chosen yet.
        """

        return self._visible_engines(connector_id, self._service_models())

    def _visible_engines(
        self, connector_id: str, selection: Mapping[str, list[str]]
    ) -> set[str] | None:
        """The engines of one service that the operator has chosen."""

        if not self._definitions:
            return None
        definition = None
        for item in self._definitions:
            if getattr(item, "id", "") == connector_id:
                definition = item
                break
        if definition is None:
            return None
        from studio_mac import provider_models

        chosen = provider_models.visible_engine_ids(
            selection, connector_id, definition
        )
        # Only an engine the manifest declares may be hidden. A built-in
        # part that shares the manifest's name (Grok's pictures beside its
        # manifest clips) keeps every engine of its own.
        declared = provider_models.engine_ids_of(definition)
        spec = self._specs.get(connector_id)
        own = {
            engine.id
            for capability in (spec.capabilities if spec is not None else ())
            for engine in capability.engines
            if engine.id not in declared
        }
        return chosen | own

    def replace_spec(self, connector_id: str, spec: ConnectorSpec) -> None:
        """Swap in a new public state for a connector, for instance after a probe."""

        if connector_id not in self._specs:
            raise StudioMacError(
                "invalid_request",
                f"That service is not known on {host.device_phrase()}.",
                status=400,
                field="connector_id",
            )
        self._specs[connector_id] = spec

    # -- what may run ------------------------------------------------------

    def capability_spec(
        self, connector_id: str, capability_id: str
    ) -> CapabilitySpec | None:
        self._refresh()
        spec = self._specs.get(connector_id)
        if spec is None:
            return None
        return self._capability(spec, capability_id)

    @staticmethod
    def _capability(spec: ConnectorSpec, capability_id: str) -> CapabilitySpec | None:
        for capability in spec.capabilities:
            if capability.id == capability_id:
                return capability
        return _canonical_capability(spec, capability_id)

    @staticmethod
    def _proven_engine(
        capability: CapabilitySpec,
        refs: int,
        visible: set[str] | None = None,
    ) -> bool:
        engines = capability.engines
        if visible is not None:
            engines = [engine for engine in engines if engine.id in visible]
        if not engines:
            # The capability itself is the envelope: there is no engine to
            # choose, so there is nothing that could be unproven.
            return True
        return any(
            engine.proven and engine.min_refs <= refs <= engine.max_refs
            for engine in engines
        )

    def eligible(
        self,
        *,
        operation: Operation | str,
        input_roles: Iterable[JobInputRole | str],
        media_type: MediaType,
        include_unproven: bool = False,
    ) -> tuple[ConnectorSpec, ...]:
        """The connectors that may run this operation right now.

        A connector is eligible when it publishes the operation, when the
        roles of the request fit what it declares, and when it has an
        engine that has been proven here.
        """

        self._refresh()
        roles = tuple(str(role) for role in input_roles)
        selection = self._service_models()
        found: list[ConnectorSpec] = []
        for spec in self._specs.values():
            if not spec.enabled or not spec.configured:
                continue
            if spec.health is not ConnectorState.ACTIVE:
                continue
            envelope = self._capability(spec, str(operation))
            if envelope is None or envelope.media_type is not media_type:
                continue
            if not self._roles_fit(envelope, operation, roles):
                continue
            visible = self._visible_engines(spec.id, selection)
            if not include_unproven and not self._proven_engine(
                envelope, len(roles), visible
            ):
                continue
            found.append(spec)
        return tuple(found)

    @staticmethod
    def _roles_fit(
        envelope: CapabilitySpec,
        operation: Operation | str,
        roles: tuple[str, ...],
    ) -> bool:
        """Whether the roles of a request fit what a capability declares.

        A capability that declares an operation is judged by its own
        rules. A capability of the old shape is judged by the rules of
        the operation it stands for, and a capability that is not an
        operation at all is judged by the number of pictures it takes.
        """

        if envelope.operation is not None:
            try:
                validate_input_roles(
                    envelope.operation,
                    roles,
                    required=envelope.required_roles,
                    optional=envelope.optional_roles,
                    max_reference_images=envelope.max_reference_images,
                    max_reference_videos=envelope.max_reference_videos,
                    max_counts=slot_counts(envelope),
                )
            except RoleError:
                return False
            return True
        try:
            wanted = Operation(str(operation))
        except ValueError:
            # Not one of the typed operations: the old count rules.
            return envelope.min_refs <= len(roles) <= envelope.max_refs
        needed, allowed, pictures, clips = OPERATION_REQUIREMENTS[wanted]
        if wanted in (Operation.EDIT, Operation.I2V, Operation.FIRST_LAST, Operation.REFS):
            pictures = envelope.max_refs
        if wanted in (
            Operation.EXTEND,
            Operation.RESTYLE,
            Operation.MOTION_REF,
            Operation.AUDIO,
            Operation.UPSCALE,
        ):
            clips = envelope.max_refs
        try:
            validate_input_roles(
                wanted,
                roles,
                required=needed,
                optional=allowed,
                max_reference_images=pictures,
                max_reference_videos=clips,
                max_counts=slot_counts(envelope),
            )
        except RoleError:
            return False
        return True

    def engine_spec(
        self, connector_id: str, capability_id: str, engine_id: str
    ) -> EngineSpec | None:
        envelope = self.capability_spec(connector_id, capability_id)
        if envelope is None:
            return None
        for engine in envelope.engines:
            if engine.id == engine_id:
                return engine
        return None

    # -- the bootstrap -----------------------------------------------------

    def preferences(self) -> Any | None:
        """The preferences this Mac holds, or None when it cannot say."""

        provider = self._preferences_provider
        if provider is None:
            return None
        try:
            return provider()
        except Exception as exc:  # noqa: BLE001 - the limits must still be published
            LOGGER.error(
                "the preferences could not be read: %s", sanitize_exception(exc)
            )
            return None

    def reference_limits(self) -> dict[str, int]:
        """How many reference pictures each engine may carry on this Mac.

        The model says what it can take, the engine says what it
        publishes, and the operator says how many this Mac will do: the
        smallest of the three is the limit. An engine that takes no
        picture at all is not in the answer.
        """

        prefs = self.preferences()
        limits: dict[str, int] = {}
        for spec in self.public_specs():
            for capability in spec.capabilities:
                if capability.min_refs < 1:
                    continue
                for engine in capability.engines:
                    limits[engine.id] = effective_max_refs(
                        engine.id, prefs, engine.max_refs
                    )
        return limits

    def default_reference_limit(self, limits: Mapping[str, int]) -> int:
        """The limit of the engine an edit rides by default."""

        if DEFAULT_EDIT_ENGINE in limits:
            return int(limits[DEFAULT_EDIT_ENGINE])
        for value in limits.values():
            return int(value)
        return MAX_REFERENCES

    def limits(self) -> LimitsPublic:
        floor = DEFAULT_RENDER_MIN_FREE_BYTES
        if self._settings is not None:
            floor = self._settings.render_min_free_bytes
        per_engine = self.reference_limits()
        return LimitsPublic(
            max_prompt_chars=MAX_PROMPT_CHARS,
            max_references=self.default_reference_limit(per_engine),
            max_references_per_engine=per_engine,
            compose_timeout_ms=COMPOSE_TIMEOUT_MS,
            render_min_free_bytes=floor,
        )

    def system(self) -> SystemPublic:
        comfyui = "unknown"
        for spec in self._specs.values():
            # The picture service is found by its name, not by its kind:
            # a ComfyUI on another machine is still a local service.
            if spec.id != COMFY_CONNECTOR_ID:
                continue
            if spec.health is ConnectorState.ACTIVE:
                comfyui = "ok"
            else:
                comfyui = "down"
            break
        free = 0
        if self._settings is not None:
            try:
                free = int(shutil.disk_usage(self._settings.data_root).free)
            except OSError:
                free = 0
        label = DATA_ROOT_LABEL
        if self._settings is not None:
            label = self._settings.public_counts_path()
        device = self._device()
        machine = host.machine_facts(
            gpu=device.name if device else None,
            gpu_vram_bytes=device.vram_total_bytes if device else None,
        )
        return SystemPublic(
            comfyui=comfyui,
            disk_free_bytes=free,
            data_root_label=label,
            os=host.os_name(),
            platform=host.platform_name(),
            memory_bytes=machine.memory_bytes,
            chip=machine.chip,
            gpu=machine.gpu,
            gpu_vram_bytes=machine.gpu_vram_bytes,
        )

    def _device(self):
        """The device the local picture service draws with, if it said."""

        for connector in self._connectors.values():
            facts = getattr(connector, "gpu", None)
            if not callable(facts):
                continue
            try:
                device = facts()
            except Exception:  # noqa: BLE001 - a broken connector has no device
                continue
            if device is not None:
                return device
        return None

    def public_tools(self) -> list[ToolPublic]:
        tools: list[ToolPublic] = []
        for definition in TOOL_CATALOG:
            if not self._screen_allowed(definition.route):
                continue
            if definition.media_type is None:
                tools.append(
                    ToolPublic(
                        id=definition.id,
                        label=definition.label,
                        hint=definition.hint,
                        route=definition.route,
                        capability=definition.capability,
                        available=True,
                        reason=None,
                        connector_ids=[],
                    )
                )
                continue
            eligible = self.eligible(
                operation=definition.capability,
                input_roles=tool_roles(definition),
                media_type=definition.media_type,
            )
            connector_ids = [spec.id for spec in eligible]
            available = bool(connector_ids)
            tools.append(
                ToolPublic(
                    id=definition.id,
                    label=definition.label,
                    hint=definition.hint,
                    route=definition.route,
                    capability=definition.capability,
                    available=available,
                    reason=None if available else self._unavailable_reason(definition),
                    connector_ids=connector_ids,
                    speakers_ready=(
                        definition.id == "clean-voice"
                        and any(spec.speakers_ready for spec in eligible)
                    ),
                )
            )
        return tools

    def _screen_allowed(self, route: str) -> bool:
        """Whether the screen of a tool is one this Mac has.

        A Mac with no edition has every screen, and every tool with it.
        """

        if self._edition is None:
            return True
        return bool(self._edition.allows_screen(route))

    def _unavailable_reason(self, definition: ToolDefinition) -> str:
        for spec in self._specs.values():
            if self._capability(spec, definition.capability) is None:
                continue
            if spec.health_reason:
                return host.for_machine(spec.health_reason)
            return no_service_reason()
        return no_service_reason()

    def bootstrap(self, counts: PublicCounts) -> BootstrapResponse:
        return BootstrapResponse(
            product=ProductPublic(
                name="Studio Mac",
                version=__version__,
            ),
            limits=self.limits(),
            tools=self.public_tools(),
            connectors=self.public_connectors(),
            counts=counts,
            system=self.system(),
        )
