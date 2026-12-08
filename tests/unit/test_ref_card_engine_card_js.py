"""The engine card of the reference card screen.

Every create screen where the engine can be swapped shows the same engine
card at the top of its form: the name of the engine, the service it runs on
and what the card costs, and a Change button that opens the options of the
screen, where the service is chosen.

The screen is driven in the DOM-free node harness of
test_now_screens_regressions: no browser, no server, no network.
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
# the fourth argument. The reference card needs no file more: the screen, the
# state and the parts it shares are enough.
HARNESS = _harness.VIDEO_HARNESS.replace(
    "const ROUTE = process.argv[4];",
    "const ROUTE = '#ref-card';",
)

assert "'#ref-card'" in HARNESS


# What the Mac says about the services, and the helpers the tests need.
PRELUDE = r"""
/* The services the Mac publishes: one that runs here and costs nothing,
   and one that runs in the cloud and has a price. */
const FREE_SERVICE = {
  id: 'local_comfy', label: 'This Mac', kind: 'local', state: 'active',
  enabled: true, configured: true, privacy_class: 'local_only',
  capabilities: [{
    id: 'edit', free: true, inputs: [], min_refs: 0, max_reference_images: 4,
    engines: [{id: 'edit', label: 'ComfyUI Edit', proven: true}]
  }]
};
const PAID_SERVICE = {
  id: 'krea2', label: 'Krea', kind: 'api', state: 'active',
  enabled: true, configured: true, privacy_class: 'offbox_media',
  capabilities: [{
    id: 'edit', free: false, inputs: [], min_refs: 0, max_reference_images: 4,
    engines: [{id: 'krea2', label: 'Krea 2', proven: true}],
    models: [{id: 'krea2-v1', engine_id: 'krea2', label: 'Krea 2 v1'}],
    cost_formula: {fixed_ticks_by_model: {'krea2-v1': 400000000},
      min_billable_ticks: 0}
  }]
};
const SERVICES = {tools: [], connectors: [FREE_SERVICE, PAID_SERVICE]};

/* The template of the card: four poses on one sheet. */
const STANDARDS = {items: [{
  standard_id: 'std-four', name: 'Four poses', layout: '2x2', mode: 'per_pose',
  cells: [{label: 'Pose 1', prompt: 'a'}, {label: 'Pose 2', prompt: 'b'},
    {label: 'Pose 3', prompt: 'c'}, {label: 'Pose 4', prompt: 'd'}]
}]};

/* The Mac answers: the services, the templates of the card and the sheet of
   poses. */
const realGet = api.get;
api.get = function (path, options) {
  if (path === '/api/bootstrap') return Promise.resolve(SERVICES);
  if (path === '/api/card-standards') return Promise.resolve(STANDARDS);
  if (path === '/api/cards/sheet') return Promise.resolve({available: true});
  return realGet(path, options);
};
/* How long a card takes: the Mac says. */
api.estimate = function () { return Promise.resolve({low_s: 12, high_s: 30}); };

/* The services are known before the screen opens. */
const ready = window.StudioMac.state.load();

/* The screen, and the card it draws. */
async function open() {
  await ready;
  const root = node('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#ref-card'].mount(root);
  await flush(); await flush();
  return {root: root, handle: handle};
}
function testid(root, name) {
  const found = root.querySelector('[data-testid="' + name + '"]');
  assert.ok(found, 'missing ' + name);
  return found;
}
/* The chip of a choice in the options: the service. The chips of the
   services stand in one row, and the row holds them. */
