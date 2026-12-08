"""Small boundary checks for Add sound's public request and connector spec."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from studio_mac.connectors.local_ffmpeg import LocalFfmpegConnector
from studio_mac.models import JobInputRole, JobSubmitRequest


@pytest.mark.parametrize("field,value", [
    ("sound_start_s", -0.1),
    ("sound_start_s", True),
    ("sound_start_s", math.nan),
    ("sound_volume", -0.1),
    ("sound_volume", False),
    ("sound_volume", math.inf),
])
def test_add_sound_controls_are_nonnegative_finite_numbers(field: str, value: object) -> None:
    with pytest.raises(ValidationError) as caught:
        JobSubmitRequest(
            tool_id="add-sound", connector_id="local_ffmpeg", capability="add_sound",
            engine_id="ffmpeg", **{field: value},
        )
    assert [error["loc"] for error in caught.value.errors()] == [(field,)]


def test_add_sound_publishes_one_clip_and_one_sound(settings) -> None:
    connector = LocalFfmpegConnector(settings=settings, ffmpeg="ffmpeg")
    capability = next(item for item in connector.spec.capabilities if item.id == "add_sound")
    assert [(slot.role, slot.required, slot.max_count) for slot in capability.input_slots] == [
        (JobInputRole.SOURCE_VIDEO, True, 1),
        (JobInputRole.AUDIO, True, 1),
    ]
