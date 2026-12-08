"""Declarative provider acceptance: data-only adapters and safe HTTP.

Every provider response and every DNS answer in this module is synthetic.
No test here can make a real provider or network call.
"""

from __future__ import annotations

import base64
import json
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from studio_mac import keys, keystore
from studio_mac.app import create_app
from studio_mac.config import (
    EDITABLE_SERVICE_FIELDS_BY_SERVICE,
    RUNTIME_FIELD_BY_NAME,
    Settings,
)
from studio_mac.connectors import declarative_http
from studio_mac.connectors.base import (
    OperationRouterConnector,
    StagedInput,
    SubmitContext,
    provider_error,
)
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.connectors.xai_grok import XaiGrokConnector
from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ConnectorKind,
    JobInput,
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    MediaType,
    ReferenceInput,
    SpendPreferences,
)
from studio_mac.providers import (
    load_custom_definitions,
    load_shipped_definitions,
    save_custom_definition,
)
from studio_mac.providers.schema import ProviderDefinition
from studio_mac.registry import ConnectorRegistry, SubmissionMode, public_capability
from studio_mac.repositories import ArtifactsRepository, JobRecord, JobsRepository
from studio_mac.runner import JobRunner
from studio_mac.video_costs import resolved_caps

KEY = "fixture-secret-value"
VIDEO = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32


def _settings(tmp_path: Path) -> Settings:
    return Settings.from_env({"STUDIO_MAC_DATA_ROOT": str(tmp_path / "data")})


def _png(width: int = 8, height: int = 8) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x11\x22\x33" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _document(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "schema_version": 1,
        "id": "fixture_provider",
        "display_name": "Fixture provider",
        "base_url": "https://provider.example/v1",
        "key_account": "CUSTOM_PROVIDER_FIXTURE_PROVIDER_API_KEY",
        "auth_header": "Authorization",
        "auth_prefix": "Bearer ",
        "static_headers": {},
        "enabled": True,
        "allow_private_network": False,
        "timeout_s": 12,
        "poll_interval_s": 0.5,
        "cost_unknown": False,
        "operations": [
            {
                "operation": "t2v",
                "media_type": "video",
                "submission_mode": "async",
                "models": [
                    {
                        "id": "fixture-video",
                        "engine_id": "default",
                        "label": "Default",
                        "durations_s": [2],
                        "resolutions": ["480p"],
                        "aspect_ratios": ["1:1"],
                    }
                ],
                "inputs": [],
                "submit_method": "POST",
                "submit_path": "/jobs",
                "request_template": {
                    "model": "{model}",
                    "prompt": "{prompt}",
                    "duration": "{duration}",
                    "resolution": "{resolution}",
                },
                "request_id_selector": "id",
                "poll": {
                    "method": "GET",
                    "path": "/jobs",
                    "append_request_id": True,
                    "body_template": None,
                    "status_selector": "status",
                    "status_map": {"waiting": "running", "done": "completed"},
                    "default_failure_code": "video_failed",
                    "retry_after_s": 0.5,
                    "max_elapsed_s": 30,
                    "cancel_method": None,
                    "cancel_path": None,
                },
                "result_selectors": {"model": "model"},
                "download_url_selector": "result.url",
                "usage_cost_selector": "usage.cost_in_usd_ticks",
                "download_policy": {
                    "allowed_hosts": ["download.example"],
                    "max_bytes": 1024,
                    "media_types": ["video/*"],
                },
                "cost_model": {
                    "currency": "USD",
                    "fixed_ticks_by_model": {},
                    "ticks_per_second_by_model_resolution": {
                        "fixture-video": {"480p": 10}
                    },
                },
            }
        ],
    }
    document.update(changes)
    return document


def _definition(**changes: Any) -> ProviderDefinition:
    return ProviderDefinition.model_validate(_document(**changes))


def _request(**changes: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "animate",
        "connector_id": "fixture_provider",
        "capability": "t2v",
        "prompt": "a fixture prompt",
        "engine_id": "default",
        "video_duration_s": 2,
        "video_resolution": "480p",
        "offbox_consent": True,
    }
    fields.update(changes)
    return JobSubmitRequest(**fields)


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)


def _public_dns(monkeypatch: pytest.MonkeyPatch, address: str = "93.184.216.34") -> None:
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, (address, 0))
        ],
    )


def _connector(
    definition: ProviderDefinition,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    custom: bool = True,
) -> DeclarativeHttpConnector:
    return DeclarativeHttpConnector(
        definition=definition,
        client=_client(handler),
        api_key=KEY,
        custom=custom,
    )


def _success(request: httpx.Request) -> httpx.Response:
    host = request.headers.get("host", "").split(":", 1)[0]
    if request.method == "POST":
        return httpx.Response(200, json={"id": "req-1"})
    if host == "download.example":
        return httpx.Response(200, content=VIDEO, headers={"Content-Type": "video/mp4"})
    return httpx.Response(
        200,
        json={
            "status": "done",
            "model": "fixture-video",
            "result": {"url": "https://download.example/file"},
            "usage": {"cost_in_usd_ticks": 20},
        },
    )


async def test_fixture_manifest_adds_provider_without_python_change(
    tmp_path: Path,
) -> None:
    definition = _definition()
    save_custom_definition(tmp_path, definition)
    assert load_custom_definitions(tmp_path) == (definition,)


async def test_fixture_provider_completes_submit_poll_and_streamed_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _success(request)

    connector = _connector(_definition(), handler)
    submitted = await connector.submit(
        SubmitContext("job-1", _request(), tmp_path / "job-1")
    )
    polled = await connector.poll(submitted.external_id)
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), tmp_path / "job-1"
    )

    assert polled.state is JobState.COMPLETED
    assert polled.result == {
        "model": "fixture-video",
        "resolution": "480p",
        "provider_cost_in_usd_ticks": 20,
        "cost_in_usd_ticks": 20,
        "cost_source": "provider",
    }
    assert fetched.files[0].read_bytes() == VIDEO
    assert fetched.mime_types == ("video/mp4",)
    assert [request.headers["host"] for request in seen] == [
        "provider.example",
        "provider.example",
        "download.example",
    ]


async def test_a_download_is_whole_before_it_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file takes the name it will be known by only when it is whole."""

    _public_dns(monkeypatch)
    connector = _connector(_definition(), _success)
    folder = tmp_path / "job-1"
    submitted = await connector.submit(
        SubmitContext("job-1", _request(), folder)
    )
    polled = await connector.poll(submitted.external_id)
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), folder
    )
    path = Path(fetched.files[0])
    assert path.name == ".incoming-0.mp4"
    assert path.read_bytes() == VIDEO
    assert not list(folder.glob("*.part"))


async def test_a_job_that_is_picked_up_again_takes_the_answer_from_the_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A restart never asks the provider for a paid result twice."""

    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _success(request)

    folder = tmp_path / "job-1"
    connector = _connector(_definition(), handler)
    submitted = await connector.submit(
        SubmitContext("job-1", _request(), folder)
    )
    polled = await connector.poll(submitted.external_id)
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), folder
    )
    assert fetched.files[0].read_bytes() == VIDEO
    asked = len(seen)

    # The Mac starts again: the answer is on the disk already.
    again = _connector(_definition(), handler)
    await again.reattach(submitted.external_id, _request(), folder)
    resumed = await again.poll(submitted.external_id)
    assert resumed.state is JobState.COMPLETED
    assert len(seen) == asked
    refetched = await again.fetch(
        submitted.external_id, dict(resumed.result or {}), folder
    )
    assert Path(refetched.files[0]).read_bytes() == VIDEO


async def test_http_private_switch_private_address_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch, "10.20.30.40")
    definition = _definition(
        base_url="http://private.example/v1", allow_private_network=True
    )
    connector = _connector(definition, _success)
    answer = await connector.submit(SubmitContext("job", _request(), tmp_path))
    assert answer.external_id == "req-1"


async def test_http_private_switch_public_address_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    connector = _connector(
        _definition(base_url="http://public.example/v1", allow_private_network=True),
        _success,
    )
    with pytest.raises(StudioMacError):
        await connector.submit(SubmitContext("job", _request(), tmp_path))


def test_http_without_private_switch_is_refused() -> None:
    with pytest.raises(ValidationError):
        _definition(base_url="http://private.example/v1")


async def test_https_behavior_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    connector = _connector(_definition(), _success)
    answer = await connector.submit(SubmitContext("job", _request(), tmp_path))
    assert answer.external_id == "req-1"


def test_declarative_rejects_url_userinfo() -> None:
    with pytest.raises(ValidationError):
        _definition(base_url="https://user@provider.example/v1")


async def test_declarative_rejects_redirect_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    connector = _connector(
        _definition(),
        lambda _request: httpx.Response(304, json={"id": "req-1"}),
    )
    with pytest.raises(StudioMacError):
        await connector.submit(SubmitContext("job", _request(), tmp_path))


async def test_declarative_rejects_private_target_without_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch, "127.0.0.1")
    connector = _connector(_definition(), _success)
    with pytest.raises(StudioMacError):
        await connector.submit(SubmitContext("job", _request(), tmp_path))


async def test_declarative_dns_rebinding_between_check_and_connect_is_pinned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = iter(
        [
            [(None, None, None, None, ("93.184.216.34", 0))],
            [(None, None, None, None, ("127.0.0.1", 0))],
        ]
    )
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: next(answers),
    )
    targets: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        targets.append(request.url.host or "")
        return httpx.Response(200, json={"id": "req-1"})

    connector = _connector(_definition(), handler)
    await connector.submit(SubmitContext("job", _request(), tmp_path))
    assert targets == ["93.184.216.34"]
    assert next(answers)[0][4][0] == "127.0.0.1"


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "elsewhere.example"},
        {"Content-Length": "1"},
        {"Proxy-Authorization": "literal"},
        {"X-Unreviewed": "literal"},
    ],
)
def test_declarative_rejects_forbidden_configured_headers(
    headers: dict[str, str],
) -> None:
    with pytest.raises(ValidationError):
        _definition(static_headers=headers)


@pytest.mark.parametrize("placeholder", ["{secret}", "{api_key}", "{key}"])
def test_declarative_rejects_secret_placeholder(placeholder: str) -> None:
    document = _document()
    document["operations"][0]["request_template"]["unsafe"] = placeholder
    with pytest.raises(ValidationError):
        ProviderDefinition.model_validate(document)


