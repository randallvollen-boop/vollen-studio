"""The starter recipes a fresh Studio Mac begins with.

Ten short chains of two or three cards. A picture is drawn from words on
the picture engine of this Mac. A clip starts from the picture before it,
so that the first frame of the clip is the picture the operator has
already seen. The reel is the one that is cut from two clips and joined
into one film.

The words are ours, written for Krea 2 (pictures) and H3 (clips): a
sentence of subject and action, then the setting, the light and the
camera for a picture; one action, one camera move and one line of sound
for a clip, and in a faceless chain the line of the narrator as well.

Five more are faceless chains: a film with a voice over it and nobody
speaking to the camera. Each has three scenes, and each scene is a
picture and the short clip made from it. The voice of the film is in the
clip itself: H3 says the line of the narrator, with the quiet sound of
the place under it. Then a join puts the three clips together, in the
order of the scenes. Every picture of a chain is in one look of styles.js,
so the recipe and the Photo edits and Animate say the same words about
the look.

The service and the engine are not written here. They are the ones this
Mac has when it starts, and they are filled in when the recipes are
seeded.
"""

from __future__ import annotations

from typing import Any

#: The engine of a picture, in the order they are tried. Krea 2 draws
#: these words best; the engine of the default profile comes next, and
#: FLUX.2 Klein is the last.
PREFERRED_PICTURE_ENGINES = ("krea", "turbo", "klein")
#: The engine of a picture made from another picture.
PREFERRED_EDIT_ENGINES = ("krea", "edit", "klein")
#: The engine of a clip.
PREFERRED_CLIP_ENGINES = ("h3",)

#: The service and the engine of a Mac that has told us nothing: the
#: picture service of this Mac with the engine of the default profile,
#: and H3 for the clips.
DEFAULT_PICTURE_SERVICE = ("local_comfy", "turbo")
DEFAULT_EDIT_SERVICE = ("local_comfy", "edit")
DEFAULT_CLIP_SERVICE = ("local_comfy", "h3")

#: What each look of a faceless chain looks like, in the words of
#: styles.js. The recipe, the Photo edits and Animate say the same thing
#: about the look, so the chain looks like the rest of the studio.
FACELESS_LOOK_PHRASES: dict[str, str] = {
    "paper collage": (
        "a paper collage: cut and torn paper layers, visible edges, "
        "taped-down pieces, soft shadows, matte paper texture"
    ),
    "hand-drawn": (
        "a hand-drawn style: ink and pencil lines, cross-hatched shading, "
        "uneven edges, warm sepia tones on textured paper"
    ),
    "flat vector": (
        "a flat vector style: clean geometric shapes, flat blocks of colour, "
        "no gradients, crisp edges, plenty of empty space"
    ),
    "dark documentary": (
        "a dark documentary style: low light, hard shadows, muted colour "
        "with one warm accent, film grain, plain reportage framing"
    ),
    "cinematic": (
        "a cinematic style: film-still framing, shallow focus, soft light "
        "through the air, rich colour, careful framing"
    ),
}

#: The scenes of a faceless chain, in the order they are told.
SCENE_WORDS: tuple[str, ...] = ("one", "two", "three")

