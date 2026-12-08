"""The upscale screen: the places a picture may be made bigger in.

The screen of the upscale offers the upscaler of the page and every
ComfyUI that publishes the picture upscale. These tests read the screen
in node with a fake studio: the services it may use are the ones under
test, and the jobs it makes are the ones that were asked for.

The browser path is the vendored upscaler of the page, and it is read
here as it is: the picture that was picked is shown at once, with the
size it will have.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"
CATALOG = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "outcomes.json"

#: The files of the screen, in the order of the page.
FILES = ["upscale.js", "upscale-comfy.js", "upscale-quick.js"]


HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const WEB = process.argv[1];
const CATALOG = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));

/* ---- a little DOM ----------------------------------------------------- */

function makeNode(tag) {
  const node = {
    tagName: tag,
    children: [],
    attributes: {},
    style: {},
    className: '',
    disabled: false,
    parentNode: null,
    classList: {
      add() {}, remove() {}, contains() { return false; }
    },
    setAttribute(name, value) { this.attributes[name] = String(value); },
    getAttribute(name) { return this.attributes[name]; },
    removeAttribute(name) { delete this.attributes[name]; },
    appendChild(child) {
      if (!child) return child;
      /* The real DOM moves a node that is put somewhere else. */
      if (child.parentNode) child.parentNode.removeChild(child);
      this.children.push(child);
      child.parentNode = this;
      return child;
    },
    removeChild(child) {
      const index = this.children.indexOf(child);
      if (index >= 0) this.children.splice(index, 1);
      child.parentNode = null;
      return child;
    },
    replaceChild(fresh, old) {
      const index = this.children.indexOf(old);
      if (index >= 0) this.children[index] = fresh;
      fresh.parentNode = this;
      old.parentNode = null;
      return old;
    },
    addEventListener(name, handler) { this.onclick = handler; },
    querySelector(selector) {
      const wanted = selector.match(/data-testid=["']([^"']+)/);
      return wanted ? findByTestId(this, wanted[1]) : null;
    },
    querySelectorAll() { return []; },
    get firstChild() { return this.children.length ? this.children[0] : null; }
  };
  let text = '';
  Object.defineProperty(node, 'textContent', {
    get() { return text; },
    set(value) {
      text = String(value);
      /* The real DOM empties a node when its text is set to nothing. */
      if (value === '') node.children.length = 0;
    }
  });
  return node;
}

/* The words of a node and of everything under it. */
function textOf(node) {
  if (!node) return '';
  let out = node.textContent || '';
  node.children.forEach((child) => { out += ' ' + textOf(child); });
  return out.trim();
}

/* The first node with that testid, anywhere under the node. */
function findByTestId(node, testid) {
  if (!node) return null;
  if (node.getAttribute && node.getAttribute('data-testid') === testid) return node;
  for (const child of node.children || []) {
    const found = findByTestId(child, testid);
    if (found) return found;
  }
  return null;
}

/* Every node with that testid, anywhere under the node. */
function allByTestId(node, testid, found) {
  const out = found || [];
  if (!node) return out;
  if (node.getAttribute && node.getAttribute('data-testid') === testid) out.push(node);
  (node.children || []).forEach((child) => allByTestId(child, testid, out));
  return out;
}

/* ---- the fake studio -------------------------------------------------- */

function makeUi(picked, root) {
  const ui = {
    el: (tag, className, text) => {
      const node = makeNode(tag);
      if (className) node.className = className;
      if (text !== undefined && text !== null) node.textContent = String(text);
      return node;
    },
    button: (className, label, onClick, options) => {
      const opts = options || {};
      const node = makeNode('button');
      node.className = className || 'ds-btn ds-btn--secondary';
      if (label !== undefined && label !== null && label !== '') {
        node.appendChild(ui.el('span', 'btn-label', String(label)));
      }
      if (opts.testid) node.setAttribute('data-testid', opts.testid);
      if (opts.disabled) node.disabled = true;
      if (typeof onClick === 'function') node.onclick = onClick;
      return node;
    },
    /* The engine card of the screen: the name of the engine, the place it
       runs in, and the Change that opens the options. */
    engineCard: (options) => {
      const opts = options || {};
      const card = makeNode('div');
      card.className = 'engine-card';
      const name = makeNode('div');
      name.setAttribute('data-testid', (opts.testid || 'engine-card') + '-name');
      const where = makeNode('div');
      where.setAttribute('data-testid', (opts.testid || 'engine-card') + '-where');
      card.appendChild(name);
      card.appendChild(where);
      if (typeof opts.onChange === 'function') {
        const change = makeNode('button');
        change.setAttribute('data-testid', opts.changeTestid || 'engine-card-change');
        change.onclick = opts.onChange;
        card.appendChild(change);
      }
      return {
        root: card,
        set: (one, two) => {
          name.textContent = one;
          where.textContent = two;
        }
      };
    },
    /* The options of the screen: a sheet of its own, with the row of the
       places in it. The fake sheet is put in the screen, so that the
       tests may find what is in it. */
    optionsPanel: (options) => {
      const opts = options || {};
      const host = makeNode('div');
      const sheet = makeNode('div');
      sheet.appendChild(host);
      const paint = () => {
        ui.clear(host);
        if (typeof opts.paint === 'function') opts.paint(host);
      };
      return {
        gear: makeNode('button'),
        open: () => {
          paint();
          if (!sheet.parentNode && root) root.appendChild(sheet);
          return sheet;
        },
        refresh: paint,
        close: () => {},
        host: () => (sheet.parentNode ? host : null),
        sheet: () => sheet
      };
    },
    clear: (node) => {
      while (node && node.firstChild) node.removeChild(node.firstChild);
      return node;
    },
    pickJob: async () => picked,
    pollJob: async () => ({
      job_id: 'job-1', state: 'completed',
      artifacts: [{
        artifact_id: 'made-artifact', media_type: 'image', mime_type: 'image/png',
        byte_size: 10, width: 4096, height: 6144,
        url: '/api/jobs/job-1/artifacts/made-artifact'
      }]
    }),
    confirmOffBox: async () => true,
    errorPanel: () => makeNode('div'),
    guideButton: () => makeNode('button'),
    importPicture: async () => ({}),
    beforeAfter: () => makeNode('div')
  };
  return ui;
}

function makeState(connectors, tools) {
  const list = Array.isArray(connectors) ? connectors : [];
  return {
    connectors: () => list,
    eligible: (operation) => list.filter((spec) => spec && spec.kind !== 'browser' &&
      spec.state === 'active' && spec.configured === true &&
      (spec.capabilities || []).some((one) => one && one.id === operation)),
    capability: (connectorId, capabilityId) => {
      const spec = list.filter((one) => one && one.id === connectorId)[0];
      const found = ((spec && spec.capabilities) || []).filter(
        (one) => one && one.id === capabilityId)[0];
      return found || null;
    },
    engineUsable: (engine) => Boolean(engine) && engine.proven !== false &&
      !engine.unavailable_reason,
    tool: (id) => (tools && tools[id]) ? tools[id] : {available: true, reason: null},
    load: async () => ({})
  };
}

/* The studio of the test, with the screen of the upscale mounted. */
async function setup(options) {
  const opts = options || {};
  const posts = [];
  const api = {
    posts: posts,
    post(path, body) {
      posts.push({path: path, body: body});
      return Promise.resolve({job_id: 'job-1'});
    },
    get(path) { return Promise.resolve({}); },
    artifactUrl(jobId, artifactId) {
      return '/api/jobs/' + jobId + '/artifacts/' + artifactId;
    },
    messageOf(error) { return String((error && error.message) || error); }
  };
  const root = makeNode('div');
  const StudioMac = {
    ui: makeUi(opts.picked || null, root),
    state: makeState(opts.connectors || [], opts.tools || null),
    api: api,
    screens: {},
    router: {go: () => {}, reportError: () => {}},
    upscaleWebSR: {modeInfo: () => ({networkName: 'websr'})}
  };
  const window = {
    StudioMac: StudioMac, AbortController: AbortController, URL: URL, fetch: fetch,
    setTimeout: setTimeout, clearTimeout: clearTimeout, console: console
  };
  const context = {
    window: window, console: console, AbortController: AbortController, URL: URL,
    fetch: fetch, setTimeout: setTimeout, clearTimeout: clearTimeout
  };
  FILES.forEach((name) => {
    vm.runInNewContext(fs.readFileSync(WEB + '/' + name, 'utf8'), context);
  });
  const handle = StudioMac.screens['#upscale'].mount(root);
  await new Promise((resolve) => setImmediate(resolve));
  return {S: StudioMac, root: root, handle: handle, posts: posts};
}

/* The options of the screen: the card of the screen opens them, and the
   row of the places is in the sheet. */
async function openOptions(studio) {
  const change = findByTestId(studio.root, 'upscale-engine-card-change');
  assert.ok(change, 'the card of the screen has no Change');
  change.onclick();
}

/* The picture the operator picks: a finished picture of the gallery. */
const PICKED = {
  job_id: 'source-job',
  state: 'completed',
  artifacts: [{
    artifact_id: 'source-artifact', media_type: 'image', mime_type: 'image/png',
    byte_size: 10, width: 1024, height: 1536,
    url: '/api/jobs/source-job/artifacts/source-artifact',
    thumbnail_url: '/api/jobs/source-job/artifacts/source-artifact/thumb'
  }]
};

/* The services of a Mac with a ComfyUI in the room. The browser is the
   upscaler of the page. */
function services(engines) {
  return [
    {
      id: 'browser_upscale', label: 'On-device browser upscale', kind: 'browser',
      state: 'active', configured: true, enabled: true, privacy_class: 'local_only',
      capabilities: [{
        id: 'browser_upscale', engines: [
          {id: 'balanced', label: 'Balanced', proven: true},
          {id: 'best', label: 'Best', proven: true}]
      }]
    },
    {
      id: 'local_comfy', label: 'This Mac', kind: 'local', state: 'active',
      configured: true, enabled: true, privacy_class: 'local_only',
      capabilities: [{
        id: 'image_upscale', engines: engines || [
          {id: 'esrgan_2x', label: 'Real-ESRGAN 2x', proven: true},
          {id: 'esrgan_4x', label: 'Real-ESRGAN 4x', proven: true}]
      }]
    }
  ];
}
"""


