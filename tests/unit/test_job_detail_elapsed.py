"""A job that is over shows how long it ran, and the number stays put."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_a_finished_job_stops_counting() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}}}, Date: Date};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const elapsedOf = context.window.StudioMac.jobDetail.elapsedOf;
        const start = '2026-11-25T22:30:06+00:00';
        const end = '2026-11-25T22:30:22+00:00';
        for (const state of ['completed', 'failed', 'cancelled']) {
          assert.equal(elapsedOf({state, created_at: start, started_at: start, completed_at: end}), 16);
        }
        // Never started: from the ask to the end.
        assert.equal(elapsedOf({state: 'failed', created_at: '2026-11-25T22:09:19+00:00',
          started_at: null, completed_at: '2026-11-25T22:09:31+00:00'}), 12);
        // No completed_at: the last change ends it.
        assert.equal(elapsedOf({state: 'cancelled', created_at: start, updated_at: end}), 16);
        // A running job still counts.
        const recent = new Date(Date.now() - 5000).toISOString();
        const running = elapsedOf({state: 'running', created_at: recent, started_at: recent});
        assert.ok(running >= 4 && running <= 7);
        """
    )
    subprocess.run(
        ["node", "-e", script, str(WEB / "job-detail.js")],
        check=True,
        text=True,
        capture_output=True,
    )
