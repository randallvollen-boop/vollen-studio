"""The title card plays in a frame of its own: no way out, no network.

A title card is small JavaScript that draws on a canvas. It comes from the
chat service, so it runs in a frame that is sandboxed without the same
origin, on a page that says that nothing may be fetched. The parent sends
the code, the frame plays the card and sends the pictures back as PNG
bytes, in order, and the parent keeps them in one zip file.

The tests run in node, without a browser: the page of the frame is read as
text, the parent is run against a small window of our own making, and the
runner of the frame is run inside a frame of our own making too.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import zipfile


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


#: The window of the parent, and the page of it. Nothing here is a real
#: browser: it is just enough for the frame to live in.
HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function element(tag) {
  const item = {
    nodeType: 1,
    tagName: String(tag).toUpperCase(),
    attributes: {},
    listeners: {},
    childNodes: [],
    parentNode: null,
    style: {},
    contentWindow: null,
    setAttribute(name, value) { item.attributes[name] = String(value); },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(item.attributes, name) ? item.attributes[name] : null;
    },
    hasAttribute(name) { return item.getAttribute(name) !== null; },
    removeAttribute(name) { delete item.attributes[name]; },
    addEventListener(name, fn) { (item.listeners[name] || (item.listeners[name] = [])).push(fn); },
    removeEventListener(name, fn) {
      const list = item.listeners[name] || [];
      const index = list.indexOf(fn);
      if (index >= 0) list.splice(index, 1);
    },
    dispatchEvent(event) {
      (item.listeners[event.type] || []).slice().forEach((fn) => fn.call(item, event));
      return true;
    },
    appendChild(child) {
      if (child.parentNode) child.parentNode.removeChild(child);
      child.parentNode = item;
      item.childNodes.push(child);
      return child;
    },
    removeChild(child) {
      const index = item.childNodes.indexOf(child);
      if (index >= 0) item.childNodes.splice(index, 1);
      child.parentNode = null;
      return child;
    }
  };
  return item;
}

const body = element('body');
const document = {
  readyState: 'complete',
  body: body,
  createElement(tag) {
    const item = element(tag);
    if (String(tag).toLowerCase() === 'iframe') {
      item.posted = [];
      item.contentWindow = {
        postMessage(message, targetOrigin, transfer) {
          item.posted.push({message: message, targetOrigin: targetOrigin, transfer: transfer});
          if (item.onPost) item.onPost(message, targetOrigin, transfer);
        }
      };
    }
    return item;
  },
  getElementById() { return null; },
  querySelector() { return null; },
  querySelectorAll() { return []; },
  addEventListener() {},
  removeEventListener() {}
};

const windowListeners = {};
const timers = [];
let timerId = 0;
const window = {
  document: document,
  location: {href: 'http://localhost/'},
  addEventListener(name, fn) { (windowListeners[name] || (windowListeners[name] = [])).push(fn); },
  removeEventListener(name, fn) {
    const list = windowListeners[name] || [];
    const index = list.indexOf(fn);
    if (index >= 0) list.splice(index, 1);
  },
  setTimeout(fn, delay) {
    const id = ++timerId;
    timers.push({id: id, fn: fn, delay: delay});
    if (window.autoTimers) {
      /* The wait for the pictures is two minutes long. It must not keep
         node awake: the test says what it wants of it. */
      const handle = setTimeout(fn, delay);
      if (handle && typeof handle.unref === 'function') handle.unref();
    }
    return id;
  },
  clearTimeout(id) {
    const index = timers.findIndex((timer) => timer.id === id);
    if (index >= 0) timers.splice(index, 1);
  }
};
window.window = window;
window.autoTimers = true;

const context = vm.createContext({window, document, console, setTimeout, clearTimeout});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const card = window.StudioMac.titleCardFrame;

function deliver(source, data) {
  (windowListeners['message'] || []).slice().forEach((fn) => fn({source: source, data: data}));
}

function flush() { return new Promise((resolve) => setTimeout(resolve, 0)); }

function box() {
  const host = element('div');
  body.appendChild(host);
  return host;
}

/* The frame answers like a frame does: it says when the card is ready,
   and when it is asked to draw, it sends every picture back in order. */
function asFrame(handle, options) {
  const settings = options || {};
  const iframe = handle.frame;
  iframe.onPost = (message) => {
    if (message.type === 'code') {
      iframe.code = message;
      if (settings.silent !== true) {
        deliver(iframe.contentWindow, {type: 'ready', duration: settings.duration || 2});
      }
      return;
    }
    if (message.type === 'render') {
      if (settings.draw === false) return;
      if (settings.error) {
        deliver(iframe.contentWindow, {type: 'error', message: settings.error});
        return;
      }
      const count = message.count || 3;
      for (let index = 0; index < count; index += 1) {
        deliver(iframe.contentWindow, {type: 'frame', i: index, png: new Uint8Array([index & 255]).buffer});
      }
      deliver(iframe.contentWindow, {type: 'done', count: count});
    }
  };
  return iframe;
}

function loaded(handle) { handle.frame.dispatchEvent({type: 'load'}); }
"""


