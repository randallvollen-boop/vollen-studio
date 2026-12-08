"""The screens that say the same thing the same way: where a picture
comes from, the Improve button beside the words, and the caret that stays
where the operator left it.

The screens run in node on the small DOM of the shared harness: what is
checked is what the screen does, and not what its source says.
"""

from __future__ import annotations

from tests.unit.test_fix_spot_js import PHOTO_EDITS, run_node

#: The Recipe screen, with the state it reads.
RECIPE = ["state.js", "recipe.js"]

#: What the screens need on top of the shared harness: the waits are
#: short, the Mac answers the estimate, and the Advisor answers at once.
SETUP = r"""
const plainSetTimeout = setTimeout;
window.setTimeout = function (fn) { return plainSetTimeout(fn, 0); };
api.estimate = async () => ({low_s: 10, high_s: 20});

const advisorCalls = [];
uiBase.advisor = {
  button(onClick) {
    const node = uiEl('button', 'ds-btn ds-btn--sm ds-btn--ghost');
    node.setAttribute('data-testid', 'advisor-improve');
    node.addEventListener('click', () => onClick());
    return node;
  },
  levelChip() { return uiEl('button', 'chip'); },
  paintLevel() {},
  improve(options) { advisorCalls.push(options); }
};
"""


def test_the_photo_edit_picture_comes_from_the_gallery_a_library_or_a_file() -> None:
    """The three tiles of the studio, and a library picture that is
    brought in as a job of its own."""

    run_node(
        PHOTO_EDITS,
        SETUP
        + """
        await S.state.load();
        answers['/api/settings/prompts'] = {prompts: []};
        const view = mount('#photo-edits');
        await settle();
        click(view.root.querySelector('[data-testid="recipe-free"]'));
        await settle();

        const gallery = view.root.querySelector('[data-testid="recipe-choose"]');
        const library = view.root.querySelector('[data-testid="recipe-library"]');
        const upload = view.root.querySelector('[data-testid="recipe-upload"]');
        assert.ok(gallery, 'the picture may come from the gallery');
        assert.ok(library, 'the picture may come from a library');
        assert.ok(upload, 'the picture may come from a file of this device');
        assert.deepEqual([gallery, library, upload].map((button) =>
          button.querySelector('.btn-label').textContent),
          ['Gallery', 'Library', 'Upload']);

        /* The gallery: the job that is chosen is the picture. */
        uiBase.pickJob = async () => ({job_id: 'gallery-job',
          artifacts: [{artifact_id: 'a1', url: '/pictures/a1.png'}]});
        click(view.root.querySelector('[data-testid="recipe-choose"]'));
        await settle();
        let read = controller().readState();
        assert.equal(read.inputs.picture.items.length, 1, 'the picture is there');
        assert.equal(read.inputs.picture.items[0].job_id, 'gallery-job');

        /* A file of this device: the bytes are brought in as a job. */
        const brought = [];
        uiBase.chooseFile = async () => ({name: 'a.png', type: 'image/png'});
        uiBase.toPng = async (file) => file;
        uiBase.importPicture = async (blob, tool) => {
          brought.push({blob: blob, tool: tool});
          return {job_id: brought.length === 1 ? 'upload-job' : 'library-job',
            artifacts: [{artifact_id: 'a2', url: '/pictures/a2.png'}]};
        };
        click(view.root.querySelector('[data-testid="recipe-upload"]'));
        await settle();
        assert.equal(brought.length, 1, 'the file was brought in');
        assert.equal(brought[0].tool, 'gallery-upload');
        read = controller().readState();
        assert.equal(read.inputs.picture.items[0].job_id, 'upload-job');

        /* A library: the picture of the library is fetched and brought in. */
        const fetched = [];
        window.fetch = async (url) => {
          fetched.push(url);
          return {ok: true, blob: async () => ({type: 'image/png'})};
        };
        uiBase.pickAssets = async (kind, options) => {
          assert.equal(kind, '', 'every library at once');
          assert.equal(options.title, 'Choose from the library');
          assert.equal(options.max, 1, 'one picture at a time');
          return [{asset_id: 'asset-1', kind: 'character',
            content_url: '/library/asset-1.png'}];
        };
        click(view.root.querySelector('[data-testid="recipe-library"]'));
        await settle();
        assert.deepEqual(fetched, ['/library/asset-1.png'], 'the picture was fetched');
        assert.equal(brought.length, 2, 'the library picture was brought in');
        read = controller().readState();
        assert.equal(read.inputs.picture.items.length, 1, 'there is one picture');
        assert.equal(read.inputs.picture.items[0].job_id, 'library-job',
          'the picture of the library replaces the upload');
        type(view.root.querySelector('[data-testid="recipe-text"]'), 'make it night');
        await controller().make();
        assert.deepEqual(apiCalls.post[0].body.references,
          [{job_id: 'library-job', artifact_id: 'a2'}]);
        nothingBroke();
        """,
    )

def test_the_photo_edits_open_on_the_service_the_operator_saved() -> None:
    """The service saved for the screen in Settings is the service the
    screen opens on."""

    run_node(
        PHOTO_EDITS,
        SETUP
        + """
        answers['/api/preferences'] = {run_on_by_screen: {photo_edits: 'local_comfy'}};
        await S.state.load();
        const view = mount('#photo-edits');
        await settle();

        assert.equal(controller().readState().summary.service, 'This Mac',
          'the edit opens on the service of Settings');
        nothingBroke();
        """,
    )


