"""Unfinished rows carry the stored mode, even on older request payloads."""

from fastapi.testclient import TestClient
import pytest

from studio_mac.models import JobState, MediaType
from tests.unit.test_gallery_paging import make_job


@pytest.mark.parametrize("status", [JobState.FAILED, JobState.CANCELLED])
def test_unfinished_list_keeps_the_stored_clip_mode(
    client: TestClient, status: JobState
) -> None:
    client.app.state.jobs.create(
        make_job(
            "unfinished-clip",
            tool_id="video-edit",
            capability="restyle",
            media_type=MediaType.VIDEO,
            state=status,
            request={"prompt": "a painted scene"},
            error_code="render_failed" if status == JobState.FAILED else None,
            error_message="The render stopped." if status == JobState.FAILED else None,
        )
    )

    response = client.get("/api/jobs?view=unfinished&limit=50&page=1")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["capability"] == "restyle"
    assert body["items"][0]["tool_id"] == "video-edit"
    assert body["items"][0]["state"] == status.value
