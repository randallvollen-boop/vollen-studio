"""The best practice the Advisor writes for each model.

One text per model family: the words that model answers best in. They are
the shipped text of the part of the instruction the operator may edit, and
the family that owns them says so in its own spec (``families.py``).

The texts live here and not in the Advisor so that the registry of the
families can name them without the Advisor and the Advisor reading the
registry. Neither module imports the other.
"""

from __future__ import annotations

#: How the model on this Mac (Qwen-Image 2.1, 8 fast steps) is best prompted.
MODEL_RULES = (
    "Best practice for Qwen-Image 2.1 on this Mac:\n"
    "- Write natural sentences, not tag lists: the subject first, then the "
    "action, the setting, the light, then the camera and the framing.\n"
    "- For realism use photographic words: the lens, the distance, natural "
    "or practical light, skin texture, depth of field. Never add quality "
    "tags such as masterpiece, 8k, best quality or hyperrealistic.\n"
    "- The model runs without a negative prompt: say what should be there "
    "('a clean, empty background'), never a list of what should not.\n"
    "- Words to be drawn as text go in double quotes, exactly as written.\n"
    "- One clear idea per prompt; no styles that contradict each other.\n"
    "- In an edit, give one instruction, say what changes and what stays "
    "the same, and refer to every picture by its number."
)

#: How the FLUX.2 Klein model on this Mac is best prompted. It is the
#: section that goes out instead of the Qwen one when the request rides
#: the Klein model.
FLUX_MODEL_RULES = (
    "Best practice for FLUX.2 Klein on this Mac:\n"
    "- Write one clear natural-language description: the subject and its "
    "action first, then the setting, the light and the camera.\n"
    "- Klein reads long, specific prompts well; prefer concrete nouns and "
    "visible details to adjectives.\n"
    "- It runs without a negative prompt: say what should be there.\n"
    "- In an edit, say what changes and what stays, and refer to every "
    "picture by its number: image 1, image 2.\n"
    "- Words to be drawn as text go in double quotes."
)

#: How the Krea 2 model on this Mac is best prompted. It is the section
#: that goes out instead of the Qwen one when the request rides the Krea
#: model.
KREA_MODEL_RULES = (
    "Best practice for Krea 2 on this Mac:\n"
    "- Write natural, photographic sentences: subject and action, then the "
    "setting, the light and the camera.\n"
    "- Krea 2 is strong on realism and texture; name the lens, the light "
    "and the materials.\n"
    "- It runs at 8 steps without a negative prompt: say what should be "
    "there.\n"
    "- In an edit, say what changes and what stays, and refer to every "
    "picture by its number."
)
