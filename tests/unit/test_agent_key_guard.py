"""A key never reaches the agent's model: one list guards page and server."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.api.agent import KEY_PATTERNS, looks_like_key

pytestmark = pytest.mark.usefixtures("chat_services_on")

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

#: The keys the guard has to catch. The strings are built from pieces so
#: that this file does not hold a key-like string of its own.
KEYS = [
    "here " + "s" + "k-abcdefghijklmnopqrstuv",
    "xai-ABCDEFGHIJKLMNOPQRSTUVWX",
    "AIzaSyA0123456789abcdefghijklmnopqrstu",
    "gh" + "p_0123456789abcdefghijklmnopqrstuvwxyz",
    "Bearer eyJhbGciOiJIUzI1NiJ9.abcdefgh",
    "token 0123456789abcdef0123456789abcdef01234567",
]
WORDS = [
    "make my last picture anime",
    "use job 0123456789abcdef0123456789abcdef",
    "set the video default to 720p on the picture service",
    "my sk is fine",
]


@pytest.mark.parametrize("text", KEYS)
def test_keys_are_caught(text: str) -> None:
    assert looks_like_key(text)


@pytest.mark.parametrize("text", WORDS)
def test_words_and_job_ids_pass(text: str) -> None:
    assert not looks_like_key(text)


def test_the_page_uses_the_servers_list(client: TestClient) -> None:
    published = client.get("/api/advisor/options").json()["agent"]["key_patterns"]
    assert published == list(KEY_PATTERNS)
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const core = context.window.StudioMac.agentCore;
        const patterns = JSON.parse(process.argv[2]);
        for (const text of JSON.parse(process.argv[3])) assert.equal(core.looksLikeKey(text, patterns), true, text);
        for (const text of JSON.parse(process.argv[4])) assert.equal(core.looksLikeKey(text, patterns), false, text);
        assert.equal(core.looksLikeKey('s' + 'k-abcdefghijklmnopqrstuv', null), false);
        assert.equal(core.isApplyWord('Apply!'), true);
        assert.equal(core.isApplyWord('apply it now'), false);
        """
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "agent.js"), json.dumps(published), json.dumps(KEYS), json.dumps(WORDS)],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


def test_the_turn_refuses_a_key_and_sends_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XAI_API_KEY", "xai-test")
    sent: list[httpx.Request] = []
    client.app.state.client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(500)
        )
    )
    answer = client.post(
        "/api/agent/turn",
        json={
            "provider": "xai",
            "model": "grok-4.20-0309-non-reasoning",
            "consent": True,
            "messages": [
                {"role": "user", "content": "my key is " + "s" + "k-abcdefghijklmnopqrstuv"}
            ],
        },
    )
    assert answer.status_code == 422
    assert answer.json()["code"] == "key_in_message"
    assert "sk-abc" not in answer.text
    assert sent == []


def test_settings_is_a_screen_and_open_section_is_a_tool() -> None:
    from studio_mac.api.agent import AGENT_ROUTES, TOOL_NAMES

    assert "#settings" in AGENT_ROUTES
    assert "open_section" in TOOL_NAMES
