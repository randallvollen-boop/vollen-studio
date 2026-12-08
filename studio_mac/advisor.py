"""The Advisor: a prompt helper that runs on a cloud model.

The Advisor is the one lane of the studio where the words of a prompt
leave the Mac. The operator agrees to it (every time, or once per
session), and only the words go out: the picture never leaves this Mac,
and the key never leaves the process.

The cloud model is the one the operator picks in Settings. Four are on
offer - MiniMax M3, Grok, OpenAI and Venice - and each one is asked in
the dialect it speaks, over a checked and pinned connection.

The Advisor sees a request at one of three levels, and the operator says
which one:

* ``structure`` - the words of the prompt, the shape of the picture, the
  engine, and what each picture number is. No names, no style, no
  choices and no pictures.
* ``details`` - the structure, and the names the Mac holds, the style
  and the extra words of the operator. Still no pictures.
* ``pictures`` - the details, and small copies of the pictures the
  request carries.

The Mac enforces the level: a client that sends more than the level
allows has the extra taken away before the request is made. The names
always come from the Mac's own records, never from the client.

Three things live here and never change:

* the shape of the answer the model is given (the system prompt);
* the way a provider is called: its own dialect, a checked and pinned
  connection, one retry on a 5xx or a timeout;
* the way the answer is read: strict JSON, parsed defensively, and the
  whole answer becomes the suggestion when the JSON does not come.

The words of the instruction may be changed by the operator in Settings.
The Mac keeps the shape of the answer, the privacy level, the edit and
the shape rules and the word limit for itself.

Nothing here logs the prompt or the answer. The log line carries the
model, the level, the time it took, the lengths and the number of
pictures, nothing else.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

import httpx

from studio_mac.advisor_rules import (
    FLUX_MODEL_RULES,
    KREA_MODEL_RULES,
    MODEL_RULES,
)
from studio_mac.custom_chat import ACCOUNT as CUSTOM_ACCOUNT
from studio_mac.custom_chat import CustomChat
from studio_mac.custom_chat import PROVIDER_ID as CUSTOM_PROVIDER_ID
from studio_mac.custom_chat import at_home, chat_url
from studio_mac.describe import image_block, response_text
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.families import DEFAULT_FAMILY, families, family_of
from studio_mac.logging_setup import get_logger
from studio_mac.safe_http import UnsafeTarget, pinned_send

LOGGER = get_logger("studio_mac.advisor")

#: The dialect MiniMax and the description service speak.
STYLE_ANTHROPIC = "anthropic"

#: The dialect Grok, OpenAI and Venice speak.
STYLE_OPENAI = "openai"
#: OpenAI's Responses API: the only way its GPT-6 models take actions.
STYLE_RESPONSES = "responses"
RESPONSES_ENDPOINT = "https://api.openai.com/v1/responses"


@dataclass(frozen=True, slots=True)
class ProviderModel:
    """One curated vision model offered by a provider."""

    id: str
    label: str


@dataclass(frozen=True, slots=True)
class Provider:
    """One place the words of a prompt may go.

    The table is small on purpose. Every provider speaks one of two
    dialects, and the key of each one comes from the one environment
    variable that holds the key of that service - the same key the
    picture service of that provider uses.

    The service is the one that holds that key: it is where the models
    of this provider are chosen, next to the models the service makes
    pictures and clips with.
    """

    id: str
    endpoint: str
    key_env: str
    style: str
    label: str
    short: str
    models: tuple[ProviderModel, ...]
    service: str = ""
    max_tokens_field: str = "max_tokens"
    #: A reasoning effort sent with every call, when the provider thinks
    #: hard by default (Muse Spark does). Empty sends none.
    reasoning_effort: str = ""
    #: Whether this provider works without a key. The custom service does:
    #: it may be a program on this Mac that asks for nothing.
    key_optional: bool = False
    #: Only the Agent may use it (the Advisor and Describe never do).
    agent_only: bool = False

    @property
    def default_model(self) -> str:
        """The model an old or empty preference falls back to."""

        return self.models[0].id


#: The cloud providers the Advisor may use, in the order they are shown.
PROVIDERS: dict[str, Provider] = {
    "minimax": Provider(
        id="minimax",
        endpoint="https://api.minimax.io/anthropic/v1/messages",
        key_env="MINIMAX_API_KEY",
        style=STYLE_ANTHROPIC,
        label="MiniMax M3 (cloud)",
        short="MiniMax M3",
        models=(
            ProviderModel("MiniMax-M3", "M3"),
            # Listed by the key's own /v1/models; tool calls checked.
            ProviderModel("MiniMax-M3.1-Flash", "M3.1 Flash"),
        ),
        service="minimax_image",
    ),
    "xai": Provider(
        id="xai",
        endpoint="https://api.x.ai/v1/chat/completions",
        key_env="XAI_API_KEY",
        style=STYLE_OPENAI,
        label="Grok (xAI)",
        short="Grok",
        models=(
            ProviderModel("grok-4.20-0309-non-reasoning", "Grok 4.20 fast"),
            ProviderModel("grok-4.7", "Grok 4.7"),
            ProviderModel("grok-4.5", "Grok 4.5"),
        ),
        service="xai_grok",
    ),
    "openai": Provider(
        id="openai",
        endpoint="https://api.openai.com/v1/chat/completions",
        key_env="OPENAI_API_KEY",
        style=STYLE_OPENAI,
        label="OpenAI",
        short="OpenAI",
        models=(
            ProviderModel("gpt-5.4-mini", "GPT-5.4 mini"),
            ProviderModel("gpt-5.4-nano", "GPT-5.4 nano"),
            ProviderModel("gpt-5-mini", "GPT-5 mini"),
            # The bigger ones, for the Agent.
            ProviderModel("gpt-5.5", "GPT-5.5"),
            ProviderModel("gpt-5.4", "GPT-5.4"),
            # GPT-6 takes actions only on the Responses API (see
            # tool_provider): the Agent speaks it for these.
            ProviderModel("gpt-6.2-sol", "GPT-6.2 Sol"),
            ProviderModel("gpt-6.1-sol", "GPT-6.1 Sol"),
        ),
        service="openai",
        max_tokens_field="max_completion_tokens",
    ),
    "venice": Provider(
        id="venice",
        endpoint="https://api.venice.ai/api/v1/chat/completions",
        key_env="VENICE_API_KEY",
        style=STYLE_OPENAI,
        label="Venice",
        short="Venice",
        models=(
            ProviderModel("venice-uncensored-1-2", "Venice Uncensored"),
            ProviderModel("qwen-3-8-flash", "Qwen 3.8 Flash"),
            ProviderModel("gemini-3-8-flash", "Gemini 3.8 Flash"),
            ProviderModel("grok-4-7", "Grok 4.7 (Venice)"),
        ),
        service="venice",
    ),
    "meta": Provider(
        id="meta",
        endpoint="https://api.meta.ai/v1/chat/completions",
        key_env="MODEL_API_KEY",
        style=STYLE_OPENAI,
        label="Muse (Meta)",
        short="Muse",
        models=(
            ProviderModel("muse-ember-1.0", "Muse Ember"),
            ProviderModel("muse-spark-1.3", "Muse Spark 1.3"),
            # Listed by the key's /v1/models; tool calls checked.
            ProviderModel("muse-wonder-1.0", "Muse Wonder"),
        ),
        service="meta_muse",
        max_tokens_field="max_completion_tokens",
        reasoning_effort="low",
    ),
    # The custom service: any service that speaks the OpenAI chat format.
    # Its address and its models are the ones the operator gave, so this
    # entry holds the shape of it and nothing else.
    "custom": Provider(
        id=CUSTOM_PROVIDER_ID,
        endpoint="",
        key_env=CUSTOM_ACCOUNT,
        style=STYLE_OPENAI,
        label="Custom",
        short="Custom",
        models=(),
        service="",
        key_optional=True,
    ),
}

#: The provider a Mac without a setting uses.
DEFAULT_PROVIDER = "minimax"

#: The providers that may drive the Agent panel: those whose dialect
#: carries actions (tool calls) and whose use was proven.
AGENT_PROVIDER_IDS: tuple[str, ...] = ("xai", "openai", "minimax", "meta", "custom")

#: Where the words go when MiniMax is the provider. The same place the
#: cloud description service talks to, in the same dialect.
ENDPOINT = PROVIDERS["minimax"].endpoint

#: The one environment variable the MiniMax key may come from.
API_KEY_ENV = PROVIDERS["minimax"].key_env


#: How long one call may take.
TIMEOUT_S = 45.0

#: The most the model may answer.
MAX_TOKENS = 1200

#: The most notes the answer may carry.
MAX_NOTES = 4

#: The most a note may say.
MAX_NOTE_CHARS = 240

#: The levels of what the Advisor sees, from the least to the most.
LEVELS = ("structure", "details", "pictures")

#: The level a Mac without a setting uses: the lowest one.
DEFAULT_LEVEL = "structure"

#: The word each role carries in the context block.
ROLE_WORDS = {
    "source": "person",
    "character": "person",
    "pose": "pose",
    "outfit": "outfit",
    "location": "location",
    # An extra picture has no role of its own: it is a picture.
    "reference": "picture",
}

#: What each capability means, in words the model understands.
CAPABILITY_WORDS = {
    "t2i": "draws a picture from nothing",
    "edit": "changes an existing picture",
    "t2v": "makes a video from words",
    "i2v": "animates a picture into a video",
    "first_last": "makes a video between first and last pictures",
    "refs": "makes a video using reference pictures",
    "v2v": "edits an existing video",
    "audio": "makes sound from words",
}

#: The picture's long side on the way to the model.
PICTURE_LONG_SIDE = 768

#: The quality of a picture on the way to the model.
PICTURE_QUALITY = 80

#: The most the pictures of one request may weigh together.
MAX_IMAGE_BYTES = 2500000


# --------------------------------------------------------------------------
# the instruction
# --------------------------------------------------------------------------

#: The shape of the answer. The Mac reads the answer back, so this part is
#: fixed: the operator may change the words the model follows, never the
#: shape of the answer the Mac expects.
ANSWER_FORMAT = (
    "You are the Advisor of a picture studio that runs on one Mac. You write "
    "image prompts for the picture engine chosen by the operator.\n\n"
    "Answer with one JSON object and nothing else:\n"
    '{"suggestion": "the improved prompt", "notes": ["one short line", '
    '"another short line"]}'
)

#: The answer has the same machine-readable shape for clips, but names the
#: video engine rather than a picture model.
VIDEO_ANSWER_FORMAT = (
    "You are the Advisor of a media studio that runs on one Mac. You write "
    "short video prompts for the studio's video engine.\n\n"
    "Answer with one JSON object and nothing else:\n"
    '{"suggestion": "the improved prompt", "notes": ["one short line", '
    '"another short line"]}'
)

#: The rules every answer follows. This part may be edited by the operator;
#: the text below is the one this Mac ships with.
DEFAULT_RULES = (
    "Rules:\n"
    "- Keep the subject, the people and the intent of the operator's own "
    "words. You improve the prompt, you never change the idea behind it.\n"
    "- Write in concrete visual words: light, lens, camera, distance, "
    "composition, materials, colour, texture, weather, time of day.\n"
    "- Do not name an artist, a brand or a celebrity the operator did not "
    "name.\n"
    "- Clothing comes only from an outfit picture or from the operator's own "
    "words. When no outfit picture is attached, do not describe, add, layer "
    "or change any clothing beyond what the operator wrote, and do not "
    "describe the clothes seen in the other pictures.\n"
    "- Stay within the word limit you are given.\n"
    "- The result must be tasteful, safe and of editorial quality. Never "
    "refuse and never lecture: if a request cannot be made as it stands, "
    "write the nearest good prompt instead and say so in a note.\n"
    "- The notes are one short line each, saying what you changed. Between "
    "one and four of them. One note may be a best-practice tip for this "
    "model or these pictures that the operator can act on (for example a "
    "better pose picture or a clearer face picture)."
)

#: How the model on this Mac (Qwen-Image 2.1, 8 fast steps) is best prompted.
#: The texts of the other models live in ``advisor_rules`` and in the spec
#: of the family that owns them.

#: What each kind of answer is for.
MODE_RULES = {
    "picture": (
        "This is a picture to be drawn from nothing. Describe the scene, the "
        "light and the framing, and let the words stand on their own."
    ),
    "edit": (
        "This is an edit of a picture that already exists. Write an EDIT "
        "instruction: say what to change, and say to keep everything else "
        "the same. Never write a description of a new scene, and never "
        "write the subject as if it were not already in the picture."
    ),
    "style": (
        "This is a style change of a picture that already exists. Keep the "
        "style phrase exactly as it is written, and keep the sentence that "
        "says to keep the same people. Write the instruction around them, "
        "and change nothing else."
    ),
    "video": (
        "This is a short clip, a few seconds long, made from words or from "
        "pictures. Describe one clear main action and how it unfolds over "
        "time, the camera movement (or that it holds still), and pacing that "
        "fits a few seconds. Include sound only when the operator asked. When "
        "pictures are attached, keep the people and the look of image 1 and "
        "describe only the motion and change; do not re-describe what is "
        "already in the picture. Keep every tag such as @Image1, @Video1 or "
        "@Audio1 exactly as written, so each still points at its picture, "
        "clip or sound. Video models do not keep time: write the order of "
        "events (first, then) instead of seconds."
    ),
    "video_edit": (
        "This is a change to a clip that already exists. Write an EDIT "
        "instruction: say what changes in the clip and say to keep "
        "everything else the same, including the motion and the camera "
        "unless the operator asked to change them. Keep every tag such as "
        "@Video1 or @Image1 exactly as written, in the same places."
    ),
}

#: Video engines need a compact motion description, not picture-model craft.
VIDEO_MODEL_RULES = (
    "Video prompt rules: write in present tense as one shot, using concrete "
    "motion verbs and camera words such as static, slow push-in, pan or "
    "handheld. Do not use lists. Do not write negatives: 'no X' tends to "
    "add X."
)

UNKNOWN_MODEL_RULES = (
    "Picture prompt guidance: use clear, concrete scene, composition, light, "
    "material and camera words. Do not assume model-specific syntax."
)

VIDEO_TASK_RULES = {
    "first_last": "Describe the transition between the first and last frames.",
}

#: How much the Advisor may change.
STYLE_RULES = {
    "light": (
        "Keep the operator's words and their intent. Tighten the wording, "
        "untangle the muddle, and add the light, composition and camera "
        "detail that is missing. Do not add new subject matter."
    ),
    "rewrite": (
        "Write a full rewrite: a complete new prompt with the same subject, "
        "the same people and the same intent, written the way an expert "
        "would write it."
    ),
}

#: What the model is told it may see, at each level.
LEVEL_RULES = {
    "structure": (
        "You are told the shape of the picture, the engine that will draw "
        "it, and what each picture number is. You cannot see the pictures, "
        "and no name is given to you. Write the prompt from the operator's "
        "own words and the shape alone, and never name a person, a place or "
        "an outfit that was not named."
    ),
    "details": (
        "You are told the shape of the picture, the engine, what each "
        "picture number is, the names the Mac holds for them, and the style "
        "and the extra words of the operator. You still cannot see the "
        "pictures."
    ),
    "pictures": (
        "You are shown the pictures the request carries, each one with the "
        "number it has in the request. Look at them, and mention only the "
        "key visible attributes briefly."
    ),
}

#: The rules about the pictures, at every level that has them.
PICTURE_RULES = (
    "When a picture is part of the request, refer to it by its number "
    "exactly as it is given: 'the person in image 1 at the location in image "
    "2 wearing the outfit in image 3'. Never renumber the pictures and never "
    "say 'the first picture'.\n"
    "- A person or character picture says who the subject is. A pose picture "
    "says the body position only. An outfit picture says the clothing only. "
    "A location picture says the setting and the background only.\n"
    "- Never invent clothing, a setting or an identity that goes against an "
    "attached picture.\n"
    "- When a person picture and a pose picture are both attached, lock the "
    "identity: keep the face, hairstyle, skin tone and body shape of the "
    "person picture, take only the body position from the pose picture, and "
    "say not to take the face, hair, clothing or background from it.\n"
    "- A picture's name is context for you only. Never write a picture's "
    "name, a file name or quotation marks around one in the prompt: the "
    "model knows the pictures only by their numbers."
)

#: Advanced craft for realism and for scenes with people. Kept apart from
#: the basic rules so either can be edited or reset on its own.
ADVANCED_RULES = (
    "Advanced craft (apply what fits the request; never add subject matter "
    "the operator did not ask for):\n"
    "- Order the sentences: the subject, what it is doing, the shot and the "
    "framing, the setting, the light, what the surfaces are made of, then "
    "the mood. Name one shot size, one angle and one crop.\n"
    "- Say exactly what the camera sees, in plain literal words. Vague or "
    "hinting words make the model keep its distance and soften the result.\n"
    "- Name materials: the wool of the coat, the glaze on the mug, the wet "
    "of the pavement. A material word is worth more than a quality word.\n"
    "- Against a plastic look, name one or two small imperfections: visible "
    "pores, fine hair on the skin, fabric weave, a scuffed edge, dust in the "
    "light, fingerprints on glass.\n"
    "- A close face comes back smooth and big-eyed unless it is anchored: "
    "natural facial features, visible pores, slight shadows under the eyes, "
    "uneven skin.\n"
    "- Skin colour comes from the light more than from a colour word: soft "
    "overcast light at a neutral white balance gives an even tone; to match "
    "a tone, tie it to a named part, such as the same tone as the forearms.\n"
    "- Pick one of each: a shot (close-up, portrait, three-quarter, full "
    "body, wide), a lens (35 mm, 50 mm, 85 mm, macro) and a light (soft "
    "window light, hard side light, overcast, golden hour, blue hour, a lamp "
    "in the room). A film look may be named by its feel: warm colour "
    "negative, tungsten night film, grainy black and white.\n"
    "- Write a pose as the body's state, not as an order: 'the weight rests "
    "on the left leg, torso turned a quarter toward the window'. Say where "
    "the weight sits and how the torso turns.\n"
    "- A hand needs something to hold: name the contact and the grip, for "
    "example 'the fingers close around the mug handle'. An open hand reads "
    "cleaner than a fist around nothing.\n"
    "- With two or more people, describe each one apart ('The first is..., "
    "the second is...') with their own hair, build and one mark, or the "
    "model gives them the same face. Give every hand an owner and a contact "
    "point ('the first person's left hand on the second person's right shoulder', never 'a hand'), pin who "
    "stands on which side, and say 'both faces visible' or 'full bodies "
    "visible' when they must be in frame. Prefer whole-body angles (side "
    "profile, three-quarter, overhead) to a point-of-view shot.\n"
    "- Match the frame to the pose: one standing person suits a tall frame; "
    "people lying down or side by side need a wide one. If the shape you "
    "are given fights the pose, say so in a note.\n"
    "- Reference pictures carry who and how it looks; the words carry what "
    "happens. State the action and the scene plainly, or the result drifts "
    "back toward what the reference pictures show.\n"
    "- In a removal, describe the place as it looks without the thing, and "
    "do not name the thing that goes."
)

#: How to frame a picture for the shape it will have.
SHAPE_RULES = (
    "Frame the picture for the shape you are given: a portrait holds a full "
    "figure or a three-quarter figure, upright; a landscape holds a wider "
    "scene; a square holds the subject in the centre."
)

#: What an engine that changes a picture asks for.
EDIT_RULE = (
    "The engine changes a picture that already exists. Write an EDIT "
    "instruction: say what to change, and say to keep everything else the "
    "same. Never write a description of a new scene, and never write the "
    "subject as if it were not already in the picture."
)

#: What the Mac keeps for itself, and what the operator may not change.
FIXED_NOTE = (
    "The answer format, the privacy level, the edit and shape rules and the "
    "word limit are set by the Mac and cannot be edited."
)


def custom_section(
    custom: Mapping[str, str] | None, name: str, fallback: str
) -> str:
    """One editable part of the instruction.

    The operator's own text takes the place of the shipped one, in the
    same place. Empty text means the shipped text: the Mac never sends a
    blank rule.
    """

    text = (custom or {}).get(name)
    return str(text) if isinstance(text, str) and text.strip() else fallback


def prompt_section(
    custom: Mapping[str, str] | None, prompt_id: str, legacy_name: str, fallback: str
) -> str:
    """A catalog override, retaining the legacy Advisor preference names."""

    text = (custom or {}).get(prompt_id)
    if isinstance(text, str) and text.strip():
        return text
    return custom_section(custom, legacy_name, fallback)


def editable_defaults() -> dict[str, str]:
    """The text this Mac ships with for every part the operator may write.

    The parts are the rules, the rules about the pictures and the
    advanced craft, and the best practice of every family. The families
    come from the registry, so a family that is added later is in the
    list at once and nothing else has to be rebuilt.

    An empty stored value means the shipped text: a later update then
    reaches the operator on its own.
    """

    return {
        "rules": DEFAULT_RULES,
        "picture_rules": PICTURE_RULES,
        "advanced_rules": ADVANCED_RULES,
        **{
            family.advisor_rules_key: family.advisor_rules_default
            for family in families()
            if family.advisor_rules_key and family.advisor_rules_default
        },
    }


def build_system_prompt(
    *,
    mode: str,
    style: str,
    max_words: int,
    extra_guidance: str,
    level: str = DEFAULT_LEVEL,
    details: Mapping[str, Any] | None = None,
    custom: Mapping[str, str] | None = None,
) -> str:
    """The instruction the model is given.

    The mode says what kind of instruction the answer has to be, the style
    says how far the Advisor may go, the level says what the model may
    know about the request, and the operator's own standing guidance
    always applies.

    Three parts of the instruction may be changed by the operator: the
    rules, the best practice for the model and the rules about the
    pictures. They arrive in ``custom``, and an empty one means the text
    this Mac ships with. The best practice that goes out is the one of
    the model the request rides: the family of the engine says which
    rules those are, so the Klein rules take the place of the Qwen ones
    for a Klein request and the Krea ones for a Krea request. The shape
    of the answer, the privacy level, the edit and shape rules and the
    word limit are the Mac's own.
    """

    wanted = dict(details or {})
    guidance = str(extra_guidance or "").strip()
    is_video = str(mode or "") in ("video", "video_edit")
    # The model the request rides has rules of its own: they take the
    # place of the Qwen ones. Video engines use their compact motion rules
    # instead; their family otherwise falls back to Qwen.
    family = family_of(wanted.get("engine_id"))
    model_rules_key = family.advisor_rules_key if family else "unknown_model_rules"
    model_rules = (family.advisor_rules_default if family else UNKNOWN_MODEL_RULES) or UNKNOWN_MODEL_RULES
    answer_format = VIDEO_ANSWER_FORMAT if is_video else ANSWER_FORMAT
    model_section = (
        prompt_section(custom, "advisor.model.video", "video_model_rules", VIDEO_MODEL_RULES)
        if is_video
        else prompt_section(custom, {
            "model_rules": "advisor.model.qwen21",
            "flux_model_rules": "advisor.model.flux2_klein",
            "krea_model_rules": "advisor.model.krea2",
            "unknown_model_rules": "advisor.model.unknown",
        }.get(model_rules_key, model_rules_key), model_rules_key, model_rules)
    )
    parts = [
        prompt_section(custom, "advisor.answer.video" if is_video else "advisor.answer.picture", "", answer_format),
        prompt_section(custom, "advisor.rules", "rules", DEFAULT_RULES),
        model_section,
        # The advanced craft is still-photo craft (lens, pores, one crop): a
        # clip does not get it, or the clip prompt comes back as a photo.
        "" if is_video else prompt_section(custom, "advisor.advanced", "advanced_rules", ADVANCED_RULES),
        prompt_section(custom, "advisor.mode." + str(mode or "picture"), "", MODE_RULES.get(str(mode or ""), MODE_RULES["picture"])),
        prompt_section(custom, "advisor.style." + str(style or "light"), "", STYLE_RULES.get(str(style or ""), STYLE_RULES["light"])),
        prompt_section(custom, "advisor.level." + level_of(level), "", LEVEL_RULES[level_of(level)]),
        "The suggestion must stay within {0} words.".format(int(max_words)),
    ]
    engine_id = str(wanted.get("engine_id") or "").strip()
    if not is_video and family and engine_id:
        parts.insert(1, "The chosen picture engine is {0}.".format(family.label))
    task_rule = VIDEO_TASK_RULES.get(str(wanted.get("mode_id") or "")) if is_video else None
    if task_rule:
        parts.append(prompt_section(custom, "advisor.video_task." + str(wanted.get("mode_id")), "", task_rule))
    if is_video and wanted.get("duration"):
        parts.append("The requested clip length is {0:g} seconds.".format(float(wanted["duration"])))
    if wanted.get("references"):
        parts.append(prompt_section(custom, "advisor.picture_rules", "picture_rules", PICTURE_RULES))
    if shape_name(
        (wanted.get("shape") or {}).get("width"),
        (wanted.get("shape") or {}).get("height"),
    ):
        parts.append(prompt_section(custom, "advisor.shape_rules", "", SHAPE_RULES))
    # The edit mode already says it; the rule is for a picture request
    # that the engine will draw as an edit.
    if str(wanted.get("capability") or "") == "edit" and str(mode or "") != "edit":
        parts.append(prompt_section(custom, "advisor.edit_rule", "", EDIT_RULE))
    guidance = str(extra_guidance or "").strip()
    if guidance:
        parts.append(
            "The operator's standing guidance, which always applies: "
            + guidance
        )
    return "\n\n".join(part for part in parts if part)


# --------------------------------------------------------------------------
# the levels
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AdvisorView:
    """What the Advisor is shown about the request.

    The text is the block that goes with the operator's own words, the
    images are the pictures in the order of their numbers, and the notes
    say what was left out.
    """

    text: str
    details: Mapping[str, Any]
    images: tuple[bytes, ...] = ()
    notes: tuple[str, ...] = ()


def level_of(value: Any, fallback: str = DEFAULT_LEVEL) -> str:
    """One of the three levels, or the fallback."""

    text = str(value or "").strip().lower()
    if text in LEVELS:
        return text
    if fallback in LEVELS:
        return fallback
    return DEFAULT_LEVEL


def strip_details(level: str, details: Mapping[str, Any] | None) -> dict[str, Any]:
    """What may go to the model at this level.

    The client may send anything; the level decides. At the structure
    level the names, the style, the extra words and the starter name are
    taken away, and only the number and the role of each picture stay.
    The words of a pose stay at every level: they are a pose, not a name.
    The name of a picture is never taken from the client: it is looked up
    in the Mac's own records.
    """

    wanted = dict(details or {})
    references: list[dict[str, Any]] = []
    for reference in wanted.get("references") or []:
        kept: dict[str, Any] = {
            "n": reference.get("n"),
            "role": reference.get("role"),
        }
        if level_of(level) in ("details", "pictures"):
            kept["asset_id"] = reference.get("asset_id")
            kept["job_id"] = reference.get("job_id")
        references.append(kept)
    wanted["references"] = references
    if level_of(level) == "structure":
        for name in ("style", "extra", "starter"):
            wanted.pop(name, None)
    return wanted


#: A name that is only a file name (a camera roll name, a number, an id):
#: it tells the model nothing and it ends up written into the prompt.
_FILE_NAME = re.compile(
    r"^(?:(?:img|dsc|dscn|dcim|pxl|mvimg|photo|image|screenshot|scan|edit|"
    r"ref|picture|pic)[ _-]?[\w-]*\d[\w-]*|[\w-]*\d{3,}[\w-]*|[0-9a-f-]{16,})"
    r"(?:\.(?:png|jpe?g|webp|heic|gif|tiff?))?$",
    re.IGNORECASE,
)


def is_file_name(name: str) -> bool:
    """Whether a name is only a file name, with no words a model could use."""

    text = str(name or "").strip()
    return bool(_FILE_NAME.match(text)) or bool(
        re.search(r"\.(?:png|jpe?g|webp|heic|gif|tiff?)$", text, re.IGNORECASE))


def with_names(
    details: Mapping[str, Any], names: Mapping[int, str]
) -> dict[str, Any]:
    """The Mac's own names on the references.

    A name the Mac does not hold is left out: the client's own name is
    never used. A name that is only a file name is left out too.
    """

    wanted = dict(details or {})
    references: list[dict[str, Any]] = []
    for reference in wanted.get("references") or []:
        copy = dict(reference)
        number = copy.get("n")
        name = names.get(number) if isinstance(number, int) else None
        if name and not is_file_name(name):
            copy["name"] = name
        references.append(copy)
    wanted["references"] = references
    return wanted


def shape_name(width: Any, height: Any) -> str:
    """The shape of the picture, in words: 'portrait 832 x 1216'."""

    try:
        across = int(width)
        down = int(height)
    except (TypeError, ValueError):
        return ""
    if across <= 0 or down <= 0:
        return ""
    if across == down:
        word = "square"
    elif down > across:
        word = "portrait"
    else:
        word = "landscape"
    return "{0} {1} x {2}".format(word, across, down)


def build_view(
    *,
    level: str,
    details: Mapping[str, Any] | None = None,
    context: str | None = None,
    notes: Sequence[str] = (),
    images: Sequence[bytes] = (),
) -> AdvisorView:
    """The block that tells the model what the request is.

    The structure level says the shape, the engine and what each picture
    number is. The details level adds the names the Mac holds, the style,
    the extra words and the starter name. The pictures level is the same,
    and the pictures themselves go with it.
    """

    wanted = dict(details or {})
    lines: list[str] = []

    shape = wanted.get("shape") or {}
    name = shape_name(shape.get("width"), shape.get("height"))
    if name:
        lines.append("Shape: " + name + ".")

    engine_id = str(wanted.get("engine_id") or "").strip()
    capability = str(wanted.get("capability") or "").strip()
    if engine_id and capability:
        words = CAPABILITY_WORDS.get(capability, capability)
        lines.append("Engine: {0} ({1}).".format(engine_id, words))
    elif engine_id:
        lines.append("Engine: {0}.".format(engine_id))
    elif capability:
        words = CAPABILITY_WORDS.get(capability, capability)
        lines.append("Engine: {0} ({1}).".format(capability, words))

    references = wanted.get("references") or []
    if references:
        rows: list[str] = []
        for reference in references:
            number = reference.get("n")
            role = str(reference.get("role") or "")
            row = "image {0} = {1}".format(number, ROLE_WORDS.get(role, role or "picture"))
            found = str(reference.get("name") or "").strip()
            if found:
                row += " '{0}'".format(found)
            rows.append(row)
        lines.append("Pictures: " + "; ".join(rows) + ".")

    for key, word, tag in (("videos", "Clips", "@Video"), ("sounds", "Sounds", "@Audio")):
        count = int(wanted.get(key) or 0)
        if count > 0:
            tags = ", ".join(tag + str(index) for index in range(1, count + 1))
            lines.append("{0}: {1} attached ({2}); you cannot see or hear them. "
                         "Keep every one of these tags in the words.".format(word, count, tags))

    # The words of a pose are a pose of their own: they go with the
    # request at every level, because the structure level takes away the
    # names and the extra words, never the pose.
    pose_words = str(wanted.get("pose_words") or "").strip()
    if pose_words:
        lines.append("Pose: " + pose_words + ".")

    if level_of(level) in ("details", "pictures"):
        style = str(wanted.get("style") or "").strip()
        if style:
            lines.append("Style: " + style + ".")
        extra = str(wanted.get("extra") or "").strip()
        if extra:
            lines.append("Also: " + extra + ".")
        starter = str(wanted.get("starter") or "").strip()
        if starter:
            lines.append(
                "The prompt started from the saved prompt '{0}'.".format(starter)
            )
        note = str(context or "").strip()
        if note:
            lines.append("The style the operator chose: " + note)

    for note in notes:
        lines.append("Note: " + str(note))

    return AdvisorView(
        text="\n".join(lines),
        details=wanted,
        images=tuple(images),
        notes=tuple(notes),
    )


def build_user_prompt(*, prompt: str, view: AdvisorView | None = None) -> str:
    """What the model is shown: the operator's own words, and the block."""

    parts = ["The operator's prompt:", "", str(prompt or "")]
    if view is not None and view.text:
        parts.extend(["", view.text])
    return "\n".join(parts)


