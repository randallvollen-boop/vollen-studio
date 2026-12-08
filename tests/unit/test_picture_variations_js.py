"""The picture variations of Quick Create.

The screen is mounted on a very small DOM and driven here, so that what is
checked is what the screen does and not what its source says: the real
create.js is loaded, and the Mac it talks to is a mock that answers when
the test says so.
"""

from __future__ import annotations

from pathlib import Path
import subprocess


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

/* ---- a very small DOM: enough for the Create screen ---- */

function selectorParts(selector) {
  const text = String(selector || '').trim();
  const parts = {tag: null, classes: [], id: null, attrs: []};
  let rest = text;
  const tagMatch = rest.match(/^[a-zA-Z][a-zA-Z0-9-]*/);
  if (tagMatch) {
    parts.tag = tagMatch[0].toUpperCase();
    rest = rest.slice(tagMatch[0].length);
  }
  const attrRe = /\[([^\]=]+)(?:=["']?([^\]"']*)["']?)?\]/g;
  let match = attrRe.exec(rest);
  while (match !== null) {
    parts.attrs.push({name: match[1].trim(),
      value: match[2] === undefined ? null : match[2]});
    match = attrRe.exec(rest);
  }
  rest = rest.replace(/\[[^\]]*\]/g, '');
  const classRe = /\.([a-zA-Z0-9_-]+)/g;
  match = classRe.exec(rest);
  while (match !== null) {
    parts.classes.push(match[1]);
    match = classRe.exec(rest);
  }
  const idMatch = rest.match(/#([a-zA-Z0-9_-]+)/);
  if (idMatch) parts.id = idMatch[1];
  return parts;
}

function matchesSelector(node, parts) {
  if (!node || node.nodeType !== 1) return false;
  if (parts.tag && node.tagName !== parts.tag) return false;
  if (parts.id && node.id !== parts.id) return false;
  const classes = String(node.className || '').split(/\s+/);
  for (const name of parts.classes) {
    if (classes.indexOf(name) < 0) return false;
  }
  for (const attr of parts.attrs) {
    if (!node.hasAttribute(attr.name)) return false;
    if (attr.value !== null && node.getAttribute(attr.name) !== attr.value) {
      return false;
    }
  }
  return true;
}

function findAll(root, selector) {
  const parts = selectorParts(selector);
  const found = [];
  const walk = (node) => {
    node.childNodes.forEach((child) => {
      if (matchesSelector(child, parts)) found.push(child);
      walk(child);
    });
  };
  walk(root);
  return found;
}

