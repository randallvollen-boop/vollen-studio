"""The custom chat service: any service that speaks the OpenAI chat format.

Nothing here reaches the network: the name of the service is resolved by
a fake that answers with an address at home, and the service itself is a
mock transport. The connection is the real one - the name is resolved
again for every request, every address is looked at, and the connection
goes to the address that was checked.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac import custom_chat

SECRET = "s" + "k-studio-mac-secret-4c1f9a"

#: A service at home: another computer in the house.
HOME = "http://10.0.1.50:11434/v1"

#: A service in the cloud.
CLOUD = "https://example.com/v1"

#: A request the operator agreed to.
PROMPT = {
    "prompt": "a dog in a park",
    "mode": "picture",
    "offbox_consent": True,
}

#: The models of a service, in the shape of the OpenAI chat format.
OPENAI_LIST = {"data": [{"id": "llava-1.6"}, {"id": "qwen-vl"}]}

#: The models of a service, in the shape Ollama uses.
OLLAMA_LIST = {"models": [{"name": "llava:7b"}, {"name": "qwen2.5vl:7b"}]}

#: The answer of a chat, in the shape of the OpenAI chat format.
CHAT_ANSWER = {
    "choices": [
        {
            "message": {
                "role": "assistant",
                "content": '{"suggestion": "a dog in a park", "notes": []}',
            }
        }
    ]
}


@pytest.fixture(autouse=True)
def no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """No key on this Mac, unless a test brings one."""

    monkeypatch.delenv("CUSTOM_CHAT_API_KEY", raising=False)
    for name in ("MINIMAX_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "VENICE_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def home_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """The name of the service resolves to an address at home.

    Every call goes through the safe http of this product: the name is
    resolved again for every request, and every answer is looked at.
    """

    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("10.0.1.50", 0))
        ],
    )


@pytest.fixture
def service(
    client: TestClient,
) -> Callable[[Callable[[httpx.Request], httpx.Response]], list[httpx.Request]]:
    """The custom service, answering without a network."""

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


def answering(request: httpx.Request) -> httpx.Response:
    """The service, answering with the models it published."""

    if request.url.path.endswith("/models"):
        return httpx.Response(200, json=OPENAI_LIST)
    return httpx.Response(200, json=CHAT_ANSWER)


def load_models(client: TestClient, base_url: str = HOME) -> dict[str, Any]:
    """The models of the custom service, read from the service itself."""

    answer = client.post(
        "/api/advisor/custom/models", json={"base_url": base_url}
    )
    assert answer.status_code == 200, answer.text
    return answer.json()


# -- the list of models --------------------------------------------------------


def test_the_models_are_read_in_the_shape_of_the_openai_format(
    client: TestClient, service
) -> None:
    """A service that answers in the OpenAI shape is read."""

    service(lambda request: httpx.Response(200, json=OPENAI_LIST))
    body = load_models(client)
    assert [item["id"] for item in body["models"]] == ["llava-1.6", "qwen-vl"]
    assert body["base_url"] == HOME


def test_the_models_are_read_in_the_shape_ollama_uses(
    client: TestClient, service
) -> None:
    """A service that answers in the shape Ollama uses is read too."""

    service(lambda request: httpx.Response(200, json=OLLAMA_LIST))
    body = load_models(client)
    assert [item["id"] for item in body["models"]] == ["llava:7b", "qwen2.5vl:7b"]


def test_an_answer_that_is_no_list_holds_no_models(
    client: TestClient, service
) -> None:
    """A service that answers with something else gives no models."""

    service(lambda request: httpx.Response(200, json={"object": "list"}))
    body = load_models(client)
    assert body["models"] == []


def test_the_names_of_the_models_are_read_without_a_network() -> None:
    """The two shapes are read the same way, wherever they come from."""

    assert custom_chat.parse_models(OPENAI_LIST) == ["llava-1.6", "qwen-vl"]
    assert custom_chat.parse_models(OLLAMA_LIST) == ["llava:7b", "qwen2.5vl:7b"]
    # A name that is not a name is left out: it would not be a model
    # anyone may pick.
    assert custom_chat.parse_models({"data": [{"id": "a model"}]}) == []
    assert custom_chat.parse_models({"data": "no list"}) == []
    assert custom_chat.parse_models(None) == []


# -- the address ---------------------------------------------------------------


def test_an_address_at_home_may_be_plain_http() -> None:
    """A machine at home is asked in the clear: the house is the wall."""

    assert custom_chat.clean_base_url("http://10.0.1.50:11434/v1") == HOME
    assert custom_chat.clean_base_url("http://localhost:11434/v1") == (
        "http://localhost:11434/v1"
    )
    assert custom_chat.clean_base_url("http://box.local:1234/v1") == (
        "http://box.local:1234/v1"
    )


def test_an_address_in_the_cloud_may_not_be_plain_http() -> None:
    """The words of a prompt may not travel in the clear."""

    with pytest.raises(ValueError):
        custom_chat.clean_base_url("http://example.com/v1")
    assert custom_chat.clean_base_url("https://example.com/v1") == CLOUD


@pytest.mark.parametrize(
    "address",
    [
        "https://example.com",
        "https://169.254.169.254",
        "https://[fe80::1]",
    ],
)
def test_https_is_accepted_for_any_well_formed_address(address: str) -> None:
    """The scheme check does not limit https to a home address."""

    assert custom_chat.clean_base_url(address).endswith("/v1")


@pytest.mark.parametrize(
    "address",
    [
        "http://example.com",
        "http://8.8.8.8",
        "http://169.254.169.254",
        "http://[fe80::1]",
    ],
)
def test_plain_http_is_refused_away_from_home(address: str) -> None:
    """Public and non-home local addresses may not carry clear text."""

    with pytest.raises(ValueError, match="only for an address at home"):
        custom_chat.clean_base_url(address)


def test_an_address_without_a_scheme_gets_one() -> None:
    """The operator may type the address as it is used."""

    assert custom_chat.clean_base_url("10.0.1.50:11434") == HOME
    assert custom_chat.clean_base_url("example.com/v1") == CLOUD


def test_an_address_without_a_path_gets_the_openai_path() -> None:
    """The path of the OpenAI chat format is added when it is missing."""

    assert custom_chat.clean_base_url("http://10.0.1.50:11434") == HOME
    assert custom_chat.clean_base_url("https://example.com") == CLOUD


@pytest.mark.parametrize(
    "host,home",
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("10.1.2.3", True),
        ("172.16.5.4", True),
        ("10.0.1.50", True),
        ("100.64.0.7", True),
        ("box.local", True),
        ("mac.<tailnet>.ts.net", True),
        ("example.com", False),
        ("8.8.8.8", False),
        ("169.254.169.254", False),
    ],
)
def test_what_counts_as_home(host: str, home: bool) -> None:
    """At home means: the loopback, the house, the .local names and the
    tailnet."""

    assert custom_chat.is_home_host(host) is home


@pytest.mark.anyio
async def test_only_an_address_at_home_may_be_private(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A private address is only reached when the operator said so.

    The switch says that a private target is allowed, not that any
    target is: a service in the cloud is asked at its public address.
    """

    seen: list[dict[str, Any]] = []

    async def fake(client, method, url, **kwargs):
        seen.append({"method": method, "url": url, **kwargs})
        return httpx.Response(200, json=OPENAI_LIST)

    monkeypatch.setattr("studio_mac.custom_chat.pinned_send", fake)
    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200))
    )

    await custom_chat.fetch_models(http_client, HOME)
    assert seen[-1]["allow_private"] is True
    assert seen[-1]["url"] == "http://10.0.1.50:11434/v1/models"

    await custom_chat.fetch_models(http_client, CLOUD)
    assert seen[-1]["allow_private"] is False
    assert seen[-1]["url"] == "https://example.com/v1/models"


