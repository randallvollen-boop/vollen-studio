"""The reference videos: the migration, the clips, the range request,
the import from a web page and the export.

Nothing here reaches the network. A real clip is made with ffmpeg when
this Mac has one; without it the tests that need a clip are skipped.
"""

from __future__ import annotations

import asyncio
import io
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio_mac import db as db_module
from studio_mac import ffmpeg_tools
from studio_mac import prompt_import
from studio_mac.ffmpeg_tools import Probe


def _has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


async def test_video_probe_and_poster_use_shared_discovery_and_argv_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Video metadata and posters honor the shared configured ffmpeg path."""

    discovered: list[str | None] = []
    tool_calls: list[list[str]] = []
    ffmpeg_calls: list[list[str]] = []

    monkeypatch.setattr(ffmpeg_tools, "ffmpeg_binary", lambda: "/custom/ffmpeg")

    def fake_ffprobe(binary: str | None = None) -> str:
        discovered.append(binary)
        return "/custom/ffprobe"

    async def fake_run_tool(
        arguments: list[str], *, timeout_s: float
    ) -> tuple[int, bytes]:
        tool_calls.append(list(arguments))
        return (
            0,
            b'{"format":{"duration":"2.5"},"streams":['
            b'{"codec_type":"video","width":640,"height":360}]}',
        )

    async def fake_run_ffmpeg(
        arguments: list[str], *, timeout_s: float, process_started=None
    ) -> int:
        ffmpeg_calls.append(list(arguments))
        Path(arguments[-1]).write_bytes(b"poster")
        return 0

    monkeypatch.setattr(ffmpeg_tools, "ffprobe_binary", fake_ffprobe)
    monkeypatch.setattr(ffmpeg_tools, "run_tool", fake_run_tool)
    monkeypatch.setattr(ffmpeg_tools, "run_ffmpeg", fake_run_ffmpeg)

    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clip")
    probe = await ffmpeg_tools.probe_video(source)
    poster = tmp_path / "poster.jpg"
    made = await ffmpeg_tools.make_poster(source, poster, 2_500)

    assert discovered == ["/custom/ffmpeg"]
    assert probe == ffmpeg_tools.Probe(
        duration_ms=2_500,
        width=640,
        height=360,
        has_video=True,
        has_audio=False,
    )
    assert tool_calls[0][0] == "/custom/ffprobe"
    assert ffmpeg_calls[0][0] == "/custom/ffmpeg"
    assert made is True


def tiny_mp4(seconds: int = 2) -> bytes:
    """A small real clip, made by ffmpeg."""

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "clip.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"testsrc=duration={seconds}:size=64x48:rate=10",
                "-pix_fmt",
                "yuv420p",
                str(path),
            ],
            check=True,
            capture_output=True,
        )
        return path.read_bytes()


def upload_clip(client: TestClient, name: str = "Walk cycle") -> dict:
    """Put a real clip in the library and answer with the public view."""

    response = client.post(
        "/api/videos",
        params={"name": name},
        content=tiny_mp4(),
        headers={"Content-Type": "video/mp4"},
    )
    assert response.status_code == 201, response.text
    return response.json()


# --------------------------------------------------------------------------
# the migration
# --------------------------------------------------------------------------


def test_the_migration_creates_the_reference_videos_table(settings) -> None:
    conn = db_module.connect(settings)
    try:
        db_module.migrate(conn)
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "reference_videos" in names
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(reference_videos)")
        }
        assert {
            "video_id",
            "display_name",
            "relative_path",
            "poster_path",
            "mime_type",
            "byte_size",
            "sha256",
            "duration_ms",
            "width",
            "height",
            "source_url",
            "created_at",
            "updated_at",
        } <= columns
    finally:
        conn.close()


def test_the_assets_table_is_left_alone(settings) -> None:
    conn = db_module.connect(settings)
    try:
        db_module.migrate(conn)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(assets)")}
        assert "video_id" not in columns
        assert "duration_ms" not in columns
        assert "asset_id" in columns
    finally:
        conn.close()


def test_an_older_database_gains_the_videos(settings) -> None:
    conn = db_module.connect(settings)
    try:
        for statement in db_module.MIGRATIONS[0][2]:
            conn.execute(statement)
        conn.execute(
            "INSERT INTO migrations (version, name, applied_at) VALUES (1, ?, ?)",
            ("initial_schema", "2026-01-01T00:00:00+00:00"),
        )
        db_module.migrate(conn)
        versions = [
            row[0]
            for row in conn.execute("SELECT version FROM migrations ORDER BY version")
        ]
        assert versions == list(range(1, db_module.SCHEMA_VERSION + 1))
    finally:
        conn.close()


# --------------------------------------------------------------------------
# the clips
# --------------------------------------------------------------------------


def test_a_new_library_is_empty(client: TestClient) -> None:
    body = client.get("/api/videos").json()
    assert body == {"items": []}


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_a_clip_is_kept_with_its_length_and_its_poster(client: TestClient) -> None:
    video = upload_clip(client)
    assert video["display_name"] == "Walk cycle"
    assert video["mime_type"] == "video/mp4"
    assert video["duration_ms"] is not None
    assert 1500 <= video["duration_ms"] <= 2500
    assert video["width"] == 64 and video["height"] == 48
    assert video["has_poster"] is True
    assert video["content_url"] == f"/api/videos/{video['video_id']}/content"
    assert video["poster_url"] == f"/api/videos/{video['video_id']}/poster"

    items = client.get("/api/videos").json()["items"]
    assert len(items) == 1
    assert items[0]["video_id"] == video["video_id"]

    poster = client.get(f"/api/videos/{video['video_id']}/poster")
    assert poster.status_code == 200
    assert poster.headers["content-type"].startswith("image/jpeg")


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_the_newest_clip_comes_first(client: TestClient) -> None:
    upload_clip(client, "First")
    upload_clip(client, "Second")
    names = [item["display_name"] for item in client.get("/api/videos").json()["items"]]
    assert len(names) == 2
    assert names[0] == "Second"


def test_bytes_that_are_not_a_video_are_refused(client: TestClient) -> None:
    response = client.post(
        "/api/videos?name=Not a clip",
        content=b"this is not a video at all",
        headers={"Content-Type": "video/mp4"},
    )
    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_media_type"
    assert client.get("/api/videos").json()["items"] == []


def test_a_type_this_mac_does_not_read_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/videos?name=Text",
        content=b"hello",
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 415


def test_a_name_is_needed(client: TestClient) -> None:
    response = client.post(
        "/api/videos", content=b"\x00\x00\x00\x18ftypisom", headers={"Content-Type": "video/mp4"}
    )
    assert response.status_code in (400, 422)


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_a_range_request_answers_with_the_bytes_asked_for(client: TestClient) -> None:
    video = upload_clip(client)
    response = client.get(
        f"/api/videos/{video['video_id']}/content", headers={"Range": "bytes=0-99"}
    )
    assert response.status_code == 206
    assert response.headers["content-range"].startswith("bytes 0-99/")
    assert response.headers["content-length"] == "100"
    assert len(response.content) == 100


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_the_whole_clip_is_served_without_a_range(client: TestClient) -> None:
    video = upload_clip(client)
    response = client.get(f"/api/videos/{video['video_id']}/content")
    assert response.status_code == 200
    assert response.headers["accept-ranges"] == "bytes"
    assert len(response.content) == video["byte_size"]


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_a_clip_can_be_renamed(client: TestClient) -> None:
    video = upload_clip(client)
    response = client.patch(
        f"/api/videos/{video['video_id']}", json={"display_name": "Turn"}
    )
    assert response.status_code == 200
    assert response.json()["display_name"] == "Turn"
    assert client.get("/api/videos").json()["items"][0]["display_name"] == "Turn"


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_deleting_a_clip_takes_its_files_away(client: TestClient) -> None:
    video = upload_clip(client)
    root = client.app.state.settings.videos_root
    before = [path.name for path in root.iterdir()]
    assert any(name.endswith(".mp4") for name in before)

    response = client.delete(f"/api/videos/{video['video_id']}")
    assert response.status_code == 204
    assert client.get("/api/videos").json()["items"] == []
    assert list(root.iterdir()) == []


def test_an_unknown_id_is_not_found(client: TestClient) -> None:
    assert client.get("/api/videos/not-an-id/content").status_code == 404
    assert client.get("/api/videos/" + "0" * 32 + "/content").status_code == 404
    assert client.delete("/api/videos/" + "0" * 32).status_code == 404


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_library_trim_makes_new_video_and_keeps_original(client: TestClient) -> None:
    original = upload_clip(client, "Long move")
    response = client.post(
        f"/api/videos/{original['video_id']}/trim",
        json={"start_s": 0.25, "end_s": 1.25},
    )
    assert response.status_code == 201, response.text
    trimmed = response.json()
    assert trimmed["video_id"] != original["video_id"]
    assert trimmed["display_name"] == "Long move (trimmed)"
    assert 700 <= trimmed["duration_ms"] <= 1300
    items = client.get("/api/videos").json()["items"]
    assert {item["video_id"] for item in items} == {
        original["video_id"], trimmed["video_id"]
    }


def _fake_library_clip(client: TestClient, monkeypatch) -> dict:
    async def probe(_path, **_kwargs):
        return Probe(duration_ms=2000, width=64, height=48, has_video=True)

    async def poster(_source, _target, _duration_ms):
        return False

    monkeypatch.setattr("studio_mac.videos.probe_video", probe)
    monkeypatch.setattr("studio_mac.videos.make_poster", poster)
    response = client.post(
        "/api/videos?name=Fixture",
        content=b"\x00\x00\x00\x18ftypisom" + b"0" * 32,
        headers={"Content-Type": "video/mp4"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_library_trim_validates_range(client: TestClient, monkeypatch) -> None:
    video = _fake_library_clip(client, monkeypatch)
    monkeypatch.setattr("studio_mac.api.videos.ffmpeg_binary", lambda: "/usr/bin/ffmpeg")
    backwards = client.post(
        f"/api/videos/{video['video_id']}/trim",
        json={"start_s": 1.5, "end_s": 1.0},
    )
    assert backwards.status_code == 422
    assert backwards.json()["message"] == "End must be after Start."
    too_long = client.post(
        f"/api/videos/{video['video_id']}/trim",
        json={"start_s": 0, "end_s": 3},
    )
    assert too_long.status_code == 422
    assert too_long.json()["message"] == "End must be inside this clip."


def test_library_trim_plainly_requires_ffmpeg(client: TestClient, monkeypatch) -> None:
    video = _fake_library_clip(client, monkeypatch)
    monkeypatch.setattr("studio_mac.api.videos.ffmpeg_binary", lambda: None)
    response = client.post(
        f"/api/videos/{video['video_id']}/trim",
        json={"start_s": 0, "end_s": 1},
    )
    assert response.status_code == 503
    assert response.json()["message"] == "Trimming needs ffmpeg on this Mac."


def test_trim_route_argv_no_shell(client: TestClient, monkeypatch) -> None:
    video = _fake_library_clip(client, monkeypatch)
    monkeypatch.setattr("studio_mac.api.videos.ffmpeg_binary", lambda: "/usr/bin/ffmpeg")
    seen = {}

    class MadeProcess:
        returncode = 0

        async def communicate(self):
            return b"", b""

    async def create(*arguments, **options):
        seen["arguments"] = arguments
        seen["options"] = options
        Path(arguments[-1]).write_bytes(b"\x00\x00\x00\x18ftypisom" + b"1" * 32)
        return MadeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", create)
    response = client.post(
        f"/api/videos/{video['video_id']}/trim",
        json={"start_s": 0.25, "end_s": 1.25},
    )
    assert response.status_code == 201, response.text
    arguments = seen["arguments"]
    assert "shell" not in seen["options"]
    assert seen["options"]["stderr"] is asyncio.subprocess.DEVNULL
    assert arguments[arguments.index("-ss") + 1] == "0.250"
    assert arguments[arguments.index("-to") + 1] == "1.250"
    source = Path(arguments[arguments.index("-i") + 1])
    target = Path(arguments[-1])
    root = client.app.state.settings.data_root.resolve()
    assert source.is_absolute() and root in source.parents
    assert target.is_absolute() and root in target.parents


def test_videos_library_trim_sheet_has_fields_presets_and_handoff() -> None:
    source = (
        Path(__file__).resolve().parents[2] / "studio_mac/web/libraries.js"
    ).read_text(encoding="utf-8")
    assert "label: 'Trim'" in source
    assert "trimNumber('Start (s)', 0" in source
    assert "trimNumber('End (s)', Math.min(length || 14, 14)" in source
    assert "[5, 10, 14].forEach" in source
    assert "display_name" not in source[source.index("function openTrimVideoSheet"):source.index("function trimNumber")]
    assert "handoff.intent === 'trim-video'" in source


# --------------------------------------------------------------------------
# the import from a web page
# --------------------------------------------------------------------------

PAGE = """
<html><head>
<meta property="og:video" content="https://example.com/og-clip.mp4">
</head><body>
<video src="https://example.com/walk.mp4" title="A walk"></video>
<video><source src="https://example.com/turn.webm" type="video/webm"></video>
<a href="https://example.com/old.mov">A clip</a>
<a href="https://example.com/page.html">Not a clip</a>
</body></html>
"""


def test_the_import_preview_reads_the_videos_on_a_page(client: TestClient, monkeypatch) -> None:
    async def fake_fetch_page(url, **kwargs):
        return "https://example.com/page", PAGE

    monkeypatch.setattr(prompt_import, "fetch_page", fake_fetch_page)
    response = client.post(
        "/api/videos/import/preview", json={"url": "https://example.com/page"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "example.com"
    urls = [item["url"] for item in body["candidates"]]
    assert "https://example.com/walk.mp4" in urls
    assert "https://example.com/turn.webm" in urls
    assert "https://example.com/og-clip.mp4" in urls
    assert "https://example.com/old.mov" in urls
    assert "https://example.com/page.html" not in urls
    names = [item["name"] for item in body["candidates"]]
    assert "A walk" in names


SILENT_PAGE = """
<html><head>
<meta property="og:video" content="https://media.redgifs.com/QuietName-silent.mp4">
</head><body>
<video src="https://media.redgifs.com/QuietName.mp4"></video>
<video src="https://example.com/other-silent.mp4"></video>
</body></html>
"""


def _silent_preview(client, monkeypatch, **extra):
    async def fake_fetch_page(url, **kwargs):
        return "https://example.com/page", SILENT_PAGE

    monkeypatch.setattr(prompt_import, "fetch_page", fake_fetch_page)
    response = client.post(
        "/api/videos/import/preview",
        json={"url": "https://example.com/page", **extra},
    )
    assert response.status_code == 200
    return [item["url"] for item in response.json()["candidates"]]


def test_the_redgifs_copy_with_sound_is_taken_and_deduped(
    client: TestClient, monkeypatch
) -> None:
    urls = _silent_preview(client, monkeypatch)
    assert urls.count("https://media.redgifs.com/QuietName.mp4") == 1
    assert "https://media.redgifs.com/QuietName-silent.mp4" not in urls
    # Another host's "-silent.mp4" is left alone.
    assert "https://example.com/other-silent.mp4" in urls


def test_the_redgifs_switch_off_leaves_the_silent_copy(
    client: TestClient, monkeypatch
) -> None:
    urls = _silent_preview(client, monkeypatch, with_sound=False)
    assert "https://media.redgifs.com/QuietName-silent.mp4" in urls
    assert "https://media.redgifs.com/QuietName.mp4" in urls
    assert "https://example.com/other-silent.mp4" in urls


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_the_import_keeps_the_clip_it_fetches(client: TestClient, monkeypatch) -> None:
    clip = tiny_mp4()
    seen = {}

    async def fake_fetch_bytes(url, **kwargs):
        seen["kinds"] = kwargs.get("kinds")
        seen["max_bytes"] = kwargs.get("max_bytes")
        return url, clip, "video/mp4", "utf-8"

    monkeypatch.setattr(prompt_import, "fetch_bytes", fake_fetch_bytes)
    response = client.post(
        "/api/videos/import",
        json={"items": [{"url": "https://example.com/walk.mp4", "name": "A walk"}]},
    )
    assert response.status_code == 200
    assert response.json() == {"saved": 1, "failed": []}
    assert seen["kinds"] == ("video/",)
    assert seen["max_bytes"] == 200 * 1024 * 1024
    items = client.get("/api/videos").json()["items"]
    assert items[0]["display_name"] == "A walk"


def test_a_clip_that_cannot_be_fetched_is_reported(client: TestClient, monkeypatch) -> None:
    async def fake_fetch_bytes(url, **kwargs):
        raise prompt_import._refuse("That website could not be reached.", 502)

    monkeypatch.setattr(prompt_import, "fetch_bytes", fake_fetch_bytes)
    response = client.post(
        "/api/videos/import",
        json={"items": [{"url": "https://example.com/walk.mp4", "name": "A walk"}]},
    )
    assert response.status_code == 200
    assert response.json()["saved"] == 0
    assert response.json()["failed"]


def test_the_import_takes_at_most_ten_clips(client: TestClient) -> None:
    items = [{"url": f"https://example.com/{index}.mp4", "name": str(index)} for index in range(11)]
    assert client.post("/api/videos/import", json={"items": items}).status_code == 422


# --------------------------------------------------------------------------
# the export and the purge
# --------------------------------------------------------------------------


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_the_export_holds_the_reference_videos(client: TestClient) -> None:
    video = upload_clip(client, "Walk cycle")
    response = client.get("/api/export.zip")
    assert response.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert any(name.startswith("videos/") for name in names)
    assert any(name.endswith(".mp4") for name in names if name.startswith("videos/"))


@pytest.mark.skipif(not _has_ffmpeg(), reason="this Mac has no ffmpeg")
def test_the_purge_takes_the_reference_videos_when_asked(client: TestClient) -> None:
    upload_clip(client)
    body = client.post("/api/purge", json={"confirm": "DELETE"}).json()
    assert body["videos_deleted"] == 0
    assert len(client.get("/api/videos").json()["items"]) == 1
    body = client.post(
        "/api/purge", json={"confirm": "DELETE", "include_libraries": True}
    ).json()
    assert body["videos_deleted"] == 1
    assert client.get("/api/videos").json()["items"] == []
