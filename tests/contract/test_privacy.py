from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from studio_mac import refusal_log


def serialized(value) -> str:
    return json.dumps(value, sort_keys=True).lower()


def test_settings_exposes_key_presence_only(
    client: TestClient, secret_value: str
) -> None:
    body = client.get("/api/settings").json()
    text = serialized(body)

    assert secret_value.lower() not in text
    assert "key_present" in text
    assert "api_key" not in text
    assert "authorization" not in text


def test_job_list_does_not_expose_prompts_or_names(
    client: TestClient,
    completed_private_job,
) -> None:
    body = client.get("/api/jobs").json()
    text = serialized(body)

    assert completed_private_job.prompt.lower() not in text
    assert completed_private_job.filename.lower() not in text
    assert "request_json" not in text
    assert "external_id" not in text


def test_bootstrap_does_not_expose_prompts_or_names(
    client: TestClient,
    completed_private_job,
) -> None:
    text = serialized(client.get("/api/bootstrap").json())
    assert completed_private_job.prompt.lower() not in text
    assert completed_private_job.filename.lower() not in text


def test_connector_failure_is_redacted(
    client: TestClient,
    failing_secret_connector,
    secret_value: str,
) -> None:
    response = client.post("/api/jobs", json=failing_secret_connector.request)
    assert secret_value.lower() not in response.text.lower()


def test_error_log_contains_neither_key_nor_prompt(
    client: TestClient,
    settings,
    secret_value: str,
) -> None:
    prompt = "PRIVATE CONTRACT PROMPT 7fbd2c"
    client.post(
        "/api/client-errors",
        json={
            "message": f"Authorization: Bearer {secret_value} prompt={prompt}",
            "route": "#create",
        },
    )

    text = settings.error_log.read_text(encoding="utf-8")
    assert secret_value not in text
    assert prompt not in text


def test_all_jobs_are_private(client: TestClient, local_submit: dict) -> None:
    response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 202

    job_id = response.json()["job_id"]
    internal = client.app.state.jobs.get(job_id)
    assert internal.privacy == "private"


def test_the_refusal_log_is_never_in_an_answer(
    client: TestClient, tmp_path, monkeypatch
) -> None:
    """The refusal log is for the operator: no route shows it, and no
    answer names the file it lives in."""

    path = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: path)

    refusal_log.append(provider="one", job_id="job-1", code="content_policy")
    assert path.is_file()

    for route in ("/api/settings", "/api/bootstrap", "/api/jobs"):
        text = client.get(route).text
        assert "refusals.log" not in text
        assert str(path) not in text
        assert "content_policy" not in text


def test_the_refusal_log_is_never_in_the_error_log(
    client: TestClient, settings, tmp_path, monkeypatch
) -> None:
    path = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: path)

    refusal_log.append(provider="one", job_id="job-1", code="content_policy")
    client.post(
        "/api/client-errors",
        json={"message": "something went wrong", "route": "#create"},
    )
    text = settings.error_log.read_text(encoding="utf-8")
    assert "content_policy" not in text
    assert "refusals.log" not in text
