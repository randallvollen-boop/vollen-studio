"""A clip carries its length: measured as it comes in, or once later."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from studio_mac import ffmpeg_tools, runner
from studio_mac.api import jobs as jobs_api
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord

from tests.unit.test_gallery_private_and_running import WEB, run_node


def _clip_job(client, settings, job_id: str, **kwargs):
    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="animate",
            capability="video_generation",
            connector_id="pictures_elsewhere",
            connector_kind=ConnectorKind.REMOTE,
            media_type=MediaType.VIDEO,
            state=JobState.COMPLETED,
            external_id=None,
            request={},
            result={},
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=None,
        )
    )
    incoming = settings.artifacts_root / job_id / ".incoming-0.mp4"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
    return client.app.state.artifacts.create_owned_from_temp(
        job_id=job_id,
        temp_path=incoming,
        mime_type="video/mp4",
        media_type=MediaType.VIDEO,
        **kwargs,
    )


def test_a_measured_clip_keeps_its_length_and_size(client, settings) -> None:
    _clip_job(client, settings, "clip-1", duration_ms=5200, video_size=(832, 480))
    artifact = client.get("/api/jobs/clip-1").json()["artifacts"][0]
    assert artifact["duration_ms"] == 5200
    assert (artifact["width"], artifact["height"]) == (832, 480)


def test_the_runner_measures_a_clip_and_survives_a_failed_probe(monkeypatch) -> None:
    async def probe(path, **_):
        return ffmpeg_tools.Probe(duration_ms=3000, width=640, height=360)

    monkeypatch.setattr(ffmpeg_tools, "probe_video", probe)
    facts = asyncio.run(runner._video_facts("clip.mp4"))
    assert facts.duration_ms == 3000

    async def broken(path, **_):
        raise RuntimeError("no ffprobe")

    monkeypatch.setattr(ffmpeg_tools, "probe_video", broken)
    assert asyncio.run(runner._video_facts("clip.mp4")) is None


def test_the_poster_measures_an_old_clip_once(client, settings, monkeypatch) -> None:
    record = _clip_job(client, settings, "clip-old")
    assert client.get("/api/jobs/clip-old").json()["artifacts"][0]["duration_ms"] is None
    calls = []

    async def probe(path, **_):
        calls.append(path)
        return ffmpeg_tools.Probe(duration_ms=6100, width=1280, height=720)

    async def poster(source, target, duration_ms):
        return False

    monkeypatch.setattr(jobs_api, "probe_video", probe)
    monkeypatch.setattr(jobs_api, "make_poster", poster)
    client.get(f"/api/jobs/clip-old/artifacts/{record.artifact_id}/poster")
    artifact = client.get("/api/jobs/clip-old").json()["artifacts"][0]
    assert artifact["duration_ms"] == 6100
    assert (artifact["width"], artifact["height"]) == (1280, 720)

    client.get(f"/api/jobs/clip-old/artifacts/{record.artifact_id}/poster")
    assert len(calls) == 1


def test_an_unknown_length_shows_no_badge() -> None:
    run_node(
        WEB / "gallery.js",
        """
        const w = S.galleryWords;
        assert.equal(w.hasLength(null), false);
        assert.equal(w.hasLength(undefined), false);
        assert.equal(w.hasLength(0), false);
        assert.equal(w.hasLength(NaN), false);
        assert.equal(w.hasLength(4000), true);
        """,
    )
