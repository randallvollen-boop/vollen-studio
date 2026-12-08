"""A cloud Replace names the person to replace in the provider's words.

The browser sends who and the words apart; the declarative connector
joins them for operation "replace" only.
"""

from __future__ import annotations

from pathlib import Path

import httpx

from studio_mac.connectors.base import SubmitContext
from studio_mac.connectors.declarative_http import (
    DeclarativeHttpConnector,
    _provider_prompt,
)
from studio_mac.models import JobSubmitRequest
from studio_mac.providers import load_shipped_definitions

SENTENCE = "Replace the walker in red in the clip with the person in the picture."


def _operation(provider: str, name: str):
    definition = next(item for item in load_shipped_definitions() if item.id == provider)
    return definition, next(
        item for item in definition.operations if item.operation.value == name
    )


def _request(capability: str, who: str | None, prompt: str = "keep the light") -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id="animate",
        connector_id="venice",
        capability=capability,
        prompt=prompt,
        replace_who=who,
        engine_id="default",
        offbox_consent=True,
    )


def test_replace_leads_the_words_with_who() -> None:
    _definition, replace = _operation("venice", "replace")

    assert _provider_prompt(replace, _request("replace", "the walker in red")) == (
        SENTENCE + " keep the light"
    )


def test_replace_with_no_words_sends_the_sentence_alone() -> None:
    _definition, replace = _operation("venice", "replace")

    assert _provider_prompt(replace, _request("replace", "the walker in red", "")) == SENTENCE


def test_no_who_leaves_the_words_alone() -> None:
    _definition, replace = _operation("venice", "replace")

    assert _provider_prompt(replace, _request("replace", None)) == "keep the light"
    assert _provider_prompt(replace, _request("replace", "   ")) == "keep the light"


def test_another_operation_never_gets_the_sentence() -> None:
    _definition, t2v = _operation("xai_grok", "t2v")

    assert _provider_prompt(t2v, _request("t2v", "the walker in red")) == "keep the light"


def test_the_body_carries_the_joined_words(tmp_path: Path) -> None:
    definition, replace = _operation("venice", "replace")
    connector = DeclarativeHttpConnector(
        definition=definition,
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))),
        api_key="fixture-key",
        custom=False,
    )
    request = _request("replace", "the walker in red")
    context = SubmitContext("job", request, tmp_path, ())
    resolve = connector._resolver(replace, context, replace.models[0])

    assert resolve("prompt") == SENTENCE + " keep the light"
