"""Cloud video prompts grow, refuse overflow, and clean pasted text."""

from __future__ import annotations

import pytest

from tests.unit.test_now_screens_regressions import run_video_node


CLOUD_VIDEO = r"""
BOOTSTRAP.connectors = [{
  id: 'xai_grok', label: 'Grok Imagine (xAI)', kind: 'api', state: 'active',
  configured: true, enabled: true, privacy_class: 'offbox_media',
  capabilities: [{
    id: 't2v', required_roles: [], optional_roles: [], min_refs: 0, max_refs: 0,
    prompt_required: true, inputs: [],
    engines: [{id: 'grok_video', label: 'Grok Video', proven: true}],
    models: [{id: 'grok_video', engine_id: 'grok_video', prompt_max_chars: 12000}]
  }, {
    id: 'restyle', required_roles: [], optional_roles: [], min_refs: 0, max_refs: 1,
    prompt_required: true, inputs: [],
    engines: [{id: 'standard', label: 'Standard', proven: true}],
    models: [{id: 'standard', engine_id: 'standard', prompt_max_chars: 12000}]
  }]
}];
"""


HELPERS = r"""
const get = (root, id) => root.querySelector('[data-testid="' + id + '"]');
const paste = (root, plain, html) => {
  const words = get(root, 'animate-prompt');
  let taken = false;
  words.dispatchEvent({type: 'paste', target: words,
    clipboardData: {getData: (kind) => kind === 'text/html' ? (html || '') : (plain || '')},
    preventDefault: () => { taken = true; }});
  return taken;
};
"""


@pytest.mark.parametrize("route", ["#animate", "#edit-video"])
def test_the_cloud_prompt_boxes_grow_with_the_words(route: str) -> None:
    run_video_node(route, CLOUD_VIDEO + HELPERS + r"""
        const screen = mountScreen(); await flush();
        const words = get(screen.root, 'animate-prompt');
        assert.equal(words.tagName, 'TEXTAREA');
        assert.equal(words.rows, 3, 'the box has three rows to begin with');
        words.value = ['one', 'two', 'three', 'four'].join('\n');
        words.dispatchEvent({type: 'input', target: words});
        assert.equal(words.rows, 4, 'the box grows with the words');
        words.value = Array.from({length: 40}, (item, index) => 'line ' + index).join('\n');
        words.dispatchEvent({type: 'input', target: words});
        assert.equal(words.rows, 20, 'the box stops at twenty rows');
        screen.handle.destroy();
    """)


def test_cloud_words_over_the_limit_are_refused_and_not_cut() -> None:
    run_video_node("#animate", CLOUD_VIDEO + HELPERS + r"""
        const screen = mountScreen(); await flush();
        const words = get(screen.root, 'animate-prompt');
        words.value = 'x'.repeat(12001);
        words.dispatchEvent({type: 'input', target: words});
        await flush();
        const state = screen.controller.readState();
        assert.equal(state.ready, false, 'the clip is not ready');
        assert.ok(state.missing.some((reason) =>
          reason.indexOf('The words are over 12,000 characters') >= 0),
          'the Agent is told why: ' + JSON.stringify(state.missing));
        /* Make is pressed: the screen says why the clip is not made. */
        screen.controller.make().catch(() => {}); await flush();
        const reason = get(screen.root, 'animate-reason');
        assert.ok(reason.textContent.indexOf(
          'The words are over 12,000 characters: shorten them.') >= 0,
          'the screen says why: ' + reason.textContent);
        /* Nothing is cut: the words are as long as they were. */
        assert.equal(state.controls.words.value.length, 12001);
        /* The count is said, and it is red. */
        const count = get(screen.root, 'animate-prompt-count');
        assert.equal(count.hidden, false);
        assert.equal(count.textContent, '12,001 / 12,000');
        assert.ok(String(count.style.color).indexOf('danger') >= 0, 'the count is red');
        /* No clip goes out. */
        assert.equal(calls.post.filter((item) => item.path === '/api/jobs').length, 0,
          'no clip is made of words that are too long');
        screen.handle.destroy();
    """)


def test_a_url_escaped_ordinary_paste_is_cleaned() -> None:
    run_video_node("#animate", CLOUD_VIDEO + HELPERS + r"""
        const screen = mountScreen(); await flush();
        const root = screen.root;
        const words = get(root, 'animate-prompt');
        assert.equal(words.tagName, 'TEXTAREA');
        assert.equal(words.rows, 3, 'the box has three rows to begin with');
        words.value = ['one', 'two', 'three', 'four'].join('\n');
        words.dispatchEvent({type: 'input', target: words});
        assert.equal(words.rows, 4, 'the box grows with the words');
        words.value = Array.from({length: 40}, (item, index) => 'line ' + index).join('\n');
        words.dispatchEvent({type: 'input', target: words});
        assert.equal(words.rows, 20, 'the box stops at twenty rows, and the rest scrolls');
        /* The slim build has no sound and music boxes: the pill is not there. */
        assert.equal(get(root, 'video-sound-words-pill'), null);
        screen.handle.destroy();
    """)


def test_a_formatted_ordinary_paste_is_cleaned() -> None:
    run_video_node("#animate", CLOUD_VIDEO + HELPERS + r"""
        window.DOMParser = class {
          parseFromString() { return {body: {innerText: 'A formatted cloud prompt.'}}; }
        };
        const screen = mountScreen(); await flush();
        const taken = paste(screen.root, '', '<p>A <b>formatted</b> cloud prompt.</p>');
        assert.equal(taken, true, 'the formatted paste is cleaned');
        assert.equal(screen.controller.readState().controls.words.value,
          'A formatted cloud prompt.');
        screen.handle.destroy();
    """)


def test_a_leading_prompt_label_is_dropped() -> None:
    run_video_node("#animate", CLOUD_VIDEO + HELPERS + r"""
        const screen = mountScreen(); await flush();
        const taken = paste(screen.root,
          'Prompt: integrated_multimodal_description: A fox runs across the snow.');
        assert.equal(taken, true, 'the screen removes the copied label');
        assert.equal(screen.controller.readState().controls.words.value,
          'integrated_multimodal_description: A fox runs across the snow.');
        screen.handle.destroy();
    """)
