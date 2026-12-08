"""The editions in the browser: the places of the dock, the addresses
that are not there, the walkthrough, the settings and the Agent.

The page is read in node with a fake studio: the bootstrap of the
studio is the one under test, and nothing else is standing by. The
files are read in the order of the page: the state first, then the
screen or the shell under test.

The two editions of the studio are the ones the server ships: the
ChatGPT picture edits and the Grok one. A Mac with no edition is the
whole product, and its dock, its first screen and its walkthrough are
the ones it has always had.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"
EDITIONS = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "editions"

#: The edition of the ChatGPT picture edits.
PICTURE_EDITS = EDITIONS / "chatgpt-picture-edits.json"
#: The edition of Grok.
GROK = EDITIONS / "grok.json"

#: The harness: the page, the studio and the files under test.
HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const WEB = process.argv[1];
const BOOTSTRAP = JSON.parse(process.argv[2]);
const WORLD = JSON.parse(process.argv[3]);
const FILES = process.argv[4].split(',');

/* ---- the page ---------------------------------------------------------- */

function find(root, selector) {
  const attr = selector.match(/\[([a-zA-Z-]+)(?:=["']([^"']*)["'])?\]/);
  const testid = selector.match(/data-testid=["']([^"']+)/);
  const cls = selector.match(/^\.([a-zA-Z0-9_-]+)/);
  const tag = selector.match(/^[a-zA-Z-]+/);
  const found = [];
  const walk = (item) => item.childNodes.forEach((child) => {
    const attrOk = !attr || (child.getAttribute(attr[1]) !== null &&
      (attr[2] === undefined || child.getAttribute(attr[1]) === attr[2]));
    const classOk = !cls || child.className.split(/\s+/).includes(cls[1]);
    if (attrOk && classOk && (!testid || child.getAttribute('data-testid') === testid[1]) &&
        (!tag || child.tagName === tag[0].toUpperCase())) found.push(child);
    walk(child);
  });
  walk(root);
  return found;
}

function node(tag) {
  const item = {nodeType: 1, tagName: String(tag).toUpperCase(), childNodes: [],
    parentNode: null, attributes: {}, style: {}, dataset: {}, value: '', disabled: false,
    hidden: false, className: '', listeners: {}, ownText: '',
    appendChild(child) {
      if (child.parentNode) child.parentNode.removeChild(child);
      child.parentNode = item; item.childNodes.push(child); return child;
    },
    removeChild(child) {
      const index = item.childNodes.indexOf(child);
      if (index >= 0) item.childNodes.splice(index, 1);
      child.parentNode = null; return child;
    },
    replaceChild(fresh, old) {
      const index = item.childNodes.indexOf(old);
      item.childNodes[index] = fresh; fresh.parentNode = item;
      old.parentNode = null; return old;
    },
    setAttribute(name, value) { item.attributes[name] = String(value); },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(item.attributes, name)
        ? item.attributes[name] : null;
    },
    hasAttribute(name) { return item.getAttribute(name) !== null; },
    removeAttribute(name) { delete item.attributes[name]; },
    addEventListener(name, fn) {
      (item.listeners[name] || (item.listeners[name] = [])).push(fn);
    },
    removeEventListener() {},
    dispatchEvent(event) {
      (item.listeners[event.type] || []).forEach((fn) => fn.call(item, event));
    },
    click() { item.dispatchEvent({type: 'click', target: item}); },
    focus() {}, blur() {}, setSelectionRange() {},
    querySelector(selector) { return find(item, selector)[0] || null; },
    querySelectorAll(selector) { return find(item, selector); }
  };
  Object.defineProperty(item, 'firstChild', {get() { return item.childNodes[0] || null; }});
  Object.defineProperty(item, 'nextElementSibling', {get() { return null; }});
  Object.defineProperty(item, 'textContent', {
    get() { return item.ownText + item.childNodes.map((child) => child.textContent).join(''); },
    set(value) { item.childNodes = []; item.ownText = String(value || ''); }
  });
  item.classList = {
    add(name) {
      if (!item.className.split(/\s+/).includes(name)) {
        item.className += (item.className ? ' ' : '') + name;
      }
    },
    remove(name) {
      item.className = item.className.split(/\s+/).filter((value) => value !== name).join(' ');
    },
    contains(name) { return item.className.split(/\s+/).includes(name); },
    toggle(name, on) { if (on) item.classList.add(name); else item.classList.remove(name); }
  };
  return item;
}

const storage = new Map();
const store = {
  getItem(key) { return storage.get(key) || null; },
  setItem(key, value) { storage.set(key, String(value)); },
  removeItem(key) { storage.delete(key); }
};

const elements = {};
['desktop-rail', 'phone-dock', 'route-view', 'app-shell'].forEach((id) => {
  elements[id] = node('div');
  elements[id].id = id;
});

const document = {
  readyState: 'complete',
  body: node('body'),
  documentElement: node('html'),
  activeElement: null,
  title: '',
  createElement: node,
  createElementNS(ns, tag) { return node(tag); },
  getElementById(id) { return elements[id] || null; },
  querySelector(selector) { return find(document.body, selector)[0] || null; },
  querySelectorAll(selector) { return find(document.body, selector); },
  addEventListener() {}
};

/* ---- the studio -------------------------------------------------------- */

/* Every part of the interface the screens ask for. A part that is not
   named here is a node that does nothing: the test is about the rows
   of the screen, not about the parts of the page. */
function anything() {
  const item = node('div');
  item.dialog = node('dialog');
  item.head = node('div');
  item.body = node('div');
  item.repaint = () => {};
  item.close = () => {};
  return item;
}

const uiBase = {
  el: (tag, className, text) => {
    const item = node(tag);
    item.className = className || '';
    item.ownText = text === undefined || text === null ? '' : String(text);
    return item;
  },
  button: (className, text, onClick) => {
    const item = node('button');
    item.className = className || '';
    item.ownText = text === undefined || text === null ? '' : String(text);
    if (onClick) item.addEventListener('click', onClick);
    return item;
  },
  icon: () => node('span'),
  iconButton: (name, label, onClick, options) => {
    const item = node('button');
    if (options && options.testid) item.setAttribute('data-testid', options.testid);
    if (onClick) item.addEventListener('click', onClick);
    return item;
  },
  clear: (item) => { if (item) item.childNodes = []; },
  brandLockup: () => node('div'),
  brandSubline: () => node('div'),
  skeletons: () => node('div'),
  emptyState: () => node('div'),
  statusBadge: () => node('span'),
  errorPanel: () => node('div'),
  guideButton: () => node('button'),
  toast: () => {},
  copyText: () => {},
  supportLinks: () => node('div'),
  openDialog: () => anything(),
  closeDialog: () => {},
  openSheet: (options) => {
    /* The sheet keeps the body it was given: the card of a panel is
       built inside it, and the test reads it there. */
    const sheet = anything();
    if (options && options.body) sheet.body = options.body;
    sheets.push(sheet);
    return sheet;
  },
  overflowMenu: () => {},
  confirmDanger: async () => false,
  restartMac: async () => {},
  sizeValueOf: () => '',
  sizeSummary: () => '',
  sizePicker: () => node('div'),
  sizeDefaultsOf: () => ({}),
  engineSizes: () => [],
  groupEngineChoices: () => [],
  lengthChoicesOf: () => [],
  advisor: {
    options: async () => null,
    DEFAULTS: {enabled: true, level: 'low'},
    LEVELS: [{id: 'low', label: 'Light'}]
  }
};

const ui = new Proxy(uiBase, {
  get(target, name) {
    if (name in target) return target[name];
    return () => anything();
  }
});

/* The sheets that were opened, with the body of each of them. */
const sheets = [];

/* Every call the page makes, and the answers it gets. */
const calls = [];
const mounts = [];
const agentMounts = [];
const PREFERENCES = WORLD.preferences || {};
const SETTINGS = WORLD.settings || {};

let resolveBootstrap = null;
let rejectBootstrap = null;
const bootstrapReady = new Promise((resolve, reject) => {
  resolveBootstrap = resolve;
  rejectBootstrap = reject;
});

const api = {
  get(path) {
    calls.push(['GET', path]);
    if (path === '/api/bootstrap') return bootstrapReady;
    if (path === '/api/preferences') return Promise.resolve(PREFERENCES);
    if (path === '/api/settings') return Promise.resolve(SETTINGS);
    if (path === '/api/settings/providers') return Promise.resolve({providers: []});
    if (path === '/api/advisor/options') return Promise.resolve({providers: []});
    return Promise.resolve({});
  },
  post(path, body) { calls.push(['POST', path]); return Promise.resolve({}); },
  patch(path, body) {
    calls.push(['PATCH', path, body]);
    if (path === '/api/preferences') {
      /* The Mac keeps the walkthrough where it was told to keep it. */
      const kept = body && body.express_setup;
      if (kept) {
        PREFERENCES.express_setup =
          Object.assign({}, PREFERENCES.express_setup, kept);
      }
      return Promise.resolve(PREFERENCES);
    }
    return Promise.resolve({});
  },
  put(path, body) { calls.push(['PUT', path]); return Promise.resolve({}); },
  artifactUrl: () => '',
  codeOf: (err) => String((err && err.code) || ''),
  messageOf: (err) => String((err && err.message) || err)
};

const listeners = {};

const window = {
  location: {hash: '#create'},
  history: {
    replaceState(state, title, url) {
      calls.push(['URL', String(url)]);
      window.location.hash = String(url).split('?')[0];
    }
  },
  document: document,
  localStorage: store,
  sessionStorage: store,
  /* The page never waits for a timer of its own in this test. */
  setTimeout() { return 0; },
  clearTimeout() {},
  setInterval() { return 0; },
  clearInterval() {},
  addEventListener(name, fn) {
    (listeners[name] || (listeners[name] = [])).push(fn);
  },
  removeEventListener(name, fn) {
    const list = listeners[name] || [];
    const index = list.indexOf(fn);
    if (index >= 0) list.splice(index, 1);
  },
  AbortController: AbortController,
  Event: Event,
  StudioMac: {
    ui: ui,
    api: api,
    screens: {},
    router: {go(route) { calls.push(['GO', route]); }, reportError() {}},
    agentScreens: {register() { return () => {}; }, current: () => null},
    agentEvents: {emit() {}, on() {}},
    agentPanel: {
      mount() { agentMounts.push('mount'); },
      paintToggles() {}
    },
    jobDetail: {open() {}},
    covers: {
      sweepState() { return Promise.resolve({}); },
      sweepOf() { return {running: false, done: 0, total: 0}; },
      watchSweep() { return () => {}; }
    },
    wording: {
      this() { return 'this Mac'; }, This() { return 'This Mac'; },
      isMac() { return true; }, leaves() { return 'leaves this Mac'; },
      notePaint() {}, repaintNeeded() { return false; }
    },
    fmt: {
      bytes: () => '', ordinal: () => '', eta: () => '', range: () => '',
      clock: () => '', left: () => ''
    }
  }
};
window.window = window;

/* The browser says that the address has changed. */
function dispatchHashChange() {
  (listeners.hashchange || []).forEach((fn) => fn({type: 'hashchange'}));
}

const context = vm.createContext({
  window, document, console, Node: function Node() {},
  setTimeout, clearTimeout, setInterval, clearInterval, AbortController, Event
});

/* The state of the studio comes first: it is the one that says what
   this Mac has. */
vm.runInContext(fs.readFileSync(WEB + '/state.js', 'utf8'), context);
const S = window.StudioMac;

/* The screens of the page, with the names they carry. */
const SCREEN_TITLES = {
  '#create': 'Quick Create', '#gallery': 'Gallery', '#libraries': 'Libraries',
  '#tools': 'Tools', '#photo-edits': 'Photo edits', '#animate': 'Animate',
  '#edit-video': 'Edit video', '#ref-card': 'Reference card', '#settings': 'Settings',
  '#setup': 'Express setup', '#recipe': 'Recipes', '#admin': 'Admin',
  '#tutorial': 'First-run tutorial', '#upscale': 'Upscale', '#cutout': 'Cut out',
  '#describe': 'Describe a picture', '#frame': 'Frame from a video',
  '#crop': 'Crop and resize', '#card-builder': 'Card builder',
  '#clean-voice': 'Clean voice',
  '#add-sound': 'Add sound', '#prompts': 'Prompts'
};
Object.keys(SCREEN_TITLES).forEach((route) => {
  S.screens[route] = {
    title: SCREEN_TITLES[route],
    mount: function (root) {
      mounts.push(route);
      root.appendChild(ui.el('section', 'screen'));
      return {destroy: function () {}};
    }
  };
});

FILES.forEach((name) => {
  vm.runInContext(fs.readFileSync(WEB + '/' + name, 'utf8'), context);
});

const flush = async () => {
  for (let index = 0; index < 8; index += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
};

/* The rows of the rail and of the dock, in the order they are in. */
function navRoutes(id) {
  const element = document.getElementById(id);
  return Array.from(element.querySelectorAll('[data-route]'),
    (node) => node.getAttribute('data-route'));
}

/* The name a row of the dock carries. */
function navLabels(id) {
  const element = document.getElementById(id);
  return Array.from(element.querySelectorAll('[data-route]'),
    (node) => node.textContent);
}
"""