@pytest.mark.parametrize("location", ["body", "url", "header"])
async def test_declarative_rejects_secret_bytes_in_body_url_or_other_header(
    location: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    document = _document()
    request = _request()
    if location == "body":
        request = _request(prompt=KEY)
    elif location == "url":
        document["base_url"] = f"https://provider.example/{KEY}"
    else:
        document["static_headers"] = {"Accept": KEY}
    connector = _connector(ProviderDefinition.model_validate(document), _success)
    with pytest.raises(StudioMacError):
        await connector.submit(SubmitContext("job", request, tmp_path))


async def test_declarative_rejects_download_host_outside_exact_allowlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"id": "req-1"})
        return httpx.Response(
            200,
            json={
                "status": "done",
                "model": "fixture-video",
                "result": {"url": "https://evil.download.example/file"},
                "usage": {"cost_in_usd_ticks": 20},
            },
        )

    connector = _connector(_definition(), handler)
    submitted = await connector.submit(SubmitContext("job", _request(), tmp_path))
    polled = await connector.poll(submitted.external_id)
    with pytest.raises(StudioMacError):
        await connector.fetch(submitted.external_id, dict(polled.result or {}), tmp_path)


@pytest.mark.parametrize(
    ("content_type", "payload", "max_bytes"),
    [("video/mp4", b"x" * 33, 32), ("text/plain", b"not media", 1024)],
)
async def test_declarative_download_rejects_cap_or_wrong_content_type_and_deletes_partial(
    content_type: str,
    payload: bytes,
    max_bytes: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)
    document = _document()
    document["operations"][0]["download_policy"]["max_bytes"] = max_bytes

    class Chunks(httpx.AsyncByteStream):
        async def __aiter__(self):
            midpoint = max(1, len(payload) // 2)
            yield payload[:midpoint]
            yield payload[midpoint:]

        async def aclose(self) -> None:
            return None

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("host") == "download.example":
            if content_type == "video/mp4":
                return httpx.Response(
                    200,
                    stream=Chunks(),
                    headers={"Content-Type": content_type},
                )
            return httpx.Response(
                200, content=payload, headers={"Content-Type": content_type}
            )
        return _success(request)

    connector = _connector(ProviderDefinition.model_validate(document), handler)
    submitted = await connector.submit(SubmitContext("job", _request(), tmp_path))
    polled = await connector.poll(submitted.external_id)
    with pytest.raises(StudioMacError):
        await connector.fetch(submitted.external_id, dict(polled.result or {}), tmp_path)
    assert not list(tmp_path.glob(".incoming-*"))


def _xai_definition() -> ProviderDefinition:
    return next(item for item in load_shipped_definitions() if item.id == "xai_grok")


def _venice_definition(*, enabled: bool = False) -> ProviderDefinition:
    definition = next(
        item for item in load_shipped_definitions() if item.id == "venice"
    )
    return definition.model_copy(update={"enabled": enabled})


def _venice_image_catalog_definition() -> ProviderDefinition:
    """Venice with only its image list, for one-list refusal tests."""

    definition = _venice_definition()
    return definition.model_copy(update={"model_catalogs": definition.model_catalogs[:1]})


def _venice_request(**changes: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "animate",
        "connector_id": "venice",
        "capability": "t2v",
        "prompt": "a paper boat crosses a quiet pond",
        "engine_id": "seedance-2-0-mini-basic",
        "video_duration_s": 5,
        "video_resolution": "480p",
        # The sound choice of the operator: off, as the gear leaves it.
        "video_sound": False,
        "offbox_consent": True,
    }
    fields.update(changes)
    return JobSubmitRequest(**fields)


class _Chunks(httpx.AsyncByteStream):
    """A provider body that can only be consumed as a stream."""

    def __init__(self, *chunks: bytes) -> None:
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


def test_venice_manifest_loads_and_declares_modes() -> None:
    definition = _venice_definition()

    assert definition.id == "venice"
    assert definition.display_name == "Venice"
    assert definition.base_url == "https://api.venice.ai/api/v1"
    assert definition.key_account == "VENICE_API_KEY"
    assert definition.auth_header == "Authorization"
    assert definition.auth_prefix == "Bearer "
    assert definition.enabled is False
    assert definition.allow_private_network is False
    assert {operation.operation.value for operation in definition.operations} == {
        "t2v",
        "i2v",
        "first_last",
        "replace",
        "motion_ref",
        "audio",
        "upscale",
        "t2i",
        "edit",
    }
    for operation in definition.operations:
        if operation.media_type is not MediaType.VIDEO:
            continue
        assert operation.quote is not None
        assert operation.quote.path == "/video/quote"
        assert operation.poll is not None and operation.poll.media_in_body is True
        assert operation.download_policy.media_types == ("video/mp4",)
        assert operation.download_policy.max_bytes == 200 * 1024 * 1024


def test_venice_manifest_publishes_pictures_and_edits() -> None:
    definition = _venice_definition()
    pictures = definition.operation("t2i")
    edits = definition.operation("edit")

    assert pictures is not None and edits is not None
    for operation in (pictures, edits):
        assert operation.media_type is MediaType.IMAGE
        assert operation.submission_mode is SubmissionMode.SYNC
        assert operation.submit_method == "POST"
        assert operation.download_policy.media_types == ("image/*",)
    assert pictures.submit_path == "/image/generate"
    assert pictures.response == "json"
    assert pictures.inline_base64_selector == "images.0"
    assert pictures.download_url_selector is None
    assert edits.submit_path == "/image/edit"
    assert edits.response == "binary"
    assert edits.inline_base64_selector is None
    assert edits.download_url_selector is None
    assert pictures.request_template["aspect_ratio"] == "{aspect_ratio}"
    assert pictures.request_template["format"] == "png"
    assert pictures.request_template["return_binary"] is False
    assert pictures.request_template["variants"] == 1
    assert edits.request_template["image"] == "{input.reference_image.base64}"
    assert [binding.role.value for binding in edits.inputs] == ["reference_image"]
    assert [model.engine_id for model in pictures.models] == [
        "venice_sd35",
        "flux_2_pro",
        "seedream_v5_5",
        "krea_2_turbo",
        "recraft_v4",
        "ideogram_v4",
        "flux_2_max",
        "nano_banana_2",
    ]
    assert [model.id for model in edits.models] == [
        "seedream-v5-5-edit",
        "firered-image-edit",
        "qwen-edit-uncensored",
        "qwen-image-2-edit",
        "nano-banana-2-edit",
        "flux-2-max-edit",
    ]
    assert pictures.cost_model is not None
    assert pictures.cost_model.fixed_ticks_by_model == {
        "venice-sd35": 100000000,
        "flux-2-pro": 300000000,
        "seedream-v5-5": 255000000,
        "krea-2-turbo": 400000000,
        "recraft-v4": 500000000,
        "ideogram-v4": 600000000,
        "flux-2-max": 900000000,
        "nano-banana-2": 1000000000,
    }
    assert edits.cost_model is not None
    assert edits.cost_model.fixed_ticks_by_model == {
        "seedream-v5-5-edit": 255000000,
        "firered-image-edit": 400000000,
        "qwen-edit-uncensored": 400000000,
        "qwen-image-2-edit": 500000000,
        "nano-banana-2-edit": 1000000000,
        "flux-2-max-edit": 1200000000,
    }


def test_the_venice_manifest_publishes_its_live_list() -> None:
    definition = _venice_definition()
    catalogs = definition.model_catalogs

    assert [catalog.query for catalog in catalogs] == [
        {"type": "image"},
        {"type": "inpaint"},
    ]
    for catalog in catalogs:
        assert catalog.path == "/models"
        assert catalog.collection_selector == "data"
        assert catalog.id_selector == "id"
        assert catalog.label_selector == "model_spec.name"
        assert catalog.price_selectors == (
            "model_spec.pricing.generation.usd",
            "model_spec.pricing.resolutions.1K.usd",
            "model_spec.pricing.inpaint.usd",
        )


async def test_the_venice_picture_request_names_the_model_and_the_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/image/generate"):
            picture = base64.b64encode(_png()).decode("ascii")
            return httpx.Response(
                200, json={"images": [picture]}
            )
        return httpx.Response(
            200, content=_png(), headers={"Content-Type": "image/png"}
        )

    request = JobSubmitRequest(
        tool_id="quick",
        connector_id="venice",
        capability="t2i",
        prompt="a quiet pond at dusk",
        engine_id="venice_sd35",
        width=1024,
        height=1024,
        offbox_consent=True,
    )
    connector = _connector(_venice_definition(), handler, custom=False)
    try:
        result = await connector.submit(SubmitContext("job-1", request, tmp_path, ()))
        assert result.external_id == "job-1"
    finally:
        await connector._client.aclose()

    assert seen[0].url.path == "/api/v1/image/generate"
    assert json.loads(seen[0].content) == {
        "model": "venice-sd35",
        "prompt": "a quiet pond at dusk",
        "width": 1024,
        "height": 1024,
        "format": "png",
        "return_binary": False,
        "variants": 1,
    }


@pytest.mark.parametrize(
    ("engine_id", "width", "height", "aspect_ratio", "resolution"),
    [
        ("flux_2_pro", 1024, 1024, "1:1", None),
        ("recraft_v4", 1536, 1024, "3:2", None),
        ("ideogram_v4", 1024, 1536, "2:3", None),
        ("seedream_v5_5", 1536, 1024, "3:2", "1K"),
        ("krea_2_turbo", 1024, 1536, "2:3", "1K"),
        ("nano_banana_2", 1024, 1024, "1:1", "1K"),
    ],
)
async def test_other_venice_models_send_shape_and_declared_resolution(
    engine_id: str,
    width: int,
    height: int,
    aspect_ratio: str,
    resolution: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"images": [base64.b64encode(_png()).decode("ascii")]},
        )

    request = JobSubmitRequest(
        tool_id="quick",
        connector_id="venice",
        capability="t2i",
        prompt="a quiet pond at dusk",
        engine_id=engine_id,
        width=width,
        height=height,
        offbox_consent=True,
    )
    connector = _connector(_venice_definition(), handler, custom=False)
    try:
        await connector.submit(SubmitContext("job-shape", request, tmp_path, ()))
    finally:
        await connector._client.aclose()

    body = json.loads(seen[0].content)
    assert body["aspect_ratio"] == aspect_ratio
    assert body.get("resolution") == resolution
    assert "width" not in body
    assert "height" not in body


async def test_the_venice_edit_sends_the_picture_as_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/image/edit"):
            return httpx.Response(
                200, content=_png(), headers={"Content-Type": "image/png"}
            )
        return httpx.Response(
            200, content=_png(), headers={"Content-Type": "image/png"}
        )

    picture_path = tmp_path / "source.png"
    picture_path.write_bytes(_png())
    picture = StagedInput(
        role=JobInputRole.REFERENCE_IMAGE,
        source=JobInputSource.UPLOAD,
        source_id="picture",
        artifact_id=None,
        ordinal=1,
        path=picture_path,
        media_type="image",
        sha256="0" * 64,
    )
    request = JobSubmitRequest(
        tool_id="photo-edits",
        connector_id="venice",
        capability="edit",
        prompt="make the light golden",
        engine_id="flux_2_max_edit",
        width=1536,
        height=1024,
        offbox_consent=True,
    )
    connector = _connector(_venice_definition(), handler, custom=False)
    try:
        submitted = await connector.submit(
            SubmitContext("job-2", request, tmp_path, (picture,))
        )
        polled = await connector.poll(submitted.external_id)
        fetched = await connector.fetch(
            submitted.external_id, dict(polled.result or {}), tmp_path
        )
    finally:
        await connector._client.aclose()

    assert seen[0].url.path == "/api/v1/image/edit"
    body = json.loads(seen[0].content)
    assert body["model"] == "flux-2-max-edit"
    assert set(body) == {"model", "prompt", "image"}
    assert body["image"] == base64.b64encode(_png()).decode("ascii")
    assert not body["image"].startswith("data:")
    assert fetched.mime_types == ("image/png",)
    assert Path(fetched.files[0]).read_bytes() == _png()


