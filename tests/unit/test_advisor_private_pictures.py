"""Private references wait for the operator's Send or Skip choice."""

import pytest

from studio_mac import advisor
from studio_mac.api.advisor import _picture_of


@pytest.mark.parametrize("source", ["job", "library", "gallery_asset"])
def test_private_references_prompt_then_send_or_skip(client, picture_bytes, monkeypatch, source):
    monkeypatch.setattr(advisor, "usable", lambda provider: True)
    calls = []

    async def suggest(**kwargs):
        calls.append(kwargs["view"])
        return {"suggestion": "Better words", "model": "test", "elapsed_ms": 1}

    monkeypatch.setattr(advisor, "suggest", suggest)
    assert client.put("/api/preferences", json={"advisor": {"enabled": True}}).status_code == 200
    imported = client.post("/api/jobs/import", content=picture_bytes,
                           headers={"Content-Type": "image/png", "X-Studio-Tool": "gallery-upload", "X-Agent-Origin": "claude"})
    assert imported.status_code == 201, imported.text
    job = imported.json()
    job_id = job["job_id"]
    reference = {"n": 1, "role": "reference", "job_id": job_id}
    if source == "library":
        asset = client.post(f"/api/jobs/{job_id}/save-to-assets",
                            json={"kind": "character", "name": "Picture"}).json()
        assert asset["source_job_id"] == job_id
        assert asset["private"] is False
        reference = {"n": 1, "role": "reference", "asset_id": asset["asset_id"]}
    elif source == "gallery_asset":
        reference = {"n": 1, "role": "reference",
                     "asset_id": f"gallery:{job_id}:{job['artifacts'][0]['artifact_id']}"}
    assert client.patch(f"/api/jobs/{job_id}", json={"private": True}).status_code == 200
    if source == "library":
        assert client.get("/api/assets").json()["items"][0]["private"] is True
    normal = client.post("/api/jobs/import", content=picture_bytes,
                         headers={"Content-Type": "image/png", "X-Studio-Tool": "gallery-upload", "X-Agent-Origin": "claude"}).json()
    normal_reference = {"n": 2, "role": "reference", "job_id": normal["job_id"]}
    body = {"prompt": "A picture", "offbox_consent": True, "level": "pictures",
            "details": {"references": [reference, normal_reference]}}
    response = client.post("/api/advise", json=body)
    assert response.status_code == 200
    assert response.json()["private_pictures"] == 1
    assert calls == []

    response = client.post("/api/advise", json={**body, "include_private": True})
    assert response.status_code == 200
    assert response.json()["suggestion"] == "Better words"
    assert len(calls) == 1 and len(calls[-1].images) == 2

    response = client.post("/api/advise", json={**body, "skip_private": True})
    assert response.status_code == 200
    assert len(calls) == 2 and len(calls[-1].images) == 1 and calls[-1].notes == ()

    # A text-only request needs no picture choice.
    response = client.post("/api/advise", json={**body, "level": "details"})
    assert response.status_code == 200 and response.json()["private_pictures"] == 0
    assert len(calls) == 3 and calls[-1].images == ()

    # Without Send the ordinary picture resolver still omits a Private reference.
    path, _ = _picture_of(client.app, reference)
    assert path is None
    assert client.patch(f"/api/jobs/{job_id}", json={"private": False}).status_code == 200
    response = client.post("/api/advise", json=body)
    assert response.status_code == 200 and response.json()["private_pictures"] == 0
    assert len(calls) == 4 and len(calls[-1].images) == 2