#: The runner of the frame, run inside a frame of our own making. The
#: canvas is a stand-in: it remembers what was drawn on it, and it gives
#: back the bytes of a picture that says when it was drawn.
FAKE_FRAME = r"""
function runnerOf(page) {
  const at = page.indexOf('<script>');
  const end = page.indexOf('<' + '/script>');
  assert.ok(at >= 0 && end > at, 'the page of the frame has the runner');
  return page.slice(at + '<script>'.length, end);
}

function fakeFrame() {
  const posted = [];
  const listeners = {};
  const pending = [];
  let nextId = 1;
  const parent = {
    postMessage(message, targetOrigin, transfer) {
      posted.push({message: message, targetOrigin: targetOrigin, transfer: transfer});
    }
  };
  const ctx = {
    t: null, w: 0, h: 0,
    setTransform() {}, clearRect() {}, save() {}, restore() {},
    fillRect() {}, fillText() {}, beginPath() {}, moveTo() {}, lineTo() {},
    stroke() {}, fill() {}, arc() {}, translate() {}, rotate() {}, scale() {},
    fillStyle: '', strokeStyle: '', font: '', textAlign: '', globalAlpha: 1,
    lineWidth: 1, globalCompositeOperation: ''
  };
  const canvas = {
    width: 0,
    height: 0,
    getContext() { return ctx; },
    toBlob(callback) {
      const buffer = new ArrayBuffer(8);
      const bytes = new Uint8Array(buffer);
      const ms = Math.round((ctx.t || 0) * 1000);
      bytes[0] = ms & 255;
      bytes[1] = (ms >> 8) & 255;
      bytes[2] = (ms >> 16) & 255;
      bytes[3] = (ms >> 24) & 255;
      bytes[4] = canvas.width & 255;
      bytes[5] = (canvas.width >> 8) & 255;
      bytes[6] = canvas.height & 255;
      bytes[7] = (canvas.height >> 8) & 255;
      callback({arrayBuffer: () => Promise.resolve(buffer)});
    }
  };
  const frameWindow = {
    parent: parent,
    addEventListener(name, fn) { (listeners[name] || (listeners[name] = [])).push(fn); },
    removeEventListener() {}
  };
  frameWindow.window = frameWindow;
  let frameContext = null;
  /* The code of the card goes in a script of its own, and the script
     runs at once, as it does in a browser. A mistake in the code is
     caught by the error handler of the frame. */
  function runScript(text) {
    try {
      vm.runInContext(String(text || ''), frameContext);
    } catch (error) {
      if (typeof frameWindow.onerror === 'function') {
        frameWindow.onerror(String(error && error.message ? error.message : error), '', 0, 0, error);
      }
    }
  }
  const frameDocument = {
    getElementById(id) { return id === 'stage' ? canvas : null; },
    createElement(tag) {
      return {tagName: String(tag).toUpperCase(), textContent: '', parentNode: null};
    },
    body: {
      appendChild(node) {
        runScript(node.textContent);
        node.parentNode = frameDocument.body;
        return node;
      },
      removeChild(node) { node.parentNode = null; return node; }
    }
  };
  frameContext = vm.createContext({
    window: frameWindow,
    document: frameDocument,
    console: console,
    setTimeout: setTimeout,
    clearTimeout: clearTimeout,
    requestAnimationFrame(fn) {
      const id = nextId++;
      pending.push({id: id, fn: fn});
      return id;
    },
    cancelAnimationFrame(id) {
      const entry = pending.find((item) => item.id === id);
      if (entry) entry.cancelled = true;
    }
  });
  vm.runInContext(runnerOf(card.srcdocFor()), frameContext);
  return {
    posted: posted,
    canvas: canvas,
    ctx: ctx,
    /* One turn of the loop that plays the card. */
    tick(now) {
      const turn = pending.splice(0, pending.length);
      turn.forEach((entry) => { if (!entry.cancelled) entry.fn(now); });
    },
    send(data, source) {
      const from = source === undefined ? parent : source;
      (listeners['message'] || []).slice().forEach((fn) => fn({source: from, data: data}));
    }
  };
}

function picturesOf(frame) {
  return frame.posted.filter((item) => item.message.type === 'frame');
}

function millisOf(item) {
  const bytes = new Uint8Array(item.message.png);
  return bytes[0] + (bytes[1] << 8) + (bytes[2] << 16) + (bytes[3] << 24);
}
"""