#: The five faceless chains: the niche, the look of its pictures, the
#: voice of its narrator, the three scenes and the line each scene says.
FACELESS_CHAINS: tuple[dict[str, Any], ...] = (
    {
        "name": "Faceless: history mystery",
        "look": "dark documentary",
        "narrator": "A low, steady narrator's voice",
        "scenes": (
            {
                "scene": (
                    "A lighthouse keeper stands at a window on a dark night "
                    "with one hand on the lamp switch. The room is bare, with "
                    "a coat on a hook and a log book open on the desk."
                ),
                "light": (
                    "One small oil lamp lights the desk and leaves the rest "
                    "of the room in shadow."
                ),
                "camera": "Shot on a 35 mm lens.",
                "clip": (
                    "One take. The camera pushes in slowly on the log book "
                    "while the keeper keeps his hand on the lamp switch. The "
                    "flame dips once and comes back."
                ),
                "ambient": "a quiet room, wind against the glass",
                "voice": (
                    "The story begins in 1908, when a lighthouse keeper wrote "
                    "that the light was on, and every other man in the village "
                    "said it was dark."
                ),
            },
            {
                "scene": (
                    "An open log book lies on a wooden desk, its pages "
                    "covered in tight handwriting with one line struck "
                    "through. A brass key and a folded telegram sit beside "
                    "it."
                ),
                "light": (
                    "A low desk lamp throws the shadow of the page across "
                    "the wood."
                ),
                "camera": "Shot on an 85 mm lens.",
                "clip": (
                    "One take. The camera drifts slowly across the page and "
                    "stops on the struck-through line. The paper does not "
                    "move and the lamp light stays the same."
                ),
                "ambient": "paper settling, a clock in the next room",
                "voice": (
                    "His log book was sent to London to be read. It came back "
                    "with one page missing."
                ),
            },
            {
                "scene": (
                    "A stone lighthouse stands on a black rock in a rough "
                    "sea, its lamp dark. Low cloud hangs over the water and "
                    "spray blows across the wall."
                ),
                "light": (
                    "Cold daylight leaks through the cloud and the tower is "
                    "nearly the colour of the sea."
                ),
                "camera": "Shot on a 24 mm lens.",
                "clip": (
                    "One take. The camera rises slowly up the tower while "
                    "the spray blows past. The lamp at the top stays dark."
                ),
                "ambient": "wind, waves on the rock",
                "voice": (
                    "The lamp of the tower has been dark ever since."
                ),
            },
        ),
    },
    {
        "name": "Faceless: nature facts",
        "look": "hand-drawn",
        "narrator": "A warm, clear narrator's voice",
        "scenes": (
            {
                "scene": (
                    "A single birch tree stands in an open field of long "
                    "grass, its white bark marked with dark scars, with a "
                    "few fence posts running away behind it."
                ),
                "light": (
                    "Soft morning light comes through the leaves and the "
                    "shadow of the tree lies long on the grass."
                ),
                "camera": "Shot on a 50 mm lens.",
                "clip": (
                    "One take. The camera pushes in slowly on the birch trunk "
                    "while the leaves move in the wind. The ink lines stay the "
                    "same."
                ),
                "ambient": "wind in the leaves, a bird calling",
                "voice": (
                    "A birch tree in a field is not on its own. Under the "
                    "ground, its roots meet the roots of the trees around it."
                ),
            },
            {
                "scene": (
                    "The ground is cut open like a drawing in a book, and the "
                    "roots of the tree run through the dark soil and join the "
                    "roots of two other trees."
                ),
                "light": (
                    "Warm light falls across the cut of the earth and the "
                    "roots stand out against the dark soil."
                ),
                "camera": "Shot on a 35 mm lens.",
                "clip": (
                    "One take. The camera drifts slowly along the line of "
                    "roots under the tree, and a thin line of sugar moves "
                    "along them."
                ),
                "ambient": "soil underfoot, water in the ground",
                "voice": (
                    "They pass food and water through the soil. Some of that "
                    "food is sugar, made in the leaves."
                ),
            },
            {
                "scene": (
                    "Two trees stand side by side on a low rise, their crowns "
                    "meeting in the middle, with the whole hillside drawn in "
                    "fine lines behind them."
                ),
                "light": (
                    "Low evening light comes through both crowns and the air "
                    "between the trees turns warm."
                ),
                "camera": "Shot on an 85 mm lens.",
                "clip": (
                    "One take. The camera rises slowly from the roots to the "
                    "crowns of the two trees and holds there. The leaves keep "
                    "moving."
                ),
                "ambient": "leaves rustling, a distant bell",
                "voice": (
                    "The sugar travels down the trunk and into the roots, to "
                    "feed them."
                ),
            },
        ),
    },
    {
        "name": "Faceless: space",
        "look": "flat vector",
        "narrator": "A calm, measured narrator's voice",
        "scenes": (
            {
                "scene": (
                    "A large yellow circle sits in the middle of a wide pale "
                    "blue field, with small flat discs of different sizes set "
                    "around it at even distances. There is a lot of empty "
                    "space between the shapes."
                ),
                "light": (
                    "Even light with no shadow at all, and a flat background "
                    "with no gradient."
                ),
                "camera": "Shot on a 50 mm lens.",
                "clip": (
                    "One take. The camera pulls back slowly and the small "
                    "discs spread further apart in the empty space. The "
                    "shapes stay flat and the colours do not change."
                ),
                "ambient": "a low hum",
                "voice": (
                    "The Sun holds more than a million Earths inside it, and "
                    "it is a star like all the others in the sky."
                ),
            },
            {
                "scene": (
                    "A small blue circle sits at the lower left of the frame "
                    "with a thin line of light running up to the large yellow "
                    "circle in the far corner. The rest of the frame is empty "
                    "pale space."
                ),
                "light": (
                    "Bright even light with no shadow, and one flat colour "
                    "behind everything."
                ),
                "camera": "Shot on an 85 mm lens.",
                "clip": (
                    "One take. The camera follows the thin line of light from "
                    "the small blue circle to the large yellow circle. The "
                    "line stays the same width."
                ),
                "ambient": "a soft tone that travels",
                "voice": (
                    "It is the only one close enough to keep us warm."
                ),
            },
            {
                "scene": (
                    "A large yellow circle is half in light and half in "
                    "shadow, with one clean straight edge between the two "
                    "halves, and a row of small blocks of colour below it."
                ),
                "light": (
                    "Flat light on one half of the circle and clean shadow on "
                    "the other, with nothing else in the frame."
                ),
                "camera": "Shot on a 35 mm lens.",
                "clip": (
                    "One take. The camera turns slowly around the large "
                    "circle while the straight edge between the light and "
                    "the shadow slides across it."
                ),
                "ambient": "a slow ticking",
                "voice": (
                    "It turns on its side once every twenty-five days, and "
                    "its light takes eight minutes to reach the Earth."
                ),
            },
        ),
    },
    {
        "name": "Faceless: money tips",
        "look": "paper collage",
        "narrator": "A plain, friendly narrator's voice",
        "scenes": (
            {
                "scene": (
                    "A plain wooden table seen from above, with a paper cup "
                    "of coffee, a folded receipt and a bank card laid out on "
                    "it. The table is made of torn paper layers, and the edge "
                    "of every piece is visible."
                ),
                "light": (
                    "Soft daylight falls across the papers and each torn edge "
                    "throws a small shadow."
                ),
                "camera": "Shot from above, on a 35 mm lens.",
                "clip": (
                    "One take. The camera drifts slowly over the papers while "
                    "a torn receipt lifts a little at one corner and settles "
                    "again. The light does not change."
                ),
                "ambient": "paper rustling, a cup put down",
                "voice": (
                    "Most people lose money in the same three places: a "
                    "subscription they never use, and a fee they never read."
                ),
            },
            {
                "scene": (
                    "Three jars stand side by side, each cut from a different "
                    "piece of coloured paper, with a small paper label taped "
                    "to the front of each one. A few coins lie flat on the "
                    "table beside them."
                ),
                "light": (
                    "Even light from above with soft shadows under the jars, "
                    "and the tape dull rather than shiny."
                ),
                "camera": "Shot straight on, on an 85 mm lens.",
                "clip": (
                    "One take. The camera pushes in slowly on the three jars "
                    "while one of the paper labels lifts at its corner and "
                    "settles back."
                ),
                "ambient": "a label peeling, glass on a table",
                "voice": (
                    "The third is money left in an account that earns nothing."
                ),
            },
            {
                "scene": (
                    "A hand holds a pencil over an open notebook on the same "
                    "table, with a list of short lines written on the page and "
                    "a torn strip of paper marking one of them. The hand and "
                    "the page are cut from paper too."
                ),
                "light": (
                    "Warm light from a lamp falls on the page, and the paper "
                    "of the hand is the same colour as the paper of the "
                    "table."
                ),
                "camera": "Shot from above, on a 50 mm lens.",
                "clip": (
                    "One take. The camera moves slowly across the list as the "
                    "pencil marks one line and the hand stops."
                ),
                "ambient": "a pencil on paper, a page turning",
                "voice": (
                    "Write down what went out over the last three months, then "
                    "ask which of it you would miss."
                ),
            },
        ),
    },
    {
        "name": "Faceless: motivation",
        "look": "cinematic",
        "narrator": "A quiet, warm narrator's voice",
        "scenes": (
            {
                "scene": (
                    "A small wooden desk stands by a window at first light, "
                    "with a closed notebook, a cold cup of tea and an alarm "
                    "clock turned away from the room. The chair is empty."
                ),
                "light": (
                    "Soft light comes through the window and moves slowly "
                    "across the desk."
                ),
                "camera": "Shot on a 50 mm lens.",
                "clip": (
                    "One take. The camera drifts slowly across the desk while "
                    "the light moves over the notebook and the steam lifts "
                    "from the cup."
                ),
                "ambient": "a room at dawn, a bird outside",
                "voice": (
                    "Nobody starts well. The first run of anything is clumsy, "
                    "and the people you admire were clumsy too."
                ),
            },
            {
                "scene": (
                    "A pair of worn running shoes stands alone on a path of "
                    "wet grass, with long grass either side and a low mist "
                    "over the field behind them."
                ),
                "light": (
                    "Early light comes low from the left and the mist takes "
                    "hold of it."
                ),
                "camera": "Shot on an 85 mm lens.",
                "clip": (
                    "One take. The camera pushes in slowly on the shoes while "
                    "the grass moves in the wind and the mist thins. The "
                    "light stays low."
                ),
                "ambient": "grass moving, wind",
                "voice": (
                    "The only difference is that they went back the next "
                    "morning."
                ),
            },
            {
                "scene": (
                    "A long straight road runs away between hedges towards a "
                    "low sun, with tyre tracks in the mud and a single bird "
                    "crossing the sky above the field."
                ),
                "light": (
                    "The low sun lights the road from the far end and the "
                    "hedges stay dark in the foreground."
                ),
                "camera": "Shot on a 24 mm lens.",
                "clip": (
                    "One take. The camera rises slowly over the road towards "
                    "the sun while the bird crosses the sky and the hedges "
                    "move below."
                ),
                "ambient": "wind in the hedges, a bird",
                "voice": (
                    "Skill is not a thing you find. It is a thing you repeat "
                    "until it stops being hard."
                ),
            },
        ),
    },
)