function makeNode(tag) {
  const node = {
    nodeType: 1,
    tagName: String(tag || 'div').toUpperCase(),
    childNodes: [],
    parentNode: null,
    attributes: {},
    style: {},
    dataset: {},
    value: '',
    hidden: false,
    disabled: false,
    id: '',
    className: '',
    ownText: '',
    listeners: {},
    appendChild: function (child) {
      if (!child) return child;
      if (child.parentNode) child.parentNode.removeChild(child);
      child.parentNode = node;
      node.childNodes.push(child);
      return child;
    },
    removeChild: function (child) {
      const index = node.childNodes.indexOf(child);
      if (index >= 0) node.childNodes.splice(index, 1);
      child.parentNode = null;
      return child;
    },
    insertBefore: function (fresh, old) {
      const index = node.childNodes.indexOf(old);
      if (index < 0) return node.appendChild(fresh);
      node.childNodes[index] = fresh;
      fresh.parentNode = node;
      old.parentNode = null;
      return fresh;
    },
    replaceChild: function (fresh, old) {
      const index = node.childNodes.indexOf(old);
      if (index >= 0) {
        node.childNodes[index] = fresh;
        fresh.parentNode = node;
        old.parentNode = null;
      }
      return old;
    },
    setAttribute: function (name, value) { node.attributes[name] = String(value); },
    getAttribute: function (name) {
      return Object.prototype.hasOwnProperty.call(node.attributes, name)
        ? node.attributes[name] : null;
    },
    removeAttribute: function (name) { delete node.attributes[name]; },
    hasAttribute: function (name) {
      return Object.prototype.hasOwnProperty.call(node.attributes, name);
    },
    addEventListener: function (name, fn) {
      if (!node.listeners[name]) node.listeners[name] = [];
      node.listeners[name].push(fn);
    },
    removeEventListener: function (name, fn) {
      const list = node.listeners[name] || [];
      const index = list.indexOf(fn);
      if (index >= 0) list.splice(index, 1);
    },
    dispatchEvent: function (event) {
      const name = event && event.type;
      (node.listeners[name] || []).forEach((fn) => fn.call(node, event));
      return true;
    },
    click: function () { node.dispatchEvent({type: 'click', target: node}); },
    focus: function () {},
    blur: function () {},
    setSelectionRange: function () {},
    remove: function () { if (node.parentNode) node.parentNode.removeChild(node); },
    contains: function (other) {
      if (other === node) return true;
      return node.childNodes.some((child) => child.contains && child.contains(other));
    },
    querySelector: function (selector) { return findAll(node, selector)[0] || null; },
    querySelectorAll: function (selector) { return findAll(node, selector); }
  };
  Object.defineProperty(node, 'children', {
    get: function () { return node.childNodes; }
  });
  Object.defineProperty(node, 'firstChild', {
    get: function () { return node.childNodes[0] || null; }
  });
  Object.defineProperty(node, 'textContent', {
    get: function () {
      return node.ownText + node.childNodes
        .map((child) => child.textContent || '').join('');
    },
    set: function (value) {
      node.childNodes.forEach((child) => { child.parentNode = null; });
      node.childNodes = [];
      node.ownText = String(value === undefined || value === null ? '' : value);
    }
  });
  node.classList = {
    add: function (name) {
      const list = node.className.split(/\s+/).filter(Boolean);
      if (list.indexOf(name) < 0) list.push(name);
      node.className = list.join(' ');
    },
    remove: function (name) {
      node.className = node.className.split(/\s+/)
        .filter((item) => item && item !== name).join(' ');
    },
    contains: function (name) {
      return node.className.split(/\s+/).indexOf(name) >= 0;
    },
    toggle: function (name, on) {
      if (on === undefined) {
        if (node.classList.contains(name)) node.classList.remove(name);
        else node.classList.add(name);
        return;
      }
      if (on) node.classList.add(name);
      else node.classList.remove(name);
    }
  };
  return node;
}

const overlay = makeNode('div');
const document = {
  readyState: 'complete',
  createElement: function (tag) { return makeNode(tag); },
  createElementNS: function (ns, tag) { return makeNode(tag); },
  getElementById: function (id) { return id === 'overlay-root' ? overlay : null; },
  querySelector: function (selector) {
    return findAll(document.body, selector)[0] || null;
  },
  querySelectorAll: function (selector) { return findAll(document.body, selector); },
  body: makeNode('body'),
  activeElement: null
};

const storage = new Map();
const local = new Map();

function makeStore(map) {
  return {
    getItem: function (key) {
      return map.has(key) ? map.get(key) : null;
    },
    setItem: function (key, value) { map.set(key, String(value)); },
    removeItem: function (key) { map.delete(key); }
  };
}

const window = {
  location: {hash: '#create'},
  history: {replaceState: function () {}},
  sessionStorage: makeStore(storage),
  localStorage: makeStore(local),
  document: document,
  /* Every wait of the screen is short here: a test does not wait for a
     render to be over. */
  setTimeout: function (fn, ms) { return setTimeout(fn, 0); },
  clearTimeout: function (id) { clearTimeout(id); },
  setInterval: function () { return 0; },
  clearInterval: function () {},
  addEventListener: function () {},
  removeEventListener: function () {},
  AbortController: AbortController,
  Event: Event
};
window.window = window;

/* ---- the Mac the screen talks to ---- */

const calls = {post: [], get: []};
const events = [];
const jobDetails = [];
const reported = [];

function deferred() {
  const box = {};
  box.promise = new Promise(function (resolve, reject) {
    box.resolve = resolve;
    box.reject = reject;
  });
  return box;
}

function abortError() {
  const err = new Error('The request was stopped.');
  err.name = 'AbortError';
  return err;
}

/* The services the test may choose from. The Mac is not asked: the test
   says which one it wants. */
