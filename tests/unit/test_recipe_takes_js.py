"""The recipe screen waits, compares two results and keeps one of them."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

/* The smallest DOM the recipe screen needs: elements that hold children,
   remember their listeners and can be walked. */
function makeNode(tag) {
  const node = {
    tagName: String(tag).toUpperCase(),
    children: [],
    attributes: {},
    style: {},
    listeners: {},
    className: '',
    textContent: '',
    value: '',
    checked: false,
    disabled: false,
    type: '',
    src: '',
    alt: '',
    hidden: false,
    open: false,
    id: '',
    appendChild(child) { node.children.push(child); child.parentNode = node; return child; },
    removeChild(child) {
      const index = node.children.indexOf(child);
      if (index >= 0) node.children.splice(index, 1);
      return child;
    },
    replaceChild(next, old) {
      const index = node.children.indexOf(old);
      if (index >= 0) node.children.splice(index, 1, next);
      return old;
    },
    setAttribute(name, value) { node.attributes[name] = String(value); },
    getAttribute(name) { return name in node.attributes ? node.attributes[name] : null; },
    addEventListener(name, fn) { (node.listeners[name] = node.listeners[name] || []).push(fn); },
    removeEventListener(name, fn) {
      const list = node.listeners[name] || [];
      const index = list.indexOf(fn);
      if (index >= 0) list.splice(index, 1);
    },
    classList: {add() {}, remove() {}, contains() { return false; }},
    querySelector() { return null; },
    querySelectorAll() { return []; }
  };
  Object.defineProperty(node, 'firstChild', {
    get() { return node.children.length ? node.children[0] : null; }
  });
  node.fire = (name, event) => {
    (node.listeners[name] || []).forEach((fn) => fn(event || {target: node}));
  };
  return node;
}

const sheets = [];
const timers = [];

const ui = {
  el(tag, className, text) {
    const node = makeNode(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  },
  button(className, label, onClick, options) {
    const node = makeNode('button');
    node.className = className || 'ds-btn ds-btn--secondary';
    node.type = 'button';
    if (label) node.appendChild(ui.el('span', 'btn-label', String(label)));
    const opts = options || {};
    if (opts.disabled) node.disabled = true;
    if (opts.ariaLabel) node.setAttribute('aria-label', opts.ariaLabel);
    if (opts.testid) node.setAttribute('data-testid', opts.testid);
    if (typeof onClick === 'function') node.addEventListener('click', onClick);
    return node;
  },
  iconButton(name, label, onClick) { return ui.button('ds-icon-btn', label, onClick); },
  statusBadge(word) { return ui.el('span', 'status', word); },
  emptyState(text) { return ui.el('div', 'empty', text); },
  clear(node) { while (node && node.firstChild) node.removeChild(node.firstChild); return node; },
  openSheet(options) {
    const dialog = makeNode('dialog');
    const body = makeNode('div');
    if (options && options.body) body.appendChild(options.body);
    dialog.appendChild(body);
    sheets.push(dialog);
    return {dialog: dialog, body: body, close() {}};
  },
  closeDialog() {},
  confirmDanger() { return Promise.resolve(false); }
};

const state = {
  takeHandoff() { return {intent: 'recipe-open', recipeId: 'r1'}; },
  load() { return Promise.resolve({}); },
  loadPreferences() { return Promise.resolve({}); },
  preferences() { return {}; },
  capability() { return null; },
  engineLabel(engine) { return engine && engine.label ? engine.label : ''; },
  setHandoff() {}
};

const calls = [];
let doc = null;

const api = {
  get(path) {
    calls.push({method: 'GET', path: path});
    if (path === '/api/jobs/job-1') {
      return Promise.resolve({artifacts: [{artifact_id: 'a1', media_type: 'image'}]});
    }
    if (path === '/api/jobs/job-2') {
      return Promise.resolve({artifacts: [{artifact_id: 'a2', media_type: 'video'}]});
    }
    return Promise.resolve(doc);
  },
  post(path, json) {
    calls.push({method: 'POST', path: path, json: json});
    return Promise.resolve(doc);
  },
  put(path, json) {
    calls.push({method: 'PUT', path: path, json: json});
    const saved = JSON.parse(JSON.stringify(doc));
    saved.name = json.name;
    saved.revision = doc.revision + 1;
    saved.cards = (json.cards || []).map((card) => {
      const old = saved.cards.filter((item) => item.card_id === card.card_id)[0] || {};
      return Object.assign({}, old, card);
    });
    doc = saved;
    return Promise.resolve(saved);
  },
  del() { return Promise.resolve(null); },
  artifactUrl(jobId, artifactId, thumbnail) {
    const base = '/api/jobs/' + encodeURIComponent(jobId) + '/artifacts/' +
      encodeURIComponent(artifactId);
    return thumbnail ? base + '/thumbnail' : base;
  },
  messageOf(err) { return err && err.message ? err.message : 'Something went wrong.'; },
  codeOf(err) { return err && err.code ? err.code : 'error'; }
};

const window = {
  StudioMac: {ui: ui, state: state, api: api, screens: {}, router: {go() {}}},
  setTimeout(fn, ms) {
    const timer = {fn: fn, ms: ms, cancelled: false};
    timers.push(timer);
    return timer;
  },
  clearTimeout(timer) { if (timer) timer.cancelled = true; },
  setInterval() { return {cancelled: false}; },
  clearInterval() {}
};
window.window = window;
const context = vm.createContext({window: window});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);

function all(node, out) {
  out = out || [];
  out.push(node);
  (node.children || []).forEach((child) => all(child, out));
  return out;
}
function textOf(node) {
  let text = node.textContent || '';
  (node.children || []).forEach((child) => { text += ' ' + textOf(child); });
  return text;
}
function buttonWith(root, label) {
  return all(root).filter((node) => node.tagName === 'BUTTON' &&
    node.children.some((child) => child.textContent === label))[0];
}
function settle(times) {
  let chain = Promise.resolve();
  for (let index = 0; index < (times || 12); index += 1) {
    chain = chain.then(() => new Promise((resolve) => setImmediate(resolve)));
  }
  return chain;
}
function makeDoc() {
  return {
    recipe_id: 'r1', name: 'Takes', revision: 3, running: false,
    paused_after_restart: false, paused_after_card_id: 'card-1',
    created_at: '2026-11-26T10:00:00Z', updated_at: '2026-11-26T10:00:00Z',
    cards: [{
      card_id: 'card-1', type: 'picture', title: 'Source',
      request: {connector_id: 'c', capability: 't2i', engine_id: 'e', prompt: 'Raven'},
      inputs: [], status: 'done', job_id: 'job-2', output: {job_id: 'job-2'},
      error: null, started_at: null, pause_after: false,
      takes: [
        {take_id: 'job-1', job_id: 'job-1', output: {job_id: 'job-1'},
          completed_at: '2026-11-26T10:00:00Z'},
        {take_id: 'job-2', job_id: 'job-2', output: {job_id: 'job-2'},
          completed_at: '2026-11-26T10:05:00Z'}
      ],
      selected_take_id: 'job-2'
    }]
  };
}
"""


