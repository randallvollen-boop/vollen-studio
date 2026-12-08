"""The Agent panel: the pure seam helpers, and the panel itself.

The seam helpers stay safe without a browser. The panel is read in node
with a small DOM of its own: the panel is a few nodes, and they are
read by their test id and by their words.

The panel must say when the provider the operator saved may not be used
here, and it must keep the words of the operator while it says so: the
turn is refused before it is made, and the draft of the operator is
still there when they come back.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def run_node(assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const core = context.window.StudioMac.agentCore;
        """
    ) + assertions
    subprocess.run(
        ["node", "-e", script, str(WEB / "agent.js")],
        check=True,
        text=True,
        capture_output=True,
    )


#: The panel in a small DOM. The studio is a fake one: the options of
#: the Mac are the ones of the test, and every call it makes is kept.
PANEL = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const WEB = process.argv[1];

/* ---- a small DOM --------------------------------------------------------- */

function node(tag) {
  const item = {nodeType: 1, tagName: String(tag).toUpperCase(), childNodes: [],
    parentNode: null, attributes: {}, style: {}, dataset: {}, value: '',
    disabled: false, hidden: false, className: '', listeners: {}, ownText: '',
    appendChild(child) {
      if (child.parentNode) child.parentNode.removeChild(child);
      child.parentNode = item; item.childNodes.push(child); return child;
    },
    removeChild(child) {
      const index = item.childNodes.indexOf(child);
      if (index >= 0) item.childNodes.splice(index, 1);
      child.parentNode = null; return child;
    },
    setAttribute(name, value) { item.attributes[name] = String(value); },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(item.attributes, name)
        ? item.attributes[name] : null;
    },
    hasAttribute(name) { return item.getAttribute(name) !== null; },
    removeAttribute(name) { delete item.attributes[name]; },
    addEventListener(name, fn) {
      (item.listeners[name] || (item.listeners[name] = [])).push(fn);
    },
    removeEventListener() {},
    dispatchEvent(event) {
      (item.listeners[event.type] || []).forEach((fn) => fn.call(item, event));
      /* The event goes up, as it does in a browser. */
      if (event.bubbles !== false && item.parentNode) item.parentNode.dispatchEvent(event);
    },
    click() { item.dispatchEvent({type: 'click', target: item}); },
    focus() {}, blur() {}, setSelectionRange() {},
    querySelector(selector) { return find(item, selector)[0] || null; },
    querySelectorAll(selector) { return find(item, selector); }
  };
  Object.defineProperty(item, 'firstChild', {get() { return item.childNodes[0] || null; }});
  Object.defineProperty(item, 'nextElementSibling', {get() { return null; }});
  Object.defineProperty(item, 'textContent', {
    get() { return item.ownText + item.childNodes.map((child) => child.textContent).join(''); },
    set(value) { item.childNodes = []; item.ownText = String(value || ''); }
  });
  item.classList = {
    add(name) {
      if (!item.className.split(/\s+/).includes(name)) {
        item.className += (item.className ? ' ' : '') + name;
      }
    },
    remove(name) {
      item.className = item.className.split(/\s+/).filter((value) => value !== name).join(' ');
    },
    contains(name) { return item.className.split(/\s+/).includes(name); },
    toggle(name, on) {
      if (on === undefined) {
        if (item.classList.contains(name)) item.classList.remove(name);
        else item.classList.add(name);
        return;
      }
      if (on) item.classList.add(name);
      else item.classList.remove(name);
    }
  };
  return item;
}

/* The nodes that carry a test id, a class or a tag are found by it. */
function find(root, selector) {
  const testid = selector.match(/\[data-testid=["']?([^\]"']+)["']?\]/);
  const cls = selector.match(/\.([a-zA-Z0-9_-]+)/);
  const tag = selector.match(/^[a-zA-Z0-9-]+/);
  const found = [];
  const walk = (item) => item.childNodes.forEach((child) => {
    const testidOk = !testid || child.getAttribute('data-testid') === testid[1];
    const classOk = !cls || child.className.split(/\s+/).includes(cls[1]);
    const tagOk = !tag || child.tagName === tag[0].toUpperCase();
    if (testidOk && classOk && tagOk) found.push(child);
    walk(child);
  });
  walk(root);
  return found;
}

function byId(root, id) {
  let found = null;
  const walk = (item) => item.childNodes.forEach((child) => {
    if (child.id === id || child.getAttribute('id') === id) found = child;
    walk(child);
  });
  walk(root);
  return found;
}

const document = {
  readyState: 'complete',
  body: node('body'),
  documentElement: node('html'),
  activeElement: null,
  title: '',
  createElement: node,
  createElementNS(ns, tag) { return node(tag); },
  getElementById(id) { return byId(document.body, id); },
  querySelector(selector) { return find(document.body, selector)[0] || null; },
  querySelectorAll(selector) { return find(document.body, selector); },
  addEventListener() {}
};