const LOCAL = {
  id: 'local',
  label: 'This Mac',
  kind: 'local',
  state: 'active',
  enabled: true,
  configured: true,
  privacy_class: 'local_only',
  cost_hint: 'Free',
  latency_hint: 'about a minute',
  capabilities: [
    {id: 't2i', engines: [{id: 'e-local', label: 'Local', proven: true,
      sizes: [{width: 1024, height: 1024, shape: 'square', tier: 'standard',
        proven: true}]}],
      models: [{id: 'local-model', engine_id: 'e-local'}],
      inputs: [], min_refs: 0, prompt_required: true, cost_formula: null}
  ]
};

const CLOUD = {
  id: 'cloud',
  label: 'Cloud',
  kind: 'api',
  state: 'active',
  enabled: true,
  configured: true,
  privacy_class: 'offbox_media',
  cost_hint: 'Paid provider',
  latency_hint: 'about a minute',
  capabilities: [
    {id: 't2i', engines: [{id: 'e-cloud', label: 'Cloud', proven: true,
      sizes: [{width: 1024, height: 1024, shape: 'square', tier: 'standard',
        proven: true}]}],
      models: [{id: 'cloud-model', engine_id: 'e-cloud'}],
      inputs: [], min_refs: 0, prompt_required: true,
      cost_formula: {fixed_ticks_by_model: {'cloud-model': 400000000},
        min_billable_ticks: 100000000}}
  ]
};

const BOOTSTRAP = {tools: [], limits: {max_prompt_chars: 6000},
  connectors: [LOCAL, CLOUD]};

const api = {
  post: function (path, body, options) {
    /* The composition is not what these tests are about. */
    if (path === '/api/compose') return Promise.resolve({prompt: 'composed'});
    const box = deferred();
    calls.post.push({path: path, body: body, options: options, settled: false,
      resolve: box.resolve, reject: box.reject});
    return box.promise;
  },
  get: function (path, options) {
    if (path.indexOf('/api/jobs/') === 0) {
      const box = deferred();
      const call = {path: path, options: options, settled: false,
        resolve: box.resolve, reject: box.reject};
      calls.get.push(call);
      const signal = options && options.signal;
      if (signal) {
        if (signal.aborted) {
          call.settled = true;
          return Promise.reject(abortError());
        }
        signal.addEventListener('abort', function () {
          call.settled = true;
          box.reject(abortError());
        }, {once: true});
      }
      return box.promise;
    }
    if (path === '/api/bootstrap') return Promise.resolve(BOOTSTRAP);
    if (path.indexOf('/api/presets') === 0) return Promise.resolve({items: []});
    if (path.indexOf('/api/starters') === 0) return Promise.resolve({items: []});
    if (path.indexOf('/api/assets') === 0) return Promise.resolve({items: []});
    if (path.indexOf('/api/loras') === 0) return Promise.resolve({items: []});
    if (path.indexOf('/api/spend') === 0) {
      return Promise.resolve({provider_job_cap_ticks: {}});
    }
    return Promise.resolve({});
  },
  /* This Mac takes about a minute to make a picture. */
  estimate: function () {
    return Promise.resolve({low_s: 60, high_s: 120, queue_wait_s: 0});
  },
  artifactUrl: function (jobId, artifactId) {
    return '/api/jobs/' + jobId + '/artifacts/' + artifactId;
  },
  messageOf: function (err) {
    return (err && err.message) || 'Something went wrong.';
  },
  codeOf: function (err) { return (err && err.code) || 'error'; }
};

window.StudioMac = {
  screens: {},
  api: api,
  router: {
    go: function () {},
    reportError: function (err) { reported.push(err); }
  },
  agentScreens: {
    register: function () { return function () {}; }
  },
  agentEvents: {
    emit: function (name, payload) { events.push({name: name, payload: payload}); },
    on: function () {}
  },
  jobDetail: {open: function (jobId) { jobDetails.push(jobId); }},
  covers: {linksOf: function () { return Promise.resolve({}); }},
  recipeCard: {save: function () { return Promise.resolve({}); }},
  apps: {load: function () { return Promise.resolve({video: []}); }},
  wording: {
    this: function () { return 'this Mac'; },
    This: function () { return 'This Mac'; },
    isMac: function () { return true; },
    leaves: function () { return 'leaves this Mac'; }
  },
  styles: {looks: [], artists: []}
};

