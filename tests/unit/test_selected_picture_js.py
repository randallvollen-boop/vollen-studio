"""Selected pictures retain original identity, URL and ancestry."""
from tests.unit.test_web_state_js import run_node


def test_selected_picture_sources_and_cancellation():
    run_node(r"""
context.window.StudioMac.api = {artifactUrl: (job, art) => '/original/' + job + '/' + art};
for (const empty of [null, undefined, {}, {job_id: 'j1'}, {job_id: 'j1', artifacts: []}]) {
  assert.equal(state.selectedPicture(empty), null);
}
const selected = state.selectedPicture({job_id: 'j1', private: true,
  artifacts: [{artifact_id: 'second', url: '/original.png', thumbnail_url: '/thumb.png'}]});
assert.equal(selected.assetId, 'gallery:j1:second');
assert.equal(selected.jobId, 'j1'); assert.equal(selected.artifactId, 'second');
assert.equal(selected.url, '/original.png');
assert.equal(selected.parentJobId, 'j1'); assert.equal(selected.private, true);
for (const input of [
  {job_id: 'j2', artifacts: [{artifact_id: 'second'}]},
  {asset_id: 'gallery:j2:second', source_job_id: 'wrong-parent', thumbnail_url: '/thumb'}
]) {
  const picture = state.selectedPicture(input);
  assert.equal(picture.url, '/original/j2/second');
  assert.equal(picture.parentJobId, 'j2');
  assert.equal(picture.jobId, 'j2'); assert.equal(picture.artifactId, 'second');
}
const library = state.selectedPicture({asset_id: 'asset', content_url: '/library',
  source_job_id: 'parent', private: true});
assert.equal(library.assetId, 'asset'); assert.equal(library.url, '/library');
assert.equal(library.jobId, ''); assert.equal(library.artifactId, '');
assert.equal(library.parentJobId, 'parent'); assert.equal(library.private, true);
""")
