"""The retained cloud choices of Edit video, mounted in a fake browser."""

from __future__ import annotations

from tests.unit.test_now_screens_regressions import run_video_node


SERVICES = r"""
BOOTSTRAP.connectors = [
  {
    id: 'xai_grok', label: 'Grok Imagine (xAI)', kind: 'api', state: 'active',
    configured: true, enabled: true, privacy_class: 'offbox_media',
    capabilities: [{
      id: 'restyle', required_roles: ['source_video'], optional_roles: [],
      min_refs: 1, max_refs: 1, prompt_required: true,
      max_reference_images: 0, max_reference_videos: 1,
      inputs: [{role: 'source_video', media_kind: 'video', required: true, max_count: 1}],
      engines: [{id: 'standard', label: 'Standard', flavor: 'Grok edit', proven: true}],
      models: []
    }]
  },
  {
    id: 'venice', label: 'Venice', kind: 'api', state: 'active',
    configured: true, enabled: true, privacy_class: 'offbox_media',
    capabilities: [{
      id: 'replace', required_roles: ['source_video', 'reference_images'],
      optional_roles: [], min_refs: 2, max_refs: 8, prompt_required: false,
      max_reference_images: 7, max_reference_videos: 1,
      inputs: [
        {role: 'source_video', media_kind: 'video', required: true, max_count: 1},
        {role: 'reference_images', media_kind: 'picture', required: true, max_count: 7}
      ],
      engines: [
        {id: 'h3-recast', label: 'Recast', proven: true},
        {id: 'seedance-2-5-edit', label: 'Seedance', proven: true},
        {id: 'seedance-2-5-flash-edit', label: 'Seedance Flash', proven: true}
      ],
      models: []
    }]
  }
];
"""


HELPERS = r"""
const DRAFT_KEY = 'studio-mac-edit-video-draft';
const settle = async () => {
  for (let index = 0; index < 20; index += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
};
const draftOf = (over) => Object.assign({
  mode: 'replace', connectorId: 'venice', quality: 'h3-recast', modelId: '',
  duration: 4, resolution: '480p', sound: false, voices: [],
  prompt: '', camera: '', who: '',
  inputs: {
    source_video: [{source: 'job_artifact', id: 'job-1', artifact_id: 'a1',
                    ordinal: 0, media: 'video', url: '/api/jobs/job-1/artifacts/a1'}],
    reference_images: [{source: 'job_artifact', id: 'job-2', artifact_id: 'a2',
                        ordinal: 0, media: 'picture', url: '/api/jobs/job-2/artifacts/a2'}]
  },
  spare: {}, replaceDescribe: '', box: null, boxFollow: false, boxFind: '',
  appId: '', appValues: {}, background: 'green',
  cameraAzimuth: 0, cameraElevation: 0, cameraDistance: 1.0
}, over || {});
const mountEdit = async (draft) => {
  storage.delete(DRAFT_KEY);
  if (draft) storage.set(DRAFT_KEY, JSON.stringify(draft));
  const root = node('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#edit-video'].mount(root);
  await settle();
  return {root: root, handle: handle, controller: controllers['#edit-video']};
};
const get = (root, id) => root.querySelector('[data-testid="' + id + '"]');
const readDraft = () => JSON.parse(storage.get(DRAFT_KEY) || 'null');
"""


def test_the_two_retained_choices_show_their_cloud_engines() -> None:
    run_video_node("#edit-video", SERVICES + HELPERS + r"""
        const screen = await mountEdit(draftOf());
        const root = screen.root;
        assert.ok(get(root, 'animate-choice-character_swap'));
        assert.ok(get(root, 'animate-choice-words_change'));
        for (const engine of ['h3-recast', 'seedance-2-5-edit', 'seedance-2-5-flash-edit']) {
          const chip = get(root, 'animate-engine-character_swap-venice-' + engine);
          assert.ok(chip, engine + ' is offered for a character swap');
          assert.ok(chip.textContent.indexOf('Cloud · paid') >= 0);
        }
        /* The engines of a choice show when that choice is taken. */
        get(root, 'animate-choice-words_change').click();
        await settle();
        const grok = get(root, 'animate-engine-words_change-xai_grok-standard');
        assert.ok(grok);
        assert.ok(grok.textContent.indexOf('Cloud · paid') >= 0);
    """)


def test_each_retained_choice_selects_its_declared_service() -> None:
    run_video_node("#edit-video", SERVICES + HELPERS + r"""
        const screen = await mountEdit(draftOf());
        const root = screen.root;
        get(root, 'animate-engine-character_swap-venice-seedance-2-5-edit').click();
        await settle();
        assert.equal(readDraft().connectorId, 'venice');
        assert.equal(readDraft().mode, 'replace');
        assert.equal(readDraft().quality, 'seedance-2-5-edit');
        get(root, 'animate-choice-words_change').click();
        await settle();
        assert.equal(readDraft().connectorId, 'xai_grok');
        assert.equal(readDraft().mode, 'restyle');
        assert.equal(readDraft().quality, 'standard');
    """)


def test_a_cloud_character_swap_sends_the_selected_engine_and_consent() -> None:
    run_video_node("#edit-video", SERVICES + HELPERS + r"""
        const screen = await mountEdit(draftOf({quality: 'seedance-2-5-edit'}));
        window.StudioMac.ui.confirmEgress = async () => true;
        screen.controller.make().catch(() => {});
        await settle();
        const call = calls.post.filter((item) => item.path === '/api/jobs')[0];
        assert.ok(call, 'the clip was sent');
        assert.equal(call.body.connector_id, 'venice');
        assert.equal(call.body.capability, 'replace');
        assert.equal(call.body.engine_id, 'seedance-2-5-edit');
        assert.equal(call.body.offbox_consent, true);
        assert.deepEqual(Array.from(call.body.inputs, (item) => item.role),
          ['source_video', 'reference_images']);
        call.resolve({job_id: 'job-9'});
        await settle();
    """)


def test_a_saved_grok_edit_reopens_as_change_with_words() -> None:
    run_video_node("#edit-video", SERVICES + HELPERS + r"""
        const screen = await mountEdit(draftOf({
          mode: 'restyle', connectorId: 'xai_grok', quality: 'standard'
        }));
        assert.ok(get(screen.root, 'animate-choice-words_change').classList.contains('is-on'));
        assert.ok(get(screen.root, 'animate-engine-words_change-xai_grok-standard')
          .classList.contains('is-on'));
        assert.equal(get(screen.root, 'animate-mode-restyle'), null,
          'the Grok edit is represented by its main choice');
    """)


def test_grok_only_words_choice_selects_standard() -> None:
    """On a Grok-only Mac, words change selects its standard edit."""

    run_video_node("#edit-video", SERVICES + HELPERS + r"""
        BOOTSTRAP.connectors = BOOTSTRAP.connectors.filter((spec) => spec.id === 'xai_grok');
        const screen = await mountEdit();
        get(screen.root, 'animate-choice-words_change').click();
        await settle();
        assert.equal(readDraft().connectorId, 'xai_grok');
        assert.equal(readDraft().mode, 'restyle');
        assert.equal(readDraft().quality, 'standard');
        assert.equal(get(screen.root, 'animate-mode-restyle'), null,
          'New look does not offer the Grok edit');
        screen.handle.destroy();
    """)
