"""The Krea 2 workflow builders: text to picture, and picture with
references.

The Krea 2 template (``vendor/krea2_gguf.api.json``) is PATCHED, never
built from scratch: the template is deep-copied and only the inputs a
request owns are changed - the prompt, the pictures, the size, the seed
and the output prefix. The weights and the graph stay exactly as the
template has them.

A picture from words is the plain Krea 2 graph: eight steps, a guidance
of 1, and no negative prompt (the model ignores it at that guidance).

An edit is the Krea 2 native reference path, the reference path: every
reference picture is loaded and read small, the pictures ride the
in-context encoder of the model (``TextEncodeQwenImageEditPlus``), and the
first picture is also encoded into a latent and hung on the positive
conditioning (``VAEEncode`` -> ``ReferenceLatent``). The edit runs more
steps than a picture from words: twelve, at a guidance of 2.5.

The builders are pure: the template they are given is never mutated.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import Any

from studio_mac import workflows
from studio_mac.workflows import (
    EDIT_MATCH,
    EDIT_SET,
    MAX_REFERENCES,
    MAX_SEED,
    POSE_MEGAPIXELS,
    megapixels_of,
)

#: The node classes the template carries.
UNET_CLASS = "UnetLoaderGGUF"
CLIP_CLASS = "CLIPLoaderGGUF"
VAE_CLASS = "VAELoader"
TEXT_CLASS = "CLIPTextEncode"
LATENT_CLASS = "EmptyLatentImage"
SAMPLER_CLASS = "KSampler"
DECODE_CLASS = "VAEDecode"
SAVE_CLASS = "SaveImage"

#: The node classes an edit adds.
LOAD_IMAGE_CLASS = "LoadImage"
SCALE_CLASS = "ImageScaleToTotalPixels"
ENCODE_CLASS = "TextEncodeQwenImageEditPlus"
VAE_ENCODE_CLASS = "VAEEncode"
REFERENCE_CLASS = "ReferenceLatent"
SIZE_CLASS = "GetImageSize"

#: The steps of a picture from words.
T2I_STEPS = 8
#: The guidance of a picture from words: the model ignores the negative.
T2I_CFG = 1.0
#: The steps of an edit (the reference settings).
EDIT_STEPS = 12
#: The guidance of an edit (the reference settings).
EDIT_CFG = 2.5
#: The sampler and the schedule of both.
SAMPLER_NAME = "euler"
SCHEDULER_NAME = "simple"


def build_krea2_t2i(
    template: Mapping[str, Any],
    *,
    prompt: str,
    width: int,
    height: int,
    seed: int,
    filename_prefix: str,
) -> tuple[dict[str, Any], str]:
    """Patch the Krea 2 template for a picture from words.

    Returns (graph, save_id). The template is never mutated: the graph is a
    deep copy of it. Only the request's own inputs are patched - the prompt
    on the text encoder, the size on the latent, the seed on the sampler and
    the output prefix on the save node.

    Raises ValueError on a broken template or an out-of-range seed.
    """

    graph: dict[str, Any] = copy.deepcopy(dict(template))
    _check_seed(seed)

    sampler_id, sampler = _only_node(graph, SAMPLER_CLASS)
    sampler_inputs = _node_inputs(sampler, sampler_id, SAMPLER_CLASS)
    positive_inputs = _inputs_of_source(graph, sampler_inputs, "positive", TEXT_CLASS)
    negative_inputs = _inputs_of_source(graph, sampler_inputs, "negative", TEXT_CLASS)
    latent_inputs = _inputs_of_source(graph, sampler_inputs, "latent_image", LATENT_CLASS)
    save_id, save = _only_node(graph, SAVE_CLASS)
    save_inputs = _node_inputs(save, save_id, SAVE_CLASS)

    positive_inputs["text"] = prompt
    negative_inputs["text"] = ""
    latent_inputs["width"] = int(width)
    latent_inputs["height"] = int(height)
    # The sampling of a picture from words: eight steps, a guidance of one
    # and no negative prompt.
    sampler_inputs["steps"] = T2I_STEPS
    sampler_inputs["cfg"] = T2I_CFG
    sampler_inputs["sampler_name"] = SAMPLER_NAME
    sampler_inputs["scheduler"] = SCHEDULER_NAME
    sampler_inputs["seed"] = int(seed)
    save_inputs["filename_prefix"] = filename_prefix

    return graph, save_id


def build_krea2_edit(
    template: Mapping[str, Any],
    *,
    prompt: str,
    reference_images: Sequence[str],
    seed: int,
    filename_prefix: str,
    edit_size: str = EDIT_MATCH,
    width: int | None = None,
    height: int | None = None,
    max_references: int = MAX_REFERENCES,
    pose_megapixels: float | None = POSE_MEGAPIXELS,
) -> tuple[dict[str, Any], str]:
    """Patch the Krea 2 template for an edit of one to three pictures.

    Returns (graph, save_id). The template is never mutated: the graph is a
    deep copy of it.

    The positive conditioning is the in-context encoder of the model: it
    takes the prompt and the pictures, and it needs the VAE. The first
    picture is also encoded into a latent, and that latent is hung on the
    positive conditioning: it is the strongest lever the model has for
    keeping the same person.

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
            "mac krea2 edit workflow: the edit engine needs at least one "
            "reference picture"
        )
    if len(references) > max_references:
        raise ValueError(
            f"mac krea2 edit workflow: the edit engine takes at most "
            f"{max_references} reference pictures; got {len(references)}"
        )
    if edit_size not in (EDIT_MATCH, EDIT_SET):
        raise ValueError(
            f"mac krea2 edit workflow: the size of an edit is '{edit_size}'; "
            f"it must be '{EDIT_MATCH}' or '{EDIT_SET}'"
        )
    if edit_size == EDIT_SET and (width is None or height is None):
        raise ValueError(
            "mac krea2 edit workflow: an edit with a size of its own needs a "
            "width and a height"
        )
    _check_seed(seed)

    sampler_id, sampler = _only_node(graph, SAMPLER_CLASS)
    sampler_inputs = _node_inputs(sampler, sampler_id, SAMPLER_CLASS)
    positive_id = _source_of(sampler_inputs, "positive")
    negative_id = _source_of(sampler_inputs, "negative")
    latent_id = _source_of(sampler_inputs, "latent_image")
    save_id, save = _only_node(graph, SAVE_CLASS)
    save_inputs = _node_inputs(save, save_id, SAVE_CLASS)
    decode_id, decode = _only_node(graph, DECODE_CLASS)
    decode_inputs = _node_inputs(decode, decode_id, DECODE_CLASS)
    # The text encoder of the model and the VAE it decodes with.
    clip_id = _source_of(_node_inputs(graph[positive_id], positive_id, TEXT_CLASS), "clip")
    vae_id = _source_of(decode_inputs, "vae")

    taken = {str(node_id) for node_id in graph}

    # The positive conditioning is the in-context encoder from here on.
    encode_inputs: dict[str, Any] = {
        "clip": [clip_id, 0],
        "prompt": prompt,
        "vae": [vae_id, 0],
    }
    graph[positive_id] = {"class_type": ENCODE_CLASS, "inputs": encode_inputs}

    scaled: list[str] = []
    for number, reference in enumerate(references, start=1):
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
                "megapixels": megapixels_of(reference, pose_megapixels),
                "resolution_steps": 1,
            },
        }
        encode_inputs[f"image{number}"] = [scale_id, 0]
        scaled.append(scale_id)

    # The first picture is also a latent: it is what keeps the same person.
    latent_encode_id = _free_id(taken)
    graph[latent_encode_id] = {
        "class_type": VAE_ENCODE_CLASS,
        "inputs": {"pixels": [scaled[0], 0], "vae": [vae_id, 0]},
    }
    reference_id = _free_id(taken)
    graph[reference_id] = {
        "class_type": REFERENCE_CLASS,
        "inputs": {
            "conditioning": [positive_id, 0],
            "latent": [latent_encode_id, 0],
        },
    }
    sampler_inputs["positive"] = [reference_id, 0]

    # The negative stays an empty prompt: the model does not use it.
    negative_inputs = _node_inputs(graph[negative_id], negative_id, TEXT_CLASS)
    negative_inputs["text"] = ""

    # The sampling of a reference edit is its own.
    sampler_inputs["steps"] = EDIT_STEPS
    sampler_inputs["cfg"] = EDIT_CFG
    sampler_inputs["sampler_name"] = SAMPLER_NAME
    sampler_inputs["scheduler"] = SCHEDULER_NAME

    latent_inputs = _node_inputs(graph[latent_id], latent_id, LATENT_CLASS)
    if edit_size == EDIT_SET:
        latent_inputs["width"] = int(width)
        latent_inputs["height"] = int(height)
    else:
        # The picture follows the first reference: its size is read off it.
        size_id = _free_id(taken)
        graph[size_id] = {
            "class_type": SIZE_CLASS,
            "inputs": {"image": [scaled[0], 0]},
        }
        latent_inputs["width"] = [size_id, 0]
        latent_inputs["height"] = [size_id, 1]

    sampler_inputs["seed"] = int(seed)
    save_inputs["filename_prefix"] = filename_prefix

    return graph, save_id


