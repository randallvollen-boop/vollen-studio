"""The model families this Mac knows.

A family is one model and the engines that ride it: the files it needs, the
workflow template that draws with it, and the rules the Advisor writes for
it. Qwen-Image 2.1 is the family this Mac has always run; FLUX.2 Klein 4B
is the second one - a distilled model that runs in four steps and needs no
speed LoRA - and Krea 2 is the third.

ADDING A MODEL FAMILY

Three things, and nothing else:

1. a ``FamilySpec`` entry in ``FAMILIES`` below - everything that is
   family-specific lives in that one entry: the engines, the files, the
   template, the builders, the sampling, the Advisor rules, the estimate
   factor, the LoRA markers and the reasons the family says when it is not
   here;
2. the workflow template, vendored under ``studio_mac/vendor/`` - the graph
   the family draws with, patched and never built from scratch;
3. a builder module - ``studio_mac/workflows_<family>.py`` - with one
   function for a picture from words and one for an edit.

Nothing else is touched: the connector, the estimates, the Advisor, the
LoRA library, the registry and the Settings screen all read the spec.

The files of a family are the ones ComfyUI must hold before the family may
be used. A family whose files are not on the picture service is still
shown: it is shown as unavailable, and it says where the files come from
and where they are to be installed.

A family may also be run in more than one size: Small, Medium or Full.
Every size is a set of files, and only the sizes whose files are known
here are written down - a size that cannot be named is left out rather
than guessed. The size a machine should use is the advice of
``machine_advice.py``, and it is never shown as installed.

Three numbers say how many reference pictures an edit may carry: the
model says what it can take, the engine says what it publishes, and the
operator says how many the render machine will do. The limit is the smallest
of the three, and ``effective_max_refs`` is the one place that says so. An
operator who has said nothing gets the shipped three pictures, never the
number of the model.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Callable

from studio_mac.advisor_rules import FLUX_MODEL_RULES, KREA_MODEL_RULES, MODEL_RULES
from studio_mac.config import Settings
from studio_mac.limits import ABSOLUTE_MAX_REFERENCES
from studio_mac.machine_advice import (
    FULL,
    FULL_MEMORY_GB,
    MEDIUM,
    MEDIUM_MEMORY_GB,
    SMALL,
    SMALL_MEMORY_GB,
)
from studio_mac.model_profiles import (
    ModelFile,
    ModelProfile,
    QWEN_TURBO_8,
    TEXT_ENCODER,
    VAE,
    profile_by_id,
    profile_files,
)
from studio_mac.workflows import (
    EDIT_MATCH,
    POSE_MEGAPIXELS,
    apply_loras as apply_qwen_loras,
    build_qwen21_edit_gguf_workflow,
    build_qwen21_gguf_t2i_workflow,
)
from studio_mac.workflows_flux2 import apply_loras as apply_flux2_loras
from studio_mac.workflows_flux2 import build_klein_edit, build_klein_t2i
from studio_mac.workflows_krea2 import apply_loras as apply_krea_loras
from studio_mac.workflows_krea2 import build_krea2_edit, build_krea2_t2i

#: The files of the FLUX.2 Klein family: the smallest pair that is safe on
#: this Mac. The unet is a GGUF file and the text encoder is a GGUF file
#: too (MPS has no fp8), so both are loaded through the GGUF loaders.
KLEIN_FILES: tuple[ModelFile, ...] = (
    ModelFile(
        "diffusion_models", "flux-2-klein-4b-Q4_K_M.gguf", 2604311104,
        "0b25d143c8469b342bc5af3bce92b783bf6b0636d285f7b2f75e38af63af9a15",
        "https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/a09d5bb51ac4000ccd9643d10e9db3ed14200508/flux-2-klein-4b-Q4_K_M.gguf",
    ),
    ModelFile(
        "text_encoders", "Qwen3-4B-Q4_K_M.gguf", 2497281312,
        "f6f851777709861056efcdad3af01da38b31223a3ba26e61a4f8bf3a2195813a",
        "https://huggingface.co/unsloth/Qwen3-4B-GGUF/resolve/22c9fc8a8c7700b76a1789366280a6a5a1ad1120/Qwen3-4B-Q4_K_M.gguf",
    ),
    ModelFile(
        "vae", "flux2-vae.safetensors", 336213556,
        "d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5",
        "https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors",
    ),
)

#: The files of the Krea 2 family. The unet is a GGUF file and the text
#: encoder is a GGUF file too: the Mac GPU has no fp8, so an NVIDIA card's fp8
#: encoder is not used here. The mmproj file is the projector of the
#: encoder: ComfyUI-GGUF finds it next to the text encoder on its own.
#:
#: It finds it by its name. The loader reads the name of the text
#: encoder without its quant suffix, in lower case
#: ("qwen3-vl-4b-instruct"), and takes the projector whose own name
#: carries it. So the projector is saved under that name and not under
#: the name it has at its source: a projector called "mmproj-F16.gguf"
#: is never found, and the family stays unusable.
KREA_FILES: tuple[ModelFile, ...] = (
    ModelFile(
        "diffusion_models", "Krea-2-Turbo-Q4_K_S-4.27bpw.gguf", 6840259616,
        "aed789ae9aa361aa8775bec16da647898d39b2cbbab8e15d35664e5778869c12",
        "https://huggingface.co/byteshape/Krea-2-Turbo-GGUF/resolve/086f4b961740a430c8799cdf8441dc3bea57a47a/Krea-2-Turbo-Q4_K_S-4.27bpw.gguf",
    ),
    ModelFile(
        "text_encoders", "Qwen3-VL-4B-Instruct-Q4_K_M.gguf", 2497282336,
        "d4dcd426bfba75752a312b266b80fec8136fbaca13c62d93b7ac41fa67f0492b",
        "https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/Qwen3-VL-4B-Instruct-Q4_K_M.gguf",
    ),
    ModelFile(
        "text_encoders", "Qwen3-VL-4B-Instruct-mmproj-F16.gguf", 836180640,
        "1b9f4e92f0fbda14d7d7b58baed86039b8a980fe503d9d6a9393f25c0028f1fc",
        "https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/mmproj-F16.gguf",
    ),
    ModelFile(
        "vae", "qwen_image_vae.safetensors", 253806246,
        "a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f",
        "https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/1f12b17be14c89b026c51a91d67c32f84bb047bc/split_files/vae/qwen_image_vae.safetensors",
    ),
)


@dataclass(frozen=True)
class TierFile:
    """One file of a size tier: the name the picture service knows it by.

    A file that this repo does not pin carries no hash and no size: the
    studio says then that it does not know how big the file is, and it
    never offers it as a download. The ``source`` is then the place the
    file list of the model is published, and not the file itself.
    """

    folder: str
    name: str
    size_bytes: int | None = None
    sha256: str = ""
    source: str = ""


@dataclass(frozen=True)
class FamilyTier:
    """One size of a family: Small, Medium or Full.

    ``size`` is the plain word the screen shows ("Small") and ``label``
    the full name ("Small (Q4 GGUF)"). ``files`` are the files the size
    means, ``approx_gb`` the room they take on the disk and
    ``min_memory_gb`` the memory of the machine the size needs.

    A size whose files are not all known is not here at all: a size
    that cannot be named is left out rather than guessed.
    """

    id: str
    size: str
    label: str
    files: tuple[TierFile, ...]
    approx_gb: float
    min_memory_gb: float


# --------------------------------------------------------------------------
# the sizes of the families
# --------------------------------------------------------------------------
#
# A family may be run in more than one size: Small, Medium or Full. A
# size is a set of files, and the set is what the picture service must
# hold before that size may be used.
#
# Only the sizes whose files are known here are written down. The names
# of the bigger files come from the guide (docs/guide/choose-your-model.md)
# and the small ones from the registry itself. A size whose files this
# repo cannot name is left out: the studio would then say that it does
# not know that size, which is true, rather than offer a file that may
# not exist.


def _tier_file(file: ModelFile) -> TierFile:
    """One file of the registry, as a file of a size."""

    return TierFile(
        folder=file.folder,
        name=file.name,
        size_bytes=file.size_bytes,
        sha256=file.sha256,
        source=file.source,
    )


def _file_named(files: Sequence[ModelFile], name: str) -> TierFile:
    """One file of a registry set, by its name.

    The name is written out in the caller, so that a file that is
    renamed in the registry is a mistake that is told at once.
    """

    for file in files:
        if file.name == name:
            return _tier_file(file)
    raise KeyError(name)


def _room_of(files: Sequence[Any]) -> float:
    """How much room a set of files takes, in GB, as the guide counts them.

    The guide counts a gigabyte as a thousand million bytes, and so does
    the table of the plan. A file whose size is not known adds nothing:
    the sum is then a floor, and never a promise.
    """

    total = 0
    for file in files:
        size = getattr(file, "size_bytes", None)
        if isinstance(size, int) and not isinstance(size, bool):
            total += size
    return round(total / 1_000_000_000, 1)


#: The sizes of the FLUX.2 Klein family. The Small pair is the pinned
#: one of ``KLEIN_FILES``. The Medium set is the same pair with the Q8
#: model file: the guide gives its name, and this repo pins no hash for
#: it. The Full set is not here: the name of its text encoder is not
#: known in this repo, and a size that cannot be named is left out.
KLEIN_TIERS: tuple[FamilyTier, ...] = (
    FamilyTier(
        id=SMALL,
        size="Small",
        label="Small (Q4 GGUF)",
        files=tuple(_tier_file(file) for file in KLEIN_FILES),
        approx_gb=_room_of(KLEIN_FILES),
        # 16 GB is below the memory tiers of the plan and is not yet
        # tested: the Klein pair is the smallest one that fits.
        min_memory_gb=16,
    ),
    FamilyTier(
        id=MEDIUM,
        size="Medium",
        label="Medium (Q8 GGUF)",
        files=(
            TierFile(
                "diffusion_models",
                "flux-2-klein-4b-Q8_K_M.gguf",
                source="https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF",
            ),
            _file_named(KLEIN_FILES, "Qwen3-4B-Q4_K_M.gguf"),
            _file_named(KLEIN_FILES, "flux2-vae.safetensors"),
        ),
        approx_gb=7.1,
        min_memory_gb=MEDIUM_MEMORY_GB,
    ),
)

#: The sizes of the Krea 2 family. Only the Small set is named here: the
#: guide says that the Q8 file of this model carries its bits per weight
#: in its name, and that they change with the quant, so the name cannot
#: be written down. The Full set is missing its text encoder for the
#: same reason.
KREA_TIERS: tuple[FamilyTier, ...] = (
    FamilyTier(
        id=SMALL,
        size="Small",
        label="Small (Q4 GGUF)",
        files=tuple(_tier_file(file) for file in KREA_FILES),
        approx_gb=_room_of(KREA_FILES),
        min_memory_gb=SMALL_MEMORY_GB,
    ),
)

#: The sizes of the Qwen-Image 2.1 family when the official Turbo model
#: runs. The Small set is the files of that profile. The Medium and
#: Full sets are the same files with the bigger model file: the guide
#: gives their names, and this repo pins no hash for them.
QWEN_TURBO_MEDIUM = FamilyTier(
    id=MEDIUM,
    size="Medium",
    label="Medium (Q8 GGUF)",
    files=(
        TierFile(
            "diffusion_models",
            "qwen-image-2.1-turbo-Q8_K_M.gguf",
            source="https://huggingface.co/abenzerps/Qwen-Image-2.1-Turbo-Quantized",
        ),
        _tier_file(TEXT_ENCODER),
        _tier_file(VAE),
    ),
    approx_gb=15.5,
    min_memory_gb=MEDIUM_MEMORY_GB,
)

QWEN_TURBO_FULL = FamilyTier(
    id=FULL,
    size="Full",
    label="Full (bf16 safetensors)",
    files=(
        TierFile(
            "diffusion_models",
            "qwen-image-2.1-turbo-bf16.safetensors",
            source="https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
        ),
        _tier_file(TEXT_ENCODER),
        _tier_file(VAE),
    ),
    approx_gb=24.0,
    min_memory_gb=FULL_MEMORY_GB,
)


def qwen_tiers(profile: ModelProfile) -> tuple[FamilyTier, ...]:
    """The sizes of the Qwen family, for the profile this Mac runs.

    The Small size is the files of the profile itself. The Medium and
    Full sizes are the files of the official Turbo model, and only that
    profile has them: the names of the bigger files of the other
    profiles are not known in this repo, so those profiles carry the
    Small size alone.
    """

    files = profile_files(profile)
    tiers = [
        FamilyTier(
            id=SMALL,
            size="Small",
            label="Small (Q4 GGUF)",
            files=tuple(_tier_file(file) for file in files),
            approx_gb=_room_of(files),
            min_memory_gb=SMALL_MEMORY_GB,
        )
    ]
    if profile.id == QWEN_TURBO_8.id:
        tiers.append(QWEN_TURBO_MEDIUM)
        tiers.append(QWEN_TURBO_FULL)
    return tuple(tiers)


@dataclass(frozen=True)
class FamilySampling:
    """How a family samples: the steps, the guidance and the schedule."""

    steps: int
    cfg: float
    sampler: str
    scheduler: str = "simple"


@dataclass(frozen=True)
class LoraMarker:
    """The tensor names in a header that name the family of a LoRA.

    ``keys`` are the names that say something about the model. When
    ``evidence`` is not empty, one of those names must be there too: the
    blocks alone are not enough, other models have blocks of their own.
    """

    keys: tuple[str, ...]
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class FamilyEngine:
    """One engine of a family: the id a request carries and what it does."""

    id: str
    label: str
    #: The capabilities the engine takes part in.
    capabilities: frozenset[str]
    #: Whether the engine may be offered once the family is here. The
    #: Standard engine is not proven on this Mac and never will be.
    proven_when_ready: bool = True
    #: What the engine says when it is not proven, on its own.
    unproven_reason: str | None = None
    #: The speed LoRA the engine may ride, and the one it rides by default.
    speed_lora_options: tuple[bool, ...] = ()
    default_speed_lora: bool | None = None
    #: Whether the sizes this Mac has made are offered for this engine.
    proven_sizes: bool = False
    #: A quiet suggestion for a picture with two characters. Keeping it
    #: beside the engine makes the registry, rather than the browser, the
    #: authority for model-specific guidance.
    multi_character_hint: str | None = None


@dataclass(frozen=True)
class BuildRequest:
    """What one request owns, as the builders of a family see it.

    Every builder of every family takes the same request, so that the
    connector never has to know which family it is drawing with.
    """

    prompt: str
    seed: int
    filename_prefix: str
    width: int | None = None
    height: int | None = None
    edit_size: str = EDIT_MATCH
    reference_images: tuple[str, ...] = ()
    max_references: int = 3
    pose_megapixels: float | None = POSE_MEGAPIXELS
    speed_lora: bool = False
    #: The LoRAs of the tools: they ride in front of the speed LoRA of
    #: the model, and they are named by the file ComfyUI knows them by.
    lead_loras: tuple[tuple[str, float], ...] = ()
    #: The model profile this Mac runs, for the family that follows one.
    profile: Any = None


@dataclass(frozen=True)
class FamilyBuilders:
    """The two graphs of a family: one from words, one with pictures."""

    t2i: Callable[..., tuple[dict[str, Any], str]] | None = None
    edit: Callable[..., tuple[dict[str, Any], str]] | None = None


@dataclass(frozen=True)
class FamilySpec:
    """One model family: everything that is family-specific lives here.

    The connector, the estimates, the Advisor, the LoRA library and the
    registry read this entry and nothing else, so that a new family is one
    entry, one template and one builder module.
    """

    id: str
    label: str
    #: The engines of this family, by the id the request carries.
    engines: tuple[FamilyEngine, ...]
    #: Every file the family needs, shared ones included.
    files: tuple[ModelFile, ...]
    #: The workflow template of the family, by its file name.
    template_name: str
    #: The graphs of the family.
    builders: FamilyBuilders
    #: The sizes this family may be run in, from the smallest to the
    #: largest. Only the sizes whose files are known here are here.
    tiers: tuple[FamilyTier, ...] = ()
    #: How many reference pictures the family may carry.
    max_refs: int = 3
    #: How the family samples a picture from words.
    sampling: FamilySampling = FamilySampling(steps=8, cfg=1.0, sampler="euler")
    #: How the family samples an edit. None means the same as the default.
    edit_sampling: FamilySampling | None = None
    #: The editable part of the Advisor's instruction the family uses, and
    #: the text this Mac ships with for it. An empty key means the
    #: family has no text of its own: it is not offered, and it never
    #: takes the place of the text of another family.
    advisor_rules_key: str = ""
    advisor_rules_default: str = ""
    #: How much of a Qwen render a render of this family costs. The Qwen
    #: family is the baseline the others are counted from.
    estimate_factor: float = 1.0
    #: Whether this family is the baseline the estimates are counted from.
    estimate_baseline: bool = False
    #: The tensor names that name a LoRA of this family.
    lora_markers: tuple[LoraMarker, ...] = ()
    #: Whether the family may carry a LoRA at all.
    accepts_loras: bool = True
    #: How the operator's own LoRAs are put into the graph of this family.
    apply_loras: Callable[..., None] | None = None
    #: What the interface says when the files of the family are not here.
    unavailable_reason: str = ""
    #: What the interface says when the graph of the family is not here.
    not_set_up_reason: str = ""
    #: Whether the family is known but not wired: no files, no template and
    #: no engine to pick.
    placeholder: bool = False
    #: Why the family is not on this Mac, when it is not.
    note: str | None = None
    #: The node classes the graph of the family needs. None means the
    #: classes the template carries.
    node_classes: tuple[str, ...] | None = None
    #: The node classes an edit of the family adds.
    edit_nodes: tuple[str, ...] = ()
    #: The node an edit needs when it follows the size of its first
    #: picture.
    match_size_node: str | None = None
    #: The sampler classes the family needs. Empty means the template
    #: carries its own sampler and no check is made.
    sampler_nodes: tuple[str, ...] = ()
    #: The node classes the family needs when its speed LoRA rides.
    speed_lora_nodes: tuple[str, ...] = ()
    #: Whether the family must prove that its files are here before it may
    #: be offered. The Qwen family is the one this Mac has always run: its
    #: files are assumed to be there when ComfyUI cannot answer.
    files_must_be_present: bool = True
    #: Whether the family follows the model profile this Mac runs.
    follows_profile: bool = False

    # -- the family itself --------------------------------------------------

    def engine(self, engine_id: str | None) -> FamilyEngine | None:
        """The engine of this family with that id, or None."""

        wanted = str(engine_id or "").strip().lower()
        for engine in self.engines:
            if engine.id == wanted:
                return engine
        return None

    def sampling_of(self, *, editing: bool) -> FamilySampling:
        """How the family samples: the edit envelope when it is an edit."""

        if editing and self.edit_sampling is not None:
            return self.edit_sampling
        return self.sampling

    def names_a_lora(self, header_keys: str) -> bool:
        """Whether the names of a LoRA header name this family.

        The keys are read as one text: a tensor name carries the name of
        the model inside it, and the FLUX names of the single blocks carry
        the Qwen name with them.
        """

        return self.lora_match(header_keys) > 0

    def lora_match(self, header_keys: str) -> int:
        """How strongly the names of a LoRA header name this family.

        0 says nothing, 1 says it with the evidence of a second name, and
        2 says it on its own. The strongest naming wins, so that a header
        that carries two names is read as the family that named itself.
        """

        strength = 0
        for marker in self.lora_markers:
            if not any(key in header_keys for key in marker.keys):
                continue
            if marker.evidence:
                if not any(key in header_keys for key in marker.evidence):
                    continue
                strength = max(strength, 1)
            else:
                strength = max(strength, 2)
        return strength


#: The id of the family of the model this Mac has always run.
QWEN_FAMILY = "qwen21"

#: The id of the family of the distilled FLUX model.
KLEIN_FAMILY = "flux2-klein"

#: The id of the family of the Krea 2 model.
KREA_FAMILY = "krea2"

#: How many reference pictures an edit may carry when the operator has
#: not said otherwise: the number this Mac ships with.
DEFAULT_MAX_EDIT_PICTURES = 3

#: The capabilities of the picture service, and the pictures they may
#: carry. None means the family says how many.
CAPABILITY_LIMITS: Mapping[str, tuple[int, int | None]] = {
    "t2i": (0, 0),
    "edit": (1, None),
}


# -- the builders of the families --------------------------------------------


def _qwen_t2i(template: Any, request: BuildRequest) -> tuple[dict[str, Any], str]:
    return build_qwen21_gguf_t2i_workflow(
        template,
        prompt=request.prompt,
        width=int(request.width or 0),
        height=int(request.height or 0),
        seed=request.seed,
        filename_prefix=request.filename_prefix,
        speed_lora=request.speed_lora,
        profile=request.profile,
    )


def _qwen_edit(template: Any, request: BuildRequest) -> tuple[dict[str, Any], str]:
    return build_qwen21_edit_gguf_workflow(
        template,
        prompt=request.prompt,
        reference_images=list(request.reference_images),
        speed_lora=request.speed_lora,
        seed=request.seed,
        filename_prefix=request.filename_prefix,
        edit_size=request.edit_size,
        width=request.width,
        height=request.height,
        profile=request.profile,
        max_references=request.max_references,
        pose_megapixels=request.pose_megapixels,
        lead_loras=request.lead_loras,
    )


def _klein_t2i(template: Any, request: BuildRequest) -> tuple[dict[str, Any], str]:
    return build_klein_t2i(
        template,
        prompt=request.prompt,
        width=int(request.width or 0),
        height=int(request.height or 0),
        seed=request.seed,
        filename_prefix=request.filename_prefix,
    )


def _klein_edit(template: Any, request: BuildRequest) -> tuple[dict[str, Any], str]:
    return build_klein_edit(
        template,
        prompt=request.prompt,
        reference_images=list(request.reference_images),
        seed=request.seed,
        filename_prefix=request.filename_prefix,
        edit_size=request.edit_size,
        width=request.width,
        height=request.height,
        max_references=request.max_references,
        pose_megapixels=request.pose_megapixels,
    )


def _krea_t2i(template: Any, request: BuildRequest) -> tuple[dict[str, Any], str]:
    return build_krea2_t2i(
        template,
        prompt=request.prompt,
        width=int(request.width or 0),
        height=int(request.height or 0),
        seed=request.seed,
        filename_prefix=request.filename_prefix,
    )


def _krea_edit(template: Any, request: BuildRequest) -> tuple[dict[str, Any], str]:
    return build_krea2_edit(
        template,
        prompt=request.prompt,
        reference_images=list(request.reference_images),
        seed=request.seed,
        filename_prefix=request.filename_prefix,
        edit_size=request.edit_size,
        width=request.width,
        height=request.height,
        max_references=request.max_references,
        pose_megapixels=request.pose_megapixels,
    )


#: The families this Mac knows, in the order they are shown. The Qwen
#: family carries the files of the default profile; a Mac that runs another
#: profile gets its files through ``families``.
FAMILIES: tuple[FamilySpec, ...] = (
    FamilySpec(
        id=QWEN_FAMILY,
        label="Qwen-Image 2.1",
        engines=(
            FamilyEngine(
                id="turbo",
                label="Turbo",
                capabilities=frozenset({"t2i"}),
                speed_lora_options=(True,),
                default_speed_lora=True,
                proven_sizes=True,
            ),
            FamilyEngine(
                id="standard",
                label="Standard",
                capabilities=frozenset({"t2i"}),
                speed_lora_options=(False,),
                default_speed_lora=False,
                proven_when_ready=False,
                unproven_reason="Not proven on this Mac yet",
            ),
            FamilyEngine(
                id="edit",
                label="Edit",
                capabilities=frozenset({"edit"}),
                speed_lora_options=(True, False),
                default_speed_lora=True,
                proven_sizes=True,
            ),
        ),
        files=profile_files(profile_by_id(None)),
        template_name="qwen21_edit_gguf.api.json",
        builders=FamilyBuilders(t2i=_qwen_t2i, edit=_qwen_edit),
        tiers=qwen_tiers(profile_by_id(None)),
        # The encoder takes sixteen pictures: images.image_1 .. image_16.
        max_refs=ABSOLUTE_MAX_REFERENCES,
        sampling=FamilySampling(steps=8, cfg=1.0, sampler="euler"),
        edit_sampling=FamilySampling(steps=25, cfg=1.0, sampler="euler"),
        advisor_rules_key="model_rules",
        advisor_rules_default=MODEL_RULES,
        estimate_factor=1.0,
        estimate_baseline=True,
        lora_markers=(
            LoraMarker(
                keys=("transformer_blocks",),
                evidence=("img_mlp", "txt_mlp", "img_mod", "txt_mod"),
            ),
        ),
        unavailable_reason="Download the Qwen-Image 2.1 files in Settings",
        not_set_up_reason="Qwen-Image 2.1 is not set up on this Mac",
        # The Qwen template is the edit template: it carries the picture
        # node and the plain sampler that a picture from words does not
        # use. The classes below are the ones every Qwen graph needs.
        node_classes=(
            "UnetLoaderGGUF",
            "QwenImage21Cache",
            "TextEncodeQwenImage21",
            "CLIPLoader",
            "VAELoader",
            "SaveImage",
        ),
        sampler_nodes=("KSampler", "SamplerCustom"),
        speed_lora_nodes=("ManualSigmas",),
        files_must_be_present=False,
        follows_profile=True,
        apply_loras=apply_qwen_loras,
    ),
    FamilySpec(
        id=KLEIN_FAMILY,
        label="FLUX.2 Klein 4B",
        engines=(
            FamilyEngine(
                id="klein",
                label="Klein",
                capabilities=frozenset({"t2i", "edit"}),
                speed_lora_options=(False,),
                default_speed_lora=False,
                multi_character_hint="Qwen Edit keeps two faces apart better.",
            ),
        ),
        files=KLEIN_FILES,
        template_name="flux2_klein_gguf.api.json",
        builders=FamilyBuilders(t2i=_klein_t2i, edit=_klein_edit),
        tiers=KLEIN_TIERS,
        # Three for now. Raise it once more than three references have
        # been made with this model and the result has been looked at.
        max_refs=3,
        sampling=FamilySampling(steps=4, cfg=1.0, sampler="euler"),
        edit_sampling=FamilySampling(steps=4, cfg=1.0, sampler="euler"),
        advisor_rules_key="flux_model_rules",
        advisor_rules_default=FLUX_MODEL_RULES,
        estimate_factor=0.6,
        lora_markers=(
            LoraMarker(keys=("double_blocks", "single_blocks", "single_transformer_blocks")),
        ),
        unavailable_reason="Download the FLUX.2 Klein files in Settings",
        not_set_up_reason="FLUX.2 Klein is not set up on this Mac",
        # The node classes of the Klein graph are the classes of its
        # template. An edit adds these, and the size node when the edit
        # follows the size of its first picture.
        edit_nodes=("LoadImage", "ImageScaleToTotalPixels", "VAEEncode", "ReferenceLatent"),
        match_size_node="GetImageSize",
        apply_loras=apply_flux2_loras,
    ),
    FamilySpec(
        id=KREA_FAMILY,
        label="Krea 2",
        engines=(
            FamilyEngine(
                id="krea",
                label="Krea",
                capabilities=frozenset({"t2i", "edit"}),
                speed_lora_options=(False,),
                default_speed_lora=False,
            ),
        ),
        files=KREA_FILES,
        template_name="krea2_gguf.api.json",
        builders=FamilyBuilders(t2i=_krea_t2i, edit=_krea_edit),
        tiers=KREA_TIERS,
        max_refs=3,
        sampling=FamilySampling(steps=8, cfg=1.0, sampler="euler"),
        # The reference settings: an edit needs more steps and a
        # guidance of its own.
        edit_sampling=FamilySampling(steps=12, cfg=2.5, sampler="euler"),
        advisor_rules_key="krea_model_rules",
        advisor_rules_default=KREA_MODEL_RULES,
        # UNPROVEN: no Krea 2 picture has been made on this Mac yet. The
        # factor is a guess, scaled from the Qwen times.
        estimate_factor=0.8,
        # No marker is known for a Krea 2 LoRA: the operator says which
        # family a LoRA belongs to when the file does not say.
        lora_markers=(),
        unavailable_reason="Download the Krea 2 files in Settings",
        not_set_up_reason="Krea 2 is not set up on this Mac",
        edit_nodes=(
            "LoadImage",
            "ImageScaleToTotalPixels",
            "TextEncodeQwenImageEditPlus",
            "VAEEncode",
            "ReferenceLatent",
        ),
        match_size_node="GetImageSize",
        apply_loras=apply_krea_loras,
    ),
)


#: Every family this Mac knows, by its own id.
family_by_id: Mapping[str, FamilySpec] = {family.id: family for family in FAMILIES}

#: The family of every engine this Mac knows, by the id of the engine.
family_by_engine: Mapping[str, FamilySpec] = {
    engine.id: family for family in FAMILIES for engine in family.engines
}

#: The family an engine this Mac does not know belongs to: the one that
#: has always been here.
DEFAULT_FAMILY = family_by_id[QWEN_FAMILY]


def families(settings: Settings | None = None) -> tuple[FamilySpec, ...]:
    """The families this Mac knows, with the files of the profile it runs.

    The Qwen family follows the model profile the settings name: the
    profile is one way of running Qwen-Image 2.1, and its files are the
    ones that family needs. Its sizes follow it too: the size of the
    files of a profile is the Small size of that profile.
    """

    if settings is None:
        return FAMILIES
    profile = profile_by_id(settings.model_profile)
    files = profile_files(profile)
    tiers = qwen_tiers(profile)
    return tuple(
        family
        if not family.follows_profile
        else dataclasses.replace(family, files=files, tiers=tiers)
        for family in FAMILIES
    )


def family_of(
    engine_id: str | None, fallback: FamilySpec | None = None
) -> FamilySpec | None:
    """The family an engine belongs to.

    An engine this Mac does not know belongs to no family of its own:
    the caller says what that means here. A caller that wants the family
    that has always been here passes ``DEFAULT_FAMILY``, and always gets
    a family back; a caller that wants to know whether the engine is
    known here passes nothing, and gets None. The weights of this Mac do
    not go with an engine of another service: only the engines that draw
    here may carry a LoRA.
    """

    wanted = str(engine_id or "").strip().lower()
    family = family_by_engine.get(wanted)
    return family if family is not None else fallback


def advisor_rule_keys() -> tuple[str, ...]:
    """The name of the editable text of every family that has one.

    The key of a family is the name its text is stored under: in the
    preferences of the operator and in the instruction the Advisor is
    given. The families come from the registry, so a family that is
    added later is in the list at once and nothing else has to be
    rebuilt.
    """

    return tuple(
        family.advisor_rules_key
        for family in FAMILIES
        if family.advisor_rules_key
    )


def lora_family_of(header_keys: str) -> str | None:
    """The family the names of a LoRA header name, when they name one.

    The names are read as one text: a tensor name carries the name of the
    model inside it, and the FLUX names of the single blocks carry the
    Qwen name with them. The strongest naming wins, so a header that
    carries two names is read as the family that named itself.

    None when the names say nothing: the operator is then asked which
    model the LoRA is for.
    """

    strength = 0
    found: str | None = None
    for family in FAMILIES:
        if not family.accepts_loras or family.placeholder:
            continue
        marked = family.lora_match(header_keys)
        if marked > strength:
            strength = marked
            found = family.id
    return found


def effective_max_refs(
    engine_id: str | None,
    prefs: Any | None = None,
    engine_max_refs: int | None = None,
) -> int:
    """How many reference pictures an engine may carry on this Mac.

    The model says what it can take, the engine says what it publishes,
    and the operator says how many this Mac will do: the limit is the
    smallest of the three, and never less than one picture. A preference
    that is not there, or that cannot be read, means the shipped default
    of three pictures.
    """

    family = family_of(engine_id, fallback=DEFAULT_FAMILY)
    limits = [family.max_refs, _wanted_pictures(prefs)]
    if engine_max_refs is not None:
        limits.append(int(engine_max_refs))
    return max(1, min(limits))


def pose_megapixels_of(prefs: Any | None) -> float | None:
    """How big a pose picture is read, or None when it is not shrunk.

    A pose picture only lends a body position, so it is read small. The
    operator may turn that off on a Mac with memory to spare: then a pose
    picture is read like any other one.
    """

    if _value_of(prefs, "shrink_pose_pictures") is False:
        return None
    size = _value_of(prefs, "pose_megapixels")
    if isinstance(size, bool) or not isinstance(size, (int, float)):
        return float(POSE_MEGAPIXELS)
    return float(size)


def template_node_classes(template: Mapping[str, Any] | None) -> tuple[str, ...]:
    """The node classes a workflow template carries.

    The order is the order of the template, and a class that is carried
    twice is named once.
    """

    found: list[str] = []
    for node in (template or {}).values():
        if not isinstance(node, Mapping):
            continue
        class_type = node.get("class_type")
        if isinstance(class_type, str) and class_type and class_type not in found:
            found.append(class_type)
    return tuple(found)


def _defaults_of(prefs: Any | None) -> Any | None:
    """The defaults part of the preferences, whatever shape it comes in.

    The whole set of preferences is accepted, the defaults alone are
    accepted, and a plain dictionary of either is accepted.
    """

    if prefs is None:
        return None
    if isinstance(prefs, dict):
        inner = prefs.get("defaults")
    else:
        inner = getattr(prefs, "defaults", None)
    return prefs if inner is None else inner


def _value_of(prefs: Any | None, name: str) -> Any:
    """One field of the defaults, or None when it is not there."""

    defaults = _defaults_of(prefs)
    if defaults is None:
        return None
    if isinstance(defaults, dict):
        return defaults.get(name)
    return getattr(defaults, name, None)


def _wanted_pictures(prefs: Any | None) -> int:
    """The number of pictures the operator allowed.

    A preference that is not there, or that cannot be read, means the
    shipped default: three pictures.
    """

    value = _value_of(prefs, "max_edit_pictures")
    if isinstance(value, bool) or not isinstance(value, int):
        return DEFAULT_MAX_EDIT_PICTURES
    return max(1, int(value))


def comfy_folder(file: ModelFile | TierFile) -> str:
    """The folder ComfyUI keeps a model file in.

    ComfyUI lists the GGUF files apart from the safetensors of the same
    kind: a GGUF unet is listed under ``unet_gguf`` and a GGUF text
    encoder under ``clip_gguf``.
    """

    if file.folder == "diffusion_models":
        return "unet_gguf" if file.name.lower().endswith(".gguf") else "diffusion_models"
    if file.folder == "text_encoders":
        return "clip_gguf" if file.name.lower().endswith(".gguf") else "text_encoders"
    return file.folder


def tier_folders(specs: tuple[FamilySpec, ...]) -> tuple[str, ...]:
    """Every folder ComfyUI keeps the files of the sizes of these families in.

    The folders of the sizes are asked for beside the folders of the
    families themselves: the Settings screen says which files of which
    size are there, and that is one list of names per folder.
    """

    found: list[str] = []
    for spec in specs:
        for tier in spec.tiers:
            for file in tier.files:
                folder = comfy_folder(file)
                if folder not in found:
                    found.append(folder)
    return tuple(found)
