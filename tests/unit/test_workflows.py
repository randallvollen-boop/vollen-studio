"""The workflow builders: the graph the Mac sends to ComfyUI.

The rules come from the build contract: the Turbo schedule is the speed
LoRA's own sigmas, the standard run is 25 steps without the LoRA, an edit
takes one to three references and never carries the MLX unload node.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from studio_mac.workflows import (
    MAX_REFERENCES,
    apply_loras,
    build_qwen21_edit_gguf_workflow,
    build_qwen21_gguf_t2i_workflow,
    load_template,
    sampler_steps,
    turbo_sigmas,
)

TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "studio_mac"
    / "vendor"
    / "qwen21_edit_gguf.api.json"
)


def template() -> dict:
    return load_template(TEMPLATE)


def nodes(graph: dict, class_type: str) -> list[tuple[str, dict]]:
    return [
        (node_id, node)
        for node_id, node in graph.items()
        if node.get("class_type") == class_type
    ]


def only(graph: dict, class_type: str) -> tuple[str, dict]:
    found = nodes(graph, class_type)
    assert len(found) == 1
    return found[0]


def test_template_is_the_vendored_graph() -> None:
    document = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    assert document == template()




def test_the_turbo_schedule_has_six_steps_and_a_terminal_zero() -> None:
    values = turbo_sigmas(832, 1216)
    assert len(values) == 7
    assert values[-1] == 0.0
    assert values == sorted(values, reverse=True)
    assert values == [1.0, 0.9675, 0.9329, 0.8563, 0.6651, 0.3984, 0.0]


def test_standard_is_25_steps_without_the_lora() -> None:
    graph, _ = build_qwen21_gguf_t2i_workflow(
        template(),
        prompt="a quiet portrait",
        width=1024,
        height=1024,
        seed=7,
        filename_prefix="studio-mac/job/image",
        speed_lora=False,
    )
    assert nodes(graph, "LoraLoaderModelOnly") == []
    _, sampler = only(graph, "KSampler")
    assert sampler["inputs"]["steps"] == 25
    assert nodes(graph, "ManualSigmas") == []
    assert sampler_steps(graph) == 25


def test_text_to_picture_carries_no_picture() -> None:
    graph, _ = build_qwen21_gguf_t2i_workflow(
        template(),
        prompt="a quiet portrait",
        width=832,
        height=1216,
        seed=1,
        filename_prefix="studio-mac/job/image",
        speed_lora=True,
    )
    assert nodes(graph, "LoadImage") == []
    _, latent = only(graph, "EmptyLatentImage")
    assert latent["inputs"]["width"] == 832
    assert latent["inputs"]["height"] == 1216


@pytest.mark.parametrize("count", [1, 2, 3])
def test_an_edit_takes_one_to_three_references(count: int) -> None:
    references = [f"studio-mac/ref-{index}.png" for index in range(1, count + 1)]
    graph, _ = build_qwen21_edit_gguf_workflow(
        template(),
        prompt="edit exactly this",
        reference_images=references,
        speed_lora=True,
        seed=99,
        filename_prefix="studio-mac/job/image",
    )
    assert len(nodes(graph, "LoadImage")) == count
    assert len(nodes(graph, "ImageScaleToTotalPixels")) == count
    _, encoder = only(graph, "TextEncodeQwenImage21")
    assert encoder["inputs"]["prompt"] == "edit exactly this"
    keys = sorted(key for key in encoder["inputs"] if key.startswith("images.image_"))
    assert keys == [f"images.image_{index}" for index in range(1, count + 1)]
    loaded = [
        node["inputs"]["image"]
        for _node_id, node in nodes(graph, "LoadImage")
    ]
    assert loaded == references


@pytest.mark.parametrize("count", [0, 1, 3])
def test_the_qwen_graph_carries_one_loader_node_per_lora(count: int) -> None:
    """Zero, one or three LoRAs: one loader node each, in order."""

    graph, _ = build_qwen21_gguf_t2i_workflow(
        template(),
        prompt="a quiet portrait",
        width=832,
        height=1216,
        seed=1,
        filename_prefix="studio-mac/job/image",
        speed_lora=True,
    )
    loras = [
        (f"studio-mac/lora-{index}.safetensors", 0.5 + index * 0.25)
        for index in range(count)
    ]

    apply_loras(graph, loras=loras)

    # The speed LoRA of the model is not one of the operator's own.
    mine = [
        (node_id, node)
        for node_id, node in nodes(graph, "LoraLoaderModelOnly")
        if str(node["inputs"]["lora_name"]).startswith("studio-mac/")
    ]
    assert len(mine) == count
    assert [node["inputs"]["lora_name"] for _id, node in mine] == [
        name for name, _strength in loras
    ]
    assert [node["inputs"]["strength_model"] for _id, node in mine] == [
        strength for _name, strength in loras
    ]
    # Every LoRA rides the one before it, and the cache of the Qwen graph
    # takes its model from the last one.
    for index in range(1, count):
        assert mine[index][1]["inputs"]["model"] == [mine[index - 1][0], 0]
    if count:
        _, cache = only(graph, "QwenImage21Cache")
        assert cache["inputs"]["model"] == [mine[-1][0], 0]


def test_an_edit_without_the_speed_lora_is_25_steps() -> None:
    graph, _ = build_qwen21_edit_gguf_workflow(
        template(),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png"],
        speed_lora=False,
        seed=1,
        filename_prefix="studio-mac/job/image",
    )
    assert nodes(graph, "LoraLoaderModelOnly") == []
    _, sampler = only(graph, "KSampler")
    assert sampler["inputs"]["steps"] == 25


def test_an_edit_needs_at_least_one_reference() -> None:
    with pytest.raises(ValueError):
        build_qwen21_edit_gguf_workflow(
            template(),
            prompt="edit",
            reference_images=[],
            seed=1,
            filename_prefix="studio-mac/job/image",
        )


def test_an_edit_takes_at_most_three_references() -> None:
    references = [f"ref-{index}.png" for index in range(1, MAX_REFERENCES + 2)]
    with pytest.raises(ValueError):
        build_qwen21_edit_gguf_workflow(
            template(),
            prompt="edit",
            reference_images=references,
            seed=1,
            filename_prefix="studio-mac/job/image",
        )


def test_a_seed_outside_the_range_is_refused() -> None:
    with pytest.raises(ValueError):
        build_qwen21_gguf_t2i_workflow(
            template(),
            prompt="a quiet portrait",
            width=1024,
            height=1024,
            seed=4294967296,
            filename_prefix="studio-mac/job/image",
        )


def test_the_graph_never_carries_the_mlx_unload_node() -> None:
    graph, _ = build_qwen21_edit_gguf_workflow(
        template(),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
    )
    assert nodes(graph, "Qwen21MLXUnload") == []


def test_the_template_is_never_mutated() -> None:
    document = template()
    before = json.dumps(document, sort_keys=True)
    build_qwen21_gguf_t2i_workflow(
        document,
        prompt="a quiet portrait",
        width=1024,
        height=1024,
        seed=5,
        filename_prefix="studio-mac/job/image",
        speed_lora=True,
    )
    build_qwen21_edit_gguf_workflow(
        document,
        prompt="edit",
        reference_images=["studio-mac/ref-1.png"],
        seed=5,
        filename_prefix="studio-mac/job/image",
    )
    assert json.dumps(document, sort_keys=True) == before


# --------------------------------------------------------------------------
# the size of an edit
# --------------------------------------------------------------------------


def test_an_edit_that_follows_its_first_picture_keeps_the_template() -> None:
    graph, _ = build_qwen21_edit_gguf_workflow(
        template(),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
    )
    _, encoder = only(graph, "TextEncodeQwenImage21")
    assert encoder["inputs"]["resolution"] == 1024
    _, sampler = only(graph, "KSampler")
    # The sampler takes the latent the encoder made: the picture follows
    # the first picture.
    assert sampler["inputs"]["latent_image"] == ["6", 2]
    assert nodes(graph, "EmptyLatentImage") == []
    _, scale = only(graph, "ImageScaleToTotalPixels")
    assert scale["inputs"]["megapixels"] == 1.0


def test_an_edit_with_a_size_of_its_own_starts_from_an_empty_latent() -> None:
    graph, _ = build_qwen21_edit_gguf_workflow(
        template(),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        edit_size="set",
        width=832,
        height=1216,
    )
    _, latent = only(graph, "EmptyLatentImage")
    assert latent["inputs"]["width"] == 832
    assert latent["inputs"]["height"] == 1216
    _, sampler = only(graph, "KSampler")
    assert sampler["inputs"]["latent_image"][0] != "6"
    assert sampler["inputs"]["latent_image"][1] == 0
    _, encoder = only(graph, "TextEncodeQwenImage21")
    assert encoder["inputs"]["resolution"] == 1024
    _, scale = only(graph, "ImageScaleToTotalPixels")
    assert scale["inputs"]["megapixels"] == 1.0


def test_a_small_edit_is_encoded_small_and_its_pictures_are_small() -> None:
    graph, _ = build_qwen21_edit_gguf_workflow(
        template(),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        edit_size="set",
        width=512,
        height=512,
    )
    _, encoder = only(graph, "TextEncodeQwenImage21")
    assert encoder["inputs"]["resolution"] == 512
    _, scale = only(graph, "ImageScaleToTotalPixels")
    assert scale["inputs"]["megapixels"] == 0.3


def test_a_large_edit_is_encoded_at_the_resolution_of_today() -> None:
    graph, _ = build_qwen21_edit_gguf_workflow(
        template(),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        edit_size="set",
        width=1440,
        height=1440,
    )
    _, encoder = only(graph, "TextEncodeQwenImage21")
    assert encoder["inputs"]["resolution"] == 1024
    _, scale = only(graph, "ImageScaleToTotalPixels")
    assert scale["inputs"]["megapixels"] == 1.0


def test_an_edit_with_a_size_of_its_own_needs_one() -> None:
    with pytest.raises(ValueError):
        build_qwen21_edit_gguf_workflow(
            template(),
            prompt="edit",
            reference_images=["studio-mac/ref-1.png"],
            seed=1,
            filename_prefix="studio-mac/job/image",
            edit_size="set",
        )


def test_an_unknown_size_of_an_edit_is_refused() -> None:
    with pytest.raises(ValueError):
        build_qwen21_edit_gguf_workflow(
            template(),
            prompt="edit",
            reference_images=["studio-mac/ref-1.png"],
            seed=1,
            filename_prefix="studio-mac/job/image",
            edit_size="stretch",
            width=512,
            height=512,
        )




# -- the model profiles ------------------------------------------------------






def test_the_turbo_profile_has_no_lora_and_the_official_schedule() -> None:
    from studio_mac.model_profiles import OFFICIAL8_SIGMAS, QWEN_TURBO_8, apply_profile
    from studio_mac.workflows import build_qwen21_gguf_t2i_workflow

    template = apply_profile(load_template(TEMPLATE), QWEN_TURBO_8)
    assert not [n for n in template.values() if n["class_type"] == "LoraLoaderModelOnly"]
    graph, _ = build_qwen21_gguf_t2i_workflow(
        template, prompt="p", width=832, height=1216, seed=1, filename_prefix="t",
        profile=QWEN_TURBO_8)
    sigmas = [n for n in graph.values() if n["class_type"] == "ManualSigmas"][0]
    assert sigmas["inputs"]["sigmas"] == ", ".join(str(s) for s in OFFICIAL8_SIGMAS)


def test_an_unknown_profile_falls_back_to_the_default() -> None:
    from studio_mac.model_profiles import DEFAULT_PROFILE_ID, profile_by_id

    assert profile_by_id("nope").id == DEFAULT_PROFILE_ID


def test_a_pose_picture_is_read_small() -> None:
    from studio_mac.workflows import POSE_MEGAPIXELS, build_qwen21_edit_gguf_workflow

    graph, _ = build_qwen21_edit_gguf_workflow(
        load_template(TEMPLATE), prompt="p",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=1, filename_prefix="t")
    scales = {}
    for node in graph.values():
        if node["class_type"] == "ImageScaleToTotalPixels":
            source = graph[node["inputs"]["image"][0]]["inputs"]["image"]
            scales[source] = node["inputs"]["megapixels"]
    assert scales["studio-mac/ref-1.png"] == 1.0
    assert scales["studio-mac/ref-2-pose.png"] == POSE_MEGAPIXELS
