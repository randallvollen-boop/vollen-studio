"""The Agent panel's loop, end to end in node with a fake screen and a fake
server: it fills the screen, stops at Ready, makes only on "go", never on
a bare "yes", asks consent once, and refuses a screen holding a Private job."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function el(tag, cls, text) {
  const node = {tag, className: cls || '', textContent: text || '', children: [], attrs: {}, value: '',
    listeners: {}, disabled: false,
    classList: {set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); },
      toggle(c, on) { const want = on === undefined ? !this.set.has(c) : on; if (want) this.set.add(c); else this.set.delete(c); return want; },
      contains(c) { return this.set.has(c); }},
    appendChild(child) { this.children.push(child); return child; },
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k]; },
    addEventListener(name, fn) { this.listeners[name] = fn; },
    querySelector() { return null; }, remove() { this.removed = true; }};
  return node;
}
const buttons = [];
const sheets = [];
let consentAnswer = true;
let optionsWait = null;
const ui = {
  el, clear(node) { if (node) node.children = []; },
  button(cls, label, onClick) { const b = el('button', cls, label); b.label = label; b.onClick = onClick; buttons.push(b); return b; },
  iconButton(name, label, onClick) { const b = el('button', '', label); b.label = label; b.onClick = onClick; return b; },
  openSheet(opts) { sheets.push(opts); const dialog = {}; setTimeout(() => opts.actions[consentAnswer ? 1 : 0].onClick(), 0); return {dialog}; },
  closeDialog() {},
  advisor: {options: () => optionsWait || Promise.resolve({providers: [{id: 'xai', short: 'Grok'}],
    agent: {providers: ['xai'], custom_local: false, key_patterns: ['\\\\bsk-[A-Za-z0-9_-]{16,}']}})}
};
const shell = el('div');
const document = {getElementById: (id) => id === 'app-shell' ? shell : null, querySelector: () => null,
  querySelectorAll: () => ({forEach() {}})};
const posts = [];
const gets = [];
const turns = [];
let script = [];
const privateIds = new Set();
const cards = {};
const api = {
  async get(path) {
    gets.push(path);
    const card = /^\\/api\\/cards\\/([^?]+)$/.exec(path);
    if (card) return cards[decodeURIComponent(card[1])] || {state: 'running'};
    const m = /\\/api\\/agent\\/jobs\\/([^?]+)$/.exec(path);
    if (m) { if (privateIds.has(decodeURIComponent(m[1]))) { const e = new Error('nf'); e.status = 404; e.code = 'job_not_found'; throw e; }
      return {job_id: decodeURIComponent(m[1]), state: 'completed', has_result: true, media_type: 'image'}; }
    return {items: []};
  },
  async post(path, body) {
    posts.push(path);
    if (path === '/api/agent/turn') { turns.push(body); return script.shift() || {text: 'Done.', tool_calls: []}; }
    return {};
  },
  codeOf: (e) => e && e.code, messageOf: (e) => String(e && e.message || e)
};
const listeners = {};
const window = {StudioMac: {ui, api, state: {preferences: () => ({agent: {provider: 'xai', model: 'grok-4.20-0309-non-reasoning', auto_make: globalThis.AUTO_MAKE === true, pace: globalThis.PACE}}),
  loadPreferences: () => Promise.resolve({})}, router: {go(route) { mountScreen(route); }}},
  document, setTimeout, clearTimeout, AbortController,
  addEventListener(name, fn) { listeners[name] = fn; }};
window.window = window;
const context = vm.createContext(window);
for (const file of process.argv.slice(1)) vm.runInContext(fs.readFileSync(file, 'utf8'), context);
const S = window.StudioMac;

let makes = 0;
const screen = {words: '', inputs: [], duration: '4', mode: 'free', needPicture: false};
const highlighted = [];
function mountScreen(route) {
  const controller = {
    ready: Promise.resolve(),
    readState() {
      const missing = [];
      if (!screen.words) missing.push('Tell the edit what to change.');
      if (screen.needPicture && !screen.inputs.length) missing.push('Choose the picture to edit.');
      return {route, mode: screen.mode, modes: [{id: 'free', label: 'Describe a change', hint: 'Say what should change'},
          {id: 'style', label: 'Style', hint: 'Cartoon, anime, Picasso…'}],
        controls: {words: {label: 'What to change', kind: 'text', value: screen.words},
          service: {label: 'Run on', kind: 'choice', value: screen.service || 'pictures_elsewhere',
            choices: [{id: 'pictures_elsewhere', label: 'Pictures elsewhere'}, {id: 'xai', label: 'Grok'}]},
          duration: {label: 'Length', kind: 'choice', value: screen.duration,
            choices: [{id: '2', label: '2 s'}, {id: '4', label: '4 s'}]}},
        inputs: {picture: {label: 'The picture', media: 'picture', required: true, max: 1,
          items: screen.inputs.map((id) => ({job_id: id, label: 'picture'}))}},
        missing: missing, ready: !missing.length,
        summary: {service: 'Pictures elsewhere', engine: 'Qwen', estimate: ''}};
    },
    async setMode(id) { screen.mode = id; return {ok: true, state: this.readState()}; },
    async setControl(name, value) {
      if (name === 'duration') {
        // 3 is taken as the nearest length the screen offers; 5 is refused.
        if (String(value) === '3') { screen.duration = '4'; return {ok: true, state: this.readState()}; }
        if (['2', '4'].indexOf(String(value)) < 0) return {ok: false, error: 'No such control.', state: this.readState()};
        screen.duration = String(value); return {ok: true, state: this.readState()};
      }
      if (name === 'service') { screen.service = String(value); return {ok: true, state: this.readState()}; }
      screen.words = String(value); return {ok: true, state: this.readState()};
    },
    async highlight(name) { highlighted.push(name); return {ok: true}; },
    async pickInput(role, job) { screen.inputs = [job.job_id]; return {ok: true, state: this.readState()}; },
    async clearInput() { screen.inputs = []; return {ok: true, state: this.readState()}; },
    async clear() { screen.words = ''; screen.inputs = []; return {ok: true, state: this.readState()}; },
    async make() {
      // A failed Make sends no job, like Create when the server says no.
      if (globalThis.MAKE_FAILS && globalThis.MAKE_FAILS()) return;
      makes += 1;
      S.agentEvents.emit('jobSubmitted', {jobId: 'job' + makes, route, toolId: 'x'});
    }
  };
  S.agentScreens.register(route, controller);
}
S.agentPanel.mount();
const panelNode = shell.children[shell.children.length - 1];
function findInput(node) { if (node.tag === 'textarea') return node; for (const c of node.children) { const f = findInput(c); if (f) return f; } return null; }
const input = findInput(panelNode);
const tick = () => new Promise((r) => setTimeout(r, 20));
async function waitForSettled() {
  let previous = '';
  let stable = 0;
  for (let i = 0; i < 500; i += 1) {
    const current = JSON.stringify({turns: turns.length, posts: posts.length,
      script: script.length, screen, sheets: sheets.length, makes, buttons: buttons.length});
    stable = current === previous ? stable + 1 : 0;
    if (stable >= 5) return;
    previous = current;
    await new Promise((resolve) => setTimeout(resolve, 1));
  }
  throw new Error('Agent did not settle');
}
async function say(text) {
  input.value = text; input.listeners.input();
  buttons.filter((b) => b.label === 'Send').slice(-1)[0].onClick();
  await waitForSettled();
}
"""


