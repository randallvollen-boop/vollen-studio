"""Browser results use the existing import boundary and keep their source."""
from __future__ import annotations

import inspect

import pytest

from studio_mac.api import jobs


# Header-only fixture: these tests exercise import sniffing, not MP4 playback.
MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isommp42"
HEADERS = {
    "Content-Type": "video/mp4", "X-Studio-Tool": "browser-upscale-clip",
    "X-Agent-Origin": "claude",
}


@pytest.fixture(scope="module")
def clip_bytes():
    from test_videos import tiny_mp4

    return tiny_mp4()



@pytest.mark.parametrize("mode, label, network", [
    ("balanced", "Balanced", "gan-s"), ("best", "Best", "gan-m"),
])
def test_clip_import_keeps_parent_and_recipe(client, mode, label, network):
    parent = client.post("/api/jobs/import", content=MP4, headers=HEADERS)
    assert parent.status_code == 201, parent.text
    parent_id = parent.json()["job_id"]
    response = client.post("/api/jobs/import", content=MP4, headers={
        **HEADERS, "X-Studio-Parent-Job": parent_id, "X-Studio-Upscale-Mode": mode,
    })
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["state"] == "completed"
    assert job["media_type"] == "video"
    assert job["parent_job_id"] == parent_id
    assert job["capability"] == "upscale"
    assert job["artifacts"][0]["mime_type"] == "video/mp4"
    artifact_id = job["artifacts"][0]["artifact_id"]
    assert client.get(f"/api/jobs/{job['job_id']}/artifacts/{artifact_id}").content == MP4
    recipe = client.get(f"/api/jobs/{job['job_id']}/recipe").json()
    assert recipe["prompt"] == f"Upscaled on this Mac · {label} (WebSR {network}) 2x"
    assert recipe["engine_id"] == mode
    assert recipe["inputs"][0]["id"] == parent_id
    assert recipe["inputs"][0]["source"] == "job_artifact"
    assert recipe["inputs"][0]["media"] == "video"
    assert client.get(recipe["inputs"][0]["url"]).content == MP4


def test_picture_import_stays_compatible_and_defaults_to_balanced(client, picture_bytes):
    response = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "browser-upscale",
    })
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["media_type"] == "image"
    recipe = client.get(f"/api/jobs/{job['job_id']}/recipe").json()
    assert recipe["prompt"] == "Upscaled on this Mac · Balanced (WebSR gan-s) 2x"
    ordinary = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "gallery-upload",
    })
    assert ordinary.status_code == 201
    assert client.get(f"/api/jobs/{ordinary.json()['job_id']}/recipe").json()["prompt"] is None


@pytest.mark.parametrize("headers, body, status", [
    (HEADERS, b"not an mp4", 415),
    (HEADERS, b"\xff\xff\xff\xffftyp" + b"x" * 20, 415),
    (HEADERS, b"", 400),
    ({**HEADERS, "X-Studio-Tool": "gallery-upload"}, MP4, 415),
    ({**HEADERS, "X-Studio-Tool": "crop"}, MP4, 415),
    ({**HEADERS, "X-Studio-Upscale-Mode": "unknown"}, MP4, 400),
    ({**HEADERS, "X-Studio-Parent-Job": "missing"}, MP4, 404),
    ({**HEADERS, "X-Studio-Source-Video": "missing"}, MP4, 404),
])
def test_invalid_clip_import_creates_nothing(client, headers, body, status):
    before = client.app.state.db.execute("SELECT count(*) FROM jobs").fetchone()[0]
    response = client.post("/api/jobs/import", content=body, headers=headers)
    assert response.status_code == status, response.text
    assert client.app.state.db.execute("SELECT count(*) FROM jobs").fetchone()[0] == before