async def test_the_live_list_is_read_over_https_with_the_key_in_its_own_header(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "venice-sd-3.5",
                        "type": "image",
                        "model_spec": {
                            "name": "Venice SD 3.5",
                            "pricing": {"generation": {"usd": 0.01}},
                        },
                    }
                ]
            },
        )

    connector = _connector(_venice_image_catalog_definition(), handler, custom=False)
    try:
        models = await connector.list_models()
    finally:
        await connector._client.aclose()

    assert len(seen) == 1
    request = seen[0]
    assert request.url.scheme == "https"
    assert request.url.host == "93.184.216.34"
    assert request.headers["host"] == "api.venice.ai"
    assert request.url.path == "/api/v1/models"
    assert request.url.params["type"] == "image"
    assert request.headers["authorization"] == "Bearer " + KEY
    assert models == [
        {
            "id": "venice-sd-3.5",
            "label": "Venice SD 3.5",
            "type": "image",
            "price_ticks": 100000000,
            "available": True,
        }
    ]
    assert KEY not in caplog.text
    assert "Venice SD 3.5" not in caplog.text


async def test_venice_reads_image_and_inpaint_catalogs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        kind = request.url.params["type"]
        seen.append(kind)
        if kind == "inpaint":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "seedream-v5-5-edit",
                            "type": "inpaint",
                            "model_spec": {
                                "name": "Seedream 5.5 Edit",
                                "pricing": {"inpaint": {"usd": 0.0255}},
                            },
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "venice-sd35",
                        "type": "image",
                        "model_spec": {
                            "name": "Venice SD 3.5",
                            "pricing": {"generation": {"usd": 0.01}},
                        },
                    }
                ]
            },
        )

    connector = _connector(_venice_definition(), handler, custom=False)
    try:
        models = await connector.list_models()
    finally:
        await connector._client.aclose()

    assert seen == ["image", "inpaint"]
    assert [model["id"] for model in models] == [
        "venice-sd35",
        "seedream-v5-5-edit",
    ]
    assert models[1]["price_ticks"] == 255000000


async def test_the_price_of_the_live_list_falls_back_to_the_next_place(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "flux-2-pro",
                        "model_spec": {
                            "pricing": {"resolutions": {"1K": {"usd": 0.03}}}
                        },
                    }
                ]
            },
        )

    connector = _connector(_venice_image_catalog_definition(), handler, custom=False)
    try:
        models = await connector.list_models()
    finally:
        await connector._client.aclose()

    assert models[0]["price_ticks"] == 300000000
    assert models[0]["label"] == "flux-2-pro"


async def test_a_live_list_that_is_not_a_list_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": {"id": "venice-sd-3.5"}})

    connector = _connector(_venice_image_catalog_definition(), handler, custom=False)
    try:
        with pytest.raises(StudioMacError) as caught:
            await connector.list_models()
    finally:
        await connector._client.aclose()

    assert caught.value.code == "provider_schema_error"


async def test_two_models_with_the_same_name_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "venice-sd-3.5"},
                    {"id": "venice-sd-3.5"},
                ]
            },
        )

    connector = _connector(_venice_image_catalog_definition(), handler, custom=False)
    try:
        with pytest.raises(StudioMacError) as caught:
            await connector.list_models()
    finally:
        await connector._client.aclose()

    assert caught.value.code == "provider_schema_error"


async def test_a_live_list_that_redirects_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://elsewhere.test/x"})

    connector = _connector(_venice_image_catalog_definition(), handler, custom=False)
    try:
        with pytest.raises(StudioMacError) as caught:
            await connector.list_models()
    finally:
        await connector._client.aclose()

    assert caught.value.code == "connector_bad_response"


async def test_a_live_list_that_is_too_big_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"x" * (declarative_http.MAX_ANSWER_BYTES + 10),
            headers={"Content-Type": "application/json"},
        )

    connector = _connector(_venice_image_catalog_definition(), handler, custom=False)
    try:
        with pytest.raises(StudioMacError) as caught:
            await connector.list_models()
    finally:
        await connector._client.aclose()

    assert caught.value.code == "connector_unavailable"


async def test_a_service_without_a_list_of_models_says_so(
    tmp_path: Path,
) -> None:
    definition = _definition()
    connector = _connector(definition, _success, custom=True)
    try:
        with pytest.raises(StudioMacError) as caught:
            await connector.list_models()
    finally:
        await connector._client.aclose()

    assert caught.value.code == "invalid_request"


async def test_sound_mode_requires_picture_and_sound_and_sends_audio_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"queue_id": "sound-1"})

    picture_path = tmp_path / "start.png"
    picture_path.write_bytes(_png())
    sound_path = tmp_path / "sound.wav"
    sound_path.write_bytes(b"RIFF\x04\x00\x00\x00WAVE")
    picture = StagedInput(
        role=JobInputRole.START_FRAME,
        source=JobInputSource.UPLOAD,
        source_id="picture",
        artifact_id=None,
        ordinal=1,
        path=picture_path,
        media_type="image",
        sha256="0" * 64,
    )
    sound = StagedInput(
        role=JobInputRole.AUDIO,
        source=JobInputSource.UPLOAD,
        source_id="sound",
        artifact_id=None,
        ordinal=1,
        path=sound_path,
        media_type="audio",
        sha256="1" * 64,
    )
    request = _venice_request(
        capability="audio",
        engine_id="wan-2-6-flash-sound",
        video_duration_s=5,
        video_resolution="720p",
        video_sound=None,
    )
    connector = _connector(_venice_definition(), handler, custom=False)
    try:
        for inputs in ((picture,), (sound,)):
            with pytest.raises(StudioMacError) as caught:
                await connector.submit(
                    SubmitContext("missing", request, tmp_path, inputs)
                )
            assert caught.value.code == "invalid_request"
            assert caught.value.public is True

        await connector.submit(
            SubmitContext("sound", request, tmp_path, (picture, sound))
        )
        body = json.loads(seen[-1].content)
        assert body == {
            "model": "wan-2.6-flash-image-to-video",
            "prompt": "a paper boat crosses a quiet pond",
            "duration": "5s",
            "resolution": "720p",
            "image_url": connector._data_url_of(
                next(
                    binding
                    for operation in connector.definition.operations
                    if operation.operation.value == "audio"
                    for binding in operation.inputs
                    if binding.role is JobInputRole.START_FRAME
                ),
                picture,
            ),
            "audio_url": "data:audio/x-wav;base64,UklGRgQAAABXQVZF",
        }
    finally:
        await connector._client.aclose()


async def test_upscale_mode_hides_words_and_sends_factor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/video/quote"):
            return httpx.Response(200, content=b'{"quote":0.1}')
        return httpx.Response(200, json={"queue_id": "upscale-1"})

    clip_path = tmp_path / "clip.mp4"
    clip_path.write_bytes(VIDEO)
    clip = StagedInput(
        role=JobInputRole.SOURCE_VIDEO,
        source=JobInputSource.UPLOAD,
        source_id="clip",
        artifact_id=None,
        ordinal=1,
        path=clip_path,
        media_type="video",
        sha256="0" * 64,
        duration_s=1.4,
    )
    request = _venice_request(
        capability="upscale",
        prompt="",
        engine_id="topaz-4x",
        video_sound=None,
    )
    connector = _connector(_venice_definition(), handler, custom=False)
    try:
        capability = next(
            item for item in connector.spec.capabilities if item.id == "upscale"
        )
        assert capability.prompt_required is False
        assert public_capability(capability).prompt_required is False

        source = (
            Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "animate.js"
        ).read_text(encoding="utf-8")
        assert "if (promptRequired() || model.mode === 'replace')" in source
        assert "capability.prompt_required !== false" in source

        context = SubmitContext("upscale", request, tmp_path, (clip,))
        assert await connector.quote(request, context) == 1_000_000_000
        await connector.submit(context)
        quote_body = json.loads(seen[-2].content)
        request_body = json.loads(seen[-1].content)
        expected = {
            "model": "topaz-video-upscale",
            "duration": "2s",
            "video_url": "data:video/mp4;base64,"
            + base64.b64encode(VIDEO).decode("ascii"),
            "upscale_factor": 4,
        }
        assert quote_body == expected
        assert request_body == expected
    finally:
        await connector._client.aclose()


async def test_sound_choice_renders_audio_flag_only_when_declared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"queue_id": f"sound-choice-{len(bodies)}"})

    connector = _connector(_venice_definition(), handler, custom=False)
    try:
        for choice in (True, False, None):
            await connector.submit(
                SubmitContext(
                    f"choice-{choice}",
                    _venice_request(video_sound=choice),
                    tmp_path,
                )
            )
        assert bodies[0]["audio"] is True
        assert bodies[1]["audio"] is False
        assert "audio" not in bodies[2]
    finally:
        await connector._client.aclose()

    document = _venice_definition().to_document()
    document["operations"][0]["models"][0]["sound_choice"] = False
    undeclared = _connector(
        ProviderDefinition.model_validate(document), handler, custom=False
    )
    try:
        await undeclared.submit(
            SubmitContext(
                "undeclared",
                _venice_request(video_sound=True),
                tmp_path,
            )
        )
        assert "audio" not in bodies[-1]
    finally:
        await undeclared._client.aclose()


async def test_max_parallel_sets_connector_concurrency(tmp_path: Path) -> None:
    xai_video = _connector(_xai_definition(), _success, custom=False)
    venice = _connector(_venice_definition(), _success, custom=False)
    default = _connector(_definition(), _success)
    xai_picture = XaiGrokConnector(
        settings=_settings(tmp_path),
        client=_client(_success),
        api_key=KEY,
        enabled=True,
    )
    try:
        assert xai_video.spec.concurrency == 2
        assert venice.spec.concurrency == 3
        assert default.spec.concurrency == 1
        assert xai_picture.spec.concurrency == 1
        router = OperationRouterConnector((xai_picture, xai_video))
        assert router.spec.concurrency == 2
    finally:
        await xai_video._client.aclose()
        await venice._client.aclose()
        await default._client.aclose()
        await xai_picture._client.aclose()