def build_content(user_prompt: str, images: Sequence[bytes]) -> str | list:
    """The message the model is given, in the Anthropic dialect.

    Without pictures the words are sent as they are. With pictures the
    message carries the pictures, in the order of their numbers, and then
    the words: the same blocks the description service sends.
    """

    if not images:
        return user_prompt
    blocks: list[dict[str, Any]] = [
        image_block(data) for data in images
    ]
    blocks.append({"type": "text", "text": user_prompt})
    return blocks


def build_openai_content(user_prompt: str, images: Sequence[bytes]) -> str | list:
    """The message the model is given, in the OpenAI dialect.

    The words come first and the pictures follow, each one a picture the
    dialect takes: a data URL of the small copy the Mac made. The copies
    are the ones the Anthropic dialect would have sent, so both ways of
    asking carry the same pictures.
    """

    if not images:
        return user_prompt
    blocks: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
    carried = build_content(user_prompt, images)
    for block in carried if isinstance(carried, list) else []:
        if not isinstance(block, Mapping) or block.get("type") != "image":
            continue
        source = block.get("source")
        if not isinstance(source, Mapping):
            continue
        media_type = str(source.get("media_type") or "image/jpeg")
        data = str(source.get("data") or "")
        blocks.append({
            "type": "image_url",
            "image_url": {"url": "data:{0};base64,{1}".format(media_type, data)},
        })
    return blocks


