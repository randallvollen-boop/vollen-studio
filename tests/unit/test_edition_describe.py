"""Describe stays inside the edition of this Mac.

An edition says which services this Mac has. Describe asks one of them
for the words of a picture, and a provider of a service the edition does
not have is never used: not as the saved provider, not as a candidate
and not as the last answer.

A Mac without an edition is the whole product: the saved provider is
used, as it has always been.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from studio_mac import app as app_module
from studio_mac import editions
from studio_mac.config import Settings
from studio_mac.connectors.minimax_describe import (
    MiniMaxDescribeConnector,
    describe_choice,
)
from studio_mac.models import DescribePreferences, Preferences

EDITIONS = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "editions"

#: The edition of the ChatGPT picture edits.
PICTURE_EDITS = EDITIONS / "chatgpt-picture-edits.json"

#: The key of the service of Grok.
XAI_KEY = "xai-studio-mac-secret-4c1f9a"

#: The key of the service of ChatGPT.
OPENAI_KEY = "s" + "k-studio-mac-secret-4c1f9a"


def _preferences(provider: str = "xai", model: str = "grok-4.7") -> Preferences:
    """The preferences of a Mac that saved a provider for Describe."""

    return Preferences(describe=DescribePreferences(provider=provider, model=model))


@pytest.fixture(autouse=True)
def no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """No key of any provider is in the air unless a test asks for one."""

    for name in ("XAI_API_KEY", "OPENAI_API_KEY", "MINIMAX_API_KEY", "VENICE_API_KEY"):
        monkeypatch.delenv(name, raising=False)


# -- the ordinary path -------------------------------------------------------


def test_describe_never_uses_a_provider_outside_the_edition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The saved provider of another service is not used."""

    monkeypatch.setenv("XAI_API_KEY", XAI_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", OPENAI_KEY)
    allowed = editions.allowed_services(editions.load_edition(PICTURE_EDITS))

    provider, model = describe_choice(_preferences(), None, allowed)

    assert provider.id == "openai", "the provider of the edition is used"
    assert provider.service == "openai"
    assert model


def test_describe_without_an_edition_uses_the_saved_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No edition: the saved provider is used, as it has always been."""

    monkeypatch.setenv("XAI_API_KEY", XAI_KEY)

    provider, model = describe_choice(_preferences(), None, None)

    assert provider.id == "xai"
    assert model == "grok-4.7"


def test_describe_names_no_provider_outside_the_edition_when_none_is_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing of the edition is ready: no provider of another one is named."""

    monkeypatch.setenv("XAI_API_KEY", XAI_KEY)
    allowed = editions.allowed_services(editions.load_edition(PICTURE_EDITS))

    provider, model = describe_choice(_preferences(), None, allowed)

    assert provider.service == "openai"
    assert model == "", "the service of the edition is not set up"


def test_the_connector_of_an_edition_never_uses_a_provider_outside_it(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service of the connector says which provider it asks."""

    monkeypatch.setenv("XAI_API_KEY", XAI_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", OPENAI_KEY)

    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=httpx.AsyncClient(),
        preferences_provider=lambda: _preferences(),
        allowed_services=frozenset({"openai"}),
    )

    assert connector.spec.label.startswith("Describe with OpenAI"), connector.spec.label
    assert "Grok" not in connector.spec.label


def test_the_connector_without_an_edition_asks_the_saved_provider(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No edition: the connector asks the provider that was saved."""

    monkeypatch.setenv("XAI_API_KEY", XAI_KEY)

    connector = MiniMaxDescribeConnector(
        settings=settings,
        client=httpx.AsyncClient(),
        preferences_provider=lambda: _preferences(),
    )

    assert connector.spec.label.startswith("Describe with Grok (xAI)"), connector.spec.label


def test_the_app_gives_the_services_of_the_edition_to_the_connectors(
    settings: Settings,
) -> None:
    """The connectors of this Mac know which services it has."""

    edition = editions.load_edition(PICTURE_EDITS)
    factories = app_module._factories(
        settings,
        httpx.AsyncClient(),
        None,
        None,
        allowed_services=editions.allowed_services(edition),
    )

    connector = factories["minimax_describe"]()
    assert connector._allowed_services == frozenset({"openai"})


def test_the_app_gives_every_service_to_a_mac_without_an_edition(
    settings: Settings,
) -> None:
    """No edition: the connectors are not told of any service."""

    factories = app_module._factories(settings, httpx.AsyncClient(), None, None)

    connector = factories["minimax_describe"]()
    assert connector._allowed_services is None
