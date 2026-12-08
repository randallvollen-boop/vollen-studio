"""A spot edit uses the selected picture and leaves its parent intact."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
import pytest

from conftest import FakeConnector, png_bytes
from studio_mac.connectors.base import SubmitContext
from studio_mac.models import MediaType


def test_spot_edit_keeps_the_parent_and_selected_artifact(
    client: TestClient, picture_bytes: bytes,
    fake_connectors: list[FakeConnector], monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = []
    connector = fake_connectors[0]
    submit = connector.submit

    async def record_source(context: SubmitContext):
        seen.extend((item.artifact_id, item.path.read_bytes()) for item in context.inputs)
        return await submit(context)

    monkeypatch.setattr(connector, "submit", record_source)
    headers = {"X-Agent-Origin": "claude"}
    imported = client.post(
        "/api/jobs/import",
        content=picture_bytes,
        headers={**headers, "Content-Type": "image/png", "X-Studio-Tool": "gallery-upload"},
    )
    assert imported.status_code == 201, imported.text
    source = imported.json()
    source_id = source["job_id"]
    artifacts = client.app.state.artifacts
    incoming = client.app.state.settings.artifacts_root / source_id / ".second-picture"
    second_picture = png_bytes(3, 4)
    incoming.write_bytes(second_picture)
    selected = artifacts.create_owned_from_temp(
        job_id=source_id,
        temp_path=incoming,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
        ordinal=1,
    )
    before = client.get(f"/api/jobs/{source_id}").json()
    box = {"x": 0.2, "y": 0.1, "width": 0.3, "height": 0.4}
    response = client.post(
        "/api/jobs",
        headers=headers,
        json={
            "tool_id": "photo-edits",
            "connector_id": "local_comfy",
            "capability": "edit",
            "engine_id": "edit",
            "prompt": "a red scarf",
            "edit_size": "match",
            "inputs": [{
                "role": "reference_image",
                "source": "job_artifact",
                "id": source_id,
                "artifact_id": selected.artifact_id,
            }],
            "edit_box": box,
            "parent_job_id": source_id,
            "speed_lora": True,
        },
    )
    assert response.status_code == 202, response.text
    child = response.json()
    assert child["job_id"] != source_id
    assert child["parent_job_id"] == source_id

    async def finish_child() -> None:
        for _ in range(200):
            current = client.app.state.jobs.get(child["job_id"])
            if current.state in {"completed", "failed", "cancelled"}:
                return
            await asyncio.sleep(0.01)
        raise AssertionError("The isolated spot edit did not finish")

    client.portal.call(finish_child)
    stored = client.app.state.jobs.get(child["job_id"])
    assert stored.state == "completed", stored.error_message
    assert seen == [(selected.artifact_id, second_picture)]
    assert stored.request["inputs"][0]["artifact_id"] == selected.artifact_id
    assert stored.request["edit_box"] == box
    assert stored.request["references"] == []
    assert stored.request["edit_size"] == "match"
    assert client.get(f"/api/jobs/{source_id}").json() == before
    for artifact in before["artifacts"]:
        original = client.get(
            f"/api/jobs/{source_id}/artifacts/{artifact['artifact_id']}"
        )
        assert original.status_code == 200
        expected = second_picture if artifact["artifact_id"] == selected.artifact_id else picture_bytes
        assert original.content == expected
