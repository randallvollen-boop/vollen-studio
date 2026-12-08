"""SAM 3.1 mask decoding, grammar parsing and cut-out composition."""

from __future__ import annotations

import base64
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx
import pytest
from PIL import Image

from studio_mac.config import Settings
from studio_mac.connectors.base import StagedInput, SubmitContext
from studio_mac.connectors.meta_muse import (
    CUTOUT_FIXED_TICKS,
    SAM_ENGINE_ID,
    SAM_MODEL,
    MetaMuseConnector,
    _build_sam_request,
    _parse_sam_masks,
    _write_cutout_results,
)
from studio_mac.connectors.sam_mask_codec import (
    SegmentationMask,
    decode_mask_to_raster,
)
from studio_mac.errors import StudioMacError
from studio_mac.db import connect, migrate
from studio_mac.models import (
    ConnectorKind,
    JobInput,
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    MediaType,
)
from studio_mac.registry import ConnectorRegistry
from studio_mac.repositories import ArtifactsRepository, JobRecord, JobsRepository
from studio_mac.runner import JobRunner


ONE_BIT_PAYLOAD = "!!!!!(QO(0lu8?"
ONE_BIT_RASTER = bytes(
    [1, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 0, 1, 1, 1, 1, 0, 0, 0, 1]
)
LOSSLESS_PAYLOAD = "~!!!!.!0^zlTde]:)]`W"
LOSSLESS_RASTER = bytes([0, 0, 1, 1, 0, 1])
KEY = "test-model-key"
SECRET = "never-log-this-model-key"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings.from_env({"STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac")})


@pytest.fixture(autouse=True)
def public_meta_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


def client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def picture_bytes(width: int = 5, height: int = 5) -> bytes:
    picture = Image.new("RGBA", (width, height), (24, 80, 144, 255))
    output = io.BytesIO()
    picture.save(output, format="PNG")
    return output.getvalue()


def request() -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="cutout",
        connector_id="meta_muse",
        capability="cutout",
        prompt="the person",
        engine_id=SAM_ENGINE_ID,
        offbox_consent=True,
    )


def staged(path: Path) -> tuple[StagedInput, ...]:
    path.write_bytes(picture_bytes())
    return (
        StagedInput(
            role=JobInputRole.REFERENCE_IMAGE,
            source=JobInputSource.JOB_ARTIFACT,
            source_id="source-job",
            artifact_id="source-artifact",
            ordinal=0,
            path=path,
            media_type="image",
            sha256="0" * 64,
        ),
    )


def output_text(text: str) -> dict:
    return {
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": text}],
            }
        ]
    }


def one_object_output() -> str:
    return (
        "<0f>0<|box;x1=0;y1=0;x2=4;y2=4;w=5;h=5|>"
        f"<|mask;x=0;y=0;data=5,5,{ONE_BIT_PAYLOAD}|>"
    )


def test_decoder_matches_metas_one_bit_and_lossless_conformance_vectors() -> None:
    one_bit = SegmentationMask("one_bit", ONE_BIT_PAYLOAD, 5, 5)
    lossless = SegmentationMask("lossless", LOSSLESS_PAYLOAD, 3, 2)

    assert decode_mask_to_raster(one_bit) == ONE_BIT_RASTER
    assert decode_mask_to_raster(lossless) == LOSSLESS_RASTER


def test_parser_reads_several_objects_and_both_encodings() -> None:
    text = (
        "<0f>0<|box;x1=0;y1=0;x2=4;y2=4;w=8;h=8|>"
        f"<|mask;x=0;y=0;data=5,5,{ONE_BIT_PAYLOAD}|>,"
        "7<|box;x1=5;y1=0;x2=7;y2=1;w=8;h=8|>"
        f"<|mask;x=0;y=0;data=2,3,{LOSSLESS_PAYLOAD}|>"
    )

    records = _parse_sam_masks(text)

    assert [record.object_id for record in records] == ["0", "7"]
    assert records[0].mask.encoding == "one_bit"
    assert records[1].mask.encoding == "lossless"
    assert (records[1].left, records[1].top, records[1].right, records[1].bottom) == (
        5,
        0,
        8,
        2,
    )