/* ---- the studio ---------------------------------------------------------- */

/* Every call the panel makes, and the sheets it opened. */
const calls = [];
const sheets = [];

/* The error of the turn, when the Mac refuses it. */
let turnError = null;

/* The words the model answers with, and the actions it asks for. The
   actions are asked for once: the model acts, then it answers. */
let replyText = 'Done.';
let replyCalls = [];
/* When the model takes its time: the turn is never answered. */
let holdTurn = false;

const PREFERENCES = {agent: {provider: 'xai', model: 'grok-4.20'}, auto_make: false};

/* The options of a Mac whose Agent may not use the provider the
   operator saved: OpenAI is saved, and xAI is the one that may be
   picked. */
const OPTIONS = {
  providers: [{id: 'xai', label: 'Grok (xAI)', available: true,
    models: [{id: 'grok-4.20', label: 'Grok 4.20'}]}],
  in_effect: {
    advisor: {provider: 'xai', model: ''},
    describe: {provider: 'xai', model: ''},
    agent: {provider: 'openai', model: 'gpt-5.5', label: 'OpenAI',
      allowed_in_edition: false, reason: 'OpenAI is not part of this edition.'}
  },
  agent: {providers: ['xai'], custom_local: false, key_patterns: []}
};

const api = {
  get(path) {
    calls.push(['GET', path]);
    if (path === '/api/preferences') return Promise.resolve(PREFERENCES);
    return Promise.resolve({});
  },
  post(path, body) {
    calls.push(['POST', path, body]);
    if (turnError) return Promise.reject(turnError);
    if (holdTurn) return new Promise(() => {});
    const answer = {text: replyText, tool_calls: replyCalls};
    replyCalls = [];
    return Promise.resolve(answer);
  },
  codeOf: (err) => String((err && err.code) || ''),
  messageOf: (err) => String((err && err.message) || err)
};

function anything() {
  const item = node('div');
  item.dialog = node('dialog');
  item.head = node('div');
  item.body = node('div');
  item.repaint = () => {};
  item.close = () => {};
  return item;
}

const uiBase = {
  el: (tag, className, text) => {
    const item = node(tag);
    item.className = className || '';
    item.ownText = text === undefined || text === null ? '' : String(text);
    return item;
  },
  button: (className, text, onClick) => {
    const item = node('button');
    item.className = className || '';
    item.ownText = text === undefined || text === null ? '' : String(text);
    if (onClick) item.addEventListener('click', onClick);
    return item;
  },
  iconButton: (name, label, onClick) => {
    const item = node('button');
    if (onClick) item.addEventListener('click', onClick);
    return item;
  },
  icon: () => node('span'),
  clear: (item) => { if (item) item.childNodes = []; },
  openDialog: () => anything(),
  closeDialog: () => {},
  openSheet: (options) => {
    /* The sheet keeps the body it was given and the actions of it: the
       test reads the consent of the operator there. */
    const sheet = anything();
    if (options && options.body) sheet.body = options.body;
    sheet.actions = (options && options.actions) || [];
    sheets.push(sheet);
    return sheet;
  },
  advisor: {options: async () => OPTIONS}
};

const ui = new Proxy(uiBase, {
  get(target, name) {
    if (name in target) return target[name];
    return () => anything();
  }
});

const window = {
  document: document,
  location: {hash: '#create'},
  history: {replaceState() {}},
  localStorage: {getItem() { return null; }, setItem() {}, removeItem() {}},
  sessionStorage: {getItem() { return null; }, setItem() {}, removeItem() {}},
  addEventListener() {},
  removeEventListener() {},
  AbortController: AbortController
};
window.window = window;

const context = vm.createContext({
  window, document, console, AbortController, setTimeout, clearTimeout
});

/* The state of the studio comes first: it is the one that says what
   this Mac has. */
vm.runInContext(fs.readFileSync(WEB + '/state.js', 'utf8'), context);
const S = window.StudioMac;
S.ui = ui;
S.api = api;
S.screens = {};
/* The screen the Agent is on. It is null until a tool opens one. */
let screen = null;

/* The studio of the test: the screens the Agent may open are its own
   seam, and the router keeps the place it went to. */
const screenOf = (route) => ({
  route: route,
  controller: {
    ready: Promise.resolve(),
    readState: () => ({route: route, mode: null, modes: [], controls: {}, inputs: {},
      missing: [], ready: false, summary: {}}),
    highlight: () => Promise.resolve()
  }
});

