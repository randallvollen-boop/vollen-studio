"""Focused regressions for the nine owner-screen findings."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

import pytest


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def source(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def test_create_estimate_says_queue_wait_and_making_time() -> None:
    create = source("create.js")
    assert "model.estimate.queue_wait_s" in create
    assert " waiting + " in create
    assert " making'" in create


def test_create_watchers_only_change_the_displayed_job() -> None:
    create = source("create.js")
    assert "let displayedJobId = null" in create
    assert "displayedJobId === jobId" in create
    assert "if (jobId && displayedJobId !== jobId) return" in create


def test_recipe_saves_are_serialized_and_flushed_before_actions() -> None:
    recipe = source("recipe.js")
    assert "saveChain: Promise.resolve()" in recipe
    assert "model.saveChain = model.saveChain.then" in recipe
    assert "if (!await saveRecipe()) return" in recipe
    assert "Saving…" in recipe and "Saved" in recipe
    assert "saveRecipe().finally" in recipe


def test_h3_draft_canvas_and_current_engine_defaults() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        let preferences = {video_defaults: {connector: 'local', engine: 'h3',
          duration: 9, resolution: '1344x768', sound: false, per_engine: {
            'local:turbo': {duration: 6, resolution: '832x480', sound: true}
          }}};
        const context = {window: {StudioMac: {ui: {}, screens: {},
          state: {preferences: () => preferences}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const animate = context.window.StudioMac.animate;
        const sizes = ['1344x768', '832x480', '480x832'];
        assert.equal(animate.preferredResolution('h3', sizes, false), '832x480');
        assert.equal(animate.preferredResolution('h3', sizes, true), '480x832');
        const turbo = animate.savedVideoDefaults('local', 'turbo');
        assert.equal(turbo.duration, 6);
        assert.equal(turbo.resolution, '832x480');
        assert.equal(turbo.sound, true);
        const other = animate.savedVideoDefaults('local', 'other');
        assert.equal(other.duration, null);
        assert.equal(other.resolution, '');
        """
    )
    subprocess.run(["node", "-e", script, str(WEB / "animate.js")], check=True, capture_output=True, text=True)


def test_job_detail_ignores_an_old_jobs_response_and_cancels_shown_job() -> None:
    detail = source("job-detail.js")
    assert "const generation = model.requestGeneration" in detail
    assert "model.jobId !== jobId || model.requestGeneration !== generation" in detail
    assert "const jobId = model.job && model.job.job_id" in detail


def test_admin_fields_are_disabled_during_save() -> None:
    admin = source("admin.js")
    assert "body.querySelectorAll('textarea, button')" in admin
    assert "field.disabled = model.saving" in admin


def test_picker_row_ignores_keyboard_events_from_trim_link() -> None:
    components = source("components.js")
    keydown = components.index("row.addEventListener('keydown'")
    target = components.index("if (event.target !== row) return", keydown)
    key = components.index("event.key !== 'Enter'", keydown)
    assert keydown < target < key


def test_late_animate_repaint_restores_prompt_focus_and_selection() -> None:
    animate = source("animate.js")
    assert "global.document.activeElement.selectionStart" in animate
    assert "prompt.focus()" in animate
    assert "prompt.setSelectionRange(selection.start, selection.end)" in animate


