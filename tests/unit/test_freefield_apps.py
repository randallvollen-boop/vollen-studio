"""The Freefield apps: shipped, served, and their words filled in."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_the_apps_are_served(client) -> None:
    body = client.get("/api/apps").json()
    assert len(body["photo"]) == 52
    assert len(body["video"]) == 28
    first = body["photo"][0]
    assert {"id", "name", "summary", "inputs", "templates"} <= set(first)


def test_a_job_keeps_its_app_for_reuse(client) -> None:
    from datetime import datetime, timezone

    from studio_mac.models import ConnectorKind, JobState, MediaType
    from studio_mac.repositories import JobRecord

    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(JobRecord(
        job_id="app-job", tool_id="photo-edits", capability="edit", connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL, media_type=MediaType.IMAGE, state=JobState.COMPLETED,
        external_id=None,
        request={"app_id": "fashion-factory", "app_values": {"scene": "in a minimalist loft"}},
        result={}, created_at=now, updated_at=now, completed_at=now, error_code=None,
        error_message=None, parent_job_id=None, privacy="private", offbox_consent_at=None,
    ))
    recipe = client.get("/api/jobs/app-job/recipe").json()
    assert recipe["app_id"] == "fashion-factory"
    assert recipe["app_values"] == {"scene": "in a minimalist loft"}


def test_the_words_of_an_app_are_filled() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const apps = context.window.StudioMac.apps;
        const template = 'The person from <ref_image_0> in the coat from <ref_image_1>, {scene}. {hair} Keep the face. {details}';
        assert.equal(apps.fill(template, {scene: 'on a street', hair: '', details: ''}),
          'The person from the first picture in the coat from the second picture, on a street. Keep the face.');
        assert.equal(apps.fill('A clip of <ref_image_0> {details}', {details: ' waving '}, {single: true}),
          'A clip of the picture waving');
        assert.equal(apps.fill('Start {a} {b} , end {c}.', {}), 'Start, end.');
        const app = {id: 'x', name: 'Night Shift', summary: 'You at work', inputs: [
          {id: 'image', type: 'image'}, {id: 'image2', type: 'image'},
          {id: 'hair', type: 'select', options: [{value: '', label: 'Any'}, {value: 'Short hair.', label: 'Short'}]},
          {id: 'scene', type: 'select', default: 'in a loft', options: [{value: 'in a loft', label: 'Loft'}]},
          {id: 'secs', type: 'slider', default: 5},
          {id: 'details', type: 'textarea'}
        ], templates: [{input: 'details', template: '<ref_image_0> {hair} {scene}.'}]};
        assert.equal(JSON.stringify(apps.defaults(app)), JSON.stringify({hair: '', scene: 'in a loft', secs: '5', details: ''}));
        assert.equal(apps.imageInputs(app).length, 2);
        assert.equal(apps.promptOf(app, apps.defaults(app)), 'the first picture in a loft.');
        assert.equal(apps.search([app, {name: 'Empty', templates: []}], 'night work').length, 1);
        assert.equal(apps.search([app], 'night day').length, 0);
        assert.equal(apps.search([{name: 'Empty', summary: '', templates: []}], '').length, 0);
        """
    )
    subprocess.run(["node", "-e", script, str(WEB / "apps.js")], check=True, text=True, capture_output=True)


def _node(files: list[str], assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        for (const file of process.argv.slice(1)) {
          vm.runInNewContext(fs.readFileSync(file, 'utf8'), context);
        }
        const S = context.window.StudioMac;
        """
    ) + textwrap.dedent(assertions)
    subprocess.run(
        ["node", "-e", script, *[str(WEB / name) for name in files]],
        check=True, text=True, capture_output=True,
    )


def test_photo_edits_asks_for_the_pictures_an_app_needs() -> None:
    _node(
        ["styles.js", "apps.js", "photo-edits.js"],
        """
        const w = S.photoEditsApps;
        const app = {inputs: [
          {id: 'image', type: 'image', label: 'Your photo', required: true},
          {id: 'image2', type: 'image', label: 'Garment photo', required: true},
          {id: 'image3', type: 'image', label: 'Shoes', required: false}
        ]};
        assert.equal(w.appMissing(app, []), 'Add the garment photo.');
        assert.equal(w.appMissing(app, [{jobId: 'g'}]), '');
        assert.equal(w.appMissing({inputs: [{id: 'image', type: 'image', required: true}]}, []), '');
        assert.equal(JSON.stringify(w.appReferences({jobId: 'src', artifactId: 'second'},
          [{jobId: 'g', artifactId: 'garment'}, null, {jobId: 's'}])),
          JSON.stringify([{job_id: 'src', artifact_id: 'second'},
            {job_id: 'g', artifact_id: 'garment'}, {job_id: 's'}]));
        assert.ok(S.screens['#photo-edits']);
        """,
    )


def test_animate_picks_the_nearest_clip_length() -> None:
    _node(
        ["styles.js", "animate.js"],
        """
        const near = S.animate.nearestDuration;
        assert.equal(near([4, 6, 8, 10], 5), 4);
        assert.equal(near([4, 6, 8, 10], 7.2), 8);
        assert.equal(near([4, 6, 8, 10], 30), 10);
        assert.equal(near([6], NaN), 6);
        assert.equal(near([], 5), undefined);
        """,
    )


def test_every_shipped_app_fills_without_leftover_fields() -> None:
    import json

    path = WEB.parent / "vendor" / "freefield_recipes.json"
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const apps = context.window.StudioMac.apps;
        const data = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
        let filled = 0;
        for (const kind of ['photo', 'video']) {
          for (const app of data[kind]) {
            if (!apps.usable(app)) continue;
            const words = apps.promptOf(app, apps.defaults(app), {single: kind === 'video'});
            assert.ok(words.length > 0, app.id);
            assert.ok(!/[{}<>]/.test(words), app.id + ': ' + words);
            assert.ok(!/  /.test(words), app.id);
            filled += 1;
          }
        }
        assert.equal(filled, 66);
        """
    )
    assert json.loads(path.read_text())["source"]
    subprocess.run(
        ["node", "-e", script, str(WEB / "apps.js"), str(path)],
        check=True, text=True, capture_output=True,
    )
