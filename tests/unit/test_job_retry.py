"""Retry uses the original request and ordinary admission, in a temporary studio."""

from datetime import datetime, timezone
import inspect
import uuid

import pytest

from studio_mac.models import JobState, JobSubmitRequest, MediaType
from studio_mac.repositories import JobRecord
from studio_mac.runner import JobRunner


def seed_job(client, payload, *, state=JobState.FAILED, recipe_card=None):
    request = JobSubmitRequest.model_validate(payload).model_dump(mode="json")
    now = datetime.now(timezone.utc)
    spec = client.app.state.registry.spec(request["connector_id"])
    record = JobRecord(
        job_id=uuid.uuid4().hex, tool_id=request["tool_id"],
        capability=request["capability"], connector_id=spec.id,
        connector_kind=spec.kind, media_type=MediaType.IMAGE,
        state=state, external_id="old-provider-id", request=request,
        result=None, created_at=now, updated_at=now, completed_at=now,
        error_code="connector_timeout", error_message="The link was lost.",
        parent_job_id=request["parent_job_id"], privacy="private",
        offbox_consent_at=now if request["offbox_consent"] else None,
        recipe_card=recipe_card,
    )
    client.app.state.jobs.create(record)
    return client.app.state.jobs.get(record.job_id)


@pytest.fixture
def waiting_client(client, monkeypatch):
    # Leave local work in the real queue, without starting the fake renderer.
    monkeypatch.setattr(client.app.state.runner, "_wake_local", lambda lane: None)
    return client


