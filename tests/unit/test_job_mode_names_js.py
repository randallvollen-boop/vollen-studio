"""Jobs and video choices use the same labels without changing capability ids."""
from tests.unit.test_web_state_js import run_node
from tests.unit.test_now_screens_regressions import run_video_node


def test_job_names_respect_picture_and_video_context():
    run_node(r"""
state.data.bootstrap = {tools: [{id: 'photo-edits', label: 'Photo edits'}], connectors: []};
for (const [id, label] of [['restyle', 'Change with words'], ['motion_ref', 'Copy moves'], ['replace', 'Character swap']]) {
  assert.equal(state.jobModeName(id, 'video'), label);
  assert.equal(state.jobName({tool_id: 'animate', capability: id}), 'Edit video · ' + label);
}
assert.equal(state.jobName({tool_id: 'photo-edits', capability: 'restyle', media_type: 'image'}),
  'Photo edits · Same style');
assert.equal(state.jobModeName('restyle', 'picture'), 'Same style');
assert.equal(state.jobModeName('unknown_mode', 'video'), 'unknown mode');
assert.equal(state.jobModeName(null), '');
""")


def test_mounted_video_choices_match_job_names_and_keep_ids():
    run_video_node('#edit-video', r"""
BOOTSTRAP.connectors[0].capabilities.push(capability('motion_ref', false));
const screen = mountScreen(); await flush();
const modes = screen.controller.readState().modes;
/* Since c8ae10e2 the Agent sees the four choices first, then the modes the
   choices do not cover: a swap of a character is the choice character_swap. */
assert.equal(modes.find(mode => mode.id === 'motion_ref').label, 'Copy moves');
for (const [id, label] of [['restyle', 'Change with words'], ['motion_ref', 'Copy moves'], ['replace', 'Character swap']]) {
  assert.equal(window.StudioMac.state.jobModeName(id, 'video'), label);
}
assert.equal(modes.find(mode => mode.id === 'replace'), undefined);
assert.equal(modes.find(mode => mode.id === 'character_swap').label, 'Character swap');
assert.equal(screen.root.querySelector('[data-testid="animate-mode-restyle"]'), null);
assert.equal(screen.root.querySelector('[data-testid="animate-mode-motion_ref"]').textContent, 'Copy moves');
/* A swap of a character is one of the four choices, not a chip of a mode. */
assert.equal(screen.root.querySelector('[data-testid="animate-mode-replace"]'), null);
    const choice = screen.root.querySelector('[data-testid="animate-choice-character_swap"]');
    assert.ok(choice, 'the swap of a character is one of the four choices');
    assert.ok(choice.textContent.indexOf('Character swap') >= 0);
screen.handle.destroy();
""")