S.router = {
  go(route) { calls.push(['GO', route]); screen = screenOf(route); },
  currentRoute: () => (screen ? screen.route : '#create')
};
S.agentScreens = {current: () => screen};
S.agentEvents = {emit() {}, on() {}};
S.capabilityMap = {tasks: () => [], find: () => ({matches: [], available: [], menu: []})};
S.wording = {this: () => 'this Mac', This: () => 'This Mac'};
S.fmt = {bytes: () => '', ordinal: () => '', eta: () => '', range: () => '',
  clock: () => '', left: () => ''};

vm.runInContext(fs.readFileSync(WEB + '/agent.js', 'utf8'), context);

const appShell = node('div');
appShell.id = 'app-shell';
appShell.setAttribute('id', 'app-shell');
document.body.appendChild(appShell);

const flush = async () => {
  for (let index = 0; index < 12; index += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
};

/* The panel of the Agent, mounted and open. */
async function openPanel() {
  S.agentPanel.mount();
  await flush();
  S.agentPanel.toggle();
  await flush();
  return document.getElementById('app-shell');
}

/* The words of the operator, typed into the panel. */
function say(shell, text) {
  const input = shell.querySelector('textarea');
  assert.ok(input, 'the composer is there');
  input.value = text;
  input.dispatchEvent({type: 'input', target: input});
  return input;
}

/* The Send button of the panel. */
function sendButton(shell) {
  const found = shell.querySelectorAll('button')
    .filter((one) => one.textContent === 'Send')[0];
  assert.ok(found, 'the Send button is there');
  return found;
}

/* The provider of the Agent is one this Mac may use. */
function allowProvider() {
  OPTIONS.in_effect.agent.provider = 'xai';
  OPTIONS.in_effect.agent.label = 'Grok (xAI)';
  OPTIONS.in_effect.agent.allowed_in_edition = true;
  OPTIONS.in_effect.agent.reason = '';
}

/* The turns the panel asked for. */
function turns() {
  return calls.filter((call) => call[1] === '/api/agent/turn');
}

/* A key in the composer. It says whether the key was swallowed. */
function press(input, options) {
  const opts = options || {};
  let prevented = false;
  input.dispatchEvent({type: 'keydown', key: opts.key || 'Enter', shiftKey: !!opts.shiftKey,
    metaKey: !!opts.metaKey, ctrlKey: !!opts.ctrlKey, isComposing: !!opts.isComposing,
    target: input, preventDefault() { prevented = true; }});
  return prevented;
}

/* The consent of the operator, the first time the Agent runs. */
async function agree() {
  await flush();
  const sheet = sheets[sheets.length - 1];
  assert.ok(sheet, 'the sheet of the consent is there');
  const ok = sheet.actions.filter((one) => one.textContent === 'Agree')[0];
  assert.ok(ok, 'the operator may agree');
  ok.click();
  await flush();
}

/* The lines of the conversation, of the kind asked for. */
function linesOf(shell, kind) {
  return shell.querySelectorAll('div')
    .filter((one) => one.className.indexOf('agent-line--' + kind) >= 0);
}

/* The screens the panel went to. */
function wentTo(route) {
  return calls.filter((call) => call[0] === 'GO' && call[1] === route);
}
"""


def run_panel(assertions: str) -> None:
    """Read the panel with a fake studio, then run JavaScript assertions."""

    script = (
        PANEL
        + "(async () => {\n"
        + textwrap.dedent(assertions)
        + "\nconsole.log('DONE');\n})().catch((error) => { console.error(error); process.exit(1); });"
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB)],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_go_words_need_the_whole_message() -> None:
    run_node(
        """
        ['go', 'Go!', ' make it. ', 'yes, make it!!'].forEach((value) => {
          assert.equal(core.isGoWord(value), true);
        });
        ['yes', 'go ahead', 'go now please', '', 'make it now'].forEach((value) => {
          assert.equal(core.isGoWord(value), false);
        });
        """
    )


def test_can_go_needs_the_prepared_screen_and_ready_state() -> None:
    run_node(
        """
        const run = {phase: 'ready', preparedRoute: '#animate'};
        assert.equal(core.canGo(run, {ready: true}, '#animate'), true);
        assert.equal(core.canGo(run, {ready: false}, '#animate'), false);
        assert.equal(core.canGo(run, {ready: true}, '#photo-edits'), false);
        assert.equal(core.canGo({phase: 'working', preparedRoute: '#animate'}, {ready: true}, '#animate'), false);
        """
    )


def test_ready_card_and_tool_result_only_expose_the_seam_shape() -> None:
    run_node(
        """
        const screen = {
          route: '#animate', mode: 'words',
          modes: [{id: 'words', label: 'From words'}],
          controls: {
            words: {label: 'Words', kind: 'text', value: 'x'.repeat(200)},
            quality: {label: 'Quality', kind: 'choice', value: 'high', choices: [{id: 'high', label: 'High'}]}
          },
          inputs: {picture: {label: 'Picture', media: 'picture', required: false, max: 1,
            items: [{job_id: 'job-1', label: 'A picture'}]}},
          missing: [], ready: true,
          summary: {service: 'xAI', engine: 'Grok', estimate: 'about a minute'},
          secret: 'never', url: 'https://example.test/nope'
        };
        const card = core.readyCard(screen);
        assert.deepEqual(JSON.parse(JSON.stringify(card.slice(0, 4))), [
          {label: 'Screen', value: '#animate'}, {label: 'Mode', value: 'From words'},
          {label: 'Service', value: 'xAI'}, {label: 'Engine', value: 'Grok'}
        ]);
        assert.equal(card.filter((row) => row.label === 'Words')[0].value.length, 160);
        assert.equal(JSON.stringify(core.redactCheckIds(screen)), JSON.stringify(['job-1']));
        const result = JSON.parse(core.toolResult({ok: true, state: screen}));
        assert.equal(result.state.secret, undefined);
        assert.equal(result.state.url, undefined);
        assert.equal(JSON.stringify(result).includes('https://'), false);
        assert.equal(result.state.summary.estimate, 'about a minute');
        const emptyEstimate = JSON.parse(core.toolResult({ok: true, state: Object.assign({}, screen,
          {summary: {service: 'xAI', engine: 'Grok', estimate: ''}})}));
        assert.equal('estimate' in emptyEstimate.state.summary, false);
        """
    )


def test_old_read_results_are_pruned_before_new_ones() -> None:
    run_node(
        """
        const history = [
          {role: 'assistant', content: '', tool_calls: [{id: 'old', name: 'read_screen', arguments: {}}]},
          {role: 'tool', tool_call_id: 'old', content: 'a'.repeat(400)},
          {role: 'assistant', content: '', tool_calls: [{id: 'new', name: 'list_jobs', arguments: {}}]},
          {role: 'tool', tool_call_id: 'new', content: 'b'.repeat(400)}
        ];
        const pruned = core.nextMessages(history, 750);
        assert.equal(pruned[1].content, '(older result removed)');
        assert.equal(pruned[3].content, 'b'.repeat(400));
        assert.ok(JSON.stringify(pruned).length <= 750);
        """
    )


def test_tool_results_and_history_stay_within_the_turn_limits() -> None:
    run_node(
        """
        const screen = {route: '#animate', mode: 'words', ready: false, missing: [],
          controls: {quality: {label: 'Quality', kind: 'choice', value: 'one',
            choices: Array.from({length: 100}, (_, index) => ({id: String(index), label: 'x'.repeat(160)}))}},
          inputs: {}, summary: {service: 'Pictures elsewhere', engine: 'Edit'}};
        const mutation = JSON.parse(core.toolResult({ok: true, state: screen}, 'set_control'));
        assert.equal('choices' in mutation.state.controls.quality, false);
        const result = core.toolResult({ok: true, state: screen}, 'read_screen');
        assert.ok(result.length <= 7800);
        const history = Array.from({length: 61}, (_, index) => ({role: 'user', content: String(index)}));
        assert.ok(core.nextMessages(history, 64000).length <= 60);
        """
    )


def test_job_lists_use_the_same_safe_result_envelope() -> None:
    run_node(
        """
        const result = JSON.parse(core.toolResult({ok: true, state: {items: [{
          job_id: 'job-2', state: 'completed', tool_id: 'quick', capability: 'picture',
          media_type: 'image', created_at: 'today', prompt_preview: 'a fox', has_result: true,
          url: 'https://example.test/hidden'
        }]}}));
        assert.equal(result.ok, true);
        assert.equal(result.state.items[0].job_id, 'job-2');
        assert.equal(result.state.items[0].url, undefined);
        """
    )


# -- the task that is not in this edition -------------------------------------


def test_the_reason_of_an_edition_survives_the_trimming_of_the_answer() -> None:
    """The lookup may say that a task is not in this edition.

    The reason of it is bounded, and it is never trimmed away: the
    Agent cannot answer without it.
    """

    run_node(
        """
        const answer = JSON.parse(core.toolResult({ok: true, state: {capabilities: {
          matches: [], available: [], menu: [],
          not_in_edition: {id: 'picture_from_words', name: 'Make a picture from words'}
        }}}, 'find_capability'));
        assert.equal(answer.state.capabilities.not_in_edition.id, 'picture_from_words');
        assert.equal(answer.state.capabilities.not_in_edition.name,
          'Make a picture from words');
        """
    )


# -- the provider of the Agent ------------------------------------------------


def test_opening_the_panel_explains_the_provider_that_may_not_be_used() -> None:
    """The panel says why the Agent cannot run, before a word is sent."""

    run_panel(
        """
        const shell = await openPanel();
        const notice = shell.querySelector('[data-testid="agent-provider-notice"]');
        assert.ok(notice, 'the panel says why the Agent cannot run');
        assert.ok(notice.textContent.indexOf('OpenAI is not part of this edition.') >= 0,
          notice.textContent);
        """
    )


def test_sending_while_the_provider_is_excluded_keeps_the_words() -> None:
    """The turn is not made, and the draft of the operator is kept.

    The words of the operator are not thrown away by a refusal: they
    are still there when the provider is fixed.
    """

    run_panel(
        """
        const shell = await openPanel();
        const input = say(shell, 'make a picture of a fox');
        sendButton(shell).click();
        await flush();
        assert.equal(turns().length, 0, 'no turn went out');
        assert.equal(input.value, 'make a picture of a fox',
          'the words of the operator are kept');
        """
    )


def test_the_panel_sends_again_after_the_provider_was_changed() -> None:
    """The provider was changed in Settings: the panel sends at once.

    The panel does not wait for the page to come back: the answer of the
    Mac is read again before every turn.
    """

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        say(shell, 'make a picture of a fox');
        sendButton(shell).click();
        await flush();
        const sheet = sheets[sheets.length - 1];
        assert.ok(sheet, 'the sheet of the consent is there');
        const agree = sheet.actions.filter((one) => one.textContent === 'Agree')[0];
        assert.ok(agree, 'the operator may agree');
        agree.click();
        await flush();
        assert.equal(turns().length, 1, 'the turn went out');
        """
    )


