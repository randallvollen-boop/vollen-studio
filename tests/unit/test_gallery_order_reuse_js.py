"""Create reuse retains ordered pictures and semantic character occurrences."""
import json
import subprocess

import pytest

from studio_mac.models import AssetKind
from tests.unit.test_cards import wait_for_job
from tests.unit.test_gallery_asset_resolver import gallery_pick
from tests.unit.test_gallery_descriptor_reuse_js import HARNESS, WEB


def browser_submission(*, recipe=None, libraries=(), pick_id="gallery:aaa:img_0", actions=""):
    setup = """
const libraryGet = api.get;
const libraries = LIBRARIES;
api.get = (path) => {
  if (!path.startsWith('/api/assets')) return libraryGet(path);
  const kind = (path.match(/[?&]kind=([^&]+)/) || [])[1];
  return Promise.resolve({items: libraries.filter(item => !kind || item.kind === kind)});
};
HANDOFF
""".replace("LIBRARIES", json.dumps(list(libraries))).replace(
        "HANDOFF", "window.StudioMac.state.setHandoff(" + json.dumps({"intent": "recipe", "recipe": recipe}) + ");" if recipe else "",
    )
    harness = HARNESS.replace("'gallery:aaa:img_0'", json.dumps(pick_id)).replace(
        "const screen = window.StudioMac.screens", setup + "const screen = window.StudioMac.screens",
    )
    script = harness + "\n(async () => {\nawait settle();\n" + actions + """
window.StudioMac.ui.pollJob = async () => null;
await pick('create-generate');
const submitted = calls.post.filter(call => call.path === '/api/jobs');
assert.equal(submitted.length, 1);
console.log('BODY ' + JSON.stringify(submitted[0].body));
})().then(() => console.log('DONE')).catch(error => { console.error(error); process.exit(1); });
"""
    result = subprocess.run(["node", "-e", script, *(str(WEB / name) for name in (
        "state.js", "components.js", "wording.js", "create.js",
    ))], capture_output=True, text=True, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().endswith("DONE"), result.stdout + result.stderr
    return json.loads(next(line.removeprefix("BODY ") for line in result.stdout.splitlines() if line.startswith("BODY ")))


def submit_and_recipe(client, local_submit, body):
    payload = dict(body, connector_id=local_submit["connector_id"], engine_id="edit")
    response = client.post("/api/jobs", json=payload)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert wait_for_job(client, job_id)["state"] == "completed"
    recipe = client.get(f"/api/jobs/{job_id}/recipe")
    assert recipe.status_code == 200, recipe.text
    # The browser fixture names its synthetic service and engine differently.
    return dict(recipe.json(), connector_id="local", engine_id="turbo")


def test_create_gallery_pose_then_library_outfit_keeps_order_after_real_recipe(
    client, gallery_pick, local_submit, picture_bytes,
):
    pick_id, _, _ = gallery_pick
    asset = client.app.state.assets.create_from_bytes(
        kind=AssetKind.OUTFIT, display_name="Coat", content=picture_bytes, mime_type="image/png",
    )
    outfit = {"asset_id": asset.asset_id, "kind": "outfit", "display_name": "Coat"}
    body = browser_submission(pick_id=pick_id, libraries=[outfit], actions="""
await pick('create-pose-choose');
window.StudioMac.ui.pickAsset = async () => libraries[0];
await pick('create-outfit-choose');
""")
    assert [item["id"] for item in body["inputs"]] == [pick_id, asset.asset_id]
    recipe = submit_and_recipe(client, local_submit, body)
    reused = browser_submission(recipe=recipe, libraries=[outfit])
    assert [item["id"] for item in reused["inputs"]] == [pick_id, asset.asset_id]
    assert reused["prompt"] == body["prompt"]
    submit_and_recipe(client, local_submit, reused)


def test_two_characters_sharing_a_picture_keep_distinct_expressions(client, gallery_pick, local_submit):
    pick_id, _, _ = gallery_pick
    characters = [{"asset_id": pick_id, "expression": "smiling"},
                  {"asset_id": pick_id, "expression": "frowning"}]
    body = dict(local_submit, capability="edit", engine_id="edit", characters=characters,
                inputs=[{"role": "reference_image", "source": "library_asset", "id": pick_id}] * 2)
    recipe = submit_and_recipe(client, local_submit, body)
    reused = browser_submission(recipe=recipe)
    assert [item["id"] for item in reused["inputs"]] == [pick_id, pick_id]
    assert [(item["asset_id"], item["expression"]) for item in reused["characters"]] == [
        (pick_id, "smiling"), (pick_id, "frowning"),
    ]
    submit_and_recipe(client, local_submit, reused)


@pytest.mark.parametrize("job_first", [False, True])
def test_mixed_job_and_borrowed_references_reuse_exact_artifacts(client, gallery_pick, local_submit, job_first):
    pick_id, job, second = gallery_pick
    first = client.app.state.artifacts.list_for_job(job.job_id)[0]
    inputs = [{"role": "reference_image", "source": "library_asset", "id": pick_id},
              {"role": "reference_image", "source": "job_artifact", "id": job.job_id,
               "artifact_id": first.artifact_id}]
    if job_first:
        inputs.reverse()
    recipe = submit_and_recipe(client, local_submit, dict(local_submit, capability="edit", inputs=inputs))
    reused = browser_submission(recipe=recipe)
    assert [(item["source"], item["id"], item.get("artifact_id")) for item in reused["inputs"]] == [
        (item["source"], item["id"], item.get("artifact_id")) for item in inputs
    ]
    submit_and_recipe(client, local_submit, reused)


def test_later_character_is_not_lifted_ahead_of_an_earlier_reference():
    first, second = "gallery:aaa:img_0", "gallery:aaa:img_1"
    recipe = {"capability": "edit", "prompt": "Keep the order.",
              "references": [{"kind": "asset", "id": first}, {"kind": "asset", "id": second}],
              "characters": [{"asset_id": "gallery:bbb:missing"}, {"asset_id": second, "expression": "smiling"}]}
    reused = browser_submission(recipe=recipe)
    assert [item["id"] for item in reused["inputs"]] == [first, second]
    assert reused["characters"] == []