const context = vm.createContext({
  window: window,
  document: document,
  console: console,
  setTimeout: setTimeout,
  clearTimeout: clearTimeout,
  setInterval: setInterval,
  clearInterval: clearInterval,
  AbortController: AbortController,
  Event: Event
});

vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);

/* The sheet of the consent is not opened here: the test gives the answer
   the operator would give. */
let consentAnswer = true;
let consentAsked = 0;
window.StudioMac.ui.confirmOffBox = function () {
  consentAsked += 1;
  return Promise.resolve(consentAnswer);
};

vm.runInContext(fs.readFileSync(process.argv[3], 'utf8'), context);

/* ---- the handles a test needs ---- */

function flush(times) {
  const count = times || 16;
  let chain = Promise.resolve();
  for (let index = 0; index < count; index += 1) {
    chain = chain.then(function () {
      return new Promise(function (resolve) { setTimeout(resolve, 0); });
    });
  }
  return chain;
}

const DRAFT_KEY = 'studio-mac-create-draft';

function setDraft(draft) {
  storage.set(DRAFT_KEY, JSON.stringify(draft));
}

function savedDraft() {
  const raw = storage.get(DRAFT_KEY);
  return raw ? JSON.parse(raw) : null;
}

function mountScreen() {
  const root = makeNode('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#create'].mount(root);
  return {root: root, handle: handle};
}

function jobPosts() {
  return calls.post.filter(function (call) { return call.path === '/api/jobs'; });
}

function answerPost(call, payload) {
  call.settled = true;
  call.resolve(payload);
}

function failPost(call, err) {
  call.settled = true;
  call.reject(err || new Error('The service refused the job.'));
}

function openGet(jobId) {
  const found = calls.get.filter(function (call) {
    return call.path === '/api/jobs/' + jobId && !call.settled;
  });
  return found[0] || null;
}

function answerGet(jobId, payload) {
  const call = openGet(jobId);
  if (!call) throw new Error('no open question about ' + jobId);
  call.settled = true;
  call.resolve(payload);
  return call;
}

function makeButton(root) {
  return root.querySelector('[data-testid="create-generate"]');
}

function resultCards(root) {
  return root.querySelectorAll('.result-card');
}

/* The word of what the pictures of this Make cost, where the picture
   options say it. */
function costWord() {
  const group = overlay.querySelector('[data-testid="settings-connector-run"]');
  if (!group) return '';
  const note = group.querySelector('.field-hint');
  return note ? note.textContent : '';
}