def test_a_photo_edit_opens_on_the_first_service_when_the_saved_one_is_off() -> None:
    """A service that was switched off is not used: the first service
    this Mac publishes takes its place."""

    run_node(
        PHOTO_EDITS,
        SETUP
        + """
        answers['/api/preferences'] = {run_on_by_screen: {photo_edits: 'a_service_that_is_off'}};
        await S.state.load();
        const view = mount('#photo-edits');
        await settle();

        assert.equal(controller().readState().summary.service, 'This Mac',
          'the edit opens on the first service that is there');
        nothingBroke();
        """,
    )


def test_a_library_pick_that_is_refused_leaves_the_picture_alone() -> None:
    """A pick that is cancelled, or that fails on the way, keeps the
    picture that is already there."""

    run_node(
        PHOTO_EDITS,
        SETUP
        + """
        await S.state.load();
        answers['/api/settings/prompts'] = {prompts: []};
        const view = mount('#photo-edits');
        await settle();
        click(view.root.querySelector('[data-testid="recipe-free"]'));
        await settle();

        /* The picture that is there to begin with. */
        uiBase.pickJob = async () => ({job_id: 'gallery-job',
          artifacts: [{artifact_id: 'a1', url: '/pictures/a1.png'}]});
        click(view.root.querySelector('[data-testid="recipe-choose"]'));
        await settle();
        const before = controller().readState().inputs.picture.items[0].job_id;
        assert.equal(before, 'gallery-job');

        /* The picker is closed without a pick. */
        uiBase.pickAssets = async () => [];
        click(view.root.querySelector('[data-testid="recipe-library"]'));
        await settle();
        assert.equal(controller().readState().inputs.picture.items[0].job_id, before,
          'a pick that is cancelled keeps the picture');
        assert.equal(toasts.length, 0, 'nothing was said about it');

        /* The library itself cannot be read. */
        uiBase.pickAssets = async () => { throw new Error('The library is away.'); };
        click(view.root.querySelector('[data-testid="recipe-library"]'));
        await settle();
        assert.equal(controller().readState().inputs.picture.items[0].job_id, before,
          'a library that cannot be read keeps the picture');
        assert.equal(errors.length, 1, 'the failure was reported');

        /* The picture of the library cannot be fetched. */
        uiBase.pickAssets = async () => [{asset_id: 'asset-1', kind: 'character',
          content_url: '/library/asset-1.png'}];
        window.fetch = async () => ({ok: false, status: 404});
        click(view.root.querySelector('[data-testid="recipe-library"]'));
        await settle();
        assert.equal(controller().readState().inputs.picture.items[0].job_id, before,
          'a picture that cannot be fetched keeps the picture that is there');
        assert.ok(toasts.length > 0, 'the operator was told');
        """,
    )


def test_the_words_of_a_photo_edit_keep_their_place_when_the_screen_repaints() -> None:
    """A repaint that comes back late does not take the words, the caret
    or the place of the words away."""

    run_node(
        PHOTO_EDITS,
        SETUP
        + """
        /* The words of the screen are asked for, and the answer comes
           back while the operator is writing. */
        let releaseWords = null;
        answers['/api/settings/prompts'] = () => new Promise((resolve) => {
          releaseWords = resolve;
        });
        await S.state.load();
        const view = mount('#photo-edits');
        await settle();
        click(view.root.querySelector('[data-testid="recipe-free"]'));
        await settle();

        const field = view.root.querySelector('[data-testid="recipe-text"]');
        assert.ok(field, 'there is a field of words');
        type(field, 'make it night time');
        document.activeElement = field;
        field.selectionStart = 8;
        field.selectionEnd = 12;
        field.selectionDirection = 'backward';
        field.scrollTop = 9;

        assert.ok(releaseWords, 'the words of the screen are asked for');
        releaseWords({prompts: []});
        await settle();

        const again = view.root.querySelector('[data-testid="recipe-text"]');
        assert.ok(again, 'the field is still there');
        assert.notEqual(again, field, 'the asynchronous update really repainted the field');
        assert.equal(again.value, 'make it night time', 'the words are not lost');
        assert.equal(document.activeElement, again, 'the caret is back in the field');
        assert.equal(again.selectionStart, 8, 'the caret is where it was');
        assert.equal(again.selectionEnd, 12, 'the caret is where it was');
        assert.equal(again.selectionDirection, 'backward', 'the caret goes the same way');
        assert.equal(again.scrollTop, 9, 'the place of the words is kept');
        nothingBroke();
        """,
    )


def test_photo_improve_updates_the_current_field_after_a_list_repaint() -> None:
    run_node(
        PHOTO_EDITS,
        SETUP
        + """
        answers['/api/preferences'] = {advisor: {enabled: true}};
        let releaseWords;
        answers['/api/settings/prompts'] = () => new Promise((resolve) => {
          releaseWords = resolve;
        });
        const view = mount('#photo-edits');
        await settle();
        click(view.root.querySelector('[data-testid="recipe-free"]'));
        const field = view.root.querySelector('[data-testid="recipe-text"]');
        type(field, 'make it night');
        const button = field.parentNode.parentNode.querySelector('[data-testid="advisor-improve"]');
        assert.equal(button.hidden, false);
        click(button);
        const asked = advisorCalls[0];
        assert.equal(asked.readPrompt(), 'make it night');
        const outside = makeNode('textarea');
        outside.focus();
        releaseWords({prompts: []});
        await settle();
        assert.notEqual(view.root.querySelector('[data-testid="recipe-text"]'), field);
        assert.equal(document.activeElement, outside, 'a repaint does not steal focus');
        asked.onApply('moonlight in the trees');
        assert.equal(view.root.querySelector('[data-testid="recipe-text"]').value,
          'moonlight in the trees');
        assert.equal(document.activeElement, outside);
        asked.onRevert('make it night');
        assert.equal(view.root.querySelector('[data-testid="recipe-text"]').value, 'make it night');
        nothingBroke();
        """,
    )