def run_node(assertions: str, *, bootstrap: dict | None = None, world: dict | None = None,
             files: tuple[str, ...] = ("app.js",)) -> None:
    """Read the page with a fake studio, then run JavaScript assertions."""

    script = (
        HARNESS
        + "(async () => {\n"
        + textwrap.dedent(assertions)
        + "\nconsole.log('DONE');\n})().catch((error) => { console.error(error); process.exit(1); });"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(WEB),
            json.dumps(bootstrap or {}),
            json.dumps(world or {}),
            ",".join(files),
        ],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def bootstrap_of(path: Path) -> dict:
    """The bootstrap of a Mac that has the edition of a file.

    The edition is the one the studio ships: the test follows the file,
    and it does not name a screen of its own.
    """

    book = json.loads(path.read_text(encoding="utf-8"))
    return {
        "tools": [],
        "connectors": [{"id": service, "label": service, "kind": "api",
                        "state": "active", "configured": True}
                       for service in book["services"]],
        "edition": book,
    }


#: The bootstrap of the ChatGPT picture edits.
CHATGPT = bootstrap_of(PICTURE_EDITS)
#: The bootstrap of the Grok edition.
GROK_BOOTSTRAP = bootstrap_of(GROK)


def test_the_dock_lists_the_screens_of_the_edition_and_nothing_else() -> None:
    """The ChatGPT edition has three screens, and the dock has them."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.deepEqual(navRoutes('desktop-rail'),
          ['#photo-edits', '#gallery', '#settings']);
        assert.deepEqual(navRoutes('phone-dock'),
          ['#photo-edits', '#gallery', '#settings']);
        assert.deepEqual(navLabels('phone-dock'),
          ['Photo edits', 'Gallery', 'Settings']);
        """,
        bootstrap=CHATGPT,
    )


