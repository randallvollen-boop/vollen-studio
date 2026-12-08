#!/usr/bin/env python3
"""model_manifest.py - what the model registry says, in one place.

    python3 scripts/model_manifest.py --json
    python3 scripts/model_manifest.py --markdown
    python3 scripts/model_manifest.py --fill README.md

The registry is the authority: the model files, their sizes, their checksums
and the addresses they come from live in ``studio_mac/model_profiles.py`` and
``studio_mac/families.py``, and nowhere else. The public README and the
installer both read them from here, so a model that moves in the registry
moves in both of them.

The registry is read, not imported: the package needs its dependencies to
import, and this script must work before anything is installed. The files
are parsed with the standard library, so the answer is the same on a Mac
that has nothing but Python on it.

Exit: 0 the manifest was written, 1 the registry could not be read.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

#: The root of the repository: the parent of the scripts folder.
ROOT = Path(__file__).resolve().parent.parent

#: The package of the studio.
PACKAGE = ROOT / "studio_mac"

#: The two files of the registry.
PROFILES_FILE = PACKAGE / "model_profiles.py"
FAMILIES_FILE = PACKAGE / "families.py"

#: The marker the public README carries where the table goes.
TABLE_MARKER = "<!-- MODELS_TABLE -->"


# -- reading the registry ----------------------------------------------------


def _literal(node: ast.AST):
    """The value of a literal node, or None when it is not a literal."""

    try:
        return ast.literal_eval(node)  # type: ignore[arg-type]
    except (ValueError, SyntaxError, TypeError):
        return None


def _assignment(tree: ast.Module, name: str):
    """The value node of the assignment to that name, or None."""

    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return node.value
        elif isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and target.id == name:
                return node.value
    return None


def _call_name(node: ast.AST) -> str:
    """The name of the call a node is, or an empty string."""

    if not isinstance(node, ast.Call):
        return ""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    return getattr(func, "attr", "")


def _model_file(node: ast.AST):
    """One ModelFile(...) call as a dict, or None when it is not one."""

    if _call_name(node) != "ModelFile":
        return None
    values = [_literal(arg) for arg in node.args]  # type: ignore[attr-defined]
    if len(values) < 5:
        return None
    folder, name, size, sha256, source = values[:5]
    if not isinstance(folder, str) or not isinstance(name, str):
        return None
    return {
        "folder": folder,
        "name": name,
        "size": int(size or 0),
        "sha256": str(sha256 or ""),
        "source": str(source or ""),
    }


def _files_from(node: ast.AST):
    """The ModelFile calls of a tuple or list node."""

    found = []
    if isinstance(node, (ast.Tuple, ast.List)):
        for element in node.elts:
            model = _model_file(element)
            if model:
                found.append(model)
    return found


def _keywords(node: ast.AST):
    """The keyword arguments of a call, by name.

    A value that is not a literal is kept as the node it is, so that a
    ModelFile(...) inside a keyword argument can still be read.
    """

    fields: dict = {}
    if not isinstance(node, ast.Call):
        return fields
    for keyword in node.keywords:
        if not keyword.arg:
            continue
        value = _literal(keyword.value)
        if value is None and isinstance(keyword.value, (ast.Tuple, ast.List)):
            strings = []
            for element in keyword.value.elts:
                item = _literal(element)
                if not isinstance(item, str):
                    strings = []
                    break
                strings.append(item)
            if strings:
                value = tuple(strings)
        fields[keyword.arg] = keyword.value if value is None else value
    return fields


def _profile_files(tree: ast.Module, name: str):
    """The files of one model profile: the unet, the lora and the shared ones."""

    node = _assignment(tree, name)
    if node is None:
        return []
    fields = _keywords(node)
    files = []
    unet = _model_file(fields.get("unet"))
    if unet:
        files.append(unet)
    lora = _model_file(fields.get("lora"))
    if lora:
        files.append(lora)
    return files


def _profile_constants(tree: ast.Module):
    """The constants of the profiles, in the order the registry lists them.

    The registry builds its table with a comprehension over the profile
    constants, so the order of the table is the order of the constants.
    """

    node = _assignment(tree, "PROFILES")
    if not isinstance(node, ast.DictComp):
        return []
    found = []
    for generator in node.generators:
        for element in generator.iter.elts:
            if isinstance(element, ast.Name):
                found.append(element.id)
    return found


def _default_profile(tree: ast.Module) -> str:
    """The name of the profile the studio runs unless the runtime says so.

    The registry writes it as ``PROFILE_CONSTANT.id``: the name of the
    profile is the name of the constant it is bound to.
    """

    node = _assignment(tree, "DEFAULT_PROFILE_ID")
    if isinstance(node, ast.Attribute) and node.attr == "id":
        value = node.value
        if isinstance(value, ast.Name):
            return value.id
    return "QWEN_TURBO_8"


def _private_profile(tree: ast.Module, name: str) -> bool:
    """Whether one profile belongs only to the operator's private checkout."""

    node = _assignment(tree, name)
    return node is not None and _keywords(node).get("private") is True


