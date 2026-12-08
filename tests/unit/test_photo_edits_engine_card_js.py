"""The engine card of the photo edits screen.

Every create screen where the engine can be swapped shows the same engine
card at the top of its form: the name of the engine, the service it runs on
and what the edit costs, and a Change button that opens the options of the
screen, where the service and the engine are chosen.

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
# the fourth argument. The photo edits screen needs two files more: the
# styles the looks come from, and the apps.
HARNESS = _harness.VIDEO_HARNESS.replace(
    "const ROUTE = process.argv[4];",
    "const ROUTE = '#photo-edits';",
).replace(
    "for (const path of [process.argv[1], process.argv[2], process.argv[3]])"
    " vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
    "for (const path of [process.argv[1], process.argv[2], process.argv[3],"
    " process.argv[4], process.argv[5]])"
    " vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
)

assert "process.argv[5]" in HARNESS


# What the Mac says about the services, and the helpers the tests need.
PRELUDE = r"""
/* The services the Mac publishes: one that runs here and costs nothing,
   and one that runs in the cloud and has a price. */
const FREE_SERVICE = {
  id: 'local_comfy', label: 'This Mac', kind: 'local', state: 'active',
  enabled: true, configured: true, privacy_class: 'local_only',
  capabilities: [{
    id: 'edit', free: true, inputs: [], min_refs: 0, max_reference_images: 4,
    engines: [{id: 'comfy_edit', label: 'ComfyUI Edit', proven: true}]
  }]
};
const PAID_SERVICE = {
  id: 'krea2', label: 'Krea', kind: 'api', state: 'active',
  enabled: true, configured: true, privacy_class: 'offbox_media',
  capabilities: [{
    id: 'edit', free: false, inputs: [], min_refs: 0, max_reference_images: 4,
    engines: [{id: 'krea2', label: 'Krea 2', proven: true},
      {id: 'krea2_style', label: 'Krea 2 Style', proven: true}],
    models: [{id: 'krea2-v1', engine_id: 'krea2', label: 'Krea 2 v1'},
      {id: 'krea2-style-v1', engine_id: 'krea2_style', label: 'Krea 2 Style v1'}],
    cost_formula: {fixed_ticks_by_model: {'krea2-v1': 400000000,
      'krea2-style-v1': 500000000}, min_billable_ticks: 0}
  }]
};
const SERVICES = {tools: [], connectors: [FREE_SERVICE, PAID_SERVICE]};

/* The Mac answers: the services, the preferences, the recipe words, the
   apps and the LoRAs of the service of now. */
const realGet = api.get;
api.get = function (path, options) {
  if (path === '/api/bootstrap') return Promise.resolve(SERVICES);
  if (path === '/api/preferences') return Promise.resolve({});
  if (path === '/api/settings/prompts') return Promise.resolve({prompts: []});
  if (path === '/api/apps') return Promise.resolve({photo: [], video: []});
  if (String(path).indexOf('/api/loras/picker') === 0) {
    return Promise.resolve({items: []});
  }
  return realGet(path, options);
};
/* How long an edit takes: the Mac says. */
api.estimate = function () { return Promise.resolve({low_s: 12, high_s: 30}); };

/* The screen, and the edit the operator opens. */
async function open(recipeId) {
  const root = node('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#photo-edits'].mount(root);
  await flush(); await flush();
  const row = root.querySelector('[data-testid="recipe-' + recipeId + '"]');
  assert.ok(row, 'the screen does not offer the edit');
  row.click();
  await flush();
  return {root: root, handle: handle};
}
function testid(root, name) {
  const found = root.querySelector('[data-testid="' + name + '"]');
  assert.ok(found, 'missing ' + name);
  return found;
}
/* The chip of a choice in the options: the service, or the engine. */
function choice(root, testid, id) {
  const chips = root.querySelectorAll('[data-testid="' + testid + '"]');
  const found = chips.filter((chip) => chip.getAttribute('data-option-id') === id)[0];
  assert.ok(found, 'no ' + testid + ' for ' + id);
  return found;
}
"""


def run(assertions: str) -> None:
    script = (HARNESS + PRELUDE + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "styles.js"), str(WEB / "apps.js"), str(WEB / "photo-edits.js")],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_engine_card_is_the_first_thing_in_the_form() -> None:
    """The card is at the top of the form, before the name of the edit and
    before every field of it."""

    run("""
        const screen = await open('free');
        const card = testid(screen.root, 'photo-edits-engine');
        assert.ok(card.classList.contains('engine-card'),
          'the card of the photo edits is not the shared engine card');
        const form = card.parentNode;
        assert.equal(form.childNodes[0], card,
          'the card is not the first thing in the form');
        const title = form.childNodes.filter((child) =>
          String(child.className || '').indexOf('section-title') >= 0)[0];
        assert.ok(title, 'the form has no name for the edit');
        assert.ok(form.childNodes.indexOf(title) > 0,
          'the name of the edit comes before the card');
    """)


def test_the_engine_card_names_the_engine_and_the_service() -> None:
    """The first line is the engine that makes the edit, the second is the
    service it runs on: a service that is free says so."""

    run("""
        const screen = await open('free');
        const name = testid(screen.root, 'photo-edits-engine-name');
        assert.equal(name.textContent, 'ComfyUI Edit');
        const where = testid(screen.root, 'photo-edits-engine-where');
        assert.equal(where.textContent, 'This Mac · Free');
        assert.equal(where.textContent.indexOf('ComfyUI Edit'), -1,
          'the second line says the name of the engine again');
    """)


def test_the_engine_card_says_what_a_paid_service_costs() -> None:
    """A service that is not free says what the edit costs, and the card is
    painted again when the service changes."""

    run("""
        const screen = await open('free');
        const change = testid(screen.root, 'photo-edits-engine-change');
        change.click();
        await flush();
        const sheet = document.getElementById('overlay-root');
        assert.ok(sheet, 'the options of the screen did not open');
        choice(sheet, 'recipe-connector', 'krea2').click();
        await flush();
        const name = testid(screen.root, 'photo-edits-engine-name');
        assert.equal(name.textContent, 'Krea 2');
        const where = testid(screen.root, 'photo-edits-engine-where');
        assert.equal(where.textContent, 'Krea · $0.04');
    """)


def test_the_change_button_opens_the_options_of_the_screen() -> None:
    """The Change button opens the options of the screen, where the service
    and the engine are chosen."""

    run("""
        const screen = await open('free');
        const change = testid(screen.root, 'photo-edits-engine-change');
        assert.equal(change.tagName, 'BUTTON');
        change.click();
        await flush();
        const sheet = document.getElementById('overlay-root');
        const service = sheet.querySelector('[data-testid="recipe-connector"]');
        assert.ok(service, 'the options of the screen have no service');
        const engine = sheet.querySelector('[data-testid="recipe-engine"]');
        assert.ok(engine, 'the options of the screen have no engine');
    """)
