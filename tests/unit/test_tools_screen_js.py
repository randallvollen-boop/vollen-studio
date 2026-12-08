"""The Tools screen: the recent tools, the run-place of each tool, the
icons and the hint of Recipes.

The screen is read in node with a small fake page: the bootstrap and the
list of jobs are the ones under test, and nothing else is standing by.
"""

from __future__ import annotations

import datetime
import json
import re
import subprocess
import textwrap
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const WEB = process.argv[1];
const BOOT = JSON.parse(process.argv[2]);
const JOBS = JSON.parse(process.argv[3]);
const PREFS = JSON.parse(process.argv[4]);

function node(tag) {
  const item = {tagName: String(tag).toUpperCase(), childNodes: [], parentNode: null,
    attributes: {}, className: '', listeners: {}, ownText: '', hidden: false, title: ''};
  item.appendChild = (child) => { child.parentNode = item; item.childNodes.push(child); return child; };
  item.removeChild = (child) => {
    const i = item.childNodes.indexOf(child); if (i >= 0) item.childNodes.splice(i, 1);
    child.parentNode = null; return child;
  };
  item.setAttribute = (k, v) => { item.attributes[k] = String(v); };
  item.getAttribute = (k) => (k in item.attributes ? item.attributes[k] : null);
  item.addEventListener = (n, fn) => { (item.listeners[n] = item.listeners[n] || []).push(fn); };
  item.classList = {
    add: (n) => { if (!item.className.split(/\s+/).includes(n)) item.className += ' ' + n; },
    remove: (n) => { item.className = item.className.split(/\s+/).filter((x) => x !== n).join(' '); },
    contains: (n) => item.className.split(/\s+/).includes(n)
  };
  Object.defineProperty(item, 'textContent', {
    get() { return item.ownText + item.childNodes.map((c) => c.textContent).join(''); }
  });
  return item;
}
function all(root, test, out) {
  out = out || [];
  root.childNodes.forEach((c) => { if (test(c)) out.push(c); all(c, test, out); });
  return out;
}
const byClass = (root, name) => all(root, (c) => c.className.split(/\s+/).includes(name));
const byId = (root, id) => all(root, (c) => c.getAttribute('data-testid') === id)[0] || null;

