"""Mounted behavior coverage for the browser picture upscale screen."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

PAGE_HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const deferred = () => {
  const box = {};
  box.promise = new Promise((resolve, reject) => { box.resolve = resolve; box.reject = reject; });
  return box;
};
function node(tag, text) {
  const item = {tagName: String(tag).toUpperCase(), childNodes: [], parentNode: null,
    attributes: {}, listeners: {}, disabled: false, ownText: text || '', className: '',
    appendChild(child) { if (child.parentNode) child.parentNode.removeChild(child); child.parentNode = item; item.childNodes.push(child); return child; },
    removeChild(child) { item.childNodes.splice(item.childNodes.indexOf(child), 1); child.parentNode = null; return child; },
    setAttribute(name, value) { item.attributes[name] = String(value); },
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(item.attributes, name) ? item.attributes[name] : null; },
    removeAttribute(name) { delete item.attributes[name]; },
    addEventListener(name, fn) { (item.listeners[name] || (item.listeners[name] = [])).push(fn); },
    click() { if (!item.disabled) (item.listeners.click || []).forEach((fn) => fn({target: item})); },
    querySelectorAll(selector) { return all(item, selector); },
    querySelector(selector) { return all(item, selector)[0] || null; }
  };
  Object.defineProperty(item, 'textContent', {get() { return item.ownText + item.childNodes.map((child) => child.textContent).join(''); }, set(value) { item.childNodes = []; item.ownText = String(value || ''); }});
  item.classList = {add() {}};
  return item;
}
function all(root, selector) {
  const match = selector.match(/data-testid=["']([^"']+)/);
  const tag = selector.match(/^[a-z]+/i);
  const found = [];
  const walk = (item) => item.childNodes.forEach((child) => {
    if ((!match || child.getAttribute('data-testid') === match[1]) && (!tag || child.tagName === tag[0].toUpperCase())) found.push(child);
    walk(child);
  });
  walk(root);
  return found;
}
const fetches = [];
const renders = [];
const saves = [];
const revoked = [];
let pick = null;
let sliders = 0;
let destroyed = 0;
let registered = null;
let galleryOpened = 0;
const host = {
  el: (tag, className, text) => node(tag, text),
  button: (className, label, action) => { const button = node('button', label); button.addEventListener('click', action); return button; },
  jobUrl: (id) => '/picture/' + id,
  picker: (options) => { pick = options.onPick; return {node: node('div'), destroy() {}}; },
  beforeAfter: {create(options) { const box = node('div', options.before + '|' + options.after); sliders += 1; return {node: box, destroy() { destroyed += 1; if (box.parentNode) box.parentNode.removeChild(box); }}; }},
  saveDerived(options) { const call = Object.assign(deferred(), {options}); saves.push(call); return call.promise; },
  openGallery() { galleryOpened++; },
  share() {},
  registerTool(tool) { registered = tool; }
};
const document = {createElement: (tag) => { const item = node(tag); item.click = () => {}; return item; }};
const window = {document, AbortController, URL: {createObjectURL() { return 'blob:' + (sliders + 1); }, revokeObjectURL(url) { revoked.push(url); }},
  fetch(url) { const call = Object.assign(deferred(), {url}); fetches.push(call); return call.promise; },
  createImageBitmap() { return Promise.resolve({close() {}}); },
  StudioMac: {upscaleHost: host, api: {messageOf(error) { return error.message; }}, upscaleWebSR: {
    modeInfo(mode) { return {label: mode, networkName: mode}; },
    upscalePicture(bitmap, options) { const call = Object.assign(deferred(), {options}); renders.push(call); return call.promise; }
  }}};
window.window = window;
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {window, console, AbortController});
const flush = async () => { for (let index = 0; index < 5; index += 1) await new Promise((resolve) => setTimeout(resolve, 0)); };
"""


