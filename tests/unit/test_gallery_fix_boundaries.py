"""Borrowed pictures at the history, privacy and library boundaries."""
from dataclasses import replace

import pytest

from studio_mac.api.agent import _check_gallery_picks
from studio_mac.api.assets import save_job_to_assets
from studio_mac.errors import StudioMacError
from studio_mac.models import AssetKind
from tests.unit.test_gallery_asset_resolver import gallery_pick, edit_request
from tests.unit.test_cards import wait_for_job, wait_for_card
from studio_mac import cards as cards_module
from tests.unit.test_agent_server import grok, public_dns, turn

pytestmark = pytest.mark.usefixtures("chat_services_on")


@pytest.mark.parametrize("derived", [False, True])
def test_private_picture_cannot_be_saved_by_route_or_helper(client, gallery_pick, local_submit, derived):
    pick, source, _ = gallery_pick
    app = client.app
    app.state.jobs.set_private(source.job_id, True)
    job_id = source.job_id
    if derived:
        reply = client.post("/api/jobs", json=edit_request(local_submit, pick, "reference"))
        assert reply.status_code == 202, reply.text
        job_id = reply.json()["job_id"]
        assert wait_for_job(client, job_id)["state"] == "completed"
        assert app.state.jobs.get(job_id).hidden_private
    before = list(app.state.settings.assets_root.rglob("*"))
    response = client.post(f"/api/jobs/{job_id}/save-to-assets", json={"kind": "character", "name": "Copy"})
    assert response.status_code == 409, response.text
    with pytest.raises(StudioMacError) as error:
        save_job_to_assets(app, job_id, kind=AssetKind.CHARACTER, name="Copy")
    assert error.value.status == 409
    assert app.state.assets.list_all() == []
    assert list(app.state.settings.assets_root.rglob("*")) == before


def test_private_parent_cannot_be_copied_or_saved(client, gallery_pick, picture_bytes):
    _, source, _ = gallery_pick
    app = client.app
    app.state.jobs.set_private(source.job_id, True)
    before = list(app.state.settings.artifacts_root.rglob("*"))
    response = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "gallery-upload",
        "X-Studio-Parent-Job": source.job_id,
    })
    # A copy of a Private picture is made, and it is Private too.
    assert response.status_code == 201, response.text
    assert response.json()["private"] is True
    child = replace(source, job_id="ccdd1234", parent_job_id=source.job_id)
    app.state.jobs.create(child)
    with pytest.raises(StudioMacError) as error:
        save_job_to_assets(app, child.job_id, kind=AssetKind.CHARACTER, name="Child")
    assert error.value.status == 409
    assert app.state.assets.list_all() == []


@pytest.mark.parametrize("missing", ["job", "bytes"])
def test_deleted_borrowed_source_does_not_break_completed_job_history(client, gallery_pick, local_submit, missing):
    pick, source, artifact = gallery_pick
    app = client.app
    payload = edit_request(local_submit, pick, "typed")
    payload["characters"] = [{"asset_id": pick}]
    response = client.post("/api/jobs", json=payload)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert wait_for_job(client, job_id)["state"] == "completed"
    if missing == "job":
        response = client.delete(f"/api/jobs/{source.job_id}")
        assert response.status_code == 204, response.text
    else:
        app.state.artifacts.safe_read_path(artifact).unlink()
    listing = client.get("/api/jobs")
    assert listing.status_code == 200, listing.text
    assert job_id in [row["job_id"] for row in listing.json()["items"]]
    detail = client.get(f"/api/jobs/{job_id}")
    assert detail.status_code == 200, detail.text
    assert "Gallery picture, no longer there" in detail.text
    recipe = client.get(f"/api/jobs/{job_id}/recipe")
    assert recipe.status_code == 200, recipe.text
    assert recipe.json()["references"][0]["name"] == "Gallery picture, no longer there"
    assert recipe.json()["characters"][0]["name"] == "Gallery picture, no longer there"
    for endpoint in ("content", "thumbnail"):
        missing_picture = client.get(f"/api/assets/{pick}/{endpoint}")
        assert missing_picture.status_code == 422
        assert missing_picture.json()["message"] == "That gallery picture is no longer available."
    resubmit = client.post("/api/jobs", json=payload)
    assert resubmit.status_code == 422, resubmit.text


