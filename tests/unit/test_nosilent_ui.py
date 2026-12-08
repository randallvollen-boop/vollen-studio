"""Job history and failures stay visible across screens and queue polls."""

from test_failed_jobs_ui import WEB, run_js


SETUP = r"""
const originalNode = node;
node = function(tag) {
  const el = originalNode(tag);
  Object.defineProperty(el, 'firstChild', {get() { return this.children[0] || null; }});
  Object.defineProperty(el, 'childNodes', {get() { return this.children; }});
  el.appendChild = function(child) { child.parentNode = this; this.children.push(child); return child; };
  el.removeChild = function(child) {
    this.children = this.children.filter((c) => c !== child); child.parentNode = null;
  };
  el.remove = function() { if (this.parentNode) this.parentNode.removeChild(this); };
  el.insertBefore = function(child, before) {
    const at = this.children.indexOf(before);
    if (at < 0) return this.appendChild(child);
    child.parentNode = this; this.children.splice(at, 0, child); return child;
  };
  return el;
};
const context = makeContext(makeStorage(true));
load(context, 'state.js');
load(context, 'components.js');
const S = context.StudioMac;
S.state.data.bootstrap = {
  tools: [{id: 'quick', label: 'Quick Create'}, {id: 'animate', label: 'Animate'}],
  connectors: [{id: 'pictures_elsewhere', label: 'Pictures elsewhere'}, {id: 'grok', label: 'Grok Imagine (xAI)'}]
};
const text = (el) => el.textContent + el.children.map(text).join(' ');
const get = (root, id) => root.querySelector('[data-testid="' + id + '"]');
const click = (el) => el.dispatchEvent({type: 'click', stopPropagation() {}});
const settle = async () => { for (let i = 0; i < 80; i++) await Promise.resolve(); };
const now = Date.now();
function job(id, state, extra) {
  return Object.assign({job_id: id, state, tool_id: 'quick', capability: 't2i',
    connector_id: 'pictures_elsewhere', media_type: 'image', created_at: new Date(now - 60000).toISOString(),
    completed_at: ['failed', 'completed', 'cancelled'].includes(state)
      ? new Date(now - 10000).toISOString() : null}, extra || {});
}
"""