def test_the_reason_of_the_server_is_shown_when_the_turn_is_refused() -> None:
    """The Mac refuses the turn: the panel says why it did."""

    run_panel(
        """
        turnError = {code: 'agent_not_configured',
          message: 'That service is not part of this edition.'};
        const shell = await openPanel();
        allowProvider();
        say(shell, 'make a picture of a fox');
        sendButton(shell).click();
        await flush();
        const sheet = sheets[sheets.length - 1];
        assert.ok(sheet, 'the sheet of the consent is there');
        const agree = sheet.actions.filter((one) => one.textContent === 'Agree')[0];
        assert.ok(agree, 'the operator may agree');
        agree.click();
        await flush();
        const notices = shell.querySelectorAll('div')
          .filter((one) => one.className.indexOf('agent-line--notice') >= 0);
        assert.ok(notices.length, 'the panel says why the turn did not happen');
        const said = notices.map((one) => one.textContent).join(' ');
        assert.ok(said.indexOf('not part of this edition') >= 0, said);
        """
    )


def test_the_panel_says_which_service_run_the_agent() -> None:
    """The operator sees where the Agent runs, under its title.

    A refusal ("That service refused the key") is only useful when the
    operator can see which service it came from.
    """

    run_panel(
        """
        const shell = await openPanel();
        await flush();
        const line = shell.querySelector('[data-testid="agent-engine"]');
        assert.ok(line, 'the engine line is there');
        assert.equal(line.textContent, 'Uses Grok (xAI) · your words leave this Mac');
        """
    )


