"""The shared fixtures: a temporary Mac, fake connectors and a test client.

Nothing here reaches the network, the real data root or ComfyUI. Every
fixture works inside a temporary folder.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.config import Settings
from studio_mac.connectors.base import (
    Connector,
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobState,
    MediaType,
    PrivacyClass,
)
from studio_mac.registry import CapabilitySpec, ConnectorSpec, EngineSpec, SizeSpec
from studio_mac.repositories import JobRecord
from studio_mac.sizes import SHAPES, SIZE_TABLE, TIERS, proven as size_is_proven


@pytest.fixture(autouse=True)
def allowed_test_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Synthetic ASGI hosts opt in through the documented allowlist."""

    monkeypatch.setenv("STUDIO_MAC_ALLOWED_HOSTS", "testserver,mac")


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


def migrate_to(conn: Any, version: int) -> None:
    """Apply the production migrations only through ``version``."""

    from studio_mac.db import MIGRATIONS, _applied, transaction

    for number, name, statements in MIGRATIONS:
        if number > version:
            break
        if _applied(conn, number):
            continue
        with transaction(conn):
            for statement in statements:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (number, name, "2026-01-01T00:00:00+00:00"),
            )


# --------------------------------------------------------------------------
# the specs
# --------------------------------------------------------------------------


def size_table(proven: bool = True) -> tuple[SizeSpec, ...]:
    """The size table of an engine: every shape and every tier."""

    rows: list[SizeSpec] = []
    for shape in SHAPES:
        for tier in TIERS:
            width, height = SIZE_TABLE[(shape, tier)]
            rows.append(
                SizeSpec(
                    width=width,
                    height=height,
                    proven=bool(proven and size_is_proven(width, height)),
                    shape=shape,
                    tier=tier,
                )
            )
    return tuple(rows)


def proven_sizes(table: tuple[SizeSpec, ...]) -> tuple[SizeSpec, ...]:
    """The sizes of a table that this Mac has made."""

    return tuple(size for size in table if size.proven)


