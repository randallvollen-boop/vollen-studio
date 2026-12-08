"""Words from a sound: the call to the service, the reading of the sound,
and the words of the answer.

Nothing here reaches the network, and nothing here runs ffmpeg: the call
is read out of the code, and the sound is made by the test.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from studio_mac.config import Settings
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.meta_muse import (
    DISABLED_REASON,
    MAX_SOUND_S,
    MAX_SOUND_TICKS,
    TOO_LONG,
    TRANSCRIBE_CAPABILITY,
    TRANSCRIBE_ENGINE,
    TRANSCRIBE_MODEL,
    MetaMuseConnector,
    words_ticks,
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
from studio_mac.repositories import JobRecord
from studio_mac.video_costs import usd_to_ticks

KEY = "the-secret-key"


def wav_bytes(seconds: float = 1.0, rate: int = 24000) -> bytes:
    """A wav of silence, made without any library.

    The rate may be small: the length of the sound is read from the
    header, and a test does not need a big file to say that a sound is
    long.
    """

    frames = int(rate * seconds)
    data = b"\x00\x00" * frames
    header = (
        b"RIFF"
        + (36 + len(data)).to_bytes(4, "little")
        + b"WAVEfmt "
        + (16).to_bytes(4, "little")
        + (1).to_bytes(2, "little")
        + (1).to_bytes(2, "little")
        + rate.to_bytes(4, "little")
        + (rate * 2).to_bytes(4, "little")
        + (2).to_bytes(2, "little")
        + (16).to_bytes(2, "little")
        + b"data"
        + len(data).to_bytes(4, "little")
    )
    return header + data


class FakeFfmpeg:
    """The ffmpeg of the test: it writes a sound of a known length."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.seconds = 1.0
        self.rate = 24000
        self.code = 0

    async def run(self, arguments: Any, **_kwargs: Any) -> int:
        self.calls.append([str(item) for item in arguments])
        if self.code == 0:
            Path(arguments[-1]).write_bytes(wav_bytes(self.seconds, self.rate))
        return self.code

    @property
    def last(self) -> list[str]:
        return self.calls[-1]


@pytest.fixture
def ffmpeg(monkeypatch: pytest.MonkeyPatch) -> FakeFfmpeg:
    """The ffmpeg of this Mac, and the calls it was given."""

    fake = FakeFfmpeg()
    monkeypatch.setattr("studio_mac.connectors.meta_muse.run_ffmpeg", fake.run)
    return fake


@pytest.fixture(autouse=True)
def no_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """No key on this Mac, unless a test brings one."""

    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    # Every call goes through the safe http of this product: the name is
    # resolved again for every request, and the answer is looked at.
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def muse(
    settings: Settings,
    handler: Callable[[httpx.Request], httpx.Response],
    **overrides: Any,
) -> MetaMuseConnector:
    """The Muse service, turned on."""

    fields: dict[str, Any] = {
        "settings": settings,
        "client": make_client(handler),
        "api_key": KEY,
        "enabled": True,
        "ffmpeg": "/usr/bin/ffmpeg",
    }
    fields.update(overrides)
    return MetaMuseConnector(**fields)


def words_request(**overrides: Any) -> JobSubmitRequest:
    """The request of a job that writes a sound down."""

    fields: dict[str, Any] = {
        "tool_id": "clean-voice",
        "connector_id": "meta_muse",
        "capability": TRANSCRIBE_CAPABILITY,
        "engine_id": TRANSCRIBE_ENGINE,
        "prompt": "",
        "voice_mode": "words",
        "offbox_consent": True,
    }
    fields.update(overrides)
    return JobSubmitRequest(**fields)


def stage_sound(path: Path, media: str = "audio") -> StagedInput:
    """The sound of the job, staged next to it."""

    return StagedInput(
        role=JobInputRole.AUDIO,
        source=JobInputSource.UPLOAD,
        source_id="upload-1",
        artifact_id=None,
        ordinal=1,
        path=path,
        media_type=media,
        sha256="0" * 64,
    )


def stage_video(path: Path) -> StagedInput:
    """A clip whose sound is to be written down."""

    return StagedInput(
        role=JobInputRole.SOURCE_VIDEO,
        source=JobInputSource.UPLOAD,
        source_id="upload-1",
        artifact_id=None,
        ordinal=1,
        path=path,
        media_type="video",
        sha256="0" * 64,
    )