# -- the key -------------------------------------------------------------------


def test_the_key_never_comes_back(
    client: TestClient, service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The key goes out and nowhere else.

    It is not in the answer of the options, not in the answer of the
    model list, and not in the answer of the Advisor.
    """

    monkeypatch.setenv("CUSTOM_CHAT_API_KEY", SECRET)
    seen = service(answering)

    options = client.get("/api/advisor/options")
    assert options.status_code == 200
    assert SECRET not in options.text
    providers = {
        item["id"]: item for item in options.json()["providers"]
    }
    assert providers["custom"]["key_present"] is True

    body = load_models(client)
    assert SECRET not in json.dumps(body)

    client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "custom", "model": "llava-1.6"}},
    )
    answer = client.post("/api/advise", json=PROMPT)
    assert answer.status_code == 200, answer.text
    assert SECRET not in answer.text
    # The key goes out as a bearer token, and only as that.
    assert seen[-1].headers["Authorization"] == "Bearer " + SECRET


def test_the_custom_key_route_returns_status_only(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Saving the custom key exposes presence, never the value."""

    calls: list[dict[str, Any]] = []

    async def fake_security(*arguments, stdin=None):
        calls.append({"arguments": arguments, "stdin": stdin})
        return 0

    monkeypatch.setattr("studio_mac.api.service_keys._security", fake_security)
    with caplog.at_level(logging.DEBUG):
        answer = client.put(
            "/api/settings/services/custom_chat/key",
            json={"key": SECRET},
        )
    assert answer.status_code == 200, answer.text
    assert answer.json()["present"] is True
    assert SECRET not in answer.text
    assert SECRET not in caplog.text
    assert all(SECRET not in str(part) for part in calls[-1]["arguments"])
    assert calls[-1]["arguments"] == ("-i",)
    assert ('-w "' + SECRET + '"').encode() in calls[-1]["stdin"]
    for route in (
        "/api/preferences",
        "/api/advisor/options",
        "/api/bootstrap",
    ):
        assert SECRET not in client.get(route).text


def test_a_model_list_cannot_echo_the_key(
    client: TestClient, service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A service cannot turn the bearer token into a model chip or API result."""

    monkeypatch.setenv("CUSTOM_CHAT_API_KEY", SECRET)
    seen = service(
        lambda request: httpx.Response(
            200,
            json={"data": [{"id": SECRET}, {"id": "safe-model"}]},
        )
    )
    answer = client.post("/api/advisor/custom/models", json={"base_url": HOME})
    assert answer.status_code == 200, answer.text
    assert answer.json()["models"] == [{"id": "safe-model", "label": "safe-model"}]
    assert SECRET not in answer.text
    assert seen[-1].headers["Authorization"] == "Bearer " + SECRET


def test_the_custom_key_cannot_travel_in_the_chat_body(
    client: TestClient,
    service,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The saved key has one outbound location: the Authorization header."""

    monkeypatch.setenv("CUSTOM_CHAT_API_KEY", SECRET)
    seen = service(answering)
    load_models(client)
    client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "custom", "model": "llava-1.6"}},
    )
    count = len(seen)
    with caplog.at_level(logging.DEBUG):
        answer = client.post(
            "/api/advise",
            json={**PROMPT, "prompt": SECRET},
        )
    assert answer.status_code == 422
    assert answer.json()["message"] == (
        "The custom key may only travel in the Authorization header."
    )
    assert SECRET not in answer.text
    assert SECRET not in caplog.text
    assert len(seen) == count