#: A frame that really runs the runner. The page of the frame is loaded
#: into a frame of our own making, the code of the card is put in a
#: script of its own as the frame does, and the pictures the runner
#: draws come back as they would in a browser. The frame loads its page
#: again when the page is set afresh, which is what the parent does
#: when the card is changed.
LIVE_FRAME = r"""
function liveFrame(handle) {
  const iframe = handle.frame;
  const state = {cleared: false, ctx: null};

  /* The window that holds the frame, as the frame sees it. */
  const parentWindow = {
    postMessage(message) { deliver(iframe.contentWindow, message); }
  };

  const realSet = iframe.setAttribute.bind(iframe);
  const realRemove = iframe.removeAttribute.bind(iframe);
  const realDispatch = iframe.dispatchEvent.bind(iframe);

  iframe.removeAttribute = function (name) {
    realRemove(name);
    if (name === 'srcdoc') state.cleared = true;
  };
  iframe.setAttribute = function (name, value) {
    realSet(name, value);
    if (name === 'srcdoc' && state.cleared) {
      state.cleared = false;
      iframe.dispatchEvent({type: 'load'});
    }
  };
  /* The page of the frame is ready before the load event is given. */
  iframe.dispatchEvent = function (event) {
    if (event.type === 'load') install();
    return realDispatch(event);
  };

  function install() {
    const page = iframe.getAttribute('srcdoc') || '';
    const listeners = {};
    const ctx = {
      t: null, w: 0, h: 0, mark: 0,
      setTransform() {}, clearRect() {}, save() {}, restore() {},
      fillRect() {}, fillText() {}, beginPath() {}, moveTo() {}, lineTo() {},
      stroke() {}, fill() {}, arc() {}, translate() {}, rotate() {}, scale() {},
      fillStyle: '', strokeStyle: '', font: '', textAlign: '', globalAlpha: 1,
      lineWidth: 1, globalCompositeOperation: ''
    };
    const canvas = {
      width: 0,
      height: 0,
      getContext() { return ctx; },
      toBlob(callback) {
        const buffer = new ArrayBuffer(9);
        const bytes = new Uint8Array(buffer);
        const ms = Math.round((ctx.t || 0) * 1000);
        bytes[0] = ms & 255;
        bytes[1] = (ms >> 8) & 255;
        bytes[2] = (ms >> 16) & 255;
        bytes[3] = (ms >> 24) & 255;
        bytes[4] = canvas.width & 255;
        bytes[5] = (canvas.width >> 8) & 255;
        bytes[6] = canvas.height & 255;
        bytes[7] = (canvas.height >> 8) & 255;
        bytes[8] = ctx.mark & 255;
        callback({arrayBuffer: () => Promise.resolve(buffer)});
      }
    };
    const frameWindow = {
      parent: parentWindow,
      addEventListener(name, fn) { (listeners[name] || (listeners[name] = [])).push(fn); },
      removeEventListener() {},
      postMessage(message) {
        (listeners['message'] || []).slice().forEach((fn) => fn({source: parentWindow, data: message}));
      }
    };
    frameWindow.window = frameWindow;
    let frameContext = null;
    function runScript(text) {
      try {
        vm.runInContext(String(text || ''), frameContext);
      } catch (error) {
        if (typeof frameWindow.onerror === 'function') {
          frameWindow.onerror(String(error && error.message ? error.message : error), '', 0, 0, error);
        }
      }
    }
    const frameDocument = {
      getElementById(id) { return id === 'stage' ? canvas : null; },
      createElement(tag) {
        return {tagName: String(tag).toUpperCase(), textContent: '', parentNode: null};
      },
      body: {
        appendChild(node) {
          runScript(node.textContent);
          node.parentNode = frameDocument.body;
          return node;
        },
        removeChild(node) { node.parentNode = null; return node; }
      }
    };
    frameContext = vm.createContext({
      window: frameWindow,
      document: frameDocument,
      console: console,
      setTimeout: setTimeout,
      clearTimeout: clearTimeout,
      requestAnimationFrame() { return 1; },
      cancelAnimationFrame() {}
    });
    vm.runInContext(runnerOf(page), frameContext);
    iframe.contentWindow = frameWindow;
    state.ctx = ctx;
  }

  install();
  return state;
}
"""


