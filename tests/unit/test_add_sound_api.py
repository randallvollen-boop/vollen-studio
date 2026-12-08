"""The ordinary job API owns and publishes a locally mixed clip."""

from datetime import datetime, timezone
import shutil
import subprocess
import time

from fastapi.testclient import TestClient
import pytest

from studio_mac.app import create_app
from studio_mac.connectors.local_ffmpeg import LocalFfmpegConnector
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord


@pytest.fixture
def soundtrack_client(settings, tmp_path):
    binary = shutil.which("ffmpeg")
    if not binary:
        pytest.skip("ffmpeg is not installed")
    connector = LocalFfmpegConnector(settings=settings, ffmpeg=binary)
    app = create_app(settings=settings, connectors=[connector])
    with TestClient(app, headers={"X-Studio-Request": "1", "X-Agent-Origin": "claude"}) as client:
        now = datetime.now(timezone.utc)
        app.state.jobs.create(JobRecord(
            job_id="clip-source", tool_id="animate", capability="t2v",
            connector_id="local_ffmpeg", connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.VIDEO, state=JobState.COMPLETED,
            external_id=None, request={}, result=None, created_at=now,
            updated_at=now, completed_at=now, error_code=None, error_message=None,
            parent_job_id=None, privacy="private", offbox_consent_at=None,
        ))
        incoming = settings.artifacts_root / "clip-source" / ".incoming.mp4"
        incoming.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            binary, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
            "color=c=green:s=64x48:r=24:d=1", "-c:v", "libx264", str(incoming),
        ], check=True, capture_output=True, timeout=20)
        artifact = app.state.artifacts.create_owned_from_temp(
            job_id="clip-source", temp_path=incoming, mime_type="video/mp4",
            media_type=MediaType.VIDEO, ordinal=0,
        )
        sound = tmp_path / "master.wav"
        subprocess.run([
            binary, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
            "sine=frequency=660:duration=0.3", "-c:a", "pcm_s16le", str(sound),
        ], check=True, capture_output=True, timeout=20)
        imported = client.post("/api/jobs/input", content=sound.read_bytes(),
                               headers={"Content-Type": "audio/wav"})
        assert imported.status_code == 201, imported.text
        holder = imported.json()
        payload = {
            "tool_id": "add-sound", "connector_id": "local_ffmpeg",
            "capability": "add_sound", "engine_id": "ffmpeg",
            "sound_start_s": 0.2, "sound_volume": 0.6, "sound_mode": "mix",
            "inputs": [
                {"role": "source_video", "source": "job_artifact", "id": "clip-source",
                 "artifact_id": artifact.artifact_id},
                {"role": "audio", "source": "upload", "id": holder["job_id"], "ordinal": 0},
            ],
        }
        yield client, payload, holder, sound.read_bytes()


def test_soundtrack_job_finishes_in_gallery_and_keeps_its_master(soundtrack_client):
    client, payload, holder, master = soundtrack_client
    response = client.post("/api/jobs", json=payload)
    assert response.status_code in (200, 201, 202), response.text
    job_id = response.json()["job_id"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job = client.get("/api/jobs/" + job_id).json()
        if job["state"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(0.02)
    assert job["state"] == "completed", job
    assert job["parent_job_id"] == "clip-source"
    assert job["media_type"] == "video"
    artifact = job["artifacts"][0]
    assert artifact["mime_type"] == "video/mp4"
    assert client.get(artifact["url"]).status_code == 200
    gallery = client.get("/api/jobs?media_type=video").json()["items"]
    assert job_id in {item["job_id"] for item in gallery}
    assert client.get(holder["artifacts"][0]["url"]).content == master


@pytest.mark.parametrize("change", [
    {"sound_start_s": -0.1}, {"sound_volume": -1}, {"sound_mode": "other"},
    {"sound_start_s": True}, {"sound_volume": False},
])
def test_soundtrack_api_checks_numeric_controls(soundtrack_client, change):
    client, payload, _, _ = soundtrack_client
    response = client.post("/api/jobs", json={**payload, **change})
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("selection", [[], [0], [1], [0, 0, 1], [0, 1, 1]])
def test_soundtrack_api_needs_one_clip_and_one_sound(soundtrack_client, selection):
    client, payload, _, _ = soundtrack_client
    payload["inputs"] = [payload["inputs"][i] for i in selection]
    response = client.post("/api/jobs", json=payload)
    assert response.status_code == 422, response.text