def test_all_jobs_rows_paging_private_and_poll_refresh():
    run_js([WEB / name for name in ('state.js', 'components.js', 'gallery.js')], SETUP + r"""
      let refresh = null;
      const opened = [], queries = [];
      S.router = {setScreenRefresh(fn) { refresh = fn; }, paintGalleryBadge() {}, reportError(err) { throw err; }};
      S.jobDetail = {open(id) { opened.push(id); }};
      S.fmt = {when(value) { return value; }};
      S.ui.guideButton = () => node('button');
      S.ui.skeletons = () => node('div');
      const states = ['queued', 'submitted', 'running', 'fetching', 'completed', 'failed', 'cancelled'];
      const jobs = states.map((state, i) => job('j' + i, state));
      jobs[4].artifacts = [{artifact_id: 'one'}, {artifact_id: 'two'}];
      let responseJobs = jobs;
      let pendingPage = null;
      S.api = {get: async (query) => {
        queries.push(query);
        if (!query.includes('view=all')) return {items: [], pages: 1, total: 0};
        if (pendingPage) return new Promise((resolve) => { pendingPage.resolve = resolve; });
        const page = Number(new URL('http://test' + query).searchParams.get('page'));
        return {items: page === 2 ? [job('second-page', 'completed')] : responseJobs,
          pages: 2, total: 31};
      }};
      load(context, 'gallery.js');
      const root = node('main');
      const screen = S.screens['#gallery'].mount(root);
      await settle();
      click(get(root, 'gallery-filter-jobs'));
      await settle();
      let rows = root.querySelectorAll('[data-testid="gallery-job-row"]');
      assert.equal(rows.length, 7, 'one row per job, not per artifact');
      assert.equal(get(root, 'gallery-grid').hidden, true);
      assert.equal(get(root, 'gallery-media-image').hidden, true);
      assert.equal(get(root, 'gallery-show-private').hidden, false);
      assert.equal(get(root, 'gallery-pager').hidden, false);
      assert.ok(text(rows[0]).includes('Quick Create · From words'));
      assert.ok(text(rows[0]).includes('Pictures elsewhere'));
      assert.ok(text(rows[0]).includes('Waiting'));
      assert.ok(text(rows[2]).includes('Working'));
      assert.ok(text(rows[4]).includes('Done'));
      assert.ok(text(rows[4]).includes('50 s'));
      assert.ok(text(rows[5]).includes('Failed'));
      assert.ok(text(rows[6]).includes('Stopped'));
      click(rows[2]);
      assert.deepEqual(opened, ['j2']);
      assert.ok(queries.filter((q) => q.includes('view=all')).every((q) =>
        !q.includes('show_private') && !q.includes('media_type')));
      click(get(root, 'gallery-page-next'));
      await settle();
      assert.equal(root.querySelectorAll('[data-testid="gallery-job-row"]')[0].getAttribute('data-job-id'), 'second-page');
      const box = get(root, 'gallery-show-private');
      box.checked = true;
      box.dispatchEvent({type: 'change'});
      await settle();
      assert.ok(queries.at(-1).includes('view=all') && queries.at(-1).includes('show_private=1'));
      responseJobs = [job('new', 'running')];
      await refresh();
      assert.equal(root.querySelectorAll('[data-testid="gallery-job-row"]').length, 1);
      assert.ok(text(get(root, 'gallery-jobs')).includes('Working'));
      responseJobs = [job('new', 'completed')];
      await refresh();
      assert.ok(text(get(root, 'gallery-jobs')).includes('Done'));
      pendingPage = {};
      click(get(root, 'gallery-page-next'));
      await settle();
      const pending = pendingPage;
      const count = queries.length;
      await refresh();
      assert.equal(queries.length, count, 'queue refresh cannot supersede a pending page turn');
      screen.destroy();
      assert.equal(refresh, null);
      pending.resolve({items: [job('late', 'failed')], total: 31, pages: 2});
      await settle();
      assert.equal(root.querySelectorAll('[data-testid="gallery-job-row"]')[0].getAttribute('data-job-id'), 'new');
    """)


POLL_SETUP = r"""
let boot = null;
const timers = new Map();
let timerId = 0;
context.setTimeout = (fn, ms) => { timers.set(++timerId, {fn, ms}); return timerId; };
context.clearTimeout = (id) => timers.delete(id);
context.document.addEventListener = (event, fn) => { if (event === 'DOMContentLoaded') boot = fn; };
S.state.applyTheme = () => {};
S.state.load = async () => S.state.data.bootstrap;
S.state.loadPreferences = async () => ({});
const opened = [], routes = [], queries = [];
S.jobDetail = {open(id) { opened.push(id); }};
let queueItems = [], unfinishedPages = [[]], detailJobs = {};
let failDetails = false, failUnfinished = false;
S.api = {get: async (query) => {
  queries.push(query);
  if (query === '/api/queue') return {items: queueItems, running: queueItems.length, waiting: 0};
  if (query.includes('view=unfinished')) {
    if (failUnfinished) throw new Error('temporary network failure');
    const page = Number(new URL('http://test' + query).searchParams.get('page') || 1);
    return {items: unfinishedPages[page - 1], pages: unfinishedPages.length,
      total: unfinishedPages.flat().length};
  }
  if (query.startsWith('/api/jobs/')) {
    if (failDetails) throw new Error('temporary network failure');
    return detailJobs[decodeURIComponent(query.slice('/api/jobs/'.length))];
  }
  throw new Error('Unexpected API query ' + query);
}};
load(context, 'app.js');
S.router.go = (route) => routes.push(route);
async function poll() {
  const entry = [...timers.entries()].find(([_id, task]) => task.ms === 5000 || task.ms === 30000);
  assert.ok(entry, 'the queue always schedules its next poll');
  timers.delete(entry[0]);
  await entry[1].fn();
  await settle();
}
"""


