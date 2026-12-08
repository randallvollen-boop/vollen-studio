"""Project archives use only temporary media and databases."""

import io
import json
import zipfile

import pytest

from studio_mac.api.jobs import import_input_bytes, import_picture_bytes
from studio_mac.models import AssetKind, RecipeCard


def picture(app, picture_bytes):
    return import_picture_bytes(app, picture_bytes, "image/png", "gallery-upload")


def card(card_id="picture", **extra):
    return dict(card_id=card_id, type="picture", title="Picture",
                request={"connector_id": "local_comfy", "capability": "t2i", "engine_id": "turbo", "prompt": "A garden"},
                **extra)


def export(client, cards):
    created = client.post("/api/recipes", json={"name": "My film", "cards": cards}).json()
    return created


def archive_of(response):
    assert response.status_code == 200, response.text
    return zipfile.ZipFile(io.BytesIO(response.content))


def kept(app, recipe_id, card_id, job):
    app.state.recipes.record_card_take(recipe_id, card_id, {
        "take_id": job.job_id, "job_id": job.job_id,
        "output": {"job_id": job.job_id}, "completed_at": job.completed_at.isoformat(),
    }, pause=False)


def test_project_keeps_chosen_take_and_round_trips_library_inputs(client, picture_bytes):
    app = client.app
    asset = app.state.assets.create_from_bytes(kind=AssetKind.CHARACTER, display_name="Person",
                                               content=picture_bytes, mime_type="image/png")
    first = picture(app, picture_bytes)
    second = picture(app, picture_bytes)
    cards = [card(inputs=[{"role": "reference_image", "source": "library_asset", "id": asset.asset_id}]),
             card("next", inputs=[{"role": "reference_image", "from_card": "picture"}])]
    cards[0]["request"]["characters"] = [{"asset_id": asset.asset_id, "expression": "smiling"}]
    created = export(client, cards)
    recipe_id = created["recipe_id"]
    kept(app, recipe_id, "picture", first)
    kept(app, recipe_id, "picture", second)
    app.state.recipes.select_card_take(recipe_id, "picture", first.job_id)
    response = client.get(f"/api/recipes/{recipe_id}/export")
    with archive_of(response) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        document = json.loads(archive.read("recipe.json"))
        assert manifest["name"] == "My film"
        assert [item["card_id"] for item in manifest["cards"]] == ["picture", "next"]
        assert len(manifest["files"]) == 2
        assert manifest["cards"][0]["prompt"] == "A garden"
        assert manifest["cards"][0]["engine"] == "turbo"
        assert manifest["cards"][1]["inputs"][0]["file"] == manifest["cards"][0]["result"]
        assert archive.read(manifest["cards"][0]["result"]) == picture_bytes
        assert "takes" not in document["cards"][0]
        assert first.job_id not in archive.read("recipe.json").decode()
        assert second.job_id not in archive.read("manifest.json").decode()
    imported = client.post("/api/recipes/import", content=response.content,
                           headers={"Content-Type": "application/zip"})
    assert imported.status_code == 201, imported.text
    doc = imported.json()
    assert doc["recipe_id"] != recipe_id
    assert doc["cards"][0]["status"] == "done"
    assert len(doc["cards"][0]["takes"]) == 1
    new_asset_id = doc["cards"][0]["inputs"][0]["id"]
    assert new_asset_id != asset.asset_id
    assert app.state.assets.get(new_asset_id).display_name == "Person 2"
    assert doc["cards"][0]["request"]["characters"][0]["asset_id"] == new_asset_id
    assert doc["cards"][1]["inputs"][0]["from_card"] == "picture"
    resolved = app.state.recipe_driver._job_request(doc["recipe_id"], RecipeCard.model_validate(doc["cards"][1]), consent=False)
    assert resolved.inputs[0].id == doc["cards"][0]["output"]["job_id"]
    artifact = app.state.artifacts.list_for_job(resolved.inputs[0].id)[0]
    assert app.state.artifacts.resolve_read_path(artifact).read_bytes() == picture_bytes
    assert not list((app.state.settings.data_root / "runtime").glob("recipe-*"))


