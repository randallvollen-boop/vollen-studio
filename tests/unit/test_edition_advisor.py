"""The Advisor of an edition: the words never leave the edition.

The chat providers belong to the services that hold their keys. An
edition says which services this Mac has, and a provider of a service
that is not among them is never used: not as the provider the operator
saved, not as a candidate and not as the last answer either. When no
provider of an allowed service is ready, the advisor says that it is
not configured - and it never names a service outside the edition.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio_mac import advisor
from studio_mac import app as app_module
from studio_mac.custom_chat import CustomChat

#: The key of a provider that is there.
SECRET = "s" + "k-studio-mac-secret-4c1f9a"

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

EDITIONS_DIR = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "editions"


def _client(settings, connectors=()) -> TestClient:
    app = app_module.create_app(settings=settings, connectors=list(connectors))
    return TestClient(app, headers=HEAD)


def _edition(settings, path: Path):
    """The settings of a Mac that has an edition."""

    return dataclasses.replace(settings, edition_path=str(path))


def _write_edition(tmp_path: Path, document: dict) -> Path:
    path = tmp_path / "edition.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


# -- the choice --------------------------------------------------------------


def test_a_saved_provider_outside_the_edition_is_not_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The saved provider is outside the edition: another one takes over."""

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    monkeypatch.setenv("XAI_API_KEY", SECRET)

    chosen, model = advisor.effective_choice(
        "openai", "gpt-5.4-mini", allowed_services={"xai_grok"}
    )

    assert chosen.id == "xai"
    assert model == "grok-4.20-0309-non-reasoning"


def test_a_saved_provider_outside_the_edition_is_never_the_last_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without a key of an allowed service the advisor is not configured."""

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    monkeypatch.delenv("VENICE_API_KEY", raising=False)
    monkeypatch.delenv("MODEL_API_KEY", raising=False)

    chosen, model = advisor.effective_choice(
        "openai", "gpt-5.4-mini", allowed_services={"xai_grok"}
    )

    assert chosen.id == "xai", "the answer names a service of the edition"
    assert model == "", "no provider of the edition is ready"


def test_the_custom_service_never_qualifies(monkeypatch: pytest.MonkeyPatch) -> None:
    """The custom service belongs to no service: it is not used."""

    monkeypatch.setenv("XAI_API_KEY", SECRET)
    custom = CustomChat(base_url="http://127.0.0.1:1234/v1", models=("local-model",))

    chosen, model = advisor.effective_choice(
        "custom", "local-model", custom=custom, allowed_services={"xai_grok"}
    )

    assert chosen.id != advisor.CUSTOM_PROVIDER_ID
    assert chosen.id == "xai"


def test_without_an_edition_the_choice_is_the_one_of_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Mac with no edition uses the provider the operator saved."""

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)

    chosen, model = advisor.effective_choice("openai", "gpt-5.4-mini")

    assert chosen.id == "openai"
    assert model == "gpt-5.4-mini"


def test_without_an_edition_the_custom_service_may_still_be_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without an edition the custom service is a provider like any other."""

    custom = CustomChat(base_url="http://127.0.0.1:1234/v1", models=("local-model",))

    chosen, model = advisor.effective_choice("custom", "local-model", custom=custom)

    assert chosen.id == advisor.CUSTOM_PROVIDER_ID
    assert model == "local-model"


# -- the list the screen draws ----------------------------------------------


def test_the_options_list_only_the_providers_of_the_edition(
    settings, tmp_path: Path
) -> None:
    """A provider of a service that is not there is not offered."""

    edition = _write_edition(
        tmp_path,
        {
            "services": ["xai_grok"],
            "screens": ["create", "settings"],
            "start_screen": "create",
        },
    )
    with _client(_edition(settings, edition)) as client:
        body = client.get("/api/advisor/options").json()

    assert [item["id"] for item in body["providers"]] == ["xai"]
    assert body["agent"]["providers"] == ["xai"]


def test_without_an_edition_every_provider_is_offered(settings) -> None:
    """A Mac with no edition offers them all."""

    with _client(settings) as client:
        body = client.get("/api/advisor/options").json()

    assert {item["id"] for item in body["providers"]} == {
        "minimax", "xai", "openai", "venice", "meta", "custom",
    }


def test_the_saved_provider_outside_the_edition_is_not_in_effect(
    settings, tmp_path: Path
) -> None:
    """What is in effect is a provider of the edition, or nothing."""

    edition = _write_edition(
        tmp_path,
        {
            "services": ["xai_grok"],
            "screens": ["create", "settings"],
            "start_screen": "create",
        },
    )
    with _client(_edition(settings, edition)) as client:
        saved = client.patch(
            "/api/preferences",
            json={"advisor": {"provider": "openai"}},
            headers=HEAD,
        )
        assert saved.status_code == 200, saved.text
        body = client.get("/api/advisor/options").json()

    assert body["in_effect"]["advisor"]["provider"] != "openai"
    assert body["in_effect"]["advisor"]["provider"] == "xai"


# -- the provider of the Agent ------------------------------------------------


def test_the_saved_provider_of_the_agent_outside_the_edition_is_said_so(
    settings, tmp_path: Path
) -> None:
    """The Agent uses the provider the operator saved.

    When that provider is not one of this edition, the Mac says so: it
    is named, and it is not offered as a choice. The saved preference
    itself is not changed.
    """

    edition = _write_edition(
        tmp_path,
        {
            "services": ["xai_grok"],
            "screens": ["create", "settings"],
            "start_screen": "create",
        },
    )
    with _client(_edition(settings, edition)) as client:
        saved = client.patch(
            "/api/preferences",
            json={"agent": {"provider": "openai"}},
            headers=HEAD,
        )
        assert saved.status_code == 200, saved.text
        body = client.get("/api/advisor/options").json()

    agent = body["in_effect"]["agent"]
    assert agent["provider"] == "openai", "the saved provider is not changed"
    assert agent["allowed_in_edition"] is False
    assert "OpenAI" in agent["reason"], agent["reason"]
    assert body["agent"]["providers"] == ["xai"], "xAI is still offered"
    assert "openai" not in [item["id"] for item in body["providers"]], (
        "the provider of another edition is not offered"
    )


def test_without_an_edition_the_provider_of_the_agent_is_allowed(settings) -> None:
    """A Mac with no edition: every provider may be used."""

    with _client(settings) as client:
        body = client.get("/api/advisor/options").json()

    agent = body["in_effect"]["agent"]
    assert agent["allowed_in_edition"] is True
    assert "reason" not in agent, "there is nothing to explain"


def test_no_provider_of_the_agent_at_all_is_said_so(
    settings, tmp_path: Path
) -> None:
    """An edition with no provider of the Agent: the empty place is said.

    An empty list of choices is not left without a word: the Mac says
    that no provider is allowed here.
    """

    edition = _write_edition(
        tmp_path,
        {
            "services": ["seedance"],
            "screens": ["edit-video", "settings"],
            "start_screen": "edit-video",
        },
    )
    with _client(_edition(settings, edition)) as client:
        body = client.get("/api/advisor/options").json()

    assert body["agent"]["providers"] == []
    agent = body["in_effect"]["agent"]
    assert agent["allowed_in_edition"] is False
    assert "No provider" in agent["reason"], agent["reason"]
