"""The Advisor on the cloud provider the operator picks.

Nothing here reaches the network: the name of every provider is resolved
by a fake that answers with a public address, and the cloud itself is a
mock transport. The connection is the real one - the name is resolved
again for every request, every address is looked at, and the connection
goes to the address that was checked.
"""

from __future__ import annotations

import logging
import struct
import zlib
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac import advisor
from studio_mac.models import AssetKind

SECRET = "s" + "k-studio-mac-secret-4c1f9a"

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}


@pytest.fixture(autouse=True)
def enabled_chat_services(client: TestClient) -> None:
    """Provider tests exercise configured services, not their switches."""

    client.patch("/api/settings/runtime", json={"services": {
        "minimax_image": {"enabled": True}, "xai_grok": {"enabled": True},
        "openai": {"enabled": True}, "venice": {"enabled": True},
        "meta_muse": {"enabled": True},
    }}, headers=HEAD)

#: A request the operator agreed to.
PROMPT = {
    "prompt": "a dog in a park",
    "mode": "picture",
    "offbox_consent": True,
}

#: The four cloud providers: the name, the key each one uses, the model
#: it starts with, the address it is asked at, and the field that carries
#: the most the model may answer.
CLOUD: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "minimax",
        "MINIMAX_API_KEY",
        "MiniMax-M3",
        "https://api.minimax.io/anthropic/v1/messages",
        "max_tokens",
    ),
    (
        "xai",
        "XAI_API_KEY",
        "grok-4.20-0309-non-reasoning",
        "https://api.x.ai/v1/chat/completions",
        "max_tokens",
    ),
    (
        "openai",
        "OPENAI_API_KEY",
        "gpt-5.4-mini",
        "https://api.openai.com/v1/chat/completions",
        "max_completion_tokens",
    ),
    (
        "venice",
        "VENICE_API_KEY",
        "venice-uncensored-1-2",
        "https://api.venice.ai/api/v1/chat/completions",
        "max_tokens",
    ),
    (
        "meta",
        "MODEL_API_KEY",
        "muse-ember-1.0",
        "https://api.meta.ai/v1/chat/completions",
        "max_completion_tokens",
    ),
)

#: The three that speak the OpenAI dialect.
OPENAI_DIALECT = tuple(row for row in CLOUD if row[0] != "minimax")

MODEL_CHIPS = {
    "minimax": [("MiniMax-M3", "M3"), ("MiniMax-M3.1-Flash", "M3.1 Flash")],
    "xai": [
        ("grok-4.20-0309-non-reasoning", "Grok 4.20 fast"),
        ("grok-4.7", "Grok 4.7"),
        ("grok-4.5", "Grok 4.5"),
    ],
    "openai": [
        ("gpt-5.4-mini", "GPT-5.4 mini"),
        ("gpt-5.4-nano", "GPT-5.4 nano"),
        ("gpt-5-mini", "GPT-5 mini"),
        ("gpt-5.5", "GPT-5.5"),
        ("gpt-5.4", "GPT-5.4"),
        ("gpt-6.2-sol", "GPT-6.2 Sol"),
        ("gpt-6.1-sol", "GPT-6.1 Sol"),
    ],
    "venice": [
        ("venice-uncensored-1-2", "Venice Uncensored"),
        ("qwen-3-8-flash", "Qwen 3.8 Flash"),
        ("gemini-3-8-flash", "Gemini 3.8 Flash"),
        ("grok-4-7", "Grok 4.7 (Venice)"),
    ],
}


@pytest.fixture(autouse=True)
def no_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """No key on this Mac, unless a test brings one."""

    for _name, key_env, _model, _endpoint, _field in CLOUD:
        monkeypatch.delenv(key_env, raising=False)
    # Every call goes through the safe http of this product: the name is
    # resolved again for every request, and every answer is looked at.
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


