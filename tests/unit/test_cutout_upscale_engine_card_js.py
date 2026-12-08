"""The Cut out and the Upscale screens: the engine card at the top of the
form, the engine and the service it names, and the Change that opens the
options of the screen.

Both screens are driven in the DOM-free node harness of
test_now_screens_regressions: no browser, no server, no network. The Cut
out screen is the state, the shared helpers and the screen itself. The
Upscale screen is three files more: the host of the screen, the ComfyUI of
the upscale, and the upscaler of the page.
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


# The harness of the Video page loads three files and takes the route from
# the fourth argument. Cut out needs those three.
CUTOUT_HARNESS = _harness.VIDEO_HARNESS

# The Upscale screen is three files more: the host of the screen, the
# ComfyUI of the upscale, and the upscaler of the page.
UPSCALE_HARNESS = _harness.VIDEO_HARNESS.replace(
    "const ROUTE = process.argv[4];",
    "const ROUTE = process.argv[6];",
).replace(
    "for (const path of [process.argv[1], process.argv[2], process.argv[3]])"
    " vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
    "for (const path of [process.argv[1], process.argv[2], process.argv[3],"
    " process.argv[4], process.argv[5]])"
    " vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
)

assert "process.argv[6]" in UPSCALE_HARNESS
assert "process.argv[5]" in UPSCALE_HARNESS


CUTOUT_PRELUDE = r"""
/* The services of this Mac: one that cuts out for nothing, and one that
   does not. The free one is the one that is chosen first. */
const MUSE = {
  id: 'muse', label: 'Muse (Meta)', kind: 'api', state: 'active', enabled: true,
  configured: true, privacy_class: 'offbox_media',
  capabilities: [{id: 'cutout', free: false,
    engines: [{id: 'muse-cut', label: 'Muse Cut', proven: true}]}]
};
const BOX = {
  id: 'box', label: 'Studio box', kind: 'remote', state: 'active', enabled: true,
  configured: true, privacy_class: 'private_network',
  capabilities: [{id: 'cutout', free: true,
    engines: [{id: 'sam2', label: 'SAM 2', proven: true}]}]
};
let WORLD = {tools: [{id: 'cutout', available: true, reason: null}],
  connectors: [MUSE, BOX]};
api.get = async function (path, options) {
  if (path === '/api/bootstrap') return WORLD;
  return {items: []};
};
/* Some tests ask about other services: the Mac answers with what the test
   says. */
function useBootstrap(next) { WORLD = next; }

/* The screen is opened, and the Mac has had the time to answer. */
async function open() {
  const root = node('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#cutout'].mount(root);
  await flush(); await flush();
  return {root: root, handle: handle};
}
function testid(root, name) {
  const found = root.querySelector('[data-testid="' + name + '"]');
  assert.ok(found, 'missing ' + name);
  return found;
}
/* The children of the screen: the header, and the form under it. */
function kidsOf(root) {
  const section = root.childNodes[0];
  assert.equal(section.getAttribute('data-screen'), 'cutout');
  return section.childNodes;
}
/* The sheet of the options, when it is open. */
function sheet() {
  return document.getElementById('overlay-root');
}
"""


UPSCALE_PRELUDE = r"""
/* The places of this Mac: the page itself, and a ComfyUI in the room. */
const BROWSER = {
  id: 'browser_upscale', label: 'On-device browser upscale', kind: 'browser',
  state: 'active', configured: true, enabled: true, privacy_class: 'local_only',
  capabilities: [{id: 'browser_upscale', engines: [
    {id: 'balanced', label: 'Balanced', proven: true},
    {id: 'best', label: 'Best', proven: true}]}]
};
const THIS_MAC = {
  id: 'local_comfy', label: 'This Mac', kind: 'local', state: 'active',
  configured: true, enabled: true, privacy_class: 'local_only',
  capabilities: [{id: 'image_upscale', engines: [
    {id: 'esrgan_2x', label: 'Real-ESRGAN 2x', proven: true},
    {id: 'esrgan_4x', label: 'Real-ESRGAN 4x', proven: true}]}]
};
let WORLD = {tools: [{id: 'upscale', available: true, reason: null}],
  connectors: [BROWSER, THIS_MAC]};
api.get = async function (path, options) {
  if (path === '/api/bootstrap') return WORLD;
  return {items: []};
};
/* Some tests ask about other places: the Mac answers with what the test
   says. */
function useBootstrap(next) { WORLD = next; }

/* The upscaler of the page says which mode it is. */
window.StudioMac.upscaleWebSR = {modeInfo: (id) => ({networkName: 'websr'})};

