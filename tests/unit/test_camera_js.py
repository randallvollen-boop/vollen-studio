"""The camera picker: the lists, the phrase, and the two places that offer it.

The words of the operator stay as they are: the phrase of a camera goes
after them, and a second choice swaps the phrase of the first one instead
of piling up under it. The Video page offers the picker in the More menu,
and Create offers it next to the prompt tools.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess


_HERE = Path(__file__).resolve().parent


def _module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, _HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_now = _module("_camera_now_screens", "test_now_screens_regressions.py")
_create = _module("_camera_create_screen", "test_gallery_descriptor_reuse_js.py")

WEB = _now.WEB
VIDEO_HARNESS = _now.VIDEO_HARNESS
CREATE_HARNESS = _create.HARNESS


#: The camera file on its own: it needs a window and nothing else.
LOGIC_HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const window = {Studio: {icons: {keys: () => ['film']}}};
const context = vm.createContext({window: window, console: console});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const camera = window.StudioMac.camera;
"""


def run_logic(assertions: str) -> None:
    """Read the camera file and assert what it makes of a choice."""

    script = (LOGIC_HARNESS + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(["node", "-e", script, str(WEB / "camera.js")],
                            text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_lists_are_the_ones_the_picker_offers() -> None:
    run_logic("""
        assert.ok(camera.lists.cameras, 'the cameras');
        assert.equal(camera.lists.cameras.length, 6, 'six cameras');
        assert.equal(camera.lists.cameras[0].label, 'Any', 'Any is one of them');
        assert.equal(camera.lists.cameras[0].words, '', 'Any adds nothing');
        assert.equal(camera.lists.lenses.length, 6, 'six lenses');
        assert.deepEqual(Array.from(camera.lists.focal, (entry) => entry.id),
          ['14', '24', '35', '50', '85', '135']);
        assert.deepEqual(Array.from(camera.lists.apertures, (entry) => entry.label),
          ['f/1.4', 'f/2.8', 'f/5.6', 'f/11']);
    """)


def test_the_phrase_of_a_choice_is_one_plain_phrase() -> None:
    run_logic("""
        const phrase = camera.phraseOf({cameras: 'cinema', lenses: 'any', focal: '35', apertures: 'f28'});
        assert.equal(phrase,
          'shot on a full-frame cinema camera, 35mm lens, f/2.8, shallow depth of field');
        /* Nothing chosen, nothing said. */
        assert.equal(camera.phraseOf({}), '');
        /* The lens of the choice is in the phrase too. */
        const withLens = camera.phraseOf({cameras: 'cinema', lenses: 'anamorphic', focal: '35', apertures: 'f28'});
        assert.ok(withLens.indexOf('anamorphic') >= 0, withLens);
    """)


def test_append_to_keeps_the_words_that_were_typed() -> None:
    run_logic("""
        const phrase = camera.phraseOf({cameras: 'cinema', lenses: 'any', focal: '35', apertures: 'f28'});
        const prompt = camera.appendTo('a fox runs through the snow', phrase);
        assert.equal(prompt, 'a fox runs through the snow. ' + phrase);
        assert.ok(prompt.indexOf('a fox runs through the snow') === 0, prompt);
    """)


def test_append_to_swaps_the_phrase_of_the_earlier_choice() -> None:
    run_logic("""
        const first = camera.phraseOf({cameras: 'cinema', lenses: 'any', focal: '35', apertures: 'f28'});
        const second = camera.phraseOf({cameras: 'film16', lenses: 'vintage', focal: '50', apertures: 'f11'});
        let prompt = camera.appendTo('a fox runs', first);
        prompt = camera.appendTo(prompt, second);
        assert.equal(prompt, 'a fox runs. ' + second);
        assert.equal(prompt.indexOf(first), -1, 'the first phrase is gone: ' + prompt);
        assert.ok(prompt.indexOf('a fox runs') === 0, prompt);
        /* A third choice takes the second one out as well. */
        const third = camera.phraseOf({cameras: 'digital', lenses: 'clean', focal: '85', apertures: 'f14'});
        prompt = camera.appendTo(prompt, third);
        assert.equal(prompt, 'a fox runs. ' + third);
        assert.equal(prompt.indexOf(second), -1, 'the second phrase is gone: ' + prompt);
    """)


def test_append_to_an_empty_prompt_is_the_phrase() -> None:
    run_logic("""
        const phrase = camera.phraseOf({cameras: 'cinema'});
        assert.equal(camera.appendTo('', phrase), phrase);
    """)


def run_video(assertions: str) -> None:
    """Mount the Video page and assert what its More menu offers."""

    harness = VIDEO_HARNESS.replace(
        "const ROUTE = process.argv[4];", "const ROUTE = process.argv[5];")
    harness = harness.replace(
        "for (const path of [process.argv[1], process.argv[2], process.argv[3]])",
        "for (const path of [process.argv[1], process.argv[2], process.argv[3], process.argv[4]])")
    assert "process.argv[5]" in harness, "the route moved along"
    script = (harness + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "animate.js"), str(WEB / "camera.js"), "#animate"],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_video_more_menu_has_the_camera_row_and_add_appends_to_the_prompt() -> None:
    run_video("""
        const screen = mountScreen();
        await flush(); await flush();
        const words = () => screen.root.querySelector('[data-testid="animate-prompt"]');
        assert.ok(words(), 'the words of the clip');
        words().value = 'a fox runs through the snow';
        words().dispatchEvent({type: 'input', target: words()});
        /* The Camera row is one row of the More menu. */
        screen.root.querySelector('[data-testid="video-more"]').click();
        await flush();
        const row = overlay.querySelector('[data-testid="video-camera-open"]');
        assert.ok(row, 'the More menu has a Camera row');
        assert.ok(row.textContent.indexOf('Camera') >= 0, row.textContent);
        row.click();
        await flush();
        /* The sheet: the four choices and the button that adds the phrase. */
        ['camera-cameras', 'camera-lenses', 'camera-focal', 'camera-apertures'].forEach((id) =>
          assert.ok(overlay.querySelector('[data-testid="' + id + '"]'), id));
        assert.ok(overlay.querySelector('[data-testid="camera-add"]'), 'the Add button');
        const pick = (id, value) => {
          const select = overlay.querySelector('[data-testid="' + id + '"]');
          select.value = value;
          select.dispatchEvent({type: 'change', target: select});
        };
        pick('camera-cameras', 'cinema');
        pick('camera-focal', '35');
        pick('camera-apertures', 'f28');
        overlay.querySelector('[data-testid="camera-add"]').click();
        await flush();
        /* The words stay as they were, and the phrase of the camera is
           after them. */
        assert.equal(words().value, 'a fox runs through the snow. ' +
          'shot on a full-frame cinema camera, 35mm lens, f/2.8, shallow depth of field');
    """)


def run_create(assertions: str) -> None:
    """Mount the Create screen and assert what it offers."""

    harness = CREATE_HARNESS.replace(
        "for (const path of [process.argv[1], process.argv[2], process.argv[3], process.argv[4]]) {",
        "for (const path of [process.argv[1], process.argv[2], process.argv[3], process.argv[4], process.argv[5]]) {")
    script = (harness + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "wording.js"), str(WEB / "camera.js"), str(WEB / "create.js")],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_create_has_the_camera_control() -> None:
    run_create("""
        await settle();
        const button = root.querySelector('[data-testid="create-camera-open"]');
        assert.ok(button, 'Create has a Camera button');
        assert.ok(button.textContent.indexOf('Camera') >= 0, button.textContent);
        const box = root.querySelector('[data-testid="create-prompt"]');
        box.value = 'a fox runs through the snow';
        box.dispatchEvent({type: 'input', target: box});
        button.click();
        await settle();
        const add = overlay.querySelector('[data-testid="camera-add"]');
        assert.ok(add, 'the camera sheet has an Add button');
        add.click();
        await settle();
        assert.ok(box.value.indexOf('a fox runs through the snow') === 0, box.value);
        assert.ok(box.value.indexOf('35mm lens') > 0, box.value);
    """)


def test_the_camera_file_is_loaded_before_the_pages_that_offer_it() -> None:
    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert '<script src="/web/camera.js"></script>' in index
    assert index.index("/web/camera.js") < index.index("/web/create.js")
    assert index.index("/web/camera.js") < index.index("/web/animate.js")