def run_node(assertions: str, extra: str = "", arguments: list[str] | None = None) -> None:
    """Run the file in node and assert what it does."""

    script = (HARNESS + extra + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "title-card-frame.js")] + (arguments or []),
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_page_of_the_frame_says_that_nothing_may_be_fetched() -> None:
    """The policy of the frame is the one the design says: nothing comes
    in from outside, and no script may make a connection of its own."""

    run_node("""
        const page = card.srcdocFor();
        const policy = page.split('\\n').find((line) => line.indexOf('Content-Security-Policy') >= 0);
        assert.ok(policy, 'the page of the frame has a policy');
        assert.equal(policy,
          `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; ` +
          `script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:">`,
          'the policy of the frame');
        assert.ok(policy.indexOf('connect-src') === -1, 'nothing may connect');
        assert.ok(policy.indexOf('http://') === -1, 'no address of a site');
        assert.ok(policy.indexOf('https') === -1, 'no address of a site');
        assert.ok(policy.indexOf('*') === -1, 'nothing is allowed from everywhere');
        assert.ok(policy.indexOf("'none'") > 0, 'nothing is allowed by default');
        assert.ok(page.indexOf('http://') === -1, 'no address of a site');
        assert.ok(page.indexOf('https://') === -1, 'no address of a site');
        assert.ok(page.indexOf('<canvas') >= 0, 'there is a canvas to draw on');
    """)


def test_the_frame_is_sandboxed_and_has_no_way_back() -> None:
    """The sandbox says scripts and nothing else, so the frame cannot
    read this page, its cookies or its storage."""

    run_node("""
        const host = box();
        const handle = card.mount(host, {code: 'const DURATION = 3;', width: 320, height: 180});
        const iframe = handle.frame;
        assert.equal(iframe.getAttribute('sandbox'), 'allow-scripts');
        assert.equal(iframe.getAttribute('sandbox').indexOf('allow-same-origin'), -1);
        assert.equal(iframe.getAttribute('sandbox').indexOf('allow-top-navigation'), -1);
        assert.equal(iframe.getAttribute('referrerpolicy'), 'no-referrer');
        assert.equal(iframe.getAttribute('srcdoc'), card.srcdocFor());
        assert.equal(host.childNodes.length, 1, 'the frame is in the box');
        handle.destroy();
        assert.equal(host.childNodes.length, 0, 'the frame is gone');
    """)


def test_the_code_goes_in_once_the_frame_has_loaded() -> None:
    """The frame has an origin of its own that nobody can name, so the
    code goes in with a star."""

    run_node("""
        const handle = card.mount(box(), {code: 'const DURATION = 3;', width: 320, height: 180});
        assert.equal(handle.frame.posted.length, 0, 'nothing goes in before the frame is loaded');
        loaded(handle);
        assert.equal(handle.frame.posted.length, 1, 'the code goes in once');
        const sent = handle.frame.posted[0];
        assert.equal(sent.message.type, 'code');
        assert.equal(sent.message.code, 'const DURATION = 3;');
        assert.equal(sent.message.width, 320);
        assert.equal(sent.message.height, 180);
        assert.equal(sent.targetOrigin, '*');
        handle.destroy();
    """)