async def test_poll_post_body_uses_external_id_only_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/video/queue"):
            return httpx.Response(200, json={"queue_id": "queue-7"})
        return httpx.Response(200, json={"status": "PROCESSING"})

    connector = _connector(_venice_definition(), handler, custom=False)
    submitted = await connector.submit(
        SubmitContext("job-7", _venice_request(), tmp_path / "job-7")
    )
    polled = await connector.poll(submitted.external_id)

    assert polled.state is JobState.RUNNING
    assert json.loads(seen[0].content) == {
        "model": "seedance-2-0-mini-text-to-video-basic",
        "prompt": "a paper boat crosses a quiet pond",
        "duration": "5s",
        "resolution": "480p",
        # Venice requires a shape; with no picture the model default is sent.
        "aspect_ratio": "16:9",
        "audio": False,
    }
    assert seen[1].method == "POST"
    assert seen[1].url.path.endswith("/video/retrieve")
    assert json.loads(seen[1].content) == {
        "queue_id": "queue-7",
        "delete_media_on_completion": True,
    }
    for request in seen:
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert KEY not in str(request.url)
        assert KEY.encode() not in request.content
        assert all(
            KEY not in value
            for name, value in request.headers.items()
            if name.lower() != "authorization"
        )

    document = _venice_definition().to_document()
    document["operations"][0]["request_template"]["queue_id"] = "{external_id}"
    with pytest.raises(ValidationError):
        ProviderDefinition.model_validate(document)

    document = _venice_definition().to_document()
    document["operations"][0]["quote"]["body_template"]["queue_id"] = (
        "{external_id}"
    )
    with pytest.raises(ValidationError):
        ProviderDefinition.model_validate(document)


async def test_media_in_poll_body_is_streamed_and_capped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)

    def success(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/video/queue"):
            return httpx.Response(200, json={"queue_id": "queue-media"})
        return httpx.Response(
            200,
            stream=_Chunks(VIDEO[:9], VIDEO[9:]),
            headers={"Content-Type": "video/mp4"},
        )

    good_dir = tmp_path / "good"
    connector = _connector(_venice_definition(), success, custom=False)
    submitted = await connector.submit(
        SubmitContext("job-media", _venice_request(), good_dir)
    )
    polled = await connector.poll(submitted.external_id)
    fetched = await connector.fetch(submitted.external_id, polled.result, good_dir)
    assert polled.state is JobState.COMPLETED
    assert fetched.files[0].read_bytes() == VIDEO
    assert fetched.mime_types == ("video/mp4",)

    document = _venice_definition().to_document()
    document["operations"][0]["download_policy"]["max_bytes"] = len(VIDEO) - 1
    capped_definition = ProviderDefinition.model_validate(document)

    def too_large(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/video/queue"):
            return httpx.Response(200, json={"queue_id": "queue-large"})
        return httpx.Response(
            200,
            stream=_Chunks(VIDEO[:9], VIDEO[9:]),
            headers={"Content-Type": "video/mp4"},
        )

    capped_dir = tmp_path / "capped"
    capped = _connector(capped_definition, too_large, custom=False)
    submitted = await capped.submit(
        SubmitContext("job-large", _venice_request(), capped_dir)
    )
    with pytest.raises(StudioMacError) as caught:
        await capped.poll(submitted.external_id)
    assert caught.value.code == "payload_too_large"
    assert not list(capped_dir.glob(".incoming-*"))

    def wrong_type(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/video/queue"):
            return httpx.Response(200, json={"queue_id": "queue-webm"})
        return httpx.Response(
            200,
            stream=_Chunks(VIDEO),
            headers={"Content-Type": "video/webm"},
        )

    wrong_dir = tmp_path / "wrong-type"
    wrong = _connector(_venice_definition(), wrong_type, custom=False)
    submitted = await wrong.submit(
        SubmitContext("job-webm", _venice_request(), wrong_dir)
    )
    with pytest.raises(StudioMacError) as caught:
        await wrong.poll(submitted.external_id)
    assert caught.value.code == "provider_schema_error"
    assert not list(wrong_dir.glob(".incoming-*"))


async def test_processing_json_keeps_job_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/video/queue"):
            return httpx.Response(200, json={"queue_id": "queue-running"})
        return httpx.Response(
            200,
            json={"status": "PROCESSING", "average_execution_time": 17},
            headers={"Content-Type": "application/json"},
        )

    connector = _connector(_venice_definition(), handler, custom=False)
    submitted = await connector.submit(
        SubmitContext("job-running", _venice_request(), tmp_path)
    )
    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.RUNNING
    assert polled.retry_after_s == 5
    assert not list(tmp_path.glob(".incoming-*"))


async def _run_venice_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    quote_response: httpx.Response,
    queue_response: httpx.Response | None = None,
) -> tuple[JobRecord, Any]:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/video/quote"):
            return quote_response
        if request.url.path.endswith("/video/queue"):
            if queue_response is not None:
                return queue_response
            return httpx.Response(200, json={"queue_id": "queue-runner"})
        return httpx.Response(
            200,
            stream=_Chunks(VIDEO),
            headers={"Content-Type": "video/mp4"},
        )

    settings = _settings(tmp_path)
    settings.ensure_directories()
    conn = connect(settings)
    migrate(conn)
    connector = _connector(_venice_definition(enabled=True), handler, custom=False)
    jobs = JobsRepository(conn)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=ArtifactsRepository(conn, artifacts_root=settings.artifacts_root),
    )
    await runner.start()
    try:
        submitted = await runner.submit(_venice_request())
        task = runner.task_for(submitted.job_id)
        assert task is not None
        await task
        finished = jobs.get(submitted.job_id)
        assert finished is not None
        ledger = runner._cost_ledger.get(submitted.job_id)
        assert ledger is not None
        return finished, ledger
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()


async def test_quote_sets_estimate_and_settlement_with_source_quote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    finished, ledger = await _run_venice_job(
        tmp_path,
        monkeypatch,
        quote_response=httpx.Response(200, content=b'{"quote":0.29}'),
    )
    assert finished.state is JobState.COMPLETED
    assert ledger.estimated_ticks == 2_900_000_000
    assert ledger.settled_ticks == 2_900_000_000
    assert finished.result["cost_in_usd_ticks"] == 2_900_000_000
    assert finished.result["cost_source"] == "quote"


async def test_a_refused_request_releases_its_reservation_to_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider that refuses the request outright charged nothing."""

    finished, ledger = await _run_venice_job(
        tmp_path,
        monkeypatch,
        quote_response=httpx.Response(200, content=b'{"quote":0.29}'),
        queue_response=httpx.Response(400, text="bad request"),
    )
    assert finished.state is JobState.FAILED
    assert ledger.settled_ticks == 0


async def test_quote_failure_refuses_the_job_before_it_is_reserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A price that was declared and could not be had stops the job.

    A stale lower estimate may never stand in for the price of today:
    the job is refused before any money is reserved.
    """

    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/video/quote"):
            return httpx.Response(503, text="provider says try later")
        if request.url.path.endswith("/video/queue"):
            return httpx.Response(200, json={"queue_id": "queue-runner"})
        return httpx.Response(
            200,
            stream=_Chunks(VIDEO),
            headers={"Content-Type": "video/mp4"},
        )

    settings = _settings(tmp_path)
    settings.ensure_directories()
    conn = connect(settings)
    migrate(conn)
    connector = _connector(_venice_definition(enabled=True), handler, custom=False)
    jobs = JobsRepository(conn)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=ArtifactsRepository(conn, artifacts_root=settings.artifacts_root),
    )
    await runner.start()
    try:
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(_venice_request())
        assert caught.value.code == "connector_unavailable"
        assert caught.value.public is True
        assert (
            caught.value.message
            == "Could not get a price from Venice right now. Try again."
        )
        assert "provider says try later" not in caught.value.message
        # Nothing was made and no money was reserved.
        assert set(jobs.count_by_state().values()) == {0}
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()


async def test_runner_quote_renders_resolved_inputs_before_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    settings = _settings(tmp_path)
    settings.ensure_directories()
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    now = datetime.now(timezone.utc)
    parent = JobRecord(
        job_id="replace-inputs",
        tool_id="upload",
        capability="replace",
        connector_id="venice",
        connector_kind=ConnectorKind.API,
        media_type=MediaType.VIDEO,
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
        privacy="public",
        offbox_consent_at=now,
    )
    jobs.create(parent)
    clip_temp = tmp_path / "source.mp4"
    picture_temp = tmp_path / "person.png"
    clip_temp.write_bytes(VIDEO)
    picture_temp.write_bytes(_png())
    clip = artifacts.create_owned_from_temp(
        job_id=parent.job_id,
        temp_path=clip_temp,
        mime_type="video/mp4",
        media_type=MediaType.VIDEO,
        ordinal=0,
    )
    picture = artifacts.create_owned_from_temp(
        job_id=parent.job_id,
        temp_path=picture_temp,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
        ordinal=1,
    )
    conn.execute(
        "UPDATE artifacts SET duration_ms = 8000 WHERE artifact_id = ?",
        (clip.artifact_id,),
    )
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        if http_request.url.path.endswith("/video/quote"):
            body = json.loads(http_request.content)
            seen.append(("quote", body))
            return httpx.Response(200, json={"quote": "1.80"})
        if http_request.url.path.endswith("/video/queue"):
            body = json.loads(http_request.content)
            seen.append(("submit", body))
            return httpx.Response(200, json={"queue_id": "replace-runner"})
        return httpx.Response(
            200,
            stream=_Chunks(VIDEO),
            headers={"Content-Type": "video/mp4"},
        )

    connector = _connector(_venice_definition(enabled=True), handler, custom=False)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    request = _replace_request("h3-recast", "768P").model_copy(
        update={
            "inputs": [
                JobInput(
                    role=JobInputRole.SOURCE_VIDEO,
                    source=JobInputSource.JOB_ARTIFACT,
                    id=parent.job_id,
                    artifact_id=clip.artifact_id,
                ),
                JobInput(
                    role=JobInputRole.REFERENCE_IMAGES,
                    source=JobInputSource.JOB_ARTIFACT,
                    id=parent.job_id,
                    artifact_id=picture.artifact_id,
                ),
            ]
        }
    )
    await runner.start()
    try:
        submitted = await runner.submit(request)
        task = runner.task_for(submitted.job_id)
        assert task is not None
        await task
        quote = next(body for kind, body in seen if kind == "quote")
        body = next(body for kind, body in seen if kind == "submit")
        assert quote["model"] == "minimax-h3-max-recast"
        assert quote["resolution"] == "768P"
        assert quote["video_url"] == body["video_url"]
        assert body["video_url"].startswith("data:video/mp4;base64,")
        finished = jobs.get(submitted.job_id)
        assert finished is not None and finished.result["cost_source"] == "quote"
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()


