"""The edition of this Mac: the services and the screens it has.

An edition is a file the operator names at the start of the product:
``STUDIO_MAC_EDITION=/path/to/edition.json``. It says which services
this Mac may use, which screens it shows and which screen it opens on.
A Mac with no edition file is the whole product: nothing is taken away
and nothing is added.

The file holds exactly three fields:

    services: the services this Mac may use.
    screens: the screens this Mac shows, in the order they are in.
    start_screen: the screen this Mac opens on.

Every name is checked before the product starts. A service that this
product cannot construct, a screen that this product does not have, a
name that is there twice and a start screen that is not one of the
screens are all refused, and the refusal says what is wrong with the
file. A file that is not exactly right is never started with: the
product stops, and the operator reads why.

The edition is an allowance, not a switch. A service that the edition
allows but that the operator has switched off stays off, and the
switches, the keys and the preferences of the operator are never
written by an edition.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


#: The screens of the page that no server-side list names: the admin
#: screen, the recipe screen, the setup, the tool list and the
#: tutorial. The browser declares every screen of the page in its own
#: file under ``studio_mac/web``, as ``StudioMac.screens['#<id>']``.
#: The two server-side lists that name screens - the routes of the
#: tools in ``registry.py`` and the routes the Agent may open in
#: ``api/agent.py`` - are read as well, and this constant is the rest.
BROWSER_SCREEN_IDS: frozenset[str] = frozenset(
    {
        "admin",
        "recipe",
        "setup",
        "tools",
        "tutorial",
    }
)


def _screen_id(value: Any) -> str:
    """The name of a screen, without the ``#`` the address carries."""

    return str(value or "").strip().lstrip("#").strip()


@dataclass(frozen=True, slots=True)
class Edition:
    """The services and the screens one Mac has.

    The value is frozen: an edition is read once, at the start of the
    product, and it never changes while the product runs.
    """

    #: The services this Mac may use.
    services: tuple[str, ...]
    #: The screens this Mac shows, in the order they are in.
    screens: tuple[str, ...]
    #: The screen this Mac opens on.
    start_screen: str

    def allows_service(self, service_id: Any) -> bool:
        """Whether this Mac may use that service."""

        return str(service_id or "") in self.services

    def allows_screen(self, screen_id: Any) -> bool:
        """Whether this Mac shows that screen.

        The address of a screen may carry its ``#``: both forms name
        the same screen.
        """

        return _screen_id(screen_id) in self.screens

    def public(self) -> dict[str, Any]:
        """The edition as the browser reads it."""

        return {
            "services": list(self.services),
            "screens": list(self.screens),
            "start_screen": self.start_screen,
        }


# --------------------------------------------------------------------------
# the names this product knows
# --------------------------------------------------------------------------


def known_service_ids() -> frozenset[str]:
    """The services this product may construct.

    The set is read from the two places that name them: the factory
    plan of the application and the providers that are described by
    data. A service that this Mac has not built yet - the clip tools
    while this Mac has no ffmpeg - is one of them, and an edition may
    name it.

    The application is imported here and not at the top: it imports this
    module, and the two would not load.
    """

    from studio_mac import app as app_module
    from studio_mac import providers as providers_module

    names = set(app_module.connector_service_ids())
    names.update(
        definition.id for definition in providers_module.load_shipped_definitions()
    )
    return frozenset(names)


def known_screen_ids() -> frozenset[str]:
    """The screens this product has.

    They are read from the places that name them: the routes of the
    tools in ``registry.py``, the routes the Agent may open in
    ``api/agent.py`` and the constant of the screens that no
    server-side list names.
    """

    from studio_mac import registry
    from studio_mac.api import agent

    names = {_screen_id(definition.route) for definition in registry.TOOL_CATALOG}
    names.update(_screen_id(route) for route in agent.AGENT_ROUTES)
    names.update(BROWSER_SCREEN_IDS)
    return frozenset(name for name in names if name)


# --------------------------------------------------------------------------
# the file
# --------------------------------------------------------------------------


def _names(value: Any, field: str, source: Path) -> list[str]:
    """The names of one field of an edition, or the fault that it is not."""

    if not isinstance(value, list):
        raise ValueError(f"edition: {source} must hold a list of names in {field}")
    found: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(
                f"edition: {source} must hold names in {field}, and no empty one"
            )
        name = item.strip()
        if name.startswith("#"):
            raise ValueError(
                f"edition: {source} names '{name}' in {field} with a '#': "
                "the names are written without one"
            )
        if name in found:
            raise ValueError(f"edition: {source} names '{name}' twice in {field}")
        found.append(name)
    return found


