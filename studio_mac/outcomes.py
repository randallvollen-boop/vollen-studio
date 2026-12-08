"""The catalog of outcomes: what the operator may ask for, and where it is done.

The table used to live in the browser script of the capability map. It is
data and not code, so it is read once at the start of the product and
published with the bootstrap: the browser and the studio then say the
same thing, and neither of them keeps a copy of its own.

One outcome the operator may ask for:

    id: how the outcome is named in the code.
    name: what the operator would call it.
    words: other things the operator may say.
    screen: where the outcome is done.
    choice: the choice of the screen (Edit video has two).
    mode: the mode of the screen, when it has one.
    capabilities: what a service must publish to do it.
    engines: the engines that do it, when only some of them do.
    also: another way to do it, on a service of its own.
    only: the services the screen offers for it, when it offers only some.
    not: the services the screen hides for it.
    how: what the operator is told to do.
    default: the way the outcome is done when nobody says otherwise. It
        names a way of this outcome and nothing else: it is a published
        fact, and it routes nothing yet.

The restyle of Grok is shown as Change with words, and it is named as such.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

#: The catalog the product ships with.
SHIPPED_OUTCOMES_PATH = Path(__file__).resolve().parent / "catalog" / "outcomes.json"


def _error(index: int, outcome_id: str, field: str, problem: str) -> ValueError:
    """The error of one field of one outcome: it says where the fault is."""

    where = f"outcome {index}"
    if outcome_id:
        where += f" '{outcome_id}'"
    what = f"{field} " if field else ""
    return ValueError(f"outcomes.json: {where}: {what}{problem}")


def _text(value: Any, index: int, outcome_id: str, field: str, *, required: bool = True) -> str:
    """One text of an outcome, or the fault that it is not one."""

    if value is None and not required:
        return ""
    if not isinstance(value, str) or not value.strip():
        raise _error(index, outcome_id, field, "must be a text")
    return value


def _names(value: Any, index: int, outcome_id: str, field: str, *, required: bool = True) -> list[str]:
    """A list of names of an outcome, or the fault that it is not one."""

    if value is None and not required:
        return []
    if not isinstance(value, list):
        raise _error(index, outcome_id, field, "must be a list of names")
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise _error(index, outcome_id, field, "must hold names, and no empty one")
    return value


def _default_resolves(outcome: dict[str, Any], default: str) -> bool:
    """Whether the default of an outcome is one of the ways of that outcome.

    A default names a way of its own outcome: a capability of the
    outcome, or the one other way of it - by its capability, or by the
    service and the engine it is done on. A name that belongs to another
    outcome alone resolves nothing.
    """

    capabilities = outcome.get("capabilities")
    if isinstance(capabilities, list) and default in capabilities:
        return True
    also = outcome.get("also")
    if not isinstance(also, list):
        return False
    matched = False
    for entry in also:
        if not isinstance(entry, dict):
            continue
        connector = str(entry.get("connector") or "")
        engine = str(entry.get("engine") or "")
        # Another way is named by its service and engine, and by nothing else.
        if not connector or not engine or default != f"{connector}/{engine}":
            continue
        if matched:
            # Two ways of the outcome answer to the name: it is not clear.
            return False
        matched = True
    return matched


def validate_outcomes(
    document: Any,
    *,
    known_capabilities: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Check the catalog and give it back.

    The catalog is the table the browser routes with, so it is checked
    before it is used. A fault is said with the place of the fault - the
    file, the outcome and the field - and is never carried on.

    ``known_capabilities`` are the names the product declares. It is
    ``None`` when the caller has no vocabulary to offer, and then only
    the shape of the catalog is checked.
    """

    if not isinstance(document, list):
        raise ValueError("outcomes.json: the catalog must be a list of outcomes")
    if not document:
        raise ValueError("outcomes.json: the catalog must hold at least one outcome")
    known = frozenset(known_capabilities) if known_capabilities is not None else None
    seen: dict[str, int] = {}
    for index, outcome in enumerate(document):
        if not isinstance(outcome, dict):
            raise _error(index, "", "", "must be an object")
        outcome_id = _text(outcome.get("id"), index, "", "id")
        if outcome_id in seen:
            raise _error(index, outcome_id, "id", f"is already the id of outcome {seen[outcome_id]}")
        seen[outcome_id] = index
        _text(outcome.get("name"), index, outcome_id, "name")
        _names(outcome.get("words"), index, outcome_id, "words")
        _text(outcome.get("screen"), index, outcome_id, "screen")
        _text(outcome.get("choice"), index, outcome_id, "choice", required=False)
        _text(outcome.get("mode"), index, outcome_id, "mode", required=False)
        _names(outcome.get("engines"), index, outcome_id, "engines", required=False)
        _names(outcome.get("only"), index, outcome_id, "only", required=False)
        _names(outcome.get("not"), index, outcome_id, "not", required=False)
        _text(outcome.get("how"), index, outcome_id, "how", required=False)
        capabilities = _names(outcome.get("capabilities"), index, outcome_id, "capabilities")
        if not capabilities:
            raise _error(index, outcome_id, "capabilities", "must name at least one capability")
        also = outcome.get("also", [])
        if also is None:
            also = []
        if not isinstance(also, list):
            raise _error(index, outcome_id, "also", "must be a list of other ways")
        for position, entry in enumerate(also):
            if not isinstance(entry, dict):
                raise _error(index, outcome_id, f"also[{position}]", "must be an object")
            _text(entry.get("capability"), index, outcome_id, f"also[{position}].capability")
            _text(entry.get("connector"), index, outcome_id, f"also[{position}].connector")
            _text(entry.get("engine"), index, outcome_id, f"also[{position}].engine", required=False)
            _text(entry.get("label"), index, outcome_id, f"also[{position}].label", required=False)
            _text(entry.get("how"), index, outcome_id, f"also[{position}].how", required=False)
        if known is not None:
            for name in capabilities:
                if name not in known:
                    raise _error(
                        index,
                        outcome_id,
                        "capabilities",
                        f"names '{name}', which the product does not declare",
                    )
            for position, entry in enumerate(also):
                name = str(entry.get("capability") or "")
                if name not in known:
                    raise _error(
                        index,
                        outcome_id,
                        f"also[{position}].capability",
                        f"names '{name}', which the product does not declare",
                    )
        default = _text(outcome.get("default"), index, outcome_id, "default")
        if not _default_resolves(outcome, default):
            raise _error(
                index,
                outcome_id,
                "default",
                f"names '{default}', which is not a way of this outcome",
            )
    return document


def load_outcomes(
    path: str | Path | None = None,
    *,
    known_capabilities: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Read the catalog and check it.

    The catalog is the shipped one unless another file is named. The
    module global is read when the call is made and not when the module
    is loaded, so that a test may point the product at another file.
    """

    source = Path(path) if path is not None else Path(SHIPPED_OUTCOMES_PATH)
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"outcomes.json: {source} could not be read: {exc}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"outcomes.json: {source} is not valid JSON "
            f"(line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from exc
    return validate_outcomes(document, known_capabilities=known_capabilities)
