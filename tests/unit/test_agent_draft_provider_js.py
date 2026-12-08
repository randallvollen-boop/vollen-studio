"""The review of a provider draft, in the browser.

The draft of a provider is drawn in the Custom providers panel of
Settings: the operator reads first what it would do, tests it, and only
then may it be saved. The review is built from the fields of the draft
itself, and nothing of the draft is read back to the Agent.

The page is read in node with a fake studio: the screen of the Settings
is mounted, the panel of the Custom providers is opened, and the review
is read there.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

#: The harness: the page, the studio and the files under test.
HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const WEB = process.argv[1];
const WORLD = JSON.parse(process.argv[2]);

/* ---- the page ------------------------------------------------------------ */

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
    hidden: false, className: '', listeners: {}, ownText: '', open: false,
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

/* ---- the studio ---------------------------------------------------------- */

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
  statusBadge: (text, kind) => {
    const item = node('span');
    item.className = 'status-badge status-badge--' + String(kind || '');
    item.ownText = text === undefined || text === null ? '' : String(text);
    return item;
  },
  errorPanel: () => node('div'),
  guideButton: () => node('button'),
  toast: () => {},
  copyText: () => {},
  supportLinks: () => node('div'),
  openDialog: () => anything(),
  closeDialog: () => {},
  openSheet: (options) => {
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

const SETTINGS = WORLD.settings || {};

const api = {
  get(path) {
    calls.push(['GET', path]);
    if (path === '/api/preferences') return Promise.resolve({});
    if (path === '/api/settings') return Promise.resolve(SETTINGS);
    if (path === '/api/settings/providers') return Promise.resolve({providers: []});
    if (path === '/api/advisor/options') return Promise.resolve({providers: []});
    return Promise.resolve({});
  },
  post(path, body) {
    calls.push(['POST', path, body]);
    if (path === '/api/settings/providers/test') {
      /* The address of the provider answered. */
      return Promise.resolve({ok: true, status: 200, message: 'The address answered.'});
    }
    return Promise.resolve({});
  },
  patch(path, body) { calls.push(['PATCH', path, body]); return Promise.resolve({}); },
  put(path, body) { calls.push(['PUT', path, body]); return Promise.resolve({}); },
  artifactUrl: () => '',
  codeOf: (err) => String((err && err.code) || ''),
  messageOf: (err) => String((err && err.message) || err)
};

const listeners = {};

const window = {
  location: {hash: '#settings'},
  history: {replaceState() {}},
  document: document,
  localStorage: store,
  sessionStorage: store,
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

const context = vm.createContext({
  window, document, console, Node: function Node() {},
  setTimeout, clearTimeout, setInterval, clearInterval, AbortController, Event
});

/* The state of the studio comes first, and the seam with it. */
vm.runInContext(fs.readFileSync(WEB + '/state.js', 'utf8'), context);
vm.runInContext(fs.readFileSync(WEB + '/agent-seam.js', 'utf8'), context);
const S = window.StudioMac;

vm.runInContext(fs.readFileSync(WEB + '/settings.js', 'utf8'), context);

const flush = async () => {
  for (let index = 0; index < 12; index += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
};

/* The Settings, mounted, with the Custom providers panel open and a
   draft of a provider in it. */
async function openDraft(draft) {
  /* The draft waits for the screen: it is in the handoff when the
     Agent panel sends the operator to Settings. */
  S.state.setHandoff({intent: 'provider-draft', definition: draft});
  const root = node('div');
  document.body.appendChild(root);
  S.screens['#settings'].mount(root);
  await flush();
  const sheet = sheets[sheets.length - 1];
  assert.ok(sheet, 'the panel of the Custom providers is open');
  return sheet.body;
}

/* The rows of the review of a draft. */
function reviewRows(panel) {
  const box = panel.querySelector('[data-testid="settings-provider-review"]');
  assert.ok(box, 'the review is there');
  return box.querySelectorAll('[data-testid="settings-provider-review-row"]')
    .map((row) => row.textContent);
}

/* The row of the review that says a thing. */
function rowOf(panel, label) {
  return reviewRows(panel).filter((row) => row.indexOf(label) === 0)[0] || '';
}
"""


