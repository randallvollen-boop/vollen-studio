"""The Windows scripts.

The scripts are checked as they are: they are read as text. Nothing here
runs PowerShell, and no test reaches the network.

What is checked here is the behaviour of the script: that it never
listens on anything but the loopback, that it never stops a process it
cannot prove is ours, that it never lets a key out, and that the names it
reads are exactly the names the settings write. The wording of the
script is not checked.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
START = SCRIPTS / "start_vollen_studio.ps1"
STOP = SCRIPTS / "stop_vollen_studio.ps1"
RESTART = SCRIPTS / "restart_vollen_studio.ps1"
INSTALL = SCRIPTS / "install.ps1"


@pytest.mark.parametrize("script", [START, STOP, RESTART, INSTALL])
def test_the_script_is_there(script: Path) -> None:
    assert script.is_file()
    assert script.read_text(encoding="utf-8").strip()


def test_the_start_script_binds_loopback_only() -> None:
    text = START.read_text(encoding="utf-8")
    assert "0.0.0.0" not in text
    assert "127.0.0.1" in text
    assert "studio_mac.app:app" in text


def test_the_start_script_reads_only_the_names_it_knows() -> None:
    """The runtime file and the settings must name the same things.

    The settings may write a name the start script does not read. The
    value then never reaches a clean start. The list of the script and
    the fields of the settings must therefore be the same list.
    """

    from studio_mac.config import RUNTIME_FIELDS

    text = START.read_text(encoding="utf-8")
    start = text.index("$SwitchNames = @(")
    block = text[start:text.index(")", start)]
    names = set(re.findall(r"STUDIO_MAC_[A-Z0-9_]+", block))
    wanted = {field.name for field in RUNTIME_FIELDS}
    assert names == wanted, sorted(names ^ wanted)


def test_the_start_script_keeps_the_keys_out_of_everything() -> None:
    """The keys live in the Credential Manager: the script never reads them."""

    text = START.read_text(encoding="utf-8")
    assert "security find-generic-password" not in text
    assert "GEMINI_API_KEY" not in text
    assert "MINIMAX_API_KEY" not in text
    assert "MODEL_API_KEY" not in text
    assert "XAI_API_KEY" not in text
    assert "opennanoclaw" not in text


async def test_the_product_reads_the_keys_of_the_services_without_a_connector(
    settings, monkeypatch
) -> None:
    """The launcher reads no key: the product reads them itself.

    The keys of the services that carry a key and have no connector of
    their own are read as well, and they go into the environment of the
    process, where the code that may use them later finds them.
    """

    import os

    from studio_mac import advisor, host, key_services, keystore
    from studio_mac.app import _with_stored_keys

    accounts = [service.account for service in key_services.KEY_SERVICES]
    # The keys of the Advisor and of Describe are read on this machine
    # too, and they land in the environment as well.
    touched = accounts + [provider.key_env for provider in advisor.PROVIDERS.values()]
    read: list[str] = []

    async def fake_read(account):
        read.append(account)
        return f"value-of-{account}"

    monkeypatch.setattr(keystore, "read_key", fake_read)
    monkeypatch.setattr(host, "is_macos", lambda: False)
    for account in touched:
        monkeypatch.delenv(account, raising=False)
    try:
        await _with_stored_keys(settings)
        for account in accounts:
            assert account in read
            assert os.environ.get(account) == f"value-of-{account}"
    finally:
        for account in touched:
            os.environ.pop(account, None)


def test_the_stop_script_only_stops_what_it_proved() -> None:
    """The PID is stopped only after its command line has been checked."""

    text = STOP.read_text(encoding="utf-8")
    # The command line of the process is read before the process is stopped.
    assert text.index("Get-CommandLine") < text.index("Stop-Process")
    # A process that is not ours is refused, never stopped.
    assert "refusing to stop it" in text
    # No broad sweep: only the PID of the PID file is ever touched.
    assert "Get-Process -Name" not in text


def test_the_installer_never_starts_comfyui() -> None:
    text = INSTALL.read_text(encoding="utf-8")
    assert "Start-Process" not in text
    assert "python main.py" not in text
