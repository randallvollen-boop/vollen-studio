"""An unsuccessful Make stays in the jobs list without starting a render."""

from dataclasses import replace

import pytest

from studio_mac.errors import StudioMacError
from studio_mac.models import JobState


@pytest.mark.parametrize("changes", [
    {"engine_id": "no-such-engine"},
    {"connector_id": "no-such-service"},
    {"width": 7, "height": 9},
    {"seed": -1},
    {"inputs": 42},
    {"loras": [{"lora_id": "bad", "strength": "not-a-number"}]},
])
def test_admission_error_keeps_request_and_reason(client, local_submit, changes):
    payload = dict(local_submit, **changes)
    response = client.post("/api/jobs", json=payload)
    assert 400 <= response.status_code < 500
    error = response.json()
    items = client.get("/api/jobs?view=unfinished&page=1").json()["items"]
    assert len(items) == 1
    job = items[0]
    assert job["state"] == "failed"
    assert job["error"]["code"] == error["code"]
    assert job["error"]["message"] == error["message"]
    record = client.app.state.jobs.get(job["job_id"])
    assert record.request["prompt"] == payload["prompt"]
    assert record.request["engine_id"] == payload["engine_id"]
    assert record.external_id is None
    assert record.started_at is None
    assert record.completed_at is not None
    assert record.result is None
    assert client.get(f"/api/jobs/{record.job_id}/recipe").status_code == 200
    assert client.get("/api/queue").json()["items"] == []
    assert not (client.app.state.settings.artifacts_root / record.job_id).exists()


def test_security_rejection_does_not_create_a_job(client, local_submit):
    client.headers.pop("X-Studio-Request")
    response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 403
    assert client.get("/api/jobs?page=1").json()["items"] == []


def test_private_input_keeps_admission_failure_private(client, local_submit, completed_private_job):
    client.app.state.jobs.set_private(completed_private_job.job_id, True)
    payload = dict(local_submit, engine_id="no-such-engine",
                   references=[{"job_id": completed_private_job.job_id}])
    assert client.post("/api/jobs", json=payload).status_code == 422
    assert client.get("/api/jobs?view=unfinished&page=1").json()["items"] == []
    rows = client.get("/api/jobs?view=unfinished&page=1&show_private=1").json()["items"]
    assert len(rows) == 1
    assert rows[0]["private"] is True


def test_model_file_rejection_is_not_recorded(client, local_submit):
    payload = dict(local_submit, lead_loras=[{"lora_name": "arbitrary.safetensors", "strength": 1}])
    assert client.post("/api/jobs", json=payload).status_code == 422
    assert client.get("/api/jobs?page=1").json()["items"] == []


def test_internal_error_is_not_an_admission_failure(client, local_submit, monkeypatch):
    async def fail(_payload):
        raise StudioMacError("internal_error", "Test service unavailable.", status=503)

    monkeypatch.setattr(client.app.state.runner, "submit", fail)
    assert client.post("/api/jobs", json=local_submit).status_code == 503
    assert client.get("/api/jobs?page=1").json()["items"] == []


def test_all_jobs_includes_internal_tools_and_respects_private(client, local_submit):
    payload = dict(local_submit, engine_id="no-such-engine")
    client.post("/api/jobs", json=payload)
    items = client.get("/api/jobs?view=unfinished&page=1").json()["items"]
    assert len(items) == 1
    record = client.app.state.jobs.get(items[0]["job_id"])
    client.app.state.jobs.create(replace(record, job_id="cover", tool_id="prompt-cover",
                                         state=JobState.COMPLETED))
    client.app.state.jobs.create(replace(record, job_id="hidden", hidden_private=True))
    visible = client.get("/api/jobs?view=all&page=1&limit=1").json()
    assert visible["total"] == 2
    assert visible["pages"] == 2
    shown = client.get("/api/jobs?view=all&page=1&show_private=1").json()
    assert {job["job_id"] for job in shown["items"]} == {record.job_id, "cover", "hidden"}
