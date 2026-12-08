"""The cleaned voice of this Mac: the calls, the missing venv, and the
files of a job.

Nothing here reaches the network, and nothing here runs the model: the
calls are read out of the code, and the files are made by the test.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.local_voice import (
    CAPABILITY_ID,
    CONNECTOR_ID,
    ENGINE_ID,
    NO_SOUND,
    NOT_SET_UP,
    SPEAKERS_NOT_SET_UP,
    LocalVoiceConnector,
    extract_arguments,
    isolate_arguments,
    pauses_arguments,
    speakers_arguments,
    speakers_ready,
    voice_binary,
    voice_venv_path,
)
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    MediaType,
)
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import JobRecord


def _venv(tmp_path: Path) -> Path:
    """A venv of the voice that holds the program."""

    venv = tmp_path / "voice-venv"
    binary = voice_binary(venv)
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text("#!/bin/sh\nexit 0\n")
    return venv


def _request(voice_mode: str = "clean") -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="clean-voice",
        connector_id=CONNECTOR_ID,
        capability=CAPABILITY_ID,
        engine_id=ENGINE_ID,
        prompt="",
        voice_mode=voice_mode,
    )


def _input(role: JobInputRole, media: str, path: Path) -> StagedInput:
    return StagedInput(
        role=role,
        source=JobInputSource.JOB_ARTIFACT,
        source_id="source-job",
        artifact_id="artifact-source",
        ordinal=1,
        path=path,
        media_type=media,
        sha256="0" * 64,
    )


# --------------------------------------------------------------------------
# the calls
# --------------------------------------------------------------------------


def test_the_calls_are_argv_lists_and_never_a_shell(tmp_path: Path) -> None:
    source = tmp_path / "in.wav"
    voice = tmp_path / "voice.wav"
    background = tmp_path / "background.wav"

    read = extract_arguments("/usr/bin/ffmpeg", source, voice)
    isolate = isolate_arguments(Path("/venv/bin/voice-isolate"), source, voice, background)

    for arguments in (read, isolate):
        assert isinstance(arguments, list)
        assert all(isinstance(item, str) for item in arguments)
        # Nothing is handed to a shell: there is no shell to hand it to.
        assert "-c" not in arguments
        assert "sh" not in arguments
        assert ";" not in " ".join(arguments)

    # The sound is read as one channel of 48 kHz.
    assert read[0] == "/usr/bin/ffmpeg"
    assert read[-1] == str(voice)
    assert read[read.index("-i") + 1] == str(source)
    assert read[read.index("-ac") + 1] == "1"
    assert read[read.index("-ar") + 1] == "48000"

    # The isolator is called with the four files of the job, in the order
    # it expects them.
    assert isolate == [
        "/venv/bin/voice-isolate",
        str(source),
        str(voice),
        "--background",
        str(background),
    ]


def test_the_speaker_call_uses_the_voice_python_and_helper(tmp_path: Path) -> None:
    python = tmp_path / "voice-venv" / "bin" / "python"
    helper = tmp_path / "voice_speakers.py"
    voice = tmp_path / "voice.wav"

    assert speakers_arguments(python, helper, voice, tmp_path) == [
        str(python),
        str(helper),
        str(voice),
        str(tmp_path),
    ]

# --------------------------------------------------------------------------
# the venv
# --------------------------------------------------------------------------


def test_the_venv_of_the_voice_sits_beside_the_one_of_the_studio(
    settings, tmp_path: Path
) -> None:
    venv = voice_venv_path(settings)

    assert venv == Path(settings.data_root) / "voice-venv"
    assert venv.parent == Path(settings.data_root)
    assert voice_binary(venv).name.startswith("voice-isolate")


def test_without_the_venv_the_sound_only_tool_is_still_offered(
    settings, tmp_path: Path
) -> None:
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=tmp_path / "not-there"
    )
    spec = connector.spec

    assert spec.health is ConnectorState.ACTIVE
    assert spec.health_reason is None
    assert spec.configured is True
    assert spec.enabled is True
    assert spec.kind is ConnectorKind.LOCAL


def test_with_the_venv_the_tool_is_ready(settings, tmp_path: Path) -> None:
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path)
    )
    spec = connector.spec

    assert spec.health is ConnectorState.ACTIVE
    assert spec.health_reason is None
    assert spec.configured is True
    assert spec.enabled is True
    assert spec.kind is ConnectorKind.LOCAL
    assert [item.id for item in spec.capabilities] == [CAPABILITY_ID]


@pytest.mark.parametrize(
    ("cache_name", "model_parent"),
    (("HF_HUB_CACHE", ()), ("HF_HOME", ("hub",))),
)
def test_speakers_are_ready_only_with_pyannote_and_the_cached_model(
    settings,
    tmp_path: Path,
    monkeypatch,
    cache_name: str,
    model_parent: tuple[str, ...],
) -> None:
    venv = _venv(tmp_path)
    cache = tmp_path / "huggingface"
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.setenv(cache_name, str(cache))

    assert speakers_ready(venv) is False
    pyannote = venv / "lib" / "python3.12" / "site-packages" / "pyannote" / "audio"
    pyannote.mkdir(parents=True)
    assert speakers_ready(venv) is False
    model = cache.joinpath(
        *model_parent, "models--pyannote--speaker-diarization-community-1"
    )
    model.mkdir(parents=True)
    assert speakers_ready(venv) is True
    registry = ConnectorRegistry(
        [LocalVoiceConnector(settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=venv)],
        settings=settings,
    )
    tool = [item for item in registry.public_tools() if item.id == "clean-voice"][0]
    assert tool.speakers_ready is True


def test_the_tool_is_offered_with_or_without_the_voice_venv(
    settings, tmp_path: Path
) -> None:
    ready = ConnectorRegistry(
        [LocalVoiceConnector(settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path))],
        settings=settings,
    )
    tool = [item for item in ready.public_tools() if item.id == "clean-voice"][0]
    assert tool.available is True
    assert tool.route == "#clean-voice"
    assert tool.connector_ids == [CONNECTOR_ID]
    assert tool.speakers_ready is False

    missing = ConnectorRegistry(
        [
            LocalVoiceConnector(
                settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=tmp_path / "not-there"
            )
        ],
        settings=settings,
    )
    tool = [item for item in missing.public_tools() if item.id == "clean-voice"][0]
    assert tool.available is True
    assert tool.reason is None
    assert tool.connector_ids == [CONNECTOR_ID]


# --------------------------------------------------------------------------
# the work
# --------------------------------------------------------------------------


async def test_a_video_routes_through_ffmpeg_extraction_then_isolation(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    clip = job / "source_video-001.mp4"
    clip.write_bytes(b"clip")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path)
    )
    calls: list[list[str]] = []

    async def run(arguments, _job_id):
        calls.append(list(arguments))
        if "--background" in arguments:
            Path(arguments[2]).write_bytes(b"voice")
            Path(arguments[4]).write_bytes(b"background")
        else:
            Path(arguments[-1]).write_bytes(b"sound")
        return 0

    monkeypatch.setattr(connector, "_run", run)
    await connector.submit(
        SubmitContext(
            job_id="clip-job",
            request=_request(),
            artifact_dir=job,
            inputs=(_input(JobInputRole.SOURCE_VIDEO, "video", clip),),
        )
    )

    # Two calls, in this order: ffmpeg reads the sound, then the isolator
    # separates its voice.
    assert len(calls) == 2
    assert calls[0][0] == "/usr/bin/ffmpeg"
    assert "-vn" in calls[0]
    assert calls[1][0] == str(voice_binary(_venv(tmp_path)))

    made = connector._outputs["clip-job"]
    assert [path.name for path, _mime in made] == [
        "in.wav",
        "voice.wav",
        "background.wav",
    ]
    assert [mime for _name, mime in made] == ["audio/wav", "audio/wav", "audio/wav"]
    for path, _mime in made:
        assert path.parent == job
    polled = await connector.poll("clip-job")
    assert polled.result["files"] == ["in.wav", "voice.wav", "background.wav"]
    json.dumps(polled.result)


async def test_just_the_sound_skips_the_isolator_even_without_its_venv(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    clip = job / "source_video-001.mkv"
    clip.write_bytes(b"clip")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=tmp_path / "not-installed"
    )
    calls: list[list[str]] = []

    async def run(arguments, _job_id):
        calls.append(list(arguments))
        Path(arguments[-1]).write_bytes(b"sound")
        return 0

    monkeypatch.setattr(connector, "_run", run)
    await connector.submit(
        SubmitContext(
            job_id="sound-only-job",
            request=_request("sound"),
            artifact_dir=job,
            inputs=(_input(JobInputRole.SOURCE_VIDEO, "video", clip),),
        )
    )

    assert len(calls) == 1
    assert calls[0][0] == "/usr/bin/ffmpeg"
    assert "--background" not in calls[0]
    assert [path.name for path, _mime in connector._outputs["sound-only-job"]] == [
        "in.wav"
    ]


async def test_cleaning_still_explains_when_the_isolator_is_not_installed(
    settings, tmp_path: Path
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    clip = job / "source_video-001.mp4"
    clip.write_bytes(b"clip")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=tmp_path / "not-installed"
    )

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="clean-without-model",
                request=_request(),
                artifact_dir=job,
                inputs=(_input(JobInputRole.SOURCE_VIDEO, "video", clip),),
            )
        )

    assert caught.value.message == NOT_SET_UP


async def test_speakers_explain_when_the_one_time_setup_is_missing(
    settings, tmp_path: Path
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    sound = job / "audio-001.wav"
    sound.write_bytes(b"sound")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path)
    )

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="speakers-without-model",
                request=_request("speakers"),
                artifact_dir=job,
                inputs=(_input(JobInputRole.AUDIO, "audio", sound),),
            )
        )

    assert caught.value.status == 409
    assert caught.value.public is True
    assert caught.value.message == SPEAKERS_NOT_SET_UP


async def test_each_person_gets_a_track_before_the_background(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    clip = job / "source_video-001.mp4"
    clip.write_bytes(b"clip")
    venv = _venv(tmp_path)
    (venv / "lib" / "python3.12" / "site-packages" / "pyannote" / "audio").mkdir(
        parents=True
    )
    cache = tmp_path / "huggingface"
    (cache / "models--pyannote--speaker-diarization-community-1").mkdir(
        parents=True
    )
    monkeypatch.setenv("HF_HUB_CACHE", str(cache))
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=venv
    )
    calls: list[list[str]] = []

    async def run(arguments, _job_id):
        calls.append(list(arguments))
        if "--background" in arguments:
            Path(arguments[2]).write_bytes(b"voice")
            Path(arguments[4]).write_bytes(b"background")
        elif arguments[0] == str(venv / "bin" / "python"):
            Path(arguments[3], "person-1.wav").write_bytes(b"person one")
            Path(arguments[3], "person-2.wav").write_bytes(b"person two")
        else:
            Path(arguments[-1]).write_bytes(b"sound")
        return 0

    monkeypatch.setattr(connector, "_run", run)
    await connector.submit(
        SubmitContext(
            job_id="speakers-job",
            request=_request("speakers"),
            artifact_dir=job,
            inputs=(_input(JobInputRole.SOURCE_VIDEO, "video", clip),),
        )
    )

    assert len(calls) == 3
    assert calls[2] == speakers_arguments(
        venv / "bin" / "python",
        Path(__file__).parents[2] / "studio_mac" / "voice_speakers.py",
        job / "voice.wav",
        job,
    )
    assert [path.name for path, _mime in connector._outputs["speakers-job"]] == [
        "person-1.wav",
        "person-2.wav",
        "background.wav",
    ]
    polled = await connector.poll("speakers-job")
    assert polled.result["files"] == [
        "person-1.wav",
        "person-2.wav",
        "background.wav",
    ]
    assert not (job / "voice.wav").exists()
    assert not (job / "in.wav").exists()


async def test_a_video_with_no_sound_has_the_plain_message(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    clip = job / "source_video-001.mp4"
    clip.write_bytes(b"silent video")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path)
    )

    async def run(_arguments, _job_id):
        return 1

    monkeypatch.setattr(connector, "_run", run)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="silent-job",
                request=_request(),
                artifact_dir=job,
                inputs=(_input(JobInputRole.SOURCE_VIDEO, "video", clip),),
            )
        )

    assert caught.value.public is True
    assert caught.value.message == NO_SOUND == "This video has no sound."


async def test_a_sound_is_read_and_isolated_and_only_two_sounds_are_made(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    sound = job / "audio-001.wav"
    sound.write_bytes(b"sound")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path)
    )
    calls: list[list[str]] = []

    async def run(arguments, _job_id):
        calls.append(list(arguments))
        if "--background" in arguments:
            Path(arguments[2]).write_bytes(b"voice")
            Path(arguments[4]).write_bytes(b"background")
        else:
            Path(arguments[-1]).write_bytes(b"sound")
        return 0

    monkeypatch.setattr(connector, "_run", run)
    await connector.submit(
        SubmitContext(
            job_id="sound-job",
            request=_request(),
            artifact_dir=job,
            inputs=(_input(JobInputRole.AUDIO, "audio", sound),),
        )
    )

    assert len(calls) == 2
    made = connector._outputs["sound-job"]
    assert [path.name for path, _mime in made] == ["voice.wav", "background.wav"]


async def test_a_sound_that_cannot_be_cleaned_says_so_in_plain_words(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    sound = job / "audio-001.wav"
    sound.write_bytes(b"sound")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path)
    )

    async def run(arguments, _job_id):
        if "--background" in arguments:
            return 1
        Path(arguments[-1]).write_bytes(b"sound")
        return 0

    monkeypatch.setattr(connector, "_run", run)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="failed-job",
                request=_request(),
                artifact_dir=job,
                inputs=(_input(JobInputRole.AUDIO, "audio", sound),),
            )
        )

    assert caught.value.public is True
    assert caught.value.message == "That sound could not be cleaned."
    assert connector._outputs == {}


async def test_a_sound_of_another_job_is_never_read(
    settings, tmp_path: Path, monkeypatch
) -> None:
    job = tmp_path / "job"
    job.mkdir()
    elsewhere = tmp_path / "other" / "audio-001.wav"
    elsewhere.parent.mkdir(parents=True, exist_ok=True)
    elsewhere.write_bytes(b"sound")
    connector = LocalVoiceConnector(
        settings=settings, ffmpeg="/usr/bin/ffmpeg", venv=_venv(tmp_path)
    )

    async def run(_arguments, _job_id):
        return 0

    monkeypatch.setattr(connector, "_run", run)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="other-job",
                request=_request(),
                artifact_dir=job,
                inputs=(_input(JobInputRole.AUDIO, "audio", elsewhere),),
            )
        )

    assert caught.value.status == 422
    assert caught.value.public is True
    assert caught.value.message == "That sound is not part of this job."


# --------------------------------------------------------------------------
# the files of a job
# --------------------------------------------------------------------------


def test_an_audio_artifact_is_stored_and_served_with_its_own_type(
    client, settings
) -> None:
    app = client.app
    job_id = "voice-job"
    now = datetime.now(timezone.utc)
    record = JobRecord(
        job_id=job_id,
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
    app.state.jobs.create(record)
    incoming = settings.artifacts_root / job_id / ".incoming-voice"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(b"RIFF0000WAVEfmt ")
    app.state.artifacts.create_owned_from_temp(
        job_id=job_id,
        temp_path=incoming,
        mime_type="audio/wav",
        media_type=MediaType.AUDIO,
        ordinal=0,
    )

    body = client.get(f"/api/jobs/{job_id}").json()
    artifact = body["artifacts"][0]
    assert artifact["media_type"] == "audio"
    assert artifact["mime_type"] == "audio/wav"
    assert artifact["thumbnail_url"] is None

    response = client.get(f"/api/jobs/{job_id}/artifacts/{artifact['artifact_id']}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == b"RIFF0000WAVEfmt "


def test_a_cleaned_voice_is_not_a_picture_of_the_gallery(client, settings) -> None:
    """The gallery shows pictures and clips; a sound is shown by its tool."""

    app = client.app
    job_id = "voice-gallery-job"
    now = datetime.now(timezone.utc)
    record = JobRecord(
        job_id=job_id,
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
    app.state.jobs.create(record)

    gallery = client.get("/api/jobs?view=pictures&limit=60").json()
    assert job_id not in [item["job_id"] for item in gallery["items"]]
    # The job itself is still there: the tool and the details of the job
    # show it.
    assert client.get(f"/api/jobs/{job_id}").json()["job_id"] == job_id


def test_the_two_gigabyte_cap_belongs_only_to_clean_voice(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("studio_mac.api.jobs.INPUT_MAX_BYTES", 8)
    monkeypatch.setattr("studio_mac.api.jobs.MAX_UPLOAD_BYTES", 8)
    monkeypatch.setattr("studio_mac.api.jobs.CLEAN_VOICE_INPUT_MAX_BYTES", 32)

    # Animate's shared sound upload keeps its own small cap.
    ordinary = client.post(
        "/api/jobs/input",
        content=b"123456789",
        headers={"Content-Type": "audio/wav"},
    )
    assert ordinary.status_code == 413

    # Clean voice has a dedicated streamed route, accepts video, and is
    # not governed by either shared upload cap.
    clean = client.post(
        "/api/jobs/clean-voice/input?name=clip.mp4",
        content=b"123456789",
        headers={"Content-Type": "video/mp4"},
    )
    assert clean.status_code == 201
    artifact = clean.json()["artifacts"][0]
    assert artifact["media_type"] == "video"
    assert artifact["mime_type"] == "video/mp4"

    too_large = client.post(
        "/api/jobs/clean-voice/input?name=clip.mov",
        content=b"x" * 33,
        headers={"Content-Type": "video/quicktime"},
    )
    assert too_large.status_code == 413
    assert too_large.json()["message"] == (
        "That file is too large. It may be 2 GB at most."
    )


@pytest.mark.parametrize(
    ("name", "mime_type"),
    (
        ("clip.mp4", "video/mp4"),
        ("clip.mov", "video/quicktime"),
        ("clip.m4v", "video/x-m4v"),
        ("clip.webm", "video/webm"),
        ("clip.mkv", "application/octet-stream"),
    ),
)
def test_clean_voice_upload_accepts_each_video_type(
    client, name: str, mime_type: str
) -> None:
    response = client.post(
        "/api/jobs/clean-voice/input?name=" + name,
        content=b"video",
        headers={"Content-Type": mime_type},
    )

    assert response.status_code == 201
    assert response.json()["artifacts"][0]["media_type"] == "video"


def test_clean_voice_screen_takes_dropped_or_picked_audio_and_video() -> None:
    source = (
        Path(__file__).parents[2] / "studio_mac" / "web" / "clean-voice.js"
    ).read_text()

    assert "dataTransfer.files" in source
    assert "ui.chooseFile(ACCEPT)" in source
    for suffix in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
        assert suffix in source
    assert "Clean the voice" in source
    assert "Just the sound" in source
    assert "voice_mode: ranMode" in source


def test_pauses_arguments_cut_a_long_gap(tmp_path: Path) -> None:
    import subprocess

    from studio_mac.ffmpeg_tools import ffmpeg_binary

    binary = ffmpeg_binary()
    if not binary:
        pytest.skip("no ffmpeg on this Mac")
    voice = tmp_path / "voice.wav"
    tight = tmp_path / "tight.wav"
    # One second of tone, three of silence, one of tone.
    subprocess.run(
        [binary, "-nostdin", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "sine=frequency=300:duration=1",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=3",
         "-f", "lavfi", "-i", "sine=frequency=300:duration=1",
         "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1",
         "-ar", "48000", "-ac", "1", str(voice)],
        check=True,
    )
    subprocess.run(pauses_arguments(binary, voice, tight), check=True)
    # 44-byte header, then 2 bytes a sample at 48 kHz.
    seconds = (tight.stat().st_size - 44) / (48000 * 2)
    assert 1.8 < seconds < 3.0