def answering(answer: dict[str, Any] | None = None) -> Callable[
    [httpx.Request], httpx.Response
]:
    """A service that answers with words."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=answer
            or {
                "sessionId": "session-1",
                "transcript": "Hello there.",
                "audioDurationMs": 2000,
                "turns": [],
            },
        )

    return handler


def sound_of(tmp_path: Path) -> Path:
    """The sound the operator picked."""

    path = tmp_path / "picked.wav"
    path.write_bytes(wav_bytes(1.0))
    return path


# --------------------------------------------------------------------------
# the call
# --------------------------------------------------------------------------


async def test_the_call_carries_the_request_and_the_sound(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "sessionId": "session-1",
                "transcript": "Hello there.",
                "audioDurationMs": 2000,
                "turns": [],
            },
        )

    connector = muse(settings, handler)
    source = sound_of(tmp_path)
    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=words_request(),
            artifact_dir=tmp_path / "job-1",
            inputs=(stage_sound(source),),
        )
    )

    request = seen[0]
    assert request.method == "POST"
    assert request.url.path == "/v1/asr/transcribe"
    assert request.headers["host"] == "api.meta.ai"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.content
    # The request travels as a part of its own, with the type of JSON.
    assert b'name="request"' in body
    assert b"application/json" in body
    assert b"muse-voice-transcribe-1.0" in body
    assert b"PUSH_TO_TALK" in body
    assert b'"audioEncoding": "WAV"' in body
    # The sound travels as the file it is.
    assert b'name="audio"' in body
    assert b"sound.wav" in body
    assert b"RIFF" in body
    # The key is in the head of the call and nowhere else.
    assert KEY.encode() not in body
    # And it is in no answer either.
    polled = await connector.poll("job-1")
    assert KEY not in str(polled.result)


async def test_the_key_is_in_no_log(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg, caplog: pytest.LogCaptureFixture
) -> None:
    """A failure is logged, and the key is not in the line that says it."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "no", "type": "server"}})

    connector = muse(settings, handler)
    source = sound_of(tmp_path)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(StudioMacError) as caught:
            await connector.submit(
                SubmitContext(
                    job_id="job-1",
                    request=words_request(),
                    artifact_dir=tmp_path / "job-1",
                    inputs=(stage_sound(source),),
                )
            )

    assert caught.value.code == "connector_bad_response"
    assert KEY not in caplog.text


async def test_the_sound_is_read_as_one_channel_of_twenty_four_kilohertz(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    connector = muse(settings, answering())
    source = sound_of(tmp_path)
    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=words_request(),
            artifact_dir=tmp_path / "job-1",
            inputs=(stage_sound(source),),
        )
    )

    call = ffmpeg.last
    assert call[0] == "/usr/bin/ffmpeg"
    assert call[call.index("-i") + 1] == str(source)
    assert call[call.index("-ac") + 1] == "1"
    assert call[call.index("-ar") + 1] == "24000"
    assert call[call.index("-c:a") + 1] == "pcm_s16le"
    assert "-vn" in call
    assert call[call.index("-map_metadata") + 1] == "-1"
    assert call[-1].endswith("sound.wav")


async def test_a_videos_sound_uses_the_same_conversion(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    connector = muse(settings, answering())
    source = sound_of(tmp_path)
    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=words_request(),
            artifact_dir=tmp_path / "job-1",
            inputs=(stage_video(source),),
        )
    )

    call = ffmpeg.last
    assert call[call.index("-i") + 1] == str(source)
    assert call[call.index("-ac") + 1] == "1"
    assert call[call.index("-ar") + 1] == "24000"
    assert "-vn" in call


async def test_a_sound_that_is_too_long_is_refused_before_it_is_sent(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"transcript": "never"})

    ffmpeg.seconds = MAX_SOUND_S + 5
    ffmpeg.rate = 100
    connector = muse(settings, handler)
    source = sound_of(tmp_path)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1",
                request=words_request(),
                artifact_dir=tmp_path / "job-1",
                inputs=(stage_sound(source),),
            )
        )

    assert caught.value.code == "invalid_request"
    assert caught.value.message == TOO_LONG
    assert caught.value.public is True
    # Nothing was sent: the sound was refused here.
    assert seen == []