def run_node(body: str) -> None:
    script = HARNESS + "(async () => {\n" + textwrap.dedent(body) + "\nconsole.log('DONE');\n})().catch((e) => { console.error(e); process.exit(1); });"
    files = [str(WEB / name) for name in ("agent-seam.js", "agent.js")]
    result = subprocess.run(
        ["node", "-e", script, *files], text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_fills_the_screen_stops_at_ready_and_makes_only_on_go() -> None:
    run_node(
        """
        script = [
          {text: 'I understood: change the sky.', tool_calls: [
            {id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'a night sky'}, error: ''}]},
          {text: 'Ready: press Make, or say go.', tool_calls: []},
          {text: 'Sure.', tool_calls: []}
        ];
        await say('make the sky night');
        assert.equal(screen.words, 'a night sky');
        assert.equal(sheets.length, 1, 'consent asked once');
        assert.ok(sheets[0].body.children[0].textContent.includes('Pictures and clips never do.'));
        assert.equal(turns.length, 2);
        assert.equal(turns[0].consent, true);
        const turnsBefore = turns.length;
        await say('yes');
        assert.equal(makes, 0, 'a bare yes never makes');
        assert.equal(turns.length, turnsBefore + 1, 'a bare yes goes to the model');
        assert.equal(sheets.length, 1, 'no second consent in the same run');
        """
    )


def test_go_presses_make_once_and_sends_nothing() -> None:
    run_node(
        """
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'rain'}, error: ''}]},
          {text: 'Ready.', tool_calls: []}
        ];
        await say('add rain');
        const before = turns.length;
        await say('Go!');
        assert.equal(makes, 1);
        assert.equal(turns.length, before, 'go is never sent to the model');
        await say('go');
        assert.equal(makes, 1, 'not ready again after making: nothing to make');
        """
    )


def test_no_consent_sends_nothing() -> None:
    run_node(
        """
        consentAnswer = false;
        await say('make it anime');
        assert.equal(turns.length, 0);
        """
    )


def test_send_waits_once_for_options_and_keeps_new_draft_without_an_edition() -> None:
    """One pending options check makes one turn and preserves new words."""

    run_node(
        """
        let release;
        optionsWait = new Promise((resolve) => { release = resolve; });
        input.value = 'make the sky night'; input.listeners.input();
        const send = buttons.filter((b) => b.label === 'Send').slice(-1)[0];
        send.onClick();
        send.onClick();
        input.value = 'also keep the stars'; input.listeners.input();
        release({providers: [{id: 'xai', short: 'Grok'}],
          agent: {providers: ['xai'], custom_local: false,
            key_patterns: ['\\\\bsk-[A-Za-z0-9_-]{16,}']}});
        await waitForSettled();
        assert.equal(turns.length, 1, 'the pending Send did not duplicate the turn');
        assert.equal(input.value, 'also keep the stars', 'new draft stays in the composer');

        optionsWait = null;
        input.value = 'make it dawn'; input.listeners.input();
        send.onClick();
        await waitForSettled();
        assert.equal(turns.length, 2, 'normal no-edition send still works');
        assert.equal(input.value, '', 'the submitted draft is cleared');
        """
    )


def test_a_screen_holding_a_private_job_stops_the_run() -> None:
    run_node(
        """
        mountScreen('#photo-edits');
        screen.inputs = ['hush-1'];
        privateIds.add('hush-1');
        script = [{text: '', tool_calls: [{id: 'a', name: 'read_screen', arguments: {}, error: ''}]},
                  {text: 'more', tool_calls: []}];
        const pending = say('change it');
        await tick(); await tick();
        buttons.filter((b) => b.label === 'Keep').slice(-1)[0].onClick();
        await pending;
        for (let i = 0; i < 10; i += 1) await tick();
        assert.equal(turns.length, 1, 'no second turn after the Private picture');
        assert.equal(makes, 0);
        """
    )


def test_a_key_is_never_shown_kept_or_sent() -> None:
    run_node(
        """
        await say('here is my key ' + 's' + 'k-abcdefghijklmnopqrstuv');
        assert.equal(turns.length, 0);
        assert.equal(sheets.length, 0, 'not even the consent sheet');
        const shown = JSON.stringify(panelNode, (k, v) => (k === 'listeners' ? undefined : v));
        assert.ok(!shown.includes('s' + 'k-abcdefghij'), 'the key is not on screen');
        assert.ok(shown.includes('That looks like a key'));
        """
    )


def test_a_private_picture_swapped_in_after_the_first_read_is_caught() -> None:
    run_node(
        """
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''}]},
          {text: 'What should change?', tool_calls: []},
          {text: '', tool_calls: [{id: 'b', name: 'read_screen', arguments: {}, error: ''}]},
          {text: 'should not be asked', tool_calls: []}
        ];
        await say('open photo edits');
        const before = turns.length;
        // The operator swaps in a Private picture by hand.
        screen.inputs = ['hush-2'];
        privateIds.add('hush-2');
        await say('now look again');
        // One turn asked for read_screen; its result is blocked and the run stops:
        // no further turn carries the screen.
        assert.equal(turns.length, before + 1);
        assert.ok(!JSON.stringify(turns).includes('hush-2'), 'the Private id never reaches the model');
        """
    )


def test_a_done_line_shows_where_it_happened_and_changes_nothing() -> None:
    run_node(
        """
        highlighted.length = 0;
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'rain'}, error: ''}]},
          {text: 'Done.', tool_calls: []}
        ];
        await say('add rain');
        const turnsBefore = turns.length;
        const entry = S.agentScreens.current();
        entry.controller.highlight = async (name) => { highlighted.push(name); return {ok: true}; };
        function find(node, pred) { if (pred(node)) return node; for (const c of node.children || []) { const f = find(c, pred); if (f) return f; } return null; }
        const lineNode = find(panelNode, (n) => n.textContent === 'Setting words to rain' && n.listeners && n.listeners.click);
        assert.ok(lineNode, 'the done line is tappable');
        const words = screen.words;
        lineNode.listeners.click();
        for (let i = 0; i < 5; i += 1) await tick();
        assert.deepEqual(highlighted, ['words']);
        assert.equal(screen.words, words, 'a tap never sets a value');
        assert.equal(turns.length, turnsBefore, 'a tap sends nothing to the model');
        """
    )


def test_a_tap_mid_turn_is_ignored() -> None:
    run_node(
        """
        highlighted.length = 0;
        let release;
        const hold = new Promise((r) => { release = r; });
        let calls = 0;
        api.post = async (path, body) => {
          if (path !== '/api/agent/turn') return {};
          turns.push(body); calls += 1;
          if (calls === 1) return {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''}]};
          await hold;   // the second turn is still in flight
          return {text: 'Done.', tool_calls: []};
        };
        const pending = say('open it');
        for (let i = 0; i < 5; i += 1) await tick();
        S.agentScreens.current().controller.highlight = async (n) => { highlighted.push(n); return {ok: true}; };
        function find(node, pred) { if (pred(node)) return node; for (const c of node.children || []) { const f = find(c, pred); if (f) return f; } return null; }
        const lineNode = find(panelNode, (n) => n.textContent === 'Opening Photo edits' && n.listeners && n.listeners.click);
        assert.ok(lineNode);
        lineNode.listeners.click();
        for (let i = 0; i < 5; i += 1) await tick();
        assert.equal(highlighted.length, 0, 'ignored while a turn is active');
        release();
        await pending;
        """
    )


FIND = """
function find(node, pred) { if (pred(node)) return node; for (const c of node.children || []) { const f = find(c, pred); if (f) return f; } return null; }
function findAll(node, pred, out) { out = out || []; if (pred(node)) out.push(node); for (const c of node.children || []) findAll(c, pred, out); return out; }
function card() { return find(panelNode, (n) => n.attrs && n.attrs['data-testid'] === 'agent-job-card'); }
function texts(node) { return findAll(node, (n) => !!n.textContent).map((n) => n.textContent); }
"""


def test_the_watercolor_case_a_false_ready_gets_the_missing_list_then_fills() -> None:
    # The live failure: Style chosen, "I set watercolor" claimed, words empty.
    run_node(
        FIND
        + """
        script = [
          {text: 'I understood: watercolor.', tool_calls: [
            {id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_mode', arguments: {mode: 'style'}, error: ''}]},
          {text: 'Ready: I set watercolor painting. Press Make.', tool_calls: []},
          {text: '', tool_calls: [{id: 'c', name: 'set_control', arguments: {name: 'words', value: 'watercolor painting'}, error: ''}]},
          {text: 'Ready.', tool_calls: []}
        ];
        await say('turn my picture into watercolor');
        assert.equal(turns.length, 4, 'the false Ready gets one note, then the model fills and stops at a real Ready');
        const note = turns[2].messages.filter((m) => m.role === 'user').slice(-1)[0].content;
        assert.ok(note.startsWith('The screen is not ready: Tell the edit what to change. Fill'), note);
        assert.ok(note.endsWith('Fill what you can, or say what only the operator can do.'));
        assert.ok(!texts(panelNode).some((t) => t.startsWith('Ready: I set watercolor')), 'the false Ready is not shown');
        assert.equal(screen.words, 'watercolor painting');
        const status = find(card(), (n) => n.attrs && n.attrs['data-testid'] === 'agent-job-status');
        assert.ok(texts(status).includes('Ready'));
        assert.ok(find(card(), (n) => n.label === 'Make'), 'Make is on the card');
        """
    )


def test_a_model_that_keeps_stopping_gets_two_notes_then_the_card_shows_what_is_missing() -> None:
    run_node(
        FIND
        + """
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''}]},
          {text: 'Ready.', tool_calls: []},
          {text: 'Ready now.', tool_calls: []},
          {text: 'Ready, really.', tool_calls: []},
          {text: 'never asked', tool_calls: []}
        ];
        await say('watercolor');
        assert.equal(turns.length, 4, 'two notes in a row at most, then stop');
        assert.equal(makes, 0);
        assert.ok(!find(card(), (n) => n.label === 'Make'), 'no Make while not ready');
        const status = find(card(), (n) => n.attrs && n.attrs['data-testid'] === 'agent-job-status');
        assert.ok(texts(status).some((t) => t === 'Waiting for: Tell the edit what to change'));
        // A question is never answered with a note.
        script = [{text: 'Which picture or clip should I use?', tool_calls: []}];
        await say('use the last one');
        assert.equal(turns.length, 5);
        """
    )


def test_job_card_rows_point_at_their_field_and_a_missing_input_has_a_button() -> None:
    run_node(
        FIND
        + """
        // The picture becomes required for this test.
        const readState = () => S.agentScreens.current().controller.readState;
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'rain'}, error: ''}]},
          {text: 'Done.', tool_calls: []}
        ];
        await say('add rain');
        const c = card();
        assert.ok(c, 'the job card is shown');
        const rows = findAll(c, (n) => n.attrs && n.attrs['data-testid'] === 'agent-job-row');
        const labels = rows.map((r) => r.children[0].textContent);
        for (const want of ['Mode', 'What to change', 'Length', 'The picture']) assert.ok(labels.includes(want), want);
        const wordsRow = rows.filter((r) => r.children[0].textContent === 'What to change')[0];
        assert.equal(wordsRow.children[1].textContent, 'rain');
        const lengthRow = rows.filter((r) => r.children[0].textContent === 'Length')[0];
        assert.equal(lengthRow.children[1].textContent, '4 s', 'a choice shows its label');
        const before = turns.length;
        wordsRow.listeners.click();
        for (let i = 0; i < 5; i += 1) await tick();
        assert.deepEqual(highlighted, ['words']);
        const choose = find(c, (n) => n.label === 'Choose the picture');
        assert.ok(choose, 'the missing required input has its own button');
        choose.onClick();
        for (let i = 0; i < 5; i += 1) await tick();
        assert.deepEqual(highlighted, ['words', 'picture']);
        assert.equal(screen.words, 'rain', 'a tap never sets a value');
        assert.equal(turns.length, before, 'a tap sends nothing');
        """
    )


def test_asked_versus_set_is_said_on_the_card_and_to_the_model() -> None:
    run_node(
        FIND
        + """
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'a kite'}, error: ''},
            {id: 'c', name: 'set_control', arguments: {name: 'duration', value: '5'}, error: ''},
            {id: 'd', name: 'set_control', arguments: {name: 'duration', value: '4'}, error: ''},
            {id: 'e', name: 'set_control', arguments: {name: 'duration', value: '3'}, error: ''},
            {id: 'f', name: 'set_control', arguments: {name: 'duration', value: '2'}, error: ''}]},
          {text: 'Done.', tool_calls: []}
        ];
        await say('a 5 s kite');
        const t = texts(panelNode);
        assert.ok(t.includes("5 s isn't offered here; set 4 s."), t.join(' | '));
        assert.ok(t.includes("3 s isn't offered here; set 4 s."), 'a read-back that differs is said');
        assert.equal(t.filter((x) => x.includes("isn't offered")).length, 2, 'a value set as asked says nothing');
        const toolMsgs = turns[1].messages.filter((m) => m.role === 'tool').map((m) => JSON.parse(m.content));
        assert.equal(toolMsgs[3].warning, "5 s isn't offered here; set 4 s.", 'the model hears it too');
        """
    )


def test_hand_edits_reach_the_model_on_the_next_turn() -> None:
    run_node(
        FIND
        + """
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'a kite'}, error: ''}]},
          {text: 'Done.', tool_calls: []},
          {text: 'Sure.', tool_calls: []},
          {text: 'Ok.', tool_calls: []}
        ];
        await say('a kite');
        screen.duration = '2';          // the operator changes the length by hand
        await say('make it warmer');
        const last = turns[2].messages.filter((m) => m.role === 'user').slice(-1)[0].content;
        assert.equal(last, 'The operator changed duration to 2 s; keep it.\\nmake it warmer');
        await say('and brighter');      // nothing changed by hand since: no line
        const again = turns[3].messages.filter((m) => m.role === 'user').slice(-1)[0].content;
        assert.equal(again, 'and brighter');
        """
    )


def test_the_agent_picks_a_library_item_by_name() -> None:
    run_node(
        """
        const picked = [];
        const realGet = api.get;
        api.get = async (path) => {
          if (path.startsWith('/api/agent/library?')) return {items: [{id: 'a1', kind: 'character', name: 'Ada'}]};
          if (path === '/api/agent/library/a1') return {id: 'a1', kind: 'character', name: 'Ada'};
          return realGet(path);
        };
        window.StudioMac.router.go = (route) => S.agentScreens.register(route, {
          ready: Promise.resolve(),
          readState: () => ({route, mode: 'i2v', modes: [], controls: {}, inputs: {}, missing: [], ready: false,
            summary: {service: '', engine: '', estimate: ''}}),
          async pickInput(role, item) { picked.push([role, item.source, item.id, item.media_type]);
            return {ok: true, state: this.readState()}; },
          async clear() { return {ok: true, state: this.readState()}; }
        });
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#animate'}, error: ''},
            {id: 'b', name: 'list_library', arguments: {kind: 'character', query: 'ada'}, error: ''},
            {id: 'c', name: 'pick_input', arguments: {role: 'start_frame', library_id: 'a1'}, error: ''}]},
          {text: 'Done.', tool_calls: []}
        ];
        await say('animate Ada waving');
        assert.equal(JSON.stringify(picked), JSON.stringify([['start_frame', 'library', 'a1', 'image']]));
        const sent = JSON.stringify(turns[1].messages);
        assert.ok(sent.includes('Ada'), 'the name reaches the model');
        assert.ok(!sent.includes('/api/'), 'no address reaches the model');
        assert.ok(sheets[0].body.children[0].textContent.includes('the names of your library items'));
        """
    )


def test_modes_carry_their_hint_to_the_model() -> None:
    run_node(
        """
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'read_screen', arguments: {}, error: ''}]},
          {text: 'What should change?', tool_calls: []}
        ];
        await say('watercolor');
        const read = JSON.parse(turns[1].messages.filter((m) => m.role === 'tool')[1].content);
        assert.deepEqual(read.state.modes[1], {id: 'style', label: 'Style', hint: 'Cartoon, anime, Picasso…'});
        """
    )


def test_no_note_once_the_model_said_only_the_operator_can_give_the_input() -> None:
    run_node(
        """
        screen.needPicture = true;
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'watercolor'}, error: ''}]},
          {text: 'Only you can choose the picture.', tool_calls: []},
          {text: 'never asked', tool_calls: []}
        ];
        await say('watercolor');
        assert.equal(turns.length, 2, 'no note when only operator inputs are missing');
        function find(node, pred) { if (pred(node)) return node; for (const c of node.children || []) { const f = find(c, pred); if (f) return f; } return null; }
        assert.ok(find(panelNode, (n) => n.label === 'Choose the picture'), 'the card button takes over');
        """
    )


def test_a_note_still_goes_when_words_are_missing_too() -> None:
    run_node(
        """
        screen.needPicture = true;
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''}]},
          {text: 'Only you can choose the picture.', tool_calls: []},
          {text: '', tool_calls: [{id: 'b', name: 'set_control', arguments: {name: 'words', value: 'watercolor'}, error: ''}]},
          {text: 'Now choose the picture.', tool_calls: []},
          {text: 'never asked', tool_calls: []}
        ];
        await say('watercolor');
        assert.equal(turns.length, 4, 'one note for the words, none for the picture alone');
        assert.equal(screen.words, 'watercolor');
        """
    )


def test_settings_changes_only_on_apply_and_sections_reach_the_model() -> None:
    run_node(
        FIND
        + """
        let applied = [];
        let clears = 0;
        const theme = {value: 'light'};
        function settingsState() {
          return {route: '#settings', mode: null, modes: [],
            sections: [{name: 'appearance', label: 'Appearance', kind: 'set'},
                       {name: 'key_xai_grok', label: 'Grok (xAI)', kind: 'open'}],
            controls: {theme: {label: 'Theme', kind: 'choice', value: theme.value,
              choices: [{id: 'light', label: 'Light'}, {id: 'dark', label: 'Dark'}]}},
            inputs: {}, missing: [], ready: false, summary: {service: '', engine: '', estimate: ''}};
        }
        const opened = [];
        window.StudioMac.router.go = (route) => S.agentScreens.register(route, {
          ready: Promise.resolve(),
          readState: settingsState,
          async propose(name, value) {
            return {ok: true, proposal: {name, label: 'Theme', from: 'Light', to: 'Dark'}, state: settingsState()};
          },
          async apply(name, value) { applied.push([name, value]); theme.value = value; return {ok: true, state: settingsState()}; },
          async openSection(name) { opened.push(name); return {ok: true, state: settingsState()}; },
          async clear() { clears += 1; return {ok: true, state: settingsState()}; }
        });
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#settings'}, error: ''},
            {id: 'b', name: 'read_screen', arguments: {}, error: ''},
            {id: 'c', name: 'open_section', arguments: {name: 'key_xai_grok'}, error: ''},
            {id: 'd', name: 'set_control', arguments: {name: 'theme', value: 'dark'}, error: ''}]},
          {text: 'Apply it when ready.', tool_calls: []},
          {text: 'The change is still waiting for Apply.', tool_calls: []}
        ];
        await say('make it dark and show me where my Grok key goes');
        assert.deepEqual(applied, [], 'nothing applied by the agent');
        assert.deepEqual(opened, ['key_xai_grok']);
        assert.equal(clears, 1, 'proposing closes the open Settings sheet');
        assert.equal(turns.length, 2, 'Settings never gets a not-ready nudge');
        assert.equal(card(), null, 'Settings never gets a job card');
        assert.ok(find(panelNode, (n) => n.attrs && n.attrs['data-testid'] === 'agent-apply-card'));
        assert.ok(!texts(panelNode).some((text) => text.startsWith('Not ready yet:')));
        const sent = JSON.stringify(turns[1].messages);
        assert.ok(sent.includes('key_xai_grok'), 'sections reach the model');
        assert.ok(sent.includes('Proposed. The operator applies it.'));
        await say('please keep it waiting');
        assert.ok(find(panelNode, (n) => n.attrs && n.attrs['data-testid'] === 'agent-apply-card'),
          'the proposal survives a following turn and repaint');
        await say('apply');
        assert.equal(JSON.stringify(applied), JSON.stringify([['theme', 'dark']]));
        await say('apply');
        assert.equal(applied.length, 1, 'a second apply has nothing to apply');
        """
    )


def test_settings_a_claimed_change_with_no_call_gets_a_note_then_proposes() -> None:
    """Seen live: the model said it set the value but only opened Settings."""
    run_node(
        FIND
        + """
        const theme = {value: 'light'};
        function settingsState() {
          return {route: '#settings', mode: null, modes: [], sections: [],
            controls: {theme: {label: 'Theme', kind: 'choice', value: theme.value,
              choices: [{id: 'light', label: 'Light'}, {id: 'dark', label: 'Dark'}]}},
            inputs: {}, missing: [], ready: false, summary: {service: '', engine: '', estimate: ''}};
        }
        window.StudioMac.router.go = (route) => S.agentScreens.register(route, {
          ready: Promise.resolve(),
          readState: settingsState,
          async propose(name, value) {
            return {ok: true, proposal: {name, label: 'Theme', from: 'Light', to: 'Dark'}, state: settingsState()};
          },
          async apply() { return {ok: true, state: settingsState()}; },
          async openSection() { return {ok: true, state: settingsState()}; },
          async clear() { return {ok: true, state: settingsState()}; }
        });
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#settings'}, error: ''}]},
          {text: 'Set theme to dark. Waiting for your Apply.', tool_calls: []},
          {text: '', tool_calls: [{id: 'b', name: 'set_control', arguments: {name: 'theme', value: 'dark'}, error: ''}]},
          {text: 'Proposed: waiting for your Apply. Ready: press Make, or say go.', tool_calls: []}
        ];
        await say('make it dark');
        assert.equal(turns.length, 4, 'one note, then the real call');
        assert.ok(JSON.stringify(turns[2].messages).includes('Nothing was done yet'));
        assert.ok(!texts(panelNode).some((text) => text.startsWith('Set theme to dark')),
          'the false claim is not shown');
        assert.ok(find(panelNode, (n) => n.attrs && n.attrs['data-testid'] === 'agent-apply-card'));
        assert.ok(!texts(panelNode).some((text) => text.includes("isn't offered")),
          'a proposal is not read as asked-versus-set');
        assert.ok(!texts(panelNode).some((text) => text.includes('press Make')), 'Settings has no Make');
        """
    )


def test_clearing_the_panel_never_cancels_a_running_job() -> None:
    run_node(
        """
        script = [{text: 'Opening it.', tool_calls: [
          {id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await say('open photo edits');
        // A job made by hand while the panel holds a conversation.
        S.agentEvents.emit('jobSubmitted', {jobId: 'handmade', route: '#photo-edits', toolId: 'photo-edits'});
        await waitForSettled();
        buttons.filter((b) => b.label === 'Clear').forEach((b) => b.onClick());
        await waitForSettled();
        assert.ok(!posts.some((p) => p.indexOf('/cancel') >= 0), 'Clear must not cancel: ' + posts.join(','));
        """
    )


AUTO = """
globalThis.AUTO_MAKE = true;
// Job polls run fast in tests.
window.setTimeout = (fn, ms) => setTimeout(fn, Math.min(ms, 2));
const fill = (id, words) => ({text: '', tool_calls: [
  {id: id + 'o', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
  {id: id + 'w', name: 'set_control', arguments: {name: 'words', value: words}, error: ''}]});
const setWords = (id, words) => ({text: '', tool_calls: [
  {id, name: 'set_control', arguments: {name: 'words', value: words}, error: ''}]});
const ready = {text: 'Ready.', tool_calls: []};
// Wait until every scripted turn was used, then for the loop to go quiet.
async function sayAll(text) {
  await say(text);
  for (let i = 0; i < 3000 && script.length; i += 1) await new Promise((r) => setTimeout(r, 2));
  await new Promise((r) => setTimeout(r, 100));
  await waitForSettled();
}
"""


def test_auto_make_makes_once_on_ready_and_done_after_the_job_makes_nothing() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), ready, {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        assert.equal(makes, 1);
        assert.equal(script.length, 0, 'the finished job reached the model');
        """)


def test_done_on_a_ready_unmade_screen_is_not_a_make() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        assert.equal(makes, 0, 'only Ready. makes');
        """)


