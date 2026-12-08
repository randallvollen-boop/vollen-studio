"""The composition: the sentences the studio writes for a set of picks.

The rules come from the build contract: the picks are read in the order
Character, Pose, Outfit, Location; a picture reference becomes "image 1",
"image 2" and so on; the starter text comes first; and the strip takes the
generated sentences back out again without touching the operator's own
words.
"""

from __future__ import annotations

import pytest

from studio_mac.compose import (
    QuickCreateAsset,
    QuickCreatePromptStarter,
    QuickCreateSelection,
    compose,
    ingredient_parts,
    slug,
    starters,
    strip_quick_sentences,
)


def asset(
    asset_id: str,
    kind: str,
    *,
    materialization: str = "image",
    fragment: str = "",
) -> QuickCreateAsset:
    return QuickCreateAsset(
        id=asset_id,
        source_id="test",
        kind=kind,
        name=asset_id,
        origin=f"test:{asset_id}",
        materialization=materialization,
        modes=["picture"],
        prompt_fragment=fragment,
    )


@pytest.fixture
def assets() -> dict[str, QuickCreateAsset]:
    return {
        "starter": asset(
            "starter", "starter", materialization="none",
            fragment="A quiet portrait in window light.",
        ),
        "character": asset("character", "character"),
        "character2": asset("character2", "character"),
        "pose": asset("pose", "pose", fragment="Standing in profile."),
        "outfit": asset("outfit", "outfit"),
        "location": asset("location", "location"),
    }


def test_the_starter_text_comes_first(assets) -> None:
    selection = QuickCreateSelection(mode="picture", starter="starter")
    assert compose(selection, assets) == "A quiet portrait in window light."


def test_the_picks_are_read_character_pose_outfit(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        outfit="outfit",
    )
    assert compose(selection, assets) == (
        "A quiet portrait in window light. "
        "Use the person in image 1 as the subject. Keep their face, hairstyle, skin tone and body shape exactly the same. "
        "Change only the body position to match the pose in image 2. Do not take the face, hair, clothing or background from image 2. "
        "Standing in profile. "
        "Use the clothing shown in image 3."
    )


def test_the_picture_numbers_count_only_the_pictures(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture", character="character", outfit="outfit"
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject. "
        "Use the clothing shown in image 2."
    )
    assert strip_quick_sentences(compose(selection, assets), selection, assets) == ""


def test_a_pick_without_a_picture_only_brings_its_own_words() -> None:
    only_words = asset("character", "character", materialization="none",
                       fragment="A red bicycle.")
    selection = QuickCreateSelection(mode="picture", character="character")
    assert compose(selection, {"character": only_words}) == "A red bicycle."


def test_a_picture_in_video_mode_is_named_by_its_slot(assets) -> None:
    selection = QuickCreateSelection(
        mode="video", character="character", outfit="outfit"
    )
    assert "image 1" not in compose(selection, assets)
    assert "<Picture 1>" in compose(selection, assets)


def test_the_ingredient_parts_are_the_same_list_the_strip_removes(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        outfit="outfit",
    )
    parts = ingredient_parts(selection, assets)
    assert parts == [
        "Use the person in image 1 as the subject. Keep their face, hairstyle, skin tone and body shape exactly the same.",
        "Change only the body position to match the pose in image 2. Do not take the face, hair, clothing or background from image 2.",
        "Standing in profile.",
        "Use the clothing shown in image 3.",
    ]


def test_the_location_is_one_of_the_ingredient_parts(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture", character="character", location="location"
    )
    parts = ingredient_parts(selection, assets)
    assert parts == [
        "Use the person in image 1 as the subject.",
        "Use the setting in image 2 as the location and background.",
    ]


def test_the_strip_takes_the_generated_run_back_out(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        outfit="outfit",
    )
    composed = compose(selection, assets)
    assert strip_quick_sentences(composed, selection, assets) == (
        "A quiet portrait in window light."
    )


def test_the_strip_leaves_a_prompt_the_operator_finished_alone(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        outfit="outfit",
    )
    prompt = compose(selection, assets) + " Keep the final sentence."
    assert strip_quick_sentences(prompt, selection, assets) == prompt


def test_the_strip_removes_the_last_whole_run_only(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        outfit="outfit",
    )
    block = compose(selection.model_copy(update={"starter": None}), assets)
    prompt = f"{block} User text. {block}"
    assert strip_quick_sentences(prompt, selection, assets) == (
        f"{block} User text."
    )


def test_the_strip_removes_a_run_that_was_edited_apart(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture", character="character", outfit="outfit"
    )
    prompt = "A quiet portrait. Use the clothing shown in image 2."
    assert strip_quick_sentences(prompt, selection, assets) == "A quiet portrait."


