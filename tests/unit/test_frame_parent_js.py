"""The Frame screen keeps the job of the clip it took the frame from.

The frame is a new picture of the gallery. It says which clip it came
from, so that a Private clip gives a Private frame.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function node(tag, text) {
  const item = {
    tagName: String(tag).toUpperCase(), childNodes: [], parentNode: null,
    attributes: {}, listeners: {}, disabled: false, ownText: text || '',
    className: '', style: {}, value: '', checked: false, hidden: false,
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
    hasAttribute(name) { return this.getAttribute(name) !== null; },
    removeAttribute(name) { delete item.attributes[name]; },
    addEventListener(name, fn) {
      (item.listeners[name] = item.listeners[name] || []).push(fn);
    },
    removeEventListener() {},
    dispatchEvent(event) {
      (item.listeners[event.type] || []).forEach((fn) => fn(event));
    },
    click() { this.dispatchEvent({type: 'click', target: this}); },
    focus() {}, blur() {}
  };
  Object.defineProperty(item, 'textContent', {
    get() {
      return item.ownText + item.childNodes.map((child) => child.textContent).join('');
    },
    set(value) { item.childNodes = []; item.ownText = String(value || ''); }
  });
  item.classList = {
    add() {}, remove() {}, contains() { return false; }, toggle() {}
  };
  return item;
}

/* Every node of a tree, in the order they are in it. */
function walk(root, found) {
  (root.childNodes || []).forEach((child) => { found.push(child); walk(child, found); });
  return found;
}

const imports = [];
const pickers = [];
const videos = [];
let job = null;
let clip = null;
let holdPng = false;
let resolvePng = null;

const ui = {
  el: (tag, className, text) => {
    const item = node(tag, text);
    if (String(tag).toLowerCase() === 'video') {
      item.seeking = false;
      item.readyState = 4;
      item.currentTime = 0;
      item.duration = 4;
      item.videoWidth = 64;
      item.videoHeight = 48;
      item.pause = () => {};
      item.play = () => Promise.resolve();
      videos.push(item);
    }
    return item;
  },
  button: (className, label, action) => {
    const item = node('button', label);
    item.addEventListener('click', action);
    return item;
  },
  clear: (item) => { if (item) item.childNodes = []; },
  emptyState: (text) => node('div', text),
  guideButton: () => node('button'),
  sourcePicker: (options) => { pickers.push(options); return node('div'); },
  canvasToPng: async () => {
    if (!holdPng) return {name: 'frame.png'};
    return new Promise((resolve) => {
      resolvePng = () => resolve({name: 'frame.png'});
    });
  },
  importPicture: async (blob, tool, parentJobId) => {
    imports.push({blob, tool, parentJobId});
    return {job_id: 'frame-job'};
  },
  pickJob: async () => job,
  pickVideo: async () => clip,
  chooseFile: async () => ({name: 'clip.mp4'}),
  toast: () => {},
  artifactUrl: (jobId, artifactId) => '/artifact/' + jobId + '/' + artifactId
};

const document = {
  activeElement: null,
  createElement: (tag) => {
    if (String(tag).toLowerCase() === 'canvas') {
      return {width: 0, height: 0, getContext: () => ({drawImage() {}})};
    }
    return node(tag);
  }
};

/* The browser of a machine that has no file of its own to give. */
const FAKE_URL = {createObjectURL: () => 'blob:one', revokeObjectURL: () => {}};

const window = {
  document,
  addEventListener() {}, removeEventListener() {},
  setTimeout() { return 0; }, clearTimeout() {},
  StudioMac: {
    ui: ui,
    api: {
      messageOf: (err) => String((err && err.message) || err),
      artifactUrl: ui.artifactUrl
    },
    router: {reportError() {}},
    screens: {}
  }
};
window.window = window;

vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'),
  {window, console, document, setTimeout, clearTimeout, URL: FAKE_URL});

const flush = async () => {
  for (let index = 0; index < 8; index += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
};

/* The screen, mounted and ready to work. */
function mount() {
  const root = node('div');
  window.StudioMac.screens['#frame'].mount(root);
  return root;
}

/* The button that saves the frame. */
function saveButton(root) {
  return walk(root, []).filter((item) => item.textContent === 'Save this frame')[0];
}
"""


def run_frame(scenario: str) -> None:
    script = (
        HARNESS
        + "\n(async () => {\n"
        + textwrap.dedent(scenario)
        + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });"
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "frame.js")],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_a_frame_of_a_gallery_clip_names_the_clip_it_came_from() -> None:
    """The frame says which job it was taken from."""

    run_frame(
        """
        const root = mount();
        job = {
          job_id: 'gallery-job',
          artifacts: [{artifact_id: 'artifact-1', url: '/clip.mp4'}]
        };
        await pickers[0].onGallery();
        assert.ok(videos.length, 'the clip is on the screen');
        videos[0].dispatchEvent({type: 'loadedmetadata'});
        saveButton(root).click();
        await flush();
        assert.equal(imports.length, 1, 'the frame was saved');
        assert.equal(imports[0].tool, 'frame');
        assert.equal(imports[0].parentJobId, 'gallery-job',
          'the frame keeps the job of the clip');
        """
    )


def test_a_frame_keeps_its_gallery_job_while_the_png_is_being_saved() -> None:
    """Changing gallery clips while PNG encoding waits keeps the first job."""

    run_frame(
        """
        const root = mount();
        job = {
          job_id: 'gallery-job-a',
          artifacts: [{artifact_id: 'artifact-a', url: '/clip-a.mp4'}]
        };
        await pickers[0].onGallery();
        videos[0].dispatchEvent({type: 'loadedmetadata'});
        holdPng = true;
        saveButton(root).click();
        await flush();
        assert.ok(resolvePng, 'the PNG encode is waiting');
        job = {
          job_id: 'gallery-job-b',
          artifacts: [{artifact_id: 'artifact-b', url: '/clip-b.mp4'}]
        };
        await pickers[0].onGallery();
        resolvePng();
        await flush();
        assert.equal(imports.length, 1, 'the first frame was saved');
        assert.equal(imports[0].parentJobId, 'gallery-job-a',
          'the frame keeps the job it came from');
        """
    )


def test_a_frame_of_a_clip_of_the_library_names_no_job() -> None:
    """A clip of the Videos library is not a job of this Mac."""

    run_frame(
        """
        const root = mount();
        clip = {content_url: '/library.mp4'};
        await pickers[0].onLibrary();
        assert.ok(videos.length, 'the clip is on the screen');
        videos[0].dispatchEvent({type: 'loadedmetadata'});
        saveButton(root).click();
        await flush();
        assert.equal(imports.length, 1, 'the frame was saved');
        assert.equal(imports[0].tool, 'frame');
        assert.equal(imports[0].parentJobId, null,
          'a clip of the library has no job to name');
        """
    )


def test_a_frame_of_a_file_of_this_device_names_no_job() -> None:
    """A file of this device is not a job of this Mac either."""

    run_frame(
        """
        const root = mount();
        await pickers[0].onUpload();
        assert.ok(videos.length, 'the clip is on the screen');
        videos[0].dispatchEvent({type: 'loadedmetadata'});
        saveButton(root).click();
        await flush();
        assert.equal(imports.length, 1, 'the frame was saved');
        assert.equal(imports[0].parentJobId, null,
          'a file of this device has no job to name');
        """
    )
