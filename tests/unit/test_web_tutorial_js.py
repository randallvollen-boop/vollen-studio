"""Executable unit coverage for the first-run tutorial: the pure helpers.

The screen itself is checked in the browser: these are the parts that
are pure, so that a step that counts the wrong library is caught here
and not by an operator whose step never says it is done.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


TUTORIAL = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "tutorial.js"

SOURCE = TUTORIAL.read_text(encoding="utf-8")


def run_node(assertions: str) -> None:
    """Load the tutorial without a DOM, then run JavaScript assertions."""

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const tutorial = context.window.StudioMac.tutorial;
        const screen = context.window.StudioMac.screens['#tutorial'];
        """
    ) + assertions
    subprocess.run(
        ["node", "-e", script, str(TUTORIAL)],
        check=True,
        text=True,
        capture_output=True,
    )


def test_the_tutorial_is_a_screen_of_its_own() -> None:
    run_node(
        """
        assert.equal(typeof screen, 'object');
        assert.equal(screen.title, 'First-run tutorial');
        assert.equal(typeof screen.mount, 'function');
        """
    )


def test_the_step_of_the_address_is_clamped_to_the_tutorial() -> None:
    run_node(
        """
        assert.equal(tutorial.stepOf('#tutorial?step=3'), 3);
        assert.equal(tutorial.stepOf('#tutorial'), 0);
        assert.equal(tutorial.stepOf('#tutorial?step=two'), 0);
        assert.equal(tutorial.clampStep(0), 1);
        assert.equal(tutorial.clampStep(9), 8);
        assert.equal(tutorial.clampStep('x'), 1);
        assert.equal(tutorial.clampStep(4), 4);
        """
    )


def test_every_step_names_a_library_of_this_mac() -> None:
    """No step counts a thing the Mac does not publish."""

    run_node(
        """
        const steps = tutorial.STEPS;
        assert.equal(steps.length, 8);
        steps.forEach((step, index) => {
          assert.equal(step.id, index + 1);
          assert.ok(step.title);
          assert.ok(step.what);
          assert.ok(step.control);
          assert.ok(step.where);
          assert.ok(step.screen.route);
        });
        assert.equal(steps[steps.length - 1].count, '');
        """
    )


def test_the_counts_of_the_libraries_are_read_from_the_summary() -> None:
    run_node(
        """
        const counts = tutorial.countsFrom({items: [
          {kind: 'character', count: 2, word_count: 0},
          {kind: 'pose', count: 3, word_count: 4},
          {kind: 'expression', count: 12, word_count: 0},
          {kind: 'prompts', count: 1, word_count: 0}
        ]});
        assert.equal(counts.character, 2);
        assert.equal(counts.pose, 3);
        assert.equal(counts.words, 4);
        assert.equal(counts.expression, 12);
        assert.equal(counts.prompts, 1);
        /* The helper lives in a VM realm, so compare its own keys rather
           than the host-realm Object prototype (Node 25 distinguishes
           those prototypes in deepStrictEqual). */
        assert.equal(Object.keys(tutorial.countsFrom(null)).length, 0);
        """
    )


def test_a_step_is_done_when_its_library_holds_one_more() -> None:
    run_node(
        """
        const step = tutorial.stepById(2);
        const counts = {character: 1};
        const baseline = {character: 1};
        assert.equal(tutorial.stepDone(step, counts, baseline, [], false), false);
        counts.character = 2;
        assert.equal(tutorial.stepDone(step, counts, baseline, [], false), true);
        /* A skipped step is a done step. */
        assert.equal(tutorial.stepDone(step, counts, baseline, [2], false), true);
        /* A library that was not counted is not done. */
        assert.equal(tutorial.stepDone(step, {}, baseline, [], false), false);
        """
    )


def test_the_last_step_is_done_when_a_job_was_made() -> None:
    run_node(
        """
        const last = tutorial.stepById(8);
        assert.equal(tutorial.stepDone(last, {}, {}, [], false), false);
        assert.equal(tutorial.stepDone(last, {}, {}, [], true), true);
        """
    )


def test_a_job_is_new_when_it_was_made_after_the_step_began() -> None:
    run_node(
        """
        assert.equal(
          tutorial.madeAfter('2026-01-02T00:00:00.000Z', '2026-01-01T00:00:00.000Z'),
          true);
        assert.equal(
          tutorial.madeAfter('2026-01-01T00:00:00.000Z', '2026-01-02T00:00:00.000Z'),
          false);
        assert.equal(tutorial.madeAfter('', '2026-01-01T00:00:00.000Z'), false);
        """
    )


def test_a_service_that_is_off_or_has_no_key_may_not_be_used() -> None:
    run_node(
        """
        const off = {id: 'a', kind: 'api', enabled: false, state: 'active',
          key_present: true};
        assert.equal(tutorial.usableConnector(off), false);
        const noKey = {id: 'b', kind: 'api', enabled: true, state: 'active',
          key_present: false};
        assert.equal(tutorial.usableConnector(noKey), false);
        const down = {id: 'c', kind: 'api', enabled: true, state: 'down',
          configured: true, key_present: true};
        assert.equal(tutorial.usableConnector(down), false);
        const local = {id: 'd', kind: 'local', enabled: true, state: 'down',
          configured: true};
        assert.equal(tutorial.usableConnector(local), false);
        const browser = {id: 'e', kind: 'browser', enabled: true,
          state: 'active', configured: true};
        assert.equal(tutorial.usableConnector(browser), false);
        const notConfigured = {id: 'f', kind: 'api', enabled: true,
          state: 'active', configured: false, key_present: true};
        assert.equal(tutorial.usableConnector(notConfigured), false);
        """
    )


def test_the_tutorial_asks_the_mac_and_nothing_else() -> None:
    """The tutorial reads the libraries and the preferences, and no more."""

    assert "/api/preferences" in SOURCE
    assert "/api/libraries/summary" in SOURCE
    assert "/api/jobs?limit=1" in SOURCE
    assert "'/api/settings'" not in SOURCE
    assert "local_comfy" not in SOURCE
    assert "comfy" not in SOURCE.lower()


def test_the_tutorial_uses_the_routes_of_this_product() -> None:
    assert "#tutorial?step=" in SOURCE
    assert "#prompts" in SOURCE
    assert "#gallery" in SOURCE
    assert "#libraries?tab=expression" in SOURCE
    assert "#libraries?tab=pose&view=words" in SOURCE
    assert "#create" in SOURCE


def test_the_tutorial_makes_no_picture_of_its_own() -> None:
    """The tutorial sends the operator to the screens; it does not work
    for them."""

    assert "'/api/jobs'" not in SOURCE
    assert "save-to-assets" not in SOURCE
    assert "/api/pose-maker" not in SOURCE
    assert "/api/presets" not in SOURCE
