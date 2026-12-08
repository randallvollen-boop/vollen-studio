"""The picture service on this Mac.

Every test here talks to a fake ComfyUI: the transport is a mock, so no
request ever leaves the machine and no real ComfyUI is needed.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.config import Settings
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.local_comfy import (
    ComfyOutput,
    LocalComfyConnector,
    _history_output_nodes,
)
from studio_mac.errors import StudioMacError
from studio_mac.families import comfy_folder, families
from studio_mac.models import JobInputRole, JobInputSource, JobSubmitRequest
from studio_mac.workflows import load_template

TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "studio_mac"
    / "vendor"
    / "qwen21_edit_gguf.api.json"
)

#: The node classes a working ComfyUI carries.
NODES = (
    "UnetLoaderGGUF",
    "QwenImage21Cache",
    "TextEncodeQwenImage21",
    "CLIPLoader",
    "VAELoader",
    "KSampler",
    "SamplerCustom",
    "ManualSigmas",
    "SaveImage",
)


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


#: The token of a ComfyUI that is not on this Mac.
TOKEN = "token-of-the-other-machine-4c1f9a"


def staged_reference(path: Path) -> tuple[StagedInput, ...]:
    return (
        StagedInput(
            role=JobInputRole.REFERENCE_IMAGE,
            source=JobInputSource.JOB_ARTIFACT,
            source_id="source-job",
            artifact_id=None,
            ordinal=1,
            path=path,
            media_type="image",
            sha256="0" * 64,
        ),
    )


def remote_settings(tmp_path: Path, url: str = "http://10.0.1.5:8188") -> Settings:
    """Settings for a Mac whose ComfyUI is on another machine."""

    return Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_COMFY_URL": url,
            "STUDIO_MAC_COMFY_OUTPUT_ROOT": str(tmp_path / "comfy" / "output"),
            "STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT": str(
                tmp_path / "comfy" / "output" / "studio-mac"
            ),
            "COMFYUI_AUTH_TOKEN": TOKEN,
        }
    )


def remote_connector(
    tmp_path: Path,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    url: str = "http://10.0.1.5:8188",
) -> LocalComfyConnector:
    """A connector that talks to a ComfyUI on another machine."""

    settings = dataclasses.replace(
        remote_settings(tmp_path, url), render_min_free_bytes=0
    )
    return make_connector(settings, handler)


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def make_connector(
    settings: Settings, handler: Callable[[httpx.Request], httpx.Response]
) -> LocalComfyConnector:
    return LocalComfyConnector(
        settings=settings,
        client=make_client(handler),
        workflow_template=load_template(TEMPLATE),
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
        "references": [{"job_id": "source-job"}],
    }
    fields.update(overrides)
    return JobSubmitRequest(**fields)


def object_info_response(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/object_info":
        return httpx.Response(200, json={name: {} for name in NODES})
    if request.url.path == "/system_stats":
        return httpx.Response(200, json={"system": {}})
    raise AssertionError(f"unexpected call {request.url.path}")


async def test_the_preflight_refuses_a_render_below_the_disk_threshold(
    comfy_settings: Settings,
) -> None:
    settings = dataclasses.replace(comfy_settings, render_min_free_bytes=1 << 62)
    connector = make_connector(settings, object_info_response)
    with pytest.raises(StudioMacError) as caught:
        await connector.preflight(t2i_request())
    assert caught.value.code == "low_disk"
    assert caught.value.status == 507


async def test_the_preflight_refuses_a_graph_comfyui_cannot_run(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/object_info":
            return httpx.Response(200, json={"UnetLoaderGGUF": {}})
        raise AssertionError(f"unexpected call {request.url.path}")

    settings = dataclasses.replace(comfy_settings, render_min_free_bytes=0)
    connector = make_connector(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.preflight(t2i_request())
    # The machine answered: what is missing is a node, and it says so.
    assert caught.value.code == "comfyui_missing_nodes"
    assert caught.value.status == 503


async def test_the_preflight_refuses_a_comfyui_that_does_not_answer(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    settings = dataclasses.replace(comfy_settings, render_min_free_bytes=0)
    connector = make_connector(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.preflight(t2i_request())
    # Nothing came back: the machine is not there.
    assert caught.value.code == "comfyui_unreachable"
    assert caught.value.status == 503


async def test_the_preflight_accepts_a_comfyui_that_carries_the_nodes(
    comfy_settings: Settings,
) -> None:
    settings = dataclasses.replace(comfy_settings, render_min_free_bytes=0)
    connector = make_connector(settings, object_info_response)
    await connector.preflight(t2i_request())


async def test_the_submit_sends_the_graph_and_takes_the_prompt_id(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/prompt"
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"prompt_id": "prompt-1"})

    connector = make_connector(comfy_settings, handler)
    context = SubmitContext(
        job_id="job-1", request=t2i_request(), artifact_dir=tmp_path
    )
    submitted = await connector.submit(context)
    assert submitted.external_id == "prompt-1"
    graph = sent[0]["prompt"]
    assert graph["9"]["inputs"]["filename_prefix"] == "studio-mac/job-1/image"
    assert any(
        node.get("class_type") == "SamplerCustom" for node in graph.values()
    )


async def test_a_refused_graph_is_a_refusal_not_a_job(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": {"message": "no such node"}})

    connector = make_connector(comfy_settings, handler)
    context = SubmitContext(
        job_id="job-1", request=t2i_request(), artifact_dir=tmp_path
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context)
    assert caught.value.code == "comfyui_unavailable"


async def test_an_edit_uploads_its_picture_and_uses_the_name_comfyui_gave(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    uploads: list[bytes] = []
    graphs: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/upload/image":
            uploads.append(request.content)
            return httpx.Response(
                200,
                json={"name": "ref-1.png", "subfolder": "studio-mac", "type": "input"},
            )
        if request.url.path == "/prompt":
            graphs.append(json.loads(request.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "prompt-2"})
        raise AssertionError(f"unexpected call {request.url.path}")

    artifact_dir = tmp_path / "job-2"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    path = artifact_dir / "ref-1.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")

    connector = make_connector(comfy_settings, handler)
    context = SubmitContext(
        job_id="job-2", request=edit_request(), artifact_dir=artifact_dir,
        inputs=staged_reference(path),
    )
    await connector.submit(context)

    assert len(uploads) == 1
    assert b"studio-mac" in uploads[0]
    assert b"ref-1.png" in uploads[0]
    loaded = [
        node["inputs"]["image"]
        for node in graphs[0].values()
        if node.get("class_type") == "LoadImage"
    ]
    assert loaded == ["studio-mac/ref-1.png"]


async def test_a_text_to_picture_request_with_a_source_runs_as_an_edit(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    graphs: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/upload/image":
            return httpx.Response(
                200,
                json={"name": "ref-1.png", "subfolder": "studio-mac", "type": "input"},
            )
        if request.url.path == "/prompt":
            graphs.append(json.loads(request.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "prompt-3"})
        raise AssertionError(f"unexpected call {request.url.path}")

    artifact_dir = tmp_path / "job-3"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    path = artifact_dir / "ref-1.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")

    connector = make_connector(comfy_settings, handler)
    context = SubmitContext(
        job_id="job-3",
        request=t2i_request(references=[{"job_id": "source-job"}]),
        artifact_dir=artifact_dir,
        inputs=staged_reference(path),
    )
    await connector.submit(context)
    assert any(
        node.get("class_type") == "LoadImage" for node in graphs[0].values()
    )


async def test_an_edit_with_a_size_of_its_own_gets_an_empty_latent(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    graphs: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/upload/image":
            return httpx.Response(
                200,
                json={"name": "ref-1.png", "subfolder": "studio-mac", "type": "input"},
            )
        if request.url.path == "/prompt":
            graphs.append(json.loads(request.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "prompt-4"})
        raise AssertionError(f"unexpected call {request.url.path}")

    artifact_dir = tmp_path / "job-4"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    path = artifact_dir / "ref-1.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")

    connector = make_connector(comfy_settings, handler)
    context = SubmitContext(
        job_id="job-4",
        request=edit_request(
            edit_size="set", width=512, height=512
        ),
        artifact_dir=artifact_dir,
        inputs=staged_reference(path),
    )
    await connector.submit(context)

    latents = [
        node for node in graphs[0].values()
        if node.get("class_type") == "EmptyLatentImage"
    ]
    assert len(latents) == 1
    assert latents[0]["inputs"]["width"] == 512
    assert latents[0]["inputs"]["height"] == 512
    encoders = [
        node for node in graphs[0].values()
        if node.get("class_type") == "TextEncodeQwenImage21"
    ]
    assert encoders[0]["inputs"]["resolution"] == 512


async def test_the_poll_waits_and_then_finishes(comfy_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/history/prompt-1"
        return httpx.Response(
            200,
            json={
                "prompt-1": {
                    "status": {"status_str": "success", "completed": True},
                    "outputs": {"9": {"images": [{"filename": "image_00001_.png"}]}},
                }
            },
        )

    connector = make_connector(comfy_settings, handler)
    polled = await connector.poll("prompt-1")
    assert polled.state.value == "completed"
    assert polled.result is not None
    assert polled.result["outputs"]["9"]["images"][0]["filename"] == "image_00001_.png"


def test_restart_recovery_selects_the_final_output_not_a_preview() -> None:
    graph = {
        "4": {"class_type": "PreviewImage"},
        "9": {"class_type": "SaveImage", "_meta": {"title": "OUTPUT picture"}},
    }
    assert _history_output_nodes(graph) == ["9"]


async def test_the_poll_reports_a_render_that_failed(comfy_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"prompt-1": {"status": {"status_str": "error"}}},
        )

    connector = make_connector(comfy_settings, handler)
    polled = await connector.poll("prompt-1")
    assert polled.state.value == "failed"
    assert polled.error_code


async def test_the_poll_waits_for_a_prompt_that_is_not_there_yet(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    connector = make_connector(comfy_settings, handler)
    polled = await connector.poll("prompt-1")
    assert polled.state.value == "running"


async def test_the_fetch_writes_the_picture_and_keeps_our_own_copy(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    owned = comfy_settings.comfy_output_root / "studio-mac" / "job-1"
    owned.mkdir(parents=True, exist_ok=True)
    output_file = owned / "image_00001_.png"
    output_file.write_bytes(b"comfy copy")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/view"
        return httpx.Response(200, content=b"the picture")

    connector = make_connector(comfy_settings, handler)
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    fetched = await connector.fetch(
        "prompt-1",
        {
            "outputs": {
                "9": {
                    "images": [
                        {
                            "filename": "image_00001_.png",
                            "subfolder": "studio-mac/job-1",
                            "type": "output",
                        }
                    ]
                }
            }
        },
        destination,
    )
    assert len(fetched.files) == 1
    written = Path(fetched.files[0])
    assert written.name.startswith(".incoming-")
    assert written.read_bytes() == b"the picture"
    assert fetched.mime_types == ("image/png",)
    # The copy stays until the job has stored its own picture.
    assert output_file.exists()
    await connector.finalize("prompt-1")
    assert not output_file.exists()


async def test_the_fetch_brings_a_video_back_through_view(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/view"
        return httpx.Response(200, content=b"the video")

    connector = make_connector(comfy_settings, handler)
    fetched = await connector.fetch(
        "prompt-2",
        {
            "outputs": {
                "15": {
                    "videos": [
                        {
                            "filename": "video_00001_.mp4",
                            "subfolder": "studio-mac/job-2",
                            "type": "output",
                        }
                    ]
                }
            }
        },
        tmp_path / "job-2",
    )

    assert Path(fetched.files[0]).read_bytes() == b"the video"
    assert fetched.mime_types == ("video/mp4",)


async def test_the_fetch_keeps_a_picture_that_is_not_ours(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    foreign = comfy_settings.comfy_output_root / "someone-else"
    foreign.mkdir(parents=True, exist_ok=True)
    output_file = foreign / "image_00002_.png"
    output_file.write_bytes(b"not ours")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"the picture")

    connector = make_connector(comfy_settings, handler)
    destination = tmp_path / "job-4"
    destination.mkdir(parents=True, exist_ok=True)
    await connector.fetch(
        "prompt-1",
        {
            "outputs": {
                "9": {
                    "images": [
                        {
                            "filename": "image_00002_.png",
                            "subfolder": "someone-else",
                            "type": "output",
                        }
                    ]
                }
            }
        },
        destination,
    )
    assert output_file.exists()


def test_only_the_pictures_under_our_own_folder_may_be_deleted(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    connector = make_connector(comfy_settings, object_info_response)
    ours = comfy_settings.comfy_owned_output_root / "job-1" / "image_00001_.png"
    theirs = comfy_settings.comfy_output_root / "someone-else" / "image_00001_.png"
    assert connector.may_delete_comfy_output(ours) is True
    assert connector.may_delete_comfy_output(theirs) is False
    assert connector.may_delete_comfy_output(tmp_path / "elsewhere.png") is False




async def test_the_model_status_is_unknown_when_comfyui_cannot_answer(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = make_connector(comfy_settings, handler)
    rows = await connector.models_status()
    assert rows
    assert all(row["present"] is None for row in rows)


async def test_the_probe_says_down_when_comfyui_does_not_answer(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = make_connector(comfy_settings, handler)
    probed = await connector.probe()
    assert probed.health.value == "down"
    assert probed.health_reason


async def test_the_probe_says_active_when_comfyui_answers(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, object_info_response)
    probed = await connector.probe()
    assert probed.health.value == "active"


async def test_the_view_bytes_come_from_the_view_route(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/view"
        assert request.url.params["filename"] == "image_00001_.png"
        assert request.url.params["subfolder"] == "studio-mac/job-1"
        return httpx.Response(200, content=b"the picture")

    connector = make_connector(comfy_settings, handler)
    data = await connector.fetch_view_bytes(
        ComfyOutput(
            filename="image_00001_.png", subfolder="studio-mac/job-1", type="output"
        )
    )
    assert data == b"the picture"


def test_the_public_state_names_the_engines_and_their_sizes(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, object_info_response)
    spec = connector.spec
    assert spec.id == "local_comfy"
    assert spec.concurrency == 1
    assert spec.poll_timeout_s == 1800.0
    t2i = [item for item in spec.capabilities if item.id == "t2i"][0]
    engines = {engine.id: engine for engine in t2i.engines}
    assert engines["turbo"].proven is True
    assert [
        (size.width, size.height) for size in engines["turbo"].sizes
    ] == [(832, 1216), (1024, 1024), (1216, 832)]
    assert engines["standard"].proven is False
    assert engines["standard"].unavailable_reason
    edit = [item for item in spec.capabilities if item.id == "edit"][0]
    # The edit engine takes as many pictures as its model can: the Qwen
    # encoder takes sixteen, and this Mac says how many of them it will do.
    assert (edit.min_refs, edit.max_refs) == (1, 16)


def test_the_engine_publishes_the_whole_size_table(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, object_info_response)
    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    turbo = [engine for engine in t2i.engines if engine.id == "turbo"][0]

    table = turbo.size_table
    assert len(table) == 12
    assert {size.shape for size in table} == {
        "square", "portrait", "landscape", "wide"}
    assert {size.tier for size in table} == {"small", "standard", "large"}
    by_shape = {(size.shape, size.tier): size for size in table}
    assert (by_shape[("square", "small")].width,
            by_shape[("square", "small")].height) == (512, 512)
    assert (by_shape[("portrait", "standard")].width,
            by_shape[("portrait", "standard")].height) == (832, 1216)
    assert (by_shape[("wide", "large")].width,
            by_shape[("wide", "large")].height) == (1664, 928)


def test_the_sizes_this_mac_has_made_are_the_proven_ones(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, object_info_response)
    t2i = [item for item in connector.spec.capabilities if item.id == "t2i"][0]
    turbo = [engine for engine in t2i.engines if engine.id == "turbo"][0]

    proven = {
        (size.width, size.height)
        for size in turbo.size_table
        if size.proven
    }
    assert proven == {(832, 1216), (1024, 1024), (1216, 832)}
    # The sizes this Mac has not made are still offered.
    unproven = [size for size in turbo.size_table if not size.proven]
    assert len(unproven) == 9


def test_the_edit_engine_publishes_the_same_table(
    comfy_settings: Settings,
) -> None:
    connector = make_connector(comfy_settings, object_info_response)
    edit = [item for item in connector.spec.capabilities if item.id == "edit"][0]
    engine = edit.engines[0]

    assert len(engine.size_table) == 12
    assert {
        (size.width, size.height) for size in engine.sizes
    } == {(832, 1216), (1024, 1024), (1216, 832)}


def test_the_bootstrap_publishes_the_size_table(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()
    local = next(c for c in body["connectors"] if c["id"] == "local_comfy")
    t2i = next(c for c in local["capabilities"] if c["id"] == "t2i")
    turbo = next(e for e in t2i["engines"] if e["id"] == "turbo")

    table = turbo["size_table"]
    assert [shape["id"] for shape in table["shapes"]] == [
        "square", "portrait", "landscape", "wide"]
    assert [tier["id"] for tier in table["tiers"]] == [
        "small", "standard", "large"]
    assert table["custom"] == {
        "min": 256, "max": 2048, "step": 32, "warn_megapixels": 2.0}
    assert len(table["sizes"]) == 12
    # Every size says which shape and tier it is, and whether it is proven.
    square = [size for size in table["sizes"]
              if size["shape"] == "square" and size["tier"] == "standard"][0]
    assert (square["width"], square["height"]) == (1024, 1024)
    assert square["proven"] is True
    small = [size for size in table["sizes"]
             if size["shape"] == "square" and size["tier"] == "small"][0]
    assert small["proven"] is False


# --------------------------------------------------------------------------
# a ComfyUI on another machine
# --------------------------------------------------------------------------


def model_names_for(folder: str) -> list[str]:
    """The names ComfyUI holds in one folder, as the families ask for them."""

    names: list[str] = []
    for family in families():
        for file in family.files:
            if comfy_folder(file) != folder:
                continue
            if file.name not in names:
                names.append(file.name)
    return names


def remote_handler(request: httpx.Request) -> httpx.Response:
    """A ComfyUI that answers everything the connector asks."""

    path = request.url.path
    if path.startswith("/comfy/"):
        path = path.removeprefix("/comfy")
    if path == "/object_info":
        return httpx.Response(200, json={name: {} for name in NODES})
    if path == "/system_stats":
        return httpx.Response(200, json={"system": {}})
    if path == "/prompt":
        return httpx.Response(200, json={"prompt_id": "prompt-1"})
    if path.startswith("/history/"):
        return httpx.Response(
            200,
            json={
                "prompt-1": {
                    "status": {"status_str": "success", "completed": True},
                    "outputs": {
                        "9": {"images": [{"filename": "image_00001_.png"}]}
                    },
                }
            },
        )
    if path == "/view":
        return httpx.Response(200, content=b"the picture")
    if path.startswith("/models/"):
        folder = path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=model_names_for(folder))
    if path == "/queue":
        return httpx.Response(
            200, json={"queue_running": [], "queue_pending": []}
        )
    return httpx.Response(200, json={})


async def test_every_request_to_the_other_machine_carries_the_token(
    tmp_path: Path,
) -> None:
    """The token goes with every request, and with nothing else."""

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    await connector.preflight(t2i_request())
    await connector.probe()
    await connector.submit(
        SubmitContext(job_id="job-1", request=t2i_request(), artifact_dir=tmp_path)
    )
    await connector.poll("prompt-1")
    await connector.fetch_view_bytes(ComfyOutput(filename="image_00001_.png"))
    await connector.models_status()

    assert seen
    paths = set()
    for request in seen:
        paths.add(request.url.path)
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
    # Every route of the conversation is one of these.
    assert "/object_info" in paths
    assert "/prompt" in paths
    assert "/view" in paths
    assert "/system_stats" in paths


async def test_a_named_comfy_request_uses_the_pinned_ip_and_original_host(tmp_path: Path, monkeypatch) -> None:
    seen = []
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})
    monkeypatch.setattr(
        "studio_mac.connectors.local_comfy.pin_private_url",
        lambda url: (url.replace("comfy.local", "10.0.0.8"), "comfy.local:8188", "comfy.local"),
    )
    settings = dataclasses.replace(remote_settings(tmp_path), comfy_base_url="https://comfy.local:8188", render_min_free_bytes=0)
    connector = make_connector(settings, handler)
    await connector.test_connection("https://comfy.local:8188", token="typed")
    assert seen[0].url.host == "10.0.0.8"
    assert seen[0].headers["host"] == "comfy.local:8188"
    assert seen[0].extensions["sni_hostname"] == "comfy.local"


async def test_no_token_means_no_header_at_all(tmp_path: Path) -> None:
    """A ComfyUI on this Mac is asked exactly as it was asked before."""

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return remote_handler(request)

    settings = dataclasses.replace(
        remote_settings(tmp_path), comfy_auth_token=None, render_min_free_bytes=0
    )
    connector = make_connector(settings, handler)
    await connector.probe()
    assert seen
    for request in seen:
        assert "authorization" not in request.headers


async def test_a_proxy_prefix_is_kept_on_every_route(tmp_path: Path) -> None:
    """A proxy may put ComfyUI behind a path: the path is kept."""

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return remote_handler(request)

    connector = remote_connector(
        tmp_path, handler, url="http://10.0.1.5:8188/comfy"
    )
    await connector.probe()
    await connector.preflight(t2i_request())
    assert seen
    for request in seen:
        assert request.url.path.startswith("/comfy/")


async def test_a_redirect_is_never_followed_with_the_token(tmp_path: Path) -> None:
    """A redirect would carry the token to a place the operator did not name."""

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            302, headers={"location": "http://elsewhere.example.com/prompt"}
        )

    connector = remote_connector(tmp_path, handler)
    with pytest.raises(StudioMacError):
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=t2i_request(), artifact_dir=tmp_path
            )
        )
    assert len(seen) == 1
    assert seen[0].url.host == "10.0.1.5"


async def test_a_machine_that_is_gone_is_an_unreachable_service(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = remote_connector(tmp_path, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=t2i_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "comfyui_unreachable"
    assert caught.value.status == 503


async def test_a_machine_that_times_out_is_an_unreachable_service(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no answer", request=request)

    connector = remote_connector(tmp_path, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=t2i_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "comfyui_unreachable"


async def test_a_refused_token_says_so(tmp_path: Path) -> None:
    """A machine that says 401 or 403 has refused the token."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "no"})

    connector = remote_connector(tmp_path, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=t2i_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "comfyui_unauthorized"


async def test_the_preflight_says_a_refused_token_too(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "no"})

    connector = remote_connector(tmp_path, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.preflight(t2i_request())
    assert caught.value.code == "comfyui_unauthorized"


async def test_a_poll_that_fails_often_calls_the_render_off(
    tmp_path: Path,
) -> None:
    """A few failures are waited out; a machine that is gone is not."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = remote_connector(tmp_path, handler)
    for _ in range(4):
        polled = await connector.poll("prompt-1")
        assert polled.state.value == "running"
    polled = await connector.poll("prompt-1")
    assert polled.state.value == "failed"
    assert polled.error_code == "comfyui_unreachable"


async def test_a_poll_that_answers_again_forgets_the_failures(
    tmp_path: Path,
) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] % 2:
            raise httpx.ConnectError("no answer", request=request)
        return httpx.Response(200, json={})

    connector = remote_connector(tmp_path, handler)
    for _ in range(6):
        polled = await connector.poll("prompt-1")
        assert polled.state.value == "running"


async def test_a_refused_token_stops_the_poll_at_once(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "no"})

    connector = remote_connector(tmp_path, handler)
    polled = await connector.poll("prompt-1")
    assert polled.state.value == "failed"
    assert polled.error_code == "comfyui_unauthorized"


async def test_the_files_of_the_other_machine_are_asked_for(
    tmp_path: Path,
) -> None:
    """The list of the files comes from /models/<folder>."""

    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/models/"):
            asked.append(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json=["a-model.safetensors"])
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    rows = await connector.models_status()
    assert rows
    assert asked
    assert "unet_gguf" in asked




async def test_the_picture_of_the_other_machine_comes_through_the_view(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    data = await connector.fetch_view_bytes(
        ComfyOutput(
            filename="image_00001_.png", subfolder="studio-mac/job-1", type="output"
        )
    )
    assert data == b"the picture"


async def test_the_copies_of_the_other_machine_are_not_deleted(
    tmp_path: Path,
) -> None:
    """The folder of another machine is cleaned up there, not from here."""

    owned = tmp_path / "comfy" / "output" / "studio-mac" / "job-1"
    owned.mkdir(parents=True, exist_ok=True)
    copy = owned / "image_00001_.png"
    copy.write_bytes(b"comfy copy")

    def handler(request: httpx.Request) -> httpx.Response:
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    assert connector.may_delete_comfy_output(copy) is False
    await connector.finalize("prompt-1")
    assert copy.exists()


async def test_the_cancel_of_a_shared_machine_only_stops_its_own_render(
    tmp_path: Path,
) -> None:
    """A machine that is shared is never interrupted by a stranger."""

    asked: list[str] = []
    running = True

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal running
        asked.append(request.url.path)
        if request.url.path == "/queue":
            return httpx.Response(
                200,
                json={
                    "queue_running": [[0, "prompt-1"]] if running else [],
                    "queue_pending": [],
                },
            )
        if request.url.path == "/interrupt":
            running = False
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    await connector.cancel("prompt-1")
    assert "/interrupt" in asked


async def test_a_render_that_is_only_waiting_is_taken_out_of_the_queue(
    tmp_path: Path,
) -> None:
    """A render that is not running is deleted from the queue."""

    asked: list[str] = []
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        if request.url.path == "/queue":
            if request.method == "GET":
                return httpx.Response(
                    200, json={"queue_running": [], "queue_pending": []}
                )
            bodies.append(request.content)
            return httpx.Response(200, json={})
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    await connector.cancel("prompt-1")
    assert "/interrupt" not in asked
    assert "/queue" in asked
    assert bodies and b"prompt-1" in bodies[0]


async def test_the_name_of_the_other_machine_is_published(
    tmp_path: Path,
) -> None:
    """The service is named, and the pictures stay in the house."""

    def handler(request: httpx.Request) -> httpx.Response:
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    spec = connector.spec
    assert spec.id == "local_comfy"
    assert spec.label == "Your ComfyUI (10.0.1.5)"
    assert spec.privacy_class.value == "private_network"
    # The queue, the recovery and the sizes are the ones of this Mac.
    assert spec.kind.value == "local"
    assert spec.concurrency == 1


async def test_the_pictures_of_a_comfyui_on_this_mac_stay_here(
    comfy_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return remote_handler(request)

    connector = make_connector(comfy_settings, handler)
    spec = connector.spec
    assert spec.label == "This Mac"
    assert spec.privacy_class.value == "local_only"


async def test_the_connection_test_says_what_came_back(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    answer = await connector.test_connection(
        "http://10.0.1.5:8188", auth_header="Authorization", token=TOKEN
    )
    assert answer["ok"] is True
    assert answer["code"] == "connected"
    assert answer["host"] == "10.0.1.5"
    assert answer["latency_ms"] is not None


async def test_remote_connection_allows_an_unavailable_picture_engine(
    tmp_path: Path,
) -> None:
    """A missing model hides its engine without hiding the whole service."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/models/"):
            return httpx.Response(200, json=[])
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    answer = await connector.test_connection("http://10.0.1.5:8188")

    assert answer["ok"] is True
    assert answer["code"] == "connected"


