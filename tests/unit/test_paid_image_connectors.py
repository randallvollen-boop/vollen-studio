"""The two paid picture services: Meta Muse and Grok Imagine.

Every call is mocked at the HTTP layer: no test of this file ever reaches
the network. The tests say what the studio sends, what it reads back, and
what it says when the provider says no.

The two services are built like every other paid service of this studio: a
key and a switch, an off-box privacy class, and a request that the runner
only lets through when the operator agreed.
"""

from __future__ import annotations

import base64
import json
import struct
import zlib
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.config import Settings
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.meta_muse import MetaMuseConnector
from studio_mac.connectors.xai_grok import XaiGrokConnector, _aspect_ratio
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    JobInputRole,
    JobInputSource,
    JobSubmitRequest,
    PrivacyClass,
)
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import ArtifactsRepository, JobsRepository
from studio_mac.runner import JobRunner

PROMPT = "a quiet portrait in window light"
KEY = "a-key"
SECRET = "the-secret-key"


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


def picture(width: int = 8, height: int = 8) -> str:
    """A picture, as the provider sends it: base64."""

    return base64.b64encode(png_bytes(width, height)).decode("ascii")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings.from_env({"STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac")})


@pytest.fixture(autouse=True)
def no_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """No key on this Mac, unless a test brings one."""

    for name in ("MODEL_API_KEY", "XAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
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


def answering(picture_b64: str | None = None) -> Callable[[httpx.Request], httpx.Response]:
    """A provider that answers with a picture."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"data": [{"b64_json": picture_b64 or picture()}]}
        )

    return handler


def image_request(connector_id: str = "meta_muse", **overrides: Any) -> JobSubmitRequest:
    """The request of a picture that leaves this Mac."""

    fields: dict[str, Any] = {
        "tool_id": "quick",
        "connector_id": connector_id,
        "capability": "image_generation",
        "prompt": PROMPT,
        "engine_id": "default",
        "width": 1024,
        "height": 1024,
        "offbox_consent": True,
    }
    fields.update(overrides)
    return JobSubmitRequest(**fields)


def stage_references(artifact_dir: Path, count: int = 2) -> tuple[StagedInput, ...]:
    """The reference pictures the runner stages for a job."""

    artifact_dir.mkdir(parents=True, exist_ok=True)
    staged: list[StagedInput] = []
    for index in range(1, count + 1):
        path = artifact_dir / f"ref-{index}.png"
        path.write_bytes(png_bytes(4, 4))
        staged.append(
            StagedInput(
                role=(
                    JobInputRole.REFERENCE_IMAGE
                    if index == 1
                    else JobInputRole.REFERENCE_IMAGES
                ),
                source=JobInputSource.LIBRARY_ASSET,
                source_id=f"picture-{index}",
                artifact_id=None,
                ordinal=index,
                path=path,
                media_type="image",
                sha256="0" * 64,
            )
        )
    return tuple(staged)


def muse(settings: Settings, handler: Callable[[httpx.Request], httpx.Response]) -> MetaMuseConnector:
    """The Muse service, turned on."""

    return MetaMuseConnector(
        settings=settings,
        client=make_client(handler),
        api_key=KEY,
        enabled=True,
    )


def grok(settings: Settings, handler: Callable[[httpx.Request], httpx.Response]) -> XaiGrokConnector:
    """The Grok service, turned on."""

    return XaiGrokConnector(
        settings=settings,
        client=make_client(handler),
        api_key=KEY,
        enabled=True,
    )


# -- the switches ------------------------------------------------------------


def test_the_two_services_are_off_until_the_operator_turns_them_on(settings: Settings) -> None:
    for connector in (
        MetaMuseConnector(
            settings=settings, client=make_client(lambda request: httpx.Response(200))
        ),
        XaiGrokConnector(
            settings=settings, client=make_client(lambda request: httpx.Response(200))
        ),
    ):
        assert connector.spec.configured is False
        assert connector.spec.enabled is False
        assert connector.spec.health.value == "not_set_up"
        assert connector.spec.health_reason


def test_a_key_alone_is_not_enough(settings: Settings) -> None:
    connector = MetaMuseConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200)),
        api_key="a-key",
        enabled=False,
    )
    assert connector.spec.configured is False
    assert connector.spec.key_present is True


def test_a_switch_alone_is_not_enough(settings: Settings) -> None:
    connector = XaiGrokConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200)),
        api_key=None,
        enabled=True,
    )
    assert connector.spec.configured is False
    assert connector.spec.health.value == "not_set_up"


def test_a_key_and_a_switch_turn_the_service_on(settings: Settings) -> None:
    connector = XaiGrokConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200)),
        api_key="a-key",
        enabled=True,
    )
    assert connector.spec.configured is True
    assert connector.spec.enabled is True
    assert connector.spec.key_present is True
    assert connector.spec.health.value == "active"


async def test_a_service_that_is_off_refuses_the_call(
    settings: Settings, tmp_path: Path
) -> None:
    connector = MetaMuseConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200)),
        api_key=None,
        enabled=False,
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_not_configured"


def test_the_two_services_say_what_they_cost(settings: Settings) -> None:
    muse_spec = muse(settings, answering()).spec
    assert muse_spec.id == "meta_muse"
    assert muse_spec.label == "Muse (Meta)"
    # The service draws and reads: it says what both of them cost.
    assert muse_spec.cost_hint == "$0.01 per picture · $0.18 per hour of sound"
    grok_spec = grok(settings, answering()).spec
    assert grok_spec.id == "xai_grok"
    assert grok_spec.label == "Grok Imagine (xAI)"
    assert grok_spec.cost_hint == "$0.04 per picture"


def test_the_two_services_carry_three_reference_pictures_at_most(
    settings: Settings,
) -> None:
    muse_connector = muse(settings, answering())
    assert muse_connector.spec.capabilities[0].max_refs == 3
    assert muse_connector.spec.privacy_class is PrivacyClass.OFFBOX_MEDIA

    grok_connector = grok(settings, answering())
    capabilities = {item.id: item for item in grok_connector.spec.capabilities}
    assert capabilities["t2i"].max_refs == 0
    assert capabilities["edit"].max_refs == 3
    assert grok_connector.spec.privacy_class is PrivacyClass.OFFBOX_MEDIA


def test_bootstrap_picture_tools_list_enabled_muse(settings: Settings) -> None:
    app = create_app(settings=settings, connectors=[muse(settings, answering())])
    with TestClient(app) as client:
        body = client.get("/api/bootstrap").json()

    tools = {item["id"]: item for item in body["tools"]}
    assert "meta_muse" in tools["quick"]["connector_ids"]
    assert "meta_muse" in tools["photo-edits"]["connector_ids"]


async def test_a_t2i_muse_job_is_accepted_and_runs(settings: Settings) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": picture()}]})

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    connector = muse(settings, handler)
    registry = ConnectorRegistry([connector], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        record = await runner.submit(image_request(capability="t2i"))
        task = runner.task_for(record.job_id)
        assert task is not None
        await task

        finished = jobs.get(record.job_id)
        assert finished is not None
        assert finished.state.value == "completed"
        assert finished.capability == "t2i"
        assert seen and str(seen[0].url).endswith("/images/generations")
    finally:
        await runner.stop()
        conn.close()


# -- the Muse request --------------------------------------------------------


async def test_the_muse_request_from_words(settings: Settings, tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": picture()}]})

    connector = muse(settings, handler)
    await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("meta_muse"), artifact_dir=tmp_path
        )
    )

    request = seen[0]
    assert request.method == "POST"
    # The connection is pinned to the address that was checked: the name
    # of the provider is kept in the Host header.
    assert request.url.path == "/v1/images/generations"
    assert request.headers["host"] == "api.meta.ai"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["content-type"] == "application/json"
    body = json.loads(request.content)
    assert body == {
        "model": "muse-image-1.0",
        "prompt": PROMPT,
        "n": 1,
        "size": "1024x1024",
    }
    assert request.extensions["timeout"]["read"] == 1800.0


async def test_the_muse_request_with_reference_pictures(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": picture()}]})

    inputs = stage_references(tmp_path, 2)
    connector = muse(settings, handler)
    await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("meta_muse"), artifact_dir=tmp_path,
            inputs=inputs,
        )
    )

    request = seen[0]
    assert request.url.path == "/v1/images/edits"
    assert request.headers["host"] == "api.meta.ai"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.content
    assert b'name="model"' in body
    assert b"muse-image-1.0" in body
    assert b'name="prompt"' in body
    assert PROMPT.encode() in body
    assert b'name="n"' in body
    assert b'name="size"' in body
    assert b"1024x1024" in body
    # One field per reference picture, and the field is named "image".
    assert body.count(b'name="image"') == 2
    assert b"ref-1.png" in body
    assert b"ref-2.png" in body


async def test_the_muse_takes_three_reference_pictures_at_most(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": picture()}]})

    inputs = stage_references(tmp_path, 4)
    connector = muse(settings, handler)
    await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("meta_muse"), artifact_dir=tmp_path,
            inputs=inputs,
        )
    )
    assert seen[0].content.count(b'name="image"') == 3


# -- the Grok request --------------------------------------------------------


async def test_the_grok_request_from_words(settings: Settings, tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": picture()}]})

    connector = grok(settings, handler)
    await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("xai_grok"), artifact_dir=tmp_path
        )
    )

    request = seen[0]
    assert request.method == "POST"
    assert request.url.path == "/v1/images/generations"
    assert request.headers["host"] == "api.x.ai"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["content-type"] == "application/json"
    body = json.loads(request.content)
    assert body == {
        "model": "grok-imagine-image-2.0",
        "prompt": PROMPT,
        "n": 1,
        "response_format": "b64_json",
        "aspect_ratio": "1:1",
    }


async def test_the_grok_request_with_one_reference_picture(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": picture()}]})

    inputs = stage_references(tmp_path, 1)
    connector = grok(settings, handler)
    await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("xai_grok"), artifact_dir=tmp_path,
            inputs=inputs,
        )
    )

    request = seen[0]
    assert request.url.path == "/v1/images/edits"
    assert request.headers["host"] == "api.x.ai"
    assert request.headers["content-type"] == "application/json"
    body = json.loads(request.content)
    assert body["model"] == "grok-imagine-image-2.0"
    assert body["prompt"] == PROMPT
    assert body["n"] == 1
    assert body["response_format"] == "b64_json"
    # One reference travels as "image"; two or three travel as "images".
    assert "images" not in body
    assert body["image"]["url"].startswith("data:image/png;base64,")
    encoded = body["image"]["url"].split(",", 1)[1]
    assert base64.b64decode(encoded) == png_bytes(4, 4)


async def test_the_grok_request_with_several_reference_pictures(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"b64_json": picture()}]})

    inputs = stage_references(tmp_path, 3)
    connector = grok(settings, handler)
    await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("xai_grok"), artifact_dir=tmp_path,
            inputs=inputs,
        )
    )

    body = json.loads(seen[0].content)
    assert "image" not in body
    assert len(body["images"]) == 3
    for entry in body["images"]:
        assert entry["url"].startswith("data:image/png;base64,")


def test_the_shape_is_the_nearest_one_the_service_takes() -> None:
    assert _aspect_ratio(image_request(width=1024, height=1024)) == "1:1"
    assert _aspect_ratio(image_request(width=832, height=1216)) == "3:4"
    assert _aspect_ratio(image_request(width=1216, height=832)) == "4:3"
    assert _aspect_ratio(image_request(width=720, height=1280)) == "9:16"
    assert _aspect_ratio(image_request(width=1280, height=720)) == "16:9"
    assert _aspect_ratio(image_request(width=640, height=352)) == "16:9"
    assert _aspect_ratio(image_request(width=None, height=None)) == "1:1"


# -- the answers -------------------------------------------------------------


async def test_the_picture_is_decoded_and_written(
    settings: Settings, tmp_path: Path
) -> None:
    connector = muse(settings, answering())
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request(), artifact_dir=destination
        )
    )
    polled = await connector.poll(submitted.external_id)
    assert polled.state.value == "completed"
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), destination
    )
    assert len(fetched.files) == 1
    assert fetched.mime_types == ("image/png",)
    assert Path(fetched.files[0]).read_bytes() == png_bytes(8, 8)


async def test_the_grok_falls_back_to_the_address(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/images/generations":
            return httpx.Response(
                200,
                json={"data": [{"url": "https://images.example.com/picture.png"}]},
            )
        return httpx.Response(200, content=png_bytes(8, 8))

    connector = grok(settings, handler)
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("xai_grok"), artifact_dir=destination
        )
    )
    polled = await connector.poll(submitted.external_id)
    assert polled.state.value == "completed"
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), destination
    )
    assert Path(fetched.files[0]).read_bytes() == png_bytes(8, 8)


async def test_the_grok_refuses_an_address_that_is_not_https(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"data": [{"url": "http://images.example.com/picture.png"}]}
        )

    connector = grok(settings, handler)
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(
            job_id="job-1", request=image_request("xai_grok"), artifact_dir=destination
        )
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.fetch(submitted.external_id, {}, destination)
    assert caught.value.code == "connector_bad_response"


async def test_an_answer_without_a_picture_is_a_mistake(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"something": "else"})

    connector = muse(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "provider_schema_error"


# -- the refusals ------------------------------------------------------------


async def test_a_refused_key_says_so(settings: Settings, tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid api key"}})

    connector = muse(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_unauthorized"
    assert caught.value.status == 502
    assert "key" in caught.value.message.lower()


async def test_a_busy_service_says_so(settings: Settings, tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "slow down"}})

    connector = grok(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request("xai_grok"), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_busy"
    assert caught.value.status == 429


async def test_a_declined_picture_says_so_and_never_says_the_prompt(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": "content_policy_violation",
                    "message": f"the prompt {PROMPT} was refused",
                }
            },
        )

    connector = muse(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_declined"
    assert caught.value.status == 422
    assert PROMPT not in caught.value.message


async def test_a_service_that_is_too_slow_says_so(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow")

    connector = grok(settings, handler)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request("xai_grok"), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "connector_timeout"
    assert caught.value.status == 504


# -- the key and the consent ------------------------------------------------


async def test_the_key_is_never_in_a_log_or_in_an_answer(
    settings: Settings, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid api key"}})

    connector = MetaMuseConnector(
        settings=settings,
        client=make_client(handler),
        api_key=SECRET,
        enabled=True,
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request(), artifact_dir=tmp_path
            )
        )
    assert SECRET not in caught.value.message
    assert SECRET not in caught.value.body().message
    assert SECRET not in caplog.text


async def test_a_picture_that_leaves_the_mac_needs_consent(
    settings: Settings,
) -> None:
    """The off-box rule of this studio, unchanged: it asks every time."""

    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    connector = muse(settings, answering())
    registry = ConnectorRegistry([connector], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        request = image_request("meta_muse", offbox_consent=False)
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(request)
        assert caught.value.code == "offbox_consent_required"
        assert caught.value.status == 400
    finally:
        await runner.stop()
        conn.close()


# -- the Settings screen -----------------------------------------------------


def test_the_settings_show_a_card_for_both_services(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # This test is about provider cards, not a live local ComfyUI probe.
    monkeypatch.setattr(
        "studio_mac.machine_advice._comfy_facts",
        lambda _url, _timeout: (None, "", None, "other"),
    )
    connectors = [muse(settings, answering()), grok(settings, answering())]
    app = create_app(settings=settings, connectors=connectors)
    with TestClient(app) as client:
        body = client.get("/api/settings").json()
    cards = {item["id"]: item for item in body["services"]}
    assert "meta_muse" in cards
    assert "xai_grok" in cards
    assert cards["meta_muse"]["needs_key"] is True
    assert cards["xai_grok"]["needs_key"] is True
    assert cards["meta_muse"]["cost"] == "$0.01 per picture · $0.18 per hour of sound"
    assert cards["xai_grok"]["cost"] == "$0.04 per picture"
    fields = {item["name"]: item for item in cards["meta_muse"]["fields"]}
    assert fields["enabled"]["value"] is False
    assert fields["url"]["value"] == "https://api.meta.ai/v1"
    assert fields["model"]["value"] == "muse-image-1.0"