#: The ten short chains of the starter list, as plain data: a name and
#: the cards of the chain.
_SHORT_RECIPES: tuple[dict[str, Any], ...] = (
    {
        "name": "Product ad",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "Studio picture",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A tin of coffee standing upright in the middle of a plain "
                        "pale grey studio background. A large soft box lights it "
                        "from the left and a soft shadow lies under it. The tin "
                        "is in sharp focus and the plain label is clean and even. "
                        "Shot on an 85 mm lens."
                    ),
                    "width": 1024,
                    "height": 1024,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "picture",
                "title": "In the kitchen",
                "request": {
                    "capability": "edit",
                    "prompt": (
                        "Keep the tin of coffee of image 1 exactly as it is: the "
                        "same shape, the same plain label, the same colour. Put "
                        "it on a scrubbed wooden kitchen table by a window, with "
                        "a white cup beside it. Warm morning light falls from "
                        "the left and the grain of the wood shows. Shot on a "
                        "35 mm lens."
                    ),
                },
                "inputs": [{"role": "reference_image", "from_card": "card-1"}],
            },
            {
                "card_id": "card-3",
                "type": "clip",
                "title": "Slow move",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. The camera drifts slowly to the right around "
                        "the tin of coffee and closes in a little. The tin stays "
                        "still on the table and the light on it does not change. "
                        "Warm morning light from the window.\n"
                        "Sound: a quiet kitchen, a fridge humming in the next "
                        "room, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "768x768",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-2"}],
            },
        ],
    },
    {
        "name": "Social post",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "The post",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A square poster for a coffee shop: a flat red circle in "
                        "the middle of a plain cream background, with a white cup "
                        "of coffee held up from the right. Bright even light and "
                        "no shadow on the wall. Flat, clean shapes, seen straight "
                        "on."
                    ),
                    "width": 1024,
                    "height": 1024,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "clip",
                "title": "The story",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. The camera pushes in slowly on the red circle "
                        "as the cup of coffee lifts a little higher. The shapes "
                        "stay flat and the light does not change.\n"
                        "Sound: a soft whoosh as the cup lifts, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "768x1344",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-1"}],
            },
        ],
    },
    {
        "name": "Food with steam",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "The bowl",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A bowl of tomato soup on a scrubbed wooden table, seen "
                        "from directly above. Chopped parsley and a swirl of "
                        "cream sit on the surface. Warm window light falls across "
                        "the table from the left and the grain of the wood shows "
                        "through. Shot on a 50 mm lens, the whole bowl in focus."
                    ),
                    "width": 1216,
                    "height": 832,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "clip",
                "title": "The steam",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. Steam rises from the bowl in thin slow curls "
                        "and the cream on the soup moves very slightly. The "
                        "camera pushes in a little over five seconds. The warm "
                        "light from the window stays the same.\n"
                        "Sound: a quiet kitchen, a clock ticking far away, no "
                        "music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "1344x768",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-1"}],
            },
        ],
    },
    {
        "name": "Logo reveal",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "The mark",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A simple logo mark in the middle of a dark charcoal "
                        "background: a white circle made of two clean arcs. "
                        "Shapes only, flat and even, with sharp edges and strong "
                        "contrast. Even light from the front, seen straight on."
                    ),
                    "width": 1216,
                    "height": 832,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "clip",
                "title": "The reveal",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. The two arcs draw themselves in as a thin line "
                        "of light, then the light goes out and the white mark "
                        "settles on the dark background. The camera does not "
                        "move.\n"
                        "Sound: a low soft hum that rises and fades away, no "
                        "music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "1344x768",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-1"}],
            },
        ],
    },
    {
        "name": "Album cover",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "The cover",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "Square album cover art: one lit window in a dark brick "
                        "wall at night, warm light spilling onto the pavement "
                        "below. Deep blue shadows and a single warm rectangle of "
                        "light. A little grain in the sky. The window in the "
                        "middle, seen straight on."
                    ),
                    "width": 1024,
                    "height": 1024,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "clip",
                "title": "The loop",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. The light in the window flickers very slightly "
                        "and the shadows on the pavement move a little. The camera "
                        "drifts sideways in a slow loop.\n"
                        "Sound: distant traffic, a low warm hum, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "768x768",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-1"}],
            },
        ],
    },
    {
        "name": "Storyboard",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "Wide shot",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A small harbour at dawn: a wooden boat on the water, low "
                        "mist over the surface and a row of cottages along the "
                        "far side. Cold blue light with a thin band of warm "
                        "light on the horizon. Seen from the shore, the whole "
                        "scene in focus. Shot on a 24 mm lens."
                    ),
                    "width": 1216,
                    "height": 832,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "picture",
                "title": "Medium shot",
                "request": {
                    "capability": "edit",
                    "prompt": (
                        "Keep the harbour of image 1 exactly as it is: the same "
                        "boat, the same mist, the same cottages, the same cold "
                        "light. Change the framing only. Move in to a medium "
                        "shot of the boat, so that the boat fills the left half "
                        "of the frame and the cottages are soft behind it. Shot "
                        "on a 50 mm lens."
                    ),
                },
                "inputs": [{"role": "reference_image", "from_card": "card-1"}],
            },
            {
                "card_id": "card-3",
                "type": "picture",
                "title": "Close-up",
                "request": {
                    "capability": "edit",
                    "prompt": (
                        "Keep the harbour of image 1 exactly as it is: the same "
                        "boat, the same mist, the same cold light. Change the "
                        "framing only. A close-up of the wet rope of the boat in "
                        "the foreground, with the harbour behind it out of focus. "
                        "Shot on an 85 mm lens."
                    ),
                },
                "inputs": [{"role": "reference_image", "from_card": "card-1"}],
            },
        ],
    },
    {
        "name": "Character sheet",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "The character",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A full-length character design of a young woman in a "
                        "long green coat, standing straight and still with her "
                        "hands at her sides. Plain light grey background, even "
                        "soft light, the whole figure from head to boots in "
                        "frame. Clean simple drawing with clear outlines."
                    ),
                    "width": 832,
                    "height": 1216,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "picture",
                "title": "The scene",
                "request": {
                    "capability": "edit",
                    "prompt": (
                        "Keep the character of image 1 exactly as she is: the "
                        "same face, the same hair, the same green coat, the same "
                        "height and build. Put her on a railway platform at "
                        "dusk, waiting, with the lamps of a train behind her. "
                        "The light is cold and comes from the lamps. Full "
                        "length, seen straight on."
                    ),
                },
                "inputs": [{"role": "reference_image", "from_card": "card-1"}],
            },
            {
                "card_id": "card-3",
                "type": "clip",
                "title": "She moves",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. The woman shifts her weight, turns her head "
                        "towards the train and takes two steps forward. The "
                        "camera moves in slowly. The lamps behind her stay the "
                        "same.\n"
                        "Sound: a train brake hissing far off, wind on the "
                        "platform, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "768x1344",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-2"}],
            },
        ],
    },
    {
        "name": "Room tour",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "The room",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A wide view of a living room: a linen sofa, a low "
                        "wooden table, a tall plant by the window and a rug on a "
                        "pale wooden floor. Bright natural light fills the room "
                        "from the left. Everything is tidy and the space feels "
                        "open. Shot on a 24 mm lens, the whole room in focus."
                    ),
                    "width": 1216,
                    "height": 832,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "clip",
                "title": "The walk through",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. The camera glides slowly forward through the "
                        "room towards the window, passing the table on the left. "
                        "Nothing in the room moves and the light stays the "
                        "same.\n"
                        "Sound: a quiet room, a bird outside, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "1344x768",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-1"}],
            },
        ],
    },
    {
        "name": "Fashion look",
        "cards": [
            {
                "card_id": "card-1",
                "type": "picture",
                "title": "The look",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        "A fashion photograph of a model in a long cream coat "
                        "over wide black trousers, standing still with one hand "
                        "in a pocket. Plain pale grey studio background, soft "
                        "light from the front left, the whole figure from head "
                        "to shoes in frame. Shot on an 85 mm lens."
                    ),
                    "width": 832,
                    "height": 1216,
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "clip",
                "title": "The walk",
                "request": {
                    "capability": "i2v",
                    "prompt": (
                        "One take. The model walks slowly towards the camera, two "
                        "or three steps, and the hem of the coat swings with each "
                        "step. The camera stays low and still. The soft light "
                        "does not change.\n"
                        "Sound: soft steps on a studio floor, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "768x1344",
                },
                "inputs": [{"role": "start_frame", "from_card": "card-1"}],
            },
        ],
    },
    {
        "name": "Travel reel",
        "cards": [
            {
                "card_id": "card-1",
                "type": "clip",
                "title": "The wide shot",
                "request": {
                    "capability": "t2v",
                    "prompt": (
                        "Vertical short, one take. A wide view of a harbour town "
                        "at golden hour: white houses on the hill and fishing "
                        "boats on the water. The camera drifts slowly sideways. "
                        "Warm low sun, long shadows across the quay.\n"
                        "Sound: gulls, water against the stone, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "768x1344",
                },
                "inputs": [],
            },
            {
                "card_id": "card-2",
                "type": "clip",
                "title": "The detail",
                "request": {
                    "capability": "t2v",
                    "prompt": (
                        "Vertical short, one take. A close view of a fishing net "
                        "and coils of rope on the wet stone quay, the harbour "
                        "soft behind. The camera moves slowly forward. Warm low "
                        "sun glints on the wet stone.\n"
                        "Sound: water lapping, rope creaking, no music."
                    ),
                    "video_duration_s": 5,
                    "video_resolution": "768x1344",
                },
                "inputs": [],
            },
            {
                "card_id": "card-3",
                "type": "join",
                "title": "The reel",
                "request": {},
                "inputs": [
                    {"role": "source_video", "from_card": "card-1"},
                    {"role": "source_video", "from_card": "card-2"},
                ],
            },
        ],
    },
)