def test_a_chat_answer_cannot_echo_the_key(
    client: TestClient,
    service,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Provider words containing the key never become an API or MCP result."""

    monkeypatch.setenv("CUSTOM_CHAT_API_KEY", SECRET)

    def echo(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=OPENAI_LIST)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"role": "assistant", "content": SECRET}}
                ]
            },
        )

    seen = service(echo)
    load_models(client)
    client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "custom", "model": "llava-1.6"}},
    )
    with caplog.at_level(logging.DEBUG):
        answer = client.post("/api/advise", json=PROMPT)
    assert answer.status_code == 502
    assert answer.json()["message"] == "That service sent back something unexpected."
    assert SECRET not in answer.text
    assert SECRET not in caplog.text
    assert SECRET not in seen[-1].content.decode("utf-8")
    assert seen[-1].headers["Authorization"] == "Bearer " + SECRET


def test_a_bad_server_fails_with_plain_words_and_clears_old_models(
    client: TestClient, service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed new address keeps no models from the previous address."""

    monkeypatch.setenv("CUSTOM_CHAT_API_KEY", SECRET)
    service(lambda request: httpx.Response(200, json=OPENAI_LIST))
    load_models(client)
    service(
        lambda request: httpx.Response(
            500,
            json={"provider_error": "Authorization: Bearer " + SECRET},
        )
    )
    other = "http://10.0.1.51:11434/v1"
    answer = client.post("/api/advisor/custom/models", json={"base_url": other})
    assert answer.status_code == 502
    assert answer.json()["message"] == "That service sent back something unexpected."
    assert SECRET not in answer.text
    saved = client.get("/api/preferences").json()["custom_chat"]
    assert saved == {"base_url": other, "models_cached": []}


def test_a_slow_server_has_a_ten_second_limit_and_plain_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Model discovery has a short bound and exposes no transport detail."""

    seen: list[dict[str, Any]] = []

    async def too_slow(client, method, url, **kwargs):
        seen.append({"method": method, "url": url, **kwargs})
        request = httpx.Request(method, url)
        raise httpx.ReadTimeout("Authorization: Bearer " + SECRET, request=request)

    monkeypatch.setattr("studio_mac.custom_chat.pinned_send", too_slow)
    answer = client.post("/api/advisor/custom/models", json={"base_url": HOME})
    assert answer.status_code == 504
    assert answer.json()["message"] == "That service took too long."
    assert SECRET not in answer.text
    assert seen[-1]["timeout_s"] == 10.0


def test_changing_the_saved_address_clears_its_models(
    client: TestClient, service
) -> None:
    """A cached model list belongs to the address that published it."""

    service(lambda request: httpx.Response(200, json=OPENAI_LIST))
    load_models(client)
    answer = client.patch(
        "/api/preferences",
        json={"custom_chat": {"base_url": CLOUD}},
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["custom_chat"] == {
        "base_url": CLOUD,
        "models_cached": [],
    }


# -- the call ------------------------------------------------------------------


def test_the_advisor_asks_the_service_at_its_own_address(
    client: TestClient, service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The words go to the address the operator gave, with the model the
    operator picked."""

    monkeypatch.setenv("CUSTOM_CHAT_API_KEY", SECRET)
    seen = service(answering)
    load_models(client)

    saved = client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "custom", "model": "llava-1.6"}},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["advisor"]["provider"] == "custom"
    assert saved.json()["advisor"]["model"] == "llava-1.6"

    answer = client.post("/api/advise", json=PROMPT)
    assert answer.status_code == 200, answer.text
    assert answer.json()["suggestion"] == "a dog in a park"

    call = seen[-1]
    assert str(call.url) == "http://10.0.1.50:11434/v1/chat/completions"
    body = json.loads(call.content)
    assert body["model"] == "llava-1.6"
    assert body["max_tokens"]
    # The words of the operator go with it.
    assert "a dog in a park" in json.dumps(body)


