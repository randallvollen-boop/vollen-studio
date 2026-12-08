"""Executable unit coverage for the pure shared web-component helpers."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


COMPONENTS = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "components.js"
SETTINGS = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "settings.js"


def run_node(assertions: str) -> None:
    """Load the browser helper without a DOM, then run JavaScript assertions."""

    script = textwrap.dedent(
        f"""
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {{window: {{}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const group = context.window.StudioMac.ui.groupEngineChoices;
        {assertions}
        """
    )
    subprocess.run(
        ["node", "-e", script, str(COMPONENTS)],
        check=True,
        text=True,
        capture_output=True,
    )


def run_settings_node(assertions: str) -> None:
    """Load the settings screen without a DOM, then run JavaScript assertions."""

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const settings = context.window.StudioMac.settings;
        """
    ) + assertions
    subprocess.run(
        ["node", "-e", script, str(SETTINGS)],
        check=True,
        text=True,
        capture_output=True,
    )


def test_the_moment_of_a_job_is_told_in_the_time_zone_of_the_operator() -> None:
    """The times of the jobs are said in the zone the operator chose."""

    run_node(
        """
        const StudioMac = context.window.StudioMac;
        StudioMac.state = {preferences: () => ({time_zone: 'America/New_York'})};
        assert.equal(StudioMac.fmt.dateTime('2026-11-28T02:14:00Z'),
          'Nov 27, 2026, 9:14 PM EST');
        StudioMac.state = {preferences: () => ({time_zone: 'Europe/London'})};
        assert.match(StudioMac.fmt.dateTime('2026-11-28T02:14:00Z'),
          /^Nov 28, 2026, 2:14 AM (GMT|BST)$/);
        """
    )


def test_a_missing_or_a_broken_time_is_not_told_as_a_moment() -> None:
    """Nothing is shown for a time that is not a time."""

    run_node(
        """
        const StudioMac = context.window.StudioMac;
        StudioMac.state = {preferences: () => ({time_zone: 'America/New_York'})};
        assert.equal(StudioMac.fmt.dateTime(''), '');
        assert.equal(StudioMac.fmt.dateTime(null), '');
        assert.equal(StudioMac.fmt.dateTime('not a moment'), '');
        """
    )


def test_engine_choices_group_in_published_order_and_keep_quality() -> None:
    run_node(
        """
        const choices = [
          {id: 'a-low', label: 'Alpha · Low'},
          {id: 'a-high', label: 'Alpha · High'},
          {id: 'b-high', label: 'Beta · High'},
          {id: 'b-ultra', label: 'Beta · Ultra'},
          {id: 'c-low', label: 'Gamma · Low'}
        ];
        const found = group(choices, 'a-high');
        assert.equal(found.model, 'Alpha');
        assert.equal(found.quality, 'High');
        assert.deepEqual(Array.from(found.models, (item) => item.label),
          ['Alpha', 'Beta', 'Gamma']);
        assert.deepEqual(Array.from(found.models, (item) => item.choice.id),
          ['a-high', 'b-high', 'c-low']);
        assert.deepEqual(Array.from(found.qualities, (item) => item.label),
          ['Low', 'High']);
        """
    )


def test_engine_choices_with_an_unstructured_label_fall_back() -> None:
    run_node(
        """
        assert.equal(group([
          {id: 'a-low', label: 'Alpha · Low'},
          {id: 'plain', label: 'Plain label'}
        ], 'a-low'), null);
        assert.equal(group([
          {id: 'a-low', label: 'Alpha · Low'},
          {id: 'a-high', label: 'Alpha · High'}
        ], 'a-low'), null);
        """
    )


def test_the_services_that_are_ready_come_first() -> None:
    """The services that may be used are shown right away; the ones that
    are not set up, and the ones that carry a key only, wait folded."""

    run_settings_node(
        """
        const services = [
          {id: 'local_comfy', working: true},
          {id: 'ready', working: true},
          {id: 'unready', working: false},
          {id: 'placeholder', key_only: true, working: false}
        ];
        const piles = settings.splitServices(services);
        assert.deepEqual(Array.from(piles.working, (item) => item.id),
          ['ready']);
        assert.deepEqual(Array.from(piles.later, (item) => item.id),
          ['unready', 'placeholder']);
        """
    )


def test_the_video_defaults_summary_names_every_saved_choice() -> None:
    """The Everyday row says the whole default, including sound."""

    run_settings_node(
        """
        const payload = {connectors: [{
          id: 'cloud-a', label: 'Cloud A', kind: 'api', capabilities: [{
            id: 'i2v',
            engines: [{id: 'model-a-high', label: 'Model A · High'}],
            models: [{
              id: 'provider-model-a', engine_id: 'model-a-high',
              durations_s: [4, 8], resolutions: ['480p', '720p'],
              sound_choice: true
            }]
          }]
        }]};
        const summary = settings.videoDefaultsSummary(payload, {
          connector: 'cloud-a', engine: 'model-a-high', mode: 'i2v',
          duration: 8, resolution: '720p', quality: 'provider-model-a',
          sound: true
        });
        assert.equal(summary,
          'Cloud A · Model A · High · From picture · 8 s · 720p · Sound on');
        """
    )


def test_video_defaults_use_only_published_visible_engines() -> None:
    """Provider model metadata cannot put a hidden engine back in the UI."""

    run_settings_node(
        """
        const payload = {connectors: [{
          id: 'cloud-a', kind: 'api', capabilities: [{
            id: 't2v',
            engines: [{id: 'visible', label: 'Visible'}],
            models: [
              {id: 'shown-model', engine_id: 'visible'},
              {id: 'hidden-model', engine_id: 'hidden'}
            ]
          }]
        }]};
        assert.deepEqual(
          Array.from(settings.videoEngines(payload, 'cloud-a', 't2v'), (item) => item.id),
          ['visible']
        );
        const summary = settings.videoDefaultsSummary(payload, {
          connector: 'cloud-a', engine: 'hidden', mode: 't2v',
          quality: 'hidden-model', sound: true
        });
        assert.equal(summary, 'cloud-a · From words');
        """
    )


def test_the_default_of_a_new_picture_does_not_say_this_mac_without_a_comfyui() -> None:
    """A Mac with only a cloud service has no engine of its own: the
    picture starts on the first service that is there."""

    run_settings_node(
        """
        assert.equal(settings.defaultServiceName({connectors: []}, null, null),
          'First available service');
        assert.equal(settings.defaultServiceName(
          {connectors: [{id: 'xai_grok', kind: 'api'}]}, null, null),
          'First available service');
        assert.equal(settings.defaultServiceName(
          {connectors: [{id: 'local_comfy', kind: 'local'}]}, null, null),
          'The engine of this Mac');
        assert.equal(settings.defaultServiceName(
          {connectors: []}, {id: 'grok_image', label: 'Grok Image'}, null),
          'Grok Image');
        """
    )


def test_the_default_of_a_new_picture_is_told_by_the_name_helper() -> None:
    """The text of the row is the name of the service the picture starts
    on, and the name comes from the helper that knows what this Mac
    has."""

    source = SETTINGS.read_text(encoding="utf-8")
    assert "const name = defaultServiceName(payload, engine, service);" in source
    assert "firstServiceName(payload)" in source


def test_the_settings_name_no_service_of_their_own() -> None:
    """The list comes from what the Mac publishes, never from a name."""

    source = SETTINGS.read_text(encoding="utf-8").lower()
    for name in ("civitai", "openrouter", "replicate", "elevenlabs"):
        assert name not in source


def test_unlisted_settings_are_absent_from_the_agent_read_state() -> None:
    source = SETTINGS.read_text(encoding="utf-8")
    allowlist = source.split("const AGENT_SETTINGS =", 1)[1].split(
        "/* ------------------------------------------------------------------ */", 1
    )[0]
    read_state = source.split("function readState()", 1)[1].split(
        "function agentValueAllowed", 1
    )[0]

    assert "delete_everything" not in allowlist
    assert "folder_path" not in allowlist
    assert "agentControls().forEach" in read_state
    assert "controls[control.name]" in read_state
    assert "model.preferences" not in read_state
    assert "model.body" not in read_state


def test_the_refusal_log_is_opened_by_its_own_route() -> None:
    """The button asks the Mac to open the log, and reads nothing of it."""

    source = SETTINGS.read_text(encoding="utf-8")
    assert "/api/settings/refusal-log/open" in source
    assert "refusals.log" not in source


def test_with_clear_empties_the_field_and_tells_the_screen() -> None:
    """Clear empties the box and sends 'input', like typing does."""

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        function node(tag) {
          return {
            tag: tag, children: [], attrs: {}, listeners: {}, className: '',
            appendChild(child) { this.children.push(child); return child; },
            setAttribute(k, v) { this.attrs[k] = String(v); },
            getAttribute(k) { return this.attrs[k] === undefined ? null : this.attrs[k]; },
            addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
            dispatchEvent(event) { (this.listeners[event.type] || []).forEach((fn) => fn(event)); return true; },
            focus() { this.focused = true; }
          };
        }
        const document = {createElement: node, createElementNS: (_ns, tag) => node(tag)};
        class Event { constructor(type) { this.type = type; } }
        const context = {window: {Event: Event}, document: document};
        context.window.document = document;
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const ui = context.window.StudioMac.ui;

        const field = node('textarea');
        field.value = 'a red fox';
        field.setAttribute('data-testid', 'animate-words');
        const seen = [];
        field.addEventListener('input', () => seen.push(field.value));

        const box = ui.withClear(field, {label: 'Clear the words'});
        assert.equal(box.children[0], field);
        const clear = box.children[1].children[0];
        assert.equal(clear.getAttribute('data-testid'), 'animate-words-clear');
        assert.equal(clear.getAttribute('aria-label'), 'Clear the words');

        clear.listeners.click[0]();
        assert.equal(field.value, '');
        assert.deepEqual(seen, ['']);
        assert.equal(field.focused, true);
        """
    )
    subprocess.run(
        ["node", "-e", script, str(COMPONENTS)],
        check=True,
        text=True,
        capture_output=True,
    )
