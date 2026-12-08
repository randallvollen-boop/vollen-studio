"""Browser byte copies carry their chosen source into the import header."""

import subprocess

from tests.unit.test_library_gallery_picker_js import HARNESS, WEB


def run_copy(file, sections, scenario):
    source = (WEB / file).read_text()
    functions = []
    for start, end in sections:
        first = source.index(start)
        functions.append(source[first:source.index(end, first)])
    script = HARNESS + r"""
const StudioMac = window.StudioMac;
const state = window.StudioMac.state;
Node.prototype.close = function () { this.open = false; queueMicrotask(() => this.fire('close')); };
StudioMac.router = {reportError: error => { throw error; }};
const model = {cells: [{image: {}}, {image: null}], stopped: false};
const status = {}, save = {};
const paintStage = () => {}, paintOutput = () => {}, paintCells = () => {};
const outputSize = () => ({width: 10, height: 10});
const visibleCells = () => model.cells;
const metrics = () => ({totalW: 20, totalH: 20});
const paintCard = () => {};
class Image {
  constructor() { this.naturalWidth = this.naturalHeight = 10; }
  set src(url) { queueMicrotask(() => this.onload()); }
}
const originalCreate = document.createElement;
document.createElement = tag => tag === 'canvas' ? {getContext: () => ({drawImage() {}})} : originalCreate(tag);
ui.canvasToPng = async () => ({type: 'image/png'});
ui.toast = () => {};
const imports = [];
api.upload = async (url, blob, headers) => { imports.push({url, headers}); return {}; };
""" + "\n".join(functions) + "\n(async () => {\n" + scenario + "\nconsole.log('DONE');\n})().catch(error => {console.error(error); process.exitCode = 1;});"
    result = subprocess.run(["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js")],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_crop_import_keeps_gallery_and_library_parent_and_resets_for_upload():
    run_copy("crop.js", [
        ("async function choosePicture", "async function uploadPicture"),
        ("async function openPicture", "      paintSizes();"),
    ], r"""
stored.set('studio-mac.gallery.show-private', '1');
responder = url => url.startsWith('/api/assets') ? {items: [{asset_id: 'asset', content_url: '/library', source_job_id: 'library-parent'}]} : {items: [{...job('gallery-parent'), private: true}]};
let pending = choosePicture(); await tick(); tiles()[0].click(); await pending;
await saveResult();
assert.equal(imports[0].headers['X-Studio-Parent-Job'], 'gallery-parent');
pending = chooseLibraryPicture(); await tick(); await click('picker-source-library'); tiles()[0].click(); await pending;
await saveResult();
assert.equal(imports[1].headers['X-Studio-Parent-Job'], 'library-parent');
await openPicture('blob:upload'); await saveResult();
assert.equal(imports[2].headers['X-Studio-Parent-Job'], undefined);
assert.ok(imports.every(call => call.url === '/api/jobs/import'));
""")


def test_card_import_uses_private_cell_parent_and_only_visible_pictures():
    run_copy("card-builder.js", [
        ("async function pickForCell", "      /* ---- panning"),
        ("async function saveCard", "      /* ---- start"),
    ], r"""
stored.set('studio-mac.gallery.show-private', '1');
model.cells[0].parentJobId = 'public-parent';
responder = url => url.startsWith('/api/assets') ? {items: [{asset_id: 'asset', content_url: '/library', source_job_id: 'library-parent', private: true}]} : {items: [{...job('private-parent'), private: true}]};
let pending = pickForCell(1, 'gallery'); await tick(); tiles()[0].click(); await pending;
await saveCard();
assert.equal(imports[0].headers['X-Studio-Parent-Job'], 'private-parent');
pending = pickForCell(1, 'character'); await tick(); await click('picker-source-library'); tiles()[0].click(); await pending;
await saveCard();
assert.equal(imports[1].headers['X-Studio-Parent-Job'], 'library-parent');
await loadInto(1, 'blob:upload'); await saveCard();
assert.equal(imports[2].headers['X-Studio-Parent-Job'], 'public-parent');
model.cells[0].image = null;
await saveCard();
assert.equal(imports[3].headers['X-Studio-Parent-Job'], undefined);
""")
