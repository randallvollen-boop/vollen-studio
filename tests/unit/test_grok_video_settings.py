"""Grok Imagine video: the settings the provider documents, and no more.

Every provider answer here is synthetic and every call is mocked at the
HTTP layer: no test of this file ever reaches the network.

The rules under test are the ones of the manifest: a model may take
fewer pictures than the operation allows, and it may speak with only
some of the voices there are. A request that asks for more than the
model takes is refused before the job is made and before any money is
taken.
"""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from pydantic import ValidationError

from studio_mac.config import Settings
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    JobInput,
    JobInputRole,
    JobInputSource,
    JobSubmitRequest,
)
from studio_mac.providers import load_shipped_definitions
from studio_mac.providers.schema import ModelDefinition, ProviderDefinition
from studio_mac.registry import ConnectorRegistry, public_capability
from studio_mac.repositories import ArtifactsRepository, JobsRepository
from studio_mac.runner import JobRunner

KEY = "a-key"

#: The voices of the provider, by the names it knows them by.
VOICES = (
    "carina",
    "zagan",
    "helix",
    "orion",
    "luna",
    "iris",
    "altair",
    "zenith",
    "perseus",
    "helios",
    "lux",
    "kepler",
    "rigel",
    "cosmo",
    "celeste",
    "ursa",
    "sirius",
    "lumen",
    "castor",
    "naksh",
    "atlas",
    "ara",
    "eve",
    "leo",
    "rex",
    "sal",
)

#: The shapes the provider takes.
SHAPES = (
    "1:1",
    "16:9",
    "9:16",
    "4:3",
    "3:4",
    "3:2",
    "2:3",
    "21:9",
    "5:2",
)


# --------------------------------------------------------------------------
# the helpers
# --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """No name is ever looked up: the address of the provider is a fact."""

    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


def png_bytes(width: int = 2, height: int = 2) -> bytes:
    """A small valid picture, built without any library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x0c\x22\x38" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def xai_definition() -> ProviderDefinition:
    """The manifest of Grok Imagine, as it ships."""

    return next(item for item in load_shipped_definitions() if item.id == "xai_grok")


def operation_of(definition: ProviderDefinition, name: str) -> Any:
    """One operation of the manifest."""

    found = definition.operation(name)
    assert found is not None
    return found


def model_of(definition: ProviderDefinition, name: str, engine_id: str) -> Any:
    """One model of one operation of the manifest."""

    operation = operation_of(definition, name)
    found = [model for model in operation.models if model.engine_id == engine_id]
    assert found, f"no {engine_id} model in {name}"
    return found[0]


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _answering(
    seen: list[httpx.Request] | None = None,
) -> Callable[[httpx.Request], httpx.Response]:
    """A provider that takes the job and says nothing more."""

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, json={"request_id": "req-1"})

    return handler


def connector(
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
) -> DeclarativeHttpConnector:
    """The Grok service, turned on, with a key."""

    return DeclarativeHttpConnector(
        definition=xai_definition(),
        client=_client(handler or _answering()),
        api_key=KEY,
        custom=False,
    )


def refs_request(
    *,
    engine_id: str = "standard",
    pictures: int = 1,
    voices: list[str] | None = None,
    duration: int = 4,
    resolution: str = "480p",
) -> JobSubmitRequest:
    """A request for a clip made of reference pictures."""

    return JobSubmitRequest(
        tool_id="animate",
        connector_id="xai_grok",
        capability="refs",
        prompt="the same person walks through a garden",
        engine_id=engine_id,
        video_duration_s=duration,
        video_resolution=resolution,
        video_voices=voices,
        offbox_consent=True,
        inputs=[
            JobInput(
                role=JobInputRole.REFERENCE_IMAGES,
                source=JobInputSource.LIBRARY_ASSET,
                id=f"picture-{number}",
            )
            for number in range(pictures)
        ],
    )


def staged_pictures(folder: Path, count: int) -> tuple[StagedInput, ...]:
    """The pictures of a reference clip, staged and ready to be sent."""

    staged: list[StagedInput] = []
    for number in range(count):
        path = folder / f"picture-{number}.png"
        path.write_bytes(png_bytes())
        staged.append(
            StagedInput(
                role=JobInputRole.REFERENCE_IMAGES,
                source=JobInputSource.UPLOAD,
                source_id=f"picture-{number}",
                artifact_id=None,
                ordinal=number,
                path=path,
                media_type="image",
                sha256="0" * 64,
            )
        )
    return tuple(staged)


def runner_over(
    settings: Settings, service: DeclarativeHttpConnector
) -> tuple[JobRunner, Any]:
    """A runner over a temporary database, with Grok in it."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    registry = ConnectorRegistry([service], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
    )
    return runner, conn


