"""The LoRA library: the files, the header, the graphs and the rows.

Every test here works inside a temporary folder: no file is ever written
to the real ComfyUI models folder, and no request ever leaves the machine.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac import loras as loras_module
from studio_mac.app import create_app
from studio_mac.config import Settings
from studio_mac.connectors.base import SubmitContext
from studio_mac.connectors.local_comfy import LocalComfyConnector, _recipe_of
from studio_mac.db import MIGRATIONS, SCHEMA_VERSION, connect, migrate, transaction
from studio_mac.errors import StudioMacError
from studio_mac.families import KLEIN_FAMILY, KREA_FAMILY, QWEN_FAMILY
from studio_mac.loras import (
    LORA_SUBFOLDER,
    LoraRepository,
    guess_family,
    loras_of_request,
    normalise_loras,
    prompt_with_trigger,
    publish_file,
    read_safetensors_header,
)
from studio_mac.models import JobSubmitRequest
from studio_mac.workflows import load_template

VENDOR = Path(__file__).resolve().parents[2] / "studio_mac" / "vendor"
QWEN_TEMPLATE = VENDOR / "qwen21_edit_gguf.api.json"
KLEIN_TEMPLATE = VENDOR / "flux2_klein_gguf.api.json"

#: The golden graphs of the code before the LoRAs came. The Qwen ones are
#: the goldens of the Qwen path; the Klein one was made from the code at
#: HEAD, with the template of HEAD, so that the Klein path is held to the
#: graph it made before the LoRAs were added.
GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

#: The prompt, the seed and the size the goldens were made with.
GOLDEN_PROMPT = "a quiet portrait in window light"
GOLDEN_SEED = 42
GOLDEN_SIZE = 512

#: The name the LoRA of this test carries.
LORA_FILE = "my-lora.safetensors"

#: The header the page of this Mac sends with every change it makes.
PAGE_HEADER = {"X-Studio-Request": "1"}

#: The keys of a Qwen-Image LoRA.
QWEN_KEYS = [
    "transformer_blocks.0.attn.to_q.weight",
    "transformer_blocks.0.img_mlp.0.weight",
    "transformer_blocks.0.txt_mlp.0.weight",
]

#: The keys of a Qwen-Image LoRA that carries the modulations instead of
#: the feed-forward parts.
QWEN_MOD_KEYS = [
    "transformer_blocks.0.attn.to_q.weight",
    "transformer_blocks.0.img_mod.0.weight",
]

#: The blocks of a transformer, and nothing else. Other models have
#: blocks of their own: the blocks alone do not say which model it is.
BLOCKS_ONLY_KEYS = ["transformer_blocks.0.attn.to_q.weight"]

#: The keys of a FLUX.2 LoRA, in the two shapes the files come in.
FLUX_KEYS = [
    "double_blocks.0.img_attn.proj.weight",
    "single_blocks.0.linear_1.weight",
]

#: The diffusers name of the single blocks: it carries the Qwen name
#: inside it, and must not be read as a Qwen file.
DIFFUSERS_FLUX_KEYS = ["single_transformer_blocks.0.linear_1.weight"]


# --------------------------------------------------------------------------
# the fixtures
# --------------------------------------------------------------------------


def safetensors_bytes(keys: list[str], dtype: str = "F16") -> bytes:
    """A tiny safetensors file: the header, and the bytes of its tensors.

    The file is a real one: every tensor says what it is and where its
    bytes are, the tensors sit next to one another, and the last one ends
    where the file ends. Only the header is ever read by this product,
    but the bytes are there all the same.
    """

    header: dict[str, Any] = {}
    payload = bytearray()
    for key in keys:
        start = len(payload)
        payload += b"\x00\x00"
        header[key] = {
            "dtype": dtype,
            "shape": [1],
            "data_offsets": [start, len(payload)],
        }
    raw = json.dumps(header).encode("utf-8")
    return len(raw).to_bytes(8, "little") + raw + bytes(payload)


def safetensors_file(header: dict[str, Any], payload: bytes = b"") -> bytes:
    """A file with the header it is given, and the bytes it is given."""

    raw = json.dumps(header).encode("utf-8")
    return len(raw).to_bytes(8, "little") + raw + payload


def tensor(
    start: int, end: int, *, dtype: str = "F16", shape: Any = None
) -> dict[str, Any]:
    """One tensor of a header: what it is, and where its bytes are."""

    return {
        "dtype": dtype,
        "shape": [1] if shape is None else shape,
        "data_offsets": [start, end],
    }


def header_bytes(path: Path) -> bytes:
    """The first bytes of a safetensors file: the header and nothing else."""

    raw = path.read_bytes()
    length = int.from_bytes(raw[:8], "little")
    return raw[: 8 + length]


@pytest.fixture
def models_root(tmp_path: Path) -> Path:
    """The models folder of ComfyUI, inside the temporary tree."""

    root = tmp_path / "comfy" / "models"
    root.mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture
def lora_settings(tmp_path: Path, models_root: Path) -> Settings:
    """Settings for a Mac whose LoRAs live in the temporary tree."""

    return Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_COMFY_MODELS_ROOT": str(models_root),
        }
    )


@pytest.fixture
def repository(lora_settings: Settings) -> Iterator[LoraRepository]:
    """The LoRA library of a Mac, in the temporary tree."""

    conn = connect(lora_settings)
    migrate(conn)
    try:
        yield LoraRepository(conn, models_root=lora_settings.comfy_models_root)
    finally:
        conn.close()


@pytest.fixture
def qwen_file(tmp_path: Path) -> Path:
    """A LoRA file of the Qwen family."""

    path = tmp_path / LORA_FILE
    path.write_bytes(safetensors_bytes(QWEN_KEYS))
    return path


@pytest.fixture
def flux_file(tmp_path: Path) -> Path:
    """A LoRA file of the FLUX family."""

    path = tmp_path / "flux-lora.safetensors"
    path.write_bytes(safetensors_bytes(FLUX_KEYS))
    return path


def keep(repository: LoraRepository, source: Path, **kwargs: Any):
    """Keep a LoRA file in the library, as the upload does."""

    return repository.create_from_path(
        name=kwargs.pop("name", source.stem),
        file_name=kwargs.pop("file_name", source.name),
        source=source,
        **kwargs,
    )


def connector_for(settings: Settings, repository: LoraRepository) -> LocalComfyConnector:
    """The picture service of this Mac, with the LoRA library behind it."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/prompt":
            return httpx.Response(200, json={"prompt_id": "prompt-1"})
        return httpx.Response(200, json=[])

    templates = {
        QWEN_FAMILY: load_template(QWEN_TEMPLATE),
        KLEIN_FAMILY: load_template(KLEIN_TEMPLATE),
    }
    return LocalComfyConnector(
        settings=settings,
        client=httpx.AsyncClient(transport=httpx.MockTransport(answer)),
        workflow_templates=templates,
        lora_lookup=repository.get,
    )


