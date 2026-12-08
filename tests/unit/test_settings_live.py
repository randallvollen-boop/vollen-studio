"""The settings that are in use while this Mac runs: the hosts the
importer may fetch from, and the switch of a service.

Nothing here reaches the network and nothing is written to the keychain
of the operator. Every file is written inside a temporary folder.
"""

from __future__ import annotations

import os
from dataclasses import replace
from types import SimpleNamespace
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from studio_mac import host
from studio_mac import prompt_import
from studio_mac.api import service_keys
from studio_mac.api.settings import running_values
from studio_mac.config import Settings, atomic_write, render_env_file, runtime_env_path

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: A key that never leaves this Mac.
KEY = "s" + "k-studio-mac-secret-4c1f9a"


def _the_running_file(settings: Settings) -> None:
    """Write the runtime file the way this Mac was started.

    A Mac that runs reads its file at the start. The test writes that
    file first, so that the answer of the Mac is about the change and
    about nothing else.
    """

    path = runtime_env_path(settings.data_root)
    atomic_write(path, render_env_file(running_values(settings)), mode=0o600)


@pytest.fixture
def keychain(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The keychain of the test: a key is written, and nothing else."""

    async def fake_security(*arguments, stdin=None):
        return 0

    monkeypatch.setattr(service_keys, "_security", fake_security)
    yield
    os.environ.pop("MINIMAX_API_KEY", None)


# --------------------------------------------------------------------------
# the fast mode
# --------------------------------------------------------------------------


def test_the_fast_mode_is_off_until_the_operator_asks_for_it(
    client: TestClient,
) -> None:
    """A Mac that was never told otherwise does not hurry its pictures."""

    body = client.get("/api/preferences").json()
    assert body["defaults"]["fast_mode_create"] is False
    assert body["defaults"]["fast_mode_cards"] is False


def test_a_saved_fast_mode_is_kept(client: TestClient) -> None:
    """A choice the operator made is not thrown away."""

    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"fast_mode_create": True, "fast_mode_cards": True}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["fast_mode_create"] is True
    assert body["defaults"]["fast_mode_cards"] is True


# --------------------------------------------------------------------------
# the hosts of the importer
# --------------------------------------------------------------------------


def test_the_hosts_of_the_importer_are_in_use_at_once(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The hosts the operator saves are used without a restart."""

    monkeypatch.setenv("STUDIO_MAC_DATA_ROOT", str(settings.data_root))
    _the_running_file(settings)
    answer = client.patch(
        "/api/settings/runtime",
        json={"import_allow_hosts": ["my-site.tail1234.ts.net", "other.example"]},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["restart_required"] is False
    assert prompt_import.allowed_hosts() == {
        "my-site.tail1234.ts.net",
        "other.example",
    }


def test_the_hosts_of_the_importer_are_read_from_the_file(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file of this Mac is the truth, not the environment it started in."""

    monkeypatch.setenv("STUDIO_MAC_DATA_ROOT", str(settings.data_root))
    monkeypatch.setenv("STUDIO_MAC_IMPORT_ALLOW_HOSTS", "old.example")
    _the_running_file(settings)
    client.patch(
        "/api/settings/runtime",
        json={"import_allow_hosts": ["new.example"]},
        headers=HEAD,
    )
    assert prompt_import.allowed_hosts() == {"new.example"}


def test_an_explicitly_empty_host_list_overrides_the_environment(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Clearing Hosts allowed takes effect now, even before a restart."""

    monkeypatch.setenv("STUDIO_MAC_IMPORT_ALLOW_HOSTS", "old.example")
    _the_running_file(settings)
    answer = client.patch(
        "/api/settings/runtime", json={"import_allow_hosts": []}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    assert prompt_import.allowed_hosts(settings.data_root) == set()


def test_the_importer_reads_the_running_apps_data_root(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """An app instance does not borrow another instance's private hosts."""

    other_root = tmp_path / "other"
    other_path = runtime_env_path(other_root)
    atomic_write(other_path, "STUDIO_MAC_IMPORT_ALLOW_HOSTS=wrong.example\n", mode=0o600)
    monkeypatch.setenv("STUDIO_MAC_DATA_ROOT", str(other_root))
    _the_running_file(settings)
    client.patch(
        "/api/settings/runtime",
        json={"import_allow_hosts": ["right.example"]},
        headers=HEAD,
    )
    assert prompt_import.allowed_hosts(settings.data_root) == {"right.example"}


def test_the_environment_is_the_way_in_when_the_file_says_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Mac without a file of its own keeps the hosts it was started with."""

    monkeypatch.setenv("STUDIO_MAC_DATA_ROOT", "/nonexistent-studio-mac-root")
    monkeypatch.setenv("STUDIO_MAC_IMPORT_ALLOW_HOSTS", "old.example")
    assert prompt_import.allowed_hosts() == {"old.example"}


# --------------------------------------------------------------------------
# the switch of a service
# --------------------------------------------------------------------------


def test_a_service_that_is_switched_on_needs_no_restart(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The switch of a service is given to the connector at once."""

    connector = client.app.state.registry.connector("minimax_image")
    monkeypatch.setattr(connector, "use_enabled", lambda enabled: None, raising=False)
    _the_running_file(settings)
    answer = client.patch(
        "/api/settings/runtime",
        json={"services": {"minimax_image": {"enabled": True}}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["restart_required"] is False
    text = (settings.data_root / "connectors.env").read_text(encoding="utf-8")
    assert "STUDIO_MAC_MINIMAX_IMAGE_ENABLED=1" in text


def test_a_field_that_needs_a_restart_still_says_so(
    client: TestClient, settings: Settings
) -> None:
    """The queue of this Mac is read at the start, and a restart is needed."""

    _the_running_file(settings)
    answer = client.patch(
        "/api/settings/runtime",
        json={"limits": {"queue_limit": 20}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["restart_required"] is True


def test_the_picture_service_of_this_mac_still_needs_a_restart(
    client: TestClient, settings: Settings
) -> None:
    """The ComfyUI is built with this Mac: it is built again at the start."""

    _the_running_file(settings)
    answer = client.patch(
        "/api/settings/runtime",
        json={"services": {"local_comfy": {"enabled": False}}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["restart_required"] is True


def test_describe_stays_restart_required_without_a_live_switch(
    client: TestClient, settings: Settings
) -> None:
    """Describe retains its start-time switch until it implements use_enabled."""

    disabled = replace(settings, minimax_describe_enabled=False)
    client.app.state.settings = disabled
    _the_running_file(disabled)
    answer = client.patch(
        "/api/settings/runtime",
        json={"services": {"minimax_describe": {"enabled": True}}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["restart_required"] is True


def test_the_switch_of_a_service_is_never_a_restart(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The switch of a service is taken in while this Mac runs."""

    connector = client.app.state.registry.connector("minimax_image")
    monkeypatch.setattr(connector, "use_enabled", lambda enabled: None, raising=False)
    _the_running_file(settings)
    client.patch(
        "/api/settings/runtime",
        json={
            "services": {
                "minimax_image": {"enabled": True},
                "local_comfy": {"enabled": False},
            }
        },
        headers=HEAD,
    )
    request = SimpleNamespace(app=client.app)
    assert service_keys._switch_restart_required(request, "minimax_image") is False
    assert service_keys._switch_restart_required(request, "local_comfy") is True


@pytest.mark.skipif(
    host.is_windows(), reason="the key of the test goes to the keychain of the Mac"
)
def test_a_key_that_is_taken_at_once_needs_no_restart(
    client: TestClient,
    settings: Settings,
    keychain: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The key is given to the running service, and so is the switch."""

    _the_running_file(settings)
    connector = client.app.state.registry.connector("minimax_image")
    monkeypatch.setattr(connector, "use_enabled", lambda enabled: None, raising=False)
    monkeypatch.setattr(connector, "use_key", lambda key: None, raising=False)
    answer = client.put(
        "/api/settings/services/minimax_image/key",
        json={"key": KEY},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["restart_required"] is False
    assert KEY not in answer.text