def test_a_message_from_another_source_is_ignored() -> None:
    """Only the frame itself may speak for the card."""

    run_node("""
        const errors = [];
        const handle = card.mount(box(), {code: 'const DURATION = 3;', onError: (text) => errors.push(text)});
        /* The frame is ready, but it is asked not to draw anything. */
        asFrame(handle, {duration: 2, draw: false});
        loaded(handle);
        const foreign = {postMessage() {}};
        deliver(foreign, {type: 'frame', i: 0, png: new Uint8Array([1]).buffer});
        deliver(foreign, {type: 'done', count: 3});
        deliver(foreign, {type: 'error', message: 'not ours'});
        assert.deepEqual(errors, [], 'the words of another source are not ours');
        let settled = false;
        handle.render().then(() => { settled = true; }, () => { settled = true; });
        await flush();
        assert.equal(settled, false, 'the drawing waits for our own frame');
        handle.destroy();
    """)


def test_the_pictures_come_back_in_order() -> None:
    """Two seconds of card is sixty pictures, and they keep their order."""

    run_node("""
        const handle = card.mount(box(), {code: 'const DURATION = 2;', width: 64, height: 36});
        asFrame(handle, {duration: 2});
        loaded(handle);
        await flush();
        const pictures = await handle.render();
        assert.equal(pictures.length, 60, 'two seconds at thirty frames a second');
        pictures.forEach((picture, index) => {
          assert.equal(picture.length, 1, 'a picture is one byte here');
          assert.equal(picture[0], index, 'the pictures keep their order');
        });
        handle.destroy();
    """)


def test_the_drawing_is_called_off_when_the_frame_says_there_is_a_mistake() -> None:
    """A card with a mistake in it is told to the one who asked for it."""

    run_node("""
        const errors = [];
        const handle = card.mount(box(), {code: 'const DURATION = 2;', onError: (text) => errors.push(text)});
        asFrame(handle, {error: 'The card has a mistake in it.'});
        loaded(handle);
        await flush();
        let failure = null;
        await handle.render().then(() => {}, (error) => { failure = error; });
        assert.ok(failure, 'the drawing is called off');
        assert.ok(failure.message.indexOf('mistake') >= 0, failure.message);
        assert.deepEqual(errors, ['The card has a mistake in it.']);
        handle.destroy();
    """)


def test_the_drawing_is_called_off_after_two_minutes() -> None:
    """A frame that never answers does not hold the card for ever."""

    run_node("""
        window.autoTimers = false;
        const handle = card.mount(box(), {code: 'const DURATION = 2;'});
        asFrame(handle, {duration: 2, draw: false});
        loaded(handle);
        await flush();
        const drawing = handle.render();
        drawing.catch(() => {});
        await flush();
        const timer = timers.at(-1);
        assert.ok(timer, 'the wait for the pictures has a timer');
        assert.equal(timer.delay, 120000, 'two minutes');
        timer.fn();
        let failure = null;
        await drawing.then(() => {}, (error) => { failure = error; });
        assert.ok(failure, 'the drawing is called off');
        handle.destroy();
    """)


def test_the_drawing_is_called_off_when_the_frame_says_nothing() -> None:
    """A frame that never answers does not hold the card for ever
    either: the wait counts from the moment the pictures were asked
    for."""

    run_node("""
        window.autoTimers = false;
        const handle = card.mount(box(), {code: 'const DURATION = 2;'});
        asFrame(handle, {silent: true});
        loaded(handle);
        const drawing = handle.render();
        drawing.catch(() => {});
        await flush();
        const timer = timers.at(-1);
        assert.ok(timer, 'the wait for the pictures has a timer');
        assert.equal(timer.delay, 120000, 'two minutes');
        timer.fn();
        let failure = null;
        await drawing.then(() => {}, (error) => { failure = error; });
        assert.ok(failure, 'the drawing is called off');
        handle.destroy();
    """)


def test_the_pictures_are_kept_in_one_zip_file() -> None:
    """The pictures of a card go up as one file, and the file is a zip
    file that other tools can read."""

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "frames.zip"
        run_node("""
            const bytes = card.zipStore([
              {name: 'frames/0001.png', bytes: new Uint8Array([1, 2, 3])},
              {name: 'frames/0002.png', bytes: new Uint8Array([4, 5])},
              {name: 'notes.txt', bytes: new Uint8Array([104, 105])}
            ]);
            require('node:fs').writeFileSync(process.argv[2],
              Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength));
        """, arguments=[str(path)])
        with zipfile.ZipFile(path) as archive:
            assert archive.namelist() == ["frames/0001.png", "frames/0002.png", "notes.txt"]
            assert archive.read("frames/0001.png") == b"\x01\x02\x03"
            assert archive.read("frames/0002.png") == b"\x04\x05"
            assert archive.read("notes.txt") == b"hi"
            assert archive.testzip() is None