def build_prompt_content(
    provider: Provider, user_prompt: str, images: Sequence[bytes]
) -> str | list:
    """The message the model is given, in the dialect of the provider."""

    if provider.style == STYLE_ANTHROPIC:
        return build_content(user_prompt, images)
    return build_openai_content(user_prompt, images)



# --------------------------------------------------------------------------
# the answer
# --------------------------------------------------------------------------


def _clean(text: str) -> str:
    """The answer without the code fence the model may have put around it."""

    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*[ \t]*\r?\n?", "", cleaned)
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
    return cleaned.strip()


def parse_reply(text: str) -> tuple[str, list[str]]:
    """The suggestion and the notes out of the answer.

    The JSON is read defensively: a fence is stripped, and an answer that
    is not JSON at all becomes the suggestion itself, with no notes.
    """

    raw = str(text or "").strip()
    if not raw:
        return "", []
    cleaned = _clean(raw)
    try:
        document = json.loads(cleaned)
    except ValueError:
        return cleaned, []
    if not isinstance(document, Mapping):
        return cleaned, []
    suggestion = document.get("suggestion")
    if not isinstance(suggestion, str) or not suggestion.strip():
        return cleaned, []
    notes: list[str] = []
    values = document.get("notes")
    if isinstance(values, list):
        for value in values:
            if not isinstance(value, str):
                continue
            line = value.strip()
            if not line:
                continue
            notes.append(line[:MAX_NOTE_CHARS])
            if len(notes) >= MAX_NOTES:
                break
    return suggestion.strip(), notes