# --------------------------------------------------------------------------
# the manifest
# --------------------------------------------------------------------------


def test_the_manifest_says_what_the_provider_documents() -> None:
    """The Grok video settings are the ones of the provider's own page."""

    definition = xai_definition()

    # A clip from words: the nine shapes, and a soundtrack of its own.
    for engine in ("lite", "standard"):
        model = model_of(definition, "t2v", engine)
        assert tuple(model.aspect_ratios) == SHAPES
        assert model.sound_choice is True
    template = operation_of(definition, "t2v").request_template
    assert template["aspect_ratio"] == "{aspect_ratio}"
    assert template["generate_audio"] == "{sound}"

    # A clip from a picture: the same soundtrack, and no shape of its
    # own: the provider ignores the shape when it is given a picture.
    assert operation_of(definition, "i2v").request_template["generate_audio"] == (
        "{sound}"
    )
    assert "aspect_ratio" not in operation_of(
        definition, "first_last"
    ).request_template

    # The reference clip: the standard model takes fourteen pictures and
    # three voices, the classic one seven pictures and no voice.
    standard = model_of(definition, "refs", "standard")
    classic = model_of(definition, "refs", "classic")
    assert standard.max_reference_images == 14
    assert standard.max_voices == 3
    assert tuple(standard.voices) == VOICES
    assert classic.max_reference_images == 7
    assert tuple(classic.voices) == ()
    assert classic.max_voices == 0
    for model in (standard, classic):
        assert tuple(model.aspect_ratios) == SHAPES
        assert model.prompt_reference_style == "zero_tags"
    assert standard.request_template is not None
    assert standard.request_template["reference_audios"] == "{voices}"
    assert standard.request_template["aspect_ratio"] == "{aspect_ratio}"
    assert classic.request_template is not None
    assert "reference_audios" not in classic.request_template

    # The lengths of a reference clip: fifteen seconds on the standard
    # model, ten on the classic one.
    assert tuple(standard.durations_s) == tuple(range(1, 16))
    assert tuple(classic.durations_s) == tuple(range(1, 11))
    for model in (standard, classic):
        assert tuple(model.resolutions) == ("480p", "720p")

    # The operation takes as many pictures as the loosest model.
    binding = operation_of(definition, "refs").inputs[0]
    assert binding.max_count == 14


def test_the_restyle_clip_follows_the_length_of_its_source() -> None:
    """A restyle has no length of its own, and no shape above 720p."""

    definition = xai_definition()
    model = model_of(definition, "restyle", "standard")

    assert tuple(model.durations_s) == ()
    assert tuple(model.resolutions) == ("480p", "720p")
    binding = operation_of(definition, "restyle").inputs[0]
    assert binding.max_seconds == 8.7


def test_every_model_and_shape_offered_has_a_price() -> None:
    """A clip without a price may not be made: the limits cannot hold it."""

    definition = xai_definition()
    for operation in definition.operations:
        if operation.cost_model is None:
            continue
        rates = operation.cost_model.ticks_per_second_by_model_resolution
        for model in operation.models:
            assert model.id in rates, f"{model.id} has no price"
            for resolution in model.resolutions:
                assert resolution in rates[model.id], (
                    f"{model.id} at {resolution} has no price"
                )


def test_the_registry_publishes_the_choices_of_every_model() -> None:
    """The screen reads the voices and the cap of a model from here."""

    service = connector()
    capability = next(
        item for item in service.spec.capabilities if item.id == "refs"
    )
    public = public_capability(capability)
    models = {model.engine_id: model for model in public.models}

    assert models["standard"].voices == list(VOICES)
    assert models["standard"].max_voices == 3
    assert models["standard"].max_reference_images == 14
    assert models["standard"].prompt_reference_style == "zero_tags"
    assert models["classic"].voices == []
    assert models["classic"].max_voices == 0
    assert models["classic"].max_reference_images == 7


# --------------------------------------------------------------------------
# the schema
# --------------------------------------------------------------------------