def test_the_dock_lists_the_screens_of_the_edition_in_the_order_of_the_edition() -> None:
    """The Grok edition lists six screens, in the order it names them."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.deepEqual(navRoutes('phone-dock'),
          ['#create', '#photo-edits', '#animate', '#edit-video', '#gallery', '#settings']);
        mounts.length = 0;
        window.location.hash = '#tools';
        S.router.render();
        assert.equal(window.location.hash, '#create',
          'the screen the edition opens on takes the place of a hidden one');
        """,
        bootstrap=GROK_BOOTSTRAP,
    )


def test_a_hidden_address_goes_to_the_screen_of_the_edition() -> None:
    """An address of a screen this Mac does not have is put right."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        mounts.length = 0;
        window.location.hash = '#animate';
        S.router.render();
        assert.equal(window.location.hash, '#photo-edits');
        assert.deepEqual(Array.from(mounts), ['#photo-edits']);
        """,
        bootstrap=CHATGPT,
    )


def test_an_old_bookmark_goes_to_the_screen_of_the_edition() -> None:
    """An address of another name is put right before the edition is asked."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        mounts.length = 0;
        window.location.hash = '#hub';
        S.router.render();
        assert.equal(window.location.hash, '#photo-edits');
        assert.deepEqual(Array.from(mounts), ['#photo-edits']);
        """,
        bootstrap=CHATGPT,
    )