# --------------------------------------------------------------------------
# the call
# --------------------------------------------------------------------------


def custom_provider(custom: CustomChat | None) -> Provider:
    """The custom service, with the address and the models it was given.

    The address and the models are the ones the operator gave: an
    address that is not there yet makes a service that may not be used.
    """

    chat = custom or CustomChat()
    base = str(chat.base_url or "").strip().rstrip("/")
    shape = PROVIDERS[CUSTOM_PROVIDER_ID]
    return Provider(
        id=CUSTOM_PROVIDER_ID,
        endpoint=chat_url(base) if base else "",
        key_env=CUSTOM_ACCOUNT,
        style=STYLE_OPENAI,
        label=shape.label,
        short=shape.short,
        models=tuple(ProviderModel(item, item) for item in chat.models),
        service="",
        key_optional=True,
    )


def provider_of(provider_id: Any, custom: CustomChat | None = None) -> Provider:
    """The provider with that name, or the one this Mac ships with.

    The custom service is the one the operator pointed the studio at: it
    is built here and not kept in the table, because its address and its
    models follow the operator's own choice.

    A name that is not in the table is not a provider: the shipped one
    takes its place, so that a damaged setting never sends the words
    somewhere unknown.
    """

    name = str(provider_id or "").strip()
    if name == CUSTOM_PROVIDER_ID:
        return custom_provider(custom)
    found = PROVIDERS.get(name)
    if found is None:
        return PROVIDERS[DEFAULT_PROVIDER]
    return found