/* A draft that asks for a number of pictures and a seed. */
function draftFor(options) {
  const opts = options || {};
  const draft = {
    prompt: 'a fox runs through the snow',
    manual: true,
    capability: 't2i',
    selection: {mode: 'picture'},
    options: {
      connectorId: opts.connectorId || 'cloud',
      engineId: opts.engineId || 'e-cloud',
      width: 1024,
      height: 1024,
      variations: opts.variations || 1
    }
  };
  if (opts.seed !== undefined) draft.options.seed = opts.seed;
  return draft;
}
"""


def run_node(assertions: str) -> None:
    """Mount the Create screen on a very small DOM, then assert."""

    script = (
        HARNESS
        + "\n(async () => {\n"
        + assertions
        + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(WEB / "state.js"),
            str(WEB / "components.js"),
            str(WEB / "create.js"),
        ],
        text=True,
        capture_output=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_a_missing_fast_mode_default_is_off() -> None:
    """Quick Create does not turn fast mode on just because an engine can."""

    run_node(
        """
        CLOUD.capabilities[0].engines[0].default_speed_lora = true;
        setDraft(draftFor({}));
        const screen = mountScreen();
        await flush();
        makeButton(screen.root).click();
        await flush();
        assert.equal(jobPosts().length, 1);
        assert.equal(jobPosts()[0].body.speed_lora, false);
        screen.handle.destroy();
        """
    )


def test_a_saved_fast_mode_is_not_defaulted_before_preferences_arrive() -> None:
    """The saved on choice wins when bootstrap is faster than preferences."""

    run_node(
        """
        const originalGet = window.StudioMac.api.get;
        const preference = deferred();
        window.StudioMac.api.get = function (path, options) {
          if (path === '/api/preferences') return preference.promise;
          return originalGet(path, options);
        };
        setDraft(draftFor({}));
        const screen = mountScreen();
        await flush(4);
        preference.resolve({defaults: {fast_mode_create: true}});
        await flush();
        makeButton(screen.root).click();
        await flush();
        assert.equal(jobPosts().length, 1);
        assert.equal(jobPosts()[0].body.speed_lora, true);
        screen.handle.destroy();
        """
    )


def test_a_saved_declared_model_resolution_is_sent() -> None:
    """A cloud model's named size remains a Quick Create request size."""

    run_node(
        """
        CLOUD.capabilities[0].models[0].resolutions = ['1024x1024', '1024x1536'];
        window.StudioMac.state.setPreferences({defaults: {
          connector: 'cloud', engine: 'e-cloud', width: 1024, height: 1536,
          fast_mode_create: false
        }});
        const draft = draftFor({});
        draft.options.connectorId = null;
        draft.options.engineId = null;
        draft.options.width = null;
        draft.options.height = null;
        setDraft(draft);
        const screen = mountScreen();
        await flush();
        makeButton(screen.root).click();
        await flush();
        assert.equal(jobPosts().length, 1);
        assert.equal(jobPosts()[0].body.width, 1024);
        assert.equal(jobPosts()[0].body.height, 1536);
        screen.handle.destroy();
        """
    )


def test_the_count_is_a_choice_in_the_options_and_kept_in_the_draft() -> None:
    """The count is offered with the other picture options, it is told in
    the price, and it comes back with the draft."""

    run_node(
        """
        CLOUD.capabilities[0].models.unshift({id: 'other', engine_id: 'other-engine'});
        CLOUD.capabilities[0].cost_formula.fixed_ticks_by_model.other = 9000000000;
        setDraft(draftFor({seed: 100}));
        const screen = mountScreen();
        await flush();

        /* The count is a choice of the folded part of the picture options. */
        screen.root.querySelector('[data-testid="create-settings"]').click();
        const more = overlay.querySelector('[data-testid="create-settings-more"]');
        assert.ok(more, 'the picture options have a folded part');
        assert.ok(!more.open, 'the folded part starts closed');
        assert.ok(more.querySelector('[data-testid="settings-variations-1"]'),
          'the count is in the folded part');
        assert.ok(overlay.querySelector('[data-testid="settings-variations-1"]')
          .classList.contains('is-on'), 'one picture is the default');

        /* Four pictures cost four times one: the registry says $0.04 for
           the model of the cloud. */
        overlay.querySelector('[data-testid="settings-variations-4"]').click();
        assert.ok(costWord().indexOf('$0.16') >= 0,
          'four pictures cost four times one: ' + costWord());
        assert.equal(screen.root.querySelector('.quick-summary-cost').textContent,
          '4 pictures ≈ $0.16');
        CLOUD.capabilities[0].cost_formula.min_billable_ticks = 500000000;
        overlay.querySelector('[data-testid="settings-variations-2"]').click();
        assert.equal(screen.root.querySelector('.quick-summary-cost').textContent,
          '2 pictures ≈ $0.10');
        CLOUD.capabilities[0].cost_formula.min_billable_ticks = 100000000;
        overlay.querySelector('[data-testid="settings-variations-4"]').click();

        /* The count travels with the draft, like any other choice. */
        assert.equal(savedDraft().options.variations, 4);

        /* The next visit finds the count again. */
        screen.handle.destroy();
        const again = mountScreen();
        await flush();
        again.root.querySelector('[data-testid="create-settings"]').click();
        assert.ok(overlay.querySelector('[data-testid="settings-variations-4"]')
          .classList.contains('is-on'), 'the count is back');

        /* A service that says no fixed price keeps its own words. */
        const formula = CLOUD.capabilities[0].cost_formula;
        CLOUD.capabilities[0].cost_formula = null;
        again.handle.destroy();
        const plain = mountScreen();
        await flush();
        plain.root.querySelector('[data-testid="create-settings"]').click();
        assert.ok(costWord().indexOf('4 × Paid provider') >= 0,
          'the price of the service is told: ' + costWord());
        plain.handle.destroy();
        CLOUD.capabilities[0].cost_formula = formula;

        /* The wait of this Mac is told for all the pictures: they are made
           one after another here. */
        setDraft(draftFor({connectorId: 'local', engineId: 'e-local'}));
        const one = mountScreen();
        await flush();
        assert.ok(one.root.querySelector('[data-testid="create-summary"]')
          .textContent.includes(window.StudioMac.fmt.rangeWords(60, 120)),
          'the wait of one picture: ' +
          one.root.querySelector('[data-testid="create-summary"]').textContent);
        one.handle.destroy();
        setDraft(draftFor({connectorId: 'local', engineId: 'e-local',
          variations: 4}));
        const four = mountScreen();
        await flush();
        assert.ok(four.root.querySelector('[data-testid="create-summary"]')
          .textContent.includes(window.StudioMac.fmt.rangeWords(240, 480)),
          'the wait of four pictures: ' +
          four.root.querySelector('[data-testid="create-summary"]').textContent);
        four.handle.destroy();
        """
    )


