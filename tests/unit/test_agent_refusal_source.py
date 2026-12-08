"""A refusal names the one who refuses: the service, not the studio.

The studio has no content policy of its own, so a refusal that blames
the studio blames a policy that is not there.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import advisor
from studio_mac.api.agent import SYSTEM_PROMPT, refusal_rule

pytestmark = pytest.mark.usefixtures("chat_services_on")

GROK = "grok-4.20-0309-non-reasoning"


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The system words the route sent to the service."""

    words: list[str] = []

    async def fake_call_model_tools(**kwargs: Any) -> advisor.ToolModelReply:
        words.append(str(kwargs["system_prompt"]))
        return advisor.ToolModelReply(text="I understood: a picture of a fox.")

    monkeypatch.setattr(advisor, "call_model_tools", fake_call_model_tools)
    return words


def turn(client: TestClient) -> Any:
    return client.post(
        "/api/agent/turn",
        json={
            "provider": "xai",
            "model": GROK,
            "consent": True,
            "messages": [{"role": "user", "content": "make me a picture of a fox"}],
        },
    )


def test_the_rule_names_the_service_and_never_invents_a_policy() -> None:
    rule = refusal_rule("Grok", "grok-4.20")
    assert "(Grok, grok-4.20) won't do this." in rule
    assert "never name, describe, guess or summarise any content policy" in rule
    assert "report only what the tools returned" in rule
    assert "under its own rules" not in rule
    assert "policy only if you know" not in rule


def test_the_shipped_system_text_does_not_carry_the_rule() -> None:
    assert "won't do this under its own rules" not in SYSTEM_PROMPT


def test_a_turn_ends_with_the_rule_naming_the_service(client: TestClient, sent) -> None:
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    label = advisor.PROVIDERS["xai"].label
    assert f"({label}, {GROK})" in sent[0]
    assert sent[0].endswith(refusal_rule(label, GROK))


def test_the_rule_holds_when_the_operator_wrote_the_system_words(
    client: TestClient, sent
) -> None:
    saved = client.patch(
        "/api/settings/prompts",
        json={"changes": {"agent.system": "Use the screens with care."}},
    )
    assert saved.status_code == 200, saved.text
    answer = turn(client)
    assert answer.status_code == 200, answer.text
    label = advisor.PROVIDERS["xai"].label
    assert sent[0].startswith("Use the screens with care.")
    assert sent[0].endswith(refusal_rule(label, GROK))