async def test_the_connection_test_says_that_a_token_is_refused(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "no"})

    connector = remote_connector(tmp_path, handler)
    answer = await connector.test_connection("http://10.0.1.5:8188")
    assert answer["ok"] is False
    assert answer["code"] == "auth_rejected"


async def test_the_connection_test_says_that_it_is_not_comfyui(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>a router</html>")

    connector = remote_connector(tmp_path, handler)
    answer = await connector.test_connection("http://10.0.1.5:8188")
    assert answer["ok"] is False
    assert answer["code"] == "not_comfyui"


async def test_the_connection_test_says_that_the_machine_is_gone(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = remote_connector(tmp_path, handler)
    answer = await connector.test_connection("http://10.0.1.5:8188")
    assert answer["ok"] is False
    assert answer["code"] == "unreachable"


async def test_the_connection_test_says_that_something_is_missing(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/object_info":
            return httpx.Response(200, json={"SaveImage": {}})
        return remote_handler(request)

    connector = remote_connector(tmp_path, handler)
    answer = await connector.test_connection("http://10.0.1.5:8188")
    assert answer["ok"] is False
    assert answer["code"] == "missing_nodes"
    assert answer["missing"]


async def test_a_machine_that_is_not_comfyui_is_refused(
    comfy_settings: Settings,
) -> None:
    """Something answered, but it did not answer like ComfyUI."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>a router</html>")

    settings = dataclasses.replace(comfy_settings, render_min_free_bytes=0)
    connector = make_connector(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.preflight(t2i_request())
    assert caught.value.code == "comfyui_incompatible"
    assert caught.value.status == 502


async def test_the_fetch_takes_only_the_final_node_the_builder_named(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params.get("filename"))
        return httpx.Response(200, content=b"bytes")

    connector = make_connector(comfy_settings, handler)
    connector._recipes["prompt-2"] = {"output_nodes": ["9"]}
    outputs = {
        "4": {"images": [{"filename": "preview_00001_.png", "subfolder": "", "type": "temp"}]},
        "7": {"images": [{"filename": "middle_00001_.png", "subfolder": "studio-mac/job-2", "type": "output"}]},
        "9": {"images": [{"filename": "final_00001_.png", "subfolder": "studio-mac/job-2", "type": "output"}]},
    }
    fetched = await connector.fetch("prompt-2", {"outputs": outputs}, tmp_path / "job-2")
    assert len(fetched.files) == 1
    assert asked == ["final_00001_.png"]


async def test_a_named_node_that_wrote_nothing_fails_the_job(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params.get("filename", ""))
        return httpx.Response(200, content=b"bytes")

    connector = make_connector(comfy_settings, handler)
    connector._recipes["prompt-4"] = {"output_nodes": ["9"]}
    outputs = {
        "4": {"images": [{"filename": "preview_00001_.png", "subfolder": "", "type": "temp"}]},
        "7": {"images": [{"filename": "middle_00001_.png", "subfolder": "studio-mac/job-4", "type": "output"}]},
    }
    with pytest.raises(StudioMacError) as caught:
        await connector.fetch("prompt-4", {"outputs": outputs}, tmp_path / "job-4")
    assert caught.value.code == "connector_bad_response"
    assert asked == []


async def test_without_a_named_node_every_written_file_is_taken(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"bytes")

    connector = make_connector(comfy_settings, handler)
    outputs = {
        "7": {"images": [{"filename": "a_00001_.png", "subfolder": "studio-mac/job-3", "type": "output"}]},
        "9": {"images": [{"filename": "b_00001_.png", "subfolder": "studio-mac/job-3", "type": "output"}]},
    }
    fetched = await connector.fetch("prompt-3", {"outputs": outputs}, tmp_path / "job-3")
    assert len(fetched.files) == 2


def _queue_handler(queued: list[str]) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/queue":
            return httpx.Response(
                200,
                json={"queue_running": [[0, pid, {}, {}, []] for pid in queued], "queue_pending": []},
            )
        return httpx.Response(200, json={})

    return handler


async def test_a_render_comfyui_forgot_fails_instead_of_waiting_forever(
    comfy_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from studio_mac.connectors import local_comfy

    monkeypatch.setattr(local_comfy, "LOST_CHECK_S", 0.0)
    connector = make_connector(comfy_settings, _queue_handler([]))
    polls = [await connector.poll("prompt-1") for _ in range(local_comfy.LOST_CHECKS)]
    assert [p.state.value for p in polls] == ["running"] * (local_comfy.LOST_CHECKS - 1) + ["failed"]
    assert polls[-1].error_code == "comfyui_lost_job"


async def test_a_render_still_in_the_queue_is_waited_for(
    comfy_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from studio_mac.connectors import local_comfy

    monkeypatch.setattr(local_comfy, "LOST_CHECK_S", 0.0)
    connector = make_connector(comfy_settings, _queue_handler(["prompt-1"]))
    for _ in range(local_comfy.LOST_CHECKS + 2):
        assert (await connector.poll("prompt-1")).state.value == "running"


async def test_the_queue_is_not_asked_on_every_poll(comfy_settings: Settings) -> None:
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, json={})

    connector = make_connector(comfy_settings, handler)
    for _ in range(5):
        await connector.poll("prompt-1")
    assert asked.count("/queue") == 2  # one check: running and waiting
