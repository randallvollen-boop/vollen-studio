"""The engine card: the card every create screen shows at the top of its
form.

One box, two lines of words and a Change button. The button opens the
options of the screen, where the engine is chosen, and the two lines may be
filled in again when the engine changes. A screen with one engine only
shows the card, and no button.

It is driven in the DOM-free node harness of test_now_screens_regressions:
no browser, no server, no network.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess


_HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "_now_screens_harness", _HERE / "test_now_screens_regressions.py")
_harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_harness)

WEB = _harness.WEB


# The harness of the Video page loads three files. The card lives in the
# shared helpers, so two of them are enough: the state and the helpers.
HARNESS = _harness.VIDEO_HARNESS.replace(
    "for (const path of [process.argv[1], process.argv[2], process.argv[3]])"
    " vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
    "for (const path of [process.argv[1], process.argv[2]])"
    " vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
)

assert "process.argv[3]" not in HARNESS


def run(assertions: str) -> None:
    script = (HARNESS + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js")],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_card_says_the_engine_and_where_it_runs() -> None:
    """The card is one box with two lines: the name of the engine, and the
    service it runs on with what it costs."""

    run("""
        const card = window.StudioMac.ui.engineCard({
          testid: 'engine-card', name: 'H3', where: 'This Mac · Free'
        });
        assert.ok(card.root, 'no card');
        assert.equal(card.root.className, 'engine-card');
        assert.equal(card.root.getAttribute('data-testid'), 'engine-card');
        const name = card.root.querySelector('[data-testid="engine-card-name"]');
        assert.ok(name, 'the card has no name line');
        assert.equal(name.textContent, 'H3');
        const where = card.root.querySelector('[data-testid="engine-card-where"]');
        assert.ok(where, 'the card has no where line');
        assert.equal(where.textContent, 'This Mac · Free');
    """)


def test_the_two_lines_may_be_filled_in_again() -> None:
    """When the engine changes, the two lines change in place: the card is
    not made again."""

    run("""
        const card = window.StudioMac.ui.engineCard({
          testid: 'engine-card', name: 'H3', where: 'This Mac · Free'
        });
        const name = card.root.querySelector('[data-testid="engine-card-name"]');
        const where = card.root.querySelector('[data-testid="engine-card-where"]');
        card.set('H3 Max', 'The cloud · 2 credits');
        assert.equal(card.root.querySelector('[data-testid="engine-card-name"]'), name,
          'the name line was made again');
        assert.equal(card.root.querySelector('[data-testid="engine-card-where"]'), where,
          'the where line was made again');
        assert.equal(name.textContent, 'H3 Max');
        assert.equal(where.textContent, 'The cloud · 2 credits');
    """)


def test_the_change_button_opens_the_options_of_the_screen() -> None:
    """The Change button opens the options of the screen, where the engine
    is chosen."""

    run("""
        let opened = 0;
        const card = window.StudioMac.ui.engineCard({
          testid: 'engine-card', name: 'H3', where: 'This Mac · Free',
          onChange: () => { opened += 1; }, changeTestid: 'engine-card-change'
        });
        const change = card.root.querySelector('[data-testid="engine-card-change"]');
        assert.ok(change, 'the card has no Change button');
        assert.equal(change.tagName, 'BUTTON');
        assert.equal(change.className, 'ds-btn ds-btn--secondary ds-btn--sm');
        change.click();
        assert.equal(opened, 1, 'the Change button did nothing');
    """)


def test_a_card_with_nothing_to_change_has_no_button() -> None:
    """A screen with one engine only shows the card. There is no Change,
    for there is nothing to change."""

    run("""
        const card = window.StudioMac.ui.engineCard({
          testid: 'engine-card', name: 'H3', where: 'This Mac · Free'
        });
        assert.equal(card.root.querySelector('[data-testid="engine-card-change"]'), null,
          'a Change button with nothing to open');
        assert.equal(card.root.querySelectorAll('button').length, 0,
          'the card has a button of its own');
    """)


def test_the_card_has_one_look_for_every_screen() -> None:
    """The card of every screen is the same card: the rules of the Video
    page are the rules of the card, and no screen keeps a copy of them."""

    css = (WEB / "app.css").read_text(encoding="utf-8")
    for rule in [".engine-card {", ".engine-card-words", ".engine-card-name",
                 ".engine-card-where"]:
        assert rule in css, rule
    for old in [".video-model-card", ".video-model-name", ".video-model-where",
                ".title-card-engine-words", ".title-card-engine-name",
                ".title-card-engine-where"]:
        assert old not in css, old
    # The rules of the card hold no gradient.
    at = css.index(".engine-card {")
    assert "gradient" not in css[at:css.index(".video-drop-grid")]