def test_the_strip_of_a_prompt_without_picks_is_the_prompt(assets) -> None:
    selection = QuickCreateSelection(mode="picture", starter="starter")
    prompt = "A quiet portrait in window light."
    assert strip_quick_sentences(prompt, selection, assets) == prompt


def test_a_name_becomes_a_slug() -> None:
    assert slug("Blue Coat, Long") == "blue-coat-long"


def test_the_starters_are_built_from_the_operator_s_rows() -> None:
    built = starters(
        "presets",
        [{"name": "Window light", "mode": "picture", "prompt": "A quiet portrait."}],
    )
    assert len(built) == 1
    starter = built[0]
    assert isinstance(starter, QuickCreatePromptStarter)
    assert starter.kind == "starter"
    assert starter.prompt_fragment == "A quiet portrait."
    assert starter.id == "presets:starter:picture-window-light"


def test_a_gallery_source_picture_is_image_1(assets) -> None:
    # The source picture is sent first, so the picks start at image 2.
    selection = QuickCreateSelection(
        mode="picture", character="character", outfit="outfit", source_picture=True
    )
    assert compose(selection, assets) == (
        "Use the person in image 2 as the subject. "
        "Use the clothing shown in image 3."
    )


# --------------------------------------------------------------------------
# the place
# --------------------------------------------------------------------------


def test_the_location_is_read_after_the_outfit(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        outfit="outfit",
        location="location",
    )
    assert compose(selection, assets) == (
        "A quiet portrait in window light. "
        "Use the person in image 1 as the subject. Keep their face, hairstyle, skin tone and body shape exactly the same. "
        "Change only the body position to match the pose in image 2. Do not take the face, hair, clothing or background from image 2. "
        "Standing in profile. "
        "Use the clothing shown in image 3. "
        "Use the setting in image 4 as the location and background."
    )


def test_a_location_on_its_own_writes_one_sentence(assets) -> None:
    selection = QuickCreateSelection(mode="picture", location="location")
    assert compose(selection, assets) == (
        "Use the setting in image 1 as the location and background."
    )


def test_a_location_after_a_source_picture_is_image_2(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture", location="location", source_picture=True
    )
    assert compose(selection, assets) == (
        "Use the setting in image 2 as the location and background."
    )


def test_a_location_in_video_mode_is_named_by_its_slot(assets) -> None:
    selection = QuickCreateSelection(mode="video", location="location")
    assert compose(selection, assets) == (
        "Use the setting in <Picture 1> as the location and background."
    )


def test_the_strip_takes_the_location_sentence_back_out(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture", starter="starter", location="location"
    )
    composed = compose(selection, assets)
    assert strip_quick_sentences(composed, selection, assets) == (
        "A quiet portrait in window light."
    )


def test_a_location_without_a_picture_only_brings_its_own_words() -> None:
    only_words = asset("location", "location", materialization="none",
                       fragment="A narrow street at dusk.")
    selection = QuickCreateSelection(mode="picture", location="location")
    assert compose(selection, {"location": only_words}) == "A narrow street at dusk."


# --------------------------------------------------------------------------
# the expression
# --------------------------------------------------------------------------


def test_the_expression_comes_after_the_character_and_before_the_pose(assets) -> None:
    """The face is the character's: the pose picture lends the body only."""

    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        expression="a warm, natural smile showing a little of the teeth",
    )
    assert compose(selection, assets) == (
        "A quiet portrait in window light. "
        "Use the person in image 1 as the subject. Keep their face, hairstyle, skin tone and body shape exactly the same. "
        "Their expression is a warm, natural smile showing a little of the teeth. "
        "Change only the body position to match the pose in image 2. Do not take the face, hair, clothing or background from image 2. "
        "Standing in profile."
    )


def test_the_expression_comes_after_the_plain_character_wording(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        character="character",
        expression="a calm, neutral expression with relaxed features",
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject. "
        "Their expression is a calm, neutral expression with relaxed features."
    )


def test_an_expression_without_a_character_writes_nothing(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        outfit="outfit",
        expression="a calm, neutral expression with relaxed features",
    )
    assert compose(selection, assets) == (
        "A quiet portrait in window light. Use the clothing shown in image 1."
    )


def test_a_character_without_a_picture_gets_no_expression() -> None:
    only_words = asset("character", "character", materialization="none",
                       fragment="A red bicycle.")
    selection = QuickCreateSelection(
        mode="picture", character="character", expression="a calm, neutral expression"
    )
    assert compose(selection, {"character": only_words}) == "A red bicycle."


def test_an_expression_in_video_mode_writes_nothing(assets) -> None:
    selection = QuickCreateSelection(
        mode="video",
        character="character",
        expression="a calm, neutral expression with relaxed features",
    )
    assert "Their expression is" not in compose(selection, assets)


