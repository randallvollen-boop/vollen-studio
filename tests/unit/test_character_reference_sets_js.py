"""Executable unit coverage for the pictures of a character.

The shared state helpers and the Libraries editor are loaded as they are
and driven here: the routes the editor calls, the order it asks for, and
the words that are not saved yet.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def run_state_node(assertions: str) -> None:
    """Load the shared web state without a DOM, then run JavaScript assertions."""

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const state = context.window.StudioMac.state;
        """
    ) + "\n(async () => {\n" + assertions + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n"
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "state.js")],
        text=True,
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


HARNESS = textwrap.dedent(
    """
    const assert = require('node:assert/strict');
    const fs = require('node:fs');
    const vm = require('node:vm');

    /* ---- a very small DOM: enough for the Libraries screen ---- */

    function selectorParts(selector) {
      const text = String(selector || '').trim();
      const parts = {tag: null, classes: [], id: null, attrs: []};
      let rest = text;
      const tagMatch = rest.match(/^[a-zA-Z][a-zA-Z0-9-]*/);
      if (tagMatch) {
        parts.tag = tagMatch[0].toUpperCase();
        rest = rest.slice(tagMatch[0].length);
      }
      const attrRe = /\\[([^\\]=]+)(?:=["']?([^\\]"']*)["']?)?\\]/g;
      let match = attrRe.exec(rest);
      while (match !== null) {
        parts.attrs.push({name: match[1].trim(),
          value: match[2] === undefined ? null : match[2]});
        match = attrRe.exec(rest);
      }
      rest = rest.replace(/\\[[^\\]]*\\]/g, '');
      const classRe = /\\.([a-zA-Z0-9_-]+)/g;
      match = classRe.exec(rest);
      while (match !== null) {
        parts.classes.push(match[1]);
        match = classRe.exec(rest);
      }
      const idMatch = rest.match(/#([a-zA-Z0-9_-]+)/);
      if (idMatch) parts.id = idMatch[1];
      return parts;
    }

    function matchesSelector(node, parts) {
      if (!node || node.nodeType !== 1) return false;
      if (parts.tag && node.tagName !== parts.tag) return false;
      if (parts.id && node.id !== parts.id) return false;
      const classes = String(node.className || '').split(/\\s+/);
      for (const name of parts.classes) {
        if (classes.indexOf(name) < 0) return false;
      }
      for (const attr of parts.attrs) {
        if (!node.hasAttribute(attr.name)) return false;
        if (attr.value !== null && node.getAttribute(attr.name) !== attr.value) {
          return false;
        }
      }
      return true;
    }

    function findAll(root, selector) {
      const parts = selectorParts(selector);
      const found = [];
      const walk = (node) => {
        node.childNodes.forEach((child) => {
          if (matchesSelector(child, parts)) found.push(child);
          walk(child);
        });
      };
      walk(root);
      return found;
    }

    function makeNode(tag) {
      const node = {
        nodeType: 1,
        tagName: String(tag || 'div').toUpperCase(),
        childNodes: [],
        parentNode: null,
        attributes: {},
        style: {},
        dataset: {},
        value: '',
        hidden: false,
        disabled: false,
        id: '',
        className: '',
        ownText: '',
        listeners: {},
        appendChild: function (child) {
          if (!child) return child;
          if (child.parentNode) child.parentNode.removeChild(child);
          child.parentNode = node;
          node.childNodes.push(child);
          return child;
        },
        removeChild: function (child) {
          const index = node.childNodes.indexOf(child);
          if (index >= 0) node.childNodes.splice(index, 1);
          child.parentNode = null;
          return child;
        },
        replaceChild: function (fresh, old) {
          const index = node.childNodes.indexOf(old);
          if (index >= 0) {
            node.childNodes[index] = fresh;
            fresh.parentNode = node;
            old.parentNode = null;
          }
          return old;
        },
        setAttribute: function (name, value) {
          node.attributes[name] = String(value);
        },
        getAttribute: function (name) {
          return Object.prototype.hasOwnProperty.call(node.attributes, name)
            ? node.attributes[name] : null;
        },
        removeAttribute: function (name) {
          delete node.attributes[name];
        },
        hasAttribute: function (name) {
          return Object.prototype.hasOwnProperty.call(node.attributes, name);
        },
        addEventListener: function (name, fn) {
          if (!node.listeners[name]) node.listeners[name] = [];
          node.listeners[name].push(fn);
        },
        dispatchEvent: function (event) {
          const name = event && event.type;
          (node.listeners[name] || []).forEach((fn) => fn.call(node, event));
          return true;
        },
        click: function () {
          node.dispatchEvent({type: 'click', target: node});
        },
        focus: function () {},
        remove: function () {
          if (node.parentNode) node.parentNode.removeChild(node);
        },
        contains: function (other) {
          if (other === node) return true;
          return node.childNodes.some((child) =>
            child.contains && child.contains(other));
        },
        querySelector: function (selector) {
          return findAll(node, selector)[0] || null;
        },
        querySelectorAll: function (selector) {
          return findAll(node, selector);
        }
      };
      Object.defineProperty(node, 'firstChild', {
        get: function () { return node.childNodes[0] || null; }
      });
      Object.defineProperty(node, 'textContent', {
        get: function () {
          return node.ownText + node.childNodes
            .map((child) => child.textContent || '').join('');
        },
        set: function (value) {
          node.childNodes.forEach((child) => { child.parentNode = null; });
          node.childNodes = [];
          node.ownText = String(value === undefined || value === null ? '' : value);
        }
      });
      node.classList = {
        add: function (name) {
          const list = node.className.split(/\\s+/).filter(Boolean);
          if (list.indexOf(name) < 0) list.push(name);
          node.className = list.join(' ');
        },
        remove: function (name) {
          node.className = node.className.split(/\\s+/)
            .filter((item) => item && item !== name).join(' ');
        },
        contains: function (name) {
          return node.className.split(/\\s+/).indexOf(name) >= 0;
        },
        toggle: function (name, on) {
          if (on === undefined) {
            if (node.classList.contains(name)) node.classList.remove(name);
            else node.classList.add(name);
            return;
          }
          if (on) node.classList.add(name);
          else node.classList.remove(name);
        }
      };
      return node;
    }

    const document = {
      createElement: function (tag) { return makeNode(tag); },
      createElementNS: function (ns, tag) { return makeNode(tag); },
      getElementById: function () { return null; },
      querySelector: function (selector) {
        return findAll(document.body, selector)[0] || null;
      },
      querySelectorAll: function (selector) {
        return findAll(document.body, selector);
      },
      body: makeNode('body')
    };

    const window = {
      location: {hash: '#libraries?tab=character'},
      history: {replaceState: function () {}},
      sessionStorage: {
        getItem: function () { return null; },
        setItem: function () {}
      },
      setTimeout: setTimeout,
      clearTimeout: clearTimeout,
      addEventListener: function () {},
      removeEventListener: function () {},
      document: document
    };
    window.window = window;

    const context = vm.createContext({
      window: window,
      document: document,
      console: console,
      setTimeout: setTimeout,
      clearTimeout: clearTimeout,
      AbortController: AbortController
    });

    /* ---- the character as the Mac says it ---- */

    let character = {
      asset_id: 'root-1',
      kind: 'character',
      display_name: 'Mara',
      mime_type: 'image/png',
      byte_size: 12,
      content_url: '/api/assets/root-1/content?v=front',
      appearance_note: '',
      reference_images: [
        {asset_id: 'root-1',
          content_url: '/api/assets/root-1/content?v=front',
          thumbnail_url: '/api/assets/root-1/thumbnail?v=front'},
        {asset_id: 'child-1',
          content_url: '/api/assets/child-1/content?v=side',
          thumbnail_url: '/api/assets/child-1/thumbnail?v=side'}
      ]
    };
    const calls = [];
    const errors = [];
    const sheets = [];
    let failing = false;

    function copyCharacter() {
      return JSON.parse(JSON.stringify(character));
    }

    function reorder(ids) {
      const byId = {};
      character.reference_images.forEach((picture) => {
        byId[picture.asset_id] = picture;
      });
      const pictures = ids.map((id) => byId[id]);
      character.reference_images = character.reference_images.map((row, index) => ({
        asset_id: row.asset_id,
        content_url: pictures[index].content_url.replace(pictures[index].asset_id, row.asset_id),
        thumbnail_url: pictures[index].thumbnail_url.replace(pictures[index].asset_id, row.asset_id)
      }));
    }

    function addPicture() {
      const id = 'child-' + character.reference_images.length;
      character.reference_images.push({
        asset_id: id,
        content_url: '/api/assets/' + id + '/content?v=new',
        thumbnail_url: '/api/assets/' + id + '/thumbnail?v=new'
      });
    }

    function refuse(reason) {
      const error = new Error(reason || 'That change did not go through.');
      error.status = 400;
      error.code = 'invalid_request';
      return error;
    }

    const api = {
      get: function (path) {
        calls.push({method: 'GET', path: path});
        if (path.indexOf('/api/assets?kind=character') === 0) {
          return Promise.resolve({items: [copyCharacter()]});
        }
        return Promise.resolve({items: []});
      },
      post: function (path) {
        calls.push({method: 'POST', path: path});
        return Promise.resolve(copyCharacter());
      },
      patch: function (path, body) {
        calls.push({method: 'PATCH', path: path, body: body});
        if (failing) return Promise.reject(refuse());
        const payload = body || {};
        if (payload.appearance_note !== undefined) {
          character.appearance_note = String(payload.appearance_note);
        }
        if (Array.isArray(payload.reference_asset_ids)) {
          reorder(payload.reference_asset_ids);
        }
        return Promise.resolve(copyCharacter());
      },
      del: function (path) {
        calls.push({method: 'DELETE', path: path});
        if (failing) return Promise.reject(refuse());
        const parts = String(path).split('/');
        const id = parts[parts.length - 1];
        character.reference_images = character.reference_images
          .filter((picture) => picture.asset_id !== id);
        return Promise.resolve(copyCharacter());
      },
      upload: function (path, body, headers) {
        calls.push({method: 'UPLOAD', path: path, headers: headers});
        if (failing) return Promise.reject(refuse());
        addPicture();
        return Promise.resolve(copyCharacter());
      },
      messageOf: function (err) {
        return (err && err.message) || 'Something went wrong.';
      },
      codeOf: function (err) {
        return (err && err.code) || 'error';
      }
    };

    /* ---- the shared UI, only as much as the screen uses ---- */

    const ui = {
      el: function (tag, className, text) {
        const node = makeNode(tag);
        if (className) node.className = className;
        if (text !== undefined && text !== null) node.textContent = String(text);
        return node;
      },
      button: function (className, label, onClick, options) {
        const opts = options || {};
        const node = makeNode('button');
        node.type = 'button';
        if (className) node.className = className;
        if (label !== undefined && label !== null && label !== '') {
          node.appendChild(ui.el('span', 'btn-label', String(label)));
        }
        if (opts.testid) node.setAttribute('data-testid', opts.testid);
        if (opts.ariaLabel) node.setAttribute('aria-label', opts.ariaLabel);
        if (opts.title) node.setAttribute('title', opts.title);
        if (opts.disabled) node.disabled = true;
        if (typeof onClick === 'function') node.addEventListener('click', onClick);
        return node;
      },
      iconButton: function (name, label, onClick, options) {
        const opts = options || {};
        const node = makeNode('button');
        node.type = 'button';
        node.setAttribute('aria-label', opts.ariaLabel || label || name);
        node.setAttribute('title', opts.title || label || name);
        if (opts.testid) node.setAttribute('data-testid', opts.testid);
        if (typeof onClick === 'function') node.addEventListener('click', onClick);
        return node;
      },
      icon: function () { return makeNode('span'); },
      removableChip: function (label) { return ui.el('span', 'chip', label); },
      clear: function (node) {
        while (node && node.firstChild) node.removeChild(node.firstChild);
        return node;
      },
      mount: function (parent) {
        Array.prototype.slice.call(arguments, 1).forEach((child) => {
          if (child === null || child === undefined) return;
          parent.appendChild(child);
        });
        return parent;
      },
      openSheet: function (options) {
        const opts = options || {};
        const dialog = makeNode('dialog');
        const head = makeNode('div', 'sheet-head');
        head.appendChild(ui.el('h2', 'sheet-title', opts.title || ''));
        dialog.appendChild(head);
        const body = makeNode('div', 'stack sheet-body');
        dialog.appendChild(body);
        if (opts.body) ui.mount(body, opts.body);
        const sheet = {
          dialog: dialog,
          body: body,
          head: head,
          tools: makeNode('div'),
          close: function () { ui.closeDialog(dialog); },
          setDock: function () { return null; }
        };
        sheets.push(sheet);
        return sheet;
      },
      closeDialog: function (node) {
        if (node && node.parentNode) node.parentNode.removeChild(node);
      },
      toast: function () {},
      setLabel: function (node, text) {
        if (!node) return node;
        const label = node.querySelector('.btn-label');
        if (label) label.textContent = String(text);
        else node.textContent = String(text);
        return node;
      },
      skeletons: function (count) {
        const holder = ui.el('div', 'row');
        for (let index = 0; index < count; index += 1) {
          holder.appendChild(ui.el('div', 'skeleton'));
        }
        return holder;
      },
      emptyState: function (text) { return ui.el('div', 'empty', text); },
      errorPanel: function (text) { return ui.el('div', 'error', text); },
      guideButton: function () { return makeNode('span'); },
      askText: function () { return Promise.resolve(''); },
      chooseFiles: function () { return Promise.resolve([]); },
      chooseFile: function () { return Promise.resolve(null); },
      toPng: function (file) { return Promise.resolve(file); },
      uploadEach: function (files, button, uploadOne) {
        const list = (files || []).slice(0, 30);
        const label = button.textContent;
        button.disabled = true;
        let done = 0;
        let firstError = null;
        return (async function () {
          try {
            for (let index = 0; index < list.length; index += 1) {
              try {
                await uploadOne(list[index]);
                done += 1;
              } catch (err) {
                if (!firstError) firstError = err;
              }
            }
          } finally {
            button.disabled = false;
            ui.setLabel(button, label);
          }
          return {done: done, failed: list.length - done, skipped: 0,
            firstError: firstError};
        })();
      },
      batchMessage: function (result) {
        return 'Uploaded ' + (result && result.done ? result.done : 0) + '.';
      },
      confirmDanger: function () { return Promise.resolve(false); },
      readWork: function () { return null; },
      saveWork: function () {},
      clearWork: function () {},
      WORK_KEYS: {pose: 'studio-mac-pose-work'}
    };

    /* ---- the screen ---- */

    window.StudioMac = {
      screens: {},
      ui: ui,
      api: api,
      router: {
        go: function () {},
        reportError: function (err) { errors.push(err); }
      },
      covers: {
        sweepState: function () { return new Promise(function () {}); },
        linksOf: function () { return Promise.resolve({}); },
        watchSweep: function () { return function () {}; }
      },
      fmt: {clipLength: function () { return '0:00'; }, bytes: function () { return ''; }},
      wording: {this: function () { return 'this Mac'; }}
    };

    vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
    vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);

    const root = makeNode('div');
    const screen = window.StudioMac.screens['#libraries'].mount(root);

    function settle() {
      return new Promise(function (resolve) { setTimeout(resolve, 0); });
    }

    const ready = (async function () {
      await settle();
      await settle();
      await settle();
    })();
    """
)