def _clip_words(narrator: str, scene: dict[str, Any]) -> str:
    """The words of one clip: the take, the voice, and the place.

    H3 says the line of the narrator and keeps the quiet sound of the
    place under it. The voice of the film is in the clip itself, so it
    needs no card of its own.
    """

    return (
        f"{scene['clip']}\n"
        f"{narrator} says: \"{scene['voice']}\"\n"
        f"Sound: {scene['ambient']}, under the voice, no music."
    )


def _faceless_recipe(chain: dict[str, Any]) -> dict[str, Any]:
    """One faceless chain, as the cards of a recipe.

    Three scenes, and each scene is a picture and the short clip made from
    it. The voice of the film is in the clip itself: H3 says the line of
    the narrator of the chain, with the quiet sound of the place under it.
    Then the join puts the three clips together, in the order of the
    scenes.
    """

    look = str(chain["look"])
    phrase = FACELESS_LOOK_PHRASES[look]
    narrator = str(chain["narrator"])
    cards: list[dict[str, Any]] = []
    for number, scene in enumerate(chain["scenes"], start=1):
        word = SCENE_WORDS[number - 1]
        picture_id = f"card-{number * 2 - 1}"
        clip_id = f"card-{number * 2}"
        cards.append(
            {
                "card_id": picture_id,
                "type": "picture",
                "title": f"Scene {word}",
                "request": {
                    "capability": "t2i",
                    "prompt": (
                        f"{scene['scene']} {scene['light']} "
                        f"The look is {phrase}. {scene['camera']}"
                    ),
                    "width": 1344,
                    "height": 768,
                },
                "inputs": [],
            }
        )
        cards.append(
            {
                "card_id": clip_id,
                "type": "clip",
                "title": f"Scene {word} in motion",
                "request": {
                    "capability": "i2v",
                    "prompt": _clip_words(narrator, scene),
                    "video_duration_s": 10,
                    "video_resolution": "1344x768",
                },
                "inputs": [{"role": "start_frame", "from_card": picture_id}],
            }
        )
    cards.append(
        {
            "card_id": "card-7",
            "type": "join",
            "title": "The film",
            "request": {},
            "inputs": [
                {"role": "source_video", "from_card": "card-2"},
                {"role": "source_video", "from_card": "card-4"},
                {"role": "source_video", "from_card": "card-6"},
            ],
        }
    )
    return {"name": str(chain["name"]), "cards": cards}