@pytest.mark.parametrize("borrowed_first", [False, True])
@pytest.mark.parametrize("ingredient_role", ["input", "character"])
def test_project_skips_private_jobs_assets_and_private_film_ingredients(
    client, picture_bytes, monkeypatch, borrowed_first, ingredient_role,
):
    app = client.app
    secret = picture(app, picture_bytes)
    ingredient = picture(app, picture_bytes)
    asset = app.state.assets.create_from_bytes(kind=AssetKind.CHARACTER, display_name="Hidden",
                                               content=picture_bytes, mime_type="image/png", source_job_id=secret.job_id)
    app.state.jobs.set_private(secret.job_id, True)
    artifact = app.state.artifacts.list_for_job(ingredient.job_id)[0]
    borrowed = f"gallery:{ingredient.job_id}:{artifact.artifact_id}"
    job_input = {"role": "reference_image", "source": "job_artifact", "id": ingredient.job_id}
    asset_input = {"role": "reference_image", "source": "library_asset", "id": borrowed}
    first, reused = (asset_input, job_input) if borrowed_first else (job_input, asset_input)
    cards = [card(inputs=[first] if ingredient_role == "input" else []),
             card("other", inputs=[{"role": "reference_image", "source": "library_asset", "id": asset.asset_id}]),
             card("reused", inputs=[reused])]
    if ingredient_role == "character":
        cards[0]["request"]["characters"] = [{"asset_id": borrowed}]
    cards[2]["request"]["characters"] = [{"asset_id": borrowed}]
    created = export(client, cards)
    kept(app, created["recipe_id"], "picture", app.state.jobs.get(secret.job_id))
    app.state.recipes.record_card_take(created["recipe_id"], "reused", {
        "take_id": ingredient.job_id, "job_id": ingredient.job_id,
        "output": {"asset_id": borrowed} if borrowed_first else {"job_id": ingredient.job_id},
        "completed_at": ingredient.completed_at.isoformat(),
    }, pause=False)
    # Privacy is checked before resolving file paths, not after reading bytes.
    monkeypatch.setattr(app.state.artifacts, "safe_read_path", lambda record: pytest.fail("Private media read"))
    monkeypatch.setattr(app.state.assets, "safe_read_path", lambda record: pytest.fail("Private asset read"))
    response = client.get(f"/api/recipes/{created['recipe_id']}/export")
    with archive_of(response) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["files"] == []
        assert len(manifest["skipped"]) == 6
        assert {row["reason"] for row in manifest["skipped"]} == {"Private"}
        assert set(archive.namelist()) == {"recipe.json", "manifest.json"}
        assert secret.job_id not in archive.read("recipe.json").decode()
    imported = client.post("/api/recipes/import", content=response.content)
    assert imported.status_code == 201, imported.text
    assert all(row["output"] is None for row in imported.json()["cards"])


def test_project_import_remaps_sound_upload_and_exact_artifact(client):
    app = client.app
    sound = import_input_bytes(app, b"RIFF" + b"\0" * 40, "audio/wav")
    artifacts = app.state.artifacts
    temp = app.state.settings.data_root / "second.wav"
    temp.write_bytes(b"second sound")
    from studio_mac.models import MediaType
    second = artifacts.create_owned_from_temp(job_id=sound.job_id, temp_path=temp,
                                               mime_type="audio/wav", media_type=MediaType.AUDIO, ordinal=1)
    # The archive code handles any typed source even in an unfinished draft.
    created = export(client, [card(inputs=[{"role": "audio", "source": "upload", "id": sound.job_id,
                                          "artifact_id": second.artifact_id}])])
    response = client.get(f"/api/recipes/{created['recipe_id']}/export")
    with archive_of(response) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert archive.read(manifest["cards"][0]["inputs"][0]["file"]) == b"second sound"
    imported = client.post("/api/recipes/import", content=response.content)
    assert imported.status_code == 201, imported.text
    item = imported.json()["cards"][0]["inputs"][0]
    assert item["id"] != sound.job_id
    assert item["artifact_id"] is None
    artifact = artifacts.list_for_job(item["id"])[0]
    assert artifacts.resolve_read_path(artifact).read_bytes() == b"second sound"


