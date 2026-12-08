"""The picture models this Mac knows, and how each one is run.

One profile is one way of making pictures: the model file, the speed LoRA
that rides it (if any) and the sampling that suits them. Every file carries
its source and its checksum, so that a model that was removed to save space
can be downloaded again and turned back on just by putting its files back.
The text encoder and the VAE are shared by every profile.

The results behind these settings are in ``docs/model-tests.md``.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelFile:
    """One weight file: where ComfyUI keeps it and where it came from.

    ``name`` is the name the file has on this Mac: ComfyUI knows it by
    that name, and it is the name the file is saved under. ``source`` is
    where the file comes from, and the file there may have another name:
    the projector of the Krea encoder is saved under the name
    ComfyUI-GGUF pairs it with, and not under the name it is published
    under.
    """

    folder: str
    name: str
    size_bytes: int
    sha256: str
    source: str

    def __post_init__(self) -> None:
        if not self.sha256.strip():
            raise ValueError(f"model file {self.name} has no sha256")


@dataclass(frozen=True)
class Sampling:
    """How a picture is sampled.

    ``sigmas`` names a fixed schedule (see ``sigmas_for``); without one the
    graph keeps a plain KSampler of ``steps`` on ``scheduler``.
    """

    sigmas: str | None
    steps: int
    cfg: float
    sampler: str
    scheduler: str = "simple"
    negative: str = ""


@dataclass(frozen=True)
class ModelProfile:
    """One model, its speed LoRA and how both are run."""

    id: str
    label: str
    unet: ModelFile
    lora: ModelFile | None
    lora_strength: float
    fast: Sampling
    full: Sampling
    #: The edit keeps the template's own KSampler instead of the sigmas.
    edit_uses_template_sampler: bool = False


TEXT_ENCODER = ModelFile(
    "text_encoders", "qwen3vl_8b_w4a8.safetensors", 6312105364,
    "7754425e55e7bea2bfde4dde59a4cc236cb44e5ee9c215ea66ef8d47012824eb",
    "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_w4a8.safetensors",
)
VAE = ModelFile(
    "vae", "qwen_image_2.1_vae_bf16.safetensors", 675509688,
    "bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9",
    "https://huggingface.co/Comfy-Org/Qwen-Image-2.1 (vae/qwen_image_2.1_vae_bf16.safetensors)",
)

#: The full, non-distilled envelope of a Qwen-Image 2.1 model (speed LoRA off).
_FULL_BASE = Sampling(None, 25, 1.0, "euler")



QWEN_TURBO_8 = ModelProfile(
    id="qwen-turbo-8",
    label="Qwen-Image 2.1 Turbo, 8 steps",
    unet=ModelFile(
        "diffusion_models", "qwen-image-2.1-turbo-Q4_K_M.gguf", 4424021152,
        "d28bd7607b3096b1348c77df4e82f3e0d39fcfafc68d23cbb8a8ee15bbb20746",
        "https://huggingface.co/abenzerps/Qwen-Image-2.1-Turbo-Quantized/resolve/main/qwen-image-2.1-turbo-Q4_K_M.gguf",
    ),
    lora=None,
    lora_strength=0.0,
    fast=Sampling("official8", 8, 1.0, "euler"),
    # A distilled model: without a speed LoRA there is nothing slower to run.
    full=Sampling("official8", 8, 1.0, "euler"),
)

PROFILES: dict[str, ModelProfile] = {QWEN_TURBO_8.id: QWEN_TURBO_8}

#: The one model this Mac runs unless the runtime file says otherwise.
DEFAULT_PROFILE_ID = QWEN_TURBO_8.id


def sampling_of(profile: ModelProfile, *, speed_lora: bool) -> Sampling:
    """The sampling a picture of this profile really runs.

    The speed LoRA rides with the render when it is wanted and the
    machine holds it: then the fast envelope of the profile is used.
    Without it the full envelope is used - the steps of the model, at
    the settings its own card names.

    This is the rule the graphs follow, and the estimator is told by
    it: a render is counted by the steps it really runs.
    """

    return profile.fast if speed_lora else profile.full


def profile_by_id(profile_id: str | None) -> ModelProfile:
    """The profile of that id, or the default one."""

    return PROFILES.get(str(profile_id or ""), PROFILES[DEFAULT_PROFILE_ID])


def profile_files(profile: ModelProfile) -> tuple[ModelFile, ...]:
    """Every file a profile needs, shared ones included."""

    files = [profile.unet, TEXT_ENCODER, VAE]
    if profile.lora is not None:
        files.append(profile.lora)
    return tuple(files)


# -- the schedules ---------------------------------------------------------


#: The official Qwen-Image-2.1-Turbo schedule, fixed for every size.
OFFICIAL8_SIGMAS = (1.0, 0.978453, 0.95418, 0.926626, 0.89508, 0.845148, 0.704534, 0.414568, 0.0)


def _mu(width: int, height: int) -> float:
    """The dynamic shift: grows linearly with the token count (256 -> 0.5, 8192 -> 0.9)."""

    slope = (0.9 - 0.5) / (8192 - 256)
    return slope * (int(width) * int(height) / 256) + (0.5 - slope * 256)


def _shift(nodes, mu: float) -> list[float]:
    return [round(math.exp(mu) / (math.exp(mu) + (1 / s - 1)), 4) for s in nodes]


def sigmas_for(kind: str, width: int, height: int) -> list[float]:
    """The sigmas of a named schedule for a picture of that size, ending at 0.

    ``official8`` is the Turbo checkpoint's fixed list.
    """

    if kind == "official8":
        return list(OFFICIAL8_SIGMAS)
    raise ValueError(f"unknown sigma schedule {kind!r}")


def apply_profile(template: Mapping[str, Any], profile: ModelProfile) -> dict[str, Any]:
    """A copy of the workflow template that loads the profile's files.

    The model, the text encoder and the VAE are named; the speed LoRA is
    named, or its node is taken out when the profile has none.
    """

    graph: dict[str, Any] = copy.deepcopy(dict(template))
    for node_id, node in list(graph.items()):
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            continue
        inputs = node["inputs"]
        if "unet_name" in inputs:
            inputs["unet_name"] = profile.unet.name
        if "clip_name" in inputs:
            inputs["clip_name"] = TEXT_ENCODER.name
        if "vae_name" in inputs:
            inputs["vae_name"] = VAE.name
        if "lora_name" in inputs and profile.lora is not None:
            inputs["lora_name"] = profile.lora.name
            inputs["strength_model"] = profile.lora_strength
    if profile.lora is None:
        for node_id in [k for k, n in graph.items()
                        if isinstance(n, dict) and "lora_name" in (n.get("inputs") or {})]:
            upstream = graph[node_id]["inputs"]["model"]
            for node in graph.values():
                for key, value in (node.get("inputs") or {}).items():
                    if isinstance(value, list) and len(value) == 2 and str(value[0]) == str(node_id):
                        node["inputs"][key] = upstream
            del graph[node_id]
    return graph