async def test_venice_402_422_404_mapping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    provider_words = "provider words must never be public"

    async def mapped(status: int, *, during_poll: bool) -> StudioMacError:
        def handler(request: httpx.Request) -> httpx.Response:
            if during_poll and request.url.path.endswith("/video/queue"):
                return httpx.Response(200, json={"queue_id": f"queue-{status}"})
            return httpx.Response(status, text=provider_words)

        connector = _connector(_venice_definition(), handler, custom=False)
        if during_poll:
            submitted = await connector.submit(
                SubmitContext(f"job-{status}", _venice_request(), tmp_path)
            )
            with pytest.raises(StudioMacError) as caught:
                await connector.poll(submitted.external_id)
        else:
            with pytest.raises(StudioMacError) as caught:
                await connector.submit(
                    SubmitContext(f"job-{status}", _venice_request(), tmp_path)
                )
        return caught.value

    checks = (
        (402, False, "connector_busy", "The Venice account has no credit left."),
        (422, False, "connector_declined", "That service declined to make this picture."),
        (422, True, "connector_declined", "That service declined to make this picture."),
        (404, True, "video_failed", "That clip expired at Venice before it was made."),
        (429, False, "connector_busy", "That service is busy right now. Try again in a moment."),
        (503, True, "connector_busy", "That service is busy right now. Try again in a moment."),
    )
    for status, during_poll, code, message in checks:
        error = await mapped(status, during_poll=during_poll)
        assert error.code == code
        assert error.message == message
        assert error.public is True
        assert provider_words not in error.message


@pytest.mark.parametrize("capability", ["t2v", "i2v"])
async def test_xai_bodies_unchanged(
    capability: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"request_id": "req-1"})

    request = JobSubmitRequest(
        tool_id="animate",
        connector_id="xai_grok",
        capability=capability,
        prompt="parity prompt",
        engine_id="lite",
        video_duration_s=4,
        video_resolution="480p",
        offbox_consent=True,
    )
    inputs: tuple[StagedInput, ...] = ()
    if capability == "i2v":
        path = tmp_path / "start.png"
        path.write_bytes(_png())
        inputs = (
            StagedInput(
                role=JobInputRole.START_FRAME,
                source=JobInputSource.UPLOAD,
                source_id="start",
                artifact_id=None,
                ordinal=1,
                path=path,
                media_type="image",
                sha256="0" * 64,
            ),
        )
        request = request.model_copy(
            update={
                "inputs": [
                    JobInput(
                        role=JobInputRole.START_FRAME,
                        source=JobInputSource.UPLOAD,
                        id="start",
                    )
                ]
            }
        )
    connector = _connector(_xai_definition(), handler, custom=False)
    submitted = await connector.submit(SubmitContext("job", request, tmp_path, inputs))
    await connector.poll(submitted.external_id)

    # The body of the manifest, member for member.
    body: dict[str, Any] = {
        "model": "grok-imagine-video-1.5-lite",
        "prompt": "parity prompt",
        "duration": 4,
        "resolution": "480p",
    }
    if capability == "i2v":
        body["image"] = {
            "url": "data:image/png;base64,"
            + base64.b64encode(_png()).decode("ascii")
        }
        body["aspect_ratio"] = "1:1"
    expected = httpx.Request(
        "POST",
        "https://api.x.ai/v1/videos/generations",
        json=body,
    ).content
    assert seen[0].content == expected
    assert seen[1].method == "GET"
    assert seen[1].content == b""


def _provider_input(
    path: Path,
    role: JobInputRole,
    ordinal: int,
    *,
    duration_s: float | None = None,
) -> StagedInput:
    return StagedInput(
        role=role,
        source=JobInputSource.UPLOAD,
        source_id=f"{role.value}-{ordinal}",
        artifact_id=None,
        ordinal=ordinal,
        path=path,
        media_type="video" if role in {JobInputRole.SOURCE_VIDEO, JobInputRole.MOTION_VIDEO} else "image",
        sha256="0" * 64,
        duration_s=duration_s,
    )


def _replace_request(engine_id: str, resolution: str) -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="animate",
        connector_id="venice",
        capability="replace",
        prompt="Replace the man in <Video 1> with the woman in <Image 1>.",
        engine_id=engine_id,
        video_resolution=resolution,
        offbox_consent=True,
    )


async def test_xai_refs_body_lists_reference_images_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    first.write_bytes(_png(2, 2))
    second.write_bytes(_png(3, 2))
    inputs = (
        _provider_input(first, JobInputRole.REFERENCE_IMAGES, 1),
        _provider_input(second, JobInputRole.REFERENCE_IMAGES, 2),
    )
    request = JobSubmitRequest(
        tool_id="animate",
        connector_id="xai_grok",
        capability="refs",
        prompt="the same person walks through a garden",
        engine_id="standard",
        video_duration_s=4,
        video_resolution="480p",
        offbox_consent=True,
    )
    seen: list[dict[str, Any]] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(http_request.content))
        return httpx.Response(200, json={"request_id": "refs-1"})

    connector = _connector(_xai_definition(), handler, custom=False)
    await connector.submit(SubmitContext("job", request, tmp_path, inputs))

    assert [item["url"] for item in seen[0]["reference_images"]] == [
        connector._data_url_of(
            next(op for op in connector.definition.operations if op.operation.value == "refs").inputs[0],
            inputs[0],
        ),
        connector._data_url_of(
            next(op for op in connector.definition.operations if op.operation.value == "refs").inputs[0],
            inputs[1],
        ),
    ]


async def test_venice_motion_body_and_quote_carry_video_url_and_auto_duration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    picture = tmp_path / "person.png"
    clip = tmp_path / "motion.mp4"
    picture.write_bytes(_png())
    clip.write_bytes(VIDEO)
    inputs = (
        _provider_input(picture, JobInputRole.REFERENCE_IMAGE, 1),
        _provider_input(clip, JobInputRole.MOTION_VIDEO, 1, duration_s=6),
    )
    request = JobSubmitRequest(
        tool_id="animate",
        connector_id="venice",
        capability="motion_ref",
        prompt="copy the turn",
        engine_id="kling-v3-standard-motion",
        offbox_consent=True,
    )
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        body = json.loads(http_request.content)
        seen.append((http_request.url.path, body))
        if http_request.url.path.endswith("/video/quote"):
            return httpx.Response(200, json={"quote": "0.30"})
        return httpx.Response(200, json={"queue_id": "motion-1"})

    connector = _connector(_venice_definition(), handler, custom=False)
    context = SubmitContext("job", request, tmp_path, inputs)
    assert await connector.quote(request, context) == 3_000_000_000
    await connector.submit(context)

    quote = seen[0][1]
    body = seen[1][1]
    assert quote == {
        "model": "kling-v3-standard-motion-control",
        "duration": "Auto",
        "video_url": body["video_url"],
    }
    assert body["duration"] == "Auto"
    assert body["image_url"].startswith("data:image/png;base64,")
    assert body["video_url"].startswith("data:video/mp4;base64,")


@pytest.mark.parametrize("missing", ["picture", "motion"])
async def test_motion_requires_both_inputs(
    missing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    picture = tmp_path / "person.png"
    clip = tmp_path / "motion.mp4"
    picture.write_bytes(_png())
    clip.write_bytes(VIDEO)
    inputs = [
        _provider_input(picture, JobInputRole.REFERENCE_IMAGE, 1),
        _provider_input(clip, JobInputRole.MOTION_VIDEO, 1, duration_s=6),
    ]
    inputs.pop(0 if missing == "picture" else 1)
    request = JobSubmitRequest(
        tool_id="animate",
        connector_id="venice",
        capability="motion_ref",
        prompt="copy the turn",
        engine_id="kling-v3-standard-motion",
        offbox_consent=True,
    )
    connector = _connector(
        _venice_definition(), lambda _request: pytest.fail("must refuse before HTTP"), custom=False
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(SubmitContext("job", request, tmp_path, tuple(inputs)))
    assert caught.value.field == "inputs"
    assert caught.value.public is True


async def test_recast_body_and_quote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    clip = tmp_path / "source.mp4"
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    clip.write_bytes(VIDEO)
    first.write_bytes(_png(2, 2))
    second.write_bytes(_png(3, 2))
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=5),
        _provider_input(first, JobInputRole.REFERENCE_IMAGES, 1),
        _provider_input(second, JobInputRole.REFERENCE_IMAGES, 2),
    )
    request = _replace_request("h3-recast", "768P")
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        body = json.loads(http_request.content)
        seen.append((http_request.url.path, body))
        if http_request.url.path.endswith("/video/quote"):
            return httpx.Response(200, json={"quote": "1.80"})
        return httpx.Response(200, json={"queue_id": "recast-1"})

    connector = _connector(_venice_definition(), handler, custom=False)
    context = SubmitContext("job", request, tmp_path, inputs)
    assert await connector.quote(request, context) == 18_000_000_000
    await connector.submit(context)
    quote = seen[0][1]
    body = seen[1][1]
    assert quote == {
        "model": "minimax-h3-max-recast",
        "duration": "Auto",
        "resolution": "768P",
        "video_url": body["video_url"],
    }
    assert body["duration"] == "Auto"
    assert body["resolution"] == "768P"
    assert len(body["reference_image_urls"]) == 2
    assert all(url.startswith("data:image/png;base64,") for url in body["reference_image_urls"])

    short = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=4.9),
        inputs[1],
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(SubmitContext("short", request, tmp_path, short))
    assert caught.value.message == "That source clip must be at least 5 seconds long."
    assert caught.value.public is True


async def test_seedance_edit_body_literals_and_quote_duration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    clip = tmp_path / "source.mp4"
    picture = tmp_path / "person.png"
    clip.write_bytes(VIDEO)
    picture.write_bytes(_png())
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=12.5),
        _provider_input(picture, JobInputRole.REFERENCE_IMAGES, 1),
    )
    request = _replace_request("seedance-2-5-edit", "1080p")
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        body = json.loads(http_request.content)
        seen.append((http_request.url.path, body))
        if http_request.url.path.endswith("/video/quote"):
            return httpx.Response(200, json={"quote": "1.50"})
        return httpx.Response(200, json={"queue_id": "seedance-1"})

    connector = _connector(_venice_definition(), handler, custom=False)
    context = SubmitContext("job", request, tmp_path, inputs)
    assert await connector.quote(request, context) == 15_000_000_000
    await connector.submit(context)
    quote = seen[0][1]
    body = seen[1][1]
    assert quote == {
        "model": "seedance-2-5-edit-video-basic",
        "duration": "auto",
        "resolution": "1080p",
        "reference_video_total_duration": 12.5,
    }
    assert body["duration"] == "auto"
    assert body["aspect_ratio"] == "adaptive"
    assert body["omni_reference_task_type"] == "edit"
    assert body["reference_video_urls"] == [body["reference_video_urls"][0]]
    assert len(body["reference_image_urls"]) == 1

    for duration, words in ((3.9, "at least 4"), (30.1, "at most 30")):
        bounded = (
            _provider_input(
                clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=duration
            ),
            inputs[1],
        )
        with pytest.raises(StudioMacError) as caught:
            await connector.submit(
                SubmitContext(f"duration-{duration}", request, tmp_path, bounded)
            )
        assert words in caught.value.message
        assert caught.value.public is True

    unknown_inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1),
        inputs[1],
    )
    await connector.quote(
        request, SubmitContext("unknown", request, tmp_path, unknown_inputs)
    )
    assert "reference_video_total_duration" not in seen[-1][1]


