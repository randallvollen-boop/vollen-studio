"""Executable coverage for the retained Muse cut-out service."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


CUTOUT = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "cutout.js"


def run_node(assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const cutout = context.window.StudioMac.cutout;
        """
    ) + assertions
    subprocess.run(["node", "-e", script, str(CUTOUT)], check=True, text=True, capture_output=True)


def test_one_cutout_service_needs_no_run_on_row_and_is_selected() -> None:
    run_node(
        """
        const muse = {id: 'meta_muse', label: 'Muse (Meta)'};
        assert.equal(cutout.showsRunOn([muse]), false);
        assert.equal(cutout.showsRunOn([]), false);
        assert.equal(cutout.chooseService([muse], '', () => false).id, 'meta_muse');
        assert.equal(cutout.chooseService([], '', () => false), null);
        """
    )
