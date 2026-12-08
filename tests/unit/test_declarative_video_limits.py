"""A clip that is longer than a service takes is shortened before it is sent.

The restyle of Grok takes the first 8.7 seconds of a clip.  A longer clip
is cut here, in the folder of the job: the file the operator picked is
never touched, and the service receives the bytes of the shortened clip.

Every provider answer in this module is synthetic.  No test here can make a
real provider or network call.
"""

from __future__ import annotations

import base64
import json
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from studio_mac.connectors.base import SubmitContext
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.ffmpeg_tools import ffmpeg_binary, probe_video
from studio_mac.models import JobInputRole, JobState, JobSubmitRequest, Operation
from studio_mac.providers.schema import ProviderDefinition

from test_declarative_providers import (
    _connector,
    _definition,
    _document,
    _provider_input,
    _public_dns,
    _request,
    _xai_definition,
)

FFMPEG = ffmpeg_binary()

#: The limit the restyle of Grok takes.
LIMIT_S = 8.7

#: The clip the provider sends back when it is asked for one.
VIDEO = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32

needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="no ffmpeg on this machine")


# -- the pieces ---------------------------------------------------------------


def _clip(path: Path, seconds: float, rate: str = "25") -> Path:
    """A synthetic clip of a known length, with a sound track."""

    args = [
        FFMPEG,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size=64x64:rate={rate}:duration={seconds}",
        "-f",
        "lavfi",
        "-i",
        f"sine=duration={seconds}",
        "-shortest",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        str(path),
    ]
    subprocess.run(args, check=True)
    return path


def _grok_handler(
    seen: list[httpx.Request],
) -> Callable[[httpx.Request], httpx.Response]:
    """The answers of Grok: the name of the work, then the finished clip."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        host = request.headers.get("host", "").split(":", 1)[0]
        if host == "vidgen.x.ai":
            return httpx.Response(
                200, content=VIDEO, headers={"Content-Type": "video/mp4"}
            )
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "req-1"})
        return httpx.Response(
            200,
            json={
                "status": "done",
                "model": "grok-imagine-video",
                "video": {"url": "https://vidgen.x.ai/out.mp4"},
            },
        )

    return handler


def _restyle_request() -> JobSubmitRequest:
    """A restyle of a clip, as the operator asks for it."""

    return JobSubmitRequest(
        tool_id="animate",
        connector_id="xai_grok",
        capability=Operation.RESTYLE,
        prompt="paint it like a watercolour",
        engine_id="standard",
        video_resolution="720p",
        offbox_consent=True,
    )


def _sent_clip(seen: list[httpx.Request]) -> bytes:
    """The bytes of the clip the service was sent."""

    assert seen, "the service was never asked"
    body = json.loads(seen[0].content)
    address = str(body["video"]["url"])
    assert address.startswith("data:video/mp4;base64,")
    return base64.b64decode(address.split(",", 1)[1])


async def _length_of(raw: bytes, folder: Path) -> float:
    """The length of the clip the service was sent, in seconds."""

    path = folder / "sent.mp4"
    path.write_bytes(raw)
    probe = await probe_video(path)
    assert probe is not None and probe.duration_ms is not None
    return float(probe.duration_ms) / 1000.0


# -- the manifest -------------------------------------------------------------


def test_the_restyle_takes_less_than_the_extend() -> None:
    """The restyle of Grok takes a shorter clip than the extend does."""

    definition = _xai_definition()
    restyle = next(
        item for item in definition.operations if item.operation.value == "restyle"
    )
    extend = next(
        item for item in definition.operations if item.operation.value == "extend"
    )
    assert restyle.inputs[0].max_seconds == 8.7
    assert extend.inputs[0].max_seconds == 15


# -- the shortened clip -------------------------------------------------------


@needs_ffmpeg
@pytest.mark.parametrize("rate", ["24", "25", "30000/1001", "30"])
async def test_an_overlong_clip_is_shortened_before_it_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rate: str
) -> None:
    """A clip longer than the limit is cut, and the cut one is sent."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    job = tmp_path / "job"
    job.mkdir()
    clip = _clip(job / "source_video-001.mp4", 13, rate)
    before = clip.read_bytes()

    connector = _connector(_xai_definition(), _grok_handler(seen), custom=False)
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=13.0),
    )
    submitted = await connector.submit(
        SubmitContext("job", _restyle_request(), job, inputs)
    )

    sent = _sent_clip(seen)
    assert sent != before
    seconds = await _length_of(sent, tmp_path)
    assert seconds <= LIMIT_S
    assert seconds >= LIMIT_S - 1.0
    # The clip the operator picked is not touched: the cut one is a new
    # file beside it in the folder of the job.
    assert clip.read_bytes() == before
    assert sorted(path.name for path in job.glob("*.mp4")) == [
        "source_video-001-short.mp4",
        "source_video-001.mp4",
    ]

    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.COMPLETED
    assert polled.result is not None
    assert polled.result["note"] == "The clip was shortened to 8.7 s."


