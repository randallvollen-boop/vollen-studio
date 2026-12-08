"""Clip upscale follow-ups: ComfyUI's input folder is cleaned (this Mac only),
and a running clip upscale says how far it has come."""

from __future__ import annotations

import dataclasses
import subprocess
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from studio_mac import clip_upscale
from studio_mac.config import Settings
from studio_mac.connectors.base import SubmitContext
from studio_mac.connectors.local_comfy import INPUT_SUBFOLDER, LocalComfyConnector
from studio_mac.errors import StudioMacError
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord

from test_clip_upscale import (
    FILE_4X,
    FakeComfy,
    comfy_files,
    make_context,
    probe_of,
)
from test_clip_upscale import fake_ffmpeg  # noqa: F401  (fixture)

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def connector_in(
    settings: Settings, tmp_path: Path, fake: FakeComfy, *, remote: bool = False
) -> tuple[LocalComfyConnector, Path]:
    """A connector whose ComfyUI lives in a temporary tree."""

    comfy = tmp_path / "ComfyUI"
    owned = comfy / "input" / INPUT_SUBFOLDER
    owned.mkdir(parents=True)
    resolved = dataclasses.replace(
        settings,
        comfy_base_url="http://10.0.1.20:8188" if remote else "http://127.0.0.1:8188",
        comfy_is_remote=remote,
        comfy_output_root=comfy / "output",
        comfy_owned_output_root=comfy / "output" / "studio-mac",
        render_min_free_bytes=0,
    )
    return (
        LocalComfyConnector(
            settings=resolved,
            client=httpx.AsyncClient(transport=httpx.MockTransport(fake)),
        ),
        owned,
    )


def put(owned: Path, *names: str) -> None:
    for name in names:
        (owned / name).write_bytes(b"x")


# -- 6A: the input folder ------------------------------------------------------


async def test_release_deletes_exactly_the_uploaded_names(
    settings: Settings, tmp_path: Path
) -> None:
    connector, owned = connector_in(settings, tmp_path, FakeComfy({}))
    picture = tmp_path / "a.png"
    picture.write_bytes(b"png")
    put(owned, "job-1-a.png", "somebody-else.png")
    name = await connector._upload_reference(picture, upload_name="job-1-a.png")
    connector._remember_upload("job-1", name)
    assert name == f"{INPUT_SUBFOLDER}/job-1-a.png"

    connector.release_job("job-1")

    assert not (owned / "job-1-a.png").exists()
    assert (owned / "somebody-else.png").exists(), "never sweeps"
    assert "job-1" not in connector._uploads
    connector.release_job("job-1")  # twice is harmless


@pytest.mark.parametrize("how", ["completed", "failed", "cancelled"])
async def test_every_terminal_state_releases_through_the_runner(
    settings: Settings, tmp_path: Path, how: str
) -> None:
    from studio_mac.runner import JobRunner

    connector, owned = connector_in(settings, tmp_path, FakeComfy({}))
    picture = tmp_path / "a.png"
    picture.write_bytes(b"png")
    put(owned, "job-1-a.png", "keep.png")
    connector._remember_upload(
        "job-1", await connector._upload_reference(picture, upload_name="job-1-a.png")
    )
    runner = object.__new__(JobRunner)
    runner._progress = {"job-1": "Piece 1 of 2"}
    # The runner calls this from the finally of both run loops, whatever
    # way the job ended (completed, failed, cancelled).
    runner._release_job(connector, "job-1")
    assert not (owned / "job-1-a.png").exists(), how
    assert (owned / "keep.png").exists()
    assert runner.progress_text("job-1") is None


async def test_both_run_loops_release_in_their_finally() -> None:
    source = (Path(__file__).resolve().parents[2] / "studio_mac" / "runner.py").read_text()
    assert source.count("self._release_job(connector, job_id)") == 2


@pytest.mark.parametrize(
    "known",
    [
        "other/job-1-a.png",
        "studio-mac/../escape.png",
        "studio-mac/sub/inner.png",
        "../studio-mac/a.png",
        "studio-mac/",
        "job-1-a.png",
        "studio-mac\\evil.png",
    ],
)
async def test_nothing_outside_the_subfolder_is_deleted(
    settings: Settings, tmp_path: Path, known: str
) -> None:
    connector, owned = connector_in(settings, tmp_path, FakeComfy({}))
    (owned.parent / "escape.png").write_bytes(b"x")
    (owned.parent / "job-1-a.png").write_bytes(b"x")
    (owned / "sub").mkdir()
    (owned / "sub" / "inner.png").write_bytes(b"x")
    (owned.parent / "other").mkdir()
    (owned.parent / "other" / "job-1-a.png").write_bytes(b"x")
    before = sorted(p for p in owned.parent.rglob("*") if p.is_file())

    connector._delete_owned_input(known)

    assert sorted(p for p in owned.parent.rglob("*") if p.is_file()) == before