# --------------------------------------------------------------------------
# the answer
# --------------------------------------------------------------------------


async def test_the_turns_are_one_line_each_with_the_time_they_began(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    answer = {
        "sessionId": "session-1",
        "transcript": "Hello there. Hi.",
        "audioDurationMs": 9000,
        "turns": [
            {
                "turnId": "turn-1",
                "startMs": 0,
                "endMs": 2000,
                "transcript": "Hello there.",
                "speaker": "Speaker 1",
            },
            {
                "turnId": "turn-2",
                "startMs": 65000,
                "endMs": 9000,
                "transcript": "Hi.",
                "speaker": "Speaker 2",
            },
        ],
    }
    connector = muse(settings, answering(answer))
    source = sound_of(tmp_path)
    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=words_request(),
            artifact_dir=tmp_path / "job-1",
            inputs=(stage_sound(source),),
        )
    )

    polled = await connector.poll("job-1")
    assert polled.state.value == "completed"
    lines = str(polled.result["text"]).splitlines()
    assert lines == ["[0:00] Speaker 1: Hello there.", "[1:05] Speaker 2: Hi."]
    assert polled.result["duration_ms"] == 9000


async def test_one_turn_is_the_transcript_itself(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    answer = {
        "transcript": "Hello there.",
        "audioDurationMs": 2000,
        "turns": [
            {
                "turnId": "turn-1",
                "startMs": 0,
                "endMs": 2000,
                "transcript": "Hello there.",
                "speaker": "Speaker 1",
            }
        ],
    }
    connector = muse(settings, answering(answer))
    source = sound_of(tmp_path)
    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=words_request(),
            artifact_dir=tmp_path / "job-1",
            inputs=(stage_sound(source),),
        )
    )

    polled = await connector.poll("job-1")
    assert polled.result["text"] == "Hello there."


async def test_the_words_cost_the_sound_that_was_read(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    answer = {
        "transcript": "Hello there.",
        "audioDurationMs": 3_600_000,
        "turns": [],
    }
    connector = muse(settings, answering(answer))
    source = sound_of(tmp_path)
    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=words_request(),
            artifact_dir=tmp_path / "job-1",
            inputs=(stage_sound(source),),
        )
    )

    polled = await connector.poll("job-1")
    # An hour of sound at the price of the service.
    assert polled.usage_cost_ticks == usd_to_ticks(0.18)
    assert polled.provider_cost_in_usd_ticks == usd_to_ticks(0.18)
    assert polled.cost_source == "provider"
    # And half an hour is half the price.
    assert words_ticks(1_800_000) == usd_to_ticks(0.09)


