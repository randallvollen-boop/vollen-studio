"""The picture upscaler: Real-ESRGAN on the ComfyUI of this Mac or at another address.

The same code serves both machines: only the address of the ComfyUI is
different. Nothing here reaches the network - the ComfyUI is a fake.
"""

from __future__ import annotations

import dataclasses
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from studio_mac import workflows_upscale
from studio_mac.config import Settings
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.local_comfy import (
    UPSCALE_CAPABILITY,
    UPSCALE_MODEL_FOLDER,
    LocalComfyConnector,
)
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    JobInput,
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    MediaType,
)
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import ArtifactsRepository, JobRecord, JobsRepository
from studio_mac.runner import JobRunner

PREFIX = "studio-mac/job"

#: The two files of the upscale.
FILE_2X = workflows_upscale.ENGINE_FILES["esrgan_2x"]
FILE_4X = workflows_upscale.ENGINE_FILES["esrgan_4x"]


def picture_bytes(width: int = 4, height: int = 4) -> bytes:
    """A small picture, written as a PNG."""

    buffer = io.BytesIO()
    Image.new("L", (width, height), 255).save(buffer, format="PNG")
    return buffer.getvalue()


def bigger_bytes(width: int = 16, height: int = 16) -> bytes:
    """The picture the upscale of the small one comes back as."""

    buffer = io.BytesIO()
    Image.new("L", (width, height), 0).save(buffer, format="PNG")
    return buffer.getvalue()


def comfy_files(*names: str) -> dict[str, list[str]]:
    """The files a ComfyUI lists when it holds those upscale files."""

    return {UPSCALE_MODEL_FOLDER: list(names)}


def object_info(files: dict[str, list[str]]) -> dict[str, Any]:
    """The nodes the fake ComfyUI carries.

    The loader node names the files of the upscale folder: it is what a
    ComfyUI without the models route is asked instead.
    """

    nodes: dict[str, Any] = {name: {} for name in workflows_upscale.UPSCALE_NODE_CLASSES}
    nodes["UpscaleModelLoader"] = {
        "input": {
            "required": {
                "model_name": [list(files.get(UPSCALE_MODEL_FOLDER, [])), {}]
            }
        }
    }
    return nodes


def handler(
    files: dict[str, list[str]],
    *,
    seen: list | None = None,
    through_nodes: bool = False,
):
    """The answers of a ComfyUI that holds those files."""

    uploads = {"count": 0}

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/models/"):
            folder = path.rsplit("/", 1)[-1]
            if through_nodes and folder == UPSCALE_MODEL_FOLDER:
                # A ComfyUI without the route: the nodes are asked instead.
                return httpx.Response(404, json={})
            return httpx.Response(200, json=files.get(folder, []))
        if path == "/object_info":
            return httpx.Response(200, json=object_info(files))
        if path == "/upload/image":
            uploads["count"] += 1
            return httpx.Response(
                200,
                json={
                    "name": f"source-{uploads['count']}.png",
                    "subfolder": "studio-mac",
                },
            )
        if path == "/prompt":
            if seen is not None:
                seen.append(json.loads(request.content))
            return httpx.Response(200, json={"prompt_id": "prompt-one"})
        if path.startswith("/history/"):
            return httpx.Response(
                200,
                json={
                    "prompt-one": {
                        "status": {"completed": True, "status_str": "success"},
                        "outputs": {
                            # A file of the loaded picture: it is not the
                            # answer, and the job must not take it.
                            "1": {
                                "images": [
                                    {
                                        "filename": "source-1.png",
                                        "subfolder": "studio-mac",
                                        "type": "input",
                                    }
                                ]
                            },
                            "4": {
                                "images": [
                                    {
                                        "filename": f"{PREFIX}_00001_.png",
                                        "subfolder": "",
                                        "type": "output",
                                    }
                                ]
                            },
                        },
                    }
                },
            )
        if path == "/view":
            name = request.url.params.get("filename") or ""
            if name.startswith("source-"):
                return httpx.Response(200, content=picture_bytes())
            return httpx.Response(200, content=bigger_bytes())
        return httpx.Response(200, json={})

    return answer