def run_node(body: str) -> str:
    """Run one recipe-screen case without a browser."""

    script = HARNESS + textwrap.dedent(body)
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "recipe.js")],
        text=True,
        capture_output=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "DONE" in result.stdout, result.stdout
    return result.stdout


def test_the_pause_choice_is_saved_with_the_recipe() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const boxes = all(root).filter((node) => node.tagName === 'INPUT' &&
            node.getAttribute('aria-label') === 'Pause after this card');
          assert.equal(boxes.length, 1);
          const box = boxes[0];
          assert.equal(box.checked, false);
          box.checked = true;
          box.fire('change', {target: box});

          const timer = timers.filter((item) => !item.cancelled).pop();
          assert.ok(timer, 'the pause choice was not sent to the recipe');
          timer.fn();
          await settle();

          const put = calls.filter((call) => call.method === 'PUT').pop();
          assert.ok(put, 'the recipe was not saved');
          assert.equal(put.path, '/api/recipes/r1');
          assert.equal(put.json.cards[0].pause_after, true);
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_two_results_are_compared_and_one_is_kept() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const compare = buttonWith(root, 'Compare');
          assert.ok(compare, 'there is no way to compare two results');
          compare.fire('click');
          await settle();

          const sheet = sheets[sheets.length - 1];
          assert.ok(sheet, 'the compare sheet did not open');
          const images = all(sheet).filter((node) => node.tagName === 'IMG');
          const videos = all(sheet).filter((node) => node.tagName === 'VIDEO');
          assert.equal(images.length, 1);
          assert.equal(images[0].src, '/api/jobs/job-1/artifacts/a1');
          assert.equal(videos.length, 1);
          assert.equal(videos[0].src, '/api/jobs/job-2/artifacts/a2');
          assert.equal(videos[0].poster, '/api/jobs/job-2/artifacts/a2/poster');
          assert.equal(videos[0].controls, true);
          assert.equal(videos[0].playsInline, true);
          assert.equal(videos[0].preload, 'metadata');
          assert.ok(!videos[0].autoplay, 'a clip must not start on its own');

          const keep = buttonWith(sheet, 'Keep this one');
          assert.ok(keep, 'there is no way to keep a result');
          keep.fire('click');
          await settle();

          const kept = calls.filter((call) => call.method === 'POST' &&
            call.path === '/api/recipes/r1/cards/card-1/keep').pop();
          assert.ok(kept, 'the chosen result was not sent');
          assert.deepEqual(JSON.parse(JSON.stringify(kept.json)), {take_id: 'job-1'});
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_comparison_updates_when_job_results_arrive_later() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          const pending = {};
          api.get = (path) => path.startsWith('/api/jobs/')
            ? new Promise(resolve => { pending[path] = resolve; })
            : Promise.resolve(doc);
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();
          buttonWith(root, 'Compare').fire('click');
          const sheet = sheets[sheets.length - 1];
          assert.equal(all(sheet).filter(n => n.tagName === 'IMG').length, 0);
          pending['/api/jobs/job-1']({artifacts: [{artifact_id: 'first', media_type: 'image'}]});
          await settle();
          assert.equal(all(sheet).filter(n => n.tagName === 'IMG').length, 1);
          pending['/api/jobs/job-2']({artifacts: [{artifact_id: 'second', media_type: 'video'}]});
          await settle();
          assert.equal(all(sheet).filter(n => n.tagName === 'VIDEO').length, 1);
          assert.equal(all(sheet).filter(n => n.tagName === 'IMG').length, 1);
          console.log('DONE');
        })().catch(err => { console.error(err); process.exit(1); });
        """
    )


def test_a_waiting_recipe_is_continued_and_not_made_again() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const banner = all(root).filter((node) => node.className ===
            'system-banner system-banner--warn');
          assert.equal(banner.length, 1);
          assert.ok(textOf(banner[0]).indexOf('Waiting for you') >= 0,
            'the recipe does not say that it waits');
          assert.ok(!buttonWith(root, 'Make all'), 'the old action is still there');

          const cont = buttonWith(root, 'Continue');
          assert.ok(cont, 'there is no way to continue');
          cont.fire('click');
          await settle();

          const run = calls.filter((call) => call.method === 'POST' &&
            call.path === '/api/recipes/r1/run').pop();
          assert.ok(run, 'the recipe was not continued');
          assert.deepEqual(JSON.parse(JSON.stringify(run.json)), {consent: false});
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )
