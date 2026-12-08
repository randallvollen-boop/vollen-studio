"""The paid services: off until they are turned on, and honest about it.

The provider schemas were never established, so the request and the answer
are read in ONE function each, and those functions carry the marker that
says so. Replacing them is the whole job of verifying a provider.
"""

from __future__ import annotations

import base64
import inspect
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from studio_mac.config import Settings
from studio_mac.connectors.base import SubmitContext
from studio_mac.connectors.browser_upscale import BrowserUpscaleConnector
from studio_mac.connectors.gemini_image import (
    GeminiImageConnector,
    _build_assumed_gemini_request,
    _parse_assumed_gemini_response,
)
from studio_mac.connectors.meta_muse import (
    MetaMuseConnector,
    _build_assumed_muse_edit_fields,
    _build_assumed_muse_request,
    _parse_assumed_muse_response,
)
from studio_mac.connectors.minimax_image import (
    MiniMaxImageConnector,
    _build_assumed_minimax_request,
    _parse_assumed_minimax_response,
)
from studio_mac.connectors.seedance import (
    SeedanceConnector,
    _build_assumed_seedance_request,
    _parse_assumed_seedance_response,
)
from studio_mac.connectors.xai_grok import (
    XaiGrokConnector,
    _build_assumed_grok_edit_request,
    _build_assumed_grok_request,
    _parse_assumed_grok_response,
)
from studio_mac.errors import StudioMacError
from studio_mac.models import JobSubmitRequest
from studio_mac.safe_http import ResponseTooLarge, pinned_send

MARKER = "ASSUMED PROVIDER SCHEMA"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings.from_env({"STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac")})


@pytest.fixture(autouse=True)
def no_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """No key on this Mac, unless a test brings one."""

    for name in (
        "MINIMAX_IMAGE_API_KEY",
        "GEMINI_API_KEY",
        "MODEL_API_KEY",
        "SEEDANCE_API_KEY",
        "XAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    # Every call goes through the safe http of this product: the name is
    # resolved again for every request, and every answer is looked at.
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def image_request() -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="quick",
        connector_id="minimax_image",
        capability="image_generation",
        prompt="a quiet portrait in window light",
        engine_id="default",
        width=1024,
        height=1024,
        seed=1234,
        offbox_consent=True,
    )


def video_request() -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="quick",
        connector_id="seedance",
        capability="video_generation",
        prompt="a quiet street in the rain",
        engine_id="default",
        offbox_consent=True,
    )


# -- the assumed schemas -----------------------------------------------------


def test_every_assumed_function_carries_the_marker() -> None:
    for function in (
        _build_assumed_minimax_request,
        _parse_assumed_minimax_response,
        _build_assumed_gemini_request,
        _parse_assumed_gemini_response,
        _build_assumed_muse_request,
        _build_assumed_muse_edit_fields,
        _parse_assumed_muse_response,
        _build_assumed_grok_request,
        _build_assumed_grok_edit_request,
        _parse_assumed_grok_response,
        _build_assumed_seedance_request,
        _parse_assumed_seedance_response,
    ):
        assert MARKER in inspect.getsource(function)


def test_the_assumed_requests_carry_the_prompt() -> None:
    body = _build_assumed_minimax_request(image_request(), MiniMaxImageConnector.MODEL)
    assert body["prompt"] == "a quiet portrait in window light"
    assert body["model"] == MiniMaxImageConnector.MODEL
    assert body["size"] == "1024x1024"

    body = _build_assumed_gemini_request(image_request(), GeminiImageConnector.MODEL)
    assert body["contents"][0]["parts"][0]["text"] == "a quiet portrait in window light"

    body = _build_assumed_muse_request(image_request(), MetaMuseConnector.MODEL)
    assert body["prompt"] == "a quiet portrait in window light"
    assert body["model"] == MetaMuseConnector.MODEL

    fields = _build_assumed_muse_edit_fields(image_request(), MetaMuseConnector.MODEL)
    assert fields["prompt"] == "a quiet portrait in window light"

    body = _build_assumed_grok_request(image_request(), XaiGrokConnector.MODEL)
    assert body["prompt"] == "a quiet portrait in window light"
    assert body["model"] == XaiGrokConnector.MODEL

    body = _build_assumed_seedance_request(video_request(), SeedanceConnector.MODEL)
    assert body["prompt"] == "a quiet street in the rain"
    assert body["model"] == SeedanceConnector.MODEL