@needs_ffmpeg
async def test_a_clip_within_the_limit_is_sent_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clip that is short enough is sent whole, and nothing is said."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    job = tmp_path / "job"
    job.mkdir()
    clip = _clip(job / "source_video-001.mp4", 3)
    before = clip.read_bytes()

    connector = _connector(_xai_definition(), _grok_handler(seen), custom=False)
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=3.0),
    )
    submitted = await connector.submit(
        SubmitContext("job", _restyle_request(), job, inputs)
    )

    assert _sent_clip(seen) == before
    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.COMPLETED
    assert polled.result is not None
    assert "note" not in polled.result


@needs_ffmpeg
async def test_a_clip_at_the_limit_is_sent_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clip of exactly the limit is not touched."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    job = tmp_path / "job"
    job.mkdir()
    clip = _clip(job / "source_video-001.mp4", 8.7, "30")
    before = clip.read_bytes()

    connector = _connector(_xai_definition(), _grok_handler(seen), custom=False)
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=8.7),
    )
    submitted = await connector.submit(
        SubmitContext("job", _restyle_request(), job, inputs)
    )

    assert _sent_clip(seen) == before
    polled = await connector.poll(submitted.external_id)
    assert polled.result is not None
    assert "note" not in polled.result


@needs_ffmpeg
async def test_a_clip_without_a_written_length_is_measured_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clip whose length was never written down is measured, then cut."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    job = tmp_path / "job"
    job.mkdir()
    clip = _clip(job / "source_video-001.mp4", 13)
    before = clip.read_bytes()

    connector = _connector(_xai_definition(), _grok_handler(seen), custom=False)
    inputs = (_provider_input(clip, JobInputRole.SOURCE_VIDEO, 1),)
    submitted = await connector.submit(
        SubmitContext("job", _restyle_request(), job, inputs)
    )

    sent = _sent_clip(seen)
    assert sent != before
    seconds = await _length_of(sent, tmp_path)
    assert seconds <= LIMIT_S
    assert clip.read_bytes() == before

    polled = await connector.poll(submitted.external_id)
    assert polled.result is not None
    assert polled.result["note"] == "The clip was shortened to 8.7 s."


@needs_ffmpeg
async def test_the_note_is_kept_when_the_answer_is_the_clip_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line about the shortened clip is kept in every kind of answer."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    job = tmp_path / "job"
    job.mkdir()
    clip = _clip(job / "source_video-001.mp4", 13)

    connector = _connector(_xai_definition(), _grok_handler(seen), custom=False)
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=13.0),
    )
    submitted = await connector.submit(
        SubmitContext("job", _restyle_request(), job, inputs)
    )
    # The answer is already on the disk: the clip itself is the answer.
    (job / ".incoming-0.mp4").write_bytes(VIDEO)
    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.COMPLETED
    assert polled.result is not None
    assert polled.result["note"] == "The clip was shortened to 8.7 s."


@needs_ffmpeg
async def test_the_note_is_kept_in_the_fetched_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line about the shortened clip is kept in the result that is fetched."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    job = tmp_path / "job"
    job.mkdir()
    clip = _clip(job / "source_video-001.mp4", 13)

    connector = _connector(_xai_definition(), _grok_handler(seen), custom=False)
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=13.0),
    )
    submitted = await connector.submit(
        SubmitContext("job", _restyle_request(), job, inputs)
    )
    polled = await connector.poll(submitted.external_id)
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), tmp_path
    )
    assert fetched.result["note"] == "The clip was shortened to 8.7 s."


# -- the address of the clip --------------------------------------------------


def _address_definition() -> ProviderDefinition:
    """A provider that wants the address of the clip, not its bytes."""

    operation = dict(_document()["operations"][0])
    operation["operation"] = "restyle"
    operation["inputs"] = [
        {
            "role": "source_video",
            "required": True,
            "max_count": 1,
            "max_seconds": 8.7,
            "normalize_image": "preserve",
        }
    ]
    operation["request_template"] = {
        "model": "{model}",
        "prompt": "{prompt}",
        "video": {"url": "{input.source_video.https_url}"},
    }
    return _definition(operations=[operation])


def _address_request() -> JobSubmitRequest:
    """A restyle, asked for the way the fixture provider names it."""

    return JobSubmitRequest(
        tool_id="animate",
        connector_id="fixture_provider",
        capability=Operation.RESTYLE,
        prompt="paint it like a watercolour",
        engine_id="default",
        video_resolution="480p",
        offbox_consent=True,
    )


