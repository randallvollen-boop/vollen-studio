"""The groups of apps: the Ads group in the app lists of Photo edits and of
the Video page.

The tests run in node with a small stand-in for the page: the elements an
app list is made of, and nothing else. No browser is used, and no call
leaves the Mac.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "studio_mac" / "web"
VENDOR = ROOT / "studio_mac" / "vendor"


def studio_apps() -> dict[str, list[dict]]:
    """The apps of the studio, as the server sends them: the Freefield ones
    and the ads, and the ads carry the group they are in."""
    freefield = json.loads(
        (VENDOR / "freefield_recipes.json").read_text(encoding="utf-8")
    )
    ads = json.loads((VENDOR / "ads_apps.json").read_text(encoding="utf-8"))
    return {kind: freefield[kind] + ads[kind] for kind in ("photo", "video")}


def shown_ids(apps: list[dict], prefix: str = "") -> list[str]:
    """The apps the picker shows: the ones with words to fill. The mark of
    the row is the name of the app, with the mark of the list in front."""
    return [
        prefix + app["id"]
        for app in apps
        if app.get("templates") and app["templates"][0].get("template")
    ]


# The stand-in for the page. It knows the elements an app list is made of:
# a box, a name, a mark and a tap.
PAGE = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function node(tag) {
  const item = {tag: tag, className: '', text: '', attrs: {}, children: [],
    style: {}, listeners: {},
    appendChild(child) { item.children.push(child); return child; },
    setAttribute(name, value) { item.attrs[name] = String(value); },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(item.attrs, name) ? item.attrs[name] : null;
    },
    addEventListener(name, fn) {
      (item.listeners[name] || (item.listeners[name] = [])).push(fn);
    },
    classList: {
      add(name) {
        if (!item.className.split(/\s+/).includes(name)) {
          item.className = (item.className ? item.className + ' ' : '') + name;
        }
      },
      contains(name) { return item.className.split(/\s+/).includes(name); }
    }
  };
  return item;
}
const ui = {
  el(tag, className, text) {
    const item = node(tag);
    if (className) item.className = className;
    if (text !== undefined && text !== null) item.text = String(text);
    return item;
  },
  button(className, label, onClick, options) {
    const opts = options || {};
    const item = node('button');
    item.className = className || '';
    if (opts.testid) item.setAttribute('data-testid', opts.testid);
    if (opts.title) item.setAttribute('title', opts.title);
    item.appendChild(ui.el('span', 'btn-label', label));
    if (onClick) item.addEventListener('click', onClick);
    return item;
  },
  clear(item) { item.children = []; }
};
const context = {window: {StudioMac: {ui: ui, state: {}, screens: {}}}};
for (const file of process.argv.slice(1)) {
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), context);
}
const S = context.window.StudioMac;
"""


def _node(files: list[str], assertions: str, **constants: object) -> None:
    """The node run of one test: the page, the constants, the assertions."""
    script = PAGE
    for name, value in constants.items():
        script += "const " + name + " = " + json.dumps(value) + ";\n"
    script += textwrap.dedent(assertions)
    subprocess.run(
        ["node", "-e", script, *[str(WEB / name) for name in files]],
        check=True,
        text=True,
        capture_output=True,
    )


def test_the_groups_keep_their_order_and_the_plain_apps_come_first() -> None:
    """The apps of a group are together, the groups keep the order they are
    first seen in, and the apps with no group of their own come first."""
    _node(
        ["apps.js"],
        """
        const apps = S.apps;
        const list = [
          {id: 'a', group: 'Ads'}, {id: 'b'},
          {id: 'c', group: 'Ads'}, {id: 'd', group: 'Buds'}
        ];
        const groups = apps.groupsOf(list);
        assert.equal(groups.length, 3);
        assert.equal(groups[0].name, '');
        assert.equal(JSON.stringify(groups[0].apps.map((app) => app.id)), '["b"]');
        assert.equal(groups[1].name, 'Ads');
        assert.equal(JSON.stringify(groups[1].apps.map((app) => app.id)), '["a","c"]');
        assert.equal(groups[2].name, 'Buds');
        assert.equal(JSON.stringify(groups[2].apps.map((app) => app.id)), '["d"]');
        assert.equal(JSON.stringify(apps.groupsOf([])), '[]');
        assert.equal(JSON.stringify(apps.groupsOf(null)), '[]');
        """,
    )


