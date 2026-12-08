"""How long a render takes on this Mac.

One estimator, learned from this Mac's own history: the renders that have
finished here say how long this kind of job takes here. When there is not
enough history yet, a measured typical is used instead.

The key of a render is the engine it rides, the number of reference
pictures it carries, whether the speed LoRA rides with it and how big the
picture is. The picture a job started from counts as one of the reference
pictures. The size is a bucket of a quarter of a megapixel: a small
picture learns its own time from the other small pictures, and not from the
big ones.

The Qwen family is the baseline: its times were measured here. A family of
its own - the Klein model, the Krea 2 model - is counted apart from the
Qwen renders and is scaled from them: by the steps it runs and by the
factor its own spec names.

A work that no service of this Mac can count has no time to speak of:
the answer says so, and asks for nothing.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from typing import Any

from studio_mac import sizes
from studio_mac import workflows
from studio_mac.covers import COVER_TOOL_IDS
from studio_mac.families import (
    QWEN_FAMILY,
    FamilySpec,
    family_of,
)
from studio_mac.limits import ABSOLUTE_MAX_REFERENCES
from studio_mac.registry import COMFY_CONNECTOR_ID

#: The engine buckets a render falls into.
TURBO = "turbo"
STANDARD = "standard"
EDIT = "edit"

#: The typical number of seconds, measured on this M4.
TYPICAL_SECONDS: dict[tuple[str, int, bool], int] = {
    ("turbo", 0, True): 245,
    ("standard", 0, False): 900,
    ("edit", 1, True): 285,
    ("edit", 2, True): 480,
    ("edit", 3, True): 715,
    ("edit", 1, False): 840,
    ("edit", 2, False): 1000,
    ("edit", 3, False): 1200,
}

#: The steps the Qwen engines run, by the kind of render.
QWEN_STEPS: dict[str, int] = {TURBO: 8, STANDARD: 25, EDIT: 25}

#: The shortest a render of a family of its own is believed to take.
MIN_FAMILY_SECONDS = 30

#: How many finished renders of one kind are looked at.
HISTORY_SIZE = 12

#: A render that took less than this was not a render.
MIN_SAMPLE_SECONDS = 30.0

#: A render that took more than this many typicals was something else.
OUTLIER_FACTOR = 4.0

#: How many samples are needed before the history is believed.
MIN_SAMPLES = 3

#: The estimate when nothing at all is known.
FALLBACK_SECONDS = 300

#: The most reference pictures a render may be counted with: the number
#: the biggest family takes. A count is held to this ceiling, so that a
#: job is counted as it was made and not as the limit of the moment: a
#: render that waits in the queue keeps the number of pictures it was
#: given.
MAX_REFERENCE_PICTURES = ABSOLUTE_MAX_REFERENCES

#: The shortest a render of any size is believed to take.
MIN_TYPICAL_SECONDS = 40

#: How much longer a picture takes than one of a megapixel, per megapixel.
SIZE_COST = 1.2

# --------------------------------------------------------------------------
# The work that has a time to speak of
# --------------------------------------------------------------------------

#: The capabilities that draw a picture: the two kinds of work this Mac
#: makes pictures of.
PICTURE_CAPABILITIES: tuple[str, ...] = ("t2i", EDIT)

#: The answer of a work that no estimator can count: it has no time to
#: speak of, and it says so.
NO_ESTIMATE: dict[str, Any] = {
    "estimate_s": None,
    "low_s": None,
    "high_s": None,
    "samples": 0,
    "basis": "none",
}


def speed_lora_of(request: dict[str, Any]) -> bool:
    """Whether the speed LoRA rides this render.

    The repositories own that rule; this module asks them, so that there is
    one answer to it.
    """

    from studio_mac.repositories import _speed_lora_of

    return _speed_lora_of(request or {})


def reference_count(
    request: dict[str, Any], max_references: int = MAX_REFERENCE_PICTURES
) -> int:
    """How many reference pictures the render carries.

    The picture a job started from counts as one of them. The count is
    held to the limit this Mac may carry: the model says what it can take
    and the operator says how many this Mac will do.
    """

    references = (request or {}).get("references")
    if not isinstance(references, (list, tuple)):
        return 0
    return max(0, min(max_references, len(references)))


def engine_bucket(request: dict[str, Any]) -> str:
    """Which kind of render this is.

    An edit is an edit whatever engine it names. A picture from words is a
    Turbo one, unless it asks for Standard. A family of its own - the
    Klein model, the Krea 2 model - is counted apart from the Qwen
    renders: its bucket is the engine it rides.
    """

    data = request or {}
    capability = str(data.get("capability") or "").strip().lower()
    engine_id = str(data.get("engine_id") or "").strip().lower()
    family = family_of(engine_id)
    if family is not None and not family.estimate_baseline:
        return engine_id
    if capability == EDIT:
        return EDIT
    if engine_id == STANDARD:
        return STANDARD
    return TURBO


def family_of_bucket(bucket: str) -> FamilySpec | None:
    """The family a bucket belongs to, when it is not a Qwen one.

    None for the Qwen buckets: those are the baseline the others are
    counted from.
    """

    family = family_of(bucket)
    if family is None or family.estimate_baseline:
        return None
    return family


def size_megapixels(request: dict[str, Any]) -> float:
    """How big the picture of this render is, in megapixels.

    A request that names no size is a picture of a megapixel: that is the
    size the measured times of this Mac belong to.
    """

    data = request or {}
    width = data.get("width")
    height = data.get("height")
    if isinstance(width, bool) or isinstance(height, bool):
        return sizes.REFERENCE_MEGAPIXELS
    if not isinstance(width, int) or not isinstance(height, int):
        return sizes.REFERENCE_MEGAPIXELS
    if width <= 0 or height <= 0:
        return sizes.REFERENCE_MEGAPIXELS
    return sizes.megapixels(width, height)


def size_bucket(request: dict[str, Any]) -> float:
    """The bucket of the size of this render: a quarter of a megapixel."""

    return sizes.bucket(size_megapixels(request))


def key(
    request: dict[str, Any], max_references: int = MAX_REFERENCE_PICTURES
) -> tuple[str, int, bool, float]:
    """The bucket a render falls into: the engine, the pictures, the LoRA,
    the size."""

    data = request or {}
    return (
        engine_bucket(data),
        reference_count(data, max_references),
        speed_lora_of(data),
        size_bucket(data),
    )


def typical_seconds(bucket: str, refs: int, speed_lora: bool) -> int:
    """How long this kind of render takes, when this Mac says nothing else.

    A kind that is not in the table takes the time of the nearest kind that
    is: the same engine and the same speed setting first, then the same
    engine. The renders of a family of its own are counted from the Qwen
    ones: they are scaled by the steps and by the size of the model.
    """

    if family_of_bucket(bucket) is not None:
        bucket = EDIT if refs > 0 else TURBO
    exact = TYPICAL_SECONDS.get((bucket, refs, speed_lora))
    if exact is not None:
        return exact
    for wanted in (speed_lora, not speed_lora):
        near = [
            (entry[0][1], entry[1])
            for entry in TYPICAL_SECONDS.items()
            if entry[0][0] == bucket and entry[0][2] == wanted
        ]
        if near:
            nearest = min(near, key=lambda pair: (abs(pair[0] - refs), pair[0]))
            return nearest[1]
    return FALLBACK_SECONDS


def family_typical(family: FamilySpec, typical: int, refs: int) -> int:
    """How long a render of that family takes, from the time of a Qwen one.

    The family runs its own steps where the Qwen model runs many, and the
    factor of its spec says how much of a Qwen render it costs. The Qwen
    time is scaled by both, and it never falls below half a minute.
    """

    bucket = EDIT if refs > 0 else TURBO
    qwen_steps = QWEN_STEPS.get(bucket, QWEN_STEPS[EDIT])
    steps = family.sampling_of(editing=refs > 0).steps
    scaled = int(round(float(typical) * (steps / qwen_steps) * family.estimate_factor))
    return max(MIN_FAMILY_SECONDS, scaled)


def scaled_typical(base: int, bucket_megapixels: float) -> int:
    """The typical of a picture of that size.

    A picture of more than a megapixel takes longer than the measured
    one, and a smaller one takes less. The time never falls below what a
    render of any size may take.
    """

    factor = (float(bucket_megapixels) / sizes.REFERENCE_MEGAPIXELS) ** SIZE_COST
    scaled = int(round(base * factor))
    return max(MIN_TYPICAL_SECONDS, scaled)


def history(
    conn: sqlite3.Connection,
    the_key: tuple[str, int, bool, float],
    typical: int,
    max_references: int = MAX_REFERENCE_PICTURES,
    *,
    connector_id: str = "local_comfy",
) -> list[float]:
    """How long the last matching renders took on this Mac.

    The renders that finished here and say nothing else - a render that
    was cut short, or one that was something else entirely - are left out.

    The pictures are counted the way the question counts them, so that a
    render of three pictures is only matched by a render of three
    pictures.
    """

    from studio_mac.repositories import _moment, _unjson

    marks = ", ".join("?" for _ in COVER_TOOL_IDS)
    rows = conn.execute(
        "SELECT request_json, created_at, started_at, completed_at FROM jobs "
        "WHERE connector_kind = 'local' AND connector_id = ? "
        f"AND tool_id NOT IN ({marks}) "
        "AND state = 'completed' AND completed_at IS NOT NULL "
        "ORDER BY completed_at DESC LIMIT ?",
        (connector_id, *COVER_TOOL_IDS.values(), HISTORY_SIZE * 8),
    ).fetchall()
    found: list[float] = []
    for row in rows:
        request = _unjson(row["request_json"]) or {}
        found_key = key(request, max_references)
        if found_key != the_key:
            continue
        started = _moment(row["started_at"]) or _moment(row["created_at"])
        completed = _moment(row["completed_at"])
        if started is None or completed is None:
            continue
        found.append((completed - started).total_seconds())
        if len(found) >= HISTORY_SIZE:
            break
    # A render far off the rest is left out. It is measured against what
    # this Mac really takes (the middle of its own renders), not against
    # the shipped typical: when the typical is too low for this Mac, the
    # true times are not thrown away as outliers.
    usable = [seconds for seconds in found if seconds >= MIN_SAMPLE_SECONDS]
    if not usable:
        return []
    middle = median(usable)
    return [
        seconds
        for seconds in usable
        if seconds <= OUTLIER_FACTOR * middle
        and seconds >= middle / OUTLIER_FACTOR
    ]


def median(values: list[float]) -> float:
    """The middle of a list of numbers."""

    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def percentile(values: list[float], fraction: float) -> float:
    """The share of the list that lies under the given fraction of it."""

    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(ordered[int(position)])
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _words(value: Any) -> str:
    return str(value or "").strip().lower()


def _is_estimable(connector_id: str, request: dict[str, Any]) -> bool:
    """Whether this connector has an estimate for this kind of work."""

    capability = _words((request or {}).get("capability")) or "t2i"
    return (
        connector_id == COMFY_CONNECTOR_ID
        and capability in PICTURE_CAPABILITIES
    )


def estimate_cache_key(
    conn: sqlite3.Connection,
    request: dict[str, Any],
    max_references: int = MAX_REFERENCE_PICTURES,
    *,
    connector_id: str = "local_comfy",
    source_duration_s: float | None = None,
    job_id: str | None = None,
) -> tuple[Any, ...]:
    """The key the answer of a render is remembered under.

    A picture is counted by its engine, its pictures, its speed setting
    and its size, and by the service that makes it.

    A work that has no time to speak of is counted by nothing else, so
    that it is never told the answer of a picture.
    """

    if not _is_estimable(connector_id, request):
        return ("none", connector_id)
    return ("picture", connector_id, *key(request, max_references))


def estimate(
    conn: sqlite3.Connection,
    request: dict[str, Any],
    max_references: int = MAX_REFERENCE_PICTURES,
    *,
    connector_id: str = "local_comfy",
    source_duration_s: float | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    """How long this kind of render takes on this Mac.

    The answer is the middle of what this Mac has measured, when it has
    measured enough; otherwise it is the typical, with a wider band
    around it. A render of a family of its own is a first guess until this
    Mac has made one: it is scaled from the Qwen times, and it says so the
    way every other typical says so.

    A work that no service of this Mac can count has no time to speak
    of: the answer is empty, and it says so.
    """

    if not _is_estimable(connector_id, request):
        return dict(NO_ESTIMATE)
    the_key = key(request, max_references)
    base = typical_seconds(the_key[0], the_key[1], the_key[2])
    typical = scaled_typical(base, the_key[3])
    family = family_of_bucket(the_key[0])
    if family is not None:
        typical = family_typical(family, typical, the_key[1])
    samples = history(
        conn,
        the_key,
        typical,
        max_references,
        connector_id=connector_id,
    )
    if len(samples) >= MIN_SAMPLES:
        middle = median(samples)
        low = percentile(samples, 0.25)
        high = percentile(samples, 0.75)
        # The band always holds the middle: a spread that is too tight
        # would promise more than this Mac can keep.
        low = min(low, 0.9 * middle)
        high = max(high, 1.1 * middle)
        basis = "history"
    else:
        middle = float(typical)
        low = 0.85 * middle
        high = 1.25 * middle
        basis = "typical"
    return {
        "estimate_s": int(round(middle)),
        "low_s": int(round(low)),
        "high_s": int(round(high)),
        "samples": len(samples),
        "basis": basis,
    }


def job_estimate(
    conn: sqlite3.Connection,
    request: dict[str, Any],
    max_references: int = MAX_REFERENCE_PICTURES,
    *,
    connector_id: str = "local_comfy",
    source_duration_s: float | None = None,
    job_id: str | None = None,
    known: dict[tuple[Any, ...], Any] | None = None,
) -> dict[str, Any]:
    """The answer of one job, remembered under its key within a response.

    The shape of the work is read once: the key the answer is
    remembered under and the answer itself are told by it.

    A job whose work has no time to speak of is told so, and it is never
    told the answer of a picture.
    """

    if not _is_estimable(connector_id, request):
        return dict(NO_ESTIMATE)
    the_key = estimate_cache_key(
        conn,
        request,
        max_references,
        connector_id=connector_id,
        source_duration_s=source_duration_s,
    )
    if known is not None and the_key in known:
        return known[the_key]
    value = estimate(
        conn,
        request,
        max_references,
        connector_id=connector_id,
        source_duration_s=source_duration_s,
    )
    if known is not None:
        known[the_key] = value
    return value
