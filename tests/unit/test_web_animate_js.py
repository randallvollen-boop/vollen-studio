"""Executable unit coverage for the pure parts of the Animate screen.

The screen itself is checked in the browser: these are the parts that are
pure, so that the voices of a model and the words that name them are
caught here and not by an operator who sees a screen that says nothing
works.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


ANIMATE = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "animate.js"
API = ANIMATE.with_name("api.js")

#: The Edit video screen, mounted in a fake browser: a picture service
#: with the capability of the screen, the draft of the job, and a mount
#: that gives the test the parts of the screen it wants to look at.
def run_node(assertions: str) -> None:
    """Load the Animate screen without a DOM, then run JavaScript assertions."""

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const animate = context.window.StudioMac.animate;
        """
    ) + assertions
    subprocess.run(
        ["node", "-e", script, str(ANIMATE)],
        check=True,
        text=True,
        capture_output=True,
    )


def test_the_voice_group_is_hidden_when_the_model_names_no_voice() -> None:
    """A model without voices shows no group at all: the group is hidden."""

    run_node(
        """
        assert.equal(animate.voiceGroup(null), null);
        assert.equal(animate.voiceGroup({}), null);
        assert.equal(animate.voiceGroup({voices: [], max_voices: 0}), null);
        assert.equal(animate.voiceGroup({voices: [], max_voices: 3}), null);
        """
    )


def test_the_voice_group_is_shown_when_the_model_names_voices() -> None:
    """The voices are chips, and their names are said the way a name is."""

    run_node(
        """
        const group = animate.voiceGroup({
          voices: ['eve', 'leo'],
          max_voices: 3
        });
        assert.deepEqual(Array.from(group.voices, (voice) => voice.id),
          ['eve', 'leo']);
        assert.deepEqual(Array.from(group.voices, (voice) => voice.label),
          ['Eve', 'Leo']);
        assert.equal(group.max, 3);
        """
    )


def test_a_voice_is_taken_and_put_back() -> None:
    """A voice that is chosen may be put back again."""

    run_node(
        """
        const taken = animate.withVoice([], 'eve', 3);
        assert.deepEqual(Array.from(taken.voices), ['eve']);
        assert.equal(taken.added, 0);
        assert.equal(taken.full, false);

        const put_back = animate.withVoice(['eve', 'leo'], 'eve', 3);
        assert.deepEqual(Array.from(put_back.voices), ['leo']);
        assert.equal(put_back.added, -1);
        assert.equal(put_back.full, false);
        """
    )


def test_no_more_than_three_voices_are_taken() -> None:
    """The model takes three voices at most, and the fourth is refused."""

    run_node(
        """
        const fourth = animate.withVoice(['eve', 'leo', 'rex'], 'sal', 3);
        assert.equal(fourth.full, true);
        assert.deepEqual(Array.from(fourth.voices), ['eve', 'leo', 'rex']);
        assert.equal(fourth.added, -1);

        const third = animate.withVoice(['eve', 'leo'], 'rex', 3);
        assert.equal(third.full, false);
        assert.deepEqual(Array.from(third.voices), ['eve', 'leo', 'rex']);
        """
    )


def test_the_words_name_the_voice_that_is_used() -> None:
    """A voice the words do not name yet is named, and the tag counts
    from zero: the first voice is <AUDIO_0>."""

    run_node(
        """
        assert.equal(
          animate.withVoiceClause('a woman walks', 0),
          'a woman walks speaking with the voice from <AUDIO_0>'
        );
        assert.equal(
          animate.withVoiceClause('a woman walks', 1),
          'a woman walks speaking with the voice from <AUDIO_1>'
        );
        assert.equal(
          animate.withVoiceClause('a woman walks <AUDIO_0>', 0),
          'a woman walks <AUDIO_0>'
        );
        """
    )


def test_the_words_of_a_starter_name_the_pictures_the_way_the_model_wants() -> None:
    """A provider that counts from zero writes <IMAGE_0> and <AUDIO_0>."""

    run_node(
        """
        assert.equal(
          animate.wordsInStyle('the woman of @Image1 and @Image2', 'zero_tags'),
          'the woman of <IMAGE_0> and <IMAGE_1>'
        );
        assert.equal(
          animate.wordsInStyle('she speaks like @Audio1', 'zero_tags'),
          'she speaks like <AUDIO_0>'
        );
        assert.equal(
          animate.wordsInStyle('the woman of @Image1', 'angle_brackets'),
          'the woman of <Image 1>'
        );
        assert.equal(
          animate.wordsInStyle('the woman of @Image1', 'picture_brackets'),
          'the woman of <Picture 1>'
        );
        assert.equal(
          animate.wordsInStyle('the woman of @Image1', 'as_written'),
          'the woman of @Image1'
        );
        """
    )


def run_async_estimate_node(assertions: str) -> None:
    """Load the HTTP helper and the Animate helper, then ask about a clip.

    The mock of the network is given to the page as well as to the
    context: the page asks the network for the time of a clip by its own
    name, and that name is not the one of the page.
    """

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');

        const requested = [];
        const rangeCalls = [];
        const fetchMock = async (path) => {
          requested.push(path);
          return {
            ok: true,
            status: 200,
            headers: {get: () => 'application/json'},
            json: async () => ({
              estimate_s: 770, low_s: 650, high_s: 960,
              samples: 0, basis: 'typical', queue_wait_s: 120
            })
          };
        };
        const window = {
          StudioMac: {
            ui: {},
            state: {},
            screens: {},
            wording: {This: () => 'This Mac', this: () => 'this Mac'},
            fmt: {
              rangeWords: (low, high) => {
                rangeCalls.push([low, high]);
                return 'RANGE';
              },
              eta: () => 'WAIT'
            }
          },
          crypto: {randomUUID: () => 'session-id'},
          sessionStorage: {getItem: () => null, setItem: () => {}},
          fetch: fetchMock
        };
        window.window = window;
        const context = vm.createContext({
          window, console, URLSearchParams, fetch: fetchMock
        });
        vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);
        const animate = window.StudioMac.animate;
        """
    ) + "\n(async () => {\n" + assertions + textwrap.dedent(
        """
        })().then(() => {
          console.log('DONE');
        }).catch((error) => {
          console.error(error);
          process.exit(1);
        });
        """
    )

    result = subprocess.run(
        ["node", "-e", script, str(API), str(ANIMATE)],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_clip_estimate_request_and_words_are_connected() -> None:
    run_async_estimate_node(
        """
        const value = await animate.requestClipEstimate({
          connectorId: 'venice',
          capability: 'restyle',
          engineId: 'h3-recast',
          sourceDurationMs: 13000,
          videoResolution: '480p'
        });

        assert.equal(value.estimate_s, 770);
        assert.equal(requested.length, 1);

        const params = new URLSearchParams(requested[0].split('?')[1]);
        assert.equal(params.get('connector_id'), 'venice');
        assert.equal(params.get('capability'), 'restyle');
        assert.equal(params.get('engine_id'), 'h3-recast');
        assert.equal(params.get('source_duration_ms'), '13000');
        assert.equal(params.get('video_resolution'), '480p');

        const words = animate.clipEstimateWords(value);
        assert.deepEqual(rangeCalls, [[650, 960]]);
        assert.ok(words.includes('RANGE'));

        """
    )


def test_a_clip_edit_without_a_measured_clip_is_not_asked_about() -> None:
    """The time of a clip edit is asked about when the length of the
    clip is known: a clip of an unknown length has no time to say."""

    run_async_estimate_node(
        """
        const query = animate.clipEstimateQuery({
          connectorId: 'venice',
          capability: 'restyle',
          engineId: 'h3-recast',
          sourceDurationMs: 0,
          videoResolution: '480p'
        });
        assert.equal(query, null);

        const answer = await animate.requestClipEstimate({
          connectorId: 'venice',
          capability: 'restyle',
          engineId: 'h3-recast',
          sourceDurationMs: 0,
          videoResolution: '480p'
        });
        assert.equal(answer, null);
        assert.equal(requested.length, 0);
        """
    )
