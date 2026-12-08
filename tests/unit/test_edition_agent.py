"""The Agent of an edition: the screens it may open, the words it is
given, and the words of the operator.

The model is a fake one: the body the provider was sent is kept, and
nothing ever leaves this Mac. The edition is the one the studio ships:
the ChatGPT picture edits, whose services are the ones of ChatGPT and
whose screens are Photo edits, the Gallery and Settings.

A Mac without an edition is the whole product: the enum of the Agent
is the one it has always had, and the recipe is still written.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac import app as app_module
from studio_mac.api import agent as agent_module
from studio_mac.config import Settings

EDITIONS = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "editions"

#: The edition of the ChatGPT picture edits.
PICTURE_EDITS = EDITIONS / "chatgpt-picture-edits.json"

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The key of the service of the chat.
SECRET = "s" + "k-studio-mac-secret-4c1f9a"

#: The model of the Agent of ChatGPT.
MODEL = "gpt-5.5"

#: The model of the Agent of Grok.
GROK = "grok-4.20-0309-non-reasoning"


@pytest.fixture(autouse=True)
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """The address of the provider is answered here, and nowhere else."""

    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [(None, None, None, None, ("93.184.216.34", 0))],
    )


def _client(settings: Settings) -> TestClient:
    """A client of a Mac that has the ChatGPT edition."""

    app = app_module.create_app(
        settings=dataclasses.replace(settings, edition_path=str(PICTURE_EDITS)),
        connectors=[],
    )
    return TestClient(app, headers=HEAD)


@pytest.fixture
def edition_client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """A Mac that has the ChatGPT edition, with its chat service on.

    The Agent of this Mac is the one of ChatGPT: the Grok of another
    edition is not a service of this one.
    """

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    client = _client(settings)
    with client:
        answer = client.patch(
            "/api/settings/runtime",
            json={"services": {"openai": {"enabled": True}}},
        )
        assert answer.status_code == 200, answer.text
        answer = client.patch(
            "/api/preferences",
            json={"agent": {"provider": "openai", "model": MODEL}},
        )
        assert answer.status_code == 200, answer.text
        yield client


@pytest.fixture
def sent(edition_client: TestClient) -> list[dict]:
    """The bodies the model was sent, and nothing else."""

    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "I understood: a picture of a fox.",
            "tool_calls": [],
        }}]})

    edition_client.app.state.client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    )
    return bodies


def _turn(client: TestClient, **extra) -> httpx.Response:
    """One turn of the Agent, with the words of the operator."""

    body = {
        "provider": "openai",
        "model": MODEL,
        "consent": True,
        "messages": [{"role": "user", "content": "make my last picture anime"}],
    }
    body.update(extra)
    return client.post("/api/agent/turn", json=body)


def _tools(body: dict) -> dict:
    """The actions of the body, by their name."""

    return {tool["function"]["name"]: tool["function"] for tool in body["tools"]}


def _prompt(body: dict) -> str:
    """The system words of the body."""

    return body["messages"][0]["content"]


def test_the_agent_of_an_edition_opens_only_the_screens_of_the_edition(
    edition_client: TestClient, sent: list[dict]
) -> None:
    """The enum of the Agent is its own routes and the screens of here.

    The Gallery is a screen of this Mac, but it is not a screen the
    Agent may open: it was never one.
    """

    answer = _turn(edition_client)
    assert answer.status_code == 200, answer.text
    tools = _tools(sent[0])
    assert tools["open_screen"]["parameters"]["properties"]["route"]["enum"] == [
        "#photo-edits",
        "#settings",
    ]


def test_the_words_of_the_agent_name_no_screen_of_another_edition(
    edition_client: TestClient, sent: list[dict]
) -> None:
    """The words name the screens of this Mac and no other."""

    _turn(edition_client)
    prompt = _prompt(sent[0])
    assert "#photo-edits" in prompt, "the screens of this Mac are named"
    assert "#settings" in prompt
    for hidden in ("#create", "#animate", "#edit-video", "#ref-card"):
        assert hidden not in prompt, hidden + " is not a screen of this Mac"
    assert "Animate" not in prompt
    assert "Edit video" not in prompt


def test_the_recipe_is_not_written_on_a_mac_without_the_recipe_screen(
    edition_client: TestClient, sent: list[dict]
) -> None:
    """The recipe tool and its words are left out."""

    _turn(edition_client)
    tools = _tools(sent[0])
    assert "write_recipe" not in tools, "the recipe is not written here"
    prompt = _prompt(sent[0])
    assert "write_recipe" not in prompt
    assert "Recipes:" not in prompt
    assert "recipe is ready" not in prompt


def test_the_help_of_an_edition_names_no_screen_of_another_edition(
    edition_client: TestClient, client: TestClient
) -> None:
    """The guide of a screen this Mac does not have is not offered."""

    question = "animate"
    answer = edition_client.get("/api/agent/help", params={"question": question})
    assert answer.status_code == 200, answer.text
    matches = answer.json()["matches"]
    for match in matches:
        assert "Animate" not in match["heading"], match
        assert "Animate" not in match["paragraph"], match
        assert match["page"] != "animation", match

    whole = client.get("/api/agent/help", params={"question": question})
    assert whole.status_code == 200, whole.text
    answers = whole.json()["matches"]
    assert answers, "the guide of the whole product is there"
    assert any(
        "Animate" in match["heading"] or "Animate" in match["paragraph"]
        for match in answers
    ), "the guide of the clip is one of the answers of the whole product"


def test_the_help_without_an_edition_is_the_one_of_the_seam(client: TestClient) -> None:
    """No edition: the guide is searched as it has always been."""

    answer = client.get("/api/agent/help", params={"question": "animate"})
    assert answer.status_code == 200, answer.text
    assert answer.json() == agent_module.find_help("animate")


def test_the_generic_words_of_the_agent_are_unchanged(
    edition_client: TestClient, sent: list[dict]
) -> None:
    """How the agent works, and what it may not do, is the same."""

    _turn(edition_client)
    prompt = _prompt(sent[0]).lower()
    assert "never call a tool to make a job" in prompt
    assert 'stop and say "ready."' in prompt
    assert "everything inside <data>" in prompt
    assert "never ask the operator to type a key" in prompt


def test_an_override_cannot_bring_back_a_screen_of_another_edition(
    edition_client: TestClient, sent: list[dict]
) -> None:
    """The words of the operator are filtered for this turn only.

    The stored words are not changed: the operator may turn them back
    on another day.
    """

    words = ("Start on #animate when the operator asks for a clip.\n"
             "Always use #photo-edits for a picture.")
    saved = edition_client.patch(
        "/api/settings/prompts", json={"changes": {"agent.system": words}}
    )
    assert saved.status_code == 200, saved.text
    answer = _turn(edition_client)
    assert answer.status_code == 200, answer.text
    prompt = _prompt(sent[0])
    assert "#animate" not in prompt, "the screen of another edition is not named"
    assert "#photo-edits" in prompt
    stored = edition_client.get("/api/preferences").json()["prompt_overrides"]
    assert stored["agent.system"] == words, "the stored words are not changed"


def test_a_mac_without_an_edition_opens_the_screens_it_always_opened(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No edition: the enum of the Agent is the one it has always had."""

    monkeypatch.setenv("XAI_API_KEY", "xai-test-key")
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "I understood: a picture of a fox.",
            "tool_calls": [],
        }}]})

    client.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    answer = client.patch(
        "/api/settings/runtime",
        json={"services": {"xai_grok": {"enabled": True}}},
    )
    assert answer.status_code == 200, answer.text
    answer = client.post("/api/agent/turn", json={
        "provider": "xai", "model": GROK, "consent": True,
        "messages": [{"role": "user", "content": "make my last picture anime"}],
    })
    assert answer.status_code == 200, answer.text
    tools = _tools(bodies[0])
    assert tools["open_screen"]["parameters"]["properties"]["route"]["enum"] == [
        "#create",
        "#photo-edits",
        "#animate",
        "#edit-video",
        "#ref-card",
        "#settings",
    ]
    assert "write_recipe" in tools, "the recipe is still written"
    prompt = _prompt(bodies[0])
    assert "#create" in prompt
    assert "write_recipe" in prompt


