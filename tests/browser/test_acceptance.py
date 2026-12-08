"""Studio Mac browser acceptance: one pass, system Chrome, phone then desktop.

Runs only when STUDIO_MAC_BASE_URL points at a running Studio Mac on a TEST
data root (never the operator's real one). No render is started here; the real
renders are the cut-over checks in docs/STUDIO_MAC.md.

    STUDIO_MAC_BASE_URL=http://127.0.0.1:8190 python -m pytest tests/browser
"""
from __future__ import annotations

import os

import pytest

BASE = (os.environ.get("STUDIO_MAC_BASE_URL") or "").rstrip("/")
pytestmark = pytest.mark.skipif(not BASE, reason="STUDIO_MAC_BASE_URL not set")


def test_phone_and_desktop_acceptance() -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors: list[str] = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        # The app opens on Create.
        page.goto(BASE + "/", wait_until="networkidle")
        page.get_by_role("heading", name="Quick Create").wait_for()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )

        # The dock holds exactly the four places.
        dock = page.locator("#phone-dock [data-testid^='nav-']")
        assert dock.count() == 4
        for testid in ("nav-create", "nav-gallery", "nav-libraries", "nav-tools"):
            assert page.locator("#phone-dock [data-testid='" + testid + "']").count() == 1

        # The old Hub address opens the Tools screen.
        page.goto(BASE + "/#hub")
        page.get_by_role("heading", name="Tools").wait_for()
        assert page.url.endswith("#tools"), page.url

        # The tiles of Tools are the tools that are not Create, Gallery or
        # Libraries.
        for label, route in (
            ("Photo edits", "#photo-edits"),
            ("Reference card", "#ref-card"),
            ("Card builder", "#card-builder"),
            ("Describe a picture", "#describe"),
            ("Crop and resize", "#crop"),
        ):
            page.goto(BASE + "/#tools")
            page.get_by_role("link", name=label).click()
            assert page.url.endswith(route), (label, page.url)
            assert page.evaluate(
                "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
            ), label

        # A tool that is off says so and does not open (Upscale: known issue).
        page.goto(BASE + "/#tools")
        off = page.locator('[data-available="false"]')
        for index in range(off.count()):
            assert off.nth(index).get_attribute("aria-disabled") == "true"

        # The gear at the top right of Tools opens the settings.
        page.goto(BASE + "/#tools")
        page.locator('[data-testid="tools-settings"]').click()
        assert page.url.endswith("#settings"), page.url
        page.get_by_role("heading", name="Settings").wait_for()
        # Settings belongs to Tools, so the Tools tab stays marked.
        assert page.locator("#phone-dock [data-testid='nav-tools']").get_attribute(
            "aria-current"
        ) == "page"

        # The Libraries tab holds a card for the prompts, and the card
        # opens the prompt library.
        page.goto(BASE + "/#libraries")
        page.locator('[data-testid="libraries-card-prompts"]').click()
        assert page.url.endswith("#prompts"), page.url
        # The prompts belong to Libraries, so that tab stays marked.
        assert page.locator("#phone-dock [data-testid='nav-libraries']").get_attribute(
            "aria-current"
        ) == "page"

        # Create: the picture options open from the gear at the top right.
        page.goto(BASE + "/#create")
        page.locator('[data-testid="create-settings"]').click()
        assert page.locator('[data-testid="settings-engine"]').count() >= 1
        page.keyboard.press("Escape")

        # Each picture tool opens the same Picture options sheet from its
        # one header gear.
        for route, testid in (
            ("#photo-edits", "photo-edits-options"),
            ("#ref-card", "ref-card-options"),
            ("#card-builder", "card-builder-options"),
        ):
            page.goto(BASE + "/" + route, wait_until="networkidle")
            page.locator('[data-testid="' + testid + '"]').click()
            page.get_by_role("heading", name="Picture options").wait_for()
            page.keyboard.press("Escape")

        # Cut-card is itself a full-screen tool sheet; its gear is in that
        # sheet's header and opens the same options sheet above it.
        page.evaluate("StudioMac.poseCards.open()")
        page.locator('[data-testid="pose-cards-options"]').click()
        page.get_by_role("heading", name="Picture options").wait_for()
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")

        # Every switch of the screens is a real switch with a name of its
        # own, so that a screen reader says what it does.
        for route in ("#create", "#photo-edits", "#libraries"):
            page.goto(BASE + "/" + route)
            switches = page.locator('[role="switch"]')
            for index in range(switches.count()):
                assert switches.nth(index).get_attribute("aria-label"), route

        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(BASE + "/#settings", wait_until="networkidle")
        page.get_by_role("heading", name="Settings").wait_for()
        assert page.locator("#desktop-rail").is_visible()
        assert not page.locator("#phone-dock").is_visible()
        # The rail holds the same four places as the dock.
        assert page.locator("#desktop-rail [data-testid^='nav-']").count() == 4

        # The first screen of Settings is a list of summary rows in four
        # groups: Everyday, Connections, Storage and Advanced.
        for group in ("everyday", "connections", "storage", "advanced"):
            assert page.locator('[data-testid="settings-group-' + group + '"]').count() == 1
        assert page.locator('[data-testid="settings-row-defaults"]').count() == 1
        assert page.locator('[data-testid="settings-row-video-defaults"]').count() == 1
        assert page.locator('[data-testid="settings-row-appearance"]').count() == 1
        assert page.locator('[data-testid="settings-row-advisor"]').count() == 1

        # The picture service has a row of its own, and a tap on it opens
        # the panel that holds the address and the button that tries it.
        page.locator('[data-testid="settings-row-comfy"]').click()
        assert page.locator('[data-testid="settings-comfy-url"]').count() == 1
        assert page.locator('[data-testid="settings-comfy-test"]').count() == 1
        page.keyboard.press("Escape")

        assert not errors, errors
        browser.close()