/* The screen is opened, and the Mac has had the time to answer. */
async function open() {
  const root = node('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#upscale'].mount(root);
  await flush(); await flush();
  return {root: root, handle: handle};
}
function testid(root, name) {
  const found = root.querySelector('[data-testid="' + name + '"]');
  assert.ok(found, 'missing ' + name);
  return found;
}
/* The children of the screen: the header, and the form under it. */
function kidsOf(root) {
  const section = root.childNodes[0];
  assert.equal(section.getAttribute('data-screen'), 'upscale');
  return section.childNodes;
}
/* The sheet of the options, when it is open. */
function sheet() {
  return document.getElementById('overlay-root');
}
"""


def run_cutout(assertions: str) -> None:
    script = (CUTOUT_HARNESS + CUTOUT_PRELUDE + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "cutout.js"), "#cutout"],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def run_upscale(assertions: str) -> None:
    script = (UPSCALE_HARNESS + UPSCALE_PRELUDE + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "upscale.js"), str(WEB / "upscale-comfy.js"),
         str(WEB / "upscale-quick.js"), "#upscale"],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_engine_card_of_the_cut_out_is_the_first_thing_in_the_form() -> None:
    """The card sits right under the header of Cut out, before every other
    field of the form."""

    run_cutout("""
        const screen = await open();
        const kids = kidsOf(screen.root);
        assert.equal(kids[0].className, 'screen-header', 'the header is not first');
        const card = kids[1];
        assert.equal(card.getAttribute('data-testid'), 'cutout-engine',
          'the engine card is not the first thing in the form');
        assert.ok(card.classList.contains('engine-card'),
          'the card of Cut out is not the shared engine card');
        /* No field of the form comes before the card. */
        const at = kids.findIndex((kid) => kid.getAttribute('data-testid') === 'cutout-engine');
        assert.equal(at, 1, 'the card is not right under the header');
        assert.ok(kids.slice(at + 1).length > 0, 'the form is empty');
    """)


def test_the_engine_card_of_the_cut_out_names_the_engine_and_the_service() -> None:
    """The first line names the engine that cuts out, the second line the
    service it runs on. A service that does the work for nothing says
    so."""

    run_cutout("""
        const screen = await open();
        const name = testid(screen.root, 'cutout-engine-name');
        assert.equal(name.textContent, 'SAM 2');
        const where = testid(screen.root, 'cutout-engine-where');
        assert.equal(where.textContent, 'Studio box · Free');
    """)


def test_the_engine_card_of_the_cut_out_says_a_service_that_is_not_free() -> None:
    """A service that is not free says what it is: the cut-out screen has
    no price to tell."""

    run_cutout("""
        const screen = await open();
        const change = testid(screen.root, 'cutout-engine-change');
        change.click();
        await flush();
        const muse = sheet().querySelector('[data-testid="cutout-run-on-muse"]');
        assert.ok(muse, 'the options of Cut out have no place');
        muse.click();
        await flush();
        const name = testid(screen.root, 'cutout-engine-name');
        assert.equal(name.textContent, 'Muse Cut');
        const where = testid(screen.root, 'cutout-engine-where');
        assert.equal(where.textContent, 'Muse (Meta)');
        assert.equal(where.textContent.indexOf('Free'), -1,
          'a service that is not free says Free');
    """)


def test_the_change_of_the_cut_out_opens_its_options() -> None:
    """The Change of the card opens the options of Cut out, where the
    service is chosen. The row of the places lives in the sheet."""

    run_cutout("""
        const screen = await open();
        const change = testid(screen.root, 'cutout-engine-change');
        change.click();
        await flush();
        const options = sheet();
        assert.ok(options.querySelector('[data-testid="cutout-run-on"]'),
          'the options of Cut out have no row of places');
        assert.ok(options.querySelector('[data-testid="cutout-run-on-box"]'),
          'the free service is not one of the places');
        assert.ok(options.querySelector('[data-testid="cutout-run-on-muse"]'),
          'the other service is not one of the places');
        /* The row of the places is not on the page any more. */
        assert.equal(screen.root.querySelector('[data-testid="cutout-run-on"]'), null,
          'the row of places is still on the page');
    """)


def test_the_cut_out_card_has_no_change_with_one_service() -> None:
    """One place is not a choice: the card is there, and it has no
    Change."""

    run_cutout("""
        useBootstrap({tools: [{id: 'cutout', available: true, reason: null}],
          connectors: [BOX]});
        const screen = await open();
        assert.ok(screen.root.querySelector('[data-testid="cutout-engine"]'),
          'the card of Cut out is not there');
        assert.equal(screen.root.querySelector('[data-testid="cutout-engine-change"]'), null,
          'the card has a Change with one place');
    """)


def test_the_engine_card_of_the_upscale_is_the_first_thing_in_the_form() -> None:
    """The card sits right under the header of Upscale, before every other
    field of the form."""

    run_upscale("""
        const screen = await open();
        const kids = kidsOf(screen.root);
        assert.equal(kids[0].className, 'screen-header', 'the header is not first');
        const card = kids[1];
        assert.equal(card.getAttribute('data-testid'), 'upscale-engine-card',
          'the engine card is not the first thing in the form');
        assert.ok(card.classList.contains('engine-card'),
          'the card of Upscale is not the shared engine card');
        const at = kids.findIndex((kid) => kid.getAttribute('data-testid') === 'upscale-engine-card');
        assert.equal(at, 1, 'the card is not right under the header');
    """)


def test_the_engine_card_of_the_upscale_names_the_mode_and_the_place() -> None:
    """The first line names the engine that makes the picture bigger, the
    second line the place it runs in. The work stays in the house: it is
    free."""

    run_upscale("""
        const screen = await open();
        const name = testid(screen.root, 'upscale-engine-card-name');
        assert.equal(name.textContent, 'Balanced');
        const where = testid(screen.root, 'upscale-engine-card-where');
        assert.equal(where.textContent, 'In this browser · Free');
    """)


def test_the_engine_card_of_the_upscale_follows_the_mode_of_the_page() -> None:
    """The page has two modes. The card names the one that is in force."""

    run_upscale("""
        const screen = await open();
        assert.equal(screen.root.querySelector('[data-testid="upscale-mode-best"]'), null,
          'the modes of the page are still in the form');
        testid(screen.root, 'upscale-engine-card-change').click();
        await flush();
        const best = sheet().querySelector('[data-testid="upscale-mode-best"]');
        assert.ok(best, 'the options do not hold the modes of the page');
        best.click();
        await flush();
        const name = testid(screen.root, 'upscale-engine-card-name');
        assert.equal(name.textContent, 'Best');
    """)


def test_the_engine_card_of_the_upscale_names_the_engine_of_the_service() -> None:
    """A service that makes the picture bigger has engines of its own: the
    card names the one that is in force."""

    run_upscale("""
        const screen = await open();
        const change = testid(screen.root, 'upscale-engine-card-change');
        change.click();
        await flush();
        const thisMac = sheet().querySelector('[data-testid="upscale-run-on-local_comfy"]');
        assert.ok(thisMac, 'the ComfyUI of this Mac is not one of the places');
        thisMac.click();
        await flush();
        const name = testid(screen.root, 'upscale-engine-card-name');
        assert.equal(name.textContent, 'Real-ESRGAN 2x');
        const where = testid(screen.root, 'upscale-engine-card-where');
        assert.equal(where.textContent, 'This Mac · ComfyUI · Free');
        /* The engines of the service are in the options of the screen. */
        const four = sheet().querySelector('[data-testid="upscale-engine-esrgan_4x"]');
        assert.ok(four, 'the options of Upscale have no engine');
        four.click();
        await flush();
        const after = testid(screen.root, 'upscale-engine-card-name');
        assert.equal(after.textContent, 'Real-ESRGAN 4x');
    """)


def test_the_change_of_the_upscale_opens_its_options() -> None:
    """The Change of the card opens the options of Upscale, where the place
    is chosen. The row of the places lives in the sheet."""

    run_upscale("""
        const screen = await open();
        const change = testid(screen.root, 'upscale-engine-card-change');
        change.click();
        await flush();
        const options = sheet();
        assert.ok(options.querySelector('[data-testid="upscale-run-on"]'),
          'the options of Upscale have no row of places');
        assert.ok(options.querySelector('[data-testid="upscale-run-on-browser"]'),
          'the page is not one of the places');
        /* The row of the places is not on the page any more. */
        assert.equal(screen.root.querySelector('[data-testid="upscale-run-on"]'), null,
          'the row of places is still on the page');
    """)


def test_the_upscale_card_with_one_place_changes_the_mode() -> None:
    """One place is not a choice of place, but the page has two engines,
    Balanced and Best: the card has a Change, and the options hold the
    modes without a row of places."""

    run_upscale("""
        useBootstrap({tools: [{id: 'upscale', available: true, reason: null}],
          connectors: [BROWSER]});
        const screen = await open();
        assert.ok(screen.root.querySelector('[data-testid="upscale-engine-card"]'),
          'the card of Upscale is not there');
        testid(screen.root, 'upscale-engine-card-change').click();
        await flush();
        assert.ok(sheet().querySelector('[data-testid="upscale-mode-balanced"]'),
          'the options do not hold the modes of the page');
        const runOn = sheet().querySelector('[data-testid="upscale-run-on"]');
        assert.ok(!runOn || runOn.hidden, 'one place is offered as a choice');
    """)

