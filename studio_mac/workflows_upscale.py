"""The Real-ESRGAN picture upscale.

One picture in, one picture out: the graph is four core ComfyUI nodes and
is small enough to be written here instead of being shipped as a template.

The files of the two engines live in the ``upscale_models`` folder of
ComfyUI. An engine is only offered when its file is there: without the
file the machine cannot make a picture bigger that way.
"""

from __future__ import annotations

from typing import Any

#: The node classes the graph needs of ComfyUI.
UPSCALE_NODE_CLASSES: tuple[str, ...] = (
    "LoadImage",
    "UpscaleModelLoader",
    "ImageUpscaleWithModel",
    "SaveImage",
)

#: The engine id of every scale, and the file of it.
ENGINE_FILES: dict[str, str] = {
    "esrgan_2x": "RealESRGAN_x2plus.pth",
    "esrgan_4x": "RealESRGAN_x4plus.pth",
}

#: How much bigger every engine makes the picture.
ENGINE_SCALE: dict[str, int] = {
    "esrgan_2x": 2,
    "esrgan_4x": 4,
}

#: The names the engines are shown under.
ENGINE_LABELS: dict[str, str] = {
    "esrgan_2x": "Real-ESRGAN 2x",
    "esrgan_4x": "Real-ESRGAN 4x",
}

#: The longest side the finished picture may have. There is no 4096 cap:
#: a picture may be made four times as big as it was.
MAX_OUTPUT_SIDE = 16384

#: The most pixels the finished picture may have.
MAX_OUTPUT_PIXELS = 268_000_000


def build_upscale_workflow(
    picture_name: str, engine_id: str, filename_prefix: str
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """The graph that makes one picture bigger.

    The picture goes in through ``LoadImage``, the model of the engine
    through ``UpscaleModelLoader``, and the bigger picture comes out of
    ``ImageUpscaleWithModel``. The one save node is named back, so the
    connector knows which of the files of ComfyUI is the answer.
    """

    picture = str(picture_name or "").strip()
    if not picture:
        raise ValueError("the upscale workflow needs a picture")
    engine = str(engine_id or "").strip()
    model_file = ENGINE_FILES.get(engine)
    if model_file is None:
        raise ValueError(f"the upscale workflow does not know the engine {engine!r}")
    prefix = str(filename_prefix or "").strip() or "studio-mac/upscale"
    graph: dict[str, Any] = {
        "1": {"class_type": "LoadImage", "inputs": {"image": picture}},
        "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": model_file}},
        "3": {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]},
        },
        "4": {
            "class_type": "SaveImage",
            "inputs": {"images": ["3", 0], "filename_prefix": prefix},
        },
    }
    return graph, ("4",)


def output_size(width: int, height: int, engine_id: str) -> tuple[int, int]:
    """The size the finished picture would have.

    The engine does not change the shape of a picture, only its size:
    the long side stays the long side.
    """

    scale = ENGINE_SCALE[str(engine_id)]
    return int(width) * scale, int(height) * scale


def too_big(width: int, height: int, engine_id: str) -> bool:
    """Whether the finished picture would be too big to open.

    A picture that comes out wider than the longest side, or bigger in
    pixels than a program may hold, is refused before it is made.
    """

    out_width, out_height = output_size(width, height, engine_id)
    if max(out_width, out_height) > MAX_OUTPUT_SIDE:
        return True
    return out_width * out_height > MAX_OUTPUT_PIXELS


# -- the upscale of a clip ----------------------------------------------------
#
# A clip is never sent through ComfyUI whole: every frame of it would sit in
# memory as four-byte floats. It goes in short chunks, one prompt each.

#: The node classes the graph of one chunk needs of ComfyUI.
CLIP_NODE_CLASSES: tuple[str, ...] = (
    "LoadVideo",
    "GetVideoComponents",
    "UpscaleModelLoader",
    "ImageUpscaleWithModel",
    "CreateVideo",
    "SaveVideo",
)

#: The most memory the finished frames of one chunk may take: the output
#: frames, as float32 RGB, of the chunk that is in ComfyUI at one time.
CHUNK_BUDGET_BYTES = 3 * 1024**3

#: The bytes of one finished pixel: three channels of four bytes each.
BYTES_PER_PIXEL = 3 * 4

#: A chunk is never longer than about this many seconds of the clip.
CHUNK_MAX_SECONDS = 2.0

#: The longest clip that is made bigger.
MAX_CLIP_SECONDS = 120


def chunk_frames(width: int, height: int, fps: float, engine_id: str) -> int:
    """How many frames one chunk of the clip holds.

    The chunk is as long as its finished frames fit the budget, and never
    more than about two seconds of the clip. It is at least one frame.
    """

    scale = ENGINE_SCALE[str(engine_id)]
    per_frame = (int(width) * scale) * (int(height) * scale) * BYTES_PER_PIXEL
    by_memory = max(1, CHUNK_BUDGET_BYTES // max(1, per_frame))
    by_time = max(1, int(round(CHUNK_MAX_SECONDS * float(fps))))
    return int(min(by_memory, by_time))


def clip_too_long(seconds: float) -> bool:
    """Whether a clip is longer than the one this studio makes bigger."""

    return float(seconds) > MAX_CLIP_SECONDS


def build_clip_upscale_workflow(
    chunk_name: str, engine_id: str, filename_prefix: str
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """The graph that makes one chunk of a clip bigger.

    The chunk is read by ``LoadVideo`` and split into its frames by
    ``GetVideoComponents``; the frames are made bigger one after the other
    by the model, and ``CreateVideo`` puts them back together at the rate
    the chunk had. The sound is not carried: the chunk has none, and the
    sound of the clip is put back by the studio at the end.
    """

    chunk = str(chunk_name or "").strip()
    if not chunk:
        raise ValueError("the clip upscale workflow needs a chunk")
    engine = str(engine_id or "").strip()
    model_file = ENGINE_FILES.get(engine)
    if model_file is None:
        raise ValueError(f"the clip upscale workflow does not know the engine {engine!r}")
    prefix = str(filename_prefix or "").strip() or "studio-mac/upscale"
    graph: dict[str, Any] = {
        "1": {"class_type": "LoadVideo", "inputs": {"file": chunk}},
        "2": {"class_type": "GetVideoComponents", "inputs": {"video": ["1", 0]}},
        "3": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": model_file}},
        "4": {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["3", 0], "image": ["2", 0]},
        },
        "5": {
            "class_type": "CreateVideo",
            "inputs": {"images": ["4", 0], "fps": ["2", 2]},
        },
        "6": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["5", 0],
                "filename_prefix": prefix,
                "format": "mp4",
                "format.codec": "h264",
            },
        },
    }
    return graph, ("6",)
