"""Export, purge and picture import (temporary data root, no network)."""
from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient
from PIL import Image

from studio_mac import prompt_import
from studio_mac.models import AssetKind


def _png(size=(300, 300)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buffer, "PNG")
    return buffer.getvalue()


def _upload(client: TestClient, kind: str, name: str) -> None:
    response = client.post(f"/api/assets?kind={kind}&name={name}", content=_png(),
                           headers={"Content-Type": "image/png"})
    assert response.status_code == 201, response.text


def test_export_holds_the_libraries_and_the_prompts(client: TestClient) -> None:
    _upload(client, "pose", "standing")
    client.post("/api/presets", json={"name": "Fox", "prompt": "A red fox in snow, morning light."})
    response = client.get("/api/export.zip")
    assert response.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert any(n.startswith("libraries/pose/standing") for n in names)
    assert "prompts.json" in names


def test_a_location_picture_is_kept_in_its_own_library(client: TestClient) -> None:
    _upload(client, "location", "beach")
    items = client.get("/api/assets?kind=location").json()["items"]
    assert [item["display_name"] for item in items] == ["beach"]
    assert items[0]["kind"] == "location"
    response = client.get("/api/export.zip")
    assert response.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert any(n.startswith("libraries/location/beach") for n in names)


def test_an_unknown_library_is_refused(client: TestClient) -> None:
    response = client.post("/api/assets?kind=scene&name=x", content=_png(),
                           headers={"Content-Type": "image/png"})
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_request"


def test_purge_needs_the_word_and_clears_libraries_only_when_asked(client: TestClient) -> None:
    _upload(client, "outfit", "coat")
    assert client.post("/api/purge", json={"confirm": "yes"}).status_code == 400
    body = client.post("/api/purge", json={"confirm": "DELETE"}).json()
    assert body["library_deleted"] == 0
    assert len(client.get("/api/assets?kind=outfit").json()["items"]) == 1
    body = client.post("/api/purge", json={"confirm": "DELETE", "include_libraries": True}).json()
    assert body["library_deleted"] == 1
    assert client.get("/api/assets?kind=outfit").json()["items"] == []


def test_picture_import_saves_good_pictures_and_reports_bad_ones(client: TestClient, monkeypatch) -> None:
    async def fake_fetch(url, **kwargs):
        if "small" in url:
            raise prompt_import._refuse("That picture is too small (10×10).")
        return _png(), "image/png"

    monkeypatch.setattr(prompt_import, "fetch_image", fake_fetch)
    response = client.post("/api/assets/import", json={"kind": "pose", "items": [
        {"url": "https://example.com/big.png", "name": "Big"},
        {"url": "https://example.com/small.png", "name": "Small"}]})
    assert response.status_code == 200
    assert response.json()["saved"] == 1 and "too small" in response.json()["failed"][0]
    assert [a["display_name"] for a in client.get("/api/assets?kind=pose").json()["items"]] == ["Big"]


def test_picture_import_preview_refuses_this_mac(client: TestClient) -> None:
    response = client.post("/api/assets/import/preview", json={"url": "http://127.0.0.1:8188/"})
    assert response.status_code == 400 and response.json()["code"] == "import_refused"


def test_import_thumbnails_are_fetched_by_the_mac(client: TestClient, monkeypatch) -> None:
    seen = []

    async def fake_fetch(url, **kwargs):
        seen.append(url)
        return b"\x89PNG fake", "image/png"

    monkeypatch.setattr(prompt_import, "fetch_image", fake_fetch)
    response = client.get("/api/assets/import/thumb", params={"url": "https://example.com/a.png"})
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert seen == ["https://example.com/a.png"]


def test_a_library_picture_has_a_tiny_thumbnail(client: TestClient) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 800), (200, 30, 30)).save(buffer, format="PNG")
    record = client.app.state.assets.create_from_bytes(
        kind=AssetKind("character"), display_name="Mara", content=buffer.getvalue(),
        mime_type="image/png")
    response = client.get(f"/api/assets/{record.asset_id}/thumbnail")
    assert response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(response.content)) as small:
        assert max(small.size) <= 192
    assert client.get("/api/assets/" + "0" * 32 + "/thumbnail").status_code == 404


def test_purge_clears_expression_and_word_pose_links(client: TestClient) -> None:
    conn = client.app.state.db
    kinds = client.app.state.covers.kinds
    for kind in ("expression", "word_pose"):
        item = kinds[kind].items()[0].item_id
        assert kinds[kind].store.set(item, job_id="gone", artifact_id="gone")
    assert conn.execute("SELECT count(*) FROM cover_links").fetchone()[0] == 2
    assert client.post("/api/purge", json={"confirm": "DELETE"}).status_code == 200
    assert conn.execute("SELECT count(*) FROM cover_links").fetchone()[0] == 0
