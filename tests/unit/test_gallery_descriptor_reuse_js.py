"""The words of a picture live as long as a slot holds that picture.

One picture of the gallery may fill several slots at once - a character and
an outfit, say. The descriptor of the picture belongs to the picture and not
to one slot: it stays as long as one of the slots holds it, and it goes only
when the last of them goes.

The screen is mounted for real here: the picks are made by the buttons of
the screen and the words are read from the request the screen composes.
"""

from __future__ import annotations

from pathlib import Path
import subprocess

import pytest


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

/* ---- a very small DOM: enough for the Create screen ---- */

function selectorParts(selector) {
  const parts = {tag: null, classes: [], attrs: []};
  const text = String(selector || '').trim();
  const tagMatch = text.match(/^[a-zA-Z][a-zA-Z0-9-]*/);
  if (tagMatch) parts.tag = tagMatch[0].toUpperCase();
  const attrRe = /\[([^\]=]+)(?:=["']?([^"'\]]*)["']?)?\]/g;
  let match = attrRe.exec(text);
  while (match !== null) {
    parts.attrs.push({name: match[1].trim(),
      value: match[2] === undefined ? null : match[2]});
    match = attrRe.exec(text);
  }
  const classRe = /\.([a-zA-Z0-9_-]+)/g;
  match = classRe.exec(text);
  while (match !== null) {
    parts.classes.push(match[1]);
    match = classRe.exec(text);
  }
  return parts;
}