async def test_a_symlink_out_of_the_subfolder_is_not_followed(
    settings: Settings, tmp_path: Path
) -> None:
    connector, owned = connector_in(settings, tmp_path, FakeComfy({}))
    target = tmp_path / "precious.png"
    target.write_bytes(b"x")
    (owned / "link.png").symlink_to(target)

    connector._delete_owned_input(f"{INPUT_SUBFOLDER}/link.png")

    assert target.exists()


async def test_a_comfyui_at_another_address_deletes_nothing(
    settings: Settings, tmp_path: Path
) -> None:
    connector, owned = connector_in(settings, tmp_path, FakeComfy({}), remote=True)
    picture = tmp_path / "a.png"
    picture.write_bytes(b"png")
    put(owned, "job-1-a.png")
    connector._remember_upload(
        "job-1", await connector._upload_reference(picture, upload_name="job-1-a.png")
    )

    connector.release_job("job-1")

    assert (owned / "job-1-a.png").exists()


async def test_each_chunk_upload_goes_right_after_its_chunk(
    settings: Settings, tmp_path: Path, fake_ffmpeg  # noqa: F811
) -> None:
    fake_ffmpeg(probe_of(frames=90))
    comfy = FakeComfy(comfy_files(FILE_4X))
    connector, owned = connector_in(settings, tmp_path, comfy)
    seen: list[list[str]] = []
    original = connector._upload_reference

    async def upload(path, **kwargs):
        # What is still in the folder when the next chunk goes up.
        seen.append(sorted(p.name for p in owned.iterdir()))
        name = await original(path, **kwargs)
        put(owned, Path(name).name)
        return name

    connector._upload_reference = upload
    context = make_context(tmp_path)

    await connector.submit(context)

    assert len(comfy.uploads) == 5
    assert all(names == [] for names in seen), "one chunk at a time in the folder"
    assert list(owned.iterdir()) == []
    assert connector._uploads == {}


async def test_a_failed_chunk_still_deletes_its_upload(
    settings: Settings, tmp_path: Path, fake_ffmpeg  # noqa: F811
) -> None:
    fake_ffmpeg(probe_of(frames=90))
    comfy = FakeComfy(comfy_files(FILE_4X))
    connector, owned = connector_in(settings, tmp_path, comfy)
    original = connector._upload_reference

    async def upload(path, **kwargs):
        name = await original(path, **kwargs)
        put(owned, Path(name).name)
        return name

    connector._upload_reference = upload
    context = make_context(tmp_path, cancelled=lambda: len(comfy.prompts) >= 1)

    with pytest.raises(StudioMacError):
        await connector.submit(context)

    assert list(owned.iterdir()) == []


# -- 7A: progress ------------------------------------------------------------


def test_nothing_is_promised_before_the_first_piece_is_done() -> None:
    assert clip_upscale.progress_words(1, 12, []) == "Piece 1 of 12"


def test_the_time_left_is_the_average_times_the_pieces_left() -> None:
    # Two done at 100 s and 140 s: average 120 s; pieces 3..12 are left (10).
    assert clip_upscale.progress_words(3, 12, [100, 140]) == (
        "Piece 3 of 12, about 20 min left"
    )
    # 4 min: three left at 80 s each.
    assert clip_upscale.progress_words(10, 12, [80.0, 80.0]) == (
        "Piece 10 of 12, about 4 min left"
    )
    # The last piece is the only one left.
    assert clip_upscale.progress_words(12, 12, [30.0]) == (
        "Piece 12 of 12, under a minute left"
    )
    # Rounded up to the next whole minute.
    assert clip_upscale.progress_words(2, 3, [31.0]) == "Piece 2 of 3, about 2 min left"