def test_a_run_on_correction_is_never_refused_or_made() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 's1', name: 'set_control', arguments: {name: 'service', value: 'xai'}, error: ''}]},
          {text: '', tool_calls: [{id: 's2', name: 'set_control', arguments: {name: 'service', value: 'pictures_elsewhere'}, error: ''}]},
          ready, {text: 'Done.', tool_calls: []}];
        await sayAll('add rain on the other service');
        assert.equal(screen.service, 'pictures_elsewhere');
        assert.equal(makes, 1, 'one make, on Ready, after the correction');
        assert.ok(!JSON.stringify(turns).includes('Refused'));
        """)


def test_a_then_b_then_a_again_is_not_made_twice() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), ready, setWords('b', 'snow'), ready, setWords('c', 'rain'), ready];
        await sayAll('rain, then snow, then rain');
        assert.equal(makes, 2, 'the second rain is the same prepared screen');
        """)


def test_leaving_a_ready_unmade_screen_is_refused_once_then_allowed() -> None:
    run_node(AUTO + """
        const leave = (id) => ({text: '', tool_calls: [
          {id, name: 'open_screen', arguments: {route: '#animate'}, error: ''},
          {id: id + 'x', name: 'set_control', arguments: {name: 'words', value: 'moving'}, error: ''}]});
        script = [fill('a', 'rain'), leave('l1'), leave('l2')];
        await sayAll('add rain then animate');
        assert.equal(makes, 0, 'nothing is made implicitly');
        const refused = turns[2].messages.filter((m) => m.role === 'tool').map((m) => m.content).join(' ');
        assert.ok(refused.includes('Refused'), refused);
        assert.ok(refused.includes('earlier action'), 'the rest of the turn is not done');
        // The second try opens Animate (the harness shares one screen, so
        // Animate then asks to keep or clear what it holds).
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        const shown = texts(panelNode, []);
        assert.equal(shown.filter((t) => t === 'Opening Animate').length, 1, 'opened once, on the second try');
        """)


