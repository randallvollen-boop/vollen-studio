"""The Settings screen in the browser: the sizes a service names, the row
of a clip whose service is not published any more, and the ComfyUI of an
edition that has no picture service of this Mac.

The page is read in node with a fake studio: the helpers of the screen
are the ones under test, and nothing else is standing by. The helpers of
the browser itself come from the real file, so the sizes of a service are
read the way the screen reads them.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"
COMPONENTS = WEB / "components.js"
SETTINGS = WEB / "settings.js"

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

/* Every node of a tree, in the order they are in it. */
function walk(node, found) {
  (node.children || []).forEach((child) => {
    found.push(child);
    walk(child, found);
  });
  return found;
}
"""


def run_settings(
    assertions: str,
    *,
    payload: dict | None = None,
    allowed: tuple[str, ...] = (),
) -> None:
    """Read the screen with a fake studio, then run JavaScript assertions.

    ``allowed`` names the services of the edition of this Mac. An empty
    list is a Mac with no edition: it has every service.
    """

    script = (
        textwrap.dedent(
            """
            const assert = require('node:assert/strict');
            const fs = require('node:fs');
            const vm = require('node:vm');
            """
        )
        + DOM
        + textwrap.dedent(
            """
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
            /* One context for the whole page: the helpers of the browser
               and the screen are read in the order of the page. */
            const context = vm.createContext({
              window: {}, document: fakeDocument, console: console
            });
            context.window.document = fakeDocument;
            vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
            const StudioMac = context.window.StudioMac;
            const allowed = process.argv[3] ? JSON.parse(process.argv[3]) : [];
            const hasEdition = allowed.length > 0;
            StudioMac.state = {
              allowsService: (id) => !hasEdition || allowed.indexOf(String(id)) >= 0,
              allowsScreen: () => true,
              edition: () => (hasEdition ? {services: allowed} : null),
              setPreferences: () => {},
              reload: () => Promise.resolve({}),
              preferences: () => ({})
            };
            StudioMac.screens = {};
            vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);
            const settings = StudioMac.settings;
            const PAYLOAD = process.argv[4] ? JSON.parse(process.argv[4]) : {};
            """
        )
        + textwrap.dedent(assertions)
        + "\nconsole.log('DONE');\n"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(COMPONENTS),
            str(SETTINGS),
            json.dumps(list(allowed)),
            json.dumps(payload or {}),
        ],
        check=False,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


#: A Mac that has only the ChatGPT picture service.
CHATGPT_PAYLOAD = {
    "connectors": [
        {
            "id": "openai",
            "kind": "api",
            "label": "ChatGPT",
            "capabilities": [
                {
                    "id": "t2i",
                    "engines": [{"id": "openai_mini_low", "label": "GPT Image mini · Low"}],
                    "models": [
                        {
                            "id": "gpt-image-1-mini-low",
                            "engine_id": "openai_mini_low",
                            "resolutions": ["1024x1024", "1024x1536", "1536x1024"],
                        }
                    ],
                }
            ],
        }
    ]
}