def test_the_file_is_loaded_after_the_video_page() -> None:
    """The page loads the file after the one that has the video."""

    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert '<script src="/web/title-card-frame.js"></script>' in index
    assert index.index("/web/animate.js") < index.index("/web/title-card-frame.js")


CARD_CODE = ("const DURATION = 4; "
             "function draw(ctx, t, w, h) { ctx.t = t; ctx.w = w; ctx.h = h; }")


def test_the_frame_makes_the_card_and_clips_its_length() -> None:
    """The code is run in the frame, and the length of the card is
    between two and ten seconds."""

    run_node("""
        const frame = fakeFrame();
        frame.send({type: 'code', code: %s, width: 320, height: 180});
        const ready = frame.posted.at(-1);
        assert.equal(ready.message.type, 'ready', 'the frame says it is ready');
        assert.equal(ready.message.duration, 4, 'four seconds of card');
        /* A card that asks for too much is cut down to ten seconds. */
        const long = fakeFrame();
        long.send({type: 'code', code: 'const DURATION = 40; function draw() {}', width: 320, height: 180});
        assert.equal(long.posted.at(-1).message.duration, 10, 'ten seconds at the most');
        /* And a card that is too short is made two seconds. */
        const brief = fakeFrame();
        brief.send({type: 'code', code: 'const DURATION = 0.5; function draw() {}', width: 320, height: 180});
        assert.equal(brief.posted.at(-1).message.duration, 2, 'two seconds at the least');
    """ % json.dumps(CARD_CODE), extra=FAKE_FRAME)


def test_the_frame_plays_the_card_in_a_loop() -> None:
    """The card plays so that the operator can see it while it is made."""

    run_node("""
        const frame = fakeFrame();
        frame.send({type: 'code', code: %s, width: 320, height: 180});
        frame.tick(Date.now());
        assert.ok(frame.ctx.t !== null, 'the card is drawn');
        assert.ok(frame.ctx.t >= 0 && frame.ctx.t < 4, 'the card is drawn within its length');
        assert.equal(frame.ctx.w, 320, 'the card is told the width');
        assert.equal(frame.ctx.h, 180, 'the card is told the height');
        /* The loop goes on: the card is drawn again. */
        frame.tick(Date.now());
        assert.ok(frame.ctx.t !== null, 'the card plays on');
    """ % json.dumps(CARD_CODE), extra=FAKE_FRAME)


def test_the_frame_draws_every_picture_in_order() -> None:
    """Every picture of the card is drawn at its own moment, and they
    are sent back one after the other."""

    run_node("""
        const frame = fakeFrame();
        frame.send({type: 'code', code: %s, width: 320, height: 180});
        frame.send({type: 'render', count: 30});
        await flush();
        const pictures = picturesOf(frame);
        assert.equal(pictures.length, 30, 'thirty pictures');
        pictures.forEach((item, index) => {
          assert.equal(item.message.i, index, 'the pictures keep their order');
          assert.equal(millisOf(item), Math.round(index / 30 * 1000),
            'the picture is drawn at its own moment');
          const bytes = new Uint8Array(item.message.png);
          assert.equal(bytes[4] + (bytes[5] << 8), 320, 'the picture is as wide as the frame');
          assert.equal(bytes[6] + (bytes[7] << 8), 180, 'the picture is as tall as the frame');
          assert.ok(item.transfer && item.transfer.length === 1, 'the bytes are given over');
        });
        const done = frame.posted.at(-1);
        assert.equal(done.message.type, 'done');
        assert.equal(done.message.count, 30);
    """ % json.dumps(CARD_CODE), extra=FAKE_FRAME)