def test_png_composition_uses_the_union_as_alpha_and_writes_the_mask(
    tmp_path: Path,
) -> None:
    records = _parse_sam_masks(one_object_output())
    cutout_path, mask_path = _write_cutout_results(
        picture_bytes(), records, tmp_path
    )

    with Image.open(cutout_path) as cutout:
        alpha = bytes(cutout.getchannel("A").getdata())
        assert alpha == bytes(value * 255 for value in ONE_BIT_RASTER)
        assert cutout.convert("RGB").getpixel((0, 0)) == (24, 80, 144)
    with Image.open(mask_path) as mask:
        assert mask.mode == "L"
        assert bytes(mask.getdata()) == bytes(value * 255 for value in ONE_BIT_RASTER)


def test_empty_output_is_a_valid_zero_match() -> None:
    assert _parse_sam_masks("") == ()
    assert _parse_sam_masks("   \n") == ()


async def test_cutout_request_and_two_results_follow_the_documented_schema(
    settings: Settings, tmp_path: Path
) -> None:
    seen: list[httpx.Request] = []

    def handler(sent: httpx.Request) -> httpx.Response:
        seen.append(sent)
        return httpx.Response(200, json=output_text(one_object_output()))

    connector = MetaMuseConnector(
        settings=settings, client=client(handler), api_key=KEY, enabled=True
    )
    inputs = staged(tmp_path / "source.png")
    submitted = await connector.submit(
        SubmitContext(
            job_id="cutout-job",
            request=request(),
            artifact_dir=tmp_path / "result",
            inputs=inputs,
        )
    )
    polled = await connector.poll(submitted.external_id)
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), tmp_path / "result"
    )

    assert len(fetched.files) == 2
    assert fetched.mime_types == ("image/png", "image/png")
    sent = seen[0]
    assert sent.url.path == "/v1/responses"
    assert sent.headers["host"] == "api.meta.ai"
    body = json.loads(sent.content)
    assert body["model"] == SAM_MODEL
    assert body["stream"] is False
    assert body["metadata"] == {"mask_encoding": "lossless"}
    assert body["input"][0]["content"][0] == {
        "type": "input_text",
        "text": "the person",
    }
    image_url = body["input"][0]["content"][1]["image_url"]
    assert image_url.startswith("data:image/png;base64,")
    assert base64.b64decode(image_url.split(",", 1)[1]).startswith(b"\x89PNG")


async def test_zero_matches_use_the_plain_nothing_found_message(
    settings: Settings, tmp_path: Path
) -> None:
    connector = MetaMuseConnector(
        settings=settings,
        client=client(lambda _request: httpx.Response(200, json=output_text(""))),
        api_key=KEY,
        enabled=True,
    )

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="cutout-job",
                request=request(),
                artifact_dir=tmp_path / "result",
                inputs=staged(tmp_path / "source.png"),
            )
        )

    assert caught.value.code == "nothing_found"
    assert caught.value.message == "Nothing matching that was found."


async def test_content_policy_violation_uses_the_existing_refusal_path(
    settings: Settings, tmp_path: Path
) -> None:
    connector = MetaMuseConnector(
        settings=settings,
        client=client(
            lambda _request: httpx.Response(
                400,
                json={
                    "error": {
                        "message": "provider text that is not shown",
                        "type": "invalid_request_error",
                        "code": "content_policy_violation",
                    }
                },
            )
        ),
        api_key=KEY,
        enabled=True,
    )

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="cutout-job",
                request=request(),
                artifact_dir=tmp_path / "result",
                inputs=staged(tmp_path / "source.png"),
            )
        )

    assert caught.value.code == "connector_declined"
    assert caught.value.provider_refusal_code == "content_policy_violation"


