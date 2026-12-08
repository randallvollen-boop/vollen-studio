"""What this machine is: the system, the data folder and the facts of it.

Every question about the operating system is asked here and answered the
same way everywhere: the data folder, the chip, the memory, the words the
interface uses for the machine it runs on.

The functions read the system when they are called and not when this
module is loaded, so that a test may ask what a Windows machine would say
without a Windows machine.

Nothing here ever prints or returns a key, and nothing here reaches the
network.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: The folder the product keeps its data in on macOS, under the home
#: folder of the operator.
MAC_DATA_FOLDER = Path("Library") / "Application Support" / "ai-stack" / "studio-mac"

#: The folder the product keeps its data in on Windows, under the local
#: application data of the operator.
WINDOWS_DATA_FOLDER = "VollenStudio"

#: The folder the product keeps its data in on Linux.
LINUX_DATA_FOLDER = Path(".local") / "share" / "vollen-studio"

#: The sysctl names that hold the facts of a Mac.
SYSCL_MEMORY = "hw.memsize"
SYSCL_CHIP = "machdep.cpu.brand_string"

#: How long the sysctl tool may take before it is given up on.
SYSCL_TIMEOUT_S = 5.0


# --------------------------------------------------------------------------
# the system
# --------------------------------------------------------------------------


def is_macos() -> bool:
    """Whether this product runs on a Mac."""

    return sys.platform == "darwin"


def is_windows() -> bool:
    """Whether this product runs on Windows."""

    return os.name == "nt" or sys.platform.startswith("win")


def is_linux() -> bool:
    """Whether this product runs on Linux."""

    return sys.platform.startswith("linux")


def os_name() -> str:
    """The name of the system: ``darwin``, ``windows`` or ``linux``."""

    if is_macos():
        return "darwin"
    if is_windows():
        return "windows"
    if is_linux():
        return "linux"
    return sys.platform or "unknown"


def platform_name() -> str:
    """The machine, as Python names it: ``arm64``, ``AMD64``, ``x86_64``."""

    try:
        machine = platform.machine()
    except Exception:  # noqa: BLE001 - a machine that cannot say is unknown
        machine = ""
    return machine or sys.platform or "unknown"


# --------------------------------------------------------------------------
# the words
# --------------------------------------------------------------------------


def device_phrase(capital: bool = False) -> str:
    """The words the interface uses for the machine it runs on.

    A Mac is a Mac; every other machine is a computer.
    """

    if is_macos():
        return "This Mac" if capital else "this Mac"
    return "This computer" if capital else "this computer"


def device_noun(capital: bool = False) -> str:
    """The name of the machine itself: ``Mac`` or ``computer``."""

    if is_macos():
        return "Mac"
    return "Computer" if capital else "computer"


def for_machine(text: str | None) -> str | None:
    """The words of a sentence that names the machine it runs on.

    A sentence that says "this Mac" says "this computer" on every other
    system, and a sentence that says "a Mac" says "a computer". Every
    other word is left alone.
    """

    if text is None:
        return None
    if is_macos():
        return text
    return (
        str(text)
        .replace("This Mac", "This computer")
        .replace("this Mac", "this computer")
        .replace("Your Mac", "Your computer")
        .replace("your Mac", "your computer")
        .replace("a Mac", "a computer")
        .replace("the Mac", "the computer")
    )


# --------------------------------------------------------------------------
# the data folder
# --------------------------------------------------------------------------


def default_data_root() -> Path:
    """Where the product keeps its data when the operator says nothing.

    macOS keeps it where it always has, under the home folder of the
    operator. Windows keeps it under the local application data of the
    operator. Linux keeps it under the data folder of the operator.
    """

    if is_windows():
        base = str(os.environ.get("LOCALAPPDATA") or "").strip()
        if base:
            return Path(base) / WINDOWS_DATA_FOLDER
        return Path.home() / "AppData" / "Local" / WINDOWS_DATA_FOLDER
    if is_macos():
        return Path.home() / MAC_DATA_FOLDER
    return Path.home() / LINUX_DATA_FOLDER


# --------------------------------------------------------------------------
# the facts of the machine
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MachineFacts:
    """What this machine is, as far as it can be asked.

    A fact that cannot be read is None: it is never guessed.
    """

    memory_bytes: int | None = None
    chip: str | None = None
    gpu: str | None = None
    gpu_vram_bytes: int | None = None

    def public(self) -> dict[str, Any]:
        """The facts, as the interface may show them."""

        return {
            "memory_bytes": self.memory_bytes,
            "chip": self.chip,
            "gpu": self.gpu,
            "gpu_vram_bytes": self.gpu_vram_bytes,
        }


def _sysctl(name: str) -> str | None:
    """One value of the sysctl tool, or None when it cannot be read."""

    tool = shutil.which("sysctl") or "/usr/sbin/sysctl"
    if not os.path.isfile(tool):
        return None
    try:
        result = subprocess.run(
            [tool, "-n", name],
            capture_output=True,
            text=True,
            timeout=SYSCL_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    value = (result.stdout or "").strip()
    return value or None


def _sysctl_memory() -> int | None:
    """The memory of a Mac, in bytes."""

    raw = _sysctl(SYSCL_MEMORY)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _psutil_memory() -> int | None:
    """The memory of any other machine, in bytes.

    ``psutil`` is installed everywhere but on a Mac. When it is not
    there, the fact is simply unknown.
    """

    try:
        import psutil
    except ImportError:
        return None
    try:
        return int(psutil.virtual_memory().total)
    except Exception:  # noqa: BLE001 - a machine that cannot say is unknown
        return None


def memory_bytes() -> int | None:
    """How much memory this machine has, in bytes."""

    if is_macos():
        return _sysctl_memory()
    return _psutil_memory()


def chip_name() -> str | None:
    """The name of the chip of this machine."""

    if is_macos():
        return _sysctl(SYSCL_CHIP)
    try:
        processor = platform.processor()
    except Exception:  # noqa: BLE001 - a machine that cannot say is unknown
        processor = ""
    if processor:
        return processor
    machine = platform_name()
    return machine or None


def machine_facts(gpu: str | None = None, gpu_vram_bytes: int | None = None) -> MachineFacts:
    """What this machine is, with the GPU that ComfyUI reported.

    The GPU is not read here: ComfyUI knows it, and the connector that
    talks to ComfyUI passes it in. The memory and the chip do not change
    while the product runs, so they are read once and kept.
    """

    memory, chip = _facts()
    return MachineFacts(
        memory_bytes=memory,
        chip=chip,
        gpu=gpu,
        gpu_vram_bytes=gpu_vram_bytes,
    )


#: The memory and the chip of this machine, by the system they were read
#: on. The key is the system, so that a test may ask what another system
#: would say.
_FACTS: dict[str, tuple[int | None, str | None]] = {}


def _facts() -> tuple[int | None, str | None]:
    """The memory and the chip of this machine, read once."""

    key = os_name()
    if key not in _FACTS:
        _FACTS[key] = (memory_bytes(), chip_name())
    return _FACTS[key]


def forget_facts() -> None:
    """Read the memory and the chip of this machine again.

    The facts of a machine do not change while the product runs. A test
    that asks what another machine would say forgets them first.
    """

    _FACTS.clear()
