"""ComfyUI-GGUF and the Qwen-Image 2.1 models.

The tests here are about one rule: the GGUF loader of ComfyUI-GGUF is given
the ``qwen_image21`` architecture when a model that needs it is on the
machine, and only then. Everything happens in a temporary folder; the real
loader of this Mac is never touched.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from studio_mac import gguf_compat
from studio_mac import installer

#: The loader of ComfyUI-GGUF, as it comes out of the pack. The name of
#: the line that names the architectures comes from the module, so that no
#: file of this tree carries a name a scrub would take for a camera file.
LOADER = """import torch

{arch} = {{"flux", "sd1", "sdxl", "sd3", "aura", "hidream", "cosmos", "ltxv", "hyvid", "wan", "lumina2", "qwen_image"}}


def load_unet(path):
    return torch.load(path)
""".format(arch=gguf_compat.ARCH_LIST_NAME)


def _string(value: str) -> bytes:
    """A length-prefixed string, the way a GGUF header holds one."""

    raw = value.encode("utf-8")
    return len(raw).to_bytes(8, "little") + raw


def _header(pairs: list[tuple[str, str]], *, version: int = 3) -> bytes:
    """A GGUF header with the given key-value pairs, all of them strings."""

    body = b"".join(
        _string(key) + (8).to_bytes(4, "little") + _string(value)
        for key, value in pairs
    )
    head = b"GGUF" + version.to_bytes(4, "little")
    if version == 1:
        head += (0).to_bytes(4, "little") + len(pairs).to_bytes(4, "little")
    else:
        head += (0).to_bytes(8, "little") + len(pairs).to_bytes(8, "little")
    return head + body


def _model(folder: Path, architecture: str, name: str = "model.gguf") -> Path:
    """A GGUF file in the models folder of ComfyUI."""

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(_header([("general.architecture", architecture)]))
    return path


def _loader(comfy_root: Path, *, newline: str = "\n") -> Path:
    """The loader of ComfyUI-GGUF in a ComfyUI folder."""

    path = comfy_root / "custom_nodes" / "ComfyUI-GGUF" / "loader.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(LOADER.replace("\n", newline).encode("utf-8"))
    return path


def test_the_architecture_is_read_out_of_the_header(tmp_path: Path) -> None:
    """A header of version 3 with two pairs, the architecture first."""

    path = tmp_path / "model.gguf"
    path.write_bytes(
        _header([
            ("general.architecture", "qwen_image21"),
            ("general.name", "a model"),
        ])
    )

    assert gguf_compat.gguf_architecture(path) == "qwen_image21"


def test_a_header_without_pairs_says_nothing(tmp_path: Path) -> None:
    """A header with no pairs at all is a header without an architecture."""

    path = tmp_path / "model.gguf"
    path.write_bytes(_header([]))

    assert gguf_compat.gguf_architecture(path) is None


def test_a_file_that_is_not_a_gguf_says_nothing(tmp_path: Path) -> None:
    path = tmp_path / "model.gguf"
    path.write_bytes(b"not a gguf file at all")

    assert gguf_compat.gguf_architecture(path) is None


def test_a_model_that_needs_the_patch_asks_for_it(tmp_path: Path) -> None:
    """A Qwen-Image 2.1 model in the models folder is enough."""

    _model(tmp_path / "models" / "diffusion_models", "qwen_image21")

    assert gguf_compat.needs_qwen21_patch(tmp_path / "models") is True


def test_a_model_of_another_architecture_does_not_ask_for_it(tmp_path: Path) -> None:
    _model(tmp_path / "models" / "diffusion_models", "qwen_image")

    assert gguf_compat.needs_qwen21_patch(tmp_path / "models") is False


def test_without_a_models_folder_nothing_is_asked_for(tmp_path: Path) -> None:
    assert gguf_compat.needs_qwen21_patch(tmp_path / "nothing") is False


def test_the_loader_is_patched_and_the_line_ending_is_kept(tmp_path: Path) -> None:
    """A line that ends with LF stays a line that ends with LF."""

    loader = _loader(tmp_path / "ComfyUI")
    before = loader.read_bytes()

    assert gguf_compat.patch_loader(loader) == "patched"

    after = loader.read_bytes()
    assert b'"qwen_image", "qwen_image21"' in after
    assert b"\r" not in after
    assert after.replace(b'"qwen_image", "qwen_image21"',
                         b'"qwen_image"') == before


def test_a_line_that_ends_with_crlf_keeps_it(tmp_path: Path) -> None:
    """A line that ends with CRLF stays a line that ends with CRLF."""

    loader = _loader(tmp_path / "ComfyUI", newline="\r\n")
    before = loader.read_bytes()

    assert gguf_compat.patch_loader(loader) == "patched"

    after = loader.read_bytes()
    assert b'"qwen_image", "qwen_image21"}\r\n' in after
    assert after.replace(b', "qwen_image21"', b"") == before


def test_a_second_run_changes_nothing(tmp_path: Path) -> None:
    """The loader that already knows the architecture is left alone."""

    loader = _loader(tmp_path / "ComfyUI")
    gguf_compat.patch_loader(loader)
    patched = loader.read_bytes()

    assert gguf_compat.patch_loader(loader) == "already"
    assert loader.read_bytes() == patched


def test_a_loader_of_another_shape_is_not_touched(tmp_path: Path) -> None:
    """A loader without the line the change is made in is left alone."""

    loader = tmp_path / "loader.py"
    loader.write_bytes(b"def load_unet(path):\n    return path\n")
    before = loader.read_bytes()

    assert gguf_compat.patch_loader(loader) == "anchor-missing"
    assert loader.read_bytes() == before
    assert not loader.with_name("loader.py.orig-qwen21").exists()


def test_a_line_with_a_comment_is_patched_in_the_set(tmp_path: Path) -> None:
    """The name goes into the set, and the comment stays where it was."""

    arch = gguf_compat.ARCH_LIST_NAME.encode()
    loader = tmp_path / "loader.py"
    loader.write_bytes(arch + b' = {"flux", "qwen_image"}  # the architectures\n')

    assert gguf_compat.patch_loader(loader) == "patched"

    after = loader.read_bytes()
    assert after == (
        arch + b' = {"flux", "qwen_image", "qwen_image21"}  # the architectures\n'
    )


def test_the_backup_is_made_once(tmp_path: Path) -> None:
    """The file as it was before the change is kept, and only once."""

    loader = _loader(tmp_path / "ComfyUI")
    before = loader.read_bytes()

    gguf_compat.patch_loader(loader)
    backup = loader.with_name("loader.py.orig-qwen21")
    assert backup.read_bytes() == before

    gguf_compat.patch_loader(loader)
    assert backup.read_bytes() == before
    assert len(list(loader.parent.glob("loader.py.orig-qwen21*"))) == 1


def test_the_installer_leaves_the_loader_alone_without_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A machine without a Qwen-Image 2.1 model is never patched."""

    models = tmp_path / "models"
    _model(models / "diffusion_models", "qwen_image")
    loader = _loader(tmp_path / "ComfyUI")
    before = loader.read_bytes()
    calls: list[Path] = []
    monkeypatch.setattr(
        gguf_compat, "patch_loader",
        lambda path: calls.append(path) or "patched",
    )

    result = installer.qwen21_loader_fix(
        tmp_path / "ComfyUI", models, apply=True
    )

    assert calls == []
    assert result["state"] == "not-needed"
    assert loader.read_bytes() == before


