"""The jobs that did not finish are easy to find: a chip of their own in
the gallery, a badge on the Gallery, and the details of the job behind
every failure note."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

HARNESS = """
    const assert = require('node:assert/strict');
    const fs = require('node:fs');
    const vm = require('node:vm');
    const files = process.argv.slice(1);

    function node(tag) {
      const el = {
        tagName: tag, children: [], attrs: {}, listeners: {}, className: '',
        textContent: '', hidden: false, style: {},
        appendChild(child) { this.children.push(child); return child; },
        removeChild(child) { this.children = this.children.filter((c) => c !== child); },
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return this.attrs[k] === undefined ? null : this.attrs[k]; },
        addEventListener(type, fn) {
          (this.listeners[type] = this.listeners[type] || []).push(fn);
        },
        dispatchEvent(event) {
          (this.listeners[event.type] || []).forEach((fn) => fn(event));
          return true;
        },
        focus() {}, scrollIntoView() {},
        querySelector(sel) { return findAll(this, sel)[0] || null; },
        querySelectorAll(sel) { return findAll(this, sel); }
      };
      el.classList = {
        toggle(name, wanted) {
          const classes = new Set(el.className.split(/\\s+/).filter(Boolean));
          if (wanted) classes.add(name); else classes.delete(name);
          el.className = [...classes].join(' ');
        },
        add(name) { this.toggle(name, true); },
        remove(name) { this.toggle(name, false); }
      };
      return el;
    }

    function matches(el, sel) {
      const wanted = String(sel).trim();
      if (wanted.charAt(0) === '.') {
        return String(el.className || '').split(/\\s+/).indexOf(wanted.slice(1)) >= 0;
      }
      if (wanted.charAt(0) === '[') {
        const inner = wanted.slice(1, -1);
        const at = inner.indexOf('=');
        const key = inner.slice(0, at);
        const value = inner.slice(at + 1).replace(/^["']/, '').replace(/["']$/, '');
        return el.getAttribute(key) === value;
      }
      return el.tagName === wanted;
    }

    function findAll(root, sel) {
      const parts = String(sel).split(',');
      const found = [];
      (function walk(el) {
        el.children.forEach((child) => {
          if (parts.some((part) => matches(child, part))) found.push(child);
          walk(child);
        });
      })(root);
      return found;
    }

    function makeDocument() {
      const body = node('body');
      const elements = {'body': body};
      return {
        body: body,
        readyState: 'loading',
        createElement: (tag) => node(tag),
        createElementNS: (_ns, tag) => node(tag),
        addEventListener: () => {},
        removeEventListener: () => {},
        getElementById: (id) => elements[id] || null,
        querySelector: (sel) => findAll(body, sel)[0] || null,
        querySelectorAll: (sel) => findAll(body, sel)
      };
    }

    function makeStorage(working) {
      const values = {};
      return {
        values: values,
        getItem: (key) => {
          if (!working) throw new Error('no storage');
          return Object.prototype.hasOwnProperty.call(values, key) ? values[key] : null;
        },
        setItem: (key, value) => {
          if (!working) throw new Error('no storage');
          values[key] = String(value);
        },
        removeItem: (key) => { delete values[key]; }
      };
    }

    function makeContext(storage) {
      const context = {window: {}, console: console};
      context.window = context;
      context.document = makeDocument();
      context.localStorage = storage;
      context.sessionStorage = makeStorage(true);
      context.setTimeout = () => 1;
      context.clearTimeout = () => {};
      context.addEventListener = () => {};
      context.location = {hash: '#gallery'};
      context.history = {replaceState: () => {}};
      return context;
    }

    function load(context, name) {
      const file = files.filter((f) => f.indexOf(name) >= 0)[0];
      vm.runInNewContext(fs.readFileSync(file, 'utf8'), context);
    }
"""


def run_js(files: list[Path], script: str) -> None:
    """Load the given web files into one browser-like context."""

    body = (HARNESS + "\n(async () => {\n" + textwrap.dedent(script)
            + "\nconsole.log('DONE');\n})().catch((err) => { console.error(err); process.exit(1); });")
    result = subprocess.run(
        ["node", "-e", body] + [str(f) for f in files],
        text=True, capture_output=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_badge_counts_the_failures_that_were_not_looked_at() -> None:
    run_js(
        [WEB / "state.js"],
        """
        const storage = makeStorage(true);
        const context = makeContext(storage);
        load(context, 'state.js');
        const S = context.StudioMac.state;

        const now = Date.now();
        const hoursAgo = (h) => new Date(now - h * 3600000).toISOString();
        const failed = (id, at) => ({job_id: id, state: 'failed', completed_at: at});
        const jobs = [
          failed('new', hoursAgo(1)),
          failed('old', hoursAgo(30)),
          {job_id: 'stopped', state: 'cancelled', completed_at: hoursAgo(1)},
          failed('before', hoursAgo(5))
        ];

        /* The failures of the last day are counted, the ones that are
           older are not, and a job that was stopped is not a failure. */
        const seen = Date.parse(hoursAgo(3));
        assert.equal(S.failedSince(jobs, seen, 24 * 3600000), 1);
        assert.equal(S.failedSince(jobs, 0, 24 * 3600000), 2);

        /* The moment a job stopped is the moment it failed, not the
           moment it was made. */
        const old = {job_id: 'long', state: 'failed', created_at: hoursAgo(100),
          updated_at: hoursAgo(50), completed_at: hoursAgo(2)};
        assert.equal(S.jobMoment(old), Date.parse(hoursAgo(2)));
        assert.equal(S.failedSince([old], 0, 24 * 3600000), 1);

        /* The moment of the last look is kept on this device, and it
           survives a reload of the page. */
        S.markUnfinishedSeen();
        const kept = S.unfinishedSeenAt();
        assert.ok(kept > 0);
        const again = makeContext(storage);
        load(again, 'state.js');
        assert.equal(again.StudioMac.state.unfinishedSeenAt(), kept);

        /* A browser that will not keep it still remembers it for this
           visit. */
        const closed = makeContext(makeStorage(false));
        load(closed, 'state.js');
        closed.StudioMac.state.markUnfinishedSeen();
        assert.ok(closed.StudioMac.state.unfinishedSeenAt() > 0);

        storage.setItem(S.UNFINISHED_SEEN_KEY, hoursAgo(20));
        storage.setItem = () => { throw new Error('storage full'); };
        const latest = S.markUnfinishedSeen();
        assert.equal(S.unfinishedSeenAt(), latest);
        """,
    )


def test_the_unfinished_list_is_not_cut_at_the_first_fifty() -> None:
    run_js(
        [WEB / "state.js"],
        """
        const context = makeContext(makeStorage(true));
        load(context, 'state.js');
        const S = context.StudioMac.state;
        const asked = [];
        context.StudioMac.api = {
          get: (query) => {
            asked.push(query);
            const page = Number(query.indexOf('page=') >= 0
              ? query.split('page=')[1].split('&')[0] : 1);
            const items = [];
            for (let n = 0; n < 60; n += 1) {
              items.push({job_id: 'job-' + n, state: 'failed',
                created_at: '2026-01-01T00:00:00Z'});
            }
            const start = (page - 1) * 20;
            return Promise.resolve({
              items: items.slice(start, start + 20),
              total: 60,
              pages: 3
            });
          }
        };
        const found = await S.unfinishedJobs();
        assert.equal(found.items.length, 60);
        assert.equal(found.total, 60);
        assert.equal(asked.length, 3);
        """,
    )


def test_the_gallery_rows_name_the_screen_the_service_and_the_reason() -> None:
    run_js(
        [WEB / "state.js", WEB / "gallery.js"],
        """
        const context = makeContext(makeStorage(true));
        load(context, 'state.js');
        load(context, 'gallery.js');
        const S = context.StudioMac;
        S.animate = {editModes: ['replace', 'restyle', 'motion_ref', 'extend']};
        S.state.data.bootstrap = {
          tools: [{id: 'animate', label: 'Animate'}, {id: 'quick', label: 'Quick Create'}],
          connectors: [{id: 'pictures_elsewhere', label: 'Pictures elsewhere'}, {id: 'grok', label: 'Grok Imagine (xAI)'}]
        };
        const words = S.galleryWords;

        /* A clip of Edit video says the screen and the mode. */
        const clip = {job_id: 'clip-1', tool_id: 'animate', capability: 'restyle',
          media_type: 'video', connector_id: 'pictures_elsewhere', state: 'failed',
          completed_at: '2026-01-02T00:00:00Z', created_at: '2026-01-01T00:00:00Z',
          error: {message: 'The render stopped.'}};
        assert.equal(words.unfinishedName(clip), 'Edit video · Change with words');
        assert.equal(words.unfinishedService(clip), 'Pictures elsewhere');
        assert.equal(words.unfinishedReason(clip), 'The render stopped.');
        assert.equal(words.unfinishedMoment(clip), '2026-01-02T00:00:00Z');

        /* A picture says the tool, and the service that made it. */
        const picture = {job_id: 'pic-1', tool_id: 'quick', capability: 't2i',
          media_type: 'image', connector_id: 'grok', state: 'failed',
          updated_at: '2026-01-03T00:00:00Z', created_at: '2026-01-01T00:00:00Z'};
        assert.equal(words.unfinishedName(picture), 'Quick Create · From words');
        assert.equal(words.unfinishedService(picture), 'Grok Imagine (xAI)');
        /* The reason of a failure does not say that a picture failed. */
        assert.equal(words.unfinishedReason(picture).indexOf('picture'), -1);

        /* The newest stopped job is the first row. */
        const older = {job_id: 'older', state: 'failed',
          created_at: '2026-01-01T00:00:00Z'};
        const rows = words.unfinishedRows([older, clip]);
        assert.equal(rows[0].job_id, 'clip-1');
        assert.equal(rows[1].job_id, 'older');
        """,
    )


def test_the_nav_badge_shows_the_failures_that_are_new() -> None:
    run_js(
        [WEB / "state.js", WEB / "components.js", WEB / "app.js"],
        """
        const context = makeContext(makeStorage(true));
        load(context, 'state.js');
        load(context, 'components.js');
        load(context, 'app.js');
        const S = context.StudioMac;
        const rail = context.document.createElement('div');
        context.document.body.appendChild(rail);
        const dock = context.document.createElement('div');
        context.document.body.appendChild(dock);
        context.document.getElementById = (id) => ({'desktop-rail': rail, 'phone-dock': dock}[id] || null);
        S.router.buildRail();
        S.router.buildDock();
        const badge = context.document.querySelectorAll('[data-testid="nav-gallery-badge"]');
        assert.equal(badge.length, 2);
        assert.equal(badge[0].hidden, true);
        S.router.paintGalleryBadge(3);
        assert.equal(badge[0].textContent, '3');
        assert.equal(badge[0].hidden, false);
        S.router.paintGalleryBadge(0);
        assert.equal(badge[0].hidden, true);
        """,
    )


def test_the_failure_note_opens_the_job_of_that_make() -> None:
    run_js(
        [WEB / "state.js", WEB / "components.js", WEB / "animate.js"],
        """
        const context = makeContext(makeStorage(true));
        load(context, 'state.js');
        load(context, 'components.js');
        load(context, 'animate.js');
        const S = context.StudioMac;
        const opened = [];
        S.jobDetail = {open: (id) => opened.push(id)};

        const note = S.animate.failureNote({reason: 'The clip could not be made.',
          jobId: 'job-7'});
        const button = note.querySelectorAll('button')[0];
        assert.ok(button, 'the note has a button');
        assert.equal(button.getAttribute('data-testid'), 'animate-failure-details');
        button.dispatchEvent({type: 'click', stopPropagation: () => {}});
        assert.deepEqual(opened, ['job-7']);

        /* A failure before the job was made has no job to open. */
        const early = S.animate.failureNote({reason: 'The Mac did not answer.'});
        assert.equal(early.querySelectorAll('button').length, 0);
        """,
    )


def test_gallery_filter_clears_badges_and_keeps_row_actions() -> None:
    run_js(
        [WEB / "state.js", WEB / "gallery.js"],
        """
        const context = makeContext(makeStorage(true));
        load(context, 'state.js');
        const S = context.StudioMac;
        S.ui = {
          el(tag, cls, text) { const el = node(tag); el.className = cls || '';
            el.textContent = text || ''; return el; },
          button(cls, text, click, opts) { const el = this.el('button', cls, text);
            el.addEventListener('click', click);
            if (opts && opts.testid) el.setAttribute('data-testid', opts.testid);
            return el; },
          clear(el) { el.children = []; el.textContent = ''; },
          setLabel(el, text) { el.textContent = text; },
          guideButton() { return node('button'); },
          emptyState(text) { return this.el('div', '', text); },
          skeletons() { return node('div'); },
          toast() {}, errorPanel() { throw new Error('unexpected load error'); }
        };
        S.state.data.bootstrap = {
          tools: [{id: 'animate', label: 'Animate'}],
          connectors: [{id: 'pictures_elsewhere', label: 'Pictures elsewhere'}]
        };
        S.fmt = {when: (value) => value};
        const opened = [], deleted = [], badges = [];
        S.jobDetail = {open: (id) => opened.push(id)};
        S.router = {paintGalleryBadge: (n) => badges.push(n),
          reportError: (err) => { throw err; }};
        const now = Date.now();
        const jobs = [
          {job_id: 'older', state: 'cancelled', tool_id: 'animate',
            connector_id: 'pictures_elsewhere', media_type: 'video', capability: 'restyle',
            completed_at: new Date(now - 20000).toISOString()},
          {job_id: 'newer', state: 'failed', tool_id: 'animate',
            connector_id: 'pictures_elsewhere', media_type: 'video', capability: 'restyle',
            completed_at: new Date(now - 10000).toISOString(), error: {message: 'Test reason'}}
        ];
        S.api = {
          get: async (query) => query.includes('view=unfinished')
            ? {items: jobs, total: jobs.length, pages: 1}
            : {items: [], total: 0, pages: 0},
          del: async (url) => { deleted.push(url); }
        };
        load(context, 'gallery.js');
        const settle = async () => { for (let i = 0; i < 15; i++) await Promise.resolve(); };
        const root = node('main');
        const screen = S.screens['#gallery'].mount(root);
        await settle();
        const get = (id) => root.querySelector('[data-testid="' + id + '"]');
        assert.equal(S.state.unfinishedSeenAt(), 0, 'ordinary Gallery is not a look');
        assert.equal(badges.length, 0);
        assert.equal(get('gallery-unfinished').hidden, true);
        assert.ok(get('gallery-filter-unfinished').textContent.includes('(2)'));
        get('gallery-filter-unfinished').dispatchEvent({type: 'click'});
        assert.deepEqual(badges, [0], 'badge clears synchronously on opening');
        assert.ok(S.state.unfinishedSeenAt() >= now);
        await settle();
        assert.equal(get('gallery-grid').hidden, true);
        assert.equal(get('gallery-pager').hidden, true);
        let rows = root.querySelectorAll('[data-testid="gallery-unfinished-row"]');
        assert.deepEqual(rows.map((row) => row.getAttribute('data-job-id')), ['newer', 'older']);
        const text = (el) => el.textContent + el.children.map(text).join(' ');
        assert.ok(text(rows[0]).includes('Pictures elsewhere'));
        assert.ok(text(rows[0]).includes('Edit video'));
        assert.ok(text(rows[0]).includes('Test reason'));
        rows[0].dispatchEvent({type: 'click'});
        rows[1].dispatchEvent({type: 'keydown', target: rows[1], key: 'Enter', preventDefault() {}});
        rows[0].dispatchEvent({type: 'keydown', key: 'Enter',
          target: rows[0].querySelector('[data-testid="gallery-unfinished-delete"]'),
          preventDefault() { throw new Error('Delete key must remain with the button'); }});
        assert.deepEqual(opened, ['newer', 'older']);
        rows[0].querySelector('[data-testid="gallery-unfinished-delete"]')
          .dispatchEvent({type: 'click', stopPropagation() {}});
        await settle();
        assert.deepEqual(deleted, ['/api/jobs/newer']);
        assert.deepEqual(opened, ['newer', 'older']);
        assert.equal(root.querySelectorAll('[data-testid="gallery-unfinished-row"]').length, 1);
        get('gallery-filter-all').dispatchEvent({type: 'click'});
        await settle();
        assert.equal(get('gallery-grid').hidden, false);
        assert.equal(get('gallery-unfinished').hidden, true);
        get('gallery-filter-unfinished').dispatchEvent({type: 'click'});
        await settle();
        screen.destroy();
        S.screens['#gallery'].mount(node('main'));
        assert.equal(badges.length, 3, 'restored unfinished filter also clears badge');
        await settle();
        """,
    )


def test_gallery_try_again_opens_the_new_job_and_keeps_the_old_row() -> None:
    """The row of a job that did not finish may be tried again. The new
    job opens in Job details; the row of the old one stays where it is."""

    run_js(
        [WEB / "state.js", WEB / "gallery.js"],
        """
        const context = makeContext(makeStorage(true));
        load(context, 'state.js');
        const S = context.StudioMac;
        const asked = [];
        S.ui = {
          el(tag, cls, text) { const el = node(tag); el.className = cls || '';
            el.textContent = text || ''; return el; },
          button(cls, text, click, opts) { const el = this.el('button', cls, text);
            el.addEventListener('click', click);
            if (opts && opts.testid) el.setAttribute('data-testid', opts.testid);
            return el; },
          clear(el) { el.children = []; el.textContent = ''; },
          setLabel(el, text) { el.textContent = text; },
          guideButton() { return node('button'); },
          emptyState(text) { return this.el('div', '', text); },
          skeletons() { return node('div'); },
          toast() {}, errorPanel() { throw new Error('unexpected load error'); },
          retryJob: async (job) => {
            asked.push(job.job_id);
            return {job_id: 'new-job', state: 'queued'};
          }
        };
        S.state.data.bootstrap = {
          tools: [{id: 'animate', label: 'Animate'}],
          connectors: [{id: 'pictures_elsewhere', label: 'Pictures elsewhere'}]
        };
        S.fmt = {when: (value) => value};
        const opened = [];
        S.jobDetail = {open: (id) => opened.push(id)};
        S.router = {paintGalleryBadge: () => {},
          reportError: (err) => { throw err; }};
        const jobs = [
          {job_id: 'old', state: 'failed', tool_id: 'animate', connector_id: 'pictures_elsewhere',
            media_type: 'video', capability: 'restyle',
            completed_at: '2026-01-02T00:00:00Z'}
        ];
        S.api = {
          get: async (query) => query.includes('view=unfinished')
            ? {items: jobs, total: jobs.length, pages: 1}
            : {items: [], total: 0, pages: 0},
          del: async () => {}
        };
        load(context, 'gallery.js');
        const settle = async () => { for (let i = 0; i < 15; i++) await Promise.resolve(); };
        const root = node('main');
        S.screens['#gallery'].mount(root);
        await settle();
        root.querySelector('[data-testid="gallery-filter-unfinished"]')
          .dispatchEvent({type: 'click'});
        await settle();
        const rows = root.querySelectorAll('[data-testid="gallery-unfinished-row"]');
        assert.equal(rows.length, 1);

        /* The button is its own thing: the row is not opened by it. */
        let stopped = false;
        rows[0].querySelector('[data-testid="gallery-unfinished-retry"]')
          .dispatchEvent({type: 'click', stopPropagation() { stopped = true; }});
        await settle();
        assert.ok(stopped, 'the button keeps the row from opening');
        assert.deepEqual(asked, ['old']);
        assert.deepEqual(opened, ['new-job']);
        assert.equal(root.querySelectorAll('[data-testid="gallery-unfinished-row"]').length, 1,
          'the row of the old job stays');
        """,
    )