def service(
    settings: Settings,
    files: dict[str, list[str]],
    *,
    remote: bool = False,
    seen: list | None = None,
    through_nodes: bool = False,
) -> LocalComfyConnector:
    """The picture service, local or at another address."""

    resolved = dataclasses.replace(
        settings,
        comfy_base_url=(
            "http://10.0.1.20:8188" if remote else "http://127.0.0.1:8188"
        ),
        comfy_is_remote=remote,
        render_min_free_bytes=0,
    )
    return LocalComfyConnector(
        settings=resolved,
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                handler(files, seen=seen, through_nodes=through_nodes)
            )
        ),
    )


def upscale_request(
    inputs: list[JobInput] | None = None,
    *,
    engine_id: str = "esrgan_4x",
    connector_id: str = "local_comfy",
) -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="upscale",
        connector_id=connector_id,
        capability=UPSCALE_CAPABILITY,
        prompt="",
        engine_id=engine_id,
        inputs=inputs or [],
    )


def staged(path: Path) -> tuple[StagedInput, ...]:
    return (
        StagedInput(
            role=JobInputRole.REFERENCE_IMAGE,
            source=JobInputSource.JOB_ARTIFACT,
            source_id="source-job",
            artifact_id="source-artifact",
            ordinal=0,
            path=path,
            media_type="image",
            sha256="0" * 64,
        ),
    )


# -- the graph ---------------------------------------------------------------


@pytest.mark.parametrize(
    "engine_id,file",
    [("esrgan_2x", FILE_2X), ("esrgan_4x", FILE_4X)],
)
def test_the_upscale_graph_is_the_documented_one(engine_id: str, file: str) -> None:
    graph, save_ids = workflows_upscale.build_upscale_workflow(
        "studio-mac/source.png", engine_id, PREFIX
    )

    assert save_ids == ("4",)
    assert graph["1"] == {
        "class_type": "LoadImage",
        "inputs": {"image": "studio-mac/source.png"},
    }
    assert graph["2"] == {
        "class_type": "UpscaleModelLoader",
        "inputs": {"model_name": file},
    }
    assert graph["3"] == {
        "class_type": "ImageUpscaleWithModel",
        "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]},
    }
    assert graph["4"] == {
        "class_type": "SaveImage",
        "inputs": {"images": ["3", 0], "filename_prefix": PREFIX},
    }
    assert workflows_upscale.UPSCALE_NODE_CLASSES == (
        "LoadImage",
        "UpscaleModelLoader",
        "ImageUpscaleWithModel",
        "SaveImage",
    )


def test_the_graph_needs_a_picture_and_a_known_engine() -> None:
    with pytest.raises(ValueError):
        workflows_upscale.build_upscale_workflow("", "esrgan_2x", PREFIX)
    with pytest.raises(ValueError):
        workflows_upscale.build_upscale_workflow("studio-mac/source.png", "", PREFIX)
    with pytest.raises(ValueError):
        workflows_upscale.build_upscale_workflow(
            "studio-mac/source.png", "esrgan_8x", PREFIX
        )


def test_the_scale_of_every_engine_is_known() -> None:
    assert workflows_upscale.ENGINE_SCALE == {"esrgan_2x": 2, "esrgan_4x": 4}
    assert workflows_upscale.ENGINE_FILES == {
        "esrgan_2x": "RealESRGAN_x2plus.pth",
        "esrgan_4x": "RealESRGAN_x4plus.pth",
    }


# -- the input of the job ----------------------------------------------------


async def test_a_job_without_a_picture_is_refused(settings: Settings) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X))

    with pytest.raises(StudioMacError) as caught:
        service_.build_upscale_workflow(upscale_request(), uploaded={})

    assert caught.value.code == "reference_count"


async def test_a_job_with_two_pictures_is_refused(settings: Settings) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X))

    with pytest.raises(StudioMacError) as caught:
        service_.build_upscale_workflow(
            upscale_request(),
            uploaded={
                JobInputRole.REFERENCE_IMAGE: ["studio-mac/one.png"],
                JobInputRole.REFERENCE_IMAGES: ["studio-mac/two.png"],
            },
        )

    assert caught.value.code == "reference_count"


