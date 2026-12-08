"""Redo a box: an edit graph that redraws only a box of the picture.

Any edit graph whose first picture is the picture to change is turned
into a box edit with core ComfyUI nodes only, so it runs on any ComfyUI:

* the picture is cut to the box plus a margin (``ImageCrop``) and that
  cut is what the edit model sees;
* the edited cut is scaled back to the size of the cut (``ImageScale``);
* it is laid back onto the untouched picture through a soft-edged mask
  (``SolidMask`` + ``FeatherMask`` + ``ImageCompositeMasked``), so only
  the box changes and its edge blends in.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

#: How much room is left around the box, as a share of its size: the
#: model sees what surrounds the box and matches it.
MARGIN = 0.15
#: The smallest cut, in pixels: a tiny box still gives the model room.
MIN_SIDE = 64


def box_pixels(
    image_size: tuple[int, int], box: tuple[float, float, float, float]
) -> tuple[int, int, int, int]:
    """The cut of the picture: the box (fractions 0..1) plus its margin.

    Returns x, y, width, height in pixels, inside the picture and at
    least ``MIN_SIDE`` on each side (or the whole side when the picture is
    smaller).
    """

    width, height = int(image_size[0]), int(image_size[1])
    if width < 1 or height < 1:
        raise ValueError("the picture has no size")
    fx, fy, fw, fh = (float(value) for value in box)
    if fw <= 0 or fh <= 0:
        raise ValueError("the box has no size")
    left, top = fx * width, fy * height
    right, bottom = (fx + fw) * width, (fy + fh) * height
    pad_x, pad_y = (right - left) * MARGIN, (bottom - top) * MARGIN
    left, right = max(0.0, left - pad_x), min(float(width), right + pad_x)
    top, bottom = max(0.0, top - pad_y), min(float(height), bottom + pad_y)
    x, y = int(left), int(top)
    w, h = int(round(right)) - x, int(round(bottom)) - y
    w, h = max(w, min(MIN_SIDE, width)), max(h, min(MIN_SIDE, height))
    x, y = min(x, width - w), min(y, height - h)
    return x, y, w, h


#: The size the cut is drawn at, in pixels.
WORK_PIXELS = 1024 * 1024
#: How far into the box its edge fades, as a share of the box's short side.
FADE = 0.15


def _even(value: float) -> int:
    """A side the models take: a multiple of 16, at least 256."""

    return max(256, int(round(value / 16.0)) * 16)


def _add(graph: dict[str, Any], class_type: str, inputs: dict[str, Any]) -> str:
    node_id = _free_id(graph)
    graph[node_id] = {"class_type": class_type, "inputs": inputs}
    return node_id


def _sampler(graph: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """The node that samples the picture: a KSampler or a custom sampler."""

    for node_id, node in graph.items():
        if node.get("class_type") in (
            "KSampler", "SamplerCustom", "SamplerCustomAdvanced"
        ):
            return node_id, node
    raise ValueError("the graph has no sampler")


def _box_mask(
    graph: dict[str, Any], width: int, height: int,
    left: int, top: int, box_w: int, box_h: int, *, fade: int,
    edges: tuple[bool, bool, bool, bool],
) -> str:
    """A mask of ``width`` x ``height``: white in the box, fading in from
    the box's edge, except where the box meets the edge of the picture."""

    empty = _add(graph, "SolidMask", {"value": 0.0, "width": width, "height": height})
    solid = _add(graph, "SolidMask", {"value": 1.0, "width": max(8, box_w), "height": max(8, box_h)})
    soft = _add(graph, "FeatherMask", {
        "mask": [solid, 0],
        "left": 0 if edges[0] else fade, "top": 0 if edges[1] else fade,
        "right": 0 if edges[2] else fade, "bottom": 0 if edges[3] else fade,
    })
    return _add(graph, "MaskComposite", {
        "destination": [empty, 0], "source": [soft, 0],
        "x": max(0, left), "y": max(0, top), "operation": "add",
    })


