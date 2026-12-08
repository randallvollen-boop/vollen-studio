"""What the installer needs to know: the nodes and the model files.

The list of the node classes the graphs need, and the list of the model
files with their sources and their checksums, come from the product
itself. The installer and the product therefore never disagree about
what has to be on the machine.

    python -m studio_mac.installer manifest

The answer is a JSON document on the standard output: the node classes
that ComfyUI must carry, and the model files with the folder they live
in, their size, their checksum and the address they come from.

The installer also has a mode that fixes the machine:

    python -m studio_mac.installer apply

It gives the GGUF loader of ComfyUI-GGUF the architecture of the
Qwen-Image 2.1 models, when such a model is on the machine. Nothing here
reaches the network. The manifest mode writes nothing; the fix mode writes
one line of one Python file, and keeps the file as it was before the
change beside it.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from studio_mac import families as model_families
from studio_mac import gguf_compat
from studio_mac.model_profiles import profile_by_id

#: The custom node packs the graphs need. The name is the pack, as it is
#: known on its own page.
CUSTOM_NODE_PACKS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ComfyUI-GGUF", ("UnetLoaderGGUF", "CLIPLoaderGGUF")),
    ("ComfyUI-QwenImage", ("QwenImage21Cache", "TextEncodeQwenImage21")),
    ("ComfyUI-KJNodes", ("ImageScaleToTotalPixels", "GetImageSize")),
)


def _template_classes(template: Any) -> tuple[str, ...]:
    """The node classes a workflow template carries."""

    return model_families.template_node_classes(template)


def _template_of(family) -> Any:
    """The workflow template of a family, when this checkout has it."""

    if not family.template_name:
        return None
    path = Path(__file__).resolve().parent / "vendor" / family.template_name
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def required_node_classes() -> list[str]:
    """Every node class a graph of this product needs.

    The classes of the templates, the classes the families name, and the
    classes an edit adds.
    """

    found: list[str] = []

    def add(name: str | None) -> None:
        if name and name not in found:
            found.append(name)

    for family in model_families.families():
        for name in _template_classes(_template_of(family)):
            add(name)
        for name in family.node_classes or ():
            add(name)
        for name in family.edit_nodes:
            add(name)
        for name in family.sampler_nodes:
            add(name)
        for name in family.speed_lora_nodes:
            add(name)
        add(family.match_size_node)
    for _pack, names in CUSTOM_NODE_PACKS:
        for name in names:
            add(name)
    return found


def model_files(settings=None) -> list[dict[str, Any]]:
    """Every model file the families need, with its source and checksum."""

    if settings is None:
        from studio_mac.config import Settings

        try:
            settings = Settings.from_env()
        except Exception:  # noqa: BLE001 - a wrong setting must not stop the answer
            settings = None
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for family in model_families.families(settings):
        for file in family.files:
            key = (file.folder, file.name)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "folder": file.folder,
                    "name": file.name,
                    "size_bytes": file.size_bytes,
                    "sha256": file.sha256,
                    "source": file.source,
                    "family": family.id,
                    "family_label": family.label,
                }
            )
    return rows


def manifest(settings=None) -> dict[str, Any]:
    """The whole answer: the nodes and the files."""

    return {
        "node_classes": required_node_classes(),
        "custom_node_packs": [
            {"name": name, "node_classes": list(classes)}
            for name, classes in CUSTOM_NODE_PACKS
        ],
        "model_files": model_files(settings),
        "profile": profile_by_id(None).id,
    }


def gguf_loader_path(comfy_root) -> Path:
    """The GGUF loader of ComfyUI-GGUF in a ComfyUI folder."""

    return Path(comfy_root) / gguf_compat.GGUF_LOADER_RELATIVE


def _fix_result(state: str, loader: Path) -> dict[str, Any]:
    """The answer of the fix, in one place."""

    return {
        "state": state,
        "loader": str(loader),
        "message": gguf_compat.report(state, loader),
    }


def qwen21_loader_fix(
    comfy_root, models_root, *, apply: bool = False
) -> dict[str, Any]:
    """What the GGUF loader of this machine needs for the Qwen-Image 2.1 models.

    The stock loader of ComfyUI-GGUF refuses a model whose architecture it
    does not know, and the Qwen-Image 2.1 models declare ``qwen_image21``.
    When such a model is on the machine, the loader is given that name - but
    only then, and only when the caller is allowed to write.
    """

    loader = gguf_loader_path(comfy_root)
    if not gguf_compat.needs_qwen21_patch(models_root):
        return _fix_result("not-needed", loader)
    if not loader.is_file():
        return _fix_result("loader-missing", loader)
    if not apply:
        state = "already" if gguf_compat.loader_allows_qwen21(loader) else "needs-patch"
        return _fix_result(state, loader)
    return _fix_result(gguf_compat.patch_loader(loader), loader)


def main(argv=None) -> int:
    """Print the manifest, or fix the machine when the installer is told to."""

    parser = argparse.ArgumentParser(
        prog="python -m studio_mac.installer",
        description="What the installer needs to know, and the fixes it applies.",
    )
    parser.add_argument(
        "mode", nargs="?", default="manifest", choices=("manifest", "apply", "fix"),
        help="the manifest of the machine, or the fixes to it",
    )
    parser.add_argument(
        "--comfy-root", default=str(gguf_compat.DEFAULT_COMFY_ROOT),
        help="the ComfyUI folder (default: %(default)s)",
    )
    parser.add_argument(
        "--models-root", default=str(gguf_compat.DEFAULT_MODELS_ROOT),
        help="the models folder of ComfyUI (default: %(default)s)",
    )
    args = parser.parse_args(argv)

    if args.mode == "manifest":
        print(json.dumps(manifest(), indent=2, sort_keys=True))
        return 0

    result = qwen21_loader_fix(
        Path(args.comfy_root), Path(args.models_root), apply=True
    )
    print("install: %s" % result["message"])
    return 0 if result["state"] in ("not-needed", "already", "patched") else 1


if __name__ == "__main__":
    raise SystemExit(main())