def test_an_address_with_a_question_goes_to_the_screen_of_the_edition() -> None:
    """The question of a hidden address is dropped with the address."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        mounts.length = 0;
        window.location.hash = '#animate?step=2';
        S.router.render();
        assert.equal(window.location.hash, '#photo-edits');
        const urls = calls.filter((call) => call[0] === 'URL').map((call) => call[1]);
        assert.equal(urls[urls.length - 1], '#photo-edits', 'the question is dropped');
        assert.deepEqual(Array.from(mounts), ['#photo-edits']);
        """,
        bootstrap=CHATGPT,
    )


def test_the_setup_is_open_on_every_mac() -> None:
    """The walkthrough is not a screen of the product: it is always there."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        mounts.length = 0;
        window.location.hash = '#setup';
        S.router.render();
        assert.equal(window.location.hash, '#setup');
        assert.deepEqual(Array.from(mounts), ['#setup']);
        """,
        bootstrap=CHATGPT,
    )


def test_nothing_is_shown_before_the_mac_has_said_what_it_is() -> None:
    """The first paint waits for the bootstrap as well as the preferences."""

    run_node(
        """
        await flush();
        assert.deepEqual(Array.from(mounts), [], 'no screen is mounted yet');
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.ok(mounts.length > 0, 'the screen of the edition is mounted');
        """,
        bootstrap=CHATGPT,
    )


def test_the_places_of_the_mac_are_empty_before_it_has_said_what_it_is() -> None:
    """The rail and the dock are painted when the Mac has answered."""

    run_node(
        """
        await flush();
        assert.deepEqual(navRoutes('desktop-rail'), [], 'no place is offered yet');
        assert.deepEqual(navRoutes('phone-dock'), [], 'no place is offered yet');
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.deepEqual(navRoutes('phone-dock'),
          ['#photo-edits', '#gallery', '#settings']);
        """,
        bootstrap=CHATGPT,
    )


