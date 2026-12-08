"""Mounted Animate coverage for the local browser upscale flavor."""

from __future__ import annotations

import subprocess

from tests.unit.test_now_screens_regressions import VIDEO_HARNESS, WEB


# The harness's find() knows only [data-testid] and a bare tag. The Video
# page also asks for classes: the workspace panel (History, where the
# finished clips land) is found by one. This finder reads them too, the
# way tests/unit/test_video_page_js.py does for the same page.
FIND_ANY = r"""
function findAny(root, selector) {
  const m = selector.match(/^([a-z0-9-]*)((?:\.[A-Za-z0-9_-]+)*)(?:\[([a-z-]+)(?:=["']?([^"'\]]*)["']?)?\])?$/i);
  if (!m) throw new Error('selector the harness cannot read: ' + selector);
  const tag = m[1].toUpperCase();
  const classes = m[2].split('.').filter(Boolean);
  const found = [];
  const walk = (node) => node.childNodes.forEach((child) => {
    const has = (name) => child.className.split(/\s+/).includes(name);
    const attr = m[3] ? child.getAttribute(m[3]) : null;
    if ((!tag || child.tagName === tag) && classes.every(has) &&
        (!m[3] || (attr !== null && (m[4] === undefined || attr === m[4])))) found.push(child);
    walk(child);
  });
  walk(root);
  return found;
}
"""


def run_video_node(route: str, assertions: str) -> None:
    """Mount a screen in the video harness, with a DOM that reads classes."""

    harness = VIDEO_HARNESS.replace(
        "function find(root, selector) {",
        "function find(root, selector) {\n  if (!/^\\[data-testid=[^\\]]*\\]$/.test(selector) && /[.\\[]/.test(selector)) return findAny(root, selector);",
        1) + FIND_ANY
    assert "findAny" in harness, "the harness no longer has the finder to patch"
    script = (harness + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "animate.js"), route],
        text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_import_helper_carries_selected_clip_identity():
    run_video_node(
        "#edit-video",
        r"""
        let sent = null;
        window.StudioMac.api.upload = (...args) => { sent = args; return Promise.resolve({job_id: 'saved'}); };
        const signal = new AbortController().signal;
        const blob = {type: 'video/mp4'};
        const job = await window.StudioMac.ui.importDerived(blob, 'browser-upscale-clip', 'parent', {
          sourceArtifactId: 'second-clip', mode: 'best', signal
        });
        assert.equal(job.job_id, 'saved');
        assert.equal(sent[0], '/api/jobs/import');
        assert.equal(sent[1], blob);
        assert.equal(sent[2]['X-Studio-Parent-Job'], 'parent');
        assert.equal(sent[2]['X-Studio-Source-Artifact'], 'second-clip');
        assert.equal(sent[3].signal, signal);
        """,
    )


def test_upscale_exposes_the_local_flavor_and_balanced_default() -> None:
    run_video_node(
        "#edit-video",
        r"""
        BOOTSTRAP.connectors.push({
          id: 'browser_upscale', label: 'Browser', kind: 'browser', state: 'active',
          enabled: true, configured: true, privacy_class: 'local_only', capabilities: [{
            id: 'upscale', prompt_required: false, min_refs: 1,
            inputs: [{role: 'source_video', media_kind: 'video', required: true, max_count: 1}],
            engines: [
              {id: 'balanced', label: 'Balanced', flavor: 'On this Mac', proven: true},
              {id: 'best', label: 'Best', flavor: 'On this Mac', proven: true}
            ]
          }]
        });
        const screen = mountScreen(); await flush();
        await screen.controller.setMode('upscale'); await flush();
        const chips = screen.root.querySelectorAll('[data-testid="animate-flavor"]');
        assert.equal(chips.length, 1);
        assert.equal(chips[0].textContent, 'On this Mac');
        assert.equal(screen.controller.readState().controls.quality.value, 'balanced');
        """,
    )