def test_queue_failure_notice_deduplicates_dismisses_and_collapses():
    run_js([WEB / name for name in ('state.js', 'components.js', 'app.js')], SETUP + POLL_SETUP + r"""
      context.localStorage.setItem(S.state.UNFINISHED_SEEN_KEY, new Date(now).toISOString());
      queueItems = [job('active', 'running')];
      boot();
      await settle();
      let refreshed = 0;
      S.router.setScreenRefresh(() => { refreshed++; });
      queueItems = [];
      detailJobs.active = job('active', 'failed', {completed_at: new Date(now + 1000).toISOString(),
        error: {message: 'First line\nNot the first line'}});
      failDetails = true;
      await poll();
      assert.equal(S.ui.failureNotices.pending(), 0);
      failDetails = false;
      await poll();
      assert.ok(refreshed >= 2);
      assert.equal(S.ui.failureNotices.pending(), 1);
      let host = get(context.document.body, 'failure-notices');
      assert.ok(text(host).includes('Quick Create · From words failed on Pictures elsewhere'));
      assert.ok(text(host).includes('First line'));
      assert.ok(!text(host).includes('Not the first line'));
      click(get(host, 'failure-notice-why'));
      assert.deepEqual(opened, ['active']);
      unfinishedPages = [[detailJobs.active]];
      await poll();
      assert.equal(S.ui.failureNotices.pending(), 1);
      click(get(host, 'failure-notice-dismiss'));
      assert.equal(host.hidden, true);
      await poll();
      assert.equal(S.ui.failureNotices.pending(), 0, 'dismissed job is not announced again');
      unfinishedPages = [[detailJobs.active, job('a', 'failed', {completed_at: new Date(now + 2000).toISOString()})],
        [job('b', 'failed', {completed_at: new Date(now + 3000).toISOString()})]];
      await poll();
      assert.equal(S.ui.failureNotices.pending(), 2);
      assert.ok(text(host).includes('2 jobs failed'));
      click(get(host, 'failure-notice-them'));
      assert.deepEqual(routes, ['#gallery']);
      assert.equal(context.sessionStorage.getItem(S.state.GALLERY_FILTER_KEY), 'unfinished');
      click(get(host, 'failure-notice-dismiss'));
      assert.equal(host.hidden, true);
      assert.ok(S.state.unfinishedSeenAt() >= now, 'dismissed failures count as seen');
      // An older look at the gallery is moved up to the dismissal, which clears the badge.
      context.localStorage.setItem(S.state.UNFINISHED_SEEN_KEY, new Date(now - 3600000).toISOString());
      S.ui.failureNotices.add({jobId: 'c', title: 'c failed'});
      click(get(host, 'failure-notice-dismiss'));
      assert.ok(Date.parse(context.localStorage.getItem(S.state.UNFINISHED_SEEN_KEY)) >= now,
        'the Gallery badge clears with the notice');
    """)


def test_startup_failures_page_retry_cutoff_and_private():
    run_js([WEB / name for name in ('state.js', 'components.js', 'app.js')], SETUP + POLL_SETUP + r"""
      context.localStorage.setItem(S.state.UNFINISHED_SEEN_KEY, new Date(now - 20000).toISOString());
      unfinishedPages = [[
        job('old', 'failed', {completed_at: new Date(now - 30000).toISOString()}),
        job('private', 'failed', {private: true}), job('stopped', 'cancelled')
      ], [job('new', 'failed', {error: {message: 'A useful reason'}})]];
      failUnfinished = true;
      boot();
      await settle();
      assert.equal(S.ui.failureNotices.pending(), 0);
      failUnfinished = false;
      await poll();
      assert.equal(S.ui.failureNotices.pending(), 1);
      const host = get(context.document.body, 'failure-notices');
      assert.equal(get(host, 'failure-notice').getAttribute('data-job-id'), 'new');
      assert.ok(queries.some((query) => query.includes('page=2')));
      await poll();
      assert.equal(S.ui.failureNotices.pending(), 1);
      assert.equal(S.state.jobDuration(job('unknown', 'completed', {completed_at: null, created_at: null})), '');
      assert.equal(S.state.jobDuration(job('terminal', 'completed', {completed_at: null, updated_at: null})), '');
    """)