def test_the_engine_line_follows_a_change_made_in_settings() -> None:
    """The service was changed in Settings: the line says so when the
    panel opens again, without a reload of the page."""

    run_panel(
        """
        const shell = await openPanel();
        await flush();
        OPTIONS.providers.push({id: 'minimax', label: 'MiniMax M3 (cloud)',
          short: 'MiniMax M3', default_model: 'MiniMax-M3',
          models: [{id: 'MiniMax-M3', label: 'MiniMax-M3'}]});
        PREFERENCES.agent = {provider: 'minimax', model: ''};
        S.agentPanel.toggle();
        S.agentPanel.toggle();
        await flush();
        const line = shell.querySelector('[data-testid="agent-engine"]');
        assert.equal(line.textContent, 'Uses MiniMax M3 · your words leave this Mac');
        """
    )


# -- the keys of the composer ------------------------------------------------


def test_enter_sends_and_shift_enter_makes_a_new_line() -> None:
    """Enter sends the words; Shift+Enter only breaks the line."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        const input = say(shell, 'make a picture of a fox');
        /* Shift+Enter is a new line: the key is not swallowed, and
           nothing goes out. */
        assert.equal(press(input, {shiftKey: true}), false, 'a new line is not a send');
        await flush();
        assert.equal(turns().length, 0, 'no turn went out');
        /* Enter sends. */
        assert.equal(press(input, {}), true, 'Enter sends');
        await flush();
        await agree();
        assert.equal(turns().length, 1, 'the turn went out');
        """
    )


def test_the_command_key_sends_as_well() -> None:
    """Cmd+Enter keeps sending, for the hands that are used to it."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        const input = say(shell, 'make a picture of a fox');
        assert.equal(press(input, {metaKey: true}), true, 'the command key sends');
        await flush();
        await agree();
        assert.equal(turns().length, 1, 'the turn went out');
        """
    )