def test_the_photo_edits_list_shows_the_ads_under_their_name() -> None:
    """The apps of Photo edits: the plain ones as they were, and the ads
    under a small heading that names the group."""
    apps = studio_apps()
    plain = shown_ids([app for app in apps["photo"] if not app.get("group")], "app-")
    ads = shown_ids([app for app in apps["photo"] if app.get("group") == "Ads"], "app-")
    _node(
        ["styles.js", "apps.js", "photo-edits.js"],
        """
        const list = ui.el('ul', 'recipe-list');
        S.photoEditsAppList.draw(list, DATA.photo, '', () => {});
        const heads = list.children.filter((child) => child.className === 'field-label');
        assert.equal(heads.length, 1, 'the list has one heading');
        const head = heads[0];
        assert.equal(head.text, 'Ads');
        assert.equal(head.getAttribute('data-testid'), 'apps-group-ads');
        const at = list.children.indexOf(head);
        const above = list.children.slice(0, at).map((row) => row.children[0].getAttribute('data-testid'));
        const below = list.children.slice(at + 1).map((row) => row.children[0].getAttribute('data-testid'));
        assert.equal(JSON.stringify(above), JSON.stringify(PLAIN), 'the plain apps are not above the heading');
        assert.equal(JSON.stringify(below), JSON.stringify(ADS), 'the ads are not under the heading');
        """,
        DATA={"photo": apps["photo"]},
        PLAIN=plain,
        ADS=ads,
    )


def test_the_video_page_list_shows_the_ads_under_their_name() -> None:
    """The apps of the Video page: the plain ones as they were, and the ads
    under a small heading that names the group."""
    apps = studio_apps()
    plain = shown_ids([app for app in apps["video"] if not app.get("group")])
    ads = shown_ids([app for app in apps["video"] if app.get("group") == "Ads"])
    _node(
        ["styles.js", "apps.js", "animate.js"],
        """
        const row = ui.el('div', 'chips');
        S.animate.drawAppChips(row, DATA.video, '', '', () => {});
        const heads = row.children.filter((child) => child.className === 'field-label');
        assert.equal(heads.length, 1, 'the list has one heading');
        const head = heads[0];
        assert.equal(head.text, 'Ads');
        assert.equal(head.getAttribute('data-testid'), 'apps-group-ads');
        const at = row.children.indexOf(head);
        const above = row.children.slice(0, at).map((chip) => chip.getAttribute('data-option-id'));
        const below = row.children.slice(at + 1).map((chip) => chip.getAttribute('data-option-id'));
        assert.equal(JSON.stringify(above), JSON.stringify(PLAIN), 'the plain apps are not above the heading');
        assert.equal(JSON.stringify(below), JSON.stringify(ADS), 'the ads are not under the heading');
        """,
        DATA={"video": apps["video"]},
        PLAIN=plain,
        ADS=ads,
    )


def test_the_search_of_photo_edits_keeps_the_heading_of_the_ads() -> None:
    """The search holds across every app, and the heading of the group that
    is left stays."""
    apps = studio_apps()
    _node(
        ["styles.js", "apps.js", "photo-edits.js"],
        """
        const list = ui.el('ul', 'recipe-list');
        S.photoEditsAppList.draw(list, DATA.photo, 'static ad', () => {});
        const heads = list.children.filter((child) => child.className === 'field-label');
        assert.equal(heads.length, 1, 'the search kept more than one heading');
        const head = heads[0];
        assert.equal(head.getAttribute('data-testid'), 'apps-group-ads');
        const at = list.children.indexOf(head);
        const below = list.children.slice(at + 1).map((row) => row.children[0].getAttribute('data-testid'));
        assert.equal(JSON.stringify(below), '["app-ad-static-ad"]');
        assert.equal(at, 0, 'an app that is not there is still above the heading');
        """,
        DATA={"photo": apps["photo"]},
    )


def test_the_search_of_the_video_page_keeps_the_heading_of_the_ads() -> None:
    """The search holds across every app, and the heading of the group that
    is left stays."""
    apps = studio_apps()
    _node(
        ["styles.js", "apps.js", "animate.js"],
        """
        const row = ui.el('div', 'chips');
        S.animate.drawAppChips(row, DATA.video, 'singing ad', '', () => {});
        const heads = row.children.filter((child) => child.className === 'field-label');
        assert.equal(heads.length, 1, 'the search kept more than one heading');
        const head = heads[0];
        assert.equal(head.getAttribute('data-testid'), 'apps-group-ads');
        const at = row.children.indexOf(head);
        const below = row.children.slice(at + 1).map((chip) => chip.getAttribute('data-option-id'));
        assert.equal(JSON.stringify(below), '["ad-singing-ads"]');
        assert.equal(at, 0, 'an app that is not there is still above the heading');
        """,
        DATA={"video": apps["video"]},
    )
