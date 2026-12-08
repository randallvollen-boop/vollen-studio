"""The one Video page (#animate and #edit-video): tabs, Create modes,
settings grid, Motion control and History, driven in the DOM-free node
harness of test_now_screens_regressions."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess

import pytest


_HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "_now_screens_harness", _HERE / "test_now_screens_regressions.py")
_harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_harness)

WEB = _harness.WEB
VIDEO_HARNESS = _harness.VIDEO_HARNESS


# What every test starts from: a second ComfyUI with H3 that does
# the four Create modes and two Edit video kinds, a recording router,
# and a picture picker the test answers.
PRELUDE = r"""
/* The harness's find() knows only [data-testid] and a bare tag. The Video
   page also asks for classes and [role="tab"]; this one reads them. */
function findAny(root, selector) {
  const m = selector.match(/^([a-z0-9-]*)((?:\.[A-Za-z0-9_-]+)*)(?:\[([a-z-]+)(?:=["']?([^"'\]]*)["']?)?\])?$/i);
  if (!m) throw new Error('selector the harness cannot read: ' + selector);
  const tag = m[1].toUpperCase();
  const classes = m[2].split('.').filter(Boolean);
  const found = [];
  const walk = (node) => node.childNodes.forEach((child) => {
    const has = (name) => child.className.split(/\s+/).includes(name);
    const attr = m[3] ? child.getAttribute(m[3]) : null;
    if ((!tag || child.tagName === tag) && classes.every(has) &&
        (!m[3] || (attr !== null && (m[4] === undefined || attr === m[4])))) found.push(child);
    walk(child);
  });
  walk(root);
  return found;
}
context.Image = class {};
const routes = [];
window.StudioMac.router.go = (route) => routes.push(route);
const spec = (id, inputs) => ({id, engines: [{id: 'h3', label: 'H3', proven: true}],
  models: [{id: 'h3m', engine_id: 'h3', durations_s: [5, 8, 10],
    resolutions: ['832x480', '1344x768']}],
  inputs, min_refs: 0, prompt_required: false});
const pic = (role, many) => ({role, media_kind: 'picture', max_count: many || 1, required: true});
const BOX = {id: 'box_comfy', label: 'Studio box', kind: 'local', state: 'active', enabled: true,
  configured: true, privacy_class: 'onbox', capabilities: [
    spec('t2v', []),
    spec('i2v', [pic('start_frame')]),
    spec('first_last', [pic('start_frame'), pic('end_frame')]),
    spec('refs', [pic('reference_images', 7)]),
    spec('replace', []), spec('restyle', []), spec('video_edit', [])
  ]};
let historyItems = [];
const recipes = {};
const jobs = {};
function install() {
  api.get = async (path) => {
    if (path === '/api/bootstrap') return {tools: [], connectors: [BOX]};
    if (path === '/api/preferences') return {};
    if (path === '/api/spend') return {provider_job_cap_ticks: {}};
    if (path.indexOf('/api/jobs?') === 0) { calls.get.push({path}); return {items: historyItems}; }
    const recipe = path.match(/^\/api\/jobs\/([^/]+)\/recipe$/);
    if (recipe) return {recipe: recipes[recipe[1]]};
    const job = path.match(/^\/api\/jobs\/([^/]+)$/);
    if (job && jobs[job[1]]) return jobs[job[1]];
    return {items: []};
  };
}
function pictureJob(id) {
  return {job_id: id, media_type: 'image', private: false, created_at: '2026-12-07T10:00:00Z',
    artifacts: [{artifact_id: id + '-a', media_type: 'image', mime_type: 'image/png',
      url: '/p/' + id + '.png', width: 832, height: 480}]};
}
function pickNext(id) { window.StudioMac.ui.pickJob = async () => pictureJob(id); }
async function click(screen, testid) {
  const node = screen.root.querySelector('[data-testid="' + testid + '"]');
  assert.ok(node, 'missing ' + testid);
  node.click();
  await flush();
}
const testids = (screen) => {
  const seen = [];
  const walk = (n) => n.childNodes.forEach((c) => { const t = c.getAttribute('data-testid'); if (t) seen.push(t); walk(c); });
  walk(screen.root);
  return seen;
};
/* An empty box is one tap target: the tap opens the sheet that says where
   the picture comes from, and the rows of that sheet live in the sheet,
   not in the screen. So: tap the box, then take the row from the sheet. */