async def test_a_refusal_of_the_service_is_a_refusal(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    """A content policy refusal goes the way every cloud refusal goes."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "the sound was refused",
                    "type": "policy",
                    "code": "content_policy_violation",
                }
            },
        )

    connector = muse(settings, handler)
    source = sound_of(tmp_path)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1",
                request=words_request(),
                artifact_dir=tmp_path / "job-1",
                inputs=(stage_sound(source),),
            )
        )

    assert caught.value.code == "connector_declined"
    # The short code is private: it goes to the refusal log of the
    # operator and nowhere else.
    assert caught.value.provider_refusal_code == "content_policy_violation"
    assert caught.value.public is False


async def test_a_key_that_is_refused_is_said_in_plain_words(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "no"}})

    connector = muse(settings, handler)
    source = sound_of(tmp_path)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1",
                request=words_request(),
                artifact_dir=tmp_path / "job-1",
                inputs=(stage_sound(source),),
            )
        )

    assert caught.value.code == "connector_unauthorized"


async def test_a_busy_service_is_said_in_plain_words(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "later"}})

    connector = muse(settings, handler)
    source = sound_of(tmp_path)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1",
                request=words_request(),
                artifact_dir=tmp_path / "job-1",
                inputs=(stage_sound(source),),
            )
        )

    assert caught.value.code == "connector_busy"


# --------------------------------------------------------------------------
# the words of the job
# --------------------------------------------------------------------------


async def test_the_words_are_kept_as_a_text_file_of_the_job(
    settings: Settings, tmp_path: Path, ffmpeg: FakeFfmpeg
) -> None:
    answer = {
        "transcript": "Hello there.",
        "audioDurationMs": 2000,
        "turns": [],
    }
    connector = muse(settings, answering(answer))
    source = sound_of(tmp_path)
    folder = tmp_path / "job-1"
    await connector.submit(
        SubmitContext(
            job_id="job-1",
            request=words_request(),
            artifact_dir=folder,
            inputs=(stage_sound(source),),
        )
    )

    destination = tmp_path / "fetched"
    fetched = await connector.fetch("job-1", {"text": "Hello there."}, destination)
    assert fetched.mime_types == ("text/plain",)
    assert len(fetched.files) == 1
    assert fetched.files[0].read_text(encoding="utf-8") == "Hello there."


def test_the_job_serves_its_words_and_text_file(client, settings: Settings) -> None:
    app = client.app
    job_id = "words-job"
    now = datetime.now(timezone.utc)
    app.state.jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="clean-voice",
            capability=TRANSCRIBE_CAPABILITY,
            connector_id="meta_muse",
            connector_kind=ConnectorKind.API,
            media_type=MediaType.AUDIO,
            state=JobState.COMPLETED,
            external_id=None,
            request={},
            result={"text": "Hello there."},
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=now,
            cancel_requested=False,
        )
    )
    incoming = settings.artifacts_root / job_id / ".incoming-words"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_text("Hello there.", encoding="utf-8")
    app.state.artifacts.create_owned_from_temp(
        job_id=job_id,
        temp_path=incoming,
        mime_type="text/plain",
        media_type=MediaType.TEXT,
        ordinal=0,
    )

    body = client.get(f"/api/jobs/{job_id}").json()
    assert body["text"] == "Hello there."
    artifact = body["artifacts"][0]
    assert artifact["media_type"] == "text"
    assert artifact["mime_type"] == "text/plain"
    assert artifact["thumbnail_url"] is None

    response = client.get(f"/api/jobs/{job_id}/artifacts/{artifact['artifact_id']}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text == "Hello there."


# --------------------------------------------------------------------------
# the service
# --------------------------------------------------------------------------


def test_the_words_are_not_offered_without_a_key(settings: Settings) -> None:
    """The service without a key is published, and it says why."""

    connector = MetaMuseConnector(
        settings=settings,
        client=make_client(answering()),
        enabled=True,
        ffmpeg="/usr/bin/ffmpeg",
    )
    spec = connector.spec
    capabilities = {item.id: item for item in spec.capabilities}

    assert TRANSCRIBE_CAPABILITY in capabilities
    assert capabilities[TRANSCRIBE_CAPABILITY].engines[0].id == TRANSCRIBE_ENGINE
    assert capabilities[TRANSCRIBE_CAPABILITY].media_type is MediaType.AUDIO
    # The screen greys the choice out, and the state says why.
    assert spec.key_present is False
    assert spec.configured is False
    assert spec.enabled is False
    assert spec.health is ConnectorState.NOT_SET_UP
    assert spec.health_reason == DISABLED_REASON


def test_the_service_says_what_the_words_cost(settings: Settings) -> None:
    connector = muse(settings, answering())
    capabilities = {item.id: item for item in connector.spec.capabilities}
    words = capabilities[TRANSCRIBE_CAPABILITY]

    assert words.models[0].id == TRANSCRIBE_MODEL
    assert words.prompt_required is False
    # The guard holds the price of the longest sound before it is sent.
    assert words.cost_formula is not None
    assert words.cost_formula.fixed_ticks_by_model[TRANSCRIBE_MODEL] == MAX_SOUND_TICKS
    assert MAX_SOUND_TICKS == usd_to_ticks(0.03)


def test_the_screen_offers_the_words_and_says_why_not() -> None:
    source = (
        Path(__file__).parents[2] / "studio_mac" / "web" / "clean-voice.js"
    ).read_text()

    assert "'Words'" in source
    assert "speech_to_text" in source
    # The reason names the service, and the name of the service is
    # never written in the screen.
    assert "Needs a " in source
    assert "service.label" in source
    assert "Words" in source
    assert "clean-voice-words-copy" in source
    assert "clean-voice-words-download" in source
    # The key is only there after the operator said so.
    assert "offbox_consent: consent" in source