async def test_a_job_with_an_unknown_engine_is_refused(settings: Settings) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X))

    with pytest.raises(StudioMacError) as caught:
        service_.build_upscale_workflow(
            upscale_request(engine_id="esrgan_8x"),
            uploaded={JobInputRole.REFERENCE_IMAGE: ["studio-mac/one.png"]},
        )

    assert caught.value.code == "invalid_request"
    assert caught.value.status == 422


# -- the capability ----------------------------------------------------------


async def test_the_service_publishes_both_engines_when_both_files_are_there(
    settings: Settings,
) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X))
    await service_.refresh_installed()

    upscale = next(
        item for item in service_.spec.capabilities if item.id == "image_upscale"
    )

    assert upscale.media_type is MediaType.IMAGE
    assert upscale.min_refs == 1
    assert upscale.max_refs == 1
    assert upscale.free is True
    assert [(engine.id, engine.label) for engine in upscale.engines] == [
        ("esrgan_2x", "Real-ESRGAN 2x"),
        ("esrgan_4x", "Real-ESRGAN 4x"),
    ]


async def test_the_service_with_only_the_4x_file_publishes_only_the_4x(
    settings: Settings,
) -> None:
    service_ = service(settings, comfy_files(FILE_4X))
    await service_.refresh_installed()

    upscale = next(
        item for item in service_.spec.capabilities if item.id == "image_upscale"
    )

    assert [(engine.id, engine.label) for engine in upscale.engines] == [
        ("esrgan_4x", "Real-ESRGAN 4x")
    ]


async def test_the_service_without_any_file_publishes_no_upscale(
    settings: Settings,
) -> None:
    service_ = service(settings, comfy_files())
    await service_.refresh_installed()

    assert not any(
        item.id == "image_upscale" for item in service_.spec.capabilities
    )


@pytest.mark.parametrize("remote", [False, True])
async def test_this_mac_and_another_address_publish_the_same_upscale(
    settings: Settings, remote: bool
) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X), remote=remote)
    await service_.refresh_installed()

    upscale = next(
        item for item in service_.spec.capabilities if item.id == "image_upscale"
    )

    assert [(engine.id, engine.label) for engine in upscale.engines] == [
        ("esrgan_2x", "Real-ESRGAN 2x"),
        ("esrgan_4x", "Real-ESRGAN 4x"),
    ]


@pytest.mark.parametrize("remote", [False, True])
async def test_this_mac_and_another_address_publish_nothing_without_the_files(
    settings: Settings, remote: bool
) -> None:
    service_ = service(settings, comfy_files(), remote=remote)
    await service_.refresh_installed()

    assert not any(
        item.id == "image_upscale" for item in service_.spec.capabilities
    )


# -- the files of the machine ------------------------------------------------


async def test_the_files_are_read_from_the_models_route(settings: Settings) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X))
    await service_.refresh_installed()

    assert service_._model_files[UPSCALE_MODEL_FOLDER] == [FILE_2X, FILE_4X]


async def test_the_files_are_read_from_the_loader_node_when_there_is_no_route(
    settings: Settings,
) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X), through_nodes=True)
    await service_.refresh_installed()

    upscale = next(
        item for item in service_.spec.capabilities if item.id == "image_upscale"
    )

    assert [(engine.id, engine.label) for engine in upscale.engines] == [
        ("esrgan_2x", "Real-ESRGAN 2x"),
        ("esrgan_4x", "Real-ESRGAN 4x"),
    ]


# -- the size of the answer --------------------------------------------------


async def test_a_picture_that_comes_out_too_big_is_refused(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[dict[str, Any]] = []
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X), seen=seen)
    await service_.refresh_installed()
    source = tmp_path / "source.png"
    Image.new("L", (5000, 5000), 255).save(source, format="PNG")

    with pytest.raises(StudioMacError) as caught:
        await service_.submit(
            SubmitContext(
                job_id="upscale-job",
                request=upscale_request(engine_id="esrgan_4x"),
                artifact_dir=tmp_path / "result",
                inputs=staged(source),
            )
        )

    assert caught.value.code == "invalid_size"
    assert caught.value.status == 422
    # Nothing was asked of the machine: the job never got into its queue.
    assert seen == []