VIDEO_HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ROUTE = process.argv[4];
function find(root, selector) {
  const testid = selector.match(/data-testid=["']([^"']+)/);
  const tag = selector.match(/^[a-z-]+/i);
  const found = [];
  const walk = (node) => node.childNodes.forEach((child) => {
    if ((!testid || child.getAttribute('data-testid') === testid[1]) &&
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
      item.childNodes.splice(item.childNodes.indexOf(child), 1);
      child.parentNode = null; return child;
    },
    replaceChild(fresh, old) {
      const index = item.childNodes.indexOf(old);
      item.childNodes[index] = fresh; fresh.parentNode = item;
      old.parentNode = null; return old;
    },
    setAttribute(name, value) { item.attributes[name] = String(value); },
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(item.attributes, name) ? item.attributes[name] : null; },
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
  Object.defineProperty(item, 'textContent', {
    get() { return item.ownText + item.childNodes.map((child) => child.textContent).join(''); },
    set(value) { item.childNodes = []; item.ownText = String(value || ''); }
  });
  item.classList = {
    add(name) { if (!item.className.split(/\s+/).includes(name)) item.className += (item.className ? ' ' : '') + name; },
    remove(name) { item.className = item.className.split(/\s+/).filter((value) => value !== name).join(' '); },
    contains(name) { return item.className.split(/\s+/).includes(name); },
    toggle(name, on) { if (on) item.classList.add(name); else item.classList.remove(name); }
  };
  return item;
}
const overlay = node('div');
const storage = new Map();
const document = {readyState: 'complete', body: node('body'), activeElement: null,
  createElement: node, createElementNS(ns, tag) { return node(tag); },
  getElementById(id) { return id === 'overlay-root' ? overlay : null; },
  querySelector(selector) { return find(document.body, selector)[0] || null; },
  querySelectorAll(selector) { return find(document.body, selector); }};
const store = {
  getItem(key) { return storage.get(key) || null; },
  setItem(key, value) { storage.set(key, String(value)); },
  removeItem(key) { storage.delete(key); }
};
const calls = {post: [], get: []};
const controllers = {};
const deferred = () => {
  const box = {};
  box.promise = new Promise((resolve, reject) => { box.resolve = resolve; box.reject = reject; });
  return box;
};
const capability = (id, promptRequired) => ({
  id, engines: [{id: 'h3', label: 'H3', proven: true}], inputs: [], min_refs: 0, prompt_required: promptRequired
});
const BOOTSTRAP = {tools: [], connectors: [{
  id: 'local', label: 'This Mac', kind: 'local', state: 'active', enabled: true,
  configured: true, privacy_class: 'local_only',
  capabilities: [capability('t2v', true), capability('replace', false), capability('restyle', false)]
}]};
const api = {post(path, body, options) {
  const call = Object.assign(deferred(), {path, body, options});
  calls.post.push(call);
  return call.promise;
}, get(path, options) {
  if (path === '/api/bootstrap') return Promise.resolve(BOOTSTRAP);
  if (['/api/preferences', '/api/starters', '/api/presets'].includes(path)) return Promise.resolve({items: []});
  if (path === '/api/spend') return Promise.resolve({provider_job_cap_ticks: {}});
  const call = Object.assign(deferred(), {path, options}); calls.get.push(call);
  if (options && options.signal) {
    options.signal.addEventListener('abort', () => {
      call.reject(Object.assign(new Error('aborted'), {name: 'AbortError'}));
    }, {once: true});
  }
  return call.promise;
},
  artifactUrl(jobId, artifactId) { return '/api/jobs/' + jobId + '/artifacts/' + artifactId; },
  messageOf(error) { return error.message; },
  codeOf(error) { return error.code || 'error'; }
};
const window = {location: {hash: ROUTE}, history: {replaceState() {}}, document,
  sessionStorage: store, localStorage: store,
  setTimeout(fn) { return setTimeout(fn, 0); }, clearTimeout,
  setInterval() { return 0; }, clearInterval() {},
  addEventListener() {}, removeEventListener() {}, AbortController, Event,
  StudioMac: {screens: {}, api, router: {go() {}, reportError() {}},
    agentScreens: {register(route, controller) { controllers[route] = controller; return () => delete controllers[route]; }},
    agentEvents: {emit() {}, on() {}}, jobDetail: {open() {}}, apps: {load() { return Promise.resolve({video: []}); }},
    wording: {this() { return 'this Mac'; }, This() { return 'This Mac'; }, isMac() { return true; }, leaves() { return 'leaves this Mac'; }},
    styles: {looks: [], artists: []}}
};
window.window = window;
const context = vm.createContext({window, document, console, setTimeout, clearTimeout, setInterval, clearInterval, AbortController, Event});
for (const path of [process.argv[1], process.argv[2], process.argv[3]]) vm.runInContext(fs.readFileSync(path, 'utf8'), context);
const flush = async () => { for (let index = 0; index < 6; index += 1) await new Promise((resolve) => setTimeout(resolve, 0)); };
function mountScreen() { const root = node('div'); document.body.appendChild(root); const handle = window.StudioMac.screens[ROUTE].mount(root); return {root, handle, controller: controllers[ROUTE]}; }
function submit(screen) {
  const field = screen.root.querySelector('[data-testid="animate-prompt"]');
  field.value = 'a fox runs'; field.dispatchEvent({type: 'input', target: field});
  const promise = screen.controller.make(); promise.catch(() => {});
}
function post(jobId) { const call = calls.post.filter((item) => item.path === '/api/jobs').at(-1); call.resolve({job_id: jobId}); }
function poll(jobId) { return calls.get.filter((item) => item.path === '/api/jobs/' + jobId).at(-1); }
function finish(jobId, url) { poll(jobId).resolve({job_id: jobId, state: 'completed', artifacts: [{artifact_id: jobId, url}]}); }
function saved() {
  const key = ROUTE === '#animate' ? window.StudioMac.ui.WORK_KEYS.animate : window.StudioMac.ui.WORK_KEYS.editVideo;
  return JSON.parse(storage.get(key) || '[]');
}
async function start(jobIds = ['one', 'two']) {
  const screen = mountScreen(); await flush();
  for (const jobId of jobIds) {
    submit(screen); await flush(); post(jobId); await flush();
  }
  return screen;
}
function card(root, jobId) { return root.querySelectorAll('[data-testid="animate-result"]').find((item) => item.getAttribute('data-job-id') === jobId); }
"""


def run_video_node(route: str, assertions: str) -> None:
    script = (VIDEO_HARNESS + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"), str(WEB / "animate.js"), route],
        text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


@pytest.mark.parametrize("route", ["#animate", "#edit-video"])
def test_video_jobs_poll_independently(route: str) -> None:
    run_video_node(route, """
        await start(['one', 'two', 'three']);
        /* The workspace reads History too, and a card of it may ask for its
           recipe. Those reads are not polls of a clip, so they are told
           apart from them: a clip is polled on /api/jobs/<id> and on
           nothing else. */
        const pollPattern = new RegExp('^/api/jobs/[^/]+$');
        const polls = calls.get.filter((call) => pollPattern.test(call.path));
        const others = calls.get.filter((call) => polls.indexOf(call) === -1);
        assert.deepEqual(polls.map((call) => call.path), ['/api/jobs/one', '/api/jobs/two', '/api/jobs/three']);
        assert.equal(others.every((call) => call.path.indexOf('/api/jobs?') === 0 ||
          call.path.indexOf('/recipe') !== -1), true,
          'the other reads are the History of the workspace: ' +
            JSON.stringify(others.map((call) => call.path)));
        assert.equal(polls.every((call) => call.options && call.options.signal), true,
          'every clip is polled with a signal of its own');
        assert.equal(new Set(polls.map((call) => call.options.signal)).size, 3);
    """)


@pytest.mark.parametrize("route", ["#animate", "#edit-video"])
def test_video_jobs_are_remembered_and_forgotten_individually(route: str) -> None:
    run_video_node(route, """
        const screen = await start();
        assert.deepEqual(saved().map((item) => item.jobId), ['one', 'two']);
        finish('one', '/one.mp4'); await flush();
        assert.deepEqual(saved().map((item) => item.jobId), ['two']);
        finish('two', '/two.mp4'); await flush(); assert.deepEqual(saved(), []);
    """)


@pytest.mark.parametrize("route", ["#animate", "#edit-video"])
def test_video_results_keep_their_job_and_url(route: str) -> None:
    run_video_node(route, """
        const screen = await start();
        finish('two', '/two.mp4'); await flush(); finish('one', '/one.mp4'); await flush();
        assert.equal(card(screen.root, 'one').querySelector('video').src, '/one.mp4');
        assert.equal(card(screen.root, 'two').querySelector('video').src, '/two.mp4');
    """)


@pytest.mark.parametrize("route", ["#animate", "#edit-video"])
@pytest.mark.parametrize("action", ["finish", "cancel"])
def test_video_job_actions_do_not_cancel_other_jobs(route: str, action: str) -> None:
    run_video_node(route, f"""
        const screen = await start();
        const other = poll('two');
        if ('{action}' === 'finish') {{ finish('one', '/one.mp4'); }} else {{
          screen.root.querySelectorAll('[data-testid="animate-job"]').find((item) => item.getAttribute('data-job-id') === 'one').querySelector('[data-testid="animate-cancel"]').click();
          await flush(); calls.post.filter((item) => item.path.includes('/cancel'))[0].resolve({{}}); poll('one').resolve({{job_id: 'one', state: 'cancelled'}});
        }}
        await flush();
        assert.equal(other.options.signal.aborted, false);
        assert.deepEqual(saved().map((item) => item.jobId), ['two']);
        assert.deepEqual(calls.post.filter((item) => item.path.includes('/cancel')).map((item) => item.path), '{action}' === 'cancel' ? ['/api/jobs/one/cancel'] : []);
    """)


@pytest.mark.parametrize("route", ["#animate", "#edit-video"])
def test_video_make_is_usable_after_job_acceptance(route: str) -> None:
    run_video_node(route, """
        const screen = mountScreen(); await flush(); submit(screen); await flush();
        assert.equal(screen.root.querySelector('[data-testid="animate-make"]').disabled, true);
        post('one'); await flush();
        assert.equal(screen.root.querySelector('[data-testid="animate-make"]').disabled, false);
        submit(screen); await flush(); assert.equal(calls.post.filter((item) => item.path === '/api/jobs').length, 2);
    """)


QUEUE_HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const window = {
  StudioMac: {ui: {
    el: (tag, className, text) => ({tag, className, text, children: [],
      setAttribute() {}, addEventListener() {},
      appendChild(child) { this.children.push(child); }}),
    iconButton: () => ({})
  }, state: {}, screens: {}, fmt: {ordinal: () => '', eta: () => ''}},
  location: {hash: '#create'}, history: {replaceState() {}},
  document: {readyState: 'loading', querySelector() { return null; },
    querySelectorAll() { return []; }, addEventListener() {}},
  addEventListener() {}
};
window.window = window;
const context = vm.createContext({window, document: window.document, console});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8').replace('if (document.readyState', 'window.renderQueueRow = queueRow; if (document.readyState'), context);
"""


def run_queue_node(assertions: str) -> None:
    script = (QUEUE_HARNESS + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(["node", "-e", script, str(WEB / "app.js")], text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_edit_video_opens_on_the_only_service_that_can_do_the_swap() -> None:
    """A Mac with one cloud service and no ComfyUI still opens on the
    character swap, and not on the defaults of a new clip."""

    run_video_node("#edit-video", """
        const connectors = [{
          id: 'xai_grok', label: 'Grok', kind: 'api', state: 'active', enabled: true,
          configured: true, privacy_class: 'offbox_media',
          capabilities: [capability('replace', false), capability('video_edit', false)]
        }];
        api.get = async (path) => {
          if (path === '/api/bootstrap') return {tools: [], connectors: connectors};
          if (path === '/api/preferences') {
            return {video_defaults: {connector: 'xai_grok', engine: 'h3'}};
          }
          if (path === '/api/spend') return {provider_job_cap_ticks: {}};
          return {items: []};
        };
        const screen = mountScreen();
        await flush();
        await flush();
        const read = screen.controller.readState();
        assert.equal(read.mode, 'character_swap',
          'the screen opens on the character swap');
        assert.ok(read.controls.service.value.indexOf('xai_grok|') === 0,
          'the cloud service is the one of now: ' + read.controls.service.value);
    """)


def test_the_edit_video_opens_on_the_service_the_operator_saved() -> None:
    """The service saved for the screen in Settings wins over the one
    the studio would pick by itself."""

    run_video_node("#edit-video", """
        const connectors = [{
          id: 'pictures_elsewhere', label: 'Pictures elsewhere', kind: 'local', state: 'active', enabled: true,
          configured: true, privacy_class: 'onbox',
          capabilities: [capability('replace', false), capability('video_edit', false)]
        }, {
          id: 'xai_grok', label: 'Grok', kind: 'api', state: 'active', enabled: true,
          configured: true, privacy_class: 'offbox_media',
          capabilities: [capability('replace', false), capability('video_edit', false)]
        }];
        api.get = async (path) => {
          if (path === '/api/bootstrap') return {tools: [], connectors: connectors};
          if (path === '/api/preferences') {
            return {run_on_by_screen: {edit_video: 'xai_grok'}};
          }
          if (path === '/api/spend') return {provider_job_cap_ticks: {}};
          return {items: []};
        };
        const screen = mountScreen();
        await flush();
        await flush();
        const read = screen.controller.readState();
        assert.ok(read.controls.service.value.indexOf('xai_grok|') === 0,
          'the saved service is the one of now: ' + read.controls.service.value);
    """)
