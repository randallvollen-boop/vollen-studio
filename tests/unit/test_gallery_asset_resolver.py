"""Gallery picks are borrowed through the asset store, never copied into it."""
from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO

from PIL import Image

import pytest

from studio_mac.api.agent import _check_gallery_picks
from studio_mac.errors import StudioMacError
from studio_mac.models import ConnectorKind, JobState, MediaType, JobSubmitRequest
from studio_mac.repositories import JobRecord


@pytest.fixture
def gallery_pick(client, picture_bytes):
    app = client.app
    now = datetime.now(timezone.utc)
    job = JobRecord(
        job_id="aabbcc1234", tool_id="create", capability="t2i",
        connector_id="local_comfy", connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE, state=JobState.COMPLETED,
        external_id=None, request={}, result=None, created_at=now, updated_at=now,
        completed_at=now, error_code=None, error_message=None, parent_job_id=None,
        privacy="private", offbox_consent_at=None,
    )
    app.state.jobs.create(job)
    artifacts = []
    for ordinal in range(2):
        incoming = app.state.settings.artifacts_root / f"incoming-{ordinal}.png"
        incoming.write_bytes(picture_bytes)
        artifacts.append(app.state.artifacts.create_owned_from_temp(
            job_id=job.job_id, temp_path=incoming, mime_type="image/png",
            media_type=MediaType.IMAGE, ordinal=ordinal,
        ))
    artifact = artifacts[1]
    return f"gallery:{job.job_id}:{artifact.artifact_id}", job, artifact


def edit_request(local_submit, pick, shape):
    payload = dict(local_submit, capability="edit", engine_id="edit")
    if shape == "typed":
        payload["inputs"] = [{"role": "reference_image", "source": "library_asset", "id": pick}]
    elif shape == "character":
        payload = dict(local_submit, characters=[{"asset_id": pick}])
    else:
        payload["references"] = [{"asset_id": pick}]
    return payload


@pytest.mark.parametrize("shape", ["reference", "typed", "character"])
@pytest.mark.parametrize("private", [False, True])
def test_submit_borrows_exact_gallery_artifact(client, gallery_pick, local_submit, shape, private):
    pick, job, artifact = gallery_pick
    app = client.app
    app.state.jobs.set_private(job.job_id, private)
    before = app.state.assets.list_all()
    payload = edit_request(local_submit, pick, shape)
    answer = client.post("/api/jobs", json=payload)
    assert answer.status_code == 202, answer.text
    def check_submission():
        submitted = app.state.jobs.get(answer.json()["job_id"])
        assert submitted.hidden_private is private
        resolved = app.state.runner._resolve_inputs(JobSubmitRequest.model_validate(submitted.request))
        if shape != "character":
            assert resolved[0][1] == app.state.artifacts.safe_read_path(artifact)
        else:
            assert submitted.request["characters"][0]["asset_id"] == pick
        asset = app.state.assets.get(pick)
        assert asset.source_job_id == job.job_id
        assert asset.kind is None
        assert app.state.assets.safe_read_path(asset) == app.state.artifacts.safe_read_path(artifact)
        assert app.state.assets.list_all() == before

    # Inspect on the app's loop, not concurrently with its queue worker.
    client.portal.call(check_submission)
    recipe = client.get(f"/api/jobs/{answer.json()['job_id']}/recipe")
    assert recipe.status_code == 200, recipe.text
    if shape == "character":
        assert recipe.json()["characters"][0]["asset_id"] == pick
    else:
        assert recipe.json()["references"][0]["id"] == pick


@pytest.mark.parametrize("route", ["content", "thumbnail"])
def test_asset_media_routes_read_gallery_picture(client, gallery_pick, route):
    pick, _, _ = gallery_pick
    answer = client.get(f"/api/assets/{pick}/{route}")
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("image/")
    with Image.open(BytesIO(answer.content)) as picture:
        assert picture.size == (2, 2)
    assert client.app.state.assets.list_all() == []


@pytest.mark.parametrize("bad", ["gallery:", "gallery:missing:missing", "gallery:gallery-source:missing", "gallery:a:b:c"])
def test_bad_gallery_ids_are_plain_422(client, gallery_pick, local_submit, bad):
    answer = client.get(f"/api/assets/{bad}/content")
    assert answer.status_code == 422
    assert "gallery picture" in answer.text
    answer = client.post("/api/jobs", json=edit_request(local_submit, bad, "reference"))
    assert answer.status_code == 422
    assert "gallery picture" in answer.text


def test_missing_bytes_and_non_picture_are_422(client, gallery_pick):
    pick, _, artifact = gallery_pick
    app = client.app
    app.state.db.execute("UPDATE artifacts SET media_type = 'video', mime_type = 'video/mp4' WHERE artifact_id = ?", (artifact.artifact_id,))
    assert client.get(f"/api/assets/{pick}/content").status_code == 422
    app.state.db.execute("UPDATE artifacts SET media_type = 'image', mime_type = 'image/png' WHERE artifact_id = ?", (artifact.artifact_id,))
    app.state.artifacts.safe_read_path(artifact).unlink()
    assert client.get(f"/api/assets/{pick}/thumbnail").status_code == 422


def test_character_only_privacy_is_counted(client, gallery_pick, local_submit):
    pick, job, _ = gallery_pick
    client.app.state.jobs.set_private(job.job_id, True)
    request = JobSubmitRequest.model_validate(dict(local_submit, characters=[{"asset_id": pick}]))
    assert client.app.state.runner._inputs_are_private(request)


def test_agent_cannot_get_or_pass_private_gallery_pick(client, gallery_pick):
    pick, job, _ = gallery_pick
    app = client.app
    assert client.get(f"/api/agent/library/{pick}").status_code == 200
    _check_gallery_picks(app, {"inputs": [{"id": pick}]})
    app.state.jobs.set_private(job.job_id, True)
    answer = client.get(f"/api/agent/library/{pick}")
    assert answer.status_code == 422
    assert "Agent cannot use a Private picture" in answer.text
    assert pick not in str(client.get("/api/agent/library").json())
    chosen = client.get("/api/preferences").json()["agent"]
    # The saved setting also carries auto_make (5cc77c29); a turn names only
    # the provider and the model, and refuses any other field.
    answer = client.post("/api/agent/turn", json=dict(
        provider=chosen["provider"], model=chosen["model"], consent=True,
        messages=[{"role": "user", "content": pick}],
    ))
    assert answer.status_code == 422
    assert "Agent cannot use a Private picture" in answer.text
    assert answer.json()["field"] == "asset_id"
    with pytest.raises(StudioMacError) as error:
        _check_gallery_picks(app, {"messages": [{"content": '{"asset_id": "' + pick + '"}'}]})
    assert error.value.status == 422
    assert client.get(f"/api/assets/{pick}/content").status_code == 200