function serviceChip(sheet, id) {
  const row = sheet.querySelector('[data-testid="refcard-run-on"]');
  assert.ok(row, 'the options of the screen have no service');
  const chips = row.childNodes.filter((chip) =>
    chip.getAttribute('data-option-id') === id)[0];
  assert.ok(chips, 'no service for ' + id);
  return chips;
}
/* The options of the screen, where the service is chosen. */
async function openOptions(root) {
  testid(root, 'ref-card-engine-change').click();
  await flush();
  const sheet = document.getElementById('overlay-root');
  assert.ok(sheet, 'the options of the screen did not open');
  return sheet;
}
"""


def run(assertions: str) -> None:
    script = (HARNESS + PRELUDE + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "ref-card.js"), "#ref-card"],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_engine_card_is_the_first_thing_in_the_form() -> None:
    """The card is at the top of the form, before the picture and before
    every field of it."""

    run("""
        const screen = await open();
        const card = testid(screen.root, 'ref-card-engine');
        assert.ok(card.classList.contains('engine-card'),
          'the card of the reference card is not the shared engine card');
        const form = card.parentNode;
        assert.equal(form.childNodes[0], card,
          'the card is not the first thing in the form');
        const header = form.parentNode.childNodes.filter((child) =>
          String(child.className || '').indexOf('screen-header') >= 0)[0];
        assert.ok(header, 'the form has no header above it');
        assert.equal(form.parentNode.childNodes.indexOf(header) + 1,
          form.parentNode.childNodes.indexOf(form),
          'the form does not come right under the header');
    """)


def test_the_engine_card_names_the_engine_and_the_service() -> None:
    """The first line is the engine that draws the card, the second is the
    service it runs on: a service that is free says so."""

    run("""
        const screen = await open();
        const name = testid(screen.root, 'ref-card-engine-name');
        assert.equal(name.textContent, 'ComfyUI Edit');
        const where = testid(screen.root, 'ref-card-engine-where');
        assert.equal(where.textContent, 'This Mac · Free');
        assert.equal(where.textContent.indexOf('ComfyUI Edit'), -1,
          'the second line says the name of the engine again');
    """)


def test_the_engine_card_says_what_a_cloud_service_costs() -> None:
    """A service that is not free says what the card costs, and the card is
    painted again when the service changes."""

    run("""
        const screen = await open();
        const sheet = await openOptions(screen.root);
        serviceChip(sheet, 'krea2').click();
        await flush();
        const name = testid(screen.root, 'ref-card-engine-name');
        assert.equal(name.textContent, 'Krea 2');
        const where = testid(screen.root, 'ref-card-engine-where');
        assert.equal(where.textContent, 'Krea · 4 pictures × $0.04 ≈ $0.16');
    """)


def test_the_change_button_opens_the_options_of_the_screen() -> None:
    """The Change button opens the options of the screen, where the service
    is chosen."""

    run("""
        const screen = await open();
        const change = testid(screen.root, 'ref-card-engine-change');
        assert.equal(change.tagName, 'BUTTON');
        assert.equal(change.className, 'ds-btn ds-btn--secondary ds-btn--sm');
        const sheet = await openOptions(screen.root);
        const runOn = sheet.querySelector('[data-testid="refcard-run-on"]');
        assert.ok(runOn, 'the options of the screen have no service');
        const service = serviceChip(sheet, 'krea2');
        assert.ok(service, 'the options of the screen have no cloud service');
    """)


def test_a_card_in_one_picture_is_drawn_on_this_mac() -> None:
    """A card in one picture is drawn on this Mac: the card says so, and it
    has no Change, because there is nothing to change."""

    run("""
        const screen = await open();
        const sheet = await openOptions(screen.root);
        const onePicture = sheet.querySelector('[data-testid="refcard-one-picture"]');
        assert.ok(onePicture, 'the options of the screen have no card in one picture');
        onePicture.click();
        await flush(); await flush();
        const name = testid(screen.root, 'ref-card-engine-name');
        assert.equal(name.textContent, 'ComfyUI Edit');
        const where = testid(screen.root, 'ref-card-engine-where');
        assert.equal(where.textContent, 'This Mac · Free');
        assert.equal(screen.root.querySelector('[data-testid="ref-card-engine-change"]'),
          null, 'the card of a card in one picture has a Change');
    """)
