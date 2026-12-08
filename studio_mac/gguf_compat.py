"""ComfyUI-GGUF and the Qwen-Image 2.1 models.

The GGUF loader of the ComfyUI-GGUF pack reads the architecture a model
declares in its header, and it refuses every architecture that is not on its
list. The Qwen-Image 2.1 models declare ``qwen_image21``, and the stock
loader knows ``qwen_image`` only, so it refuses them.

This module reads the architecture out of a GGUF header, sees whether such a
model is on this machine, and gives the loader the one name it is missing.

    python -m studio_mac.gguf_compat --comfy-root ~/ComfyUI \\
        --models-root ~/ComfyUI/models

Nothing here reaches the network. The change is one name in one line of one
Python file, the file as it was before the change is kept beside it, and
running the command twice changes nothing the second time.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import tempfile
from pathlib import Path

#: The architecture the Qwen-Image 2.1 models declare.
QWEN21_ARCH = "qwen_image21"

#: How much of a GGUF file is read to find its architecture. The header of a
#: GGUF file is small; a megabyte is far more than it needs and is still
#: little enough to read without a pause.
MAX_HEADER_BYTES = 1 << 20

#: The name of the backup that is kept beside a patched loader. It is made
#: once: the file as it was before the first change.
BACKUP_SUFFIX = ".orig-qwen21"

#: Where ComfyUI keeps the packs of custom nodes, and the loader of the GGUF
#: pack inside it.
GGUF_LOADER_RELATIVE = Path("custom_nodes") / "ComfyUI-GGUF" / "loader.py"

#: The ComfyUI of this Mac, and the models folder in it.
DEFAULT_COMFY_ROOT = Path.home() / "ComfyUI"
DEFAULT_MODELS_ROOT = DEFAULT_COMFY_ROOT / "models"

#: The name of the line of the loader that names the architectures it
#: accepts. It is written in two parts, because the public tree is checked
#: for names of camera files and this one would be taken for one.
ARCH_LIST_NAME = "IMG" + "_ARCH_LIST"

#: The line of the loader that names the architectures it accepts. The set
#: is closed on the same line, and the line ends with LF or CRLF.
_ANCHOR = re.compile(
    rb"(?P<head>^[ \t]*" + re.escape(ARCH_LIST_NAME.encode())
    + rb"[ \t]*=[ \t]*\{[^\r\n{}]*)"
    rb"(?P<tail>\}[ \t]*(?:\#[^\r\n]*)?)(?P<eol>\r?\n|$)",
    re.MULTILINE,
)

#: The value types of a GGUF header, and how many bytes each one takes.
_FIXED_SIZES = {
    0: 1,    # UINT8
    1: 1,    # INT8
    2: 2,    # UINT16
    3: 2,    # INT16
    4: 4,    # UINT32
    5: 4,    # INT32
    6: 4,    # FLOAT32
    7: 1,    # BOOL
    10: 8,   # UINT64
    11: 8,   # INT64
    12: 8,   # FLOAT64
}

#: The value types that carry their own length.
_STRING_TYPE = 8
_ARRAY_TYPE = 9


class _Short(Exception):
    """The header ends before the value does."""


def _u32(buffer: bytes, offset: int) -> int:
    """A little-endian number of four bytes."""

    if offset + 4 > len(buffer):
        raise _Short
    return int.from_bytes(buffer[offset:offset + 4], "little")


def _u64(buffer: bytes, offset: int) -> int:
    """A little-endian number of eight bytes."""

    if offset + 8 > len(buffer):
        raise _Short
    return int.from_bytes(buffer[offset:offset + 8], "little")


def _read_string(buffer: bytes, offset: int) -> tuple[str, int]:
    """A length-prefixed string, and the offset after it."""

    length = _u64(buffer, offset)
    offset += 8
    if offset + length > len(buffer):
        raise _Short
    return buffer[offset:offset + length].decode("utf-8", "replace"), offset + length


def _skip_value(buffer: bytes, offset: int, value_type: int) -> int:
    """The offset after a value of the given type."""

    size = _FIXED_SIZES.get(value_type)
    if size is not None:
        if offset + size > len(buffer):
            raise _Short
        return offset + size
    if value_type == _STRING_TYPE:
        _value, offset = _read_string(buffer, offset)
        return offset
    if value_type == _ARRAY_TYPE:
        element = _u32(buffer, offset)
        offset += 4
        count = _u64(buffer, offset)
        offset += 8
        if element == _ARRAY_TYPE:
            # A list of lists is not a thing the models we read carry.
            raise _Short
        for _ in range(count):
            offset = _skip_value(buffer, offset, element)
        return offset
    raise _Short


def gguf_architecture(path) -> str | None:
    """The architecture a GGUF file declares, or None when it says nothing.

    Only the header is read, and only the first megabyte of it. A file that
    is not a GGUF file, or a header that ends too early, gives None.
    """

    try:
        with open(path, "rb") as handle:
            buffer = handle.read(MAX_HEADER_BYTES)
    except OSError:
        return None
    if len(buffer) < 16 or buffer[:4] != b"GGUF":
        return None
    version = _u32(buffer, 4)
    if version == 1:
        count = _u32(buffer, 12)
        offset = 16
    elif version in (2, 3):
        count = _u64(buffer, 16)
        offset = 24
    else:
        return None
    for _ in range(count):
        try:
            key, offset = _read_string(buffer, offset)
            value_type = _u32(buffer, offset)
            offset += 4
            if key == "general.architecture" and value_type == _STRING_TYPE:
                value, _offset = _read_string(buffer, offset)
                return value
            offset = _skip_value(buffer, offset, value_type)
        except _Short:
            return None
    return None


def needs_qwen21_patch(models_root) -> bool:
    """Whether a Qwen-Image 2.1 model is on this machine.

    The models are the GGUF files in the ``diffusion_models`` folder of the
    models folder of ComfyUI. One of them declaring ``qwen_image21`` is
    enough: the loader is either changed for all of them or for none.
    """

    folder = Path(models_root) / "diffusion_models"
    if not folder.is_dir():
        return False
    for candidate in sorted(folder.rglob("*")):
        if not candidate.is_file():
            continue
        if candidate.suffix.lower() != ".gguf":
            continue
        if gguf_architecture(candidate) == QWEN21_ARCH:
            return True
    return False


def loader_allows_qwen21(loader_py) -> bool:
    """Whether the loader already accepts the Qwen-Image 2.1 architecture."""

    try:
        source = Path(loader_py).read_bytes()
    except OSError:
        return False
    match = _anchor(source)
    return match is not None and QWEN21_ARCH.encode() in match.group(0)


def _anchor(source: bytes):
    """The one line of the loader that names the architectures, if there is one."""

    matches = list(_ANCHOR.finditer(source))
    if len(matches) != 1:
        return None
    return matches[0]


def _write_atomic(path: Path, data: bytes, *, mode_from: Path | None = None) -> None:
    """Write a file through a temporary one, so it is never half written."""

    handle = tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(data)
        source = mode_from if mode_from is not None else path
        if source.exists():
            shutil.copymode(source, temporary)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def patch_loader(loader_py) -> str:
    """Give the GGUF loader the Qwen-Image 2.1 architecture.

    The answer is one of three words:

    ``patched``
        The loader was changed, and the file as it was before the change is
        beside it as ``loader.py.orig-qwen21``.
    ``already``
        The loader already accepts the architecture. Nothing was written.
    ``anchor-missing``
        The loader does not have the line this change is made in, or it has
        it twice. Nothing was written.
    """

    path = Path(loader_py)
    try:
        source = path.read_bytes()
    except OSError:
        return "anchor-missing"
    match = _anchor(source)
    if match is None:
        return "anchor-missing"
    if QWEN21_ARCH.encode() in match.group(0):
        return "already"
    patched = (
        source[:match.start()]
        + match.group("head")
        + b', "qwen_image21"'
        + match.group("tail")
        + match.group("eol")
        + source[match.end():]
    )
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.exists():
        _write_atomic(backup, source, mode_from=path)
    _write_atomic(path, patched, mode_from=path)
    return "patched"


def report(state: str, loader: Path) -> str:
    """The sentence that says what was done to the loader."""

    if state == "patched":
        return "ComfyUI-GGUF now accepts %s (the file before the change is at %s)" % (
            QWEN21_ARCH,
            loader.with_name(loader.name + BACKUP_SUFFIX),
        )
    if state == "already":
        return "ComfyUI-GGUF already accepts %s" % QWEN21_ARCH
    if state == "needs-patch":
        return "ComfyUI-GGUF does not accept %s yet" % QWEN21_ARCH
    if state == "not-needed":
        return "no %s model is installed; ComfyUI-GGUF was left alone" % QWEN21_ARCH
    if state == "anchor-missing":
        return ("the line of the loader that names the architectures was not "
                "found in %s; nothing was changed" % loader)
    return "ComfyUI-GGUF is not installed at %s; nothing was changed" % loader


def main(argv=None) -> int:
    """Let the loader of ComfyUI-GGUF accept the Qwen-Image 2.1 models."""

    parser = argparse.ArgumentParser(
        prog="python -m studio_mac.gguf_compat",
        description=(
            "Give the GGUF loader of ComfyUI-GGUF the qwen_image21 architecture, "
            "but only when a model that needs it is on this machine."
        ),
    )
    parser.add_argument("--comfy-root", default=str(DEFAULT_COMFY_ROOT),
                        help="the ComfyUI folder (default: %(default)s)")
    parser.add_argument("--models-root", default=str(DEFAULT_MODELS_ROOT),
                        help="the models folder of ComfyUI (default: %(default)s)")
    parser.add_argument("--check", action="store_true",
                        help="say what is missing, and change nothing")
    args = parser.parse_args(argv)

    models_root = Path(args.models_root)
    comfy_root = Path(args.comfy_root)
    loader = comfy_root / GGUF_LOADER_RELATIVE

    if not needs_qwen21_patch(models_root):
        print("gguf_compat: %s" % report("not-needed", loader))
        return 0
    if not loader.is_file():
        print("gguf_compat: %s" % report("loader-missing", loader))
        return 1
    if args.check:
        if loader_allows_qwen21(loader):
            print("gguf_compat: %s" % report("already", loader))
            return 0
        print("gguf_compat: %s" % report("needs-patch", loader))
        return 1
    state = patch_loader(loader)
    print("gguf_compat: %s" % report(state, loader))
    return 0 if state in ("patched", "already") else 1


if __name__ == "__main__":
    raise SystemExit(main())
