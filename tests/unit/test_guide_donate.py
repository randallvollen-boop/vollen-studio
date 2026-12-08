"""The support banner at the top of every guide page.

The guide is the one place inside the product that asks for money, so two
rules hold for the banner:

* it carries the addresses of the project - they come from
  :mod:`studio_mac.about`, never from the guide itself;
* it carries every one of them, on every page of the guide.
"""

from __future__ import annotations

import html
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio_mac import about
from studio_mac.api import guide

#: The guide pages of this checkout.
GUIDE_ROOT = Path(__file__).resolve().parents[2] / "docs" / "guide"


@pytest.fixture(autouse=True)
def use_this_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    """The guide of this checkout, wherever the package is installed."""

    if GUIDE_ROOT.is_dir():
        monkeypatch.setenv("STUDIO_MAC_GUIDE_ROOT", str(GUIDE_ROOT))


def banner_of(text: str) -> str:
    """The support banner of a rendered guide page.

    The banner holds no other block, so the first closing tag after it
    ends it.
    """

    start = text.find('<div class="donate-banner"')
    end = text.find("</div>", start)
    assert start >= 0, "the page carries no banner"
    assert end > start, "the banner is never closed"
    return text[start:end]


def test_the_guide_carries_the_support_banner(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    assert 'data-testid="donate-banner-guide"' in response.text


def test_the_banner_carries_every_donate_address(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    banner = banner_of(response.text)
    for _label, url in about.DONATE_LINKS:
        assert html.escape(url, quote=True) in banner


def test_every_guide_page_carries_the_banner(client: TestClient) -> None:
    for page in ("/guide/", "/guide/settings", "/guide/quick-create"):
        response = client.get(page)

        assert response.status_code == 200, page
        assert 'data-testid="donate-banner-guide"' in response.text, page


def test_the_banner_is_at_the_top_of_the_page(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    banner = response.text.find('data-testid="donate-banner-guide"')
    heading = response.text.find("<h1 ")
    assert 0 <= banner < heading


def test_the_banner_links_open_in_a_new_tab_safely(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    banner = banner_of(response.text)
    for _label, url in about.DONATE_LINKS:
        assert 'href="' + html.escape(url, quote=True) + '"' in banner
    assert 'target="_blank"' in banner
    assert 'rel="noopener noreferrer"' in banner


def test_the_banner_asks_for_support_in_words(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    banner = banner_of(response.text)
    assert "Enjoying Vollen Studio? Support the project." in banner
    assert "/web/img/brand/vollen-mark-teal.svg" in banner
    assert 'width="20"' in banner
    assert 'height="20"' in banner


def test_the_banner_names_every_way_to_support(client: TestClient) -> None:
    response = client.get("/guide/")

    assert response.status_code == 200
    banner = banner_of(response.text)
    for label, _url in about.DONATE_LINKS:
        assert ">" + html.escape(label, quote=True) + "</a>" in banner


def test_the_guide_module_carries_no_address_of_its_own() -> None:
    """The addresses live in :mod:`studio_mac.about`, not in the guide."""

    source = Path(guide.__file__).read_text(encoding="utf-8")

    for _label, url in about.DONATE_LINKS:
        assert url not in source