def test_a_service_without_a_key_is_asked_without_one(
    client: TestClient, service
) -> None:
    """A program on this Mac may ask for no key at all."""

    seen = service(answering)
    load_models(client)
    client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "custom", "model": "llava-1.6"}},
    )
    answer = client.post("/api/advise", json=PROMPT)
    assert answer.status_code == 200, answer.text
    assert "Authorization" not in seen[-1].headers


def test_a_service_without_an_address_is_not_used(
    client: TestClient, service
) -> None:
    """The custom service needs an address before it may be asked."""

    service(answering)
    saved = client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "custom", "model": "llava-1.6"}},
    )
    assert saved.status_code == 200, saved.text
    providers = {
        item["id"]: item
        for item in client.get("/api/advisor/options").json()["providers"]
    }
    assert providers["custom"]["note"] == "(no address)"
    assert providers["custom"]["available"] is True
    assert providers["custom"]["models"] == []

    answer = client.post("/api/advise", json=PROMPT)
    assert answer.status_code == 503
    assert answer.json()["code"] == "advisor_not_configured"


def test_the_service_is_offered_in_the_place_of_the_local_model(
    client: TestClient
) -> None:
    """The custom service takes the place of the model that was not
    installed: it is the way to point at a model on this Mac."""

    providers = {
        item["id"]: item
        for item in client.get("/api/advisor/options").json()["providers"]
    }
    assert "local" not in providers
    assert providers["custom"]["label"] == "Custom"
    # It may always be picked: the operator sets it up in Settings.
    assert providers["custom"]["available"] is True
    assert providers["custom"]["key_present"] is False
