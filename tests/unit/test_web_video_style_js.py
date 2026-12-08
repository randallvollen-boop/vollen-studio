"""Cloud clip restyling shares the picture-style words and choices."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

from tests.unit.test_now_screens_regressions import run_video_node


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def run_node(assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
        const styles = context.window.StudioMac.styles;
        const animate = context.window.StudioMac.animate;
        """
    ) + assertions
    subprocess.run(
        ["node", "-e", script, str(WEB / "styles.js"), str(WEB / "animate.js")],
        check=True,
        text=True,
        capture_output=True,
    )


CLOUD_RESTYLE = r"""
BOOTSTRAP.connectors = [{
  id: 'xai_grok', label: 'Grok Imagine (xAI)', kind: 'api', state: 'active',
  configured: true, enabled: true, privacy_class: 'offbox_media',
  capabilities: [{
    id: 'restyle', required_roles: [], optional_roles: [],
    min_refs: 0, max_refs: 1, prompt_required: true,
    inputs: [],
    engines: [{id: 'standard', label: 'Standard', proven: true}],
    models: [{id: 'standard', engine_id: 'standard', prompt_max_chars: 12000}]
  }]
}];
window.StudioMac.styles = {
  looks: ['cartoon', 'anime'],
  artists: [{name: 'Van Gogh', phrase: "Vincent van Gogh's post-impressionist style"}],
  lookPhrase(name) { return name === 'anime' ? 'an anime style' : 'a ' + name + ' style'; }
};
"""


def test_the_shared_lists_are_the_picture_lists() -> None:
    run_node(
        """
        assert.equal(styles.looks.length, 15);
        assert.equal(styles.looks[0], 'cartoon');
        assert.equal(styles.artists.length, 12);
        assert.equal(styles.artists[1].name, 'Van Gogh');
        const choices = animate.styleChoices();
        assert.equal(choices.looks.length, styles.looks.length);
        assert.deepEqual(JSON.parse(JSON.stringify(choices.looks[1])),
          {name: 'anime', phrase: 'an anime style'});
        assert.equal(choices.artists[0].phrase, styles.artists[0].phrase);
        """
    )


def test_a_style_becomes_the_words_of_the_clip() -> None:
    run_node(
        """
        assert.equal(animate.styleWords('a watercolour painting style'),
          'Restyle this clip in a watercolour painting style. Keep the same people, motion and camera.');
        assert.equal(animate.styleWords('low poly. '),
          'Restyle this clip in low poly. Keep the same people, motion and camera.');
        assert.equal(animate.styleWords('  '), '');
        """
    )


def test_cloud_change_with_words_offers_the_shared_styles() -> None:
    run_video_node("#edit-video", CLOUD_RESTYLE + r"""
        const screen = mountScreen(); await flush();
        const styles = screen.root.querySelector('[data-testid="animate-styles"]');
        assert.ok(styles, 'Change with words offers the shared style choices');
        const anime = styles.querySelectorAll('button').find(
          (item) => item.getAttribute('data-option-id') === 'anime');
        assert.ok(anime, 'the shared anime choice is shown');
        anime.click(); await flush();
        assert.equal(screen.controller.readState().controls.words.value,
          'Restyle this clip in an anime style. Keep the same people, motion and camera.');
        screen.handle.destroy();
    """)


def test_photo_edits_and_video_load_the_shared_lists_first() -> None:
    photo = (WEB / "photo-edits.js").read_text(encoding="utf-8")
    assert "const STYLE_LOOKS = StudioMac.styles.looks;" in photo
    assert "const STYLE_ARTISTS = StudioMac.styles.artists;" in photo
    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert index.index("/web/styles.js") < index.index("/web/photo-edits.js")
    assert index.index("/web/styles.js") < index.index("/web/animate.js")
