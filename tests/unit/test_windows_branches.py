"""The branches of Windows, without a Windows machine.

The product runs on a Mac and on a Windows computer, and the two do not
share their keystore, their data folder or the way they say how much
memory they have. These tests ask what the Windows branch would do, by
saying that this machine is a Windows computer: no Windows, no keychain
and no ComfyUI is needed.
"""

from __future__ import annotations

import os
import sys

import pytest
from fastapi.testclient import TestClient

from studio_mac import advisor, host, keystore
from studio_mac.api import service_keys
from studio_mac.app import _with_stored_keys
from studio_mac.config import Settings
from studio_mac.connectors.local_comfy import GpuFacts, _gpu_of
from studio_mac.models import SystemPublic

HEADERS = {"X-Studio-Request": "1"}
KEY = "s" + "k-windows-0123456789abcdef"


@pytest.fixture
def windows(monkeypatch):
    """This machine is a Windows computer."""

    monkeypatch.setattr(sys, "platform", "win32")
    host.forget_facts()
    yield
    host.forget_facts()


@pytest.fixture
def mac(monkeypatch):
    """This machine is a Mac."""

    monkeypatch.setattr(sys, "platform", "darwin")
    host.forget_facts()
    yield
    host.forget_facts()


# --------------------------------------------------------------------------
# the data folder
# --------------------------------------------------------------------------


def test_the_data_folder_of_a_mac_is_where_it_has_always_been(mac) -> None:
    root = host.default_data_root()
    assert root.parts[-4:] == ("Library", "Application Support", "ai-stack", "studio-mac")
    assert root.parents[3] == host.Path.home()


