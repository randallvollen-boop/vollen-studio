"""The size table: the shapes, the tiers, the bounds and what is proven.

The table is the one authority for the frames of a picture. A size this
Mac has made is proven; a size it has not made is allowed, and says so.
"""

from __future__ import annotations

import pytest

from studio_mac import sizes


def test_the_table_has_every_shape_and_every_tier() -> None:
    assert sizes.SHAPES == ("square", "portrait", "landscape", "wide")
    assert sizes.TIERS == ("small", "standard", "large")
    assert len(sizes.SIZE_TABLE) == 12
    for shape in sizes.SHAPES:
        for tier in sizes.TIERS:
            assert sizes.size_of(shape, tier) is not None


def test_the_pixels_of_the_table() -> None:
    assert sizes.size_of("square", "small") == (512, 512)
    assert sizes.size_of("portrait", "small") == (448, 576)
    assert sizes.size_of("landscape", "small") == (576, 448)
    assert sizes.size_of("wide", "small") == (640, 352)
    assert sizes.size_of("square", "standard") == (1024, 1024)
    assert sizes.size_of("portrait", "standard") == (832, 1216)
    assert sizes.size_of("landscape", "standard") == (1216, 832)
    assert sizes.size_of("wide", "standard") == (1280, 720)
    assert sizes.size_of("square", "large") == (1440, 1440)
    assert sizes.size_of("portrait", "large") == (1152, 1536)
    assert sizes.size_of("landscape", "large") == (1536, 1152)
    assert sizes.size_of("wide", "large") == (1664, 928)


def test_a_shape_and_a_tier_that_are_not_in_the_table_have_no_size() -> None:
    assert sizes.size_of("round", "small") is None
    assert sizes.size_of("square", "huge") is None


def test_the_three_sizes_this_mac_has_made_are_the_proven_ones() -> None:
    assert sizes.PROVEN_SIZES == frozenset({(832, 1216), (1024, 1024), (1216, 832)})
    assert sizes.proven(832, 1216) is True
    assert sizes.proven(1024, 1024) is True
    assert sizes.proven(1216, 832) is True
    assert sizes.proven(512, 512) is False
    assert sizes.proven(1440, 1440) is False


def test_the_bounds_of_a_size_of_ones_own() -> None:
    assert sizes.CUSTOM_MIN == 256
    assert sizes.CUSTOM_MAX == 2048
    assert sizes.CUSTOM_STEP == 32
    assert sizes.WARN_MEGAPIXELS == 2.0


# --------------------------------------------------------------------------
# what this Mac may draw
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "width,height",
    [
        (512, 512),
        (640, 640),
        (256, 256),
        (2048, 2048),
        (832, 1216),
        (960, 640),
    ],
)
def test_a_size_inside_the_bounds_on_the_step_is_allowed(width: int, height: int) -> None:
    assert sizes.valid(width, height) is True


@pytest.mark.parametrize(
    "width,height",
    [
        (255, 512),
        (512, 255),
        (2049, 512),
        (512, 2049),
        (513, 512),
        (512, 100),
        (0, 0),
        (-512, 512),
    ],
)
def test_a_size_outside_the_bounds_or_off_the_step_is_refused(
    width: int, height: int
) -> None:
    assert sizes.valid(width, height) is False


def test_a_size_of_the_table_is_allowed_even_when_it_is_off_the_step() -> None:
    # The wide picture of the standard size is 1280 x 720, and 720 is not a
    # multiple of 32. The table is what this Mac offers, so it is allowed.
    assert 720 % 32 != 0
    assert sizes.valid(1280, 720) is True
    assert (1280, 720) in sizes.TABLE_SIZES


def test_every_size_of_the_table_may_be_made() -> None:
    for width, height in sizes.TABLE_SIZES:
        assert sizes.valid(width, height) is True


def test_a_side_is_moved_onto_the_step_and_inside_the_bounds() -> None:
    assert sizes.clamp_side(300) == 288
    assert sizes.clamp_side(512) == 512
    assert sizes.clamp_side(100) == 256
    assert sizes.clamp_side(5000) == 2048
    assert sizes.clamp_side(2048) == 2048


# --------------------------------------------------------------------------
# the buckets
# --------------------------------------------------------------------------


def test_a_picture_is_measured_in_megapixels() -> None:
    assert sizes.megapixels(1024, 1024) == pytest.approx(1.048576)
    assert sizes.megapixels(512, 512) == pytest.approx(0.262144)


def test_a_bucket_is_a_quarter_of_a_megapixel() -> None:
    assert sizes.bucket(1.048576) == 1.0
    assert sizes.bucket(0.262144) == 0.25
    assert sizes.bucket(2.0736) == 2.0
    assert sizes.bucket(0.9216) == 1.0
    assert sizes.bucket_of(512, 512) == 0.25
    assert sizes.bucket_of(1024, 1024) == 1.0


def test_a_size_of_the_table_knows_its_shape_and_its_tier() -> None:
    assert sizes.shape_of(1024, 1024) == "square"
    assert sizes.tier_of(1024, 1024) == "standard"
    assert sizes.shape_of(832, 1216) == "portrait"
    assert sizes.shape_of(1216, 832) == "landscape"
    assert sizes.shape_of(1280, 720) == "wide"
    assert sizes.tier_of(512, 512) == "small"
    assert sizes.tier_of(1440, 1440) == "large"


def test_a_size_of_ones_own_has_no_shape_and_no_tier() -> None:
    assert sizes.shape_of(960, 640) is None
    assert sizes.tier_of(960, 640) is None