def _edition_of(document: Any, source: Path) -> Edition:
    """The edition of one document, or the fault that it is not one."""

    if not isinstance(document, dict):
        raise ValueError(f"edition: {source} must hold an object")
    fields = {str(name) for name in document}
    wanted = {"services", "screens", "start_screen"}
    extra = sorted(fields - wanted)
    missing = sorted(wanted - fields)
    if extra:
        raise ValueError(
            f"edition: {source} holds fields the product does not know: "
            f"{', '.join(extra)}"
        )
    if missing:
        raise ValueError(
            f"edition: {source} is missing: {', '.join(missing)}"
        )
    services = _names(document["services"], "services", source)
    screens = _names(document["screens"], "screens", source)
    start = document["start_screen"]
    if not isinstance(start, str) or not start.strip():
        raise ValueError(f"edition: {source} must name a start screen")
    start_screen = start.strip()
    if start_screen.startswith("#"):
        raise ValueError(
            f"edition: {source} names the start screen '{start_screen}' with a '#': "
            "the names are written without one"
        )
    known_services = known_service_ids()
    for service_id in services:
        if service_id not in known_services:
            raise ValueError(
                f"edition: {source} names the service '{service_id}', "
                "which this product cannot construct"
            )
    known_screens = known_screen_ids()
    for screen_id in screens:
        if screen_id not in known_screens:
            raise ValueError(
                f"edition: {source} names the screen '{screen_id}', "
                "which this product does not have"
            )
    if start_screen not in screens:
        raise ValueError(
            f"edition: {source} starts on the screen '{start_screen}', "
            "which it does not have among its screens"
        )
    return Edition(
        services=tuple(services),
        screens=tuple(screens),
        start_screen=start_screen,
    )


def load_edition(path: str | Path | None) -> Edition | None:
    """The edition of this Mac, or None when it has none.

    The file is read and checked here, at the start of the product, so
    that a file that is not exactly right is never started with. Every
    fault is a ``ValueError`` whose message says what is wrong with the
    file.
    """

    name = str(path or "").strip()
    if not name:
        return None
    source = Path(name).expanduser()
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"edition: {source} could not be read: {exc}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"edition: {source} is not valid JSON "
            f"(line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from exc
    return _edition_of(document, source)


# --------------------------------------------------------------------------
# the catalog of outcomes
# --------------------------------------------------------------------------


def filter_outcomes(
    outcomes: Sequence[Mapping[str, Any]], edition: Edition | None
) -> list[dict[str, Any]]:
    """The outcomes this Mac may offer.

    An outcome is kept when the screen of it is one of the screens of
    the edition. The other ways of an outcome - the ones that are done
    on a service of their own - are kept when that service is one of
    the services of the edition: a way that is done on a service this
    Mac does not have is not offered.

    The catalog itself is never written to: the rows that are kept are
    the rows of the catalog, and a row that loses a way of its own is
    a new row.
    """

    if edition is None:
        return [dict(outcome) for outcome in outcomes]
    kept: list[dict[str, Any]] = []
    for outcome in outcomes:
        if not edition.allows_screen(outcome.get("screen")):
            continue
        also = outcome.get("also")
        if not isinstance(also, list) or not also:
            kept.append(dict(outcome))
            continue
        allowed = [
            entry
            for entry in also
            if isinstance(entry, dict)
            and edition.allows_service(str(entry.get("connector") or ""))
        ]
        if len(allowed) == len(also):
            kept.append(dict(outcome))
            continue
        row = dict(outcome)
        if allowed:
            row["also"] = allowed
        else:
            row.pop("also", None)
        kept.append(row)
    return kept


def allowed_services(edition: Edition | None) -> frozenset[str] | None:
    """The services of an edition, or None when there is no edition.

    None means "no edition": everything is allowed, and nothing is
    filtered.
    """

    if edition is None:
        return None
    return frozenset(edition.services)


def allowed_screens(edition: Edition | None) -> frozenset[str] | None:
    """The screens of an edition, or None when there is no edition."""

    if edition is None:
        return None
    return frozenset(edition.screens)


# --------------------------------------------------------------------------
# the guard of the write endpoints
# --------------------------------------------------------------------------


def guard_service(app: Any, service_id: str | None) -> None:
    """Refuse a change to a service that is not part of this edition.

    Called before anything is written, before a key is touched and before
    any request leaves this Mac. No edition: nothing is refused.
    ``service_id`` None means "a custom provider", which an edition never
    includes (an edition names only services Studio ships).
    """

    edition = getattr(getattr(app, "state", None), "edition", None)
    if edition is None:
        return
    if service_id is not None and edition.allows_service(str(service_id)):
        return
    from studio_mac.errors import StudioMacError  # noqa: PLC0415 - avoid a cycle

    raise StudioMacError(
        "invalid_request",
        "Not part of this edition.",
        status=400,
        field=str(service_id or "provider"),
    )