def run_page(scenario: str) -> None:
    script = (
        PAGE_HARNESS
        + "\n(async () => {\n"
        + textwrap.dedent(scenario)
        + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });"
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "upscale-quick.js")],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_picture_runs_are_owned_by_their_source_and_replace_the_preview() -> None:
    run_page(
        """
        const root = registered.render();
        const run = root.querySelector('[data-testid="upscale-run"]');
        const stop = root.querySelector('[data-testid="upscale-stop"]');
        const best = root.querySelector('[data-testid="upscale-mode-best"]');
        const save = () => root.querySelectorAll('button').filter((item) => item.textContent === 'Save to Gallery')[0] || root.querySelectorAll('button').filter((item) => item.textContent === 'Open Gallery')[0];
        pick({job_id: 'one'}); run.click();
        fetches[0].resolve({ok: true, blob: () => Promise.resolve({})}); await flush();
        assert.equal(renders[0].options.mode, 'balanced');
        pick({job_id: 'two'});
        renders[0].resolve({blob: {id: 'old'}, width: 20, height: 20, mode: 'balanced'}); await flush();
        assert.equal(sliders, 0);
        assert.equal(save().disabled, true);
        best.click(); run.click();
        fetches[1].resolve({ok: true, blob: () => Promise.resolve({})}); await flush();
        assert.equal(renders[1].options.mode, 'best');
        renders[1].resolve({blob: {id: 'two'}, width: 40, height: 40, mode: 'best'}); await flush();
        assert.equal(sliders, 1);
        save().click(); save().click();
        assert.equal(saves.length, 1);
        assert.equal(saves[0].options.parentId, 'two');
        assert.equal(saves[0].options.mode, 'best');
        pick({job_id: 'three'});
        saves[0].resolve({job_id: 'late-save'}); await flush();
        assert.equal(destroyed, 1);
        assert.equal(root.textContent.includes('Saved to Gallery.'), false);
        run.click();
        fetches[2].resolve({ok: true, blob: () => Promise.resolve({})}); await flush();
        renders[2].resolve({blob: {id: 'three'}, width: 60, height: 60, mode: 'best'}); await flush();
        assert.equal(sliders, 2);
        pick({job_id: 'four'}); run.click();
        fetches[3].resolve({ok: true, blob: () => Promise.resolve({})}); await flush();
        stop.click();
        renders[3].resolve({blob: {id: 'stopped'}, width: 80, height: 80, mode: 'best'}); await flush();
        assert.equal(sliders, 2);
        run.click();
        fetches[4].resolve({ok: true, blob: () => Promise.resolve({})}); await flush();
        renders[4].resolve({blob: {id: 'retry'}, width: 80, height: 80, mode: 'best'}); await flush();
        assert.equal(sliders, 3);
        save().click(); stop.click();
        saves[1].reject(Object.assign(new Error('stopped'), {name: 'AbortError'})); await flush();
        assert.equal(run.disabled, false); assert.equal(save().disabled, false);
        save().click(); saves[2].resolve({job_id: 'finished'}); await flush();
        assert.equal(save().textContent, 'Open Gallery');
        save().click(); assert.equal(galleryOpened, 1); assert.equal(saves.length, 3);
        registered.leave();
        const afterLeave = root.textContent;
        pick({job_id: 'late-picker'});
        assert.equal(root.textContent, afterLeave);
        assert.equal(revoked.length >= 3, true);
        """
    )


def test_stopping_a_pending_engine_restores_picture_controls():
    run_page(
        """
        let signal = null;
        window.StudioMac.upscaleWebSR.upscalePicture = (bitmap, options) => new Promise((resolve, reject) => {
          signal = options.signal;
          signal.addEventListener('abort', () => reject(Object.assign(new Error('stopped'), {name: 'AbortError'})));
        });
        const root = registered.render();
        const run = root.querySelector('[data-testid="upscale-run"]');
        const stop = root.querySelector('[data-testid="upscale-stop"]');
        pick({job_id: 'picture'}); run.click();
        fetches[0].resolve({ok: true, blob: () => Promise.resolve({})}); await flush();
        assert.equal(run.disabled, true);
        stop.click(); await flush();
        assert.equal(signal.aborted, true);
        assert.equal(run.disabled, false);
        assert.equal(stop.disabled, true);
        run.click();
        assert.equal(fetches.length, 2);
        """
    )


def test_a_large_picture_is_saved_with_its_parent_and_mode() -> None:
    run_page(
        """
        const root = registered.render();
        const run = root.querySelector('[data-testid="upscale-run"]');
        const button = (label) => root.querySelectorAll('button').filter((item) => item.textContent === label)[0];
        pick({job_id: 'big'}); run.click();
        fetches[0].resolve({ok: true, blob: () => Promise.resolve({})}); await flush();
        renders[0].resolve({blob: {id: 'big', size: 30 * 1024 * 1024}, width: 40, height: 40, mode: 'best'}); await flush();
        assert.equal(root.textContent.includes('too large'), false, 'the picture is not refused for its size');
        assert.equal(button('Save to Gallery').disabled, false, 'a 30 MiB picture may be saved');
        button('Save to Gallery').click();
        assert.equal(saves.length, 1, 'the save was sent to the Gallery');
        assert.equal(saves[0].options.blob.size, 30 * 1024 * 1024);
        assert.equal(saves[0].options.parentId, 'big');
        assert.equal(saves[0].options.mode, 'best');
        saves[0].reject(new Error('the Gallery is full')); await flush();
        assert.equal(root.textContent.includes('the Gallery is full'), true, 'an ordinary save error is shown');
        """
    )
