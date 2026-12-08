"""The Describe screen (#describe): the engine card at the top of its form.

The card names the chat service that describes the picture, and the model it
uses. Change opens the options of the screen, where the service and the model
are chosen.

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
# the fourth argument. Describe needs three of them: the state, the shared
# helpers, and the screen itself.
HARNESS = _harness.VIDEO_HARNESS

assert "process.argv[4]" in HARNESS


# What the Mac says about the chat service is in the prelude of the node
# script: the providers, and the one that describes the pictures.


PRELUDE = r"""
/* The Describe screen listens for a paste on the document. */
document.addEventListener = function () {};
document.removeEventListener = function () {};

/* What the Mac says about the chat service: the providers, and the one
   that describes the pictures. */
const PROVIDERS = {
  providers: [
    {id: 'acme', label: 'Acme Chat', short: 'Acme', available: true,
      models: [{id: 'acme-fast', label: 'Acme Fast'},
        {id: 'acme-good', label: 'Acme Good'}]},
    {id: 'other', label: 'Other Chat', short: 'Other', available: true,
      models: [{id: 'other-one', label: 'Other One'}]},
    {id: 'custom', label: 'Custom', short: 'Custom', available: true,
      models: [{id: 'house', label: 'House'}]}
  ],
  in_effect: {
    describe: {provider: 'acme', model: 'acme-fast'}
  },
  agent: {providers: ['custom'], custom_local: true}
};

/* The Mac is asked about the chat service, and it answers. Some tests ask
   about other services: the Mac answers with what the test says. */
let answer = PROVIDERS;
const realGet = api.get;
api.get = function (path, options) {
  if (path === '/api/advisor/options') return Promise.resolve(answer);
  return realGet(path, options);
};
function useOptions(next) { answer = next; }

/* The choice of the engine is saved in the preferences, and the Mac keeps
   it: the next answer holds the engine that was chosen. */
api.patch = function (path, body) {
  calls.post.push({path: path, body: body});
  if (path === '/api/preferences' && body && body.describe) {
    answer = Object.assign({}, answer, {in_effect: Object.assign({}, answer.in_effect,
      {describe: body.describe})});
  }
  return Promise.resolve({});
};