def run_libraries_node(assertions: str) -> None:
    """Mount the Libraries screen on a very small DOM, then assert."""

    script = HARNESS + "\n(async () => {\n" + assertions + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n"
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(WEB / "state.js"),
            str(WEB / "libraries.js"),
        ],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_a_picture_of_a_library_brings_its_own_set() -> None:
    """A character has its pictures in order; every other picture is one."""

    run_state_node(
        """
        const one = state.referencePictures({asset_id: 'a', content_url: '/c'});
        assert.equal(one.length, 1);
        assert.equal(one[0].asset_id, 'a');
        assert.equal(one[0].content_url, '/c');

        const set = state.referencePictures({asset_id: 'a', reference_images: [
          {asset_id: 'a'}, {asset_id: 'b'}
        ]});
        assert.deepEqual(Array.from(set, (item) => item.asset_id), ['a', 'b']);

        const none = state.referencePictures({});
        assert.equal(none.length, 0);
        """
    )


def test_the_front_of_every_pick_comes_before_the_other_views() -> None:
    """A pick the operator made is never pushed out by a second view."""

    run_state_node(
        """
        const picks = [
          {asset_id: 'r1', reference_images: [{asset_id: 'r1'}, {asset_id: 'c1'}]},
          {asset_id: 'r2', reference_images: [{asset_id: 'r2'}]}
        ];
        const two = state.referencePicturesWithin(picks, 2);
        assert.deepEqual(Array.from(two, (entry) => entry.picture.asset_id),
          ['r1', 'r2']);
        const three = state.referencePicturesWithin(picks, 3);
        assert.deepEqual(Array.from(three, (entry) => entry.picture.asset_id),
          ['r1', 'r2', 'c1']);
        assert.equal(state.referencePicturesWithin(picks, 0).length, 0);
        """
    )


