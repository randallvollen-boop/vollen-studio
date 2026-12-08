"""The engine card of the cards of a recipe.

Every create screen where the engine can be swapped shows the same engine
card at the top of its form: the name of the engine, the service it runs on
and what it costs, and a Change button that opens the options of the screen,
where the service and the engine are chosen.

The cards of a recipe are in the recipe itself, so the card of a card says
which engine makes it, and Change opens the list of the engines of that card.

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
# the fourth argument. The recipe screen loads the same three files: the
# state of the Mac, the shared parts, and the screen itself.
HARNESS = _harness.VIDEO_HARNESS.replace(
    "const ROUTE = process.argv[4];",
    "const ROUTE = '#recipe';",
)

assert "const ROUTE = '#recipe';" in HARNESS


# What the Mac says about the services, and the helpers the tests need.
PRELUDE = r"""
/* The services the Mac publishes: the one that runs here, which does the
   work for nothing, and the tools of this Mac. */
const FREE_SERVICE = {
  id: 'local_comfy', label: 'ComfyUI', kind: 'local', state: 'active',
  enabled: true, configured: true, privacy_class: 'local_only',
  capabilities: [{
    id: 't2i', free: true, inputs: [], min_refs: 0, max_reference_images: 4,
    engines: [{id: 'h3_picture', label: 'H3 Picture', proven: true},
      {id: 'flux', label: 'Flux', proven: true}]
  }, {
    id: 't2v', free: true, inputs: [], min_refs: 0, max_reference_images: 4,
    engines: [{id: 'h3', label: 'H3', proven: true}]
  }, {
    id: 'sfx', free: true, inputs: [], min_refs: 0, max_reference_images: 0,
    engines: [{id: 'stable_audio', label: 'Stable Audio', proven: true}]
  }]
};
const MAC_SERVICE = {
  id: 'local_ffmpeg', label: 'This Mac (ffmpeg)', kind: 'local', state: 'active',
  enabled: true, configured: true, privacy_class: 'local_only',
  capabilities: [{
    id: 'add_sound', free: true, inputs: [], min_refs: 0,
    engines: [{id: 'ffmpeg', label: 'ffmpeg', proven: true}]
  }]
};
const SERVICES = {tools: [], connectors: [FREE_SERVICE, MAC_SERVICE]};

/* A recipe with a card of every kind: a picture, a clip, a sound and a
   sound put into a clip. */
const DOC = {
  recipe_id: 'r1', name: 'A walk', revision: 3, running: false,
  paused_after_restart: false, paused_after_card_id: null,
  created_at: '2026-12-01T10:00:00Z', updated_at: '2026-12-01T10:00:00Z',
  cards: [{
    card_id: 'c1', type: 'picture', title: 'The raven', status: 'waiting',
    job_id: null, inputs: [], output: null, error: null, pause_after: false,
    request: {connector_id: 'local_comfy', capability: 't2i',
      engine_id: 'h3_picture', prompt: 'a raven on a branch'}
  }, {
    card_id: 'c2', type: 'clip', title: 'The raven flies', status: 'waiting',
    job_id: null, inputs: [], output: null, error: null, pause_after: false,
    request: {connector_id: 'local_comfy', capability: 't2v',
      engine_id: 'h3', prompt: 'a raven flies'}
  }, {
    card_id: 'c3', type: 'sound', title: 'The wind', status: 'waiting',
    job_id: null, inputs: [], output: null, error: null, pause_after: false,
    request: {connector_id: 'local_comfy', capability: 'sfx',
      engine_id: 'stable_audio', prompt: 'wind in the trees', sound_seconds: 5}
  }, {
    card_id: 'c4', type: 'add_sound', title: 'The wind on the clip',
    status: 'waiting', job_id: null, inputs: [], output: null, error: null,
    pause_after: false,
    request: {connector_id: 'local_ffmpeg', capability: 'add_sound',
      engine_id: 'ffmpeg', sound_start_s: 0, sound_volume: 1,
      sound_mode: 'replace'}
  }]
};

/* The Mac answers: the services, the preferences, the recipe and its list. */
calls.put = [];
const realGet = api.get;
api.get = function (path, options) {
  if (path === '/api/bootstrap') return Promise.resolve(SERVICES);
  if (path === '/api/preferences') return Promise.resolve({});
  if (path === '/api/recipes') {
    return Promise.resolve({items: [{recipe_id: 'r1', name: 'A walk',
      card_count: DOC.cards.length, updated_at: DOC.updated_at}]});
  }
  if (path === '/api/recipes/r1') return Promise.resolve(JSON.parse(JSON.stringify(DOC)));
  return realGet(path, options);
};
/* The recipe is saved: the Mac says what it kept. */
api.put = function (path, body) {
  calls.put.push({path: path, body: body});
  const saved = JSON.parse(JSON.stringify(DOC));
  saved.name = body.name;
  saved.revision = body.revision + 1;
  saved.cards = body.cards;
  return Promise.resolve(saved);
};
"""


# The helpers the tests need.
HELPERS = r"""
/* The screen, and the recipe it opens. */
async function open() {
  const root = node('div');
  document.body.appendChild(root);
  window.StudioMac.state.setHandoff({intent: 'recipe-open', recipeId: 'r1'});
  const handle = window.StudioMac.screens['#recipe'].mount(root);
  await flush(); await flush();
  return {root: root, handle: handle};
}
function testid(root, name) {
  const found = root.querySelector('[data-testid="' + name + '"]');
  assert.ok(found, 'missing ' + name);
  return found;
}
/* The card of the recipe at the given place, counting from one. */
function cardAt(root, number) {
  const cards = root.querySelectorAll('article');
  assert.ok(cards[number - 1], 'the recipe has no card ' + number);
  return cards[number - 1];
}
/* The list of the engines of a card: the same list the screen had, hidden
   until Change opens it. */
