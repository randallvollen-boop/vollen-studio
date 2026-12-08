"""The marks of a reply of the Agent: the bold words, and the screen
named inside them.

A reply of the model is drawn the way the live panel draws it: the
words of the operator go out, the model answers, and the line of the
answer is read in the panel. The bold words are bold, the screen named
inside the bold is a button there too, and the words of the model are
never markup of their own.

The panel is read in node with the small DOM of the panel test: the
harness of tests/unit/test_agent_panel_js.py, copied as it is, so the
reply is painted the way the live panel paints it.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

#: The panel in a small DOM: the harness of the panel test, copied as
#: it is, so a reply is painted the way the live panel paints it.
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
}"""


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


# -- the words of a reply ----------------------------------------------------


def test_the_bold_words_of_a_reply_keep_the_screen_named_in_them() -> None:
    """A reply is drawn with its marks, and the screen is a button.

    The reply of the model is painted through the panel itself: the
    words of the operator go out, the answer comes back, and the line
    of the answer is read. The bold words are bold, the screen named
    inside the bold is a button there, and no asterisk is left raw.
    """

    run_panel(
        """
        const REPLY = "I understood: you want to update the agent's custom instructions "
          + "(the system prompt). **This is done in #settings.** Would you like me "
          + "to open the Settings screen for you?";
        const shell = await openPanel();
        allowProvider();
        replyText = REPLY;
        const input = say(shell, 'update the custom instructions of the agent');
        press(input, {});
        await flush();
        await agree();
        const replies = linesOf(shell, 'agent');
        assert.equal(replies.length, 1, 'the reply is one line');
        const bold = replies[0].querySelectorAll('strong');
        assert.equal(bold.length, 1, 'the bold words are drawn');
        assert.ok(bold[0].textContent.indexOf('This is done in') >= 0, bold[0].textContent);
        const chips = bold[0].querySelectorAll('button')
          .filter((one) => one.getAttribute('data-route') === '#settings');
        assert.equal(chips.length, 1, 'the screen named in the bold is a button');
        assert.equal(chips[0].textContent, 'Settings', 'the name of the screen');
        const said = replies[0].textContent;
        assert.equal(said.indexOf('**') < 0, true, 'no asterisk is left raw: ' + said);
        assert.equal(said.indexOf('#settings') < 0, true, 'the route is not plain words: ' + said);
        """
    )


def test_the_chip_inside_the_bold_opens_the_screen() -> None:
    """The button of a screen inside the bold opens that screen."""

    run_panel(
        """
        const REPLY = "I understood: **This is done in #settings.** Would you like me "
          + "to open the Settings screen for you?";
        const shell = await openPanel();
        allowProvider();
        replyText = REPLY;
        const input = say(shell, 'update the custom instructions of the agent');
        press(input, {});
        await flush();
        await agree();
        const replies = linesOf(shell, 'agent');
        const chips = replies[0].querySelectorAll('strong')[0].querySelectorAll('button')
          .filter((one) => one.getAttribute('data-route') === '#settings');
        assert.equal(chips.length, 1, 'the screen named in the bold is a button');
        chips[0].click();
        await flush();
        assert.equal(wentTo('#settings').length, 1, 'the screen was opened');
        """
    )


def test_a_screen_this_mac_does_not_know_stays_words() -> None:
    """A route this Mac does not know stays words, in a bold too."""

    run_panel(
        """
        const REPLY = "This is done in **#settings**, and not in #nowhere.";
        const shell = await openPanel();
        allowProvider();
        replyText = REPLY;
        const input = say(shell, 'update the custom instructions of the agent');
        press(input, {});
        await flush();
        await agree();
        const replies = linesOf(shell, 'agent');
        const bold = replies[0].querySelectorAll('strong');
        assert.equal(bold.length, 1, 'the bold words are drawn');
        const chips = bold[0].querySelectorAll('button')
          .filter((one) => one.getAttribute('data-route') === '#settings');
        assert.equal(chips.length, 1, 'the screen this Mac knows is a button');
        assert.ok(bold[0].textContent.indexOf('#nowhere') < 0, 'the unknown screen is not in the bold');
        const unknown = replies[0].querySelectorAll('button')
          .filter((one) => one.getAttribute('data-route') === '#nowhere');
        assert.equal(unknown.length, 0, 'an unknown screen is not a button');
        assert.ok(replies[0].textContent.indexOf('#nowhere') >= 0, 'the unknown screen stays words');
        """
    )