@pytest.mark.parametrize("form", ["plain", "period", "markdown", "content", "thumbnail", "nested"])
def test_agent_scans_canonical_gallery_ids_and_checks_each_match(client, gallery_pick, form, grok):
    pick, source, _ = gallery_pick
    values = {
        "plain": pick,
        "period": f"Use {pick}.",
        "markdown": f"Use `{pick}`.",
        "content": f"/api/assets/{pick}/content",
        "thumbnail": f"/api/assets/{pick}/thumbnail",
        "nested": {"tool_calls": [{"arguments": {"inputs": [{"id": pick}]}}]},
    }
    _check_gallery_picks(client.app, values[form])
    messages = ([{"role": "assistant", "content": "", "tool_calls": [{
        "id": "pick", "name": "set_input", "arguments": values[form],
    }]}] if form == "nested" else [{"role": "user", "content": values[form]}])
    answer = turn(client, messages=messages)
    assert answer.status_code == 200, answer.text
    assert len(grok) == 1
    client.app.state.jobs.set_private(source.job_id, True)
    answer = turn(client, messages=messages)
    assert answer.status_code == 422, answer.text
    assert len(grok) == 1
    with pytest.raises(StudioMacError) as error:
        _check_gallery_picks(client.app, values[form])
    assert error.value.status == 422
    assert "Private" in error.value.message


def test_agent_checks_private_id_beside_a_public_id(client, gallery_pick):
    pick, source, artifact = gallery_pick
    private = replace(source, job_id="ddeeff1234", hidden_private=True)
    client.app.state.jobs.create(private)
    private_pick = f"gallery:{private.job_id}:{artifact.artifact_id}"
    with pytest.raises(StudioMacError) as error:
        _check_gallery_picks(client.app, f"Use `{pick}`, then /api/assets/{private_pick}/thumbnail.")
    assert error.value.status == 422
    assert "Private" in error.value.message


def test_card_pose_inputs_remain_library_only(client, gallery_pick, picture_bytes, monkeypatch):
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    pick, _, _ = gallery_pick
    payload = {"source": {"asset_id": pick}, "pose_references": [{"asset_id": pick}] * 2}
    response = client.post("/api/cards", json=payload)
    assert response.status_code == 400, response.text
    pose = client.app.state.assets.create_from_bytes(
        kind=AssetKind.POSE, display_name="Pose", content=picture_bytes, mime_type="image/png",
    )
    payload["pose_references"] = [{"asset_id": pose.asset_id}] * 2
    response = client.post("/api/cards", json=payload)
    assert response.status_code == 202, response.text
    progress = wait_for_card(client, response.json()["card_id"])
    assert progress["state"] == "completed", progress
    for job_id in progress["cell_job_ids"]:
        inputs = client.app.state.jobs.get(job_id).request["inputs"]
        assert inputs[1]["id"] == pose.asset_id


@pytest.mark.parametrize("payload", [{"display_name": "Changed"}, {"appearance_note": "Note"}, {"reference_asset_ids": []}, {}])
def test_gallery_picture_rejects_every_library_patch(client, gallery_pick, payload):
    pick, source, artifact = gallery_pick
    response = client.patch(f"/api/assets/{pick}", json=payload)
    assert response.status_code == 400, response.text
    assert response.json()["message"] == "That is a Gallery picture, not a library item."
    assert client.app.state.jobs.get(source.job_id) == source
    assert client.app.state.artifacts.get(source.job_id, artifact.artifact_id) == artifact
    assert client.app.state.assets.list_all() == []


def test_gallery_picture_rejects_library_delete_and_repository_mutations(client, gallery_pick):
    pick, source, artifact = gallery_pick
    assets = client.app.state.assets
    path = client.app.state.artifacts.safe_read_path(artifact)
    response = client.delete(f"/api/assets/{pick}")
    assert response.status_code == 400, response.text
    for mutate in (lambda: assets.rename(pick, "New"), lambda: assets.delete(pick),
                   lambda: assets.update_character(pick, appearance_note="New")):
        with pytest.raises(StudioMacError) as error:
            mutate()
        assert error.value.status == 400
    assert path.is_file()
    assert client.app.state.jobs.get(source.job_id) == source
    assert assets.list_all() == []
