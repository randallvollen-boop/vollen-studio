"""The example prompts a fresh Studio Mac starts with."""

from __future__ import annotations

import json
from pathlib import Path

EXAMPLE_PROMPTS: tuple[dict[str, str], ...] = (
    {"name": "Example: Portrait", "prompt": "A studio portrait of a person in soft window light, neutral background, sharp focus."},
    {"name": "Example: Product shot", "prompt": "A ceramic mug on a plain wooden table, soft studio lighting and a clean background."},
    {"name": "Example: Landscape", "prompt": "A wide mountain valley at sunrise, mist in the low ground, soft warm light."},
    {"name": "Example: City street at night", "prompt": "A quiet city street after rain, wet pavement reflecting neon signs, cinematic lighting."},
    {"name": "Example: Food", "prompt": "A bowl of fresh soup on a rustic table, herbs on top, warm natural light."},
    {"name": "Example: Interior", "prompt": "A sunlit living room with a linen sofa, wooden floor and a large plant by the window."},
    {"name": "Example: Pet", "prompt": "A tabby cat sitting on a windowsill, looking outside, soft daylight and shallow depth of field."},
    {"name": "Example: Still life", "prompt": "A still life of oranges, a glass jug and a folded cloth on a table, warm side light."},
    {"name": "Example: Architecture", "prompt": "A modern concrete house with tall windows, photographed in late afternoon light."},
    {"name": "Example: Fantasy scene", "prompt": "A floating stone island with waterfalls and small trees, glowing runes and drifting clouds."},
)

#: The prompts this Mac ships with for the work of the cards and the poses.
#: They are the one-render way of the two: a picture in, a sheet out.
#: They are seeded on their own, so that a Mac that already holds
#: prompts of its own gets them too - and a prompt of the operator that
#: carries the same name is never touched.
CARD_POSE_EXAMPLE_PROMPTS: tuple[dict[str, str], ...] = (
    {
        "name": "Reference sheet from mannequins",
        "prompt": (
            "Make a reference sheet of the person in image 1 in the poses of "
            "the mannequins in image 2: the same layout, the same number of "
            "figures, each figure in the pose of the mannequin in the same "
            "place. Keep the face, hair, skin tone, body shape and clothing "
            "of image 1 in every figure. A plain light-grey studio "
            "background, even soft light, full body, the same scale for "
            "every figure."
        ),
    },
    {
        "name": "Mannequin reference sheet",
        "prompt": (
            "Turn every figure in image 1 into a smooth, plain light-grey "
            "mannequin in exactly the same pose and place: no face details, "
            "no hair, no clothes. Keep the layout, the number of figures "
            "and their scale. A plain light background, even soft light."
        ),
    },
)

#: The note that says where the Shorts prompts came from. The Prompts
#: screen shows it beside the name, so the shelf can be found.
SHORTS_NOTE = "Shorts"