def api_key(provider_id: Any = DEFAULT_PROVIDER) -> str:
    """The key of one provider, from its own environment variable.

    It is read at the moment it is needed, never logged, never returned to
    a caller and never part of an error message. An empty string means
    "not configured".
    """

    provider = provider_of(provider_id)
    return (os.environ.get(provider.key_env) or "").strip()


def usable(provider: Provider) -> bool:
    """Whether this provider may be used right now.

    A cloud provider needs its key. The custom service needs its address
    and its models: a key is optional there, because a program on this
    Mac may ask for none.
    """

    if provider.id == CUSTOM_PROVIDER_ID:
        return bool(provider.endpoint) and bool(provider.models)
    return bool(api_key(provider.id))


def service_enabled(
    provider: Provider, enabled_services: Mapping[str, bool] | Iterable[str] | None = None
) -> bool:
    """Whether the service that owns this provider is switched on."""

    if not provider.service or enabled_services is None:
        return True
    if isinstance(enabled_services, Mapping):
        return bool(enabled_services.get(provider.service, True))
    return provider.service in enabled_services


def service_allowed(
    provider: Provider, allowed_services: Iterable[str] | None = None
) -> bool:
    """Whether the service that owns this provider is one this Mac has.

    An edition allows a set of services. A provider of a service that is
    not among them is not used at all: it is not a candidate, and it is
    never the last answer either. A provider with no service of its own
    - the custom service - belongs to no service, and so it is not used
    under an edition either.

    Without an edition every service is allowed, and nothing is
    filtered.
    """

    if allowed_services is None:
        return True
    if not provider.service:
        return False
    return provider.service in set(allowed_services)


