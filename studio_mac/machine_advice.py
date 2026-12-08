"""What a machine can carry, and the model files that fit it.

The studio runs on more than one kind of machine, and every kind has its
own answer to a simple question: which model files may live on it, and
how many reference pictures an edit may carry there.

``recommend`` is that answer, and it is pure: the memory and the GPU of
a machine go in, and the family, the variant, the picture limit and the
notes come out. The numbers are the memory tiers of the plan
(``docs/plans/2026-11-22-studio-mac-larger-macs.md``) and the families
of ``studio_mac/families.py``. Nothing is downloaded and nothing is
locked: the answer fills in the defaults of Settings, and the operator
may change every one of them.

``family_sizes`` is the same table read family by family: the memory of
a machine goes in, and the size every family should be run in comes
out. It is what the Settings screen shows beside the files that are
here, and the two are never the same thing: a size that is recommended
is not a size that is installed.

``detect_machine`` reads the facts of the machine this code runs on:
the memory of a Mac through ``sysctl``, the memory of a Linux machine
through the kernel, the memory anywhere else through ``psutil`` when it
is there, and the card through ``nvidia-smi`` or through the kernel.
The picture service of ComfyUI is asked only when the machine itself
says nothing. It is best effort: what it cannot read is None, never a
guess.

Nothing here writes to the disk, and nothing here reaches the internet:
the only address ever called is the picture service of this Mac.
"""

from __future__ import annotations

import dataclasses
import json
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from studio_mac import host

#: The id of the family of the model the public build runs: the official
#: Qwen-Image 2.1 Turbo. The id is the one of ``families.py``.
QWEN = "qwen21"

#: The id of the family of the distilled model: the fast option.
KLEIN = "flux2-klein"

#: The id of the family of the Krea 2 model.
KREA = "krea2"

#: The variants the plan names, by its own words.
SMALL = "small"
MEDIUM = "medium"
FULL = "full"
FP8 = "fp8"

#: What each variant is called in the guide.
VARIANT_LABELS: dict[str, str] = {
    SMALL: "Small (Q4 GGUF)",
    MEDIUM: "Medium (Q8 GGUF)",
    FULL: "Full (bf16 safetensors)",
    FP8: "fp8 safetensors",
}

#: The name of every family this answer may name.
FAMILY_LABELS: dict[str, str] = {
    QWEN: "Qwen-Image 2.1 Turbo",
    KLEIN: "FLUX.2 Klein 4B",
    KREA: "Krea 2",
}

#: How much room one variant of one family takes on the disk, in GB.
#: The Small column is the sum of the pinned file sizes; the other two
#: come from the variant table of the plan.
DOWNLOAD_GB: dict[tuple[str, str], float] = {
    (KLEIN, SMALL): 5.4,
    (KLEIN, MEDIUM): 7.1,
    (KLEIN, FULL): 16.3,
    (QWEN, SMALL): 11.4,
    (QWEN, MEDIUM): 15.5,
    (QWEN, FULL): 24.0,
    (QWEN, FP8): 15.5,
    (KREA, SMALL): 10.4,
    (KREA, MEDIUM): 17.9,
    (KREA, FULL): 35.3,
}

#: The memory a machine needs for a size, as a floor. The rows of the
#: plan are the machines that carry the sizes (32 GB, 64 GB, 128 GB and
#: 256 GB), and a machine with a quarter less may run the size too.
#: These are the same floors the advice of a machine uses, so that the
#: size of a family and the advice of the machine never tell two
#: stories.
SMALL_MEMORY_GB = 24.0
MEDIUM_MEMORY_GB = 48.0
FULL_MEMORY_GB = 192.0

#: The floor of the Full size of the two families that the plan gives
#: it at 128 GB.
FULL_MEMORY_GB_EARLY = 96.0

