from __future__ import annotations

from fastapi.testclient import TestClient

from studio_mac.api import settings as settings_api


def test_health_schema(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert set(response.json()) == {"ok", "version", "db"}


def test_unknown_api_route_is_json_404(client: TestClient) -> None:
    response = client.get("/api/not-a-route")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_submit_public_schema_excludes_private_fields(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 202
    body = response.json()

    assert {
        "job_id", "tool_id", "connector_id", "connector_kind",
        "media_type", "state", "created_at", "updated_at",
        "completed_at", "parent_job_id", "error", "artifacts",
    } <= set(body)

    forbidden = {
        "prompt", "request", "request_json", "filename", "path",
        "external_id", "api_key", "secret", "authorization",
    }
    assert forbidden.isdisjoint(body)


def test_extra_submit_fields_are_rejected(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post(
        "/api/jobs",
        json={**local_submit, "checkpoint": "must-not-be-accepted"},
    )
    assert response.status_code == 422


def test_offbox_requires_per_submit_consent(
    client: TestClient, offbox_submit: dict
) -> None:
    response = client.post(
        "/api/jobs",
        json={**offbox_submit, "offbox_consent": False},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "offbox_consent_required"


def test_local_busy_is_queued(
    client: TestClient, local_submit: dict, occupy_local_connector
) -> None:
    # Contract amendment 2026-11-21 (operator): a busy Mac queues the job
    # instead of refusing it with 409 mac_busy.
    with occupy_local_connector:
        response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 202
    assert response.json()["state"] == "queued"


def test_unproven_standard_is_422(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post(
        "/api/jobs",
        json={**local_submit, "engine_id": "standard"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "not_proven"


def test_artifact_not_found(client: TestClient) -> None:
    response = client.get("/api/jobs/nope/artifacts/nope")
    assert response.status_code == 404
    assert response.json()["code"] in {"job_not_found", "artifact_not_found"}


# --------------------------------------------------------------------------
# the LoRAs of a request
# --------------------------------------------------------------------------


def test_a_request_may_carry_four_loras(
    client: TestClient, local_submit: dict
) -> None:
    """Four LoRAs are the most one picture may carry.

    The LoRAs of this test are not on this Mac, so the job is refused -
    but not by the shape of the request.
    """

    loras = [{"lora_id": f"lora-{number}", "strength": 1.0} for number in range(4)]
    response = client.post("/api/jobs", json={**local_submit, "loras": loras})

    assert response.status_code == 404
    assert response.json()["code"] == "lora_not_found"


def test_a_request_may_not_carry_five_loras(
    client: TestClient, local_submit: dict
) -> None:
    loras = [{"lora_id": f"lora-{number}", "strength": 1.0} for number in range(5)]
    response = client.post("/api/jobs", json={**local_submit, "loras": loras})

    assert response.status_code == 422


def test_the_same_lora_may_not_ride_a_picture_twice(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post(
        "/api/jobs",
        json={
            **local_submit,
            "loras": [
                {"lora_id": "one", "strength": 1.0},
                {"lora_id": "one", "strength": 0.5},
            ],
        },
    )

    assert response.status_code == 422


def test_a_strength_outside_the_bounds_is_refused(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post(
        "/api/jobs",
        json={**local_submit, "loras": [{"lora_id": "one", "strength": 2.5}]},
    )

    assert response.status_code == 422


def test_the_old_pair_of_fields_is_still_accepted(
    client: TestClient, local_submit: dict
) -> None:
    """A client that knows one LoRA still works."""

    response = client.post(
        "/api/jobs", json={**local_submit, "lora_id": "nope", "lora_strength": 0.5}
    )

    assert response.status_code == 404
    assert response.json()["code"] == "lora_not_found"


#: The outcomes the connection test may report.
COMFY_TEST_CODES = {
    "connected",
    "not_allowed",
    "unreachable",
    "timeout",
    "tls_failed",
    "auth_rejected",
    "not_comfyui",
    "missing_nodes",
}


def test_the_connection_test_answers_with_the_stable_fields(
    client: TestClient, monkeypatch
) -> None:
    response = client.post(
        "/api/settings/comfy/test",
        json={"url": "http://127.0.0.1:8188"},
        headers={"X-Studio-Request": "1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"ok", "code", "message", "host", "latency_ms", "missing"}
    assert body["ok"] is False
    assert body["code"] in COMFY_TEST_CODES
    assert body["message"]


def test_the_picture_service_is_published_with_its_own_fields(
    client: TestClient,
) -> None:
    body = client.get("/api/settings").json()
    assert set(body["comfy"]) == {
        "url",
        "host",
        "mode",
        "label",
        "is_remote",
        "token_present",
        "allow_public",
    }


def test_the_refusal_log_route_answers_with_one_field(
    client: TestClient, tmp_path, monkeypatch
) -> None:
    """The route opens the log and says only that it was opened."""

    from studio_mac.api import settings as settings_api
    from studio_mac import refusal_log

    path = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: path)

    started: list[list[str]] = []

    def fake_popen(command, **kwargs):
        started.append(list(command))
        return object()

    monkeypatch.setattr(settings_api.subprocess, "Popen", fake_popen)
    response = client.post(
        "/api/settings/refusal-log/open", headers={"X-Studio-Request": "1"}
    )
    assert response.status_code == 200
    assert set(response.json()) == {"opened"}
    assert response.json()["opened"] is True
    assert started
    assert "refusals.log" not in response.text


def test_the_new_error_codes_are_stable() -> None:
    """Every code the picture service may answer with is a known one."""

    from studio_mac.errors import ERROR_STATUS, FRIENDLY_MESSAGES

    for code in (
        "comfyui_unreachable",
        "comfyui_unauthorized",
        "comfyui_incompatible",
        "comfyui_missing_nodes",
        "comfyui_output_unavailable",
        "lora_remote_unsupported",
    ):
        assert code in ERROR_STATUS, code
        assert FRIENDLY_MESSAGES.get(code), code