def _profile_label(tree: ast.Module, name: str) -> str:
    """The label of one model profile."""

    node = _assignment(tree, name)
    if node is None:
        return name
    label = _keywords(node).get("label")
    if isinstance(label, str) and label:
        return label
    return name


def _family_specs(tree: ast.Module):
    """The families of the registry, in the order they are shown."""

    node = _assignment(tree, "FAMILIES")
    specs = []
    if not isinstance(node, (ast.Tuple, ast.List)):
        return specs
    for element in node.elts:
        if _call_name(element) != "FamilySpec":
            continue
        fields = _keywords(element)
        specs.append(fields)
    return specs


def _template_classes(template_name: str):
    """The node classes a workflow template carries."""

    if not template_name:
        return []
    path = PACKAGE / "vendor" / template_name
    if not path.is_file():
        return []
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(document, dict):
        return []
    found = []
    for node in document.values():
        if not isinstance(node, dict):
            continue
        class_type = node.get("class_type")
        if isinstance(class_type, str) and class_type and class_type not in found:
            found.append(class_type)
    return found


def _url(source: str) -> str:
    """The address a file is fetched from.

    One file in the registry is written as "BASE (path)": the base of the
    repository and the path of the file inside it.
    """

    text = str(source or "").strip()
    if text.endswith(")") and " (" in text:
        base, _, path = text.partition(" (")
        path = path[:-1].strip()
        return base.rstrip("/") + "/resolve/main/" + path.lstrip("/")
    return text


def _comfy_folder(model: dict) -> str:
    """The folder ComfyUI keeps the file in.

    ComfyUI lists the GGUF files apart from the safetensors of the same
    kind: a GGUF unet is listed under ``unet_gguf`` and a GGUF text
    encoder under ``clip_gguf``.
    """

    folder = model.get("folder") or ""
    name = str(model.get("name") or "").lower()
    if folder == "diffusion_models":
        return "unet_gguf" if name.endswith(".gguf") else "diffusion_models"
    if folder == "text_encoders":
        return "clip_gguf" if name.endswith(".gguf") else "text_encoders"
    return folder


def _size_text(size: int) -> str:
    """A size in bytes, as a person reads it."""

    value = float(size or 0)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            if unit == "B":
                return "%d B" % int(value)
            return "%.2f %s" % (value, unit)
        value /= 1024
    return "%.2f GiB" % value


# -- the manifest ------------------------------------------------------------


