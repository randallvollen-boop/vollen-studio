"""The review fix pack: the changes the review asked for.

Every test here is about one finding:

* F3 - a job that is still being made cannot be deleted, only cancelled;
* F4 - ComfyUI's own copy of a picture lives until the job is completed;
* F8 - the export is still a zip, and two exports never share a name;
* F17 - a file that is not a picture is refused when it is uploaded.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.api import media as media_api
from studio_mac.config import Settings
from studio_mac.connectors.local_comfy import LocalComfyConnector
from studio_mac.db import connect, migrate
from studio_mac.models import (
    ConnectorKind,
    JobState,
    JobSubmitRequest,
    MediaType,
)
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import (
    ArtifactsRepository,
    AssetsRepository,
    JobsRepository,
    JobRecord,
)
from studio_mac.runner import JobRunner
from studio_mac.workflows import load_template

TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "studio_mac"
    / "vendor"
    / "qwen21_edit_gguf.api.json"
)


# --------------------------------------------------------------------------
# the fixtures
# --------------------------------------------------------------------------


@pytest.fixture
async def parts(settings, specs, connector_factory) -> Any:
    """A runner with one picture service that answers without a network."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    assets = AssetsRepository(conn, assets_root=settings.assets_root)
    local = connector_factory(specs["local"]())
    registry = ConnectorRegistry([local], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        assets=assets,
    )
    await runner.start()
    yield SimpleNamespace(
        runner=runner,
        jobs=jobs,
        artifacts=artifacts,
        assets=assets,
        registry=registry,
        local=local,
    )
    await runner.stop()
    conn.close()


@pytest.fixture
def comfy_settings(settings: Settings, tmp_path: Path) -> Settings:
    """Settings whose ComfyUI folder lives in the temporary tree."""

    return dataclasses.replace(
        settings,
        comfy_output_root=tmp_path / "comfy" / "output",
        comfy_owned_output_root=tmp_path / "comfy" / "output" / "studio-mac",
    )


def make_job(job_id: str, **overrides: Any) -> JobRecord:
    """A job row, for the tests that need one without running it."""

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    fields: dict[str, Any] = dict(
        job_id=job_id,
        tool_id="quick",
        capability="t2i",
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
        state=JobState.QUEUED,
        external_id=None,
        request={"prompt": "a quiet portrait"},
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=None,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
    )
    fields.update(overrides)
    return JobRecord(**fields)


def png_bytes() -> bytes:
    """A small valid picture."""

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 30, 30)).save(buffer, "PNG")
    return buffer.getvalue()


# --------------------------------------------------------------------------
# F3 - a job that is still being made is cancelled, not deleted
# --------------------------------------------------------------------------


def test_deleting_a_job_that_is_still_being_made_is_refused(
    client: TestClient,
) -> None:
    client.app.state.jobs.create(make_job("job-running", state=JobState.RUNNING))
    response = client.delete("/api/jobs/job-running")
    assert response.status_code == 409
    assert response.json()["code"] == "mac_busy"
    assert client.app.state.jobs.get("job-running") is not None


def test_a_finished_job_can_still_be_deleted(
    client: TestClient, completed_private_job: Any
) -> None:
    response = client.delete("/api/jobs/" + completed_private_job.job_id)
    assert response.status_code == 204
    assert client.app.state.jobs.get(completed_private_job.job_id) is None


# --------------------------------------------------------------------------
# F4 - ComfyUI's own copy lives until the job is completed
# --------------------------------------------------------------------------


async def test_the_fetch_keeps_the_comfy_copy_until_the_job_is_finalized(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    owned = comfy_settings.comfy_output_root / "studio-mac" / "job-1"
    owned.mkdir(parents=True, exist_ok=True)
    output_file = owned / "image_00001_.png"
    output_file.write_bytes(b"comfy copy")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/view"
        return httpx.Response(200, content=b"the picture")

    connector = LocalComfyConnector(
        settings=comfy_settings,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        workflow_template=load_template(TEMPLATE),
    )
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
    # The copy is still there: the job has not stored its own picture yet.
    assert output_file.exists()

    await connector.finalize("prompt-1")
    # Now it is gone, and so is the job folder it left empty.
    assert not output_file.exists()
    assert not owned.exists()


async def test_the_runner_finalizes_a_connector_that_has_the_hook(
    parts: Any, local_submit: dict[str, Any]
) -> None:
    finalized: list[str] = []

    async def finalize(external_id: str) -> None:
        finalized.append(external_id)

    parts.local.finalize = finalize
    record = await parts.runner.submit(JobSubmitRequest(**local_submit))
    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get(record.job_id)
    assert finished is not None
    assert finished.state is JobState.COMPLETED
    assert finalized == [f"ext-{record.job_id}"]


async def test_the_runner_leaves_a_connector_without_the_hook_alone(
    parts: Any, local_submit: dict[str, Any]
) -> None:
    assert not hasattr(parts.local, "finalize")
    record = await parts.runner.submit(JobSubmitRequest(**local_submit))
    assert await parts.runner.wait_local_idle(10.0)
    finished = parts.jobs.get(record.job_id)
    assert finished is not None
    assert finished.state is JobState.COMPLETED


# --------------------------------------------------------------------------
# F8 - the export is still a zip
# --------------------------------------------------------------------------


def test_the_export_is_still_a_zip(client: TestClient) -> None:
    response = client.get("/api/export.zip")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert "prompts.json" in names


def test_the_export_zip_is_built_off_the_event_loop(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Any] = []
    original = asyncio.to_thread

    async def spy(func: Any, /, *args: Any, **kwargs: Any) -> Any:
        calls.append(func)
        return await original(func, *args, **kwargs)

    monkeypatch.setattr(media_api.asyncio, "to_thread", spy)
    response = client.get("/api/export.zip")
    assert response.status_code == 200
    assert media_api._write_zip in calls


def test_two_exports_in_the_same_second_do_not_share_a_name(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    names: list[str] = []
    original = media_api._write_zip

    def spy(target: Path, entries: Any, prompts: Any) -> None:
        names.append(target.name)
        original(target, entries, prompts)

    monkeypatch.setattr(media_api, "_write_zip", spy)
    assert client.get("/api/export.zip").status_code == 200
    assert client.get("/api/export.zip").status_code == 200
    assert len(names) == 2
    assert names[0] != names[1]


# --------------------------------------------------------------------------
# F17 - a file that is not a picture is refused
# --------------------------------------------------------------------------


def test_a_file_that_is_not_a_picture_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/assets?kind=pose&name=broken",
        content=b"this is not a picture at all",
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 415
    assert "could not be read" in response.json()["message"]
    assert client.get("/api/assets?kind=pose").json()["items"] == []


def test_a_file_that_only_looks_like_a_picture_is_refused(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/assets?kind=pose&name=truncated",
        content=b"\x89PNG\r\n\x1a\n" + b"\x00" * 32,
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 415
    assert client.get("/api/assets?kind=pose").json()["items"] == []


def test_a_real_picture_is_still_accepted(client: TestClient) -> None:
    response = client.post(
        "/api/assets?kind=pose&name=standing",
        content=png_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    items = client.get("/api/assets?kind=pose").json()["items"]
    assert [item["display_name"] for item in items] == ["standing"]