def apply_loras(
    graph: dict[str, Any], *, loras: Sequence[tuple[str, float]]
) -> None:
    """Put the operator's LoRAs into the model chain of a Krea 2 graph.

    The node goes right after the unet: the sampler reads the model from
    the LoRA, and the LoRAs are the last thing before the picture is made.
    A Krea 2 LoRA rides the model only - the text encoder is not touched.

    A graph without a LoRA is never touched by this: the caller only calls
    it when the operator chose one.
    """

    entries = [(str(name), float(strength)) for name, strength in loras or ()]
    if not entries:
        return
    sampler_id, sampler = _only_node(graph, SAMPLER_CLASS)
    sampler_inputs = _node_inputs(sampler, sampler_id, SAMPLER_CLASS)
    workflows.insert_lora_chain(
        graph,
        loras=entries,
        tip_inputs=sampler_inputs,
        context="mac krea2 workflow template: the sampler",
    )


# -- internals ---------------------------------------------------------------


def _check_seed(seed: int) -> None:
    """The seed must be one the sampler can take."""

    if not 0 <= seed <= MAX_SEED:
        raise ValueError(
            f"mac krea2 workflow: seed must be between 0 and {MAX_SEED}; "
            f"got {seed!r}"
        )


def _only_node(graph: Mapping[str, Any], class_type: str) -> tuple[str, dict[str, Any]]:
    """The one node of ``class_type``, and its id.

    A missing node and a duplicated node are both a broken template.
    """

    found = [
        (str(node_id), node)
        for node_id, node in graph.items()
        if isinstance(node, dict) and node.get("class_type") == class_type
    ]
    if len(found) != 1:
        raise ValueError(
            f"mac krea2 workflow template must contain exactly one "
            f"{class_type}; found {len(found)}"
        )
    return found[0]