def run_node(assertions: str) -> None:
    """Read the screen of the upscale, then run JavaScript assertions."""

    script = (
        "const FILES = "
        + json.dumps(FILES)
        + ";\n"
        + HARNESS
        + "(async () => {\n"
        + textwrap.dedent(assertions)
        + "\nconsole.log('DONE');\n})().catch((e) => { console.error(e); process.exit(1); });"
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB), str(CATALOG)],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_row_of_the_places_names_the_browser_and_every_comfyui() -> None:
    """One chip for the page, and one for every service that may do it."""

    run_node(
        """
        const studio = await setup({connectors: services()});
        await openOptions(studio);
        const browser = findByTestId(studio.root, 'upscale-run-on-browser');
        const thisMac = findByTestId(studio.root, 'upscale-run-on-local_comfy');
        assert.ok(browser, 'the browser is one of the places');
        assert.ok(thisMac, 'the ComfyUI of this Mac is one of the places');
        assert.equal(textOf(browser), 'In this browser');
        assert.equal(textOf(thisMac), 'This Mac · ComfyUI');
        """
    )


def test_the_engines_of_the_service_are_the_choices_of_the_size() -> None:
    """2x and 4x, and only what the machine holds."""

    run_node(
        """
        const studio = await setup({connectors: services()});
        await openOptions(studio);
        findByTestId(studio.root, 'upscale-run-on-local_comfy').onclick();
        const two = findByTestId(studio.root, 'upscale-engine-esrgan_2x');
        const four = findByTestId(studio.root, 'upscale-engine-esrgan_4x');
        assert.ok(two, 'the 2x engine is offered');
        assert.ok(four, 'the 4x engine is offered');
        assert.equal(textOf(two), 'Real-ESRGAN 2x');
        assert.equal(textOf(four), 'Real-ESRGAN 4x');

        /* A machine without the 2x file does not offer the 2x engine. */
        const one = await setup({connectors: services([
          {id: 'esrgan_4x', label: 'Real-ESRGAN 4x', proven: true}])});
        await openOptions(one);
        findByTestId(one.root, 'upscale-run-on-local_comfy').onclick();
        assert.ok(findByTestId(one.root, 'upscale-engine-esrgan_4x'),
          'the 4x engine is offered');
        assert.equal(findByTestId(one.root, 'upscale-engine-esrgan_2x'), null,
          'the 2x engine is not offered');
        """
    )


