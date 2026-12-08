/* Studio Mac — the hash router, the shell (rail and dock), the theme
   override and the client-error beacon.
   Loaded last: every screen has registered itself by now. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The screen the app opens when the address names none. */
  const DEFAULT_ROUTE = '#create';
  const screens = StudioMac.screens;

  /* The routes that were once there and still work: an old bookmark
     lands on the screen that took the old one's place. */
  const ROUTE_ALIASES = {
    '#hub': '#tools'
  };

  /* The tab that owns a route. A screen that is not a place of its own
     belongs to the tab it was opened from, so that the dock always
     says where the operator is. */
  const TAB_OF_ROUTE = {
    '#create': '#create',
    '#gallery': '#gallery',
    '#libraries': '#libraries',
    '#prompts': '#libraries',
    '#tools': '#tools',
    '#recipe': '#tools',
    '#settings': '#tools',
    '#admin': '#tools',
    '#crop': '#tools',
    '#frame': '#tools',
    '#photo-edits': '#tools',
    '#describe': '#tools',
    '#cutout': '#tools',
    '#upscale': '#tools',
    '#ref-card': '#tools',
    '#card-builder': '#tools',
    '#animate': '#tools',
    '#edit-video': '#tools',
    '#title-card': '#tools',
    '#clean-voice': '#tools',
    '#add-sound': '#tools',
    '#setup': '#tools',
    '#tutorial': '#tools'
  };

  /* The name of the product, in the title of the window. Every screen
     carries it after its own name, so that two windows of this product
     are told apart. */
  const PRODUCT_TITLE = 'Vollen Studio';

  /* The tool icons, by the tool id the server publishes. Each tool of the
     Tools screen has an icon of its own, and none of them is the icon of
     Create, Gallery, Libraries or Tools in the dock. */
  const TOOL_ICON = {
    quick: 'create',
    gallery: 'image',
    prompts: 'list',
    crop: 'crop',
    frame: 'frame',
    'photo-edits': 'edit',
    describe: 'card',
    cutout: 'scissors',
    upscale: 'enlarge',
    'ref-card': 'person',
    'card-builder': 'grid',
    recipes: 'recipes',
    animate: 'film',
    'edit-video': 'clapper',
    'title-card': 'play',
    locations: 'globe',
    libraries: 'references',
    'clean-voice': 'audio',
    'add-sound': 'music'
  };

  /* What the queue calls each tool. A clip says Clip, a sound says
     Sound, and a picture keeps the name of the tool that made it. */
  const TOOL_LABEL = {
    quick: 'Quick Create',
    outfits: 'Outfit',
    poses: 'Pose',
    locations: 'Location',
    'photo-edits': 'Photo edit',
    cutout: 'Cut out',
    frame: 'Frame',
    'pose-maker': 'Pose picture',
    ref_card: 'Card pose',
    'ref-card': 'Card pose',
    animate: 'Clip',
    'edit-video': 'Clip',
    'title-card': 'Clip',
    'add-sound': 'Clip',
    'clean-voice': 'Sound'
  };

  /* The dock: the four places a phone reaches in one tap. */
  const DOCK = [
    {route: '#create', label: 'Create', icon: 'create', testid: 'nav-create'},
    {route: '#gallery', label: 'Gallery', icon: 'image', testid: 'nav-gallery',
      badge: 'nav-gallery-badge'},
    {route: '#libraries', label: 'Libraries', icon: 'references', testid: 'nav-libraries'},
    {route: '#tools', label: 'Tools', icon: 'tools', testid: 'nav-tools'}
  ];

  /* The icons of the screens that the tool list does not name. The tool
     list is keyed by the tool id, and a screen is not always a tool of
     its own. */
  const SCREEN_ICON = {
    create: 'create',
    gallery: 'image',
    libraries: 'references',
    tools: 'tools',
    settings: 'settings',
    recipe: 'grid',
    admin: 'tools',
    tutorial: 'learn',
    setup: 'settings'
  };

  let active = null;

  /* ---- routing ---------------------------------------------------------- */

  function normalize(hash) {
    const route = String(hash || '').split('?')[0].trim();
    /* An address that names no screen: the screen this Mac opens on.
       The Mac says which one it is - the edition names it, and a Mac
       without an edition opens on the one it has always opened on. */
    if (!route || route === '#') return '#' + state.startScreen();
    return route.charAt(0) === '#' ? route : '#' + route;
  }

  function currentRoute() {
    return normalize(global.location.hash);
  }

  /* The part of the address after the question mark: the words that
     say which library, or which view of it, is open. */
  function queryOf(hash) {
    const text = String(hash || '');
    const cut = text.indexOf('?');
    return cut < 0 ? '' : text.slice(cut);
  }

  /* The tab that owns a route. A route nobody claims is its own tab. */
  function tabOf(route) {
    return TAB_OF_ROUTE[route] || route;
  }

  /* The place of the dock that is on now. Without an edition a screen
     belongs to the tab it was opened from, so that the dock always says
     where the operator is. With one every screen of the edition is a
     place of its own. */
  function navTab(route) {
    if (state.edition()) return route;
    return tabOf(route);
  }

  /* The places of the rail and the dock.

     Without an edition they are the four places the product has always
     had. With one they are the screens the edition names, in the order
     it names them: each of them is a place of its own, and it brings
     the name and the icon of the screen itself. */
  function navItems() {
    const book = state.edition();
    if (!book) return DOCK;
    const list = Array.isArray(book.screens) ? book.screens : [];
    const items = [];
    list.forEach((entry) => {
      const name = String(entry || '').replace(/^#/, '').trim();
      if (!name) return;
      const screen = screens['#' + name];
      items.push({
        route: '#' + name,
        label: (screen && screen.title) || name,
        icon: TOOL_ICON[name] || SCREEN_ICON[name] || 'tools',
        testid: 'nav-' + name,
        /* The Gallery carries the badge of the failures. */
        badge: name === 'gallery' ? 'nav-gallery-badge' : undefined
      });
    });
    return items;
  }

  /* The screen this Mac opens on: the one its edition names, or the
     first one it has that the page knows. */
  function startRoute() {
    const book = state.edition();
    if (!book) return DEFAULT_ROUTE;
    const wanted = '#' + state.startScreen();
    if (screens[wanted]) return wanted;
    const list = Array.isArray(book.screens) ? book.screens : [];
    for (let index = 0; index < list.length; index += 1) {
      const route = '#' + String(list[index] || '').replace(/^#/, '').trim();
      if (screens[route]) return route;
    }
    return DEFAULT_ROUTE;
  }

  function focusHeading(view) {
    const heading = view.querySelector('h1');
    if (!heading) return;
    heading.setAttribute('tabindex', '-1');
    heading.focus({preventScroll: true});
  }

  function render() {
    /* The words for this machine are the ones of the system the server
       said. The note keeps them for the next paint. */
    if (StudioMac.wording && typeof StudioMac.wording.notePaint === 'function') {
      StudioMac.wording.notePaint();
    }
    /* A sheet or viewer belongs to the screen that opened it: leaving closes it. */
    document.querySelectorAll('dialog[open]').forEach((node) => {
      if (StudioMac.ui && typeof StudioMac.ui.closeDialog === 'function') StudioMac.ui.closeDialog(node);
      else node.close();
    });
    let route = currentRoute();
    /* An old bookmark: the address is put right, and the screen that
       took the old one's place is opened. */
    const alias = ROUTE_ALIASES[route];
    if (alias) {
      route = alias;
      try {
        global.history.replaceState(null, '', alias + queryOf(global.location.hash));
      } catch (err) {
        /* the address stays as it is; the screen is shown anyway */
      }
    }
    /* A screen this Mac does not have: the address is put right, and
       the screen this Mac opens on is opened. The setup is not a screen
       of the product - it is the walkthrough, and every Mac has it. */
    if (route !== '#setup' && !state.allowsScreen(route)) {
      const start = startRoute();
      route = start;
      try {
        global.history.replaceState(null, '', start);
      } catch (err) {
        /* the address stays as it is; the first screen is shown anyway */
      }
    }
    if (!screens[route]) {
      const fallback = state.edition() ? startRoute() : DEFAULT_ROUTE;
      route = fallback;
      try {
        global.history.replaceState(null, '', fallback);
      } catch (err) {
        /* the URL stays as it is; the first screen is shown anyway */
      }
    }
    const screen = screens[route];
    const view = document.getElementById('route-view');
    if (!view) return;

    /* The title of the window says which screen is on, and which product
       it belongs to. */
    const name = (screen && screen.title) || PRODUCT_TITLE;
    document.title = name === PRODUCT_TITLE ? PRODUCT_TITLE : name + ' · ' + PRODUCT_TITLE;

    if (active && typeof active.destroy === 'function') {
      try {
        active.destroy();
      } catch (err) {
        reportError(err);
      }
      active = null;
    }
    ui.clear(view);
    try {
      active = screen.mount(view, {route: route}) || null;
    } catch (err) {
      reportError(err);
      view.appendChild(ui.errorPanel('This screen could not be opened.'));
    }
    markNav(route);
    focusHeading(view);
    /* The queue belongs to the header of the screen that is on now. */
    paintQueuePill();
  }

  function go(route) {
    if (currentRoute() === route) {
      render();
      return;
    }
    global.location.hash = route;
  }

  /* ---- the shell -------------------------------------------------------- */

  function navButton(item, extraClass) {
    const node = ui.button(extraClass || '', '', () => go(item.route));
    node.appendChild(ui.icon(item.icon || 'overview', {size: 'md'}));
    node.appendChild(ui.el('span', '', item.label));
    if (item.badge) {
      /* The badge of the Gallery: the failures that are not looked at
         yet. It is there before the Gallery is ever opened. */
      const badge = ui.el('span', 'nav-badge', '');
      badge.setAttribute('data-testid', item.badge);
      badge.hidden = true;
      node.appendChild(badge);
    }
    node.setAttribute('data-route', item.route);
    if (item.testid) node.setAttribute('data-testid', item.testid);
    return node;
  }

  function buildRail() {
    const rail = document.getElementById('desktop-rail');
    if (!rail) return;
    ui.clear(rail);
    const brand = ui.el('div', 'rail-brand');
    brand.appendChild(ui.brandLockup());
    rail.appendChild(brand);
    const list = ui.el('div', 'rail-list');
    /* The rail is the dock's places; every other tool lives on Tools. */
    navItems().forEach((item) => list.appendChild(navButton(item, 'rail-item')));
    rail.appendChild(list);
    if (StudioMac.agentPanel) StudioMac.agentPanel.paintToggles();
  }

  function buildDock() {
    const dock = document.getElementById('phone-dock');
    if (!dock) return;
    ui.clear(dock);
    const list = ui.el('div', 'dock-list');
    navItems().forEach((item) => list.appendChild(navButton(item, 'dock-item')));
    dock.appendChild(list);
    if (StudioMac.agentPanel) StudioMac.agentPanel.paintToggles();
  }

  /* The place of the dock that is on now. A screen that belongs to a
     tab marks that tab, so that the dock always says where the
     operator is. */
  function markNav(route) {
    const wanted = navTab(route);
    const rail = document.getElementById('desktop-rail');
    if (rail) {
      rail.querySelectorAll('[data-route]').forEach((node) => {
        if (node.getAttribute('data-route') === wanted) node.setAttribute('aria-current', 'page');
        else node.removeAttribute('aria-current');
      });
    }
    const dock = document.getElementById('phone-dock');
    if (dock) {
      dock.querySelectorAll('[data-route]').forEach((node) => {
        if (node.getAttribute('data-route') === wanted) node.setAttribute('aria-current', 'page');
        else node.removeAttribute('aria-current');
      });
    }
  }

  /* ---- the queue in the header ------------------------------------------ */

  /* The queue is looked at often while something is being made, and now
     and then when nothing is. */
  const QUEUE_ACTIVE_MS = 5000;
  const QUEUE_IDLE_MS = 30000;

  const queue = {
    body: null,
    timer: null,
    open: false,
    sheet: null,
    list: null,
    /* 'list' shows the queue; 'detail' shows the details of one job
       that was tapped, in the place of the list. */
    mode: 'list',
    detail: null,
    back: null,
    more: null
  };

  function queueIsBusy() {
    if (!queue.body) return false;
    return Number(queue.body.running) > 0 || Number(queue.body.waiting) > 0;
  }

  function queueText() {
    if (!queue.body) return '';
    const parts = [];
    const running = Number(queue.body.running) || 0;
    const waiting = Number(queue.body.waiting) || 0;
    if (running > 0) parts.push(running + ' running');
    if (waiting > 0) parts.push(waiting + ' waiting');
    return parts.join(' · ');
  }

  function queueItems() {
    if (!queue.body || !Array.isArray(queue.body.items)) return [];
    return queue.body.items;
  }

  /* The little button in the header. It is only there when there is
     something to show. */
  function buildQueuePill() {
    const node = ui.el('button', 'queue-pill');
    node.type = 'button';
    node.setAttribute('data-testid', 'queue-pill');
    node.setAttribute('aria-label', 'Queue');
    node.setAttribute('title', 'Queue');
    node.appendChild(ui.icon('queue', {size: 'sm'}));
    node.appendChild(ui.el('span', 'queue-pill-text', ''));
    node.addEventListener('click', () => openQueueSheet());
    return node;
  }

  function paintQueuePill() {
    const header = document.querySelector('.screen-header');
    if (!header) return;
    const text = queueText();
    /* The pill sits on its own line under the header, so it never squeezes
       the screen title. */
    const next = header.nextElementSibling;
    const existing = next && next.getAttribute('data-testid') === 'queue-pill' ? next : null;
    if (!text) {
      if (existing) existing.remove();
      return;
    }
    const pill = existing || buildQueuePill();
    const label = pill.querySelector('.queue-pill-text');
    if (label) label.textContent = text;
    if (!existing) header.after(pill);
  }

  function scheduleQueuePoll() {
    if (queue.timer) {
      global.clearTimeout(queue.timer);
      queue.timer = null;
    }
    const delay = (queueIsBusy() || queue.open) ? QUEUE_ACTIVE_MS : QUEUE_IDLE_MS;
    queue.timer = global.setTimeout(pollQueue, delay);
  }

  /* The Gallery carries a badge: the failures the operator has not
     looked at yet. Only the failures of the last day are counted, and
     only the ones that came after the last look. */
  const BADGE_WINDOW_MS = 24 * 60 * 60 * 1000;

  function paintGalleryBadge(count) {
    const number = Number(count) || 0;
    document.querySelectorAll('[data-testid="nav-gallery-badge"]').forEach((node) => {
      node.textContent = number > 99 ? '99+' : String(number);
      node.hidden = number <= 0;
    });
  }

  /* The badge is looked at with the queue: the Mac is asked for the
     jobs that did not finish, and the number of the ones that are new
     is put on the Gallery. */
  let badgeBusy = false;
  async function refreshGalleryBadge() {
    if (badgeBusy) return;
    badgeBusy = true;
    try {
      /* Read every page: admission failures may never enter the queue. */
      const answer = await state.unfinishedJobs();
      const items = (answer && answer.items) || [];
      paintGalleryBadge(state.failedSince(items, state.unfinishedSeenAt(), BADGE_WINDOW_MS));
      /* The same answer says which failures are new: a job may fail
         without ever having been in the queue. */
      noteNewFailures(items);
    } catch (err) {
      /* The Mac did not answer: the badge keeps the number it had. */
    } finally {
      badgeBusy = false;
    }
  }

  /* ---- the failures that must not be lost ------------------------------ */

  /* The screen that is on now may want to look again when the queue is
     looked at: the Gallery reads the page of the jobs that are on, even
     when none of them is running. There is no second timer for it. */
  let screenRefresh = null;

  function setScreenRefresh(fn) {
    screenRefresh = typeof fn === 'function' ? fn : null;
  }

  /* The jobs that were in the queue the last time we looked. A job that
     is not in the queue any more has ended: the queue does not say how
     it ended, so the job is asked for by name. */
  let queueJobIds = [];

  /* The jobs that ended and have not answered yet. A job the Mac did
     not answer for is asked for again at the next poll. */
  const endedJobs = [];

  /* Whether the failures of the moment the studio opened were looked at
     already. They are looked at once. */
  let startupFailuresChecked = false;

  function queueIdsOf(body) {
    const items = body && Array.isArray(body.items) ? body.items : [];
    return items.filter((item) => item && item.job_id)
      .map((item) => String(item.job_id));
  }

  /* The jobs that were in the queue and are not any more have ended. */
  function noteEndedJobs(current) {
    const gone = queueJobIds.filter((id) => current.indexOf(id) < 0);
    queueJobIds = current;
    gone.forEach((id) => {
      if (endedJobs.indexOf(id) < 0) endedJobs.push(id);
    });
  }

  /* What a failure says: the screen and the mode that failed, and the
     service it failed on. */
  function failureTitle(job) {
    const name = state.jobName(job);
    const where = state.jobServiceName(job);
    if (!where) return name + ' failed';
    return name + ' failed on ' + where;
  }

  /* Why it failed: the reason the Mac gave. */
  function failureReason(job) {
    const error = job && job.error;
    return String((error && error.message) || '');
  }

  /* One failure, said out loud. A job that is Private is never said:
     its name and its reason belong to nobody. */
  function sayFailure(job) {
    if (!job || !job.job_id) return;
    if (job.private) return;
    if (!StudioMac.ui || !StudioMac.ui.failureNotices) return;
    StudioMac.ui.failureNotices.add({
      jobId: String(job.job_id),
      title: failureTitle(job),
      reason: failureReason(job)
    });
  }

  /* The jobs that ended are asked for by name. A job that failed is
     said; a job that finished or was stopped is let go; a job the Mac
     did not answer for waits for the next poll. */
  async function askEndedJobs() {
    for (const id of endedJobs.slice()) {
      let job = null;
      try {
        job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(id));
      } catch (err) {
        const status = err && err.status ? err.status : 0;
        if (status === 404) {
          /* The job is not there any more: it is let go. */
          endedJobs.splice(endedJobs.indexOf(id), 1);
          continue;
        }
        /* The Mac did not answer: the job waits for the next poll. */
        continue;
      }
      if (!job || ['failed', 'completed', 'cancelled'].indexOf(job.state) < 0) continue;
      endedJobs.splice(endedJobs.indexOf(id), 1);
      if (job.state === 'failed') sayFailure(job);
    }
  }

  /* The failures that are new since the operator looked: they are said
     out loud, and they are counted on the Gallery. */
  function noteNewFailures(items) {
    const cutoff = state.unfinishedSeenAt();
    (items || []).forEach((job) => {
      if (!job || job.state !== 'failed') return;
      if (job.private) return;
      const at = state.jobMoment(job);
      if (!at || at <= cutoff) return;
      sayFailure(job);
    });
  }

  /* The failures that are waiting when the studio opens. The moment the
     operator looked at the jobs that did not finish is the line: the
     failures before it are not news, and they are in the gallery for
     the asking. */
  async function checkStartupFailures() {
    if (startupFailuresChecked) return;
    startupFailuresChecked = true;
    const cutoff = state.unfinishedSeenAt();
    try {
      const answer = await state.unfinishedJobs();
      const items = (answer && Array.isArray(answer.items)) ? answer.items : [];
      items.forEach((job) => {
        if (!job || job.state !== 'failed') return;
        if (job.private) return;
        const at = state.jobMoment(job);
        if (!at || at <= cutoff) return;
        sayFailure(job);
      });
    } catch (err) {
      startupFailuresChecked = false;
      /* The Mac did not answer: the next poll looks again. */
    }
  }

  let polling = false;
  async function pollQueue() {
    if (polling) return;
    polling = true;
    queue.timer = null;
    try {
      try {
        const body = await StudioMac.api.get('/api/queue');
        queue.body = body || null;
        /* The jobs that were in the queue and are not any more have
           ended: they are asked for by name. */
        noteEndedJobs(queueIdsOf(queue.body));
      } catch (err) {
        /* The Mac did not answer. The queue is looked at again later. */
      }
      paintQueuePill();
      if (queue.open) paintQueueSheet();
      /* The screen that is on now looks again with the queue. */
      if (screenRefresh) {
        try {
          const answer = screenRefresh();
          if (answer && typeof answer.catch === 'function') {
            answer.catch(function () {
              /* the screen looks again at the next poll */
            });
          }
        } catch (err) {
          reportError(err);
        }
      }
      /* The failures are looked for. A failure here never stops the
         queue: it is only looked for again at the next poll. */
      await askEndedJobs().catch(function () {
        /* the next poll looks again */
      });
      if (state.data.bootstrap) await checkStartupFailures();
      refreshGalleryBadge().catch(function () {
        /* the badge waits for the next poll */
      });
    } finally {
      polling = false;
      scheduleQueuePoll();
    }
  }

  /* ---- the queue sheet -------------------------------------------------- */

  function queueWaitingText(item) {
    const parts = [];
    const place = StudioMac.fmt.ordinal(item.position);
    if (place) parts.push(place + ' in line');
    const eta = StudioMac.fmt.eta(item.eta_s);
    if (eta) parts.push(eta);
    return parts.join(' · ');
  }

  function queueRunningText(item) {
    const started = item.started_at ? Date.parse(item.started_at) : NaN;
    const seconds = isNaN(started)
      ? 0
      : Math.max(0, Math.floor((Date.now() - started) / 1000));
    const parts = ['Running', StudioMac.fmt.clock(seconds)];
    /* A job that says how far it has come (a clip upscale on this Mac). */
    if (item.progress_text) {
      parts.push(item.progress_text);
      return parts.join(' · ');
    }
    return parts.join(' · ');
  }

  function queueRow(item) {
    const row = ui.el('div', 'queue-row');
    row.setAttribute('data-testid', 'queue-row');
    row.setAttribute('data-job-id', item.job_id);
    /* The row opens the details of the job: what it was run with, and
       how long it will take. */
    row.setAttribute('role', 'button');
    row.setAttribute('tabindex', '0');
    row.setAttribute('aria-label', 'Details of this job');
    row.addEventListener('click', () => openJobDetails(item.job_id));
    row.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      openJobDetails(item.job_id);
    });
    if (item.thumbnail_url) {
      const picture = ui.el('img', 'queue-row-picture');
      picture.src = item.thumbnail_url;
      picture.alt = '';
      picture.loading = 'lazy';
      row.appendChild(picture);
    } else {
      row.appendChild(ui.el('span', 'queue-row-tool', TOOL_LABEL[item.tool_id] || 'Picture'));
    }
    const words = ui.el('div', 'queue-row-words');
    words.appendChild(ui.el('div', 'queue-row-prompt', item.prompt_preview || ''));
    words.appendChild(ui.el('div', 'queue-row-state',
      item.state === 'queued' ? queueWaitingText(item) : queueRunningText(item)));
    row.appendChild(words);
    const cancel = ui.iconButton('close', 'Cancel this job', (event) => {
      /* The cancel button is its own thing: it never opens the
         details of the job. */
      if (event && event.stopPropagation) event.stopPropagation();
      cancelQueueJob(item);
    }, {
      className: 'queue-row-cancel',
      testid: 'queue-cancel'
    });
    row.appendChild(cancel);
    return row;
  }

  /* A button of the header is taken off the screen: the hidden flag
     alone would not do it, because a button has its own display rule. */
  function showTool(node, wanted) {
    if (!node) return;
    node.hidden = !wanted;
    node.style.display = wanted ? '' : 'none';
  }

  /* The details of one job. When the sheet of the queue is open, the
     details take its place, with a Back that returns to the list. */
  function openJobDetails(jobId) {
    if (!jobId) return;
    if (!queue.sheet) {
      /* The details are asked for from somewhere else: the sheet of the
         app opens them. */
      if (StudioMac.jobDetail && typeof StudioMac.jobDetail.open === 'function') {
        StudioMac.jobDetail.open(jobId);
      }
      return;
    }
    if (!StudioMac.jobDetail || typeof StudioMac.jobDetail.mount !== 'function') return;
    queue.mode = 'detail';
    ui.clear(queue.sheet.body);
    setQueueTitle('Job details');
    showTool(queue.back, true);
    showTool(queue.more, false);
    const holder = ui.el('div', 'queue-detail');
    queue.sheet.body.appendChild(holder);
    queue.detail = StudioMac.jobDetail.mount(jobId, holder);
  }

  /* The way back from the details of one job to the list. */
  function showQueueList() {
    if (!queue.sheet) return;
    if (queue.detail) {
      const detail = queue.detail;
      queue.detail = null;
      detail.stop();
    }
    queue.mode = 'list';
    showTool(queue.back, false);
    showTool(queue.more, true);
    setQueueTitle('Queue');
    const list = ui.el('div', 'queue-list');
    queue.list = list;
    ui.clear(queue.sheet.body);
    queue.sheet.body.appendChild(list);
    paintQueueSheet();
  }

  /* The name of the sheet of the queue: it says what is on now. */
  function setQueueTitle(text) {
    if (!queue.sheet) return;
    const title = queue.sheet.dialog.querySelector('.sheet-title');
    if (title) title.textContent = text;
  }

  function paintQueueSheet() {
    if (!queue.list) return;
    /* The details of one job are on now: the list waits. */
    if (queue.mode === 'detail') return;
    const body = queue.list;
    ui.clear(body);
    const items = queueItems();
    if (!items.length) {
      body.appendChild(ui.emptyState('Nothing is being made right now.'));
      return;
    }
    items.forEach((item) => body.appendChild(queueRow(item)));
  }

  /* The menu of the queue: the things that are done to the whole queue
     rather than to one job. */
  function openQueueMenu() {
    const waiting = queueItems().filter((item) => item.state === 'queued');
    const items = [];
    if (waiting.length > 1) {
      items.push({
        label: 'Cancel all waiting',
        icon: 'close',
        danger: true,
        testid: 'queue-cancel-all',
        onClick: () => confirmCancelAll(waiting)
      });
    } else {
      items.push({
        label: 'Nothing to cancel for the whole queue',
        icon: 'info',
        disabled: true
      });
    }
    ui.overflowMenu(items, {title: 'Queue'});
  }

  function openQueueSheet() {
    if (queue.sheet) return;
    queue.open = true;
    queue.mode = 'list';
    const list = ui.el('div', 'queue-list');
    const more = ui.iconButton('more', 'More actions', () => openQueueMenu(), {
      testid: 'queue-more'
    });
    queue.sheet = ui.openSheet({
      title: 'Queue',
      body: list,
      size: 'auto',
      headTools: [more],
      onClose: () => {
        if (queue.detail) queue.detail.stop();
        queue.open = false;
        queue.sheet = null;
        queue.list = null;
        queue.detail = null;
        queue.back = null;
        queue.more = null;
      }
    });
    queue.list = list;
    queue.more = more;
    /* The way back from the details of one job: it is only there when
       the details are on now. */
    const back = ui.iconButton('back', 'Back to the queue', () => showQueueList(), {
      className: 'queue-back',
      testid: 'queue-back'
    });
    showTool(back, false);
    queue.sheet.head.insertBefore(back, queue.sheet.head.firstChild);
    queue.back = back;
    paintQueueSheet();
    pollQueue();
  }

  async function cancelJobById(jobId) {
    try {
      await StudioMac.api.post(
        '/api/jobs/' + encodeURIComponent(jobId) + '/cancel', {}
      );
      ui.toast('The job was cancelled.');
      return true;
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
      return false;
    }
  }

  async function cancelQueueJob(item) {
    await cancelJobById(item.job_id);
    pollQueue();
  }

  /* Cancel every job that waits. The operator is asked first. */
  async function confirmCancelAll(waiting) {
    const yes = await ui.confirmDanger(
      'Cancel all waiting?',
      'Cancel ' + waiting.length + ' waiting jobs? The one that is running goes on.',
      'Cancel all',
      {
        cancelLabel: 'Keep them',
        icon: 'close',
        testid: 'queue-cancel-all-confirm'
      }
    );
    if (!yes) return;
    for (let index = 0; index < waiting.length; index += 1) {
      await cancelJobById(waiting[index].job_id);
    }
    pollQueue();
  }

  /* ---- the client-error beacon ------------------------------------------ */

  function sanitize(message) {
    let text = String(message === undefined || message === null ? '' : message);
    text = text.replace(/https?:\/\/\S+/gi, 'url');
    text = text.replace(/[A-Za-z0-9+/]{48,}={0,2}/g, 'data');
    text = text.replace(/(authorization|bearer|api[-_ ]?key|secret|token)\s*[:=]?\s*\S+/gi, '$1');
    text = text.replace(/[a-zA-Z]:\\|\/(?:[\w.-]+\/){2,}[\w.-]+/g, 'path');
    if (text.length > 1800) text = text.slice(0, 1800);
    return text;
  }

  let beaconTimer = null;
  function reportError(error) {
    const raw = error && error.message ? error.message : String(error || 'Unknown error');
    const message = sanitize(raw);
    if (!message) return;
    if (beaconTimer) global.clearTimeout(beaconTimer);
    beaconTimer = global.setTimeout(() => {
      beaconTimer = null;
      const route = String(currentRoute()).slice(0, 100);
      StudioMac.api.post('/api/client-errors', {message: message.slice(0, 2000), route: route})
        .catch(() => { /* the beacon is best effort */ });
    }, 50);
  }

  /* ---- start ------------------------------------------------------------ */

  /* The express setup opens on a Mac that has never had it: the
     preferences say so. The address is put right before the first
     paint, so that the walkthrough is the first thing on the screen and
     the Create screen is never shown first. */
  function setupStep(preferences) {
    const setup = (preferences && preferences.express_setup) || null;
    if (!setup) return 0;
    if (setup.done === true) return 0;
    const wanted = parseInt(setup.current_step, 10);
    if (!isFinite(wanted)) return 1;
    return wanted;
  }

  function start() {
    state.applyTheme(state.storedTheme());

    /* The bootstrap and the preferences are asked for at once. The first
       paint waits for both: the preferences say whether the walkthrough
       opens, and the bootstrap says what this Mac has - the screens of
       it, and the screen it opens on. Nothing is shown before the
       Mac has said, so that a screen of another edition is never seen
       for a moment.

       A Mac that did not answer about itself shows nothing at all: the
       answer is what says which screens may be opened, and without it
       no screen may be. The fault is said where it has always been
       said, and there is no second try. */
    const bootstrap = state.load().then((answer) => answer, (err) => {
      /* The Mac did not answer about itself: nothing is shown. */
      reportError(err);
      return null;
    });
    const preferences = state.loadPreferences().then((answer) => answer, (err) => {
      /* The Mac did not answer: the studio opens as it always does, and
         the walkthrough waits for the next start. */
      reportError(err);
      return null;
    });

    global.addEventListener('error', (event) => {
      reportError(event.error || event.message || 'Uncaught error');
    });
    global.addEventListener('unhandledrejection', (event) => {
      reportError(event.reason || 'Unhandled rejection');
    });

    const skip = document.querySelector('[data-skip-link]');
    if (skip) {
      skip.addEventListener('click', (event) => {
        event.preventDefault();
        const view = document.getElementById('route-view');
        if (view) view.focus();
      });
    }

    Promise.all([bootstrap, preferences]).then((answers) => {
      /* The Mac did not say what it is: no screen may be opened, and
         one plain line says so instead of a blank page. */
      if (!answers[0]) {
        const view = document.getElementById('route-view');
        if (view) {
          view.textContent = '';
          const line = document.createElement('p');
          line.className = 'settings-note';
          line.setAttribute('role', 'alert');
          line.setAttribute('data-testid', 'app-start-failed');
          line.textContent = 'Studio could not load. Reload the page.';
          view.appendChild(line);
        }
        return;
      }
      const step = setupStep(answers[1]);
      if (step) {
        const wanted = StudioMac.setup ? StudioMac.setup.clampStep(step) : step;
        try {
          global.history.replaceState(null, '', '#setup?step=' + wanted);
        } catch (err) {
          global.location.hash = '#setup?step=' + wanted;
        }
      }
      /* The rail and the dock are painted now: the Mac has said which
         places this Mac has. */
      buildRail();
      buildDock();
      /* The Agent panel knows what this Mac may open, so it waits for
         the Mac as well. */
      if (StudioMac.agentPanel) StudioMac.agentPanel.mount();
      render();
      pollQueue();
      /* The address is listened to from now on. Before the Mac had
         said, a change of the address could open a screen this Mac does
         not have. */
      global.addEventListener('hashchange', render);
      /* The failures that are waiting when the studio opens are said
         once, now that the Mac has said what this machine is. */
      checkStartupFailures();
      /* The first paint may have been made before the server had said
         which system this is. When the words are the wrong ones, the
         screen is painted again with the right ones. */
      if (StudioMac.wording && typeof StudioMac.wording.repaintNeeded === 'function' &&
          StudioMac.wording.repaintNeeded()) {
        render();
      }
    }, (err) => {
      reportError(err);
    });
  }

  StudioMac.router = {
    screens: screens,
    go: go,
    render: render,
    currentRoute: currentRoute,
    reportError: reportError,
    TOOL_ICON: TOOL_ICON,
    paintGalleryBadge: paintGalleryBadge,
    setScreenRefresh: setScreenRefresh,
    buildRail: buildRail,
    buildDock: buildDock
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})(window);