def test_an_address_that_changes_before_the_mac_has_said_opens_nothing() -> None:
    """A hashchange before the bootstrap does not mount a screen."""

    run_node(
        """
        await flush();
        window.location.hash = '#animate';
        dispatchHashChange();
        await flush();
        assert.deepEqual(Array.from(mounts), [], 'no screen is mounted yet');
        assert.deepEqual(navRoutes('phone-dock'), [], 'no place is offered yet');
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.deepEqual(Array.from(mounts), ['#photo-edits'],
          'the screen of the edition is opened');
        """,
        bootstrap=CHATGPT,
    )


def test_a_mac_that_did_not_answer_shows_nothing() -> None:
    """A bootstrap that fails leaves the studio empty."""

    run_node(
        """
        rejectBootstrap(new Error('the Mac did not answer about itself'));
        await flush();
        assert.deepEqual(Array.from(mounts), [], 'no screen is mounted');
        assert.deepEqual(navRoutes('desktop-rail'), [], 'no place is offered');
        assert.deepEqual(navRoutes('phone-dock'), [], 'no place is offered');
        assert.deepEqual(Array.from(agentMounts), [],
          'the panel of the Agent is not mounted');
        """,
        bootstrap=CHATGPT,
    )


def test_an_address_that_names_no_screen_opens_the_screen_of_the_edition() -> None:
    """An empty address opens the screen the edition names."""

    run_node(
        """
        window.location.hash = '';
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.deepEqual(Array.from(mounts), ['#photo-edits'],
          'the screen of the edition is opened');
        """,
        bootstrap=CHATGPT,
    )


def test_an_address_that_names_no_screen_opens_create_without_an_edition() -> None:
    """Without an edition an empty address opens the screen of today."""

    run_node(
        """
        window.location.hash = '';
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.deepEqual(Array.from(mounts), ['#create'],
          'the screen of today is opened');
        """,
        bootstrap={"tools": [], "connectors": []},
    )


def test_a_mac_without_an_edition_is_the_whole_product() -> None:
    """No edition: the four places of the dock and the first screen."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        assert.deepEqual(navRoutes('phone-dock'),
          ['#create', '#gallery', '#libraries', '#tools']);
        assert.equal(window.location.hash, '#create');
        mounts.length = 0;
        window.location.hash = '#animate';
        S.router.render();
        assert.equal(window.location.hash, '#animate', 'every screen is there');
        assert.deepEqual(Array.from(mounts), ['#animate']);
        """,
        bootstrap={"tools": [], "connectors": []},
    )


#: The world of the walkthrough: the preferences of a Mac that stopped
#: on a step, and the settings of a Mac with one cloud service.
def _setup_world(step: int) -> dict:
    return {
        "preferences": {
            "express_setup": {"done": False, "current_step": step},
            "defaults": {},
            "advisor": {},
        },
        "settings": {
            "services": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                          "needs_key": True, "state": "active"}],
            "connectors": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                            "state": "active", "enabled": True,
                            "capabilities": [{"id": "t2i", "engines": [{"id": "gpt_image"}]}]}],
            "preferences": {},
        },
    }


def test_the_walkthrough_of_a_mac_without_a_picture_service_never_looks_for_one() -> None:
    """A Mac that has no ComfyUI of its own never looks for one."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#setup'].mount(root);
        await flush();
        const asked = calls.filter((call) => call[1] && String(call[1]).indexOf('comfy') >= 0);
        assert.deepEqual(Array.from(asked, (call) => call[0] + ' ' + call[1]), [],
          'the picture service is never asked for');
        assert.ok(!calls.some((call) => call[1] === '/api/settings/runtime'),
          'nothing is written');
        assert.ok(!root.querySelector('[data-testid="setup-comfy-find"]'),
          'the step of this Mac is not there');
        assert.ok(root.querySelector('[data-testid="setup-progress"]').textContent
          .indexOf('Services') >= 0, 'the walkthrough moved on');
        """,
        bootstrap=CHATGPT,
        world=_setup_world(2),
        files=("setup.js",),
    )


def test_the_walkthrough_finishes_on_the_screen_of_the_edition() -> None:
    """The walkthrough ends on the screen this Mac opens on."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#setup'].mount(root);
        await flush();
        const done = root.querySelector('[data-testid="setup-finish"]');
        assert.ok(done, 'the last step is there');
        done.click();
        await flush();
        const went = calls.filter((call) => call[0] === 'GO').map((call) => call[1]);
        assert.deepEqual(Array.from(went), ['#photo-edits']);
        """,
        bootstrap=CHATGPT,
        world=_setup_world(5),
        files=("setup.js",),
    )


