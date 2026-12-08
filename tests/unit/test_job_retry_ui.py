"""A job that did not finish may be tried again.

The Mac keeps the request the job was made with, so the client sends
nothing but the word "again": a service that sends things away asks the
operator once more, the old job is left alone, and the details follow
the new job until it is done.
"""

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
        nodeType: 1,
        tagName: tag, children: [], attrs: {}, listeners: {}, className: '',
        textContent: '', hidden: false, style: {}, value: '', disabled: false,
        parentNode: null,
        appendChild(child) {
          if (child.parentNode) child.parentNode.removeChild(child);
          child.parentNode = this;
          this.children.push(child);
          return child;
        },
        removeChild(child) {
          this.children = this.children.filter((one) => one !== child);
          child.parentNode = null;
          return child;
        },
        replaceChild(fresh, old) {
          const at = this.children.indexOf(old);
          if (at < 0) return old;
          this.children[at] = fresh;
          fresh.parentNode = this;
          old.parentNode = null;
          return old;
        },
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return this.attrs[k] === undefined ? null : this.attrs[k]; },
        removeAttribute(k) { delete this.attrs[k]; },
        addEventListener(type, fn) {
          (this.listeners[type] = this.listeners[type] || []).push(fn);
        },
        dispatchEvent(event) {
          (this.listeners[event.type] || []).forEach((fn) => fn(event));
          return true;
        },
        focus() {}, scrollIntoView() {}, showModal() {}, close() {},
        querySelector(sel) { return findAll(this, sel)[0] || null; },
        querySelectorAll(sel) { return findAll(this, sel); }
      };
      Object.defineProperty(el, 'firstChild', {
        get() { return this.children.length ? this.children[0] : null; }
      });
      el.classList = {
        toggle(name, wanted) {
          const classes = new Set(el.className.split(/\\s+/).filter(Boolean));
          if (wanted) classes.add(name); else classes.delete(name);
          el.className = [...classes].join(' ');
        },
        add(name) { this.toggle(name, true); },
        remove(name) { this.toggle(name, false); },
        contains(name) { return el.className.split(/\\s+/).indexOf(name) >= 0; }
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
        (el.children || []).forEach((child) => {
          if (parts.some((part) => matches(child, part))) found.push(child);
          walk(child);
        });
      })(root);
      return found;
    }

    /* The words of a place and of everything in it. */
    function textOf(el) {
      if (!el) return '';
      let out = el.textContent || '';
      (el.children || []).forEach((child) => { out += ' ' + textOf(child); });
      return out;
    }

    function makeDocument() {
      const body = node('body');
      const overlay = node('div');
      const toasts = node('div');
      body.appendChild(overlay);
      body.appendChild(toasts);
      const elements = {
        'body': body, 'overlay-root': overlay, 'toast-root': toasts
      };
      return {
        body: body,
        documentElement: node('html'),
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

    /* The timers of the page, under the hand of the test: the poll of a
       job only happens when the test says so. */
    function makeTimers() {
      const timeouts = new Map();
      const intervals = new Map();
      let seq = 0;
      return {
        setTimeout(fn) { seq += 1; timeouts.set(seq, fn); return seq; },
        clearTimeout(handle) { timeouts.delete(handle); },
        setInterval(fn) { seq += 1; intervals.set(seq, fn); return seq; },
        clearInterval(handle) { intervals.delete(handle); },
        /* The timers that are waiting, in the order they were set. */
        async fire() {
          const pending = Array.from(timeouts.values());
          timeouts.clear();
          for (const fn of pending) await fn();
        },
        waiting() { return timeouts.size; }
      };
    }

    function makeContext() {
      const timers = makeTimers();
      const context = {window: {}, console: console, timers: timers};
      context.window = context;
      context.document = makeDocument();
      context.localStorage = makeStorage(true);
      context.sessionStorage = makeStorage(true);
      context.setTimeout = (fn, delay) => timers.setTimeout(fn, delay);
      context.clearTimeout = (handle) => timers.clearTimeout(handle);
      context.setInterval = (fn, delay) => timers.setInterval(fn, delay);
      context.clearInterval = (handle) => timers.clearInterval(handle);
      context.addEventListener = () => {};
      context.location = {hash: ''};
      context.history = {replaceState: () => {}};
      return context;
    }

    function load(context, name) {
      const file = files.filter((f) => f.indexOf(name) >= 0)[0];
      vm.runInNewContext(fs.readFileSync(file, 'utf8'), context);
    }

    /* Let the promises of the page settle. */
    async function settle(times) {
      const count = times || 40;
      for (let i = 0; i < count; i += 1) await Promise.resolve();
    }

    /* The studio with the shared helpers in it. */
    function studio(context) {
      load(context, 'state.js');
      load(context, 'wording.js');
      load(context, 'components.js');
      load(context, 'job-detail.js');
      return context.StudioMac;
    }
"""

FILES = [WEB / "state.js", WEB / "wording.js", WEB / "components.js", WEB / "job-detail.js"]


def run_js(files: list[Path], script: str) -> None:
    """Load the given web files into one browser-like context."""

    body = (HARNESS + "\n(async () => {\n" + textwrap.dedent(script)
            + "\nconsole.log('DONE');\n})().catch((err) => { console.error(err); process.exit(1); });")
    result = subprocess.run(
        ["node", "-e", body] + [str(f) for f in files],
        text=True, capture_output=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_a_failed_job_may_be_tried_again_and_a_done_one_may_not() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const jobs = {
          failed: {job_id: 'failed', state: 'failed', connector_id: 'local_comfy',
            connector_kind: 'local', media_type: 'image',
            error: {code: 'comfyui_unreachable', message: 'The service did not answer.'}},
          cancelled: {job_id: 'cancelled', state: 'cancelled',
            connector_id: 'local_comfy', connector_kind: 'local', media_type: 'image'},
          done: {job_id: 'done', state: 'completed', connector_id: 'local_comfy',
            connector_kind: 'local', media_type: 'image', artifacts: []}
        };
        S.api = {
          get: async (path) => {
            if (path.indexOf('/recipe') >= 0) return {};
            return jobs[path.split('/')[3]] || null;
          },
          post: async () => ({}),
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        /* A failed job shows both: it may be tried again, and a service
           that did not answer may be asked about the job it still has. */
        const first = node('main');
        S.jobDetail.mount('failed', first);
        await settle();
        assert.ok(first.querySelector('[data-testid="job-detail-retry"]'),
          'a failed job may be tried again');
        assert.ok(first.querySelector('[data-testid="job-detail-check-again"]'),
          'a service that did not answer may be checked');
        assert.equal(first.querySelector('[data-testid="job-detail-status"]').textContent, 'Failed');

        /* A job that was stopped may be tried again, but there is
           nothing to check. */
        const second = node('main');
        S.jobDetail.mount('cancelled', second);
        await settle();
        assert.ok(second.querySelector('[data-testid="job-detail-retry"]'),
          'a stopped job may be tried again');
        assert.equal(second.querySelector('[data-testid="job-detail-check-again"]'), null);
        assert.equal(second.querySelector('[data-testid="job-detail-status"]').textContent, 'Cancelled');

        /* A job that is done is done: there is nothing to try again. */
        const third = node('main');
        S.jobDetail.mount('done', third);
        await settle();
        assert.equal(third.querySelector('[data-testid="job-detail-retry"]'), null);
        assert.equal(third.querySelector('[data-testid="job-detail-check-again"]'), null);
        assert.equal(third.querySelector('[data-testid="job-detail-status"]').textContent, 'Done');
        """,
    )


def test_the_sheet_of_a_job_shows_the_try_again_and_follows_the_new_job() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const created = {job_id: 'new', state: 'queued', connector_id: 'local_comfy',
          connector_kind: 'local', media_type: 'image'};
        const posts = [];
        S.api = {
          get: async (path) => {
            if (path.indexOf('/recipe') >= 0) return {prompt: 'a cat'};
            if (path.indexOf('/new') >= 0) return created;
            return {job_id: 'old', state: 'failed', connector_id: 'local_comfy',
              connector_kind: 'local', media_type: 'image',
              error: {code: 'render_failed', message: 'The render stopped.'}};
          },
          post: async (path) => { posts.push(path); return created; },
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        S.jobDetail.open('old');
        await settle();
        const sheets = context.document.querySelectorAll('[data-testid="job-detail"]');
        const sheet = sheets[sheets.length - 1];
        assert.ok(sheet, 'the sheet is open');
        const retry = sheet.querySelector('[data-testid="job-detail-retry"]');
        assert.ok(retry, 'the sheet offers to try the job again');

        retry.dispatchEvent({type: 'click'});
        await settle();
        assert.equal(posts.length, 1);
        assert.equal(posts[0], '/api/jobs/old/retry');
        /* The same sheet now follows the new job. */
        assert.equal(sheet.querySelector('[data-testid="job-detail-status"]').textContent, 'Waiting');
        """,
    )


def test_a_service_that_sends_away_asks_the_operator_before_the_retry() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        S.state.data.bootstrap = {
          connectors: [{id: 'grok', label: 'Grok Imagine', kind: 'api',
            privacy_class: 'offbox_media', cost_hint: '$0.04'}]
        };
        const events = [];
        const realNeeds = S.ui.needsConsent;
        S.ui.needsConsent = (spec) => {
          events.push('needsConsent:' + spec.id);
          return realNeeds(spec);
        };
        S.ui.confirmEgress = async (options) => {
          events.push('confirmEgress:' + options.confirmLabel + ':' + options.subject);
          return true;
        };
        const created = {job_id: 'new', state: 'queued', connector_id: 'grok',
          connector_kind: 'api', media_type: 'video'};
        S.api = {
          get: async (path) => {
            if (path.indexOf('/recipe') >= 0) return {};
            return {job_id: 'old', state: 'failed', connector_id: 'grok',
              connector_kind: 'api', media_type: 'video',
              error: {code: 'render_failed', message: 'The render stopped.'}};
          },
          post: async (path, body) => {
            events.push('post:' + path);
            /* Nothing is rebuilt here: the Mac replays what it kept. */
            assert.equal(Object.keys(body || {}).length, 0, 'the retry sends no body');
            return created;
          },
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        const container = node('main');
        S.jobDetail.mount('old', container);
        await settle();
        container.querySelector('[data-testid="job-detail-retry"]')
          .dispatchEvent({type: 'click'});
        await settle();

        assert.equal(events.join('|'),
          'needsConsent:grok|confirmEgress:Try again:clip|post:/api/jobs/old/retry');
        """,
    )


def test_saying_no_to_the_consent_sends_nothing() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        S.state.data.bootstrap = {
          connectors: [{id: 'grok', label: 'Grok Imagine', kind: 'api'}]
        };
        S.ui.confirmEgress = async () => false;
        const posts = [];
        S.api = {
          get: async (path) => {
            if (path.indexOf('/recipe') >= 0) return {};
            return {job_id: 'old', state: 'failed', connector_id: 'grok',
              connector_kind: 'api', media_type: 'image',
              error: {code: 'render_failed', message: 'The render stopped.'}};
          },
          post: async (path) => { posts.push(path); return null; },
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        const container = node('main');
        S.jobDetail.mount('old', container);
        await settle();
        container.querySelector('[data-testid="job-detail-retry"]')
          .dispatchEvent({type: 'click'});
        await settle();

        assert.equal(posts.length, 0, 'nothing is sent when the operator says no');
        /* The old job is still the one on screen, and the button waits no more. */
        assert.equal(container.querySelector('[data-testid="job-detail-status"]').textContent, 'Failed');
        const button = container.querySelector('[data-testid="job-detail-retry"]');
        assert.ok(button);
        assert.ok(!button.disabled, 'the button is ready again');
        """,
    )


def test_the_details_follow_the_new_job_until_it_is_done() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const created = {job_id: 'new', state: 'queued', connector_id: 'local_comfy',
          connector_kind: 'local', media_type: 'image'};
        const states = ['running', 'completed'];
        const asked = [];
        const posts = [];
        S.api = {
          get: async (path) => {
            asked.push(path);
            if (path.indexOf('/recipe') >= 0) return {prompt: 'a cat'};
            if (path.indexOf('/new') >= 0) {
              return Object.assign({}, created, {state: states.shift() || 'completed'});
            }
            return {job_id: 'old', state: 'failed', connector_id: 'local_comfy',
              connector_kind: 'local', media_type: 'image',
              error: {code: 'render_failed', message: 'The render stopped.'}};
          },
          post: async (path) => { posts.push(path); return created; },
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        const container = node('main');
        S.jobDetail.mount('old', container);
        await settle();
        container.querySelector('[data-testid="job-detail-retry"]')
          .dispatchEvent({type: 'click'});
        await settle();

        assert.equal(posts.length, 1);
        assert.equal(posts[0], '/api/jobs/old/retry');
        assert.equal(container.querySelector('[data-testid="job-detail-status"]').textContent, 'Waiting');

        /* The poll follows the new job, not the old one. */
        await context.timers.fire();
        await settle();
        assert.equal(container.querySelector('[data-testid="job-detail-status"]').textContent, 'Running');
        await context.timers.fire();
        await settle();
        assert.equal(container.querySelector('[data-testid="job-detail-status"]').textContent, 'Done');

        assert.equal(asked.filter((path) => path === '/api/jobs/old').length, 1,
          'the old job is not asked again');
        assert.ok(asked.indexOf('/api/jobs/new') >= 0, 'the new job is asked');
        """,
    )


def test_a_missing_input_is_shown_and_the_old_job_stays() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const reported = [];
        S.api = {
          get: async (path) => {
            if (path.indexOf('/recipe') >= 0) return {};
            return {job_id: 'old', state: 'failed', connector_id: 'local_comfy',
              connector_kind: 'local', media_type: 'image',
              error: {code: 'render_failed', message: 'The render stopped.'}};
          },
          post: async () => {
            const err = new Error('The original reference image 2 from the library is no longer available.');
            err.code = 'retry_input_missing';
            err.status = 409;
            throw err;
          },
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: (err) => { reported.push(err); }};

        const container = node('main');
        S.jobDetail.mount('old', container);
        await settle();
        container.querySelector('[data-testid="job-detail-retry"]')
          .dispatchEvent({type: 'click'});
        await settle();

        const toasts = context.document.getElementById('toast-root');
        assert.ok(textOf(toasts).includes('no longer available'),
          'the reason is shown to the operator');
        assert.equal(reported.length, 1);
        assert.equal(reported[0].code, 'retry_input_missing');
        /* The old job is still the one on screen, and the button waits no more. */
        assert.equal(container.querySelector('[data-testid="job-detail-status"]').textContent, 'Failed');
        const button = container.querySelector('[data-testid="job-detail-retry"]');
        assert.ok(button);
        assert.ok(!button.disabled, 'the button is ready again');
        """,
    )


def test_a_late_recipe_of_the_old_job_does_not_overwrite_the_new_one() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const created = {job_id: 'new', state: 'queued', connector_id: 'local_comfy',
          connector_kind: 'local', media_type: 'image'};
        const waiting = [];
        S.api = {
          get: async (path) => {
            if (path.indexOf('/recipe') >= 0) {
              return new Promise((resolve) => { waiting.push({path: path, resolve: resolve}); });
            }
            return {job_id: 'old', state: 'failed', connector_id: 'local_comfy',
              connector_kind: 'local', media_type: 'image',
              error: {code: 'render_failed', message: 'The render stopped.'}};
          },
          post: async () => created,
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        const container = node('main');
        S.jobDetail.mount('old', container);
        await settle();
        assert.equal(waiting.length, 1);
        assert.equal(waiting[0].path, '/api/jobs/old/recipe');

        container.querySelector('[data-testid="job-detail-retry"]')
          .dispatchEvent({type: 'click'});
        await settle();
        assert.equal(waiting.length, 2);
        assert.equal(waiting[1].path, '/api/jobs/new/recipe');

        /* The settings of the old job arrive late: they are of another
           job now and are not drawn. */
        waiting[0].resolve({prompt: 'the old prompt', tool_label: 'The Old Tool'});
        await settle();
        assert.ok(textOf(container).indexOf('the old prompt') < 0,
          'the old settings are not drawn');
        assert.ok(textOf(container).indexOf('The Old Tool') < 0,
          'the old settings are not drawn');

        waiting[1].resolve({prompt: 'the new prompt', tool_label: 'The New Tool'});
        await settle();
        assert.ok(textOf(container).indexOf('the new prompt') >= 0,
          'the new settings are drawn');
        assert.ok(textOf(container).indexOf('The New Tool') >= 0,
          'the new settings are drawn');
        """,
    )


