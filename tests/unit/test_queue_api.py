"""The queue over HTTP: the header, the places and the refusals.

The local connector here never finishes a render, so the queue keeps its
shape while the test looks at it.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.connectors.base import FetchResult, PollResult, SubmitResult
from studio_mac.models import JobState


from tests.conftest import png_bytes


class WaitingConnector:
    """A local connector whose renders never finish."""

    def __init__(self, spec: Any) -> None:
        self.spec = spec
        self.submitted: list[str] = []
        self.cancelled: list[str] = []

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
        self.cancelled.append(external_id)


@pytest.fixture
def make_client(settings, specs):
    """A client with one local connector that never finishes."""

    def build(connector: Any) -> TestClient:
        return TestClient(
            create_app(settings=settings, connectors=[connector]),
            headers={"X-Studio-Request": "1"},
        )

    return build


def wait_for_queue(
    client: TestClient, check: Callable[[dict], bool], timeout: float = 10.0
) -> dict:
    """Wait until the queue says what the test is waiting for."""

    deadline = time.monotonic() + timeout
    body: dict = {}
    while time.monotonic() < deadline:
        body = client.get("/api/queue").json()
        if check(body):
            return body
        time.sleep(0.02)
    raise AssertionError(f"the queue did not settle: {body}")


def test_the_queue_answers_with_what_runs_and_what_waits(
    make_client, specs, local_submit
) -> None:
    with make_client(WaitingConnector(specs["local"]())) as client:
        client.post("/api/jobs", json=local_submit)
        wait_for_queue(client, lambda body: body["running"] == 1)
        client.post("/api/jobs", json=local_submit)

        answer = client.get("/api/queue")
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["max_waiting"] == 12
        assert body["running"] == 1
        assert body["waiting"] == 1
        assert len(body["items"]) == 2

        places = [item["position"] for item in body["items"] if item["position"]]
        assert places == [1]
        for item in body["items"]:
            assert item["state"] in ("queued", "submitted", "running")
            assert item["job_id"]
            assert item["prompt_preview"]


def test_an_api_caller_cannot_choose_a_tool_lora(
    make_client, specs, local_submit
) -> None:
    with make_client(WaitingConnector(specs["local"]())) as client:
        answer = client.post(
            "/api/jobs",
            json={
                **local_submit,
                "lead_loras": [{"name": "not-a-tool.safetensors", "strength": 1.0}],
            },
        )
        assert answer.status_code == 422, answer.text
        assert answer.json()["field"] == "lead_loras"


def test_a_job_carries_its_place_in_the_queue(make_client, specs, local_submit) -> None:
    with make_client(WaitingConnector(specs["local"]())) as client:
        answer = client.post("/api/jobs", json=local_submit)
        assert answer.status_code == 202, answer.text
        body = answer.json()
        assert body["queue_position"] == 1
        assert body["eta_s"] == 0
        assert body["started_at"] is None


def test_the_gallery_carries_the_place_of_a_waiting_picture(
    make_client, specs, local_submit
) -> None:
    with make_client(WaitingConnector(specs["local"]())) as client:
        client.post("/api/jobs", json=local_submit)
        wait_for_queue(client, lambda body: body["running"] == 1)
        client.post("/api/jobs", json=local_submit)

        items = client.get("/api/jobs").json()["items"]
        places = [
            item["queue_position"] for item in items if item["queue_position"]
        ]
        assert places == [1]


def test_the_prompt_preview_is_short(make_client, specs, local_submit) -> None:
    long_prompt = "a quiet portrait " * 12
    with make_client(WaitingConnector(specs["local"]())) as client:
        client.post("/api/jobs", json={**local_submit, "prompt": long_prompt})
        items = client.get("/api/queue").json()["items"]
        assert items
        preview = items[0]["prompt_preview"]
        assert len(preview) <= 63
        assert preview.startswith("a quiet portrait")


def test_a_waiting_picture_cannot_be_deleted(make_client, specs, local_submit) -> None:
    with make_client(WaitingConnector(specs["local"]())) as client:
        answer = client.post("/api/jobs", json=local_submit)
        job_id = answer.json()["job_id"]
        removed = client.delete("/api/jobs/" + job_id)
        assert removed.status_code == 409, removed.text
        assert removed.json()["code"] == "mac_busy"


def test_the_gallery_cannot_be_purged_while_a_picture_waits(
    make_client, specs, local_submit
) -> None:
    with make_client(WaitingConnector(specs["local"]())) as client:
        client.post("/api/jobs", json=local_submit)
        purged = client.post("/api/purge", json={"confirm": "DELETE"})
        assert purged.status_code == 409, purged.text


def test_a_waiting_picture_is_cancelled_over_http(
    make_client, specs, local_submit
) -> None:
    with make_client(WaitingConnector(specs["local"]())) as client:
        client.post("/api/jobs", json=local_submit)
        wait_for_queue(client, lambda body: body["running"] == 1)
        second = client.post("/api/jobs", json=local_submit).json()

        stopped = client.post("/api/jobs/" + second["job_id"] + "/cancel")
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["state"] == "cancelled"

        body = client.get("/api/queue").json()
        places = {
            item["job_id"]: item["position"]
            for item in body["items"]
            if item["position"]
        }
        assert second["job_id"] not in places