async function chooseSource(screen, role, source) {
  const tap = screen.root.querySelector('[data-testid="animate-slot-' + role + '-open"]');
  assert.ok(tap, 'the box of ' + role + ' is not a tap target');
  tap.click();
  await flush();
  const sheet = document.getElementById('overlay-root');
  const row = sheet.querySelector('[data-testid="animate-slot-' + role + '-' + source + '"]');
  assert.ok(row, 'the sheet of ' + role + ' has no ' + source + ' row');
  row.click();
  await flush();
}
async function open() {
  install();
  const screen = mountScreen();
  await flush(); await flush();
  return screen;
}
"""


def run(route: str, assertions: str) -> None:
    harness = VIDEO_HARNESS.replace(
        "function find(root, selector) {",
        "function find(root, selector) {\n  if (!/^\\[data-testid=[^\\]]*\\]$/.test(selector) && /[.\\[]/.test(selector)) return findAny(root, selector);", 1)
    assert "findAny" in harness
    script = (harness + PRELUDE + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "animate.js"), route],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


@pytest.mark.parametrize("route, selected, other, other_tab, goes", [
    ("#animate", "create", "edit", "video-tab-edit", "#edit-video"),
    ("#edit-video", "edit", "create", "video-tab-create", "#animate"),
])
def test_both_routes_render_three_tabs_and_the_other_tab_navigates(
        route: str, selected: str, other: str, other_tab: str, goes: str) -> None:
    run(route, f"""
        const screen = await open();
        const tabs = ['create', 'edit', 'motion'];
        tabs.forEach((id) => {{
          const tab = screen.root.querySelector('[data-testid="video-tab-' + id + '"]');
          assert.ok(tab, 'tab ' + id);
          assert.equal(tab.getAttribute('role'), 'tab');
          assert.equal(tab.getAttribute('aria-selected'), id === '{selected}' ? 'true' : 'false', id);
        }});
        assert.equal(screen.root.querySelectorAll('[role="tab"]')
          .filter((n) => (n.getAttribute('data-testid') || '').indexOf('video-tab-') === 0).length, 3);
        assert.deepEqual(routes, []);
        await click(screen, '{other_tab}');
        assert.deepEqual(routes, ['{goes}']);
        const here = screen.root.querySelector('[data-testid="video-tab-{selected}"]');
        assert.equal(here.getAttribute('aria-selected'), 'true');
    """)


@pytest.mark.parametrize("route", ["#animate", "#edit-video"])
def test_motion_control_says_coming_soon_hides_the_form_and_submits_nothing(route: str) -> None:
    run(route, """
        const screen = await open();
        const soon = screen.root.querySelector('[data-testid="video-motion-soon"]');
        assert.equal(soon.hidden, true, 'hidden until the tab is tapped');
        const body = screen.root.querySelector('.animate-body');
        assert.equal(body.hidden, false);
        await click(screen, 'video-tab-motion');
        assert.equal(soon.hidden, false);
        assert.ok(soon.textContent.includes('Coming soon'), soon.textContent);
        assert.equal(body.hidden, true, 'the form body is hidden');
        const motion = screen.root.querySelector('[data-testid="video-tab-motion"]');
        assert.equal(motion.getAttribute('aria-selected'), 'true');
        assert.deepEqual(routes, [], 'Motion control does not navigate');
        await flush();
        assert.equal(calls.post.length, 0, 'no job is submitted while it is shown');
        // The tab of the page brings the form back.
        const home = ROUTE === '#animate' ? 'video-tab-create' : 'video-tab-edit';
        await click(screen, home);
        assert.equal(soon.hidden, true);
        assert.equal(body.hidden, false);
        assert.equal(calls.post.length, 0);
    """)


def test_create_mode_follows_the_boxes() -> None:
    run("#animate", """
        const screen = await open();
        const mode = () => screen.controller.readState().mode;
        const drop = (role) => screen.root.querySelector('[data-testid="animate-slot-' + role + '"]');
        assert.ok(drop('start_frame') && drop('end_frame') && drop('reference_images'),
          'three boxes: ' + testids(screen).join(','));
        assert.equal(mode(), 't2v', 'no picks is words only');

        pickNext('start'); await chooseSource(screen, 'start_frame', 'gallery');
        assert.equal(mode(), 'i2v', 'a start frame');

        pickNext('end'); await chooseSource(screen, 'end_frame', 'gallery');
        assert.equal(mode(), 'first_last', 'start and end');

        pickNext('ref'); await chooseSource(screen, 'reference_images', 'gallery');
        assert.equal(mode(), 'refs', 'a reference picture');
        assert.ok(drop('start_frame').querySelector('[data-testid="animate-pick-start_frame-0"]') &&
          drop('end_frame').querySelector('[data-testid="animate-pick-end_frame-0"]'), 'the frames are kept');
        assert.ok(screen.root.textContent.includes('are not used while reference pictures are added'));

        await click(screen, 'animate-remove-reference_images-0');
        assert.equal(mode(), 'first_last', 'removing the reference goes back');
        assert.equal(screen.controller.readState().mode, 'first_last');
        assert.equal(calls.post.length, 0);
    """)


def test_settings_grid_shows_model_length_resolution_and_length_sets_duration() -> None:
    run("#animate", """
        const screen = await open();
        const grid = screen.root.querySelector('[data-testid="video-settings"]');
        assert.ok(grid, 'the settings grid');
        const titles = grid.querySelectorAll('.video-setting-title').map((n) => n.textContent);
        ['Model', 'Length', 'Resolution'].forEach((name) =>
          assert.ok(titles.includes(name), name + ' in ' + titles.join(',')));
        ['video-setting-model', 'video-setting-length', 'video-setting-resolution'].forEach((id) =>
          assert.ok(grid.querySelector('[data-testid="' + id + '"]'), id));
        const lengths = screen.root.querySelector('[data-testid="video-setting-length-select"]');
        assert.deepEqual(lengths.childNodes.map((o) => o.value), ['5', '8', '10']);
        const before = screen.controller.readState().controls.duration.value;
        assert.notEqual(String(before), '10');
        lengths.value = '10';
        lengths.dispatchEvent({type: 'change', target: lengths});
        await flush();
        assert.equal(String(screen.controller.readState().controls.duration.value), '10');
        const again = screen.root.querySelector('[data-testid="video-setting-length-select"]');
        assert.ok(again.childNodes.some((o) => o.value === '10' && o.selected === true),
          'the select shows the new length after the repaint');
    """)


HISTORY_SETUP = r"""
        historyItems = [
          {job_id: 'clip1', media_type: 'video', private: false, created_at: '2026-12-07T10:00:00Z',
           artifacts: [{artifact_id: 'clip1-a', media_type: 'video', mime_type: 'video/mp4', url: '/v/clip1.mp4'}]},
          pictureJob('pic1'),
          {job_id: 'secret', media_type: 'video', private: true, created_at: '2026-12-07T09:00:00Z',
           artifacts: [{artifact_id: 'secret-a', media_type: 'video', mime_type: 'video/mp4', url: '/v/secret.mp4'}]}
        ];
        recipes.clip1 = {capability: 't2v', tool_id: 'animate', prompt: 'boat'};
        recipes.pic1 = {capability: 't2i', tool_id: 'quick', prompt: 'a lake'};
        jobs.pic1 = pictureJob('pic1');
        const screen = await open();
        await flush();
        const cards = () => screen.root.querySelectorAll('[data-testid="video-history-card"]');
        const cardOf = (id) => cards().find((c) => c.getAttribute('data-job-id') === id);
        const prompt = () => screen.root.querySelector('[data-testid="animate-prompt"]');