#: The size every family should be run in, by the memory of the
#: machine. The rows are the memory tiers of the plan: the first row
#: that fits the memory is the size of that family. A memory below the
#: first row of a family has no size at all - that machine is below the
#: tiers of the plan.
FAMILY_MEMORY_SIZES: dict[str, tuple[tuple[float, str], ...]] = {
    QWEN: ((SMALL_MEMORY_GB, SMALL), (MEDIUM_MEMORY_GB, MEDIUM), (FULL_MEMORY_GB, FULL)),
    KLEIN: ((16.0, SMALL), (MEDIUM_MEMORY_GB, MEDIUM), (FULL_MEMORY_GB_EARLY, FULL)),
    KREA: ((SMALL_MEMORY_GB, SMALL), (MEDIUM_MEMORY_GB, MEDIUM), (FULL_MEMORY_GB_EARLY, FULL)),
}

#: The picture an edit may carry when nothing else is known. The model
#: says what it can take, the machine says what it will do.
SAFE_MAX_PICTURES = 2

#: The pose pictures of a machine with little memory are read small.
SMALL_POSE_MEGAPIXELS = 0.25

#: The pose pictures of a machine with memory to spare are read half
#: the size of a megapixel.
MEDIUM_POSE_MEGAPIXELS = 0.5


@dataclass(frozen=True)
class Advice:
    """What one machine may run, and what it may carry."""

    family: str
    variant: str
    max_pictures: int
    shrink_pose: bool
    #: The size a pose picture is read at, in megapixels, or None when
    #: the pose pictures are not shrunk at all.
    pose_megapixels: float | None
    notes: tuple[str, ...] = ()

    @property
    def download_gb(self) -> float:
        """How much room the files of this variant take, in GB."""

        return DOWNLOAD_GB.get((self.family, self.variant), 0.0)

    @property
    def family_label(self) -> str:
        """The name of the family, as the guide writes it."""

        return FAMILY_LABELS.get(self.family, self.family)

    @property
    def variant_label(self) -> str:
        """The name of the variant, as the guide writes it."""

        return VARIANT_LABELS.get(self.variant, self.variant)


@dataclass(frozen=True)
class MachineFacts:
    """What this machine is, as far as it can be read."""

    #: The memory of the machine, in GB.
    memory_gb: float | None = None
    #: ``apple``, ``nvidia`` or ``other``.
    gpu_kind: str = "other"
    #: The name of the chip or of the card.
    gpu_name: str = ""
    #: The memory of the card itself, in GB, when it has one of its own.
    vram_gb: float | None = None
    #: Whether the memory is shared with the graphics.
    unified: bool = False
    #: Where the facts came from: ``sysctl``, ``meminfo``, ``psutil``,
    #: ``nvidia-smi``, ``drm`` or ``system_stats``. Empty when nothing
    #: could be read.
    source: str = ""


#: The advice of a machine nothing is known about: the smallest pair, the
#: smallest number of pictures and the smallest pose pictures.
SAFE_ADVICE = Advice(
    KLEIN,
    SMALL,
    SAFE_MAX_PICTURES,
    True,
    SMALL_POSE_MEGAPIXELS,
)


# --------------------------------------------------------------------------
# the tables
# --------------------------------------------------------------------------


def _unified_advice(memory_gb: float) -> Advice:
    """The advice of a machine whose memory is shared with the graphics.

    The tiers are the memory tiers of the plan: 16 GB is below them, so
    it is marked as not yet tested, and the rest follows the table.
    """

    if memory_gb < 24:
        return Advice(
            KLEIN,
            SMALL,
            SAFE_MAX_PICTURES,
            True,
            SMALL_POSE_MEGAPIXELS,
            (
                "16 GB is below the memory tiers of the plan: not yet tested.",
                "The Klein pair is the smallest one that fits: about 5.4 GB.",
            ),
        )
    if memory_gb < 48:
        return Advice(
            QWEN,
            SMALL,
            3,
            True,
            SMALL_POSE_MEGAPIXELS,
            ("The Klein pair, about 5.4 GB, is the fast option: four steps.",),
        )
    if memory_gb < 96:
        return Advice(
            QWEN,
            MEDIUM,
            6,
            True,
            MEDIUM_POSE_MEGAPIXELS,
            ("The Klein pair may go to the full (bf16) files here.",),
        )
    if memory_gb < 192:
        return Advice(
            QWEN,
            MEDIUM,
            10,
            False,
            None,
            (
                "From 128 GB the plan gives Klein and Krea 2 the full (bf16) "
                "files; Qwen stays at Q8.",
            ),
        )
    return Advice(
        QWEN,
        FULL,
        16,
        False,
        None,
        (
            "From 256 GB the plan gives every family the full (bf16) files, "
            "and two families may stay loaded.",
        ),
    )