def test_the_editor_of_a_character_adds_a_picture_and_keeps_the_words() -> None:
    """The picture is added by the route of the set; the words stay."""

    run_libraries_node(
        """
        await ready;
        const tile = root.querySelector('[data-testid="libraries-tile"]');
        assert.ok(tile, 'the character is in the library');
        tile.click();
        const sheet = sheets[sheets.length - 1];
        const editor = sheet.body.querySelector('[data-testid="libraries-character-editor"]');
        assert.ok(editor, 'the editor of the character is open');
        const cells = editor.querySelectorAll('[data-testid="libraries-character-picture"]');
        assert.equal(cells.length, 2);
        assert.ok(cells[0].textContent.indexOf('Front') >= 0, 'the first is the front');

        const note = editor.querySelector('[data-testid="libraries-character-note"]');
        note.value = 'Green eyes and dark hair';
        window.StudioMac.ui.chooseFiles = function () {
          return Promise.resolve([{name: 'a.png', type: 'image/png'}]);
        };
        editor.querySelector('[data-testid="libraries-character-add-picture"]').click();
        await settle();
        await settle();

        const uploads = calls.filter((call) => call.method === 'UPLOAD');
        assert.equal(uploads.length, 1);
        assert.equal(uploads[0].path, '/api/assets/root-1/references');
        assert.equal(uploads[0].headers['Content-Type'], 'image/png');
        assert.equal(
          editor.querySelectorAll('[data-testid="libraries-character-picture"]').length, 3);
        assert.equal(note.value, 'Green eyes and dark hair');
        """
    )


