"""Fix a spot: the picture that is fixed, the words, and the request.

The screens themselves are run in node with a small DOM and a small
``StudioMac``: the real screen code answers, the real agent seam is
asked, and the request that leaves the screen is read.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


#: A DOM small enough to read and a ``StudioMac`` small enough to trust.
HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const plain = (value) => JSON.parse(JSON.stringify(value));

/* ---- a small DOM ---- */

function makeNode(tag) {
  const node = {
    tagName: String(tag || 'div').toUpperCase(),
    children: [],
    get childNodes() { return this.children; },
    parentNode: null,
    attrs: {},
    listeners: {},
    style: {},
    className: '',
    textContent: '',
    value: '',
    selectionStart: 0,
    selectionEnd: 0,
    selectionDirection: 'none',
    scrollTop: 0,
    hidden: false,
    disabled: false,
    isConnected: true,
    classList: {
      set: new Set(),
      add(name) { this.set.add(name); },
      remove(name) { this.set.delete(name); },
      contains(name) { return this.set.has(name); },
      toggle(name, on) {
        const want = on === undefined ? !this.set.has(name) : !!on;
        if (want) { this.set.add(name); } else { this.set.delete(name); }
        return want;
      }
    },
    appendChild(child) {
      if (!child) { return child; }
      child.parentNode = node;
      node.children.push(child);
      return child;
    },
    insertBefore(child, before) {
      if (!child) { return child; }
      child.parentNode = node;
      const at = before ? node.children.indexOf(before) : -1;
      if (at < 0) { node.children.push(child); } else { node.children.splice(at, 0, child); }
      return child;
    },
    replaceChild(next, old) {
      const at = node.children.indexOf(old);
      if (at < 0) { return old; }
      next.parentNode = node;
      node.children[at] = next;
      return old;
    },
    removeChild(child) {
      const at = node.children.indexOf(child);
      if (at >= 0) { node.children.splice(at, 1); }
      child.parentNode = null;
      return child;
    },
    remove() {
      if (node.parentNode) { node.parentNode.removeChild(node); }
      node.isConnected = false;
    },
    setAttribute(name, value) { node.attrs[name] = String(value); },
    getAttribute(name) { return node.attrs[name] === undefined ? null : node.attrs[name]; },
    removeAttribute(name) { delete node.attrs[name]; },
    addEventListener(name, fn) {
      if (!node.listeners[name]) { node.listeners[name] = []; }
      node.listeners[name].push(fn);
    },
    removeEventListener(name, fn) {
      const list = node.listeners[name] || [];
      const at = list.indexOf(fn);
      if (at >= 0) { list.splice(at, 1); }
    },
    dispatchEvent(event) {
      let current = node;
      while (current) {
        const list = (current.listeners[event.type] || []).slice();
        list.forEach((fn) => fn.call(current, event));
        current = event.bubbles ? current.parentNode : null;
      }
      return true;
    },
    focus() { node.focused = true; document.activeElement = node; },
    blur() {},
    /* The caret of a field: the screens ask for it when they repaint. */
    select() {
      node.selectionStart = 0;
      node.selectionEnd = String(node.value || '').length;
    },
    setSelectionRange(start, end, direction) {
      node.selectionStart = start;
      node.selectionEnd = end;
      node.selectionDirection = direction || 'none';
    },
    contains(other) {
      if (other === node) { return true; }
      return node.children.some((child) => child.contains && child.contains(other));
    },
    getBoundingClientRect() { return {left: 0, top: 0, width: 100, height: 100}; },
    setPointerCapture() {},
    releasePointerCapture() {},
    querySelector(selector) { return node.querySelectorAll(selector)[0] || null; },
    querySelectorAll(selector) {
      const found = [];
      (function walk(current) {
        current.children.forEach((child) => {
          if (matches(child, selector)) { found.push(child); }
          walk(child);
        });
      })(node);
      return found;
    }
  };
  return node;
}

function matches(node, selector) {
  const sel = String(selector || '').trim();
  if (!sel) { return false; }
  if (sel.charAt(0) === '.') {
    const cls = sel.slice(1);
    return String(node.className || '').split(/\s+/).indexOf(cls) >= 0;
  }
  if (sel.charAt(0) === '[') {
    const found = /^\[([\w-]+)(?:=["']?([^"'\]]*)["']?)?\]$/.exec(sel);
    if (!found) { return false; }
    const value = node.getAttribute(found[1]);
    if (value === null) { return false; }
    if (found[2] === undefined) { return true; }
    return value === found[2];
  }
  return node.tagName === sel.toUpperCase();
}

const roots = [];
const documentRoot = makeNode('body');
const document = {
  body: documentRoot,
  activeElement: null,
  createElement: (tag) => makeNode(tag),
  createElementNS: (_ns, tag) => makeNode(tag),
  querySelector(selector) {
    for (const root of roots) {
      const found = root.querySelector(selector);
      if (found) { return found; }
    }
    return documentRoot.querySelector(selector);
  },
  querySelectorAll(selector) {
    const all = [];
    roots.forEach((root) => {
      root.querySelectorAll(selector).forEach((node) => { all.push(node); });
    });
    documentRoot.querySelectorAll(selector).forEach((node) => { all.push(node); });
    return all;
  },
  addEventListener() {},
  removeEventListener() {}
};

/* ---- the Mac the screens talk to ---- */

const BOOTSTRAP = {
  connectors: [
    {
      id: 'local_comfy', label: 'This Mac', kind: 'local', state: 'active',
      configured: true, privacy_class: 'onbox',
      capabilities: [
        {
          id: 'edit',
          engines: [{
            id: 'qwen_image_edit', label: 'Qwen Image Edit', family_label: 'Qwen',
            max_refs: 4, default_speed_lora: false
          }]
        },
        {
          id: 't2i',
          engines: [{id: 'flux', label: 'Flux', family_label: 'Flux', max_refs: 4}]
        }
      ]
    },
    {
      id: 'pictures_elsewhere', label: 'Pictures elsewhere', kind: 'pictures_elsewhere', state: 'active',
      configured: true, privacy_class: 'onbox',
      capabilities: [
        {
          id: 'edit',
          engines: [{
            id: 'qwen_image_edit', label: 'Qwen Image Edit', family_label: 'Qwen',
            max_refs: 4
          }]
        }
      ]
    }
  ],
  limits: {max_references: 4, max_references_per_engine: {qwen_image_edit: 4}},
  system: {}
};

const apiCalls = {get: [], post: []};
const answers = {};
const work = {};
const api = {
  async get(path) {
    apiCalls.get.push(path);
    if (Object.prototype.hasOwnProperty.call(answers, path)) {
      const answer = answers[path];
      return typeof answer === 'function' ? answer(path) : answer;
    }
    if (path.indexOf('/api/loras/picker') === 0) { return {items: []}; }
    if (path === '/api/bootstrap') { return BOOTSTRAP; }
    if (path === '/api/preferences') { return {}; }
    if (path === '/api/apps') { return {photo: [], video: []}; }
    if (path === '/api/settings/prompts') { return {prompts: []}; }
    if (path.indexOf('/api/jobs?') === 0) { return {items: [], total: 0, pages: 1}; }
    if (path.indexOf('/api/comfy-outputs') === 0) { return {items: [], total: 0, pages: 1}; }
    if (path.indexOf('/api/assets') === 0) { return {items: []}; }
    if (path.indexOf('/api/covers/links') === 0) { return {items: []}; }
    return {};
  },
  async post(path, body) {
    apiCalls.post.push({path: path, body: plain(body)});
    return {job_id: 'made-job', state: 'queued'};
  },
  async estimate() { return {low_s: 10, high_s: 20}; },
  artifactUrl(jobId, artifactId) {
    return '/api/jobs/' + encodeURIComponent(jobId) +
      '/artifacts/' + encodeURIComponent(artifactId);
  },
  messageOf(err) { return String((err && err.message) || err); },
  codeOf(err) { return (err && err.code) || ''; }
};

const routes = [];
const errors = [];
const router = {
  go(route) { routes.push(String(route)); },
  reportError(err) { errors.push(err); }
};
const fmt = {
  when() { return 'just now'; },
  dateTime() { return 'Nov 27, 2026, 9:14 PM EST'; },
  clock() { return '0:01'; },
  ordinal() { return 'first'; },
  minutes() { return 'one minute'; },
  rangeWords() { return 'ten to twenty seconds'; },
  waiting() { return 'waiting'; },
  running() { return 'running'; },
  bytes() { return 'a few bytes'; },
  clipLength() { return 'a few seconds'; }
};
const wording = {this: () => 'the Mac', This: () => 'The Mac'};

/* ---- the shared helpers of the studio ---- */

const boxPickers = [];
const overflows = [];
const dockActions = [];
const toasts = [];

function uiEl(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) { node.className = cls; }
  if (text !== undefined && text !== null) { node.textContent = String(text); }
  return node;
}

/* The estimate helper is the one of the studio: the screens ask it, so
   it is the real one and not a stub. It is loaded in a context of its
   own, so that the helpers of this harness stay the ones of the test. */
const estimateWindow = {StudioMac: {}, setTimeout, clearTimeout};
const estimateContext = vm.createContext({window: estimateWindow, console, setTimeout, clearTimeout});
vm.runInContext(fs.readFileSync(__COMPONENTS__, 'utf8'), estimateContext);
const estimateRequest = estimateWindow.StudioMac.ui.estimateRequest;

const uiBase = {
  el: uiEl,
  estimateRequest: estimateRequest,
  clear(node) {
    if (!node) { return; }
    node.children.slice().forEach((child) => { node.removeChild(child); });
  },
  button(className, label, onClick, options) {
    const opts = options || {};
    const node = uiEl('button', className || 'ds-btn ds-btn--secondary');
    node.type = 'button';
    node.label = label;
    if (label !== undefined && label !== null && label !== '') {
      node.appendChild(uiEl('span', 'btn-label', String(label)));
    }
    if (opts.testid) { node.setAttribute('data-testid', opts.testid); }
    if (opts.disabled) { node.disabled = true; }
    if (opts.ariaLabel) { node.setAttribute('aria-label', opts.ariaLabel); }
    if (opts.title) { node.setAttribute('title', opts.title); }
    if (typeof onClick === 'function') { node.addEventListener('click', onClick); }
    return node;
  },
  iconButton(name, label, onClick, options) {
    const opts = options || {};
    const node = uiEl('button', 'icon-btn' + (opts.className ? ' ' + opts.className : ''));
    node.type = 'button';
    node.label = label;
    node.setAttribute('aria-label', String(label || ''));
    if (opts.testid) { node.setAttribute('data-testid', opts.testid); }
    if (opts.title) { node.setAttribute('title', opts.title); }
    if (typeof onClick === 'function') { node.addEventListener('click', onClick); }
    return node;
  },
  withClear(field) {
    const box = uiEl('div', 'field-with-clear');
    box.appendChild(field);
    const tools = uiEl('div', 'row prompt-clear');
    const clear = uiBase.button('ds-btn ds-btn--sm ds-btn--ghost', 'Clear', () => {
      field.value = '';
      (field.listeners.input || []).forEach((fn) => fn({type: 'input', target: field}));
      if (typeof field.focus === 'function') { field.focus(); }
    }, {icon: 'close', ariaLabel: 'Clear', testid: 'field-clear'});
    tools.appendChild(clear);
    box.appendChild(tools);
    return box;
  },
  boxPicker(options) {
    const opts = options || {};
    boxPickers.push(opts);
    const wrap = uiEl('div', 'preview');
    const image = uiEl('img');
    image.src = opts.url || '';
    wrap.appendChild(image);
    return wrap;
  },
  optionsPanel(options) {
    const opts = options || {};
    let host = null;
    return {
      gear: uiEl('button', 'icon-btn'),
      close() {},
      refresh() {
        if (!host) { return; }
        uiBase.clear(host);
        if (typeof opts.paint === 'function') { opts.paint(host); }
      }
    };
  },
  pictureOptions() { return uiEl('div', 'picture-options'); },
  sizeCustomRows() { return []; },
  engineSizes() { return []; },
  guideButton() { return uiEl('button', 'icon-btn'); },
  privacyOf() { return 'On this Mac'; },
  needsConsent() { return false; },
  async confirmOffBox() { return true; },
  workingStatus() {
    return {
      node: uiEl('div', 'working'), running: false,
      set() {}, lost() {}, since() {}, stop() {}
    };
  },
  async pollJob() { return null; },
  beforeAfter() { return uiEl('div', 'before-after'); },
  toast(message) { toasts.push(String(message)); },
  setLabel(node, text) {
    if (!node) { return node; }
    const label = node.querySelector('.btn-label');
    if (label) { label.textContent = String(text); } else { node.textContent = String(text); }
    return node;
  },
  readWork(key) { return work[key] || null; },
  saveWork(key, value) { work[key] = value; },
  clearWork(key) { delete work[key]; },
  WORK_KEYS: {edits: 'edits', create: 'create'},
  async pickJob() { return null; },
  async pickAsset() { return null; },
  async pickPictures() { return []; },
  async chooseFile() { return null; },
  async chooseFiles() { return []; },
  async toPng() { return null; },
  async importPicture() { return null; },
  openDialog(dialog) { document.body.appendChild(dialog); return dialog; },
  closeDialog(dialog) { if (dialog) { dialog.remove(); } },
  openSheet(options) {
    const opts = options || {};
    const dialog = uiEl('dialog', 'sheet');
    if (opts.body) { dialog.appendChild(opts.body); }
    document.body.appendChild(dialog);
    return {
      dialog: dialog,
      close() {},
      setDock(actions) { dockActions.push(actions || []); }
    };
  },
  dockFooter(actions) {
    dockActions.push(actions || []);
    return uiEl('div', 'sheet-dock');
  },
  dockAction(label, options) {
    const opts = options || {};
    return uiBase.button('ds-btn ds-btn--secondary', label, opts.onClick,
      {testid: opts.testid, icon: opts.icon});
  },
  /* The one picker every screen asks for: the gallery, a library, or a
     file of this device. */
  sourcePicker(options) {
    const opts = options || {};
    const name = opts.testid || 'source-picker';
    const row = uiEl('div', 'action-dock source-picker');
    row.setAttribute('data-testid', name);
    row.setAttribute('data-media-kind', String(opts.kind || 'picture'));
    row.appendChild(uiBase.dockAction(opts.galleryLabel || 'Gallery',
      {icon: 'image', testid: name + '-gallery', onClick: opts.onGallery}));
    row.appendChild(uiBase.dockAction(opts.libraryLabel || 'Library',
      {icon: 'references', testid: name + '-library', onClick: opts.onLibrary}));
    row.appendChild(uiBase.dockAction(opts.uploadLabel || 'Upload',
      {icon: 'upload', testid: name + '-upload', onClick: opts.onUpload}));
    return row;
  },
  overflowMenu(items) { overflows.push(items || []); return {close() {}}; },
  advisor: {
    button(onClick) { const node = uiEl('button', 'ds-btn'); node.onClick = onClick; return node; },
    levelChip() { return uiEl('button', 'chip'); },
    paintLevel() {},
    async improve() {}
  },
  icon() { return uiEl('span', 'ds-icon'); },
  emptyState() { return uiEl('div', 'empty'); },
  errorPanel() { return uiEl('div', 'error'); },
  skeletons() { return uiEl('div', 'skeletons'); },
  waitingState() { return uiEl('div', 'waiting'); },
  async copyText() { return true; },
  shareFile() {},
  async uploadEach() { return {done: 0, firstError: null}; },
  batchMessage() { return 'done'; },
  async openPicker() { return null; },
  loraControls() { return uiEl('div', 'loras'); }
};

/* Anything the screens ask for that is not listed above is a helper
   that is not under test: it answers with an empty node. */
const ui = new Proxy(uiBase, {
  get(target, key) {
    if (typeof key === 'symbol') { return undefined; }
    if (key === 'then' || key === 'catch' || key === 'finally') { return undefined; }
    if (Object.prototype.hasOwnProperty.call(target, key)) { return target[key]; }
    return function () { return uiEl('div', 'stub'); };
  },
  has() { return true; }
});

/* ---- the page the screens live in ---- */

const window = {
  StudioMac: {ui: ui, api: api, router: router, fmt: fmt, wording: wording, screens: {}},
  document: document,
  setTimeout: setTimeout,
  clearTimeout: clearTimeout,
  setInterval: setInterval,
  clearInterval: clearInterval,
  localStorage: {getItem: () => null, setItem: () => {}, removeItem: () => {}},
  sessionStorage: {getItem: () => null, setItem: () => {}, removeItem: () => {}},
  addEventListener() {},
  removeEventListener() {},
  confirm: () => Promise.resolve(true)
};
window.window = window;
const context = vm.createContext(window);
for (const file of process.argv.slice(1)) {
  vm.runInContext(fs.readFileSync(file, 'utf8'), context);
}
const S = window.StudioMac;

/* ---- the helpers the tests use ---- */

const unhandled = [];
process.on('unhandledRejection', (err) => { unhandled.push(err); });

function mount(route) {
  const root = makeNode('div');
  roots.push(root);
  const screen = S.screens[route];
  if (!screen) { throw new Error('there is no such screen: ' + route); }
  const handle = screen.mount(root);
  return {root: root, handle: handle};
}

function controller() {
  const entry = S.agentScreens.current();
  return entry ? entry.controller : null;
}

async function settle(rounds) {
  const count = rounds === undefined ? 60 : rounds;
  for (let index = 0; index < count; index += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

function click(node) {
  assert.ok(node, 'there is something to click');
  (node.listeners.click || []).forEach((fn) => fn({type: 'click', target: node}));
}

function type(node, value) {
  assert.ok(node, 'there is a field to write in');
  node.value = value;
  (node.listeners.input || []).forEach((fn) => fn({type: 'input', target: node}));
}

function nothingBroke() {
  assert.deepEqual(unhandled.map((err) => String((err && err.stack) || err)), [],
    'nothing was left unanswered');
  assert.deepEqual(errors.map((err) => String((err && err.message) || err)), [],
    'no error was reported');
}

function aJob(jobId, state, artifacts) {
  return {job_id: jobId, state: state, artifacts: artifacts};
}

function anImage(artifactId, url) {
  return {artifact_id: artifactId, media_type: 'image', url: url || ('/pictures/' + artifactId + '.png')};
}
"""


