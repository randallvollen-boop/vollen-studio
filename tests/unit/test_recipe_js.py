"""The small pure rules that keep Recipe cards in one ordered row."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const window = {StudioMac: {ui: {}, state: {}, screens: {}}};
window.window = window;
const context = vm.createContext(window);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const core = window.StudioMac.recipeCore;
"""


def run_node(body: str) -> None:
    """Run one recipe-core case without a browser."""

    script = HARNESS + textwrap.dedent(body)
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "recipe.js")],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr + result.stdout


def test_default_cards_follow_the_previous_card_and_registry() -> None:
    run_node(
        """
        const registry = {connectors: [{id: 'local', state: 'active', configured: true,
          capabilities: [{id: 't2i', engines: [{id: 'paint', label: 'Paint'}]},
            {id: 't2v', engines: [{id: 'movie', label: 'Movie'}]}]}]};
        const picture = core.defaultCard('picture', [], registry);
        assert.equal(picture.request.connector_id, 'local');
        assert.equal(picture.request.engine_id, 'paint');
        const clip = core.defaultCard('clip', [picture], registry);
        const frame = core.defaultCard('frame', [picture, clip], registry);
        const save = core.defaultCard('save', [picture, clip, frame], registry);
        const join = core.defaultCard('join', [picture, clip], registry);
        assert.equal(frame.inputs[0].from_card, clip.card_id);
        assert.equal(save.inputs[0].from_card, frame.card_id);
        assert.deepEqual(join.inputs.map((item) => item.from_card), [clip.card_id]);
        """
    )


def test_missing_operator_input_and_route_choice_are_plain() -> None:
    run_node(
        """
        assert.equal(core.needsOperator({type: 'clip', inputs: []},
          [{role: 'start_frame', required: true}]), 'Needs your picture/clip');
        assert.equal(core.needsOperator({type: 'frame', inputs: []}, []), 'Needs your clip');
        assert.equal(core.routeForCard({type: 'picture'}), '#create');
        assert.equal(core.routeForCard({type: 'clip', request: {capability: 'first_last'}}), '#animate');
        assert.equal(core.routeForCard({type: 'clip', request: {capability: 'extend'}}), '#edit-video');
        """
    )


def test_saved_card_keeps_its_title_and_inputs_have_short_summaries() -> None:
    run_node(
        """
        const doc = {cards: [{card_id: 'card-1', title: 'Courtyard', request: {prompt: 'old'}, inputs: []},
          {card_id: 'card-2', title: 'Clip', request: {}, inputs: []}]};
        const next = core.applySavedCard(doc, 'card-2', {request: {prompt: 'new'}, inputs: [{role: 'start_frame', from_card: 'card-1'}]});
        assert.equal(next.cards[1].title, 'Clip');
        assert.equal(next.cards[1].request.prompt, 'new');
        assert.equal(core.inputSummary(next.cards[1].inputs[0], next.cards), 'From card 1 · Courtyard');
        assert.equal(core.inputSummary({source: 'video_library', id: 'clip-1'}, next.cards), 'Your clip');
        """
    )