def _vram_advice(vram_gb: float) -> Advice:
    """The advice of a machine with a card of its own.

    The card holds the model, so the size of the card is what decides:
    the Q4 and Q8 files are GGUF and the bf16 and fp8 files are
    safetensors.
    """

    if vram_gb < 10:
        return Advice(
            KLEIN,
            SMALL,
            SAFE_MAX_PICTURES,
            True,
            SMALL_POSE_MEGAPIXELS,
            (
                "The text encoder is read in the system memory when the card "
                "is full.",
            ),
        )
    if vram_gb < 14:
        return Advice(
            QWEN,
            SMALL,
            3,
            True,
            SMALL_POSE_MEGAPIXELS,
            (
                "The Klein pair, about 5.4 GB, is the fast option: four steps.",
                "The text encoder is read in the system memory when the card "
                "is full.",
            ),
        )
    if vram_gb < 20:
        return Advice(
            QWEN,
            MEDIUM,
            6,
            True,
            MEDIUM_POSE_MEGAPIXELS,
            (
                "The Q8 file is about 8.5 GB; the text encoder is read in "
                "the system memory when the card is full.",
            ),
        )
    if vram_gb < 28:
        return Advice(
            QWEN,
            FP8,
            10,
            False,
            None,
            (
                "The fp8 file is about half the size of the bf16 one: an "
                "RTX 40 or 50 series card, or a Blackwell one, may read it.",
            ),
        )
    return Advice(
        QWEN,
        FULL,
        16,
        False,
        None,
        (
            "The bf16 file is about 17 GB and the W4A8 text encoder about "
            "6.3 GB: both fit in 32 GB of card.",
        ),
    )


def _kind_notes(kind: str, unified: bool, vram_known: bool) -> tuple[str, ...]:
    """The words that belong to the kind of the machine."""

    if kind == "apple":
        return (
            "Apple's GPU has no fp8: use the GGUF or the bf16 files, never "
            "fp8.",
        )
    if kind == "nvidia":
        notes = [
            "The RTX 40 and 50 series and Blackwell may read the fp8 files.",
            "Not yet tested: the studio has not run on an NVIDIA card.",
        ]
        if not vram_known:
            notes.append(
                "The VRAM of this card is not known: the answer follows the "
                "memory alone."
            )
        return tuple(notes)
    if unified:
        return (
            "The memory of this machine is shared with the graphics, exactly "
            "like a Mac's.",
            "The GPU is not known: the answer follows the memory alone. An "
            "NVIDIA N1X class card may read the fp8 files: not yet "
            "tested.",
        )
    return (
        "The GPU of this machine is not known: the answer follows the memory "
        "alone.",
    )


# --------------------------------------------------------------------------
# the answer
# --------------------------------------------------------------------------


def _gb(value: Any) -> float | None:
    """A number of GB, or None when there is none to be had."""

    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    return number


def _kind(gpu_kind: Any) -> str:
    """The kind of the GPU, as this module knows it."""

    wanted = str(gpu_kind or "").strip().lower()
    if wanted in ("apple", "nvidia", "other"):
        return wanted
    return "other"