def test_the_data_folder_of_a_windows_computer_is_the_local_app_data(
    windows, monkeypatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\Someone\AppData\Local")
    root = host.default_data_root()
    assert root.name == "VollenStudio"
    assert root.parent == host.Path(r"C:\Users\Someone\AppData\Local")


def test_the_data_folder_of_a_windows_computer_without_the_variable(
    windows, monkeypatch
) -> None:
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    root = host.default_data_root()
    assert root.name == "VollenStudio"
    assert root.parent.name == "Local"


def test_the_operator_may_name_the_data_folder_on_every_system(
    windows, monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("STUDIO_MAC_DATA_ROOT", str(tmp_path / "studio"))
    settings = Settings.from_env(dict(os.environ))
    assert settings.data_root == tmp_path / "studio"


def test_the_settings_of_a_windows_computer_use_the_windows_folder(
    windows, monkeypatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\Someone\AppData\Local")
    monkeypatch.delenv("STUDIO_MAC_DATA_ROOT", raising=False)
    settings = Settings.from_env(dict(os.environ))
    assert settings.data_root.name == "VollenStudio"


# --------------------------------------------------------------------------
# the keystore
# --------------------------------------------------------------------------


def test_the_keystore_of_a_mac_is_the_keychain(mac) -> None:
    assert keystore.backend() == "keychain"


def test_the_keystore_of_a_windows_computer_is_the_credential_manager(
    windows,
) -> None:
    assert keystore.backend() == "credential-manager"


def test_the_service_and_the_account_names_are_the_same_on_every_system() -> None:
    assert keystore.SERVICE == "opennanoclaw"
    assert keystore.ACCOUNTS["gemini_image"] == "GEMINI_API_KEY"
    assert keystore.ACCOUNTS["meta_muse"] == "MODEL_API_KEY"
    assert keystore.ACCOUNTS["xai_grok"] == "XAI_API_KEY"
    assert service_keys.KEYCHAIN_SERVICE == keystore.SERVICE
    assert service_keys.ACCOUNTS == keystore.ACCOUNTS


def test_a_key_saved_on_a_windows_computer_goes_into_the_credential_manager(
    windows, client: TestClient, monkeypatch
) -> None:
    """The Windows branch writes the key with the keyring package."""

    seen: list[tuple[str, str, str]] = []

    async def fake_write(account: str, secret: str) -> int:
        seen.append(("write", account, secret))
        return 0

    async def fake_delete(account: str) -> int:
        seen.append(("delete", account, ""))
        return 0

    monkeypatch.setattr(keystore, "write_key", fake_write)
    monkeypatch.setattr(keystore, "delete_key", fake_delete)

    response = client.put(
        "/api/settings/services/gemini_image/key", json={"key": KEY}, headers=HEADERS
    )
    assert response.status_code == 200
    assert response.json()["present"] is True
    assert KEY not in response.text
    assert seen == [("write", "GEMINI_API_KEY", KEY)]

    answer = client.delete(
        "/api/settings/services/gemini_image/key", headers=HEADERS
    )
    assert answer.status_code == 200
    assert answer.json()["present"] is False
    assert seen[-1] == ("delete", "GEMINI_API_KEY", "")
    os.environ.pop("GEMINI_API_KEY", None)


def test_a_windows_computer_that_cannot_save_the_key_says_so(
    windows, client: TestClient, monkeypatch
) -> None:
    async def refuse(account: str, secret: str) -> int:
        raise keystore.KeystoreError("NoKeyringError")

    monkeypatch.setattr(keystore, "write_key", refuse)

    response = client.put(
        "/api/settings/services/gemini_image/key", json={"key": KEY}, headers=HEADERS
    )
    assert response.status_code == 502
    assert response.json()["code"] == "internal_error"
    assert KEY not in response.text


@pytest.mark.asyncio
async def test_windows_stored_key_is_available_to_advisor_and_describe(
    windows, settings, monkeypatch
) -> None:
    """The curated text providers see keys loaded from Credential Manager."""

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    async def fake_read(account: str) -> str | None:
        return KEY if account == "OPENAI_API_KEY" else None

    monkeypatch.setattr(keystore, "read_key", fake_read)

    try:
        await _with_stored_keys(settings)
        assert advisor.api_key("openai") == KEY
    finally:
        # The product keeps the key for its process lifetime. This test
        # shares a process with other key-absence tests, so its fake does
        # not outlive this case.
        os.environ.pop("OPENAI_API_KEY", None)


def test_a_mac_still_uses_the_security_tool(mac, client: TestClient, monkeypatch) -> None:
    """The macOS branch is untouched: the tool, the arguments, the stdin."""

    seen: list[dict] = []

    async def fake_security(*arguments: str, stdin: bytes | None = None) -> int:
        seen.append({"argv": list(arguments), "stdin": stdin})
        return 0

    monkeypatch.setattr(service_keys, "_security", fake_security)

    response = client.put(
        "/api/settings/services/gemini_image/key", json={"key": KEY}, headers=HEADERS
    )
    assert response.status_code == 200
    call = seen[0]
    assert call["argv"] == ["-i"]
    assert KEY not in " ".join(call["argv"])
    assert call["stdin"] == (
        'add-generic-password -U -s "opennanoclaw" -a "GEMINI_API_KEY" -w "'
        + KEY + '"\n'
    ).encode()
    os.environ.pop("GEMINI_API_KEY", None)


# --------------------------------------------------------------------------
# the facts of the machine
# --------------------------------------------------------------------------


def test_a_mac_reads_its_memory_and_its_chip_from_sysctl(mac, monkeypatch) -> None:
    asked: list[str] = []

    def fake_sysctl(name: str) -> str | None:
        asked.append(name)
        if name == host.SYSCL_MEMORY:
            return "34359738368"
        if name == host.SYSCL_CHIP:
            return "Apple M4"
        return None

    monkeypatch.setattr(host, "_sysctl", fake_sysctl)

    assert host.memory_bytes() == 34359738368
    assert host.chip_name() == "Apple M4"
    assert host.SYSCL_MEMORY in asked
    assert host.SYSCL_CHIP in asked


def test_a_windows_computer_reads_its_memory_and_its_chip_from_python(
    windows, monkeypatch
) -> None:
    monkeypatch.setattr(host, "_psutil_memory", lambda: 34359738368)
    monkeypatch.setattr(host.platform, "processor", lambda: "Snapdragon X Elite")
    monkeypatch.setattr(host.platform, "machine", lambda: "ARM64")

    assert host.memory_bytes() == 34359738368
    assert host.chip_name() == "Snapdragon X Elite"


def test_a_windows_computer_falls_back_to_the_machine_name(
    windows, monkeypatch
) -> None:
    monkeypatch.setattr(host, "_psutil_memory", lambda: None)
    monkeypatch.setattr(host.platform, "processor", lambda: "")
    monkeypatch.setattr(host.platform, "machine", lambda: "AMD64")

    assert host.memory_bytes() is None
    assert host.chip_name() == "AMD64"


def test_the_facts_of_a_machine_are_read_once(windows, monkeypatch) -> None:
    calls: list[int] = []

    def fake_memory() -> int | None:
        calls.append(1)
        return 1024

    monkeypatch.setattr(host, "_psutil_memory", fake_memory)
    monkeypatch.setattr(host, "chip_name", lambda: "A chip")

    first = host.machine_facts()
    second = host.machine_facts()
    assert first.memory_bytes == 1024
    assert second.memory_bytes == 1024
    assert len(calls) == 1


def test_the_device_of_comfyui_is_read_from_its_own_answer() -> None:
    answer = {
        "devices": [
            {"name": "NVIDIA GeForce RTX 5090", "vram_total": 34359738368,
             "vram_free": 32000000000, "type": "cuda"}
        ]
    }
    gpu = _gpu_of(answer)
    assert gpu.name == "NVIDIA GeForce RTX 5090"
    assert gpu.vram_total_bytes == 34359738368
    assert gpu.vram_free_bytes == 32000000000


def test_a_comfyui_that_says_nothing_leaves_the_device_empty() -> None:
    assert _gpu_of({}) == GpuFacts()
    assert _gpu_of({"devices": []}) == GpuFacts()
    assert _gpu_of(None) == GpuFacts()
    assert _gpu_of({"devices": "nonsense"}) == GpuFacts()


def test_the_machine_facts_carry_the_device_of_comfyui(windows, monkeypatch) -> None:
    monkeypatch.setattr(host, "_psutil_memory", lambda: 1024)
    monkeypatch.setattr(host, "chip_name", lambda: "A chip")
    facts = host.machine_facts(gpu="A GPU", gpu_vram_bytes=2048)
    assert facts.gpu == "A GPU"
    assert facts.gpu_vram_bytes == 2048
    assert facts.public()["chip"] == "A chip"


# --------------------------------------------------------------------------
# the words
# --------------------------------------------------------------------------


def test_a_mac_says_this_mac(mac) -> None:
    assert host.device_phrase() == "this Mac"
    assert host.device_phrase(capital=True) == "This Mac"
    assert host.device_noun() == "Mac"


def test_a_windows_computer_says_this_computer(windows) -> None:
    assert host.device_phrase() == "this computer"
    assert host.device_phrase(capital=True) == "This computer"
    assert host.device_noun() == "computer"


def test_the_words_of_a_sentence_follow_the_machine(mac) -> None:
    text = "Not proven on this Mac yet"
    assert host.for_machine(text) == text
    assert host.for_machine("Needs a Mac with 128 GB of memory.") == (
        "Needs a Mac with 128 GB of memory."
    )


def test_the_words_of_a_sentence_on_a_windows_computer(windows) -> None:
    assert host.for_machine("Not proven on this Mac yet") == (
        "Not proven on this computer yet"
    )
    assert host.for_machine("Needs a Mac with 128 GB of memory.") == (
        "Needs a computer with 128 GB of memory."
    )


# --------------------------------------------------------------------------
# the bootstrap
# --------------------------------------------------------------------------


def test_the_bootstrap_says_which_system_this_is(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()
    system = body["system"]
    assert system["os"] in {"darwin", "windows", "linux"}
    assert system["platform"]
    assert set(system) >= {"os", "platform", "memory_bytes", "chip", "gpu"}


def test_the_bootstrap_says_windows_when_this_is_a_windows_computer(
    windows, client: TestClient
) -> None:
    body = client.get("/api/bootstrap").json()
    assert body["system"]["os"] == "windows"


def test_the_system_payload_carries_nothing_that_may_not_be_published(
    client: TestClient,
) -> None:
    """The new names of the machine are the only names it may carry."""

    system = client.get("/api/bootstrap").json()["system"]
    assert set(system) == {
        "comfyui",
        "disk_free_bytes",
        "data_root_label",
        "os",
        "platform",
        "memory_bytes",
        "chip",
        "gpu",
        "gpu_vram_bytes",
    }


def test_the_system_model_keeps_its_old_shape() -> None:
    """The three names it always had are still there."""

    system = SystemPublic(comfyui="ok", disk_free_bytes=1, data_root_label="x")
    assert system.os == "darwin"
    assert system.memory_bytes is None
