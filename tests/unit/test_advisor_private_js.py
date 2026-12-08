"""The shared Advisor waits for Send or Skip without a browser confirm."""

import json

import pytest

from tests.unit.test_library_gallery_picker_js import run_node


@pytest.mark.parametrize("choice", ["send", "skip", "close"])
def test_private_picture_choice_repeats_only_the_chosen_request(choice):
    run_node(r"""
document.querySelectorAll = selector => overlay.querySelectorAll(selector);
document.createTextNode = text => { const node = new Node('span'); node.textContent = text; return node; };
window.StudioMac.state = {preferences: () => ({advisor: {enabled: true, ask_each_time: false, level: 'pictures'}})};
const calls = [];
api.post = async (path, payload) => {
  assert.equal(path, '/api/advise');
  calls.push({...payload});
  return calls.length === 1 ? {private_pictures: 2} : {suggestion: 'Better words', notes: []};
};
const improve = ui.advisor.button(() => {});
const details = {references: [{n: 1, role: 'reference', job_id: 'one'}, {n: 2, role: 'reference', job_id: 'two'}]};
const pending = ui.advisor.improve({prompt: 'Original words', details, button: improve});
await tick();
assert.equal(calls.length, 1);
assert.equal(calls[0].include_private, undefined);
assert.ok(testid('advisor-private'));
assert.equal(improve.disabled, true);
if (CHOICE === 'close') await click('sheet-close');
else await click('advisor-private-' + CHOICE);
await pending;
assert.equal(improve.disabled, false);
if (CHOICE === 'close') assert.equal(calls.length, 1);
else {
  assert.equal(calls.length, 2);
  assert.equal(calls[1].include_private, CHOICE === 'send' ? true : undefined);
  assert.equal(calls[1].skip_private, CHOICE === 'skip' ? true : undefined);
  assert.equal(calls[1].details, details);
  assert.equal(calls[1].prompt, 'Original words');
  assert.ok(testid('advisor-diff'));
}
""".replace("CHOICE", json.dumps(choice)))
