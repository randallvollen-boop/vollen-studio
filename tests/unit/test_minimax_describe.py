"""The cloud description service.

The key comes from one environment variable, the picture goes out in the
Anthropic dialect, and nothing that leaves this connector carries the key,
the question or the file name.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from PIL import Image

from studio_mac.config import Settings
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.connectors.minimax_describe import MiniMaxDescribeConnector
from studio_mac.describe import (
    DESCRIBE_PROMPT,
    describe_with,
    plan_request,
)
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    DescribePreferences,
    DescribeRequest,
    JobState,
    JobSubmitRequest,
    Preferences,
)

SECRET = "s" + "k-studio-mac-secret-4c1f9a"


def png_bytes(width: int = 8, height: int = 8) -> bytes:
    """A small valid picture."""

    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (20, 40, 60)).save(buffer, format="PNG")
    return buffer.getvalue()


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings.from_env({"STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac")})


@pytest.fixture(autouse=True)
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every call goes through the safe http of this product.

    The name is resolved again for every request and every answer is
    looked at: the address here is a public one.
    """

    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


def describe_request() -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="describe",
        connector_id="minimax_describe",
        capability="describe",
        prompt="Describe this image faithfully for reuse as an image prompt.",
        engine_id="describe",
        references=[{"job_id": "source-job"}],
        offbox_consent=True,
    )


def context(artifact_dir: Path) -> SubmitContext:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "ref-1.png").write_bytes(png_bytes())
    return SubmitContext(
        job_id="job-1", request=describe_request(), artifact_dir=artifact_dir
    )


def answer(text: str) -> httpx.Response:
    return httpx.Response(
        200, json={"content": [{"type": "text", "text": text}]}
    )


def openai_answer(text: str) -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"role": "assistant", "content": text}}]}
    )


def describe_preferences(provider: str, model: str) -> Preferences:
    return Preferences(describe=DescribePreferences(provider=provider, model=model))


