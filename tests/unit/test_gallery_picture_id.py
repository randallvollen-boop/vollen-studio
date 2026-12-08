"""The name of a picture of the gallery is read in one place.

A picture of the gallery is named by the job that made it and by the
picture inside that job. Every place that reads such a name reads it
through the one parser, so that they all agree on what a name says.
"""

from __future__ import annotations

import inspect

import pytest

from studio_mac.models import parse_gallery_picture_id


def test_the_parser_takes_any_value_and_gives_a_pair_or_nothing() -> None:
    signature = inspect.signature(parse_gallery_picture_id)
    assert list(signature.parameters) == ["value"]
    assert signature.parameters["value"].annotation == "object"
    assert signature.return_annotation == "tuple[str, str] | None"


@pytest.mark.parametrize("value,job_id,artifact_id", [
    ("gallery:job-1:img_0", "job-1", "img_0"),
    ("gallery:a:b", "a", "b"),
    ("gallery:a:b ", "a", "b "),
])
def test_a_gallery_name_says_the_job_and_the_picture(
    value: str, job_id: str, artifact_id: str
) -> None:
    assert parse_gallery_picture_id(value) == (job_id, artifact_id)


@pytest.mark.parametrize("value", [
    None,
    1,
    True,
    b"gallery:a:b",
    ["gallery:a:b"],
    "",
    "gallery",
    "gallery:",
    "gallery:job",
    "gallery:job:",
    "gallery::artifact",
    "gallery:a:b:c",
    " gallery:a:b",
    "Gallery:a:b",
    "xgallery:a:b",
])
def test_a_name_that_is_not_a_gallery_picture_names_no_picture(value: object) -> None:
    assert parse_gallery_picture_id(value) is None
