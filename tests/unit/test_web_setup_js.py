"""Executable unit coverage for the express setup: the pure helpers.

The screen itself is checked in the browser: these are the parts that
are pure, so that a name the registry changes is caught here and not by
an operator who sees a screen that says nothing works.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


SETUP = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "setup.js"

SOURCE = SETUP.read_text(encoding="utf-8")


def run_node(assertions: str) -> None:
    """Load the walkthrough without a DOM, then run JavaScript assertions."""

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const setup = context.window.StudioMac.setup;
        const screen = context.window.StudioMac.screens['#setup'];
        """
    ) + assertions
    subprocess.run(
        ["node", "-e", script, str(SETUP)],
        check=True,
        text=True,
        capture_output=True,
    )


def test_the_walkthrough_is_a_screen_of_its_own() -> None:
    run_node(
        """
        assert.equal(typeof screen, 'object');
        assert.equal(screen.title, 'Express setup');
        assert.equal(typeof screen.mount, 'function');
        """
    )


def test_the_step_of_the_address_is_clamped_to_the_walkthrough() -> None:
    run_node(
        """
        assert.equal(setup.stepOf('#setup?step=3'), 3);
        assert.equal(setup.stepOf('#setup'), 0);
        assert.equal(setup.stepOf('#setup?step=two'), 0);
        assert.equal(setup.clampStep(0), 1);
        assert.equal(setup.clampStep(9), 5);
        assert.equal(setup.clampStep('x'), 1);
        assert.equal(setup.clampStep(4), 4);
        """
    )


def test_unfinished_progress_cannot_be_skipped_by_the_address() -> None:
    run_node(
        """
        const unfinished = {express_setup: {done: false, current_step: 2}};
        assert.equal(setup.resumeStep(unfinished, '#setup?step=5'), 2);
        const finished = {express_setup: {done: true, current_step: 5}};
        assert.equal(setup.resumeStep(finished, '#setup?step=3'), 3);
        """
    )


def test_the_capability_of_each_job_is_the_name_the_registry_publishes() -> None:
    run_node(
        """
        assert.deepEqual(Array.from(setup.capabilitiesOf('edit')), ['edit']);
        assert.deepEqual(Array.from(setup.capabilitiesOf('video')),
          ['t2v', 'video_generation']);
        assert.deepEqual(Array.from(setup.capabilitiesOf('upscale')),
          ['browser_upscale', 'upscale']);
        assert.deepEqual(Array.from(setup.capabilitiesOf('other')), []);
        """
    )


def test_a_service_that_is_off_or_has_no_key_may_not_be_used() -> None:
    run_node(
        """
        const off = {id: 'a', kind: 'api', enabled: false, state: 'active',
          key_present: true};
        assert.equal(setup.usableConnector(off), false);
        const noKey = {id: 'b', kind: 'api', enabled: true, state: 'active',
          key_present: false};
        assert.equal(setup.usableConnector(noKey), false);
        const down = {id: 'c', kind: 'api', enabled: true, state: 'down',
          key_present: true};
        assert.equal(setup.usableConnector(down), true);
        const ready = {id: 'd', kind: 'api', enabled: true, state: 'active',
          key_present: true};
        assert.equal(setup.usableConnector(ready), true);
        const local = {id: 'e', kind: 'local', enabled: true, state: 'active',
          configured: false};
        assert.equal(setup.usableConnector(local), false);
        const notSetUp = {id: 'f', kind: 'api', enabled: true,
          state: 'not_set_up', key_present: true};
        assert.equal(setup.usableConnector(notSetUp), false);
        """
    )


def test_a_capability_whose_engines_may_not_run_is_no_capability() -> None:
    run_node(
        """
        const spec = {
          id: 'a', kind: 'api', enabled: true, state: 'active',
          key_present: true,
          capabilities: [{id: 'edit', engines: [
            {id: 'edit', unavailable_reason: 'Not proven on this Mac yet'}
          ]}]
        };
        assert.equal(setup.usableCapability(spec, 'edit'), null);
        spec.capabilities[0].engines = [{id: 'edit'}];
        assert.ok(setup.usableCapability(spec, 'edit'));
        assert.equal(setup.usableCapability(spec, 't2i'), null);
        """
    )


def test_the_walkthrough_uses_the_routes_of_this_product() -> None:
    """The walkthrough asks the Mac for what it shows, and nothing else."""

    assert "/api/preferences" in SOURCE
    assert "/api/settings" in SOURCE
    assert "/api/settings/comfy/test" in SOURCE
    assert "/api/settings/runtime" in SOURCE
    assert "/api/settings/services/" in SOURCE
    assert "'/key'" in SOURCE
    assert "'/check'" in SOURCE
    assert "#setup?step=" in SOURCE
    assert "#settings?about=1" in SOURCE


def test_a_key_is_only_sent_to_the_key_route_of_its_service() -> None:
    """The key of a service goes to its own key route, and nowhere else."""

    assert "encodeURIComponent(service.id) + '/key'" in SOURCE
    assert "encodeURIComponent(service.id) + '/check'" in SOURCE
    assert "{key: input.value}" in SOURCE
    assert "input.value = '';" in SOURCE
    assert "localStorage" not in SOURCE


def test_restart_state_comes_from_runtime_and_survives_step_navigation() -> None:
    assert "runtime.restart_required === true" in SOURCE
    assert "setupSession.restartDeferred" in SOURCE
    assert SOURCE.index("await saveStep(model.step)") < SOURCE.index(
        "await ui.restartMac"
    )


def test_the_services_that_carry_a_key_only_wait_folded() -> None:
    """The services the studio may use are shown right away; the ones it
    cannot use yet wait under "More services"."""

    run_node(
        """
        const services = [
          {id: 'one', kind: 'api', needs_key: true, working: true},
          {id: 'two', kind: 'api', needs_key: true, key_only: true, working: false},
          {id: 'three', kind: 'api', needs_key: true, key_only: false, working: true},
          {id: 'four', kind: 'api', needs_key: true, key_only: false, working: false}
        ];
        const piles = setup.splitServices(services);
        assert.deepEqual(Array.from(piles.working, (item) => item.id),
          ['one', 'three']);
        assert.deepEqual(Array.from(piles.waiting, (item) => item.id),
          ['two', 'four']);
        """
    )


def test_the_walkthrough_names_no_service_of_its_own() -> None:
    """The list comes from what the Mac publishes, never from a name."""

    assert "'More services ('" in SOURCE
    for name in ("civitai", "openrouter", "replicate", "elevenlabs"):
        assert name not in SOURCE.lower()


def test_a_comfyui_that_answers_may_be_turned_back_on() -> None:
    """Cloud only must not be a one-way door: a ComfyUI that answers is
    turned on again even when some optional engines still lack files."""
    run_node(
        """
        assert.equal(setup.comfyAnswerUsable({ok: true}), true);
        assert.equal(setup.comfyAnswerUsable({ok: false, code: 'missing_nodes',
          missing: ['Krea-2-Turbo-Q4_K_S-4.27bpw.gguf']}), true);
        assert.equal(setup.comfyAnswerUsable({ok: false, code: 'unreachable'}), false);
        assert.equal(setup.comfyAnswerUsable({ok: false}), false);
        assert.equal(setup.comfyAnswerUsable(null), false);
        """
    )