def _inner_box(
    image_size: tuple[int, int],
    box: tuple[float, float, float, float],
    cut: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    """The drawn box in pixels, inside the cut and at least 8 on a side."""

    width, height = int(image_size[0]), int(image_size[1])
    x, y, w, h = cut
    fx, fy, fw, fh = (float(value) for value in box)
    bx = min(max(int(fx * width), x), x + w - 8)
    by = min(max(int(fy * height), y), y + h - 8)
    bw = max(8, min(int(round(fw * width)), x + w - bx))
    bh = max(8, min(int(round(fh * height)), y + h - by))
    return bx, by, bw, bh


def _links_to(graph: Mapping[str, Any], node_id: str) -> list[tuple[str, str]]:
    """Every (node, input) that reads output 0 of ``node_id``."""

    found: list[tuple[str, str]] = []
    for other_id, node in graph.items():
        for name, value in (node.get("inputs") or {}).items():
            if isinstance(value, list) and len(value) == 2 and str(value[0]) == node_id and value[1] == 0:
                found.append((other_id, name))
    return found


def _free_id(graph: Mapping[str, Any], start: int = 900) -> str:
    number = start
    while str(number) in graph:
        number += 1
    return str(number)


def apply_box(
    template: Mapping[str, Any],
    *,
    save_id: str,
    source_name: str,
    image_size: tuple[int, int],
    box: tuple[float, float, float, float],
    blend: bool = True,
) -> tuple[dict[str, Any], dict[str, int]]:
    """The edit graph, changed so that only the box is redrawn.

    ``blend`` fades the change in at the edge of the box (differential
    diffusion).

    ``source_name`` is the uploaded name of the picture to change: its
    ``LoadImage`` node is found by that name. Returns the new graph and the
    cut in pixels. The template is never changed.
    """

    graph = copy.deepcopy(dict(template))
    load_id = next(
        (
            node_id
            for node_id, node in graph.items()
            if node.get("class_type") == "LoadImage"
            and (node.get("inputs") or {}).get("image") == source_name
        ),
        None,
    )
    if load_id is None:
        raise ValueError("the picture to change is not in the graph")
    save = graph.get(str(save_id))
    if not save or "images" not in (save.get("inputs") or {}):
        raise ValueError("the graph has no picture to save")

    x, y, w, h = box_pixels(image_size, box)
    width, height = int(image_size[0]), int(image_size[1])
    bx, by, bw, bh = _inner_box(image_size, box, (x, y, w, h))
    readers = _links_to(graph, load_id)

    # The cut, at a size the model draws well (about a megapixel).
    scale = (WORK_PIXELS / float(w * h)) ** 0.5
    work_w, work_h = _even(w * scale), _even(h * scale)
    crop_id = _add(graph, "ImageCrop", {"image": [load_id, 0], "width": w, "height": h, "x": x, "y": y})
    work_id = _add(graph, "ImageScale", {
        "image": [crop_id, 0], "upscale_method": "lanczos",
        "width": work_w, "height": work_h, "crop": "disabled",
    })
    for reader_id, name in readers:
        graph[reader_id]["inputs"][name] = [work_id, 0]

    # Inpaint, not redraw: the cut is the starting picture, only the box may
    # change, and its edge changes less and less (differential diffusion),
    # so lines that cross the border carry on instead of being redrawn.
    sampler_id, sampler = _sampler(graph)
    decode = next(n for n in graph.values() if n.get("class_type") == "VAEDecode")
    vae = decode["inputs"]["vae"]
    encode_id = _add(graph, "VAEEncode", {"pixels": [work_id, 0], "vae": vae})
    sx, sy = work_w / float(w), work_h / float(h)
    work_mask = _box_mask(
        graph, work_w, work_h,
        round((bx - x) * sx), round((by - y) * sy), round(bw * sx), round(bh * sy),
        fade=max(8, int(min(bw * sx, bh * sy) * FADE)),
        edges=(bx == 0, by == 0, bx + bw >= width, by + bh >= height),
    )
    noise_id = _add(graph, "SetLatentNoiseMask", {"samples": [encode_id, 0], "mask": [work_mask, 0]})
    sampler["inputs"]["latent_image"] = [noise_id, 0]
    if blend:
        model_holder = sampler if "model" in sampler["inputs"] else graph[str(sampler["inputs"]["guider"][0])]
        soft_id = _add(graph, "DifferentialDiffusion", {"model": model_holder["inputs"]["model"]})
        model_holder["inputs"]["model"] = [soft_id, 0]

    # The drawn cut goes back to its size and onto the untouched picture,
    # through the same soft edge.
    edited = save["inputs"]["images"]
    scale_id = _add(graph, "ImageScale", {
        "image": edited, "upscale_method": "lanczos",
        "width": w, "height": h, "crop": "disabled",
    })
    feather_id = _box_mask(
        graph, w, h, bx - x, by - y, bw, bh,
        fade=max(4, int(min(bw, bh) * FADE)),
        edges=(bx == 0, by == 0, bx + bw >= width, by + bh >= height),
    )
    paste_id = _add(graph, "ImageCompositeMasked", {
        "destination": [load_id, 0], "source": [scale_id, 0],
        "x": x, "y": y, "resize_source": False, "mask": [feather_id, 0],
    })
    save["inputs"]["images"] = [paste_id, 0]
    return graph, {"x": x, "y": y, "width": w, "height": h}
