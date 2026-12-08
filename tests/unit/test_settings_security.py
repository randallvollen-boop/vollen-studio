"""The guard on the routes that change this Mac.

A change must come from the page this Mac served: the custom header, the
same origin and the same fetch site. And one route may not make changes
without a pause.

Every change this Mac makes is a route under /api, so every one of them
is guarded. The tests below walk the routes of the app and prove it.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from studio_mac.api import security as security_api

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The origin of the page the test client talks to.
ORIGIN = {"Origin": "http://testserver", "X-Studio-Request": "1"}

#: The methods that change something.
MUTATING = ("POST", "PUT", "PATCH", "DELETE")

#: The name that stands in for the part of a path that is a name.
PLACEHOLDER = "no-such-thing"


def mutating_routes(app) -> list[tuple[str, str]]:
    """Every route of the app that changes something under /api."""

    found: list[tuple[str, str]] = []
    for route in app.routes:
        path = str(getattr(route, "path", "") or "")
        if not path.startswith("/api/"):
            continue
        for method in getattr(route, "methods", None) or ():
            if str(method).upper() in MUTATING:
                found.append((str(method).upper(), path))
    return sorted(found)


def path_of(template: str) -> str:
    """The path of a route, with the names in it filled in.

    The name is one that is not there: the route is reached, and it
    answers that it knows nothing of that name.
    """

    return re.sub(r"\{[^}]+\}", PLACEHOLDER, template)


def body_of(response) -> dict:
    """The answer of the Mac, when it is a JSON one."""

    if "application/json" not in (response.headers.get("content-type") or ""):
        return {}
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def test_reading_the_settings_needs_no_mark(client: TestClient) -> None:
    with TestClient(client.app) as unmarked:
        assert unmarked.get("/api/settings").status_code == 200
        assert unmarked.get("/api/preferences").status_code == 200


def test_a_tailscale_serve_host_may_read(client: TestClient) -> None:
    response = client.get("/api/settings", headers={"Host": "mac.tailnet.ts.net"})
    assert response.status_code == 200


def test_an_unlisted_host_may_not_even_read(client: TestClient) -> None:
    response = client.get("/api/settings", headers={"Host": "rebind.example"})
    assert response.status_code == 403


def test_a_change_without_the_mark_is_refused(client: TestClient) -> None:
    bare = TestClient(client.app)
    response = bare.put("/api/preferences", json={"advisor": {"enabled": False}})
    assert response.status_code == 403
    assert response.json()["code"] == "invalid_request"
    assert response.json()["message"] == security_api.NOT_FROM_THIS_PAGE


def test_a_change_with_the_mark_is_allowed(client: TestClient) -> None:
    response = client.put(
        "/api/preferences", json={"advisor": {"enabled": False}}, headers=HEAD
    )
    assert response.status_code == 200


def test_a_change_from_another_origin_is_refused(client: TestClient) -> None:
    headers = {"Origin": "http://somewhere-else.example", "X-Studio-Request": "1"}
    response = client.put(
        "/api/preferences", json={"advisor": {"enabled": False}}, headers=headers
    )
    assert response.status_code == 403


def test_a_change_from_this_origin_is_allowed(client: TestClient) -> None:
    response = client.put(
        "/api/preferences", json={"advisor": {"enabled": False}}, headers=ORIGIN
    )
    assert response.status_code == 200


def test_a_change_from_another_site_is_refused(client: TestClient) -> None:
    headers = dict(HEAD)
    headers["Sec-Fetch-Site"] = "cross-site"
    response = client.put(
        "/api/preferences", json={"advisor": {"enabled": False}}, headers=headers
    )
    assert response.status_code == 403


def test_a_change_from_this_site_is_allowed(client: TestClient) -> None:
    headers = dict(HEAD)
    headers["Sec-Fetch-Site"] = "same-origin"
    response = client.put(
        "/api/preferences", json={"advisor": {"enabled": False}}, headers=headers
    )
    assert response.status_code == 200


def test_the_settings_routes_are_guarded_too(client: TestClient) -> None:
    bare = TestClient(client.app)
    assert bare.patch("/api/settings/runtime", json={"limits": {}}).status_code == 403
    assert bare.post("/api/settings/restart", json={}).status_code == 403
    assert bare.post("/api/settings/logs/clear", json={}).status_code == 403


def test_too_many_changes_at_once_are_refused(client: TestClient) -> None:
    refused = 0
    for _ in range(80):
        response = client.put(
            "/api/preferences", json={"advisor": {"enabled": False}}, headers=HEAD
        )
        if response.status_code == 429:
            refused += 1
            break
    assert refused == 1


# --------------------------------------------------------------------------
# every route that changes something
# --------------------------------------------------------------------------


def test_every_change_under_api_is_refused_without_the_mark(
    client: TestClient,
) -> None:
    """Every route that changes this Mac asks for the mark of the page.

    The walk is over the routes the app itself publishes, so a route that
    is added later is guarded without anyone remembering to guard it.
    """

    routes = mutating_routes(client.app)
    assert routes, "the app publishes no route that changes something"
    bare = TestClient(client.app)
    for method, template in routes:
        response = bare.request(method, path_of(template), json={})
        assert response.status_code == 403, (method, template, response.text)
        body = body_of(response)
        assert body.get("code") == "invalid_request", (method, template)
        assert body.get("message") == security_api.NOT_FROM_THIS_PAGE, (method, template)


def test_every_change_under_api_is_allowed_with_the_mark(
    client: TestClient, monkeypatch, tmp_path: Path
) -> None:
    """With the mark, the route itself answers - not the guard.

    The routes that would act on this Mac are made harmless first: the
    restart finds no script to run, the key of a service is not taken
    out of the keychain of the operator, and the refusal log is neither
    created in the operator's log folder nor opened in their editor.
    """

    from studio_mac import refusal_log
    from studio_mac.api import service_keys as service_keys_api
    from studio_mac.api import settings as settings_api

    monkeypatch.setattr(settings_api, "RESTART_SCRIPT", Path("/no/such/script"))
    monkeypatch.setattr(service_keys_api, "SECURITY", "/usr/bin/false")
    monkeypatch.setattr(refusal_log, "log_path", lambda: tmp_path / "refusals.log")
    monkeypatch.setattr(refusal_log, "opener_command", lambda path: ["/usr/bin/true"])

    routes = mutating_routes(client.app)
    assert routes, "the app publishes no route that changes something"
    for method, template in routes:
        response = client.request(method, path_of(template), json={})
        refused = (
            response.status_code == 403
            and body_of(response).get("message") == security_api.NOT_FROM_THIS_PAGE
        )
        assert not refused, (method, template, response.text)


def test_every_change_under_api_is_refused_from_another_origin(
    client: TestClient,
) -> None:
    """The mark is not enough: the request must come from this origin."""

    routes = mutating_routes(client.app)
    assert routes, "the app publishes no route that changes something"
    for method, template in routes:
        response = client.request(
            method,
            path_of(template),
            json={},
            headers={"Origin": "http://somewhere-else.example"},
        )
        assert response.status_code == 403, (method, template, response.text)
        body = body_of(response)
        assert body.get("code") == "invalid_request", (method, template)
        assert body.get("message") == security_api.FROM_SOMEWHERE_ELSE, (method, template)