def run_settings(assertions: str, *, world: dict | None = None) -> None:
    """Read the screen with a fake studio, then run JavaScript assertions."""

    import json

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
            json.dumps(world or {}),
        ],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


#: A definition of a provider that is right in every way.
DRAFT = """
const DRAFT = {
  schema_version: 1,
  id: 'my_provider',
  display_name: 'My Provider',
  base_url: 'https://api.example.com/v1',
  auth_header: 'Authorization',
  auth_prefix: 'Bearer ',
  enabled: true,
  operations: [{
    operation: 't2i', media_type: 'image', submission_mode: 'sync',
    models: [{id: 'swift', engine_id: 'swift'}],
    submit_method: 'POST', submit_path: '/images',
    request_template: {model: '{model}', prompt: '{prompt}'},
    inline_base64_selector: 'image.b64',
    download_policy: {allowed_hosts: ['cdn.example.com'], max_bytes: 10485760,
                      media_types: ['image/*']},
    cost_model: {currency: 'USD', fixed_ticks_by_model: {swift: 100000000}}
  }]
};
"""


def test_the_review_names_the_hosts_of_the_draft() -> None:
    """The review says where the prompts go and where the results come from.

    The words of the Agent are not in it: the review is built from the
    fields of the draft itself.
    """

    run_settings(
        DRAFT
        + """
        const panel = await openDraft(DRAFT);
        const sends = rowOf(panel, 'Sends your prompts and pictures to:');
        assert.ok(sends.indexOf('api.example.com') >= 0,
          'the host of the address of the draft is named');
        assert.ok(sends.indexOf('https://api.example.com/v1') >= 0,
          'the whole address is named');
        assert.equal(sends.indexOf('other.example.com') >= 0, false,
          'no other host is named');
        const takes = rowOf(panel, 'Takes results from:');
        assert.ok(takes.indexOf('cdn.example.com') >= 0,
          'the host the results come from is named');
        const costs = rowOf(panel, 'Costs:');
        assert.ok(costs.indexOf('swift') >= 0, 'the price of the model is named');
        assert.ok(rowOf(panel, 'Starts:').indexOf('switched off') >= 0,
          'the draft starts switched off');
        """
    )


def test_a_provider_that_sends_a_private_network_is_warned_about() -> None:
    """A draft that may reach a private network says so in a warning."""

    run_settings(
        DRAFT
        + """
        const draft = JSON.parse(JSON.stringify(DRAFT));
        draft.allow_private_network = true;
        const panel = await openDraft(draft);
        const row = panel.querySelectorAll('[data-testid="settings-provider-review-row"]')
          .filter((one) => one.textContent.indexOf('Private network:') === 0)[0];
        assert.ok(row, 'the private network is named');
        assert.ok(row.textContent.indexOf('Allowed') >= 0, 'it is named as allowed');
        assert.ok(row.querySelector('.status-badge--warn'),
          'the warning is shown in the warning style');
        """
    )


def test_a_provider_that_cannot_be_priced_says_so() -> None:
    """A draft whose cost is unknown says that the caps cannot limit it."""

    run_settings(
        DRAFT
        + """
        const draft = JSON.parse(JSON.stringify(DRAFT));
        draft.cost_unknown = true;
        const panel = await openDraft(draft);
        assert.ok(rowOf(panel, 'Costs:').indexOf('spend caps cannot limit it') >= 0,
          'the money of it is not known');
        """
    )


def test_a_draft_is_saved_only_after_a_test_that_passed() -> None:
    """Save waits for a Test, and an edit after it waits for a new one."""

    run_settings(
        DRAFT
        + """
        const panel = await openDraft(DRAFT);
        const save = panel.querySelector('[data-testid="settings-provider-save"]');
        const test = panel.querySelector('[data-testid="settings-provider-test"]');
        assert.ok(save && test, 'the draft has a Test and a Save');
        assert.equal(save.disabled, true, 'Save waits for a Test');
        test.click();
        await flush();
        assert.equal(save.disabled, false, 'the Test passed: the draft may be saved');
        const name = panel.querySelector('[data-testid="settings-provider-name"]');
        name.value = 'Another Provider';
        name.dispatchEvent({type: 'input', target: name});
        await flush();
        assert.equal(save.disabled, true,
          'an edit after the Test waits for a new Test');
        """
    )


