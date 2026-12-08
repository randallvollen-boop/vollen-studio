"""Picture provenance stays visible without offering a generation handoff."""

import json

import pytest

from test_fix_spot_js import run_node


@pytest.mark.parametrize("tool, connector, reusable", [
    ("upscale", "browser_import", False),
    ("quick", "local", True),
    ("animate", "browser_import", True),
])
def test_gallery_provenance_and_reuse(tool, connector, reusable):
    recipe = {
        "tool_id": tool, "connector_id": connector,
        "capability": "upscale" if tool == "animate" else "t2i",
        "prompt": "Upscaled on this Mac · Balanced (WebSR gan-s) 2x",
        "engine_id": "balanced", "source": "import",
    }
    run_node(["state.js", "agent-seam.js", "gallery.js"], """
        const openSheet = uiBase.openSheet;
        uiBase.openSheet = (options) => {
          dockActions.push(options.dock || []);
          return openSheet(options);
        };
        const recipe = RECIPE;
        answers['/api/jobs/g1'] = aJob('g1', 'completed', [anImage('ga1')]);
        answers['/api/jobs/g1/recipe'] = recipe;
        S.state.setHandoff({intent: 'open-job', jobId: 'g1'});
        mount('#gallery');
        await settle();
        click(document.querySelector('[data-testid="gallery-info"]'));
        await settle();
        nothingBroke();
        const actions = dockActions[dockActions.length - 1];
        const reuse = actions.find((item) => item.testid === 'gallery-use-recipe');
        assert.equal(Boolean(reuse), REUSABLE);
        const provenance = document.querySelector('[data-testid="gallery-recipe-prompt"]');
        assert.ok(provenance);
        assert.equal(provenance.value, recipe.prompt);
        if (!REUSABLE) {
          const edit = actions.find((item) => item.testid === 'gallery-edit-picture');
          assert.ok(edit);
          edit.onClick();
          assert.deepEqual(plain(S.state.peekHandoff()), {intent: 'gallery-source', jobId: 'g1'});
        } else {
          reuse.onClick();
          assert.equal(S.state.peekHandoff().intent, 'recipe');
        }
        nothingBroke();
    """.replace("RECIPE", json.dumps(recipe)).replace("REUSABLE", json.dumps(reusable)))
