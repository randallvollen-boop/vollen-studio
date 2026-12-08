"""The agent's library by name: names and ids only, fresh after a rename,
and never a picture that came from a Private job."""

from __future__ import annotations

from datetime import datetime, timezone
import json

from fastapi.testclient import TestClient

from studio_mac.models import AssetKind, ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord
from tests.conftest import png_bytes


def _asset(client: TestClient, kind: str, name: str, source_job_id: str | None = None) -> str:
    asset = client.app.state.assets.create_from_bytes(
        kind=AssetKind(kind), display_name=name, content=png_bytes(), mime_type="image/png",
        source_job_id=source_job_id,
    )
    return asset.asset_id


def _job(client: TestClient, job_id: str, private: bool) -> None:
    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(JobRecord(
        job_id=job_id, tool_id="create", capability="t2i", connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL, media_type=MediaType.IMAGE, state=JobState.COMPLETED,
        external_id=None, request={"prompt": "x"}, result=None, created_at=now, updated_at=now,
        completed_at=now, error_code=None, error_message=None, parent_job_id=None,
        privacy="private", offbox_consent_at=None,
    ))
    if private:
        assert client.patch(f"/api/jobs/{job_id}", json={"private": True}).status_code == 200


def test_names_and_ids_only_fresh_after_a_rename(client: TestClient) -> None:
    ada = _asset(client, "character", "Ada")
    _asset(client, "location", "The forest")
    items = client.get("/api/agent/library").json()["items"]
    assert {item["name"] for item in items} >= {"Ada", "The forest"}
    assert all(set(item) == {"id", "kind", "name"} for item in items)
    assert "/api/" not in json.dumps(items)
    only = client.get("/api/agent/library?kind=character&query=ad").json()["items"]
    assert [item["name"] for item in only] == ["Ada"]
    assert client.patch(f"/api/assets/{ada}", json={"display_name": "Ada Lovelace"}).status_code == 200
    assert client.get(f"/api/agent/library/{ada}").json()["name"] == "Ada Lovelace"
    names = [item["name"] for item in client.get("/api/agent/library?kind=character").json()["items"]]
    assert "Ada Lovelace" in names and "Ada" not in names


def test_a_picture_from_a_private_job_is_never_listed(client: TestClient) -> None:
    _job(client, "open-job", private=False)
    _job(client, "hush-job", private=True)
    fine = _asset(client, "pose", "Open pose", source_job_id="open-job")
    hushed = _asset(client, "pose", "Hushed pose", source_job_id="hush-job")
    names = [item["name"] for item in client.get("/api/agent/library?kind=pose").json()["items"]]
    assert "Open pose" in names and "Hushed pose" not in names
    assert client.get(f"/api/agent/library/{fine}").status_code == 200
    hidden = client.get(f"/api/agent/library/{hushed}")
    unknown = client.get("/api/agent/library/nope")
    assert hidden.status_code == unknown.status_code == 404
    assert hidden.json() == unknown.json()


def test_the_tools_offer_the_library() -> None:
    from studio_mac.api.agent import TOOLS

    pick = next(tool for tool in TOOLS if tool["name"] == "pick_input")
    assert "library_id" in pick["parameters"]["properties"]
    assert pick["parameters"]["required"] == ["role"]
    assert any(tool["name"] == "list_library" for tool in TOOLS)
