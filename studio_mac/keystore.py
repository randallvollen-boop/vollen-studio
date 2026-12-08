"""Where the keys of this product live on a machine that is not a Mac.

On a Mac the keys live in the login keychain and the ``security`` tool
of macOS does the work. On Windows they live in the Windows Credential
Manager, and the ``keyring`` package does the work.

The service name and the account names are the same on every system, so
a key keeps its name when it moves from one machine to another. The
value of a key is never printed, never logged and never returned in a
reply.

The key of a **custom provider** lives here too, under an account that
is derived from the name of the provider: ``CUSTOM_PROVIDER_<NAME>_API_KEY``.
The name of the provider is the only thing that goes into it, so a
client may not choose where a key of its own is kept.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Awaitable, Callable

from studio_mac import host
from studio_mac.key_services import KEY_SERVICES

#: The keychain service every key of this product lives under.
SERVICE = "opennanoclaw"

#: The keychain account (and environment name) of each service's key.
ACCOUNTS: dict[str, str] = {
    # A ComfyUI token uses the same secure backend as every other key.
    "local_comfy": "COMFYUI_AUTH_TOKEN",
    "minimax_describe": "MINIMAX_API_KEY",
    # One MiniMax key: the picture service uses the same one.
    "minimax_image": "MINIMAX_API_KEY",
    "gemini_image": "GEMINI_API_KEY",
    "meta_muse": "MODEL_API_KEY",
    "seedance": "SEEDANCE_API_KEY",
    "xai_grok": "XAI_API_KEY",
    "venice": "VENICE_API_KEY",
    "openai": "OPENAI_API_KEY",
    # The custom service: any service that speaks the OpenAI chat format.
    # Its key is optional, and it lives here like every other key.
    "custom_chat": "CUSTOM_CHAT_API_KEY",
    # The services that carry a key and have no connector of their own:
    # their key lives here like every other key.
    **{service.id: service.account for service in KEY_SERVICES},
}

#: The code of a key that was not there: the same number the security
#: tool of macOS gives.
NOT_FOUND = 44

#: The security tool of macOS, by absolute path.
SECURITY = "/usr/bin/security"

#: What the account of a custom provider begins with.
CUSTOM_ACCOUNT_PREFIX = "CUSTOM_PROVIDER_"

#: What the account of a custom provider ends with.
CUSTOM_ACCOUNT_SUFFIX = "_API_KEY"

#: The name a provider may have.
_PROVIDER_ID = re.compile(r"^[a-z][a-z0-9_]{1,62}$")


class KeystoreError(Exception):
    """The keystore could not do what it was asked.

    The message is the name of the failure and never the value of a key.
    """


def custom_provider_account(provider_id: str) -> str:
    """The account the key of a custom provider lives under.

    The name is derived from the name of the provider and from nothing
    else, so that a client may not put a key of its own somewhere it
    likes. Only a name that may be a provider may enter here.
    """

    name = str(provider_id or "").strip()
    if not _PROVIDER_ID.match(name):
        raise ValueError("that is not a provider name")
    return f"{CUSTOM_ACCOUNT_PREFIX}{name.upper()}{CUSTOM_ACCOUNT_SUFFIX}"


def backend() -> str:
    """The keystore this machine has.

    ``keychain`` on a Mac, ``credential-manager`` on Windows and
    ``none`` everywhere else.
    """

    if host.is_macos():
        return "keychain"
    if host.is_windows():
        return "credential-manager"
    return "none"


def _keyring() -> Any:
    """The keyring package, or None when it is not installed."""

    try:
        import keyring
    except ImportError:
        return None
    return keyring


def installed() -> bool:
    """Whether this machine can keep a key at all."""

    if host.is_macos():
        return True
    if host.is_windows():
        return _keyring() is not None
    return False


# -- the security tool of macOS ------------------------------------------------


def add_password_arguments(account: str) -> tuple[str, ...]:
    """The arguments that put a key into the keychain.

    The tool runs in its interactive mode and reads the one command that
    holds the key from its standard input (see :func:`add_password_command`),
    so the key is never an argument and never shows in the process list.

    The tool's own password prompt (``-w`` with no value) is not used: it
    keeps only the first 128 characters of what it reads, and a longer key
    (an OpenAI ``sk-proj-`` key is about 160) was saved cut short, so the
    provider refused it.
    """

    return ("-i",)


def _quoted(value: str) -> str:
    """A value as the interactive tool reads one argument: in double
    quotes, with a backslash before every backslash and double quote."""

    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def add_password_command(account: str, secret: str) -> bytes:
    """The one line the interactive tool runs to put a key into the keychain."""

    line = " ".join((
        "add-generic-password", "-U", "-s", _quoted(SERVICE),
        "-a", _quoted(account), "-w", _quoted(secret),
    ))
    return (line + "\n").encode("utf-8")


def delete_password_arguments(account: str) -> tuple[str, ...]:
    """The arguments that take a key out of the keychain."""

    return ("delete-generic-password", "-s", SERVICE, "-a", account)


def find_password_arguments(account: str) -> tuple[str, ...]:
    """The arguments that read a key out of the keychain."""

    return ("find-generic-password", "-s", SERVICE, "-a", account, "-w")


async def run_security(*arguments: str, stdin: bytes | None = None) -> int:
    """Run the security tool with a fixed argument list.

    Its output is dropped unread when it is not asked for: it may echo
    the key, and never anything worth keeping.
    """

    # In interactive mode the tool's exit code does not say whether the
    # command it read worked; a refusal is only written to its error
    # output. That output is read, never kept or logged: any of it means
    # the command failed.
    interactive = tuple(arguments) == ("-i",)
    process = await asyncio.create_subprocess_exec(
        SECURITY,
        *arguments,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE if interactive else asyncio.subprocess.DEVNULL,
    )
    try:
        _, refused = await asyncio.wait_for(process.communicate(stdin), timeout=15)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return -1
    code = process.returncode if process.returncode is not None else -1
    if interactive and refused and refused.strip():
        del refused
        return code or 1
    return code


async def read_keychain_secret(account: str) -> str | None:
    """The value the keychain holds for one account, or None.

    The value is used and forgotten: it is never logged, never written
    down and never sent back to the browser.
    """

    process = await asyncio.create_subprocess_exec(
        SECURITY,
        *find_password_arguments(account),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=10)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return None
    if process.returncode != 0:
        return None
    value = stdout.decode("utf-8", "replace").strip()
    return value or None


# -- the three public operations ------------------------------------------------


async def read_key(account: str) -> str | None:
    """The key of that account, or None when there is none.

    The value goes to the caller alone: it is never written to a log and
    never put in a reply.
    """

    if host.is_macos():
        try:
            return await read_keychain_secret(account)
        except OSError as exc:  # noqa: BLE001 - a keychain that cannot answer is empty
            raise KeystoreError(type(exc).__name__) from exc
    keyring = _keyring()
    if keyring is None:
        return None
    try:
        value = await asyncio.to_thread(keyring.get_password, SERVICE, account)
    except Exception as exc:  # noqa: BLE001 - a keystore that cannot answer is empty
        raise KeystoreError(type(exc).__name__) from exc
    if not value:
        return None
    return value


async def write_key(
    account: str,
    secret: str,
    *,
    security_runner: Callable[..., Awaitable[int]] | None = None,
) -> int:
    """Put the key of that account into the keystore.

    The code is returned: 0 is a key that was taken, 44 is a key that
    was not there.
    """

    if host.is_macos():
        # The command that holds the key comes from standard input, so the
        # key is never an argument, and it is kept whole at any length.
        payload = add_password_command(account, secret)
        try:
            runner = security_runner or run_security
            code = await runner(*add_password_arguments(account), stdin=payload)
        except OSError as exc:  # noqa: BLE001 - the tool said no
            raise KeystoreError(type(exc).__name__) from exc
        finally:
            del payload
        return code
    keyring = _keyring()
    if keyring is None:
        raise KeystoreError("keyring is not installed")
    try:
        await asyncio.to_thread(keyring.set_password, SERVICE, account, secret)
    except Exception as exc:  # noqa: BLE001 - the keystore said no
        raise KeystoreError(type(exc).__name__) from exc
    return 0


async def delete_key(
    account: str,
    *,
    security_runner: Callable[..., Awaitable[int]] | None = None,
) -> int:
    """Take the key of that account out of the keystore.

    The code is returned: 0 is a key that was taken away, 44 is a key
    that was not there.
    """

    if host.is_macos():
        try:
            runner = security_runner or run_security
            code = await runner(*delete_password_arguments(account))
        except OSError as exc:  # noqa: BLE001 - the tool said no
            raise KeystoreError(type(exc).__name__) from exc
        if code == NOT_FOUND:
            return NOT_FOUND
        return code
    keyring = _keyring()
    if keyring is None:
        raise KeystoreError("keyring is not installed")
    try:
        await asyncio.to_thread(keyring.delete_password, SERVICE, account)
    except KeyError:
        return NOT_FOUND
    except Exception as exc:  # noqa: BLE001 - the keystore said no
        raise KeystoreError(type(exc).__name__) from exc
    return 0