def test_a_word_that_is_still_being_composed_is_not_sent() -> None:
    """An IME is writing: the Enter belongs to the IME, not to the panel."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        const input = say(shell, 'make a picture of a fox');
        assert.equal(press(input, {isComposing: true}), false, 'the composed word waits');
        await flush();
        assert.equal(turns().length, 0, 'no turn went out');
        assert.equal(sheets.length, 0, 'no consent was asked for');
        """
    )


def test_escape_closes_the_panel_from_inside_it() -> None:
    """The operator is in the panel and presses Escape: it closes."""

    run_panel(
        """
        const shell = await openPanel();
        const panelNode = shell.querySelector('.agent-panel');
        assert.equal(panelNode.classList.contains('is-open'), true, 'the panel is open');
        const input = say(shell, 'make a picture of a fox');
        input.dispatchEvent({type: 'keydown', key: 'Escape', target: input, preventDefault() {}});
        await flush();
        assert.equal(panelNode.classList.contains('is-open'), false, 'the panel is closed');
        """
    )


# -- the words of a reply ----------------------------------------------------


def test_the_marks_of_a_reply_are_drawn() -> None:
    """Bold, italic and code are read as they are written."""

    run_panel(
        """
        const box = S.agentCore.markdown('A **bold** word, an *italic* one and `code`.');
        assert.equal(box.querySelectorAll('strong').length, 1, 'the bold words are drawn');
        assert.equal(box.querySelectorAll('strong')[0].textContent, 'bold');
        assert.equal(box.querySelectorAll('em').length, 1, 'the italic words are drawn');
        assert.equal(box.querySelectorAll('em')[0].textContent, 'italic');
        assert.equal(box.querySelectorAll('code').length, 1, 'the code is drawn');
        assert.equal(box.querySelectorAll('code')[0].textContent, 'code');
        """
    )


def test_the_words_of_the_model_are_never_markup() -> None:
    """A tag of the model stays words: no element of its own is made."""

    run_panel(
        """
        const words = '<img src=x onerror=alert(1)>';
        const box = S.agentCore.markdown(words);
        assert.equal(box.querySelectorAll('img').length, 0, 'no element of the model');
        assert.equal(box.querySelectorAll('script').length, 0, 'no element of the model');
        assert.equal(box.textContent.indexOf(words) >= 0, true, 'the tag is still words');
        """
    )


def test_a_link_of_the_reply_only_keeps_a_safe_address() -> None:
    """Only http and https become a link; anything else keeps its words."""

    run_panel(
        """
        const good = S.agentCore.markdown('See [the guide](https://example.test/guide).');
        const links = good.querySelectorAll('a');
        assert.equal(links.length, 1, 'the link is drawn');
        assert.equal(links[0].getAttribute('href'), 'https://example.test/guide');
        assert.equal(links[0].getAttribute('rel'), 'noopener noreferrer');
        const bad = S.agentCore.markdown('See [the guide](javascript:alert(1)).');
        assert.equal(bad.querySelectorAll('a').length, 0, 'no link of that kind');
        assert.equal(bad.textContent.indexOf('the guide') >= 0, true, 'the words are there');
        """
    )


def test_a_list_of_the_reply_keeps_its_list() -> None:
    """A list of the model is a list on screen, not a run of marks."""

    run_panel(
        """
        const box = S.agentCore.markdown('- one\\n- two\\n1. first\\n2. second');
        const bullets = box.querySelectorAll('ul');
        const numbers = box.querySelectorAll('ol');
        assert.equal(bullets.length, 1, 'the bullets are a list');
        assert.equal(numbers.length, 1, 'the numbers are a list');
        assert.equal(bullets[0].childNodes.length, 2, 'two bullets');
        assert.equal(numbers[0].childNodes.length, 2, 'two numbers');
        assert.equal(bullets[0].childNodes[0].textContent, 'one');
        assert.equal(numbers[0].childNodes[1].textContent, 'second');
        """
    )


def test_a_screen_named_in_the_words_is_a_button() -> None:
    """A route of the model opens that screen; an unknown one stays words."""

    run_panel(
        """
        const box = S.agentCore.markdown('Open #photo-edits, but not #foo.');
        const chips = box.querySelectorAll('button');
        assert.equal(chips.length, 1, 'only the screen this Mac knows is a button');
        assert.equal(chips[0].textContent, 'Photo edits', 'the name of the screen');
        assert.equal(chips[0].getAttribute('data-route'), '#photo-edits');
        assert.equal(box.textContent.indexOf('#foo') >= 0, true, 'the unknown token is words');
        """
    )


