"""The quick answers under a yes/no question of the Agent.

The Agent asks its questions in words, and the last sentence of a reply
may be a question that a Yes or a No answers. When that reply is the
newest line of the conversation, two small answers are under it: a tap on
one says that word as the word of the operator, and it goes out the way
the Send button sends it.

The answers are under the newest line only, and under no other: when the
operator says something else, or when a newer line comes, they are gone.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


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


# -- the answers under a question --------------------------------------------


def test_a_yes_no_question_has_two_answers_under_it() -> None:
    """A question a Yes or a No answers has the two answers under it."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'Would you like me to open the Settings screen for you?';
        const input = say(shell, 'change a picture');
        press(input, {});
        await flush();
        await agree();
        await flush();
        const replies = linesOf(shell, 'agent');
        assert.equal(replies.length, 1, 'the reply is one line');
        const yes = shell.querySelectorAll('[data-testid="agent-quick-yes"]');
        const no = shell.querySelectorAll('[data-testid="agent-quick-no"]');
        assert.equal(yes.length, 1, 'the Yes is under the reply');
        assert.equal(no.length, 1, 'the No is under the reply');
        assert.equal(yes[0].textContent, 'Yes', 'the Yes says Yes');
        assert.equal(no[0].textContent, 'No', 'the No says No');
        """
    )


def test_a_question_of_another_kind_has_no_answers() -> None:
    """A question no Yes or No answers has no answers under it."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'Which picture should I use?';
        const input = say(shell, 'change a picture');
        press(input, {});
        await flush();
        await agree();
        await flush();
        const replies = linesOf(shell, 'agent');
        assert.equal(replies.length, 1, 'the reply is one line');
        assert.equal(replies[0].textContent, 'Which picture should I use?');
        assert.equal(shell.querySelectorAll('[data-testid="agent-quick-yes"]').length, 0,
          'no answer under a question of another kind');
        assert.equal(shell.querySelectorAll('[data-testid="agent-quick-no"]').length, 0,
          'no answer under a question of another kind');
        """
    )


def test_tapping_yes_says_the_word_of_the_operator() -> None:
    """A tap on Yes sends the word, the way the Send button sends it."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'Would you like me to open the Settings screen for you?';
        const input = say(shell, 'change a picture');
        press(input, {});
        await flush();
        await agree();
        await flush();
        const yes = shell.querySelectorAll('[data-testid="agent-quick-yes"]');
        assert.equal(yes.length, 1, 'the Yes is there');
        yes[0].click();
        await flush();
        const operators = linesOf(shell, 'operator');
        assert.equal(operators.length, 2, 'the operator said two things');
        assert.equal(operators[1].textContent, 'Yes', 'the word of the button is said');
        const sent = turns();
        assert.equal(sent.length, 2, 'the word of the button went out');
        const body = sent[1][2];
        const last = body.messages[body.messages.length - 1];
        assert.equal(last.role, 'user', 'the word is the word of the operator');
        assert.equal(last.content, 'Yes', 'the word is the word of the button');
        """
    )


def test_the_answers_go_away_when_a_newer_line_comes() -> None:
    """The answers are under the newest line, and under no other."""

    run_panel(
        """
        const shell = await openPanel();
        allowProvider();
        replyText = 'Would you like me to open the Settings screen for you?';
        const input = say(shell, 'change a picture');
        press(input, {});
        await flush();
        await agree();
        await flush();
        const replies = linesOf(shell, 'agent');
        assert.equal(replies.length, 1, 'the reply is one line');
        assert.equal(shell.querySelectorAll('[data-testid="agent-quick-yes"]').length, 1,
          'the answers are under the reply');
        /* The next turn is never answered: the words of the operator are
           the newest line of the conversation. */
        holdTurn = true;
        const next = say(shell, 'not now');
        press(next, {});
        await flush();
        assert.equal(shell.querySelectorAll('[data-testid="agent-quick-yes"]').length, 0,
          'the answers are gone');
        assert.equal(shell.querySelectorAll('[data-testid="agent-quick-no"]').length, 0,
          'the answers are gone');
        const live = linesOf(shell, 'agent');
        assert.equal(live.length, 1, 'the reply is still there');
        assert.equal(live[0].querySelectorAll('[data-testid="agent-quick-yes"]').length, 0,
          'the old line has no answers of its own');
        """
    )