#: The starter list of a fresh Mac: the ten short chains and the five
#: faceless ones.
STARTER_RECIPES: tuple[dict[str, Any], ...] = _SHORT_RECIPES + tuple(
    _faceless_recipe(chain) for chain in FACELESS_CHAINS
)


def engines_of(registry: Any) -> dict[str, tuple[str, str]]:
    """The service and the engine of this Mac, by capability.

    A Mac that draws its pictures on another machine keeps that machine's
    engine; a Mac that draws them at home keeps its own. H3 makes the
    clips. A Mac that has told us nothing falls back to the service of
    this Mac.
    """

    return {
        "t2i": _engine_for(
            registry, "t2i", PREFERRED_PICTURE_ENGINES, DEFAULT_PICTURE_SERVICE
        ),
        "edit": _engine_for(
            registry, "edit", PREFERRED_EDIT_ENGINES, DEFAULT_EDIT_SERVICE
        ),
        "i2v": _engine_for(
            registry, "i2v", PREFERRED_CLIP_ENGINES, DEFAULT_CLIP_SERVICE
        ),
        "t2v": _engine_for(
            registry, "t2v", PREFERRED_CLIP_ENGINES, DEFAULT_CLIP_SERVICE
        ),
    }


def _engine_for(
    registry: Any,
    capability: str,
    preferred: tuple[str, ...],
    fallback: tuple[str, str],
) -> tuple[str, str]:
    """The service and the engine that do this work on this Mac."""

    try:
        connectors = registry.public_connectors()
    except Exception:  # noqa: BLE001 - a registry that cannot answer is not a stop
        return fallback
    for engine_id in preferred:
        for connector in connectors:
            if _publishes(connector, capability, engine_id):
                return (connector.id, engine_id)
    for connector in connectors:
        engine_id = _first_proven(connector, capability)
        if engine_id is not None:
            return (connector.id, engine_id)
    return fallback