def test_the_assumed_answers_are_read_in_one_place() -> None:
    picture = base64.b64encode(b"the picture").decode("ascii")
    assert _parse_assumed_minimax_response({"data": [{"b64_json": picture}]}) == picture
    assert _parse_assumed_seedance_response({"data": [{"b64_json": picture}]}) == picture
    assert _parse_assumed_muse_response({"data": [{"b64_json": picture}]}) == picture
    assert _parse_assumed_grok_response({"data": [{"b64_json": picture}]}) == (
        "b64",
        picture,
    )
    assert (
        _parse_assumed_gemini_response(
            {
                "candidates": [
                    {"content": {"parts": [{"inlineData": {"data": picture}}]}}
                ]
            }
        )
        == picture
    )


def test_an_answer_without_a_picture_is_a_mistake() -> None:
    for parser in (
        _parse_assumed_minimax_response,
        _parse_assumed_seedance_response,
        _parse_assumed_muse_response,
        _parse_assumed_grok_response,
    ):
        with pytest.raises(ValueError):
            parser({"data": []})
    with pytest.raises(ValueError):
        _parse_assumed_gemini_response({"candidates": []})


# -- the switches ------------------------------------------------------------


def test_the_picture_services_are_off_by_default(settings: Settings) -> None:
    for connector in (
        MiniMaxImageConnector(
            settings=settings, client=make_client(lambda request: httpx.Response(200))
        ),
        GeminiImageConnector(
            settings=settings, client=make_client(lambda request: httpx.Response(200))
        ),
        MetaMuseConnector(
            settings=settings, client=make_client(lambda request: httpx.Response(200))
        ),
        XaiGrokConnector(
            settings=settings, client=make_client(lambda request: httpx.Response(200))
        ),
        SeedanceConnector(
            settings=settings, client=make_client(lambda request: httpx.Response(200))
        ),
    ):
        assert connector.spec.configured is False
        assert connector.spec.enabled is False
        assert connector.spec.health.value == "not_set_up"
        assert connector.spec.health_reason


def test_a_key_alone_is_not_enough(settings: Settings) -> None:
    connector = MiniMaxImageConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200)),
        api_key="a-key",
        enabled=False,
    )
    assert connector.spec.configured is False
    assert connector.spec.key_present is True


def test_a_switch_alone_is_not_enough(settings: Settings) -> None:
    connector = MiniMaxImageConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200)),
        api_key=None,
        enabled=True,
    )
    assert connector.spec.configured is False
    assert connector.spec.health.value == "not_set_up"


def test_a_key_and_a_switch_turn_the_service_on(settings: Settings) -> None:
    connector = MiniMaxImageConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200)),
        api_key="a-key",
        enabled=True,
    )
    assert connector.spec.configured is True
    assert connector.spec.enabled is True
    assert connector.spec.key_present is True
    assert connector.spec.health.value == "active"


async def test_a_service_that_is_off_refuses_the_call(settings: Settings, tmp_path: Path) -> None:
    connector = MiniMaxImageConnector(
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


# -- one round trip ----------------------------------------------------------


async def test_the_picture_service_answers_with_a_picture(
    settings: Settings, tmp_path: Path
) -> None:
    picture = base64.b64encode(b"the picture").decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"b64_json": picture}]})

    connector = MiniMaxImageConnector(
        settings=settings,
        client=make_client(handler),
        api_key="a-key",
        enabled=True,
    )
    destination = tmp_path / "job-1"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(job_id="job-1", request=image_request(), artifact_dir=destination)
    )
    polled = await connector.poll(submitted.external_id)
    assert polled.state.value == "completed"
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), destination
    )
    assert len(fetched.files) == 1
    assert Path(fetched.files[0]).read_bytes() == b"the picture"


async def test_the_video_service_answers_with_a_clip(
    settings: Settings, tmp_path: Path
) -> None:
    clip = base64.b64encode(b"the clip").decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"b64_json": clip}]})

    connector = SeedanceConnector(
        settings=settings,
        client=make_client(handler),
        api_key="a-key",
        enabled=True,
    )
    destination = tmp_path / "job-2"
    destination.mkdir(parents=True, exist_ok=True)
    submitted = await connector.submit(
        SubmitContext(job_id="job-2", request=video_request(), artifact_dir=destination)
    )
    polled = await connector.poll(submitted.external_id)
    assert polled.state.value == "completed"
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), destination
    )
    assert fetched.mime_types == ("video/mp4",)
    assert Path(fetched.files[0]).read_bytes() == b"the clip"


