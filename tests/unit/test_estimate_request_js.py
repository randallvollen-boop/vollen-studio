"""Estimate requests deduplicate, reject stale answers, and stop with their screen."""
import subprocess

from tests.unit.test_library_gallery_picker_js import WEB


def run_node(scenario):
    script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const timers = new Map();
let timerId = 0;
const window = {StudioMac: {api: {estimateQuery: q => q.engine}},
  setTimeout(fn) { timers.set(++timerId, fn); return timerId; },
  clearTimeout(id) { timers.delete(id); }};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {window, console});
const flush = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
const fire = () => { const pending = [...timers.values()]; timers.clear(); pending.forEach(fn => fn()); };
function setup(delay = 0) {
  const waiting = [], applied = [];
  const helper = window.StudioMac.ui.estimateRequest({delay,
    load: query => new Promise((resolve, reject) => waiting.push({query, resolve, reject})),
    apply: answer => applied.push(answer)});
  return {helper, waiting, applied};
}
(async () => {
""" + scenario + "\nconsole.log('DONE');\n})().catch(e => { console.error(e); process.exitCode = 1; });"
    result = subprocess.run(["node", "-e", script, str(WEB / "components.js")],
                            text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_deduplication_out_of_order_and_aba():
    run_node(r"""
const {helper, waiting, applied} = setup();
helper.request({engine: 'A', ignored: 1});
assert.equal(helper.request({engine: 'A', ignored: 2}), false);
helper.request({engine: 'B'});
helper.request({engine: 'A'});
assert.equal(waiting.length, 3);
waiting[2].resolve(3); await flush();
waiting[1].resolve(2); waiting[0].resolve(1); await flush();
assert.deepEqual(applied, [3]);
helper.request({engine: 'A'});
assert.equal(waiting.length, 3);
""")


def test_debounce_invalidates_immediately_and_disposal_is_permanent():
    run_node(r"""
const {helper, waiting, applied} = setup(300);
helper.request({engine: 'A'}); fire();
helper.request({engine: 'B'});
waiting[0].resolve(1); await flush();
assert.deepEqual(applied, []);
helper.request({engine: 'C'}); fire();
assert.deepEqual(waiting.map(w => w.query.engine), ['A', 'C']);
helper.request({engine: 'D'});
helper.dispose(); fire();
waiting[1].resolve(2); await flush();
assert.equal(helper.request({engine: 'E'}), false);
assert.equal(waiting.length, 2);
assert.deepEqual(applied, []);
""")


def test_clearing_and_instances_are_independent():
    run_node(r"""
const one = setup(), two = setup();
one.helper.request({engine: 'A'}); two.helper.request({engine: 'A'});
assert.equal(one.helper.request(null), true);
one.waiting[0].resolve(1); two.waiting[0].resolve(2); await flush();
assert.deepEqual(one.applied, []); assert.deepEqual(two.applied, [2]);
one.helper.request({engine: 'A'}); one.helper.clear();
one.waiting[1].resolve(3); await flush();
assert.deepEqual(one.applied, []);
""")


def test_failed_answers_retry_on_change_not_repaint():
    run_node(r"""
for (const rejects of [false, true]) {
  let calls = 0, paints = 0;
  const helper = window.StudioMac.ui.estimateRequest({
    load: () => { calls++; return rejects ? Promise.reject(Error('offline')) : Promise.resolve(null); },
    apply: answer => { paints++; assert.equal(answer, null); helper.request({engine: 'A'}); }
  });
  helper.request({engine: 'A'}); await flush();
  assert.equal(calls, 1); assert.equal(paints, 1);
  helper.request({engine: 'A'}); await flush();
  assert.equal(calls, 2); assert.equal(paints, 2);
}
""")