@pytest.mark.parametrize("missing", ["source", "reference"])
async def test_replace_requires_source_and_reference(
    missing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    clip = tmp_path / "source.mp4"
    picture = tmp_path / "person.png"
    clip.write_bytes(VIDEO)
    picture.write_bytes(_png())
    inputs = [
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=6),
        _provider_input(picture, JobInputRole.REFERENCE_IMAGES, 1),
    ]
    inputs.pop(0 if missing == "source" else 1)
    connector = _connector(
        _venice_definition(), lambda _request: pytest.fail("must refuse before HTTP"), custom=False
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                "job",
                _replace_request("seedance-2-5-edit", "480p"),
                tmp_path,
                tuple(inputs),
            )
        )
    assert caught.value.field == "inputs"
    assert caught.value.public is True


async def test_body_over_35mb_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    clip = tmp_path / "large.mp4"
    picture = tmp_path / "person.png"
    clip.write_bytes(b"x" * (27 * 1024 * 1024))
    picture.write_bytes(_png())
    inputs = (
        _provider_input(clip, JobInputRole.SOURCE_VIDEO, 1, duration_s=6),
        _provider_input(picture, JobInputRole.REFERENCE_IMAGES, 1),
    )
    definition = _venice_definition()
    assert definition.max_request_body_bytes == 35 * 1024 * 1024
    connector = _connector(
        definition, lambda _request: pytest.fail("must refuse before HTTP"), custom=False
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                "job",
                _replace_request("seedance-2-5-flash-edit", "480p"),
                tmp_path,
                inputs,
            )
        )
    assert caught.value.code == "payload_too_large"
    assert caught.value.message == "That file is too large to send to Venice."
    assert caught.value.public is True


def test_shared_provider_error_keeps_settlement_and_hides_provider_text() -> None:
    """The one status mapper keeps only safe semantics and settled ticks."""

    secret = "the provider repeated the prompt here"
    error = provider_error(
        429,
        {"error": secret},
        settled_ticks=77,
    )
    assert error.code == "connector_busy"
    assert error.settled_cost_ticks == 77
    assert secret not in error.message


async def test_custom_provider_key_is_absent_from_storage_api_and_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _settings(tmp_path)
    settings.ensure_directories()

    async def fake_security(*arguments: str, stdin: bytes | None = None) -> int:
        assert KEY not in arguments
        assert stdin is not None
        return 0

    monkeypatch.setattr("studio_mac.api.service_keys._security", fake_security)
    app = create_app(settings=settings, connectors=[])
    with TestClient(app) as client:
        created = client.post(
            "/api/settings/providers",
            json=_document(key_account=""),
            headers={"X-Studio-Request": "1"},
        )
        assert created.status_code == 201
        saved = client.put(
            "/api/settings/services/fixture_provider/key",
            json={"key": KEY},
            headers={"X-Studio-Request": "1"},
        )
        listed = client.get("/api/settings/providers")
        assert saved.status_code == 200
        assert KEY not in saved.text
        assert KEY not in listed.text
    stored = (settings.custom_providers_root / "fixture_provider.json").read_text()
    assert KEY not in stored
    assert KEY not in caplog.text


async def test_custom_provider_key_is_absent_from_connector_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _public_dns(monkeypatch)
    connector = _connector(
        _definition(), lambda _request: httpx.Response(500, text=KEY)
    )
    with pytest.raises(StudioMacError):
        await connector.submit(SubmitContext("job", _request(), tmp_path))
    assert KEY not in caplog.text


async def test_custom_provider_without_cost_model_is_refused_unless_cost_unknown(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    conn = connect(settings)
    migrate(conn)
    document = _document()
    document["operations"][0]["cost_model"] = None
    strict = _connector(
        ProviderDefinition.model_validate(document),
        lambda _request: pytest.fail("strict spend must refuse before HTTP"),
    )
    registry = ConnectorRegistry([strict], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=JobsRepository(conn),
        artifacts=ArtifactsRepository(conn, artifacts_root=settings.artifacts_root),
    )
    try:
        with pytest.raises(StudioMacError) as caught:
            await runner.submit(_request())
        assert caught.value.status == 422
        assert "cost model" in caught.value.message
    finally:
        await runner.stop()
        conn.close()

    document["cost_unknown"] = True
    unknown = _connector(
        ProviderDefinition.model_validate(document),
        lambda _request: httpx.Response(500),
    )
    envelope = unknown.spec.capabilities[0]
    assert envelope.cost_unknown is True
    assert public_capability(envelope).cost_unknown is True
    assert unknown.spec.cost_hint == "Cost unknown — counted as $0 toward spend caps."


async def test_xai_manifest_restart_recovery_reattaches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    settings = _settings(tmp_path)
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    now = datetime.now(timezone.utc)
    request = JobSubmitRequest(
        tool_id="animate",
        connector_id="xai_grok",
        capability="video_generation",
        prompt="recover me",
        engine_id="lite",
        video_duration_s=4,
        video_resolution="480p",
        offbox_consent=True,
    )
    jobs.create(
        JobRecord(
            job_id="recover-xai",
            tool_id="animate",
            capability="video_generation",
            connector_id="xai_grok",
            connector_kind=ConnectorKind.API,
            media_type=MediaType.VIDEO,
            state=JobState.RUNNING,
            external_id="req-old",
            request=request.model_dump(mode="json"),
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=None,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=now,
        )
    )
    seen: list[httpx.Request] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        seen.append(http_request)
        host = http_request.headers.get("host")
        if host == "vidgen.x.ai":
            return httpx.Response(
                200, content=VIDEO, headers={"Content-Type": "video/mp4"}
            )
        return httpx.Response(
            200,
            json={
                "status": "done",
                "model": "grok-imagine-video-1.5-lite",
                "video": {
                    "url": "https://vidgen.x.ai/file",
                    "duration": 4,
                    "respect_moderation": True,
                },
                "usage": {"cost_in_usd_ticks": 30},
            },
        )

    client = _client(handler)
    picture = XaiGrokConnector(
        settings=settings,
        client=client,
        api_key=KEY,
        enabled=True,
    )
    video = DeclarativeHttpConnector(
        definition=_xai_definition(), client=client, api_key=KEY, custom=False
    )
    connector = OperationRouterConnector([picture, video])
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=ArtifactsRepository(conn, artifacts_root=settings.artifacts_root),
    )
    await runner.start()
    try:
        task = runner.task_for("recover-xai")
        assert task is not None
        await task
        finished = jobs.get("recover-xai")
        assert finished is not None and finished.state is JobState.COMPLETED
        assert all(item.method != "POST" for item in seen)
        assert any(item.url.path.endswith("/videos/req-old") for item in seen)
    finally:
        await runner.stop()
        await client.aclose()
        conn.close()


# --------------------------------------------------------------------------
# the size of a request, and the states of a provider
# --------------------------------------------------------------------------


def _media_document(**changes: Any) -> dict[str, Any]:
    """A provider that carries a picture in its request."""

    document = _document(**changes)
    operation = document["operations"][0]
    operation["inputs"] = [
        {
            "role": "start_frame",
            "required": True,
            "max_count": 1,
            "normalize_image": "png",
        }
    ]
    operation["request_template"] = {
        "model": "{model}",
        "prompt": "{prompt}",
        "image": {"url": "{input.start_frame.data_url}"},
    }
    return document


def test_a_provider_that_carries_media_must_say_how_large_a_request_may_be() -> None:
    """A data address is read and made much larger: a cap must be there."""

    document = _media_document()
    with pytest.raises(ValidationError) as caught:
        ProviderDefinition.model_validate(document)
    assert "how large a request" in str(caught.value)

    document["max_request_body_bytes"] = 1000
    definition = ProviderDefinition.model_validate(document)
    assert definition.max_request_body_bytes == 1000


async def test_a_file_too_large_to_send_is_refused_before_it_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    picture = tmp_path / "start.png"
    picture.write_bytes(_png())
    connector = _connector(
        ProviderDefinition.model_validate(
            _media_document(max_request_body_bytes=16)
        ),
        _success,
    )
    staged = StagedInput(
        role=JobInputRole.START_FRAME,
        source=JobInputSource.UPLOAD,
        source_id="start",
        artifact_id=None,
        ordinal=1,
        path=picture,
        media_type="image",
        sha256="0" * 64,
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext("job", _request(), tmp_path, (staged,))
        )
    assert caught.value.code == "payload_too_large"
    assert caught.value.public is True
    assert "too large to send to Fixture provider" in caught.value.message


