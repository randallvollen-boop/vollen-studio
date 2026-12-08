"""Private jobs leave the gallery unless asked for; jobs on their way
carry their words, their inputs and where they run."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import textwrap

from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def _job(client, job_id: str, state: JobState, *, minutes: int = 0, request=None) -> None:
    now = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    client.app.state.jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="create",
            capability="t2i",
            connector_id="local_comfy",
            connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.IMAGE,
            state=state,
            external_id=None,
            request=request or {"prompt": "a red fox in the snow"},
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=now if state is JobState.COMPLETED else None,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=None,
        )
    )


def _ids(body) -> list[str]:
    return [item["job_id"] for item in body["items"]]


def test_a_private_job_leaves_the_gallery_until_asked_for(client) -> None:
    _job(client, "open-1", JobState.COMPLETED, minutes=2)
    _job(client, "hush-1", JobState.COMPLETED, minutes=1)

    answer = client.patch("/api/jobs/hush-1", json={"private": True})
    assert answer.status_code == 200
    assert answer.json()["private"] is True

    shown = client.get("/api/jobs?view=pictures&limit=10&page=1").json()
    assert _ids(shown) == ["open-1"]
    assert shown["total"] == 1

    everything = client.get("/api/jobs?view=pictures&limit=10&page=1&show_private=1").json()
    assert _ids(everything) == ["hush-1", "open-1"]
    assert everything["total"] == 2

    client.patch("/api/jobs/hush-1", json={"private": False})
    again = client.get("/api/jobs?view=pictures&limit=10&page=1").json()
    assert _ids(again) == ["hush-1", "open-1"]


def test_new_jobs_are_not_private(client) -> None:
    _job(client, "fresh", JobState.COMPLETED)
    assert client.get("/api/jobs/fresh").json()["private"] is False


def test_private_of_an_unknown_job_is_not_found(client) -> None:
    assert client.patch("/api/jobs/nobody", json={"private": True}).status_code == 404
    assert client.patch("/api/jobs/nobody", json={"private": "yes", "x": 1}).status_code in (400, 422)


def test_a_job_on_its_way_carries_its_words_and_inputs(client) -> None:
    now = datetime.now(timezone.utc).isoformat()
    client.app.state.db.execute(
        "INSERT INTO reference_videos (video_id, display_name, relative_path, poster_path, mime_type, byte_size, sha256, duration_ms, width, height, source_url, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("v1", "Harbor take", "harbor.mp4", None, "video/mp4", 1, "0" * 64,
         1000, None, None, None, now, now),
    )
    _job(client, "made", JobState.COMPLETED, minutes=5)
    _job(
        client,
        "busy",
        JobState.QUEUED,
        request={
            "prompt": "x" * 300,
            "inputs": [
                {"role": "reference_image", "source": "library_asset", "id": f"a{n}"}
                for n in range(5)
            ]
            + [{"role": "source_video", "source": "video_library", "id": "v1"}],
        },
    )

    busy = client.get("/api/jobs/busy").json()
    assert busy["prompt_preview"].endswith("...") and len(busy["prompt_preview"]) <= 203
    assert "prompt" not in busy
    assert len(busy["inputs"]) == 6
    assert busy["inputs"][0]["thumbnail_url"] == "/api/assets/a0/thumbnail"
    assert busy["inputs"][5] == {"media": "video", "thumbnail_url": "/api/videos/v1/poster"}
    assert busy["inputs_summary"][-1] == {
        "role": "source_video", "kind": "video", "label": "Harbor take"}

    made = client.get("/api/jobs/made").json()
    # A finished job keeps no prompt preview but still shows what was attached.
    assert made["prompt_preview"] is None and isinstance(made["inputs"], list)


def run_node(path: Path, assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}},
          sessionStorage: {getItem: () => null, setItem: () => {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const S = context.window.StudioMac;
        """
    ) + assertions
    subprocess.run(["node", "-e", script, str(path)], check=True, text=True, capture_output=True)


def test_the_gallery_asks_for_private_only_when_ticked() -> None:
    run_node(
        WEB / "gallery.js",
        """
        const w = S.galleryWords;
        assert.equal(w.withPrivate('/api/jobs?page=1', false), '/api/jobs?page=1');
        assert.equal(w.withPrivate('/api/jobs?page=1', true), '/api/jobs?page=1&show_private=1');
        const six = [1, 2, 3, 4, 5, 6].map((n) => ({media: 'picture', thumbnail_url: '/t' + n}));
        const parts = w.tileInputs(six);
        assert.equal(parts.shown.length, 4);
        assert.equal(parts.more, 2);
        assert.equal(w.tileInputs([six[0]]).more, 0);
        assert.equal(w.tileInputs(null).shown.length, 0);
        """,
    )


def test_a_running_job_says_how_long_is_left() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const fmt = context.window.StudioMac.fmt;
        const start = Date.parse('2026-11-25T22:00:00Z');
        const job = {started_at: '2026-11-25T22:00:00Z', estimate_s: 300};
        assert.equal(fmt.running(job, start + 120000), 'Running · 2:00 · about 3 min left');
        assert.equal(fmt.running(job, start + 270000), 'Running · 4:30 · under a minute left');
        assert.equal(fmt.running(job, start + 400000), 'Running · 6:40 · almost done');
        assert.equal(fmt.running({started_at: job.started_at}, start + 60000), 'Running · 1:00');
        """
    )
    subprocess.run(["node", "-e", script, str(WEB / "components.js")], check=True, text=True, capture_output=True)