def test_a_seventh_make_in_one_request_is_refused() -> None:
    run_node(AUTO + """
        script = [fill('a', 'w0'), ready];
        for (let i = 1; i <= 6; i += 1) script.push(setWords('w' + i, 'w' + i), ready);
        await sayAll('seven pictures');
        assert.equal(makes, 6);
        """)


def test_a_failed_make_is_not_remembered_and_a_retry_makes_it() -> None:
    run_node(AUTO + """
        let fails = 1;
        globalThis.MAKE_FAILS = () => fails-- > 0;
        script = [fill('a', 'rain'), ready];
        await sayAll('add rain');
        assert.equal(makes, 0, 'the first Make failed');
        script = [ready];
        await sayAll('try again');
        assert.equal(makes, 1, 'the same screen is made once it really goes out');
        """)


def test_a_qualified_ready_is_not_a_make() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), {text: 'Ready, but do not make it yet.', tool_calls: []}];
        await sayAll('fill it, do not make it');
        assert.equal(makes, 0);
        """)


def test_a_new_request_may_make_the_same_screen_again() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), ready, {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        script = [ready, {text: 'Done.', tool_calls: []}];
        await sayAll('make another one');
        assert.equal(makes, 2);
        """)


def test_write_recipe_is_refused_once_then_allowed() -> None:
    run_node(AUTO + """
        const recipe = (id) => ({text: '', tool_calls: [
          {id, name: 'write_recipe', arguments: {name: 'r', cards: []}, error: ''}]});
        script = [fill('a', 'rain'), recipe('r1'), recipe('r2')];
        await sayAll('save it as a recipe');
        assert.equal(makes, 0);
        const tools = turns.map((t) => t.messages.filter((m) => m.role === 'tool').map((m) => m.content).join(' ')).join(' ');
        assert.equal((tools.match(/Refused: the screen/g) || []).length >= 1, true);
        assert.ok(posts.indexOf('/api/recipes') >= 0, 'the second try reached the server');
        """)


