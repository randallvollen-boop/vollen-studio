"""The FLUX.2 Klein family: the graphs, the state of the service and the
Advisor.

Every test here talks to a fake ComfyUI or to the templates in this
checkout: no request ever leaves the machine and no real ComfyUI is
needed.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from studio_mac.advisor import FLUX_MODEL_RULES, MODEL_RULES, build_system_prompt
from studio_mac.config import Settings
from studio_mac.connectors.local_comfy import LocalComfyConnector, _recipe_of
from studio_mac.families import DEFAULT_FAMILY, FAMILIES, families, family_of
from studio_mac.models import JobSubmitRequest
from studio_mac.workflows import (
    load_template,
)
from studio_mac.workflows_flux2 import apply_loras, build_klein_edit, build_klein_t2i

VENDOR = Path(__file__).resolve().parents[2] / "studio_mac" / "vendor"
QWEN_TEMPLATE = VENDOR / "qwen21_edit_gguf.api.json"
KLEIN_TEMPLATE = VENDOR / "flux2_klein_gguf.api.json"

#: The golden graphs of the Qwen path, as they were before the Klein
#: family came. They were made from the code at commit d9242f51.

#: The files of the Qwen profile this Mac runs.
QWEN_UNET = "qwen-image-2.1-turbo-Q4_K_M.gguf"
QWEN_ENCODER = "qwen3vl_8b_w4a8.safetensors"
QWEN_VAE = "qwen_image_2.1_vae_bf16.safetensors"
QWEN_LORA = "public-test-adapter.safetensors"

#: The files of the Klein family.
KLEIN_UNET = "flux-2-klein-4b-Q4_K_M.gguf"
KLEIN_ENCODER = "Qwen3-4B-Q4_K_M.gguf"
KLEIN_VAE = "flux2-vae.safetensors"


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
    with_klein: bool = True,
) -> LocalComfyConnector:
    templates: dict[str, Any] = {"qwen21": load_template(QWEN_TEMPLATE)}
    if with_klein:
        templates["flux2-klein"] = load_template(KLEIN_TEMPLATE)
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


def klein_files() -> dict[str, list[str]]:
    return {
        "unet_gguf": [QWEN_UNET, KLEIN_UNET],
        "text_encoders": [QWEN_ENCODER],
        "clip_gguf": [KLEIN_ENCODER],
        "vae": [QWEN_VAE, KLEIN_VAE],
        "loras": [QWEN_LORA],
    }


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


def chain_of(graph: dict[str, Any], node_id: str) -> tuple[list[str], str]:
    """The chain of conditioning behind a node, and the node it starts at."""

    seen: list[str] = []
    current = str(node_id)
    while True:
        node = graph.get(current)
        if not isinstance(node, dict) or node.get("class_type") != "ReferenceLatent":
            return list(reversed(seen)), current
        seen.append(current)
        current = str(node["inputs"]["conditioning"][0])


# -- the graphs --------------------------------------------------------------


def test_the_klein_graph_carries_the_prompt_the_size_the_seed_and_the_prefix() -> None:
    template = load_template(KLEIN_TEMPLATE)
    graph, save_id = build_klein_t2i(
        template,
        prompt="a quiet portrait in window light",
        width=1216,
        height=832,
        seed=1234,
        filename_prefix="studio-mac/job-1/image",
    )

    assert save_id == "13"
    assert graph["4"]["inputs"]["text"] == "a quiet portrait in window light"
    assert graph["6"]["inputs"]["width"] == 1216
    assert graph["6"]["inputs"]["height"] == 832
    assert graph["7"]["inputs"]["width"] == 1216
    assert graph["7"]["inputs"]["height"] == 832
    assert graph["9"]["inputs"]["noise_seed"] == 1234
    assert graph["13"]["inputs"]["filename_prefix"] == "studio-mac/job-1/image"
    # The distilled model keeps its own steps and its own guidance.
    assert graph["7"]["inputs"]["steps"] == 4
    assert graph["10"]["inputs"]["cfg"] == 1.0
    # The template is never touched.
    assert template["4"]["inputs"]["text"] == ""
    assert template["6"]["inputs"]["width"] == 1024
    assert template["9"]["inputs"]["noise_seed"] == 0


def test_the_klein_graph_chains_one_loader_node_per_lora() -> None:
    """One loader node per LoRA, in the order they were chosen."""

    template = load_template(KLEIN_TEMPLATE)
    graph, _save_id = build_klein_t2i(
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
    # guider reads the model from the last one.
    assert loras[0][1]["inputs"]["model"] == ["1", 0]
    assert loras[1][1]["inputs"]["model"] == [loras[0][0], 0]
    assert graph["10"]["inputs"]["model"] == [loras[1][0], 0]


def test_the_klein_graph_refuses_a_seed_that_is_too_big() -> None:
    template = load_template(KLEIN_TEMPLATE)
    with pytest.raises(ValueError):
        build_klein_t2i(
            template,
            prompt="x",
            width=512,
            height=512,
            seed=4294967296,
            filename_prefix="p",
        )


def test_the_klein_edit_makes_a_chain_for_every_reference() -> None:
    template = load_template(KLEIN_TEMPLATE)
    graph, save_id = build_klein_edit(
        template,
        prompt="put her in a red coat",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2.png"],
        seed=99,
        filename_prefix="studio-mac/job-2/image",
    )

    assert save_id == "13"
    loads = nodes_of(graph, "LoadImage")
    assert [node["inputs"]["image"] for node in loads.values()] == [
        "studio-mac/ref-1.png",
        "studio-mac/ref-2.png",
    ]
    encodes = nodes_of(graph, "VAEEncode")
    assert len(encodes) == 2
    # Every encoder uses the VAE of the template.
    assert all(node["inputs"]["vae"] == ["3", 0] for node in encodes.values())
    references = nodes_of(graph, "ReferenceLatent")
    assert len(references) == 4

    # The guider reads the last reference of each chain.
    positive, positive_root = chain_of(graph, graph["10"]["inputs"]["positive"][0])
    negative, negative_root = chain_of(graph, graph["10"]["inputs"]["negative"][0])
    assert positive_root == "4"
    assert negative_root == "5"
    assert len(positive) == 2
    assert len(negative) == 2
    # Every reference of a chain carries the latent of its own picture.
    for node_id in positive + negative:
        latent = graph[node_id]["inputs"]["latent"]
        assert graph[latent[0]]["class_type"] == "VAEEncode"


def test_the_klein_edit_reads_a_pose_picture_small() -> None:
    template = load_template(KLEIN_TEMPLATE)
    graph, _save_id = build_klein_edit(
        template,
        prompt="x",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=1,
        filename_prefix="p",
    )

    scales = nodes_of(graph, "ImageScaleToTotalPixels")
    assert sorted(node["inputs"]["megapixels"] for node in scales.values()) == [
        0.25,
        1.0,
    ]
    assert all(node["inputs"]["upscale_method"] == "lanczos" for node in scales.values())
    assert all(node["inputs"]["resolution_steps"] == 1 for node in scales.values())


def test_the_klein_edit_follows_the_first_picture() -> None:
    template = load_template(KLEIN_TEMPLATE)
    graph, _save_id = build_klein_edit(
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
    assert graph["6"]["inputs"]["width"] == [size_id, 0]
    assert graph["6"]["inputs"]["height"] == [size_id, 1]
    assert graph["7"]["inputs"]["width"] == [size_id, 0]
    assert graph["7"]["inputs"]["height"] == [size_id, 1]


def test_the_klein_edit_takes_a_size_of_its_own() -> None:
    template = load_template(KLEIN_TEMPLATE)
    graph, _save_id = build_klein_edit(
        template,
        prompt="x",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="p",
        edit_size="set",
        width=512,
        height=768,
    )

    assert graph["6"]["inputs"]["width"] == 512
    assert graph["6"]["inputs"]["height"] == 768
    assert graph["7"]["inputs"]["width"] == 512
    assert graph["7"]["inputs"]["height"] == 768
    assert not nodes_of(graph, "GetImageSize")


def test_the_klein_edit_refuses_more_than_three_pictures() -> None:
    template = load_template(KLEIN_TEMPLATE)
    with pytest.raises(ValueError):
        build_klein_edit(
            template,
            prompt="x",
            reference_images=["a.png", "b.png", "c.png", "d.png"],
            seed=1,
            filename_prefix="p",
        )


def test_the_klein_edit_refuses_a_request_without_a_picture() -> None:
    template = load_template(KLEIN_TEMPLATE)
    with pytest.raises(ValueError):
        build_klein_edit(
            template, prompt="x", reference_images=[], seed=1, filename_prefix="p"
        )


# -- the families ------------------------------------------------------------


def test_the_family_of_an_engine() -> None:
    assert family_of("turbo").id == "qwen21"
    assert family_of("standard").id == "qwen21"
    assert family_of("edit").id == "qwen21"
    assert family_of("klein").id == "flux2-klein"
    # An engine this Mac does not know belongs to the family that is here.
    assert family_of("nonsense", fallback=DEFAULT_FAMILY).id == "qwen21"
    assert family_of(None, fallback=DEFAULT_FAMILY).id == "qwen21"


def test_the_families_carry_their_files_and_their_template() -> None:
    by_id = {family.id: family for family in FAMILIES}
    assert by_id["qwen21"].template_name == "qwen21_edit_gguf.api.json"
    assert by_id["flux2-klein"].template_name == "flux2_klein_gguf.api.json"
    assert by_id["qwen21"].advisor_rules_key == "model_rules"
    assert by_id["flux2-klein"].advisor_rules_key == "flux_model_rules"
    assert by_id["qwen21"].max_refs == 16
    assert by_id["flux2-klein"].max_refs == 3
    klein = by_id["flux2-klein"]
    assert [file.name for file in klein.files] == [
        KLEIN_UNET,
        KLEIN_ENCODER,
        KLEIN_VAE,
    ]
    assert klein.files[0].sha256 == (
        "0b25d143c8469b342bc5af3bce92b783bf6b0636d285f7b2f75e38af63af9a15"
    )


def test_the_qwen_family_follows_the_profile_the_settings_name(
    comfy_settings: Settings,
) -> None:
    other = dataclasses.replace(comfy_settings, model_profile="qwen-turbo-8")
    qwen = [family for family in families(other) if family.id == "qwen21"][0]
    assert "qwen-image-2.1-turbo-Q4_K_M.gguf" in [file.name for file in qwen.files]


# -- the state of the service ------------------------------------------------


async def test_the_spec_says_klein_is_unavailable_when_the_files_are_missing(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    klein = [engine for engine in t2i.engines if engine.id == "klein"][0]
    assert klein.proven is False
    assert klein.unavailable_reason == "Download the FLUX.2 Klein files in Settings"
    assert klein.speed_lora_options == (False,)
    assert klein.default_speed_lora is False
    # The Qwen engines are untouched.
    turbo = [engine for engine in t2i.engines if engine.id == "turbo"][0]
    assert turbo.proven is True
    assert turbo.unavailable_reason is None


async def test_the_spec_says_klein_is_ready_when_the_files_are_there(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(klein_files()))
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    klein = [engine for engine in t2i.engines if engine.id == "klein"][0]
    assert klein.proven is True
    assert klein.unavailable_reason is None
    assert klein.family_label == "FLUX.2 Klein 4B"

    edit = [item for item in connector.spec.capabilities if item.id == "edit"][0]
    edit_klein = [engine for engine in edit.engines if engine.id == "klein"][0]
    assert edit_klein.proven is True
    assert (edit_klein.min_refs, edit_klein.max_refs) == (1, 3)


async def test_the_spec_says_klein_is_not_set_up_without_its_template(
    comfy_settings: Settings,
) -> None:
    """The files are on this Mac, but the graph that draws with them is not.

    Klein needs both: without the template it cannot be drawn at all, and
    it says so instead of asking for files that are already there.
    """

    connector = make_connector(
        comfy_settings, model_handler(klein_files()), with_klein=False
    )
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    klein = [engine for engine in t2i.engines if engine.id == "klein"][0]
    assert klein.proven is False
    assert klein.unavailable_reason == "FLUX.2 Klein is not set up on this Mac"

    edit = [item for item in connector.spec.capabilities if item.id == "edit"][0]
    edit_klein = [engine for engine in edit.engines if engine.id == "klein"][0]
    assert edit_klein.proven is False
    assert edit_klein.unavailable_reason == "FLUX.2 Klein is not set up on this Mac"
    # The Qwen engines are untouched.
    turbo = [engine for engine in t2i.engines if engine.id == "turbo"][0]
    assert turbo.proven is True
    assert turbo.unavailable_reason is None


async def test_the_spec_says_the_qwen_engines_are_unavailable_when_the_files_are_missing(
    comfy_settings: Settings,
) -> None:
    """No Qwen file is on this Mac: the Qwen engines cannot run here."""

    connector = make_connector(comfy_settings, model_handler({}))
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    turbo = [engine for engine in t2i.engines if engine.id == "turbo"][0]
    assert turbo.proven is False
    assert turbo.unavailable_reason == "Download the Qwen-Image 2.1 files in Settings"
    standard = [engine for engine in t2i.engines if engine.id == "standard"][0]
    assert standard.proven is False
    assert standard.unavailable_reason == "Download the Qwen-Image 2.1 files in Settings"

    edit = [item for item in connector.spec.capabilities if item.id == "edit"][0]
    edit_engine = [engine for engine in edit.engines if engine.id == "edit"][0]
    assert edit_engine.proven is False
    assert edit_engine.unavailable_reason == "Download the Qwen-Image 2.1 files in Settings"


async def test_the_spec_leaves_the_qwen_engines_alone_when_comfyui_cannot_answer(
    comfy_settings: Settings,
) -> None:
    """ComfyUI did not answer: the files are unknown, not missing."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = make_connector(comfy_settings, handler)
    await connector.refresh_installed()

    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    turbo = [engine for engine in t2i.engines if engine.id == "turbo"][0]
    assert turbo.proven is True
    assert turbo.unavailable_reason is None
    standard = [engine for engine in t2i.engines if engine.id == "standard"][0]
    assert standard.unavailable_reason == "Not proven on this Mac yet"

    edit = [item for item in connector.spec.capabilities if item.id == "edit"][0]
    edit_engine = [engine for engine in edit.engines if engine.id == "edit"][0]
    assert edit_engine.unavailable_reason is None