def build(public: bool = False):
    """The manifest: the models, their files and the nodes they need."""

    if not PROFILES_FILE.is_file() or not FAMILIES_FILE.is_file():
        raise SystemExit("model_manifest: the registry is not at %s" % PACKAGE)

    profiles = ast.parse(PROFILES_FILE.read_text(encoding="utf-8"))
    families = ast.parse(FAMILIES_FILE.read_text(encoding="utf-8"))

    shared = []
    for name in ("TEXT_ENCODER", "VAE"):
        model = _model_file(_assignment(profiles, name))
        if model:
            shared.append(model)

    default_profile = _default_profile(profiles)

    # The profiles of the registry: the default one first, the others in the
    # order the registry lists them.
    constants = _profile_constants(profiles)
    if public:
        constants = [name for name in constants if not _private_profile(profiles, name)]
        if _private_profile(profiles, default_profile):
            default_profile = "QWEN_TURBO_8"
    default_files = _profile_files(profiles, default_profile) + shared
    ordered = [default_profile] + [
        name for name in constants if name != default_profile
    ]

    models = []

    def add(family_id: str, label: str, files, note: str = "") -> None:
        rows = []
        for model in files:
            row = dict(model)
            row["folder"] = _comfy_folder(model)
            row["url"] = _url(model.get("source"))
            row["size_text"] = _size_text(model.get("size") or 0)
            rows.append(row)
        entry = {"family": family_id, "label": label, "files": rows}
        if note:
            entry["note"] = note
        models.append(entry)

    add(
        "qwen21",
        "%s (default)" % _profile_label(profiles, default_profile),
        default_files,
        "the model the studio runs unless the runtime file names another",
    )

    # The other ways of running the same model, in the order the registry
    # lists them.
    for constant in ordered[1:]:
        files = _profile_files(profiles, constant)
        if not files:
            continue
        add("qwen21", _profile_label(profiles, constant), files + shared)

    for family_id, files_name in (
        ("flux2-klein", "KLEIN_FILES"),
        ("krea2", "KREA_FILES"),
    ):
        files = _files_from(_assignment(families, files_name))
        if not files:
            continue
        label = ""
        for spec in _family_specs(families):
            if spec.get("id") == family_id:
                label = str(spec.get("label") or family_id)
        add(family_id, label or family_id, files)

    family_rows = []
    for spec in _family_specs(families):
        if spec.get("placeholder"):
            continue
        wanted = []
        classes = spec.get("node_classes")
        if isinstance(classes, (tuple, list)):
            wanted.extend(classes)
        else:
            wanted.extend(_template_classes(str(spec.get("template_name") or "")))
        for field in ("sampler_nodes", "speed_lora_nodes", "edit_nodes"):
            value = spec.get(field)
            if isinstance(value, (tuple, list)):
                wanted.extend(value)
        match = spec.get("match_size_node")
        if isinstance(match, str) and match:
            wanted.append(match)
        found = sorted({name for name in wanted if isinstance(name, str) and name})
        family_rows.append(
            {
                "id": str(spec.get("id") or ""),
                "label": str(spec.get("label") or ""),
                "nodes": found,
            }
        )

    nodes = sorted({name for family in family_rows for name in family["nodes"]})

    return {"models": models, "families": family_rows, "required_nodes": nodes}


# -- the ways out ------------------------------------------------------------


def markdown(manifest: dict) -> str:
    """The table of the models: the name, the size, the checksum, the link."""

    lines = [
        "| Model | File | Folder | Size | SHA-256 | Download |",
        "|---|---|---|---|---|---|",
    ]
    for model in manifest["models"]:
        for index, row in enumerate(model["files"]):
            label = model["label"] if index == 0 else ""
            checksum = row["sha256"] or "not published"
            lines.append(
                "| %s | `%s` | `%s` | %s | `%s` | [download](%s) |"
                % (
                    label,
                    row["name"],
                    row["folder"],
                    row["size_text"],
                    checksum,
                    row["url"],
                )
            )
    return "\n".join(lines)


def fill(manifest: dict, readme: Path) -> str:
    """The README with the table of the models in it."""

    text = readme.read_text(encoding="utf-8")
    table = markdown(manifest)
    if TABLE_MARKER not in text:
        raise SystemExit(
            "model_manifest: %s has no %s marker" % (readme, TABLE_MARKER)
        )
    return text.replace(TABLE_MARKER, table)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--json", action="store_true", help="the manifest as JSON")
    group.add_argument("--markdown", action="store_true", help="the table")
    group.add_argument(
        "--fill",
        metavar="README",
        help="the README with the table of the models in it",
    )
    parser.add_argument("--public", action="store_true",
                        help="omit profiles marked private")
    args = parser.parse_args(argv)

    manifest = build(public=args.public)

    if args.fill:
        sys.stdout.write(fill(manifest, Path(args.fill)))
    elif args.markdown:
        sys.stdout.write(markdown(manifest) + "\n")
    else:
        sys.stdout.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
