"""The in-app guide: the pages under docs/guide, read as HTML.

The guide is written in Markdown and lives next to the code. This module
reads one page, turns it into HTML with a small renderer of its own, and
serves it inside the same shell the app uses.

Two rules hold everywhere here:

* every text is escaped before it is rendered, so a page can never carry
  raw HTML or a script into the browser;
* a page name is checked and the file is resolved inside the guide folder
  only, so a name can never walk out of it.
"""

from __future__ import annotations

from collections.abc import Callable
import html
import os
import re
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response

from studio_mac import about

router = APIRouter()

#: The only names a page may have.
PAGE_NAME = re.compile(r"^[a-z0-9-]+$")

#: The folders the guide may live in, in the order they are looked for.
GUIDE_FOLDER = Path(__file__).resolve().parent.parent

#: The mark of the studio, under the web folder.
BRAND_MARK = "/web/img/brand/vollen-mark-teal.svg"

#: What the support banner says.
DONATE_TEXT = "Enjoying Vollen Studio? Support the project."

#: The order the support buttons are shown in.
DONATE_ORDER = ("Ko-fi", "PayPal")


def guide_root() -> Path:
    """The folder the guide pages live in.

    The environment variable wins, so a test - or a Mac that keeps the
    guide elsewhere - can point at another folder.
    """

    override = os.environ.get("STUDIO_MAC_GUIDE_ROOT")
    if override:
        return Path(override).expanduser()
    candidates = (
        GUIDE_FOLDER.parent / "docs" / "guide",
        GUIDE_FOLDER / "docs" / "guide",
    )
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


# --------------------------------------------------------------------------
# the anchors of the headings
# --------------------------------------------------------------------------

#: The id a heading gets when its words leave nothing behind.
EMPTY_ANCHOR = "section"


def heading_anchor(heading: str) -> str:
    """The stable fragment of one heading.

    The same words always give the same fragment, so a link to a heading
    keeps working when the page is read again. The marks of Markdown and
    the escapes of HTML are taken away first: the fragment is made of the
    plain words, in lower case, and everything else becomes a dash.
    """

    text = html.unescape(str(heading or ""))
    for mark in ("**", "~~", "`", "*"):
        text = text.replace(mark, "")
    fragment = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return fragment or EMPTY_ANCHOR


def anchor_allocator() -> Callable[[str], str]:
    """Give each heading of one page its own id.

    The headings are given the raw words of the page. Two headings with
    the same words get different ids - the second is given a number, and
    a heading that already carries that number gets another one - so
    that every link keeps pointing at the heading it was made for. The
    renderer and the search of the guide use this one allocator, so the
    ids they know are the same.
    """

    used: set[str] = set()

    def allocate(heading: str) -> str:
        base = heading_anchor(heading)
        anchor = base
        number = 2
        while anchor in used:
            anchor = base + "-" + str(number)
            number += 1
        used.add(anchor)
        return anchor

    return allocate


# --------------------------------------------------------------------------
# the renderer
# --------------------------------------------------------------------------


def _inline(text: str, page: str) -> str:
    """The inline marks of one piece of text.

    The text arrives already escaped, so everything the browser sees is
    text and never markup.
    """

    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "`":
            end = text.find("`", index + 1)
            if end > index:
                out.append("<code>" + text[index + 1:end] + "</code>")
                index = end + 1
                continue
        if text.startswith("**", index):
            end = text.find("**", index + 2)
            if end > index + 1:
                out.append("<strong>" + _inline(text[index + 2:end], page) + "</strong>")
                index = end + 2
                continue
        if char == "*":
            end = text.find("*", index + 1)
            if end > index + 1:
                out.append("<em>" + _inline(text[index + 1:end], page) + "</em>")
                index = end + 1
                continue
        if char == "[":
            end = text.find("](", index)
            if end > index:
                close = text.find(")", end + 2)
                if close > end:
                    label = _inline(text[index + 1:end], page)
                    href = _safe_url(text[end + 2:close], page)
                    if href:
                        out.append('<a href="' + href + '">' + label + "</a>")
                    else:
                        out.append(label)
                    index = close + 1
                    continue
        out.append(char)
        index += 1
    return "".join(out)


def _safe_url(url: str, page: str) -> str:
    """The address a link may point at, or an empty string.

    A link to another guide page becomes a link to the guide route. Every
    other address has to be one the browser may follow without asking.
    """

    text = url.strip()
    if not text:
        return ""
    if text.startswith("#"):
        return text
    lowered = text.lower()
    if lowered.startswith(("http://", "https://", "mailto:")):
        return text
    if "://" in text or lowered.startswith(("javascript:", "data:", "file:")):
        return ""
    if ".." in text.split("/"):
        return ""
    if text.startswith("/"):
        return text
    if text.endswith(".md"):
        name = text.rsplit("/", 1)[-1][:-3]
        if not PAGE_NAME.match(name):
            return ""
        return "/guide/" + name
    return "/guide/" + text


