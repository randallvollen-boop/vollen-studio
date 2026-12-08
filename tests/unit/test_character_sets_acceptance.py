"""Independent behavior checks for ordered character pictures, using temporary data."""

from __future__ import annotations

import io

from PIL import Image


def picture(color: str) -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(stream, "PNG")
    return stream.getvalue()


def create(client, name="Person", kind="character", color="red"):
    response = client.post(
        "/api/assets", params={"kind": kind, "name": name},
        content=picture(color), headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def append(client, root, color):
    response = client.post(
        f"/api/assets/{root}/references", content=picture(color),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def colors(client, asset):
    result = []
    for item in asset["reference_images"]:
        response = client.get(item["content_url"])
        assert response.status_code == 200, response.text
        with Image.open(io.BytesIO(response.content)) as image:
            result.append(image.getpixel((0, 0)))
    return result


def test_existing_character_survives_migration(settings):
    from conftest import migrate_to
    from studio_mac import db
    from studio_mac.models import AssetKind
    from studio_mac.repositories import AssetsRepository

    connection = db.connect(settings)
    try:
        migrate_to(connection, 20)
        connection.execute(
            "INSERT INTO assets (asset_id, kind, display_name, relative_path, mime_type, "
            "byte_size, sha256, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("legacy", "character", "Existing person", "old.png", "image/png", 80,
             "old-hash", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        db.migrate(connection)
        db.migrate(connection)
        repository = AssetsRepository(connection, assets_root=settings.assets_root)
        saved = repository.get("legacy")
        assert saved.relative_path == "old.png"
        assert saved.sha256 == "old-hash"
        assert not saved.appearance_note
        assert not saved.character_parent_id
        assert len(repository.list(kind=AssetKind.CHARACTER)) == 1
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        connection.close()


def test_character_front_reordering_keeps_identity_note_and_picture_order(client):
    asset = create(client)
    root = asset["asset_id"]
    assert asset["appearance_note"] == ""
    assert [item["asset_id"] for item in asset["reference_images"]] == [root]
    append(client, root, "green")
    asset = append(client, root, "blue")
    ids = [item["asset_id"] for item in asset["reference_images"]]
    old_thumbnail = client.get(asset["reference_images"][0]["thumbnail_url"])
    assert old_thumbnail.status_code == 200
    assert "max-age" in old_thumbnail.headers["cache-control"]
    response = client.patch(f"/api/assets/{root}", json={
        "appearance_note": "  Dark hair and green eyes.  ",
        "reference_asset_ids": [ids[2], ids[0], ids[1]],
    })
    assert response.status_code == 200, response.text
    asset = response.json()
    assert asset["asset_id"] == root
    assert asset["appearance_note"] == "Dark hair and green eyes."
    assert asset["reference_images"][0]["asset_id"] == root
    assert colors(client, asset) == [(0, 0, 255), (255, 0, 0), (0, 128, 0)]
    current_thumbnail = client.get(f"/api/assets/{root}/thumbnail")
    assert current_thumbnail.status_code == 200
    assert "no-cache" in current_thumbnail.headers["cache-control"]
    assert current_thumbnail.content != old_thumbnail.content
    with Image.open(io.BytesIO(current_thumbnail.content)) as thumb:
        red, green, blue = thumb.convert("RGB").getpixel((0, 0))
        assert blue > 240 and red < 15 and green < 15
    response = client.patch(f"/api/assets/{root}", json={"display_name": "New name"})
    assert response.status_code == 200, response.text
    assert response.json()["appearance_note"] == asset["appearance_note"]
    listed = client.get("/api/assets?kind=character").json()["items"]
    assert len(listed) == 1
    assert listed[0]["display_name"] == "New name"
    assert colors(client, listed[0]) == colors(client, asset)


def test_front_removal_promotes_picture_and_last_picture_stays(client):
    root = create(client)["asset_id"]
    append(client, root, "blue")
    response = client.delete(f"/api/assets/{root}/references/{root}")
    assert response.status_code == 200, response.text
    assert colors(client, response.json()) == [(0, 0, 255)]
    assert response.json()["reference_images"][0]["asset_id"] == root
    response = client.delete(f"/api/assets/{root}/references/{root}")
    assert response.status_code == 400, response.text
    assert colors(client, client.get("/api/assets?kind=character").json()["items"][0]) == [(0, 0, 255)]


def test_invalid_order_does_not_partially_save_character(client):
    root = create(client)["asset_id"]
    asset = append(client, root, "blue")
    other = create(client, "Other")["asset_id"]
    ids = [item["asset_id"] for item in asset["reference_images"]]
    for invalid in ([root, root], [root, other], [root], ids + [other]):
        response = client.patch(f"/api/assets/{root}", json={
            "display_name": "Must not save", "appearance_note": "Must not save",
            "reference_asset_ids": invalid,
        })
        assert response.status_code in (400, 422), response.text
        current = next(item for item in client.get("/api/assets?kind=character").json()["items"]
                       if item["asset_id"] == root)
        assert current["display_name"] == "Person"
        assert current["appearance_note"] == ""
        assert colors(client, current) == [(255, 0, 0), (0, 0, 255)]


def test_character_patch_nulls_are_validation_errors(client):
    root = create(client)["asset_id"]
    for field in ("display_name", "appearance_note", "reference_asset_ids"):
        response = client.patch(f"/api/assets/{root}", json={field: None})
        assert response.status_code == 422, response.text


def test_character_exports_all_views_and_deletion_removes_all_files(client):
    from studio_mac.api.media import _export_plan

    root = create(client)["asset_id"]
    append(client, root, "green")
    asset = append(client, root, "blue")
    repository = client.app.state.assets
    ids = [item["asset_id"] for item in asset["reference_images"]]
    paths = [repository.resolve_read_path(repository.get(item)) for item in ids]
    entries, counts, _ = _export_plan(client.app)
    assert counts["library"] == 3
    assert all(path in [entry[0] for entry in entries] for path in paths)
    assert client.delete(f"/api/assets/{root}").status_code == 204
    assert all(not path.exists() for path in paths)
    assert all(repository.get(item) is None for item in ids)


def test_add_picture_checks_media_and_character_kind(client):
    root = create(client)["asset_id"]
    pose = create(client, "Pose", "pose")["asset_id"]
    response = client.post(f"/api/assets/{root}/references", content=b"not a picture",
                           headers={"Content-Type": "image/png"})
    assert response.status_code == 415, response.text
    for asset_id in (pose, "missing"):
        response = client.post(f"/api/assets/{asset_id}/references", content=picture("blue"),
                               headers={"Content-Type": "image/png"})
        assert response.status_code in (400, 404), response.text
    assert len(client.get("/api/assets?kind=character").json()["items"][0]["reference_images"]) == 1
