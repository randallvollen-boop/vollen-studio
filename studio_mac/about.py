"""What this product is, what licence it is under, and how to support it.

This module is the one place these words live. The About screen, the API
and the licence files all read them from here, so there is a single copy
to change.

Three rules hold here:

* an empty link is not shown at all - a donation address that is not
  there is not a broken button;
* an empty contact is not shown as an empty address - the screen says
  that the contact is coming;
* the version is the short commit of the code that is running, read once
  when the product asks for it, and "unknown" when there is no git.
"""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

from studio_mac.db import SCHEMA_VERSION

#: The name of the product, as the API calls it.
APP_NAME = "Studio Mac"

#: The name people see.
PUBLIC_NAME = "Vollen Studio"

#: Where a commercial licence is asked for.
LICENSING_CONTACT = "randy@vollendata.com"

#: What the screen says when there is no contact to give.
CONTACT_COMING_SOON = "Licensing contact coming soon"

#: The licence in one paragraph. The name and the contact are part of it,
#: so the three never drift apart.
LICENCE_SUMMARY = (
    PUBLIC_NAME
    + " is free for personal, hobby, research and nonprofit use "
    "under the PolyForm Noncommercial License 1.0.0. Any commercial use, "
    "including white-label or rebranded distribution, needs a paid licence"
    + (": " + LICENSING_CONTACT + "." if LICENSING_CONTACT else ".")
)

#: The names of the licence files, in the order they are read.
LICENCE_FILES = ["LICENSE", "LICENSE-TRIAL"]

#: Where the money goes when it is sent.
PAYPAL_URL = "https://www.paypal.me/rlvollen"
KOFI_URL = "https://ko-fi.com/randallvollen"

#: The ways to support the project. A link with no address is not shown.
DONATE_LINKS = [("Ko-fi", KOFI_URL), ("PayPal", PAYPAL_URL)]

#: The picture of the PayPal code, under the web folder. An empty one is
#: not shown at all.
DONATE_QR = "img/donate-paypal-qr.jpg"

#: What the version says when the commit cannot be read.
UNKNOWN_VERSION = "unknown"

#: The folder this module lives in.
PACKAGE_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def version() -> str:
    """The short commit of the code that is running.

    Read once, the first time it is asked for. A Mac that runs from a
    folder without a git - or without git at all - says "unknown" rather
    than a number that means nothing.
    """

    try:
        finished = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(PACKAGE_DIR),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return UNKNOWN_VERSION
    if finished.returncode != 0:
        return UNKNOWN_VERSION
    commit = (finished.stdout or "").strip()
    return commit or UNKNOWN_VERSION


def donate_links() -> list[tuple[str, str]]:
    """The donation links that have an address.

    A link without one is left out: the screen shows a button for every
    way to help, and a button that goes nowhere is not one.
    """

    links: list[tuple[str, str]] = []
    for label, url in DONATE_LINKS:
        address = str(url or "").strip()
        if address:
            links.append((str(label), address))
    return links


def commercial_contact() -> str:
    """Where a commercial licence is asked for, or what to say instead."""

    return str(LICENSING_CONTACT or "").strip() or CONTACT_COMING_SOON
