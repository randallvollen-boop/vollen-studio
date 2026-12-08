"""The About page: what this Mac is running, and how to support it.

The shape of the answer, the links that are not shown, the two licence
texts and the version that falls back are all checked here.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio_mac import about

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent


def test_about_shape(client: TestClient) -> None:
    response = client.get("/api/about")
    assert response.status_code == 200
    body = response.json()

    assert {"app", "version", "schema"} <= set(body)
    assert isinstance(body["app"], str) and body["app"]
    assert isinstance(body["version"], str) and body["version"]
    assert isinstance(body["schema"], int)

    licence = body["licence"]
    assert set(licence) == {"summary", "files", "commercial_contact"}
    assert licence["files"] == ["LICENSE", "LICENSE-TRIAL"]
    assert "PolyForm" in licence["summary"]
    assert licence["commercial_contact"] == about.LICENSING_CONTACT


def test_about_donate_links(client: TestClient) -> None:
    body = client.get("/api/about").json()
    donate = body["donate"]

    assert donate == [
        {"label": "Ko-fi", "url": about.KOFI_URL},
        {"label": "PayPal", "url": about.PAYPAL_URL},
    ]
    for entry in donate:
        assert entry["url"].startswith("https://")


def test_an_empty_link_is_not_shown(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        about,
        "DONATE_LINKS",
        [("PayPal", about.PAYPAL_URL), ("Ko-fi", ""), ("Empty", "   ")],
    )
    body = client.get("/api/about").json()

    assert body["donate"] == [{"label": "PayPal", "url": about.PAYPAL_URL}]


def test_an_empty_contact_says_it_is_coming(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(about, "LICENSING_CONTACT", "")
    body = client.get("/api/about").json()

    assert body["licence"]["commercial_contact"] == "Licensing contact coming soon"


def test_the_qr_is_carried_but_may_be_empty(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = client.get("/api/about").json()
    assert body["qr"] == about.DONATE_QR

    monkeypatch.setattr(about, "DONATE_QR", "")
    body = client.get("/api/about").json()
    assert body["qr"] == ""


def test_the_licence_texts_are_served_as_plain_text(client: TestClient) -> None:
    for path, name in (
        ("/about/licence", "LICENSE"),
        ("/about/licence-trial", "LICENSE-TRIAL"),
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/plain")
        assert "PolyForm" in response.text
        assert response.text == (PROJECT_DIR / name).read_text(encoding="utf-8")


def test_the_version_is_the_short_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    about.version.cache_clear()

    class _Finished:
        returncode = 0
        stdout = "abc1234\n"

    monkeypatch.setattr(
        about.subprocess, "run", lambda *args, **kwargs: _Finished()
    )
    assert about.version() == "abc1234"
    about.version.cache_clear()


def test_the_version_falls_back_to_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    about.version.cache_clear()

    def broken(*args: object, **kwargs: object):
        raise OSError("there is no git on this Mac")

    monkeypatch.setattr(about.subprocess, "run", broken)
    assert about.version() == "unknown"
    about.version.cache_clear()


def test_the_version_falls_back_when_git_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    about.version.cache_clear()

    class _Finished:
        returncode = 128
        stdout = ""

    monkeypatch.setattr(
        about.subprocess, "run", lambda *args, **kwargs: _Finished()
    )
    assert about.version() == "unknown"
    about.version.cache_clear()


def test_the_licence_summary_names_the_contact() -> None:
    assert about.LICENSING_CONTACT in about.LICENCE_SUMMARY
    assert about.LICENCE_SUMMARY.endswith("licence: " + about.LICENSING_CONTACT + ".")