async def test_the_key_comes_from_one_environment_variable(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    connector = MiniMaxDescribeConnector(
        settings=settings, client=make_client(lambda request: answer("a cat")), api_key=None
    )
    assert connector.spec.key_present is True
    assert connector.spec.configured is True
    assert connector.spec.health.value == "active"


async def test_a_mac_without_a_key_is_not_set_up(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    connector = MiniMaxDescribeConnector(
        settings=settings, client=make_client(lambda request: answer("a cat")), api_key=None
    )
    assert connector.spec.key_present is False
    assert connector.spec.configured is False
    assert connector.spec.enabled is False
    assert connector.spec.health.value == "not_set_up"


async def test_a_call_without_a_key_is_refused(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    connector = MiniMaxDescribeConnector(
        settings=settings, client=make_client(lambda request: answer("a cat")), api_key=None
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context(tmp_path / "job-1"))
    assert caught.value.code == "connector_not_configured"


async def test_describe_cloud_request_is_pinned_and_uses_the_anthropic_dialect(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answer("A red bicycle in window light.")

    connector = MiniMaxDescribeConnector(
        settings=settings, client=make_client(handler), api_key=None
    )
    await connector.submit(context(tmp_path / "job-1"))

    assert len(sent) == 1
    request = sent[0]
    assert request.url.host == "93.184.216.34"
    assert request.headers["host"] == "api.minimax.io"
    assert request.url.path == "/anthropic/v1/messages"
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert request.headers["x-api-key"] == SECRET
    body = json.loads(request.content)
    assert body["model"] == "MiniMax-M3"
    content = body["messages"][0]["content"]
    assert content[0]["type"] == "image"
    assert content[0]["source"]["type"] == "base64"
    assert content[0]["source"]["media_type"] == "image/jpeg"
    assert content[0]["source"]["data"]
    assert content[1] == {
        "type": "text",
        "text": "Describe this image faithfully for reuse as an image prompt.",
    }


@pytest.mark.parametrize(
    "provider_id,key_env,model,host,path,max_field",
    [
        (
            "xai",
            "XAI_API_KEY",
            "grok-4.7",
            "api.x.ai",
            "/v1/chat/completions",
            "max_tokens",
        ),
        (
            "openai",
            "OPENAI_API_KEY",
            "gpt-5.4-nano",
            "api.openai.com",
            "/v1/chat/completions",
            "max_completion_tokens",
        ),
        (
            "venice",
            "VENICE_API_KEY",
            "qwen-3-8-flash",
            "api.venice.ai",
            "/api/v1/chat/completions",
            "max_tokens",
        ),
    ],
)
async def test_describe_uses_the_chosen_provider(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    provider_id: str,
    key_env: str,
    model: str,
    host: str,
    path: str,
    max_field: str,
) -> None:
    """Describe rides the shared OpenAI-style call with a data URL picture."""

    monkeypatch.setenv(key_env, SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return openai_answer("A red bicycle in window light.")

    preferences = describe_preferences(provider_id, model)
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(handler),
        preferences_provider=lambda: preferences,
    )
    await connector.submit(context(tmp_path / provider_id))

    assert len(sent) == 1
    request = sent[0]
    assert request.headers["host"] == host
    assert request.url.path == path
    assert request.headers["authorization"] == "Bearer " + SECRET
    assert "x-api-key" not in request.headers
    body = json.loads(request.content)
    assert body["model"] == model
    assert body[max_field] == connector.MAX_TOKENS
    assert [message["role"] for message in body["messages"]] == ["user"]
    content = body["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": DESCRIBE_PROMPT}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


async def test_describe_refuses_when_the_chosen_provider_has_no_key(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("MINIMAX_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "VENICE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    preferences = describe_preferences("xai", "grok-4.7")
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(lambda request: openai_answer("must not run")),
        preferences_provider=lambda: preferences,
    )

    assert connector.spec.configured is False
    assert connector.spec.cost_hint == "Grok usage may be billed"
    assert connector.spec.label == "Describe with Grok (xAI) · Grok 4.20 fast"
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context(tmp_path / "missing-xai-key"))
    assert caught.value.code == "connector_not_configured"
    assert SECRET not in caught.value.message


async def test_describe_falls_back_to_the_first_provider_with_a_key(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("MINIMAX_API_KEY", "XAI_API_KEY", "VENICE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return openai_answer("A red bicycle in window light.")

    preferences = describe_preferences("xai", "grok-4.7")
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(handler),
        preferences_provider=lambda: preferences,
    )

    assert connector.spec.configured is True
    assert connector.spec.cost_hint == "OpenAI usage may be billed"
    await connector.submit(context(tmp_path / "fallback"))
    assert len(sent) == 1
    assert sent[0].headers["host"] == "api.openai.com"
    assert json.loads(sent[0].content)["model"] == "gpt-5.4-mini"
    assert preferences.describe.provider == "xai"
    assert preferences.describe.model == "grok-4.7"


async def test_describe_refuses_when_every_model_was_hidden(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A provider whose every model was hidden may not be used."""

    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answer("A red bicycle in window light.")

    preferences = Preferences(
        describe=DescribePreferences(provider="minimax", model="MiniMax-M3"),
        service_models={"minimax_image": []},
    )
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(handler),
        preferences_provider=lambda: preferences,
    )

    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context(tmp_path / "hidden"))

    assert caught.value.code == "connector_not_configured"
    assert sent == []


async def test_describe_uses_a_model_that_is_still_shown(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A model that was hidden is not used: the one that is left is."""

    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answer("A red bicycle in window light.")

    preferences = Preferences(
        describe=DescribePreferences(provider="minimax", model="MiniMax-M3"),
        service_models={"minimax_image": ["MiniMax-M3"]},
    )
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(handler),
        preferences_provider=lambda: preferences,
    )
    await connector.submit(context(tmp_path / "kept"))

    assert len(sent) == 1
    assert json.loads(sent[0].content)["model"] == "MiniMax-M3"


async def test_the_answer_becomes_the_description(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(lambda request: answer("A red bicycle in window light.")),
        api_key=None,
    )
    submitted = await connector.submit(context(tmp_path / "job-1"))
    polled = await connector.poll(submitted.external_id)
    assert polled.state.value == "completed"
    assert polled.result is not None
    assert polled.result["description"] == "A red bicycle in window light."

    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), tmp_path / "job-1"
    )
    assert fetched.files == ()
    assert fetched.mime_types == ()


async def test_a_refused_call_says_nothing_about_the_key_or_the_picture(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="the key " + SECRET + " was refused")

    connector = MiniMaxDescribeConnector(
        settings=settings, client=make_client(handler), api_key=None
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context(tmp_path / "job-1"))
    assert caught.value.code == "connector_bad_response"
    assert SECRET not in caught.value.message
    assert "ref-1" not in caught.value.message
    assert "Describe this image" not in caught.value.message


async def test_an_answer_without_words_is_a_bad_response(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(lambda request: httpx.Response(200, json={"content": []})),
        api_key=None,
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context(tmp_path / "job-1"))
    assert caught.value.code == "connector_bad_response"


async def test_a_service_that_cannot_be_reached_is_unavailable(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no answer", request=request)

    connector = MiniMaxDescribeConnector(
        settings=settings, client=make_client(handler), api_key=None
    )
    with pytest.raises(StudioMacError) as caught:
        await connector.submit(context(tmp_path / "job-1"))
    assert caught.value.code == "connector_unavailable"


# -- the shared describe service ---------------------------------------------


def test_the_plan_is_the_question_and_the_picture(tmp_path: Path) -> None:
    artifact = tmp_path / "job-1"
    artifact.mkdir(parents=True, exist_ok=True)
    (artifact / "ref-1.png").write_bytes(png_bytes())

    payload = DescribeRequest(
        artifact_job_id="job-1", profile="caption", offbox_consent=True
    )
    plan = plan_request(payload, artifact)
    assert plan.prompt == DESCRIBE_PROMPT
    assert plan.media_type == "image/jpeg"
    assert plan.image_bytes[:2] == b"\xff\xd8"


def test_a_picture_that_is_not_staged_is_not_there(tmp_path: Path) -> None:
    payload = DescribeRequest(
        artifact_job_id="job-1", profile="caption", offbox_consent=True
    )
    with pytest.raises(StudioMacError) as caught:
        plan_request(payload, tmp_path / "nothing-here")
    assert caught.value.code == "artifact_not_found"


class _AnsweringConnector:
    """A connector that answers with words, without a network."""

    def __init__(self) -> None:
        self.steps: list[str] = []

    @property
    def spec(self) -> Any:
        return None

    async def submit(self, context: SubmitContext) -> SubmitResult:
        self.steps.append("submit")
        return SubmitResult(external_id="external-1")

    async def poll(self, external_id: str) -> PollResult:
        self.steps.append("poll")
        return PollResult(
            state=JobState.COMPLETED, result={"description": "A red bicycle."}
        )

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        self.steps.append("fetch")
        return FetchResult(files=(), mime_types=(), result=dict(result or {}))

    async def cancel(self, external_id: str) -> None:
        self.steps.append("cancel")


async def test_the_service_drives_a_connector_to_its_words(tmp_path: Path) -> None:
    connector = _AnsweringConnector()
    text = await describe_with(connector, describe_request(), tmp_path)
    assert text == "A red bicycle."
    assert connector.steps == ["submit", "poll", "fetch"]


def test_the_picture_is_found_under_the_runner_staged_name(tmp_path) -> None:
    """The runner stages inputs as <role>-001: Describe must find them."""

    from studio_mac.describe import staged_picture

    (tmp_path / "reference_image-002.png").write_bytes(b"second")
    (tmp_path / "reference_image-001.png").write_bytes(b"first")
    assert staged_picture(tmp_path).name == "reference_image-001.png"


async def test_the_label_names_the_engine_like_the_gear_notice(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The confirm reads "Describe with ..." in the gear notice's words."""

    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    monkeypatch.setenv("XAI_API_KEY", SECRET)
    preferences = describe_preferences("minimax", "MiniMax-M3")
    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=make_client(lambda request: answer("a cat")),
        preferences_provider=lambda: preferences,
    )
    # One model: the provider alone.
    assert connector.spec.label == "Describe with MiniMax M3 (cloud) · M3"
    assert connector.spec.cost_hint == "MiniMax M3 usage may be billed"

    # A swap: the same connector now names the new engine and its model.
    preferences = describe_preferences("xai", "grok-4.7")
    assert connector.spec.label == "Describe with Grok (xAI) · Grok 4.7"
    assert connector.spec.cost_hint == "Grok usage may be billed"