@pytest.fixture
def cloud(
    client: TestClient,
) -> Callable[[Callable[[httpx.Request], httpx.Response]], list[httpx.Request]]:
    """A Mac whose cloud answers without a network."""

    def install(
        handler: Callable[[httpx.Request], httpx.Response]
    ) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def wrapped(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        client.app.state.client = httpx.AsyncClient(
            transport=httpx.MockTransport(wrapped)
        )
        return seen

    return install


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The calls the Advisor made, and the address each one went to.

    The real pinned send does the work: the name is resolved, the
    address is checked and the connection is pinned. Only the call
    itself is written down here.
    """

    seen: list[dict[str, Any]] = []
    real = advisor.pinned_send

    async def wrapper(client, method, url, **kwargs):
        seen.append({
            "method": method,
            "url": url,
            "headers": dict(kwargs.get("headers") or {}),
            "json": kwargs.get("json_body"),
        })
        return await real(client, method, url, **kwargs)

    monkeypatch.setattr(advisor, "pinned_send", wrapper)
    return seen


def png_bytes(width: int = 8, height: int = 8) -> bytes:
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


def anthropic_answer(text: str) -> httpx.Response:
    """The cloud, answering in the Anthropic dialect."""

    return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})


def openai_answer(text: str) -> httpx.Response:
    """The cloud, answering in the OpenAI dialect."""

    return httpx.Response(
        200,
        json={"choices": [{"message": {"role": "assistant", "content": text}}]},
    )


def library_picture(client: TestClient, kind: str, name: str, content: bytes) -> str:
    """A library picture on this Mac, and its id."""

    record = client.app.state.assets.create_from_bytes(
        kind=AssetKind(kind),
        display_name=name,
        content=content,
        mime_type="image/png",
    )
    return record.asset_id


def choose(client: TestClient, provider_id: str) -> None:
    """The provider the operator picked in Settings."""

    saved = client.patch(
        "/api/preferences",
        json={"advisor": {"provider": provider_id}},
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text


# -- the three that speak the OpenAI dialect ---------------------------------


@pytest.mark.parametrize(
    "provider_id,key_env,model,endpoint,max_field", OPENAI_DIALECT
)
def test_advisor_openai_style_body_and_answer(
    client: TestClient,
    cloud,
    calls,
    monkeypatch: pytest.MonkeyPatch,
    provider_id: str,
    key_env: str,
    model: str,
    endpoint: str,
    max_field: str,
) -> None:
    """Grok, OpenAI and Venice are asked the way they ask.

    The instruction and the words are two messages, the key is a bearer
    token, and the answer is read out of the first choice. A picture
    goes with the words as a data URL of the small copy the Mac made.
    """

    monkeypatch.setenv(key_env, SECRET)
    cloud(
        lambda request: openai_answer(
            '{"suggestion": "a dog in a park", "notes": []}'
        )
    )
    choose(client, provider_id)
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 200, response.text
    assert response.json()["suggestion"] == "a dog in a park"
    assert response.json()["model"] == model

    call = calls[0]
    assert call["method"] == "POST"
    assert call["url"] == endpoint
    # The key of the provider goes out, and only the key of that one.
    assert call["headers"]["Authorization"] == "Bearer " + SECRET
    assert "x-api-key" not in call["headers"]
    body = call["json"]
    assert body["model"] == model
    assert body[max_field] == advisor.MAX_TOKENS
    if max_field == "max_tokens":
        assert "max_completion_tokens" not in body
    else:
        assert "max_tokens" not in body
    messages = body["messages"]
    assert [part["role"] for part in messages] == ["system", "user"]
    assert messages[0]["content"]
    assert messages[0]["content"] != messages[1]["content"]
    assert "a dog in a park" in messages[1]["content"]

    # A picture goes with the words, as a picture the dialect takes.
    asset_id = library_picture(client, "character", "Mara", png_bytes(160, 120))
    asked = {
        **PROMPT,
        "level": "pictures",
        "details": {
            "shape": {"width": 832, "height": 1216},
            "engine_id": "edit",
            "capability": "edit",
            "references": [{"n": 1, "role": "character", "asset_id": asset_id}],
        },
    }
    response = client.post("/api/advise", json=asked, headers=HEAD)
    assert response.status_code == 200, response.text
    content = calls[-1]["json"]["messages"][1]["content"]
    assert isinstance(content, list)
    pictures = [part for part in content if part.get("type") == "image_url"]
    assert len(pictures) == 1
    assert pictures[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")


# -- the one that has always spoken the Anthropic dialect --------------------


def test_advisor_minimax_still_anthropic_style(
    client: TestClient, cloud, calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MiniMax is asked the way it always was.

    The instruction goes apart, in ``system``, the words go in one
    message, and the key goes in the header MiniMax reads.
    """

    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    cloud(
        lambda request: anthropic_answer(
            '{"suggestion": "a dog in a park", "notes": []}'
        )
    )
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 200, response.text
    assert response.json()["suggestion"] == "a dog in a park"

    call = calls[0]
    assert call["url"] == "https://api.minimax.io/anthropic/v1/messages"
    assert call["headers"]["x-api-key"] == SECRET
    assert call["headers"]["anthropic-version"] == "2023-06-01"
    assert "Authorization" not in call["headers"]
    body = call["json"]
    assert body["model"] == "MiniMax-M3"
    assert body["max_tokens"] == advisor.MAX_TOKENS
    assert body["system"]
    assert [part["role"] for part in body["messages"]] == ["user"]
    assert "a dog in a park" in body["messages"][0]["content"]


# -- the list the screen draws ----------------------------------------------


def test_advisor_options_lists_four_providers_with_availability(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Mac names the providers, so that the screen names none.

    A provider is ready when its key is there, and every one of them
    carries the model it starts with.
    """

    body = client.get("/api/advisor/options").json()
    providers = {item["id"]: item for item in body["providers"]}
    assert set(providers) == {"minimax", "xai", "openai", "venice", "meta", "custom"}
    for name, _key_env, model, _endpoint, _field in CLOUD:
        assert providers[name]["available"] is False
        assert providers[name]["default_model"] == model
        # The chip of a provider without a key says why.
        assert providers[name]["note"] == "(no key)"
    # The custom service may always be picked: it is set up in Settings.
    assert providers["custom"]["available"] is True
    assert providers["custom"]["note"] == "(no address)"

    # A key makes that one provider ready, and only that one.
    for name, key_env, _model, _endpoint, _field in CLOUD:
        monkeypatch.setenv(key_env, SECRET)
        body = client.get("/api/advisor/options").json()
        ready = {item["id"]: item["available"] for item in body["providers"]}
        notes = {item["id"]: item["note"] for item in body["providers"]}
        assert ready[name] is True
        assert notes[name] == ""
        for other, _env, _model, _endpoint, _field in CLOUD:
            if other != name:
                assert ready[other] is False
                assert notes[other] == "(no key)"
        monkeypatch.delenv(key_env, raising=False)


def test_advisor_options_carry_model_chips(client: TestClient) -> None:
    """Every provider carries its small curated list in display order."""

    providers = {
        item["id"]: item for item in client.get("/api/advisor/options").json()["providers"]
    }
    for provider_id, expected in MODEL_CHIPS.items():
        assert [
            (item["id"], item["label"]) for item in providers[provider_id]["models"]
        ] == expected
        assert providers[provider_id]["default_model"] == expected[0][0]
    assert providers["custom"]["models"] == []


def test_a_switched_off_provider_is_unavailable_and_skipped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XAI_API_KEY", SECRET)
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"xai_grok": {"enabled": False}}}, headers=HEAD,
    )
    assert response.status_code == 200
    providers = {item["id"]: item for item in client.get("/api/advisor/options").json()["providers"]}
    assert providers["xai"]["available"] is False
    assert providers["xai"]["note"] == "(switched off)"
    assert "xai" not in client.get("/api/advisor/options").json()["agent"]["providers"]
    chosen, _model = advisor.effective_choice(
        "xai", "grok-4.20-0309-non-reasoning", enabled_services={
            "xai_grok": False, "openai": True,
        },
    )
    assert chosen.id == "openai"

    client.put("/api/preferences", json={"agent": {
        "provider": "xai", "model": "grok-4.20-0309-non-reasoning",
    }}, headers=HEAD)
    refused = client.post("/api/agent/turn", json={
        "provider": "xai", "model": "grok-4.20-0309-non-reasoning",
        "consent": True, "messages": [{"role": "user", "content": "Hello"}],
    })
    assert refused.status_code == 409
    assert refused.json()["message"] == "That service is switched off in Settings."


def test_settings_options_for_describe_carry_same_provider_model_lists(
    client: TestClient,
) -> None:
    """Describe reuses the exact options response used by Advisor."""

    options = client.get("/api/advisor/options").json()
    actual = {
        item["id"]: [(model["id"], model["label"]) for model in item["models"]]
        for item in options["providers"]
        if item["id"] in MODEL_CHIPS
    }
    assert actual == MODEL_CHIPS


# -- the preference ----------------------------------------------------------


def test_advisor_provider_preference_accepts_new_values_and_old_default(
    client: TestClient,
) -> None:
    """Every cloud provider may be chosen, and the old default still is.

    The model follows the provider: the model of one provider is not the
    model of another.
    """

    assert client.get("/api/preferences").json()["advisor"]["provider"] == "minimax"
    for name, _key_env, model, _endpoint, _field in CLOUD:
        saved = client.patch(
            "/api/preferences",
            json={"advisor": {"provider": name}},
            headers=HEAD,
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["advisor"]["provider"] == name
        assert saved.json()["advisor"]["model"] == model
        assert client.get("/api/preferences").json()["advisor"]["provider"] == name

    # A name that is not a provider is refused.
    refused = client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "anthropic"}},
        headers=HEAD,
    )
    assert refused.status_code in (400, 422)


def test_saved_model_not_in_list_falls_back(client: TestClient) -> None:
    """A removed saved id cannot strand Advisor or Describe."""

    saved = client.put(
        "/api/preferences",
        json={
            "advisor": {"provider": "xai", "model": "retired-vision-model"},
            "describe": {"provider": "venice", "model": "retired-vision-model"},
        },
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["advisor"]["model"] == MODEL_CHIPS["xai"][0][0]
    assert saved.json()["describe"]["model"] == MODEL_CHIPS["venice"][0][0]
    read = client.get("/api/preferences").json()
    assert read["advisor"]["model"] == MODEL_CHIPS["xai"][0][0]
    assert read["describe"]["model"] == MODEL_CHIPS["venice"][0][0]


def test_the_models_of_the_advisor_are_the_ones_the_operator_kept(
    client: TestClient,
) -> None:
    """A model the operator has hidden is not offered any more."""

    saved = client.patch(
        "/api/preferences",
        json={"service_models": {"minimax_image": ["MiniMax-M3"]}},
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text
    providers = {
        item["id"]: item
        for item in client.get("/api/advisor/options").json()["providers"]
    }
    assert [item["id"] for item in providers["minimax"]["models"]] == ["MiniMax-M3"]
    # The other providers keep every model they have.
    assert len(providers["xai"]["models"]) == len(MODEL_CHIPS["xai"])


def test_a_provider_with_no_model_left_is_not_offered(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider whose every model was hidden may not be used."""

    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    saved = client.patch(
        "/api/preferences",
        json={"service_models": {"minimax_image": []}},
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text
    providers = {
        item["id"]: item
        for item in client.get("/api/advisor/options").json()["providers"]
    }
    assert providers["minimax"]["models"] == []
    assert providers["minimax"]["available"] is False
    assert providers["minimax"]["note"] == "(no model chosen)"


def test_the_advisor_falls_back_to_a_model_that_is_still_shown(
    client: TestClient,
) -> None:
    """A saved model that was hidden is not used: another one takes its
    place."""

    saved = client.patch(
        "/api/preferences",
        json={
            "advisor": {"provider": "xai", "model": "grok-4.7"},
            "service_models": {"xai_grok": ["grok-4.20-0309-non-reasoning"]},
        },
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text
    options = client.get("/api/advisor/options").json()
    providers = {item["id"]: item for item in options["providers"]}
    assert [item["id"] for item in providers["xai"]["models"]] == [
        "grok-4.20-0309-non-reasoning"
    ]
    assert options["in_effect"]["advisor"]["model"] == "grok-4.20-0309-non-reasoning"


# -- the errors --------------------------------------------------------------


@pytest.mark.parametrize(
    "status,code,http_status",
    [
        (401, "connector_unauthorized", 502),
        (403, "connector_unauthorized", 502),
        (429, "connector_busy", 429),
        (400, "connector_bad_response", 502),
        (404, "connector_bad_response", 502),
    ],
)
def test_advisor_errors_map_without_provider_words(
    client: TestClient,
    cloud,
    monkeypatch: pytest.MonkeyPatch,
    caplog,
    status: int,
    code: str,
    http_status: int,
) -> None:
    """A refusal is answered with the code of the failure.

    The words of the provider are never shown and never logged: the
    operator sees the sentence the Mac owns, and nothing else.
    """

    monkeypatch.setenv("XAI_API_KEY", SECRET)
    cloud(
        lambda request: httpx.Response(
            status, json={"error": {"message": "the key of the provider is not good"}}
        )
    )
    choose(client, "xai")
    with caplog.at_level(logging.DEBUG):
        response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == http_status, response.text
    assert response.json()["code"] == code
    assert "the key of the provider is not good" not in response.text
    assert "the key of the provider is not good" not in caplog.text


# -- the key -----------------------------------------------------------------


def test_advisor_key_never_in_logs_or_errors(
    client: TestClient, cloud, calls, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    """The key goes out and nowhere else.

    It is never in the answer, never in the log and never in an error.
    The key of one provider is not the key of another either.
    """

    monkeypatch.setenv("XAI_API_KEY", SECRET)
    other_secret = "s" + "k-studio-mac-other-secret-77b2e4"
    monkeypatch.setenv("OPENAI_API_KEY", other_secret)
    cloud(
        lambda request: openai_answer(
            '{"suggestion": "a dog in a park", "notes": []}'
        )
    )
    choose(client, "xai")
    with caplog.at_level(logging.DEBUG):
        response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 200, response.text
    assert SECRET not in response.text
    assert SECRET not in caplog.text
    assert calls[0]["headers"]["Authorization"] == "Bearer " + SECRET
    assert other_secret not in str(calls[0])

    # When that key goes away, the next provider with a key takes over
    # without exposing either key or changing the saved choice.
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 200, response.text
    assert response.json()["model"] == "gpt-5.4-mini"
    assert calls[1]["headers"]["Authorization"] == (
        "Bearer " + other_secret
    )
    assert client.get("/api/preferences").json()["advisor"]["provider"] == "xai"
    assert SECRET not in response.text


def test_muse_may_drive_the_agent() -> None:
    from studio_mac import advisor
    assert "meta" in advisor.AGENT_PROVIDER_IDS
    assert "muse-wonder-1.0" in [m.id for m in advisor.PROVIDERS["meta"].models]
