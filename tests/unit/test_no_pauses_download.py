"""Download, no pauses: a fresh file per download, deleted once sent.

ffmpeg is never run: a fake process writes the output the call names.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

from studio_mac.api import jobs as jobs_api
from studio_mac.connectors.local_voice import CAPABILITY_ID, CONNECTOR_ID
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord


def _sound(client, settings) -> tuple[str, str]:
    app = client.app
    now = datetime.now(timezone.utc)
    app.state.jobs.create(
        JobRecord(
            job_id="voice-job",
            tool_id="clean-voice",
            capability=CAPABILITY_ID,
            connector_id=CONNECTOR_ID,
            connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.AUDIO,
            state=JobState.COMPLETED,
            external_id=None,
            request={},
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=None,
            cancel_requested=False,
        )
    )
    incoming = settings.artifacts_root / "voice-job" / ".incoming-voice"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(b"RIFF0000WAVEfmt ")
    artifact = app.state.artifacts.create_owned_from_temp(
        job_id="voice-job",
        temp_path=incoming,
        mime_type="audio/wav",
        media_type=MediaType.AUDIO,
        ordinal=0,
    )
    return "voice-job", artifact.artifact_id


class _Process:
    def __init__(self, target: Path, *, hang: bool) -> None:
        self.target = target
        self.hang = hang
        self.killed = False
        self._done = asyncio.Event()

    async def wait(self) -> int:
        if self.hang and not self.killed:
            await self._done.wait()
            return -9
        self.target.write_bytes(b"RIFFcut-WAVE")
        return 0

    def kill(self) -> None:
        self.killed = True
        self._done.set()


@pytest.fixture
def fake_ffmpeg(monkeypatch: pytest.MonkeyPatch):
    made: list[_Process] = []
    state = {"hang": False}

    async def spawn(*args, **_kwargs):
        process = _Process(Path(args[-1]), hang=state["hang"])
        made.append(process)
        return process

    monkeypatch.setattr("studio_mac.ffmpeg_tools.ffmpeg_binary", lambda: Path("/fake/ffmpeg"))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    return made, state


def test_each_download_gets_its_own_file_and_it_is_deleted(
    client, settings, fake_ffmpeg
) -> None:
    made, _state = fake_ffmpeg
    job_id, artifact_id = _sound(client, settings)
    url = f"/api/jobs/{job_id}/artifacts/{artifact_id}/no-pauses"

    first = client.get(url)
    second = client.get(url)

    assert first.status_code == 200 and second.status_code == 200
    assert first.content == b"RIFFcut-WAVE"
    assert "-no-pauses.wav" in first.headers["content-disposition"]
    assert made[0].target != made[1].target
    assert made[0].target.parent == settings.runtime_root / "no-pauses"
    assert list((settings.runtime_root / "no-pauses").iterdir()) == []


def test_a_cut_that_takes_too_long_is_stopped(
    client, settings, fake_ffmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    made, state = fake_ffmpeg
    state["hang"] = True
    monkeypatch.setattr(jobs_api, "NO_PAUSES_TIMEOUT_S", 0.05)
    job_id, artifact_id = _sound(client, settings)

    response = client.get(f"/api/jobs/{job_id}/artifacts/{artifact_id}/no-pauses")

    assert response.status_code == 500
    assert response.json()["message"] == "The pauses could not be taken out of that sound."
    assert made[0].killed is True
    assert list((settings.runtime_root / "no-pauses").iterdir()) == []