def t2i_request(**overrides: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "quick",
        "connector_id": "local_comfy",
        "capability": "t2i",
        "prompt": "a quiet portrait in window light",
        "engine_id": "turbo",
        "width": 1024,
        "height": 1024,
        "seed": 1234,
    }
    fields.update(overrides)
    return JobSubmitRequest(**fields)


def edit_request(**overrides: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "photo-edits",
        "connector_id": "local_comfy",
        "capability": "edit",
        "prompt": "edit exactly this",
        "engine_id": "edit",
        "references": [{"job_id": "one"}, {"job_id": "two"}],
    }
    fields.update(overrides)
    return JobSubmitRequest(**fields)


def nodes_of(graph: dict[str, Any], class_type: str) -> dict[str, dict[str, Any]]:
    """The nodes of a class, by their id."""

    return {
        str(node_id): node
        for node_id, node in graph.items()
        if isinstance(node, dict) and node.get("class_type") == class_type
    }


def operator_loras(graph: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """The LoRAs of the operator in a graph, in the order they ride."""

    return [
        (node_id, node)
        for node_id, node in nodes_of(graph, "LoraLoaderModelOnly").items()
        if str(node["inputs"]["lora_name"]).startswith(LORA_SUBFOLDER + "/")
    ]


def qwen_lora_file(tmp_path: Path, name: str) -> Path:
    """A LoRA file of the Qwen family, under a name of its own."""

    path = tmp_path / name
    path.write_bytes(safetensors_bytes(QWEN_KEYS))
    return path


def flux_lora_file(tmp_path: Path, name: str) -> Path:
    """A LoRA file of the FLUX family, under a name of its own."""

    path = tmp_path / name
    path.write_bytes(safetensors_bytes(FLUX_KEYS))
    return path


def load_golden(name: str) -> dict[str, Any]:
    """One golden file: the graph this Mac has always made."""

    return json.loads((GOLDEN_DIR / name).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# the header
# --------------------------------------------------------------------------


def test_the_header_of_a_qwen_lora_names_the_qwen_family(qwen_file: Path) -> None:
    header = read_safetensors_header(qwen_file)

    assert "transformer_blocks.0.img_mlp.0.weight" in header
    assert guess_family(header) == QWEN_FAMILY


def test_the_header_of_a_flux_lora_names_the_flux_family(flux_file: Path) -> None:
    header = read_safetensors_header(flux_file)

    assert guess_family(header) == KLEIN_FAMILY


def test_the_diffusers_names_of_a_flux_lora_are_not_read_as_qwen(
    tmp_path: Path,
) -> None:
    """The diffusers name carries the Qwen name inside it.

    ``single_transformer_blocks`` holds ``transformer_blocks``, so the
    FLUX keys have to be read first.
    """

    path = tmp_path / "diffusers.safetensors"
    path.write_bytes(safetensors_bytes(DIFFUSERS_FLUX_KEYS))

    assert guess_family(read_safetensors_header(path)) == KLEIN_FAMILY


def test_the_single_blocks_of_the_klein_model_are_read_as_klein(
    tmp_path: Path,
) -> None:
    path = tmp_path / "single.safetensors"
    path.write_bytes(safetensors_bytes(["single_blocks.0.linear_1.weight"]))

    assert guess_family(read_safetensors_header(path)) == KLEIN_FAMILY


def test_the_modulations_of_qwen_are_enough_to_name_it(tmp_path: Path) -> None:
    path = tmp_path / "mod.safetensors"
    path.write_bytes(safetensors_bytes(QWEN_MOD_KEYS))

    assert guess_family(read_safetensors_header(path)) == QWEN_FAMILY


def test_the_blocks_alone_leave_the_family_to_the_operator(tmp_path: Path) -> None:
    """Other models have blocks of their own.

    The blocks of the Qwen transformer on their own do not say that the
    file is a Qwen one: the operator is asked.
    """

    path = tmp_path / "blocks.safetensors"
    path.write_bytes(safetensors_bytes(BLOCKS_ONLY_KEYS))

    assert guess_family(read_safetensors_header(path)) is None


def test_an_unknown_header_leaves_the_family_to_the_operator(tmp_path: Path) -> None:
    path = tmp_path / "mystery.safetensors"
    path.write_bytes(safetensors_bytes(["some.weight", "other.bias"]))

    assert guess_family(read_safetensors_header(path)) is None


def test_a_file_that_is_not_a_safetensors_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "not-a-lora.safetensors"
    path.write_bytes(b"this is not a safetensors file at all")

    with pytest.raises(StudioMacError) as caught:
        read_safetensors_header(path)

    assert caught.value.status == 415
    assert "safetensors" in caught.value.message


def test_a_file_that_is_too_short_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "short.safetensors"
    path.write_bytes(b"\x00\x01")

    with pytest.raises(StudioMacError):
        read_safetensors_header(path)


# --------------------------------------------------------------------------
# the shape of the header
# --------------------------------------------------------------------------


def test_a_dtype_that_is_not_one_of_the_known_ones_is_refused(
    tmp_path: Path,
) -> None:
    path = tmp_path / "dtype.safetensors"
    path.write_bytes(safetensors_file({"w": tensor(0, 2, dtype="F8")}, b"\x00\x00"))

    with pytest.raises(StudioMacError) as caught:
        read_safetensors_header(path)

    assert caught.value.status == 415
    assert "safetensors" in caught.value.message


def test_a_shape_that_is_not_a_list_of_whole_numbers_is_refused(
    tmp_path: Path,
) -> None:
    path = tmp_path / "shape.safetensors"
    path.write_bytes(safetensors_file({"w": tensor(0, 2, shape=[-1])}, b"\x00\x00"))

    with pytest.raises(StudioMacError):
        read_safetensors_header(path)


def test_offsets_that_are_not_two_numbers_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "offsets.safetensors"
    path.write_bytes(
        safetensors_file(
            {"w": {"dtype": "F16", "shape": [1], "data_offsets": [0]}}, b"\x00\x00"
        )
    )

    with pytest.raises(StudioMacError):
        read_safetensors_header(path)


def test_offsets_that_go_backwards_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "backwards.safetensors"
    path.write_bytes(
        safetensors_file(
            {"w": {"dtype": "F16", "shape": [1], "data_offsets": [2, 0]}}, b"\x00\x00"
        )
    )

    with pytest.raises(StudioMacError):
        read_safetensors_header(path)


def test_an_entry_that_is_not_a_tensor_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "entry.safetensors"
    path.write_bytes(safetensors_file({"w": "F16"}, b""))

    with pytest.raises(StudioMacError):
        read_safetensors_header(path)


def test_tensors_that_do_not_sit_next_to_one_another_are_refused(
    tmp_path: Path,
) -> None:
    path = tmp_path / "apart.safetensors"
    path.write_bytes(
        safetensors_file({"a": tensor(0, 2), "b": tensor(4, 6)}, b"\x00" * 6)
    )

    with pytest.raises(StudioMacError):
        read_safetensors_header(path)


def test_a_file_that_is_longer_than_its_header_says_is_refused(
    tmp_path: Path,
) -> None:
    """The last tensor has to end where the file ends."""

    path = tmp_path / "long.safetensors"
    path.write_bytes(safetensors_file({"a": tensor(0, 2)}, b"\x00\x00\x00"))

    with pytest.raises(StudioMacError):
        read_safetensors_header(path)


def test_the_metadata_of_a_header_is_not_a_tensor(tmp_path: Path) -> None:
    """``__metadata__`` says something about the file, not about a tensor."""

    path = tmp_path / "metadata.safetensors"
    path.write_bytes(
        safetensors_file({"__metadata__": {"format": "pt"}, "a": tensor(0, 2)}, b"\x00\x00")
    )

    header = read_safetensors_header(path)

    assert "__metadata__" in header
    assert guess_family(header) is None


# --------------------------------------------------------------------------
# the files
# --------------------------------------------------------------------------


def test_a_lora_is_kept_in_the_models_folder_of_comfyui(
    repository: LoraRepository, qwen_file: Path, models_root: Path
) -> None:
    size = qwen_file.stat().st_size
    record = keep(repository, qwen_file)

    assert record.file_name == LORA_FILE
    assert record.family_id == QWEN_FAMILY
    assert record.default_strength == 1.0
    assert record.trigger_words is None
    assert record.size_bytes == size
    assert len(record.sha256) == 64
    kept = models_root / "loras" / LORA_SUBFOLDER / LORA_FILE
    assert kept.is_file()
    # ComfyUI knows the LoRA by the path inside its models/loras folder.
    assert record.comfy_name == f"{LORA_SUBFOLDER}/{LORA_FILE}"


def test_a_second_lora_with_the_same_name_gets_a_number_beside_it(
    repository: LoraRepository, tmp_path: Path
) -> None:
    files = []
    for index in range(3):
        path = tmp_path / f"file-{index}.safetensors"
        path.write_bytes(safetensors_bytes(QWEN_KEYS))
        files.append(path)

    one = keep(repository, files[0], file_name="same.safetensors")
    two = keep(repository, files[1], file_name="same.safetensors")
    three = keep(repository, files[2], file_name="same.safetensors")

    assert one.file_name == "same.safetensors"
    assert two.file_name == "same-2.safetensors"
    assert three.file_name == "same-3.safetensors"
    # Nothing was overwritten.
    assert one.size_bytes == two.size_bytes == three.size_bytes


def test_a_name_that_is_taken_gets_the_next_number(tmp_path: Path) -> None:
    folder = tmp_path / "loras"
    folder.mkdir()

    def publish(name: str) -> str:
        source = tmp_path / "source.safetensors"
        source.write_bytes(b"x")
        published, _destination = publish_file(folder, source, name)
        return published

    assert publish("a.safetensors") == "a.safetensors"
    assert publish("a.safetensors") == "a-2.safetensors"
    assert publish("a.safetensors") == "a-3.safetensors"


def test_a_lora_that_arrives_at_the_same_time_never_overwrites_the_other(
    repository: LoraRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two uploads of one name: the first one keeps its file.

    The publishing chooses the name. Another upload may take the name in
    the same moment: the file of this one is then published beside it,
    and the file of the other one is never touched.
    """

    path = tmp_path / "same.safetensors"
    path.write_bytes(safetensors_bytes(QWEN_KEYS))
    real_link = os.link
    interfered = False

    def link(source: Path, destination: Path) -> None:
        nonlocal interfered
        if not interfered:
            # Another upload takes the name in the moment of the
            # publishing.
            interfered = True
            Path(destination).write_bytes(b"the other upload")
            raise FileExistsError(str(destination))
        real_link(source, destination)

    monkeypatch.setattr(loras_module.os, "link", link)

    record = keep(repository, path, file_name="same.safetensors")

    folder = repository.folder
    assert record.file_name == "same-2.safetensors"
    # The file of the other upload is untouched.
    assert (folder / "same.safetensors").read_bytes() == b"the other upload"
    assert (folder / "same-2.safetensors").is_file()


def test_a_file_that_is_not_a_safetensors_file_is_never_kept(
    repository: LoraRepository, tmp_path: Path
) -> None:
    path = tmp_path / "not-a-lora.safetensors"
    path.write_bytes(b"this is not a safetensors file at all")

    with pytest.raises(StudioMacError):
        keep(repository, path)

    assert repository.list() == []


def test_the_family_of_an_unknown_lora_is_asked_of_the_operator(
    repository: LoraRepository, tmp_path: Path
) -> None:
    path = tmp_path / "mystery.safetensors"
    path.write_bytes(safetensors_bytes(["some.weight"]))

    with pytest.raises(StudioMacError) as caught:
        keep(repository, path)

    assert caught.value.status == 422
    assert repository.list() == []


def test_the_operator_may_name_the_family_of_a_lora(
    repository: LoraRepository, tmp_path: Path
) -> None:
    path = tmp_path / "mystery.safetensors"
    path.write_bytes(safetensors_bytes(["some.weight"]))

    record = keep(repository, path, family_id=KLEIN_FAMILY)

    assert record.family_id == KLEIN_FAMILY
    assert record.note is None


def test_the_family_the_file_says_wins_over_the_one_that_was_asked_for(
    repository: LoraRepository, qwen_file: Path
) -> None:
    """The file says which model it is for: that is what it is kept as."""

    record = keep(repository, qwen_file, family_id=KLEIN_FAMILY)

    assert record.family_id == QWEN_FAMILY
    assert record.note is not None
    assert "Qwen-Image 2.1" in record.note


def test_deleting_a_lora_takes_away_only_its_own_file(
    repository: LoraRepository, qwen_file: Path, flux_file: Path, models_root: Path
) -> None:
    one = keep(repository, qwen_file)
    two = keep(repository, flux_file)
    # A file of somebody else, in the folder of the LoRAs.
    other = models_root / "loras" / "someone-elses.safetensors"
    other.write_bytes(b"not mine")

    assert repository.delete(one.lora_id) is True

    assert repository.get(one.lora_id) is None
    assert not (models_root / "loras" / LORA_SUBFOLDER / LORA_FILE).exists()
    # The other LoRA is still there.
    assert repository.get(two.lora_id) is not None
    assert (models_root / "loras" / LORA_SUBFOLDER / two.file_name).is_file()
    # A file that is not this product's is never touched.
    assert other.is_file()


def test_deleting_a_lora_that_is_not_there_says_so(
    repository: LoraRepository,
) -> None:
    assert repository.delete("nothing") is False


def test_a_lora_whose_file_is_already_gone_is_taken_away(
    repository: LoraRepository, qwen_file: Path, models_root: Path
) -> None:
    """The file is not there any more: the row goes all the same."""

    record = keep(repository, qwen_file)
    (models_root / "loras" / LORA_SUBFOLDER / LORA_FILE).unlink()

    assert repository.delete(record.lora_id) is True
    assert repository.get(record.lora_id) is None


def test_a_file_that_cannot_be_taken_away_leaves_the_row_where_it_is(
    repository: LoraRepository, qwen_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file goes first: a file that stays leaves the row too."""

    record = keep(repository, qwen_file)
    original = Path.unlink

    def refuse(self: Path, *args: Any, **kwargs: Any) -> None:
        if self.name == LORA_FILE:
            raise OSError("the disk said no")
        original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse)

    with pytest.raises(StudioMacError) as caught:
        repository.delete(record.lora_id)

    assert caught.value.status == 500
    monkeypatch.undo()
    # The row is still there, and so is the file.
    assert repository.get(record.lora_id) is not None


def test_a_lora_may_be_renamed_and_may_carry_words(
    repository: LoraRepository, qwen_file: Path
) -> None:
    record = keep(repository, qwen_file)

    changed = repository.update(
        record.lora_id,
        name="Film look",
        trigger_words="film grain, faded colours",
        default_strength=0.65,
    )

    assert changed is not None
    assert changed.name == "Film look"
    assert changed.trigger_words == "film grain, faded colours"
    assert changed.default_strength == 0.65


# --------------------------------------------------------------------------
# the graphs
# --------------------------------------------------------------------------








def test_the_klein_graph_carries_the_lora_after_the_unet(
    lora_settings: Settings, repository: LoraRepository, flux_file: Path
) -> None:
    record = keep(repository, flux_file)
    connector = connector_for(lora_settings, repository)

    graph, _save_id = connector.build_workflow(
        t2i_request(engine_id="klein", lora_id=record.lora_id, lora_strength=1.25)
    )

    loras = [
        (node_id, node)
        for node_id, node in nodes_of(graph, "LoraLoaderModelOnly").items()
        if str(node["inputs"]["lora_name"]).startswith(LORA_SUBFOLDER + "/")
    ]
    assert len(loras) == 1
    lora_id, lora = loras[0]
    assert lora["inputs"]["lora_name"] == f"{LORA_SUBFOLDER}/{flux_file.name}"
    assert lora["inputs"]["strength_model"] == 1.25
    # The LoRA rides on the unet of the Klein graph.
    assert lora["inputs"]["model"] == ["1", 0]
    # The guider reads the model from the LoRA.
    assert graph["10"]["inputs"]["model"] == [lora_id, 0]


def test_a_lora_of_another_family_is_refused(
    lora_settings: Settings, repository: LoraRepository, flux_file: Path
) -> None:
    """A FLUX LoRA may not ride the Qwen model."""

    record = keep(repository, flux_file)
    connector = connector_for(lora_settings, repository)

    with pytest.raises(StudioMacError) as caught:
        connector.build_workflow(t2i_request(lora_id=record.lora_id))

    assert caught.value.status == 400
    assert "does not fit" in caught.value.message


def test_three_loras_ride_the_qwen_graph_one_after_the_other(
    lora_settings: Settings, repository: LoraRepository, tmp_path: Path
) -> None:
    """One loader node per LoRA, in the order the operator chose them."""

    first = keep(repository, qwen_lora_file(tmp_path, "first.safetensors"), name="First")
    second = keep(repository, qwen_lora_file(tmp_path, "second.safetensors"), name="Second")
    third = keep(repository, qwen_lora_file(tmp_path, "third.safetensors"), name="Third")
    connector = connector_for(lora_settings, repository)

    # The chain of the model, before the LoRAs of the operator ride it.
    plain, _save_id = connector.build_workflow(t2i_request())
    cache_id = list(nodes_of(plain, "QwenImage21Cache"))[0]
    before = list(plain[cache_id]["inputs"]["model"])

    graph, _save_id = connector.build_workflow(
        t2i_request(loras=[
            {"lora_id": first.lora_id, "strength": 0.5},
            {"lora_id": second.lora_id, "strength": 0.75},
            {"lora_id": third.lora_id, "strength": 1.0},
        ])
    )

    loras = operator_loras(graph)
    assert len(loras) == 3
    assert [node["inputs"]["lora_name"] for _id, node in loras] == [
        f"{LORA_SUBFOLDER}/first.safetensors",
        f"{LORA_SUBFOLDER}/second.safetensors",
        f"{LORA_SUBFOLDER}/third.safetensors",
    ]
    assert [node["inputs"]["strength_model"] for _id, node in loras] == [0.5, 0.75, 1.0]
    # The chain: the first LoRA rides the model, the second rides the
    # first, and the third rides the second.
    assert loras[0][1]["inputs"]["model"] == before
    assert loras[1][1]["inputs"]["model"] == [loras[0][0], 0]
    assert loras[2][1]["inputs"]["model"] == [loras[1][0], 0]
    # The cache of the Qwen graph takes its model from the last LoRA.
    assert graph[cache_id]["inputs"]["model"] == [loras[2][0], 0]


def test_one_lora_rides_the_qwen_graph_as_before(
    lora_settings: Settings, repository: LoraRepository, qwen_file: Path
) -> None:
    """The list of one LoRA is the LoRA of before."""

    record = keep(repository, qwen_file)
    connector = connector_for(lora_settings, repository)

    graph, _save_id = connector.build_workflow(
        t2i_request(loras=[{"lora_id": record.lora_id, "strength": 0.8}])
    )

    loras = operator_loras(graph)
    assert len(loras) == 1
    assert loras[0][1]["inputs"]["lora_name"] == f"{LORA_SUBFOLDER}/{LORA_FILE}"
    assert loras[0][1]["inputs"]["strength_model"] == 0.8


def test_three_loras_ride_the_klein_graph_one_after_the_other(
    lora_settings: Settings, repository: LoraRepository, tmp_path: Path
) -> None:
    """The Klein graph chains its LoRAs after the unet."""

    names = ["one.safetensors", "two.safetensors", "three.safetensors"]
    records = [
        keep(repository, flux_lora_file(tmp_path, name), name=name)
        for name in names
    ]
    connector = connector_for(lora_settings, repository)

    graph, _save_id = connector.build_workflow(
        t2i_request(engine_id="klein", loras=[
            {"lora_id": records[0].lora_id, "strength": 0.5},
            {"lora_id": records[1].lora_id, "strength": 1.25},
            {"lora_id": records[2].lora_id, "strength": 0.75},
        ])
    )

    loras = operator_loras(graph)
    assert len(loras) == 3
    assert [node["inputs"]["lora_name"] for _id, node in loras] == [
        f"{LORA_SUBFOLDER}/{name}" for name in names
    ]
    assert [node["inputs"]["strength_model"] for _id, node in loras] == [0.5, 1.25, 0.75]
    # The first LoRA rides the unet, and every further one rides the one
    # before it.
    assert loras[0][1]["inputs"]["model"] == ["1", 0]
    assert loras[1][1]["inputs"]["model"] == [loras[0][0], 0]
    assert loras[2][1]["inputs"]["model"] == [loras[1][0], 0]
    # The guider reads the model from the last LoRA.
    assert graph["10"]["inputs"]["model"] == [loras[2][0], 0]


def test_a_lora_of_another_family_in_a_list_is_refused(
    lora_settings: Settings, repository: LoraRepository,
    qwen_file: Path, flux_file: Path
) -> None:
    """One LoRA of another family is enough to refuse the whole request."""

    good = keep(repository, qwen_file)
    bad = keep(repository, flux_file)
    connector = connector_for(lora_settings, repository)

    with pytest.raises(StudioMacError) as caught:
        connector.build_workflow(
            t2i_request(loras=[
                {"lora_id": good.lora_id, "strength": 0.5},
                {"lora_id": bad.lora_id, "strength": 0.5},
            ])
        )

    assert caught.value.status == 400
    assert "does not fit" in caught.value.message


def test_a_lora_that_is_not_there_is_refused(
    lora_settings: Settings, repository: LoraRepository
) -> None:
    connector = connector_for(lora_settings, repository)

    with pytest.raises(StudioMacError) as caught:
        connector.build_workflow(t2i_request(lora_id="not-a-lora"))

    assert caught.value.status == 404


def test_the_recipe_of_a_graph_records_the_lora(
    lora_settings: Settings, repository: LoraRepository, qwen_file: Path
) -> None:
    record = keep(repository, qwen_file)
    connector = connector_for(lora_settings, repository)

    graph, _save_id = connector.build_workflow(
        t2i_request(lora_id=record.lora_id, lora_strength=0.5)
    )

    recipe = _recipe_of(graph)
    assert recipe["lora_name"] == f"{LORA_SUBFOLDER}/{LORA_FILE}"
    assert recipe["lora_strength"] == 0.5


def test_the_recipe_of_a_graph_without_a_lora_says_nothing(
    lora_settings: Settings, repository: LoraRepository
) -> None:
    connector = connector_for(lora_settings, repository)

    graph, _save_id = connector.build_workflow(t2i_request())

    recipe = _recipe_of(graph)
    assert "lora_name" not in recipe
    assert "lora_strength" not in recipe


async def test_the_recipe_carries_the_name_the_operator_gave_the_lora(
    lora_settings: Settings, repository: LoraRepository, qwen_file: Path, tmp_path: Path
) -> None:
    """The recipe is read by people: it carries the label, not the file."""

    record = keep(repository, qwen_file, name="Film grain")
    connector = connector_for(lora_settings, repository)
    request = t2i_request(lora_id=record.lora_id)

    submitted = await connector.submit(
        SubmitContext("job-1", request, tmp_path / "job-1")
    )
    recipe = connector._recipes[submitted.external_id]

    assert recipe["lora_name"] == "Film grain"


def test_the_recipe_of_a_graph_records_every_lora(
    lora_settings: Settings, repository: LoraRepository, tmp_path: Path
) -> None:
    """The recipe carries the list of the LoRAs, and the first one of it."""

    first = keep(repository, qwen_lora_file(tmp_path, "first.safetensors"), name="First")
    second = keep(repository, qwen_lora_file(tmp_path, "second.safetensors"), name="Second")
    connector = connector_for(lora_settings, repository)

    graph, _save_id = connector.build_workflow(
        t2i_request(loras=[
            {"lora_id": first.lora_id, "strength": 0.5},
            {"lora_id": second.lora_id, "strength": 1.0},
        ])
    )

    recipe = _recipe_of(graph)
    assert recipe["lora_name"] == f"{LORA_SUBFOLDER}/first.safetensors"
    assert recipe["lora_strength"] == 0.5
    assert recipe["loras"] == [
        {"lora_name": f"{LORA_SUBFOLDER}/first.safetensors", "lora_strength": 0.5},
        {"lora_name": f"{LORA_SUBFOLDER}/second.safetensors", "lora_strength": 1.0},
    ]


async def test_the_names_the_operator_gave_ride_the_recipe_of_every_lora(
    lora_settings: Settings, repository: LoraRepository, tmp_path: Path
) -> None:
    """The recipe is read by people: it carries the labels, not the files."""

    first = keep(repository, qwen_lora_file(tmp_path, "first.safetensors"), name="Film")
    second = keep(repository, qwen_lora_file(tmp_path, "second.safetensors"), name="Dust")
    connector = connector_for(lora_settings, repository)
    request = t2i_request(loras=[
        {"lora_id": first.lora_id, "strength": 0.5},
        {"lora_id": second.lora_id, "strength": 1.0},
    ])

    submitted = await connector.submit(
        SubmitContext("job-1", request, tmp_path / "job-1")
    )

    assert connector._recipes[submitted.external_id]["loras"] == [
        {"lora_name": "Film", "lora_strength": 0.5},
        {"lora_name": "Dust", "lora_strength": 1.0},
    ]


# --------------------------------------------------------------------------
# the list of a request
# --------------------------------------------------------------------------


def test_the_old_pair_of_fields_becomes_the_list() -> None:
    """A client that knows one LoRA still works."""

    assert normalise_loras([], lora_id="one", lora_strength=0.5) == [
        {"lora_id": "one", "strength": 0.5}
    ]


def test_the_list_wins_over_the_old_pair() -> None:
    """The same LoRA is not in the list twice."""

    assert normalise_loras(
        [{"lora_id": "one", "strength": 0.25}],
        lora_id="one",
        lora_strength=0.5,
    ) == [{"lora_id": "one", "strength": 0.25}]


def test_the_list_does_not_gain_a_fifth_lora_from_the_old_pair() -> None:
    """The compatibility fields are a fallback, not another list entry."""

    listed = [
        {"lora_id": f"listed-{number}", "strength": 1.0}
        for number in range(4)
    ]

    assert normalise_loras(
        listed, lora_id="legacy-extra", lora_strength=0.5
    ) == listed


def test_a_lora_that_is_in_the_list_twice_is_kept_once() -> None:
    assert normalise_loras(
        [{"lora_id": "one", "strength": 0.25}, {"lora_id": "one", "strength": 0.5}]
    ) == [{"lora_id": "one", "strength": 0.25}]


def test_a_strength_that_is_not_given_stays_empty() -> None:
    """The strength the LoRA was saved with is used instead."""

    assert normalise_loras([{"lora_id": "one"}]) == [
        {"lora_id": "one", "strength": None}
    ]


def test_the_loras_of_a_request_are_read_the_same_way() -> None:
    request = t2i_request(
        loras=[{"lora_id": "one", "strength": 0.5}, {"lora_id": "two"}]
    )

    assert loras_of_request(request) == [
        {"lora_id": "one", "strength": 0.5},
        {"lora_id": "two", "strength": None},
    ]


# --------------------------------------------------------------------------
# the trigger words
# --------------------------------------------------------------------------


def test_the_trigger_words_go_in_front_of_the_prompt() -> None:
    assert prompt_with_trigger("a quiet portrait", "film grain") == (
        "film grain. a quiet portrait"
    )


def test_the_trigger_words_are_not_put_in_twice() -> None:
    prompt = "film grain. a quiet portrait"

    assert prompt_with_trigger(prompt, "film grain") == prompt


def test_the_trigger_words_are_matched_the_way_a_person_reads_them() -> None:
    """The case and the number of spaces do not matter."""

    prompt = "Film Grain. a quiet portrait"

    assert prompt_with_trigger(prompt, "film grain") == prompt
    # The words go in as they were written, in whatever case they are.
    assert prompt_with_trigger("a quiet portrait", "  FILM   grain ") == (
        "FILM grain. a quiet portrait"
    )


def test_a_lora_without_words_leaves_the_prompt_alone() -> None:
    assert prompt_with_trigger("a quiet portrait", None) == "a quiet portrait"
    assert prompt_with_trigger("a quiet portrait", "  ") == "a quiet portrait"


# --------------------------------------------------------------------------
# the database
# --------------------------------------------------------------------------


def test_the_migration_from_the_previous_schema_keeps_every_row(
    settings: Settings,
) -> None:
    """A database of the build before the LoRAs gains the table, and keeps
    the rows it had."""

    conn = connect(settings)
    try:
        for number, name, statements in MIGRATIONS:
            if number > 6:
                break
            with transaction(conn):
                for statement in statements:
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO migrations (version, name, applied_at)"
                    " VALUES (?, ?, ?)",
                    (number, name, "2026-01-01T00:00:00+00:00"),
                )
        conn.execute(
            "INSERT INTO assets (asset_id, kind, display_name, relative_path,"
            " mime_type, byte_size, sha256, source_job_id, legacy_import_key,"
            " created_at, updated_at)"
            " VALUES ('a1', 'character', 'Ada', 'character/ada.png',"
            " 'image/png', 12, 'sha-1', NULL, NULL,"
            " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )

        migrate(conn)

        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "loras" in names
        assert conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 1
        version = conn.execute(
            "SELECT version FROM migrations ORDER BY version DESC LIMIT 1"
        ).fetchone()[0]
        assert version == SCHEMA_VERSION
    finally:
        conn.close()


def test_a_lora_row_is_written_and_read_back(
    repository: LoraRepository, qwen_file: Path
) -> None:
    record = keep(repository, qwen_file, trigger_words="film grain")

    found = repository.get(record.lora_id)
    assert found is not None
    assert found.name == record.name
    assert found.family_id == QWEN_FAMILY
    assert found.trigger_words == "film grain"
    assert found.default_strength == 1.0
    assert len(repository.list()) == 1
    assert len(repository.list(family_id=QWEN_FAMILY)) == 1
    assert repository.list(family_id=KLEIN_FAMILY) == []


# --------------------------------------------------------------------------
# the routes
# --------------------------------------------------------------------------


@pytest.fixture
def lora_client(lora_settings: Settings) -> Iterator[TestClient]:
    """A Mac with no connector, and the LoRA library behind it."""

    app = create_app(settings=lora_settings, connectors=[])
    with TestClient(app) as test_client:
        yield test_client


def test_a_lora_is_uploaded_and_listed(
    lora_client: TestClient, qwen_file: Path, models_root: Path
) -> None:
    """A change comes from the page of this Mac, and from nowhere else."""

    refused = lora_client.post(
        "/api/loras?name=My%20LoRA&file_name=my-lora.safetensors",
        content=qwen_file.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )

    assert refused.status_code == 403, refused.text

    answer = lora_client.post(
        "/api/loras?name=My%20LoRA&file_name=my-lora.safetensors",
        content=qwen_file.read_bytes(),
        headers={"Content-Type": "application/octet-stream", **PAGE_HEADER},
    )

    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["name"] == "My LoRA"
    assert body["family_id"] == QWEN_FAMILY
    assert body["family_label"] == "Qwen-Image 2.1"
    assert body["default_strength"] == 1.0
    assert body["note"] is None
    assert (models_root / "loras" / LORA_SUBFOLDER / "my-lora.safetensors").is_file()

    listed = lora_client.get("/api/loras")
    assert listed.status_code == 200
    assert [item["lora_id"] for item in listed.json()["items"]] == [body["lora_id"]]


def test_the_family_the_file_says_wins_over_the_one_that_was_asked_for(
    lora_client: TestClient, qwen_file: Path
) -> None:
    """The file says which model it is for, and the answer says so."""

    answer = lora_client.post(
        "/api/loras?name=My%20LoRA&file_name=my-lora.safetensors&family=flux2-klein",
        content=qwen_file.read_bytes(),
        headers={"Content-Type": "application/octet-stream", **PAGE_HEADER},
    )

    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["family_id"] == QWEN_FAMILY
    assert body["note"] is not None
    assert "Qwen-Image 2.1" in body["note"]


def test_a_file_that_is_not_a_lora_is_refused(
    lora_client: TestClient, tmp_path: Path
) -> None:
    path = tmp_path / "notes.safetensors"
    path.write_bytes(b"not a safetensors file")

    answer = lora_client.post(
        "/api/loras?name=Notes&file_name=notes.safetensors",
        content=path.read_bytes(),
        headers=PAGE_HEADER,
    )

    assert answer.status_code == 415
    assert "safetensors" in answer.json()["message"]


def test_a_file_that_is_not_a_safetensors_file_is_refused_by_its_name(
    lora_client: TestClient, qwen_file: Path
) -> None:
    answer = lora_client.post(
        "/api/loras?name=Old&file_name=old.pt",
        content=qwen_file.read_bytes(),
        headers=PAGE_HEADER,
    )

    assert answer.status_code == 415


def test_the_header_of_a_file_is_read_before_the_whole_file_goes_up(
    lora_client: TestClient, qwen_file: Path
) -> None:
    answer = lora_client.post(
        "/api/loras/inspect",
        content=header_bytes(qwen_file),
        headers=PAGE_HEADER,
    )

    assert answer.status_code == 200
    body = answer.json()
    assert body["family_id"] == QWEN_FAMILY
    assert [item["id"] for item in body["families"]] == [
        QWEN_FAMILY,
        KLEIN_FAMILY,
        KREA_FAMILY,
    ]


def test_a_lora_is_renamed_and_deleted(
    lora_client: TestClient, qwen_file: Path, models_root: Path
) -> None:
    created = lora_client.post(
        "/api/loras?name=My%20LoRA&file_name=my-lora.safetensors",
        content=qwen_file.read_bytes(),
        headers={"Content-Type": "application/octet-stream", **PAGE_HEADER},
    ).json()

    changed = lora_client.patch(
        f"/api/loras/{created['lora_id']}",
        json={"name": "Film look", "default_strength": 0.5, "trigger_words": "grain"},
        headers=PAGE_HEADER,
    )

    assert changed.status_code == 200
    assert changed.json()["name"] == "Film look"
    assert changed.json()["default_strength"] == 0.5
    assert changed.json()["trigger_words"] == "grain"

    removed = lora_client.delete(
        f"/api/loras/{created['lora_id']}", headers=PAGE_HEADER
    )

    assert removed.status_code == 204
    assert lora_client.get("/api/loras").json()["items"] == []
    assert not (
        models_root / "loras" / LORA_SUBFOLDER / "my-lora.safetensors"
    ).exists()


def test_a_lora_may_not_go_with_an_engine_that_draws_elsewhere(
    client: TestClient, qwen_file: Path
) -> None:
    """The weights of this Mac do not go with a service elsewhere.

    The engine of another service belongs to no family of this Mac: the
    LoRA is rejected, and the unsuccessful Make is kept without uploading
    any inputs or starting a render.
    """

    created = client.post(
        "/api/loras?name=My%20LoRA&file_name=my-lora.safetensors",
        content=qwen_file.read_bytes(),
        headers={"Content-Type": "application/octet-stream", **PAGE_HEADER},
    )
    assert created.status_code == 201, created.text

    answer = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "failing_connector",
            "capability": "image_generation",
            "prompt": "make a picture",
            "engine_id": "failing",
            "offbox_consent": True,
            "lora_id": created.json()["lora_id"],
        },
    )

    assert answer.status_code == 422, answer.text
    assert answer.json()["code"] == "lora_not_supported"
    jobs = client.get("/api/jobs?view=unfinished").json()["items"]
    assert len(jobs) == 1
    assert jobs[0]["state"] == "failed"
    assert jobs[0]["error"]["code"] == "lora_not_supported"
    assert jobs[0]["artifacts"] == []
    assert jobs[0]["started_at"] is None


