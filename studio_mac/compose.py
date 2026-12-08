"""The Quick composition: the sentences the studio writes for a set of picks.

Serializable domain and deterministic prompt policy; no application I/O.

A composition is one starter text plus the sentences the picks earn:
the person, the pose, the clothing and the place. A character may carry
one more sentence: the expression the operator chose for it. A pose may
be words instead of a picture: the words carry it, and the sentence
comes where the pose picture's sentence would have been. The same
list of sentences is read twice - once to build the prompt and once to
take them back out again - so a saved prompt never travels with the
identity of a person, a pose, a clothing or a place.

Changes from the source, and why:

* only the models and the functions the composition needs came with it. The
  draft, the receipt, the submission body, the size ladder and the video
  helpers stay behind with the product they belong to;
* the strip removes the generated block only when the block is the END of the
  prompt. A prompt the operator finished themselves (words typed after the
  generated text) is left exactly as it is - see ``strip_quick_sentences``;
* a picture may carry as many people as its selected engine has room for.
  The characters are an ordered list, and
  the single character of before is still read: the selection says which
  way it was said, and the sentences are the same either way.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from studio_mac.limits import ABSOLUTE_MAX_CHARACTERS

Mode = Literal["picture", "video"]
Kind = Literal["character", "persona", "pose", "depth_pose", "outfit", "portrait",
               "gallery_image", "reference_video", "reference_pack", "starter",
               "location"]
KINDS = tuple(Kind.__args__)

#: The absolute ceiling. The chosen engine's reference budget limits a job.
MAX_CHARACTERS = ABSOLUTE_MAX_CHARACTERS


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QuickCreateAsset(Record):
    id: str
    source_id: str
    kind: Kind
    name: str
    preview: dict[str, str] = Field(default_factory=lambda: {"type": "none"})
    origin: str
    attribution: dict[str, str] = Field(default_factory=dict)
    materialization: Literal["none", "image", "video", "character", "pack"] = "none"
    modes: list[Mode] = Field(default_factory=lambda: ["picture", "video"])
    prompt_fragment: str = ""
    tags: list[str] = Field(default_factory=list)
    # The staging catalog's category for a library file ("" when none).
    category: str = ""
    character_id: str | None = None
    reference_cost: int = 0


class QuickCreatePromptStarter(QuickCreateAsset):
    kind: Literal["starter"] = "starter"
    #: The Quick slot the preset holds: 1, 2 or 3, or None when it holds
    #: none. Picture and Video each have their own 1-3. A starter that is
    #: not a preset (an approved copy) has no slot.
    rank: int | None = None


class QuickCreateLora(Record):
    """One LoRA of an edited chain (the same bounds the generate body takes)."""

    name: str = Field(min_length=1, max_length=300)
    strength: float = Field(default=0.8, ge=0.0, le=2.0)


class QuickCreateCharacter(Record):
    """One character of the picture: the person, and the face they wear.

    The expression is the WORDS of it, not an id (the operator may change
    the words in their own list). ``None`` (the default) writes no
    expression sentence for this character.
    """

    id: str
    expression: str | None = Field(default=None, max_length=200)


class QuickCreateSelection(Record):
    mode: Mode = "picture"
    starter: str | None = None
    character: str | None = None
    persona: str | None = None
    pose: str | None = None
    reference_video: str | None = None
    outfit: str | None = None
    location: str | None = None
    engine: str | None = None
    aspect: Literal["1:1", "4:5", "16:9", "9:16"] = "4:5"
    size: Literal["small", "medium", "large"] = "small"
    duration_seconds: int = Field(default=3, ge=1, le=14, strict=True)
    #: The EDITED LoRA chain. Optional by omission: ``None`` (the default)
    #: leaves the selected preset's chain alone; a list (even an empty one)
    #: REPLACES it, in the summary and in the prepared body.
    loras: list[QuickCreateLora] | None = Field(default=None, max_length=4)
    #: The expression the operator chose for the character: the WORDS of it,
    #: not an id (the operator may change the words in their own list).
    #: ``None`` (the default) writes no expression sentence.
    expression: str | None = Field(default=None, max_length=200)
    #: The characters of the picture, in the order they were picked: the
    #: person and the expression they wear. The single ``character`` and
    #: ``expression`` above are the way it was said before, and they are
    #: still read: a selection that names a character and no list becomes
    #: a list of one.
    characters: list[QuickCreateCharacter] = Field(
        default_factory=list, max_length=MAX_CHARACTERS
    )
    #: The words of the pose the operator chose: the WORDS of it, not an
    #: id (the operator may change the words in their own list). It is a
    #: pose in words, so it is no picture: it carries no reference and it
    #: counts for nothing in the picture limit. ``None`` (the default)
    #: writes no pose sentence.
    word_pose: str | None = Field(default=None, max_length=200)
    #: The seed for this render (operator 2026-11-18); ``None`` is a new
    #: random seed each run. Only Generate sends it: compose ignores it.
    seed: int | None = Field(default=None, ge=0, le=0xFFFF_FFFF, strict=True)
    #: An edit that starts from a Gallery picture sends that picture first,
    #: so the picks are numbered from image 2.
    source_picture: bool = False

    @model_validator(mode="before")
    @classmethod
    def _read_the_characters(cls, data: Any) -> Any:
        """The characters of the picture, in one list.

        The list is the way a screen says it now. The single character of
        before is still read: a selection that names one character and no
        list becomes a list of one, and the sentences do not change.
        """

        if isinstance(data, BaseModel):
            data = data.model_dump()
        if not isinstance(data, dict):
            return data
        listed = data.get("characters")
        if isinstance(listed, list) and listed:
            return data
        character = data.get("character")
        if not character:
            return data
        wanted: dict[str, Any] = {"id": str(character)}
        expression = data.get("expression")
        if expression:
            wanted["expression"] = str(expression)
        wanted_data = dict(data)
        wanted_data["characters"] = [wanted]
        return wanted_data

    @model_validator(mode="after")
    def compatible(self) -> "QuickCreateSelection":
        if (self.mode == "picture" and self.reference_video) or (self.mode == "video" and self.pose):
            raise ValueError("Selection contains an ingredient from the other mode")
        if self.persona and not (self.character or self.characters):
            raise ValueError("A persona requires a character")
        if self.word_pose and self.pose:
            # A pose in words and a pose picture are two poses: the
            # operator may have one of them, never both.
            raise ValueError("Selection contains a word pose and a pose picture")
        return self


def slug(name: str) -> str:
    """Lower-case slug of a name: every run outside a-z0-9 becomes one dash."""

    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")


def starters(source_id: str, rows: list[dict] | None) -> list[QuickCreatePromptStarter]:
    """Build the starter assets from configured rows (name / mode / prompt).

    The rows come from the operator's setting; the shipped defaults live in
    starters.default.json. This module stays pure: it never reads the
    setting itself.
    """

    out: list[QuickCreatePromptStarter] = []
    for row in rows or []:
        name = str(row.get("name") or "").strip()
        mode = row.get("mode")
        key = str(row.get("slug") or slug(name))
        out.append(QuickCreatePromptStarter(
            id=f"{source_id}:starter:{mode}-{key}",
            source_id=source_id, name=name, origin=f"starter:{mode}-{key}",
            modes=[mode], prompt_fragment=str(row.get("prompt") or "")))
    return out


def expression_sentence(
    character: QuickCreateCharacter, two_people: bool = False, number: int = 1
) -> str:
    """The sentence for the expression the operator chose, or an empty string.

    The phrase carries the words; the sentence carries them into the
    prompt. A phrase that ends in a full stop loses it: the sentence has
    one of its own.

    One person in the picture speaks of themselves ("Their expression is
    ..."), as it always did. Multiple people need their own ordinal
    subject names.
    """

    phrase = str(character.expression or "").strip()
    if phrase.endswith("."):
        phrase = phrase[:-1].strip()
    if not phrase:
        return ""
    if two_people:
        order = subject_order(number, two_people)
        return f"The {order} subject's expression is {phrase}."
    return f"Their expression is {phrase}."


def word_pose_sentence(
    selection: QuickCreateSelection, two_people: bool | None = None
) -> str:
    """The sentence for the pose the operator described in words.

    The words carry the pose; the sentence carries them into the prompt,
    where the pose picture's sentence would have been. With a character
    picked the sentence speaks of them ("They are ..."); without one it
    speaks of the subject ("A person ..."). What the character brings is
    not asked: a character whose picture is missing or whose words are
    all it has is still the character of the picture, and the sentence
    speaks of them. Two people in the picture speak of the first one
    ("The first subject is ..."): a pose is the pose of one person. A
    video has no pose sentence: the pose of a clip is its own.
    """

    if selection.mode == "video":
        return ""
    phrase = str(selection.word_pose or "").strip()
    if phrase.endswith("."):
        phrase = phrase[:-1].strip()
    if not phrase:
        return ""
    if two_people is None:
        two_people = two_people_of(selection)
    if two_people:
        return f"The first subject is {phrase}."
    if selection.characters:
        return f"They are {phrase}."
    return f"A person {phrase}."


def people_of(
    selection: QuickCreateSelection, assets: dict[str, QuickCreateAsset]
) -> list[QuickCreateCharacter]:
    """The characters of the picture that bring a picture of their own.

    They are the people of the picture, and they are the first pictures
    of the request: image 1 is the first of them, image 2 the second.
    A character that is picked but brings no picture of its own is not a
    person of the picture: it only brings its own words.
    """

    found: list[QuickCreateCharacter] = []
    for character in selection.characters:
        asset = assets.get(character.id)
        if asset is None or asset.materialization == "none":
            continue
        found.append(character)
    return found


def two_people_of(
    selection: QuickCreateSelection, assets: dict[str, QuickCreateAsset] | None = None
) -> bool:
    """Whether the picture carries two people.

    With the assets of the picture the people are the characters that
    bring a picture of their own. Without them - the words of a pose ask
    the question on their own - a character that is picked is enough.
    """

    if assets is None:
        return len(selection.characters) >= 2
    return len(people_of(selection, assets)) >= 2


def subject_order(number: int, two_people: bool) -> str:
    """Which person of a multi-person picture a number is."""

    ordinals = ("first", "second", "third", "fourth", "fifth")
    return ordinals[number - 1] if 1 <= number <= len(ordinals) else str(number)


def subject_words(number: int, two_people: bool) -> str:
    """What the subject of the picture is called.

    One person in the picture is "the subject", as it always was. Multiple
    people are named by ordinal, then by number after the fifth.
    """

    if not two_people:
        return "the subject"
    order = subject_order(number, two_people)
    return "subject " + order if order.isdigit() else "the " + order + " subject"


def ingredient_parts(
    selection: QuickCreateSelection, assets: dict[str, QuickCreateAsset]
) -> list[str]:
    """The sentences Quick itself writes for the current PICKS (not the starter).

    ``compose`` joins these after the starter's text, and
    ``strip_quick_sentences`` removes exactly these: one list, two readers.

    The people come first: a character is image 1, a second character is
    image 2, and the pose, the outfit and the location follow them.
    """

    parts: list[str] = []
    picture = 1 if selection.source_picture and selection.mode != "video" else 0
    people = people_of(selection, assets)
    two_people = len(people) >= 2
    # A character and a pose picture together: the face stays the
    # character's, and the pose picture lends only the body position. A
    # pose in words is not a pose picture: it locks nothing.
    pose_asset = assets.get(selection.pose)
    locked = (
        pose_asset is not None
        and pose_asset.materialization != "none"
        and bool(people)
        and selection.mode != "video"
        and not selection.word_pose
    )
    for number, character in enumerate(people, start=1):
        asset = assets.get(character.id)
        picture += 1
        ref = f"<Picture {picture}>" if selection.mode == "video" else f"image {picture}"
        subject = subject_words(number, two_people)
        if locked and two_people:
            # Two people: the sentence names the one it is about, so that
            # the two faces are not mixed up.
            parts.append(
                f"Use the person in {ref} as {subject}. Keep the "
                f"{subject_order(number, two_people)} subject's face, hairstyle, "
                "skin tone and body shape exactly the same."
            )
        elif locked:
            parts.append(f"Use the person in {ref} as {subject}. Keep their face, "
                         "hairstyle, skin tone and body shape exactly the same.")
        else:
            parts.append(f"Use the person in {ref} as {subject}.")
        if selection.mode != "video":
            # The expression sits with the character, and before the
            # pose: the pose picture lends the body, never the face.
            sentence = expression_sentence(character, two_people, number)
            if sentence:
                parts.append(sentence)
        if asset is not None and asset.prompt_fragment:
            parts.append(asset.prompt_fragment)
    # A character that brings no picture of its own still brings its words.
    for character in selection.characters:
        if any(character is person for person in people):
            continue
        asset = assets.get(character.id)
        if asset is not None and asset.prompt_fragment:
            parts.append(asset.prompt_fragment)
    # The pose: the words of a pose take the place of the pose picture,
    # and they come where the picture's sentence comes.
    sentence = word_pose_sentence(selection, two_people)
    if sentence:
        parts.append(sentence)
    if pose_asset is not None:
        if pose_asset.materialization != "none":
            picture += 1
            ref = f"<Picture {picture}>" if selection.mode == "video" else f"image {picture}"
            if two_people:
                # The pose is the pose of the first subject: the second one
                # keeps the face, the clothes and the place they came with.
                parts.append(f"Pose the first subject as in {ref}.")
                if locked:
                    parts.append(f"Do not take the face, hair, clothing or background from {ref}.")
            elif locked:
                parts.append(f"Change only the body position to match the pose in {ref}. "
                             f"Do not take the face, hair, clothing or background from {ref}.")
            else:
                parts.append(f"Use {ref} as a visual guide for the pose.")
        if pose_asset.prompt_fragment:
            parts.append(pose_asset.prompt_fragment)
    for key, template in (
        ("outfit", "Use the clothing shown in {ref}."),
        ("location", "Use the setting in {ref} as the location and background."),
    ):
        asset = assets.get(getattr(selection, key))
        if not asset:
            continue
        if asset.materialization != "none":
            picture += 1
            ref = f"<Picture {picture}>" if selection.mode == "video" else f"image {picture}"
            parts.append(template.format(ref=ref))
        if asset.prompt_fragment:
            parts.append(asset.prompt_fragment)
    persona = assets.get(selection.persona)
    if persona:
        parts.append(persona.prompt_fragment or "Preserve the selected persona's appearance in the subject reference.")
    video = assets.get(selection.reference_video)
    if video:
        parts.append("Use the movement in <Video 1> as a guide." if video.kind == "reference_video"
                     else "Use the selected reference pack as visual guidance.")
        if video.prompt_fragment:
            parts.append(video.prompt_fragment)
    return parts


def compose(
    selection: QuickCreateSelection, assets: dict[str, QuickCreateAsset]
) -> str:
    """The prompt for the current picks: the starter text, then the picks."""

    starter = assets.get(selection.starter)
    # Without a starter the prompt simply starts empty: the operator's
    # ingredients (or their own words) are the whole prompt.
    parts = [starter.prompt_fragment if starter else ""] + ingredient_parts(selection, assets)
    return " ".join(p.strip() for p in parts if p.strip())


def _cut(out: str, index: int, length: int) -> str:
    before, after = out[:index], out[index + length:]
    # The join added one space around the block; take one with it.
    if before.endswith(" ") and (after.startswith(" ") or not after):
        before = before[:-1]
    elif not before and after.startswith(" "):
        after = after[1:]
    return before + after


def strip_quick_sentences(
    prompt: str, selection: QuickCreateSelection, assets: dict[str, QuickCreateAsset]
) -> str:
    """The prompt MINUS the sentences Quick added for the current picks.

    Used to save a starter: the identity, pose, outfit and place travel with
    the PICKS, never with the saved prompt. The expression travels with the
    character in the same way. ``compose`` appends the
    ingredient parts AFTER the starter text, as one run, so that run is what
    comes off again - and only when it is the LAST thing in the prompt.

    A prompt the operator finished themselves - words of their own after the
    generated text - is handed back untouched: the generated sentences are
    part of what they wrote, and taking them out would change their words.
    When the run was edited apart, the parts are removed from the END in
    reverse order, only while each one is the trailing segment.

    An earlier text identical to a fragment (the starter's own words, say)
    always stays.
    """

    parts = [p.strip() for p in ingredient_parts(selection, assets) if p.strip()]
    if not parts:
        return prompt.strip()
    out = prompt
    block = " ".join(parts)
    index = out.rfind(block)
    if index >= 0 and index + len(block) == len(out.rstrip()):
        # The whole generated run is the end of the prompt: it comes off.
        return _cut(out, index, len(block)).strip()
    out = out.rstrip()
    for part in reversed(parts):
        if not out.endswith(part):
            break
        out = _cut(out, len(out) - len(part), len(part)).rstrip()
    return out.strip()
