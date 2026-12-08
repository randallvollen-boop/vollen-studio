"""Exercise the real picker functions with an offline DOM and paged API."""
from pathlib import Path
import subprocess

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
class Node {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this.listeners = {}; this.style = {}; this.className = ''; this.hidden = false; this.disabled = false; this._text = ''; }
  get classList() { const n = this; return {
    contains(c) { return n.className.split(/\s+/).includes(c); },
    add(...cs) { n.className = [...new Set([...n.className.split(/\s+/).filter(Boolean), ...cs])].join(' '); },
    remove(c) { n.className = n.className.split(/\s+/).filter(x => x !== c).join(' '); },
    toggle(c, force) { const on = force === undefined ? !this.contains(c) : force; on ? this.add(c) : this.remove(c); return on; }
  }; }
  appendChild(n) { if (n.parentNode) n.remove(); this.children.push(n); n.parentNode = this; return n; }
  insertBefore(n, before) { if (!before) return this.appendChild(n); if (n.parentNode) n.remove(); const i = this.children.indexOf(before); assert.ok(i >= 0); this.children.splice(i, 0, n); n.parentNode = this; return n; }
  removeChild(n) { this.children.splice(this.children.indexOf(n), 1); n.parentNode = null; return n; }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceChildren(...nodes) { this.children.forEach(n => n.parentNode = null); this.children = []; nodes.forEach(n => this.appendChild(n)); }
  get firstChild() { return this.children[0] || null; }
  set innerHTML(s) { assert.equal(s, ''); this.replaceChildren(); }
  set textContent(s) { this._text = String(s); this.replaceChildren(); }
  get textContent() { return this._text + this.children.map(n => n.textContent).join(''); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'class') this.className = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  addEventListener(k, fn) { (this.listeners[k] ||= []).push(fn); }
  fire(k) { if (k === 'click' && this.disabled) return; for (const fn of this.listeners[k] || []) fn({target: this, preventDefault(){}, stopPropagation(){}}); }
  click() { this.fire('click'); }
  showModal() { this.open = true; }
  close() { this.open = false; this.fire('close'); }
  matches(sel) {
    if (sel.includes(',')) return sel.split(',').some(s => this.matches(s.trim()));
    if (sel.startsWith('.')) return sel.slice(1).split('.').every(c => this.classList.contains(c));
    const attr = sel.match(/^\[([^=]+)="([^"]+)"\]$/);
    if (attr) return this.getAttribute(attr[1]) === attr[2];
    return this.tagName.toLowerCase() === sel;
  }
  querySelectorAll(sel) { return this.children.flatMap(n => [...(n.matches(sel) ? [n] : []), ...n.querySelectorAll(sel)]); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
const overlay = new Node('div');
const document = {createElement: tag => new Node(tag), getElementById: id => id === 'overlay-root' ? overlay : null};
const stored = new Map();
const requests = [];
let library = [{asset_id: 'a1', display_name: 'Library one', content_url: '/library/one', kind: 'character'}];
let responder = null;
function job(id, artifacts = ['one'], state = 'completed') { return {job_id: id, state, created_at: '2026-11-27T10:00:00Z', artifacts: artifacts.map(artifact_id => ({artifact_id, media_type: 'image'}))}; }
const api = {
  get: async url => { requests.push(url); if (responder) return responder(url); if (url.startsWith('/api/assets')) return {items: library};
    return url.includes('before=') ? {items: [job('older')], next: null} : {items: [job('newest', ['one','two']), job('busy', ['one'], 'running')], next: 'next/page'}; },
  artifactUrl: (job, artifact, thumb) => '/artifacts/' + job + '/' + artifact + (thumb ? '/thumbnail' : ''),
  messageOf: err => err.message
};
const window = {StudioMac: {api}, document, sessionStorage: {getItem: key => stored.get(key) || null, setItem: (key, value) => stored.set(key, value)}, setTimeout, clearTimeout};
const context = {window, document, console, setTimeout, clearTimeout};
process.argv.slice(1).forEach((file) => vm.runInNewContext(fs.readFileSync(file, 'utf8'), context));
const ui = window.StudioMac.ui;
const tick = async () => { for (let i=0; i<12; i++) await Promise.resolve(); };
const testid = id => overlay.querySelector('[data-testid="' + id + '"]');
const tiles = () => overlay.querySelectorAll('[data-testid="picker-item"]');
const click = async id => { const n = testid(id); assert.ok(n, id); n.click(); await tick(); };
"""


def run_node(body):
    script = HARNESS + "\n(async () => {\n" + body + "\nconsole.log('DONE');\n})().catch(err => {console.error(err); process.exitCode = 1;});"
    answer = subprocess.run(["node", "-e", script, str(WEB / "components.js")], capture_output=True, text=True, timeout=15)
    assert answer.returncode == 0, answer.stderr
    assert "DONE" in answer.stdout


def test_single_picker_switch_pages_tick_and_asset_shape():
    run_node(r"""
const pending = ui.pickAsset('outfit'); await tick();
assert.equal(tiles().length, 1);
const sheet = overlay.children[0];
await click('picker-source-gallery');
assert.equal(overlay.children[0], sheet);
assert.equal(tiles().length, 2);
const box = testid('picker-show-private');
assert.ok(box); box.checked = true; box.fire('change'); await tick();
assert.equal(stored.get('studio-mac.gallery.show-private'), '1');
assert.ok(requests.at(-1).includes('&show_private=1'));
await click('picker-load-more');
assert.equal(tiles().length, 3);
assert.ok(requests.at(-1).includes('&before=next%2Fpage'));
assert.ok(requests.at(-1).includes('&show_private=1'));
tiles()[1].click();
const picked = await pending;
assert.equal(picked.asset_id, 'gallery:newest:two');
assert.equal(picked.kind, 'outfit');
assert.equal(picked.source, 'gallery');
assert.equal(picked.content_url, '/artifacts/newest/two');
assert.ok(picked.display_name);
assert.equal(picked.appearance_note, undefined);
assert.equal(overlay.children.length, 0);
const again = ui.pickAsset('location'); await tick();
assert.equal(tiles().length, 2);
assert.ok(requests.at(-1).startsWith('/api/jobs'));
await click('sheet-close'); assert.equal(await again, null);
""")


def test_empty_library_opens_gallery_and_multiselect_keeps_order_and_limit():
    run_node(r"""
library = [];
const empty = ui.pickAsset('location'); await tick();
assert.equal(tiles().length, 2);
await click('sheet-close'); assert.equal(await empty, null);
library = [{asset_id:'a1', display_name:'Library one', content_url:'/one', kind:'pose'}];
const pending = ui.pickAssets('outfit', {max:2}); await tick();
await click('picker-source-library'); tiles()[0].click();
await click('picker-source-gallery'); tiles()[1].click();
await click('picker-source-library');
assert.ok(tiles()[0].classList.contains('is-on'));
await click('picker-source-gallery');
assert.ok(tiles()[1].classList.contains('is-on'));
tiles()[0].click();
await click('picker-done');
const picked = await pending;
assert.deepEqual(Array.from(picked, a => a.asset_id), ['a1', 'gallery:newest:two']);
""")


def test_unticking_private_removes_old_rows_before_the_reply():
    run_node(r"""
stored.set('studio-mac.gallery.show-private', '1');
library = [];
const pending = ui.pickAsset('character'); await tick();
assert.equal(tiles().length, 2);
let reply;
responder = url => new Promise(resolve => {reply = resolve;});
const box = testid('picker-show-private');
box.checked = false; box.fire('change'); await tick();
assert.equal(tiles().length, 0);
assert.ok(!requests.at(-1).includes('show_private'));
reply({items: [], next: null}); await tick();
assert.equal(tiles().length, 0);
await click('sheet-close'); assert.equal(await pending, null);
""")


def test_stale_gallery_reply_cannot_replace_library():
    run_node(r"""
let resolveGallery;
responder = url => url.startsWith('/api/assets') ? {items:library} : new Promise(resolve => {resolveGallery=resolve;});
const pending = ui.pickAsset('character'); await tick();
await click('picker-source-gallery');
await click('picker-source-library');
resolveGallery({items:[job('late')], next:null}); await tick();
assert.equal(tiles().length, 1);
tiles()[0].click();
assert.equal((await pending).asset_id, 'a1');
""")