def test_clip_import_size_limit_is_enforced_before_storage(client, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_VIDEO_BYTES", len(MP4) - 1)
    response = client.post("/api/jobs/import", content=MP4, headers=HEADERS)
    assert response.status_code == 413
    assert client.app.state.db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0


def test_library_clip_import_keeps_the_source_link(client):
    from test_videos import upload_clip

    source = upload_clip(client)
    response = client.post("/api/jobs/import", content=MP4, headers={
        **HEADERS, "X-Studio-Source-Video": source["video_id"],
    })
    assert response.status_code == 201, response.text
    job = response.json()
    # A library clip has no job id. Keep its real reference, not a made-up parent.
    assert job["parent_job_id"] is None
    recipe = client.get(f"/api/jobs/{job['job_id']}/recipe").json()
    assert recipe["inputs"][0]["source"] == "video_library"
    assert recipe["inputs"][0]["id"] == source["video_id"]


def test_clip_import_measures_artifact_before_response_and_picker(client, clip_bytes):
    response = client.post("/api/jobs/import", content=clip_bytes, headers=HEADERS)
    assert response.status_code == 201, response.text
    job = response.json()
    artifact = job["artifacts"][0]
    assert artifact["duration_ms"] == 2000
    assert (artifact["width"], artifact["height"]) == (64, 48)
    assert artifact["byte_size"] == len(clip_bytes)
    stored = client.app.state.artifacts.get(job["job_id"], artifact["artifact_id"])
    assert (stored.duration_ms, stored.width, stored.height) == (2000, 64, 48)
    listed = client.get("/api/jobs?media_type=video").json()["items"]
    assert listed[0]["artifacts"][0] == artifact
    # A public clip still uses the ordinary Videos action.
    saved = client.post(f"/api/jobs/{job['job_id']}/save-to-videos", json={"name": "Upscaled clip"})
    assert saved.status_code == 201, saved.text
    assert saved.json()["duration_ms"] == 2000


def test_private_root_can_be_unhidden_without_private_ancestors(client, picture_bytes):
    response = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "browser-upscale", "X-Agent-Origin": "claude",
    })
    job_id = response.json()["job_id"]
    assert client.patch(f"/api/jobs/{job_id}", json={"private": True}).status_code == 200
    unhide = client.patch(f"/api/jobs/{job_id}", json={"private": False})
    assert unhide.status_code == 200, unhide.text
    assert unhide.json()["private"] is False
    assert client.patch("/api/jobs/missing", json={"private": False}).status_code == 404


@pytest.mark.parametrize("link", ["input", "reference", "chain"])
def test_unhide_checks_linked_ancestors_not_only_parent(client, picture_bytes, link):
    from dataclasses import replace

    response = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "gallery-upload", "X-Agent-Origin": "claude",
    })
    root_id = response.json()["job_id"]
    client.app.state.jobs.set_private(root_id, True)
    root = client.app.state.jobs.get(root_id)
    request = {"inputs": [{"source": "job_artifact", "id": root_id}]} if link == "input" else {}
    if link == "reference":
        request = {"references": [{"job_id": root_id}]}
    child = replace(
        root, job_id="linked-child", parent_job_id=None, request=request,
        result={"chain_root_job_id": root_id} if link == "chain" else None,
    )
    client.app.state.jobs.create(child)
    # Before the operator acts, the linked Private ancestor keeps it out
    # of every automatic path.
    assert client.post("/api/jobs/linked-child/save-to-assets", json={
        "kind": "character", "name": "x"}).status_code == 409
    # The operator's own untick is allowed and stands.
    answer = client.patch("/api/jobs/linked-child", json={"private": False})
    assert answer.status_code == 200, answer.text
    assert client.app.state.jobs.get(child.job_id).hidden_private is False


def test_large_picture_import_keeps_private_parent(client, picture_bytes):
    headers = {"Content-Type": "image/png", "X-Studio-Tool": "crop", "X-Agent-Origin": "claude"}
    parent = client.post("/api/jobs/import", content=picture_bytes, headers=headers).json()
    parent_id = parent["job_id"]
    client.patch(f"/api/jobs/{parent_id}", json={"private": True})
    body = picture_bytes + bytes(30 * 1024 * 1024)
    response = client.post("/api/jobs/import", content=body, headers={
        **headers, "X-Studio-Parent-Job": parent_id,
    })
    assert response.status_code == 201, response.text
    assert response.json()["parent_job_id"] == parent_id
    assert response.json()["private"] is True
    assert response.json()["artifacts"][0]["byte_size"] == len(body)