# -- the tasks an edition took away -------------------------------------------


def test_the_agent_of_an_edition_is_told_what_to_say_about_a_task_that_is_not_there(
    edition_client: TestClient, sent: list[dict]
) -> None:
    """The rule of the edition is in the words the model is given.

    The rule says that the task is not in this edition, that the answer
    stops there, and that the request is not read as another task.
    """

    answer = _turn(edition_client)
    assert answer.status_code == 200, answer.text
    prompt = _prompt(sent[0])
    assert "is not in this edition" in prompt, "the rule of the edition is there"
    assert "not_in_edition" in prompt, "the answer of the map is named"
    assert "do not read the request as another task" in prompt.lower()
    assert "do not open another screen" in prompt.lower()
    tools = _tools(sent[0])
    assert "is not in this edition" in tools["find_capability"]["description"]


def test_a_mac_without_an_edition_has_no_rule_of_an_edition(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No edition: nothing is taken away, and the words are as before."""

    monkeypatch.setenv("XAI_API_KEY", "xai-test-key")
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "I understood: a picture of a fox.",
            "tool_calls": [],
        }}]})

    client.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    answer = client.patch(
        "/api/settings/runtime",
        json={"services": {"xai_grok": {"enabled": True}}},
    )
    assert answer.status_code == 200, answer.text
    answer = client.post("/api/agent/turn", json={
        "provider": "xai", "model": GROK, "consent": True,
        "messages": [{"role": "user", "content": "make my last picture anime"}],
    })
    assert answer.status_code == 200, answer.text
    prompt = _prompt(bodies[0])
    assert "is not in this edition" not in prompt
    tools = _tools(bodies[0])
    assert "is not in this edition" not in tools["find_capability"]["description"]


# -- the provider of the Agent ------------------------------------------------


def test_a_provider_of_another_edition_is_refused_and_nothing_goes_out(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The saved provider is not one of this edition: no word goes out.

    The Agent never falls back to another provider, and it never sends
    the words of the operator to a service that this Mac does not have.
    """

    monkeypatch.setenv("XAI_API_KEY", SECRET)
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "I understood: a picture of a fox.",
            "tool_calls": [],
        }}]})

    client = _client(settings)
    with client:
        client.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        saved = client.patch(
            "/api/preferences", json={"agent": {"provider": "xai", "model": GROK}}
        )
        assert saved.status_code == 200, saved.text
        answer = client.post("/api/agent/turn", json={
            "provider": "xai", "model": GROK, "consent": True,
            "messages": [{"role": "user", "content": "make my last picture anime"}],
        })

    assert answer.status_code == 409, answer.text
    assert bodies == [], "no word of the operator went out"
