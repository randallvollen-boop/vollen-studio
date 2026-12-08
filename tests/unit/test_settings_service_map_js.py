"""Settings > Connections: what each service can do.

The row of the map and the panel it opens are read in node with a fake
studio: the services it publishes are the ones under test. The table of
the tasks is the catalog of the studio itself, so the map says the tasks
in the order the catalog holds them.

A studio that has no capability map says nothing about its services: the
row is not drawn at all.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"
COMPONENTS = WEB / "components.js"
CAPABILITY_MAP = WEB / "capability-map.js"
SETTINGS = WEB / "settings.js"
CATALOG = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "outcomes.json"

#: A fake browser: enough of a document for the helpers that draw.
DOM = r"""
function makeNode(tag) {
  const item = {
    tagName: String(tag).toUpperCase(),
    children: [],
    parent: null,
    attributes: {},
    style: {},
    value: '',
    disabled: false,
    hidden: false,
    className: '',
    ownText: '',
    listeners: {},
    appendChild(child) {
      item.children.push(child);
      child.parent = item;
      return child;
    },
    removeChild(child) {
      const index = item.children.indexOf(child);
      if (index >= 0) item.children.splice(index, 1);
      child.parent = null;
      return child;
    },
    setAttribute(name, value) { item.attributes[name] = String(value); },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(item.attributes, name)
        ? item.attributes[name] : null;
    },
    hasAttribute(name) { return item.getAttribute(name) !== null; },
    removeAttribute(name) { delete item.attributes[name]; },
    addEventListener(name, fn) {
      (item.listeners[name] = item.listeners[name] || []).push(fn);
    },
    removeEventListener() {},
    dispatchEvent(event) {
      (item.listeners[event.type] || []).forEach((fn) => fn.call(item, event));
    },
    click() { item.dispatchEvent({type: 'click', target: item}); }
  };
  item.classList = {
    add(name) {
      if (!item.className.split(/\s+/).includes(name)) {
        item.className += (item.className ? ' ' : '') + name;
      }
    },
    remove(name) {
      item.className = item.className.split(/\s+/)
        .filter((value) => value !== name).join(' ');
    },
    contains(name) { return item.className.split(/\s+/).includes(name); }
  };
  Object.defineProperty(item, 'textContent', {
    get() {
      return item.ownText + item.children.map((child) => child.textContent).join('');
    },
    set(value) {
      item.children = [];
      item.ownText = String(value === undefined || value === null ? '' : value);
    }
  });
  return item;
}
"""

#: The page is read in node: the helpers of the screen, the map of the
#: studio, and the fake browser they draw with.
HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const fakeDocument = {
  readyState: 'complete',
  body: makeNode('body'),
  documentElement: makeNode('html'),
  activeElement: null,
  title: '',
  createElement: (tag) => makeNode(tag),
  createElementNS: (ns, tag) => makeNode(tag),
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener() {}
};
/* One context for the whole page: the helpers of the browser and the
   screen are read in the order of the page. */
const context = vm.createContext({
  window: {}, document: fakeDocument, console: console,
  Node: function Node() {}
});
context.window.document = fakeDocument;
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const StudioMac = context.window.StudioMac;
const CATALOG = JSON.parse(fs.readFileSync(process.argv[4], 'utf8'));
const CONNECTORS = JSON.parse(process.argv[5]);
const WITH_MAP = process.argv[6] === '1';
/* The studio says what it publishes: the services, and the table of the
   tasks. */
StudioMac.state = {
  allowsService: () => true,
  allowsScreen: () => true,
  edition: () => null,
  setPreferences: () => {},
  reload: () => Promise.resolve({}),
  preferences: () => ({}),
  outcomes: () => CATALOG,
  excludedOutcomes: () => [],
  connectors: () => CONNECTORS,
  maxReferences: () => 3
};
StudioMac.screens = {};
if (WITH_MAP) {
  vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);
}
vm.runInContext(fs.readFileSync(process.argv[3], 'utf8'), context);
const settings = StudioMac.settings;

/* The panel of the map, as it is drawn. */
function panel() {
  const host = makeNode('div');
  settings.serviceMapPanel(host);
  return host;
}

/* The group of one service, and the tasks under it. */
function groupOf(host, title) {
  const groups = host.children.filter((node) => node.tagName === 'DIV');
  const found = groups.filter((group) =>
    group.children.some((child) => child.textContent === title))[0];
  return found || null;
}

function tasksOf(group) {
  return group.children.filter((node) => node.tagName === 'P')
    .map((node) => node.textContent);
}

/* The lines that are not under a service: the services that are not
   ready. */
function linesOf(host) {
  return host.children.filter((node) => node.tagName === 'P')
    .map((node) => node.textContent);
}
"""


