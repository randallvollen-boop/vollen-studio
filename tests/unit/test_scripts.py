"""The start and stop scripts.

The scripts are checked as they are: they are read as text, and the two
refusals that matter - a taken port and a process that is not ours - are
run for real. Nothing here starts a server, and no test reaches the
network.

What is checked here is the behaviour of the script: that it is valid
bash for the dialect of macOS, that it never listens on anything but the
loopback, that it never stops a process it cannot prove is ours, that it
never lets a key out, and that the names it reads are exactly the names
the settings write. The wording of the script is not checked.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
START = SCRIPTS / "start_studio_mac.sh"
STOP = SCRIPTS / "stop_studio_mac.sh"
RESTART = SCRIPTS / "restart_studio_mac.sh"


def _code(path):
    """The script without its comment lines: the rules apply to what runs."""
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("#") or line.startswith("#!"))


def run(script: Path, data_root: Path, **extra: str) -> subprocess.CompletedProcess:
    """Run one script against a temporary data root."""

    env = dict(os.environ)
    env["STUDIO_MAC_DATA_ROOT"] = str(data_root)
    env.update(extra)
    return subprocess.run(
        ["/bin/bash", str(script)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )


@pytest.mark.parametrize("script", [START, STOP, RESTART])
def test_the_script_is_valid_bash(script: Path) -> None:
    assert script.is_file()
    result = subprocess.run(
        ["/bin/bash", "-n", str(script)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("script", [START, STOP, RESTART])
def test_the_script_speaks_bash_3_2(script: Path) -> None:
    """The macOS system bash is 3.2: no mapfile, no arrays, no `timeout`."""

    text = _code(script)
    for forbidden in ("mapfile", "readarray", "declare -A", "local -A", "^^", "timeout "):
        assert forbidden not in text, forbidden


def test_the_start_script_refuses_a_taken_port(tmp_path: Path) -> None:
    """A port another process holds is never taken over."""

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", 0))
    except PermissionError:
        listener.close()
        pytest.skip("this sandbox does not permit loopback socket binding")
    listener.listen(1)
    port = listener.getsockname()[1]
    data_root = tmp_path / "studio-mac"
    try:
        result = run(START, data_root, STUDIO_MAC_PORT=str(port))
    finally:
        listener.close()

    assert result.returncode != 0
    assert "already in use" in result.stderr
    assert not (data_root / "runtime" / "studio-mac.pid").exists()


def test_the_stop_script_refuses_a_process_that_is_not_studio_mac(
    tmp_path: Path,
) -> None:
    """A PID that is not our uvicorn is never signalled."""

    data_root = tmp_path / "studio-mac"
    runtime = data_root / "runtime"
    runtime.mkdir(parents=True)
    victim = subprocess.Popen(["/bin/sleep", "30"])
    try:
        (runtime / "studio-mac.pid").write_text(f"{victim.pid}\n", encoding="utf-8")
        result = run(STOP, data_root)
        assert result.returncode != 0
        assert "refusing to stop it" in result.stderr
        assert victim.poll() is None
    finally:
        victim.terminate()
        try:
            victim.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - a stuck child
            victim.kill()


def test_the_stop_script_says_not_running_without_a_pid_file(tmp_path: Path) -> None:
    result = run(STOP, tmp_path / "studio-mac")
    assert result.returncode == 0
    assert result.stdout.strip() == "not running"


def test_the_stop_script_clears_a_pid_file_of_a_dead_process(tmp_path: Path) -> None:
    data_root = tmp_path / "studio-mac"
    runtime = data_root / "runtime"
    runtime.mkdir(parents=True)
    pid_file = runtime / "studio-mac.pid"
    pid_file.write_text("999999\n", encoding="utf-8")

    result = run(STOP, data_root)

    assert result.returncode == 0
    assert result.stdout.strip() == "not running"
    assert not pid_file.exists()


def test_the_start_script_keeps_the_key_out_of_everything() -> None:
    """Keys are read from the keychain and exported - never printed or written."""

    text = _code(START)
    assert "security find-generic-password -s opennanoclaw" in text
    for name in ("MINIMAX_API_KEY", "MINIMAX_IMAGE_API_KEY", "GEMINI_API_KEY",
                 "MODEL_API_KEY", "SEEDANCE_API_KEY", "XAI_API_KEY",
                 "COMFYUI_AUTH_TOKEN"):
        assert name in text
    assert 'export "$key_name=$key_value"' in text
    for line in text.splitlines():
        if "key_value" not in line:
            continue
        assert not any(word in line for word in ("echo", "printf", "note ", ">>", "tee")), line
    # The switches file carries no secrets: only STUDIO_MAC_* names are read from it.
    assert "connectors.env" in text
    assert "_API_KEY" not in text[text.index("connectors.env"):]


def test_the_start_script_binds_loopback_only() -> None:
    text = _code(START)
    assert "0.0.0.0" not in text
    assert "127.0.0.1" in text
    assert "studio_mac.app:app" in text


def test_the_start_script_reads_every_account_the_keystore_knows() -> None:
    """A key that the script does not read never reaches a clean start.

    The accounts of the services that carry a key and have no connector
    of their own are read like every other one, and they are printed
    never.
    """

    from studio_mac import keystore

    text = _code(START)
    for account in keystore.ACCOUNTS.values():
        assert account in text, account
    for line in text.splitlines():
        if "key_value" not in line:
            continue
        assert not any(word in line for word in ("echo", "printf", "note ", ">>", "tee")), line


def test_the_start_script_reads_exactly_the_names_the_settings_know() -> None:
    """The runtime file and the settings must name the same things.

    The settings may write a name the start script does not read. The
    value then never reaches a clean start: the Mac runs with the old
    value while the screen says something else. The list of the script
    and the fields of the settings must therefore be the same list.
    """

    from studio_mac.config import RUNTIME_FIELDS

    text = START.read_text(encoding="utf-8")
    start = text.index('case "$switch_name" in')
    block = text[start:text.index("esac", start)]
    names = set(re.findall(r"STUDIO_MAC_[A-Z0-9_]+", block))
    wanted = {field.name for field in RUNTIME_FIELDS}
    assert names == wanted, sorted(names ^ wanted)