def test_local_upscale_keeps_its_original_mode_and_parent_until_import() -> None:
    run_video_node(
        "#edit-video",
        r"""
        BOOTSTRAP.connectors.push({
          id: 'browser_upscale', label: 'Browser', kind: 'browser', state: 'active',
          enabled: true, configured: true, privacy_class: 'local_only', capabilities: [{
            id: 'upscale', prompt_required: false, min_refs: 1,
            inputs: [{role: 'source_video', media_kind: 'video', required: true, max_count: 1}],
            engines: [
              {id: 'balanced', label: 'Balanced', flavor: 'On this Mac', proven: true},
              {id: 'best', label: 'Best', flavor: 'On this Mac', proven: true}
            ]
          }]
        });
        const fetched = deferred();
        const rendered = deferred();
        const imports = [];
        const modes = [];
        let onProgress = null;
        window.fetch = () => fetched.promise;
        window.StudioMac.upscaleWebSR = {upscaleClip(source, options) {
          modes.push(options.mode); onProgress = options.onProgress; return rendered.promise;
        }};
        window.StudioMac.ui.importDerived = (...args) => {
          imports.push(args);
          return Promise.resolve({job_id: 'local-finished', artifacts: [{artifact_id: 'out', url: '/out.mp4'}]});
        };
        const screen = mountScreen(); await flush();
        /* The workspace shows History, where the finished clips land. */
        screen.root.querySelector('[data-testid="video-workspace-history"]').click(); await flush();
        await screen.controller.setMode('upscale');
        const get = window.StudioMac.api.get;
        window.StudioMac.api.get = (path, options) => path === '/api/jobs/job-a'
          ? Promise.resolve({job_id: 'job-a', artifacts: [{artifact_id: 'source-a'}]})
          : get(path, options);
        await screen.controller.pickInput('source_video', {job_id: 'job-a', media_type: 'video'});
        const making = screen.root.querySelector('[data-testid="animate-make"]').click(); await flush();
        await screen.controller.pickInput('source_video', {source: 'library', id: 'video-b', kind: 'video'});
        await screen.controller.setControl('quality', 'best');
        fetched.resolve({ok: true, blob: () => Promise.resolve({kind: 'clip'})});
        await flush();
        assert.deepEqual(modes, ['balanced']);
        const progressNode = screen.root.querySelector('[data-testid="animate-browser-progress"]');
        onProgress({message: 'Frame 2 of 3 · Keep this page open'});
        assert.equal(screen.root.querySelector('[data-testid="animate-browser-progress"]'), progressNode);
        assert.equal(progressNode.textContent, 'Frame 2 of 3 · Keep this page open');
        rendered.resolve({blob: {kind: 'upscaled'}, mode: 'balanced'});
        await making; await flush();
        assert.equal(imports.length, 1);
        assert.equal(imports[0][2], 'job-a');
        assert.equal(imports[0][3].sourceVideoId, '');
        assert.equal(imports[0][3].sourceArtifactId, 'source-a');
        assert.equal(imports[0][3].mode, 'balanced');
        assert.equal(screen.root.querySelectorAll('[data-testid="animate-result"]').length, 1);
        /* The card is the clip that was just imported. */
        assert.equal(screen.root.querySelectorAll('[data-testid="animate-result"]')[0]
          .getAttribute('data-job-id'), 'local-finished');
        /* The workspace reads its History again, so the clip is in it. */
        assert.ok(calls.get.filter((call) => call.path.indexOf('/api/jobs?view=pictures') === 0).length >= 2,
          calls.get.map((call) => call.path).join('|'));
        assert.deepEqual(saved(), []);
        assert.equal(calls.post.filter((call) => call.path === '/api/jobs').length, 0);
        assert.equal(calls.get.some((call) => call.path.indexOf('/api/jobs/') === 0), false);
        window.StudioMac.upscaleWebSR.upscaleClip = async () => ({blob: {}, mode: 'best'});
        await screen.root.querySelector('[data-testid="animate-make"]').click(); await flush();
        assert.equal(imports.length, 2);
        assert.equal(imports[1][2], '');
        assert.equal(imports[1][3].sourceVideoId, 'video-b');
        """,
    )


