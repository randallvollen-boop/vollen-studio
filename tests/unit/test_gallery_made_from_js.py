"""The viewer's "Made from" line: the parent shown, Private kept private."""
import subprocess

from tests.unit.test_library_gallery_picker_js import HARNESS, WEB


def run_made_from(scenario):
    source = (WEB / "gallery.js").read_text()
    first = source.index("      const PARENT_TOOLS")
    code = source[first:source.index("      function armDelete", first)]
    script = HARNESS + r"""
const StudioMac = window.StudioMac;
const model = {stopped: false, showPrivate: false};
const artifactOf = j => (j && j.artifacts && j.artifacts[0]) || null;
const artifactUrl = (j, a, thumb) => '/artifacts/' + j.job_id + '/' + a.artifact_id + (thumb ? '/thumbnail' : '');
const opened = [];
const openViewer = j => opened.push(j.job_id);
const closed = [];
ui.closeDialog = d => closed.push(d);
const parentJob = extra => ({...job('parent'), tool_id: 'photo-edits', ...extra});
async function paint(parent) {
  responder = url => { if (parent === null) throw new Error('404'); return parent; };
  const box = ui.el('div', 'viewer-made-from'); box.hidden = true;
  const dialog = ui.el('dialog', 'viewer');
  paintMadeFrom({job_id: 'child', parent_job_id: 'parent'}, box, dialog);
  await tick();
  return {box, dialog};
}
""" + code + "\n(async () => {\n" + scenario + "\nconsole.log('DONE');\n})().catch(error => {console.error(error); process.exitCode = 1;});"
    result = subprocess.run(["node", "-e", script, str(WEB / "components.js")],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_parent_is_shown_with_a_thumbnail_and_its_tool():
    run_made_from(r"""
const {box} = await paint(parentJob());
assert.equal(box.hidden, false);
assert.ok(requests.includes('/api/jobs/parent'));
assert.ok(box.textContent.includes('Made from'));
assert.ok(box.textContent.includes('Photo edits'));
const link = box.querySelector('[data-testid="gallery-made-from"]');
assert.ok(link);
assert.equal(link.querySelector('img').src, '/artifacts/parent/one/thumbnail');
""")


def test_a_private_parent_has_no_thumbnail_and_does_not_open():
    run_made_from(r"""
for (const extra of [{private: true}, {privacy: 'PRIVATE'}, {privacy: 'Private'}]) {
  const {box} = await paint(parentJob(extra));
  assert.equal(box.hidden, false);
  assert.equal(box.textContent, 'Made froma Private picture');
  assert.equal(box.querySelector('img'), null);
  assert.equal(box.querySelector('button'), null);
  assert.equal(box.querySelector('[data-testid="gallery-made-from"]'), null);
  assert.ok(!box.textContent.includes('Photo edits'));
}
""")


def test_a_private_parent_opens_when_private_items_are_shown():
    run_made_from(r"""
model.showPrivate = true;
const {box, dialog} = await paint(parentJob({private: true}));
const link = box.querySelector('[data-testid="gallery-made-from"]');
assert.ok(link && link.querySelector('img'));
link.click();
assert.deepEqual(opened, ['parent']);
assert.deepEqual(closed, [dialog]);
""")


def test_a_missing_or_unreadable_parent_shows_nothing():
    run_made_from(r"""
let result = await paint(null);
assert.equal(result.box.hidden, true);
assert.equal(result.box.children.length, 0);
result = await paint({job_id: 'parent', artifacts: []});
assert.equal(result.box.hidden, true);
assert.equal(result.box.children.length, 0);
""")


def test_clicking_the_line_opens_the_parent_in_the_viewer():
    run_made_from(r"""
const {box, dialog} = await paint(parentJob());
box.querySelector('[data-testid="gallery-made-from"]').click();
assert.deepEqual(opened, ['parent']);
assert.deepEqual(closed, [dialog]);
""")


def test_the_line_uses_no_innerhtml_and_is_wired_into_the_viewer():
    source = (WEB / "gallery.js").read_text()
    first = source.index("      function paintMadeFrom")
    body = source[first:source.index("      function armDelete", first)]
    assert "innerHTML" not in body
    assert "if (job.parent_job_id) paintMadeFrom(job, madeFrom, dialog);" in source