async def test_a_picture_that_fits_is_made(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[dict[str, Any]] = []
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X), seen=seen)
    await service_.refresh_installed()
    source = tmp_path / "source.png"
    source.write_bytes(picture_bytes(1024, 1024))

    submitted = await service_.submit(
        SubmitContext(
            job_id="upscale-job",
            request=upscale_request(engine_id="esrgan_4x"),
            artifact_dir=tmp_path / "result",
            inputs=staged(source),
        )
    )

    assert submitted.external_id == "prompt-one"
    assert len(seen) == 1
    graph = seen[0]["prompt"]
    assert graph["2"]["inputs"]["model_name"] == FILE_4X
    assert graph["1"]["inputs"]["image"] == "studio-mac/source-1.png"


# -- the results -------------------------------------------------------------


async def test_the_answer_is_the_picture_of_the_save_node(
    settings: Settings, tmp_path: Path
) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X))
    await service_.refresh_installed()
    source = tmp_path / "source.png"
    source.write_bytes(picture_bytes())

    submitted = await service_.submit(
        SubmitContext(
            job_id="upscale-job",
            request=upscale_request(engine_id="esrgan_4x"),
            artifact_dir=tmp_path / "result",
            inputs=staged(source),
        )
    )
    polled = await service_.poll(submitted.external_id)
    fetched = await service_.fetch(
        submitted.external_id, dict(polled.result or {}), tmp_path / "result"
    )

    assert [path.name for path in fetched.files] == [".incoming-0.png"]
    assert fetched.mime_types == ("image/png",)
    with Image.open(fetched.files[0]) as answer:
        # The file of the save node: the loaded picture is not the answer.
        assert answer.size == (16, 16)


# -- the runner --------------------------------------------------------------


def source_job(
    jobs: JobsRepository,
    artifacts: ArtifactsRepository,
    tmp_path: Path,
) -> tuple[str, str]:
    """A job with one picture in it, and the names of the job and the
    picture."""

    now = datetime.now(timezone.utc)
    record = JobRecord(
        job_id="source-job",
        tool_id="gallery",
        capability="t2i",
        connector_id="browser_import",
        connector_kind=ConnectorKind.BROWSER,
        media_type=MediaType.IMAGE,
        state=JobState.COMPLETED,
        external_id=None,
        request={},
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=now,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
    )
    jobs.create(record)
    picture = tmp_path / ".incoming-source.png"
    picture.write_bytes(picture_bytes())
    created = artifacts.create_owned_from_temp(
        job_id=record.job_id,
        temp_path=picture,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
    )
    return record.job_id, created.artifact_id


async def test_the_runner_takes_an_upscale_with_one_picture(
    settings: Settings, tmp_path: Path
) -> None:
    service_ = service(settings, comfy_files(FILE_2X, FILE_4X))
    await service_.refresh_installed()
    connection = connect(settings)
    migrate(connection)
    jobs = JobsRepository(connection)
    artifacts = ArtifactsRepository(connection, artifacts_root=settings.artifacts_root)
    job_id, artifact_id = source_job(jobs, artifacts, tmp_path)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([service_], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        record = await runner.submit(
            upscale_request(
                [
                    JobInput(
                        role=JobInputRole.REFERENCE_IMAGE,
                        source=JobInputSource.JOB_ARTIFACT,
                        id=job_id,
                        artifact_id=artifact_id,
                    )
                ]
            )
        )
        await runner.wait_local_idle(20.0)

        finished = jobs.get(record.job_id)
        saved = artifacts.list_for_job(record.job_id)
        assert finished is not None
        assert finished.state is JobState.COMPLETED
        assert [item.ordinal for item in saved] == [0]
        assert [item.mime_type for item in saved] == ["image/png"]
    finally:
        await runner.stop()
        connection.close()