def _is_bullet(text: str) -> bool:
    return bool(re.match(r"^[-*+]\s+", text))


def _is_ordered(text: str) -> bool:
    return bool(re.match(r"^\d+[.)]\s+", text))


def _item_text(text: str) -> str:
    if _is_ordered(text):
        return re.sub(r"^\d+[.)]\s+", "", text)
    return re.sub(r"^[-*+]\s+", "", text)


def _table_cells(text: str) -> list[str]:
    parts = text.split("|")
    if parts and not parts[0].strip():
        parts = parts[1:]
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    return [part.strip() for part in parts]


def _is_table_rule(text: str) -> bool:
    cells = _table_cells(text)
    if not cells:
        return False
    for cell in cells:
        if not re.match(r"^:?-+:?$", cell):
            return False
    return True


def _render_code(lines: list[str], index: int, out: list[str]) -> int:
    language = lines[index].strip()[3:].strip()
    language = re.sub(r"[^A-Za-z0-9_+-]", "", language)
    body: list[str] = []
    index += 1
    while index < len(lines) and not lines[index].strip().startswith("```"):
        body.append(lines[index])
        index += 1
    index += 1
    attribute = ' class="language-' + language + '"' if language else ""
    out.append("<pre><code" + attribute + ">" + "\n".join(body) + "</code></pre>")
    return index


def _render_table(lines: list[str], index: int, out: list[str], page: str) -> int:
    header = _table_cells(lines[index].strip())
    index += 2
    rows: list[list[str]] = []
    while index < len(lines) and lines[index].strip() and "|" in lines[index]:
        rows.append(_table_cells(lines[index].strip()))
        index += 1
    parts = ["<table><thead><tr>"]
    for cell in header:
        parts.append("<th>" + _inline(cell, page) + "</th>")
    parts.append("</tr></thead><tbody>")
    for row in rows:
        parts.append("<tr>")
        for cell in row:
            parts.append("<td>" + _inline(cell, page) + "</td>")
        parts.append("</tr>")
    parts.append("</tbody></table>")
    out.append("".join(parts))
    return index


def _render_list(lines: list[str], index: int, out: list[str], page: str, ordered: bool) -> int:
    items: list[str] = []
    while index < len(lines):
        text = lines[index].strip()
        if not text:
            following = lines[index + 1].strip() if index + 1 < len(lines) else ""
            if _is_bullet(following) or _is_ordered(following):
                index += 1
                continue
            break
        if not (_is_bullet(text) or _is_ordered(text)):
            break
        item = _item_text(text)
        index += 1
        while index < len(lines):
            following = lines[index].strip()
            if (
                not following
                or following.startswith(">")
                or _is_bullet(following)
                or _is_ordered(following)
            ):
                break
            item += " " + following
            index += 1
        items.append(item)
    tag = "ol" if ordered else "ul"
    parts = ["<" + tag + ">"]
    for item in items:
        parts.append("<li>" + _inline(item, page) + "</li>")
    parts.append("</" + tag + ">")
    out.append("".join(parts))
    return index


def _render_quote(lines: list[str], index: int, out: list[str], page: str) -> int:
    """A quoted line: what the screen said, or what the guide says."""

    parts: list[str] = []
    while index < len(lines):
        text = lines[index].strip()
        if not text.startswith(">"):
            break
        parts.append(text.lstrip(">").strip())
        index += 1
    out.append("<blockquote><p>" + _inline(" ".join(parts), page) + "</p></blockquote>")
    return index


def _render_paragraph(lines: list[str], index: int, out: list[str], page: str) -> int:
    buffer: list[str] = []
    while index < len(lines):
        text = lines[index].strip()
        if (
            not text
            or text.startswith("#")
            or text.startswith("```")
            or text.startswith("|")
            or text.startswith(">")
            or _is_bullet(text)
            or _is_ordered(text)
        ):
            break
        buffer.append(text)
        index += 1
    if buffer:
        out.append("<p>" + _inline(" ".join(buffer), page) + "</p>")
    return index