def test_the_expression_keeps_one_full_stop(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture", character="character", expression="a warm, natural smile."
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject. "
        "Their expression is a warm, natural smile."
    )


def test_the_strip_takes_the_expression_sentence_back_out(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        pose="pose",
        expression="a warm, natural smile showing a little of the teeth",
    )
    composed = compose(selection, assets)
    assert strip_quick_sentences(composed, selection, assets) == (
        "A quiet portrait in window light."
    )


def test_the_expression_is_one_of_the_ingredient_parts(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        character="character",
        expression="a warm, natural smile",
    )
    assert ingredient_parts(selection, assets) == [
        "Use the person in image 1 as the subject.",
        "Their expression is a warm, natural smile.",
    ]


# --------------------------------------------------------------------------
# the words of a pose
# --------------------------------------------------------------------------


def test_a_word_pose_with_a_character_says_they(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        character="character",
        word_pose="walking toward the camera mid-stride, arms swinging naturally",
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject. "
        "They are walking toward the camera mid-stride, arms swinging naturally."
    )


def test_a_word_pose_without_a_character_says_a_person(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        word_pose="standing upright, weight on one leg, arms relaxed at the sides",
    )
    assert compose(selection, assets) == (
        "A person standing upright, weight on one leg, arms relaxed at the sides."
    )


def test_the_word_pose_comes_after_the_expression(assets) -> None:
    """The words of a pose come where the pose picture's sentence comes."""

    selection = QuickCreateSelection(
        mode="picture",
        character="character",
        expression="a warm, natural smile showing a little of the teeth",
        word_pose="sitting on a chair, back straight, hands resting on the thighs",
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject. "
        "Their expression is a warm, natural smile showing a little of the teeth. "
        "They are sitting on a chair, back straight, hands resting on the thighs."
    )


def test_a_word_pose_and_a_pose_picture_are_refused() -> None:
    """Two poses are one pose too many: the selection says so."""

    with pytest.raises(ValueError):
        QuickCreateSelection(
            mode="picture", pose="pose", word_pose="standing upright"
        )


def test_a_word_pose_carries_no_picture(assets) -> None:
    """The words of a pose are no picture: the numbers do not move."""

    selection = QuickCreateSelection(
        mode="picture",
        character="character",
        outfit="outfit",
        word_pose="running toward the camera, mid-stride, arms pumping",
    )
    prompt = compose(selection, assets)
    assert "image 1" in prompt
    assert "image 2" in prompt
    assert "image 3" not in prompt


def test_a_word_pose_in_video_mode_writes_nothing(assets) -> None:
    selection = QuickCreateSelection(
        mode="video",
        character="character",
        word_pose="lying on the side, head propped on one hand",
    )
    prompt = compose(selection, assets)
    assert "They are" not in prompt
    assert "A person" not in prompt


def test_the_word_pose_keeps_one_full_stop(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture", character="character", word_pose="kneeling on one knee."
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject. "
        "They are kneeling on one knee."
    )


def test_a_character_without_a_picture_still_speaks_of_them() -> None:
    """A character that brings no picture is still the character.

    The sentence speaks of them because a character is picked, not
    because a picture of one came with it.
    """

    only_words = asset("character", "character", materialization="none",
                       fragment="A red bicycle.")
    selection = QuickCreateSelection(
        mode="picture", character="character", word_pose="standing arms crossed"
    )
    assert compose(selection, {"character": only_words}) == (
        "A red bicycle. They are standing arms crossed."
    )


def test_a_character_whose_words_are_missing_still_speaks_of_them() -> None:
    """The descriptor of the character may be missing for a moment.

    The sentence still speaks of them: the character is picked, and that
    is what the sentence is about.
    """

    selection = QuickCreateSelection(
        mode="picture", character="character", word_pose="standing arms crossed"
    )
    assert compose(selection, {}) == "They are standing arms crossed."


def test_a_word_pose_without_a_character_speaks_of_the_subject() -> None:
    """No character, no "they": the sentence speaks of the subject."""

    selection = QuickCreateSelection(
        mode="picture", word_pose="standing arms crossed"
    )
    assert compose(selection, {}) == "A person standing arms crossed."


def test_the_strip_takes_the_word_pose_sentence_back_out(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        character="character",
        word_pose="leaning one shoulder against a wall, arms loosely crossed",
    )
    composed = compose(selection, assets)
    assert strip_quick_sentences(composed, selection, assets) == (
        "A quiet portrait in window light."
    )


def test_the_word_pose_is_one_of_the_ingredient_parts(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        character="character",
        word_pose="sitting cross-legged on the floor, hands resting on the knees",
    )
    assert ingredient_parts(selection, assets) == [
        "Use the person in image 1 as the subject.",
        "They are sitting cross-legged on the floor, hands resting on the knees.",
    ]


# --------------------------------------------------------------------------
# two characters
# --------------------------------------------------------------------------