const ui = {
  el: (tag, cls, text) => { const n = node(tag); n.className = cls || ''; n.ownText = text == null ? '' : String(text); return n; },
  icon: (name) => { const n = node('svg'); n.setAttribute('data-icon', name); return n; },
  iconButton: () => node('button'), guideButton: () => node('button'),
  statusBadge: (word) => { const n = node('span'); n.className = 'status-badge'; n.ownText = word; return n; },
  clear: (n) => { n.childNodes = []; }, skeletons: () => node('div'),
  errorPanel: () => node('div'), toast: () => {}
};
const requested = [];
const window = {StudioMac: {
  ui, screens: {},
  api: {get(path) {
    if (path === '/api/bootstrap') return Promise.resolve(BOOT);
    if (path === '/api/preferences') return Promise.resolve(PREFS);
    requested.push(path);
    return Promise.resolve({items: JOBS});
  }},
  router: {go() {}, reportError() {}, TOOL_ICON: {}},
  wording: {this: () => 'this Mac'}
}};
window.window = window;
const ctx = vm.createContext({window, console, Date, Promise});
vm.runInContext(fs.readFileSync(WEB + '/state.js', 'utf8'), ctx);
vm.runInContext(fs.readFileSync(WEB + '/tools.js', 'utf8'), ctx);
const S = window.StudioMac;
const flush = () => new Promise((r) => setImmediate(r));
async function mount() {
  const root = node('div');
  S.screens['#tools'].mount(root);
  await flush(); await flush(); await flush();
  return root;
}
"""


def run(body: str, bootstrap: dict | None = None, jobs: list | None = None,
        prefs: dict | None = None) -> None:
    script = (
        textwrap.dedent(HARNESS)
        + "\n(async () => {\n" + textwrap.dedent(body) + "\n})()"
        ".then(() => console.log('DONE')).catch((e) => { console.error(e); process.exit(1); });\n"
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB), json.dumps(bootstrap or BOOTSTRAP),
         json.dumps(jobs or []), json.dumps(prefs if prefs is not None else {})],
        check=True, text=True, capture_output=True, timeout=20,
    )
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def tool(tool_id: str, capability: str, **more) -> dict:
    return {"id": tool_id, "label": tool_id.title(), "hint": "h", "route": "#" + tool_id,
            "capability": capability, "available": True, "reason": None,
            "connector_ids": [], **more}


def cap(cap_id: str, free: bool = False) -> dict:
    return {"id": cap_id, "free": free}


MAC = {"id": "local_comfy", "kind": "local", "privacy_class": "local_only", "enabled": True,
       "cost_hint": "No API charge", "capabilities": [cap("edit"), cap("cutout")]}
BROWSER = {"id": "browser_upscale", "kind": "browser", "privacy_class": "local_only",
           "enabled": True, "cost_hint": "No API charge", "capabilities": [cap("browser_upscale", True)]}
KEY = {"id": "describer", "kind": "api", "privacy_class": "offbox_description", "enabled": True,
       "cost_hint": "usage may be billed", "capabilities": [cap("describe")]}
PAID = {"id": "videoer", "kind": "api", "privacy_class": "offbox_media", "enabled": True,
        "cost_hint": "$0.04 per picture", "capabilities": [cap("t2v"), cap("replace")]}

BOOTSTRAP = {
    "tools": [
        tool("photo-edits", "edit", connector_ids=["local_comfy"]),
        tool("cutout", "cutout", connector_ids=["local_comfy"]),
        tool("describe", "describe", connector_ids=["describer"]),
        tool("upscale", "browser_upscale", connector_ids=["browser_upscale"]),
        tool("crop", "browser_crop"),
        tool("animate", "t2v", connector_ids=["videoer"]),
        tool("edit-video", "replace"),
        tool("frame", "browser_frame"),
    ],
    "connectors": [MAC, BROWSER, KEY, PAID],
}


def job(job_id: str, tool_id: str, hours: float, private: bool = False, **more) -> dict:
    """A finished job, ``hours`` ago. The stamps are relative to now, so
    the test does not depend on the day it runs."""
    stamp = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(hours=float(hours))).isoformat()
    return {"job_id": job_id, "tool_id": tool_id, "capability": more.pop("capability", ""),
            "state": "completed", "private": private, "completed_at": stamp, "created_at": stamp,
            "artifacts": [{"artifact_id": "a" + job_id, "media_type": "image",
                           "thumbnail_url": f"/api/jobs/{job_id}/artifacts/a{job_id}/thumbnail"}],
            **more}


def test_recent_row_has_the_three_newest_tools_with_their_pictures() -> None:
    jobs = [
        job("j1", "cutout", 3), job("j2", "photo-edits", 1), job("j3", "photo-edits", 2),
        job("j4", "upscale", 5), job("j5", "crop", 9), job("j6", "quick", 0),
    ]
    run(
        """
        const root = await mount();
        const cards = byClass(root, 'recent-card');
        assert.deepEqual(cards.map((c) => c.getAttribute('data-testid')),
          ['tools-recent-photo-edits', 'tools-recent-cutout', 'tools-recent-upscale']);
        const first = byClass(cards[0], 'recent-image')[0];
        assert.equal(first.src, '/api/jobs/j2/artifacts/aj2/thumbnail');
        assert.ok(byClass(cards[0], 'recent-time')[0].textContent.endsWith('ago'));
        assert.equal(byClass(root, 'tools-recent-title')[0].textContent, 'Pick up where you left off');
        assert.ok(requested[0].startsWith('/api/jobs?'));
        """,
        jobs=jobs,
    )


def test_a_private_job_never_gives_a_picture() -> None:
    jobs = [job("p1", "photo-edits", 1, private=True), job("j2", "photo-edits", 4),
            job("j3", "cutout", 3)]
    run(
        """
        const root = await mount();
        const cards = byClass(root, 'recent-card');
        const photo = byId(root, 'tools-recent-photo-edits');
        assert.ok(photo, 'the tool is still there');
        assert.equal(byClass(photo, 'recent-image').length, 0, 'no picture of a private result');
        assert.equal(byClass(photo, 'recent-glyph').length, 1, 'the icon stands in');
        assert.ok(!JSON.stringify(cards.map((c) => c.textContent)).includes('p1'));
        const srcs = all(root, (n) => n.tagName === 'IMG').map((n) => n.src);
        assert.deepEqual(srcs, ['/api/jobs/j3/artifacts/aj3/thumbnail'],
          'the older public photo edit is not shown in its place');
        """,
        jobs=jobs,
    )


def test_the_flag_is_read_in_any_case() -> None:
    jobs = [job("p1", "cutout", 1, privacy="PRIVATE")]
    run(
        """
        const root = await mount();
        assert.equal(all(root, (n) => n.tagName === 'IMG').length, 0);
        """,
        jobs=jobs,
    )


def test_a_new_user_sees_one_quiet_line() -> None:
    run(
        """
        const root = await mount();
        assert.equal(byClass(root, 'recent-card').length, 0);
        const line = byClass(root, 'tools-recent-empty');
        assert.equal(line.length, 1);
        assert.equal(line[0].textContent, 'Your recent tools will show here.');
        """
    )


def test_edit_modes_of_animate_open_edit_video() -> None:
    jobs = [job("e1", "animate", 1, capability="replace")]
    run(
        """
        const root = await mount();
        assert.ok(byId(root, 'tools-recent-edit-video'));
        assert.equal(byId(root, 'tools-recent-animate'), null);
        """,
        jobs=jobs,
    )


def test_every_run_place_label_comes_from_the_connector_specs() -> None:
    run(
        """
        const root = await mount();
        const word = (id) => {
          const pill = byId(root, 'tools-place-' + id);
          return pill ? pill.textContent : null;
        };
        assert.equal(word('photo-edits'), 'On this Mac');
        assert.equal(word('upscale'), 'On this Mac');
        assert.equal(word('crop'), 'On this Mac');
        assert.equal(word('describe'), 'Uses your key');
        assert.equal(word('animate'), 'Costs money');
        assert.equal(word('edit-video'), 'Costs money', 'a paid service knows the work');
        """
    )


def test_the_pill_says_where_the_tool_runs_by_default() -> None:
    """The pill is the default, not the most careful of all the services:
    a tool that runs here by default says so, and names the rest below."""
    boot = json.loads(json.dumps(BOOTSTRAP))
    boot["tools"][0]["connector_ids"] = ["local_comfy", "describer"]
    boot["connectors"][2]["capabilities"].append(cap("edit"))
    run(
        """
        const root = await mount();
        assert.equal(byId(root, 'tools-place-photo-edits').textContent, 'On this Mac');
        const also = byId(root, 'tools-place-also-photo-edits');
        assert.ok(also, 'the line under the pill is there');
        assert.equal(also.textContent, 'Can use your key');
        assert.equal(also.title, 'Runs on this Mac unless you pick another service.');
        """,
        bootstrap=boot,
    )


def test_a_tool_nothing_knows_has_no_pill_and_keeps_its_reason() -> None:
    boot = json.loads(json.dumps(BOOTSTRAP))
    boot["connectors"] = []
    boot["tools"][2].update(available=False, reason="Needs a key", connector_ids=[])
    run(
        """
        const root = await mount();
        const row = byId(root, 'tools-tile-describe');
        assert.equal(row.getAttribute('data-available'), 'false');
        assert.ok(row.textContent.includes('Needs a key'));
        assert.equal(byId(root, 'tools-place-describe'), null);
        """,
        bootstrap=boot,
    )


def test_recipes_has_its_hint_and_every_tool_its_own_icon() -> None:
    tools = (WEB / "tools.js").read_text(encoding="utf-8")
    assert "hint: 'Plan several shots and make them in order'" in tools
    app = (WEB / "app.js").read_text(encoding="utf-8")
    block = app.split("const TOOL_ICON = {", 1)[1].split("};", 1)[0]
    icons = dict(re.findall(r"'?([a-z-]+)'?: '([a-z-]+)'", block))
    groups = tools.split("const GROUPS = [", 1)[1].split("];", 1)[0]
    listed = re.findall(r"'([a-z-]+)'", " ".join(re.findall(r"tools: \[([^\]]*)\]", groups)))
    assert "recipes" in listed and len(listed) == 14
    used = [icons[tool_id] for tool_id in listed]
    assert len(set(used)) == len(used), used
    dock = re.findall(r"icon: '([a-z-]+)'", app.split("const DOCK = [", 1)[1].split("];", 1)[0])
    assert not set(used) & set(dock), set(used) & set(dock)
    registry = (WEB / "icons.js").read_text(encoding="utf-8")
    for name in used:
        assert re.search(r"^    '?" + name + r"'?: \{", registry, re.M), name


def test_the_recipes_row_carries_the_hint_on_the_screen() -> None:
    boot = {"tools": [], "connectors": [MAC]}
    run(
        """
        const root = await mount();
        const row = byId(root, 'tools-tile-recipes');
        assert.ok(row.textContent.includes('Plan several shots and make them in order'));
        """,
        bootstrap=boot,
    )


NET = {"id": "box", "kind": "local", "privacy_class": "private_network", "enabled": True,
       "cost_hint": "No API charge", "capabilities": [cap("edit")]}
TAIL = {**NET, "id": "tailbox", "privacy_class": "tailnet"}


def test_a_service_on_your_own_network_says_on_your_network() -> None:
    for spec in (NET, TAIL):
        boot = json.loads(json.dumps(BOOTSTRAP))
        boot["connectors"] = [spec]
        boot["tools"][0]["connector_ids"] = [spec["id"]]
        run(
            """
            const root = await mount();
            const pill = byId(root, 'tools-place-photo-edits');
            assert.equal(pill.textContent, 'On your network');
            assert.ok(pill.className.includes('run-place--net'));
            const legend = byClass(root, 'tools-legend')[0].textContent;
            assert.ok(legend.includes('On your network runs on another machine of yours; nothing goes to a company.'));
            """,
            bootstrap=boot,
        )


def test_the_first_service_published_is_the_default_and_the_rest_are_named_below() -> None:
    """The first service this Mac publishes for the tool is where it runs
    by default. The line under the pill names the more careful ones."""
    def place(first: dict, extra: dict) -> dict:
        boot = json.loads(json.dumps(BOOTSTRAP))
        boot["connectors"] = [first, extra]
        boot["tools"][0]["connector_ids"] = [first["id"], extra["id"]]
        return boot

    key = {**KEY, "capabilities": [cap("edit")]}
    paid = {**PAID, "capabilities": [cap("edit")]}
    local = {**MAC, "capabilities": [cap("edit")]}
    # (first published, the other one, the pill, the line under it)
    expect = [
        (NET, local, "On your network", None),
        (local, NET, "On this Mac", "Can use your network"),
        (NET, key, "On your network", "Can use your key"),
        (key, NET, "Uses your key", None),
        (NET, paid, "On your network", "Can use paid services"),
        (paid, NET, "Costs money", None),
    ]
    for first, extra, word, also in expect:
        boot = place(first, extra)
        run(
            "const root = await mount();\n"
            f"assert.equal(byId(root, 'tools-place-photo-edits').textContent, {json.dumps(word)});\n"
            f"assert.equal(byId(root, 'tools-place-also-photo-edits') ? byId(root, 'tools-place-also-photo-edits').textContent : null, {json.dumps(also)});",
            bootstrap=boot,
        )


XAI = {"id": "xai_grok", "kind": "api", "privacy_class": "offbox_media", "enabled": True,
       "cost_hint": "$0.04 per picture", "capabilities": [cap("edit")]}
BOX = {"id": "box_comfy", "kind": "local", "privacy_class": "private_network", "enabled": True,
       "cost_hint": "No API charge", "capabilities": [cap("edit")]}


def test_photo_edits_runs_here_by_default_even_when_a_paid_service_is_on() -> None:
    """The case of the live Mac: a paid service is turned on, and the tool
    still runs here by default. The pill says so; the line below names the
    paid service."""
    boot = json.loads(json.dumps(BOOTSTRAP))
    boot["connectors"] = [MAC, XAI]
    boot["tools"][0]["connector_ids"] = ["local_comfy", "xai_grok"]
    run(
        """
        const root = await mount();
        assert.equal(byId(root, 'tools-place-photo-edits').textContent, 'On this Mac');
        const also = byId(root, 'tools-place-also-photo-edits');
        assert.ok(also, 'the line under the pill is there');
        assert.equal(also.textContent, 'Can use paid services');
        assert.equal(also.title, 'Runs on this Mac unless you pick another service.');
        """,
        bootstrap=boot,
    )


def test_a_tool_whose_only_service_costs_money_says_so_and_names_nothing_else() -> None:
    boot = json.loads(json.dumps(BOOTSTRAP))
    boot["connectors"] = [XAI]
    boot["tools"][0]["connector_ids"] = ["xai_grok"]
    run(
        """
        const root = await mount();
        assert.equal(byId(root, 'tools-place-photo-edits').textContent, 'Costs money');
        assert.equal(byId(root, 'tools-place-also-photo-edits'), null, 'there is nothing else to name');
        """,
        bootstrap=boot,
    )


def test_a_tool_that_may_use_the_box_says_here_and_names_the_network() -> None:
    boot = json.loads(json.dumps(BOOTSTRAP))
    boot["connectors"] = [MAC, BOX]
    boot["tools"][0]["connector_ids"] = ["local_comfy", "box_comfy"]
    run(
        """
        const root = await mount();
        assert.equal(byId(root, 'tools-place-photo-edits').textContent, 'On this Mac');
        const also = byId(root, 'tools-place-also-photo-edits');
        assert.ok(also, 'the line under the pill is there');
        assert.equal(also.textContent, 'Can use your network');
        assert.equal(also.title, 'Runs on this Mac unless you pick another service.');
        """,
        bootstrap=boot,
    )


def test_the_service_saved_in_settings_is_the_one_the_tool_runs_on() -> None:
    """The same rule the screens use when they open: the service the
    operator saved for that screen, and otherwise the first one published."""
    boot = json.loads(json.dumps(BOOTSTRAP))
    boot["connectors"] = [MAC, XAI]
    boot["tools"][0]["connector_ids"] = ["local_comfy", "xai_grok"]
    run(
        """
        const root = await mount();
        assert.equal(byId(root, 'tools-place-photo-edits').textContent, 'On this Mac');
        """,
        bootstrap=boot,
    )
    run(
        """
        const root = await mount();
        assert.equal(byId(root, 'tools-place-photo-edits').textContent, 'Costs money');
        assert.equal(byId(root, 'tools-place-also-photo-edits'), null, 'nothing is more careful than a paid service');
        """,
        bootstrap=boot,
        prefs={"run_on_by_screen": {"photo_edits": "xai_grok"}},
    )
