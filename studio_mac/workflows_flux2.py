"""The FLUX.2 Klein workflow builders: text to picture, and picture with
references.

The Klein template (``vendor/flux2_klein_gguf.api.json``) is PATCHED, never
built from scratch: the template is deep-copied and only the inputs a
request owns are changed - the prompt, the pictures, the size, the seed and
the output prefix. The weights, the steps and the guidance stay exactly as
the template has them: Klein is a distilled model, so it always runs four
steps at a guidance of 1, and there is no speed LoRA to turn on or off.

An edit is the ComfyUI FLUX.2 blueprint: every reference picture is loaded,
scaled, encoded into a latent, and then hung on the conditioning - once on
the positive side and once on the negative side. The last reference of each
chain is what the guider reads.

The builders are pure: the template they are given is never mutated.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import Any

from studio_mac import workflows
from studio_mac.workflows import MAX_REFERENCES, MAX_SEED

#: The nodes of the Klein template, by the id the template gives them.
UNET_ID = "1"
VAE_ID = "3"
POSITIVE_ID = "4"
NEGATIVE_ID = "5"
LATENT_ID = "6"
SCHEDULER_ID = "7"
NOISE_ID = "9"
GUIDER_ID = "10"
SAVE_ID = "13"

#: The node classes the template carries.
LOAD_IMAGE_CLASS = "LoadImage"
SCALE_CLASS = "ImageScaleToTotalPixels"
ENCODE_CLASS = "VAEEncode"
REFERENCE_CLASS = "ReferenceLatent"
SIZE_CLASS = "GetImageSize"


def build_klein_t2i(
    template: Mapping[str, Any],
    *,
    prompt: str,
    width: int,
    height: int,
    seed: int,
    filename_prefix: str,
) -> tuple[dict[str, Any], str]:
    """Patch the Klein template for a picture from words.

    Returns (graph, save_id). The template is never mutated: the graph is a
    deep copy of it. Only the request's own inputs are patched - the prompt
    on the text encoder, the size on the latent and the scheduler, the seed
    on the noise and the output prefix on the save node.

    Raises ValueError on a broken template or an out-of-range seed.
    """

    graph: dict[str, Any] = copy.deepcopy(dict(template))
    _check_seed(seed)

    positive_inputs = _inputs_of(graph, POSITIVE_ID, "CLIPTextEncode")
    latent_inputs = _inputs_of(graph, LATENT_ID, "EmptyFlux2LatentImage")
    scheduler_inputs = _inputs_of(graph, SCHEDULER_ID, "Flux2Scheduler")
    noise_inputs = _inputs_of(graph, NOISE_ID, "RandomNoise")
    save_inputs = _inputs_of(graph, SAVE_ID, "SaveImage")

    positive_inputs["text"] = prompt
    latent_inputs["width"] = int(width)
    latent_inputs["height"] = int(height)
    # The scheduler shifts its schedule by the size of the picture, so it
    # takes the same numbers as the latent.
    scheduler_inputs["width"] = int(width)
    scheduler_inputs["height"] = int(height)
    noise_inputs["noise_seed"] = int(seed)
    save_inputs["filename_prefix"] = filename_prefix

    return graph, SAVE_ID


def build_klein_edit(
    template: Mapping[str, Any],
    *,
    prompt: str,
    reference_images: Sequence[str],
    seed: int,
    filename_prefix: str,
    edit_size: str = workflows.EDIT_MATCH,
    width: int | None = None,
    height: int | None = None,
    max_references: int = MAX_REFERENCES,
    pose_megapixels: float | None = workflows.POSE_MEGAPIXELS,
) -> tuple[dict[str, Any], str]:
    """Patch the Klein template for an edit of one to three pictures.

    Returns (graph, save_id). The template is never mutated: the graph is a
    deep copy of it.

    Every reference picture gets its own chain: the picture is loaded,
    scaled (a pose picture is read small, at a quarter of a megapixel), and
    encoded into a latent. That latent is then hung on the positive
    conditioning and on the negative conditioning, and the next reference
    hangs on the one before it. The guider reads the last reference of each
    chain.

    ``edit_size`` says how the picture takes its size. ``match`` (the
    default) follows the first reference: the size is read off that
    picture. ``set`` gives the picture a size of its own.

    ``max_references`` says how many pictures this Mac may carry in one
    edit, and ``pose_megapixels`` how big a pose picture is read. None
    reads a pose picture like any other one.

    Raises ValueError on a broken template, an empty reference list, too
    many references, an out-of-range seed or a size that is not there.
    """

    graph: dict[str, Any] = copy.deepcopy(dict(template))

    references = [str(name or "").strip() for name in (reference_images or [])]
    references = [name for name in references if name]
    if not references:
        raise ValueError(
            "mac klein edit workflow: the edit engine needs at least one "
            "reference picture"
        )
    if len(references) > max_references:
        raise ValueError(
            f"mac klein edit workflow: the edit engine takes at most "
            f"{max_references} reference pictures; got {len(references)}"
        )
    if edit_size not in (workflows.EDIT_MATCH, workflows.EDIT_SET):
        raise ValueError(
            f"mac klein edit workflow: the size of an edit is '{edit_size}'; "
            f"it must be '{workflows.EDIT_MATCH}' or '{workflows.EDIT_SET}'"
        )
    if edit_size == workflows.EDIT_SET and (width is None or height is None):
        raise ValueError(
            "mac klein edit workflow: an edit with a size of its own needs a "
            "width and a height"
        )
    _check_seed(seed)

    positive_inputs = _inputs_of(graph, POSITIVE_ID, "CLIPTextEncode")
    latent_inputs = _inputs_of(graph, LATENT_ID, "EmptyFlux2LatentImage")
    scheduler_inputs = _inputs_of(graph, SCHEDULER_ID, "Flux2Scheduler")
    noise_inputs = _inputs_of(graph, NOISE_ID, "RandomNoise")
    guider_inputs = _inputs_of(graph, GUIDER_ID, "CFGGuider")
    save_inputs = _inputs_of(graph, SAVE_ID, "SaveImage")

    taken = {str(node_id) for node_id in graph}
    positive_tail = [POSITIVE_ID, 0]
    negative_tail = [NEGATIVE_ID, 0]
    first_scaled: str | None = None

    for reference in references:
        load_id = _free_id(taken)
        graph[load_id] = {
            "class_type": LOAD_IMAGE_CLASS,
            "inputs": {"image": reference},
        }
        scale_id = _free_id(taken)
        graph[scale_id] = {
            "class_type": SCALE_CLASS,
            "inputs": {
                "image": [load_id, 0],
                "upscale_method": "lanczos",
                "megapixels": _megapixels_of(reference, pose_megapixels),
                "resolution_steps": 1,
            },
        }
        encode_id = _free_id(taken)
        graph[encode_id] = {
            "class_type": ENCODE_CLASS,
            "inputs": {"pixels": [scale_id, 0], "vae": [VAE_ID, 0]},
        }
        positive_id = _free_id(taken)
        graph[positive_id] = {
            "class_type": REFERENCE_CLASS,
            "inputs": {"conditioning": positive_tail, "latent": [encode_id, 0]},
        }
        negative_id = _free_id(taken)
        graph[negative_id] = {
            "class_type": REFERENCE_CLASS,
            "inputs": {"conditioning": negative_tail, "latent": [encode_id, 0]},
        }
        positive_tail = [positive_id, 0]
        negative_tail = [negative_id, 0]
        if first_scaled is None:
            first_scaled = scale_id

    # The guider reads the last reference of each chain.
    guider_inputs["positive"] = positive_tail
    guider_inputs["negative"] = negative_tail

    if edit_size == workflows.EDIT_SET:
        latent_inputs["width"] = int(width)
        latent_inputs["height"] = int(height)
        scheduler_inputs["width"] = int(width)
        scheduler_inputs["height"] = int(height)
    else:
        # The picture follows the first reference: its size is read off it.
        size_id = _free_id(taken)
        graph[size_id] = {
            "class_type": SIZE_CLASS,
            "inputs": {"image": [first_scaled, 0]},
        }
        latent_inputs["width"] = [size_id, 0]
        latent_inputs["height"] = [size_id, 1]
        scheduler_inputs["width"] = [size_id, 0]
        scheduler_inputs["height"] = [size_id, 1]

    positive_inputs["text"] = prompt
    noise_inputs["noise_seed"] = int(seed)
    save_inputs["filename_prefix"] = filename_prefix

    return graph, SAVE_ID


def apply_loras(
    graph: dict[str, Any], *, loras: Sequence[tuple[str, float]]
) -> None:
    """Put the operator's LoRAs into the model chain of a Klein graph.

    The node goes right after the unet: the guider reads the model from
    the LoRA, and the LoRAs are the last thing before the picture is made.

    A graph without a LoRA is never touched by this: the caller only calls
    it when the operator chose one.
    """

    entries = [(str(name), float(strength)) for name, strength in loras or ()]
    if not entries:
        return
    guider_inputs = _inputs_of(graph, GUIDER_ID, "CFGGuider")
    workflows.insert_lora_chain(
        graph,
        loras=entries,
        tip_inputs=guider_inputs,
        context="mac klein workflow template: the guider",
    )


# -- internals ---------------------------------------------------------------


def _check_seed(seed: int) -> None:
    """The seed must be one the sampler can take."""

    if not 0 <= seed <= MAX_SEED:
        raise ValueError(
            f"mac klein workflow: seed must be between 0 and {MAX_SEED}; got {seed!r}"
        )


def _megapixels_of(reference: str, pose_megapixels: float | None) -> float:
    """How big a reference picture is read before the encoder.

    A pose picture only lends a body position: it is read small. When the
    shrink is turned off it is read like any other picture.
    """

    return workflows.megapixels_of(reference, pose_megapixels)


def _inputs_of(
    graph: Mapping[str, Any], node_id: str, class_type: str
) -> dict[str, Any]:
    """The inputs of one node of the template, refusing a broken one."""

    node = graph.get(node_id)
    if not isinstance(node, dict) or node.get("class_type") != class_type:
        raise ValueError(
            f"mac klein workflow template: the node {node_id} must be a "
            f"{class_type}"
        )
    inputs = node.get("inputs")
    if not isinstance(inputs, dict):
        raise ValueError(
            f"mac klein workflow template: the {class_type} node {node_id} "
            "has no inputs"
        )
    return inputs


def _free_id(taken: set[str]) -> str:
    """The next free node id, and it is taken from then on."""

    node_id = workflows._free_node_id(taken)
    taken.add(node_id)
    return node_id
