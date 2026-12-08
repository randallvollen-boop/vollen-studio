"""The table of the outcomes follows the bootstrap: it is read again when
the bootstrap is fetched again.

The browser must not keep a copy of the table of its own: the studio
publishes it with the bootstrap, and a table that was fetched again is
the table of now.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

STATE = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "state.js"

HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

/* The studio answers the bootstrap with the payload it is given. */
let payload = {connectors: [], outcomes: []};
let asked = 0;
const context = {window: {StudioMac: {api: {
  get: function (path) {
    asked += 1;
    assert.equal(path, '/api/bootstrap');
    return Promise.resolve(payload);
  }
}}}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const state = context.window.StudioMac.state;
"""


def run_node(assertions: str) -> None:
    """Load the shared web state with a fake studio, then assert."""

    script = (
        HARNESS
        + "(async () => {\n"
        + textwrap.dedent(assertions)
        + "\nconsole.log('DONE');\n})().catch((e) => { console.error(e); process.exit(1); });"
    )
    result = subprocess.run(
        ["node", "-e", script, str(STATE)],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_table_is_empty_before_the_studio_has_answered() -> None:
    """Nothing is known before the bootstrap has come."""

    run_node(
        """
        assert.equal(state.outcomes().length, 0);
        assert.equal(JSON.stringify(state.outcomes()), '[]');
        """
    )


def test_the_table_follows_the_load_and_the_reload() -> None:
    """The table of the payload is the table of now, and it is read again."""

    run_node(
        """
        const first = [{id: 'one', name: 'One'}];
        payload = {connectors: [], outcomes: first};
        await state.load();
        assert.equal(JSON.stringify(state.outcomes()), JSON.stringify(first));

        /* The table is not asked for again: it is read out of the
           bootstrap that is here. */
        const before = asked;
        state.outcomes();
        state.outcomes();
        assert.equal(asked, before, 'the table is not fetched again');

        const second = [{id: 'two', name: 'Two'}];
        payload = {connectors: [], outcomes: second};
        await state.reload();
        assert.equal(JSON.stringify(state.outcomes()), JSON.stringify(second));
        """
    )


def test_the_table_is_empty_when_the_studio_sends_none() -> None:
    """A payload without outcomes says nothing about outcomes."""

    run_node(
        """
        payload = {connectors: []};
        await state.load();
        assert.equal(state.outcomes().length, 0);
        payload = {connectors: [], outcomes: {id: 'one'}};
        await state.reload();
        assert.equal(state.outcomes().length, 0, 'only a list is a table');
        """
    )
