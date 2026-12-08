"""The Agent drafts a custom provider: the studio checks the draft.

The Agent may write a definition of a provider and nothing more: it never
saves it, never tests it, never switches it on, and it never holds a key.
The server holds the draft to the schema of a provider before the browser
ever sees it, and an invalid draft is refused in plain words.
"""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.api.agent import DRAFT_REFUSED, SYSTEM_PROMPT, draft_provider_document
from studio_mac.editions import Edition

pytestmark = pytest.mark.usefixtures("chat_services_on")

GROK = "grok-4.20-0309-non-reasoning"


@pytest.fixture(autouse=True)
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [(None, None, None, None, ("93.184.216.34", 0))],
    )


@pytest.fixture
def drafter(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """A model that answers with one draft of a provider.

    The first item of the pair is the bodies the model received, the
    second is the draft it answers with.
    """

    monkeypatch.setenv("XAI_API_KEY", "xai-test-key")
    sent: list[dict] = []
    draft: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "A provider draft is ready for review.",
            "tool_calls": [{"id": "d1", "type": "function",
                            "function": {"name": "draft_provider",
                                         "arguments": json.dumps(draft)}}],
        }}]})

    client.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return sent, draft


def turn(client: TestClient, **extra):
    body = {"provider": "xai", "model": GROK, "consent": True,
            "messages": [{"role": "user", "content": "add a provider for my own studio"}]}
    body.update(extra)
    return client.post("/api/agent/turn", json=body)


def a_draft(provider_id: str = "my_provider", **extra) -> dict:
    """A definition of a provider that is right in every way."""

    definition = {
        "schema_version": 1,
        "id": provider_id,
        "display_name": "My Provider",
        "base_url": "https://api.example.com/v1",
        "auth_header": "Authorization",
        "auth_prefix": "Bearer ",
        "operations": [{
            "operation": "t2i",
            "media_type": "image",
            "submission_mode": "sync",
            "models": [{"id": "swift", "engine_id": "swift"}],
            "inputs": [],
            "submit_method": "POST",
            "submit_path": "/images",
            "request_template": {"model": "{model}", "prompt": "{prompt}"},
            "inline_base64_selector": "image.b64",
            "download_policy": {"allowed_hosts": ["cdn.example.com"],
                                "max_bytes": 10485760, "media_types": ["image/*"]},
        }],
    }
    definition.update(extra)
    return definition


def test_a_valid_draft_becomes_a_proposal(client: TestClient, drafter) -> None:
    """A draft that is right is a proposal: the operator reviews it."""

    _sent, draft = drafter
    draft["definition"] = a_draft()
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    calls = answer.json()["tool_calls"]
    assert [call["name"] for call in calls] == ["draft_provider"]
    assert calls[0]["error"] == ""
    definition = calls[0]["arguments"]["definition"]
    assert definition["id"] == "my_provider"
    assert definition["base_url"] == "https://api.example.com/v1"
    assert definition["operations"][0]["download_policy"]["allowed_hosts"] == ["cdn.example.com"]


def test_a_draft_never_switches_a_provider_on(client: TestClient, drafter) -> None:
    """The draft starts switched off, whatever it says about itself."""

    _sent, draft = drafter
    draft["definition"] = a_draft(enabled=True)
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    definition = answer.json()["tool_calls"][0]["arguments"]["definition"]
    assert definition["enabled"] is False


def test_an_invalid_draft_is_refused_in_plain_words(client: TestClient, drafter) -> None:
    """A draft that is not right is said so, and no proposal of it is shown."""

    _sent, draft = drafter
    draft["definition"] = a_draft(base_url="http://api.example.com/v1")
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    call = body["tool_calls"][0]
    assert call["error"].startswith(DRAFT_REFUSED)
    assert "http" in call["error"]
    assert body["text"].endswith(call["error"])
    assert call["arguments"] == {}, "no draft reaches the browser"


def test_a_draft_with_a_key_is_refused(client: TestClient, drafter) -> None:
    """A draft that holds something like a key never reaches the browser."""

    _sent, draft = drafter
    draft["definition"] = a_draft(
        display_name="xai-ABCDEFGHIJKLMNOPQRSTUVWX",
    )
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    call = body["tool_calls"][0]
    assert "key" in call["error"]
    assert call["arguments"] == {}
    assert "xai-ABCDEFGHIJKLMNOPQRSTUVWX" not in json.dumps(body)


def test_a_draft_that_is_too_big_is_refused(client: TestClient, drafter) -> None:
    """A draft that is not a provider is not shown to the operator."""

    _sent, draft = drafter
    draft["definition"] = {"id": "my_provider", "base_url": "https://a.example.com",
                           "filler": "x" * 40000}
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    call = answer.json()["tool_calls"][0]
    assert "too big" in call["error"]
    assert call["arguments"] == {}


def test_a_name_that_is_taken_is_refused(client: TestClient, drafter) -> None:
    """A draft may not take the name of a service of this studio."""

    _sent, draft = drafter
    draft["definition"] = a_draft(provider_id="xai_grok")
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    call = answer.json()["tool_calls"][0]
    assert "service of this studio" in call["error"]
    assert call["arguments"] == {}


def test_a_name_that_is_already_here_is_refused(client: TestClient, drafter) -> None:
    """A draft may not take the name of a provider of this Mac."""

    _sent, draft = drafter
    saved = client.post("/api/settings/providers", json=a_draft(provider_id="mine"))
    assert saved.status_code in (200, 201), saved.text
    draft["definition"] = a_draft(provider_id="mine")
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    call = answer.json()["tool_calls"][0]
    assert "already on this Mac" in call["error"]
    assert call["arguments"] == {}


def test_a_mac_of_an_edition_has_no_custom_providers(tmp_path) -> None:
    """An edition has no custom providers: there is nowhere to put a draft."""

    class App:
        class state:
            class settings:
                data_root = tmp_path

            edition = Edition(
                services=("xai",), screens=("#create",), start_screen="#create"
            )

    draft, trouble = draft_provider_document(App(), {"definition": a_draft()})
    assert draft is None
    assert "no custom providers" in trouble


def test_the_agent_is_offered_the_draft_action(client: TestClient, drafter) -> None:
    """The model may draft a provider, and it is told how."""

    sent, _draft = drafter
    assert turn(client).status_code == 200
    tools = {tool["function"]["name"]: tool["function"] for tool in sent[0]["tools"]}
    assert "draft_provider" in tools
    assert tools["draft_provider"]["parameters"]["additionalProperties"] is False


def test_the_prompt_still_forbids_keys_spend_and_folders() -> None:
    """The one new rule does not loosen the others."""

    prompt = SYSTEM_PROMPT.lower()
    assert "for a custom provider you may draft a definition for the operator to " \
        "review; you never save it, never test it, never ask for or handle a key." in prompt
    assert "keys, spend, addresses and folders are only opened, never set by you" in prompt
    assert "never ask the operator to type a key" in prompt
    assert "spend" in prompt and "folders" in prompt