def test_a_summary_that_ends_in_ready_makes() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), {text: 'I understood: open Photo edits, words rain. Ready.', tool_calls: []},
          {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        assert.equal(makes, 1);
        """)


def test_ready_with_a_read_screen_call_still_makes() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'),
          {text: 'Ready.', tool_calls: [{id: 'r', name: 'read_screen', arguments: {}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        assert.equal(makes, 1);
        """)


def test_done_on_a_ready_unmade_screen_says_nothing_was_made() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        assert.equal(makes, 0);
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(texts(panelNode, []).some((t) => t.indexOf('Nothing was made on') === 0));
        """)


def test_ready_with_a_call_that_leaves_makes_first_and_holds_the_calls() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'),
          {text: 'Ready.', tool_calls: [{id: 'o', name: 'open_screen', arguments: {route: '#animate'}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await sayAll('add rain then animate');
        assert.equal(makes, 1);
        const tools = turns[2].messages.filter((m) => m.role === 'tool').map((m) => m.content).join(' ');
        assert.ok(tools.includes('the studio made the screen you filled'), tools);
        """)


def test_list_jobs_says_which_jobs_this_request_made() -> None:
    run_node(AUTO + """
        script = [{text: '', tool_calls: [{id: 'l', name: 'list_jobs', arguments: {}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await sayAll('animate the picture you just made');
        const tools = turns[1].messages.filter((m) => m.role === 'tool').map((m) => m.content).join(' ');
        assert.ok(tools.includes('None of these was made for this request'), tools);
        """)