def test_the_run_makes_the_job_of_the_picture_and_the_engine() -> None:
    """The body of the job is the one the service takes."""

    run_node(
        """
        const studio = await setup({connectors: services(), picked: PICKED});
        await openOptions(studio);
        findByTestId(studio.root, 'upscale-run-on-local_comfy').onclick();
        await findByTestId(studio.root, 'upscale-pick').onclick();
        findByTestId(studio.root, 'upscale-engine-esrgan_4x').onclick();
        /* The button says where the work is done. */
        assert.equal(textOf(findByTestId(studio.root, 'upscale-comfy-run')),
          'Upscale on This Mac · ComfyUI');
        await findByTestId(studio.root, 'upscale-comfy-run').onclick();
        assert.equal(studio.posts.length, 1, 'one job was made');
        assert.equal(studio.posts[0].path, '/api/jobs');
        /* The body is read through JSON: it was made in the world of the
           screen, and its prototype is not the one of this test. */
        assert.deepEqual(JSON.parse(JSON.stringify(studio.posts[0].body)), {
          tool_id: 'upscale',
          connector_id: 'local_comfy',
          capability: 'image_upscale',
          prompt: '',
          engine_id: 'esrgan_4x',
          inputs: [{
            role: 'reference_image',
            source: 'job_artifact',
            id: 'source-job',
            artifact_id: 'source-artifact'
          }],
          offbox_consent: true
        });
        """
    )