def test_a_make_of_several_pictures_asks_once_and_sends_them_all() -> None:
    """One consent for the whole set, and every picture of it is a job of
    its own with a seed of its own."""

    run_node(
        """
        setDraft(draftFor({variations: 2, seed: 100}));
        const screen = mountScreen();
        await flush();

        /* A refusal sends nothing. */
        consentAnswer = false;
        makeButton(screen.root).click();
        await flush();
        assert.equal(consentAsked, 1, 'the consent is asked once');
        assert.equal(jobPosts().length, 0, 'a refusal sends nothing');

        /* The consent is asked once for the whole set, not once for each
           picture of it. */
        const answer = deferred();
        window.StudioMac.ui.confirmOffBox = () => {
          consentAsked += 1;
          return answer.promise;
        };
        makeButton(screen.root).click();
        makeButton(screen.root).click();
        await flush();
        assert.equal(consentAsked, 2);
        assert.equal(jobPosts().length, 0);
        const prompt = screen.root.querySelector('[data-testid="create-prompt"]');
        prompt.value = 'changed while asking';
        prompt.dispatchEvent({type: 'input'});
        answer.resolve(true);
        await flush();
        assert.equal(consentAsked, 2, 'the consent is asked again for the next Make');
        const posts = jobPosts();
        assert.equal(posts.length, 2, 'both pictures are sent');
        /* They are sent before either is answered: they do not wait for
           one another. */
        assert.equal(posts.filter((post) => post.settled).length, 0,
          'neither picture waits for the other');
        /* The seeds of the set follow the seed that was asked for. */
        assert.deepEqual(posts.map((post) => post.body.seed), [100, 101]);
        assert.ok(posts.every((post) => post.body.offbox_consent === true),
          'the consent travels with every request');
        /* Everything else is the same picture. */
        const first = Object.assign({}, posts[0].body);
        const second = Object.assign({}, posts[1].body);
        delete first.seed;
        delete second.seed;
        assert.deepEqual(first, second, 'the requests are the same picture');
        assert.equal(first.prompt, 'a fox runs through the snow');

        /* Both jobs are accepted: the Agent panel hears about both. */
        answerPost(posts[0], {job_id: 'job-1'});
        answerPost(posts[1], {job_id: 'job-2'});
        await flush();
        const made = events.filter((event) => event.name === 'jobSubmitted');
        assert.equal(made.length, 2, 'both jobs are told');
        assert.deepEqual(made.map((event) => event.payload.jobId),
          ['job-1', 'job-2']);
        assert.ok(made.every((event) => event.payload.toolId === 'quick'),
          'the tool of the Make travels with both');
        assert.equal(reported.length, 0, 'nothing went wrong');
        const late = deferred();
        window.StudioMac.ui.confirmOffBox = () => late.promise;
        makeButton(screen.root).click();
        screen.handle.destroy();
        late.resolve(true);
        await flush();
        assert.equal(jobPosts().length, 2);
        """
    )