function engineList(root, number) {
  const found = cardAt(root, number).querySelectorAll('select').filter((item) =>
    String(item.className || '').indexOf('recipe-engine') >= 0)[0];
  assert.ok(found, 'the card ' + number + ' has no list of engines');
  return found;
}
/* The Mac saves the recipe a moment after the operator stops. */
async function saved() {
  await new Promise((resolve) => setTimeout(resolve, 800));
  await flush();
  return calls.put;
}
"""


def run(assertions: str) -> None:
    script = (HARNESS + PRELUDE + HELPERS + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "recipe.js")],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_engine_card_names_the_engine_and_the_service() -> None:
    """The first line of the card is the engine that makes the picture, the
    second is the service it runs on: a service that is free says so."""

    run("""
        const screen = await open();
        const card = testid(screen.root, 'recipe-engine-card-1');
        assert.ok(card.classList.contains('engine-card'),
          'the card of the recipe is not the shared engine card');
        const name = testid(screen.root, 'recipe-engine-card-1-name');
        assert.equal(name.textContent, 'H3 Picture');
        const where = testid(screen.root, 'recipe-engine-card-1-where');
        assert.equal(where.textContent, 'ComfyUI · Free');
        assert.equal(where.textContent.indexOf('H3 Picture'), -1,
          'the second line says the name of the engine again');
    """)


def test_the_engine_card_is_at_the_top_of_the_card() -> None:
    """The card of the engine is at the top of the card of the recipe, and
    the list of the engines waits until Change opens it."""

    run("""
        const screen = await open();
        const card = cardAt(screen.root, 1);
        const engine = testid(screen.root, 'recipe-engine-card-1');
        const summary = card.childNodes.filter((child) =>
          String(child.className || '').indexOf('recipe-card-summary') >= 0)[0];
        assert.ok(summary, 'the card has no words');
        assert.ok(card.childNodes.indexOf(engine) < card.childNodes.indexOf(summary),
          'the engine card is not at the top of the card');
        const list = engineList(screen.root, 1);
        assert.equal(list.hidden, true, 'the list of the engines is open before Change');
    """)


def test_change_opens_the_list_of_the_engines_of_the_card() -> None:
    """Change opens the list of the engines of that card, and the list is
    the one the screen had all along."""

    run("""
        const screen = await open();
        const change = testid(screen.root, 'recipe-engine-change-1');
        assert.equal(change.tagName, 'BUTTON');
        const list = engineList(screen.root, 1);
        assert.equal(list.hidden, true, 'the list of the engines is open before Change');
        change.click();
        assert.equal(list.hidden, false, 'Change did not open the list of the engines');
        assert.deepEqual(list.childNodes.map((option) => option.value),
          ['h3_picture', 'flux']);
    """)


def test_picking_an_engine_closes_the_list_and_repaints_the_card() -> None:
    """Picking an engine closes the list, the card names the engine that
    was picked, and the recipe is saved with it."""

    run("""
        const screen = await open();
        testid(screen.root, 'recipe-engine-change-1').click();
        const list = engineList(screen.root, 1);
        list.value = 'flux';
        list.dispatchEvent({type: 'change', target: list});
        await flush();
        const name = testid(screen.root, 'recipe-engine-card-1-name');
        assert.equal(name.textContent, 'Flux');
        const where = testid(screen.root, 'recipe-engine-card-1-where');
        assert.equal(where.textContent, 'ComfyUI · Free');
        const again = engineList(screen.root, 1);
        assert.equal(again.hidden, true, 'the list of the engines stayed open');
        const puts = await saved();
        assert.equal(puts.length, 1, 'the recipe with the new engine was not saved');
        assert.equal(puts[0].body.cards[0].request.engine_id, 'flux');
    """)


def test_a_card_with_one_engine_has_no_change() -> None:
    """A card that no other engine can make has nothing to change: the card
    is there, and the Change is not."""

    run("""
        const screen = await open();
        const name = testid(screen.root, 'recipe-engine-card-2-name');
        assert.equal(name.textContent, 'H3');
        assert.equal(screen.root.querySelector('[data-testid="recipe-engine-change-2"]'), null,
          'a card with one engine has a Change');
    """)


def test_the_sound_card_shows_its_engine_card() -> None:
    """The card of a sound says which engine makes the sound."""

    run("""
        const screen = await open();
        const name = testid(screen.root, 'recipe-engine-card-3-name');
        assert.equal(name.textContent, 'Stable Audio');
        const where = testid(screen.root, 'recipe-engine-card-3-where');
        assert.equal(where.textContent, 'ComfyUI · Free');
    """)


def test_the_add_sound_card_is_fixed_to_ffmpeg() -> None:
    """A sound put into a clip is added by ffmpeg, here on this Mac: the
    card says so, and there is nothing to change."""

    run("""
        const screen = await open();
        const name = testid(screen.root, 'recipe-engine-card-4-name');
        assert.equal(name.textContent, 'ffmpeg');
        const where = testid(screen.root, 'recipe-engine-card-4-where');
        assert.equal(where.textContent, 'This Mac · Free');
        assert.equal(screen.root.querySelector('[data-testid="recipe-engine-change-4"]'), null,
          'the card that adds a sound has a Change');
    """)
