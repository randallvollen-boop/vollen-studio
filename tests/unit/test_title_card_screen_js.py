"""The Title card screen (#title-card): the engine card, the idea chips,
the writer, the frame, the frames and the clip.

The screen is driven in the DOM-free node harness of
test_now_screens_regressions: no browser, no server, no network. The frame
of the card is the real one, with a window of its own that answers like the
frame in a browser answers.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import subprocess

import pytest


_HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "_now_screens_harness", _HERE / "test_now_screens_regressions.py")
_harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_harness)

WEB = _harness.WEB
GUIDE = _HERE.parent.parent / "docs" / "guide"


# The harness of the Video page loads three files and takes the route from
# the fourth argument. The title card needs one file more: the frame that
# holds the card.
HARNESS = _harness.VIDEO_HARNESS.replace(
    "const ROUTE = process.argv[4];",
    "const ROUTE = process.argv[5];",
).replace(
    "for (const path of [process.argv[1], process.argv[2], process.argv[3]])"
    " vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
    "for (const path of [process.argv[1], process.argv[2], process.argv[3],"
    " process.argv[4]]) vm.runInContext(fs.readFileSync(path, 'utf8'), context);",
)

assert "process.argv[5]" in HARNESS
assert "process.argv[4]" in HARNESS


# What the Mac says about the chat service is in the prelude of the node
# script: the providers, and the one that is in force for the Advisor.


# A program the writer may have written. It is in the prelude of the node
# script, and it is here for the tests that read it.
CARD = """const DURATION = 4;

function draw(ctx, t, w, h) {
  ctx.fillStyle = "#101418";
  ctx.fillRect(0, 0, w, h);
}
"""


PRELUDE = r"""
/* What the Mac says about the chat service: the providers, and the one
   that is in force for the Advisor. */
const PROVIDERS = {
  providers: [
    {id: 'acme', label: 'Acme Chat', short: 'Acme', available: true,
      models: [{id: 'acme-fast', label: 'Acme Fast'},
        {id: 'acme-good', label: 'Acme Good'}]},
    {id: 'other', label: 'Other Chat', short: 'Other', available: true,
      models: [{id: 'other-one', label: 'Other One'}]}
  ],
  in_effect: {
    advisor: {provider: 'acme', model: 'acme-fast'},
    describe: {provider: 'acme', model: 'acme-fast'}
  }
};

/* A program the writer may have written. */
const CARD = 'const DURATION = 4;\n\nfunction draw(ctx, t, w, h) {\n'
  + '  ctx.fillStyle = "#101418";\n  ctx.fillRect(0, 0, w, h);\n}\n';

/* The words the operator writes. */
const DESCRIPTION = 'a quiet title card for a short film';

/* The frame of the card is the real one. The harness has no window of its
   own for it, so it is given one that answers like the frame in a browser
   answers: it says it is ready, and it sends the pictures back. */
const frameEvents = [];
const frameMessages = [];
const mounted = [];
const windowListeners = {};
window.addEventListener = function (name, fn) {
  (windowListeners[name] || (windowListeners[name] = [])).push(fn);
};
window.removeEventListener = function (name, fn) {
  const list = windowListeners[name] || [];
  const at = list.indexOf(fn);
  if (at >= 0) list.splice(at, 1);
};
const realMount = window.StudioMac.titleCardFrame.mount;
/* The harness throws every delay away, and the frame of the card needs a
   timer that is called off when the pictures are there. The delay is kept,
   and the timer is let go of, so that it never holds the script open. */
window.setTimeout = function (fn, delay) {
  const timer = setTimeout(fn, delay || 0);
  if (timer && typeof timer.unref === 'function') timer.unref();
  return timer;
};
window.StudioMac.titleCardFrame.mount = function (host, options) {
  mounted.push(options);
  const handle = realMount(host, options);
  const pictures = [new Uint8Array([137, 80, 78, 71]).buffer,
    new Uint8Array([137, 80, 78, 71, 10]).buffer];
  const win = {postMessage: function (message) {
    frameEvents.push(message);
    if (!message) return;
    if (message.type === 'code') {
      setTimeout(function () { send({type: 'ready', duration: 4}); }, 0);
      return;
    }
    if (message.type === 'render') {
      setTimeout(function () {
        pictures.forEach((buffer, index) => {
          send({type: 'frame', i: index, png: buffer});
        });
        send({type: 'done', count: pictures.length});
      }, 0);
    }
  }};
  function send(data) {
    frameMessages.push(data);
    (windowListeners.message || []).forEach((fn) => {
      fn({type: 'message', source: win, data: data});
    });
  }
  handle.frame.contentWindow = win;
  handle.send = send;
  handle.pictures = pictures;
  return handle;
};