def test_the_frame_says_when_the_code_has_a_mistake() -> None:
    """A card that cannot be made is told about, and nothing is drawn."""

    run_node("""
        const frame = fakeFrame();
        frame.send({type: 'code', code: 'const DURATION = 3; function draw( {', width: 320, height: 180});
        const said = frame.posted.at(-1);
        assert.equal(said.message.type, 'error', 'the frame says there is a mistake');
        assert.ok(said.message.message.length > 0, 'the mistake is said');
        /* A card with no draw function is a mistake as well. */
        const empty = fakeFrame();
        empty.send({type: 'code', code: 'const DURATION = 3;', width: 320, height: 180});
        assert.equal(empty.posted.at(-1).message.type, 'error', 'no draw function is a mistake');
        assert.ok(empty.posted.at(-1).message.message.indexOf('draw') >= 0,
          empty.posted.at(-1).message.message);
    """, extra=FAKE_FRAME)


def test_the_frame_takes_no_orders_from_another_window() -> None:
    """Only the window that holds the frame may give it orders."""

    run_node("""
        const frame = fakeFrame();
        frame.send({type: 'code', code: %s, width: 320, height: 180}, {postMessage() {}});
        assert.equal(frame.posted.length, 0, 'a card from another window is not made');
        frame.send({type: 'render', count: 5}, {postMessage() {}});
        await flush();
        assert.equal(frame.posted.length, 0, 'nor are pictures drawn for another window');
    """ % json.dumps(CARD_CODE), extra=FAKE_FRAME)


def test_the_runner_makes_no_code_of_its_own() -> None:
    """The frame may run a script that is written in it, but the runner
    does not make code of its own, and the policy of the frame does not
    let it. The policy is the one the design says, and it is not
    changed to make room for it."""

    run_node("""
        const page = card.srcdocFor();
        const runner = runnerOf(page);
        assert.equal(runner.indexOf('new Function'), -1,
          'the runner makes no function of its own');
        assert.equal(runner.indexOf('eval('), -1,
          'the runner does not run code it is handed');
        const policy = page.split('\\n').find((line) => line.indexOf('Content-Security-Policy') >= 0);
        assert.equal(policy,
          `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; ` +
          `script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:">`,
          'the policy of the frame');
        assert.equal(policy.indexOf('unsafe-eval'), -1,
          'the policy does not let code be made and run');
        assert.ok(policy.indexOf("script-src 'unsafe-inline'") >= 0,
          'the policy lets a script be written in the frame');
    """, extra=FAKE_FRAME)


def test_new_code_replaces_the_old_code() -> None:
    """The card is changed: the frame starts again with the new code, and
    the pictures are drawn by the new code and not by the old one."""

    run_node("""
        const first = 'const DURATION = 5; function draw(ctx, t, w, h) { ctx.t = t; ctx.mark = 1; }';
        const second = 'const DURATION = 3; function draw(ctx, t, w, h) { ctx.t = t; ctx.mark = 2; }';
        const handle = card.mount(box(), {code: first, width: 320, height: 180});
        const state = liveFrame(handle);
        handle.frame.dispatchEvent({type: 'load'});
        await flush();
        const old = await handle.render();
        assert.equal(old.length, 150, 'five seconds of the first card');
        old.forEach((picture) => {
          assert.equal(picture.length, 9, 'a picture of the first card');
          assert.equal(picture[8], 1, 'the first card drew the pictures');
        });
        /* The card is changed. The frame starts again with the new code. */
        handle.setCode(second);
        await flush();
        const fresh = await handle.render();
        assert.equal(fresh.length, 90, 'three seconds of the new card');
        fresh.forEach((picture) => {
          assert.equal(picture[8], 2, 'the new card drew the pictures');
        });
        assert.equal(state.ctx.mark, 2, 'the new card is the one that draws');
        handle.destroy();
    """, extra=FAKE_FRAME + LIVE_FRAME)


