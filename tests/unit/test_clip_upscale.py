"""The clip upscaler: Real-ESRGAN on the ComfyUI of this Mac or at another address.

A clip is cut into chunks, every chunk goes through ComfyUI on its own,
and the bigger chunks are joined with the sound of the original put back.
The same code serves both machines. Nothing here reaches the network (the
ComfyUI is a fake) and nothing runs ffmpeg (the ffmpeg is a fake): the
real ffmpeg is exercised by hand on a small clip.
"""

from __future__ import annotations

import dataclasses
import json
import subprocess
import textwrap
from pathlib import Path
from typing import Any

import httpx
import pytest

from studio_mac import clip_upscale, ffmpeg_tools, workflows_upscale
from studio_mac.config import Settings
from studio_mac.connectors import local_comfy
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.local_comfy import UPSCALE_MODEL_FOLDER, LocalComfyConnector
from studio_mac.errors import StudioMacError
from studio_mac.ffmpeg_tools import Probe
from studio_mac.models import (
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    MediaType,
    Operation,
)
from studio_mac.registry import public_capability

FILE_2X = workflows_upscale.ENGINE_FILES["esrgan_2x"]
FILE_4X = workflows_upscale.ENGINE_FILES["esrgan_4x"]
GIB = 1024**3


# -- the chunk math ----------------------------------------------------------


@pytest.mark.parametrize(
    "width,height,fps,engine,expected",
    [
        # 5120x2880x12 bytes = 176.9 MB a frame: 3 GiB holds 18 of them.
        (1280, 720, 30, "esrgan_4x", 18),
        # 3840x2160x12 = 99.5 MB a frame: 32 of them, under the 2 s cap (60).
        (1920, 1080, 30, "esrgan_2x", 32),
        # A tiny clip is bound by the two seconds, not by the memory.
        (320, 240, 30, "esrgan_2x", 60),
        (320, 240, 24, "esrgan_4x", 48),
        # A frame that alone is over the budget is still one frame.
        (4096, 4096, 30, "esrgan_4x", 1),
    ],
)
def test_the_chunk_holds_what_the_budget_and_two_seconds_allow(
    width: int, height: int, fps: float, engine: str, expected: int
) -> None:
    assert workflows_upscale.chunk_frames(width, height, fps, engine) == expected


def test_the_budget_is_three_gib_of_float32_frames() -> None:
    assert workflows_upscale.CHUNK_BUDGET_BYTES == 3 * GIB
    assert workflows_upscale.BYTES_PER_PIXEL == 12
    assert workflows_upscale.MAX_CLIP_SECONDS == 120
    for width, height, engine in ((1280, 720, "esrgan_4x"), (1920, 1080, "esrgan_2x")):
        frames = workflows_upscale.chunk_frames(width, height, 30, engine)
        scale = workflows_upscale.ENGINE_SCALE[engine]
        assert frames * width * scale * height * scale * 12 <= 3 * GIB


def test_the_chunk_count_covers_every_frame() -> None:
    assert clip_upscale.chunk_count(90, 25) == 4
    assert clip_upscale.chunk_count(90, 90) == 1
    assert clip_upscale.chunk_count(1, 60) == 1
    with pytest.raises(ValueError):
        clip_upscale.chunk_count(0, 10)


# -- the graph ---------------------------------------------------------------


@pytest.mark.parametrize(
    "engine_id,file", [("esrgan_2x", FILE_2X), ("esrgan_4x", FILE_4X)]
)
def test_the_clip_graph_is_the_documented_one(engine_id: str, file: str) -> None:
    graph, save_ids = workflows_upscale.build_clip_upscale_workflow(
        "studio-mac/chunk.mp4", engine_id, "studio-mac/job/clip-0001"
    )

    assert save_ids == ("6",)
    assert graph == {
        "1": {"class_type": "LoadVideo", "inputs": {"file": "studio-mac/chunk.mp4"}},
        "2": {"class_type": "GetVideoComponents", "inputs": {"video": ["1", 0]}},
        "3": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": file}},
        "4": {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["3", 0], "image": ["2", 0]},
        },
        # The rate is the third output of GetVideoComponents.
        "5": {"class_type": "CreateVideo", "inputs": {"images": ["4", 0], "fps": ["2", 2]}},
        "6": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["5", 0],
                "filename_prefix": "studio-mac/job/clip-0001",
                "format": "mp4",
                "format.codec": "h264",
            },
        },
    }
    assert workflows_upscale.CLIP_NODE_CLASSES == (
        "LoadVideo",
        "GetVideoComponents",
        "UpscaleModelLoader",
        "ImageUpscaleWithModel",
        "CreateVideo",
        "SaveVideo",
    )