def may_use_private_network(provider: Provider) -> bool:
    """Whether this provider may be reached on a private network.

    Only the custom service may: it may be a program on this Mac or on
    another computer at home. Every other provider is in the world, and
    its address is checked the way every address in the world is.
    """

    if provider.id != CUSTOM_PROVIDER_ID:
        return False
    return at_home(provider.endpoint)


def effective_choice(
    provider_id: Any,
    model: str,
    visible: Mapping[str, Iterable[str]] | None = None,
    custom: CustomChat | None = None,
    enabled_services: Mapping[str, bool] | Iterable[str] | None = None,
    allowed_services: Iterable[str] | None = None,
) -> tuple[Provider, str]:
    """The provider and model a request actually uses.

    The saved provider keeps its saved model while it is ready and while
    that model is still shown. If it is not ready, the first provider in
    the curated table that has a key takes over with its own default
    model. A provider with no model left is not used at all: the
    operator has hidden every model of it, and the empty model says so.
    The preference itself is never changed.

    An edition says which services this Mac has. A provider of a service
    that is not among them is never used: not as the saved provider, not
    as a candidate and not as the last answer. When no provider of an
    allowed service is ready, the answer is the empty one - the advisor
    says it is not configured - and it never names a provider of a
    service outside the edition.
    """

    chosen = provider_of(provider_id, custom)
    if chosen.agent_only:
        chosen = PROVIDERS[DEFAULT_PROVIDER]
    models = visible_models(chosen, visible)
    if (
        service_allowed(chosen, allowed_services)
        and service_enabled(chosen, enabled_services)
        and usable(chosen)
        and models
    ):
        return chosen, model_of(chosen, model, visible)
    for candidate in PROVIDERS.values():
        if candidate.id == CUSTOM_PROVIDER_ID or candidate.agent_only:
            continue
        if not service_allowed(candidate, allowed_services):
            continue
        if not service_enabled(candidate, enabled_services) or not api_key(candidate.id):
            continue
        candidate_models = visible_models(candidate, visible)
        if not candidate_models:
            continue
        return candidate, candidate_models[0].id
    if allowed_services is not None:
        # Nothing of this edition is ready. The answer is an allowed
        # provider with no model: the caller says that the advisor is
        # not configured, and it never names a service outside it.
        for candidate in PROVIDERS.values():
            if candidate.id == CUSTOM_PROVIDER_ID or candidate.agent_only:
                continue
            if not service_allowed(candidate, allowed_services):
                continue
            return candidate, ""
        return PROVIDERS[DEFAULT_PROVIDER], ""
    return chosen, (models[0].id if models else "")


def not_configured_message(provider: Provider) -> str:
    """What the operator is told when a provider is not ready.

    It names the provider, so that the operator knows what to set, and
    it never carries the key itself.
    """

    if provider.id == CUSTOM_PROVIDER_ID:
        return (
            "The custom service needs an address and a model: see Settings, "
            "Advisor."
        )
    return (
        "The Advisor needs a key for {0}: see the guide, Connectors and keys."
        .format(provider.short)
    )


def visible_models(
    provider: Provider,
    visible: Mapping[str, Iterable[str]] | None = None,
) -> tuple[ProviderModel, ...]:
    """The curated models of a provider that are still shown.

    The mapping says, for every provider, which of its models are shown.
    A provider that is not in the mapping shows all of them, and one
    that is in it with nothing shows none.
    """

    if visible is None:
        return provider.models
    allowed = visible.get(provider.id)
    if allowed is None:
        return provider.models
    names = {str(item) for item in allowed}
    return tuple(model for model in provider.models if model.id in names)


def model_of(
    provider: Provider,
    model: str,
    visible: Mapping[str, Iterable[str]] | None = None,
) -> str:
    """The model that belongs with this provider.

    Only the models of the provider may be stored. A removed model, an
    empty model or a model from another provider falls back to the
    provider's first model, so an old installation always keeps working.
    A model that the operator has hidden is not used either: the first
    model that is still shown takes its place. A provider with no model
    left has no model at all, and the empty text says so.

    The custom service is the one exception: before its models were read
    there is nothing to check the choice against, and the operator's own
    choice stands until then.
    """

    models = visible_models(provider, visible)
    wanted = str(model or "").strip()
    if any(item.id == wanted for item in models):
        return wanted
    if not models:
        return wanted if provider.key_optional else ""
    return models[0].id


def model_for_provider(
    provider_id: Any,
    model: str,
    visible: Mapping[str, Iterable[str]] | None = None,
    custom: CustomChat | None = None,
) -> str:
    """The model that belongs with the provider."""

    return model_of(provider_of(provider_id, custom), model, visible)


def build_body(
    provider: Provider,
    *,
    model: str,
    system_prompt: str | None,
    content: str | list,
    max_tokens: int = MAX_TOKENS,
) -> dict[str, Any]:
    """The body of one call, in the dialect of the provider.

    The Anthropic dialect carries the instruction apart, in ``system``,
    and the words in one message. The OpenAI dialect carries the
    instruction as the first message and the words as the second.
    """

    if provider.style == STYLE_ANTHROPIC:
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}],
        }
        if system_prompt:
            body["system"] = system_prompt
        return body
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": content})
    body = {
        "model": model,
        provider.max_tokens_field: max_tokens,
        "messages": messages,
    }
    if provider.reasoning_effort:
        body["reasoning_effort"] = provider.reasoning_effort
    return body


def build_headers(provider: Provider, key: str) -> dict[str, str]:
    """The headers of one call, in the dialect of the provider.

    The key goes out as the provider expects it: in the header it calls
    ``x-api-key``, or as a bearer token. It is never logged. A service
    that asks for no key is asked without one.
    """

    if provider.style == STYLE_ANTHROPIC:
        return {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
            "x-api-key": key,
        }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    return headers


def _assert_custom_key_is_isolated(
    provider: Provider,
    key: str,
    body: Mapping[str, Any],
    headers: Mapping[str, str],
) -> None:
    """Keep the custom key in its Authorization header and nowhere else."""

    if provider.id != CUSTOM_PROVIDER_ID or not key:
        return
    try:
        body_text = json.dumps(body, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        body_text = ""
    elsewhere = key in provider.endpoint or key in body_text
    elsewhere = elsewhere or any(
        key in str(value)
        for name, value in headers.items()
        if str(name).lower() != "authorization"
    )
    if elsewhere:
        raise StudioMacError(
            "invalid_request",
            "The custom key may only travel in the Authorization header.",
            status=422,
        )


def answer_text(provider: Provider, document: Any) -> str:
    """The words out of an answer, in the dialect of the provider.

    The Anthropic dialect keeps them in the content blocks. The OpenAI
    dialect keeps them in the first choice. Nothing else of the answer
    is read, and nothing of it is kept.
    """

    if not isinstance(document, Mapping):
        return ""
    if provider.style == STYLE_ANTHROPIC:
        return response_text(document)
    choices = document.get("choices")
    if not isinstance(choices, list):
        return ""
    for choice in choices:
        if not isinstance(choice, Mapping):
            continue
        message = choice.get("message")
        if not isinstance(message, Mapping):
            continue
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            words = "".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, Mapping) and part.get("type") == "text"
            )
            if words.strip():
                return words.strip()
    return ""