@needs_ffmpeg
async def test_the_address_of_the_whole_clip_is_not_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cut clip has no address: the whole one is never sent."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "req-1"})

    job = tmp_path / "job"
    job.mkdir()
    clip = _clip(job / "source_video-001.mp4", 13)

    connector = _connector(_address_definition(), handler)
    staged = _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=13.0)
    inputs = (
        replace(staged, source_url="https://clips.example/whole.mp4"),
    )

    with pytest.raises(StudioMacError) as raised:
        await connector.submit(
            SubmitContext("job", _address_request(), job, inputs)
        )
    assert raised.value.code == "invalid_request"
    # The service was never asked, and the whole clip was never sent.
    assert not seen


# -- the words of an ordinary failure -----------------------------------------


def _failure_handler(
    seen: list[httpx.Request], document: dict[str, Any]
) -> Callable[[httpx.Request], httpx.Response]:
    """The answers of a provider whose job fails."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"id": "req-1"})
        return httpx.Response(200, json=document)

    return handler


async def _failed_poll(
    document: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    """The answer of a poll whose job failed with the given words."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    connector = _connector(_definition(), _failure_handler(seen, document))
    submitted = await connector.submit(
        SubmitContext("job", _request(), tmp_path, ())
    )
    return await connector.poll(submitted.external_id)


@pytest.mark.parametrize(
    "document",
    [
        {"status": "failed", "error": {"message": "the clip was too long"}},
        {"status": "failed", "error": "the clip was too long"},
        {"status": "failed", "failure_reason": "the clip was too long"},
        {"status": "failed", "message": "the clip was too long"},
    ],
)
async def test_the_words_of_an_ordinary_failure_are_shown(
    document: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the provider said is shown, in the words of the provider."""

    polled = await _failed_poll(document, tmp_path, monkeypatch)
    assert polled.state is JobState.FAILED
    assert polled.error_code == "video_failed"
    assert polled.error_message == "Fixture provider said: the clip was too long"


@pytest.mark.parametrize(
    "document",
    [
        {"status": "failed", "error": {"code": "unknown"}, "message": "the clip was too long"},
        {"status": "failed", "error": ["the clip was too long"], "message": "the clip was too long"},
        {"status": "failed", "error": {}, "message": "the clip was too long"},
    ],
)
async def test_a_word_that_is_not_a_sentence_is_passed_by(
    document: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A list or a map says nothing that may be shown, and is passed by."""

    polled = await _failed_poll(document, tmp_path, monkeypatch)
    assert polled.error_message == "Fixture provider said: the clip was too long"


async def test_a_failure_without_words_says_the_friendly_thing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure the provider says nothing about keeps the old words."""

    polled = await _failed_poll({"status": "failed"}, tmp_path, monkeypatch)
    assert polled.error_code == "video_failed"
    assert polled.error_message == friendly_message("video_failed")


async def test_the_words_of_a_failure_are_not_too_long(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole line is cut at 300 characters."""

    polled = await _failed_poll(
        {"status": "failed", "error": {"message": "x" * 500}},
        tmp_path,
        monkeypatch,
    )
    assert polled.error_message is not None
    assert len(polled.error_message) == 300
    assert polled.error_message.startswith("Fixture provider said: ")


@needs_ffmpeg
async def test_the_end_of_an_overlong_clip_may_be_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep the end: the last seconds are sent, not the first ones."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []
    job = tmp_path / "job"
    job.mkdir()
    clip = job / "source_video-001.mp4"
    # Red for the first 3 s, blue for the last 10 s.
    subprocess.run(
        [ffmpeg_binary(), "-v", "error", "-y",
         "-f", "lavfi", "-i", "color=red:s=64x64:r=25:d=3",
         "-f", "lavfi", "-i", "color=blue:s=64x64:r=25:d=10",
         "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
        check=True,
    )
    connector = _connector(_xai_definition(), _grok_handler(seen), custom=False)
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=13.0),
    )
    request = _restyle_request().model_copy(update={"clip_keep": "end"})
    submitted = await connector.submit(SubmitContext("job", request, job, inputs))

    sent = tmp_path / "kept-end.mp4"
    sent.write_bytes(_sent_clip(seen))
    first = subprocess.run(
        [ffmpeg_binary(), "-v", "error", "-i", str(sent), "-frames:v", "1",
         "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True,
    ).stdout
    red, _green, blue = first[0], first[1], first[2]
    assert blue > red, "the kept part should be the blue end, not the red start"
    assert await _length_of(_sent_clip(seen), tmp_path) <= LIMIT_S
    polled = await connector.poll(submitted.external_id)
    assert polled.result is not None
    assert polled.result["note"] == "The clip was shortened to its last 8.7 s."