def test_two_cards_may_use_the_same_names() -> None:
    """Two cards, one after the other, may both say "const DURATION": the
    code of a card lives in a scope of its own, so the second card does not
    argue with the first one."""

    run_node("""
        const first = 'const DURATION = 3; const x = 1; function draw(ctx, t, w, h) { ctx.t = 0.111; }';
        const second = 'const DURATION = 4; const x = 2; function draw(ctx, t, w, h) { ctx.t = 0.222; }';
        /* The same frame, given a second card. */
        const frame = fakeFrame();
        frame.send({type: 'code', code: first, width: 320, height: 180});
        assert.equal(frame.posted.at(-1).message.type, 'ready', 'the first card is ready');
        frame.send({type: 'code', code: second, width: 320, height: 180});
        const said = frame.posted.at(-1);
        assert.equal(said.message.type, 'ready',
          'the second card is ready: ' + String(said.message.message));
        const mistakes = frame.posted.filter((item) => item.message.type === 'error');
        assert.deepEqual(mistakes.map((item) => item.message.message), [],
          'the cards do not argue with one another');
        /* The second card is the one that draws. */
        frame.send({type: 'render', count: 3});
        await flush();
        const pictures = picturesOf(frame);
        assert.equal(pictures.length, 3, 'three pictures');
        pictures.forEach((item) => {
          assert.equal(millisOf(item), 222, 'the second card drew the pictures');
        });
    """, extra=FAKE_FRAME)


def test_a_new_card_may_use_the_names_of_the_old_one() -> None:
    """The card is changed: the new code says "const DURATION" as the old
    one did, and the new card draws the pictures without a mistake."""

    run_node("""
        const first = 'const DURATION = 3; const x = 1; function draw(ctx, t, w, h) { ctx.t = t; ctx.mark = 1; }';
        const second = 'const DURATION = 4; const x = 2; function draw(ctx, t, w, h) { ctx.t = t; ctx.mark = 2; }';
        const handle = card.mount(box(), {code: first, width: 320, height: 180});
        const state = liveFrame(handle);
        handle.frame.dispatchEvent({type: 'load'});
        await flush();
        const old = await handle.render();
        assert.equal(old.length, 90, 'three seconds of the first card');
        old.forEach((picture) => {
          assert.equal(picture.length, 9, 'a picture of the first card');
          assert.equal(picture[8], 1, 'the first card drew the pictures');
        });
        /* The card is changed, and the new card says the same names. */
        handle.setCode(second);
        await flush();
        const fresh = await handle.render();
        assert.equal(fresh.length, 120, 'four seconds of the new card');
        fresh.forEach((picture) => {
          assert.equal(picture[8], 2, 'the new card drew the pictures');
        });
        assert.equal(state.ctx.mark, 2, 'the new card is the one that draws');
        handle.destroy();
    """, extra=FAKE_FRAME + LIVE_FRAME)


def test_a_code_with_a_mistake_in_it_calls_the_drawing_off() -> None:
    """A card with a mistake in it is told about, and nothing is drawn."""

    run_node("""
        const handle = card.mount(box(), {code: 'const DURATION = 3; function draw( {', width: 320, height: 180});
        const state = liveFrame(handle);
        handle.frame.dispatchEvent({type: 'load'});
        await flush();
        let failure = null;
        await handle.render().then(() => {}, (error) => { failure = error; });
        assert.ok(failure, 'the drawing is called off');
        assert.ok(failure.message.length > 0, failure.message);
        assert.equal(state.ctx.t, null, 'nothing was drawn');
        handle.destroy();
    """, extra=FAKE_FRAME + LIVE_FRAME)


def test_the_runner_of_the_frame_has_no_way_out() -> None:
    """The runner keeps to the frame: it does not reach for the page that
    holds it, for the window above it, for cookies or for storage, and it
    asks for nothing from the network."""

    run_node("""
        const runner = runnerOf(card.srcdocFor());
        assert.equal(runner.indexOf('window.top'), -1, 'the window above is not touched');
        assert.equal(runner.indexOf('document.top'), -1, 'the window above is not touched');
        assert.equal(runner.indexOf('document.parent'), -1, 'the page that holds it is not touched');
        assert.equal(runner.indexOf('cookie'), -1, 'no cookies');
        assert.equal(runner.indexOf('Storage'), -1, 'no storage');
        assert.equal(runner.indexOf('fetch('), -1, 'nothing is fetched');
        assert.equal(runner.indexOf('XMLHttpRequest'), -1, 'nothing is fetched');
        assert.equal(runner.indexOf('importScripts'), -1, 'nothing is fetched');
        assert.equal(runner.indexOf('WebSocket'), -1, 'nothing is fetched');
        /* The only mention of the page that holds the frame is the one
           message the frame sends back. */
        const mentions = runner.split('window.parent').length - 1;
        assert.equal(mentions, 5, 'the frame only posts back');
    """, extra=FAKE_FRAME)




