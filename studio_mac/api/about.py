"""The About page: what this is, what licence it is under, how to help.

Everything here is a reading, so the guard on the changes this Mac makes
does not touch it. The words come from :mod:`studio_mac.about` - this
module only carries them to the browser.

The two licence texts are served as plain text, so that a person can read
the words the licence actually uses.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import Response

from studio_mac import about
from studio_mac.errors import StudioMacError

router = APIRouter()

#: The folder this module lives in, and the folder above it: the licence
#: files sit at the root of the project.
PACKAGE_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = PACKAGE_DIR.parent

#: The licence files this module serves, and the route each one answers.
LICENCE_ROUTES = {
    "licence": "LICENSE",
    "licence-trial": "LICENSE-TRIAL",
}


def licence_text(name: str) -> str:
    """The text of one licence file, read from this checkout.

    The file is looked for at the root of the project first, and inside
    the package second: a Mac that runs from a checkout finds it in the
    first place, and one that was installed with its files inside the
    package finds it in the second.
    """

    for folder in (PROJECT_DIR, PACKAGE_DIR):
        target = folder / name
        if not target.is_file():
            continue
        try:
            return target.read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def _licence_response(name: str) -> Response:
    """One licence, as plain text."""

    text = licence_text(name)
    if not text:
        raise StudioMacError(
            "not_found",
            "That licence text is not on this Mac.",
            status=404,
        )
    return Response(
        content=text,
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/api/about")
async def about_page() -> dict:
    """What this Mac is running, and how to support it."""

    return {
        "app": about.APP_NAME,
        "version": about.version(),
        "schema": about.SCHEMA_VERSION,
        "licence": {
            "summary": about.LICENCE_SUMMARY,
            "files": list(about.LICENCE_FILES),
            "commercial_contact": about.commercial_contact(),
        },
        "donate": [
            {"label": label, "url": url} for label, url in about.donate_links()
        ],
        "qr": str(about.DONATE_QR or ""),
    }


@router.get("/about/licence", include_in_schema=False)
async def licence() -> Response:
    """The PolyForm Noncommercial licence, as plain text."""

    return _licence_response(LICENCE_ROUTES["licence"])


@router.get("/about/licence-trial", include_in_schema=False)
async def licence_trial() -> Response:
    """The PolyForm Free Trial licence, as plain text."""

    return _licence_response(LICENCE_ROUTES["licence-trial"])