def test_the_walkthrough_of_a_mac_without_an_edition_walks_every_step() -> None:
    """Continue goes to the step after this one, and to no other.

    A Mac without an edition shows the five steps it has always shown,
    and every one of them is visited.
    """

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        window.location.hash = '#setup';
        dispatchHashChange();
        await flush();
        const view = document.getElementById('route-view');
        const seen = [];
        for (let index = 0; index < 6; index += 1) {
          const progress = view.querySelector('[data-testid="setup-progress"]');
          assert.ok(progress, 'the walkthrough is painted');
          seen.push(progress.textContent.split(' ')[1]);
          const button = view.querySelector('[data-testid="setup-continue"]');
          if (!button) break;
          button.click();
          await flush();
          dispatchHashChange();
          await flush();
        }
        assert.deepEqual(Array.from(seen), ['1', '2', '3', '4', '5'],
          'every step is visited, and in the order they are shown');
        """,
        bootstrap={"tools": [], "connectors": []},
        world=_setup_world(1),
        files=("app.js", "setup.js"),
    )


def test_the_settings_of_an_edition_have_no_picture_service_and_no_custom_providers() -> None:
    """The rows of a screen this Mac does not have are not drawn."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        assert.ok(!root.querySelector('[data-testid="settings-row-comfy"]'),
          'no picture service of this Mac');
        assert.ok(!root.querySelector('[data-testid="settings-row-custom-providers"]'),
          'no custom provider');
        assert.ok(!root.querySelector('[data-testid="settings-row-defaults"]'),
          'no new-picture defaults');
        assert.ok(!root.querySelector('[data-testid="settings-row-video-defaults"]'),
          'no new-video defaults');
        assert.ok(!root.querySelector('[data-testid="settings-row-edit-video-run-on"]'),
          'no Run on of Edit video');
        assert.ok(!root.querySelector('[data-testid="settings-admin"]'),
          'no Admin');
        assert.ok(!root.querySelector('[data-testid="settings-row-tutorial"]'),
          'no tutorial');
        assert.ok(root.querySelector('[data-testid="settings-row-photo-edits-run-on"]'),
          'the Run on of Photo edits is there');
        """,
        bootstrap=CHATGPT,
        world={
            "preferences": {},
            "settings": {
                "services": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                              "needs_key": True, "state": "active"}],
                "connectors": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                                "state": "active", "enabled": True,
                                "capabilities": [{"id": "edit", "engines": [{"id": "gpt_image"}]}]}],
                "preferences": {},
            },
        },
        files=("settings.js",),
    )


def test_the_private_row_is_there_without_create() -> None:
    """The Private row is a rule of the gallery, not of one screen."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        assert.ok(!root.querySelector('[data-testid="settings-row-defaults"]'),
          'this edition has no Create');
        assert.ok(root.querySelector('[data-testid="settings-row-private-carries"]'),
          'the Private row is there all the same');
        """,
        bootstrap=CHATGPT,
        world={
            "preferences": {},
            "settings": {
                "services": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                              "needs_key": True, "state": "active"}],
                "connectors": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                                "state": "active", "enabled": True,
                                "capabilities": [{"id": "edit", "engines": [{"id": "gpt_image"}]}]}],
                "preferences": {},
            },
        },
        files=("settings.js",),
    )


def test_the_private_row_saves_only_its_own_field() -> None:
    """The switch of the Private row sends nothing but its own answer."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        const row = root.querySelector('[data-testid="settings-row-private-carries"]');
        assert.ok(row, 'the Private row is there');
        row.click();
        await flush();
        const sheet = sheets[sheets.length - 1];
        const box = sheet.body.querySelector(
          '[data-testid="settings-private-carries-to-edits"]');
        assert.ok(box, 'the switch is in the panel');
        assert.equal(box.checked, true, 'the rule is on by default');
        box.checked = false;
        box.dispatchEvent({type: 'change'});
        await flush();
        const patched = calls.filter((call) => call[0] === 'PATCH' &&
          call[1] === '/api/preferences');
        assert.equal(patched.length, 1, 'one change was sent');
        const sent = patched[0][2];
        assert.equal(Object.keys(sent).length, 1,
          'only the Private answer was sent');
        assert.equal(sent.private_carries_to_edits, false);
        """,
        bootstrap=CHATGPT,
        world={
            "preferences": {},
            "settings": {
                "services": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                              "needs_key": True, "state": "active"}],
                "connectors": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                                "state": "active", "enabled": True,
                                "capabilities": [{"id": "edit", "engines": [{"id": "gpt_image"}]}]}],
                "preferences": {},
            },
        },
        files=("settings.js",),
    )


def test_a_failed_private_change_restores_the_confirmed_switch() -> None:
    """A failed save cannot leave the Private switch in an unconfirmed state."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        const row = root.querySelector('[data-testid="settings-row-private-carries"]');
        row.click();
        await flush();
        const sheet = sheets[sheets.length - 1];
        const box = sheet.body.querySelector(
          '[data-testid="settings-private-carries-to-edits"]');
        let rejectPatch = null;
        S.api.patch = (path, body) => {
          calls.push(['PATCH', path, body]);
          return new Promise((resolve, reject) => { rejectPatch = reject; });
        };
        box.checked = false;
        box.dispatchEvent({type: 'change'});
        assert.equal(box.disabled, true, 'the switch waits for the save');
        rejectPatch(new Error('The setting was refused.'));
        await flush();
        const restored = sheet.body.querySelector(
          '[data-testid="settings-private-carries-to-edits"]');
        assert.notEqual(restored, box, 'the panel was repainted after the failure');
        assert.equal(restored.checked, true, 'the last confirmed answer is restored');
        assert.equal(restored.disabled, false, 'the restored switch can be changed');
        """,
        bootstrap=CHATGPT,
        world={
            "preferences": {},
            "settings": {
                "services": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                              "needs_key": True, "state": "active"}],
                "connectors": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                                "state": "active", "enabled": True,
                                "capabilities": [{"id": "edit", "engines": [{"id": "gpt_image"}]}]}],
                "preferences": {},
            },
        },
        files=("settings.js",),
    )


def test_the_service_map_row_is_visible_at_the_end_of_connections() -> None:
    """The help row stays out of More services and at the end of Connections."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        const row = root.querySelector('[data-testid="settings-service-map"]');
        const more = root.querySelector('[data-testid="settings-more-services"]');
        assert.ok(row, 'the service-map row is visible');
        assert.ok(more, 'the rare services stay folded');
        assert.equal(row.parentNode, more.parentNode,
          'the service-map row is in Connections, not in More services');
        const rows = row.parentNode.childNodes;
        assert.equal(rows[rows.length - 1], row,
          'the service-map row is the last Connections row');
        """,
        bootstrap={
            "tools": [],
            "connectors": [{
                "id": "openai", "label": "ChatGPT", "kind": "api",
                "state": "active", "configured": True,
                "capabilities": [{"id": "t2i", "engines": [{"id": "gpt_image"}]}],
            }],
            "outcomes": [{
                "id": "picture", "name": "Make a picture from words",
                "capabilities": ["t2i"],
            }],
        },
        world={
            "preferences": {},
            "settings": {
                "services": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                              "needs_key": True, "state": "active"}],
                "connectors": [{"id": "openai", "label": "ChatGPT", "kind": "api",
                                "state": "active", "enabled": True,
                                "capabilities": [{"id": "t2i", "engines": [{"id": "gpt_image"}]}]}],
                "preferences": {},
            },
        },
        files=("capability-map.js", "settings.js"),
    )


def test_a_mac_without_an_edition_keeps_the_picture_service_row() -> None:
    """No edition: the picture service of this Mac is still a row."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        assert.ok(root.querySelector('[data-testid="settings-row-comfy"]'),
          'the picture service of this Mac is a row');
        assert.ok(root.querySelector('[data-testid="settings-row-custom-providers"]'),
          'the custom providers are a row');
        assert.ok(root.querySelector('[data-testid="settings-row-defaults"]'),
          'the new-picture defaults are a row');
        """,
        bootstrap={"tools": [], "connectors": []},
        world={
            "preferences": {},
            "settings": {
                "services": [],
                "connectors": [],
                "preferences": {},
            },
        },
        files=("settings.js",),
    )


def test_the_agent_refuses_a_screen_this_mac_does_not_have() -> None:
    """The route check of the Agent is the intersection of its own."""

    run_node(
    """
        const loading = S.state.load();
        resolveBootstrap(BOOTSTRAP);
        await loading;
        await flush();
        const routes = Array.from(S.agentCore.allowedRoutes());
        assert.deepEqual(routes, ['#photo-edits', '#settings'],
          'the Gallery is not a screen of the Agent');
        assert.equal(S.agentCore.allowsScreen('#animate'), false);
        assert.equal(S.agentCore.allowsScreen('#photo-edits'), true);
        """,
        bootstrap=CHATGPT,
        files=("agent.js",),
    )


def test_the_agent_of_a_mac_without_an_edition_opens_the_screens_it_always_opened() -> None:
    """No edition: every route of the Agent is there."""

    run_node(
        """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        const routes = Array.from(S.agentCore.allowedRoutes());
        assert.deepEqual(routes,
          ['#create', '#photo-edits', '#animate', '#edit-video', '#ref-card', '#settings']);
        """,
        bootstrap={"tools": [], "connectors": []},
        files=("agent.js",),
    )


# -- the provider of the Agent ------------------------------------------------

#: The options of a Mac whose Agent may not use the provider the operator
#: saved: OpenAI is saved, and xAI is the one that may be picked.
AGENT_OPTIONS = """
const OPTIONS = (provider) => ({
  providers: [
    {id: 'xai', label: 'Grok (xAI)', available: true,
     models: [{id: 'grok-4.20', label: 'Grok 4.20'}]}
  ],
  in_effect: {
    advisor: {provider: 'xai', model: ''},
    describe: {provider: 'xai', model: ''},
    agent: {provider: provider, model: 'gpt-5.5',
      label: provider === 'openai' ? 'OpenAI' : 'Grok (xAI)',
      allowed_in_edition: provider !== 'openai',
      reason: 'OpenAI is not part of this edition.'}
  },
  agent: {providers: ['xai'], custom_local: false, key_patterns: []}
});
"""


def test_the_settings_name_the_provider_of_the_agent_that_is_not_allowed() -> None:
    """The saved provider of the Agent is named, and it is not a chip.

    It is named so that the operator knows why the Agent does not run:
    the provider is not usable in this edition. The provider that may be
    used is still a chip.
    """

    run_node(
        AGENT_OPTIONS
        + """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        S.ui.advisor.options = async () => OPTIONS('openai');
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        root.querySelector('[data-testid="settings-row-agent"]').click();
        await flush();
        const card = sheets[0].body.querySelector('[data-testid="settings-agent"]');
        const notice = card.querySelector('[data-testid="settings-agent-provider-notice"]');
        assert.ok(notice, 'the saved provider is named');
        assert.equal(notice.textContent, 'Saved provider: OpenAI — not usable in this ' +
          'edition. Choose an allowed provider below.');
        assert.ok(!card.querySelector('[data-testid="settings-agent-provider-openai"]'),
          'the provider that is not allowed is not a chip');
        assert.ok(card.querySelector('[data-testid="settings-agent-provider-xai"]'),
          'the allowed provider is a chip');
        assert.ok(!card.querySelector('[data-testid="settings-agent-model-gpt-5.5"]'),
          'no model of the provider that is not here');
        """,
        bootstrap=CHATGPT,
        world={
            "preferences": {"agent": {"provider": "openai", "model": "gpt-5.5"}},
            "settings": {},
        },
        files=("settings.js",),
    )


def test_choosing_an_allowed_provider_saves_it_and_clears_the_notice() -> None:
    """The way out of the notice is a chip: it saves the provider.

    The provider that is saved is the one that may be used here, with
    its own model, and the notice is gone.
    """

    run_node(
        AGENT_OPTIONS
        + """
        resolveBootstrap(BOOTSTRAP);
        await flush();
        let saved = null;
        S.api.patch = (path, body) => {
          if (path === '/api/preferences' && body && body.agent) saved = body.agent;
          return Promise.resolve({agent: body && body.agent});
        };
        S.ui.advisor.options = async () => OPTIONS(saved ? saved.provider : 'openai');
        const root = node('div');
        document.body.appendChild(root);
        S.screens['#settings'].mount(root);
        await flush();
        root.querySelector('[data-testid="settings-row-agent"]').click();
        await flush();
        const card = sheets[0].body.querySelector('[data-testid="settings-agent"]');
        card.querySelector('[data-testid="settings-agent-provider-xai"]').click();
        await flush();
        assert.equal(saved.provider, 'xai');
        assert.equal(saved.model, 'grok-4.20');
        const again = sheets[0].body.querySelector('[data-testid="settings-agent"]');
        assert.ok(!again.querySelector('[data-testid="settings-agent-provider-notice"]'),
          'the notice is gone');
        assert.ok(again.querySelector('[data-testid="settings-agent-provider-xai"]'),
          'the provider that was chosen is a chip');
        """,
        bootstrap=CHATGPT,
        world={
            "preferences": {"agent": {"provider": "openai", "model": "gpt-5.5"}},
            "settings": {},
        },
        files=("settings.js",),
    )
