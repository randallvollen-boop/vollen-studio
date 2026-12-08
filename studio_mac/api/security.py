"""The guard on the routes that change this Mac.

Every change this Mac makes happens under /api, so every change is
guarded. A request that does not say so is refused: it must carry the
custom header the page sends, it must come from this very origin, and
its fetch site must say that it is the same origin.

The guard also keeps the changes slow enough to be a person: one route
may make a few changes in a burst, and then it has to wait.
"""

from __future__ import annotations

import time
import ipaddress
import os
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from studio_mac.models import ErrorBody

#: The header the page sends with every change it makes.
REQUEST_HEADER = "X-Studio-Request"

#: The value the page sends with every change it makes.
REQUEST_HEADER_VALUE = "1"

#: Every route of the API. Everything that changes this Mac is under it.
API_PREFIX = "/api/"

#: The routes that hold the settings of this Mac.
SETTINGS_PREFIX = "/api/settings"

#: The words of a refusal when the request did not come from this page.
NOT_FROM_THIS_PAGE = "That change did not come from this page."

#: The words of a refusal when the request came from somewhere else.
FROM_SOMEWHERE_ELSE = "That change came from somewhere else."
HOST_NOT_ALLOWED = "That address is not allowed to read this studio."


def host_allowed(value: str) -> bool:
    """Whether a Host header names an approved browser origin."""

    try:
        host = (urlsplit(f"//{value}").hostname or "").lower()
    except ValueError:
        return False
    configured = {
        item.strip().lower().rstrip(".")
        for item in os.environ.get("STUDIO_MAC_ALLOWED_HOSTS", "").split(",")
        if item.strip()
    }
    if host in {"127.0.0.1", "localhost", "::1"} or host.endswith(".ts.net"):
        return True
    if host.rstrip(".") in configured:
        return True
    # A Tailscale address typed by hand: an address cannot be rebound the
    # way a name can, so the tailnet ranges are as safe as the loopback.
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(address in network for network in TAILNET_HOST_NETWORKS)


#: The addresses Tailscale hands out, IPv4 and IPv6.
TAILNET_HOST_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)

#: How many changes one route may make in a burst.
RATE_CAPACITY = 30

#: How fast a route earns one change back.
RATE_REFILL_PER_S = 0.5


class _Bucket:
    """A token bucket: a burst now, a slow drip after that."""

    def __init__(self, capacity: int, refill_per_s: float) -> None:
        self._capacity = float(capacity)
        self._refill = float(refill_per_s)
        self._tokens = float(capacity)
        self._stamp = time.monotonic()

    def take(self) -> bool:
        """Take one token, or say that there is none left."""

        now = time.monotonic()
        self._tokens = min(
            self._capacity, self._tokens + (now - self._stamp) * self._refill
        )
        self._stamp = now
        if self._tokens < 1.0:
            return False
        self._tokens -= 1.0
        return True


#: One bucket per route, held by the running application.
_BUCKET_STATE = "security_buckets"


def _buckets(request: Request) -> dict[str, _Bucket]:
    """The buckets of this application."""

    buckets = getattr(request.app.state, _BUCKET_STATE, None)
    if buckets is None:
        buckets = {}
        setattr(request.app.state, _BUCKET_STATE, buckets)
    return buckets


def _bucket(request: Request, route: str) -> _Bucket:
    buckets = _buckets(request)
    bucket = buckets.get(route)
    if bucket is None:
        bucket = _Bucket(RATE_CAPACITY, RATE_REFILL_PER_S)
        buckets[route] = bucket
    return bucket


def protects(path: str, method: str) -> bool:
    """Whether this request may change this Mac.

    Everything that changes this Mac is a route under /api, so the guard
    is the whole of the API that changes something: a job, a picture, a
    setting, a library, a key, a purge. Reading is free; changing is not.
    """

    if method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return False
    return path.startswith(API_PREFIX)


def is_settings_route(path: str) -> bool:
    """Whether this path belongs to the settings."""

    return path == SETTINGS_PREFIX or path.startswith(SETTINGS_PREFIX + "/")


def check_request(request: Request) -> str | None:
    """The reason this request may not change this Mac, or None."""

    headers = request.headers
    if (headers.get(REQUEST_HEADER) or "").strip() != REQUEST_HEADER_VALUE:
        return NOT_FROM_THIS_PAGE
    origin = (headers.get("origin") or "").strip()
    if origin:
        # Tailscale Serve ends TLS and forwards plain TCP, so this app sees
        # http while the phone's page is https. The host and port must match
        # exactly; the scheme may be either of the two web schemes.
        netloc = (headers.get("host") or request.url.netloc).strip().lower()
        wanted = {f"http://{netloc}", f"https://{netloc}"}
        if origin.rstrip("/").lower() not in wanted:
            return FROM_SOMEWHERE_ELSE
    site = (headers.get("sec-fetch-site") or "").strip().lower()
    if site and site != "same-origin":
        return FROM_SOMEWHERE_ELSE
    return None


def guard(request: Request) -> JSONResponse | None:
    """The refusal, when this request may not change this Mac."""

    path = request.url.path
    host = (request.headers.get("host") or request.url.netloc).strip()
    if not host_allowed(host):
        return JSONResponse(
            status_code=403,
            content=ErrorBody(code="invalid_request", message=HOST_NOT_ALLOWED).model_dump(),
        )
    if not protects(path, request.method):
        return None
    reason = check_request(request)
    if reason is not None:
        return JSONResponse(
            status_code=403,
            content=ErrorBody(code="invalid_request", message=reason).model_dump(),
        )
    route = f"{request.method.upper()} {path}"
    if not _bucket(request, route).take():
        return JSONResponse(
            status_code=429,
            content=ErrorBody(
                code="queue_full",
                message="Too many changes at once. Wait a moment, then try again.",
            ).model_dump(),
        )
    return None