def test_import_extensions_are_keyword_only():
    parameters = inspect.signature(jobs.import_picture_bytes).parameters
    assert parameters["upscale_mode"].kind == inspect.Parameter.KEYWORD_ONLY
    assert parameters["source_video_id"].kind == inspect.Parameter.KEYWORD_ONLY
    assert parameters["source_artifact_id"].kind == inspect.Parameter.KEYWORD_ONLY


@pytest.mark.parametrize("media", ["picture", "clip"])
def test_private_imports_inherit_ancestry_and_stay_out_of_agent_and_library(client, picture_bytes, clip_bytes, media):
    headers = HEADERS if media == "clip" else {
        "Content-Type": "image/png", "X-Studio-Tool": "browser-upscale",
    }
    body = clip_bytes if media == "clip" else picture_bytes
    videos_before = client.get("/api/videos").json()
    library_before = client.get("/api/agent/library").json()
    files_before = set(client.app.state.settings.videos_root.rglob("*"))
    root = client.post("/api/jobs/import", content=body, headers=headers).json()
    root_id = root["job_id"]
    assert client.patch(f"/api/jobs/{root_id}", json={"private": True}).status_code == 200
    parent_id = root_id
    for _ in range(2):
        response = client.post("/api/jobs/import", content=body, headers={
            **headers, "X-Studio-Parent-Job": parent_id,
        })
        assert response.status_code == 201, response.text
        child = response.json()
        assert child["private"] is True
        child_id = child["job_id"]
        assert client.app.state.jobs.get(child_id).hidden_private is True
        assert child_id not in {item["job_id"] for item in client.get("/api/agent/jobs").json()["items"]}
        assert client.get(f"/api/agent/jobs/{child_id}").status_code == 404
        # An old derivative may lack its inherited flag; promotion must still
        # check ancestors before copying, and the next import inherits it again.
        client.app.state.jobs.set_private(child_id, False)
        if media == "clip":
            assert client.post(f"/api/jobs/{child_id}/save-to-videos", json={
                "name": "Private derivative",
            }).status_code == 409
        else:
            assert client.post(f"/api/jobs/{child_id}/save-to-assets", json={
                "kind": "character", "name": "Private derivative",
            }).status_code == 409
        assert client.get("/api/videos").json() == videos_before
        assert client.get("/api/agent/library").json() == library_before
        assert set(client.app.state.settings.videos_root.rglob("*")) == files_before
        parent_id = child_id


def test_a_browser_import_honors_the_private_carries_setting(client, picture_bytes):
    """With the rule turned off, a browser result carries no mark.

    The lineage is kept either way: the parent is still the parent.
    """

    headers = {"Content-Type": "image/png", "X-Studio-Tool": "browser-upscale"}
    parent = client.post("/api/jobs/import", content=picture_bytes, headers=headers).json()
    parent_id = parent["job_id"]
    assert client.patch(f"/api/jobs/{parent_id}", json={"private": True}).status_code == 200
    answer = client.patch("/api/preferences", json={"private_carries_to_edits": False})
    assert answer.status_code == 200, answer.text

    child = client.post("/api/jobs/import", content=picture_bytes, headers={
        **headers, "X-Studio-Parent-Job": parent_id,
    })

    assert child.status_code == 201, child.text
    body = child.json()
    assert body["private"] is False
    assert body["parent_job_id"] == parent_id
    assert client.app.state.jobs.get(body["job_id"]).hidden_private is False


def test_a_browser_clip_import_honors_the_private_carries_setting(client):
    """A clip made in the browser follows the same rule."""

    parent = client.post("/api/jobs/import", content=MP4, headers=HEADERS).json()
    parent_id = parent["job_id"]
    assert client.patch(f"/api/jobs/{parent_id}", json={"private": True}).status_code == 200
    answer = client.patch("/api/preferences", json={"private_carries_to_edits": False})
    assert answer.status_code == 200, answer.text

    child = client.post("/api/jobs/import", content=MP4, headers={
        **HEADERS, "X-Studio-Parent-Job": parent_id,
    })

    assert child.status_code == 201, child.text
    body = child.json()
    assert body["private"] is False
    assert body["parent_job_id"] == parent_id