def project_zip(document, manifest, files=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("recipe.json", json.dumps(document))
        archive.writestr("manifest.json", json.dumps(manifest))
        for name, data in (files or {}).items():
            archive.writestr(name, data)
    return stream.getvalue()


def test_project_import_rejects_bad_archive_missing_file_and_needs_page_header(client):
    assert client.post("/api/recipes/import", content=b"not a zip").status_code == 422
    doc = {"name": "Broken", "cards": [card(inputs=[{"role": "reference_image", "source": "upload", "id": "media/missing.png"}])]}
    manifest = {"format": "studio-recipe-project", "version": 1,
                "files": [], "cards": [{"card_id": "picture", "result": None}]}
    body = project_zip(doc, manifest)
    count = len(client.app.state.recipes.list())
    assert client.post("/api/recipes/import", content=body).status_code == 422
    assert len(client.app.state.recipes.list()) == count
    assert client.post("/api/recipes/import", content=body, headers={"X-Studio-Request": ""}).status_code == 403
    assert client.get("/api/recipes/missing/export").status_code == 404
    routes = [(route.path, method) for route in client.app.routes for method in getattr(route, "methods", [])]
    assert routes.count(("/api/recipes/import", "POST")) == 1
    assert routes.count(("/api/recipes/{recipe_id}/export", "GET")) == 1


def test_project_import_never_extracts_archive_paths_and_cleans_partial_import(client, picture_bytes):
    app = client.app
    path = "media/../../escaped.png"
    doc = {"name": "Paths", "cards": [card(inputs=[{"role": "reference_image", "source": "upload", "id": path}])]}
    manifest = {"format": "studio-recipe-project", "version": 1,
                "files": [{"file": path, "media_type": "image", "mime_type": "image/png"}],
                "cards": [{"card_id": "picture", "result": None}]}
    body = project_zip(doc, manifest, {path: picture_bytes})
    response = client.post("/api/recipes/import", content=body)
    assert response.status_code == 422, response.text
    assert not (app.state.settings.data_root / "escaped.png").exists()
    assert not (app.state.settings.data_root / "runtime" / "escaped.png").exists()
    path = "media/good.png"
    manifest["files"][0]["file"] = path
    doc["cards"][0]["inputs"][0]["id"] = path
    manifest["files"].append({"file": "media/bad.png", "media_type": "image", "mime_type": "image/png"})
    doc["cards"][0]["inputs"].append({"role": "reference_image", "source": "upload", "id": "media/bad.png"})
    before = app.state.db.execute("SELECT count(*) FROM jobs").fetchone()[0]
    broken = project_zip(doc, manifest, {path: picture_bytes, "media/bad.png": b"not a picture"})
    assert client.post("/api/recipes/import", content=broken).status_code == 415
    assert app.state.db.execute("SELECT count(*) FROM jobs").fetchone()[0] == before
    assert not list((app.state.settings.data_root / "runtime").glob("recipe-*"))


@pytest.mark.parametrize("change", ["version", "rows", "extra", "duplicate", "oversized"])
def test_project_import_rejects_malformed_documents_without_creating_media(client, monkeypatch, change):
    import studio_mac.recipe_projects as projects

    doc = {"name": "Empty", "cards": [card()]}
    manifest = {"format": "studio-recipe-project", "version": 1,
                "files": [], "cards": [{"card_id": "picture", "result": None}]}
    files = {}
    if change == "version":
        manifest["version"] = 999
    elif change == "rows":
        manifest["cards"] = [None]
    elif change == "extra":
        files["unlisted.bin"] = b"not used"
    elif change == "oversized":
        monkeypatch.setattr(projects, "MAX_DOCUMENT_BYTES", 10)
    body = project_zip(doc, manifest, files)
    if change == "duplicate":
        stream = io.BytesIO(body)
        with pytest.warns(UserWarning), zipfile.ZipFile(stream, "a") as archive:
            archive.writestr("recipe.json", json.dumps(doc))
        body = stream.getvalue()
    before = len(client.app.state.recipes.list())
    response = client.post("/api/recipes/import", content=body)
    assert response.status_code == 422, response.text
    assert len(client.app.state.recipes.list()) == before


def test_failed_project_import_clears_covers_of_the_jobs_it_deletes(client, picture_bytes):
    app = client.app
    cleared, preset_cleared = [], []
    real = app.state.covers.clear_for_job
    app.state.covers.clear_for_job = lambda job_id: (cleared.append(job_id), real(job_id))[1]
    app.state.presets.clear_cover_for_job = lambda job_id: preset_cleared.append(job_id) or 0
    good, bad = "media/good.png", "media/bad.png"
    doc = {"name": "Paths", "cards": [card(inputs=[
        {"role": "reference_image", "source": "upload", "id": good},
        {"role": "reference_image", "source": "upload", "id": bad}])]}
    manifest = {"format": "studio-recipe-project", "version": 1,
                "files": [{"file": good, "media_type": "image", "mime_type": "image/png"},
                          {"file": bad, "media_type": "image", "mime_type": "image/png"}],
                "cards": [{"card_id": "picture", "result": None}]}
    body = project_zip(doc, manifest, {good: picture_bytes, bad: b"not a picture"})
    assert client.post("/api/recipes/import", content=body).status_code == 415
    assert cleared and set(cleared) <= set(preset_cleared)
