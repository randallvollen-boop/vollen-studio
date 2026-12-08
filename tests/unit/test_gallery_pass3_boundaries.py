"""Ordered borrowed inputs and missing-media handling, using temporary fixtures."""
import json

import pytest

from studio_mac.api.jobs import record_submit_failure
from studio_mac.errors import StudioMacError
from studio_mac.models import JobSubmitRequest
from tests.unit.test_gallery_asset_resolver import gallery_pick, edit_request
from tests.unit.test_recipe_projects import archive_of, card, export, kept, picture


@pytest.mark.parametrize("alias", [False, True])
def test_repeated_picture_stages_once_with_every_input_in_order(
    client, gallery_pick, local_submit, tmp_path, monkeypatch, alias,
):
    import studio_mac.runner as runner_module

    pick, job, artifact = gallery_pick
    app = client.app
    first = {"role": "reference_image", "source": "library_asset", "id": pick}
    second = ({"role": "reference_image", "source": "job_artifact", "id": job.job_id,
               "artifact_id": artifact.artifact_id} if alias else dict(first))
    request = JobSubmitRequest.model_validate(dict(
        local_submit, capability="edit", engine_id="edit", inputs=[first, second],
    ))
    placements = []
    place = runner_module._place_and_hash

    def counted(source, destination):
        placements.append(destination)
        return place(source, destination)

    monkeypatch.setattr(runner_module, "_place_and_hash", counted)
    staged_dir = tmp_path / "async-staged"
    staged = client.portal.call(app.state.runner._stage_inputs_async, staged_dir, request)
    assert len(placements) == 1
    assert [item.ordinal for item in staged] == [1, 2]
    assert [item.source_id for item in staged] == [first["id"], second["id"]]
    assert staged[0].path == staged[1].path
    assert len(list(staged_dir.iterdir())) == 1
    quoted = app.state.runner._input_views(request)
    assert [item.sha256 for item in quoted] == [item.sha256 for item in staged]
    sync_dir = tmp_path / "sync-staged"
    sync = app.state.runner._stage_inputs(sync_dir, request)
    assert [item.ordinal for item in sync] == [1, 2]
    assert sync[0].path == sync[1].path
    assert len(list(sync_dir.iterdir())) == 1
    # Restart resolution still finds both occurrences after the original goes.
    app.state.artifacts.safe_read_path(artifact).unlink()
    restored = app.state.runner._resolve_inputs(request, staged_dir=staged_dir)
    assert [path for _, path, _ in restored] == [staged[0].path, staged[0].path]


def test_photo_edit_reference_keeps_selected_output_through_submission(client, gallery_pick, local_submit):
    from io import BytesIO
    from PIL import Image
    from tests.unit.test_cards import wait_for_job

    _, source, second = gallery_pick
    app = client.app
    image = BytesIO()
    Image.new("RGB", (3, 4), "red").save(image, format="PNG")
    app.state.artifacts.safe_read_path(second).write_bytes(image.getvalue())
    payload = dict(local_submit, tool_id="photo-edits", capability="edit", engine_id="edit",
                   references=[{"job_id": source.job_id, "artifact_id": second.artifact_id}])
    response = client.post("/api/jobs", json=payload)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert wait_for_job(client, job_id)["state"] == "completed"
    request = JobSubmitRequest.model_validate(app.state.jobs.get(job_id).request)
    assert request.inputs[0].artifact_id == second.artifact_id
    assert app.state.runner._resolve_inputs(request)[0][1].read_bytes() == image.getvalue()
    recipe = client.get(f"/api/jobs/{job_id}/recipe").json()
    assert recipe["references"][0]["artifact_id"] == second.artifact_id
    assert recipe["references"][0]["content_url"].endswith("/" + second.artifact_id)


