"""The one-picture character sheet: a whole sheet of views in ONE render.

The card of a person is normally drawn one pose at a time, and the poses
are laid out on a sheet afterwards. This is the other way round: one
render draws the whole sheet at once, with a sheet of skeletons as the
guide. The skeleton sheet is the pose picture of image 1 and the person
is image 2, and the model puts the person of image 2 into the poses of
image 1.

The rules of the tool live here, and nowhere else:

* the LoRA that draws the sheet: the PoseStudio LoRA of the picture
  service, at its own strength, in front of the speed LoRA of the model
  - so that the sheet is drawn in the eight steps of the fast model;
* the words: the ones that ask for the sheet, and the ones the operator
  added to them;
* the size: the published landscape size that is closest to the shape of
  the pose sheets - a size that is not published is never invented;
* and the two things that must be true before a sheet may be made: the
  LoRA is on this Mac, and the model that draws is the one the LoRA was
  made for.
"""

from __future__ import annotations

from typing import Any, Sequence

from studio_mac import families
from studio_mac import sizes
from studio_mac.models import JobSubmitRequest, LeadLoraUse, ReferenceInput
from studio_mac.workflows import EDIT_SET

#: The name ComfyUI knows the LoRA of the pose sheets by. The file lives
#: in the loras folder of the picture service, and it is not one of the
#: LoRAs of the operator: it belongs to the tool.
POSESTUDIO_LORA = "VNCCS_QI2_PoseStudioV1.1.safetensors"

#: How hard the LoRA of the pose sheets pushes.
POSESTUDIO_STRENGTH = 1.0

#: The words that ask for the sheet of five views.
SHEET_PROMPT = (
    "Draw the characters from image2, use the poses of image1. draw the "
    "exact same character in all 5 views. ensure each view is perfectly "
    "aligned. black background."
)

#: The words for one pose picture, including a mannequin made by Pose Maker.
SINGLE_POSE_PROMPT = (
    "Draw the character from image2 in the pose of image1. keep the "
    "character of image2 exactly. black background."
)

#: Why the sheet may not be made, when the LoRA is not on this Mac.
MISSING_LORA_REASON = "Needs the PoseStudio LoRA in the ComfyUI loras folder."

#: Why the sheet may not be made, when the model that would draw it is
#: not the one the LoRA was made for.
WRONG_MODEL_REASON = "Needs Qwen Image 2.1 on this Mac."

#: The shape of the pose sheets: five figures side by side, wide.
SHEET_SHAPE = (1536, 1024)

#: The folder of the picture service that keeps the LoRAs.
LORA_FOLDER = "loras"


def sheet_prompt(words: str = "", *, stock_sheet: bool = True) -> str:
    """The words of a sheet: the ones of the tool, and the ones of the
    operator at the end of them.

    The words of the operator are the last thing of the sentence, so that
    they are the last thing the picture is drawn from.
    """

    base = SHEET_PROMPT if stock_sheet else SINGLE_POSE_PROMPT
    extra = " ".join(str(words or "").split())
    if not extra:
        return base
    return f"{base} {extra}"


def sheet_size(table: Sequence[Any]) -> tuple[int, int]:
    """The size of a sheet: the published landscape size that is closest
    to the shape of the pose sheets.

    Only the sizes the engine publishes are used. The sheet follows the
    table of the engine, the way every other picture of this Mac does,
    and a size that is not published is never invented here.
    """

    wanted = SHEET_SHAPE[0] / SHEET_SHAPE[1]
    best: tuple[int, int] | None = None
    gap = 0.0
    for size in table or ():
        if str(getattr(size, "shape", "") or "") != "landscape":
            continue
        width = int(getattr(size, "width", 0) or 0)
        height = int(getattr(size, "height", 0) or 0)
        if width < 1 or height < 1:
            continue
        this = abs(width / height - wanted)
        if best is None or this < gap:
            best = (width, height)
            gap = this
    if best is not None:
        return best
    # The engine publishes no landscape size: the size of the table of
    # this Mac is used, which is a size this Mac knows.
    fallback = sizes.size_of("landscape", "standard")
    if fallback is None:
        raise ValueError("character sheet: this Mac has no landscape size")
    return int(fallback[0]), int(fallback[1])


def lora_is_there(names: Sequence[str] | None) -> bool:
    """Whether the LoRA of the pose sheets is on the picture service.

    None means the service did not answer: the file may well be there,
    and the studio does not say that it is not.
    """

    if names is None:
        return True
    return POSESTUDIO_LORA in {str(name) for name in names}


def model_is_right(engine_id: str | None) -> bool:
    """Whether the model that would draw the sheet is the one the LoRA
    was made for.

    The LoRA of the pose sheets is a LoRA of the Qwen model: it rides
    that model and no other one.
    """

    family = families.family_of(engine_id, fallback=None)
    if family is None:
        return False
    return family.id == families.QWEN_FAMILY


def availability(engine_id: str | None, lora_names: Sequence[str] | None) -> tuple[bool, str]:
    """Whether a sheet may be made on this Mac, and why it may not.

    The model comes first: the LoRA is made for one model, and a sheet
    that another model would draw is not a sheet at all.
    """

    if not model_is_right(engine_id):
        return False, WRONG_MODEL_REASON
    if not lora_is_there(lora_names):
        return False, MISSING_LORA_REASON
    return True, ""


def build_sheet_request(
    *,
    engine_id: str,
    connector_id: str,
    character: ReferenceInput,
    pose_sheet: ReferenceInput,
    words: str = "",
    stock_sheet: bool = True,
    width: int,
    height: int,
    tool_id: str = "ref_card",
    fast: bool = True,
) -> JobSubmitRequest:
    """The one edit job that draws a sheet or follows one pose picture.

    The pose sheet comes first, so that it is image 1, and the person
    comes second, so that it is image 2: the pose is read from image 1
    and the character is kept from image 2.

    The sheet is read whole: it is a guide, and a guide that is read
    small is a guide that says nothing.

    The size is set, not followed: the sheet has the shape of the pose
    sheets, and not the shape of the picture of the person.
    """

    return JobSubmitRequest(
        tool_id=tool_id,
        connector_id=connector_id,
        capability="edit",
        prompt=sheet_prompt(words, stock_sheet=stock_sheet),
        engine_id=engine_id,
        width=int(width),
        height=int(height),
        edit_size=EDIT_SET,
        references=[pose_sheet, character],
        # The guide is read whole: the field is set, and set to nothing.
        pose_megapixels=None,
        # Fast: the speed LoRA rides and the model takes its few steps.
        # Off: the model takes its full steps, as the PoseStudio LoRA
        # was made for.
        speed_lora=bool(fast),
        # The LoRA of the pose sheets rides in front of the speed LoRA.
        lead_loras=[
            LeadLoraUse(name=POSESTUDIO_LORA, strength=POSESTUDIO_STRENGTH)
        ],
    )
