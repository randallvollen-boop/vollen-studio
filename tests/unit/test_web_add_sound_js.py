"""The Add sound screen submits its selected sources through the real mount."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


SCREEN = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "add-sound.js"


def test_add_sound_screen_uses_gallery_and_uploaded_audio() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const nodes = [];
        function node(tag, cls, text) {
          const item = {tagName: String(tag).toUpperCase(), className: cls || '',
            textContent: text || '', children: [], listeners: {}, attrs: {}, style: {}, hidden: false,
            classList: {toggle: () => {}}, appendChild(child) { this.children.push(child); return child; },
            setAttribute(key, value) { this.attrs[key] = String(value); },
            addEventListener(name, fn) { this.listeners[name] = fn; }};
          nodes.push(item);
          return item;
        }
        function byTestId(id) { return nodes.find((item) => item.attrs['data-testid'] === id); }
        function flush() { return new Promise((resolve) => setImmediate(resolve)); }
        const clip = {job_id: 'clip-job', picked_artifact_id: 'clip-artifact',
          artifacts: [{artifact_id: 'clip-artifact', media_type: 'video', url: '/clip.mp4'}]};
        const gallerySound = {job_id: 'sound-job', picked_artifact_id: 'sound-artifact',
          artifacts: [{artifact_id: 'sound-artifact', media_type: 'audio', url: '/sound.wav'}]};
        const uploaded = {job_id: 'upload-job', artifacts: [
          {artifact_id: 'upload-artifact', media_type: 'audio', url: '/upload.wav'}]};
        const picks = [clip, gallerySound, clip];
        const posts = [];
        const state = {
          load: () => Promise.resolve(), eligible: () => [{id: 'local_ffmpeg'}],
          capability: () => ({engines: [{id: 'ffmpeg'}]}), peekHandoff: () => null,
          takeHandoff: () => null, setHandoff: () => null
        };
        const ui = {
          el: node, clear: (item) => { item.children = []; }, guideButton: () => node('button'),
          dockAction: (label, opts) => { const item = node('button', '', label); item.attrs['data-testid'] = opts.testid; item.listeners.click = opts.onClick; return item; },
          button: (cls, label, fn, opts) => { const item = node('button', cls, label); if (opts && opts.testid) item.attrs['data-testid'] = opts.testid; item.listeners.click = fn; return item; },
          removableChip: (label, fn) => { const item = node('button', '', label); item.listeners.click = fn; return item; },
          pickJob: () => Promise.resolve(picks.shift()), chooseFile: () => Promise.resolve({name: 'own.wav', type: 'audio/wav'}),
          pollJob: () => Promise.resolve({state: 'completed', job_id: 'finished', artifacts: [
            {artifact_id: 'finished-artifact', media_type: 'video', url: '/finished.mp4'}]}),
          toast: () => {}
        };
        const StudioMac = {ui: ui, state: state, screens: {}, api: {
          upload: () => Promise.resolve(uploaded), post: (url, body) => { posts.push([url, body]); return Promise.resolve({job_id: 'job'}); },
          artifactUrl: () => '/artifact', messageOf: (err) => String(err)
        }, router: {reportError: () => {}, go: () => {}}};
        const context = {window: {StudioMac: StudioMac}, setImmediate: setImmediate};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        async function main() {
          const root = node('main');
          StudioMac.screens['#add-sound'].mount(root);
          await flush();
          byTestId('add-sound-clip-gallery').listeners.click();
          await flush();
          byTestId('add-sound-sound-gallery').listeners.click();
          await flush();
          byTestId('add-sound-start').value = '1.5';
          byTestId('add-sound-start').listeners.input();
          byTestId('add-sound-volume').value = '0.8';
          byTestId('add-sound-volume').listeners.input();
          byTestId('add-sound-mix').listeners.click();
          byTestId('add-sound-run').listeners.click();
          await flush();
          await flush();
          assert.deepEqual(JSON.parse(JSON.stringify(posts[0])), ['/api/jobs', {
            tool_id: 'add-sound', connector_id: 'local_ffmpeg', capability: 'add_sound', engine_id: 'ffmpeg',
            inputs: [
              {role: 'source_video', source: 'job_artifact', id: 'clip-job', artifact_id: 'clip-artifact'},
              {role: 'audio', source: 'job_artifact', id: 'sound-job', artifact_id: 'sound-artifact'}
            ], sound_start_s: 1.5, sound_volume: 0.8, sound_mode: 'mix'
          }]);
          byTestId('add-sound-sound-upload').listeners.click();
          await flush();
          byTestId('add-sound-clip-gallery').listeners.click();
          await flush();
          byTestId('add-sound-run').listeners.click();
          await flush();
          await flush();
          assert.equal(posts[1][1].inputs[1].source, 'upload');
          assert.equal(posts[1][1].inputs[1].id, 'upload-job');
          console.log('DONE');
        }
        main().catch((err) => { console.error(err); process.exitCode = 1; });
        """
    )
    completed = subprocess.run(
        ["node", "-e", script, str(SCREEN)], text=True, capture_output=True, check=True
    )
    assert "DONE" in completed.stdout