async def test_the_model_status_carries_the_family_of_every_file(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(klein_files()))
    rows = await connector.models_status()

    by_name = {row["name"]: row for row in rows}
    assert by_name[KLEIN_UNET]["family"] == "flux2-klein"
    assert by_name[KLEIN_UNET]["family_label"] == "FLUX.2 Klein 4B"
    assert by_name[KLEIN_UNET]["present"] is True
    assert by_name[KLEIN_UNET]["source"].startswith("https://huggingface.co/")
    assert by_name[KLEIN_ENCODER]["folder"] == "clip_gguf"
    assert by_name[KLEIN_VAE]["folder"] == "vae"
    assert by_name[QWEN_UNET]["family"] == "qwen21"


async def test_the_model_status_is_unknown_when_comfyui_cannot_answer(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = make_connector(comfy_settings, handler)
    rows = await connector.models_status()
    assert rows
    assert all(row["present"] is None for row in rows)


# -- the graphs the connector makes ------------------------------------------


def test_a_klein_request_rides_the_klein_graph(comfy_settings: Settings) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    graph, save_id = connector.build_workflow(
        t2i_request(engine_id="klein", width=1216, height=832, seed=4321)
    )

    assert save_id == "13"
    assert graph["4"]["inputs"]["text"] == "a quiet portrait in window light"
    assert graph["6"]["inputs"]["width"] == 1216
    assert graph["6"]["inputs"]["height"] == 832
    assert graph["9"]["inputs"]["noise_seed"] == 4321
    assert not nodes_of(graph, "LoadImage")


def test_a_klein_edit_rides_the_klein_edit_graph(comfy_settings: Settings) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    graph, save_id = connector.build_workflow(
        edit_request(engine_id="klein"),
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2.png"],
        filename_prefix="studio-mac/job-3/image",
    )

    assert save_id == "13"
    assert len(nodes_of(graph, "VAEEncode")) == 2
    assert len(nodes_of(graph, "ReferenceLatent")) == 4
    assert graph["13"]["inputs"]["filename_prefix"] == "studio-mac/job-3/image"


def test_the_recipe_of_a_klein_graph_reads_the_seed_the_steps_and_the_size(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, model_handler(qwen_files()))
    graph, _save_id = connector.build_workflow(
        t2i_request(engine_id="klein", width=1216, height=832, seed=4321)
    )

    recipe = _recipe_of(graph)
    assert recipe["seed"] == 4321
    assert recipe["steps"] == 4
    assert recipe["width"] == 1216
    assert recipe["height"] == 832


# -- the Advisor -------------------------------------------------------------


def test_a_klein_request_is_counted_apart_from_a_qwen_one() -> None:
    from studio_mac import estimates

    assert estimates.engine_bucket(
        {"engine_id": "klein", "capability": "t2i"}
    ) == "klein"
    assert estimates.engine_bucket(
        {"engine_id": "klein", "capability": "edit"}
    ) == "klein"
    assert estimates.engine_bucket(
        {"engine_id": "turbo", "capability": "t2i"}
    ) == "turbo"


def test_a_klein_render_is_scaled_from_the_qwen_time() -> None:
    from studio_mac import estimates
    from studio_mac.families import KLEIN_FAMILY, family_by_id

    klein_family = family_by_id[KLEIN_FAMILY]
    qwen = estimates.typical_seconds(estimates.TURBO, 0, True)
    klein = estimates.family_typical(klein_family, qwen, 0)
    # Four steps instead of eight, and a smaller model.
    assert klein == max(30, int(round(qwen * (4 / 8) * 0.6)))
    assert klein < qwen
    # An edit never falls below half a minute.
    edit_qwen = estimates.typical_seconds(estimates.EDIT, 1, True)
    edit = estimates.family_typical(klein_family, edit_qwen, 1)
    assert edit == max(30, int(round(edit_qwen * (4 / 25) * 0.6)))
    assert edit >= 30


def test_the_advisor_writes_the_klein_rules_for_a_klein_request() -> None:
    prompt = build_system_prompt(
        mode="picture",
        style="light",
        max_words=120,
        extra_guidance="",
        details={"engine_id": "klein"},
    )
    assert FLUX_MODEL_RULES in prompt
    assert MODEL_RULES not in prompt


def test_the_advisor_writes_the_qwen_rules_for_a_qwen_request() -> None:
    prompt = build_system_prompt(
        mode="picture",
        style="light",
        max_words=120,
        extra_guidance="",
        details={"engine_id": "turbo"},
    )
    assert MODEL_RULES in prompt
    assert FLUX_MODEL_RULES not in prompt


def test_the_operator_may_write_the_klein_rules_themselves() -> None:
    prompt = build_system_prompt(
        mode="picture",
        style="light",
        max_words=120,
        extra_guidance="",
        details={"engine_id": "klein"},
        custom={"flux_model_rules": "Say it plainly."},
    )
    assert "Say it plainly." in prompt
    assert FLUX_MODEL_RULES not in prompt