#: The Shorts shelf: eight prompts for a vertical short. Each one is a
#: single clip for the clip tool. The hook lands in the first second, one
#: action carries the shot, and the camera, the light and the sound are
#: named in words.
SHORTS_PROMPTS: tuple[dict[str, str], ...] = (
    {
        "name": "Quiet money habits",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second a handful of coins "
            "drops onto a kitchen table and spreads out. The woman who dropped "
            "them keeps her eyes on the phone in her other hand and talks to "
            "it, then sits down without stopping. The camera stays low and "
            "close on the table, then rises to her face as she settles. Soft "
            "grey morning light from one window. Sound: the coins on wood, "
            "her voice close to the phone, a fridge humming in the next room."
        ),
    },
    {
        "name": "What the first year taught me",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second a hand holds a small "
            "card up to the lens, the number 412 written on it in thick "
            "marker. The card comes down and a young man in a heavy jacket is "
            "there at a wooden desk, talking to the camera and turning the "
            "card once in his fingers. The camera holds a medium shot and "
            "pushes in a little. Cool blue-grey light from one side, a warm "
            "desk lamp on the other. Sound: his voice, close and level, the "
            "card scratching on the desk."
        ),
    },
    {
        "name": "Five ways to plan a party",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second a match strikes and "
            "a candle catches. A woman in a cardigan leans over the flame, "
            "blows it out gently and goes on talking to the camera. The "
            "camera is close to the candle at first and pulls back to a "
            "medium shot of her at the table. Low golden light through the "
            "window. Sound: the strike, the soft puff, her voice, and glasses "
            "clinking in the next room."
        ),
    },
    {
        "name": "How the Colosseum worked",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second a stone arch fills "
            "the frame and the camera moves forward through it into a bright "
            "arena. A woman in a tan jacket stands low in the frame and talks "
            "to the camera while the stone keeps sliding behind her. One slow "
            "move, no cuts. Deep blue sky above, warm low sunlight on the "
            "stone. Sound: her voice, wind moving across the arena, birds far "
            "above."
        ),
    },
    {
        "name": "A warm film look in one move",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second a clip is already "
            "playing on a laptop screen, warm and golden. A hand drags one "
            "preset onto the timeline and the whole picture changes colour in "
            "a single move. The camera stays over the shoulder, close on the "
            "screen, then drifts down to the hand. Warm tungsten light from a "
            "desk lamp. Sound: the click of the trackpad, a soft hiss from "
            "the speakers."
        ),
    },
    {
        "name": "Two tricks for better drawings",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second a pencil is drawing "
            "the outline of a jug on paper and the line is still moving. A man "
            "in a hoodie turns the page of his sketchbook to show the same "
            "jug under a square grid, then taps the grid twice with one "
            "finger. The camera stays close over his shoulder and follows his "
            "hand. Low warm light from one lamp, the rest of the room dim. "
            "Sound: pencil on paper, the page turning, a quiet room."
        ),
    },
    {
        "name": "Light on a mosaic and a window",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second daylight slides "
            "across a red and white floor mosaic. The camera tilts up from the "
            "floor to a stained glass window in the same wall, where a red "
            "lotus glows and the light comes down into the room. A woman "
            "stands to one side and speaks to the camera without moving from "
            "her place. Sunlight from the window, deep shadow around it. "
            "Sound: her voice, a draught in the room, pigeons outside."
        ),
    },
    {
        "name": "Choosing a tattoo artist",
        "kind": "video",
        "prompt": (
            "Vertical short, one take. In the first second a pencil draws the "
            "outline of a design on a page. The hand stops and turns the page "
            "to show the finished line work. A man in a green cap sits in a "
            "dim studio and talks to the camera, his hands folded. The camera "
            "holds a close shot and stays still. Warm lamplight, deep shadow "
            "behind him. Sound: his voice, a low hum in the room, pencil on "
            "paper."
        ),
    },
)

#: The starters of the old studio, kept word for word. The file is the
#: truth about them: it is read, never retyped here.
#:
#: A build that does not ship the file - the public export does not - holds
#: no starters of the old studio, and says nothing about the file.
OLD_STUDIO_FILE = Path(__file__).with_name("examples_old_studio.json")

#: The note that says where these prompts came from. The Prompts screen
#: shows it beside the name.
OLD_STUDIO_NOTE = "Old studio"

#: The kinds of starter a prompt may be: a picture made from words, or a
#: clip made from words.
OLD_STUDIO_KINDS = ("picture", "video")

#: What a saved prompt may make: a picture or a clip. The shelf of the
#: prompts tells the two apart, and the clip tool only takes the clips.
PRESET_KINDS = ("picture", "video")


def prompt_kind(value: object) -> str:
    """The kind of a saved prompt, read from anything that names one.

    A clip is a video and everything else is a picture: the word of a
    starter of the old studio may say "clip" as well as "video", and
    both mean the same thing here.
    """

    text = str(value or "").strip().lower()
    return "video" if text in ("video", "clip") else "picture"


def old_studio_examples() -> tuple[dict[str, object], ...]:
    """The starters of the old studio, as they are written down.

    Each one says what it is - a picture or a clip - and which modes of
    the clip tool may use it. A starter that names no mode is a prompt of
    the library only: it is never offered as a starter of the clip tool.

    A build that does not ship the file holds none of them: the answer is
    empty, and the file is never named.
    """

    if not OLD_STUDIO_FILE.is_file():
        return ()
    try:
        raw = json.loads(OLD_STUDIO_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    if not isinstance(raw, list):
        return ()
    found: list[dict[str, object]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        prompt = str(entry.get("prompt") or "")
        kind = prompt_kind(entry.get("kind"))
        if not name or not prompt:
            continue
        modes = entry.get("modes")
        wanted = [str(item) for item in modes] if isinstance(modes, list) else []
        found.append(
            {
                "name": name,
                "prompt": prompt,
                "kind": kind,
                "modes": wanted,
                "source": str(entry.get("source") or ""),
            }
        )
    return tuple(found)