def test_the_schema_takes_the_new_fields_and_refuses_the_rest() -> None:
    """A model may say how many pictures it takes and which voices it has."""

    model = ModelDefinition(
        id="fixture-video",
        engine_id="default",
        max_reference_images=14,
        voices=("eve", "leo"),
        max_voices=2,
        prompt_reference_style="zero_tags",
    )
    assert model.max_reference_images == 14
    assert model.voices == ("eve", "leo")
    assert model.max_voices == 2

    with pytest.raises(ValidationError):
        ModelDefinition(
            id="fixture-video", engine_id="default", max_reference_images=0
        )
    with pytest.raises(ValidationError):
        ModelDefinition(id="fixture-video", engine_id="default", voices=("Eve",))
    with pytest.raises(ValidationError):
        ModelDefinition(
            id="fixture-video",
            engine_id="default",
            voices=("eve",),
            max_voices=2,
        )
    with pytest.raises(ValidationError):
        ModelDefinition(id="fixture-video", engine_id="default", max_voices=4)


def test_the_request_takes_three_voices_and_no_more() -> None:
    """A clip may name three voices, and each one has a plain name."""

    request = JobSubmitRequest(
        tool_id="animate",
        connector_id="xai_grok",
        capability="refs",
        prompt="a woman walks",
        engine_id="standard",
        video_voices=["eve", "leo", "rex"],
    )
    assert request.video_voices == ["eve", "leo", "rex"]

    with pytest.raises(ValidationError):
        JobSubmitRequest(
            tool_id="animate",
            connector_id="xai_grok",
            capability="refs",
            prompt="a woman walks",
            engine_id="standard",
            video_voices=["eve", "leo", "rex", "sal"],
        )
    with pytest.raises(ValidationError):
        JobSubmitRequest(
            tool_id="animate",
            connector_id="xai_grok",
            capability="refs",
            prompt="a woman walks",
            engine_id="standard",
            video_voices=["Eve"],
        )


# --------------------------------------------------------------------------
# the body that is sent
# --------------------------------------------------------------------------


async def test_the_voices_are_sent_as_the_provider_wants_them(
    tmp_path: Path,
) -> None:
    """The chosen voices ride the request, in the order they were chosen."""

    seen: list[httpx.Request] = []
    service = connector(_answering(seen))
    request = refs_request(pictures=2, voices=["eve", "leo"])
    inputs = staged_pictures(tmp_path, 2)

    await service.submit(SubmitContext("job", request, tmp_path, inputs))

    body = json.loads(seen[0].content)
    assert body["reference_audios"] == [
        {"voice_id": "eve"},
        {"voice_id": "leo"},
    ]


async def test_a_clip_with_no_voice_sends_no_voice_at_all(tmp_path: Path) -> None:
    """The key is dropped: an empty list is not sent."""

    seen: list[httpx.Request] = []
    service = connector(_answering(seen))
    request = refs_request()
    inputs = staged_pictures(tmp_path, 1)

    await service.submit(SubmitContext("job", request, tmp_path, inputs))

    body = json.loads(seen[0].content)
    assert "reference_audios" not in body


# --------------------------------------------------------------------------
# the refusals
# --------------------------------------------------------------------------


async def test_the_runner_refuses_what_the_model_does_not_take(
    settings: Settings,
) -> None:
    """The cap of the model and its voices are held to before the job."""

    seen: list[httpx.Request] = []
    service = connector(_answering(seen))
    runner, conn = runner_over(settings, service)
    await runner.start()
    try:
        # A voice the model does not speak with.
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(refs_request(voices=["nobody"]))
        assert caught.value.code == "invalid_request"
        assert caught.value.field == "video_voices"

        # A voice on a model that has none: the model takes no voice at
        # all, and one voice is already too many.
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(refs_request(engine_id="classic", voices=["eve"]))
        assert caught.value.code == "invalid_request"
        assert caught.value.field == "video_voices"

        # More pictures than the model takes.
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(refs_request(pictures=15))
        assert caught.value.code == "reference_count"

        with pytest.raises(StudioMacError) as caught:
            await runner.submit(refs_request(engine_id="classic", pictures=8))
        assert caught.value.code == "reference_count"

        assert not seen
    finally:
        await runner.stop()
        conn.close()


async def test_a_reference_clip_of_eleven_seconds_is_refused(
    tmp_path: Path,
) -> None:
    """The classic model makes ten seconds at most."""

    seen: list[httpx.Request] = []
    service = connector(_answering(seen))
    request = refs_request(engine_id="classic", duration=11)
    inputs = staged_pictures(tmp_path, 1)

    with pytest.raises(StudioMacError) as caught:
        await service.submit(SubmitContext("job", request, tmp_path, inputs))

    assert caught.value.code == "invalid_request"
    assert caught.value.field == "video_duration_s"
    assert not seen