async def test_every_imperative_cloud_request_is_dns_checked_and_pinned(
    settings: Settings, tmp_path: Path
) -> None:
    """All non-local picture/video connectors use the shared safe HTTP path."""

    picture = base64.b64encode(b"the picture").decode("ascii")
    cases = (
        (
            MiniMaxImageConnector,
            image_request(),
            {"data": [{"b64_json": picture}]},
            "api.minimax.io",
            "authorization",
        ),
        (
            GeminiImageConnector,
            image_request(),
            {
                "candidates": [
                    {"content": {"parts": [{"inlineData": {"data": picture}}]}}
                ]
            },
            "generativelanguage.googleapis.com",
            "x-goog-api-key",
        ),
        (
            MetaMuseConnector,
            image_request(),
            {"data": [{"b64_json": picture}]},
            "api.meta.ai",
            "authorization",
        ),
        (
            XaiGrokConnector,
            image_request(),
            {"data": [{"b64_json": picture}]},
            "api.x.ai",
            "authorization",
        ),
        (
            SeedanceConnector,
            video_request(),
            {"data": [{"b64_json": picture}]},
            "api.seedance.ai",
            "authorization",
        ),
    )
    for connector_type, request, document, provider_host, auth_header in cases:
        sent: list[httpx.Request] = []

        def handler(
            outgoing: httpx.Request, answer: dict[str, Any] = document
        ) -> httpx.Response:
            sent.append(outgoing)
            return httpx.Response(200, json=answer)

        client = make_client(handler)
        connector = connector_type(
            settings=settings,
            client=client,
            api_key="a-key",
            enabled=True,
        )
        try:
            await connector.submit(
                SubmitContext(
                    job_id=f"job-{provider_host}",
                    request=request,
                    artifact_dir=tmp_path,
                )
            )
            assert len(sent) == 1
            assert sent[0].url.host == "93.184.216.34"
            assert sent[0].headers["host"] == provider_host
            assert sent[0].headers[auth_header]
            assert "a-key" not in str(sent[0].url)
            assert b"a-key" not in sent[0].content
            for name, value in sent[0].headers.items():
                if name.lower() != auth_header:
                    assert "a-key" not in value
        finally:
            await client.aclose()


async def test_safe_http_caps_every_buffered_provider_response() -> None:
    """A provider cannot make an ordinary cloud request buffer forever."""

    client = make_client(
        lambda _request: httpx.Response(200, content=b"123456789")
    )
    try:
        with pytest.raises(ResponseTooLarge):
            await pinned_send(
                client,
                "GET",
                "https://provider.example/answer",
                max_response_bytes=8,
            )
    finally:
        await client.aclose()


async def test_safe_http_reads_a_compressed_provider_answer() -> None:
    """A gzip answer is decoded once, not twice."""

    import gzip

    client = make_client(
        lambda _request: httpx.Response(
            200,
            headers={"content-encoding": "gzip", "content-type": "application/json"},
            content=gzip.compress(b'{"ok": true}'),
        )
    )
    try:
        response = await pinned_send(client, "GET", "https://provider.example/answer")
        assert response.json() == {"ok": True}
    finally:
        await client.aclose()


async def test_an_answer_the_connector_cannot_read_is_a_schema_error(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"something": "else"})

    connector = MiniMaxImageConnector(
        settings=settings,
        client=make_client(handler),
        api_key="a-key",
        enabled=True,
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "provider_schema_error"


# -- the on-device upscaler --------------------------------------------------


def test_the_upscaler_is_published_as_a_browser_service(settings: Settings) -> None:
    connector = BrowserUpscaleConnector(settings=settings)
    spec = connector.spec
    assert spec.id == "browser_upscale"
    assert spec.kind.value == "browser"
    assert spec.privacy_class.value == "local_only"
    assert spec.health.value == "active"  # fp16 output size untied in the browser (2026-11-26)
    capability = [item for item in spec.capabilities if item.id == "browser_upscale"][0]
    assert (capability.min_refs, capability.max_refs) == (1, 1)


async def test_the_upscaler_has_no_server_side_run(
    settings: Settings, tmp_path: Path
) -> None:
    connector = BrowserUpscaleConnector(settings=settings)
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="job-1", request=image_request(), artifact_dir=tmp_path
            )
        )
    assert caught.value.code == "unsupported_capability"