def render_markdown(text: str, page: str = "") -> str:
    """One guide page as HTML.

    The whole page is escaped first. Only the marks of the guide are then
    turned back into markup of this product's own.
    """

    escaped = html.escape(text, quote=True)
    lines = escaped.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # The words of the headings are taken from the page itself, not from
    # the escaped copy: the search of the guide reads the same words, and
    # the two must give the same id to the same heading.
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    allocate = anchor_allocator()
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("```"):
            index = _render_code(lines, index, out)
            continue
        if stripped.startswith(">"):
            index = _render_quote(lines, index, out, page)
            continue
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            content = stripped[level:].strip()
            if 1 <= level <= 6 and content:
                anchor = allocate(raw[index].strip()[level:].strip())
                out.append(
                    '<h' + str(level) + ' id="' + html.escape(anchor, quote=True) + '">'
                    + _inline(content, page)
                    + "</h" + str(level) + ">"
                )
                index += 1
                continue
            # A line that only looks like a heading: it is a paragraph.
            out.append("<p>" + _inline(content or stripped, page) + "</p>")
            index += 1
            continue
        if (
            "|" in stripped
            and index + 1 < len(lines)
            and _is_table_rule(lines[index + 1].strip())
        ):
            index = _render_table(lines, index, out, page)
            continue
        if _is_bullet(stripped):
            index = _render_list(lines, index, out, page, ordered=False)
            continue
        if _is_ordered(stripped):
            index = _render_list(lines, index, out, page, ordered=True)
            continue
        index = _render_paragraph(lines, index, out, page)
    return "\n".join(out)


# --------------------------------------------------------------------------
# the support banner
# --------------------------------------------------------------------------


def _donate_order(label: str) -> int:
    """Where a support button sits: Ko-fi first, PayPal second.

    A way to support the project that is not named here is shown last,
    in the order the project lists it.
    """

    if label in DONATE_ORDER:
        return DONATE_ORDER.index(label)
    return len(DONATE_ORDER)


def _donate_buttons() -> list[tuple[str, str]]:
    """The ways to support the project, in the order the banner shows them.

    The list comes from :mod:`studio_mac.about`, so the guide never
    carries an address of its own. A way without an address is left out:
    a button that goes nowhere is not one.
    """

    links = [
        (str(label).strip(), str(url or "").strip())
        for label, url in about.DONATE_LINKS
        if str(url or "").strip()
    ]
    links.sort(key=lambda link: _donate_order(link[0]))
    return links


def _donate_banner() -> str:
    """The slim support banner that sits at the top of every guide page.

    Every name and every address is escaped before it is shown, and only
    an address the browser may follow without asking is used.
    """

    buttons: list[str] = []
    for label, url in _donate_buttons():
        address = html.escape(_safe_url(url, "donate"), quote=True)
        if not address:
            continue
        buttons.append(
            '<a class="donate-banner-link" href="'
            + address
            + '" target="_blank" rel="noopener noreferrer">'
            + html.escape(label, quote=True)
            + "</a>"
        )
    if not buttons:
        return ""
    return (
        '<div class="donate-banner" data-testid="donate-banner-guide">'
        '<img class="donate-banner-mark" src="'
        + BRAND_MARK
        + '" alt="" width="20" height="20">'
        '<span class="donate-banner-text">'
        + html.escape(DONATE_TEXT, quote=True)
        + "</span>"
        '<span class="donate-banner-actions">'
        + "".join(buttons)
        + "</span>"
        "</div>"
    )


# --------------------------------------------------------------------------
# the pages
# --------------------------------------------------------------------------

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>{title}</title>
<link rel="stylesheet" href="/web/tokens.css">
<link rel="stylesheet" href="/web/app.css">
</head>
<body class="guide-page">
<main class="guide-main">
{banner}
<a class="guide-back" href="/#create">Back to Vollen Studio</a>
<article class="guide-body">
{content}
</article>
</main>
</body>
</html>
"""

NOT_FOUND = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>No such guide page</title>
<link rel="stylesheet" href="/web/tokens.css">
<link rel="stylesheet" href="/web/app.css">
</head>
<body class="guide-page">
<main class="guide-main">
<a class="guide-back" href="/#create">Back to Vollen Studio</a>
<article class="guide-body">
<h1>That guide page is not here</h1>
<p>Pick a page from the guide index.</p>
</article>
</main>
</body>
</html>
"""


def _title_of(text: str) -> str:
    """The name of the page, for the title of the window."""

    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip() or "Vollen Studio guide"
    return "Vollen Studio guide"


def _page_response(page: str) -> Response:
    root = guide_root().resolve()
    target = (root / (page + ".md")).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return HTMLResponse(NOT_FOUND, status_code=404)
    if not target.is_file():
        return HTMLResponse(NOT_FOUND, status_code=404)
    try:
        text = target.read_text(encoding="utf-8")
    except OSError:
        return HTMLResponse(NOT_FOUND, status_code=404)
    body = PAGE.format(
        title=html.escape(_title_of(text), quote=True),
        banner=_donate_banner(),
        content=render_markdown(text, page),
    )
    return HTMLResponse(body)


@router.get("/guide/", include_in_schema=False)
async def guide_index() -> Response:
    """The guide, from its first page."""

    return _page_response("index")


@router.get("/guide/{page}", include_in_schema=False)
async def guide_page(page: str) -> Response:
    """One page of the guide."""

    if not PAGE_NAME.match(page or ""):
        return HTMLResponse(NOT_FOUND, status_code=404)
    return _page_response(page)