def test_one_character_says_what_it_has_always_said(assets) -> None:
    """One person in the picture is "the subject", as it always was."""

    selection = QuickCreateSelection(mode="picture", character="character")
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject."
    )


def test_two_characters_are_the_first_subject_and_the_second(assets) -> None:
    """Two people in the picture are told apart by their number."""

    selection = QuickCreateSelection(
        mode="picture",
        characters=[{"id": "character"}, {"id": "character2"}],
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the first subject. "
        "Use the person in image 2 as the second subject."
    )


def test_three_characters_use_ordinals(assets) -> None:
    """A third person is named without changing the two-person wording."""

    assets["character3"] = asset("character3", "character")
    selection = QuickCreateSelection(
        mode="picture",
        characters=[
            {"id": "character"}, {"id": "character2"}, {"id": "character3"},
        ],
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the first subject. "
        "Use the person in image 2 as the second subject. "
        "Use the person in image 3 as the third subject."
    )


def test_four_characters_use_ordinals(assets) -> None:
    """The ordinal wording carries on for every supported character."""

    assets["character3"] = asset("character3", "character")
    assets["character4"] = asset("character4", "character")
    selection = QuickCreateSelection(
        mode="picture",
        characters=[
            {"id": "character"}, {"id": "character2"},
            {"id": "character3"}, {"id": "character4"},
        ],
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the first subject. "
        "Use the person in image 2 as the second subject. "
        "Use the person in image 3 as the third subject. "
        "Use the person in image 4 as the fourth subject."
    )


def test_each_character_wears_an_expression_of_its_own(assets) -> None:
    """The expression of a character follows the character it belongs to."""

    selection = QuickCreateSelection(
        mode="picture",
        characters=[
            {"id": "character", "expression": "a warm, natural smile"},
            {"id": "character2", "expression": "a serious, composed expression"},
        ],
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the first subject. "
        "The first subject's expression is a warm, natural smile. "
        "Use the person in image 2 as the second subject. "
        "The second subject's expression is a serious, composed expression."
    )


def test_the_pose_is_the_pose_of_the_first_subject(assets) -> None:
    """A pose picture is the pose of the first subject only."""

    selection = QuickCreateSelection(
        mode="picture",
        characters=[{"id": "character"}, {"id": "character2"}],
        pose="pose",
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the first subject. "
        "Keep the first subject's face, hairstyle, skin tone and body shape exactly the same. "
        "Use the person in image 2 as the second subject. "
        "Keep the second subject's face, hairstyle, skin tone and body shape exactly the same. "
        "Pose the first subject as in image 3. "
        "Do not take the face, hair, clothing or background from image 3. "
        "Standing in profile."
    )


def test_the_two_characters_come_before_the_other_picks(assets) -> None:
    """The people are the first pictures of the request."""

    selection = QuickCreateSelection(
        mode="picture",
        characters=[{"id": "character"}, {"id": "character2"}],
        pose="pose",
        outfit="outfit",
        location="location",
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the first subject. "
        "Keep the first subject's face, hairstyle, skin tone and body shape exactly the same. "
        "Use the person in image 2 as the second subject. "
        "Keep the second subject's face, hairstyle, skin tone and body shape exactly the same. "
        "Pose the first subject as in image 3. "
        "Do not take the face, hair, clothing or background from image 3. "
        "Standing in profile. "
        "Use the clothing shown in image 4. "
        "Use the setting in image 5 as the location and background."
    )


def test_the_single_character_of_before_is_still_read(assets) -> None:
    """A selection that names a character and no list becomes a list of one."""

    selection = QuickCreateSelection(
        mode="picture", character="character", expression="a warm, natural smile"
    )
    assert len(selection.characters) == 1
    assert selection.characters[0].id == "character"
    assert selection.characters[0].expression == "a warm, natural smile"
    assert compose(selection, assets) == (
        "Use the person in image 1 as the subject. "
        "Their expression is a warm, natural smile."
    )


def test_the_strip_takes_the_two_characters_back_out(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        starter="starter",
        characters=[
            {"id": "character", "expression": "a warm, natural smile"},
            {"id": "character2"},
        ],
        pose="pose",
    )
    composed = compose(selection, assets)
    assert strip_quick_sentences(composed, selection, assets) == (
        "A quiet portrait in window light."
    )


def test_a_word_pose_with_two_characters_is_the_pose_of_the_first(assets) -> None:
    selection = QuickCreateSelection(
        mode="picture",
        characters=[{"id": "character"}, {"id": "character2"}],
        word_pose="walking toward the camera mid-stride",
    )
    assert compose(selection, assets) == (
        "Use the person in image 1 as the first subject. "
        "Use the person in image 2 as the second subject. "
        "The first subject is walking toward the camera mid-stride."
    )