def test_a_job_id_sent_as_a_library_id_is_picked_as_the_job() -> None:
    run_node(AUTO + """
        const get = api.get;
        api.get = async (path) => {
          if (path.indexOf('/api/agent/library/') === 0) { const e = new Error('nf'); e.status = 404; throw e; }
          return get(path);
        };
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 'p', name: 'pick_input', arguments: {role: 'picture', library_id: 'job42abcdef'}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await sayAll('use my picture job42abc');
        assert.deepEqual(screen.inputs, ['job42abcdef']);
        """)


def test_a_guessed_job_pick_stops_on_one_question_and_makes_nothing() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 'p', name: 'pick_input', arguments: {role: 'picture', job_id: 'old111111'}, error: ''},
            {id: 'w', name: 'set_control', arguments: {name: 'words', value: 'snow'}, error: ''}]},
          ready];
        await sayAll('animate one of my pictures');
        assert.equal(makes, 0);
        assert.deepEqual(screen.inputs, []);
        assert.equal(screen.words, 'rain', 'the rest of the turn is not done');
        assert.equal(script.length, 1, 'the model is not asked again until the operator answers');
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(texts(panelNode, []).some((t) => t.indexOf('Which picture or clip should I use?') === 0));
        """)


def test_a_job_named_by_its_id_or_made_here_is_picked() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 'p', name: 'pick_input', arguments: {role: 'picture', job_id: 'abcdef1234567890'}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await sayAll('use abcdef12 please');
        assert.deepEqual(screen.inputs, ['abcdef1234567890']);
        script = [ready, {text: '', tool_calls: [{id: 'q', name: 'pick_input', arguments: {role: 'picture', job_id: 'job1'}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await sayAll('make it, then use the result');
        assert.deepEqual(screen.inputs, ['job1'], 'a job made in this conversation');
        """)