def advice_of(
    memory_gb: float | None,
    gpu_kind: str = "other",
    vram_gb: float | None = None,
    unified: bool = False,
) -> Advice:
    """The advice of a machine, with everything it says about it.

    The memory and the GPU of the machine go in; the family, the variant,
    the number of pictures an edit may carry and the notes come out. The
    card of an NVIDIA machine decides when its size is known, and the
    memory of the machine decides when it is not.
    """

    kind = _kind(gpu_kind)
    memory = _gb(memory_gb)
    vram = _gb(vram_gb)
    shared = bool(unified)

    if kind == "nvidia" and vram is not None:
        advice = _vram_advice(vram)
    elif memory is not None:
        advice = _unified_advice(memory)
    else:
        advice = SAFE_ADVICE

    notes = _kind_notes(kind, shared, vram is not None)
    if kind == "nvidia" and vram is not None and memory is not None:
        notes = notes + (f"The system memory of this machine is {memory:g} GB.",)
    return dataclasses.replace(advice, notes=notes + advice.notes)


def recommend(
    memory_gb: float | None,
    gpu_kind: str = "other",
    vram_gb: float | None = None,
    unified: bool = False,
) -> dict[str, Any]:
    """The advice of a machine, as the plain data the screens and the
    scripts read.

    The keys are the family, the variant, the number of pictures an edit
    may carry, whether the pose pictures are shrunk and the notes. The
    function is pure: the same facts always give the same answer.
    """

    advice = advice_of(memory_gb, gpu_kind, vram_gb, unified)
    return {
        "family": advice.family,
        "variant": advice.variant,
        "max_pictures": advice.max_pictures,
        "shrink_pose": advice.shrink_pose,
        "notes": list(advice.notes),
    }


def summary_line(advice: Advice) -> str:
    """One line that says what the machine may run."""

    parts = [
        f"{advice.family_label}, {advice.variant_label}",
        f"about {advice.download_gb:g} GB",
        f"up to {advice.max_pictures} pictures per edit",
    ]
    if advice.shrink_pose and advice.pose_megapixels:
        parts.append(f"pose pictures shrunk to {advice.pose_megapixels:g} MP")
    elif not advice.shrink_pose:
        parts.append("pose pictures not shrunk")
    return "; ".join(parts)


def family_sizes(memory_gb: float | None) -> dict[str, str]:
    """The size every family should be run in on a machine of that memory.

    The answer is one size per family, or an empty string when no size
    of that family fits the memory. A machine that cannot say how much
    memory it has is below the tiers of the plan: it gets the safe size
    of the family of the safe advice, and no size for the others.
    """

    memory = _gb(memory_gb)
    if memory is None:
        return {QWEN: "", KLEIN: SMALL, KREA: ""}
    found: dict[str, str] = {}
    for family, rows in FAMILY_MEMORY_SIZES.items():
        size = ""
        for needed, name in rows:
            if memory >= needed:
                size = name
        found[family] = size
    return found


def size_label(size: str) -> str:
    """The name of a size, as the guide writes it."""

    return VARIANT_LABELS.get(size, size)


def size_room_gb(family: str, size: str) -> float:
    """How much room the files of a size take, in GB."""

    return DOWNLOAD_GB.get((family, size), 0.0)


# --------------------------------------------------------------------------
# the machine
# --------------------------------------------------------------------------


def _nvidia_vram() -> float | None:
    """The memory of an NVIDIA card, when there is one."""

    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            return float(line) / 1024
        except ValueError:
            continue
    return None