def test_a_browser_import_carries_the_mark_with_the_rule_on(client, picture_bytes):
    """The shipped rule: a result of a Private picture is Private."""

    headers = {"Content-Type": "image/png", "X-Studio-Tool": "browser-upscale"}
    parent = client.post("/api/jobs/import", content=picture_bytes, headers=headers).json()
    parent_id = parent["job_id"]
    assert client.patch(f"/api/jobs/{parent_id}", json={"private": True}).status_code == 200

    child = client.post("/api/jobs/import", content=picture_bytes, headers={
        **headers, "X-Studio-Parent-Job": parent_id,
    })

    assert child.status_code == 201, child.text
    body = child.json()
    assert body["private"] is True
    assert body["parent_job_id"] == parent_id


def test_direct_import_rejects_missing_parent_before_writing(client, picture_bytes):
    from studio_mac.errors import StudioMacError

    root = client.app.state.settings.artifacts_root
    before = set(root.iterdir()) if root.exists() else set()
    with pytest.raises(StudioMacError) as error:
        jobs.import_picture_bytes(client.app, picture_bytes, "image/png", "crop", parent_job_id="missing")
    assert error.value.status == 404
    assert (set(root.iterdir()) if root.exists() else set()) == before


def test_clip_import_keeps_selected_artifact_and_validates_ownership(client, picture_bytes, tmp_path):
    from studio_mac.models import MediaType

    parent = client.post("/api/jobs/import", content=MP4, headers=HEADERS).json()
    parent_id = parent["job_id"]
    selected_bytes = MP4 + b"second artifact"
    path = tmp_path / "second.mp4"
    path.write_bytes(selected_bytes)
    selected = client.app.state.artifacts.create_owned_from_temp(
        job_id=parent_id, temp_path=path, mime_type="video/mp4", media_type=MediaType.VIDEO,
        max_bytes=1024, ordinal=1,
    )
    response = client.post("/api/jobs/import", content=MP4, headers={
        **HEADERS, "X-Studio-Parent-Job": parent_id,
        "X-Studio-Source-Artifact": selected.artifact_id,
    })
    assert response.status_code == 201, response.text
    recipe = client.get(f"/api/jobs/{response.json()['job_id']}/recipe").json()
    source = recipe["inputs"][0]
    assert source["artifact_id"] == selected.artifact_id
    assert client.get(source["url"]).content == selected_bytes
    picture = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "gallery-upload",
    }).json()
    picture_id = picture["artifacts"][0]["artifact_id"]
    before = client.app.state.db.execute("SELECT count(*) FROM jobs").fetchone()[0]
    for parent_job_id, artifact_id in [
        (parent_id, "missing"), (parent_id, picture_id),
        (picture["job_id"], picture_id), (None, selected.artifact_id),
    ]:
        headers = {**HEADERS, "X-Studio-Source-Artifact": artifact_id}
        if parent_job_id:
            headers["X-Studio-Parent-Job"] = parent_job_id
        answer = client.post("/api/jobs/import", content=MP4, headers=headers)
        assert answer.status_code == 400, answer.text
    assert client.app.state.db.execute("SELECT count(*) FROM jobs").fetchone()[0] == before


def test_the_operator_may_make_a_derived_picture_public(client, picture_bytes):
    """Private stops automation, never the operator: unticking Private on a
    picture made from a Private one is allowed, and it can then be saved to
    a library. Ticking it again makes it Private again."""

    root = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "gallery-upload", "X-Agent-Origin": "claude",
    }).json()["job_id"]
    assert client.patch(f"/api/jobs/{root}", json={"private": True}).status_code == 200
    child = client.post("/api/jobs/import", content=picture_bytes, headers={
        "Content-Type": "image/png", "X-Studio-Tool": "gallery-upload", "X-Agent-Origin": "claude",
        "X-Studio-Parent-Job": root,
    }).json()
    assert child["private"] is True
    unhide = client.patch(f"/api/jobs/{child['job_id']}", json={"private": False})
    assert unhide.status_code == 200, unhide.text
    assert unhide.json()["private"] is False
    saved = client.post(f"/api/jobs/{child['job_id']}/save-to-assets", json={
        "kind": "character", "name": "Made public by hand",
    })
    assert saved.status_code in (200, 201), saved.text
    again = client.patch(f"/api/jobs/{child['job_id']}", json={"private": True})
    assert again.json()["private"] is True
    assert "operator_public" not in (client.app.state.jobs.get(child["job_id"]).result or {})