def picture(client, picture_bytes):
    response = client.post(
        "/api/jobs/import", content=picture_bytes,
        headers={"Content-Type": "image/png", "X-Studio-Tool": "gallery-upload"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def count_jobs(client):
    return client.app.state.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


@pytest.mark.parametrize("state", [JobState.FAILED, JobState.CANCELLED])
def test_retry_queues_an_identical_standalone_request(
    waiting_client, local_submit, picture_bytes, monkeypatch, state
):
    client = waiting_client
    source = picture(client, picture_bytes)
    payload = dict(local_submit, capability="edit", engine_id="edit", references=[],
                   pose_megapixels=0.5, inputs=[{
                       "role": "reference_image", "source": "job_artifact",
                       "id": source["job_id"],
                       "artifact_id": source["artifacts"][0]["artifact_id"],
                   }])
    old = seed_job(client, payload, state=state, recipe_card="run-1:card-1")
    # Preparation can depend on today's settings and edited trigger words.
    # Replaying the already prepared request must not call it again.
    def changed_defaults(request):
        raise AssertionError("retry must preserve the stored settings")
    monkeypatch.setattr(client.app.state.runner, "_prepared", changed_defaults)

    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["job_id"] != old.job_id
    assert body["state"] == "queued"
    assert body["queue_position"] == 1
    new = client.app.state.jobs.get(body["job_id"])
    assert new.request == old.request
    assert new.queue_seq is not None
    assert new.recipe_card is None
    assert new.external_id is None
    assert new.error_code is None
    assert client.app.state.jobs.get(old.job_id) == old
    assert client.app.state.jobs.find_by_recipe_card("run-1:card-1") == old
    assert inspect.signature(JobRunner.submit).parameters["prepared"].kind is inspect.Parameter.KEYWORD_ONLY


@pytest.mark.parametrize("state", [JobState.QUEUED, JobState.SUBMITTED,
                                   JobState.RUNNING, JobState.FETCHING, JobState.COMPLETED])
def test_retry_rejects_other_states(waiting_client, local_submit, state):
    client = waiting_client
    old = seed_job(client, local_submit, state=state)
    before = count_jobs(client)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code == 409
    assert response.json()["code"] == "invalid_state"
    assert count_jobs(client) == before
    assert client.app.state.jobs.get(old.job_id) == old


@pytest.mark.parametrize("role,source", [
    ("reference_image", "job_artifact"),
    ("audio", "upload"),
    ("reference_image", "library_asset"),
    ("source_video", "video_library"),
])
def test_retry_names_missing_inputs(waiting_client, local_submit, role, source):
    client = waiting_client
    old = seed_job(client, dict(local_submit, inputs=[{
        "role": role, "source": source, "id": "missing-input-7",
    }]))
    before = count_jobs(client)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code == 409, response.text
    error = response.json()
    assert error["code"] == "retry_input_missing"
    assert error["field"] == "inputs"
    assert "missing-input-7" in error["message"]
    assert count_jobs(client) == before
    assert client.app.state.jobs.get(old.job_id) == old


@pytest.mark.parametrize("missing", ["file", "artifact"])
def test_retry_rejects_a_missing_artifact_or_its_file(
    waiting_client, local_submit, picture_bytes, missing
):
    client = waiting_client
    source = picture(client, picture_bytes)
    artifact_id = source["artifacts"][0]["artifact_id"]
    if missing == "file":
        artifact = client.app.state.artifacts.get(source["job_id"], artifact_id)
        client.app.state.artifacts.safe_read_path(artifact).unlink()
    else:
        artifact_id = "gone-artifact"
    old = seed_job(client, dict(local_submit, inputs=[{
        "role": "reference_image", "source": "job_artifact",
        "id": source["job_id"], "artifact_id": artifact_id,
    }]))
    before = count_jobs(client)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code == 409, response.text
    assert source["job_id"] in response.json()["message"]
    assert count_jobs(client) == before


def test_retry_inherits_current_input_privacy(waiting_client, local_submit, picture_bytes):
    client = waiting_client
    source = picture(client, picture_bytes)
    old = seed_job(client, dict(local_submit, capability="edit", engine_id="edit", inputs=[{
        "role": "reference_image", "source": "job_artifact", "id": source["job_id"],
    }]))
    client.app.state.jobs.set_private(source["job_id"], True)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code == 202, response.text
    assert response.json()["private"] is True
    assert client.app.state.jobs.get(response.json()["job_id"]).hidden_private is True


def test_retry_reads_the_source_again(waiting_client, local_submit, picture_bytes):
    """The source is read when the retry is made, not when it failed."""

    client = waiting_client
    source = picture(client, picture_bytes)
    old = seed_job(client, dict(local_submit, capability="edit", engine_id="edit", inputs=[{
        "role": "reference_image", "source": "job_artifact", "id": source["job_id"],
    }]))
    client.app.state.jobs.set_private(source["job_id"], True)
    client.app.state.jobs.set_private(source["job_id"], False)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code == 202, response.text
    assert response.json()["private"] is False


def test_retry_obeys_the_private_carries_setting(
    waiting_client, local_submit, picture_bytes
):
    """With the rule turned off, a retry is not marked Private."""

    client = waiting_client
    source = picture(client, picture_bytes)
    old = seed_job(client, dict(local_submit, capability="edit", engine_id="edit", inputs=[{
        "role": "reference_image", "source": "job_artifact", "id": source["job_id"],
    }]))
    client.app.state.jobs.set_private(source["job_id"], True)
    answer = client.patch(
        "/api/preferences", json={"private_carries_to_edits": False}
    )
    assert answer.status_code == 200, answer.text
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code == 202, response.text
    assert response.json()["private"] is False
    assert client.app.state.jobs.get(response.json()["job_id"]).hidden_private is False


def test_retry_obeys_queue_capacity(waiting_client, local_submit):
    client = waiting_client
    old = seed_job(client, local_submit)
    for _ in range(12):
        response = client.post("/api/jobs", json=local_submit)
        assert response.status_code == 202, response.text
    before = count_jobs(client)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code == 429
    assert response.json()["code"] == "queue_full"
    assert count_jobs(client) == before


def test_retry_requires_header_and_existing_job(waiting_client, local_submit):
    client = waiting_client
    old = seed_job(client, local_submit)
    response = client.post(f"/api/jobs/{old.job_id}/retry", headers={"X-Studio-Request": ""})
    assert response.status_code == 403
    response = client.post("/api/jobs/not-a-job/retry")
    assert response.status_code == 404
    matches = [route for route in client.app.routes
               if getattr(route, "path", None) == "/api/jobs/{job_id}/retry"
               and "POST" in getattr(route, "methods", set())]
    assert len(matches) == 1


@pytest.mark.parametrize("consent", [False, True])
def test_retry_keeps_cloud_consent_and_reserves_cost(
    waiting_client, offbox_submit, picture_bytes, monkeypatch, consent
):
    client = waiting_client
    source = picture(client, picture_bytes)
    payload = dict(offbox_submit, references=[], inputs=[{
        "role": "reference_image", "source": "job_artifact", "id": source["job_id"],
    }], offbox_consent=consent)
    old = seed_job(client, payload)
    started = []
    monkeypatch.setattr(client.app.state.runner, "_start_task", started.append)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    if not consent:
        assert response.status_code == 400, response.text
        assert response.json()["code"] == "offbox_consent_required"
        assert started == []
    else:
        assert response.status_code == 202, response.text
        new = client.app.state.jobs.get(response.json()["job_id"])
        assert new.request == old.request
        assert new.offbox_consent_at is not None
        assert started == [new.job_id]
        assert client.app.state.runner._cost_ledger.get(new.job_id) is not None
    assert client.app.state.jobs.get(old.job_id) == old


def test_retry_obeys_current_spend_limits(
    waiting_client, offbox_submit, picture_bytes, monkeypatch
):
    client = waiting_client
    source = picture(client, picture_bytes)
    old = seed_job(client, dict(offbox_submit, references=[{
        "job_id": source["job_id"],
    }], offbox_consent=True))
    runner = client.app.state.runner
    async def quote(spec, record, request):
        return 100
    monkeypatch.setattr(runner, "_quoted_ticks", quote)
    monkeypatch.setattr(runner, "_caps", lambda: (
        {old.connector_id: 50}, {}, 10000, "UTC",
    ))
    before = count_jobs(client)
    response = client.post(f"/api/jobs/{old.job_id}/retry", json={})
    assert response.status_code >= 400
    assert response.json()["code"] == "spend_limit_exceeded"
    assert count_jobs(client) == before
    assert client.app.state.jobs.get(old.job_id) == old