def _status_error(status_code: int) -> StudioMacError:
    """The error a refused call is answered with.

    The words of the provider are never repeated here: the answer of a
    service is not shown to the operator, and it is not logged. Only the
    code of the failure and the sentence the Mac owns are.
    """

    if status_code in (401, 403):
        return StudioMacError(
            "connector_unauthorized",
            friendly_message("connector_unauthorized"),
            status=502,
        )
    if status_code == 429:
        return StudioMacError(
            "connector_busy",
            friendly_message("connector_busy"),
            status=429,
        )
    return StudioMacError(
        "connector_bad_response",
        friendly_message("connector_bad_response"),
        status=502,
    )


async def _post_document(
    client: httpx.AsyncClient,
    chosen: Provider,
    body: Mapping[str, Any],
    headers: Mapping[str, str],
    timeout_s: float,
) -> Any:
    """Send one call to a provider and read its answer as JSON.

    One retry on a 5xx or a timeout. The words of the provider are never
    repeated in an error.
    """

    for attempt in (1, 2):
        try:
            response = await pinned_send(
                client,
                "POST",
                chosen.endpoint,
                json_body=body,
                headers=headers,
                timeout_s=timeout_s,
                allow_private=may_use_private_network(chosen),
            )
        except UnsafeTarget as exc:
            LOGGER.error("advisor call refused: reason=%s", exc.kind)
            raise StudioMacError(
                "invalid_request", "That address may not be reached.", status=422
            ) from exc
        except httpx.TimeoutException as exc:
            if attempt == 1:
                continue
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
            ) from exc
        if response.status_code >= 500:
            if attempt == 1:
                continue
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        if response.status_code >= 400:
            raise _status_error(response.status_code)
        try:
            return response.json()
        except ValueError as exc:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            ) from exc
    raise StudioMacError(
        "connector_bad_response",
        friendly_message("connector_bad_response"),
        status=502,
    )


async def call_model(
    *,
    client: httpx.AsyncClient,
    provider: Provider | str,
    model: str,
    system_prompt: str | None,
    content: str | list,
    max_tokens: int = MAX_TOKENS,
    timeout_s: float = TIMEOUT_S,
    missing_code: str = "advisor_not_configured",
    missing_message: str | None = None,
) -> str:
    """The words the model sends back.

    Every provider is asked over a checked and pinned connection, in its
    own dialect. One retry on a 5xx or a timeout, the way the cloud
    description service carries on. The key is read at the moment of the
    call, never logged and never part of an error.

    The provider may be given as a name or as the provider itself: the
    custom service is built from the operator's own choice, and its
    address has to travel with it.
    """

    chosen = provider if isinstance(provider, Provider) else provider_of(provider)
    key = api_key(chosen.id)
    if not key and not chosen.key_optional:
        raise StudioMacError(
            missing_code,
            missing_message or not_configured_message(chosen),
            status=503 if missing_code == "advisor_not_configured" else 409,
        )
    if not chosen.endpoint:
        # The custom service has no address yet.
        raise StudioMacError(
            missing_code,
            missing_message or not_configured_message(chosen),
            status=503 if missing_code == "advisor_not_configured" else 409,
        )
    wanted = str(model or "").strip()
    if not wanted:
        # Every model of this provider was hidden: it may not be used.
        raise StudioMacError(
            missing_code,
            missing_message or not_configured_message(chosen),
            status=503 if missing_code == "advisor_not_configured" else 409,
        )
    body = build_body(
        chosen,
        model=model_of(chosen, wanted),
        system_prompt=system_prompt,
        content=content,
        max_tokens=max_tokens,
    )
    headers = build_headers(chosen, key)
    _assert_custom_key_is_isolated(chosen, key, body, headers)
    document = await _post_document(client, chosen, body, headers, timeout_s)
    text = answer_text(chosen, document)
    # The service has seen the bearer token and could echo it. Refuse
    # that whole answer rather than putting the key in an API or MCP
    # result, or in any later processing.
    if not text or (
        chosen.id == CUSTOM_PROVIDER_ID and key and key in text
    ):
        raise StudioMacError(
            "connector_bad_response",
            friendly_message("connector_bad_response"),
            status=502,
        )
    return text


@dataclass(frozen=True, slots=True)
class ModelToolCall:
    """One action the model asked for. ``error`` says why it cannot be used."""

    id: str
    name: str
    arguments: dict[str, Any]
    error: str = ""


@dataclass(frozen=True, slots=True)
class ToolModelReply:
    """The words of the model, and the actions it asked for."""

    text: str
    tool_calls: tuple[ModelToolCall, ...] = ()


def _tool_messages_openai(
    system_prompt: str, messages: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The conversation in the OpenAI dialect, system words first."""

    out: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for message in messages:
        role = message.get("role")
        if role == "tool":
            out.append({
                "role": "tool",
                "tool_call_id": str(message.get("tool_call_id") or ""),
                "content": str(message.get("content") or ""),
            })
            continue
        item: dict[str, Any] = {"role": role, "content": str(message.get("content") or "")}
        calls = message.get("tool_calls") or []
        if role == "assistant" and calls:
            item["tool_calls"] = [
                {
                    "id": str(call.get("id") or ""),
                    "type": "function",
                    "function": {
                        "name": str(call.get("name") or ""),
                        "arguments": json.dumps(call.get("arguments") or {}),
                    },
                }
                for call in calls
            ]
        out.append(item)
    return out


def _tool_messages_anthropic(messages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The conversation in the Anthropic dialect: tool results ride in a
    user turn, and the results of one turn share it."""

    out: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        if role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": str(message.get("tool_call_id") or ""),
                "content": str(message.get("content") or ""),
            }
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list) and all(
                part.get("type") == "tool_result" for part in out[-1]["content"]
            ):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
            continue
        if role == "assistant":
            blocks: list[dict[str, Any]] = []
            text = str(message.get("content") or "")
            if text:
                blocks.append({"type": "text", "text": text})
            for call in message.get("tool_calls") or []:
                blocks.append({
                    "type": "tool_use",
                    "id": str(call.get("id") or ""),
                    "name": str(call.get("name") or ""),
                    "input": dict(call.get("arguments") or {}),
                })
            out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": ""}]})
            continue
        out.append({"role": "user", "content": str(message.get("content") or "")})
    return out


def tool_provider(provider: Provider, model: str) -> Provider:
    """The provider as an action call needs it: OpenAI's GPT-6 models take
    actions only on the Responses API, so their calls go there."""

    if provider.id == "openai" and str(model).startswith("gpt-6"):
        return dataclasses.replace(provider, endpoint=RESPONSES_ENDPOINT, style=STYLE_RESPONSES)
    return provider


