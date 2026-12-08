"""The pure GGUF workflow builders: text to picture, and picture with
references.

The Mac runs ONE set of weights: a GGUF UNet that Qwen-Image 2.1 reads. The
same graph serves both jobs, and it is checked into this package as a
template (``vendor/qwen21_edit_gguf.api.json``) that is PATCHED, never built
from scratch: the template is deep-copied and only the four inputs a request
owns are changed - the prompt, the pictures, the seed and the output prefix.
The weights, the negative prompt and the sampling envelope stay exactly as
the template has them. The resolution follows the picture: an edit that
follows its first picture keeps the resolution of the template, and an edit
with a size of its own is encoded at the resolution that size asks for.

One detail the Mac patcher already proved and this one follows: the
reference pictures are the DOTTED autogrow sockets ``images.image_1`` ..
``images.image_N`` of ``TextEncodeQwenImage21``, and every one of them needs
its own ``LoadImage`` node. The template ships ONE ``LoadImage``; references
two and three ride deterministic CLONES of it.

``load_template`` is the ONE I/O helper; the translators themselves are pure.

Changes from the source, and why:

* the MLX unload graph is gone. Its old purpose and FIFO submission are the
  legacy path's business and do not cross the new boundary (build contract
  rule 17), so ``build_mlx_unload_workflow`` and its node class were dropped;
* the module names no product but this one: the graph is the same graph.
"""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from studio_mac.model_profiles import ModelProfile, Sampling, sampling_of, sigmas_for

# The node classes the native edit graph needs. Exactly one of each, or the
# template is not a Qwen-Image 2.1 edit graph at all.
UNET_CLASS = "UnetLoaderGGUF"
CACHE_CLASS = "QwenImage21Cache"
CLIP_CLASS = "CLIPLoader"
VAE_CLASS = "VAELoader"
LOAD_IMAGE_CLASS = "LoadImage"
ENCODE_CLASS = "TextEncodeQwenImage21"
SAMPLER_CLASS = "KSampler"
DECODE_CLASS = "VAEDecode"
SAVE_CLASS = "SaveImage"

#: Every class the native edit graph must carry, exactly once.
REQUIRED_CLASSES: tuple[str, ...] = (
    UNET_CLASS, CACHE_CLASS, CLIP_CLASS, VAE_CLASS, LOAD_IMAGE_CLASS,
    ENCODE_CLASS, SAMPLER_CLASS, DECODE_CLASS, SAVE_CLASS,
)

#: The reference limit of the edit engine: one to three pictures.
MAX_REFERENCES = 3

# The sampler's seed is an INT with max 2**32 - 1.
MAX_SEED = 4294967295


def load_template(path: Path) -> dict[str, Any]:
    """Read one workflow template from disk - the ONE I/O helper.

    Kept apart from the translators, which are pure, so they can be checked
    without touching the disk.
    """

    with Path(path).open("r", encoding="utf-8") as handle:
        loaded = json.load(handle)
    if not isinstance(loaded, dict):
        raise ValueError("mac edit workflow template: the template is not an object")
    return loaded


LORA_CLASS = "LoraLoaderModelOnly"
SCALE_CLASS = "ImageScaleToTotalPixels"
#: References are capped at this size before the encoder (it works at 1024 px).
REFERENCE_MEGAPIXELS = 1.0
#: The cap when the encoder works at 512 px: the references may be small.
SMALL_REFERENCE_MEGAPIXELS = 0.3
#: A pose picture only lends a body position: it is read this small.
POSE_MEGAPIXELS = 0.25
#: The mark the runner puts in the name of a staged pose picture.
POSE_MARK = "-pose"
#: The encoder resolution for a picture of at most this many megapixels.
SMALL_ENCODER_RESOLUTION = 512
#: The encoder resolution for every bigger picture.
ENCODER_RESOLUTION = 1024
#: The picture size (in megapixels) below which the encoder works small.
SMALL_OUTPUT_MEGAPIXELS = 0.4
#: Steps without the speed LoRA (the official template's value).
NO_LORA_STEPS = 25