async def test_a_clip_upscale_reports_after_each_piece(
    settings: Settings, tmp_path: Path, fake_ffmpeg, monkeypatch  # noqa: F811
) -> None:
    from studio_mac.connectors import local_comfy

    fake_ffmpeg(probe_of(frames=90))
    comfy = FakeComfy(comfy_files(FILE_4X))
    connector, _owned = connector_in(settings, tmp_path, comfy)
    # Each piece "takes" 90 s on the clock of the connector.
    clock = iter(float(n) * 45.0 for n in range(100))
    monkeypatch.setattr(local_comfy.time, "monotonic", lambda: next(clock))
    words: list[str | None] = []
    context = dataclasses.replace(make_context(tmp_path), report_progress=words.append)

    await connector.submit(context)

    assert words[0] == "Piece 1 of 5"
    assert len(words) == 5
    assert all(item and item.startswith(f"Piece {n} of 5") for n, item in enumerate(words, 1))
    assert all("min left" in item or "under a minute" in item for item in words[1:])


async def test_a_connector_that_never_reports_still_works(
    settings: Settings, tmp_path: Path, fake_ffmpeg  # noqa: F811
) -> None:
    fake_ffmpeg(probe_of(frames=90))
    connector, _owned = connector_in(settings, tmp_path, FakeComfy(comfy_files(FILE_4X)))
    context = make_context(tmp_path)
    assert context.report_progress is None
    await connector.submit(context)


def _running_job(client, job_id: str) -> None:
    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(
        JobRecord(
            job_id=job_id, tool_id="edit-video", capability="upscale",
            connector_id="local_comfy", connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.VIDEO, state=JobState.RUNNING, external_id=None,
            request={"prompt": ""}, result=None, created_at=now, updated_at=now,
            completed_at=None, error_code=None, error_message=None,
            parent_job_id=None, privacy="private", offbox_consent_at=None,
        )
    )


def test_the_job_and_the_queue_return_the_words(client) -> None:
    _running_job(client, "up-1")
    runner = client.app.state.runner
    assert client.get("/api/jobs/up-1").json()["progress_text"] is None

    runner._set_progress("up-1", "Piece 3 of 12, about 4 min left")

    assert client.get("/api/jobs/up-1").json()["progress_text"] == (
        "Piece 3 of 12, about 4 min left"
    )
    items = client.get("/api/queue").json()["items"]
    assert [item["progress_text"] for item in items if item["job_id"] == "up-1"] == [
        "Piece 3 of 12, about 4 min left"
    ]
    runner._set_progress("up-1", None)
    assert client.get("/api/jobs/up-1").json()["progress_text"] is None


def test_a_finished_job_carries_no_words(client) -> None:
    _running_job(client, "up-2")
    client.app.state.runner._set_progress("up-2", "Piece 1 of 2")
    client.app.state.jobs.transition(
        "up-2", expected={JobState.RUNNING}, state=JobState.COMPLETED,
        completed_at=datetime.now(timezone.utc),
    )
    assert client.get("/api/jobs/up-2").json()["progress_text"] is None


def test_the_page_shows_the_words_where_a_running_job_shows_its_status() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const fmt = context.window.StudioMac.fmt;
        const start = Date.parse('2026-11-25T22:00:00Z');
        const job = {started_at: '2026-11-25T22:00:00Z', estimate_s: 300,
                     progress_text: 'Piece 3 of 12, about 4 min left'};
        assert.equal(fmt.running(job, start + 120000),
          'Running · 2:00 · Piece 3 of 12, about 4 min left');
        /* No words: the old line is unchanged. */
        assert.equal(fmt.running({started_at: job.started_at, estimate_s: 300}, start + 120000),
          'Running · 2:00 · about 3 min left');
        /* The working line of a clip on screen. */
        const began = Date.now() - 65500;
        assert.equal(fmt.working(began, null, 'Piece 1 of 5'),
          'Working… 1:05 · Piece 1 of 5');
        assert.equal(fmt.working(began, null, ''), 'Working… 1:05');
        """
    )
    subprocess.run(
        ["node", "-e", script, str(WEB / "components.js")],
        check=True, text=True, capture_output=True,
    )


def test_the_job_details_and_the_queue_sheet_use_the_words() -> None:
    details = (WEB / "job-detail.js").read_text()
    assert "job.progress_text" in details
    queue = (WEB / "app.js").read_text()
    assert "item.progress_text" in queue
    watching = (WEB / "animate.js").read_text()
    assert "setProgress(current.progress_text" in watching
