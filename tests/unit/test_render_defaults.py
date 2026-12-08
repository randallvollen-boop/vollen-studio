"""The one default a new picture starts from.

The Quick Create screen picks the first engine and the first size it can
prove. The server used to answer a request without a size with a size of
its own. Now both answer with the same one: the default the operator saved
in Settings.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from studio_mac.models import JobSubmitRequest

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}


def _without_a_size(local_submit: dict) -> dict:
    request = dict(local_submit)
    request["width"] = None
    request["height"] = None
    return request


def test_the_shipped_default_is_the_size_the_screen_picks(
    client: TestClient, local_submit: dict
) -> None:
    response = client.post("/api/jobs", json=_without_a_size(local_submit))
    assert response.status_code == 202
    record = client.app.state.jobs.get(response.json()["job_id"])
    assert record.request["width"] == 832
    assert record.request["height"] == 1216


def test_the_saved_default_is_the_size_the_server_uses(
    client: TestClient, local_submit: dict
) -> None:
    saved = client.patch(
        "/api/preferences",
        json={"defaults": {"width": 1024, "height": 1024}},
        headers=HEAD,
    )
    assert saved.status_code == 200
    assert saved.json()["defaults"]["width"] == 1024

    response = client.post("/api/jobs", json=_without_a_size(local_submit))
    assert response.status_code == 202
    record = client.app.state.jobs.get(response.json()["job_id"])
    assert record.request["width"] == 1024
    assert record.request["height"] == 1024


def test_a_request_with_its_own_size_is_left_alone(
    client: TestClient, local_submit: dict
) -> None:
    request = dict(local_submit)
    request["width"] = 1216
    request["height"] = 832
    response = client.post("/api/jobs", json=request)
    assert response.status_code == 202
    record = client.app.state.jobs.get(response.json()["job_id"])
    assert record.request["width"] == 1216
    assert record.request["height"] == 832


def test_picture_defaults_are_not_put_on_a_clip(
    client: TestClient, local_submit: dict
) -> None:
    request = JobSubmitRequest(
        **{
            **local_submit,
            "capability": "t2v",
            "width": None,
            "height": None,
        }
    )
    prepared = client.app.state.runner._with_saved_default(request)
    assert prepared.width is None
    assert prepared.height is None


def test_a_default_that_this_mac_cannot_make_is_not_used(
    client: TestClient, local_submit: dict
) -> None:
    client.patch(
        "/api/preferences",
        json={"defaults": {"width": 4096, "height": 4096}},
        headers=HEAD,
    )
    response = client.post("/api/jobs", json=_without_a_size(local_submit))
    assert response.status_code == 202
    record = client.app.state.jobs.get(response.json()["job_id"])
    assert record.request["width"] is None
    assert record.request["height"] is None


def test_a_cloud_service_may_be_the_default_and_be_cleared(client: TestClient) -> None:
    saved = client.patch(
        "/api/preferences",
        json={"defaults": {"connector": "openai", "engine": "openai_26s_low"}},
        headers=HEAD,
    )
    assert saved.status_code == 200
    assert saved.json()["defaults"]["connector"] == "openai"
    assert saved.json()["defaults"]["engine"] == "openai_26s_low"

    cleared = client.patch(
        "/api/preferences",
        json={"defaults": {"connector": None, "engine": "turbo"}},
        headers=HEAD,
    )
    assert cleared.status_code == 200
    assert cleared.json()["defaults"]["connector"] is None
    assert cleared.json()["defaults"]["width"] == saved.json()["defaults"]["width"]
