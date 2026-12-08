"""The Shorts shelf of the prompt library: eight prompts for a vertical
short. They are seeded once, they say that they make a clip, and a prompt
of the operator is never written over.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from studio_mac.app import _seed_shorts_prompts_once, create_app
from studio_mac.db import connect, migrate
from studio_mac.examples import SHORTS_NOTE, SHORTS_PROMPTS
from studio_mac.repositories import PresetsRepository

#: The names of the eight prompts of the shelf.
SHORTS_NAMES = (
    "Quiet money habits",
    "What the first year taught me",
    "Five ways to plan a party",
    "How the Colosseum worked",
    "A warm film look in one move",
    "Two tricks for better drawings",
    "Light on a mosaic and a window",
    "Choosing a tattoo artist",
)


def test_the_shelf_ships_eight_prompts_that_make_a_clip() -> None:
    """The eight are there, and every one of them makes a clip."""

    assert len(SHORTS_PROMPTS) == 8
    assert tuple(str(entry["name"]) for entry in SHORTS_PROMPTS) == SHORTS_NAMES
    for entry in SHORTS_PROMPTS:
        assert entry["kind"] == "video"
        assert str(entry["prompt"]).strip()
        # The names are plain: they are the names of the shelf.
        assert not str(entry["name"]).startswith("Example:")


def test_every_prompt_names_the_hook_the_camera_the_light_and_the_sound() -> None:
    """A prompt of the shelf says all four, in words."""

    for entry in SHORTS_PROMPTS:
        words = str(entry["prompt"])
        assert "first second" in words, entry["name"]
        assert "Vertical" in words, entry["name"]
        assert "camera" in words, entry["name"]
        assert "light" in words, entry["name"]
        assert "Sound:" in words, entry["name"]


def test_a_fresh_mac_holds_the_shelf_with_its_note(client: TestClient) -> None:
    """The shelf is in the library, and every prompt says it makes a clip."""

    items = client.get("/api/presets").json()["items"]
    shorts = [item for item in items if item.get("note") == SHORTS_NOTE]
    assert len(shorts) == 8
    assert {item["name"] for item in shorts} == set(SHORTS_NAMES)
    for item in shorts:
        assert item["kind"] == "video"
    words = {str(entry["name"]): str(entry["prompt"]) for entry in SHORTS_PROMPTS}
    for item in shorts:
        assert item["prompt"] == words[item["name"]]


def test_the_shelf_is_seeded_once(settings) -> None:
    """The second start of the Mac does not write them again."""

    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        _seed_shorts_prompts_once(settings, presets)
        first = len(presets.list())
        _seed_shorts_prompts_once(settings, presets)
        assert len(presets.list()) == first
        assert (settings.data_root / "runtime" / "shorts-prompts-seeded").is_file()
    finally:
        conn.close()


def test_a_second_start_of_the_mac_adds_nothing(settings) -> None:
    """The Mac that starts on the same folder finds the shelf already there."""

    with TestClient(create_app(settings=settings, connectors=[])) as first:
        before = len(first.get("/api/presets").json()["items"])
    with TestClient(create_app(settings=settings, connectors=[])) as second:
        after = len(second.get("/api/presets").json()["items"])
    assert before == after


def test_a_prompt_of_the_operator_with_the_same_name_is_not_written_over(
    settings,
) -> None:
    """The name of the operator is not taken from them."""

    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        operator = presets.create(
            name="Quiet money habits", prompt="the operator's own words"
        )
        _seed_shorts_prompts_once(settings, presets)
        items = {item.name: item for item in presets.list()}
        assert items["Quiet money habits"] == operator
        assert items["Quiet money habits"].prompt == "the operator's own words"
        # The other seven are still seeded: only the name that is taken is
        # left alone.
        assert len(items) == 8
        assert items["Choosing a tattoo artist"].kind == "video"
        assert items["Choosing a tattoo artist"].note == SHORTS_NOTE
    finally:
        conn.close()


def test_a_library_the_operator_emptied_stays_empty(settings) -> None:
    """A library that was emptied on purpose is not filled again."""

    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        _seed_shorts_prompts_once(settings, presets)
        assert len(presets.list()) == 8
        for item in presets.list():
            presets.delete(item.preset_id)
        assert presets.list() == []

        _seed_shorts_prompts_once(settings, presets)
        assert presets.list() == []
    finally:
        conn.close()


def test_the_shelf_seeds_as_video_and_repairs_a_kind_that_was_lost(settings) -> None:
    """A seeded clip keeps its kind, and a kind that was changed is said
    again."""

    conn = connect(settings)
    try:
        migrate(conn)
        presets = PresetsRepository(conn)
        _seed_shorts_prompts_once(settings, presets)
        by_name = {item.name: item for item in presets.list()}
        original = by_name["Choosing a tattoo artist"]
        assert original.kind == "video"
        assert original.note == SHORTS_NOTE

        conn.execute(
            "UPDATE presets SET kind = 'picture' WHERE preset_id = ?",
            (original.preset_id,),
        )
        _seed_shorts_prompts_once(settings, presets)
        repaired = presets.get(original.preset_id)
        assert repaired is not None
        assert repaired.kind == "video"
        assert repaired.name == original.name
        assert repaired.prompt == original.prompt
    finally:
        conn.close()
