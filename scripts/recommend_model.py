#!/usr/bin/env python3
"""Say which model files fit this machine, and where to read more.

The script reads the machine it runs on - the memory of a Mac through
``sysctl``, the memory of a Linux machine through the kernel, the memory
anywhere else through ``psutil`` when it is there, and the picture
service of ComfyUI when the machine itself says nothing - and prints the
family and the variant that fit it, the number of pictures an edit may
carry, and the link to the guide that says the same in words.

It is stdlib only, so it may run before anything is installed. The
answer comes from ``studio_mac/machine_advice.py``, which is beside it
in the checkout; nothing is downloaded and nothing is written.

    python scripts/recommend_model.py
    python scripts/recommend_model.py --json
    python scripts/recommend_model.py --memory-gb 32 --gpu apple

The exit code is 0 whenever an answer was printed, even when the answer
is the safe one: an installer must not fall over a machine it cannot
read.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

#: The checkout this script belongs to: the folder that holds the package.
PROJECT_DIR = Path(__file__).resolve().parents[1]

#: The guide that says all of this in words.
GUIDE_PAGE = "choose-your-model"
GUIDE_PATH = f"docs/guide/{GUIDE_PAGE}.md"
GUIDE_URL = (
    "https://github.com/RandallVollen-boop/vollen-studio/blob/main/"
    f"{GUIDE_PATH}"
)

#: Where the picture service of this Mac answers.
DEFAULT_COMFY_URL = "http://127.0.0.1:8188"


def _advice_module():
    """The module that holds the table, wherever the checkout is."""

    if str(PROJECT_DIR) not in sys.path:
        sys.path.insert(0, str(PROJECT_DIR))
    try:
        from studio_mac import machine_advice
    except ImportError as exc:  # pragma: no cover - a broken checkout
        raise SystemExit(
            "The advice of the studio could not be read: "
            f"{PROJECT_DIR / 'studio_mac' / 'machine_advice.py'} is missing "
            f"({exc})."
        )
    return machine_advice


def _comfy_url(argument: str | None) -> str:
    """Where the picture service of this Mac answers."""

    if argument:
        return argument
    return os.environ.get("STUDIO_MAC_COMFY_URL") or DEFAULT_COMFY_URL


def _facts(machine_advice, args: argparse.Namespace):
    """The facts of the machine: the ones that are given, or the real ones."""

    if args.memory_gb is not None and args.gpu is not None:
        return machine_advice.MachineFacts(
            memory_gb=args.memory_gb,
            gpu_kind=args.gpu,
            gpu_name=args.gpu_name or "",
            vram_gb=args.vram_gb,
            unified=bool(args.unified),
            source="the command line",
        )
    return machine_advice.detect_machine(
        comfy_url=_comfy_url(args.comfy_url),
        prefer_comfy=bool(args.comfy_url),
    )


def _describe(facts) -> str:
    """The memory of the machine, in words."""

    if facts.memory_gb is None:
        return "not known"
    if facts.unified:
        return f"{facts.memory_gb:.0f} GB, shared with the graphics"
    return f"{facts.memory_gb:.0f} GB"


def _gpu(facts) -> str:
    """The card of the machine, in words."""

    name = facts.gpu_name or ""
    if facts.gpu_kind == "apple":
        return name or "an Apple GPU"
    if facts.gpu_kind == "nvidia":
        size = f", {facts.vram_gb:.0f} GB of its own" if facts.vram_gb else ""
        return f"{name or 'an NVIDIA card'}{size}"
    return name or "not known"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Say which model files fit this machine.",
    )
    parser.add_argument("--memory-gb", type=float, default=None,
                        help="the memory of the machine, in GB")
    parser.add_argument("--gpu", choices=("apple", "nvidia", "other"),
                        default=None, help="the kind of the graphics")
    parser.add_argument("--gpu-name", default="", help="the name of the chip or card")
    parser.add_argument("--vram-gb", type=float, default=None,
                        help="the memory of the card itself, in GB")
    parser.add_argument("--unified", action="store_true",
                        help="the memory is shared with the graphics")
    parser.add_argument("--comfy-url", default=None,
                        help="where the picture service of this Mac answers")
    parser.add_argument("--json", action="store_true",
                        help="print the answer as JSON")
    args = parser.parse_args(argv)

    machine_advice = _advice_module()
    facts = _facts(machine_advice, args)
    advice = machine_advice.advice_of(
        facts.memory_gb, facts.gpu_kind, facts.vram_gb, facts.unified
    )

    if args.json:
        print(json.dumps({
            "machine": {
                "memory_gb": facts.memory_gb,
                "gpu_kind": facts.gpu_kind,
                "gpu_name": facts.gpu_name,
                "vram_gb": facts.vram_gb,
                "unified": facts.unified,
                "source": facts.source,
            },
            "recommendation": {
                "family": advice.family,
                "family_label": advice.family_label,
                "variant": advice.variant,
                "variant_label": advice.variant_label,
                "download_gb": advice.download_gb,
                "max_pictures": advice.max_pictures,
                "shrink_pose": advice.shrink_pose,
                "pose_megapixels": advice.pose_megapixels,
                "notes": list(advice.notes),
                "summary": machine_advice.summary_line(advice),
            },
            "guide": {"page": GUIDE_PAGE, "path": GUIDE_PATH, "url": GUIDE_URL},
        }, indent=2, sort_keys=True))
        return 0

    print("This machine")
    print(f"  Memory: {_describe(facts)}")
    print(f"  Graphics: {_gpu(facts)}")
    print(f"  Recommended: {machine_advice.summary_line(advice)}")
    for note in advice.notes:
        print(f"  - {note}")
    print("")
    print("The guide:")
    print(f"  in the studio: /guide/{GUIDE_PAGE}")
    print(f"  in the checkout: {GUIDE_PATH}")
    print(f"  on GitHub: {GUIDE_URL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