/* The screen is opened, and the Mac has had the time to answer. */
async function open() {
  const root = node('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#describe'].mount(root);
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
  assert.equal(section.getAttribute('data-screen'), 'describe');
  return section.childNodes;
}
/* Where one of the children of the screen sits. */
function placeOf(kids, name) {
  return kids.findIndex((kid) => kid.getAttribute('data-testid') === name ||
    (kid.querySelector && kid.querySelector('[data-testid="' + name + '"]')));
}
"""


def run(assertions: str) -> None:
    script = (HARNESS + PRELUDE + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "describe.js"), "#describe"],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_engine_card_is_the_first_thing_in_the_form() -> None:
    """The card sits right under the header of Describe, before every other
    field of the form."""

    run("""
        const screen = await open();
        const kids = kidsOf(screen.root);
        assert.equal(kids[0].className, 'screen-header', 'the header is not first');
        const card = kids[1];
        assert.equal(card.getAttribute('data-testid'), 'describe-engine',
          'the engine card is not the first thing in the form');
        assert.ok(card.classList.contains('engine-card'),
          'the card of Describe is not the shared engine card');
        /* No field of the form comes before the card. */
        const at = placeOf(kids, 'describe-engine');
        assert.ok(placeOf(kids, 'describe') > at, 'the picture tiles come first');
        assert.ok(placeOf(kids, 'describe-direction') > at, 'the focus field comes first');
        assert.ok(placeOf(kids, 'describe-run') > at, 'the run button comes first');
        assert.ok(placeOf(kids, 'describe-paste') > at, 'the paste button comes first');
    """)


def test_the_engine_card_names_the_service_and_the_model() -> None:
    """The first line names the chat service, the second line the model it
    uses and where it runs."""

    run("""
        const screen = await open();
        const name = testid(screen.root, 'describe-engine-name');
        assert.equal(name.textContent, 'Acme');
        const where = testid(screen.root, 'describe-engine-where');
        assert.equal(where.textContent, 'Acme Fast · Cloud · uses your key');
        assert.equal(where.textContent.indexOf('Acme Chat'), -1,
          'the second line says the name of the service again');
        /* The card of every screen is the same card. */
        const change = testid(screen.root, 'describe-engine-change');
        assert.equal(change.className, 'ds-btn ds-btn--secondary ds-btn--sm');
    """)


def test_the_engine_card_says_a_service_at_home_is_free() -> None:
    """The custom service at home, on the tailnet or on this Mac, keeps the
    picture in the house and costs nothing."""

    run("""
        useOptions({
          providers: [
            {id: 'custom', label: 'Custom', short: 'Custom', available: true,
              models: [{id: 'house', label: 'House'}]}
          ],
          in_effect: {describe: {provider: 'custom', model: 'house'}},
          agent: {providers: ['custom'], custom_local: true}
        });
        const screen = await open();
        const name = testid(screen.root, 'describe-engine-name');
        assert.equal(name.textContent, 'Custom');
        const where = testid(screen.root, 'describe-engine-where');
        assert.equal(where.textContent, 'House · At home · Free');
        assert.equal(where.textContent.indexOf('Cloud'), -1,
          'a service at home is not in the cloud');
    """)


def test_the_engine_card_says_a_cloud_service_uses_the_key() -> None:
    """A service in the cloud is not free: the card says that it uses the
    key of the operator."""

    run("""
        const screen = await open();
        const where = testid(screen.root, 'describe-engine-where');
        assert.equal(where.textContent, 'Acme Fast · Cloud · uses your key');
        assert.equal(where.textContent.indexOf('Free'), -1,
          'a service in the cloud is not free');
    """)


def test_change_opens_the_options_of_the_describe() -> None:
    """The Change of the card opens the options of Describe, where the
    service and the model are chosen."""

    run("""
        const screen = await open();
        const change = testid(screen.root, 'describe-engine-change');
        change.click();
        await flush();
        const sheet = document.getElementById('overlay-root');
        const provider = sheet.querySelector('[data-testid="describe-engine-acme"]');
        assert.ok(provider, 'the options of Describe have no provider');
        const model = sheet.querySelector('[data-testid="describe-model-acme-good"]');
        assert.ok(model, 'the options of Describe have no model');
    """)


def test_the_notice_still_says_which_engine_describes() -> None:
    """The notice of Describe stays, and it still names the engine."""

    run("""
        const screen = await open();
        const notice = testid(screen.root, 'describe-engine-notice');
        assert.equal(notice.hidden, false, 'the notice is hidden');
        assert.equal(notice.textContent, 'Describe with Acme Chat · Acme Fast');
    """)


def test_the_card_follows_the_engine_when_it_changes() -> None:
    """When the engine is changed, the card is painted again, and it names
    the new one."""

    run("""
        const screen = await open();
        assert.equal(testid(screen.root, 'describe-engine-name').textContent, 'Acme');
        const change = testid(screen.root, 'describe-engine-change');
        change.click();
        await flush();
        const sheet = document.getElementById('overlay-root');
        const other = sheet.querySelector('[data-testid="describe-engine-other"]');
        assert.ok(other, 'the options of Describe have no provider');
        other.click();
        await flush(); await flush();
        const name = testid(screen.root, 'describe-engine-name');
        assert.equal(name.textContent, 'Other');
        const where = testid(screen.root, 'describe-engine-where');
        assert.equal(where.textContent, 'Other One · Cloud · uses your key');
        const notice = testid(screen.root, 'describe-engine-notice');
        assert.equal(notice.textContent, 'Describe with Other Chat');
    """)
