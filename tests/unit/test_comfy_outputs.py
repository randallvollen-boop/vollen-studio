"""The ComfyUI folder in the gallery: the pictures ComfyUI wrote.

The folder is read, never written. The pictures of this studio are left
out, and so are the links and the files that are not pictures. One
picture may be brought into the gallery, and it comes in by the same
path as an upload from the phone.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.config import Settings

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}


def encode_id(relative: str) -> str:
    """The id of a picture under the output folder."""

    raw = base64.urlsafe_b64encode(relative.encode("utf-8")).decode("ascii")
    return raw.rstrip("=")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """The settings of a Mac whose ComfyUI folders are temporary ones."""

    output = tmp_path / "comfy-output"
    return Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_PORT": "8190",
            "STUDIO_MAC_COMFY_OUTPUT_ROOT": str(output),
            "STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT": str(output / "studio-mac"),
        }
    )


def write_picture(path: Path, body: bytes, mtime: float | None = None) -> Path:
    """A picture in the output folder, with a time of its own."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


@pytest.fixture
def remote_client(tmp_path: Path) -> Iterator[TestClient]:
    """A client of a Mac whose picture service is on another machine.

    The folder of that machine is not here: there is nothing of it to
    browse, and nothing of it may be taken away.
    """

    output = tmp_path / "comfy-output"
    settings = Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_PORT": "8190",
            "STUDIO_MAC_COMFY_URL": "http://10.0.1.5:8188",
            "STUDIO_MAC_COMFY_OUTPUT_ROOT": str(output),
            "STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT": str(output / "studio-mac"),
        }
    )
    app = create_app(settings=settings, connectors=[])
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


