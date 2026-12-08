"""Keys set from Settings go to the keychain on stdin only, never back out."""

from __future__ import annotations

import logging
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.api import service_keys
from studio_mac import keystore

KEY = "s" + "k-test-0123456789abcdef"
HEADERS = {"X-Studio-Request": "1"}

#: The services that carry a key and have no connector of their own.
PLACEHOLDER_ACCOUNTS = {
    "civitai": "CIVITAI_API_TOKEN",
    "openrouter": "OPENROUTER_API_KEY",
    "fal": "FAL_KEY",
    "replicate": "REPLICATE_API_TOKEN",
    "runway": "RUNWAYML_API_SECRET",
    "luma": "LUMA_API_KEY",
    "elevenlabs": "ELEVENLABS_API_KEY",
    "huggingface": "HF_TOKEN",
}


@pytest.fixture
def calls(monkeypatch):
    seen = []

    async def fake_security(*arguments, stdin=None):
        seen.append({"argv": list(arguments), "stdin": stdin})
        return 0

    monkeypatch.setattr(service_keys, "_security", fake_security)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("MINIMAX_API_KEY", raising=False)
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.delenv("COMFYUI_AUTH_TOKEN", raising=False)
    for account in PLACEHOLDER_ACCOUNTS.values():
        monkeypatch.delenv(account, raising=False)
    yield seen
    os.environ.pop("GEMINI_API_KEY", None)
    os.environ.pop("MINIMAX_API_KEY", None)
    os.environ.pop("MODEL_API_KEY", None)
    os.environ.pop("XAI_API_KEY", None)
    os.environ.pop("COMFYUI_AUTH_TOKEN", None)
    for account in PLACEHOLDER_ACCOUNTS.values():
        os.environ.pop(account, None)


def test_a_key_is_saved_through_stdin_only(client: TestClient, calls, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        response = client.put("/api/settings/services/gemini_image/key",
                              json={"key": KEY}, headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["present"] is True and body["saved_at"] and body["restart_required"] is True
    assert KEY not in response.text
    call = calls[0]
    assert call["argv"] == ["-i"]
    assert all(KEY not in part for part in call["argv"])
    assert call["stdin"] == (
        f'add-generic-password -U -s "opennanoclaw" -a "GEMINI_API_KEY" -w "' + KEY + '"\n'
    ).encode()
    assert KEY not in caplog.text
    status = client.get("/api/settings").text
    assert KEY not in status
    runtime = (client.app.state.settings.data_root / "connectors.env").read_text(
        encoding="utf-8"
    )
    assert "STUDIO_MAC_GEMINI_IMAGE_ENABLED=1" in runtime


def test_a_key_is_removed(client: TestClient, calls) -> None:
    client.put("/api/settings/services/gemini_image/key", json={"key": KEY}, headers=HEADERS)
    response = client.delete("/api/settings/services/gemini_image/key", headers=HEADERS)
    assert response.status_code == 200 and response.json()["present"] is False
    assert calls[-1]["argv"] == ["delete-generic-password", "-s", "opennanoclaw",
                                 "-a", "GEMINI_API_KEY"]
    assert calls[-1]["stdin"] is None
    assert "GEMINI_API_KEY" not in os.environ
    runtime = (client.app.state.settings.data_root / "connectors.env").read_text(
        encoding="utf-8"
    )
    assert "STUDIO_MAC_GEMINI_IMAGE_ENABLED=1" in runtime


def test_the_page_header_is_required(client: TestClient, calls) -> None:
    bare = TestClient(client.app)
    response = bare.put("/api/settings/services/gemini_image/key", json={"key": KEY})
    assert response.status_code == 403
    assert calls == []


def test_another_origin_is_refused(client: TestClient, calls) -> None:
    response = client.put("/api/settings/services/gemini_image/key", json={"key": KEY},
                          headers={**HEADERS, "Origin": "https://evil.example"})
    assert response.status_code == 403
    assert calls == []


def test_the_tailnet_https_origin_is_accepted(client: TestClient, calls) -> None:
    # Tailscale Serve ends TLS: the app sees http, the page says https.
    response = client.put("/api/settings/services/gemini_image/key", json={"key": KEY},
                          headers={**HEADERS, "Origin": "https://testserver",
                                   "Host": "testserver"})
    assert response.status_code == 200


def test_unknown_service_and_bad_keys_are_refused(client: TestClient, calls) -> None:
    assert client.put("/api/settings/services/not_a_service/key", json={"key": KEY},
                      headers=HEADERS).status_code == 404
    assert client.put("/api/settings/services/gemini_image/key", json={"key": "has spaces in it"},
                      headers=HEADERS).status_code == 400
    assert calls == []


def test_the_two_paid_picture_services_keep_their_own_account(
    client: TestClient, calls
) -> None:
    """Every service has its own account in the keychain."""

    for service_id, account in (
        ("meta_muse", "MODEL_API_KEY"),
        ("xai_grok", "XAI_API_KEY"),
    ):
        response = client.put(
            f"/api/settings/services/{service_id}/key",
            json={"key": KEY},
            headers=HEADERS,
        )
        assert response.status_code == 200
        assert response.json()["present"] is True
        assert KEY not in response.text
        assert calls[-1]["argv"] == ["-i"]
        assert f'-a "{account}" -w '.encode() in calls[-1]["stdin"]
        answer = client.delete(
            f"/api/settings/services/{service_id}/key", headers=HEADERS
        )
        assert answer.status_code == 200
        assert answer.json()["present"] is False
        assert calls[-1]["argv"] == [
            "delete-generic-password",
            "-s",
            "opennanoclaw",
            "-a",
            account,
        ]
        assert account not in os.environ


def test_the_picture_service_may_carry_a_token(client: TestClient, calls) -> None:
    """The token of a ComfyUI elsewhere lives in the keychain like the rest."""

    response = client.put("/api/settings/services/local_comfy/key",
                           json={"key": KEY}, headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["present"] is True and body["saved_at"]
    assert body["restart_required"] is True
    assert KEY not in response.text
    call = calls[0]
    assert call["argv"] == ["-i"]
    assert all(KEY not in part for part in call["argv"])
    assert call["stdin"] == (
        f'add-generic-password -U -s "opennanoclaw" -a "COMFYUI_AUTH_TOKEN" -w "' + KEY + '"\n'
    ).encode()
    # The settings say that there is one, and never what it is.
    status = client.get("/api/settings")
    assert KEY not in status.text
    body = status.json()
    assert body["comfy"]["token_present"] is True


def test_the_token_of_the_picture_service_is_taken_away(
    client: TestClient, calls
) -> None:
    client.put("/api/settings/services/local_comfy/key", json={"key": KEY},
               headers=HEADERS)
    response = client.delete("/api/settings/services/local_comfy/key", headers=HEADERS)
    assert response.status_code == 200 and response.json()["present"] is False
    assert calls[-1]["argv"] == ["delete-generic-password", "-s", "opennanoclaw",
                                 "-a", "COMFYUI_AUTH_TOKEN"]
    assert calls[-1]["stdin"] is None
    assert "COMFYUI_AUTH_TOKEN" not in os.environ
    assert client.get("/api/settings").json()["comfy"]["token_present"] is False


def test_the_token_of_the_picture_service_does_not_turn_it_on(
    client: TestClient, calls
) -> None:
    """An operator who asked for the cloud only keeps the cloud only."""

    off = client.patch(
        "/api/settings/runtime",
        json={"services": {"local_comfy": {"enabled": False}}},
        headers=HEADERS,
    )
    assert off.status_code == 200, off.text
    response = client.put("/api/settings/services/local_comfy/key",
                           json={"key": KEY}, headers=HEADERS)
    assert response.status_code == 200, response.text
    runtime = (client.app.state.settings.data_root / "connectors.env").read_text(
        encoding="utf-8"
    )
    assert "STUDIO_MAC_COMFY_ENABLED=0" in runtime


def test_key_changes_are_rate_limited(client: TestClient, calls) -> None:
    codes = [client.put("/api/settings/services/gemini_image/key", json={"key": KEY},
                        headers=HEADERS).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and 429 in codes[5:]


def test_a_saved_key_reaches_a_running_service_at_once(client: TestClient, calls) -> None:
    registry = client.app.state.registry
    taken = []
    original = registry.use_key

    def use_key(service_id, key):
        taken.append((service_id, key))
        return original(service_id, key) or True

    registry.use_key = use_key
    response = client.put("/api/settings/services/minimax_describe/key",
                          json={"key": KEY}, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["restart_required"] is False
    assert taken == [("minimax_describe", KEY)]
    client.delete("/api/settings/services/minimax_describe/key", headers=HEADERS)
    assert taken[-1] == ("minimax_describe", None)


def test_a_service_without_a_free_key_check_says_so(client: TestClient, calls) -> None:
    response = client.post("/api/settings/services/gemini_image/check", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"checked": False, "message": ""}


# --------------------------------------------------------------------------
# the services that carry a key and have no connector of their own
# --------------------------------------------------------------------------


def _fresh_bucket(client: TestClient) -> None:
    """Let the test make one more key change than a person may."""

    client.app.state.key_bucket = None


def test_every_key_only_service_has_its_own_account(
    client: TestClient, calls
) -> None:
    """Each of them keeps its key in an account of its own."""

    for service_id, account in PLACEHOLDER_ACCOUNTS.items():
        _fresh_bucket(client)
        response = client.put(
            f"/api/settings/services/{service_id}/key",
            json={"key": KEY},
            headers=HEADERS,
        )
        assert response.status_code == 200, response.text
        assert response.json()["present"] is True
        assert response.json()["restart_required"] is False
        assert KEY not in response.text
        assert calls[-1]["argv"] == ["-i"]
        assert f'-a "{account}" -w '.encode() in calls[-1]["stdin"]
        _fresh_bucket(client)
        answer = client.delete(
            f"/api/settings/services/{service_id}/key", headers=HEADERS
        )
        assert answer.status_code == 200
        assert answer.json()["present"] is False
        assert calls[-1]["argv"] == [
            "delete-generic-password",
            "-s",
            "opennanoclaw",
            "-a",
            account,
        ]
        assert account not in os.environ


def test_a_key_only_service_is_never_turned_on(client: TestClient, calls) -> None:
    """Saving a key must not turn a service on that cannot work yet."""

    _fresh_bucket(client)
    response = client.put(
        "/api/settings/services/civitai/key", json={"key": KEY}, headers=HEADERS
    )
    assert response.status_code == 200, response.text
    assert response.json()["restart_required"] is False
    runtime_path = client.app.state.settings.data_root / "connectors.env"
    runtime = runtime_path.read_text(encoding="utf-8") if runtime_path.exists() else ""
    assert "CIVITAI" not in runtime
    assert "STUDIO_MAC_CIVITAI_ENABLED" not in runtime


def test_a_service_without_a_free_check_says_so(client: TestClient, calls) -> None:
    """A service that may not be asked is asked for nothing at all."""

    _fresh_bucket(client)
    response = client.post("/api/settings/services/fal/check", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {
        "checked": False,
        "message": "No free check for this service.",
    }


def test_a_free_check_asks_the_service_with_the_key(
    client: TestClient, calls, monkeypatch
) -> None:
    """The check is one free request, and it carries the key."""

    seen: dict = {}

    async def fake_send(client_arg, method, url, **kwargs):
        seen["method"] = method
        seen["url"] = url
        seen["headers"] = dict(kwargs.get("headers") or {})
        return httpx.Response(200, json={"username": "someone"})

    async def no_key(account):
        return None

    monkeypatch.setattr(service_keys, "pinned_send", fake_send)
    monkeypatch.setattr(keystore, "read_key", no_key)
    monkeypatch.setenv("CIVITAI_API_TOKEN", KEY)
    _fresh_bucket(client)
    response = client.post("/api/settings/services/civitai/check", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"checked": True, "message": "Key works."}
    assert seen["method"] == "GET"
    assert seen["url"] == "https://civitai.com/api/v1/me"
    assert seen["headers"] == {
        "Authorization": f"Bearer {KEY}",
        "Accept": "application/json",
    }
    assert KEY not in seen["url"]
    assert KEY not in response.text


def test_a_free_check_says_that_the_service_refused_the_key(
    client: TestClient, calls, monkeypatch
) -> None:
    seen: dict = {}

    async def fake_send(client_arg, method, url, **kwargs):
        seen["method"] = method
        seen["url"] = url
        seen["headers"] = dict(kwargs.get("headers") or {})
        return httpx.Response(401)

    async def no_key(account):
        return None

    monkeypatch.setattr(service_keys, "pinned_send", fake_send)
    monkeypatch.setattr(keystore, "read_key", no_key)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    _fresh_bucket(client)
    response = client.post("/api/settings/services/openrouter/check", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {
        "checked": True,
        "message": "The service refused this key.",
    }
    assert seen == {
        "method": "GET",
        "url": "https://openrouter.ai/api/v1/key",
        "headers": {
            "Authorization": f"Bearer {KEY}",
            "Accept": "application/json",
        },
    }
    assert KEY not in response.text


def test_a_failed_free_check_never_logs_the_key(
    client: TestClient, calls, monkeypatch, caplog
) -> None:
    async def fake_send(*args, **kwargs):
        raise RuntimeError(f"Authorization: Bearer {KEY}")

    monkeypatch.setattr(service_keys, "pinned_send", fake_send)
    monkeypatch.setenv("CIVITAI_API_TOKEN", KEY)
    _fresh_bucket(client)
    with caplog.at_level(logging.DEBUG):
        response = client.post("/api/settings/services/civitai/check", headers=HEADERS)
    assert response.status_code == 200
    assert KEY not in response.text
    assert KEY not in caplog.text


def test_a_free_check_without_a_key_says_so(
    client: TestClient, calls, monkeypatch
) -> None:
    async def never_called(*args, **kwargs):
        raise AssertionError("no request may be made without a key")

    async def no_key(account):
        return None

    monkeypatch.setattr(service_keys, "pinned_send", never_called)
    monkeypatch.setattr(keystore, "read_key", no_key)
    _fresh_bucket(client)
    response = client.post("/api/settings/services/civitai/check", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"checked": False, "message": "No key is saved."}