def test_local_upscale_stop_and_destroy_ignore_late_completion() -> None:
    run_video_node(
        "#edit-video",
        r"""
        BOOTSTRAP.connectors.push({
          id: 'browser_upscale', label: 'Browser', kind: 'browser', state: 'active',
          enabled: true, configured: true, privacy_class: 'local_only', capabilities: [{
            id: 'upscale', prompt_required: false, min_refs: 1,
            inputs: [{role: 'source_video', media_kind: 'video', required: true, max_count: 1}],
            engines: [{id: 'balanced', label: 'Balanced', flavor: 'On this Mac', proven: true}]
          }]
        });
        const rendered = deferred();
        let imported = 0;
        window.fetch = () => Promise.resolve({ok: true, blob: () => Promise.resolve({kind: 'clip'})});
        window.StudioMac.upscaleWebSR = {upscaleClip() { return rendered.promise; }};
        window.StudioMac.ui.importDerived = () => { imported += 1; return Promise.resolve({job_id: 'unexpected'}); };
        const screen = mountScreen(); await flush();
        await screen.controller.setMode('upscale');
        await screen.controller.pickInput('source_video', {source: 'library', id: 'video-a', kind: 'video'});
        const making = screen.root.querySelector('[data-testid="animate-make"]').click(); await flush();
        screen.root.querySelector('[data-testid="animate-browser-stop"]').click();
        rendered.resolve({blob: {kind: 'late'}, mode: 'balanced'});
        await making; await flush();
        assert.equal(imported, 0);
        const second = deferred();
        window.StudioMac.upscaleWebSR.upscaleClip = () => second.promise;
        const retry = screen.root.querySelector('[data-testid="animate-make"]').click(); await flush();
        screen.handle.destroy();
        second.resolve({blob: {kind: 'late-again'}, mode: 'balanced'});
        await retry; await flush();
        assert.equal(imported, 0);
        assert.deepEqual(saved(), []);
        """,
    )


def test_upscale_keeps_topaz_grouping_and_blocks_browser_recipe_cards() -> None:
    run_video_node(
        "#edit-video",
        r"""
        BOOTSTRAP.connectors.push({
          id: 'browser_upscale', label: 'Browser', kind: 'browser', state: 'active',
          enabled: true, configured: true, privacy_class: 'local_only', capabilities: [{
            id: 'upscale', prompt_required: false, min_refs: 1,
            inputs: [{role: 'source_video', media_kind: 'video', required: true, max_count: 1}],
            engines: [{id: 'balanced', label: 'Balanced', flavor: 'On this Mac', proven: true}]
          }]
        });
        BOOTSTRAP.connectors.push({
          id: 'venice', label: 'Venice', kind: 'cloud', state: 'active', enabled: true,
          configured: true, capabilities: [{id: 'upscale', prompt_required: false, min_refs: 1,
            inputs: [{role: 'source_video', media_kind: 'video', required: true, max_count: 1}],
            engines: [{id: 'topaz', label: 'Topaz 2x', flavor: 'Topaz', proven: true}]}]
        });
        const screen = mountScreen(); await flush();
        await screen.controller.setMode('upscale'); await flush();
        const labels = screen.root.querySelector('[data-testid="animate-flavor"]').textContent;
        assert.equal(labels.includes('On this Mac'), true);
        assert.equal(labels.includes('Topaz · Venice'), true);
        assert.equal(screen.controller.readState().controls.quality.value, 'balanced');
        assert.throws(() => screen.controller.exportCard(), /Keep this page open/);
        const state = screen.controller.readState();
        assert.equal(state.ready, false);
        assert.ok(state.missing.length > 0);
        assert.ok(state.controls.service.choices.every((choice) => !choice.id.startsWith('browser_upscale')));
        const choice = await screen.controller.setControl('service', 'browser_upscale|On this Mac');
        assert.equal(choice.ok, false);
        let started = 0;
        window.fetch = () => { started += 1; throw new Error('Must not fetch'); };
        window.StudioMac.upscaleWebSR = {upscaleClip() { started += 1; }};
        await assert.rejects(screen.controller.make(), /runs in the page/);
        assert.equal(started, 0);
        assert.equal(calls.post.filter((call) => call.path === '/api/jobs').length, 0);
        """,
    )