def test_a_blank_seed_is_one_base_for_the_whole_set() -> None:
    """A blank seed is one fresh base, and the seeds of the set follow it.
    A seed that cannot fit the set is refused."""

    run_node(
        """
        vm.runInContext('globalThis.randomCalls = 0; Math.random = () => { randomCalls += 1; return 0.9999999999; };', context);

        for (const count of [1, 2, 4]) {
          setDraft(draftFor({variations: count}));
          const screen = mountScreen();
          await flush();
          const before = jobPosts().length;
          makeButton(screen.root).click();
          await flush();
          const posts = jobPosts().slice(before);
          assert.equal(posts.length, count, count + ' pictures are sent');
          const seeds = posts.map((post) => post.body.seed);
          /* One base for the whole set: the seeds follow it. */
          for (let index = 1; index < seeds.length; index += 1) {
            assert.equal(seeds[index], seeds[index - 1] + 1,
              'the seeds of the set follow one another');
          }
          assert.ok(seeds[0] >= 0 && seeds[0] <= 4294967295 - (count - 1),
            'the base leaves room for the others');
          screen.handle.destroy();
        }

        assert.equal(vm.runInContext('randomCalls', context), 3);
        assert.equal(savedDraft().options.seed, '');

        /* A seed that cannot hold the whole set is refused, and nothing is
           sent. */
        setDraft(draftFor({variations: 2, seed: 4294967295}));
        const tight = mountScreen();
        await flush();
        const before = jobPosts().length;
        const asked = consentAsked;
        makeButton(tight.root).click();
        await flush();
        assert.equal(jobPosts().length, before, 'nothing is sent');
        assert.equal(consentAsked, asked, 'nothing is asked either');
        tight.handle.destroy();
        """
    )


def test_every_picture_of_a_make_answers_for_itself() -> None:
    """The pictures of one Make are told apart: one of them can be refused,
    one of them can fail, and the one that is ready is a result of its own."""

    run_node(
        """
        setDraft(draftFor({variations: 4, seed: 100}));
        const screen = mountScreen();
        await flush();
        makeButton(screen.root).click();
        await flush();
        const posts = jobPosts();
        assert.equal(posts.length, 4, 'all the pictures are sent');
        answerPost(posts[3], {job_id: 'job-4'});
        await flush();

        /* The service refuses one of them: it says so. */
        failPost(posts[0], new Error('The service refused the job.'));
        await flush();
        assert.ok(screen.root.textContent.indexOf('The service refused the job.') >= 0,
          'the refusal is said');

        /* One of them is made: it joins the results of the session. */
        answerPost(posts[1], {job_id: 'job-2'});
        await flush();
        answerGet('job-2', {job_id: 'job-2', state: 'completed',
          artifacts: [{artifact_id: 'a2', url: '/two.png'}]});
        await flush();
        const cards = resultCards(screen.root);
        assert.equal(cards.length, 1, 'the ready picture is shown');
        assert.equal(cards[0].querySelector('img').src, '/two.png');

        /* The last one fails while it is made: it says why, and the picture
           that is ready stays. */
        answerPost(posts[2], {job_id: 'job-3'});
        await flush();
        answerGet('job-3', {job_id: 'job-3', state: 'failed',
          error: {message: 'The engine gave up.'}});
        await flush();
        assert.ok(screen.root.textContent.indexOf('The engine gave up.') >= 0,
          'the failure says why');
        answerGet('job-4', {job_id: 'job-4', state: 'completed',
          artifacts: [{artifact_id: 'a4', url: '/four.png'}]});
        await flush();
        assert.equal(resultCards(screen.root).length, 2);
        screen.handle.destroy();
        """
    )


def test_create_says_when_no_enabled_service_can_make_a_picture() -> None:
    run_node(
        """
        BOOTSTRAP.connectors = [];
        const screen = mountScreen();
        await flush();
        assert.ok(screen.root.textContent.indexOf('Not available with your services.') >= 0);
        assert.equal(makeButton(screen.root).disabled, true);
        screen.handle.destroy();
        """
    )