@pytest.mark.parametrize("missing", ["job", "bytes"])
@pytest.mark.parametrize("shape", ["typed", "reference"])
@pytest.mark.parametrize("private", [False, True])
def test_missing_borrowed_input_records_original_failure(
    client, gallery_pick, local_submit, missing, shape, private,
):
    pick, job, artifact = gallery_pick
    app = client.app
    app.state.jobs.set_private(job.job_id, private)
    if missing == "job":
        assert client.delete(f"/api/jobs/{job.job_id}").status_code == 204
    else:
        app.state.artifacts.safe_read_path(artifact).unlink()
    before = {row[0] for row in app.state.db.execute("SELECT job_id FROM jobs")}
    response = client.post("/api/jobs", json=edit_request(local_submit, pick, shape))
    assert response.status_code == 422, response.text
    added = {row[0] for row in app.state.db.execute("SELECT job_id FROM jobs")} - before
    assert len(added) == 1
    failed = app.state.jobs.get(added.pop())
    assert failed.state == "failed"
    assert failed.error_code == "invalid_request"
    assert failed.error_message == "That gallery picture is no longer available."
    assert failed.hidden_private is (private and missing != "job")


@pytest.mark.parametrize("shape", ["typed", "reference"])
def test_unvalidated_failure_reads_ownership_without_artifact(client, gallery_pick, local_submit, shape, monkeypatch):
    pick, job, artifact = gallery_pick
    app = client.app
    app.state.jobs.set_private(job.job_id, True)
    app.state.artifacts.safe_read_path(artifact).unlink()
    monkeypatch.setattr(app.state.artifacts, "safe_read_path", lambda _: pytest.fail("Ownership read a path"))
    original = StudioMacError("invalid_request", "Original validation error", status=422)
    record_submit_failure(app, edit_request(local_submit, pick, shape), original)
    rows = app.state.db.execute("SELECT job_id FROM jobs WHERE state = 'failed'").fetchall()
    assert len(rows) == 1
    failed = app.state.jobs.get(rows[0][0])
    assert failed.error_message == original.message
    assert failed.hidden_private


@pytest.mark.parametrize("missing", ["job", "bytes"])
@pytest.mark.parametrize("ancestry", ["inputs", "references"])
def test_export_missing_borrowed_picture_keeps_remaining_media(
    client, gallery_pick, picture_bytes, missing, ancestry,
):
    pick, job, artifact = gallery_pick
    app = client.app
    available = picture(app, picture_bytes)
    result = picture(app, picture_bytes)
    missing_input = {"role": "reference_image", "source": "library_asset", "id": pick}
    recorded = [missing_input] if ancestry == "inputs" else [{"asset_id": pick}]
    app.state.db.execute("UPDATE jobs SET request_json = ? WHERE job_id = ?",
                         (json.dumps({ancestry: recorded}), result.job_id))
    draft = card(inputs=[missing_input, {
        "role": "reference_image", "source": "job_artifact", "id": available.job_id,
    }])
    created = export(client, [draft])
    kept(app, created["recipe_id"], "picture", result)
    if missing == "job":
        assert client.delete(f"/api/jobs/{job.job_id}").status_code == 204
    else:
        app.state.artifacts.safe_read_path(artifact).unlink()
    response = client.get(f"/api/recipes/{created['recipe_id']}/export")
    with archive_of(response) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["skipped"] == [{"card_id": "picture", "role": "reference_image", "reason": "Missing"}]
        assert len(manifest["files"]) == 2
        assert manifest["cards"][0]["inputs"][0]["file"] is None
        for entry in manifest["files"]:
            assert archive.read(entry["file"]) == picture_bytes
    imported = client.post("/api/recipes/import", content=response.content)
    assert imported.status_code == 201, imported.text


def test_export_missing_private_picture_checks_ownership_before_paths(client, gallery_pick, monkeypatch):
    pick, job, artifact = gallery_pick
    app = client.app
    created = export(client, [card(inputs=[{
        "role": "reference_image", "source": "library_asset", "id": pick,
    }])])
    app.state.artifacts.safe_read_path(artifact).unlink()
    app.state.jobs.set_private(job.job_id, True)
    monkeypatch.setattr(app.state.artifacts, "safe_read_path", lambda _: pytest.fail("Private path read"))
    response = client.get(f"/api/recipes/{created['recipe_id']}/export")
    with archive_of(response) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["files"] == []
        assert manifest["skipped"] == [{"card_id": "picture", "role": "reference_image", "reason": "Private"}]