def local_spec() -> ConnectorSpec:
    """The picture service on this Mac."""

    turbo_table = size_table(proven=True)
    standard_table = size_table(proven=False)
    return ConnectorSpec(
        id="local_comfy",
        label="This Mac",
        kind=ConnectorKind.LOCAL,
        privacy_class=PrivacyClass.LOCAL_ONLY,
        capabilities=(
            CapabilitySpec(
                id="t2i",
                media_type=MediaType.IMAGE,
                min_refs=0,
                max_refs=0,
                engines=(
                    EngineSpec(
                        id="turbo",
                        label="Turbo",
                        capabilities=frozenset({"t2i"}),
                        sizes=proven_sizes(turbo_table),
                        size_table=turbo_table,
                        min_refs=0,
                        max_refs=0,
                        speed_lora_options=(True,),
                        default_speed_lora=True,
                    ),
                    EngineSpec(
                        id="standard",
                        label="Standard",
                        capabilities=frozenset({"t2i"}),
                        sizes=(),
                        size_table=standard_table,
                        min_refs=0,
                        max_refs=0,
                        speed_lora_options=(False,),
                        default_speed_lora=False,
                        proven=False,
                        unavailable_reason="Not proven on this Mac yet",
                    ),
                ),
            ),
            CapabilitySpec(
                id="edit",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=16,
                engines=(
                    EngineSpec(
                        id="edit",
                        label="Edit",
                        capabilities=frozenset({"edit"}),
                        sizes=proven_sizes(turbo_table),
                        size_table=turbo_table,
                        min_refs=1,
                        max_refs=16,
                        speed_lora_options=(True, False),
                        default_speed_lora=True,
                    ),
                ),
            ),
        ),
        configured=True,
        enabled=True,
        key_present=False,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="No API charge",
        latency_hint="About 2-14 minutes",
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


def describe_spec() -> ConnectorSpec:
    """The description service."""

    return ConnectorSpec(
        id="minimax_describe",
        label="Describe (picture to words)",
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_DESCRIPTION,
        capabilities=(
            CapabilitySpec(
                id="describe",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=1,
                engines=(),
            ),
        ),
        configured=True,
        enabled=True,
        key_present=True,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="Provider usage may be billed",
        latency_hint="Usually under two minutes",
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


def browser_spec() -> ConnectorSpec:
    """The on-device upscaler."""

    return ConnectorSpec(
        id="browser_upscale",
        label="On-device browser upscale",
        kind=ConnectorKind.BROWSER,
        privacy_class=PrivacyClass.LOCAL_ONLY,
        capabilities=(
            CapabilitySpec(
                id="browser_upscale",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=1,
                engines=(
                    EngineSpec(
                        id="balanced",
                        label="Balanced",
                        capabilities=frozenset({"browser_upscale"}),
                        sizes=(),
                        min_refs=1,
                        max_refs=1,
                        speed_lora_options=(),
                        default_speed_lora=None,
                    ),
                ),
            ),
        ),
        configured=True,
        enabled=True,
        key_present=False,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="No API charge",
        latency_hint="A few minutes",
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


def paid_api_spec(connector_id: str, label: str, reason: str) -> ConnectorSpec:
    """A paid picture service, disabled."""

    return ConnectorSpec(
        id=connector_id,
        label=label,
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=(),
        configured=False,
        enabled=False,
        key_present=False,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="Paid provider",
        latency_hint=None,
        health=ConnectorState.NOT_SET_UP,
        health_reason=reason,
    )


def failing_spec() -> ConnectorSpec:
    """A service that refuses every request."""

    return ConnectorSpec(
        id="failing_connector",
        label="Refusing service",
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_MEDIA,
        capabilities=(
            CapabilitySpec(
                id="image_generation",
                media_type=MediaType.IMAGE,
                min_refs=0,
                max_refs=0,
                engines=(
                    EngineSpec(
                        id="failing",
                        label="Failing",
                        capabilities=frozenset({"image_generation"}),
                        sizes=(),
                        min_refs=0,
                        max_refs=0,
                    ),
                ),
            ),
        ),
        configured=True,
        enabled=True,
        key_present=True,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="Paid provider",
        latency_hint=None,
        health=ConnectorState.ACTIVE,
        health_reason=None,
    )


# --------------------------------------------------------------------------
# the fake connectors
# --------------------------------------------------------------------------


class FakeConnector:
    """A connector that answers without a network."""

    def __init__(self, spec: ConnectorSpec, *, fail_with: str | None = None) -> None:
        self.spec = spec
        self.fail_with = fail_with
        self.submitted: list[str] = []
        self.cancelled: list[str] = []
        self.fetched: list[str] = []

    async def submit(self, context: SubmitContext) -> SubmitResult:
        if self.fail_with:
            raise RuntimeError(self.fail_with)
        self.submitted.append(context.job_id)
        return SubmitResult(external_id=f"ext-{context.job_id}")

    async def poll(self, external_id: str) -> PollResult:
        return PollResult(state=JobState.COMPLETED, result={"fake": True})

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(png_bytes())
        self.fetched.append(external_id)
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        self.cancelled.append(external_id)


class _Occupier:
    """Holds a connector slot so that the next submission is refused."""

    def __init__(self, runner: Any, connector_id: str) -> None:
        self.runner = runner
        self.connector_id = connector_id

    def __enter__(self) -> "_Occupier":
        self.runner.reserve_slot(self.connector_id)
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        self.runner.release_slot(self.connector_id)
        return False


@dataclass
class PrivateJob:
    """A finished job whose prompt and file name must never be published."""

    job_id: str
    prompt: str
    filename: str


@dataclass
class FailingConnector:
    """The request that a refusing service is asked to run."""

    request: dict[str, Any]


# --------------------------------------------------------------------------
# the fixtures
# --------------------------------------------------------------------------


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings for a Mac that lives in a temporary folder.

    The folders are not created here: a dry run must find nothing there.
    The models folder of ComfyUI is in the temporary tree too, so that no
    test ever writes into the real one.
    """

    return Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_PORT": "8190",
            "STUDIO_MAC_COMFY_MODELS_ROOT": str(tmp_path / "comfy" / "models"),
        }
    )


@pytest.fixture
def secret_value() -> str:
    return "s" + "k-studio-mac-secret-4c1f9a"


@pytest.fixture
def picture_bytes() -> bytes:
    """A small valid picture."""

    return png_bytes()


@pytest.fixture
def specs() -> dict[str, Callable[[], ConnectorSpec]]:
    return {
        "local": local_spec,
        "describe": describe_spec,
        "browser": browser_spec,
        "failing": failing_spec,
        "minimax_image": lambda: paid_api_spec(
            "minimax_image", "MiniMax image", "Disabled or key missing"
        ),
        "gemini_image": lambda: paid_api_spec(
            "gemini_image", "Gemini image", "Disabled or key missing"
        ),
        "meta_muse": lambda: paid_api_spec(
            "meta_muse", "Muse (Meta)", "Disabled or key missing"
        ),
        "xai_grok": lambda: paid_api_spec(
            "xai_grok", "Grok Imagine (xAI)", "Disabled or key missing"
        ),
        "seedance": lambda: paid_api_spec(
            "seedance", "Seedance video", "Later"
        ),
    }


@pytest.fixture
def connector_factory() -> Callable[..., FakeConnector]:
    def build(spec: ConnectorSpec, **kwargs: Any) -> FakeConnector:
        return FakeConnector(spec, **kwargs)

    return build


@pytest.fixture
def fake_connectors(
    specs: dict[str, Callable[[], ConnectorSpec]], secret_value: str
) -> list[Connector]:
    return [
        FakeConnector(specs["local"]()),
        FakeConnector(specs["describe"]()),
        FakeConnector(specs["browser"]()),
        FakeConnector(specs["minimax_image"]()),
        FakeConnector(specs["gemini_image"]()),
        FakeConnector(specs["meta_muse"]()),
        FakeConnector(specs["xai_grok"]()),
        FakeConnector(specs["seedance"]()),
        FakeConnector(
            specs["failing"](),
            fail_with=f"the upstream service refused key {secret_value}",
        ),
    ]


@pytest.fixture
def app(
    settings: Settings, fake_connectors: Sequence[Connector]
) -> FastAPI:
    return create_app(settings=settings, connectors=list(fake_connectors))


@pytest.fixture
def client(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A client that talks to the Mac the way the page of the Mac talks.

    Every change this Mac accepts carries the mark of the page, so the
    client carries it too. A test that wants a request without the mark
    makes a client of its own, without the mark.
    """

    monkeypatch.setenv("STUDIO_MAC_ALLOWED_HOSTS", "testserver")
    with TestClient(app, headers={"X-Studio-Request": "1"}) as test_client:
        yield test_client


@pytest.fixture
def local_submit() -> dict[str, Any]:
    return {
        "tool_id": "quick",
        "connector_id": "local_comfy",
        "capability": "t2i",
        "prompt": "a quiet portrait in window light",
        "engine_id": "turbo",
        "width": 1024,
        "height": 1024,
        "seed": 1234,
        "references": [],
        "speed_lora": True,
        "offbox_consent": False,
    }


@pytest.fixture
def offbox_submit() -> dict[str, Any]:
    return {
        "tool_id": "describe",
        "connector_id": "minimax_describe",
        "capability": "describe",
        "prompt": "",
        "engine_id": "describe",
        "width": None,
        "height": None,
        "seed": None,
        "references": [{"job_id": "00000000000000000000000000000000"}],
        "speed_lora": None,
        "offbox_consent": False,
    }


@pytest.fixture
def occupy_local_connector(client: TestClient) -> _Occupier:
    return _Occupier(client.app.state.runner, "local_comfy")


@pytest.fixture
def completed_private_job(client: TestClient, settings: Settings) -> PrivateJob:
    """A finished job with a prompt and a file name that must stay private."""

    jobs = client.app.state.jobs
    artifacts = client.app.state.artifacts
    prompt = "a private picture of a red bicycle"
    filename = "PRIVATE-bicycle-picture.png"
    job_id = "job-private-bicycle"
    now = datetime.now(timezone.utc)
    record = JobRecord(
        job_id=job_id,
        tool_id="quick",
        capability="t2i",
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
        state=JobState.COMPLETED,
        external_id=None,
        request={"prompt": prompt, "filename": filename},
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=now,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
    )
    jobs.create(record)
    incoming = settings.artifacts_root / job_id / ".incoming-import"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(png_bytes())
    artifacts.create_owned_from_temp(
        job_id=job_id,
        temp_path=incoming,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
        ordinal=0,
    )
    return PrivateJob(job_id=job_id, prompt=prompt, filename=filename)


@pytest.fixture
def failing_secret_connector(secret_value: str) -> FailingConnector:
    return FailingConnector(
        request={
            "tool_id": "quick",
            "connector_id": "failing_connector",
            "capability": "image_generation",
            "prompt": "make a picture",
            "engine_id": "failing",
            "width": None,
            "height": None,
            "seed": None,
            "references": [],
            "speed_lora": None,
            "offbox_consent": True,
        }
    )


@pytest.fixture
def chat_services_on(client: TestClient) -> None:
    """The services whose chat the Agent and the Advisor use, switched on.

    A chat provider follows its service's Enabled switch, and the cloud
    services start switched off on a new Mac.
    """

    response = client.patch(
        "/api/settings/runtime",
        json={"services": {name: {"enabled": True} for name in ("xai_grok", "openai", "minimax_image")}},
        headers={"X-Studio-Request": "1"},
    )
    assert response.status_code == 200, response.text
