"""Health, the bootstrap payload and the error beacon.

The settings screen has its own router: ``studio_mac.api.settings``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from studio_mac import __version__
from studio_mac.api.settings import public_counts
from studio_mac.editions import filter_outcomes
from studio_mac.errors import sanitize_text
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    BootstrapResponse,
    ClientErrorBody,
    HealthResponse,
    OkResponse,
)

LOGGER = get_logger("studio_mac.api.bootstrap")

router = APIRouter()


@router.get("/api/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    db = "ok"
    try:
        request.app.state.db.execute("SELECT 1")
    except Exception:  # noqa: BLE001 - health must answer even when the db does not
        db = "degraded"
    return HealthResponse(ok=True, version=__version__, db=db)


@router.get("/api/bootstrap", response_model=BootstrapResponse)
async def bootstrap(request: Request) -> BootstrapResponse:
    """The one payload the interface reads to learn what this Mac can do."""

    app = request.app
    payload = app.state.registry.bootstrap(public_counts(app))
    # The catalog of outcomes goes with it, whole: the browser joins the
    # rows to the services that are published here. An app that was
    # built without a catalog says nothing about outcomes.
    outcomes = list(getattr(app.state, "outcomes", None) or [])
    edition = getattr(app.state, "edition", None)
    if edition is None:
        payload.outcomes = outcomes
        payload.edition = None
        return payload
    # An edition cuts the catalog down to what this Mac may offer: the
    # rows of the screens it has, and the other ways of a row that are
    # done on a service it has.
    payload.outcomes = filter_outcomes(outcomes, edition)
    payload.excluded_outcomes = excluded_outcomes(outcomes, edition)
    payload.edition = edition.public()
    return payload


def excluded_outcomes(
    outcomes: list[dict], edition: Any | None
) -> list[dict[str, Any]]:
    """The tasks this Mac's edition took away, named and nothing more.

    A task of a screen this Mac does not have is not offered. It is
    named all the same, so that the Agent can tell the operator that the
    task is not in this edition, and not that it is somewhere else.

    Only the identity of the task is published: its name and the other
    ways of saying it. No screen, no capabilities, no engines, no other
    ways of doing it on a service, and no words of the task itself: a
    task that is not here must not be made.
    """

    if edition is None:
        return []
    gone: list[dict[str, Any]] = []
    for outcome in outcomes:
        if edition.allows_screen(outcome.get("screen")):
            continue
        words = outcome.get("words")
        gone.append(
            {
                "id": str(outcome.get("id") or ""),
                "name": str(outcome.get("name") or ""),
                "words": [str(word) for word in words] if isinstance(words, list) else [],
            }
        )
    return gone


@router.post("/api/client-errors", response_model=OkResponse)
async def client_errors(payload: ClientErrorBody, request: Request) -> OkResponse:
    """Take a sanitized report from the browser."""

    message = sanitize_text(payload.message, limit=2000)
    route = sanitize_text(payload.route, limit=100)
    LOGGER.error("client error on %s: %s", route, message)
    return OkResponse(ok=True)