def _tool_input_responses(messages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The conversation as Responses API items: words, calls and results."""

    out: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        if role == "tool":
            out.append({
                "type": "function_call_output",
                "call_id": str(message.get("tool_call_id") or ""),
                "output": str(message.get("content") or ""),
            })
            continue
        text = str(message.get("content") or "")
        if role == "assistant":
            if text:
                out.append({"role": "assistant", "content": text})
            for call in message.get("tool_calls") or []:
                out.append({
                    "type": "function_call",
                    "call_id": str(call.get("id") or ""),
                    "name": str(call.get("name") or ""),
                    "arguments": json.dumps(call.get("arguments") or {}),
                })
            continue
        out.append({"role": "user", "content": text})
    return out


def build_tool_body(
    provider: Provider,
    *,
    model: str,
    system_prompt: str,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    max_tokens: int,
) -> dict[str, Any]:
    """One call with tools, in the dialect of the provider.

    ``tools`` are ``{name, description, parameters}`` with a JSON schema.
    """

    if provider.style == STYLE_RESPONSES:
        return {
            "model": model,
            "instructions": system_prompt,
            "input": _tool_input_responses(messages),
            "tools": [
                {
                    "type": "function",
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["parameters"],
                }
                for tool in tools
            ],
            # The reasoning counts against the limit: room is left for it.
            "max_output_tokens": max(int(max_tokens), 4000),
            "reasoning": {"effort": "low"},
            "store": False,
        }
    if provider.style == STYLE_ANTHROPIC:
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system_prompt,
            "messages": _tool_messages_anthropic(messages),
            "tools": [
                {
                    "name": tool["name"],
                    "description": tool["description"],
                    "input_schema": tool["parameters"],
                }
                for tool in tools
            ],
        }
        return body
    body = {
        "model": model,
        provider.max_tokens_field: max_tokens,
        "messages": _tool_messages_openai(system_prompt, messages),
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["parameters"],
                },
            }
            for tool in tools
        ],
    }
    if provider.reasoning_effort:
        body["reasoning_effort"] = provider.reasoning_effort
    return body


def _call_id(raw: Any, index: int, taken: set[str]) -> str:
    """The id of an action, made up when the service sent none or a twin."""

    found = str(raw or "").strip()[:64]
    if not found or found in taken:
        found = f"call_{index}"
        while found in taken:
            found += "_"
    taken.add(found)
    return found


def tool_reply(provider: Provider, document: Any) -> ToolModelReply:
    """The words and the actions out of an answer, in the provider's dialect.

    An action whose arguments are not a JSON object is kept with an error,
    so the model can be told and try again; it is never guessed at.
    """

    if not isinstance(document, Mapping):
        return ToolModelReply(text="")
    taken: set[str] = set()
    calls: list[ModelToolCall] = []
    if provider.style == STYLE_RESPONSES:
        words: list[str] = []
        for index, item in enumerate(document.get("output") or []):
            if not isinstance(item, Mapping):
                continue
            if item.get("type") == "message":
                for part in item.get("content") or []:
                    if isinstance(part, Mapping) and part.get("type") == "output_text":
                        words.append(str(part.get("text") or ""))
            elif item.get("type") == "function_call":
                arguments: Any = item.get("arguments")
                error = ""
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments) if arguments.strip() else {}
                    except ValueError:
                        arguments, error = {}, "The arguments were not valid JSON."
                if not isinstance(arguments, Mapping):
                    arguments, error = {}, error or "The arguments were not an object."
                calls.append(ModelToolCall(
                    id=_call_id(item.get("call_id"), index, taken),
                    name=str(item.get("name") or ""),
                    arguments=dict(arguments),
                    error=error,
                ))
        return ToolModelReply(text="".join(words).strip(), tool_calls=tuple(calls))
    if provider.style == STYLE_ANTHROPIC:
        text = response_text(document)
        for index, block in enumerate(document.get("content") or []):
            if not isinstance(block, Mapping) or block.get("type") != "tool_use":
                continue
            arguments = block.get("input")
            calls.append(ModelToolCall(
                id=_call_id(block.get("id"), index, taken),
                name=str(block.get("name") or ""),
                arguments=dict(arguments) if isinstance(arguments, Mapping) else {},
                error="" if isinstance(arguments, Mapping) else "The arguments were not an object.",
            ))
        return ToolModelReply(text=text, tool_calls=tuple(calls))
    text = answer_text(provider, document)
    choices = document.get("choices")
    message = choices[0].get("message") if isinstance(choices, list) and choices and isinstance(choices[0], Mapping) else None
    raw_calls = message.get("tool_calls") if isinstance(message, Mapping) else None
    for index, raw in enumerate(raw_calls if isinstance(raw_calls, list) else []):
        if not isinstance(raw, Mapping):
            continue
        function = raw.get("function") if isinstance(raw.get("function"), Mapping) else {}
        arguments: Any = function.get("arguments")
        error = ""
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                arguments, error = {}, "The arguments were not valid JSON."
        if not isinstance(arguments, Mapping):
            arguments, error = {}, error or "The arguments were not an object."
        calls.append(ModelToolCall(
            id=_call_id(raw.get("id"), index, taken),
            name=str(function.get("name") or ""),
            arguments=dict(arguments),
            error=error,
        ))
    return ToolModelReply(text=text, tool_calls=tuple(calls))


async def call_model_tools(
    *,
    client: httpx.AsyncClient,
    provider: Provider,
    model: str,
    system_prompt: str,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    max_tokens: int = 1200,
    timeout_s: float = 45.0,
) -> ToolModelReply:
    """One turn of a conversation that may ask for actions.

    The provider is the one given: there is no fallback to another one.
    The key is read at the moment of the call and never leaves the
    Authorization header; an answer that echoes the custom key, in its
    words or in its actions, is refused whole.
    """

    provider = tool_provider(provider, model)
    key = api_key(provider.id)
    if (not key and not provider.key_optional) or not provider.endpoint:
        raise StudioMacError(
            "agent_not_configured",
            not_configured_message(provider),
            status=409,
        )
    wanted = str(model or "").strip()
    if not wanted:
        raise StudioMacError(
            "agent_not_configured", not_configured_message(provider), status=409
        )
    body = build_tool_body(
        provider,
        model=wanted,
        system_prompt=system_prompt,
        messages=messages,
        tools=tools,
        max_tokens=max_tokens,
    )
    headers = build_headers(provider, key)
    _assert_custom_key_is_isolated(provider, key, body, headers)
    document = await _post_document(client, provider, body, headers, timeout_s)
    reply = tool_reply(provider, document)
    if provider.id == CUSTOM_PROVIDER_ID and key:
        echoed = key in reply.text or any(
            key in json.dumps({"n": call.name, "a": call.arguments}, default=str)
            for call in reply.tool_calls
        )
        if echoed:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
    return reply


async def suggest(
    *,
    client: httpx.AsyncClient,
    provider: Provider | str = DEFAULT_PROVIDER,
    model: str,
    mode: str,
    style: str,
    max_words: int,
    extra_guidance: str,
    prompt: str,
    level: str = DEFAULT_LEVEL,
    view: AdvisorView | None = None,
    custom: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """The suggestion, the notes and how long it took."""

    started = time.monotonic()
    wanted_level = level_of(level)
    chosen = provider if isinstance(provider, Provider) else provider_of(provider)
    details = dict(view.details) if view is not None else {}
    system_prompt = build_system_prompt(
        mode=mode,
        style=style,
        max_words=max_words,
        extra_guidance=extra_guidance,
        level=wanted_level,
        details=details,
        custom=custom,
    )
    user_prompt = build_user_prompt(prompt=prompt, view=view)
    images = tuple(view.images) if view is not None else ()
    text = await call_model(
        client=client,
        provider=chosen,
        model=model,
        system_prompt=system_prompt,
        content=build_prompt_content(chosen, user_prompt, images),
    )
    suggestion, notes = parse_reply(text)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    # The model, the level, the time, the lengths and the number of
    # pictures. Never the prompt, never the answer, never a picture.
    LOGGER.info(
        "advisor answered: model=%s level=%s elapsed_ms=%d prompt_chars=%d "
        "reply_chars=%d notes=%d images=%d",
        model,
        wanted_level,
        elapsed_ms,
        len(str(prompt or "")),
        len(text or ""),
        len(notes),
        len(images),
    )
    return {
        "suggestion": suggestion,
        "notes": notes,
        "model": model,
        "elapsed_ms": elapsed_ms,
    }
