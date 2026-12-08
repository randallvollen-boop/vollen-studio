"""The starter recipes: ten short chains of two or three cards, and five
faceless chains of seven cards, that a fresh Mac begins with. They are
seeded once, they name the service and the engine of this Mac, and a recipe
of the operator is never written over.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from studio_mac.app import _seed_starter_recipes_once, create_app
from studio_mac.db import connect, migrate
from studio_mac.models import RecipeCreate, RecipeCard, validate_recipe
from studio_mac.repositories import RecipesRepository
from studio_mac.starter_recipes import (
    FACELESS_CHAINS,
    FACELESS_LOOK_PHRASES,
    STARTER_RECIPES,
    starter_cards,
    starter_names,
)

#: The names of the ten short starters.
SHORT_NAMES = (
    "Product ad",
    "Social post",
    "Food with steam",
    "Logo reveal",
    "Album cover",
    "Storyboard",
    "Character sheet",
    "Room tour",
    "Fashion look",
    "Travel reel",
)

#: The names of the five faceless starters: one for each niche.
FACELESS_NAMES = (
    "Faceless: history mystery",
    "Faceless: nature facts",
    "Faceless: space",
    "Faceless: money tips",
    "Faceless: motivation",
)

#: The names of all the starters.
STARTER_NAMES = SHORT_NAMES + FACELESS_NAMES

#: The style list the faceless chains take their looks from.
STYLES_FILE = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "styles.js"

#: The service and the engine of the picture cards of a Mac that draws
#: its pictures at home: the engine of the default profile.
HOME_PICTURE_SERVICE = ("local_comfy", "turbo")
#: The engine of a picture made from another picture, and the engine of
#: a clip.
HOME_EDIT_SERVICE = ("local_comfy", "edit")
HOME_CLIP_SERVICE = ("local_comfy", "h3")


def cards_of(recipe) -> list[RecipeCard]:
    """The cards of one starter, as a Mac that draws at home seeds them."""

    engines = {
        "t2i": HOME_PICTURE_SERVICE,
        "edit": HOME_EDIT_SERVICE,
        "i2v": HOME_CLIP_SERVICE,
        "t2v": HOME_CLIP_SERVICE,
    }
    return [
        RecipeCard.model_validate(card) for card in starter_cards(recipe, engines)
    ]


def test_the_starter_recipes_are_fifteen_named_chains() -> None:
    """There are fifteen of them, and every one is a chain of cards."""

    assert len(STARTER_RECIPES) == 15
    assert starter_names() == STARTER_NAMES
    for starter in STARTER_RECIPES:
        cards = starter["cards"]
        if str(starter["name"]).startswith("Faceless: "):
            # A faceless chain has three scenes and a join: seven cards,
            # and never more than the twenty a recipe may hold.
            assert len(cards) == 7, starter["name"]
            assert len(cards) <= 20, starter["name"]
        else:
            assert 2 <= len(cards) <= 3, starter["name"]
        # The names are plain: they are the names of the starters.
        assert not str(starter["name"]).startswith("Example:")


def test_every_starter_validates_as_a_recipe_create() -> None:
    """Every starter is a recipe the store would take."""

    for starter in STARTER_RECIPES:
        payload = RecipeCreate.model_validate(starter)
        assert payload.name == starter["name"]
        assert len(payload.cards) == len(starter["cards"])


def test_the_cards_of_a_starter_are_a_run_that_can_be_made() -> None:
    """The cards of every starter hold together, in order."""

    for starter in STARTER_RECIPES:
        cards = cards_of(starter)
        validate_recipe(cards, complete=True)


def test_the_card_ids_of_a_starter_are_its_own() -> None:
    """A card is named once in its own recipe, and points back in time."""

    for starter in STARTER_RECIPES:
        ids = [str(card["card_id"]) for card in starter["cards"]]
        assert len(ids) == len(set(ids)), starter["name"]
        seen: set[str] = set()
        for card in starter["cards"]:
            for item in card["inputs"]:
                source = item.get("from_card")
                if source is not None:
                    assert source in seen, (starter["name"], source)
            seen.add(str(card["card_id"]))


def test_a_clip_starts_from_the_picture_before_it() -> None:
    """A clip takes its first frame from a picture of the same chain."""

    for starter in STARTER_RECIPES:
        pictures = {
            str(card["card_id"])
            for card in starter["cards"]
            if card["type"] == "picture"
        }
        for card in starter["cards"]:
            if card["type"] != "clip":
                continue
            if str(card["request"].get("capability")) != "i2v":
                continue
            frames = [
                item
                for item in card["inputs"]
                if item.get("role") == "start_frame"
            ]
            assert len(frames) == 1, starter["name"]
            assert frames[0].get("from_card") in pictures, starter["name"]


def test_the_reel_is_cut_from_two_clips_and_joined() -> None:
    """The one film of the starters ends in a join of the two clips."""

    reel = next(
        starter for starter in STARTER_RECIPES if starter["name"] == "Travel reel"
    )
    clips = [card for card in reel["cards"] if card["type"] == "clip"]
    joins = [card for card in reel["cards"] if card["type"] == "join"]
    assert len(clips) == 2
    assert len(joins) == 1
    join = joins[0]
    sources = [item.get("from_card") for item in join["inputs"]]
    assert sources == [str(card["card_id"]) for card in clips]
    assert all(item.get("role") == "source_video" for item in join["inputs"])
    # A join is made on this Mac and names no service of its own.
    assert join["request"] == {}


def test_the_words_of_a_picture_are_written_for_krea() -> None:
    """A picture says its subject, its setting, its light and its camera."""

    for starter in STARTER_RECIPES:
        for card in starter["cards"]:
            if card["type"] != "picture":
                continue
            words = str(card["request"]["prompt"])
            assert words.endswith("."), starter["name"]
            # Short sentences: a picture is described, not written up.
            assert len([part for part in words.split(". ") if part]) >= 3, starter["name"]
            assert "light" in words.lower(), starter["name"]


def test_the_words_of_a_clip_are_written_for_h3() -> None:
    """A clip has one take, one camera move and one line of sound."""

    for starter in STARTER_RECIPES:
        for card in starter["cards"]:
            if card["type"] != "clip":
                continue
            words = str(card["request"]["prompt"])
            assert words.startswith("One take.") or words.startswith(
                "Vertical short, one take."
            ), starter["name"]
            assert "camera" in words.lower(), starter["name"]
            assert "\nSound:" in words, starter["name"]
            assert words.rstrip().endswith("."), starter["name"]


def test_the_words_name_no_model_of_another_maker() -> None:
    """The words are ours: they do not name a model of another maker."""

    for starter in STARTER_RECIPES:
        for card in starter["cards"]:
            words = str(card["request"].get("prompt", "")).lower()
            for other in (
                "kling",
                "veo",
                "sora",
                "midjourney",
                "flux",
                "qwen",
                "seedance",
                "grok",
                "gemini",
            ):
                assert other not in words, (starter["name"], other)


def test_a_fresh_mac_holds_the_starters(client: TestClient) -> None:
    """The starters are in the recipe list of a Mac that has just started."""

    items = client.get("/api/recipes").json()["items"]
    assert {item["name"] for item in items} == set(STARTER_NAMES)
    assert len(items) == 15


def test_a_seeded_starter_names_the_service_and_the_engine_of_this_mac(
    client: TestClient,
) -> None:
    """Every card names the service and the engine that would make it."""

    for item in client.get("/api/recipes").json()["items"]:
        recipe = client.get(f"/api/recipes/{item['recipe_id']}").json()
        for card in recipe["cards"]:
            request = card["request"]
            if card["type"] == "join":
                # A join is made on this Mac.
                assert request == {}
                continue
            if card["type"] == "sound":
                # The voice of a faceless chain is made by the voice of
                # this Mac.
                assert request["connector_id"] == "local_voice", card["card_id"]
                assert request["engine_id"], card["card_id"]
                continue
            if card["type"] == "add_sound":
                # The voice is put into the clip on this Mac.
                assert request["connector_id"] == "local_ffmpeg", card["card_id"]
                assert request["engine_id"], card["card_id"]
                continue
            assert request["connector_id"] == "local_comfy", card["card_id"]
            assert request["engine_id"], card["card_id"]
            assert request["capability"] in ("t2i", "edit", "i2v", "t2v")


def test_the_starters_are_seeded_once(settings) -> None:
    """The second start of the Mac does not write them again."""

    conn = connect(settings)
    try:
        migrate(conn)
        recipes = RecipesRepository(conn)
        _seed_starter_recipes_once(settings, recipes, None)
        first = len(recipes.list())
        assert first == 15
        _seed_starter_recipes_once(settings, recipes, None)
        assert len(recipes.list()) == first
        assert (settings.data_root / "runtime" / "starter-recipes-seeded").is_file()
    finally:
        conn.close()


def test_a_second_start_of_the_mac_adds_nothing(settings) -> None:
    """The Mac that starts on the same folder finds the starters already there."""

    with TestClient(create_app(settings=settings, connectors=[])) as first:
        before = len(first.get("/api/recipes").json()["items"])
    with TestClient(create_app(settings=settings, connectors=[])) as second:
        after = len(second.get("/api/recipes").json()["items"])
    assert before == 15
    assert after == before


def test_a_recipe_of_the_operator_with_the_same_name_is_not_written_over(
    settings,
) -> None:
    """The name of the operator is not taken from them."""

    conn = connect(settings)
    try:
        migrate(conn)
        recipes = RecipesRepository(conn)
        operator = recipes.create(
            name="Product ad",
            cards=[
                {
                    "card_id": "card-1",
                    "type": "picture",
                    "title": "My own picture",
                    "request": {"prompt": "the operator's own words"},
                    "inputs": [],
                }
            ],
        )
    finally:
        conn.close()

    with TestClient(create_app(settings=settings, connectors=[])) as mac:
        listed = mac.get("/api/recipes").json()["items"]
        kept = mac.get(f"/api/recipes/{operator.recipe_id}").json()

    names = [item["name"] for item in listed]
    assert names.count("Product ad") == 1
    # The other fourteen are still seeded: only the name that is taken is
    # left alone.
    assert len(listed) == 15
    assert set(names) == set(STARTER_NAMES)
    assert kept["cards"][0]["title"] == "My own picture"
    assert kept["cards"][0]["request"] == {"prompt": "the operator's own words"}

    conn = connect(settings)
    try:
        migrate(conn)
        record = RecipesRepository(conn).get(operator.recipe_id)
        assert record is not None
        # The recipe of the operator is the one that was there before.
        assert record.document["cards"] == operator.document["cards"]
    finally:
        conn.close()


# -- the faceless chains -----------------------------------------------------


def faceless_starts() -> list[dict]:
    """The faceless chains of the starter list."""

    return [
        starter
        for starter in STARTER_RECIPES
        if str(starter["name"]).startswith("Faceless: ")
    ]


def look_of(name: str) -> str:
    """The look a faceless chain is in."""

    for chain in FACELESS_CHAINS:
        if str(chain["name"]) == name:
            return str(chain["look"])
    raise AssertionError(name)


def styles_text() -> str:
    """The text of the shared style list."""

    return STYLES_FILE.read_text(encoding="utf-8")


def styles_looks() -> tuple[str, ...]:
    """The looks of styles.js, as the file writes them."""

    block = styles_text().split("STYLE_LOOKS", 1)[1]
    return tuple(re.findall(r"'([^']+)'", block.split("]", 1)[0]))


def styles_phrase(look: str) -> str:
    """What styles.js says a look looks like."""

    block = styles_text().split("STYLE_LOOK_PHRASES", 1)[1]
    found = re.search(
        r"'" + re.escape(look) + r"':\s*((?:'[^']*'\s*\+?\s*)+)", block
    )
    assert found is not None, look
    return "".join(re.findall(r"'([^']*)'", found.group(1)))


def test_the_faceless_recipes_are_five_named_chains() -> None:
    """There is one faceless chain for each niche, and each is made of the
    same parts."""

    faceless = faceless_starts()
    assert [str(starter["name"]) for starter in faceless] == list(FACELESS_NAMES)
    for starter in faceless:
        kinds = [card["type"] for card in starter["cards"]]
        assert kinds == [
            "picture",
            "clip",
            "picture",
            "clip",
            "picture",
            "clip",
            "join",
        ], starter["name"]
        # A recipe holds twenty cards at most.
        assert len(starter["cards"]) <= 20, starter["name"]


def test_a_faceless_recipe_validates_as_a_recipe_create() -> None:
    """Every faceless chain is a recipe the store would take."""

    for starter in faceless_starts():
        payload = RecipeCreate.model_validate(starter)
        assert payload.name == starter["name"]
        assert len(payload.cards) == len(starter["cards"])


def test_the_cards_of_a_faceless_recipe_are_a_run_that_can_be_made() -> None:
    """The cards of every faceless chain hold together, in order."""

    for starter in faceless_starts():
        cards = cards_of(starter)
        validate_recipe(cards, complete=True)


def test_every_scene_of_a_faceless_chain_is_a_picture_and_a_clip() -> None:
    """Each scene is a picture, and the clip after it is made from it."""

    for starter in faceless_starts():
        cards = starter["cards"]
        for index in (0, 2, 4):
            picture = cards[index]
            clip = cards[index + 1]
            assert picture["type"] == "picture", starter["name"]
            assert clip["type"] == "clip", starter["name"]
            frames = [
                item
                for item in clip["inputs"]
                if item.get("role") == "start_frame"
            ]
            assert len(frames) == 1, starter["name"]
            assert frames[0].get("from_card") == picture["card_id"], starter["name"]


def test_the_voice_of_a_faceless_chain_is_in_its_clips() -> None:
    """The voice of a chain is spoken by the clip, not by a card of its own.

    The voice of this Mac can only take a voice out of a recording, so a
    faceless chain has no sound card: the clip of the scene says the line
    of the narrator, in the words of H3.
    """

    for starter in faceless_starts():
        for card in starter["cards"]:
            request = card["request"]
            # No card of a faceless chain asks the voice of this Mac, and
            # none of them is a sound or a mix of one.
            assert request.get("connector_id") != "local_voice", starter["name"]
            assert card["type"] not in ("sound", "add_sound"), starter["name"]
        clips = [card for card in starter["cards"] if card["type"] == "clip"]
        assert len(clips) == 3, starter["name"]
        for clip in clips:
            words = str(clip["request"]["prompt"])
            assert "narrator's voice says:" in words, starter["name"]
            # The quiet sound of the place stays under the voice.
            assert "under the voice" in words, starter["name"]
            spoken = re.findall(r'"([^"]*)"', words)
            assert len(spoken) == 1, starter["name"]
            line = spoken[0]
            # One or two sentences, about eight seconds of speech.
            assert 1 <= len(line.split(".")) - 1 <= 2, starter["name"]
            assert len(line.split()) >= 8, starter["name"]
            assert line.endswith("."), starter["name"]


def test_a_faceless_chain_ends_with_a_join_of_its_clips() -> None:
    """The last card of every faceless chain is a join of its clips."""

    for starter in faceless_starts():
        cards = starter["cards"]
        join = cards[-1]
        assert join["type"] == "join", starter["name"]
        clips = [card["card_id"] for card in cards if card["type"] == "clip"]
        assert len(clips) == 3, starter["name"]
        # The join takes the three clips, in the order of the scenes.
        sources = [item.get("from_card") for item in join["inputs"]]
        assert sources == clips, starter["name"]
        assert all(item.get("role") == "source_video" for item in join["inputs"])
        # The join is made on this Mac and names no service of its own.
        assert join["request"] == {}, starter["name"]


def test_a_faceless_chain_names_a_look_of_the_styles() -> None:
    """Every faceless chain is in a look that styles.js knows, and its
    pictures carry the words of that look."""

    looks = styles_looks()
    for starter in faceless_starts():
        look = look_of(str(starter["name"]))
        assert look in looks, starter["name"]
        phrase = styles_phrase(look)
        assert phrase.strip(), starter["name"]
        # The recipe and the styles say the same words about the look.
        assert FACELESS_LOOK_PHRASES[look] == phrase, starter["name"]
        for card in starter["cards"]:
            if card["type"] != "picture":
                continue
            assert phrase in str(card["request"]["prompt"]), starter["name"]


def test_a_seeded_faceless_chain_keeps_its_voice_and_its_join(
    client: TestClient,
) -> None:
    """The faceless chains are seeded with their voice and their join."""

    items = client.get("/api/recipes").json()["items"]
    faceless = [
        item for item in items if str(item["name"]).startswith("Faceless: ")
    ]
    assert len(faceless) == 5
    assert {str(item["name"]) for item in faceless} == set(FACELESS_NAMES)
    for item in faceless:
        recipe = client.get(f"/api/recipes/{item['recipe_id']}").json()
        cards = recipe["cards"]
        assert cards[-1]["type"] == "join", item["name"]
        # The voice of the film is in the clips, and no card of the chain
        # asks the voice of this Mac for it.
        clips = [card for card in cards if card["type"] == "clip"]
        assert len(clips) == 3, item["name"]
        for clip in clips:
            assert '"' in str(clip["request"]["prompt"]), item["name"]
        assert all(
            card["request"].get("connector_id") != "local_voice"
            for card in cards
        ), item["name"]
        # The join takes the three clips, in the order of the scenes.
        sources = [source.get("from_card") for source in cards[-1]["inputs"]]
        assert sources == [str(clip["card_id"]) for clip in clips], item["name"]