def test_the_clip_graph_needs_a_chunk_and_a_known_engine() -> None:
    with pytest.raises(ValueError):
        workflows_upscale.build_clip_upscale_workflow("", "esrgan_2x", "p")
    with pytest.raises(ValueError):
        workflows_upscale.build_clip_upscale_workflow("c.mp4", "esrgan_8x", "p")


# -- the ffmpeg argument lists -----------------------------------------------


def test_the_split_cuts_by_frame_number_and_drops_the_sound(tmp_path: Path) -> None:
    root = tmp_path / "job"
    (root / "w").mkdir(parents=True)
    source = root / "clip.mp4"
    source.write_bytes(b"x")

    arguments = clip_upscale.split_arguments(
        "/usr/bin/ffmpeg", source, root / "w", frames=25, total_frames=90,
        fps=(30, 1), root=root,
    )

    assert arguments[0].endswith("ffmpeg")
    assert arguments[arguments.index("-segment_frames") + 1] == "25,50,75"
    assert arguments[arguments.index("-g") + 1] == "25"
    assert arguments[arguments.index("-keyint_min") + 1] == "25"
    assert "-an" in arguments
    assert arguments[arguments.index("-sc_threshold") + 1] == "0"
    assert arguments[arguments.index("-r") + 1] == "30/1"
    assert arguments[-1] == str((root / "w" / "chunk-%04d.mp4").resolve())


def test_a_one_chunk_split_has_no_cut_list(tmp_path: Path) -> None:
    root = tmp_path / "job"
    (root / "w").mkdir(parents=True)
    source = root / "clip.mp4"
    source.write_bytes(b"x")

    arguments = clip_upscale.split_arguments(
        "/usr/bin/ffmpeg", source, root / "w", frames=60, total_frames=30,
        fps=(30, 1), root=root,
    )

    assert "-segment_frames" not in arguments


def test_a_path_outside_the_job_folder_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "job"
    root.mkdir()
    outside = tmp_path / "other.mp4"
    outside.write_bytes(b"x")

    with pytest.raises(ValueError):
        clip_upscale.split_arguments(
            "/usr/bin/ffmpeg", outside, root, frames=10, total_frames=20,
            fps=(30, 1), root=root,
        )
    with pytest.raises(ValueError):
        clip_upscale.join_arguments("/usr/bin/ffmpeg", root / "l.txt", outside, root=root)
    with pytest.raises(ValueError):
        clip_upscale.mux_arguments(
            "/usr/bin/ffmpeg", root / "a.mp4", outside, root / "o.mp4", root=root
        )


# -- the fake ComfyUI and the fake ffmpeg ------------------------------------


def object_info(files: dict[str, list[str]], *, without: str = "") -> dict[str, Any]:
    nodes: dict[str, Any] = {
        name: {}
        for name in workflows_upscale.CLIP_NODE_CLASSES
        + workflows_upscale.UPSCALE_NODE_CLASSES
        if name != without
    }
    if without != "UpscaleModelLoader":
        nodes["UpscaleModelLoader"] = {
            "input": {
                "required": {
                    "model_name": [list(files.get(UPSCALE_MODEL_FOLDER, [])), {}]
                }
            }
        }
    return nodes