def test_the_service_that_is_off_takes_the_place_of_the_browser() -> None:
    """No WebGPU: the ComfyUI is the place, and it runs."""

    run_node(
        """
        const studio = await setup({
          connectors: services(),
          picked: PICKED,
          tools: {upscale: {available: false, reason: 'Needs Chrome or Safari 26.'}}
        });
        const note = findByTestId(studio.root, 'upscale-unavailable');
        assert.ok(note, 'the note is there');
        assert.ok(textOf(note).indexOf('Needs Chrome or Safari 26.') >= 0, textOf(note));
        assert.ok(textOf(note).indexOf('browser') >= 0,
          'the note is about the browser only: ' + textOf(note));
        /* The ComfyUI is the place that is chosen, and it runs. */
        const run = findByTestId(studio.root, 'upscale-comfy-run');
        assert.ok(run, 'the service is on the screen');
        await findByTestId(studio.root, 'upscale-pick').onclick();
        assert.equal(run.disabled, false, 'the run is ready');
        await run.onclick();
        assert.equal(studio.posts.length, 1, 'the job was made on the service');
        assert.equal(studio.posts[0].body.connector_id, 'local_comfy');
        """
    )


def test_the_browser_stays_the_place_when_it_can() -> None:
    """The page is the place of today, and its own flow is untouched."""

    run_node(
        """
        const studio = await setup({connectors: services(), picked: PICKED});
        await openOptions(studio);
        assert.equal(findByTestId(studio.root, 'upscale-unavailable'), null,
          'nothing is said about a place that works');
        assert.ok(findByTestId(studio.root, 'upscale-mode-balanced'),
          'the flow of the page is on the screen');
        assert.equal(findByTestId(studio.root, 'upscale-engines'), null,
          'the service is not on the screen yet');
        /* The ComfyUI comes when it is chosen. */
        findByTestId(studio.root, 'upscale-run-on-local_comfy').onclick();
        assert.ok(findByTestId(studio.root, 'upscale-engines'),
          'the service is on the screen now');
        assert.equal(findByTestId(studio.root, 'upscale-mode-balanced'), null,
          'the flow of the page is not on the screen any more');
        """
    )


def test_the_offers_are_the_engines_of_both_places() -> None:
    """The screen offers the engines of the page and of the service."""

    run_node(
        """
        const studio = await setup({connectors: services()});
        const offers = studio.S.screens['#upscale'].offers(services());
        const ofBrowser = offers.filter((one) => one.capability === 'browser_upscale');
        const ofService = offers.filter((one) => one.capability === 'image_upscale');
        assert.deepEqual(Array.from(ofBrowser, (one) => one.engineId).sort(),
          ['balanced', 'best']);
        assert.deepEqual(Array.from(ofService, (one) => one.engineId).sort(),
          ['esrgan_2x', 'esrgan_4x']);
        ofService.forEach((one) => {
          assert.equal(one.connectorId, 'local_comfy');
          assert.equal(one.screen, '#upscale');
          assert.equal(one.mode, 'upscale');
          assert.equal(one.choice, 'upscale');
          assert.equal(one.usable, true);
        });
        /* Every offer is one the catalog of the studio knows. */
        const outcome = CATALOG.filter((one) => one.id === 'upscale')[0];
        assert.ok(outcome, 'the catalog knows the upscale');
        offers.forEach((one) => {
          assert.ok(outcome.capabilities.indexOf(one.capability) >= 0,
            one.capability + ' is an outcome of the catalog');
        });
        """
    )


def test_the_picked_picture_is_shown_with_the_size_it_will_have() -> None:
    """The picture is there at once, on the service and on the page."""

    run_node(
        """
        const studio = await setup({connectors: services(), picked: PICKED});
        await openOptions(studio);
        findByTestId(studio.root, 'upscale-run-on-local_comfy').onclick();
        await findByTestId(studio.root, 'upscale-pick').onclick();
        const chosen = findByTestId(studio.root, 'upscale-chosen');
        assert.ok(chosen, 'the picture that was picked is shown');
        assert.ok(textOf(chosen).indexOf('1024 × 1536 → 2048 × 3072') >= 0, textOf(chosen));
        /* The size follows the choice: the 4x engine makes it four times. */
        findByTestId(studio.root, 'upscale-engine-esrgan_4x').onclick();
        const bigger = findByTestId(studio.root, 'upscale-chosen');
        assert.ok(textOf(bigger).indexOf('1024 × 1536 → 4096 × 6144') >= 0, textOf(bigger));

        /* The page shows it too: the page makes it twice as big. */
        const other = await setup({connectors: services(), picked: PICKED});
        await findByTestId(other.root, 'upscale-pick').onclick();
        const inPage = findByTestId(other.root, 'upscale-chosen');
        assert.ok(inPage, 'the picture that was picked is shown on the page');
        assert.ok(textOf(inPage).indexOf('1024 × 1536 → 2048 × 3072') >= 0, textOf(inPage));
        """
    )