function matchesSelector(node, parts) {
  if (!node || node.nodeType !== 1) return false;
  if (parts.tag && node.tagName !== parts.tag) return false;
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
    open: false,
    listeners: {},
    appendChild: function (child) {
      if (!child) return child;
      if (child.parentNode) child.parentNode.removeChild(child);
      child.parentNode = node;
      node.childNodes.push(child);
      return child;
    },
    insertBefore: function (child, before) {
      if (!before) return node.appendChild(child);
      if (child.parentNode) child.parentNode.removeChild(child);
      const index = node.childNodes.indexOf(before);
      if (index < 0) return node.appendChild(child);
      node.childNodes.splice(index, 0, child);
      child.parentNode = node;
      return child;
    },
    removeChild: function (child) {
      const index = node.childNodes.indexOf(child);
      if (index >= 0) node.childNodes.splice(index, 1);
      child.parentNode = null;
      return child;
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
    remove: function () {
      if (this.parentNode) this.parentNode.removeChild(this);
    },
    setAttribute: function (name, value) {
      node.attributes[name] = String(value);
      if (name === 'class') node.className = String(value);
    },
    getAttribute: function (name) {
      return Object.prototype.hasOwnProperty.call(node.attributes, name)
        ? node.attributes[name] : null;
    },
    hasAttribute: function (name) {
      return node.getAttribute(name) !== null;
    },
    removeAttribute: function (name) {
      delete node.attributes[name];
    },
    addEventListener: function (name, fn) {
      if (!node.listeners[name]) node.listeners[name] = [];
      node.listeners[name].push(fn);
    },
    removeEventListener: function () {},
    dispatchEvent: function (event) {
      const name = event && event.type;
      (node.listeners[name] || []).forEach((fn) => fn.call(node, event));
      return true;
    },
    click: function () {
      node.dispatchEvent({type: 'click', target: node});
    },
    focus: function () {},
    blur: function () {},
    setSelectionRange: function () {},
    getBoundingClientRect: function () {
      return {left: 0, top: 0, width: 1, height: 1};
    },
    querySelector: function (selector) {
      return findAll(node, selector)[0] || null;
    },
    querySelectorAll: function (selector) {
      return findAll(node, selector);
    }
  };
  Object.defineProperty(node, 'firstChild', {
    get: function () { return node.childNodes[0] || null; }
  });
  Object.defineProperty(node, 'children', {
    get: function () { return node.childNodes.slice(); }
  });
  Object.defineProperty(node, 'nextSibling', {
    get: function () {
      if (!node.parentNode) return null;
      const index = node.parentNode.childNodes.indexOf(node);
      if (index < 0) return null;
      return node.parentNode.childNodes[index + 1] || null;
    }
  });
  Object.defineProperty(node, 'isConnected', {
    get: function () { return Boolean(node.parentNode); }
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

/* ---- the world of the screen ---- */

const SHARED = 'gallery:aaa:img_0';
const OTHER = 'gallery:aaa:img_1';

/* The one picture of the gallery, offered by every picker of the screen. */
const ASSET = {
  asset_id: SHARED,
  kind: 'character',
  display_name: 'The one picture',
  mime_type: 'image/png',
  byte_size: 12,
  content_url: '/api/jobs/aaa/artifacts/img_0',
  thumbnail_url: '/api/jobs/aaa/artifacts/img_0/thumbnail',
  appearance_note: 'Green eyes and dark hair',
  reference_images: []
};

const BOOTSTRAP = {
  system: {os: 'darwin'},
  tools: [],
  connectors: [{
    id: 'local',
    label: 'This Mac',
    kind: 'local',
    state: 'active',
    enabled: true,
    configured: true,
    privacy_class: 'local_only',
    capabilities: [
      {id: 't2i', label: 'Picture', prompt_required: true, min_refs: 0, max_refs: 4,
        engines: [{id: 'turbo', label: 'Turbo', proven: true, max_refs: 4,
          sizes: [{width: 1024, height: 1024, proven: true}]}]},
      {id: 'edit', label: 'Edit', prompt_required: false, min_refs: 0, max_refs: 4,
        engines: [{id: 'turbo', label: 'Turbo', proven: true, max_refs: 4,
          sizes: [{width: 1024, height: 1024, proven: true}]}]}
    ]
  }],
  limits: {max_references: 4, max_prompt_chars: 4000}
};

const PREFERENCES = {
  advisor: null,
  defaults: null,
  expressions: {items: []},
  word_poses: {items: [{id: 'wp-1', phrase: 'a leap over the fence', label: 'a leap'}]}
};

const composePayloads = [];
const calls = {get: [], post: []};

const api = {
  get: function (path) {
    calls.get.push(path);
    if (path === '/api/bootstrap') return Promise.resolve(BOOTSTRAP);
    if (path === '/api/preferences') return Promise.resolve(PREFERENCES);
    if (path.indexOf('/api/assets') === 0) {
      return Promise.resolve({items: [ASSET]});
    }
    if (path === '/api/presets' || path === '/api/starters') {
      return Promise.resolve({items: []});
    }
    return Promise.resolve({items: []});
  },
  post: function (path, body) {
    calls.post.push({path: path, body: body});
    if (path === '/api/compose') {
      composePayloads.push(body);
      return Promise.resolve({prompt: 'A picture of a fox in the snow.'});
    }
    return Promise.resolve({});
  },
  estimate: function () {
    return Promise.resolve({estimate_s: 12, low_s: 8, high_s: 20});
  },
  upload: function (path) {
    return Promise.resolve({asset_id: OTHER});
  },
  artifactUrl: function (jobId, artifactId, thumb) {
    return '/api/jobs/' + jobId + '/artifacts/' + artifactId + (thumb ? '/thumbnail' : '');
  },
  messageOf: function (err) {
    return (err && err.message) || 'Something went wrong.';
  },
  codeOf: function (err) {
    return (err && err.code) || 'error';
  }
};

const storage = new Map();
const store = {
  getItem: function (key) {
    return storage.has(key) ? storage.get(key) : null;
  },
  setItem: function (key, value) {
    storage.set(key, String(value));
  },
  removeItem: function (key) {
    storage.delete(key);
  }
};

const overlay = makeNode('div');
const body = makeNode('body');
const document = {
  readyState: 'complete',
  body: body,
  activeElement: null,
  createElement: function (tag) { return makeNode(tag); },
  createElementNS: function (ns, tag) { return makeNode(tag); },
  getElementById: function (id) {
    return id === 'overlay-root' ? overlay : null;
  },
  querySelector: function (selector) {
    return findAll(body, selector)[0] || null;
  },
  querySelectorAll: function (selector) {
    return findAll(body, selector);
  },
  addEventListener: function () {}
};

const window = {
  location: {hash: '#create'},
  history: {replaceState: function () {}},
  document: document,
  sessionStorage: store,
  localStorage: store,
  setTimeout: function (fn, delay) {
    return setTimeout(fn, Math.min(Number(delay) || 0, 100));
  },
  clearTimeout: clearTimeout,
  setInterval: function () { return 0; },
  clearInterval: function () {},
  addEventListener: function () {},
  removeEventListener: function () {},
  AbortController: AbortController,
  Event: Event,
  StudioMac: {
    screens: {},
    api: api,
    router: {go: function () {}, reportError: function () {}},
    covers: {
      sweepState: function () { return new Promise(function () {}); },
      linksOf: function () { return Promise.resolve({}); },
      watchSweep: function () { return function () {}; }
    },
    agentScreens: {
      register: function (route, controller) {
        window.StudioMac.agentController = controller;
        return function () { delete window.StudioMac.agentController; };
      }
    },
    agentEvents: {emit: function () {}, on: function () {}},
    jobDetail: {open: function () {}},
    recipeCard: {typedReferences: function () { return []; }},
    wording: {
      this: function () { return 'this Mac'; },
      This: function () { return 'This Mac'; },
      isMac: function () { return true; },
      leaves: function () { return 'leaves this Mac'; }
    }
  }
};
window.window = window;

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

for (const path of [process.argv[1], process.argv[2], process.argv[3], process.argv[4]]) {
  vm.runInContext(fs.readFileSync(path, 'utf8'), context);
}

/* The picker is not what this file is about: the screen is given the
   picture of the gallery directly. */
window.StudioMac.ui.pickAsset = async function () { return ASSET; };
window.StudioMac.ui.pickAssets = async function () { return [ASSET]; };

/* ---- the screen ---- */

const root = makeNode('div');
body.appendChild(root);
const screen = window.StudioMac.screens['#create'].mount(root);

const settle = async function () {
  for (let index = 0; index < 10; index += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
};

const pick = async function (testid) {
  const node = root.querySelector('[data-testid="' + testid + '"]');
  assert.ok(node, 'the button ' + testid + ' is on the screen');
  node.click();
  await settle();
};

const chip = async function (label) {
  const node = root.querySelector('[aria-label="' + label + '"]');
  assert.ok(node, 'the chip ' + label + ' is on the screen');
  node.click();
  await settle();
};

const payload = function () {
  assert.ok(composePayloads.length, 'the screen has composed a request');
  return composePayloads[composePayloads.length - 1];
};

const draft = function () {
  const raw = window.sessionStorage.getItem('studio-mac-create-draft');
  return raw ? JSON.parse(raw) : null;
};
"""


def run_create_node(body: str) -> None:
    """Mount the Create screen on a very small DOM, then assert."""

    script = (
        HARNESS
        + "\n(async () => {\n"
        + body
        + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(WEB / "state.js"),
            str(WEB / "components.js"),
            str(WEB / "wording.js"),
            str(WEB / "create.js"),
        ],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_one_picture_may_fill_several_slots_and_keeps_its_words() -> None:
    """A slot that goes away does not take the words of a picture with it."""

    run_create_node(
        """
        /* Five pictures fit: the one picture of the gallery fills every
           slot at once, and the limit counts the slots. */
        BOOTSTRAP.limits.max_references = 5;
        BOOTSTRAP.connectors[0].capabilities.forEach(cap => {
          cap.max_refs = 5;
          cap.engines[0].max_refs = 5;
        });
        await settle();

        /* The one picture of the gallery fills every slot at once. */
        await pick('create-character-choose');
        await pick('create-outfit-choose');
        await pick('create-location-choose');
        await pick('create-pose-choose');
        await pick('create-extras-choose');
        assert.equal(draft().extras.length, 1);

        assert.ok(payload().assets[SHARED], 'the picture has its words');
        assert.equal(payload().assets[SHARED].name, 'The one picture');

        /* Every slot that goes away leaves the picture to the others. */
        await pick('create-outfit-remove');
        assert.equal(payload().selection.outfit, null, 'the outfit is gone');
        assert.ok(payload().assets[SHARED], 'the words of the picture stay');

        await pick('create-location-remove');
        assert.equal(payload().selection.location, null, 'the location is gone');
        assert.ok(payload().assets[SHARED], 'the words of the picture stay');

        /* The words of a pose put the picture of the pose away. */
        await pick('create-word-pose-chip');
        assert.equal(payload().selection.pose, null, 'the pose picture is away');
        assert.ok(payload().assets[SHARED], 'the words of the picture stay');

        /* The extra picture goes away as well. */
        await pick('create-extras-remove');
        assert.equal(payload().selection.characters.length, 1,
          'the character is still in the picture');
        assert.equal(payload().selection.characters[0].id, SHARED);
        assert.ok(payload().assets[SHARED],
          'the character still holds the words of the picture');
        assert.equal(payload().assets[SHARED].name, 'The one picture');
        """
    )


def test_the_last_use_of_a_picture_lets_its_words_go() -> None:
    """The words go when the last slot that holds the picture goes."""

    run_create_node(
        """
        await settle();

        await pick('create-character-choose');
        await pick('create-outfit-choose');
        assert.ok(payload().assets[SHARED], 'the picture has its words');

        await pick('create-outfit-remove');
        assert.ok(payload().assets[SHARED],
          'the character still holds the words of the picture');

        await pick('create-character-remove');
        assert.equal(payload().selection.characters.length, 0,
          'the character is gone');
        assert.equal(payload().assets[SHARED], undefined,
          'the words of the picture went with it');
        """
    )


def test_a_picture_put_back_by_the_limit_keeps_its_words() -> None:
    """A slot that does not fit is put back; the picture is not."""

    run_create_node(
        """
        /* This engine takes two pictures. */
        BOOTSTRAP.limits.max_references = 2;
        await settle();

        await pick('create-character-choose');
        window.StudioMac.ui.pickAsset = async () => Object.assign({}, ASSET, {asset_id: OTHER});
        await pick('create-pose-choose');
        window.StudioMac.ui.pickAsset = async () => Object.assign({}, ASSET, {asset_id: 'gallery:bbb:img_0'});
        await pick('create-outfit-choose');

        assert.equal(payload().selection.outfit, null,
          'the outfit did not fit and was put back');
        assert.equal(payload().selection.pose, OTHER, 'the pose is still there');
        assert.equal(payload().selection.characters[0].id, SHARED);
        assert.ok(payload().assets[SHARED],
          'the character and the pose still hold the words of the picture');

        /* The last slot that holds the picture goes: the words go too. */
        await pick('create-pose-remove');
        assert.ok(payload().assets[SHARED],
          'the character still holds the words of the picture');

        await pick('create-character-remove');
        assert.equal(payload().assets[SHARED], undefined,
          'the words of the picture went with the last of them');
        """
    )


def test_an_extra_picture_that_shares_the_picture_keeps_it() -> None:
    """The extra picture is a holder of the picture as well."""

    run_create_node(
        """
        await settle();

        await pick('create-character-choose');
        await pick('create-extras-choose');
        assert.ok(payload().assets[SHARED], 'the picture has its words');

        /* The extra picture goes away: the character still holds it. */
        await pick('create-extras-remove');
        assert.ok(payload().assets[SHARED],
          'the character still holds the words of the picture');

        await pick('create-character-remove');
        assert.equal(payload().assets[SHARED], undefined,
          'the words of the picture went with the last of them');
        """
    )


@pytest.mark.parametrize("survivor", ["pose", "outfit", "location", "extras"])
def test_removing_character_retains_other_slots_and_extras(survivor: str) -> None:
    run_create_node("""
        await settle();
        await pick('create-character-choose');
        await pick('create-SURVIVOR-choose');
        await pick('create-character-remove');
        assert.ok(payload().assets[SHARED]);
        if ('SURVIVOR' === 'extras') assert.equal(draft().extras[0].id, SHARED);
        else assert.equal(payload().selection.SURVIVOR, SHARED);
        await pick('create-SURVIVOR-remove');
        assert.equal(payload().assets[SHARED], undefined);
    """.replace("SURVIVOR", survivor))


def test_shared_character_and_outfit_keep_both_slots_when_card_reopens() -> None:
    run_create_node(r"""
        vm.runInContext(fs.readFileSync(process.argv[4].replace(/create\.js$/, 'recipe-card.js'), 'utf8'), context);
        await settle();
        await pick('create-character-choose');
        await pick('create-outfit-choose');
        const saved = window.StudioMac.agentController.exportCard();
        assert.deepEqual(Array.from(saved.inputs, item => [item.id, item.slot]),
          [[SHARED, 'character'], [SHARED, 'outfit']]);
        screen.destroy();
        root.textContent = '';
        window.StudioMac.state.setHandoff({intent: 'recipe-card', recipeId: 'recipe',
          cardId: 'card', card: saved});
        window.StudioMac.screens['#create'].mount(root);
        await settle();
        await pick('create-character-remove');
        const remaining = window.StudioMac.agentController.exportCard();
        assert.deepEqual(Array.from(remaining.inputs, item => [item.id, item.slot]), [[SHARED, 'outfit']]);
    """)


def test_an_extra_picture_shows_the_small_copy_of_the_picture() -> None:
    """The row of an extra picture shows the small copy when there is one."""

    run_create_node(
        """
        await settle();

        await pick('create-extras-choose');
        const extras = draft().extras;
        assert.equal(extras.length, 1);
        assert.equal(extras[0].id, SHARED);
        assert.equal(extras[0].thumb, ASSET.thumbnail_url,
          'the small copy of the picture is what the row shows');
        """
    )


def test_one_picture_in_two_slots_is_two_pictures_of_the_request() -> None:
    """A character and an outfit of one and the same picture: two inputs."""

    run_create_node(
        """
        await settle();

        await pick('create-character-choose');
        await pick('create-outfit-choose');
        assert.equal(payload().selection.characters[0].id, SHARED);
        assert.equal(payload().selection.outfit, SHARED);

        window.StudioMac.ui.pollJob = async () => null;
        await pick('create-generate');
        const submitted = calls.post.filter((call) => call.path === '/api/jobs');
        assert.equal(submitted.length, 1, 'Make submitted a job');
        assert.deepEqual(Array.from(submitted[0].body.inputs, (item) => item.id),
          [SHARED, SHARED], 'the picture is carried twice, in order');
        """
    )
