"""The prompts this Mac ships with for the work of the cards and the
poses: they are seeded once, and a prompt of the operator is never
written over.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from studio_mac.app import _seed_card_pose_examples_once, _seed_old_studio_examples_once
from studio_mac.db import connect, migrate
import json
import pytest

from studio_mac.examples import (
    CARD_POSE_EXAMPLE_PROMPTS,
    OLD_STUDIO_FILE,
    old_studio_examples,
)
from studio_mac.repositories import PresetsRepository


def _skip_without_old_studio() -> None:
    """The starters of the old studio are not in every build.

    The public export does not ship the file, so the tests that read it
    have nothing to read there.
    """

    if not OLD_STUDIO_FILE.is_file():
        pytest.skip("the old-studio starters are not in this build")


#: The two prompts, with the words they carry.
REFERENCE_SHEET_PROMPT = (
    "Make a reference sheet of the person in image 1 in the poses of the "
    "mannequins in image 2: the same layout, the same number of figures, "
    "each figure in the pose of the mannequin in the same place. Keep the "
    "face, hair, skin tone, body shape and clothing of image 1 in every "
    "figure. A plain light-grey studio background, even soft light, full "
    "body, the same scale for every figure."
)

MANNEQUIN_SHEET_PROMPT = (
    "Turn every figure in image 1 into a smooth, plain light-grey "
    "mannequin in exactly the same pose and place: no face details, no "
    "hair, no clothes. Keep the layout, the number of figures and their "
    "scale. A plain light background, even soft light."
)


def test_the_two_prompts_of_the_cards_and_the_poses_are_shipped() -> None:
    assert [entry["name"] for entry in CARD_POSE_EXAMPLE_PROMPTS] == [
        "Reference sheet from mannequins",
        "Mannequin reference sheet",
    ]
    assert CARD_POSE_EXAMPLE_PROMPTS[0]["prompt"] == REFERENCE_SHEET_PROMPT
    assert CARD_POSE_EXAMPLE_PROMPTS[1]["prompt"] == MANNEQUIN_SHEET_PROMPT


def test_a_fresh_install_holds_the_two_prompts(client: TestClient) -> None:
    items = client.get("/api/presets").json()["items"]
    names = [item["name"] for item in items]
    assert "Reference sheet from mannequins" in names
    assert "Mannequin reference sheet" in names
    prompts = {item["name"]: item["prompt"] for item in items}
    assert prompts["Reference sheet from mannequins"] == REFERENCE_SHEET_PROMPT
    assert prompts["Mannequin reference sheet"] == MANNEQUIN_SHEET_PROMPT


def test_the_prompts_are_seeded_once(settings) -> None:
    """The second start of the Mac does not write them again."""

    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        _seed_card_pose_examples_once(settings, presets)
        first = len(presets.list())
        _seed_card_pose_examples_once(settings, presets)
        assert len(presets.list()) == first
    finally:
        conn.close()


def test_a_prompt_of_the_operator_with_the_same_name_is_not_written_over(
    settings,
) -> None:
    """The name of the operator is not taken from them."""

    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        presets.create(
            name="Reference sheet from mannequins", prompt="my own words"
        )
        _seed_card_pose_examples_once(settings, presets)
        items = {item.name: item.prompt for item in presets.list()}
        assert items["Reference sheet from mannequins"] == "my own words"
        # The other one is still seeded: only the name that is taken is
        # left alone.
        assert items["Mannequin reference sheet"] == MANNEQUIN_SHEET_PROMPT
    finally:
        conn.close()


def test_the_starters_of_the_old_studio_are_read_word_for_word() -> None:
    """The file is the truth about them: it is read, never retyped."""

    _skip_without_old_studio()
    raw = json.loads(OLD_STUDIO_FILE.read_text(encoding="utf-8"))
    loaded = list(old_studio_examples())
    assert len(raw) == len(loaded) == 16
    entries = {entry["name"]: entry for entry in loaded}
    raw_entries = {entry["name"]: entry for entry in raw}

    assert entries["Editorial portrait"]["kind"] == "picture"
    assert entries["Editorial portrait"]["prompt"] == raw_entries["Editorial portrait"]["prompt"]
    assert entries["Editorial portrait"]["modes"] == []
    assert entries["Confident walk"]["kind"] == "video"
    assert entries["Confident walk"]["modes"] == ["t2v", "i2v", "refs"]
    assert entries["Copy motion + outfit"]["modes"] == ["replace", "motion_ref"]


def test_the_starters_of_the_old_studio_are_in_the_library(client: TestClient) -> None:
    """They are seeded into the prompts, and they say where they came from."""

    _skip_without_old_studio()
    items = client.get("/api/presets").json()["items"]
    by_name = {item["name"]: item for item in items}
    entries = {entry["name"]: entry for entry in old_studio_examples()}

    assert len([item for item in items if item.get("note") == "Old studio"]) == 16
    assert by_name["Editorial portrait"]["prompt"] == entries["Editorial portrait"]["prompt"]
    assert by_name["Editorial portrait"]["note"] == "Old studio"
    assert by_name["Confident walk"]["note"] == "Old studio"


def test_the_starters_of_the_old_studio_are_seeded_once(settings) -> None:
    """The second start of the Mac does not write them again."""

    _skip_without_old_studio()
    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        _seed_old_studio_examples_once(settings, presets)
        first = len(presets.list())
        _seed_old_studio_examples_once(settings, presets)
        assert len(presets.list()) == first
    finally:
        conn.close()


def test_old_studio_video_prompts_seed_as_video(settings) -> None:
    """Seeded clips carry their kind, and an old seed is repaired in place."""

    _skip_without_old_studio()
    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        operator = presets.create(
            name="Slow turn", prompt="the operator's own still prompt"
        )
        _seed_old_studio_examples_once(settings, presets)
        by_name = {item.name: item for item in presets.list()}
        original = by_name["Confident walk"]
        assert original.kind == "video"
        assert by_name["Slow turn"] == operator

        conn.execute(
            "UPDATE presets SET kind = 'picture' WHERE preset_id = ?",
            (original.preset_id,),
        )
        _seed_old_studio_examples_once(settings, presets)
        repaired = presets.get(original.preset_id)
        assert repaired is not None
        assert repaired.kind == "video"
        assert repaired.name == original.name
        assert repaired.prompt == original.prompt

        _seed_old_studio_examples_once(settings, presets)
        again = presets.get(original.preset_id)
        assert again == repaired
    finally:
        conn.close()


def test_the_catalogue_of_the_starters_says_what_each_one_makes(
    client: TestClient,
) -> None:
    """The screen asks for the catalogue: it knows the kind and the modes."""

    _skip_without_old_studio()
    items = client.get("/api/starters").json()["items"]
    by_name = {item["name"]: item for item in items}
    entries = {entry["name"]: entry for entry in old_studio_examples()}

    assert by_name["Editorial portrait"]["kind"] == "picture"
    assert by_name["Editorial portrait"]["modes"] == []
    assert by_name["Editorial portrait"]["prompt"] == entries["Editorial portrait"]["prompt"]
    assert by_name["Confident walk"]["kind"] == "video"
    assert by_name["Confident walk"]["modes"] == ["t2v", "i2v", "refs"]
    # A starter that names no mode is a prompt of the library only.
    quiet = [item for item in items if item["name"].startswith("H3 Example 1")]
    assert quiet and quiet[0]["modes"] == []
    assert quiet[0]["kind"] == "video"


def test_the_starters_of_the_old_studio_are_empty_without_the_file(
    tmp_path, monkeypatch,
) -> None:
    """A build that does not ship the file holds no starters, and says no more."""

    monkeypatch.setattr(
        "studio_mac.examples.OLD_STUDIO_FILE",
        tmp_path / "examples_old_studio.json",
    )
    assert old_studio_examples() == ()
