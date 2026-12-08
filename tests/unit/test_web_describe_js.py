"""Executable unit coverage for Describe's engine swap.

After the engine is saved, the services are fetched again, so the next
confirm names the new engine and its cost and not the old one.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


DESCRIBE = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "describe.js"


def run_node(assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const describe = context.window.StudioMac.describe;
        const calls = [];
        const api = {patch: async (path, body) => {
          calls.push(['patch', path, JSON.stringify(body)]);
          return {describe: body.describe};
        }};
        """
    ) + assertions
    subprocess.run(
        ["node", "-e", script, str(DESCRIBE)],
        check=True,
        text=True,
        capture_output=True,
    )


def test_a_saved_engine_fetches_the_services_again() -> None:
    run_node(
        """
        const store = {
          setPreferences: () => calls.push(['set']),
          reload: async () => calls.push(['reload'])
        };
        (async () => {
          await describe.storeEngine(api, store, 'xai', 'grok-4.7');
          assert.deepEqual(calls.map((c) => c[0]), ['patch', 'set', 'reload']);
          assert.equal(calls[0][1], '/api/preferences');
          assert.equal(calls[0][2], JSON.stringify({describe: {provider: 'xai', model: 'grok-4.7'}}));
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )


def test_a_failed_fetch_still_keeps_the_saved_engine() -> None:
    run_node(
        """
        const store = {
          setPreferences: () => calls.push(['set']),
          reload: async () => { throw new Error('offline'); }
        };
        (async () => {
          const answer = await describe.storeEngine(api, store, 'xai', 'grok-4.7');
          assert.equal(answer.describe.provider, 'xai');
          assert.deepEqual(calls.map((c) => c[0]), ['patch', 'set']);
        })().catch((err) => { console.error(err); process.exit(1); });
        """
    )