def test_the_editor_of_a_character_moves_and_takes_a_picture_away() -> None:
    """The order asked for is the order the Mac last said."""

    run_libraries_node(
        """
        await ready;
        root.querySelector('[data-testid="libraries-tile"]').click();
        const sheet = sheets[sheets.length - 1];
        const editor = sheet.body.querySelector('[data-testid="libraries-character-editor"]');
        const note = editor.querySelector('[data-testid="libraries-character-note"]');
        note.value = 'Green eyes and dark hair';

        const later = editor.querySelectorAll('[data-testid="libraries-character-later"]');
        later[0].click();
        await settle();
        await settle();
        const patches = calls.filter((call) => call.method === 'PATCH');
        assert.equal(patches.length, 1);
        assert.equal(patches[0].path, '/api/assets/root-1');
        assert.deepEqual(Array.from(patches[0].body.reference_asset_ids),
          ['child-1', 'root-1']);
        assert.equal(note.value, 'Green eyes and dark hair');

        const moved = editor.querySelectorAll('[data-testid="libraries-character-picture"]');
        assert.equal(moved[0].getAttribute('data-asset-id'), 'root-1');
        assert.equal(moved[0].querySelector('img').src, '/api/assets/root-1/thumbnail?v=side');
        const removes = editor.querySelectorAll('[data-testid="libraries-character-remove"]');
        removes[1].click();
        await settle();
        await settle();
        const deletions = calls.filter((call) => call.method === 'DELETE');
        assert.equal(deletions.length, 1);
        assert.equal(deletions[0].path, '/api/assets/root-1/references/child-1');
        assert.equal(note.value, 'Green eyes and dark hair');
        """
    )


