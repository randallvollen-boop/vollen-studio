"""The gallery pickers: Private jobs are hidden until "Show private" is ticked.

The tick is the Gallery's own, for this visit, so the two agree.
"""

from __future__ import annotations

from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_job_picker_asks_for_private_only_when_ticked() -> None:
    from tests.unit.test_library_gallery_picker_js import run_node

    run_node(r"""
const pending = ui.pickJob(); await tick();
assert.ok(!requests.at(-1).includes('show_private'));
const box = testid('picker-show-private');
box.checked = true; box.fire('change'); await tick();
assert.ok(requests.at(-1).includes('&show_private=1'));
await click('picker-load-more');
assert.ok(requests.at(-1).includes('&show_private=1'));
await click('sheet-close'); assert.equal(await pending, null);
""")


def test_picker_tick_is_the_gallery_tick() -> None:
    picker = (WEB / "components.js").read_text(encoding="utf-8")
    gallery = (WEB / "gallery.js").read_text(encoding="utf-8")
    key = "'studio-mac.gallery.show-private'"
    assert key in picker
    assert key in gallery


def test_create_more_pictures_uses_the_shared_picker() -> None:
    import subprocess

    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(process.argv[1], 'utf8');
const start = source.indexOf('async function chooseExtra()');
const end = source.indexOf('async function uploadExtra()', start);
const added = [];
let calls = 0;
const context = {ui: {pickAssets: async (kind, opts) => {
  calls += 1;
  assert.equal(kind, null);
  return [{asset_id: 'gallery:job:second', display_name: 'Today', content_url: '/second'}];
}}, addExtra: item => added.push(item), trimReferences() {}, paintKindSummaries() {},
  scheduleEstimate() {}, compose() {}, saveDraft() {}};
vm.createContext(context);
vm.runInContext(source.slice(start, end), context);
(async () => {
  await context.chooseExtra();
  assert.equal(calls, 1);
  assert.equal(added.length, 1);
  assert.equal(added[0].from, 'library');
  assert.equal(added[0].id, 'gallery:job:second');
  assert.equal(added[0].thumb, '/second');
  console.log('DONE');
})().catch(err => {console.error(err); process.exitCode = 1;});
"""
    answer = subprocess.run(["node", "-e", script, str(WEB / "create.js")],
                            capture_output=True, text=True, timeout=15)
    assert answer.returncode == 0, answer.stderr
    assert "DONE" in answer.stdout