def test_the_newest_picture_comes_first(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    output = settings.comfy_output_root
    write_picture(output / "old.png", picture_bytes, mtime=1_000_000)
    write_picture(output / "new.png", picture_bytes, mtime=2_000_000)
    answer = client.get("/api/comfy-outputs").json()
    assert [item["name"] for item in answer["items"]] == ["new.png", "old.png"]


def test_the_pictures_of_this_studio_are_left_out(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    output = settings.comfy_output_root
    write_picture(output / "theirs.png", picture_bytes)
    write_picture(output / "studio-mac" / "ours.png", picture_bytes)
    answer = client.get("/api/comfy-outputs").json()
    assert [item["name"] for item in answer["items"]] == ["theirs.png"]
    assert answer["total"] == 1


def test_a_link_is_never_followed(
    client: TestClient, settings: Settings, picture_bytes: bytes, tmp_path: Path
) -> None:
    output = settings.comfy_output_root
    write_picture(output / "real.png", picture_bytes)
    outside = tmp_path / "outside.png"
    outside.write_bytes(picture_bytes)
    (output / "link.png").symlink_to(outside)
    (output / "linked-folder").symlink_to(tmp_path, target_is_directory=True)
    answer = client.get("/api/comfy-outputs").json()
    assert [item["name"] for item in answer["items"]] == ["real.png"]


def test_a_file_that_is_not_a_picture_is_left_out(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    output = settings.comfy_output_root
    write_picture(output / "notes.txt", b"not a picture")
    write_picture(output / "picture.png", picture_bytes)
    answer = client.get("/api/comfy-outputs").json()
    assert [item["name"] for item in answer["items"]] == ["picture.png"]


def test_a_hidden_picture_is_left_out(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    output = settings.comfy_output_root
    write_picture(output / ".hidden.png", picture_bytes)
    write_picture(output / ".hidden-folder" / "picture.png", picture_bytes)
    write_picture(output / "picture.png", picture_bytes)
    answer = client.get("/api/comfy-outputs").json()
    assert [item["name"] for item in answer["items"]] == ["picture.png"]


def test_a_page_says_how_many_pictures_there_are(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    output = settings.comfy_output_root
    for index in range(5):
        write_picture(
            output / f"picture-{index}.png", picture_bytes, mtime=1_000_000 + index
        )
    answer = client.get("/api/comfy-outputs", params={"page": 1, "limit": 2}).json()
    assert answer["total"] == 5
    assert answer["pages"] == 3
    assert answer["page"] == 1
    assert [item["name"] for item in answer["items"]] == ["picture-4.png", "picture-3.png"]

    second = client.get("/api/comfy-outputs", params={"page": 2, "limit": 2}).json()
    assert second["page"] == 2
    assert [item["name"] for item in second["items"]] == ["picture-2.png", "picture-1.png"]

    last = client.get("/api/comfy-outputs", params={"page": 3, "limit": 2}).json()
    assert [item["name"] for item in last["items"]] == ["picture-0.png"]
    assert last["total"] == 5


def test_a_page_beyond_the_end_is_empty_and_says_the_total(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    write_picture(settings.comfy_output_root / "picture.png", picture_bytes)
    answer = client.get("/api/comfy-outputs", params={"page": 9, "limit": 2}).json()
    assert answer["items"] == []
    assert answer["total"] == 1


def test_the_limit_is_still_clamped(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    output = settings.comfy_output_root
    for index in range(3):
        write_picture(output / f"picture-{index}.png", picture_bytes)
    answer = client.get("/api/comfy-outputs", params={"limit": 500}).json()
    assert len(answer["items"]) == 3


def test_a_folder_that_is_not_there_is_an_empty_answer(
    client: TestClient, settings: Settings
) -> None:
    assert not settings.comfy_output_root.exists()
    answer = client.get("/api/comfy-outputs").json()
    assert answer["total"] == 0
    assert answer["items"] == []
    assert answer["pages"] == 1


def test_the_picture_says_what_it_is(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    output = settings.comfy_output_root
    write_picture(output / "folder" / "theirs.png", picture_bytes)
    item = client.get("/api/comfy-outputs").json()["items"][0]
    assert item["name"] == "theirs.png"
    assert item["folder"] == "folder"
    assert item["size_bytes"] == len(picture_bytes)
    assert item["modified"]
    assert encode_id("folder/theirs.png") == item["id"]


def test_the_picture_itself_is_served(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    write_picture(settings.comfy_output_root / "theirs.png", picture_bytes)
    response = client.get(f"/api/comfy-outputs/{encode_id('theirs.png')}/file")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == picture_bytes


def test_the_file_route_refuses_a_path_out_of_the_folder(
    client: TestClient, settings: Settings, picture_bytes: bytes, tmp_path: Path
) -> None:
    (tmp_path / "secret.png").write_bytes(picture_bytes)
    response = client.get(f"/api/comfy-outputs/{encode_id('../secret.png')}/file")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_the_file_route_refuses_a_picture_of_this_studio(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    write_picture(settings.comfy_owned_output_root / "ours.png", picture_bytes)
    response = client.get(f"/api/comfy-outputs/{encode_id('studio-mac/ours.png')}/file")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_the_file_route_refuses_a_link(
    client: TestClient, settings: Settings, picture_bytes: bytes, tmp_path: Path
) -> None:
    output = settings.comfy_output_root
    write_picture(output / "real.png", picture_bytes)
    outside = tmp_path / "outside.png"
    outside.write_bytes(picture_bytes)
    (output / "link.png").symlink_to(outside)
    response = client.get(f"/api/comfy-outputs/{encode_id('link.png')}/file")
    assert response.status_code == 404


def test_the_file_route_refuses_a_junction(client: TestClient, settings: Settings, picture_bytes: bytes, monkeypatch) -> None:
    target = write_picture(settings.comfy_output_root / "junction" / "outside.png", picture_bytes)
    original = getattr(Path, "is_junction", None)
    monkeypatch.setattr(Path, "is_junction", lambda self: self.name == "junction", raising=False)
    response = client.get(f"/api/comfy-outputs/{encode_id('junction/outside.png')}/file")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_the_file_route_refuses_a_file_that_is_not_a_picture(
    client: TestClient, settings: Settings
) -> None:
    write_picture(settings.comfy_output_root / "notes.txt", b"not a picture")
    response = client.get(f"/api/comfy-outputs/{encode_id('notes.txt')}/file")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_a_thumbnail_is_served(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    write_picture(settings.comfy_output_root / "theirs.png", picture_bytes)
    response = client.get(f"/api/comfy-outputs/{encode_id('theirs.png')}/thumbnail")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content[:2] == b"\xff\xd8"


def test_a_thumbnail_is_made_once_and_kept(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    write_picture(settings.comfy_output_root / "theirs.png", picture_bytes)
    first = client.get(f"/api/comfy-outputs/{encode_id('theirs.png')}/thumbnail")
    second = client.get(f"/api/comfy-outputs/{encode_id('theirs.png')}/thumbnail")
    assert first.status_code == 200
    assert second.content == first.content
    cached = list((settings.runtime_root / "thumbnails" / "comfy").glob("*.jpg"))
    assert len(cached) == 1


def test_the_import_makes_a_picture_of_the_gallery(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    write_picture(settings.comfy_output_root / "theirs.png", picture_bytes)
    response = client.post(
        f"/api/comfy-outputs/{encode_id('theirs.png')}/import", headers=HEAD
    )
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["state"] == "completed"
    assert job["artifacts"]

    gallery = client.get("/api/jobs", params={"view": "pictures", "limit": 10}).json()
    assert any(item["job_id"] == job["job_id"] for item in gallery["items"])


def test_the_import_leaves_the_folder_of_comfyui_alone(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    source = write_picture(settings.comfy_output_root / "theirs.png", picture_bytes)
    before = source.read_bytes()
    response = client.post(
        f"/api/comfy-outputs/{encode_id('theirs.png')}/import", headers=HEAD
    )
    assert response.status_code == 201, response.text
    assert source.read_bytes() == before
    assert sorted(path.name for path in settings.comfy_output_root.iterdir()) == [
        "theirs.png"
    ]


def test_the_import_needs_the_mark_of_the_page(
    client: TestClient, settings: Settings, picture_bytes: bytes
) -> None:
    write_picture(settings.comfy_output_root / "theirs.png", picture_bytes)
    bare = TestClient(client.app)
    response = bare.post(f"/api/comfy-outputs/{encode_id('theirs.png')}/import")
    assert response.status_code == 403
    assert response.json()["code"] == "invalid_request"


def test_the_import_refuses_a_link(
    client: TestClient, settings: Settings, picture_bytes: bytes, tmp_path: Path
) -> None:
    output = settings.comfy_output_root
    write_picture(output / "real.png", picture_bytes)
    outside = tmp_path / "outside.png"
    outside.write_bytes(picture_bytes)
    (output / "link.png").symlink_to(outside)
    response = client.post(
        f"/api/comfy-outputs/{encode_id('link.png')}/import", headers=HEAD
    )
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


# --------------------------------------------------------------------------
# a picture service on another machine
# --------------------------------------------------------------------------


def test_the_folder_of_another_machine_is_not_browsed(
    remote_client: TestClient, tmp_path: Path, picture_bytes: bytes
) -> None:
    """The pictures of that machine are not in a folder of this Mac."""

    write_picture(tmp_path / "comfy-output" / "theirs.png", picture_bytes)
    answer = remote_client.get("/api/comfy-outputs").json()
    assert answer["items"] == []
    assert answer["total"] == 0


def test_the_picture_of_another_machine_may_not_be_fetched(
    remote_client: TestClient, tmp_path: Path, picture_bytes: bytes
) -> None:
    write_picture(tmp_path / "comfy-output" / "theirs.png", picture_bytes)
    response = remote_client.get(f"/api/comfy-outputs/{encode_id('theirs.png')}/file")
    assert response.status_code == 409
    assert response.json()["code"] == "comfyui_output_unavailable"


def test_the_thumbnail_of_another_machine_may_not_be_made(
    remote_client: TestClient, tmp_path: Path, picture_bytes: bytes
) -> None:
    write_picture(tmp_path / "comfy-output" / "theirs.png", picture_bytes)
    response = remote_client.get(
        f"/api/comfy-outputs/{encode_id('theirs.png')}/thumbnail"
    )
    assert response.status_code == 409
    assert response.json()["code"] == "comfyui_output_unavailable"


def test_the_picture_of_another_machine_may_not_be_imported(
    remote_client: TestClient, tmp_path: Path, picture_bytes: bytes
) -> None:
    write_picture(tmp_path / "comfy-output" / "theirs.png", picture_bytes)
    response = remote_client.post(
        f"/api/comfy-outputs/{encode_id('theirs.png')}/import", headers=HEAD
    )
    assert response.status_code == 409
    assert response.json()["code"] == "comfyui_output_unavailable"