/* The Mac is asked about the chat service, and it answers. */
const realGet = api.get;
api.get = function (path, options) {
  if (path === '/api/advisor/options') return Promise.resolve(PROVIDERS);
  return realGet(path, options);
};
/* Some tests ask about other services: the Mac answers with what the test
   says. */
function useOptions(answer) {
  const before = api.get;
  api.get = function (path, options) {
    if (path === '/api/advisor/options') return Promise.resolve(answer);
    return before(path, options);
  };
}
/* The choice of the writer is saved in the preferences. */
api.patch = function (path, body) {
  calls.post.push({path: path, body: body});
  return Promise.resolve({});
};
/* The pictures of the card go up as one file. */
const uploads = [];
api.upload = function (path, body, headers) {
  uploads.push({path: path, body: body, headers: headers});
  return Promise.resolve({
    job_id: 'frames-job', source: 'upload', role: 'source_video',
    frames: 2, width: 1280, height: 720, fps: 30});
};
const routes = [];
window.StudioMac.router.go = function (route) { routes.push(route); };

async function open() {
  const root = node('div');
  document.body.appendChild(root);
  const handle = window.StudioMac.screens['#title-card'].mount(root);
  await flush(); await flush();
  return {root: root, handle: handle};
}
function testid(root, name) {
  const node = root.querySelector('[data-testid="' + name + '"]');
  assert.ok(node, 'missing ' + name);
  return node;
}
function sayWords(root, text) {
  const field = testid(root, 'title-card-words');
  field.value = text;
  field.dispatchEvent({type: 'input', target: field});
  return field;
}
function lastPost(path) {
  const list = calls.post.filter((item) => item.path === path);
  return list.length ? list[list.length - 1] : null;
}
/* The studio asks once before the words go out. */
async function agree() {
  await flush();
  const sheet = document.getElementById('overlay-root');
  const send = sheet.querySelector('[data-testid="egress-confirm"]');
  assert.ok(send, 'the studio did not ask to send the words');
  send.click();
  await flush();
}
/* Write a card, and let the frame take the code. */
async function writeCard(root) {
  sayWords(root, DESCRIPTION);
  testid(root, 'title-card-write').click();
  await agree();
  const call = lastPost('/api/title-card/write');
  assert.ok(call, 'the writer was not asked');
  call.resolve({code: CARD, duration: 4, provider: 'acme', model: 'acme-fast'});
  await flush(); await flush();
  const frame = root.querySelector('iframe');
  assert.ok(frame, 'the frame of the card is not there');
  frame.dispatchEvent({type: 'load', target: frame});
  await flush();
  return call;
}
"""


def run(assertions: str) -> None:
    script = (HARNESS + PRELUDE + "\n(async () => {\n" + assertions
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "title-card-frame.js"), str(WEB / "title-card.js"), "#title-card"],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def names_of_frames(indices: list[int]) -> list[str]:
    """The names the screen gives the pictures, asked of node itself."""

    script = (HARNESS + PRELUDE + "\n(async () => {\n"
              "  const wanted = " + json.dumps(indices) + ";\n"
              "  const names = wanted.map((index) => window.StudioMac.titleCard.frameName(index));\n"
              "  console.log(JSON.stringify(names));\n"
              + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n")
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js"), str(WEB / "components.js"),
         str(WEB / "title-card-frame.js"), str(WEB / "title-card.js"), "#title-card"],
        text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout
    line = [row for row in result.stdout.splitlines() if row.startswith("[")][0]
    return json.loads(line)


def test_the_names_of_the_pictures_are_the_ones_the_server_asks_for() -> None:
    """The server asks for frame_00001.png and the like: the names the
    screen makes must be those, and they must run on without a gap."""

    from studio_mac.api.title_card import TITLE_CARD_FRAME_NAME

    indices = list(range(12)) + [599]
    names = names_of_frames(indices)
    assert len(names) == len(indices)
    numbers = []
    for index, name in zip(indices, names):
        match = TITLE_CARD_FRAME_NAME.fullmatch(name)
        assert match is not None, f"{name} is not a name the server takes"
        numbers.append(int(match.group(1)))
    # The first picture is the first one, and the numbers run on without a gap.
    assert numbers[0] == 1
    assert numbers == [index + 1 for index in indices]
    assert names[0] == "frame_00001.png"
    assert names[9] == "frame_00010.png"
    assert names[-1] == "frame_00600.png"


def test_the_route_opens_the_screen() -> None:
    run("""
        const screen = await open();
        const heading = testid(screen.root, 'title-card-title');
        assert.equal(heading.textContent, 'Title card');
        assert.ok(screen.root.querySelector('[data-testid="title-card-engine"]'),
          'no engine card');
        assert.ok(screen.root.querySelector('[data-testid="title-card-words"]'),
          'no words box');
        // The engine card says where the writer runs: there is no second
        // badge above it that could say something else.
        assert.equal(screen.root.querySelector('[data-testid="title-card-badge"]'),
          null, 'a badge besides the engine card');
        const guide = screen.root.querySelector('[data-testid="guide-link"]');
        assert.ok(guide, 'no way into the guide');
        assert.equal(guide.href, '/guide/title-card');
    """)


def test_the_engine_card_names_the_writer_and_change_opens_its_options() -> None:
    run("""
        const screen = await open();
        const name = testid(screen.root, 'title-card-engine-name');
        assert.equal(name.textContent, 'Acme');
        const where = testid(screen.root, 'title-card-engine-where');
        assert.equal(where.textContent, 'Cloud · uses your key');
        assert.equal(where.textContent.indexOf('Acme'), -1,
          'the second line does not say the name again');
        const change = testid(screen.root, 'title-card-engine-change');
        change.click();
        await flush();
        const sheet = document.getElementById('overlay-root');
        const provider = sheet.querySelector('[data-testid="title-card-provider-acme"]');
        assert.ok(provider, 'the options of the writer have no provider');
        const model = sheet.querySelector('[data-testid="title-card-model-acme-good"]');
        assert.ok(model, 'the options of the writer have no model');
    """)


def test_the_engine_card_is_the_card_of_every_screen() -> None:
    """The title card shows the card of every screen: the same box, the
    same two lines, the same Change."""

    run("""
        const screen = await open();
        const card = testid(screen.root, 'title-card-engine');
        assert.ok(card.classList.contains('engine-card'),
          'the card of the title card is not the shared engine card');
        const change = testid(screen.root, 'title-card-engine-change');
        assert.equal(change.className, 'ds-btn ds-btn--secondary ds-btn--sm');
    """)


def test_the_engine_card_says_that_a_service_at_home_is_free() -> None:
    """The custom service at home, on the tailnet or on this Mac, keeps the
    words in the house and costs nothing."""

    run("""
        useOptions({
          providers: [
            {id: 'custom', label: 'Custom', short: 'Custom', available: true,
              models: [{id: 'house', label: 'House'}]}
          ],
          in_effect: {advisor: {provider: 'custom', model: 'house'}},
          agent: {providers: ['custom'], custom_local: true}
        });
        const screen = await open();
        const name = testid(screen.root, 'title-card-engine-name');
        assert.equal(name.textContent, 'Custom');
        const where = testid(screen.root, 'title-card-engine-where');
        assert.equal(where.textContent, 'At home · Free');
    """)


def test_the_engine_card_says_where_the_words_go_when_the_service_is_away() -> None:
    """A custom service that is not at home takes the words, and the card
    says so."""

    run("""
        useOptions({
          providers: [
            {id: 'custom', label: 'Custom', short: 'Custom', available: true,
              models: [{id: 'house', label: 'House'}]}
          ],
          in_effect: {advisor: {provider: 'custom', model: 'house'}},
          agent: {providers: ['custom'], custom_local: false}
        });
        const screen = await open();
        const where = testid(screen.root, 'title-card-engine-where');
        assert.equal(where.textContent,
          'Your words go to this service, and nowhere else.');
    """)


def test_the_engine_card_says_where_the_words_go_when_the_service_is_unknown() -> None:
    """A service that may not be used is not named, and the card says where
    the words go."""

    run("""
        useOptions({
          providers: [
            {id: 'other', label: 'Other Chat', short: 'Other', available: true,
              models: [{id: 'other-one', label: 'Other One'}]}
          ],
          in_effect: {advisor: {provider: 'gone', model: 'other-one'}}
        });
        const screen = await open();
        const name = testid(screen.root, 'title-card-engine-name');
        assert.equal(name.textContent, 'The chat service');
        const where = testid(screen.root, 'title-card-engine-where');
        assert.equal(where.textContent,
          'Your words go to this service, and nowhere else.');
    """)


def test_an_idea_fills_the_words() -> None:
    run("""
        const screen = await open();
        const chip = testid(screen.root, 'title-card-idea-logo');
        chip.click();
        const words = testid(screen.root, 'title-card-words');
        assert.ok(words.value.length > 10, 'the idea filled nothing');
        assert.equal(words.value, window.StudioMac.titleCard.ideas[1].words);
    """)


def test_write_asks_the_writer_and_mounts_the_frame_with_the_code() -> None:
    run("""
        const screen = await open();
        const call = await writeCard(screen.root);
        assert.equal(call.body.description, DESCRIPTION);
        assert.equal(call.body.shape, 'landscape');
        assert.equal(call.body.previous_code, null);
        assert.equal(call.body.change, null);
        assert.equal(call.body.offbox_consent, true);
        assert.equal(mounted.length, 1, 'the frame was not mounted');
        assert.equal(mounted[0].code, CARD);
        assert.equal(mounted[0].width, 1280);
        assert.equal(mounted[0].height, 720);
        const sent = frameEvents.filter((item) => item && item.type === 'code');
        assert.equal(sent.length, 1, 'the frame was never given the code');
        assert.equal(sent[0].code, CARD);
        const stage = testid(screen.root, 'title-card-stage');
        const frame = stage.querySelector('iframe');
        assert.equal(frame.getAttribute('sandbox'), 'allow-scripts');
        assert.equal(frame.getAttribute('allow-same-origin'), null);
        const status = testid(screen.root, 'title-card-status');
        assert.ok(status.textContent.indexOf('Acme Chat') >= 0, status.textContent);
    """)


def test_a_remix_sends_the_code_it_changes() -> None:
    run("""
        const screen = await open();
        await writeCard(screen.root);
        const change = testid(screen.root, 'title-card-remix-words');
        change.value = 'make the words bigger';
        change.dispatchEvent({type: 'input', target: change});
        testid(screen.root, 'title-card-remix').click();
        await flush();
        const call = lastPost('/api/title-card/write');
        assert.equal(call.body.previous_code, CARD);
        assert.equal(call.body.change, 'make the words bigger');
        assert.equal(call.body.description, DESCRIPTION);
    """)


def test_make_sends_the_frames_and_then_asks_for_a_clip() -> None:
    run("""
        const screen = await open();
        await writeCard(screen.root);
        testid(screen.root, 'title-card-make').click();
        await flush(); await flush(); await flush();
        assert.equal(uploads.length, 1, 'the frames were not sent up');
        assert.equal(uploads[0].path, '/api/title-card/frames');
        const head = uploads[0].headers['Content-Type'];
        assert.ok(head.indexOf('multipart/form-data') === 0, head);
        const bytes = uploads[0].body;
        /* The body holds the zip of the pictures, and the three numbers. */
        let text = '';
        let zipAt = -1;
        for (let index = 0; index < bytes.length; index += 1) {
          text += String.fromCharCode(bytes[index]);
          if (zipAt < 0 && index > 0 && bytes[index - 1] === 0x50 && bytes[index] === 0x4b) {
            zipAt = index - 1;
          }
        }
        assert.ok(zipAt >= 0, 'the body holds no zip of pictures');
        assert.ok(text.indexOf('name="frames"') >= 0, text.slice(0, 200));
        assert.ok(text.indexOf('name="width"') >= 0, text.slice(0, 200));
        assert.ok(text.indexOf('name="height"') >= 0, text.slice(0, 200));
        assert.ok(text.indexOf('name="fps"') >= 0, text.slice(0, 200));
        assert.ok(text.indexOf('1280') >= 0, 'the width was not sent');
        assert.ok(text.indexOf('720') >= 0, 'the height was not sent');
        const job = lastPost('/api/jobs');
        assert.ok(job, 'the clip was not asked for');
        assert.equal(job.body.connector_id, 'local_ffmpeg');
        assert.equal(job.body.capability, 'title_card');
        assert.equal(job.body.engine_id, 'ffmpeg');
        assert.equal(job.body.inputs.length, 1);
        assert.equal(job.body.inputs[0].role, 'source_video');
        assert.equal(job.body.inputs[0].source, 'upload');
        assert.equal(job.body.inputs[0].id, 'frames-job');
        job.resolve({job_id: 'clip-job'});
        await flush();
        const poll = calls.get.filter((item) => item.path === '/api/jobs/clip-job')
          .at(-1);
        assert.ok(poll, 'the clip was not polled');
        poll.resolve({job_id: 'clip-job', state: 'completed', artifacts: [
          {artifact_id: 'a1', media_type: 'video', mime_type: 'video/mp4',
            url: '/p/clip.mp4'}]});
        await flush();
        const clip = testid(screen.root, 'title-card-clip');
        assert.equal(clip.src, '/p/clip.mp4');
        const open_ = testid(screen.root, 'title-card-open-gallery');
        open_.click();
        assert.deepEqual(routes, ['#gallery']);
    """)


def test_the_words_of_a_refusal_are_shown() -> None:
    run("""
        const screen = await open();
        sayWords(screen.root, DESCRIPTION);
        testid(screen.root, 'title-card-write').click();
        await agree();
        const call = lastPost('/api/title-card/write');
        call.reject(new Error('The chat service is not set up.'));
        await flush();
        const status = testid(screen.root, 'title-card-status');
        assert.equal(status.textContent, 'The chat service is not set up.');
        assert.ok(status.className.indexOf('status--error') >= 0, status.className);
    """)


def test_another_shape_puts_the_card_away() -> None:
    run("""
        const screen = await open();
        await writeCard(screen.root);
        testid(screen.root, 'title-card-shape-portrait').click();
        await flush();
        assert.equal(screen.root.querySelector('iframe'), null,
          'the card of the old shape is still there');
        const status = testid(screen.root, 'title-card-status');
        assert.ok(status.textContent.indexOf('shape') >= 0, status.textContent);
        /* The card must be written again, for the shape that is on. */
        testid(screen.root, 'title-card-make').click();
        await flush();
        const said = testid(screen.root, 'title-card-status');
        assert.ok(said.textContent.indexOf('Write the card first') >= 0, said.textContent);
        assert.equal(uploads.length, 0, 'a card of no shape was sent up');
    """)


# --------------------------------------------------------------------------
# The parts of the studio around the screen
# --------------------------------------------------------------------------


def test_the_route_is_in_the_tables_of_the_app() -> None:
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert "'#title-card': '#tools'," in app
    assert "'title-card': 'Clip'," in app
    icons = app.split("const TOOL_ICON = {", 1)[1].split("};", 1)[0]
    assert "'title-card':" in icons
    # Every tool of the Tools page has an icon of its own.
    used = re.findall(r"'([a-z-]+)': '([a-z-]+)'", icons)
    names = [name for name, _ in used]
    icons_of = [icon for _, icon in used]
    assert len(set(icons_of)) == len(icons_of), icons_of
    assert names.count("title-card") == 1


def test_the_screen_is_loaded_after_the_frame_of_the_card() -> None:
    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert index.index("/web/title-card-frame.js") < index.index("/web/title-card.js")
    assert index.count("/web/title-card.js") == 1


def test_the_styles_of_the_card_are_small_and_have_no_gradient() -> None:
    css = (WEB / "app.css").read_text(encoding="utf-8")
    at = css.index(".title-card-engine")
    section = css[at:]
    assert "gradient" not in section


def test_the_guide_has_a_page_for_the_card() -> None:
    page = (GUIDE / "title-card.md").read_text(encoding="utf-8")
    assert page.startswith("# Title card")
    index = (GUIDE / "index.md").read_text(encoding="utf-8")
    assert "[Title card](title-card.md)" in index


@pytest.mark.parametrize("name", ["title-card"])
def test_the_page_of_the_guide_answers(name: str) -> None:
    from studio_mac.api.guide import render_markdown
    page = (GUIDE / f"{name}.md").read_text(encoding="utf-8")
    html = render_markdown(page, name)
    assert "<h1" in html
    assert "Title card" in html
