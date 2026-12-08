"""The frames of a title card: what the studio takes, and what it makes.

The frames are drawn in the browser and posted here as one ZIP of PNG
pictures. The pictures are written by hand in these tests: no picture
library is used, so that the studio reads nothing but plain bytes.

The file that rides the job is a real clip: it is made of the pictures
with ffmpeg, and everything that reads clips reads a clip.
"""

from __future__ import annotations

import asyncio
import io
import shutil
import struct
import subprocess
import time
import zipfile
import zlib
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from studio_mac.app import create_app
from studio_mac.connectors.local_ffmpeg import LocalFfmpegConnector
from studio_mac.ffmpeg_tools import probe_video

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def _png(width: int, height: int, colour: tuple[int, int, int] = (18, 28, 38)) -> bytes:
    """A solid PNG picture, written by hand."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
        )

    raw = (b"\x00" + bytes(colour) * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def _zip_of(frames: dict[str, bytes]) -> bytes:
    """The frames of a title card, packed as the browser packs them."""

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in frames.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _body(
    frames: bytes, *, width: str = "1280", height: str = "720", fps: str = "30"
) -> tuple[bytes, str]:
    """The body the browser posts: the frames and three fields."""

    boundary = "studio-mac-title-card"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
        f"{value}\r\n".encode()
        for name, value in (("width", width), ("height", height), ("fps", fps))
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="frames"; '
        'filename="frames.zip"\r\nContent-Type: application/zip\r\n\r\n'.encode()
        + frames
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _post(client: TestClient, frames: bytes, **fields: str):
    body, content_type = _body(frames, **fields)
    return client.post(
        "/api/title-card/frames", content=body, headers={"Content-Type": content_type}
    )


def _mac(settings) -> TestClient:
    """A client for a Mac that has ffmpeg on it."""

    assert FFMPEG is not None
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=str(FFMPEG))
    app = create_app(settings=settings, connectors=[connector])
    return TestClient(app, headers={"X-Studio-Request": "1"})


def _kept_file(client: TestClient, job_id: str) -> bytes:
    """The file that rides a job, as it is served."""

    job = client.get("/api/jobs/" + job_id).json()
    assert job["artifacts"], job
    artifact = job["artifacts"][0]
    assert artifact["mime_type"] == "video/mp4"
    kept = client.get(artifact["url"])
    assert kept.status_code == 200, kept.text
    return kept.content


def _pix_fmt(path: Path) -> str:
    """The pixel format of the picture of a clip."""

    assert FFPROBE is not None
    out = subprocess.check_output(
        [
            FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=pix_fmt",
            "-of",
            "default=nokey=1:noprint_wrappers=1",
            str(path),
        ],
        text=True,
    )
    return out.strip()


def _pictures_left(settings) -> list[Path]:
    """The pictures of a title card that are still on this Mac."""

    return sorted(settings.artifacts_root.rglob("frame_*.png"))


def _folders_left(settings) -> list[Path]:
    """The folders the pictures of a title card were written to."""

    return sorted(
        path for path in settings.artifacts_root.rglob("frames") if path.is_dir()
    )


def test_the_frames_are_refused_when_a_name_is_wrong(client) -> None:
    response = _post(client, _zip_of({"card.png": _png(4, 4)}))

    assert response.status_code == 422, response.text
    assert "named frame_00001.png" in response.json()["message"]


def test_the_frames_are_refused_when_one_is_missing(client) -> None:
    frames = {
        "frame_00001.png": _png(4, 4),
        "frame_00003.png": _png(4, 4),
    }
    response = _post(client, _zip_of(frames))

    assert response.status_code == 422, response.text
    assert "without a gap" in response.json()["message"]


def test_the_frames_are_refused_when_a_picture_is_the_wrong_size(client) -> None:
    response = _post(client, _zip_of({"frame_00001.png": _png(640, 360)}))

    assert response.status_code == 422, response.text
    assert "1280 by 720" in response.json()["message"]


def test_the_frames_are_refused_when_there_are_too_many(client) -> None:
    frames = {
        f"frame_{index:05d}.png": _png(4, 4) for index in range(1, 602)
    }
    response = _post(client, _zip_of(frames))

    assert response.status_code == 422, response.text
    assert "600 frames at most" in response.json()["message"]


def test_the_frames_are_refused_when_a_name_leaves_the_folder(client) -> None:
    response = _post(client, _zip_of({"../frame_00001.png": _png(4, 4)}))

    assert response.status_code == 422, response.text
    assert "may not name a folder" in response.json()["message"]


def test_the_frames_are_refused_when_the_file_is_not_a_zip(client) -> None:
    response = _post(client, b"this is not a ZIP of pictures at all")

    assert response.status_code == 422, response.text
    assert "not a ZIP of pictures" in response.json()["message"]


def test_a_title_card_is_made_at_one_size_and_at_one_rate(client) -> None:
    frames = _zip_of({"frame_00001.png": _png(4, 4)})

    response = _post(client, frames, width="800", height="600")

    assert response.status_code == 422, response.text
    assert "1280 by 720 or 1080 by 1920" in response.json()["message"]

    response = _post(client, frames, fps="24")

    assert response.status_code == 422, response.text
    assert "30 pictures a second" in response.json()["message"]


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_frames_are_kept_as_the_file_of_a_job(client) -> None:
    frames = _zip_of({"frame_00001.png": _png(1280, 720)})

    response = _post(client, frames)

    assert response.status_code == 201, response.text
    kept = response.json()
    assert kept["source"] == "upload"
    assert kept["role"] == "source_video"
    assert kept["frames"] == 1
    assert kept["width"] == 1280
    assert kept["height"] == 720
    assert kept["fps"] == 30


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_kept_file_is_a_real_clip(client, settings, tmp_path) -> None:
    """The file that rides the job is a clip, and not a ZIP of pictures."""

    frames = _zip_of({"frame_00001.png": _png(1280, 720)})

    response = _post(client, frames)

    assert response.status_code == 201, response.text
    holder = response.json()
    kept = _kept_file(client, holder["job_id"])
    assert kept[4:8] == b"ftyp"
    assert kept[:2] != b"PK"
    made = tmp_path / "kept.mp4"
    made.write_bytes(kept)
    facts = asyncio.run(probe_video(made, ffprobe=FFPROBE))

    assert facts is not None
    assert facts.has_video is True
    assert facts.width == 1280
    assert facts.height == 720
    assert facts.frame_count == 1
    assert facts.fps == (30, 1)
    assert facts.has_audio is False


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_kept_file_makes_a_poster(client) -> None:
    """A thumbnail may be taken of the file that rides the job."""

    frames = _zip_of({"frame_00001.png": _png(1280, 720)})

    response = _post(client, frames)

    assert response.status_code == 201, response.text
    holder = response.json()
    job = client.get("/api/jobs/" + holder["job_id"]).json()
    poster = client.get(job["artifacts"][0]["thumbnail_url"])

    assert poster.status_code == 200, poster.text
    assert poster.headers["content-type"].startswith("image/")
    assert len(poster.content) > 0


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_kept_file_is_hidden_from_the_gallery(client) -> None:
    """The file that rides a job is not a clip of the gallery."""

    frames = _zip_of({"frame_00001.png": _png(1280, 720)})

    response = _post(client, frames)

    assert response.status_code == 201, response.text
    holder = response.json()
    gallery = client.get("/api/jobs?media_type=video").json()["items"]

    assert holder["job_id"] not in {item["job_id"] for item in gallery}


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_pictures_are_taken_away_when_the_card_is_made(client, settings) -> None:
    frames = _zip_of(
        {f"frame_{index:05d}.png": _png(1280, 720) for index in range(1, 4)}
    )

    response = _post(client, frames)

    assert response.status_code == 201, response.text
    assert _pictures_left(settings) == []
    assert _folders_left(settings) == []


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_pictures_are_taken_away_when_ffmpeg_fails(
    client, settings, tmp_path, monkeypatch
) -> None:
    broken = tmp_path / "broken-ffmpeg"
    broken.write_text("#!/bin/sh\nexit 1\n")
    broken.chmod(0o755)
    monkeypatch.setenv("STUDIO_MAC_FFMPEG", str(broken))
    frames = _zip_of({"frame_00001.png": _png(1280, 720)})

    response = _post(client, frames)

    assert response.status_code == 422, response.text
    assert "could not be made" in response.json()["message"]
    assert _pictures_left(settings) == []
    assert _folders_left(settings) == []


def test_the_frames_are_refused_when_this_mac_has_no_ffmpeg(
    client, tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("STUDIO_MAC_FFMPEG", str(tmp_path / "there-is-no-ffmpeg"))
    frames = _zip_of({"frame_00001.png": _png(1280, 720)})

    response = _post(client, frames)

    assert response.status_code == 503, response.text
    assert "ffmpeg" in response.json()["message"]


def test_the_connector_knows_nothing_of_zips() -> None:
    """The frames are a ZIP only until this Mac has made a clip of them."""

    from studio_mac.connectors import local_ffmpeg

    assert not hasattr(local_ffmpeg, "zipfile")
    assert not hasattr(local_ffmpeg, "unpack_title_card")
    assert not hasattr(local_ffmpeg, "title_card_frames")


def _make_the_clip(client: TestClient, holder: dict) -> tuple[dict, bytes]:
    """Make the clip of a title card, and wait for it."""

    payload = {
        "tool_id": "title-card",
        "connector_id": "local_ffmpeg",
        "capability": "title_card",
        "engine_id": "ffmpeg",
        "inputs": [
            {
                "role": holder["role"],
                "source": holder["source"],
                "id": holder["job_id"],
                "ordinal": 0,
            }
        ],
    }
    started = client.post("/api/jobs", json=payload)

    assert started.status_code in (200, 201, 202), started.text
    job_id = started.json()["job_id"]
    deadline = time.monotonic() + 30
    job: dict = {}
    while time.monotonic() < deadline:
        job = client.get("/api/jobs/" + job_id).json()
        if job["state"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(0.05)

    assert job["state"] == "completed", job
    assert job["media_type"] == "video"
    artifact = job["artifacts"][0]
    assert artifact["mime_type"] == "video/mp4"
    clip = client.get(artifact["url"])
    assert clip.status_code == 200
    return job, clip.content


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_the_frames_of_a_title_card_become_a_clip(settings, tmp_path) -> None:
    frames = _zip_of(
        {f"frame_{index:05d}.png": _png(1280, 720) for index in range(1, 11)}
    )

    with _mac(settings) as client:
        kept = _post(client, frames)
        assert kept.status_code == 201, kept.text
        holder = kept.json()
        job, clip = _make_the_clip(client, holder)
        assert clip[4:8] == b"ftyp"
        gallery = client.get("/api/jobs?media_type=video").json()["items"]
        assert job["job_id"] in {item["job_id"] for item in gallery}

    made = tmp_path / "title-card.mp4"
    made.write_bytes(clip)
    facts = asyncio.run(probe_video(made, ffprobe=shutil.which("ffprobe")))

    assert facts is not None
    assert facts.width == 1280
    assert facts.height == 720
    assert facts.frame_count == 10
    assert facts.fps == (30, 1)
    assert facts.has_audio is False
    assert _pix_fmt(made) == "yuv420p"


@pytest.mark.skipif(FFMPEG is None, reason="this Mac has no ffmpeg")
def test_a_title_card_is_made_at_the_shape_that_was_asked_for(
    settings, tmp_path
) -> None:
    frames = _zip_of(
        {f"frame_{index:05d}.png": _png(1080, 1920) for index in range(1, 4)}
    )

    with _mac(settings) as client:
        kept = _post(client, frames, width="1080", height="1920")
        assert kept.status_code == 201, kept.text
        holder = kept.json()
        _job, clip = _make_the_clip(client, holder)

    made = tmp_path / "portrait-title-card.mp4"
    made.write_bytes(clip)
    facts = asyncio.run(probe_video(made, ffprobe=shutil.which("ffprobe")))

    assert facts is not None
    assert facts.width == 1080
    assert facts.height == 1920
    assert facts.frame_count == 3
    assert facts.fps == (30, 1)
    assert facts.has_audio is False
    assert _pix_fmt(made) == "yuv420p"


def test_the_capabilities_of_this_mac_show_the_title_card(settings) -> None:
    with _mac(settings) as client:
        bootstrap = client.get("/api/bootstrap").json()

    listed = next(
        item for item in bootstrap["connectors"] if item["id"] == "local_ffmpeg"
    )

    assert "title_card" in {one["id"] for one in listed["capabilities"]}