#: A Mac that has a ComfyUI of its own, with the table of sizes.
COMFY_PAYLOAD = {
    "connectors": [
        {
            "id": "local_comfy",
            "kind": "local",
            "label": "This Mac",
            "capabilities": [
                {
                    "id": "t2i",
                    "engines": [
                        {
                            "id": "turbo",
                            "label": "Turbo",
                            "sizes": [
                                {
                                    "shape": "portrait",
                                    "tier": "standard",
                                    "width": 832,
                                    "height": 1216,
                                }
                            ],
                            "size_table": {
                                "shapes": [
                                    {"id": "square", "label": "Square"},
                                    {"id": "portrait", "label": "Portrait"},
                                ],
                                "tiers": [{"id": "standard", "label": "Standard"}],
                                "sizes": [
                                    {
                                        "shape": "portrait",
                                        "tier": "standard",
                                        "width": 832,
                                        "height": 1216,
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }
    ]
}


def test_a_service_that_names_its_sizes_shows_them() -> None:
    """ChatGPT names the three sizes it makes, and the Mac shows them."""

    run_settings(
        """
        const payload = PAYLOAD;
        const engine = payload.connectors[0].capabilities[0].engines[0];
        const sizes = settings.pictureSizesOf(payload, engine, 'openai');
        assert.deepEqual(Array.from(sizes, (size) => size.label),
          ['1024x1024', '1024x1536', '1536x1024']);
        assert.deepEqual(Array.from(sizes, (size) => size.width),
          [1024, 1024, 1536]);
        assert.deepEqual(Array.from(sizes, (size) => size.height),
          [1024, 1536, 1024]);
        assert.deepEqual(Array.from(sizes, (size) => size.shape),
          ['square', 'portrait', 'landscape']);
        """,
        payload=CHATGPT_PAYLOAD,
        allowed=("openai",),
    )


def test_the_sizes_of_a_service_are_one_chip_each() -> None:
    """The row of the sizes holds one chip for every size of the service."""

    run_settings(
        """
        const payload = PAYLOAD;
        const engine = payload.connectors[0].capabilities[0].engines[0];
        const sizes = settings.pictureSizesOf(payload, engine, 'openai');
        const picked = [];
        const row = settings.pictureSizeRow(sizes, {width: 1024, height: 1536},
          (size) => picked.push(size.label));
        const chips = walk(row, []).filter((node) => node.tagName === 'BUTTON');
        assert.deepEqual(Array.from(chips, (chip) => chip.textContent),
          ['1024x1024', '1024x1536', '1536x1024']);
        assert.deepEqual(Array.from(chips, (chip) => chip.getAttribute('data-testid')),
          ['settings-default-size-1024x1024',
           'settings-default-size-1024x1536',
           'settings-default-size-1536x1024']);
        assert.equal(chips[1].classList.contains('is-on'), true,
          'the size that was chosen is the one that is lit');
        assert.equal(chips[0].classList.contains('is-on'), false);
        assert.equal(row.textContent.indexOf('no sizes'), -1,
          'nothing says that the service has no sizes');
        chips[2].click();
        assert.deepEqual(picked, ['1536x1024']);
        const fresh = settings.pictureSizeRow(sizes, {width: 832, height: 1216},
          () => {});
        const freshChips = walk(fresh, []).filter((node) => node.tagName === 'BUTTON');
        assert.equal(freshChips[0].classList.contains('is-on'), true,
          'the size the picture will have is the one that is lit');
        """,
        payload=CHATGPT_PAYLOAD,
        allowed=("openai",),
    )


def test_the_summary_names_the_size_the_service_makes() -> None:
    """The row of the Settings screen says 1024x1536, not Portrait 832."""

    run_settings(
        """
        const payload = PAYLOAD;
        const engine = payload.connectors[0].capabilities[0].engines[0];
        assert.equal(settings.pictureSizeText(payload, {
          connector: 'openai', engine: 'openai_mini_low',
          width: 1024, height: 1536
        }, engine), '1024x1536');
        assert.equal(settings.pictureSizeText(payload, {
          connector: 'openai', engine: 'openai_mini_low'
        }, engine), '1024x1024',
          'a size that was never chosen is the first one of the service');
        """,
        payload=CHATGPT_PAYLOAD,
        allowed=("openai",),
    )


def test_a_comfyui_keeps_its_own_table_of_sizes() -> None:
    """The ComfyUI of this Mac keeps its own size table."""

    run_settings(
        """
        const payload = PAYLOAD;
        const engine = payload.connectors[0].capabilities[0].engines[0];
        assert.deepEqual(Array.from(settings.pictureSizesOf(payload, engine, 'local_comfy')),
          []);
        assert.equal(settings.pictureSizeText(payload, {
          connector: null, engine: 'turbo'
        }, engine), 'Portrait 832');
        """,
        payload=COMFY_PAYLOAD,
        allowed=("local_comfy",),
    )


def test_a_runtime_service_change_reloads_the_shared_bootstrap() -> None:
    """Quick Create sees a service switch without a browser refresh."""

    source = SETTINGS.read_text(encoding="utf-8")
    save_runtime = source[source.index("async function saveRuntime"):source.index("/* ---- the groups")]
    assert "await StudioMac.state.reload();" in save_runtime


def test_a_mac_with_a_picture_service_keeps_its_own_row() -> None:
    """Nothing changes for a Mac that has a ComfyUI of its own."""

    run_settings(
        """
        const row = settings.comfyRowOf(PAYLOAD);
        assert.equal(row.label, 'Picture service');
        assert.equal(row.testid, 'settings-row-comfy');
        """,
        payload={
            "comfy": {"label": "Picture service"},
            "services": [{"id": "local_comfy", "label": "This Mac", "state": "active"}],
        },
        allowed=("local_comfy",),
    )


def test_a_mac_without_an_edition_keeps_its_own_row() -> None:
    """A Mac with no edition has every service, and the picture service."""

    run_settings(
        """
        const row = settings.comfyRowOf(PAYLOAD);
        assert.equal(row.label, 'Picture service');
        assert.equal(row.testid, 'settings-row-comfy');
        """,
        payload={
            "comfy": {"label": "Picture service"},
            "services": [{"id": "local_comfy", "label": "This Mac", "state": "active"}],
        },
        allowed=(),
    )