def test_the_chip_of_a_reply_opens_the_screen() -> None:
    """The chip opens the screen the way a link line opens a place."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'I will open #photo-edits for you.';
        const input = say(shell, 'change a picture');
        press(input, {});
        await flush();
        await agree();
        const chips = shell.querySelectorAll('button')
          .filter((one) => one.getAttribute('data-route') === '#photo-edits');
        assert.equal(chips.length, 1, 'the screen is a button');
        chips[0].click();
        await flush();
        assert.equal(wentTo('#photo-edits').length, 1, 'the screen was opened');
        """
    )


def test_a_reply_is_drawn_with_its_marks() -> None:
    """The line of a reply carries the marks of the words."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'Here is a **bright** picture.';
        const input = say(shell, 'make a picture of a fox');
        press(input, {});
        await flush();
        await agree();
        const replies = linesOf(shell, 'agent');
        assert.equal(replies.length, 1, 'the reply is one line');
        assert.equal(replies[0].querySelectorAll('strong').length, 1, 'the bold words are drawn');
        assert.equal(replies[0].querySelectorAll('strong')[0].textContent, 'bright');
        """
    )


# -- the words that did not fit ----------------------------------------------


def test_a_long_reply_is_not_cut_away() -> None:
    """A reply that is too long keeps its rest, and says so."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'x'.repeat(2500);
        const input = say(shell, 'tell me everything');
        press(input, {});
        await flush();
        await agree();
        const replies = linesOf(shell, 'agent');
        assert.equal(replies.length, 1, 'the reply is one line');
        assert.equal(replies[0].textContent.indexOf('x'.repeat(2000)) >= 0, true,
          'the first part is there');
        assert.equal(replies[0].textContent.indexOf('x'.repeat(2001)) >= 0, false,
          'the rest is not there yet');
        assert.equal(replies[0].textContent.indexOf('…') >= 0, true, 'the cut is said');
        const more = shell.querySelectorAll('button').filter((one) => one.textContent === 'Show more');
        assert.equal(more.length, 1, 'there is a way to see the rest');
        more[0].click();
        await flush();
        const whole = linesOf(shell, 'agent');
        assert.equal(whole[0].textContent.indexOf('x'.repeat(2500)) >= 0, true,
          'the whole reply is there');
        """
    )


# -- the empty panel ---------------------------------------------------------


def test_the_empty_panel_offers_four_starters() -> None:
    """The panel with nothing in it offers four ways to start."""

    run_panel(
        """
        const shell = await openPanel();
        const starters = shell.querySelector('[data-testid="agent-starters"]');
        assert.ok(starters, 'the starters are there');
        assert.equal(starters.hidden, false, 'they are shown');
        const buttons = starters.childNodes;
        assert.equal(buttons.length, 4, 'four ways to start');
        assert.deepEqual(buttons.map((one) => one.textContent),
          ['Make a picture', 'Change a picture', 'Make a clip', 'Ask a question']);
        /* A starter fills the input with a sentence; it does not send. */
        buttons[0].click();
        assert.equal(shell.querySelector('textarea').value, 'I want to make a picture of …');
        assert.equal(turns().length, 0, 'nothing went out');
        """
    )


def test_the_starters_go_away_when_the_conversation_starts() -> None:
    """Once there is a line, the panel is a conversation and not a menu."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        const input = say(shell, 'make a picture of a fox');
        press(input, {});
        await flush();
        await agree();
        assert.equal(shell.querySelector('[data-testid="agent-starters"]').hidden, true,
          'the starters are gone');
        """
    )


# -- the line of the service -------------------------------------------------


def test_a_service_on_this_mac_says_so() -> None:
    """A service that stays on this network keeps the words here."""

    run_panel(
        """
        OPTIONS.providers.push({id: 'custom', label: 'My Mac', short: 'My Mac',
          models: [{id: 'local-1', label: 'Local model'}]});
        OPTIONS.agent.custom_local = true;
        PREFERENCES.agent = {provider: 'custom', model: 'local-1'};
        const shell = await openPanel();
        await flush();
        const line = shell.querySelector('[data-testid="agent-engine"]');
        assert.equal(line.textContent, 'Runs on this Mac');
        """
    )


def test_the_composer_asks_the_operator_what_to_make() -> None:
    """The composer says what it is for."""

    run_panel(
        """
        const shell = await openPanel();
        assert.equal(shell.querySelector('textarea').placeholder,
          'Ask or tell the Agent what to make');
        """
    )


def test_stop_is_only_there_while_a_run_is_on() -> None:
    """Stop is a quiet button, and it is only there when it can stop."""

    run_panel(
        """
        const shell = await openPanel();
        const stop = shell.querySelectorAll('button').filter((one) => one.textContent === 'Stop')[0];
        assert.ok(stop, 'the Stop button is there');
        assert.equal(stop.hidden, true, 'it is not there while nothing runs');
        allowProvider();
        holdTurn = true;
        const input = say(shell, 'make a picture of a fox');
        press(input, {});
        await flush();
        await agree();
        await flush();
        const shown = shell.querySelectorAll('button')
          .filter((one) => one.textContent === 'Stop')[0];
        assert.equal(shown.hidden, false, 'it is there while the Agent runs');
        shown.click();
        await flush();
        const after = shell.querySelectorAll('button')
          .filter((one) => one.textContent === 'Stop')[0];
        assert.equal(after.hidden, true, 'it is gone once the run is over');
        """
    )