def run_settings(
    assertions: str,
    *,
    connectors: list[dict] | None = None,
    with_map: bool = True,
) -> None:
    """Read the screen with a fake studio, then run JavaScript assertions.

    ``connectors`` are the services this Mac publishes. ``with_map`` is
    False for a studio that has no capability map at all: the map file is
    not read, and the row of the map is not drawn.
    """

    script = (
        DOM
        + HARNESS
        + "(function () {\n"
        + textwrap.dedent(assertions)
        + "\n})();\nconsole.log('DONE');\n"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(COMPONENTS),
            str(CAPABILITY_MAP),
            str(SETTINGS),
            str(CATALOG),
            json.dumps(connectors or []),
            "1" if with_map else "0",
        ],
        check=False,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


#: The picture service of a Mac that has nothing else: it makes pictures
#: and changes them, and it makes no clip at all.
OPENAI = {
    "id": "openai",
    "label": "OpenAI",
    "kind": "api",
    "state": "active",
    "configured": True,
    "capabilities": [
        {"id": "t2i", "engines": [{"id": "gpt_image", "label": "GPT Image"}]},
        {"id": "edit", "engines": [{"id": "gpt_image_edit", "label": "GPT Image edit"}]},
    ],
}

#: The service that makes clips as well as pictures.
GROK = {
    "id": "xai_grok",
    "label": "Grok",
    "kind": "api",
    "state": "active",
    "configured": True,
    "capabilities": [
        {"id": "t2i", "engines": [{"id": "grok_image", "label": "Grok Image"}]},
        {"id": "t2v", "engines": [{"id": "grok_video", "label": "Grok Video"}]},
        {"id": "i2v", "engines": [{"id": "grok_video", "label": "Grok Video"}]},
    ],
}

#: The service that may not do anything, and says why.
VENICE = {
    "id": "venice",
    "label": "Venice",
    "kind": "api",
    "state": "down",
    "configured": False,
    "health_reason": "Its key was refused.",
    "capabilities": [
        {"id": "t2v", "engines": [{"id": "venice_video", "label": "Venice Video"}]},
    ],
}


def test_a_service_that_makes_pictures_names_the_tasks_it_may_do() -> None:
    """OpenAI makes pictures: the panel says so, and says no clip."""

    run_settings(
        """
        const host = panel();
        const openai = groupOf(host, 'OpenAI');
        assert.ok(openai, 'the service is named');
        const names = tasksOf(openai);
        assert.equal(names.indexOf('Make a picture from words') >= 0, true,
          'it makes a picture from words');
        assert.equal(names.filter((name) => name.toLowerCase().indexOf('clip') >= 0).length, 0,
          'it makes no clip at all');
        /* The tasks keep the order of the catalog. */
        const order = CATALOG.map((row) => row.name);
        const places = names.map((name) => order.indexOf(name));
        assert.deepEqual(places, places.slice().sort((one, two) => one - two));
        """,
        connectors=[OPENAI],
    )


def test_the_row_says_how_many_services_there_are() -> None:
    """The row of the map is one row, and it counts the services."""

    run_settings(
        """
        const row = settings.serviceMapRow(() => {});
        assert.ok(row, 'the row is drawn when the studio has a map');
        assert.equal(row.getAttribute('data-testid'), 'settings-service-map');
        assert.equal(row.textContent.indexOf('What each service can do') >= 0, true);
        assert.equal(row.textContent.indexOf('1 service') >= 0, true,
          'the row says how many services the map holds');
        """,
        connectors=[OPENAI],
    )


def test_two_services_are_both_named_and_grok_makes_a_clip() -> None:
    """Grok makes clips: its own group says so, and OpenAI's does not."""

    run_settings(
        """
        const host = panel();
        const openai = groupOf(host, 'OpenAI');
        const grok = groupOf(host, 'Grok');
        assert.ok(openai, 'OpenAI is named');
        assert.ok(grok, 'Grok is named');
        const names = tasksOf(grok);
        assert.equal(names.indexOf('Make a clip from words') >= 0, true,
          'Grok makes a clip from words');
        assert.equal(tasksOf(openai).filter(
          (name) => name.toLowerCase().indexOf('clip') >= 0).length, 0,
          'OpenAI makes no clip');
        const row = settings.serviceMapRow(() => {});
        assert.equal(row.textContent.indexOf('2 services') >= 0, true);
        """,
        connectors=[OPENAI, GROK],
    )


def test_a_service_that_is_not_ready_says_why() -> None:
    """Venice may do nothing: it is named once, with the reason."""

    run_settings(
        """
        const host = panel();
        assert.equal(groupOf(host, 'Venice'), null,
          'a service that may do nothing has no group of tasks');
        const lines = linesOf(host);
        assert.equal(lines.length, 1, 'it is named once');
        assert.equal(lines[0], 'Venice — not ready: Its key was refused.');
        """,
        connectors=[OPENAI, VENICE],
    )


def test_a_studio_with_no_capability_map_has_no_row() -> None:
    """A studio that knows nothing of its services says nothing."""

    run_settings(
        """
        assert.equal(settings.serviceMapOf(), null, 'there is no map');
        assert.equal(settings.serviceMapRow(() => {}), null, 'the row is not drawn');
        """,
        connectors=[OPENAI],
        with_map=False,
    )