#: How an edit takes its size.
EDIT_MATCH = "match"
EDIT_SET = "set"


def canvas_megapixels(
    *, capability: str = "t2i", engine_id: str = "", edit_size: str = EDIT_MATCH,
    width: int | None = None, height: int | None = None,
    source_size: tuple[int, int] | None = None,
) -> float:
    """Estimate the render canvas from dimensions alone, never image bytes.

    Qwen's encoder uses its 1024 resolution on a 32-pixel grid. Klein and
    Krea follow the one-megapixel reference scaler, then their latent grid.
    Completed renders use their stored artifact dimensions instead.
    """
    if width and height and not (capability == "edit" and edit_size == EDIT_MATCH):
        return width * height / 1_000_000.0
    if capability == "edit" and source_size:
        from studio_mac.families import KREA_FAMILY, QWEN_FAMILY, family_of

        family = family_of(engine_id)
        qwen = family is None or family.id == QWEN_FAMILY
        target = ENCODER_RESOLUTION ** 2 if qwen else REFERENCE_MEGAPIXELS * 1_000_000
        first, second = source_size
        scale = math.sqrt(target / (first * second))
        if qwen:
            width, height = (max(32, round(side * scale / 32) * 32) for side in source_size)
        else:
            grid = 8 if family.id == KREA_FAMILY else 16
            width, height = (max(grid, int(round(side * scale)) // grid * grid) for side in source_size)
        return width * height / 1_000_000.0
    return REFERENCE_MEGAPIXELS


def megapixels_of(reference: str, pose_megapixels: float | None) -> float:
    """How big a reference picture is read before the encoder.

    A pose picture only lends a body position: it is read small. When the
    shrink is turned off it is read like any other picture.
    """

    name = str(reference or "").rsplit("/", 1)[-1]
    if pose_megapixels is not None and POSE_MARK in name:
        return float(pose_megapixels)
    return REFERENCE_MEGAPIXELS


def encoder_resolution(width: int, height: int) -> int:
    """The resolution the text encoder works at for a picture of that size.

    A small picture is encoded small: the encoder at 1024 would make a
    512-pixel picture slower and no better.
    """

    megapixels = int(width) * int(height) / 1_000_000.0
    if megapixels <= SMALL_OUTPUT_MEGAPIXELS:
        return SMALL_ENCODER_RESOLUTION
    return ENCODER_RESOLUTION


def build_qwen21_edit_gguf_workflow(
    template: Mapping[str, Any],
    *,
    prompt: str,
    reference_images: Sequence[str],
    speed_lora: bool = True,
    seed: int,
    filename_prefix: str,
    edit_size: str = EDIT_MATCH,
    width: int | None = None,
    height: int | None = None,
    profile: ModelProfile | None = None,
    max_references: int = MAX_REFERENCES,
    pose_megapixels: float | None = POSE_MEGAPIXELS,
    lead_loras: Sequence[tuple[str, float]] = (),
) -> tuple[dict[str, Any], str]:
    """Patch the native edit template for one request. Returns (graph, save_id).

    The template is never mutated: the graph is a deep copy of it. Only the
    request's own inputs are patched - the prompt on the text encoder, the
    pictures on the LoadImage nodes, the seed on the sampler and the output
    prefix on the save node.

    ``reference_images`` holds one to three ComfyUI input filenames, in the
    order the operator picked them (Character, Pose, Outfit, Location). The
    FIRST one rides the template's own LoadImage; every further one rides a
    deterministic CLONE of it, and each is announced on the encoder through
    its own ``images.image_N`` socket. No other socket is touched: a request
    with one picture leaves the graph with exactly one LoadImage.

    ``edit_size`` says how the picture takes its size. ``match`` (the
    default) keeps the behaviour of today: the picture follows the first
    reference at the encoder's own resolution. ``set`` gives the sampler an
    empty latent of ``width`` x ``height`` instead, and the encoder works at
    the resolution that size asks for.

    ``max_references`` says how many pictures this Mac may carry in one
    edit: the model says what it can take and the operator says how many
    this Mac will do. The default is the shipped limit.

    ``pose_megapixels`` says how big a pose picture is read. None reads it
    like any other picture; the default reads it small.

    ``lead_loras`` are the LoRAs of the tools: they ride in front of the
    speed LoRA of the model, so that the fast steps of the model still
    hold. They are named by the file ComfyUI knows them by.

    Raises ValueError on a broken template, an empty reference list, too
    many references, an out-of-range seed or a size that is not there.
    """

    graph: dict[str, Any] = copy.deepcopy(dict(template))

    for class_type in REQUIRED_CLASSES:
        _only_node(graph, class_type)

    load_id, load = _only_node(graph, LOAD_IMAGE_CLASS)
    encode_id, encode = _only_node(graph, ENCODE_CLASS)
    sampler_id, sampler = _only_node(graph, SAMPLER_CLASS)
    save_id, save = _only_node(graph, SAVE_CLASS)

    references = [str(name or "").strip() for name in (reference_images or [])]
    references = [name for name in references if name]
    if not references:
        raise ValueError(
            "mac edit workflow: the edit engine needs at least one reference picture"
        )
    if len(references) > max_references:
        raise ValueError(
            f"mac edit workflow: the edit engine takes at most {max_references} "
            f"reference pictures; got {len(references)}"
        )
    if not 0 <= seed <= MAX_SEED:
        raise ValueError(
            f"mac edit workflow: seed must be between 0 and {MAX_SEED}; got {seed!r}"
        )
    if edit_size not in (EDIT_MATCH, EDIT_SET):
        raise ValueError(
            f"mac edit workflow: the size of an edit is '{edit_size}'; "
            f"it must be '{EDIT_MATCH}' or '{EDIT_SET}'"
        )
    if edit_size == EDIT_SET and (width is None or height is None):
        raise ValueError(
            "mac edit workflow: an edit with a size of its own needs a width "
            "and a height"
        )

    load_inputs = _node_inputs(load, load_id, LOAD_IMAGE_CLASS)
    encode_inputs = _node_inputs(encode, encode_id, ENCODE_CLASS)
    sampler_inputs = _node_inputs(sampler, sampler_id, SAMPLER_CLASS)
    save_inputs = _node_inputs(save, save_id, SAVE_CLASS)

    # Reference 1: the template's own LoadImage.
    load_inputs["image"] = references[0]
    encode_inputs["images.image_1"] = [load_id, 0]

    # References 2 and 3: their own LoadImage, cloned from the first one.
    taken = {str(node_id) for node_id in graph}
    for number, reference in enumerate(references[1:], start=2):
        clone_id = _free_node_id(taken)
        taken.add(clone_id)
        clone = copy.deepcopy(load)
        clone_inputs = clone.get("inputs")
        if not isinstance(clone_inputs, dict):
            raise ValueError(
                f"mac edit workflow template: the {LOAD_IMAGE_CLASS} node {load_id} "
                "has no inputs"
            )
        clone_inputs["image"] = reference
        graph[clone_id] = clone
        encode_inputs[f"images.image_{number}"] = [clone_id, 0]

    # The encoder works at the resolution the picture asks for. An edit that
    # follows its first picture keeps the resolution of the template.
    resolution = ENCODER_RESOLUTION
    if edit_size == EDIT_SET:
        resolution = encoder_resolution(int(width), int(height))
        encode_inputs["resolution"] = resolution

    # Every reference is capped before the encoder: the model works at the
    # encoder's resolution anyway, and a big phone photo cost 13 GB of swap.
    reference_megapixels = (
        SMALL_REFERENCE_MEGAPIXELS if resolution == SMALL_ENCODER_RESOLUTION
        else REFERENCE_MEGAPIXELS
    )
    for key in [k for k in encode_inputs if k.startswith("images.image_")]:
        number = int(key.rsplit("_", 1)[-1])
        name = references[number - 1] if 0 < number <= len(references) else ""
        megapixels = reference_megapixels
        if pose_megapixels is not None and POSE_MARK in name.rsplit("/", 1)[-1]:
            megapixels = min(megapixels, float(pose_megapixels))
        scale_id = _free_node_id({str(node_id) for node_id in graph})
        graph[scale_id] = {"class_type": SCALE_CLASS, "inputs": {
            "image": encode_inputs[key], "upscale_method": "lanczos",
            "megapixels": megapixels, "resolution_steps": 1}}
        encode_inputs[key] = [scale_id, 0]

    if edit_size == EDIT_SET:
        # The picture is its own size: the sampler starts from an empty
        # latent of that size instead of the one the encoder made.
        latent_id = _free_node_id({str(node_id) for node_id in graph})
        graph[latent_id] = {"class_type": "EmptyLatentImage", "inputs": {
            "width": int(width), "height": int(height), "batch_size": 1}}
        sampler_inputs["latent_image"] = [latent_id, 0]

    if not speed_lora:
        _drop_speed_lora(graph, sampler_inputs)
    for lora_name, strength in lead_loras or ():
        insert_lead_lora(
            graph,
            lora_name=lora_name,
            strength=strength,
            context="mac edit workflow: the graph",
        )
    encode_inputs["prompt"] = prompt
    sampler_inputs["seed"] = seed
    save_inputs["filename_prefix"] = filename_prefix

    if profile is not None and not (speed_lora and profile.edit_uses_template_sampler):
        # An edit that follows its picture is about the encoder's size.
        size_w = int(width) if edit_size == EDIT_SET else resolution
        size_h = int(height) if edit_size == EDIT_SET else resolution
        _apply_sampling(graph, sampler_id, encode_inputs,
                        sampling_of(profile, speed_lora=speed_lora), size_w, size_h)

    return graph, save_id


def _drop_speed_lora(graph: dict[str, Any], sampler_inputs: dict[str, Any]) -> None:
    """Speed LoRA off: drop the LoRA node, wire its model input straight through, 25 steps."""

    for lora_id in [k for k, n in graph.items() if isinstance(n, Mapping) and n.get("class_type") == LORA_CLASS]:
        upstream = graph[lora_id]["inputs"]["model"]
        for node in graph.values():
            for key, value in (node.get("inputs") or {}).items():
                if isinstance(value, list) and len(value) == 2 and str(value[0]) == str(lora_id):
                    node["inputs"][key] = upstream
        del graph[lora_id]
    sampler_inputs["steps"] = NO_LORA_STEPS


def _is_link(value: Any) -> bool:
    """Whether a value is a link to another node."""

    return isinstance(value, list) and len(value) == 2 and str(value[0]) != ""


def _sampler_node(graph: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """The node the sampler runs in: the plain one, or the one the Turbo
    schedule swaps it for."""

    found = [
        (str(node_id), node)
        for node_id, node in graph.items()
        if isinstance(node, dict)
        and node.get("class_type") in (SAMPLER_CLASS, "SamplerCustom")
    ]
    if len(found) != 1:
        raise ValueError(
            "mac edit workflow template must contain exactly one sampler; "
            f"found {len(found)}"
        )
    return found[0]


def insert_lora_chain(
    graph: dict[str, Any],
    *,
    loras: Sequence[tuple[str, float]],
    tip_inputs: dict[str, Any],
    base_inputs: dict[str, Any] | None = None,
    context: str = "the graph",
) -> None:
    """Put the operator's LoRAs into the model chain of a graph.

    One loader node per LoRA, in the order they were chosen: the first
    LoRA rides the chain that is already there, and the next one rides
    that. The node at the end of the chain then takes its model from the
    last LoRA, so that the LoRAs are the last thing before the picture is
    made.

    ``tip_inputs`` are the inputs of the node that reads the model at the
    end of the chain. ``base_inputs`` are the inputs of the node that
    starts it, when there is one: the LoRAs then go between that node and
    the tip. Without it, they go right in front of the tip.

    A graph without a LoRA is never touched by this: the caller only calls
    it when the operator chose one.
    """

    entries = [(str(name), float(strength)) for name, strength in loras or ()]
    if not entries:
        return
    model_link = tip_inputs.get("model")
    if not _is_link(model_link):
        raise ValueError(f"{context} has no model for a LoRA to ride on")
    base_link = base_inputs.get("model") if base_inputs is not None else None
    taken = {str(node_id) for node_id in graph}
    # The chain of the model, and the LoRAs that are put into it, one
    # after the other.
    current = list(base_link) if _is_link(base_link) else list(model_link)
    last_id = ""
    for lora_name, strength in entries:
        lora_id = _free_node_id(taken)
        taken.add(lora_id)
        graph[lora_id] = {"class_type": LORA_CLASS, "inputs": {
            "model": list(current),
            "lora_name": str(lora_name),
            "strength_model": float(strength)}}
        current = [lora_id, 0]
        last_id = lora_id
    if _is_link(base_link):
        # The chain ends at the tip: the LoRAs go between the two.
        base_inputs["model"] = [last_id, 0]
    else:
        tip_inputs["model"] = [last_id, 0]


def insert_lead_lora(
    graph: dict[str, Any],
    *,
    lora_name: str,
    strength: float,
    context: str = "the graph",
) -> None:
    """Put one LoRA in front of the speed LoRA of the graph.

    The speed LoRA of the model sits at the head of the chain of the
    model. A LoRA of a tool goes between the weights and that LoRA, so
    that the speed LoRA is still the last thing before the picture is
    made - and the fast steps of the model still hold.

    A graph without a speed LoRA takes the LoRA of the tool right in
    front of the head of the chain.
    """

    sampler_id, sampler = _sampler_node(graph)
    sampler_inputs = _node_inputs(
        sampler, sampler_id, str(sampler.get("class_type"))
    )
    model_link = sampler_inputs.get("model")
    if not _is_link(model_link):
        raise ValueError(f"{context} has no model for a LoRA to ride on")
    # The node that reads the model at the head of the chain: the cache
    # of the Qwen graph. The speed LoRA is the one it takes its model
    # from.
    head = graph.get(str(model_link[0]))
    head_inputs = head.get("inputs") if isinstance(head, dict) else None
    if not isinstance(head_inputs, dict):
        raise ValueError(f"{context} has no model chain for a LoRA to ride on")
    speed_link = head_inputs.get("model")
    speed_inputs = None
    if _is_link(speed_link):
        speed = graph.get(str(speed_link[0]))
        inputs = speed.get("inputs") if isinstance(speed, dict) else None
        if isinstance(inputs, dict) and _is_link(inputs.get("model")):
            speed_inputs = inputs
    insert_lora_chain(
        graph,
        loras=[(str(lora_name), float(strength))],
        tip_inputs=speed_inputs if speed_inputs is not None else head_inputs,
        base_inputs=None,
        context=context,
    )


def apply_loras(
    graph: dict[str, Any], *, loras: Sequence[tuple[str, float]]
) -> None:
    """Put the operator's LoRAs into the model chain of a Qwen graph.

    The node goes after the chain of the model: the unet, and the speed
    LoRA when it is on. The node that follows the chain - the cache of the
    Qwen graph - then takes its model from the LoRA, so that the LoRAs are
    the last thing before the picture is made.

    A graph without a LoRA is never touched by this: the caller only calls
    it when the operator chose one.
    """

    entries = [(str(name), float(strength)) for name, strength in loras or ()]
    if not entries:
        return
    sampler_id, sampler = _sampler_node(graph)
    sampler_inputs = _node_inputs(sampler, sampler_id, str(sampler.get("class_type")))
    model_link = sampler_inputs.get("model")
    if not _is_link(model_link):
        raise ValueError(
            "mac edit workflow: the graph has no model for a LoRA to ride on"
        )
    # The tip of the chain is the node the sampler reads the model from:
    # the cache of the Qwen graph. The LoRAs go between the cache and the
    # unet. A cache without a model of its own is not a tip: the LoRAs
    # then go right in front of the sampler.
    tip = graph.get(str(model_link[0]))
    cache_inputs = tip.get("inputs") if isinstance(tip, dict) else None
    tip_inputs = sampler_inputs
    base_inputs = None
    if isinstance(cache_inputs, dict) and _is_link(cache_inputs.get("model")):
        tip_inputs = cache_inputs
        base_inputs = cache_inputs
    insert_lora_chain(
        graph,
        loras=entries,
        tip_inputs=tip_inputs,
        base_inputs=base_inputs,
        context="mac edit workflow: the graph",
    )


def build_qwen21_gguf_t2i_workflow(
    template: Mapping[str, Any],
    *,
    prompt: str,
    width: int,
    height: int,
    seed: int,
    filename_prefix: str,
    speed_lora: bool = True,
    profile: ModelProfile | None = None,
) -> tuple[dict[str, Any], str]:
    """Text to picture on the same GGUF weights as the edit (one model on the Mac).

    Built from the EDIT template: the reference pictures go, the encoder gets
    no images, and the sampler starts from an empty latent of the chosen size
    (the official ComfyUI Qwen 2.1 t2i graph). Returns (graph, save_id).
    """

    graph = copy.deepcopy(dict(template))
    for node_id in [k for k, n in graph.items() if isinstance(n, Mapping) and n.get("class_type") == LOAD_IMAGE_CLASS]:
        del graph[node_id]
    encode_id, encode = _only_node(graph, ENCODE_CLASS)
    sampler_id, sampler = _only_node(graph, SAMPLER_CLASS)
    save_id, save = _only_node(graph, SAVE_CLASS)
    encode_inputs = _node_inputs(encode, encode_id, ENCODE_CLASS)
    sampler_inputs = _node_inputs(sampler, sampler_id, SAMPLER_CLASS)
    for key in [k for k in encode_inputs if k.startswith("images.")]:
        del encode_inputs[key]
    if not 0 <= seed <= MAX_SEED:
        raise ValueError(f"mac t2i workflow: seed must be between 0 and {MAX_SEED}; got {seed!r}")
    latent_id = _free_node_id({str(node_id) for node_id in graph})
    graph[latent_id] = {"class_type": "EmptyLatentImage",
                        "inputs": {"width": int(width), "height": int(height), "batch_size": 1}}
    sampler_inputs["latent_image"] = [latent_id, 0]
    if not speed_lora:
        _drop_speed_lora(graph, sampler_inputs)
    encode_inputs["prompt"] = prompt
    sampler_inputs["seed"] = seed
    _node_inputs(save, save_id, SAVE_CLASS)["filename_prefix"] = filename_prefix
    if profile is not None:
        _apply_sampling(graph, sampler_id, encode_inputs,
                        sampling_of(profile, speed_lora=speed_lora), int(width), int(height))
    elif speed_lora:
        _use_turbo_sigmas(graph, sampler_id, int(width), int(height))
    return graph, save_id


def _apply_sampling(
    graph: dict[str, Any],
    sampler_id: str,
    encode_inputs: dict[str, Any],
    sampling: Sampling,
    width: int,
    height: int,
) -> None:
    """Run the sampler the way the model profile asks."""

    if sampling.negative:
        encode_inputs["negative_prompt"] = sampling.negative
    if sampling.sigmas is None:
        graph[sampler_id]["inputs"].update({
            "steps": sampling.steps, "cfg": sampling.cfg,
            "sampler_name": sampling.sampler, "scheduler": sampling.scheduler})
        return
    _use_sigmas(graph, sampler_id, sigmas_for(sampling.sigmas, width, height),
                sampling.cfg, sampling.sampler)


#: The speed adapter's own 6-step schedule (mflux SpeedAdapterScheduler).
TURBO_SIGMA_NODES = (1.0, 0.9375, 0.875, 0.75, 0.5, 0.25)


def turbo_sigmas(width: int, height: int) -> list[float]:
    """The speed LoRA's sigmas, shifted for the picture size, ending at 0.

    Same maths as mflux: mu grows linearly with the token count (256 -> 0.5,
    8192 -> 0.9) and each node is time-shifted by exp(mu). The "simple"
    scheduler gives a different curve and mangled pictures with this LoRA.
    """

    slope = (0.9 - 0.5) / (8192 - 256)
    mu = slope * (width * height / 256) + (0.5 - slope * 256)
    shifted = [math.exp(mu) / (math.exp(mu) + (1 / s - 1)) for s in TURBO_SIGMA_NODES]
    return [round(s, 4) for s in shifted] + [0.0]


def _use_turbo_sigmas(graph: dict[str, Any], sampler_id: str, width: int, height: int) -> None:
    """Swap the KSampler for SamplerCustom on the speed LoRA's own sigmas (same node id)."""

    old = graph[sampler_id]["inputs"]
    _use_sigmas(graph, sampler_id, turbo_sigmas(width, height),
                old.get("cfg", 1.0), old.get("sampler_name", "euler"))


def _use_sigmas(
    graph: dict[str, Any], sampler_id: str, sigmas: Sequence[float], cfg: float, sampler: str
) -> None:
    """Swap the KSampler for SamplerCustom on a fixed list of sigmas (same node id)."""

    old = graph[sampler_id]["inputs"]
    taken = {str(node_id) for node_id in graph}
    sigmas_id = _free_node_id(taken)
    taken.add(sigmas_id)
    select_id = _free_node_id(taken)
    graph[sigmas_id] = {"class_type": "ManualSigmas", "inputs": {
        "sigmas": ", ".join(str(s) for s in sigmas)}}
    graph[select_id] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": sampler}}
    graph[sampler_id] = {"class_type": "SamplerCustom", "inputs": {
        "model": old["model"], "add_noise": True, "noise_seed": old["seed"], "cfg": cfg,
        "positive": old["positive"], "negative": old["negative"], "sampler": [select_id, 0],
        "sigmas": [sigmas_id, 0], "latent_image": old["latent_image"]}}


def sampler_steps(graph: Mapping[str, Any]) -> int:
    """The step count the built graph will run (the template's own value)."""

    for node in graph.values():
        if isinstance(node, Mapping) and node.get("class_type") == "ManualSigmas":
            return len(str(node["inputs"]["sigmas"]).split(",")) - 1
    for node in graph.values():
        # The FLUX.2 Klein graph carries its steps in the scheduler.
        if isinstance(node, Mapping) and node.get("class_type") == "Flux2Scheduler":
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                return 0
            try:
                return int(inputs.get("steps") or 0)
            except (TypeError, ValueError):
                return 0
    _sampler_id, sampler = _only_node(graph, SAMPLER_CLASS)
    inputs = _node_inputs(sampler, _sampler_id, SAMPLER_CLASS)
    return int(inputs.get("steps") or 0)


# -- internals ---------------------------------------------------------------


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
            "mac edit workflow template must contain exactly one "
            f"{class_type}; found {len(found)}"
        )
    return found[0]


def _node_inputs(node: Mapping[str, Any], node_id: str, class_type: str) -> dict[str, Any]:
    """The node's inputs, refusing a node that carries none."""

    inputs = node.get("inputs")
    if not isinstance(inputs, dict):
        raise ValueError(
            f"mac edit workflow template: the {class_type} node {node_id} "
            "has no inputs"
        )
    return inputs


def _free_node_id(taken: set[str]) -> str:
    """The next free node id - deterministic for a given template.

    The ids stay plain numbers, the way ComfyUI's own API format writes them,
    and they never collide with a node the template already carries.
    """

    number = 1
    while str(number) in taken:
        number += 1
    return str(number)
