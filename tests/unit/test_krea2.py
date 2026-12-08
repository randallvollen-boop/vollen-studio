"""The Krea 2 family: the graphs, the state of the service, the Advisor,
and the recipe for adding a family of one's own.

Every test here talks to a fake ComfyUI or to the templates in this
checkout: no request ever leaves the machine and no real ComfyUI is
needed.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac import families as families_module
from studio_mac.advisor import (
    FLUX_MODEL_RULES,
    KREA_MODEL_RULES,
    MODEL_RULES,
    build_system_prompt,
)
from studio_mac.config import Settings
from studio_mac.connectors.local_comfy import LocalComfyConnector, _recipe_of
from studio_mac.families import (
    FAMILIES,
    FamilyBuilders,
    FamilyEngine,
    FamilySpec,
    family_by_engine,
    family_of,
)
from studio_mac.models import JobSubmitRequest
from studio_mac.workflows import load_template
from studio_mac.workflows_krea2 import apply_loras, build_krea2_edit, build_krea2_t2i

VENDOR = Path(__file__).resolve().parents[2] / "studio_mac" / "vendor"
QWEN_TEMPLATE = VENDOR / "qwen21_edit_gguf.api.json"
KREA_TEMPLATE = VENDOR / "krea2_gguf.api.json"

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The golden graphs of the Qwen path. They were made before the Krea
#: family came, and they must not move.

#: The files of the Krea 2 family. The projector is saved under the name
#: ComfyUI-GGUF pairs it with, and not under the name it has at its
#: source.
KREA_UNET = "Krea-2-Turbo-Q4_K_S-4.27bpw.gguf"
KREA_ENCODER = "Qwen3-VL-4B-Instruct-Q4_K_M.gguf"
KREA_MMPROJ = "Qwen3-VL-4B-Instruct-mmproj-F16.gguf"
KREA_VAE = "qwen_image_vae.safetensors"

#: The quant suffixes a GGUF file name may end with.
QUANT_SUFFIX = re.compile(
    r"[-_](?:IQ\d+[A-Z0-9_]*|Q\d+[A-Z0-9_]*|BF16|FP16|F16|F32)$",
    re.IGNORECASE,
)

#: The files of the Qwen profile this Mac runs.
QWEN_UNET = "qwen-image-2.1-turbo-Q4_K_M.gguf"
QWEN_ENCODER = "qwen3vl_8b_w4a8.safetensors"
QWEN_VAE = "qwen_image_2.1_vae_bf16.safetensors"
QWEN_LORA = "public-test-adapter.safetensors"


def encoder_stem(name: str) -> str:
    """The name of a text encoder without its quant suffix, in lower case.

    This is the rule of the ComfyUI-GGUF loader: a projector belongs to
    the encoder whose name it carries, so the loader reads the name of
    the encoder without its quant suffix and looks for it in the name of
    the projector.
    """

    return QUANT_SUFFIX.sub("", Path(name).stem).lower()


@pytest.fixture
def comfy_settings(tmp_path: Path) -> Settings:
    """Settings for a Mac whose ComfyUI folder lives in the temporary tree."""

    return Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_COMFY_URL": "http://127.0.0.1:8188",
            "STUDIO_MAC_COMFY_OUTPUT_ROOT": str(tmp_path / "comfy" / "output"),
            "STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT": str(
                tmp_path / "comfy" / "output" / "studio-mac"
            ),
        }
    )


def make_connector(
    settings: Settings,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    with_krea: bool = True,
    extra_templates: dict[str, Any] | None = None,
) -> LocalComfyConnector:
    templates: dict[str, Any] = {"qwen21": load_template(QWEN_TEMPLATE)}
    if with_krea:
        templates["krea2"] = load_template(KREA_TEMPLATE)
    templates.update(extra_templates or {})
    return LocalComfyConnector(
        settings=settings,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        workflow_templates=templates,
    )


def model_handler(files: dict[str, list[str]]) -> Callable[[httpx.Request], httpx.Response]:
    """A fake ComfyUI that holds the given files, by folder."""

    def handler(request: httpx.Request) -> httpx.Response:
        folder = request.url.path.rsplit("/", 1)[-1]
        if folder in files:
            return httpx.Response(200, json=list(files[folder]))
        return httpx.Response(200, json=[])

    return handler


def qwen_files() -> dict[str, list[str]]:
    return {
        "unet_gguf": [QWEN_UNET],
        "text_encoders": [QWEN_ENCODER],
        "clip_gguf": [],
        "vae": [QWEN_VAE],
        "loras": [QWEN_LORA],
    }


def krea_files(*, with_mmproj: bool = True) -> dict[str, list[str]]:
    """The files of this Mac with the Krea 2 files beside the Qwen ones."""

    clip_gguf = [KREA_ENCODER]
    if with_mmproj:
        clip_gguf.append(KREA_MMPROJ)
    return {
        "unet_gguf": [QWEN_UNET, KREA_UNET],
        "text_encoders": [QWEN_ENCODER],
        "clip_gguf": clip_gguf,
        "vae": [QWEN_VAE, KREA_VAE],
        "loras": [QWEN_LORA],
    }


def t2i_request(**overrides: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "quick",
        "connector_id": "local_comfy",
        "capability": "t2i",
        "prompt": "a quiet portrait in window light",
        "engine_id": "krea",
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
        "engine_id": "krea",
        "references": [{"job_id": "source-job"}],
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


# -- the graphs --------------------------------------------------------------


def test_the_krea_graph_carries_the_prompt_the_size_the_seed_and_the_prefix() -> None:
    template = load_template(KREA_TEMPLATE)
    graph, save_id = build_krea2_t2i(
        template,
        prompt="a quiet portrait in window light",
        width=1216,
        height=832,
        seed=1234,
        filename_prefix="studio-mac/job-1/image",
    )

    assert save_id == "9"
    assert graph["3"]["inputs"]["text"] == "a quiet portrait in window light"
    assert graph["4"]["inputs"]["text"] == ""
    assert graph["5"]["inputs"]["width"] == 1216
    assert graph["5"]["inputs"]["height"] == 832
    assert graph["6"]["inputs"]["seed"] == 1234
    assert graph["6"]["inputs"]["steps"] == 8
    assert graph["6"]["inputs"]["cfg"] == 1.0
    assert graph["6"]["inputs"]["sampler_name"] == "euler"
    assert graph["6"]["inputs"]["scheduler"] == "simple"
    assert graph["9"]["inputs"]["filename_prefix"] == "studio-mac/job-1/image"
    # The template is never touched.
    assert template["3"]["inputs"]["text"] == ""
    assert template["5"]["inputs"]["width"] == 1024
    assert template["6"]["inputs"]["seed"] == 0


def test_the_krea_graph_chains_one_loader_node_per_lora() -> None:
    """One loader node per LoRA, in the order they were chosen."""

    template = load_template(KREA_TEMPLATE)
    graph, _save_id = build_krea2_t2i(
        template,
        prompt="a quiet portrait in window light",
        width=1216,
        height=832,
        seed=1234,
        filename_prefix="studio-mac/job-1/image",
    )

    apply_loras(
        graph,
        loras=(
            ("studio-mac/one.safetensors", 0.5),
            ("studio-mac/two.safetensors", 1.25),
        ),
    )

    loras = list(nodes_of(graph, "LoraLoaderModelOnly").items())
    assert len(loras) == 2
    assert loras[0][1]["inputs"]["lora_name"] == "studio-mac/one.safetensors"
    assert loras[0][1]["inputs"]["strength_model"] == 0.5
    assert loras[1][1]["inputs"]["lora_name"] == "studio-mac/two.safetensors"
    assert loras[1][1]["inputs"]["strength_model"] == 1.25
    # The first LoRA rides the unet, the second rides the first, and the
    # sampler reads the model from the last one.
    assert loras[0][1]["inputs"]["model"] == ["1", 0]
    assert loras[1][1]["inputs"]["model"] == [loras[0][0], 0]
    assert graph["6"]["inputs"]["model"] == [loras[1][0], 0]


def test_the_krea_graph_refuses_a_seed_that_is_too_big() -> None:
    template = load_template(KREA_TEMPLATE)
    with pytest.raises(ValueError):
        build_krea2_t2i(
            template,
            prompt="x",
            width=512,
            height=512,
            seed=4294967296,
            filename_prefix="p",
        )


def test_the_krea_edit_rides_every_picture_and_the_reference_latent() -> None:
    template = load_template(KREA_TEMPLATE)
    graph, save_id = build_krea2_edit(
        template,
        prompt="put her in a red coat",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=99,
        filename_prefix="studio-mac/job-2/image",
    )

    assert save_id == "9"
    # The positive is the in-context encoder of the model.
    encoders = nodes_of(graph, "TextEncodeQwenImageEditPlus")
    assert len(encoders) == 1
    encoder = list(encoders.values())[0]
    assert encoder["inputs"]["prompt"] == "put her in a red coat"
    assert encoder["inputs"]["clip"] == ["2", 0]
    assert encoder["inputs"]["vae"] == ["7", 0]
    # Every picture rides its own socket, and is read small first.
    assert "image2" in encoder["inputs"]
    assert "image3" not in encoder["inputs"]
    first = encoder["inputs"]["image1"]
    second = encoder["inputs"]["image2"]
    assert graph[first[0]]["class_type"] == "ImageScaleToTotalPixels"
    assert graph[second[0]]["class_type"] == "ImageScaleToTotalPixels"
    assert graph[graph[first[0]]["inputs"]["image"][0]]["inputs"]["image"] == (
        "studio-mac/ref-1.png"
    )
    assert graph[graph[second[0]]["inputs"]["image"][0]]["inputs"]["image"] == (
        "studio-mac/ref-2-pose.png"
    )
    assert graph[first[0]]["inputs"]["megapixels"] == 1.0
    # A pose picture only lends a body position: it is read small.
    assert graph[second[0]]["inputs"]["megapixels"] == 0.25
    # The first picture is a latent too: that is what keeps the person.
    latents = nodes_of(graph, "VAEEncode")
    assert len(latents) == 1
    references = nodes_of(graph, "ReferenceLatent")
    assert len(references) == 1
    reference = list(references.values())[0]
    assert reference["inputs"]["latent"][0] in latents
    assert reference["inputs"]["conditioning"][0] in encoders
    # The sampler reads the reference, and the edit has its own sampling.
    assert graph["6"]["inputs"]["positive"] == [list(references)[0], 0]
    assert graph["6"]["inputs"]["steps"] == 12
    assert graph["6"]["inputs"]["cfg"] == 2.5
    assert graph["6"]["inputs"]["sampler_name"] == "euler"
    assert graph["6"]["inputs"]["scheduler"] == "simple"
    # The negative stays empty: the model does not use it.
    assert graph["4"]["inputs"]["text"] == ""
    assert graph["4"]["class_type"] == "CLIPTextEncode"


def test_the_krea_edit_follows_the_first_picture() -> None:
    template = load_template(KREA_TEMPLATE)
    graph, _save_id = build_krea2_edit(
        template,
        prompt="x",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="p",
    )

    sizes = nodes_of(graph, "GetImageSize")
    assert len(sizes) == 1
    size_id = list(sizes)[0]
    # GetImageSize answers with the width first and the height second.
    assert graph["5"]["inputs"]["width"] == [size_id, 0]
    assert graph["5"]["inputs"]["height"] == [size_id, 1]


def test_the_krea_edit_takes_a_size_of_its_own() -> None:
    template = load_template(KREA_TEMPLATE)
    graph, _save_id = build_krea2_edit(
        template,
        prompt="x",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="p",
        edit_size="set",
        width=512,
        height=768,
    )

    assert graph["5"]["inputs"]["width"] == 512
    assert graph["5"]["inputs"]["height"] == 768
    assert not nodes_of(graph, "GetImageSize")


def test_the_krea_edit_refuses_more_than_three_pictures() -> None:
    template = load_template(KREA_TEMPLATE)
    with pytest.raises(ValueError):
        build_krea2_edit(
            template,
            prompt="x",
            reference_images=["a.png", "b.png", "c.png", "d.png"],
            seed=1,
            filename_prefix="p",
        )


def test_the_krea_edit_refuses_a_request_without_a_picture() -> None:
    template = load_template(KREA_TEMPLATE)
    with pytest.raises(ValueError):
        build_krea2_edit(
            template, prompt="x", reference_images=[], seed=1, filename_prefix="p"
        )


# -- the state of the service ------------------------------------------------


async def test_the_spec_says_krea_is_unavailable_when_the_files_are_missing(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    krea = [engine for engine in t2i.engines if engine.id == "krea"][0]
    assert krea.proven is False
    assert krea.unavailable_reason == "Download the Krea 2 files in Settings"
    assert krea.family_label == "Krea 2"
    assert krea.family_id == "krea2"
    assert krea.speed_lora_options == (False,)
    assert krea.default_speed_lora is False


async def test_the_spec_says_krea_is_ready_when_the_files_are_there(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(krea_files()))
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    krea = [engine for engine in t2i.engines if engine.id == "krea"][0]
    assert krea.proven is True
    assert krea.unavailable_reason is None

    edit = [item for item in connector.spec.capabilities if item.id == "edit"][0]
    edit_krea = [engine for engine in edit.engines if engine.id == "krea"][0]
    assert edit_krea.proven is True
    assert (edit_krea.min_refs, edit_krea.max_refs) == (1, 3)


async def test_the_spec_says_krea_is_unavailable_without_the_projector(
    comfy_settings: Settings,
) -> None:
    """The mmproj of the text encoder is missing: the family is not here."""

    connector = make_connector(
        comfy_settings, model_handler(krea_files(with_mmproj=False))
    )
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    krea = [engine for engine in t2i.engines if engine.id == "krea"][0]
    assert krea.proven is False
    assert krea.unavailable_reason == "Download the Krea 2 files in Settings"


async def test_the_spec_says_krea_is_not_set_up_without_its_template(
    comfy_settings: Settings,
) -> None:
    """The files are on this Mac, but the graph that draws with them is not."""

    connector = make_connector(
        comfy_settings, model_handler(krea_files()), with_krea=False
    )
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    krea = [engine for engine in t2i.engines if engine.id == "krea"][0]
    assert krea.proven is False
    assert krea.unavailable_reason == "Krea 2 is not set up on this Mac"


async def test_the_model_status_carries_the_krea_files(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(krea_files()))
    rows = await connector.models_status()

    by_name = {row["name"]: row for row in rows}
    assert by_name[KREA_UNET]["family"] == "krea2"
    assert by_name[KREA_UNET]["family_label"] == "Krea 2"
    assert by_name[KREA_UNET]["folder"] == "unet_gguf"
    assert by_name[KREA_UNET]["present"] is True
    assert by_name[KREA_UNET]["source"].startswith("https://huggingface.co/")
    # The encoder and its projector are both GGUF files: they live in the
    # clip folder of ComfyUI.
    assert by_name[KREA_ENCODER]["folder"] == "clip_gguf"
    assert by_name[KREA_MMPROJ]["folder"] == "clip_gguf"
    assert by_name[KREA_VAE]["folder"] == "vae"


# -- the graphs the connector makes ------------------------------------------


def test_a_krea_request_rides_the_krea_graph(comfy_settings: Settings) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    graph, save_id = connector.build_workflow(
        t2i_request(width=1216, height=832, seed=4321)
    )

    assert save_id == "9"
    assert graph["3"]["inputs"]["text"] == "a quiet portrait in window light"
    assert graph["5"]["inputs"]["width"] == 1216
    assert graph["5"]["inputs"]["height"] == 832
    assert graph["6"]["inputs"]["seed"] == 4321
    assert not nodes_of(graph, "LoadImage")


def test_a_krea_edit_rides_the_krea_edit_graph(comfy_settings: Settings) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    graph, save_id = connector.build_workflow(
        edit_request(),
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        filename_prefix="studio-mac/job-3/image",
    )

    assert save_id == "9"
    assert len(nodes_of(graph, "TextEncodeQwenImageEditPlus")) == 1
    assert len(nodes_of(graph, "VAEEncode")) == 1
    assert len(nodes_of(graph, "ReferenceLatent")) == 1
    assert graph["6"]["inputs"]["steps"] == 12
    assert graph["6"]["inputs"]["cfg"] == 2.5
    assert graph["9"]["inputs"]["filename_prefix"] == "studio-mac/job-3/image"


def test_the_recipe_of_a_krea_graph_reads_the_seed_the_steps_and_the_size(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    graph, _save_id = connector.build_workflow(
        t2i_request(width=1216, height=832, seed=4321)
    )

    recipe = _recipe_of(graph)
    assert recipe["seed"] == 4321
    assert recipe["steps"] == 8
    assert recipe["width"] == 1216
    assert recipe["height"] == 832


# -- the Advisor -------------------------------------------------------------


def test_the_advisor_writes_the_krea_rules_for_a_krea_request() -> None:
    prompt = build_system_prompt(
        mode="picture",
        style="light",
        max_words=120,
        extra_guidance="",
        details={"engine_id": "krea"},
    )
    assert KREA_MODEL_RULES in prompt
    assert MODEL_RULES not in prompt
    assert FLUX_MODEL_RULES not in prompt


def test_the_operator_may_write_the_krea_rules_themselves() -> None:
    prompt = build_system_prompt(
        mode="picture",
        style="light",
        max_words=120,
        extra_guidance="",
        details={"engine_id": "krea"},
        custom={"krea_model_rules": "Say it plainly."},
    )
    assert "Say it plainly." in prompt
    assert KREA_MODEL_RULES not in prompt


def test_a_krea_render_is_scaled_from_the_qwen_time() -> None:
    from studio_mac import estimates

    qwen = estimates.typical_seconds(estimates.TURBO, 0, True)
    krea = estimates.family_typical(family_of("krea"), qwen, 0)
    # Eight steps, like the Turbo engine, and a smaller factor.
    assert krea == max(30, int(round(qwen * (8 / 8) * 0.8)))
    assert krea < qwen
    # A Krea render is counted apart from a Qwen one.
    assert estimates.engine_bucket(
        {"engine_id": "krea", "capability": "t2i"}
    ) == "krea"


# -- adding a family ---------------------------------------------------------


#: The template of the dummy family of the test: three nodes and nothing
#: else.
DUMMY_TEMPLATE: dict[str, Any] = {
    "1": {"class_type": "DummyLoader", "inputs": {"name": "dummy.safetensors"}},
    "2": {"class_type": "DummySampler", "inputs": {"seed": 0}},
    "3": {
        "class_type": "SaveImage",
        "inputs": {"images": ["2", 0], "filename_prefix": "studio-mac/dummy"},
    },
}


def _dummy_t2i(template: Any, request: Any) -> tuple[dict[str, Any], str]:
    """The builder of the dummy family: it patches the seed and the prefix."""

    graph = copy.deepcopy(dict(template))
    graph["2"]["inputs"]["seed"] = request.seed
    graph["3"]["inputs"]["filename_prefix"] = request.filename_prefix
    return graph, "3"


def _dummy_family() -> FamilySpec:
    """The family of the test: one engine, one graph, one best practice."""

    return FamilySpec(
        id="dummy",
        label="Dummy",
        engines=(
            FamilyEngine(
                id="dummy",
                label="Dummy",
                capabilities=frozenset({"t2i"}),
            ),
        ),
        files=(),
        template_name="dummy.api.json",
        builders=FamilyBuilders(t2i=_dummy_t2i),
        max_refs=1,
        advisor_rules_key="dummy_model_rules",
        advisor_rules_default="Best practice for Dummy on this Mac.",
        unavailable_reason="Download the Dummy files in Settings",
        not_set_up_reason="Dummy is not set up on this Mac",
    )


def test_a_family_added_in_the_test_appears_and_builds(
    comfy_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new family is one spec entry, one template and one builder.

    Nothing else is touched: the connector, the state of the service and
    the graphs all read the spec.
    """

    dummy = _dummy_family()
    monkeypatch.setattr(
        families_module, "FAMILIES", families_module.FAMILIES + (dummy,)
    )
    # The production indexes are plain dictionaries built when the module is
    # imported.  This test adds a family at runtime, so mirror the entries a
    # normal source-level addition would receive on import.
    monkeypatch.setitem(families_module.family_by_id, dummy.id, dummy)
    for engine in dummy.engines:
        monkeypatch.setitem(families_module.family_by_engine, engine.id, dummy)

    connector = make_connector(
        comfy_settings,
        model_handler({}),
        extra_templates={"dummy": copy.deepcopy(DUMMY_TEMPLATE)},
    )

    # The engine of the new family is in the state of the service.
    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    engine = [item for item in t2i.engines if item.id == "dummy"][0]
    assert engine.label == "Dummy"
    assert engine.family_id == "dummy"

    # The family is known to the registry of the families.
    assert family_of("dummy") is dummy
    assert family_by_engine["dummy"] is dummy

    # And the graph of the new family is built.
    graph, save_id = connector.build_workflow(
        t2i_request(engine_id="dummy", seed=77, width=512, height=512)
    )
    assert save_id == "3"
    assert graph["2"]["inputs"]["seed"] == 77
    assert graph["3"]["inputs"]["filename_prefix"] == "studio-mac/image"
    # The template of the new family is never touched.
    assert DUMMY_TEMPLATE["2"]["inputs"]["seed"] == 0


