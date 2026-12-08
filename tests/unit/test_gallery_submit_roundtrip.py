"""Actual Create submissions cross the API and runner staging boundaries."""
import json
import subprocess

from studio_mac.models import JobSubmitRequest
from tests.unit.test_cards import wait_for_job
from tests.unit.test_gallery_asset_resolver import gallery_pick
from tests.unit.test_gallery_descriptor_reuse_js import HARNESS, WEB


def test_shared_gallery_slots_submit_ordered_inputs_and_stage_exact_artifacts(client, gallery_pick, local_submit):
    pick, job, artifact = gallery_pick
    other = client.app.state.artifacts.list_for_job(job.job_id)[0]
    other_pick = f"gallery:{job.job_id}:{other.artifact_id}"
    harness = HARNESS.replace("'gallery:aaa:img_0'", json.dumps(pick)).replace(
        "'gallery:aaa:img_1'", json.dumps(other_pick),
    )
    script = harness + r"""
(async () => {
  BOOTSTRAP.limits.max_references = 3;
  await settle();
  await pick('create-character-choose');
  await pick('create-outfit-choose');
  window.StudioMac.ui.pickAsset = async () => Object.assign({}, ASSET, {asset_id: OTHER});
  await pick('create-location-choose');
  assert.equal(payload().selection.outfit, SHARED);
  assert.equal(payload().selection.location, OTHER);
  const composition = payload();
  window.StudioMac.ui.pollJob = async () => null;
  await pick('create-generate');
  const submitted = calls.post.filter((call) => call.path === '/api/jobs');
  assert.equal(submitted.length, 1, 'Make submitted a job');
  assert.deepEqual(Array.from(submitted[0].body.inputs, (item) => item.id), [SHARED, SHARED, OTHER]);
  console.log('PAYLOAD ' + JSON.stringify({body: submitted[0].body, composition}));
})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });
"""
    result = subprocess.run(
        ["node", "-e", script, *(str(WEB / name) for name in ("state.js", "components.js", "wording.js", "create.js"))],
        text=True, capture_output=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().endswith("DONE"), result.stdout + result.stderr
    submitted = json.loads(next(line.removeprefix("PAYLOAD ") for line in result.stdout.splitlines() if line.startswith("PAYLOAD ")))
    composed = client.post("/api/compose", json=submitted["composition"])
    assert composed.status_code == 200, composed.text
    prompt = composed.json()["prompt"]
    assert "person in image 1" in prompt
    assert "clothing shown in image 2" in prompt
    assert "setting in image 3" in prompt
    # The synthetic browser connector has a different name; only its service
    # settings change here. Its inputs and character selections go unchanged.
    body = dict(submitted["body"], connector_id=local_submit["connector_id"],
                engine_id="edit", prompt=prompt)
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert wait_for_job(client, job_id)["state"] == "completed"
    request = JobSubmitRequest.model_validate(client.app.state.jobs.get(job_id).request)
    resolved = client.app.state.runner._resolve_inputs(request)
    assert [entry[1] for entry in resolved] == [
        client.app.state.artifacts.safe_read_path(artifact),
        client.app.state.artifacts.safe_read_path(artifact),
        client.app.state.artifacts.safe_read_path(other),
    ]
    assert client.app.state.assets.list_all() == []

    recipe = client.get(f"/api/jobs/{job_id}/recipe")
    assert recipe.status_code == 200, recipe.text
    # Reopen the real screen with the server's recipe, with no library rows.
    setup = (
        "const libraryGet = api.get;\n"
        "api.get = (path) => path.startsWith('/api/assets') ? Promise.resolve({items: []}) : libraryGet(path);\n"
        "window.StudioMac.state.setHandoff(" + json.dumps({"intent": "recipe", "recipe": recipe.json()}) + ");\n"
    )
    reuse_harness = harness.replace("const screen = window.StudioMac.screens", setup + "const screen = window.StudioMac.screens")
    reuse_script = reuse_harness + r"""
(async () => {
  await settle();
  window.StudioMac.ui.pollJob = async () => null;
  await pick('create-generate');
  const submitted = calls.post.filter((call) => call.path === '/api/jobs');
  assert.equal(submitted.length, 1);
  assert.deepEqual(Array.from(submitted[0].body.inputs, (item) => item.id), [SHARED, SHARED, OTHER]);
  assert.equal(submitted[0].body.characters[0].asset_id, SHARED);
  console.log('PAYLOAD ' + JSON.stringify(submitted[0].body));
})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });
"""
    reuse = subprocess.run(
        ["node", "-e", reuse_script, *(str(WEB / name) for name in ("state.js", "components.js", "wording.js", "create.js"))],
        text=True, capture_output=True, timeout=60,
    )
    assert reuse.returncode == 0, reuse.stdout + reuse.stderr
    assert reuse.stdout.strip().endswith("DONE"), reuse.stdout + reuse.stderr
    reused_body = json.loads(next(line.removeprefix("PAYLOAD ") for line in reuse.stdout.splitlines() if line.startswith("PAYLOAD ")))
    reused_body.update(connector_id=local_submit["connector_id"], engine_id="edit")
    rerun = client.post("/api/jobs", json=reused_body)
    assert rerun.status_code == 202, rerun.text
    assert wait_for_job(client, rerun.json()["job_id"])["state"] == "completed"