def test_the_words_of_a_character_are_saved_by_their_own_route() -> None:
    """The note is a change of the character, and nothing else."""

    run_libraries_node(
        """
        await ready;
        root.querySelector('[data-testid="libraries-tile"]').click();
        const sheet = sheets[sheets.length - 1];
        const editor = sheet.body.querySelector('[data-testid="libraries-character-editor"]');
        const note = editor.querySelector('[data-testid="libraries-character-note"]');
        note.value = 'Green eyes and dark hair';
        editor.querySelector('[data-testid="libraries-character-save-note"]').click();
        await settle();
        await settle();
        const patches = calls.filter((call) => call.method === 'PATCH');
        assert.equal(patches.length, 1);
        assert.equal(patches[0].path, '/api/assets/root-1');
        assert.equal(patches[0].body.appearance_note, 'Green eyes and dark hair');
        """
    )


def test_a_change_that_fails_keeps_the_editor_and_the_words() -> None:
    """A refusal does not close the sheet, and the words are still there."""

    run_libraries_node(
        """
        await ready;
        root.querySelector('[data-testid="libraries-tile"]').click();
        const sheet = sheets[sheets.length - 1];
        const editor = sheet.body.querySelector('[data-testid="libraries-character-editor"]');
        const note = editor.querySelector('[data-testid="libraries-character-note"]');
        note.value = 'Green eyes and dark hair';
        failing = true;
        editor.querySelectorAll('[data-testid="libraries-character-remove"]')[1].click();
        await settle();
        await settle();
        assert.equal(sheets.length, 1);
        assert.ok(sheet.body.querySelector('[data-testid="libraries-character-editor"]'));
        assert.equal(note.value, 'Green eyes and dark hair');
        assert.equal(errors.length, 1);
        """
    )