def test_two_clicks_make_one_job() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const created = {job_id: 'new', state: 'queued', connector_id: 'local_comfy',
          connector_kind: 'local', media_type: 'image'};
        const posts = [];
        S.api = {
          get: async (path) => {
            if (path.indexOf('/recipe') >= 0) return {};
            return {job_id: 'old', state: 'failed', connector_id: 'local_comfy',
              connector_kind: 'local', media_type: 'image',
              error: {code: 'render_failed', message: 'The render stopped.'}};
          },
          post: async (path) => { posts.push(path); return created; },
          messageOf: (err) => (err && err.message) || 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        const container = node('main');
        S.jobDetail.mount('old', container);
        await settle();
        const retry = container.querySelector('[data-testid="job-detail-retry"]');
        assert.ok(retry);
        retry.dispatchEvent({type: 'click'});
        /* The button waits for the Mac: the second click is of no use. */
        retry.dispatchEvent({type: 'click'});
        await settle();

        assert.equal(posts.length, 1, 'the job is made once');
        assert.equal(posts[0], '/api/jobs/old/retry');
        """,
    )


def test_a_service_the_studio_has_not_heard_of_yet_is_asked_too() -> None:
    """Without the bootstrap the kind of the job still decides: a send
    is never let through unasked."""

    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const events = [];
        S.ui.confirmEgress = async (options) => {
          events.push('confirmEgress:' + options.subject);
          return true;
        };
        const posts = [];
        S.api = {
          get: async () => ({}),
          post: async (path) => { posts.push(path); return {job_id: 'new'}; },
          messageOf: (err) => 'Something went wrong.'
        };
        S.router = {reportError: () => {}};

        const created = await S.ui.retryJob({job_id: 'old', state: 'failed',
          connector_id: 'grok', connector_kind: 'api', media_type: 'image'});

        assert.ok(created, 'the job is made again');
        assert.deepEqual(events, ['confirmEgress:picture']);
        assert.deepEqual(posts, ['/api/jobs/old/retry']);
        """,
    )