def run_node(files: list[str], assertions: str, timeout: int = 40) -> None:
    """Run the web screens in node and check what they do."""

    script = HARNESS.replace("__COMPONENTS__", json.dumps(str(WEB / "components.js"))) + (
        "(async () => {\n"
        + textwrap.dedent(assertions)
        + "\nconsole.log('DONE');\n"
        + "})().catch((err) => {\n"
        + "  console.error(err && err.stack ? err.stack : err);\n"
        + "  process.exit(1);\n"
        + "});\n"
    )
    try:
        result = subprocess.run(
            ["node", "-e", script, *[str(WEB / name) for name in files]],
            text=True,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as expired:
        raise AssertionError(
            "the screens did not settle in " + str(timeout) + " seconds:\n"
            + str(expired.stdout or "") + str(expired.stderr or "")
        ) from expired
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


PHOTO_EDITS = ["state.js", "agent-seam.js", "styles.js", "apps.js", "photo-edits.js"]


def test_no_masked_edit_service_does_not_fall_back_to_whole_picture_editing() -> None:
    run_node(
        PHOTO_EDITS,
        """
        BOOTSTRAP.connectors = [Object.assign({}, BOOTSTRAP.connectors[0], {id: 'cloud_picture'})];
        await S.state.load();
        answers['/api/jobs/j1'] = aJob('j1', 'completed', [anImage('a1')]);
        answers['/api/jobs/j1/recipe'] = {prompt: 'a hat'};
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'a1'});
        mount('#photo-edits');
        await settle();
        boxPickers[boxPickers.length - 1].set({x: 0.1, y: 0.2, width: 0.3, height: 0.4});
        assert.equal(controller().readState().ready, false);
        await controller().make();
        assert.equal(apiCalls.post.length, 0);
        nothingBroke();
        """,
    )


def test_a_late_picture_load_failure_does_not_close_another_edit() -> None:
    run_node(
        PHOTO_EDITS,
        """
        let rejectPicture;
        answers['/api/jobs/j1'] = () => new Promise((resolve, reject) => { rejectPicture = reject; });
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'a1'});
        mount('#photo-edits');
        await settle();
        assert.ok(rejectPicture);
        await controller().setMode('free');
        await controller().setControl('words', 'keep these words');
        rejectPicture(new Error('offline'));
        await settle();
        assert.equal(controller().readState().mode, 'free');
        assert.equal(controller().readState().controls.words.value, 'keep these words');
        assert.equal(toasts.length, 0);
        nothingBroke();
        """,
    )


def test_missing_original_words_still_allows_a_spot_edit() -> None:
    run_node(
        PHOTO_EDITS,
        """
        answers['/api/jobs/j1'] = aJob('j1', 'completed', [anImage('a1')]);
        answers['/api/jobs/j1/recipe'] = () => Promise.reject(new Error('no recipe'));
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'a1'});
        const view = mount('#photo-edits');
        await settle();
        const field = view.root.querySelector('[data-testid="recipe-text"]');
        assert.equal(field.value, '');
        type(field, ' a blue sky ');
        boxPickers[boxPickers.length - 1].set({x: 0, y: 0, width: 1, height: 0.3});
        await controller().make();
        assert.equal(apiCalls.post.length, 1);
        assert.equal(apiCalls.post[0].body.prompt, 'a blue sky');
        nothingBroke();
        """,
    )


def test_the_handoff_opens_the_picture_that_was_asked_for() -> None:
    run_node(
        PHOTO_EDITS,
        """
        answers['/api/jobs/j1'] = aJob('j1', 'completed', [
          anImage('a1'), anImage('a2')
        ]);
        answers['/api/jobs/j1/recipe'] = {prompt: 'a cat on a wall'};
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'a2'});
        const view = mount('#photo-edits');
        await settle();
        const c = controller();
        assert.ok(c, 'the screen gave its hand to the agent panel');
        const read = c.readState();
        assert.equal(read.mode, 'box', 'the box edit is open');
        assert.equal(read.inputs.picture.items.length, 1);
        assert.equal(read.inputs.picture.items[0].job_id, 'j1');
        const field = view.root.querySelector('[data-testid="recipe-text"]');
        assert.ok(field, 'there is a field of words');
        assert.equal(field.value, 'a cat on a wall', 'the words of the picture are there');
        assert.equal(field.maxLength, 6000);
        assert.ok(boxPickers.length, 'the picture is drawn');
        assert.ok(boxPickers.every((picker) => picker.url === '/pictures/a2.png'),
          'the picture that was asked for, and not the first one');
        assert.equal(view.root.querySelector('[data-testid="recipe-prompt"]'), null,
          'the prompt is not shown twice');
        assert.equal(view.root.querySelector('[data-testid="recipe-choose"]'), null,
          'the picture is not chosen again');
        assert.equal(view.root.querySelector('[data-testid="recipe-upload"]'), null,
          'the picture is not uploaded again');
        assert.equal(view.root.querySelector('[data-testid="recipe-find"]'), null,
          'nothing is found by name');
        assert.equal(view.root.querySelector('[data-testid="recipe-extra-choose"]'), null,
          'there is no second picture');
        assert.equal(read.controls.find, undefined);
        assert.equal(read.controls.take, undefined);
        assert.equal(read.controls.prompt, undefined);
        assert.equal(read.controls.words.value, 'a cat on a wall');
        nothingBroke();
        """,
    )


def test_a_handoff_of_another_screen_is_left_where_it_is() -> None:
    run_node(
        PHOTO_EDITS,
        """
        S.state.setHandoff({intent: 'open-job', jobId: 'other'});
        mount('#photo-edits');
        await settle();
        assert.deepEqual(plain(S.state.peekHandoff()), {intent: 'open-job', jobId: 'other'},
          'the handoff of another screen stays where it is');
        assert.equal(controller().readState().mode, null, 'the list of the edits is shown');
        nothingBroke();
        """,
    )


def test_a_fix_of_a_picture_that_is_not_there_is_refused() -> None:
    run_node(
        PHOTO_EDITS,
        """
        answers['/api/jobs/j1'] = aJob('j1', 'completed', [anImage('a1')]);
        answers['/api/jobs/j1/recipe'] = {prompt: 'a cat'};
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'nope'});
        mount('#photo-edits');
        await settle();
        assert.equal(controller().readState().mode, null, 'the list of the edits is shown');
        assert.ok(toasts.length, 'the screen says why');
        assert.equal(boxPickers.length, 0, 'no picture is drawn');
        nothingBroke();
        """,
    )


def test_a_fix_waits_for_a_box_and_for_words() -> None:
    run_node(
        PHOTO_EDITS,
        """
        answers['/api/jobs/j1'] = aJob('j1', 'completed', [anImage('a1'), anImage('a2')]);
        answers['/api/jobs/j1/recipe'] = {prompt: ''};
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'a2'});
        mount('#photo-edits');
        await settle();
        const c = controller();
        assert.equal(c.readState().ready, false, 'it is not ready yet');
        await c.make();
        assert.equal(apiCalls.post.length, 0, 'nothing is sent without words');
        await c.setControl('words', 'a red hat');
        await c.make();
        assert.equal(apiCalls.post.length, 0, 'nothing is sent without a box');
        boxPickers[boxPickers.length - 1].set({x: 0.1, y: 0.2, width: 0.3, height: 0.4});
        assert.equal(c.readState().ready, true, 'it is ready now');
        await c.make();
        assert.equal(apiCalls.post.length, 1, 'the edit is sent');
        const body = apiCalls.post[0].body;
        assert.equal(body.tool_id, 'photo-edits');
        assert.equal(body.capability, 'edit');
        assert.equal(body.connector_id, 'local_comfy');
        assert.equal(body.engine_id, 'qwen_image_edit');
        assert.equal(body.prompt, 'a red hat', 'the words are the prompt');
        assert.equal(body.width, null);
        assert.equal(body.height, null);
        assert.equal(body.edit_size, 'match', 'the picture keeps its size');
        assert.deepEqual(body.inputs, [{
          role: 'reference_image', source: 'job_artifact', id: 'j1', artifact_id: 'a2'
        }], 'the picture that is fixed is named exactly');
        assert.deepEqual(body.edit_box, {x: 0.1, y: 0.2, width: 0.3, height: 0.4});
        assert.equal(body.parent_job_id, 'j1', 'the fix is a child of the picture');
        assert.equal(body.references, undefined, 'the old references do not travel');
        assert.equal(body.edit_find, undefined);
        assert.equal(body.extra_find, undefined);
        assert.equal(body.edit_expand, undefined);
        nothingBroke();
        """,
    )


def test_a_late_answer_never_overwrites_the_words_of_the_operator() -> None:
    run_node(
        PHOTO_EDITS,
        """
        let release = null;
        answers['/api/jobs/j1'] = aJob('j1', 'completed', [anImage('a2')]);
        answers['/api/jobs/j1/recipe'] = () => new Promise((resolve) => { release = resolve; });
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'a2'});
        const view = mount('#photo-edits');
        await settle();
        assert.ok(release, 'the recipe of the picture was asked for');
        const field = view.root.querySelector('[data-testid="recipe-text"]');
        assert.ok(field, 'there is a field of words');
        type(field, 'my own words');
        assert.equal(controller().readState().controls.words.value, 'my own words');
        release({prompt: 'the words of the old job'});
        await settle();
        assert.equal(controller().readState().controls.words.value, 'my own words',
          'the late answer does not overwrite the words');
        assert.equal(view.root.querySelector('[data-testid="recipe-text"]').value, 'my own words');
        nothingBroke();
        """,
    )


def test_leaving_the_fix_leaves_the_ordinary_edits_alone() -> None:
    run_node(
        PHOTO_EDITS,
        """
        answers['/api/jobs/j1'] = aJob('j1', 'completed', [anImage('a2')]);
        answers['/api/jobs/j1/recipe'] = {prompt: 'a cat'};
        S.state.setHandoff({intent: 'fix-spot', jobId: 'j1', artifactId: 'a2'});
        const view = mount('#photo-edits');
        await settle();
        click(view.root.querySelector('[data-testid="recipe-back"]'));
        await settle();
        assert.equal(controller().readState().mode, null, 'the list of the edits is shown');
        click(view.root.querySelector('[data-testid="recipe-box"]'));
        await settle();
        const read = controller().readState();
        assert.equal(read.mode, 'box');
        assert.ok(view.root.querySelector('[data-testid="recipe-choose"]'),
          'the ordinary box edit still chooses its picture');
        assert.ok(view.root.querySelector('[data-testid="recipe-prompt"]'),
          'the ordinary box edit still shows its prompt');
        assert.ok(view.root.querySelector('[data-testid="recipe-extra-choose"]'),
          'the ordinary box edit still takes a second picture');
        assert.ok(read.controls.prompt);
        await controller().setControl('words', 'a red hat');
        boxPickers[boxPickers.length - 1].set({x: 0.1, y: 0.2, width: 0.3, height: 0.4});
        await controller().make();
        assert.equal(apiCalls.post.length, 1);
        const body = apiCalls.post[0].body;
        assert.deepEqual(body.references, [{job_id: 'j1', artifact_id: 'a2'}], 'the ordinary edit keeps the selected artifact');
        assert.equal(body.inputs, undefined);
        assert.equal(body.parent_job_id, undefined);
        assert.equal(body.edit_find, undefined);
        assert.ok(body.prompt.indexOf('a red hat') >= 0, 'the words are in the prompt');
        assert.ok(body.prompt !== 'a red hat', 'the ordinary prompt is wrapped');
        nothingBroke();
        """,
    )


def test_the_gallery_offers_a_fix_of_the_picture_it_shows() -> None:
    run_node(
        ["state.js", "agent-seam.js", "gallery.js"],
        """
        answers['/api/jobs/g1'] = aJob('g1', 'completed', [anImage('ga1')]);
        answers['/api/jobs/g2'] = aJob('g2', 'completed', [
          {artifact_id: 'ga2', media_type: 'video', url: '/clips/ga2.mp4'}
        ]);
        S.state.setHandoff({intent: 'open-job', jobId: 'g1'});
        mount('#gallery');
        await settle();
        const more = document.querySelector('[data-testid="gallery-more"]');
        nothingBroke();
        assert.ok(more, 'the viewer of the picture is open');
        click(more);
        const items = overflows[overflows.length - 1];
        const fix = items.filter((item) => item.testid === 'gallery-fix-spot')[0];
        assert.ok(fix, 'a fix of the picture is offered');
        assert.ok(items.filter((item) => item.testid === 'gallery-cutout')[0],
          'the other actions are still there');
        fix.onClick();
        assert.deepEqual(plain(S.state.peekHandoff()),
          {intent: 'fix-spot', jobId: 'g1', artifactId: 'ga1'});
        assert.equal(routes[routes.length - 1], '#photo-edits');

        S.state.setHandoff({intent: 'open-job', jobId: 'g2'});
        mount('#gallery');
        await settle();
        assert.equal(document.querySelector('[data-testid="gallery-more"]'), null,
          'a clip is not fixed');
        nothingBroke();
        """,
    )


def test_the_details_of_a_job_offer_a_fix_of_a_finished_picture() -> None:
    run_node(
        ["state.js", "job-detail.js"],
        """
        answers['/api/jobs/d1'] = aJob('d1', 'completed', [anImage('da1')]);
        answers['/api/jobs/d2'] = aJob('d2', 'completed', [
          {artifact_id: 'da2', media_type: 'video', url: '/clips/da2.mp4'}
        ]);
        answers['/api/jobs/d3'] = aJob('d3', 'running', []);
        S.jobDetail.open('d1');
        await settle();
        let actions = dockActions[dockActions.length - 1];
        let fix = actions.filter((action) => action.testid === 'job-detail-fix-spot')[0];
        assert.ok(fix, 'a fix of the picture is offered');
        fix.onClick();
        assert.deepEqual(plain(S.state.peekHandoff()),
          {intent: 'fix-spot', jobId: 'd1', artifactId: 'da1'});
        assert.equal(routes[routes.length - 1], '#photo-edits');

        S.jobDetail.open('d2');
        await settle();
        actions = dockActions[dockActions.length - 1];
        assert.equal(actions.filter((action) => action.testid === 'job-detail-fix-spot').length, 0,
          'a clip is not fixed');

        S.jobDetail.open('d3');
        await settle();
        actions = dockActions[dockActions.length - 1];
        assert.equal(actions.filter((action) => action.testid === 'job-detail-fix-spot').length, 0,
          'a job that is still on its way is not fixed');
        S.jobDetail.close();
        nothingBroke();
        """,
    )


def test_the_results_of_the_session_may_be_fixed() -> None:
    run_node(
        ["state.js", "agent-seam.js", "covers.js", "recipe-card.js", "create.js"],
        """
        answers['/api/jobs/c1'] = aJob('c1', 'completed', [anImage('ca1')]);
        work['create'] = {jobId: 'c1', startedAt: 1};
        const view = mount('#create');
        await settle();
        const results = S.state.data.results;
        assert.equal(results.length, 1, 'the picture of the session is kept');
        assert.equal(results[0].jobId, 'c1', 'the job of the picture is kept');
        assert.equal(results[0].artifactId, 'ca1', 'the artifact of the picture is kept');
        const fix = view.root.querySelector('[data-testid="create-fix-spot"]');
        assert.ok(fix, 'the picture may be fixed');
        click(fix);
        assert.deepEqual(plain(S.state.peekHandoff()),
          {intent: 'fix-spot', jobId: 'c1', artifactId: 'ca1'});
        assert.equal(routes[routes.length - 1], '#photo-edits');
        nothingBroke();
        """,
    )
