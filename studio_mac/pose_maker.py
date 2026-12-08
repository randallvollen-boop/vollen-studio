"""Making a pose picture: a plain mannequin in the pose of a picture.

A pose picture is a picture of a body position. The studio makes one out of
a picture of a person: the person is replaced by a smooth grey mannequin in
exactly the same pose, so that the pose can be used again without carrying
the person along with it. A mannequin keeps the person out of the pose,
which is the whole point: the pose is a position, not a portrait.

The rules of the tool live here, and nowhere else:

* the method - only the mannequin exists today;
* the engine the picture is made with - the operator's choice, or the rule
  of this Mac (the Klein engine when it is here, the Qwen edit engine
  otherwise). A choice that may not run here is refused, never quietly
  made with another engine;
* the words that go into the prompt - the operator's own words, or the
  text this Mac ships with;
* the size of the picture - the small tier, following the shape of the
  picture it was made from; and
* the name the finished picture is given in the Pose library.

A pose picture is made by ONE edit job, and the job is tagged: when it
finishes, its picture is put in the Pose library with the job as its
parent. One job keeps one entry of the library, however often the job is
saved. A job that fails leaves the library alone, and the picture it was
made from is never touched.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Sequence

from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import (
    AssetKind,
    JobSubmitRequest,
    MediaType,
    PoseEnginePublic,
    PoseMakerPublic,
    ReferenceInput,
)
from studio_mac.sizes import SHAPES, size_of
from studio_mac.workflows import EDIT_SET
from studio_mac.registry import COMFY_CONNECTOR_ID

#: The tool the picture service records a pose picture under.
POSE_MAKER_TOOL_ID = "pose-maker"

#: The methods the studio knows. Only the mannequin exists today: a
#: stick-figure pose needs a pose detector, and this Mac has none.
POSE_MAKER_METHODS: tuple[str, ...] = ("mannequin", "skeleton")

#: The method that exists on this Mac.
POSE_MAKER_METHOD = "mannequin"

#: Why the stick figure is not here yet.
SKELETON_REASON = "A stick-figure pose needs a pose detector; not on this Mac yet."

#: The words this Mac ships with: the person of the picture is replaced by
#: a plain mannequin in the same pose.
DEFAULT_POSE_PROMPT = (
    "Replace the person in image 1 with a smooth, plain light-grey mannequin "
    "in exactly the same pose: the same head angle, arms, hands, legs and "
    "weight. No face details, no hair, no clothes. A plain light background, "
    "even soft light. Keep the framing and the body proportions of image 1."
)

#: The mannequin of the Make pose picture, without the picture it came
#: from: the wording that stands for the body a pose is shown on. It is
#: used again when a mannequin is drawn from words instead of from a
#: picture, so that the two kinds of mannequin are the same figure.
MANNEQUIN_DESCRIPTION = (
    "A smooth, plain light-grey artist's mannequin, featureless: no face "
    "details, no hair, no clothes"
)

#: How a mannequin is seen: the whole body, in the middle of the frame.
MANNEQUIN_FRAMING = "Full body, centred in the frame"

#: The background every mannequin stands on.
MANNEQUIN_BACKGROUND = "A plain light studio background, even soft light"


def mannequin_picture_prompt(pose_words: str) -> str:
    """The words of a mannequin picture that is made from a pose in words.

    The mannequin is the one of the Make pose picture; the pose is the
    operator's own words, as they are. Nothing is put in and nothing is
    taken out: the words are the last thing of the sentence, so that they
    are the last thing the picture is drawn from.
    """

    words = " ".join(str(pose_words or "").split())
    return (
        f"{MANNEQUIN_DESCRIPTION}. {MANNEQUIN_FRAMING}. "
        f"{MANNEQUIN_BACKGROUND}. The pose is: {words}."
    )


#: The engine a pose picture rides when the operator has not chosen one:
#: the Klein engine when it is here, the Qwen edit engine otherwise.
DEFAULT_POSE_ENGINE = "klein"
FALLBACK_POSE_ENGINE = "edit"

#: The tier of a pose picture: it is always a small picture.
POSE_SIZE_TIER = "small"

#: The shape of a pose picture when the picture it was made from cannot be
#: read: a person standing.
POSE_SIZE_SHAPE = "portrait"

#: The name a pose picture gets when the picture it was made from has no
#: name of its own.
POSE_NAME_PREFIX = "Pose"

#: The longest a name of the library may be.
MAX_POSE_NAME = 60


# --------------------------------------------------------------------------
# the settings of the tool
# --------------------------------------------------------------------------


def _defaults_of(prefs: Any | None) -> Any | None:
    """The defaults part of the preferences, whatever shape it comes in.

    The whole set of preferences is accepted, the defaults alone are
    accepted, and a plain dictionary of either is accepted.
    """

    if prefs is None:
        return None
    if isinstance(prefs, dict):
        inner = prefs.get("defaults")
    else:
        inner = getattr(prefs, "defaults", None)
    return prefs if inner is None else inner


def _value_of(prefs: Any | None, name: str) -> Any:
    """One field of the defaults, or None when it is not there."""

    defaults = _defaults_of(prefs)
    if defaults is None:
        return None
    if isinstance(defaults, dict):
        return defaults.get(name)
    return getattr(defaults, name, None)


def pose_method_of(prefs: Any | None) -> str:
    """The method in force: the mannequin.

    Only the mannequin exists today. The stick figure needs a pose
    detector, and this Mac has none, so a method that is not the
    mannequin is never in force - the preference is ignored when it is
    written, and the shipped method is used when it is read.
    """

    return POSE_MAKER_METHOD


def pose_engine_of(prefs: Any | None) -> str | None:
    """The engine the operator chose, or nothing when the rule decides."""

    value = _value_of(prefs, "pose_maker_engine")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def pose_prompt_of(prefs: Any | None) -> str:
    """The words that go into the prompt.

    An empty text means the text this Mac ships with, so that a later
    update of the Mac reaches the operator on its own.
    """

    value = _value_of(prefs, "pose_maker_prompt")
    if isinstance(value, str) and value.strip():
        return value
    return DEFAULT_POSE_PROMPT


def default_pose_engine(available: Iterable[str]) -> str | None:
    """The engine a pose picture is made with when the operator has not
    chosen one.

    The Klein engine is the quicker one, so it is the one this Mac picks
    when it is here. The Qwen edit engine is the one that is always here,
    and it takes over when the Klein files are not on this Mac yet. No
    other engine is picked: the rule names these two, and a third engine
    that happens to be on this Mac is not one this tool uses.
    """

    ids = [str(item) for item in available if item]
    if DEFAULT_POSE_ENGINE in ids:
        return DEFAULT_POSE_ENGINE
    if FALLBACK_POSE_ENGINE in ids:
        return FALLBACK_POSE_ENGINE
    return None


# --------------------------------------------------------------------------
# the engines of this Mac
# --------------------------------------------------------------------------


def edit_engines(registry: Any) -> list[Any]:
    """The local engines that may edit a picture, as the registry says.

    The registry is the only authority: an engine that is not published
    here is not on this Mac, and an engine that may not edit is not one
    this tool may use.
    """

    found: list[Any] = []
    if not registry.has(COMFY_CONNECTOR_ID):
        return found
    spec = registry.spec(COMFY_CONNECTOR_ID)
    for capability in spec.capabilities:
        if capability.id != "edit":
            continue
        found.extend(capability.engines)
    return found


def engine_is_available(engine: Any) -> bool:
    """Whether an engine may make a picture right now.

    An engine that has not been proven on this Mac, or that says why it
    may not run, is not one this tool may use.
    """

    if engine is None:
        return False
    if not bool(getattr(engine, "proven", False)):
        return False
    return not getattr(engine, "unavailable_reason", None)


def available_engine_ids(engines: Sequence[Any]) -> list[str]:
    """The ids of the engines that may make a picture right now."""

    return [
        str(getattr(engine, "id", ""))
        for engine in engines
        if engine_is_available(engine)
    ]


def engine_by_id(engines: Sequence[Any], engine_id: str) -> Any | None:
    """The engine of that id, when this Mac publishes it."""

    wanted = str(engine_id or "")
    for engine in engines:
        if str(getattr(engine, "id", "")) == wanted:
            return engine
    return None


def local_connector_id(registry: Any) -> str:
    """The picture service of this Mac, or a refusal.

    A pose picture is made on this Mac: the mannequin never leaves it.
    """

    if registry.has(COMFY_CONNECTOR_ID):
        return COMFY_CONNECTOR_ID
    raise StudioMacError(
        "connector_not_configured",
        friendly_message("connector_not_configured"),
        status=409,
        field="connector_id",
    )


def chosen_engine(registry: Any, prefs: Any | None) -> str | None:
    """The engine the operator chose, checked against this Mac.

    None means the rule of this Mac decides. An engine that this Mac
    does not publish, or one that may not run here, is refused: a
    choice that is quietly ignored is worse than a choice that is
    refused. Only no choice at all may fall back.
    """

    wanted = pose_engine_of(prefs)
    if not wanted:
        return None
    engine = engine_by_id(edit_engines(registry), wanted)
    if engine is None:
        raise StudioMacError(
            "not_proven",
            "That engine is not known on this Mac.",
            status=422,
            field="pose_maker_engine",
        )
    if not engine_is_available(engine):
        reason = getattr(engine, "unavailable_reason", None)
        raise StudioMacError(
            "not_proven",
            str(reason) if reason else friendly_message("not_proven"),
            status=422,
            field="pose_maker_engine",
        )
    return wanted


def effective_engine(registry: Any, prefs: Any | None) -> str | None:
    """The engine the next pose picture is made with.

    The engine the operator chose is used when it may run here, and it
    is never quietly replaced by another one. The rule of this Mac
    takes over when the operator has not chosen one.
    """

    wanted = chosen_engine(registry, prefs)
    if wanted:
        return wanted
    return default_pose_engine(available_engine_ids(edit_engines(registry)))


def engine_speed_lora(registry: Any, engine_id: str | None) -> bool:
    """Whether the speed LoRA rides a pose picture of that engine."""

    for engine in edit_engines(registry):
        if str(getattr(engine, "id", "")) != str(engine_id or ""):
            continue
        options = getattr(engine, "speed_lora_options", ()) or ()
        if not options:
            return False
        return bool(getattr(engine, "default_speed_lora", False))
    return False


# --------------------------------------------------------------------------
# the public view of the tool
# --------------------------------------------------------------------------


def public_settings(registry: Any, prefs: Any | None) -> PoseMakerPublic:
    """How pose pictures are made on this Mac, as the screens show it."""

    engines = edit_engines(registry)
    chosen = pose_engine_of(prefs)
    # The engine the operator chose may have stopped running here since
    # it was chosen. The screen says so on that engine; it does not
    # fall back to another engine behind the operator's back.
    problem: StudioMacError | None = None
    try:
        in_use = effective_engine(registry, prefs)
    except StudioMacError as exc:
        problem = exc
        in_use = None
    rows: list[PoseEnginePublic] = []
    for engine in engines:
        engine_id = str(getattr(engine, "id", ""))
        reason = getattr(engine, "unavailable_reason", None)
        available = engine_is_available(engine)
        if problem is not None and engine_id == chosen:
            available = False
            reason = problem.message
        rows.append(
            PoseEnginePublic(
                id=engine_id,
                label=str(getattr(engine, "label", "") or engine_id),
                family_label=getattr(engine, "family_label", None),
                available=available,
                reason=None if available else (reason or "Not available here"),
                default=engine_id == in_use,
            )
        )
    stored = _value_of(prefs, "pose_maker_prompt")
    # The size of a pose picture follows the picture it was made from, so
    # the screen is told the size of the one this Mac falls back to.
    width, height = pose_size(None, None)
    return PoseMakerPublic(
        method=pose_method_of(prefs),
        engine=chosen,
        effective_engine=in_use,
        speed_lora=engine_speed_lora(registry, in_use),
        width=int(width or 0) or None,
        height=int(height or 0) or None,
        # The stored words: an empty text means the shipped text is in
        # force.
        prompt=stored if isinstance(stored, str) else "",
        default_prompt=DEFAULT_POSE_PROMPT,
        engines=rows,
        skeleton_reason=SKELETON_REASON,
    )


# --------------------------------------------------------------------------
# the size of a pose picture
# --------------------------------------------------------------------------


def nearest_shape(width: Any, height: Any) -> str:
    """The shape of the size table that fits a picture of this size.

    A pose picture follows the picture it was made from: a person
    standing is a portrait, a person lying down is a landscape, and a
    picture that is much wider than it is tall is wide. The shape whose
    own proportions are the closest to the picture's is the one that is
    used: a picture of sixteen by nine is wide, and a picture of four by
    three is a landscape.

    A picture whose size cannot be read has no shape to follow, and the
    portrait is used.
    """

    try:
        across = int(width)
        down = int(height)
    except (TypeError, ValueError):
        return POSE_SIZE_SHAPE
    if across <= 0 or down <= 0:
        return POSE_SIZE_SHAPE
    source = across / down
    shape = POSE_SIZE_SHAPE
    gap: float | None = None
    for candidate in SHAPES:
        size = size_of(candidate, POSE_SIZE_TIER)
        if size is None:
            continue
        this = abs(size[0] / size[1] - source)
        if gap is None or this < gap:
            shape, gap = candidate, this
    return shape


def pose_size(width: Any, height: Any) -> tuple[int, int]:
    """The size of a pose picture made from a picture of that size.

    The pose picture is a small picture, and it has the shape of the
    picture the pose was copied from. The sizes are the ones of the
    table Quick Create offers, so a pose picture is a picture of this
    Mac like any other.
    """

    shape = nearest_shape(width, height)
    size = size_of(shape, POSE_SIZE_TIER) or size_of(POSE_SIZE_SHAPE, POSE_SIZE_TIER)
    return int(size[0]), int(size[1])


def _picture_size(path: Any) -> tuple[int | None, int | None]:
    """The width and height of a picture file, when it can be read."""

    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - pillow is a dependency
        return None, None
    try:
        with Image.open(path) as image:
            return int(image.width), int(image.height)
    except Exception:  # noqa: BLE001 - a picture that cannot be read has no size
        return None, None


def source_size(assets: Any, artifacts: Any, reference: ReferenceInput) -> tuple[int | None, int | None]:
    """The size of the picture a pose is copied from.

    A picture of the gallery is a row of the artifacts, and it says how
    big it is. A picture of a library is a file, and the file is read to
    find out. A picture that cannot be read leaves the size unknown, and
    the pose picture then has the shape this Mac has always used.
    """

    if reference is None:
        return None, None
    job_id = str(getattr(reference, "job_id", "") or "")
    if job_id and artifacts is not None:
        for item in artifacts.list_for_job(job_id):
            if item.media_type != MediaType.IMAGE:
                continue
            if item.width and item.height:
                return int(item.width), int(item.height)
    asset_id = str(getattr(reference, "asset_id", "") or "")
    if asset_id and assets is not None:
        asset = assets.get(asset_id)
        if asset is not None:
            try:
                path = assets.resolve_read_path(asset)
            except Exception:  # noqa: BLE001 - a picture that is not there has no size
                return None, None
            if path.is_file():
                return _picture_size(path)
    return None, None


# --------------------------------------------------------------------------
# the job that makes a pose picture
# --------------------------------------------------------------------------


def build_pose_request(
    *,
    engine_id: str,
    connector_id: str,
    reference: ReferenceInput,
    prompt: str,
    seed: int | None = None,
    source_width: int | None = None,
    source_height: int | None = None,
    tool_id: str = POSE_MAKER_TOOL_ID,
) -> JobSubmitRequest:
    """The one edit job that makes a pose picture.

    The job carries one picture - the one the pose is copied from - and
    the size of the pose picture is the small tier of the shape of that
    picture: a person standing gives a portrait, a person lying down
    gives a landscape, and a picture that is much wider than it is tall
    gives a wide one. The size is set, not followed: a picture of four
    thousand pixels must not make a pose picture of four thousand pixels.
    The seed is left to this Mac, so that every pose picture is a new
    one.

    The picture the pose is copied from is read like any other picture:
    the shrink of the pose pictures is for the poses of the library, not
    for the person a pose is made of. The field is therefore set, and
    set to nothing: a field that is not there is filled in by the
    runner with the setting of the operator.

    The tool is the one of this Mac, unless another tool asks for the
    picture: a cut of a card is made of pose pictures too, and it keeps
    its own name in the library.
    """

    width, height = pose_size(source_width, source_height)
    return JobSubmitRequest(
        tool_id=tool_id,
        connector_id=connector_id,
        capability="edit",
        prompt=prompt,
        engine_id=engine_id,
        width=width,
        height=height,
        edit_size=EDIT_SET,
        seed=seed,
        references=[reference],
        pose_megapixels=None,
        speed_lora=None,
        offbox_consent=False,
    )


# --------------------------------------------------------------------------
# the picture that lands in the Pose library
# --------------------------------------------------------------------------


def pose_name_of(record: Any, assets: Any) -> str:
    """The name a pose picture is given in the library.

    A pose picture is named after the picture it was made from - "walk
    pose" - and a picture with no name of its own gives the pose the date
    of the day it was made.
    """

    request = getattr(record, "request", None) or {}
    # New jobs keep their source in the typed input list.  Read the old
    # references shape as well so pose names survive jobs made before the
    # typed-input migration.
    inputs = request.get("inputs") or []
    references = request.get("references") or []
    source = inputs[0] if inputs else (references[0] if references else None)
    name = ""
    if isinstance(source, dict):
        asset_id = source.get("id") if inputs else source.get("asset_id")
        if asset_id and assets is not None:
            asset = assets.get(str(asset_id))
            if asset is not None:
                name = str(getattr(asset, "display_name", "") or "")
    if name:
        return f"{name} pose"[:MAX_POSE_NAME].strip()
    when = getattr(record, "completed_at", None) or getattr(record, "created_at", None)
    stamp = when.strftime("%Y-%m-%d") if isinstance(when, datetime) else ""
    return f"{POSE_NAME_PREFIX} {stamp}".strip()[:MAX_POSE_NAME]


def free_pose_name(assets: Any, name: str) -> str:
    """A name the Pose library does not hold yet.

    Two pose pictures of the same picture are both kept: the second one
    gets a number beside its name.
    """

    if assets is None:
        return name
    if assets.find_by_name(AssetKind.POSE, name) is None:
        return name
    for number in range(2, 100):
        candidate = f"{name} {number}"[:MAX_POSE_NAME].strip()
        if assets.find_by_name(AssetKind.POSE, candidate) is None:
            return candidate
    return name


def save_pose_picture(
    artifacts: Any,
    assets: Any,
    record: Any,
    *,
    name: str | None = None,
) -> Any | None:
    """Put the picture of a finished pose job into the Pose library.

    The entry keeps the job as its parent, so that the picture of the
    library and the picture of the gallery are the same render. A job
    that already has an entry keeps that entry: one job makes one entry
    of the library, however many times it is saved. A job without a
    picture, or a library that will not take the name, leaves the library
    as it was.

    The name is the one the pose is given: the name of the picture the
    pose was copied from, unless the caller knows better. A cut of a
    card knows: its panels are named after the card, one number apart.
    """

    if artifacts is None or assets is None:
        return None
    existing = assets.find_by_source_job(AssetKind.POSE, record.job_id)
    if existing is not None:
        return existing
    items = artifacts.list_for_job(record.job_id)
    if not items:
        return None
    source = artifacts.resolve_read_path(items[0])
    if not source.is_file():
        return None
    wanted = str(name or "").strip() or pose_name_of(record, assets)
    final = free_pose_name(assets, wanted)
    try:
        return assets.create_from_bytes(
            kind=AssetKind.POSE,
            display_name=final,
            content=source.read_bytes(),
            mime_type=items[0].mime_type,
            source_job_id=record.job_id,
        )
    except StudioMacError:
        # Another hand made the entry first: the entry of this job is
        # the one that is kept.
        existing = assets.find_by_source_job(AssetKind.POSE, record.job_id)
        if existing is not None:
            return existing
        raise