def test_the_best_practice_of_a_family_added_in_the_test_is_saved_and_shown(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A family of the test brings its own best practice with it.

    Nothing else is touched: the preferences, the instructions and the
    families the screen reads all come from the registry, so the part of
    the new family is there without a line of code anywhere else.
    """

    monkeypatch.setattr(
        families_module, "FAMILIES", families_module.FAMILIES + (_dummy_family(),)
    )

    # The text of the new family is saved under the name of its part.
    saved = client.patch(
        "/api/preferences",
        json={"advisor": {"family_rules": {"dummy_model_rules": "Say it plainly."}}},
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text

    # It comes back.
    body = client.get("/api/preferences").json()
    assert body["advisor"]["family_rules"] == {"dummy_model_rules": "Say it plainly."}

    # And the screen is told which family the part belongs to.
    settings_body = client.get("/api/settings").json()
    dummy = [
        family for family in settings_body["families"] if family["id"] == "dummy"
    ][0]
    assert dummy["advisor_rules_key"] == "dummy_model_rules"


def test_the_families_this_mac_knows() -> None:
    """The families, in the order they are shown."""

    assert [family.id for family in FAMILIES] == [
        "qwen21",
        "flux2-klein",
        "krea2",
    ]
    krea = [family for family in FAMILIES if family.id == "krea2"][0]
    assert krea.label == "Krea 2"
    assert krea.placeholder is False
    assert krea.max_refs == 3
    assert krea.advisor_rules_key == "krea_model_rules"
    assert krea.estimate_factor == 0.8
    assert [engine.id for engine in krea.engines] == ["krea"]
    assert krea.engines[0].capabilities == frozenset({"t2i", "edit"})
    assert [file.name for file in krea.files] == [
        KREA_UNET,
        KREA_ENCODER,
        KREA_MMPROJ,
        KREA_VAE,
    ]
    assert krea.files[0].sha256 == (
        "aed789ae9aa361aa8775bec16da647898d39b2cbbab8e15d35664e5778869c12"
    )
    assert krea.files[0].size_bytes == 6840259616
    # The projector is the file the source publishes under another name.
    projector = krea.files[2]
    assert projector.source.endswith("/mmproj-F16.gguf")
    assert projector.sha256 == (
        "1b9f4e92f0fbda14d7d7b58baed86039b8a980fe503d9d6a9393f25c0028f1fc"
    )
    # Every family in the registry is wired: none of them is a placeholder.
    for family in FAMILIES:
        assert family.placeholder is False


def test_the_projector_of_a_family_carries_the_name_of_its_encoder() -> None:
    """ComfyUI-GGUF pairs a projector with the encoder it names.

    The loader reads the name of the text encoder without its quant
    suffix, in lower case, and takes the projector whose own name
    carries it. A projector saved under any other name is never found,
    and the family stays unusable - so the rule is checked for every
    family, and not only for the one that has a projector today.
    """

    for family in FAMILIES:
        encoders = [
            file for file in family.files
            if file.folder == "text_encoders" and "mmproj" not in file.name.lower()
        ]
        projectors = [
            file for file in family.files
            if file.folder == "text_encoders" and "mmproj" in file.name.lower()
        ]
        for projector in projectors:
            assert projector.name.lower().endswith(".gguf")
            wanted = [encoder_stem(file.name) for file in encoders]
            assert any(stem in projector.name.lower() for stem in wanted), (
                family.id,
                projector.name,
            )

    # The Krea family is the one with a projector today: its name says
    # which encoder it belongs to.
    krea = [family for family in FAMILIES if family.id == "krea2"][0]
    projectors = [
        file for file in krea.files if "mmproj" in file.name.lower()
    ]
    assert [file.name for file in projectors] == [KREA_MMPROJ]
    assert encoder_stem(KREA_ENCODER) == "qwen3-vl-4b-instruct"
    assert encoder_stem(KREA_ENCODER) in KREA_MMPROJ.lower()
