"""The sizes a picture may have: a shape, a tier, or a size of your own.

This module is the one authority for the frames of a picture. The registry
publishes the table, the runner checks a request against it and the
interface offers it - none of them keeps its own copy.

A size is *proven* when this Mac has made a picture of that size and knows
it works. A size is *allowed* when its numbers are inside the bounds of the
model: the picture may be made, but this Mac has never made one. An allowed
size says so in words ("Not tested here") rather than refusing the picture.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: The shapes a picture may have.
SHAPES: tuple[str, ...] = ("square", "portrait", "landscape", "wide")

#: The tiers a picture may have.
TIERS: tuple[str, ...] = ("small", "standard", "large")

#: The name each shape is shown under.
SHAPE_LABELS: dict[str, str] = {
    "square": "Square",
    "portrait": "Portrait",
    "landscape": "Landscape",
    "wide": "Wide",
}

#: The name each tier is shown under.
TIER_LABELS: dict[str, str] = {
    "small": "Small",
    "standard": "Standard",
    "large": "Large",
}

#: The pixels of every shape and tier.
SIZE_TABLE: dict[tuple[str, str], tuple[int, int]] = {
    ("square", "small"): (512, 512),
    ("portrait", "small"): (448, 576),
    ("landscape", "small"): (576, 448),
    ("wide", "small"): (640, 352),
    ("square", "standard"): (1024, 1024),
    ("portrait", "standard"): (832, 1216),
    ("landscape", "standard"): (1216, 832),
    ("wide", "standard"): (1280, 720),
    ("square", "large"): (1440, 1440),
    ("portrait", "large"): (1152, 1536),
    ("landscape", "large"): (1536, 1152),
    ("wide", "large"): (1664, 928),
}

#: The sizes this Mac has made and knows to work.
PROVEN_SIZES: frozenset[tuple[int, int]] = frozenset(
    {(832, 1216), (1024, 1024), (1216, 832)}
)

#: Every size of the table. They are what the Mac offers, so they are
#: allowed whatever the step of a size of one's own is.
TABLE_SIZES: frozenset[tuple[int, int]] = frozenset(SIZE_TABLE.values())

#: The smallest side a size of your own may have.
CUSTOM_MIN = 256

#: The largest side a size of your own may have.
CUSTOM_MAX = 2048

#: The step the sides of a size of your own move in.
CUSTOM_STEP = 32

#: The megapixels above which a picture may take longer than the Mac says.
WARN_MEGAPIXELS = 2.0

#: The megapixels the measured times of this Mac belong to.
REFERENCE_MEGAPIXELS = 1.0

#: Every size of the table is proven: a service that draws a shape and
#: not a size makes every one of them, and the studio has proved the
#: shape rather than the pixels.
PROVEN_ALL = "all"

#: A size is proven when this Mac has made a picture of that size.
PROVEN_MADE = "made"

#: No size is proven: the engine has not proved any of them.
PROVEN_NONE = "none"


@dataclass(frozen=True, slots=True)
class SizeSpec:
    """One size of the table, as the registry publishes it."""

    width: int
    height: int
    proven: bool
    #: The shape and the tier of the table, when the size is one of them.
    shape: str | None = None
    tier: str | None = None


def table_sizes(policy: str = PROVEN_MADE) -> tuple[SizeSpec, ...]:
    """Every shape and every tier of the table, as the registry publishes them.

    The policy says which sizes may be marked as proven:

    * ``PROVEN_ALL`` - every size of the table is proven;
    * ``PROVEN_MADE`` - a size is proven when this Mac has made a picture
      of that size;
    * ``PROVEN_NONE`` - no size is proven.

    The sizes that are not proven are still offered: they are allowed, and
    the interface says so in words.
    """

    rows: list[SizeSpec] = []
    for shape in SHAPES:
        for tier in TIERS:
            width, height = SIZE_TABLE[(shape, tier)]
            mark = policy == PROVEN_ALL or (
                policy == PROVEN_MADE and proven(width, height)
            )
            rows.append(
                SizeSpec(
                    width=width,
                    height=height,
                    proven=mark,
                    shape=shape,
                    tier=tier,
                )
            )
    return tuple(rows)


def size_of(shape: str, tier: str) -> tuple[int, int] | None:
    """The pixels of one shape and tier, when the table has them."""

    return SIZE_TABLE.get((str(shape), str(tier)))


def proven(width: int, height: int) -> bool:
    """Whether this Mac has made a picture of that size and knows it works."""

    return (int(width), int(height)) in PROVEN_SIZES


def valid(width: int, height: int) -> bool:
    """Whether this Mac can make a picture of that size.

    The numbers have to be inside the bounds and on the step: the model
    works in steps of 32 pixels, and it does not work outside the bounds.

    A size of the table is always allowed: the table is what this Mac
    offers, and one of its sizes (1280 x 720) is not on the step.
    """

    for side in (width, height):
        if isinstance(side, bool) or not isinstance(side, int):
            return False
    if (width, height) in TABLE_SIZES:
        return True
    for side in (width, height):
        if side < CUSTOM_MIN or side > CUSTOM_MAX:
            return False
        if side % CUSTOM_STEP:
            return False
    return True


def clamp_side(side: int) -> int:
    """The nearest side this Mac will take: on the step and inside the bounds.

    The step is rounded the way the browser rounds it, so that the number
    the interface shows is the number the Mac will make.
    """

    try:
        value = int(side)
    except (TypeError, ValueError):
        return CUSTOM_MIN
    value = int(math.floor(value / CUSTOM_STEP + 0.5)) * CUSTOM_STEP
    if value < CUSTOM_MIN:
        return CUSTOM_MIN
    if value > CUSTOM_MAX:
        return CUSTOM_MAX
    return value


def megapixels(width: int, height: int) -> float:
    """How many megapixels a picture of that size has."""

    return int(width) * int(height) / 1_000_000.0


def bucket(megapixels: float) -> float:
    """The bucket a picture falls into: the megapixels rounded to a quarter.

    Pictures of about the same weight share a bucket, so they learn their
    own time from each other and not from the big ones.
    """

    return round(float(megapixels) / 0.25) * 0.25


def bucket_of(width: int, height: int) -> float:
    """The bucket of a picture of that size."""

    return bucket(megapixels(width, height))


def shape_of(width: int, height: int) -> str | None:
    """The shape of a size of the table, when it is one of them."""

    for (shape, _tier), (table_width, table_height) in SIZE_TABLE.items():
        if (table_width, table_height) == (int(width), int(height)):
            return shape
    return None


def tier_of(width: int, height: int) -> str | None:
    """The tier of a size of the table, when it is one of them."""

    for (_shape, tier), (table_width, table_height) in SIZE_TABLE.items():
        if (table_width, table_height) == (int(width), int(height)):
            return tier
    return None