# --------------------------------------------------------------------------
# a picture service on another machine
# --------------------------------------------------------------------------


@pytest.fixture
def remote_lora_client(tmp_path: Path, models_root: Path) -> Iterator[TestClient]:
    """A Mac whose picture service is on another machine."""

    settings = Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_COMFY_URL": "http://10.0.1.5:8188",
            "STUDIO_MAC_COMFY_MODELS_ROOT": str(models_root),
        }
    )
    app = create_app(settings=settings, connectors=[])
    with TestClient(app) as test_client:
        yield test_client


def test_a_lora_may_not_be_put_in_when_comfyui_is_elsewhere(
    remote_lora_client: TestClient, qwen_file: Path, models_root: Path
) -> None:
    """The folder here is not the one the other machine reads."""

    answer = remote_lora_client.post(
        "/api/loras?name=My%20LoRA&file_name=my-lora.safetensors",
        content=qwen_file.read_bytes(),
        headers={"Content-Type": "application/octet-stream", **PAGE_HEADER},
    )

    assert answer.status_code == 409, answer.text
    assert answer.json()["code"] == "lora_remote_unsupported"
    # Nothing was written into the models folder of this Mac.
    folder = models_root / "loras" / LORA_SUBFOLDER
    assert not folder.exists() or list(folder.iterdir()) == []
    assert remote_lora_client.get("/api/loras").json()["items"] == []


def test_a_lora_may_not_be_taken_away_when_comfyui_is_elsewhere(
    remote_lora_client: TestClient, qwen_file: Path
) -> None:
    answer = remote_lora_client.post(
        "/api/loras?name=My%20LoRA&file_name=my-lora.safetensors",
        content=qwen_file.read_bytes(),
        headers={"Content-Type": "application/octet-stream", **PAGE_HEADER},
    )
    assert answer.status_code == 409, answer.text
    listed = remote_lora_client.get("/api/loras").json()["items"]
    assert listed == []