def test_the_ask_names_the_kind_of_the_job() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        const subjects = [];
        S.ui.confirmEgress = async (options) => { subjects.push(options.subject); return true; };
        const posts = [];
        S.api = {
          get: async () => ({}),
          post: async (path) => { posts.push(path); return {job_id: 'new'}; },
          messageOf: (err) => 'Something went wrong.'
        };

        for (const media of ['image', 'video', 'audio']) {
          await S.ui.retryJob({job_id: 'old-' + media, state: 'failed',
            connector_id: 'grok', connector_kind: 'api', media_type: media});
        }

        assert.deepEqual(subjects, ['picture', 'clip', 'sound']);
        assert.equal(posts.length, 3);
        """,
    )


def test_opening_another_job_during_retry_keeps_its_button_usable() -> None:
    run_js(
        FILES,
        """
        const context = makeContext();
        const S = studio(context);
        let finishRetry;
        S.api = {
          get: async (path) => path.endsWith('/recipe') ? {} : {
            job_id: path.split('/')[3], state: 'failed',
            connector_id: 'local_comfy', connector_kind: 'local', media_type: 'image'
          },
          post: () => new Promise((resolve) => { finishRetry = resolve; }),
          messageOf: (err) => err.message
        };
        S.router = {reportError: (err) => { throw err; }};
        const first = node('main');
        S.jobDetail.mount('old', first);
        await settle();
        first.querySelector('[data-testid="job-detail-retry"]').dispatchEvent({type: 'click'});
        await settle();
        const other = node('main');
        S.jobDetail.mount('other', other);
        await settle();
        finishRetry({job_id: 'new', state: 'queued'});
        await settle();
        assert.equal(other.querySelector('[data-testid="job-detail-status"]').textContent, 'Failed');
        assert.equal(other.querySelector('[data-testid="job-detail-retry"]').disabled, false);
        """,
    )
