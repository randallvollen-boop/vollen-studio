"""Borrowed pictures stay private, while unavailable history remains readable."""
import io
import json

import pytest
from PIL import Image

from studio_mac.models import AssetKind, RecipeCard
from tests.unit.test_recipe_projects import card, export, archive_of
from tests.unit.test_advisor import cloud, sent, public_dns, _ask, request_pictures, PROMPT, HEAD
from tests.unit.test_agent_server import grok, turn
from tests.unit.test_gallery_asset_resolver import gallery_pick, edit_request

pytestmark = pytest.mark.usefixtures("chat_services_on")


@pytest.mark.parametrize("role", ["character", "source"])
def test_advisor_excludes_private_job_gallery_and_library_bytes(client, gallery_pick, sent, role, picture_bytes, monkeypatch):
    pick, job, _ = gallery_pick
    asset = client.app.state.assets.create_from_bytes(
        kind=AssetKind.CHARACTER, display_name="Synthetic person", content=picture_bytes,
        mime_type="image/png", source_job_id=job.job_id,
    )
    references = [{"n": 1, "role": role, "job_id": job.job_id},
                  {"n": 2, "role": role, "asset_id": pick},
                  {"n": 3, "role": role, "asset_id": asset.asset_id}]
    _ask(client, "pictures", references)
    assert len(request_pictures(sent[-1])) == 3
    client.app.state.jobs.set_private(job.job_id, True)

    def no_picture_bytes(*args, **kwargs):
        pytest.fail("Private picture bytes reached the Advisor image converter")

    monkeypatch.setattr("studio_mac.api.advisor.downscale_jpeg", no_picture_bytes)
    body = {**PROMPT, "level": "pictures",
            "details": {"shape": {"width": 832, "height": 1216}, "engine_id": "edit",
                        "capability": "edit", "references": references}}
    # Since 1bee3107 a Private picture waits for the operator's Send or Skip.
    # With neither chosen, all three are counted, nothing is sent off this Mac
    # and no picture is read.
    asked = client.post("/api/advise", json=body, headers=HEAD)
    assert asked.status_code == 200, asked.text
    assert asked.json()["private_pictures"] == 3
    assert asked.json()["suggestion"] == ""
    assert len(sent) == 1
    # Skip sends the words with no Private picture at all.
    skipped = client.post("/api/advise", json={**body, "skip_private": True}, headers=HEAD)
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["private_pictures"] == 0
    assert len(sent) == 2
    assert request_pictures(sent[-1]) == []


@pytest.mark.parametrize("missing", ["job", "bytes"])
def test_agent_old_gallery_history_does_not_require_available_bytes(client, gallery_pick, grok, local_submit, missing):
    pick, source, artifact = gallery_pick
    history = [{"role": "user", "content": f"Use `{pick}`."},
               {"role": "assistant", "content": "Picture chosen."},
               {"role": "user", "content": "What can I do next?"}]
    assert turn(client, messages=history).status_code == 200
    if missing == "job":
        assert client.delete(f"/api/jobs/{source.job_id}").status_code == 204
    else:
        client.app.state.artifacts.safe_read_path(artifact).unlink()
    answer = turn(client, messages=history)
    assert answer.status_code == 200, answer.text
    assert len(grok) == 2
    unavailable = client.post("/api/jobs", json=edit_request(local_submit, pick, "typed"))
    assert unavailable.status_code == 422, unavailable.text
    if missing == "bytes":
        client.app.state.jobs.set_private(source.job_id, True)
        assert turn(client, messages=history).status_code == 422
        assert len(grok) == 2


def test_project_round_trip_borrows_gallery_character_and_exact_extra(client, gallery_pick):
    pick, job, second = gallery_pick
    app = client.app
    first = app.state.artifacts.list_for_job(job.job_id)[0]
    # Make the two outputs different so exporting the wrong ordinal fails.
    image = io.BytesIO()
    Image.new("RGB", (3, 4), "red").save(image, format="PNG")
    app.state.artifacts.safe_read_path(second).write_bytes(image.getvalue())
    first_pick = f"gallery:{job.job_id}:{first.artifact_id}"
    draft = card(inputs=[
        {"role": "reference_image", "source": "library_asset", "id": first_pick, "slot": "character"},
        {"role": "reference_image", "source": "library_asset", "id": pick, "slot": "extra"},
    ])
    draft["request"].update(capability="edit", engine_id="edit",
                            characters=[{"asset_id": first_pick, "expression": "smiling"}])
    created = export(client, [draft])
    before = app.state.assets.list_all()
    response = client.get(f"/api/recipes/{created['recipe_id']}/export")
    with archive_of(response) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        document = json.loads(archive.read("recipe.json"))
        assert len(manifest["files"]) == 2
        assert all("library_kind" not in item for item in manifest["files"])
        inputs = document["cards"][0]["inputs"]
        assert all(item["source"] == "job_artifact" for item in inputs)
        assert archive.read(inputs[1]["id"]) == image.getvalue()
        assert archive.read(inputs[0]["id"]) != image.getvalue()
    imported = client.post("/api/recipes/import", content=response.content)
    assert imported.status_code == 201, imported.text
    document = imported.json()
    restored = document["cards"][0]
    character = restored["request"]["characters"][0]
    borrowed = app.state.assets.get(character["asset_id"])
    assert character["asset_id"].startswith("gallery:")
    assert character["expression"] == "smiling"
    assert borrowed.source_job_id == restored["inputs"][0]["id"]
    assert app.state.assets.list_all() == before
    request = app.state.recipe_driver._job_request(
        document["recipe_id"], RecipeCard.model_validate(restored), consent=False,
    )
    resolved = app.state.runner._resolve_inputs(request)
    assert len(resolved) == 2
    assert resolved[1][1].read_bytes() == image.getvalue()
    assert resolved[0][1].read_bytes() != image.getvalue()
    again = client.get(f"/api/recipes/{document['recipe_id']}/export")
    with archive_of(again) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert len(manifest["files"]) == 2
        assert all("library_kind" not in item for item in manifest["files"])
