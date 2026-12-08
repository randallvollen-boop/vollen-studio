"""The pure Recipe card conversions keep screen input order and shapes."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_recipe_card_inputs_keep_order_and_slot_hints() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const card = context.window.StudioMac.recipeCard;
        const inputs = card.cardInputsFrom({
          start_frame: [
            {source: 'job_artifact', id: 'job-1', ordinal: 2, name: 'Opening'},
            {source: 'recipe_card', from_card: 'card-3', media: 'picture'}
          ],
          reference_images: [{source: 'library_asset', id: 'asset-2', label: 'Raven'}]
        }, [{role: 'start_frame'}, {role: 'reference_images'}]);
        assert.deepEqual(JSON.parse(JSON.stringify(inputs)), [
          {role: 'start_frame', source: 'job_artifact', id: 'job-1', slot: 'start_frame', ordinal: 2, label: 'Opening'},
          {role: 'start_frame', from_card: 'card-3', slot: 'start_frame'},
          {role: 'reference_images', source: 'library_asset', id: 'asset-2', slot: 'reference_images', label: 'Raven'}
        ]);
        const refs = card.typedReferences([
          {job_id: 'job-4', ordinal: 1, slot: 'source', label: 'Starting picture'},
          {asset_id: 'asset-5', slot: 'character', label: 'Raven'}
        ], [{index: 1, source: 'recipe_card', from_card: 'card-2', slot: 'extra'}]);
        assert.deepEqual(JSON.parse(JSON.stringify(refs)), [
          {role: 'reference_image', source: 'job_artifact', id: 'job-4', slot: 'source', ordinal: 1, label: 'Starting picture'},
          {role: 'reference_image', from_card: 'card-2', slot: 'extra'},
          {role: 'reference_image', source: 'library_asset', id: 'asset-5', slot: 'character', label: 'Raven'}
        ]);
        """
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "recipe-card.js")],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr + result.stdout