class FakeComfy:
    """A ComfyUI that makes every chunk 'bigger' by writing UP: in front."""

    def __init__(
        self,
        files: dict[str, list[str]],
        *,
        stay_running: bool = False,
        without: str = "",
    ) -> None:
        self.files = files
        self.uploads: list[str] = []
        self.prompts: list[dict[str, Any]] = []
        self.posts: list[str] = []
        self.stay_running = stay_running
        self.without = without

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST":
            self.posts.append(path)
        if path.startswith("/models/"):
            return httpx.Response(200, json=self.files.get(path.rsplit("/", 1)[-1], []))
        if path == "/object_info":
            return httpx.Response(200, json=object_info(self.files, without=self.without))
        if path == "/upload/image":
            body = request.content
            name = body.split(b'filename="', 1)[1].split(b'"', 1)[0].decode()
            self.uploads.append(name)
            return httpx.Response(200, json={"name": name, "subfolder": "studio-mac"})
        if path == "/prompt":
            self.prompts.append(json.loads(request.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": f"prompt-{len(self.prompts)}"})
        if path == "/queue":
            if request.method == "POST":
                return httpx.Response(200, json={})
            running = [[0, f"prompt-{len(self.prompts)}", {}]] if self.stay_running else []
            return httpx.Response(
                200, json={"queue_running": running, "queue_pending": []}
            )
        if path == "/interrupt":
            return httpx.Response(200, json={})
        if path.startswith("/history/"):
            prompt_id = path.rsplit("/", 1)[-1]
            if self.stay_running:
                return httpx.Response(200, json={})
            number = int(prompt_id.rsplit("-", 1)[-1])
            return httpx.Response(
                200,
                json={
                    prompt_id: {
                        "status": {"completed": True, "status_str": "success"},
                        "outputs": {
                            "1": {
                                "videos": [
                                    {"filename": "in.mp4", "subfolder": "studio-mac",
                                     "type": "input"}
                                ]
                            },
                            "6": {
                                "images": [
                                    {"filename": f"clip-{number:04d}_00001_.mp4",
                                     "subfolder": "", "type": "output"}
                                ],
                                "animated": [True],
                            },
                        },
                    }
                },
            )
        if path == "/view":
            return httpx.Response(
                200, content=b"UP:" + request.url.params["filename"].encode()
            )
        return httpx.Response(200, json={})


class FakeFfmpeg:
    """Stands in for ffprobe and ffmpeg: it writes the files a call would."""

    def __init__(self, probe: Probe, *, fail: str = "") -> None:
        self.probe = probe
        self.calls: list[list[str]] = []
        self.fail = fail

    async def probe_video(self, path: Path, *, ffprobe: str | None = None) -> Probe:
        return self.probe

    async def run_ffmpeg(self, arguments, *, timeout_s=0, process_started=None) -> int:
        arguments = list(arguments)
        self.calls.append(arguments)
        kind = (
            "split" if "segment" in arguments
            else "join" if "concat" in arguments
            else "mux"
        )
        if self.fail == kind:
            return 1
        target = Path(arguments[-1])
        if kind == "split":
            total = self.probe.frame_count or 0
            frames = int(arguments[arguments.index("-g") + 1])
            for index in range(clip_upscale.chunk_count(total, frames)):
                Path(str(target) % index).write_bytes(f"chunk{index}".encode())
        elif kind == "join":
            listing = Path(arguments[arguments.index("-i") + 1]).read_text()
            target.write_bytes(b"JOINED\n" + listing.encode())
        else:
            target.write_bytes(b"MUXED")
        return 0


@pytest.fixture
def fake_ffmpeg(monkeypatch: pytest.MonkeyPatch):
    def install(probe: Probe, *, fail: str = "") -> FakeFfmpeg:
        fake = FakeFfmpeg(probe, fail=fail)
        monkeypatch.setattr(ffmpeg_tools, "run_ffmpeg", fake.run_ffmpeg)
        monkeypatch.setattr(ffmpeg_tools, "probe_video", fake.probe_video)
        monkeypatch.setattr(ffmpeg_tools, "ffmpeg_binary", lambda: "/usr/bin/ffmpeg")
        return fake

    monkeypatch.setattr(local_comfy, "RUN_WAIT_STEP_S", 0.0)
    return install


def probe_of(
    *, width=1280, height=720, fps=(30, 1), frames=90, audio=True, seconds=None
) -> Probe:
    duration = seconds if seconds is not None else frames * fps[1] / fps[0]
    return Probe(
        duration_ms=int(duration * 1000), width=width, height=height,
        has_video=True, has_audio=audio, frame_count=frames, fps=fps,
    )


def comfy_files(*names: str) -> dict[str, list[str]]:
    return {UPSCALE_MODEL_FOLDER: list(names)}


def service(
    settings: Settings, fake: FakeComfy, *, remote: bool = False
) -> LocalComfyConnector:
    resolved = dataclasses.replace(
        settings,
        comfy_base_url="http://10.0.1.20:8188" if remote else "http://127.0.0.1:8188",
        comfy_is_remote=remote,
        render_min_free_bytes=0,
    )
    return LocalComfyConnector(
        settings=resolved,
        client=httpx.AsyncClient(transport=httpx.MockTransport(fake)),
    )


def clip_request(engine_id: str = "esrgan_4x", connector_id: str = "local_comfy"):
    return JobSubmitRequest(
        tool_id="edit-video",
        connector_id=connector_id,
        capability="upscale",
        prompt="",
        engine_id=engine_id,
    )


def make_context(
    tmp_path: Path, *, cancelled=None, engine_id: str = "esrgan_4x",
    connector_id: str = "local_comfy",
) -> SubmitContext:
    folder = tmp_path / "artifacts" / "job-1"
    folder.mkdir(parents=True)
    clip = folder / "source.mp4"
    clip.write_bytes(b"source clip")
    return SubmitContext(
        job_id="job-1",
        request=clip_request(engine_id, connector_id),
        artifact_dir=folder,
        inputs=(
            StagedInput(
                role=JobInputRole.SOURCE_VIDEO,
                source=JobInputSource.JOB_ARTIFACT,
                source_id="source-job",
                artifact_id="source-artifact",
                ordinal=0,
                path=clip,
                media_type="video",
                sha256="0" * 64,
            ),
        ),
        cancelled=cancelled,
    )


def paths_in(arguments: list[str]) -> list[Path]:
    """Every argument that is a path: a file name with a folder in it."""

    return [Path(item) for item in arguments[1:] if item.startswith("/")]


# -- the whole flow ----------------------------------------------------------


@pytest.mark.parametrize("remote", [False, True])
async def test_the_clip_is_split_made_bigger_chunk_by_chunk_joined_and_given_its_sound_back(
    settings: Settings, tmp_path: Path, fake_ffmpeg, remote: bool
) -> None:
    ff = fake_ffmpeg(probe_of(frames=90))  # 720p at 4x: 18 frames a chunk
    comfy = FakeComfy(comfy_files(FILE_2X, FILE_4X))
    connector = service(settings, comfy, remote=remote)
    context = make_context(
        tmp_path, connector_id="local_comfy"
    )

    submitted = await connector.submit(context)

    # Five chunks of 18 frames, one prompt each, in order.
    assert [Path(name).name for name in comfy.uploads] == [
        f"job-1-chunk-000{index}.mp4" for index in range(5)
    ]
    assert len(comfy.prompts) == 5
    for number, prompt in enumerate(comfy.prompts, start=1):
        assert prompt["1"]["inputs"]["file"] == f"studio-mac/job-1-chunk-{number - 1:04d}.mp4"
        assert prompt["3"]["inputs"]["model_name"] == FILE_4X
        assert prompt["6"]["inputs"]["filename_prefix"] == f"studio-mac/job-1/clip-{number:04d}"
    # The picture upload is never used for the whole clip: only the chunks.
    assert all("source" not in name for name in comfy.uploads)

    split, join, mux = ff.calls
    folder = context.artifact_dir.resolve()
    assert split[split.index("-segment_frames") + 1] == "18,36,54,72"
    assert "-an" in split
    assert "concat" in join and join[join.index("-c") + 1] == "copy"
    assert mux[mux.index("-c:a") + 1] == "copy"
    assert "-shortest" in mux
    assert mux[mux.index("-i") + 3] == str(folder / "source.mp4")
    for call in ff.calls:
        assert isinstance(call, list) and all(isinstance(item, str) for item in call)
        assert call[0] == "/usr/bin/ffmpeg"
        assert "sh" not in call and "-c:sh" not in call
        for path in paths_in(call):
            assert folder in path.resolve().parents, path

    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.COMPLETED
    assert polled.result["operation"] == "upscale"
    assert polled.result["chunks"] == 5
    assert polled.result["frames"] == 90

    destination = tmp_path / "out"
    fetched = await connector.fetch(submitted.external_id, polled.result, destination)
    assert fetched.mime_types == ("video/mp4",)
    assert fetched.files[0].read_bytes() == b"MUXED"
    # The work folder is gone, and nothing but the clip is left behind.
    assert not list(folder.glob(".clipup-*"))
    assert not (folder / "upscaled.mp4").exists()


async def test_the_join_reads_the_bigger_chunks_in_order(
    settings: Settings, tmp_path: Path, fake_ffmpeg
) -> None:
    ff = fake_ffmpeg(probe_of(frames=50, audio=False))
    comfy = FakeComfy(comfy_files(FILE_4X))
    connector = service(settings, comfy)
    context = make_context(tmp_path)

    submitted = await connector.submit(context)

    # No sound: the joined clip is the answer, and there is no mux call.
    assert len(ff.calls) == 2
    fetched = await connector.fetch(
        submitted.external_id, {}, tmp_path / "out"
    )
    body = fetched.files[0].read_bytes().decode()
    names = [line.rsplit("/", 1)[-1].rstrip("'") for line in body.splitlines()[1:]]
    assert names == ["up-0001.mp4", "up-0002.mp4", "up-0003.mp4"]
    assert all(line.startswith("file '") for line in body.splitlines()[1:])


async def test_a_sound_an_mp4_cannot_hold_is_made_aac_after_a_failed_copy(
    settings: Settings, tmp_path: Path, fake_ffmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    ff = fake_ffmpeg(probe_of(frames=30))
    original = ff.run_ffmpeg
    state = {"mux": 0}

    async def flaky(arguments, **kwargs):
        if "-shortest" in arguments:
            state["mux"] += 1
            if state["mux"] == 1:
                ff.calls.append(list(arguments))
                return 1
        return await original(arguments, **kwargs)

    monkeypatch.setattr(ffmpeg_tools, "run_ffmpeg", flaky)
    connector = service(settings, FakeComfy(comfy_files(FILE_2X)))
    submitted = await connector.submit(make_context(tmp_path, engine_id="esrgan_2x"))

    muxes = [call for call in ff.calls if "-shortest" in call]
    assert [call[call.index("-c:a") + 1] for call in muxes] == ["copy", "aac"]
    assert submitted.external_id == "job-1"


# -- cancellation and failure ------------------------------------------------


async def test_a_cancel_between_chunks_stops_and_cleans_up(
    settings: Settings, tmp_path: Path, fake_ffmpeg
) -> None:
    fake_ffmpeg(probe_of(frames=90))
    comfy = FakeComfy(comfy_files(FILE_4X))
    connector = service(settings, comfy)
    # The job is cancelled once the first chunk is back.
    context = make_context(tmp_path, cancelled=lambda: len(comfy.prompts) >= 1)

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context)

    assert caught.value.code == "invalid_state"
    assert len(comfy.prompts) == 1, "no second chunk is queued"
    assert not list(context.artifact_dir.glob(".clipup-*"))
    assert not (context.artifact_dir / "upscaled.mp4").exists()
    assert "job-1" not in connector._clip_outputs


async def test_a_cancel_while_a_chunk_runs_interrupts_comfyui(
    settings: Settings, tmp_path: Path, fake_ffmpeg
) -> None:
    fake_ffmpeg(probe_of(frames=90))
    comfy = FakeComfy(comfy_files(FILE_4X), stay_running=True)
    connector = service(settings, comfy)
    context = make_context(tmp_path, cancelled=lambda: len(comfy.prompts) >= 1)

    with pytest.raises(StudioMacError):
        await connector.submit(context)

    assert "/interrupt" in comfy.posts
    assert not list(context.artifact_dir.glob(".clipup-*"))


@pytest.mark.parametrize("step", ["split", "join", "mux"])
async def test_a_failed_ffmpeg_step_fails_the_job_plainly_and_cleans_up(
    settings: Settings, tmp_path: Path, fake_ffmpeg, caplog, step: str
) -> None:
    fake_ffmpeg(probe_of(frames=30), fail=step)
    connector = service(settings, FakeComfy(comfy_files(FILE_2X)))
    context = make_context(tmp_path, engine_id="esrgan_2x")

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context)

    assert caught.value.code == "video_failed"
    assert caught.value.message == "That clip could not be made bigger."
    assert not list(context.artifact_dir.glob(".clipup-*"))
    assert not (context.artifact_dir / "upscaled.mp4").exists()


# -- the guards --------------------------------------------------------------


async def test_a_clip_that_is_too_long_is_refused_before_any_work(
    settings: Settings, tmp_path: Path, fake_ffmpeg
) -> None:
    ff = fake_ffmpeg(probe_of(frames=3630, seconds=121))
    comfy = FakeComfy(comfy_files(FILE_2X))
    connector = service(settings, comfy)

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(make_context(tmp_path, engine_id="esrgan_2x"))

    assert caught.value.code == "invalid_size"
    assert caught.value.public is True
    assert "120 seconds" in caught.value.message
    assert ff.calls == [] and comfy.uploads == [] and comfy.prompts == []


async def test_a_clip_of_exactly_the_longest_length_is_accepted(
    settings: Settings, tmp_path: Path, fake_ffmpeg
) -> None:
    fake_ffmpeg(probe_of(width=64, height=64, frames=3600, seconds=120))
    connector = service(settings, FakeComfy(comfy_files(FILE_2X)))

    submitted = await connector.submit(make_context(tmp_path, engine_id="esrgan_2x"))

    assert submitted.external_id == "job-1"


async def test_a_clip_that_would_come_out_too_big_is_refused_before_any_work(
    settings: Settings, tmp_path: Path, fake_ffmpeg
) -> None:
    # 4200 px at 4x is 16800: over the 16384 px of the long side.
    ff = fake_ffmpeg(probe_of(width=4200, height=2000, frames=30))
    comfy = FakeComfy(comfy_files(FILE_4X))
    connector = service(settings, comfy)

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(make_context(tmp_path))

    assert caught.value.code == "invalid_size"
    assert "too big" in caught.value.message
    assert ff.calls == [] and comfy.uploads == [] and comfy.prompts == []


async def test_a_clip_that_cannot_be_read_is_refused(
    settings: Settings, tmp_path: Path, fake_ffmpeg
) -> None:
    fake_ffmpeg(Probe(has_video=False))
    connector = service(settings, FakeComfy(comfy_files(FILE_2X)))

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(make_context(tmp_path, engine_id="esrgan_2x"))

    assert caught.value.code == "video_failed"


async def test_an_unknown_engine_is_refused(settings: Settings, tmp_path: Path) -> None:
    connector = service(settings, FakeComfy(comfy_files(FILE_2X)))

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(make_context(tmp_path, engine_id="esrgan_8x"))

    assert caught.value.code == "invalid_request"


# -- preflight ---------------------------------------------------------------


@pytest.mark.parametrize("missing", list(workflows_upscale.CLIP_NODE_CLASSES))
async def test_preflight_names_every_node_the_graph_needs(
    settings: Settings, missing: str
) -> None:
    connector = service(settings, FakeComfy(comfy_files(FILE_4X), without=missing))

    with pytest.raises(StudioMacError) as caught:
        await connector.preflight(clip_request())

    assert caught.value.code == "comfyui_missing_nodes"


async def test_preflight_passes_with_every_node(settings: Settings) -> None:
    connector = service(settings, FakeComfy(comfy_files(FILE_4X)))

    await connector.preflight(clip_request())


# -- the capability ----------------------------------------------------------


@pytest.mark.parametrize("remote", [False, True])
async def test_this_mac_and_another_address_publish_the_same_clip_upscale(
    settings: Settings, remote: bool
) -> None:
    connector = service(settings, FakeComfy(comfy_files(FILE_2X, FILE_4X)), remote=remote)
    await connector.refresh_installed()

    capabilities = {item.id: item for item in connector.spec.capabilities}
    clip = capabilities["upscale"]

    assert clip.operation is Operation.UPSCALE
    assert clip.media_type is MediaType.VIDEO
    assert clip.free is True
    assert clip.prompt_required is False
    assert clip.required_roles == frozenset({JobInputRole.SOURCE_VIDEO})
    assert [(slot.role, slot.required, slot.max_count) for slot in clip.input_slots] == [
        (JobInputRole.SOURCE_VIDEO, True, 1)
    ]
    assert clip.input_slots[0].max_seconds == workflows_upscale.MAX_CLIP_SECONDS
    assert clip.max_reference_videos == 1
    assert [(engine.id, engine.label) for engine in clip.engines] == [
        ("esrgan_2x", "Real-ESRGAN 2x"),
        ("esrgan_4x", "Real-ESRGAN 4x"),
    ]
    # The picture upscaler is still there, under its own name.
    assert capabilities["image_upscale"].media_type is MediaType.IMAGE


@pytest.mark.parametrize("remote", [False, True])
async def test_an_engine_is_offered_only_when_its_file_is_there(
    settings: Settings, remote: bool
) -> None:
    connector = service(settings, FakeComfy(comfy_files(FILE_4X)), remote=remote)
    await connector.refresh_installed()

    clip = next(item for item in connector.spec.capabilities if item.id == "upscale")

    assert [engine.id for engine in clip.engines] == ["esrgan_4x"]


@pytest.mark.parametrize("remote", [False, True])
async def test_without_the_files_no_clip_upscale_is_published(
    settings: Settings, remote: bool
) -> None:
    connector = service(settings, FakeComfy(comfy_files()), remote=remote)
    await connector.refresh_installed()

    assert not any(item.id == "upscale" for item in connector.spec.capabilities)


# -- the screen --------------------------------------------------------------

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


async def test_edit_video_offers_the_free_choice_with_no_other_service(
    settings: Settings, tmp_path: Path
) -> None:
    """The map names This Mac for Upscale clip when no Venice key is there."""

    from tests.unit import test_capability_map_js as map_test

    connector = service(settings, FakeComfy(comfy_files(FILE_2X, FILE_4X)))
    await connector.refresh_installed()
    world = {
        "id": "local_comfy",
        "label": "This Mac",
        "kind": "local",
        "state": "active",
        "configured": True,
        "capabilities": [
            json.loads(public_capability(item).model_dump_json())
            for item in connector.spec.capabilities
            if item.id == "upscale"
        ],
    }
    script = (
        map_test.BROWSER
        + map_test.HARNESS
        + "(async () => {\n"
        + textwrap.dedent(
            """
            use([%s]);
            const task = taskOf(S.capabilityMap.tasks(), 'upscale_clip');
            assert.equal(task.available, true);
            const route = task.routes.filter((one) => one.connectorId === 'local_comfy')[0];
            assert.ok(route, 'This Mac is a way to make the clip bigger');
            assert.deepEqual(route.engines.map((one) => one.id), ['esrgan_2x', 'esrgan_4x']);
            assert.equal(task.routes.some((one) => one.connectorId === 'venice'), false);
            """
            % json.dumps(world)
        )
        + "\nconsole.log('DONE');\n})().catch((e) => { console.error(e); process.exit(1); });"
    )
    result = subprocess.run(
        [
            "node", "-e", script,
            str(WEB / "state.js"), str(WEB / "capability-map.js"), str(map_test.CATALOG),
        ],
        text=True, capture_output=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE")


@pytest.mark.parametrize("remote", [False, True])
async def test_the_runner_accepts_a_clip_upscale_with_its_one_source_clip(
    settings: Settings, remote: bool
) -> None:
    """The runner counts every input, the source clip too: one is right.

    Found live on 2026-11-30: with min/max refs of 0 every clip job was
    refused with "The number of reference pictures is not right".
    """

    from studio_mac.models import JobInput, JobInputRole, JobInputSource
    from studio_mac.registry import ConnectorRegistry
    from studio_mac.runner import JobRunner

    connector = service(settings, FakeComfy(comfy_files(FILE_2X, FILE_4X)), remote=remote)
    await connector.refresh_installed()
    registry = ConnectorRegistry([connector], settings=settings)
    envelope = registry.capability_spec(connector.spec.id, "upscale")
    assert envelope is not None
    request = clip_request(connector_id=connector.spec.id).model_copy(
        update={
            "inputs": [
                JobInput(
                    role=JobInputRole.SOURCE_VIDEO,
                    source=JobInputSource.VIDEO_LIBRARY,
                    id="clip-1",
                )
            ]
        }
    )
    runner = object.__new__(JobRunner)
    runner._registry = registry
    # The same two checks _validate makes: the roles, then the count.
    runner._check_roles(request, envelope)
    assert envelope.min_refs <= len(request.inputs) <= envelope.max_refs
    for engine in envelope.engines:
        assert engine.min_refs <= len(request.inputs) <= engine.max_refs