def _node_inputs(
    node: Mapping[str, Any], node_id: str, class_type: str
) -> dict[str, Any]:
    """The inputs of one node of the template, refusing a broken one."""

    inputs = node.get("inputs")
    if not isinstance(inputs, dict):
        raise ValueError(
            f"mac krea2 workflow template: the {class_type} node {node_id} "
            "has no inputs"
        )
    return inputs


def _source_of(inputs: Mapping[str, Any], name: str) -> str:
    """The node an input is linked to."""

    link = inputs.get(name)
    if not (isinstance(link, list) and len(link) == 2 and str(link[0]) != ""):
        raise ValueError(
            f"mac krea2 workflow template: the input '{name}' is not a link"
        )
    return str(link[0])


def _inputs_of_source(
    graph: Mapping[str, Any],
    inputs: Mapping[str, Any],
    name: str,
    class_type: str,
) -> dict[str, Any]:
    """The inputs of the node an input is linked to."""

    node_id = _source_of(inputs, name)
    node = graph.get(node_id)
    if not isinstance(node, dict) or node.get("class_type") != class_type:
        raise ValueError(
            f"mac krea2 workflow template: the node {node_id} must be a "
            f"{class_type}"
        )
    return _node_inputs(node, node_id, class_type)


def _free_id(taken: set[str]) -> str:
    """The next free node id, and it is taken from then on."""

    node_id = workflows._free_node_id(taken)
    taken.add(node_id)
    return node_id