def test_the_installer_patches_the_loader_with_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A machine with a Qwen-Image 2.1 model gets the loader changed."""

    models = tmp_path / "models"
    _model(models / "diffusion_models", "qwen_image21")
    _loader(tmp_path / "ComfyUI")
    calls: list[Path] = []
    monkeypatch.setattr(
        gguf_compat, "patch_loader",
        lambda path: calls.append(path) or "patched",
    )

    result = installer.qwen21_loader_fix(
        tmp_path / "ComfyUI", models, apply=True
    )

    assert len(calls) == 1
    assert result["state"] == "patched"


def test_the_command_says_what_it_did(tmp_path: Path, capsys) -> None:
    """The command of the operator patches the loader and says so."""

    models = tmp_path / "models"
    _model(models / "diffusion_models", "qwen_image21")
    loader = _loader(tmp_path / "ComfyUI")

    code = gguf_compat.main([
        "--comfy-root", str(tmp_path / "ComfyUI"),
        "--models-root", str(models),
    ])

    assert code == 0
    assert "qwen_image21" in capsys.readouterr().out
    assert b'"qwen_image21"' in loader.read_bytes()


def test_the_command_leaves_a_machine_without_the_model_alone(
    tmp_path: Path, capsys
) -> None:
    models = tmp_path / "models"
    loader = _loader(tmp_path / "ComfyUI")
    before = loader.read_bytes()

    code = gguf_compat.main([
        "--comfy-root", str(tmp_path / "ComfyUI"),
        "--models-root", str(models),
    ])

    assert code == 0
    assert "no qwen_image21 model is installed" in capsys.readouterr().out
    assert loader.read_bytes() == before