"""


def test_history_lists_non_private_cards_with_type_badges() -> None:
    run("#animate", HISTORY_SETUP + """
        const asked = calls.get.map((c) => c.path).filter((p) => p.indexOf('/api/jobs?') === 0);
        assert.ok(asked.length >= 1 && asked[0].indexOf('view=pictures') > 0, asked.join('|'));
        await click(screen, 'video-workspace-history');
        assert.equal(cards().length, 2, 'the private job is left out');
        assert.ok(!cardOf('secret'));
        const badge = (id) => cardOf(id).querySelector('.video-history-badge').textContent;
        assert.equal(badge('clip1'), 'Video');
        assert.equal(badge('pic1'), 'Image');
        assert.equal(cardOf('clip1').querySelector('.video-history-prompt').textContent, 'boat');
        assert.ok(screen.root.querySelector('[data-testid="video-history-filter"]'));
        assert.ok(screen.root.querySelector('[data-testid="video-history-view"]'));
        assert.ok(screen.root.querySelector('[data-testid="video-history-refresh"]'));
        assert.equal(screen.root.textContent.includes('secret'), false);
    """)


def test_history_reuse_of_a_clip_refills_prompt_and_mode() -> None:
    run("#animate", HISTORY_SETUP + """
        await click(screen, 'video-workspace-history');
        // Leave the form in another mode with other words first.
        pickNext('start'); await chooseSource(screen, 'start_frame', 'gallery');
        assert.equal(screen.controller.readState().mode, 'i2v');
        prompt().value = 'something else'; prompt().dispatchEvent({type: 'input', target: prompt()});
        cardOf('clip1').querySelector('[data-testid="video-history-reuse"]').click();
        await flush(); await flush();
        assert.equal(prompt().value, 'boat', 'the words come back');
        assert.equal(screen.controller.readState().mode, 't2v', 'the mode comes back');
        assert.deepEqual(routes, [], 'it stays on #animate');
    """)


def test_history_reuse_of_a_picture_becomes_the_start_frame() -> None:
    run("#animate", HISTORY_SETUP + """
        await click(screen, 'video-workspace-history');
        assert.equal(screen.controller.readState().mode, 't2v');
        cardOf('pic1').querySelector('[data-testid="video-history-reuse"]').click();
        await flush(); await flush();
        const read = screen.controller.readState();
        assert.equal(read.mode, 'i2v');
        assert.ok(JSON.stringify(read.inputs).includes('pic1'), JSON.stringify(read.inputs));
        assert.ok(screen.root.querySelector('[data-testid="animate-pick-start_frame-0"]'),
          'the start frame box holds the picture');
        assert.deepEqual(routes, []);
    """)
