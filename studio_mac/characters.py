"""The characters of one picture: the ordered list a job carries.

One place normalises the list, and every reader goes through it.

A job that says its characters in the new way is taken as it is: the
``characters`` of the request name the person and the expression they
wear, in the order the operator picked them. A job of an older client,
or one that says nothing at all, is read from its references: a picture
whose library record says it is a character is a character of the
picture, and the order of the references is the order of the characters.

The list never holds more entries than the product-wide reference ceiling.
The selected engine still decides how many of those pictures fit in a job.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from studio_mac.limits import ABSOLUTE_MAX_CHARACTERS

#: The most characters one picture may carry before the engine-specific
#: reference limit is applied.
MAX_CHARACTERS = ABSOLUTE_MAX_CHARACTERS


def _text(value: Any) -> str | None:
    """A piece of text, or nothing."""

    if isinstance(value, str):
        text = value.strip()
        return text or None
    return None


def characters_of(
    request: Mapping[str, Any] | None,
    is_character: Callable[[str], bool],
) -> list[dict[str, Any]]:
    """The characters of a job, in the order they were picked.

    ``request`` is the request of the job as it was stored. ``is_character``
    says whether a library picture is a character: the Mac looks the
    picture up in its own records and never trusts the client about it.

    Every entry is a mapping with an ``asset_id`` and, when the operator
    chose one, the ``expression`` they wear and the ``expression_id`` of
    the entry of their own list it came from.
    """

    data = request or {}
    listed: list[dict[str, Any]] = []
    for item in data.get("characters") or []:
        if not isinstance(item, Mapping):
            continue
        asset_id = _text(item.get("asset_id"))
        if not asset_id:
            continue
        listed.append({
            "asset_id": asset_id,
            "expression": _text(item.get("expression")),
            "expression_id": _text(item.get("expression_id")),
        })
        if len(listed) >= MAX_CHARACTERS:
            break
    if listed:
        return listed
    found: list[dict[str, Any]] = []
    for item in data.get("references") or []:
        if not isinstance(item, Mapping):
            continue
        asset_id = _text(item.get("asset_id"))
        if not asset_id or not is_character(asset_id):
            continue
        found.append({
            "asset_id": asset_id,
            "expression": None,
            "expression_id": None,
        })
        if len(found) >= MAX_CHARACTERS:
            break
    return found
