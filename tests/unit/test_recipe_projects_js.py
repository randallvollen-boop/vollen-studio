"""The recipe screen adds sound, and moves a project in and out."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

/* Every link the screen made itself, so a test can see the download. */
const clicked = [];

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
    href: '',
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
    querySelectorAll() { return []; },
    click() {
      clicked.push(node);
      (node.listeners['click'] || []).forEach((fn) => fn({target: node}));
    },
    focus() {},
    select() {}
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
  advisor: {button(onClick) { return ui.button('ds-btn', 'Improve', onClick); }},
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
  confirmDanger() { return Promise.resolve(false); },
  pickJob(options) { pickJobOptions = options || {}; return Promise.resolve(pickedJob); },
  pickVideo(options) { pickVideoOptions = options || {}; return Promise.resolve(pickedVideo); },
  chooseFile(accept) { chosenAccept = accept || ''; return Promise.resolve(chosenFile); }
};

let handoff = {intent: 'recipe-open', recipeId: 'r1'};
let pickJobOptions = null;
let pickedJob = null;
let pickVideoOptions = null;
let pickedVideo = null;
let chosenAccept = '';
let chosenFile = null;

const state = {
  takeHandoff() { return handoff; },
  load() { return Promise.resolve({}); },
  loadPreferences() { return Promise.resolve({}); },
  preferences() { return {}; },
  capability() { return null; },
  connector(id) { return {id: id, label: 'The picture service'}; },
  engineLabel(engine) { return engine && engine.label ? engine.label : ''; },
  setHandoff() {}
};

const calls = [];
let doc = null;
let saveFails = false;

const imported = {
  recipe_id: 'r2', name: 'Imported', revision: 1, running: false,
  paused_after_restart: false, paused_after_card_id: null,
  created_at: '2026-11-26T10:00:00Z', updated_at: '2026-11-26T10:00:00Z',
  cards: [{
    card_id: 'card-1', type: 'picture', title: 'Picture',
    request: {connector_id: 'c', capability: 't2i', engine_id: 'e', prompt: 'Raven'},
    inputs: [], status: 'waiting', job_id: null, output: null, error: null,
    started_at: null, pause_after: false, takes: [], selected_take_id: null
  }]
};

const api = {
  get(path) {
    calls.push({method: 'GET', path: path});
    if (path.indexOf('/api/jobs/') === 0) return Promise.resolve({artifacts: []});
    if (path === '/api/recipes') return Promise.resolve({items: []});
    return Promise.resolve(doc);
  },
  post(path, json) {
    calls.push({method: 'POST', path: path, json: json});
    return Promise.resolve(doc);
  },
  put(path, json) {
    calls.push({method: 'PUT', path: path, json: json});
    if (saveFails) return Promise.reject(new Error('The recipe could not be saved.'));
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
  upload(path, blob, headers) {
    calls.push({method: 'UPLOAD', path: path, blob: blob, headers: headers});
    return Promise.resolve(imported);
  },
  artifactUrl(jobId, artifactId, thumbnail) {
    const base = '/api/jobs/' + encodeURIComponent(jobId) + '/artifacts/' +
      encodeURIComponent(artifactId);
    return thumbnail ? base + '/thumbnail' : base;
  },
  messageOf(err) { return err && err.message ? err.message : 'Something went wrong.'; },
  codeOf(err) { return err && err.code ? err.code : 'error'; }
};

const document = {body: makeNode('body')};
const window = {
  StudioMac: {ui: ui, state: state, api: api, screens: {}, router: {go() {}}},
  document: document,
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
function buttonWith(root, label) {
  return all(root).filter((node) => node.tagName === 'BUTTON' &&
    node.children.some((child) => child.textContent === label))[0];
}
function numberInput(root, label) {
  const wrap = all(root).filter((node) => node.tagName === 'LABEL' &&
    node.children.some((child) => child.textContent === label))[0];
  if (!wrap) return null;
  return all(wrap).filter((node) => node.tagName === 'INPUT')[0];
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
    recipe_id: 'r1', name: 'Add sound', revision: 3, running: false,
    paused_after_restart: false, paused_after_card_id: null,
    created_at: '2026-11-26T10:00:00Z', updated_at: '2026-11-26T10:00:00Z',
    cards: [
      {
        card_id: 'card-1', type: 'clip', title: 'Clip',
        request: {connector_id: 'c', capability: 't2v', engine_id: 'e', prompt: 'Raven'},
        inputs: [], status: 'done', job_id: 'job-2', output: {job_id: 'job-2'},
        error: null, started_at: null, pause_after: false,
        takes: [], selected_take_id: null
      },
      {
        card_id: 'card-2', type: 'add_sound', title: 'Add sound',
        request: {connector_id: 'local_ffmpeg', capability: 'add_sound', engine_id: 'ffmpeg',
          sound_start_s: 0, sound_volume: 1, sound_mode: 'replace'},
        inputs: [{role: 'source_video', from_card: 'card-1', slot: 'source'},
          {role: 'audio', source: 'job_artifact', id: 'sound-job',
            artifact_id: 'sound-artifact', ordinal: 0, slot: 'source'}],
        status: 'waiting', job_id: null, output: null, error: null, started_at: null,
        pause_after: false, takes: [], selected_take_id: null
      }
    ]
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
        timeout=10,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "DONE" in result.stdout, result.stdout
    return result.stdout


def test_library_clip_and_uploaded_sound_are_saved_as_typed_inputs() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          pickedVideo = {video_id: 'library-clip'};
          chosenFile = {name: 'wind.wav', type: ''};
          api.upload = async (path, file, headers) => {
            assert.equal(path, '/api/jobs/input');
            assert.equal(file, chosenFile);
            assert.equal(headers['Content-Type'], 'audio/wav');
            return {job_id: 'uploaded-sound', artifacts: [{artifact_id: 'sound-artifact', media_type: 'audio'}]};
          };
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();
          buttonWith(root, 'Videos library').fire('click');
          await settle();
          buttonWith(root, 'Upload sound').fire('click');
          await settle();
          const timer = timers.filter((item) => !item.cancelled).pop();
          timer.fn();
          await settle();
          const saved = calls.filter((call) => call.method === 'PUT').pop();
          const inputs = saved.json.cards[1].inputs;
          assert.equal(inputs[0].source, 'video_library');
          assert.equal(inputs[0].id, 'library-clip');
          assert.equal(inputs[1].source, 'upload');
          assert.equal(inputs[1].id, 'uploaded-sound');
          assert.equal(inputs[1].ordinal, 0);
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_sound_controls_disable_during_a_run_and_default_numbers_are_shown() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          doc.running = true;
          delete doc.cards[1].request.sound_start_s;
          delete doc.cards[1].request.sound_volume;
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();
          for (const label of ['Gallery clip', 'Videos library', 'Gallery sound', 'Upload sound',
                               'Replace', 'Mix with the sound of the clip', 'Export project']) {
            assert.equal(buttonWith(root, label).disabled, true, label);
          }
          assert.equal(numberInput(root, 'Volume').value, '1');
          assert.equal(numberInput(root, 'Volume').disabled, true);
          assert.equal(numberInput(root, 'Start (seconds)').value, '0');
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_the_new_cards_pick_the_earlier_clip() -> None:
    run_node(
        """
        const core = window.StudioMac.recipeCore;
        const registry = {connectors: [{id: 'local', state: 'active', configured: true,
          capabilities: [{id: 't2i', engines: [{id: 'paint', label: 'Paint'}]},
            {id: 't2v', engines: [{id: 'movie', label: 'Movie'}]}]}]};
        const clip = core.defaultCard('clip', [], registry);
        const addSound = core.defaultCard('add_sound', [clip], registry);
        assert.equal(addSound.request.connector_id, 'local_ffmpeg');
        assert.equal(addSound.request.capability, 'add_sound');
        assert.equal(addSound.request.engine_id, 'ffmpeg');
        assert.equal(addSound.request.sound_start_s, 0);
        assert.equal(addSound.request.sound_volume, 1);
        assert.equal(addSound.request.sound_mode, 'replace');
        assert.deepEqual(JSON.parse(JSON.stringify(addSound.inputs)).map((item) => item.role),
          ['source_video']);
        assert.equal(addSound.inputs[0].from_card, clip.card_id);

        /* A clip with sound in it is still a clip: frame and join may use it. */
        const frame = core.defaultCard('frame', [clip, addSound], registry);
        assert.equal(frame.inputs[0].from_card, addSound.card_id);
        const join = core.defaultCard('join', [clip, addSound], registry);
        assert.deepEqual(JSON.parse(JSON.stringify(join.inputs)).map((item) => item.from_card),
          [clip.card_id, addSound.card_id]);
        console.log('DONE');
        """
    )


def test_the_add_sound_card_needs_a_clip_and_a_sound() -> None:
    run_node(
        """
        const core = window.StudioMac.recipeCore;
        assert.ok(core.needsOperator({type: 'add_sound', inputs: []}, []));
        assert.ok(core.needsOperator({type: 'add_sound',
          inputs: [{role: 'source_video', from_card: 'card-1'}]}, []));
        assert.equal(core.needsOperator({type: 'add_sound',
          inputs: [{role: 'source_video', from_card: 'card-1'},
            {role: 'audio', from_card: 'card-2'}]}, []), '');
        console.log('DONE');
        """
    )


def test_the_project_is_saved_before_it_is_downloaded() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const exportButton = buttonWith(root, 'Export project');
          assert.ok(exportButton, 'there is no way to export the project');
          exportButton.fire('click');
          await settle();

          const put = calls.filter((call) => call.method === 'PUT').pop();
          assert.ok(put, 'the recipe was not saved before the download');
          assert.equal(put.path, '/api/recipes/r1');
          assert.equal(clicked.length, 1);
          assert.equal(clicked[0].href, '/api/recipes/r1/export');
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_a_project_that_could_not_be_saved_is_not_downloaded() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          saveFails = true;
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const exportButton = buttonWith(root, 'Export project');
          assert.ok(exportButton, 'there is no way to export the project');
          exportButton.fire('click');
          await settle();

          assert.equal(clicked.length, 0,
            'the project was downloaded although the recipe was not saved');
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_an_imported_project_is_uploaded_and_opened() -> None:
    run_node(
        """
        (async () => {
          handoff = null;
          doc = makeDoc();
          chosenFile = {name: 'project.zip', type: 'application/zip'};
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const importButton = buttonWith(root, 'Import project');
          assert.ok(importButton, 'there is no way to import a project');
          importButton.fire('click');
          await settle();

          assert.equal(chosenAccept, '.zip,application/zip');
          const upload = calls.filter((call) => call.method === 'UPLOAD').pop();
          assert.ok(upload, 'the project was not sent');
          assert.equal(upload.path, '/api/recipes/import');
          assert.equal(upload.blob, chosenFile);
          assert.equal(upload.headers['Content-Type'], 'application/zip');
          const name = all(root).filter((node) => node.tagName === 'INPUT' &&
            node.value === 'Imported')[0];
          assert.ok(name, 'the imported recipe was not opened');
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_the_sound_controls_stay_in_the_recipe() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const volume = numberInput(root, 'Volume');
          assert.ok(volume, 'there is no volume control');
          assert.equal(volume.value, '1');
          volume.value = '0';
          volume.fire('input', {target: volume});
          const mix = buttonWith(root, 'Mix with the sound of the clip');
          assert.ok(mix, 'there is no way to mix the sound with the clip');
          mix.fire('click');
          await settle();

          const timer = timers.filter((item) => !item.cancelled).pop();
          assert.ok(timer, 'the change was not sent to the recipe');
          timer.fn();
          await settle();

          const put = calls.filter((call) => call.method === 'PUT').pop();
          assert.ok(put, 'the recipe was not saved');
          const card = put.json.cards.filter((item) => item.card_id === 'card-2')[0];
          assert.ok(card, 'the card with the sound is not in the recipe');
          assert.equal(card.request.sound_volume, 0);
          assert.equal(card.request.sound_mode, 'mix');
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_a_sound_is_picked_from_the_gallery_and_kept_in_the_card() -> None:
    run_node(
        """
        (async () => {
          doc = makeDoc();
          pickedJob = {job_id: 'job-9', picked_artifact_id: 'a9',
            artifacts: [{artifact_id: 'a9', media_type: 'audio'}]};
          const root = makeNode('div');
          window.StudioMac.screens['#recipe'].mount(root);
          await settle();

          const pick = buttonWith(root, 'Gallery sound');
          assert.ok(pick, 'there is no way to pick a sound');
          pick.fire('click');
          await settle();

          assert.equal(pickJobOptions.mediaType, 'audio');
          const card = doc.cards.filter((item) => item.card_id === 'card-2')[0];
          const sound = card.inputs.filter((item) => item.role === 'audio')[0];
          assert.equal(sound.source, 'job_artifact');
          assert.equal(sound.id, 'job-9');
          assert.equal(sound.artifact_id, 'a9');
          console.log('DONE');
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )
