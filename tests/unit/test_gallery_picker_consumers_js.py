"""The picture tools use the shared picker, including Private pictures."""
import json
import subprocess

import pytest

from tests.unit.test_library_gallery_picker_js import HARNESS, WEB, run_node
from tests.unit.test_fix_spot_js import run_node as run_screen, PHOTO_EDITS


@pytest.mark.parametrize("file,start,end,invoke", [
    ("photo-edits.js", "async function pickSourceFromLibrary", "async function uploadSource", "pickSourceFromLibrary()"),
    ("crop.js", "async function chooseLibraryPicture", "async function uploadPicture", "chooseLibraryPicture()"),
    ("card-builder.js", "async function pickForCell", "function loadInto", "pickForCell(0, 'character')"),
    ("ref-card.js", "async function chooseFromLibrary", "async function uploadSource", "chooseFromLibrary()"),
    ("photo-edits.js", "async function chooseSource", "async function pickSourceFromLibrary", "chooseSource()"),
    ("crop.js", "async function choosePicture", "async function chooseLibraryPicture", "choosePicture()"),
    ("card-builder.js", "async function pickForCell", "function loadInto", "pickForCell(0, 'gallery')"),
    ("ref-card.js", "async function chooseFromGallery", "async function chooseFromLibrary", "chooseFromGallery()"),
])
def test_picture_consumer_offers_private_pictures(file, start, end, invoke):
    source = (WEB / file).read_text()
    first = source.index(start)
    function = source[first:source.index(end, first)]
    script = HARNESS + r"""
const model = {};
const state = window.StudioMac.state;
const StudioMac = {router: {reportError: error => { throw error; }}};
let copies = 0;
const global = {fetch: () => { copies++; throw Error('unexpected bytes'); }};
ui.importPicture = () => { copies++; throw Error('unexpected import'); };
const openPicture = () => { copies++; };
const loadInto = () => { copies++; };
const paint = () => {};
const paintRecipe = () => {};
""" + function + r"""
(async () => {
  stored.set('studio-mac.gallery.show-private', '1');
  responder = url => {
    if (url.startsWith('/api/assets')) return {items: library};
    return {items: url.includes('show_private=1') ? [job('private')] : [],
      next: url.includes('before=') ? null : 'older'};
  };
  const pending = INVOKE;
  await tick();
  if (testid('picker-source-gallery')) await click('picker-source-gallery');
  assert.ok(testid('picker-show-private'));
  assert.equal(testid('picker-show-private').checked, true);
  assert.equal(tiles().length, 1);
  if (testid('picker-load-more')) await click('picker-load-more');
  assert.ok(requests.some(url => url.startsWith('/api/jobs')));
  assert.ok(requests.filter(url => url.startsWith('/api/jobs')).every(url => url.includes('show_private=1')));
  assert.equal(stored.get('studio-mac.gallery.show-private'), '1');
  await click('sheet-close'); await pending;
  assert.equal(copies, 0);
  assert.equal(model.source, undefined);
  console.log('DONE');
})().catch(error => { console.error(error); process.exitCode = 1; });
""".replace("INVOKE", invoke)
    result = subprocess.run(["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js")],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize("empty", [False, True])
def test_structured_pose_picker_is_library_only_even_when_gallery_is_remembered(multi, empty):
    run_node(r"""
stored.set('studio-mac.picker.source', 'gallery');
stored.set('studio-mac.gallery.show-private', '1');
library = EMPTY ? [] : [{asset_id:'pose-one', kind:'pose', content_url:'/pose'}];
const pending = MULTI ? ui.pickAssets('pose', {libraryOnly: true}) : ui.pickAsset('pose', {libraryOnly: true}); await tick();
assert.equal(testid('picker-source-gallery'), null);
assert.equal(testid('picker-show-private'), null);
assert.equal(tiles().length, EMPTY ? 0 : 1);
assert.ok(requests.every(url => url.startsWith('/api/assets')));
assert.equal(stored.get('studio-mac.picker.source'), 'gallery');
if (!EMPTY) tiles()[0].click();
if (MULTI && !EMPTY) await click('picker-done');
else if (EMPTY) await click('sheet-close');
const picked = await pending;
if (!EMPTY) assert.equal(MULTI ? picked[0].asset_id : picked.asset_id, 'pose-one');
""".replace("MULTI", json.dumps(multi)).replace("EMPTY", json.dumps(empty)))


@pytest.mark.parametrize("multi", [False, True])
def test_ordinary_pose_picker_can_choose_gallery_with_an_empty_library(multi):
    run_node(r"""
library = [];
const pending = MULTI ? ui.pickAssets('pose') : ui.pickAsset('pose'); await tick();
assert.ok(testid('picker-source-gallery'));
assert.ok(tiles().length);
tiles()[0].click();
if (MULTI) await click('picker-done');
const picked = await pending;
assert.equal(MULTI ? picked[0].asset_id : picked.asset_id, 'gallery:newest:one');
""".replace("MULTI", json.dumps(multi)))


@pytest.mark.parametrize("mode", ["free", "apps"])
@pytest.mark.parametrize("artifact_id", ["first", "second"])
def test_photo_edit_gallery_pick_submits_original_artifact_without_copying(mode, artifact_id):
    run_screen(PHOTO_EDITS, r"""
        answers['/api/apps'] = {photo: [{id: 'sky', name: 'Sky', summary: '',
          inputs: [{id: 'picture', type: 'image', label: 'Picture'}],
          templates: [{template: 'Make the sky blue in <ref_image_0>'}]}], video: []};
        answers['/api/jobs/aabb'] = aJob('aabb', 'completed', [anImage('first'), anImage('second')]);
        const view = mount('#photo-edits');
        await settle();
        await controller().setMode('MODE');
        await settle();
        if ('MODE' === 'apps') await controller().setControl('app', 'sky');
        const chosen = {asset_id: 'gallery:aabb:ARTIFACT', content_url: '/original-ARTIFACT.png'};
        uiBase.pickAssets = async () => [chosen];
        let copies = 0;
        window.fetch = async () => { copies++; throw Error('unexpected fetch'); };
        uiBase.toPng = async () => { copies++; throw Error('unexpected conversion'); };
        uiBase.importPicture = async () => { copies++; throw Error('unexpected import'); };
        click(view.root.querySelector('[data-testid="recipe-library"]'));
        await settle();
        assert.equal(view.root.querySelector('img').src, chosen.content_url);
        if ('MODE' === 'free') await controller().setControl('words', 'Make the sky blue');
        await controller().make();
        assert.equal(apiCalls.post.length, 1);
        assert.equal(apiCalls.post[0].path, '/api/jobs');
        assert.deepEqual(apiCalls.post[0].body.references, [{job_id: 'aabb', artifact_id: 'ARTIFACT'}]);
        if ('MODE' === 'apps') assert.equal(apiCalls.post[0].body.app_id, 'sky');
        assert.equal(copies, 0);
        nothingBroke();
    """.replace("MODE", mode).replace("ARTIFACT", artifact_id))


@pytest.mark.parametrize("file,start,end,invoke", [
    ("ref-card.js", "async function choosePoseSheet", "async function refreshSheetInfo", "choosePoseSheet()"),
    ("card-builder.js", "async function pickForCell", "function loadInto", "pickForCell(0, 'pose')"),
])
def test_structured_card_pose_consumers_choose_from_library_only(file, start, end, invoke):
    source = (WEB / file).read_text()
    first = source.index(start)
    function = source[first:source.index(end, first)]
    script = HARNESS + r"""
const model = {};
const poseAssets = async () => library;
const StudioMac = {router: {reportError: error => { throw error; }}};
let loaded = null;
const loadInto = async (index, url) => { loaded = url; };
const paint = () => {};
""" + function + r"""
(async () => {
  stored.set('studio-mac.picker.source', 'gallery');
  library = [{asset_id:'pose-one', kind:'pose', content_url:'/pose'}];
  const pending = INVOKE;
  await tick();
  assert.equal(testid('picker-source-gallery'), null);
  assert.equal(tiles().length, 1);
  tiles()[0].click(); await pending;
  assert.ok(requests.every(url => url.startsWith('/api/assets')));
  assert.ok(loaded === '/pose' || model.sheet.asset_id === 'pose-one');
  console.log('DONE');
})().catch(error => { console.error(error); process.exitCode = 1; });
""".replace("INVOKE", invoke)
    result = subprocess.run(["node", "-e", script, str(WEB / "components.js")],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_photo_edit_library_conversion_and_cancel_keep_the_picture():
    run_screen(PHOTO_EDITS, r"""
        const view = mount('#photo-edits'); await settle();
        await controller().setMode('free'); await settle();
        const converted = [];
        uiBase.pickAssets = async () => [{asset_id: 'library-picture', content_url: '/library',
          source_job_id: 'parent'}];
        window.fetch = async (url, options) => {
          assert.equal(url, '/library'); assert.equal(options.credentials, 'same-origin');
          return {ok: true, blob: async () => 'original-bytes'};
        };
        uiBase.toPng = async (blob, limit) => { converted.push([blob, limit]); return 'png'; };
        uiBase.importPicture = async (png, kind) => {
          assert.equal(png, 'png'); assert.equal(kind, 'gallery-upload');
          return aJob('imported', 'completed', [anImage('one', '/imported')]);
        };
        click(view.root.querySelector('[data-testid="recipe-library"]')); await settle();
        assert.deepEqual(converted, [['original-bytes', 1600]]);
        uiBase.pickAssets = async () => [];
        click(view.root.querySelector('[data-testid="recipe-library"]')); await settle();
        assert.equal(view.root.querySelector('img').src, '/imported');
        await controller().setControl('words', 'Make the sky blue');
        await controller().make();
        assert.deepEqual(apiCalls.post[0].body.references, [{job_id: 'imported', artifact_id: 'one'}]);
        nothingBroke();
    """)


def test_reference_card_keeps_selected_artifact_and_library_identity():
    run_screen(['state.js', 'agent-seam.js', 'ref-card.js'], r"""
        uiBase.optionsPanel = () => ({gear: uiEl('button'), host: () => null, close() {}});
        Object.assign(S.fmt, estimateWindow.StudioMac.fmt);
        answers['/api/card-standards'] = {items: [{standard_id: 'standard', name: 'Card',
          layout: '2x2', cells: []}]};
        const view = mount('#ref-card'); await settle(); nothingBroke();
        uiBase.pickJob = async () => ({job_id: 'source', private: true,
          artifacts: [{artifact_id: 'second', url: '/original-second', thumbnail_url: '/thumb'}]});
        click(view.root.querySelector('[data-testid="refcard-gallery"]')); await settle();
        assert.equal(view.root.querySelector('img').src, '/original-second');
        uiBase.pickJob = async () => null;
        click(view.root.querySelector('[data-testid="refcard-gallery"]')); await settle();
        click(view.root.querySelector('[data-testid="refcard-make"]')); await settle();
        assert.deepEqual(apiCalls.post.find(call => call.path === '/api/cards').body.source,
          {asset_id: 'gallery:source:second'});
        view.handle.destroy();
        const next = mount('#ref-card'); await settle();
        uiBase.pickAsset = async () => ({asset_id: 'library', content_url: '/library'});
        click(next.root.querySelector('[data-testid="refcard-library"]')); await settle();
        click(next.root.querySelector('[data-testid="refcard-make"]')); await settle();
        assert.deepEqual(apiCalls.post.filter(call => call.path === '/api/cards').at(-1).body.source,
          {asset_id: 'library'});
        next.handle.destroy();
        nothingBroke();
    """)


def test_gallery_tiles_use_thumbnails_but_pick_returns_original():
    run_node(r"""
library = [];
const pending = ui.pickAsset('character'); await tick();
assert.equal(tiles()[0].querySelector('img').src, '/artifacts/newest/one/thumbnail');
tiles()[0].click();
const picked = await pending;
assert.equal(picked.thumbnail_url, '/artifacts/newest/one/thumbnail');
assert.equal(picked.content_url, '/artifacts/newest/one');
""")