async def test_key_never_reaches_cutout_logs_or_results(
    settings: Settings,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    connector = MetaMuseConnector(
        settings=settings,
        client=client(
            lambda _request: httpx.Response(
                401, json={"error": {"message": f"bad key {SECRET}"}}
            )
        ),
        api_key=SECRET,
        enabled=True,
    )

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(
            SubmitContext(
                job_id="cutout-job",
                request=request(),
                artifact_dir=tmp_path / "result",
                inputs=staged(tmp_path / "source.png"),
            )
        )

    assert SECRET not in caught.value.message
    assert SECRET not in caught.value.body().message
    assert SECRET not in caplog.text


def test_registry_publishes_the_cutout_engine_and_fixed_price(settings: Settings) -> None:
    connector = MetaMuseConnector(
        settings=settings,
        client=client(lambda _request: httpx.Response(500)),
        api_key=KEY,
        enabled=True,
    )
    capability = {item.id: item for item in connector.spec.capabilities}["cutout"]

    assert capability.min_refs == capability.max_refs == 1
    assert capability.engines[0].id == SAM_ENGINE_ID
    assert capability.models[0].id == SAM_MODEL
    assert capability.cost_formula is not None
    assert capability.cost_formula.fixed_ticks_by_model[SAM_MODEL] == CUTOUT_FIXED_TICKS


def test_unavailable_tool_says_it_needs_the_muse_key(settings: Settings) -> None:
    connector = MetaMuseConnector(
        settings=settings,
        client=client(lambda _request: httpx.Response(500)),
        api_key=None,
        enabled=True,
    )
    tools = {
        item.id: item
        for item in ConnectorRegistry([connector], settings=settings).public_tools()
    }

    assert tools["cutout"].available is False
    assert tools["cutout"].reason == "Needs a Muse (Meta) key"


async def test_runner_saves_both_gallery_artifacts_and_records_the_fixed_cost(
    settings: Settings, tmp_path: Path
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=output_text(one_object_output()))

    connection = connect(settings)
    migrate(connection)
    jobs = JobsRepository(connection)
    artifacts = ArtifactsRepository(connection, artifacts_root=settings.artifacts_root)
    now = datetime.now(timezone.utc)
    source = JobRecord(
        job_id="source-job",
        tool_id="gallery",
        capability="t2i",
        connector_id="browser_import",
        connector_kind=ConnectorKind.BROWSER,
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
        privacy="private",
        offbox_consent_at=None,
    )
    jobs.create(source)
    incoming = tmp_path / ".incoming-source.png"
    incoming.write_bytes(picture_bytes())
    source_artifact = artifacts.create_owned_from_temp(
        job_id=source.job_id,
        temp_path=incoming,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
    )
    connector = MetaMuseConnector(
        settings=settings, client=client(handler), api_key=KEY, enabled=True
    )
    runner = JobRunner(
        settings=settings,
        registry=ConnectorRegistry([connector], settings=settings),
        jobs=jobs,
        artifacts=artifacts,
    )
    try:
        record = await runner.submit(
            JobSubmitRequest(
                tool_id="cutout",
                connector_id="meta_muse",
                capability="cutout",
                prompt="the person",
                engine_id=SAM_ENGINE_ID,
                inputs=[
                    JobInput(
                        role=JobInputRole.REFERENCE_IMAGE,
                        source=JobInputSource.JOB_ARTIFACT,
                        id=source.job_id,
                        artifact_id=source_artifact.artifact_id,
                    )
                ],
                offbox_consent=True,
            )
        )
        task = runner.task_for(record.job_id)
        assert task is not None
        await task

        finished = jobs.get(record.job_id)
        saved = artifacts.list_for_job(record.job_id)
        assert finished is not None and finished.state is JobState.COMPLETED
        assert finished.settled_cost_ticks == CUTOUT_FIXED_TICKS
        assert finished.result["cost_in_usd_ticks"] == CUTOUT_FIXED_TICKS
        assert [item.ordinal for item in saved] == [0, 1]
        assert [item.mime_type for item in saved] == ["image/png", "image/png"]
    finally:
        await runner.stop()
        connection.close()


def test_request_builder_does_not_mutate_picture_bytes() -> None:
    picture = picture_bytes(2, 3)
    body = _build_sam_request("the cup", picture)

    encoded = body["input"][0]["content"][1]["image_url"].split(",", 1)[1]
    assert base64.b64decode(encoded) == picture