# -- the line with a place in it ---------------------------------------------


def test_a_line_with_a_place_in_it_is_a_real_button() -> None:
    """A done action of the Agent is a button, and it opens its place."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'Opening it.';
        replyCalls = [{id: 't1', name: 'open_screen', arguments: {route: '#photo-edits'}}];
        const input = say(shell, 'change a picture');
        press(input, {});
        await flush();
        await agree();
        const links = shell.querySelectorAll('button')
          .filter((one) => one.className.indexOf('agent-line--link') >= 0);
        assert.equal(links.length, 1, 'the line with a place is a button');
        assert.equal(links[0].tagName, 'BUTTON', 'a real button');
        assert.equal(links[0].getAttribute('role'), null, 'a button needs no role');
        links[0].click();
        await flush();
        assert.equal(wentTo('#photo-edits').length, 1, 'the screen was opened');
        """
    )


# -- the draft of a provider -------------------------------------------------


#: A definition of a provider that is right in every way.
DRAFT = """
const DRAFT = {
  id: 'my_provider',
  display_name: 'My Provider',
  base_url: 'https://api.example.com/v1',
  auth_header: 'Authorization',
  operations: [{
    operation: 't2i', media_type: 'image', submission_mode: 'sync',
    models: [{id: 'swift', engine_id: 'swift'}],
    submit_method: 'POST', submit_path: '/images',
    request_template: {prompt: '{prompt}'},
    inline_base64_selector: 'image.b64',
    download_policy: {allowed_hosts: ['cdn.example.com'], max_bytes: 10485760,
                      media_types: ['image/*']}
  }]
};
"""


def test_a_draft_of_a_provider_waits_for_the_operator() -> None:
    """A draft is a card with one button on it: the operator reviews it."""

    run_panel(
        DRAFT
        + """
        const shell = await openPanel();
        allowProvider();
        replyText = 'A provider draft is ready for review.';
        replyCalls = [{id: 't1', name: 'draft_provider', arguments: {definition: DRAFT}}];
        const input = say(shell, 'add a provider for my own studio');
        press(input, {});
        await flush();
        await agree();
        await flush();
        const card = shell.querySelector('[data-testid="agent-draft-card"]');
        assert.ok(card, 'the draft is a card of its own');
        const buttons = card.querySelectorAll('button')
          .filter((one) => one.textContent === 'Review in Settings');
        assert.equal(buttons.length, 1, 'the operator may review it in Settings');
        /* The panel says that a draft is there and nothing of the draft:
           the address of the provider never reaches the model. */
        assert.equal(card.textContent.indexOf('example.com') >= 0, false,
          'the address of the provider is not in the panel');
        const answer = JSON.parse(S.agentCore.toolResult(
          {ok: true, state: {draft: 'open', definition: DRAFT}}, 'draft_provider'));
        assert.equal(JSON.stringify(answer).indexOf('example.com') >= 0, false,
          'the address of the draft never goes back to the model');
        assert.equal(JSON.stringify(answer).indexOf('my_provider') >= 0, false,
          'the draft never goes back to the model');
        assert.equal(answer.state.draft, 'open',
          'the model is told that a draft is open');
        """
    )


def test_the_operator_opens_the_draft_in_settings() -> None:
    """The tap hands the draft to Settings and opens that screen."""

    run_panel(
        DRAFT
        + """
        const shell = await openPanel();
        allowProvider();
        replyText = 'A provider draft is ready for review.';
        replyCalls = [{id: 't1', name: 'draft_provider', arguments: {definition: DRAFT}}];
        const input = say(shell, 'add a provider for my own studio');
        press(input, {});
        await flush();
        await agree();
        await flush();
        const card = shell.querySelector('[data-testid="agent-draft-card"]');
        assert.ok(card, 'the draft is a card of its own');
        const review = card.querySelectorAll('button')
          .filter((one) => one.textContent === 'Review in Settings')[0];
        review.click();
        await flush();
        assert.equal(wentTo('#settings').length, 1, 'Settings is opened');
        const handoff = S.state.peekHandoff();
        assert.ok(handoff, 'the draft waits for Settings');
        assert.equal(handoff.intent, 'provider-draft');
        assert.equal(handoff.definition.id, 'my_provider');
        assert.equal(handoff.definition.base_url, 'https://api.example.com/v1');
        """
    )