async def test_a_state_the_definition_calls_failed_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The failure states a definition declares are failures of the job."""

    _public_dns(monkeypatch)

    def answering(status: str) -> Callable[[httpx.Request], httpx.Response]:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                return httpx.Response(200, json={"id": "req-1"})
            return httpx.Response(
                200,
                json={"status": status, "usage": {"cost_in_usd_ticks": 20}},
            )

        return handler

    document = _document()
    document["operations"][0]["poll"]["status_map"] = {
        "waiting": "running",
        "done": "completed",
        "broken": "failed",
        "refused": "connector_declined",
    }
    definition = ProviderDefinition.model_validate(document)

    connector = _connector(definition, answering("broken"))
    submitted = await connector.submit(
        SubmitContext("job", _request(), tmp_path)
    )
    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.FAILED
    assert polled.error_code == "video_failed"
    # The price the provider reported is kept.
    assert polled.usage_cost_ticks == 20

    connector = _connector(definition, answering("refused"))
    submitted = await connector.submit(
        SubmitContext("job", _request(), tmp_path)
    )
    polled = await connector.poll(submitted.external_id)
    assert polled.state is JobState.FAILED
    assert polled.error_code == "connector_declined"
    assert polled.usage_cost_ticks == 20


def test_every_priced_provider_gets_a_cap_and_a_month() -> None:
    """A service that has a price has a cap of one job and of a month."""

    per_job, per_month, global_cap = resolved_caps(
        SpendPreferences(), ("xai_grok", "venice", "custom_one")
    )
    assert per_job["xai_grok"] == 5_000_000_000
    assert per_job["venice"] == 40_000_000_000
    assert per_job["custom_one"] == 5_000_000_000
    assert per_month["xai_grok"] == 50_000_000_000
    assert per_month["venice"] == 50_000_000_000
    assert per_month["custom_one"] == 50_000_000_000
    assert global_cap == 100_000_000_000


# -- a key replaced in Settings is used at once ---------------------------


async def test_a_replaced_key_is_used_at_once_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Authorization", ""))
        return httpx.Response(200, json={"ok": True})

    connector = _connector(_venice_definition(enabled=True), handler, custom=False)
    picture = XaiGrokConnector(
        settings=_settings(tmp_path),
        client=_client(handler),
        api_key=KEY,
        enabled=True,
    )
    registry = ConnectorRegistry([connector, picture], settings=_settings(tmp_path))
    try:
        assert registry.use_key("venice", "new-secret-value") is True
        assert await connector.check_key() == "Key works."
        assert seen[-1] == "Bearer new-secret-value"
        assert registry.use_key("xai_grok", "other-new-value") is True
        assert picture._key() == "other-new-value"
        assert registry.use_key("venice", None) is True
        assert await connector.check_key() == "No key is saved."
        assert registry.spec("venice").key_present is False
        assert registry.spec("venice").health_reason is not None
        assert registry.use_key("not_a_service", "whatever-value") is False
    finally:
        await connector._client.aclose()
        await picture._client.aclose()


async def test_key_check_says_plainly_whether_the_key_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)
    status = {"code": 401}
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status["code"], text="provider words")

    connector = _connector(_venice_definition(enabled=True), handler, custom=False)
    try:
        assert await connector.check_key() == "The service refused this key."
        status["code"] = 200
        assert await connector.check_key() == "Key works."
        status["code"] = 500
        assert await connector.check_key() == "Could not check the key right now. Try again."
        request = seen[0]
        assert request.method == "GET"
        assert request.url.path == "/api/v1/api_keys/rate_limits"
        assert KEY not in str(request.url)
        assert request.content == b""
    finally:
        await connector._client.aclose()


def test_a_key_check_path_must_be_a_plain_path() -> None:
    base = _venice_definition().model_dump(mode="json")
    for bad in ("https://elsewhere.example/x", "/x?key={key}", "/../x", "x"):
        with pytest.raises(ValidationError):
            ProviderDefinition.model_validate({**base, "key_check_path": bad})


async def test_a_refusal_keeps_its_short_code_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The code of a refusal is private: the poll keeps it, and the words
    of the provider are never shown."""

    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"id": "req-1"})
        return httpx.Response(
            200,
            json={
                "status": "declined",
                "error": {
                    "code": "content_policy",
                    "message": "the prompt was refused",
                },
            },
        )

    connector = _connector(_definition(), handler)
    try:
        submitted = await connector.submit(
            SubmitContext("job-1", _request(), tmp_path / "job-1")
        )
        polled = await connector.poll(submitted.external_id)
        assert polled.state is JobState.FAILED
        assert polled.error_code == "connector_declined"
        assert polled.provider_refusal_code == "content_policy"
        assert "content_policy" not in str(polled.result)
        assert "prompt" not in (polled.error_message or "")
        assert "refused" not in (polled.error_message or "")
    finally:
        await connector._client.aclose()


# --------------------------------------------------------------------------
# OpenAI: the picture is in the answer itself
# --------------------------------------------------------------------------


def _openai_definition(*, enabled: bool = False) -> ProviderDefinition:
    """The shipped OpenAI provider, on or off."""

    definition = next(
        item for item in load_shipped_definitions() if item.id == "openai"
    )
    return definition.model_copy(update={"enabled": enabled})


def _openai_request(**changes: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "quick",
        "connector_id": "openai",
        "capability": "t2i",
        "prompt": "a paper boat on a quiet pond",
        "engine_id": "openai_mini_medium",
        "offbox_consent": True,
    }
    fields.update(changes)
    return JobSubmitRequest(**fields)


def _openai_answer(picture: bytes) -> dict[str, Any]:
    """The answer of OpenAI: the picture is inside it."""

    return {
        "created": 1,
        "data": [{"b64_json": base64.b64encode(picture).decode("ascii")}],
        "usage": {"total_tokens": 12},
    }


def test_openai_manifest_loads_and_is_off_by_default() -> None:
    definition = _openai_definition()

    assert definition.id == "openai"
    assert definition.display_name == "OpenAI"
    assert definition.base_url == "https://api.openai.com/v1"
    assert definition.key_account == "OPENAI_API_KEY"
    assert definition.auth_header == "Authorization"
    assert definition.auth_prefix == "Bearer "
    assert definition.key_check_path == "/models"
    assert definition.enabled is False
    assert definition.allow_private_network is False
    assert definition.max_parallel == 2

    operations = {item.operation.value: item for item in definition.operations}
    assert set(operations) == {"t2i", "edit"}
    assert operations["t2i"].submit_path == "/images/generations"
    assert operations["edit"].submit_path == "/images/edits"
    for operation in operations.values():
        assert operation.media_type is MediaType.IMAGE
        assert operation.submission_mode is SubmissionMode.SYNC
        assert operation.poll is None
        assert operation.request_id_selector is None
        # The picture is in the answer: that is where the result is.
        assert operation.inline_base64_selector == "data.0.b64_json"
        assert operation.download_url_selector is None
        assert DeclarativeHttpConnector._answer_cap(operation) == (
            (20 * 1024 * 1024 * 4) // 3 + 64 * 1024
        )
        assert operation.download_policy.media_types == ("image/*",)
        assert operation.download_policy.allowed_hosts == ("api.openai.com",)
        # One engine per model and quality: the quality is a fixed part of
        # the body. The cheap mini comes first; every model has a price.
        models = operation.models
        assert len(models) == 21
        assert [model.engine_id for model in models[:3]] == [
            "openai_mini_low",
            "openai_mini_medium",
            "openai_mini_high",
        ]
        assert models[0].label == "GPT Image mini · Low"
        assert len({model.engine_id for model in models}) == 21
        assert {model.request_template["model"] for model in models} == {
            "gpt-image-1-mini",
            "gpt-image-1.5",
            "gpt-image-2",
            "gpt-image-2.5-flare",
            "gpt-image-2.5-sunburst",
            "gpt-image-2.6-flare",
            "gpt-image-2.6-sunburst",
        }
        for model in models:
            assert model.request_template["quality"] in {"low", "medium", "high"}
            assert model.resolutions == ("1024x1024", "1024x1536", "1536x1024")
            assert operation.cost_model.fixed_ticks_by_model[model.id] > 0
        # The price of a mini picture, in whole ticks: one, two and six cents.
        assert operation.cost_model.fixed_ticks_by_model["gpt-image-1-mini-low"] == 100_000_000
        assert operation.cost_model.fixed_ticks_by_model["gpt-image-1-mini-high"] == 600_000_000

    binding = operations["edit"].inputs[0]
    assert binding.role is JobInputRole.REFERENCE_IMAGE
    assert binding.required is True
    assert binding.max_count == 16
    # Every picture is an object that holds one address.
    assert binding.as_object_list_key == "image_url"
    assert operations["t2i"].inputs == ()
    venice_operations = {
        operation.operation.value: operation
        for operation in _venice_definition().operations
    }
    assert DeclarativeHttpConnector._answer_cap(venice_operations["t2i"]) == (
        (20 * 1024 * 1024 * 4) // 3 + 64 * 1024
    )
    assert all(
        DeclarativeHttpConnector._answer_cap(operation) is None
        for name, operation in venice_operations.items()
        if name != "t2i"
    )


async def test_openai_t2i_body_and_inline_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    picture = _png(4, 4)
    encoded = base64.b64encode(picture).decode("ascii")
    seen: list[httpx.Request] = []
    answer_caps: list[int] = []
    real_pinned_send = declarative_http.pinned_send

    async def recording_send(*args: Any, **kwargs: Any) -> httpx.Response:
        answer_caps.append(int(kwargs["max_response_bytes"]))
        return await real_pinned_send(*args, **kwargs)

    monkeypatch.setattr(declarative_http, "pinned_send", recording_send)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_openai_answer(picture))

    connector = _connector(_openai_definition(enabled=True), handler, custom=False)
    folder = tmp_path / "job-openai"
    try:
        submitted = await connector.submit(
            SubmitContext("job-openai", _openai_request(), folder)
        )
        polled = await connector.poll(submitted.external_id)
        fetched = await connector.fetch(
            submitted.external_id, dict(polled.result or {}), folder
        )

        # The body: the model, the words, the size, the quality and one
        # picture. Nothing else goes out.
        assert seen[0].url.path == "/v1/images/generations"
        assert json.loads(seen[0].content) == {
            "model": "gpt-image-1-mini",
            "prompt": "a paper boat on a quiet pond",
            "size": "1024x1024",
            "quality": "medium",
            "n": 1,
        }
        assert answer_caps == [(20 * 1024 * 1024 * 4) // 3 + 64 * 1024]
        # The key is in the one header and nowhere else.
        assert seen[0].headers["authorization"] == f"Bearer {KEY}"
        assert KEY not in seen[0].content.decode("utf-8")
        assert KEY not in str(seen[0].url)
        assert all(
            KEY not in value
            for name, value in seen[0].headers.items()
            if name.lower() != "authorization"
        )

        # The picture is on the disk, whole, under its own name.
        assert polled.state is JobState.COMPLETED
        assert fetched.mime_types == ("image/png",)
        assert Path(fetched.files[0]).name == ".incoming-0.png"
        assert Path(fetched.files[0]).read_bytes() == picture
        assert not list(folder.glob("*.part"))

        # The text of the picture is nowhere in the result of the job.
        assert encoded not in json.dumps(polled.result or {})
        assert encoded not in json.dumps(fetched.result or {})
        assert polled.result is not None
        assert "b64_json" not in json.dumps(polled.result)
    finally:
        await connector._client.aclose()


@pytest.mark.parametrize(
    ("picture", "mime_type", "suffix"),
    [
        (_png(2, 2), "image/png", ".png"),
        (
            b"\xff\xd8\xff\xe0" + b"\x00" * 12 + b"\xff\xd9",
            "image/jpeg",
            ".jpg",
        ),
        (b"RIFF\x04\x00\x00\x00WEBPVP8 ", "image/webp", ".webp"),
    ],
)
async def test_inline_result_sniffs_the_three_picture_types(
    picture: bytes,
    mime_type: str,
    suffix: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_openai_answer(picture))

    connector = _connector(_openai_definition(enabled=True), handler, custom=False)
    folder = tmp_path / suffix.removeprefix(".")
    try:
        submitted = await connector.submit(
            SubmitContext("job", _openai_request(), folder)
        )
        polled = await connector.poll(submitted.external_id)
        fetched = await connector.fetch(
            submitted.external_id, dict(polled.result or {}), folder
        )
        assert fetched.mime_types == (mime_type,)
        assert Path(fetched.files[0]).suffix == suffix
        assert Path(fetched.files[0]).read_bytes() == picture
    finally:
        await connector._client.aclose()


async def test_openai_edit_sends_images_as_image_url_objects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    picture = _png(3, 3)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_openai_answer(picture))

    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    first.write_bytes(_png(2, 2))
    second.write_bytes(_png(3, 3))
    inputs = (
        _provider_input(first, JobInputRole.REFERENCE_IMAGE, 1),
        _provider_input(second, JobInputRole.REFERENCE_IMAGE, 2),
    )
    request = _openai_request(
        capability="edit",
        prompt="make the sky purple",
        engine_id="openai_mini_low",
    )
    connector = _connector(_openai_definition(enabled=True), handler, custom=False)
    folder = tmp_path / "job-edit"
    try:
        submitted = await connector.submit(
            SubmitContext("job-edit", request, folder, inputs)
        )
        polled = await connector.poll(submitted.external_id)
        fetched = await connector.fetch(
            submitted.external_id, dict(polled.result or {}), folder
        )

        assert seen[0].url.path == "/v1/images/edits"
        body = json.loads(seen[0].content)
        assert body["model"] == "gpt-image-1-mini"
        assert body["prompt"] == "make the sky purple"
        assert body["size"] == "1024x1024"
        assert body["quality"] == "low"
        assert body["n"] == 1
        # Every picture is an object that holds one address, in the order
        # the pictures were picked.
        binding = next(
            item
            for item in connector.definition.operations
            if item.operation.value == "edit"
        ).inputs[0]
        assert body["images"] == [
            {"image_url": connector._data_url_of(binding, inputs[0])},
            {"image_url": connector._data_url_of(binding, inputs[1])},
        ]
        assert all(
            item["image_url"].startswith("data:image/png;base64,")
            for item in body["images"]
        )
        assert Path(fetched.files[0]).read_bytes() == picture
    finally:
        await connector._client.aclose()