def test_a_vague_thing_to_remove_is_asked_about() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 'f', name: 'set_control', arguments: {name: 'find', value: 'something distracting'}, error: ''}]},
          ready];
        await sayAll('clean up something distracting');
        assert.equal(makes, 0);
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(texts(panelNode, []).some((t) => t.indexOf('What should I remove?') === 0));
        """)


def test_a_failed_job_ends_the_run_with_no_retry() -> None:
    run_node(AUTO + """
        const get = api.get;
        api.get = async (path) => {
          if (path.indexOf('/api/agent/jobs/') === 0) return {job_id: 'job1', state: 'failed', code: 'render_failed', message: 'The service stopped.'};
          return get(path);
        };
        script = [fill('a', 'rain'), ready, ready];
        await sayAll('add rain');
        await new Promise((r) => setTimeout(r, 200));
        assert.equal(makes, 1, 'no retry');
        assert.equal(script.length, 1, 'the model is not asked to carry on');
        """)


def test_done_after_a_made_screen_changed_says_nothing() -> None:
    run_node(AUTO + """
        script = [fill('a', 'rain'), ready, setWords('b', 'rain at dusk'), {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        assert.equal(makes, 1);
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(!texts(panelNode, []).some((t) => t.indexOf('Nothing was made on') === 0));
        """)


def test_a_private_named_picture_stops_on_one_clear_line() -> None:
    run_node(AUTO + """
        privateIds.add('priv12345678');
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 'p', name: 'pick_input', arguments: {role: 'picture', job_id: 'priv12345678'}, error: ''}]},
          {text: '', tool_calls: [{id: 'q', name: 'pick_input', arguments: {role: 'picture', job_id: 'priv12345678'}, error: ''}]}];
        await sayAll('animate priv12345678');
        assert.equal(makes, 0);
        assert.equal(script.length, 1, 'no retry');
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(texts(panelNode, []).some((t) => t.indexOf("I can't use that one") === 0));
        """)


def test_slow_pace_holds_each_step_points_at_it_and_stop_ends_the_wait() -> None:
    run_node("""
        globalThis.PACE = 'slow';
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''},
            {id: 'b', name: 'set_control', arguments: {name: 'words', value: 'rain'}, error: ''}]},
          {text: 'Ready: press Make.', tool_calls: []}];
        const started = Date.now();
        input.value = 'add rain'; input.listeners.input();
        buttons.filter((b) => b.label === 'Send').slice(-1)[0].onClick();
        while (script.length && Date.now() - started < 8000) await new Promise((r) => setTimeout(r, 20));
        assert.equal(script.length, 0);
        assert.ok(Date.now() - started >= 3800, 'two steps held about 2 s each');
        assert.ok(highlighted.indexOf('words') >= 0, 'the set control is pointed at');

        // Stop during a hold: the run ends at once and asks the model nothing more.
        script = [
          {text: '', tool_calls: [{id: 'c', name: 'set_control', arguments: {name: 'words', value: 'snow'}, error: ''}]},
          {text: 'never', tool_calls: []}];
        const before = turns.length;
        input.value = 'make it snow'; input.listeners.input();
        buttons.filter((b) => b.label === 'Send').slice(-1)[0].onClick();
        while (turns.length === before) await new Promise((r) => setTimeout(r, 10));
        await new Promise((r) => setTimeout(r, 300));
        const stopAt = Date.now();
        buttons.filter((b) => b.label === 'Stop').slice(-1)[0].onClick();
        await new Promise((r) => setTimeout(r, 2500));
        assert.equal(script.length, 1, 'no turn after Stop');
        assert.ok(Date.now() - stopAt < 3500);
        """)


def test_a_card_becomes_its_finished_job_for_the_next_step() -> None:
    run_node(AUTO + """
        cards['card-1'] = {state: 'completed', job_id: 'job-final'};
        S.agentEvents.emit('jobSubmitted', {cardId: 'card-1', route: '#ref-card', toolId: 'ref-card'});
        for (let i = 0; i < 100; i += 1) await tick();
        assert.ok(gets.includes('/api/cards/card-1'));
        assert.ok(gets.includes('/api/agent/jobs/job-final'));
        const shown = JSON.stringify(panelNode, (k, v) => k === 'listeners' ? undefined : v);
        assert.ok(shown.includes('The card is finished: the job job-final finished.'));
        """)


def test_a_failed_card_ends_the_run() -> None:
    run_node(AUTO + """
        cards['card-fail'] = {state: 'failed', code: 'card_failed', message: 'The card could not be made.'};
        S.agentEvents.emit('jobSubmitted', {cardId: 'card-fail', route: '#ref-card', toolId: 'ref-card'});
        for (let i = 0; i < 100; i += 1) await tick();
        assert.equal(gets.filter((path) => path === '/api/cards/card-fail').length, 1);
        const shown = JSON.stringify(panelNode, (k, v) => k === 'listeners' ? undefined : v);
        assert.ok(shown.includes('The job failed: The card could not be made. Say what to do next.'));
        """)


def test_a_card_is_stopped_through_its_own_door() -> None:
    run_node(AUTO + """
        cards['card-stop'] = {state: 'running'};
        S.agentEvents.emit('jobSubmitted', {cardId: 'card-stop', route: '#ref-card', toolId: 'ref-card'});
        for (let i = 0; i < 100 && !gets.includes('/api/cards/card-stop'); i += 1) await tick();
        buttons.filter((button) => button.label === 'Stop').slice(-1)[0].onClick();
        for (let i = 0; i < 100 && !posts.includes('/api/cards/card-stop/cancel'); i += 1) await tick();
        assert.ok(posts.includes('/api/cards/card-stop/cancel'));
        assert.ok(!posts.includes('/api/jobs/card-stop/cancel'));
        """)


def test_a_short_job_id_is_the_one_job_it_begins() -> None:
    run_node(AUTO + """
        const get = api.get;
        api.get = async (path) => {
          if (path.indexOf('/api/agent/jobs?') === 0) {
            return {items: [{job_id: '2fa2111c00000000000000000000aaaa'}, {job_id: 'ffff0000000000000000000000000000'}]};
          }
          const m = /\/api\/agent\/jobs\/([^?]+)$/.exec(path);
          if (m && m[1].length < 32) { const e = new Error('nf'); e.status = 404; throw e; }
          return get(path);
        };
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 'p', name: 'pick_input', arguments: {role: 'picture', job_id: '2fa2111c'}, error: ''}]},
          {text: 'Done.', tool_calls: []}];
        await sayAll('edit picture 2fa2111c');
        assert.deepEqual(screen.inputs, ['2fa2111c00000000000000000000aaaa']);
        """)


def test_an_unknown_short_id_says_it_cannot_be_found() -> None:
    run_node(AUTO + """
        const get = api.get;
        api.get = async (path) => {
          if (path.indexOf('/api/agent/jobs?') === 0) return {items: []};
          const m = /\/api\/agent\/jobs\/([^?]+)$/.exec(path);
          if (m && m[1].length < 32) { const e = new Error('nf'); e.status = 404; throw e; }
          return get(path);
        };
        script = [fill('a', 'rain'),
          {text: '', tool_calls: [{id: 'p', name: 'pick_input', arguments: {role: 'picture', job_id: 'deadbeef'}, error: ''}]},
          ready];
        await sayAll('edit picture deadbeef');
        assert.equal(makes, 0);
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(texts(panelNode, []).some((t) => t.indexOf("I can't find a job with that id") === 0));
        """)


def test_an_empty_answer_is_asked_again_then_said_never_silent() -> None:
    run_node(AUTO + """
        script = [{text: '', tool_calls: []}, {text: '', tool_calls: []}];
        await sayAll('change the picture so she looks happier');
        assert.equal(turns.length, 2, 'asked once more');
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(texts(panelNode, []).some((t) => t.indexOf('The Agent gave no answer') === 0));
        """)


def test_a_plan_without_action_is_pushed_once_then_said() -> None:
    run_node(AUTO + """
        script = [{text: 'I understood: edit the picture.', tool_calls: []},
                  {text: 'I understood: edit the picture on Photo edits.', tool_calls: []}];
        await sayAll('edit picture 2fa2111c');
        assert.equal(turns.length, 2, 'pushed once to act');
        function texts(n, out) { if (n.textContent) out.push(n.textContent); (n.children || []).forEach((c) => texts(c, out)); return out; }
        assert.ok(texts(panelNode, []).some((t) => t.indexOf('The Agent said what it would do but did not do it') === 0));
        """)


def test_a_plan_then_action_carries_on() -> None:
    run_node(AUTO + """
        script = [{text: 'I understood: add rain.', tool_calls: []}, fill('a', 'rain'), ready, {text: 'Done.', tool_calls: []}];
        await sayAll('add rain');
        assert.equal(makes, 1);
        """)


def test_no_message_goes_over_the_servers_limit() -> None:
    run_node("""
        const out = S.agentCore.nextMessages([{role: 'user', content: 'hi'},
          {role: 'tool', tool_call_id: 't', content: 'x'.repeat(14000)}]);
        assert.ok(out[1].content.length <= 7900, String(out[1].content.length));
        assert.ok(out[1].content.endsWith('[cut: this result was too long]'));
        """)


def test_the_capability_result_stays_small_in_a_full_studio() -> None:
    run_node("""
        const engines = Array.from({length: 21}, (_, i) => ({id: 'e' + i, label: 'Engine ' + i,
          sizes: Array.from({length: 12}, (_, k) => ({width: 512 + k, height: 768, shape: 'portrait', tier: 'large'})),
          durations: [3, 5, 10, 15], maxRefs: 4}));
        const route = (n) => ({service: 'Service ' + n, connectorId: 's' + n, engines: engines, how: 'h'.repeat(300)});
        const task = (id) => ({id, name: id, screen: '#create', available: true, routes: [1,2,3,4,5,6,7].map(route)});
        const raw = {matches: [task('a'), task('b'), task('c')], available: ['x'], menu: Array.from({length: 20}, (_, i) => ({id: 't' + i, available: true}))};
        const body = S.agentCore.toolResult({ok: true, state: {capabilities: raw}}, 'find_capability');
        assert.ok(body.length < 4500, String(body.length));
        """)