def _publishes(connector: Any, capability: str, engine_id: str) -> bool:
    """Whether this service offers that work with that engine, ready to run."""

    if str(connector.state) != "active" or not connector.configured:
        return False
    for entry in connector.capabilities:
        if str(entry.id) != capability:
            continue
        for engine in entry.engines:
            if str(engine.id) == engine_id and engine.proven:
                return True
    return False


def _first_proven(connector: Any, capability: str) -> str | None:
    """The first engine of this service that is ready to run, if there is one."""

    if str(connector.state) != "active" or not connector.configured:
        return None
    for entry in connector.capabilities:
        if str(entry.id) != capability:
            continue
        for engine in entry.engines:
            if engine.proven:
                return str(engine.id)
    return None


def starter_cards(
    recipe: dict[str, Any], engines: dict[str, tuple[str, str]]
) -> list[dict[str, Any]]:
    """The cards of one starter, with the service and the engine of this Mac.

    A join is made on this Mac and names no service of its own.
    """

    cards: list[dict[str, Any]] = []
    for card in recipe["cards"]:
        request = dict(card["request"])
        service = engines.get(str(request.get("capability") or ""))
        if service is not None:
            request["connector_id"], request["engine_id"] = service
        cards.append(
            {
                "card_id": str(card["card_id"]),
                "type": str(card["type"]),
                "title": str(card["title"]),
                "request": request,
                "inputs": [dict(item) for item in card["inputs"]],
            }
        )
    return cards


def starter_names() -> tuple[str, ...]:
    """The names of the starters, in the order they are seeded."""

    return tuple(str(starter["name"]) for starter in STARTER_RECIPES)