def test_the_key_of_a_draft_is_empty() -> None:
    """The key of the draft is never filled: the operator pastes it."""

    run_settings(
        DRAFT
        + """
        const panel = await openDraft(DRAFT);
        const key = panel.querySelector('[data-testid="settings-provider-key"]');
        assert.ok(key, 'the key of the provider is there');
        assert.equal(key.value, '', 'it is empty');
        """
    )


def test_the_agent_never_reads_the_draft_back() -> None:
    """The state of the screen says nothing of the draft."""

    run_settings(
        DRAFT
        + """
        await openDraft(DRAFT);
        const controller = S.agentScreens.current().controller;
        const state = controller.readState();
        const text = JSON.stringify(state);
        assert.equal(text.indexOf('example.com') >= 0, false,
          'the address of the draft is not read back');
        assert.equal(text.indexOf('cdn.example.com') >= 0, false,
          'the host of the results is not read back');
        const section = state.sections.filter((one) => one.name === 'custom_providers')[0];
        assert.ok(section, 'the row of the Custom providers is there');
        assert.equal(section.kind, 'draft', 'it is a row the agent may draft into');
        assert.equal(section.draft, true, 'the agent is told a draft is open');
        """
    )


def test_the_draft_is_filled_in_and_starts_switched_off() -> None:
    """The editor of a draft holds the fields of the draft."""

    run_settings(
        DRAFT
        + """
        const panel = await openDraft(DRAFT);
        const value = (testid) => panel.querySelector('[data-testid="' + testid + '"]').value;
        assert.equal(value('settings-provider-name'), 'My Provider');
        assert.equal(value('settings-provider-id'), 'my_provider');
        assert.equal(value('settings-provider-url'), 'https://api.example.com/v1');
        assert.ok(value('settings-provider-hosts').indexOf('cdn.example.com') >= 0,
          'the hosts of the draft are in the field');
        assert.ok(value('settings-provider-operations').indexOf('t2i') >= 0,
          'the operations of the draft are in the field');
        assert.equal(value('settings-provider-cost-model').indexOf('swift') >= 0, true,
          'the price of the draft is in the field');
        """
    )


def test_the_review_is_read_before_the_fields() -> None:
    """The review of the draft stands at the top of the editor."""

    run_settings(
        DRAFT
        + """
        const panel = await openDraft(DRAFT);
        const editor = panel.querySelector('[data-testid="settings-provider-my_provider"]');
        assert.ok(editor, 'the editor of the draft is there');
        assert.equal(editor.open, true, 'it is open: the operator reads it');
        const first = editor.querySelector('[data-testid="settings-provider-review"]');
        assert.ok(first, 'the review is there');
        const box = editor.querySelector('.step-body');
        assert.equal(box.childNodes[0], first, 'the review is the first thing there');
        """
    )


def test_a_saved_draft_starts_switched_off() -> None:
    """The draft is saved with the provider switched off, whatever it said."""

    run_settings(
        DRAFT
        + """
        const panel = await openDraft(DRAFT);
        const test = panel.querySelector('[data-testid="settings-provider-test"]');
        test.click();
        await flush();
        const save = panel.querySelector('[data-testid="settings-provider-save"]');
        assert.equal(save.disabled, false, 'the Test passed');
        save.click();
        await flush();
        const posted = calls.filter((call) => call[0] === 'POST' &&
          call[1] === '/api/settings/providers')[0];
        assert.ok(posted, 'the draft was saved');
        assert.equal(posted[2].enabled, false, 'the provider starts switched off');
        assert.equal(posted[2].id, 'my_provider');
        """
    )
