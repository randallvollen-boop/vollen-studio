import copy
import json
from pathlib import Path

import pytest

from studio_mac import workflows_box

VENDOR = Path(__file__).resolve().parents[2] / "studio_mac" / "vendor"


def qwen_edit() -> dict:
    """The shipped Qwen edit graph, its picture named source.png."""

    graph = json.loads((VENDOR / "qwen21_edit_gguf.api.json").read_text())
    graph["5"]["inputs"]["image"] = "source.png"
    return graph


def of(graph: dict, class_type: str) -> list[tuple[str, dict]]:
    return [(k, n) for k, n in graph.items() if n["class_type"] == class_type]


def test_the_box_gets_a_margin_and_stays_inside_the_picture() -> None:
    assert workflows_box.box_pixels((1000, 800), (0.4, 0.4, 0.2, 0.2)) == (370, 296, 260, 208)
    x, y, w, h = workflows_box.box_pixels((1000, 800), (0.9, 0.9, 0.1, 0.1))
    assert x + w <= 1000 and y + h <= 800
    assert workflows_box.box_pixels((1000, 800), (0.5, 0.5, 0.001, 0.001))[2] == 64


def test_a_sigma_schedule_sampler_is_accepted() -> None:
    node_id, node = workflows_box._sampler({"7": {"class_type": "SamplerCustom"}})
    assert (node_id, node["class_type"]) == ("7", "SamplerCustom")


def test_the_box_is_inpainted_not_redrawn() -> None:
    template = qwen_edit()
    before = copy.deepcopy(template)
    graph, cut = workflows_box.apply_box(
        template, save_id="9", source_name="source.png",
        image_size=(1000, 800), box=(0.4, 0.4, 0.2, 0.2),
    )
    assert template == before
    assert cut == {"x": 370, "y": 296, "width": 260, "height": 208}
    # The sampler starts from the cut itself, masked to the box.
    sampler = graph["7"]["inputs"]
    noise_id = sampler["latent_image"][0]
    assert graph[noise_id]["class_type"] == "SetLatentNoiseMask"
    encode = graph[graph[noise_id]["inputs"]["samples"][0]]
    assert encode["class_type"] == "VAEEncode"
    # The model fades the change in at the edge of the box.
    assert graph[sampler["model"][0]]["class_type"] == "DifferentialDiffusion"
    assert graph[sampler["model"][0]]["inputs"]["model"] == ["2", 0]
    # The model sees the cut at about a megapixel, as the picture it edits.
    work_id = graph["6"]["inputs"]["images.image_1"][0]
    work = graph[work_id]["inputs"]
    assert work["width"] % 16 == 0 and work["height"] % 16 == 0
    assert 0.8e6 < work["width"] * work["height"] < 1.25e6


def test_only_the_drawn_box_is_laid_back_on_the_untouched_picture() -> None:
    graph, cut = workflows_box.apply_box(
        qwen_edit(), save_id="9", source_name="source.png",
        image_size=(1000, 800), box=(0.4, 0.4, 0.2, 0.2),
    )
    paste_id, paste = of(graph, "ImageCompositeMasked")[0]
    assert paste["inputs"]["destination"] == ["5", 0]
    assert (paste["inputs"]["x"], paste["inputs"]["y"]) == (370, 296)
    assert graph["9"]["inputs"]["images"] == [paste_id, 0]
    solids = [n["inputs"] for _, n in of(graph, "SolidMask")]
    assert {"value": 0.0, "width": cut["width"], "height": cut["height"]} in solids
    assert {"value": 1.0, "width": 200, "height": 160} in solids


def test_no_fade_where_the_box_meets_the_edge() -> None:
    graph, _ = workflows_box.apply_box(
        qwen_edit(), save_id="9", source_name="source.png",
        image_size=(1000, 800), box=(0.0, 0.0, 0.3, 0.3),
    )
    for _, node in of(graph, "FeatherMask"):
        assert node["inputs"]["left"] == 0 and node["inputs"]["top"] == 0
        assert node["inputs"]["right"] > 0 and node["inputs"]["bottom"] > 0


def test_a_graph_without_the_picture_is_refused() -> None:
    with pytest.raises(ValueError):
        workflows_box.apply_box(
            qwen_edit(), save_id="9", source_name="missing.png",
            image_size=(100, 100), box=(0.1, 0.1, 0.5, 0.5),
        )


