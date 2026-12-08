"""The refusal log: what a provider said when it declined a job.

Some providers decline a job and say why. The reason is useful to the
person who owns the studio and to nobody else, so it is written down
here and nowhere else:

* outside the checkout and outside the data folder of the studio, in the
  log folder of the system;
* readable by the operator alone - the folder is 0700 and the file 0600;
* one short line per refusal: the time, the provider, the job and the
  short code the provider named.

Nothing of the prompt and nothing of the body of the answer is written
here. Only a code that reads like a code is kept: a provider that
answers with a sentence is answered with nothing, because a sentence may
carry the prompt back.

No route of the API returns this file or its path. One route returns the
recent refusals as time, provider, code and job id (Settings > Refusals),
so the operator can see them from a phone. The
MCP server may not read it or open it.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from studio_mac import host

#: The name of the file the refusals are written to.
LOG_NAME = "refusals.log"

#: The longest provider name that is kept.
MAX_PROVIDER_CHARS = 64

#: The longest job id that is kept.
MAX_JOB_CHARS = 64

#: The longest code that is kept.
MAX_CODE_CHARS = 64

#: The permissions of the folder: the operator alone.
FOLDER_MODE = 0o700

#: The permissions of the file: the operator alone.
FILE_MODE = 0o600

#: The tool of macOS that opens a file with the editor of the system.
OPEN = "/usr/bin/open"

#: The editor of Windows.
NOTEPAD = "notepad.exe"

#: Every value in a refusal record is an identifier, never prose. This
#: deliberately excludes whitespace, slashes and URL punctuation.
_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")


def log_path() -> Path:
    """Where the refusal log of this machine is.

    The path is fixed: it is never taken from a request, never read from
    a setting and never put in an answer. It is outside the checkout and
    outside the data folder of the studio.
    """

    if host.is_windows():
        base = str(os.environ.get("LOCALAPPDATA") or "").strip()
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return root / "Vollen Studio" / "Logs" / LOG_NAME
    if host.is_macos():
        return Path.home() / "Library" / "Logs" / "Vollen Studio" / LOG_NAME
    return Path.home() / ".local" / "state" / "vollen-studio" / LOG_NAME


def opener_command(path: Path) -> list[str]:
    """The command that opens the refusal log for the operator.

    A fixed argument list: no shell, and no path that came from a
    request. The editor is the one of the system.
    """

    if host.is_windows():
        return [NOTEPAD, str(path)]
    return [OPEN, "-e", str(path)]


def _safe_token(value: Any, limit: int) -> str | None:
    """A complete short identifier, or nothing.

    Values are rejected rather than cut. A long provider sentence or URL
    must never become a plausible-looking prefix in the private log.
    """

    text = str(value or "").strip()
    if not text or len(text) > limit or not _SAFE_TOKEN.fullmatch(text):
        return None
    return text


def _lock_down(path: Path, mode: int) -> None:
    """Give the path to the operator alone, as far as the system allows."""

    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _open_append(path: Path) -> int:
    """Open the fixed log for appending without following a file symlink."""

    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
    flags |= getattr(os, "O_NOFOLLOW", 0)
    handle = os.open(path, flags, FILE_MODE)
    try:
        try:
            os.fchmod(handle, FILE_MODE)
        except (AttributeError, OSError):
            # Windows applies the creation mode as far as its filesystem
            # allows and has no useful fchmod equivalent on every build.
            pass
    except Exception:
        os.close(handle)
        raise
    return handle


def ensure_file() -> Path:
    """The refusal log, created when it is not there yet.

    The file is empty and readable by the operator alone. It is made
    before it is opened, so that the editor shows the log and not a new,
    empty document.
    """

    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=FOLDER_MODE)
    if path.parent.is_symlink():
        raise OSError("refusal log folder may not be a symlink")
    _lock_down(path.parent, FOLDER_MODE)
    if path.is_symlink():
        raise OSError("refusal log may not be a symlink")
    handle = _open_append(path)
    os.close(handle)
    return path


def append(*, provider: str, job_id: str | None, code: str | None) -> bool:
    """Write one refusal down. Whether it was written is the answer.

    The line holds the time, the provider, the job and the short code.
    Nothing else: no prompt, no body of an answer, no path. A line that
    cannot be written is not a failure of the studio: the job has
    already failed, and the operator may look in the error log.

    The only reader is :func:`recent`, which hands back the same four
    fields, each checked again.
    """

    safe_provider = _safe_token(provider, MAX_PROVIDER_CHARS)
    safe_job_id = _safe_token(job_id, MAX_JOB_CHARS)
    safe_code = _safe_token(code, MAX_CODE_CHARS)
    if safe_provider is None or safe_job_id is None or safe_code is None:
        return False
    record = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": safe_provider,
        "job_id": safe_job_id,
        "code": safe_code,
    }
    line = json.dumps(record, sort_keys=True) + "\n"
    try:
        path = ensure_file()
        handle = _open_append(path)
        try:
            os.write(handle, line.encode("utf-8"))
        finally:
            os.close(handle)
    except OSError:
        return False
    return True


def recent(limit: int = 50) -> list[dict[str, str]]:
    """The latest refusals, newest first: time, provider, code and job id.

    Every value is checked again as it is read, so a line that was not
    written by :func:`append` shows nothing.
    """

    path = log_path()
    if path.is_symlink() or not path.is_file():
        return []
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - 64 * 1024))
            tail = handle.read().decode("utf-8", "replace")
    except OSError:
        return []
    found: list[dict[str, str]] = []
    for line in reversed(tail.splitlines()):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        at = str(record.get("at") or "")
        provider = _safe_token(record.get("provider"), MAX_PROVIDER_CHARS)
        code = _safe_token(record.get("code"), MAX_CODE_CHARS)
        job_id = _safe_token(record.get("job_id"), MAX_JOB_CHARS)
        if provider is None or code is None or job_id is None or len(at) > 40:
            continue
        try:
            datetime.fromisoformat(at)
        except ValueError:
            continue
        found.append(
            {"at": at, "provider": provider, "code": code, "job_id": job_id}
        )
        if len(found) >= max(1, int(limit)):
            break
    return found
