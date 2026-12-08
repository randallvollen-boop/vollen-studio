"""The recipe of one picture: what went into it.

Everything here works inside a temporary data root. The picture service is
a fake ComfyUI on a mock transport, so no request ever leaves the machine.
"""

from __future__ import annotations

import asyncio
import io
import json
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from studio_mac.app import create_app
from studio_mac.config import Settings
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.connectors.local_comfy import LocalComfyConnector
from studio_mac.models import ConnectorKind, JobState, JobSubmitRequest
from studio_mac.workflows import load_template

TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "studio_mac"
    / "vendor"
    / "qwen21_edit_gguf.api.json"
)

#: The states a job never leaves.
TERMINAL = ("completed", "failed", "cancelled")


def png_bytes(width: int = 8, height: int = 8) -> bytes:
    """A small valid picture."""

    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(buffer, "PNG")
    return buffer.getvalue()


def wait_for_job(client: TestClient, job_id: str, timeout: float = 10.0) -> dict:
    """Wait until the job has finished."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get("/api/jobs/" + job_id).json()
        if body.get("state") in TERMINAL:
            return body
        time.sleep(0.02)
    raise AssertionError("the job did not finish")


#: The keys of a Qwen-Image LoRA: they say which model it is for.
QWEN_KEYS = [
    "transformer_blocks.0.attn.to_q.weight",
    "transformer_blocks.0.img_mlp.0.weight",
    "transformer_blocks.0.txt_mlp.0.weight",
]


def safetensors_bytes(keys: list[str]) -> bytes:
    """A tiny safetensors file: the header, and the bytes of its tensors."""

    header: dict[str, Any] = {}
    payload = bytearray()
    for key in keys:
        start = len(payload)
        payload += b"\x00\x00"
        header[key] = {
            "dtype": "F16",
            "shape": [1],
            "data_offsets": [start, len(payload)],
        }
    raw = json.dumps(header).encode("utf-8")
    return len(raw).to_bytes(8, "little") + raw + bytes(payload)


def keep_lora(repository: Any, tmp_path: Path, file_name: str, name: str) -> Any:
    """Keep a LoRA in the library of the Mac, as the upload does."""

    path = tmp_path / file_name
    path.write_bytes(safetensors_bytes(QWEN_KEYS))
    return repository.create_from_path(
        name=name, file_name=file_name, source=path
    )


def test_the_recipe_of_a_finished_render_carries_the_prompt_seed_steps_and_size(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert wait_for_job(client, job_id)["state"] == "completed"

    # What the picture service stores about the render it made.
    jobs = client.app.state.jobs
    record = jobs.get(job_id)
    assert record is not None
    result = dict(record.result or {})
    result.update({"seed": 1234, "steps": 6, "width": 1024, "height": 1024})
    jobs.set_result(job_id, result)

    response = client.get("/api/jobs/" + job_id + "/recipe")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["job_id"] == job_id
    assert body["prompt"] == local_submit["prompt"]
    assert body["seed"] == 1234
    assert body["steps"] == 6
    assert body["width"] == 1024
    assert body["height"] == 1024
    assert body["engine_id"] == "turbo"
    assert body["connector_id"] == "local_comfy"
    assert body["connector_label"] == "This Mac"
    assert body["capability"] == "t2i"
    assert body["source"] == "studio"
    assert body["speed_lora"] is True
    assert body["references"] == []
    assert body["word_pose"] is None
    assert body["created_at"]
    assert body["duration_s"] is not None


def test_the_recipe_carries_every_lora_of_the_picture(
    client: TestClient, local_submit: dict, tmp_path: Path
) -> None:
    """The recipe says which LoRAs the picture was made with.

    The list is the one the operator chose, and it is the only shape the
    recipe carries.
    """

    library = client.app.state.loras
    first = keep_lora(library, tmp_path, "first.safetensors", "Film grain")
    second = keep_lora(library, tmp_path, "second.safetensors", "Dust")

    response = client.post(
        "/api/jobs",
        json={
            **local_submit,
            "loras": [
                {"lora_id": first.lora_id, "strength": 0.5},
                {"lora_id": second.lora_id, "strength": 1.0},
            ],
        },
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert wait_for_job(client, job_id)["state"] == "completed"

    response = client.get("/api/jobs/" + job_id + "/recipe")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["loras"] == [
        {"lora_id": first.lora_id, "lora_name": "Film grain", "strength": 0.5},
        {"lora_id": second.lora_id, "lora_name": "Dust", "strength": 1.0},
    ]


def test_the_recipe_of_a_picture_made_with_the_old_pair_carries_one_lora(
    client: TestClient, local_submit: dict, tmp_path: Path
) -> None:
    """A client that knows one LoRA still works, and the recipe says so."""

    library = client.app.state.loras
    record = keep_lora(library, tmp_path, "one.safetensors", "Film grain")

    response = client.post(
        "/api/jobs",
        json={**local_submit, "lora_id": record.lora_id, "lora_strength": 0.75},
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert wait_for_job(client, job_id)["state"] == "completed"

    response = client.get("/api/jobs/" + job_id + "/recipe")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["loras"] == [
        {"lora_id": record.lora_id, "lora_name": "Film grain", "strength": 0.75}
    ]


def test_the_recipe_carries_the_words_of_the_pose(
    client: TestClient, local_submit: dict
) -> None:
    """A pose in words is part of the recipe.

    The words are what the picture was made with: they travel with the
    job, and the recipe says so, so that the picture can be made again
    with the same pose.
    """

    body = dict(local_submit)
    body["word_pose"] = "walking toward the camera mid-stride"
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    # The words are kept with the job, as words.
    record = client.app.state.jobs.get(job_id)
    assert record is not None
    assert record.request["word_pose"] == "walking toward the camera mid-stride"

    recipe = client.get("/api/jobs/" + job_id + "/recipe")
    assert recipe.status_code == 200, recipe.text
    assert recipe.json()["word_pose"] == "walking toward the camera mid-stride"


def test_a_recipe_without_a_word_pose_carries_none(
    client: TestClient, local_submit: dict
) -> None:
    """A picture made with a pose picture has no words of a pose."""

    response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    recipe = client.get("/api/jobs/" + job_id + "/recipe")
    assert recipe.status_code == 200, recipe.text
    assert recipe.json()["word_pose"] is None


def test_the_recipe_of_an_imported_picture_says_it_came_from_outside(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/jobs/import",
        content=png_bytes(),
        headers={"Content-Type": "image/png", "X-Studio-Tool": "crop"},
    )
    assert response.status_code == 201, response.text
    job_id = response.json()["job_id"]

    response = client.get("/api/jobs/" + job_id + "/recipe")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["source"] == "import"
    assert body["prompt"] is None
    assert body["seed"] is None
    assert body["steps"] is None


def test_an_unknown_job_has_no_recipe(client: TestClient) -> None:
    response = client.get("/api/jobs/not-a-job/recipe")
    assert response.status_code == 404
    assert response.json()["code"] == "job_not_found"


def test_the_recipe_names_a_location_reference(
    client: TestClient, local_submit: dict
) -> None:
    """A place that went into the picture is named in the recipe."""

    upload = client.post(
        "/api/assets?kind=location&name=Beach",
        content=png_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["asset_id"]

    body = dict(local_submit)
    body["capability"] = "edit"
    body["engine_id"] = "edit"
    body["width"] = None
    body["height"] = None
    body["references"] = [{"asset_id": asset_id}]

    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    recipe = client.get("/api/jobs/" + job_id + "/recipe")
    assert recipe.status_code == 200, recipe.text
    assert recipe.json()["references"] == [
        {
            "kind": "asset",
            "id": asset_id,
            "artifact_id": None,
            "name": "Beach",
            "source": "location",
            "thumbnail_url": f"/api/assets/{asset_id}/thumbnail",
            "content_url": f"/api/assets/{asset_id}/content",
        }
    ]


def test_the_job_list_still_hides_the_prompt(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    wait_for_job(client, job_id)

    text = client.get("/api/jobs").text
    assert local_submit["prompt"].lower() not in text.lower()
    assert "request_json" not in text
    assert "external_id" not in text


# -- the recipe of a job that is not finished ---------------------------------


class NeverEndingConnector:
    """A local connector whose render never finishes.

    The first job runs for ever and the second one waits for its turn, so
    that a running job and a waiting job can both be looked at.
    """

    def __init__(self, spec: Any) -> None:
        self.spec = spec
        self.submitted: list[str] = []

    async def submit(self, context: Any) -> SubmitResult:
        self.submitted.append(context.job_id)
        return SubmitResult(external_id="ext-" + context.job_id)

    async def poll(self, external_id: str) -> PollResult:
        await asyncio.sleep(0.02)
        return PollResult(state=JobState.RUNNING, retry_after_s=0.02)

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(png_bytes())
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        return None


@pytest.fixture
def busy_client(settings: Settings, specs: dict) -> TestClient:
    """A client whose picture service never finishes a render."""

    connector = NeverEndingConnector(specs["local"]())
    with TestClient(
        create_app(settings=settings, connectors=[connector]),
        headers={"X-Studio-Request": "1"},
    ) as client:
        yield client


def wait_for_state(
    client: TestClient, job_id: str, wanted: str, timeout: float = 10.0
) -> str:
    """Wait until a job is in the state the test is waiting for."""

    deadline = time.monotonic() + timeout
    state = ""
    while time.monotonic() < deadline:
        state = client.get("/api/jobs/" + job_id).json()["state"]
        if state == wanted:
            return state
        time.sleep(0.02)
    raise AssertionError(f"the job stayed {state!r} instead of {wanted!r}")


def test_the_recipe_of_a_waiting_job_says_what_it_will_be_made_with(
    busy_client: TestClient, local_submit: dict
) -> None:
    """A job that waits for its turn has a recipe too.

    Everything the request said is known: the tool, the service, the
    engine, the size, the seed, the references and the LoRAs. Only the
    times stay empty: the job has not run yet.
    """

    busy_client.post("/api/jobs", json=local_submit)
    waiting = busy_client.post("/api/jobs", json=local_submit).json()
    assert waiting["state"] == "queued"

    response = busy_client.get("/api/jobs/" + waiting["job_id"] + "/recipe")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["job_id"] == waiting["job_id"]
    assert body["tool_id"] == "quick"
    assert body["tool_label"] == "Quick Create"
    assert body["connector_id"] == "local_comfy"
    assert body["connector_label"] == "This Mac"
    assert body["engine_id"] == "turbo"
    assert body["engine_label"] == "Turbo"
    # The service of the test knows no family behind its engine.
    assert "engine_family" in body
    assert body["engine_family"] is None
    assert body["width"] == 1024
    assert body["height"] == 1024
    assert body["shape"] == "square"
    assert body["tier"] == "standard"
    assert body["seed"] == 1234
    assert body["steps"] is None
    assert body["speed_lora"] is True
    assert body["fast_mode"] is True
    assert body["references"] == []
    assert body["prompt"] == local_submit["prompt"]
    assert body["advisor_used"] is False
    assert body["offbox"] is False
    # The times of a job that has not run yet are not known.
    assert body["duration_s"] is None
    assert body["waited_s"] is None
    assert body["completed_at"] is None


def test_the_recipe_of_a_running_job_carries_the_settings_and_no_time_yet(
    busy_client: TestClient, local_submit: dict
) -> None:
    """A job that runs has a recipe, and its times are still unknown."""

    answer = busy_client.post("/api/jobs", json=local_submit)
    assert answer.status_code == 202, answer.text
    job_id = answer.json()["job_id"]
    assert wait_for_state(busy_client, job_id, "running") == "running"

    response = busy_client.get("/api/jobs/" + job_id + "/recipe")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["engine_label"] == "Turbo"
    assert body["width"] == 1024
    assert body["height"] == 1024
    assert body["shape"] == "square"
    assert body["tier"] == "standard"
    assert body["seed"] == 1234
    assert body["speed_lora"] is True
    assert body["fast_mode"] is True
    # The render has not said anything yet: no steps, no times.
    assert body["steps"] is None
    assert body["duration_s"] is None
    assert body["waited_s"] is None
    assert body["completed_at"] is None


def test_the_recipe_of_a_job_that_ran_carries_its_times(
    busy_client: TestClient, local_submit: dict
) -> None:
    """A job that is done says how long it took."""

    answer = busy_client.post("/api/jobs", json=local_submit)
    job_id = answer.json()["job_id"]
    assert wait_for_state(busy_client, job_id, "running") == "running"

    jobs = busy_client.app.state.jobs
    record = jobs.get(job_id)
    assert record is not None
    started = record.started_at
    assert started is not None
    jobs.transition(
        job_id,
        expected={JobState.SUBMITTED, JobState.RUNNING, JobState.FETCHING},
        state=JobState.COMPLETED,
        completed_at=started + timedelta(seconds=90),
    )

    body = busy_client.get("/api/jobs/" + job_id + "/recipe").json()
    assert body["duration_s"] == 90.0
    assert body["completed_at"] is not None


# -- the picture service ------------------------------------------------------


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


def seed_of(graph: dict[str, Any]) -> int | None:
    """The seed a graph runs with."""

    for node in graph.values():
        if not isinstance(node, dict):
            continue
        if node.get("class_type") == "KSampler":
            return node["inputs"]["seed"]
        if node.get("class_type") == "SamplerCustom":
            return node["inputs"]["noise_seed"]
    return None


async def test_the_render_records_the_seed_it_actually_used(
    comfy_settings: Settings, tmp_path: Path
) -> None:
    """A request without a seed still has one, and it is written down."""

    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/prompt":
            sent.append(json.loads(request.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "prompt-1"})
        if request.url.path == "/view":
            return httpx.Response(
                200,
                content=png_bytes(),
                headers={"Content-Type": "image/png"},
            )
        raise AssertionError(f"unexpected call {request.url.path}")

    connector = LocalComfyConnector(
        settings=comfy_settings,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        workflow_template=load_template(TEMPLATE),
    )
    request = JobSubmitRequest(
        tool_id="quick",
        connector_id="local_comfy",
        capability="t2i",
        prompt="a quiet portrait in window light",
        engine_id="turbo",
        width=1024,
        height=1024,
    )
    context = SubmitContext(job_id="job-1", request=request, artifact_dir=tmp_path)
    await connector.submit(context)

    fetched = await connector.fetch(
        "prompt-1",
        {
            "outputs": {
                "9": {
                    "images": [
                        {
                            "filename": "image.png",
                            "subfolder": "studio-mac/job-1",
                            "type": "output",
                        }
                    ]
                }
            }
        },
        tmp_path,
    )

    graph = sent[0]
    assert seed_of(graph) is not None
    assert fetched.result["seed"] == seed_of(graph)
    assert fetched.result["steps"] == 8
    assert fetched.result["width"] == 1024
    assert fetched.result["height"] == 1024


def test_the_recipe_times_the_render_from_its_start_not_its_queueing() -> None:
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from studio_mac.api.jobs import _recipe

    queued = datetime(2026, 1, 1, tzinfo=timezone.utc)
    record = SimpleNamespace(
        job_id="j", tool_id="quick", connector_id="local_comfy", capability="edit",
        connector_kind=ConnectorKind.LOCAL,
        request={"prompt": "p"}, result={}, parent_job_id=None,
        created_at=queued, started_at=queued + timedelta(seconds=240),
        completed_at=queued + timedelta(seconds=600),
    )
    app = SimpleNamespace(state=SimpleNamespace(registry=SimpleNamespace(has=lambda _id: False)))
    import studio_mac.api.jobs as jobs_module
    saved = (jobs_module._recipe_references, jobs_module._recipe_size, jobs_module._recipe_source)
    jobs_module._recipe_references = lambda _app, _record: []
    jobs_module._recipe_size = lambda _app, _record: (None, None)
    jobs_module._recipe_source = lambda _record: "studio"
    try:
        recipe = _recipe(app, record)
    finally:
        (jobs_module._recipe_references, jobs_module._recipe_size, jobs_module._recipe_source) = saved
    assert recipe.duration_s == 360
    assert recipe.waited_s == 240
