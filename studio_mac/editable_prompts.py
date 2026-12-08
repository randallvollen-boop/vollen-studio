"""The shipped text which an administrator may replace.

The catalog is deliberately plain: it is the single allow-list for the
settings API and for every runtime lookup.  Defaults are obtained from the
modules which own their behaviour, so an empty override is exactly the old
path.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Mapping


@dataclass(frozen=True)
class PromptItem:
    id: str
    group: str
    label: str
    default: str
    hint: str = ""


@lru_cache(maxsize=1)
def catalog() -> tuple[PromptItem, ...]:
    """All editable prompt text, in the order Admin presents it."""

    from studio_mac import advisor, advisor_rules, describe
    from studio_mac.api.agent import SYSTEM_PROMPT

    advisor_items = (
        ("advisor.answer.picture", "Picture answer", advisor.ANSWER_FORMAT),
        ("advisor.answer.video", "Video answer", advisor.VIDEO_ANSWER_FORMAT),
        ("advisor.rules", "General rules", advisor.DEFAULT_RULES),
        ("advisor.model.qwen21", "Qwen-Image 2.1 best practice", advisor_rules.MODEL_RULES),
        ("advisor.model.flux2_klein", "FLUX.2 Klein best practice", advisor_rules.FLUX_MODEL_RULES),
        ("advisor.model.krea2", "Krea 2 best practice", advisor_rules.KREA_MODEL_RULES),
        ("advisor.model.video", "Video best practice", advisor.VIDEO_MODEL_RULES),
        ("advisor.model.unknown", "Unknown picture engine guidance", advisor.UNKNOWN_MODEL_RULES),
        ("advisor.advanced", "Advanced craft", advisor.ADVANCED_RULES),
        *((f"advisor.mode.{key}", f"{key.replace('_', ' ').title()} mode", value)
          for key, value in advisor.MODE_RULES.items()),
        *((f"advisor.video_task.{key}", f"{key.replace('_', ' ').title()} video task", value)
          for key, value in advisor.VIDEO_TASK_RULES.items()),
        *((f"advisor.style.{key}", f"{key.title()} style", value)
          for key, value in advisor.STYLE_RULES.items()),
        *((f"advisor.level.{key}", f"{key.title()} level", value)
          for key, value in advisor.LEVEL_RULES.items()),
        ("advisor.picture_rules", "Picture rules", advisor.PICTURE_RULES),
        ("advisor.shape_rules", "Shape rules", advisor.SHAPE_RULES),
        ("advisor.edit_rule", "Edit rule", advisor.EDIT_RULE),
    )
    describe_items = (
        ("describe.image", "Image description", describe.DESCRIBE_PROMPT, ""),
        ("describe.direction_lead", "Direction lead", "The operator asks you to focus on this: ", ""),
    )
    recipe_items = (
        ("recipe.cloud_replace", "Cloud replace", "Replace [[target]] in the clip with the person in the picture. [[prompt]]"),
        ("recipe.photo.style", "Photo edits · style", "Redraw this photo in [[style]]."),
        ("recipe.photo.style_keep", "Photo edits · style preserve", "Keep the same people, faces, poses and composition."),
        ("recipe.photo.expression", "Photo edits · expression", "Change only the facial expression of the person so their expression is [[expression]], looking natural."),
        ("recipe.photo.expression_keep", "Photo edits · expression preserve", "Keep the same person, face shape, hair, clothing, pose, lighting, background and framing."),
        ("recipe.photo.box", "Photo edits · redo box", "Redraw this part of the picture: [[words]]. Match the lighting, colours, grain and perspective of the picture so it blends in."),
        ("recipe.photo.hair", "Photo edits · hair", "Change only the hair colour to [[colour]], natural and even, keeping the same hairstyle, length and texture."),
        ("recipe.photo.hair_keep", "Photo edits · hair preserve", "Keep the same person, face, clothing, pose, lighting, background and framing."),
        ("recipe.photo.remove", "Photo edits · remove", "Remove the [[object]] from the picture and fill that area naturally so it matches its surroundings. Change nothing else."),
        ("recipe.photo.restore", "Photo edits · restore", "Restore this old photograph: remove scratches, dust, creases and noise, and sharpen soft detail[[colourise]]."),
        ("recipe.photo.restore_colourise", "Photo edits · colourise", ", then colourise it with natural, period-appropriate colours"),
        ("recipe.photo.restore_keep", "Photo edits · restore preserve", "Keep the same people, faces, composition and framing."),
        ("recipe.photo.extra", "Photo edits · extra", "Also: [[words]]."),
        ("recipe.photo.keep_exception", "Photo edits · preserve exception", ", apart from the changes above."),
        ("recipe.photo.custom_style", "Photo edits · custom style", "a [[style]] style"),
    )
    return tuple(PromptItem(item[0], "Advisor", item[1], item[2]) for item in advisor_items) + tuple(
        PromptItem(item[0], "Describe", item[1], item[2], item[3]) for item in describe_items
    ) + (PromptItem("agent.system", "Agent", "System prompt", SYSTEM_PROMPT),) + tuple(
        PromptItem(item[0], "Recipes", item[1], item[2], "Use [[token]] placeholders where shown.")
        for item in recipe_items
    )


def by_id() -> Mapping[str, PromptItem]:
    return {item.id: item for item in catalog()}


def default_prompt(prompt_id: str) -> str:
    item = by_id().get(prompt_id)
    if item is None:
        raise KeyError(prompt_id)
    return item.default


def effective_prompt(overrides: Mapping[str, str] | None, prompt_id: str) -> str:
    default = default_prompt(prompt_id)
    value = (overrides or {}).get(prompt_id)
    return str(value) if isinstance(value, str) and value.strip() else default


def render(template: str, **values: object) -> str:
    """Fill catalog recipe placeholders; unknown placeholders remain visible."""
    text = template
    for key, value in values.items():
        text = text.replace("[[" + key + "]]", str(value))
    return text
