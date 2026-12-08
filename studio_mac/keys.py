"""The key status of every service: is a key there, and when was it saved.

This module never holds, reads, writes or logs a key. It holds two facts
per service - ``present`` and ``saved_at`` - and nothing else.

The keys themselves live in the macOS keychain, under the service
``opennanoclaw``. The endpoints that set and remove them are written by the
person who owns the secrets; when they are done, they call
:func:`record_status` so that Settings may say when the key was saved.

The status file is a small JSON document inside the data root:

.. code-block:: json

    {"minimax_image": {"present": true, "saved_at": "2026-11-21T09:14:00+00:00"}}
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from studio_mac.key_services import KEY_ONLY_SERVICE_IDS

#: The name of the status file, inside the runtime folder of the data root.
KEY_STATUS_NAME = "key-status.json"

#: The services that may carry a key. The name is the connector id.
KEY_SERVICE_IDS: tuple[str, ...] = (
    "minimax_describe",
    "minimax_image",
    "gemini_image",
    "meta_muse",
    "seedance",
    "xai_grok",
    "venice",
    "openai",
    # The custom service: any service that speaks the OpenAI chat format.
    # Its key is optional, and it is kept like every other key.
    "custom_chat",
    # The picture service: a ComfyUI that is not on this Mac may want a
    # token. It is in the keychain like the other keys.
    "local_comfy",
    # The services that carry a key and have no connector of their own.
    *KEY_ONLY_SERVICE_IDS,
)


def status_path(data_root: Path) -> Path:
    """Where the key status is kept."""

    return Path(data_root) / "runtime" / KEY_STATUS_NAME


def read_statuses(data_root: Path) -> dict[str, dict[str, Any]]:
    """The status of every key this Mac knows.

    A damaged file is not a failure: it means that no key was saved through
    Settings, and the services fall back to what they found at start-up.
    """

    try:
        text = status_path(data_root).read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        document = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(document, Mapping):
        return {}
    found: dict[str, dict[str, Any]] = {}
    for service_id, entry in document.items():
        if not isinstance(entry, Mapping):
            continue
        present = entry.get("present")
        saved_at = entry.get("saved_at")
        found[str(service_id)] = {
            "present": bool(present),
            "saved_at": str(saved_at) if isinstance(saved_at, str) and saved_at else None,
        }
    return found


def record_status(
    data_root: Path,
    service_id: str,
    *,
    present: bool,
    saved_at: str | None = None,
) -> dict[str, Any]:
    """Note that a key was saved or removed.

    The person who writes the key endpoints calls this after the keychain
    has answered. Only the two facts are kept.
    """

    statuses = read_statuses(data_root)
    statuses[service_id] = {"present": bool(present), "saved_at": saved_at or None}
    path = status_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    document = json.dumps(statuses, indent=2, sort_keys=True) + "\n"
    from studio_mac.config import atomic_write

    atomic_write(path, document, mode=0o600)
    return statuses[service_id]