def _drm_vram() -> float | None:
    """The memory a Linux graphics card has of its own.

    The kernel writes it down for every card that has one. A card with
    less than four gigabytes of its own cannot hold a model, so it is
    not a card of its own as far as this answer goes.
    """

    for path in sorted(Path("/sys/class/drm").glob("card*/device/mem_info_vram_total")):
        try:
            total = int(path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            continue
        if total >= 4 * 1024 ** 3:
            return total / (1024 ** 3)
    return None


def _comfy_facts(
    comfy_url: str, timeout: float
) -> tuple[float | None, str, float | None, str]:
    """What the picture service of this Mac says about it.

    ComfyUI answers ``/system_stats`` with the memory of the machine and
    with every device it draws on.
    """

    url = f"{comfy_url.rstrip('/')}/system_stats"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return None, "", None, "other"
    if not isinstance(body, dict):
        return None, "", None, "other"

    system = body.get("system") if isinstance(body.get("system"), dict) else {}
    total = system.get("ram_total")
    memory: float | None = None
    if isinstance(total, (int, float)) and not isinstance(total, bool):
        memory = float(total) / (1024 ** 3)

    name = ""
    vram: float | None = None
    kind = "other"
    devices = system.get("devices")
    for device in devices if isinstance(devices, list) else []:
        if not isinstance(device, dict):
            continue
        name = str(device.get("name") or name)
        device_total = device.get("vram_total")
        if isinstance(device_total, (int, float)) and device_total > 0:
            vram = float(device_total) / (1024 ** 3)
        device_kind = str(device.get("type") or "").strip().lower()
        if device_kind in ("cuda", "nvidia"):
            kind = "nvidia"
        elif device_kind in ("mps", "apple"):
            kind = "apple"
    return memory, name, vram, kind


def detect_machine(
    *,
    comfy_url: str | None = None,
    timeout: float = 2.0,
    prefer_comfy: bool = False,
) -> MachineFacts:
    """The facts of the machine this code runs on.

    Host facts come from :mod:`studio_mac.host`, the one cross-platform
    authority used by the rest of Vollen Studio. A ComfyUI that runs on
    another machine is the render machine, so ``prefer_comfy`` makes its
    ``/system_stats`` facts authoritative. What cannot be read is None,
    and the answer says so.
    """

    memory: float | None = None
    kind = "other"
    name = ""
    vram: float | None = None
    unified = False
    source = ""

    if prefer_comfy and comfy_url:
        found_memory, found_name, found_vram, found_kind = _comfy_facts(
            comfy_url, timeout
        )
        return MachineFacts(
            memory_gb=found_memory,
            gpu_kind=found_kind,
            gpu_name=found_name,
            vram_gb=found_vram,
            unified=found_kind != "nvidia" and found_memory is not None,
            source="system_stats" if (
                found_memory is not None or found_vram is not None or found_name
            ) else "",
        )

    local = host.machine_facts()
    if local.memory_bytes is not None:
        memory = local.memory_bytes / (1024 ** 3)
        source = "sysctl" if host.is_macos() else "host"
    name = local.chip or ""
    if host.is_macos() and host.platform_name() == "arm64":
        kind = "apple"
        unified = True
    if kind != "apple":
        vram = _nvidia_vram()
        if vram is not None:
            kind = "nvidia"
            source = source or "nvidia-smi"
        elif vram is None and host.is_linux():
            vram = _drm_vram()
            if vram is not None:
                source = source or "drm"

    if comfy_url and memory is None:
        found_memory, found_name, found_vram, found_kind = _comfy_facts(
            comfy_url, timeout
        )
        if found_memory is not None:
            memory = found_memory
            source = source or "system_stats"
        if not name and found_name:
            name = found_name
        if vram is None and found_vram is not None:
            vram = found_vram
            source = source or "system_stats"
        if found_kind == "nvidia":
            kind = "nvidia"
        elif found_kind == "apple" and kind != "nvidia":
            kind = "apple"
            unified = True

    if kind != "nvidia" and vram is None and memory is not None:
        # A machine whose graphics have no memory of their own share the
        # memory of the machine, exactly like a Mac does.
        unified = True

    return MachineFacts(
        memory_gb=memory,
        gpu_kind=kind,
        gpu_name=name,
        vram_gb=vram,
        unified=unified,
        source=source,
    )