async def test_openai_create_t2i_and_edit_route_through_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The two Create requests reach OpenAI through the real runner."""

    _public_dns(monkeypatch)
    picture = _png(5, 4)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_openai_answer(picture))

    settings = _settings(tmp_path)
    settings.ensure_directories()
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)

    now = datetime.now(timezone.utc)
    parent = JobRecord(
        job_id="create-openai-reference",
        tool_id="upload",
        capability="t2i",
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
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
        privacy="public",
        offbox_consent_at=None,
    )
    jobs.create(parent)
    reference_temp = tmp_path / "create-reference.png"
    reference_temp.write_bytes(_png(3, 6))
    artifacts.create_owned_from_temp(
        job_id=parent.job_id,
        temp_path=reference_temp,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
    )

    connector = _connector(_openai_definition(enabled=True), handler, custom=False)
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    await runner.start()
    try:
        assert connector.spec.enabled is True
        assert connector.spec.configured is True
        assert connector.spec.key_present is True
        # The registry publishes the three provider-declared resolutions as
        # the existing square/portrait/landscape shape choices.
        for capability in connector.spec.capabilities:
            for engine in capability.engines:
                assert [
                    (size.width, size.height, size.shape, size.tier, size.proven)
                    for size in engine.sizes
                ] == [
                    (1024, 1024, "square", "standard", True),
                    (1024, 1536, "portrait", "standard", True),
                    (1536, 1024, "landscape", "standard", True),
                ]

        t2i = await runner.submit(
            _openai_request(width=1536, height=1024)
        )
        edit = await runner.submit(
            _openai_request(
                capability="edit",
                engine_id="openai_mini_low",
                references=[ReferenceInput(job_id=parent.job_id)],
            )
        )
        for submitted in (t2i, edit):
            task = runner.task_for(submitted.job_id)
            assert task is not None
            await task
            finished = jobs.get(submitted.job_id)
            assert finished is not None
            assert finished.state is JobState.COMPLETED
            assert finished.connector_id == "openai"
            assert finished.result["cost_source"] == "estimate"
            assert "b64_json" not in json.dumps(finished.result or {})
            output = artifacts.list_for_job(submitted.job_id)
            assert len(output) == 1
            assert artifacts.resolve_read_path(output[0]).read_bytes() == picture

        assert [request.url.path for request in seen] == [
            "/v1/images/generations",
            "/v1/images/edits",
        ]
        generation_body = json.loads(seen[0].content)
        assert generation_body["size"] == "1536x1024"
        edit_body = json.loads(seen[1].content)
        # An edit that follows its picture is sent at the size of the
        # picture's shape: the parent here is 3x6, taller than wide.
        assert edit_body["size"] == "1024x1536"
        assert len(edit_body["images"]) == 1
        assert edit_body["images"][0]["image_url"].startswith(
            "data:image/png;base64,"
        )
    finally:
        await runner.stop()
        await connector._client.aclose()
        conn.close()


async def test_inline_result_over_cap_is_refused_before_decoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A picture that is too big never becomes a picture in memory."""

    _public_dns(monkeypatch)
    document = _openai_definition().to_document()
    document["operations"][0]["download_policy"]["max_bytes"] = 16
    definition = ProviderDefinition.model_validate(document)
    huge = b"\x89PNG\r\n\x1a\n" + b"\x00" * 4096
    answer = _openai_answer(huge)

    def must_not_decode(*_args: Any, **_kwargs: Any) -> bytes:
        raise AssertionError("an over-cap inline result was decoded")

    monkeypatch.setattr(declarative_http.base64, "b64decode", must_not_decode)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answer)

    connector = _connector(definition, handler, custom=False)
    try:
        with pytest.raises(StudioMacError) as caught:
            await connector.submit(
                SubmitContext("job", _openai_request(), tmp_path / "job")
            )
        assert caught.value.code == "payload_too_large"
        assert not list((tmp_path / "job").glob(".incoming-*"))
    finally:
        await connector._client.aclose()


@pytest.mark.parametrize(
    "answer",
    [
        # Not base64 at all.
        {"data": [{"b64_json": "not base64 at all!!"}]},
        # The strict decoder does not forgive whitespace around base64.
        {"data": [{"b64_json": " Zm9v"}]},
        # Base64, but not a picture.
        {"data": [{"b64_json": base64.b64encode(b"just words").decode("ascii")}]},
        # No picture in the answer at all.
        {"created": 1, "data": []},
    ],
)
async def test_inline_result_not_an_image_is_bad_response(
    answer: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _public_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answer)

    connector = _connector(_openai_definition(enabled=True), handler, custom=False)
    folder = tmp_path / "job"
    try:
        with pytest.raises(StudioMacError) as caught:
            await connector.submit(SubmitContext("job", _openai_request(), folder))
        assert caught.value.code == "connector_bad_response"
        assert caught.value.public is False
        assert not list(folder.glob(".incoming-*"))
        # Nothing of the answer is written to the log.
        assert "b64_json" not in caplog.text
    finally:
        await connector._client.aclose()


async def test_openai_400_and_429_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _public_dns(monkeypatch)
    provider_words = "the words of the provider must never be shown"

    checks = (
        (
            400,
            "connector_declined",
            "OpenAI could not use that request or those pictures. "
            "Change the words or pictures and try again.",
        ),
        (
            429,
            "connector_busy",
            "OpenAI is busy or the account is out of credit. Try again later.",
        ),
    )
    for status, code, message in checks:
        def answering(status: int) -> Callable[[httpx.Request], httpx.Response]:
            def handler(request: httpx.Request) -> httpx.Response:
                return httpx.Response(
                    status,
                    json={
                        "error": {
                            "code": "invalid_image_file",
                            "message": provider_words,
                        }
                    },
                )

            return handler

        connector = _connector(
            _openai_definition(enabled=True), answering(status), custom=False
        )
        try:
            with pytest.raises(StudioMacError) as caught:
                await connector.submit(
                    SubmitContext("job", _openai_request(), tmp_path / f"job-{status}")
                )
            assert caught.value.code == code
            assert caught.value.message == message
            assert caught.value.public is True
            assert provider_words not in caught.value.message
        finally:
            await connector._client.aclose()


def test_schema_requires_exactly_one_result_source() -> None:
    """The result of a job comes from one place, and only one."""

    base = _openai_definition().to_document()
    # The picture is in the answer: that is the one source.
    assert ProviderDefinition.model_validate(base) is not None

    # An address as well would leave two ways to the same result.
    both = json.loads(json.dumps(base))
    both["operations"][0]["download_url_selector"] = "data.0.url"
    with pytest.raises(ValidationError):
        ProviderDefinition.model_validate(both)

    # No source at all is not a definition either.
    neither = json.loads(json.dumps(base))
    neither["operations"][0]["inline_base64_selector"] = None
    with pytest.raises(ValidationError):
        ProviderDefinition.model_validate(neither)

    # An inline picture is the synchronous answer itself, not something
    # that may be mixed with a later poll result.
    delayed = json.loads(json.dumps(base))
    delayed["operations"][0]["submission_mode"] = "async"
    delayed["operations"][0]["request_id_selector"] = "id"
    delayed["operations"][0]["poll"] = {
        "method": "GET",
        "path": "/jobs",
        "append_request_id": True,
        "body_template": None,
        "media_in_body": True,
        "status_selector": "status",
        "status_map": {"done": "completed"},
        "default_failure_code": "image_failed",
        "retry_after_s": 1,
        "max_elapsed_s": 30,
        "cancel_method": None,
        "cancel_path": None,
    }
    with pytest.raises(ValidationError):
        ProviderDefinition.model_validate(delayed)

    # A service that takes the job is asked about it, and the answer may
    # be the picture itself: that is still one source.
    venice = _venice_definition().to_document()
    assert ProviderDefinition.model_validate(venice) is not None
    body = json.loads(json.dumps(venice))
    body["operations"][0]["download_url_selector"] = None
    assert ProviderDefinition.model_validate(body) is not None


def test_openai_in_settings_services_and_key_account(tmp_path: Path) -> None:
    """The service card, the switch and the key of OpenAI."""

    assert keystore.ACCOUNTS["openai"] == "OPENAI_API_KEY"
    assert "openai" in keys.KEY_SERVICE_IDS
    assert "venice" in keystore.ACCOUNTS

    # The switch is a runtime name of its own, and it is off by default.
    switch = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_OPENAI_ENABLED"]
    assert switch.service == "openai"
    assert switch.field == "enabled"
    assert switch.default == "0"
    assert EDITABLE_SERVICE_FIELDS_BY_SERVICE["openai"] == ("enabled",)
    assert _settings(tmp_path).openai_enabled is False
    turned_on = Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "data"),
            "STUDIO_MAC_OPENAI_ENABLED": "1",
        }
    )
    assert turned_on.openai_enabled is True

    settings = _settings(tmp_path)
    settings.ensure_directories()
    connector = DeclarativeHttpConnector(
        definition=_openai_definition(enabled=True),
        client=_client(lambda _request: httpx.Response(200, json={})),
        api_key=KEY,
        custom=False,
    )
    app = create_app(settings=settings, connectors=[connector])
    with TestClient(app) as client:
        body = client.get("/api/settings").json()
        services = {item["id"]: item for item in body["services"]}
        assert "openai" in services
        card = services["openai"]
        assert card["label"] == "OpenAI"
        assert card["needs_key"] is True
        assert card["kind"] == "api"
        # The switch is on the card, and it may be changed.
        fields = {item["name"]: item for item in card["fields"]}
        assert fields["enabled"]["editable"] is True
