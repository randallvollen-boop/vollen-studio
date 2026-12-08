/* Studio Mac — the pictures that stand for the things the operator keeps:
   the saved prompts, the poses in words and the expressions.

   One place makes those pictures, asks which engine draws them, and
   watches the job that is making one. The screens that show the
   pictures use it, so that a picture of a prompt and a picture of a
   pose are made the same way. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* Where the engine of the last cover picture is kept. It is only a
     convenience: the choice is remembered, never obeyed blindly. */
  const ENGINE_KEY = 'studio-mac-cover-engine';

  /* The key the older builds used, for the prompt pictures. It is read
     once, so that the choice the operator made is not lost. */
  const OLD_ENGINE_KEY = 'studio-mac-prompt-cover-engine';

  /* The kinds of thing that may have a picture, and what they are
     called. */
  const KINDS = {
    prompt: {label: 'prompt', plural: 'prompts'},
    word_pose: {label: 'pose in words', plural: 'poses in words'},
    expression: {label: 'expression', plural: 'expressions'}
  };

  /* How often the sweep is asked how far it has come. */
  const WATCH_MS = 3000;

  /* The engine of the last cover picture, if this browser kept it. */
  function storedEngine() {
    try {
      const found = String(global.localStorage.getItem(ENGINE_KEY) || '');
      if (found) return found;
      return String(global.localStorage.getItem(OLD_ENGINE_KEY) || '');
    } catch (err) {
      /* private mode: the choice is not kept */
      return '';
    }
  }

  /* The engine of the last cover picture is kept, so that the next
     picture is made with the same one. */
  function rememberEngine(engineId) {
    try {
      global.localStorage.setItem(ENGINE_KEY, String(engineId || ''));
    } catch (err) {
      /* private mode: the choice is not kept */
    }
  }

  /* The local engines that may draw a picture from words, and that may
     run right now. The bootstrap is the only authority: an engine that
     is not published here is not on this Mac. */
  async function availableEngines() {
    try {
      await state.load();
    } catch (err) {
      /* the Mac did not answer: the rule of the Mac decides */
      return [];
    }
    const found = [];
    state.connectors().forEach((spec) => {
      if (!spec || spec.kind !== 'local') return;
      (spec.capabilities || []).forEach((capability) => {
        if (!capability || capability.id !== 't2i') return;
        (capability.engines || []).forEach((engine) => {
          if (!engine || !engine.id) return;
          if (engine.proven !== true) return;
          if (engine.unavailable_reason) return;
          found.push(engine);
        });
      });
    });
    return found;
  }

  /* The name of the model behind an engine, said in one word. */
  function familyHint(engine) {
    const label = String((engine && engine.family_label) || '');
    if (!label) return '';
    const cut = label.indexOf(' ');
    return cut > 0 ? label.slice(0, cut) : label;
  }

  /* The engine the picture is made with.

     When this Mac has more than one engine that may draw a picture
     from words, the operator is asked which one: the choice is
     remembered, so that the next picture is made with the same one.
     When there is only one engine, or none, the rule of this Mac
     decides and nothing is asked.

     The answer is the id of the engine, null when the sheet was
     closed, and undefined when there was nothing to choose.
  */
  async function chooseEngine() {
    const engines = await availableEngines();
    if (engines.length < 2) return undefined;
    const remembered = storedEngine();
    const wanted = remembered && engines.some((engine) => engine.id === remembered)
      ? remembered
      : engines[0].id;
    return await askEngine(engines, wanted);
  }

  /* The choice of the engine, in chips. A chip that is tapped makes
     the picture with that engine; the sheet may also be closed, and
     then nothing is made. */
  function askEngine(engines, wanted) {
    return new Promise((resolve) => {
      let chosen = null;
      let sheet = null;
      const body = ui.el('div', 'stack');
      body.style.display = 'flex';
      body.style.flexDirection = 'column';
      body.style.gap = 'var(--studio-space-2)';
      body.appendChild(ui.el('p', 'settings-note',
        'Which engine should draw this picture?'));
      const chips = ui.el('div', 'chips');
      engines.forEach((engine) => {
        const chip = ui.button('chip chip--sized', '', () => {
          chosen = engine.id;
          rememberEngine(engine.id);
          if (sheet) ui.closeDialog(sheet.dialog);
          resolve(chosen);
        });
        chip.appendChild(ui.el('span', 'chip-label', engine.label || engine.id));
        const hint = familyHint(engine);
        if (hint) chip.appendChild(ui.el('span', 'chip-note', hint));
        chip.setAttribute('data-testid', 'cover-engine-' + engine.id);
        if (engine.id === wanted) chip.classList.add('is-on');
        chips.appendChild(chip);
      });
      body.appendChild(chips);
      sheet = ui.openSheet({
        title: 'Make the picture with',
        body: body,
        onClose: () => resolve(chosen)
      });
    });
  }

  /* The address of the picture of one thing. */
  function coverPath(kind, itemId) {
    return '/api/covers/' + encodeURIComponent(kind) + '/' + encodeURIComponent(itemId);
  }

  /* The picture of one thing, made now. The operator asked for this
     one: it does not wait for the sweep. */
  async function makePicture(kind, itemId, options) {
    const opts = options || {};
    const engineId = await chooseEngine();
    /* The sheet was closed: nothing is made. */
    if (engineId === null) return;
    try {
      const job = await StudioMac.api.post(
        coverPath(kind, itemId),
        engineId ? {engine_id: engineId} : {}
      );
      ui.toast('Making the picture…');
      if (job && job.job_id) watchJob(job.job_id, opts.onDone);
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
    }
  }

  /* A picture of the gallery stands for this thing from now on. */
  async function pickGalleryPicture(kind, itemId, options) {
    const opts = options || {};
    const kindLabel = (KINDS[kind] && KINDS[kind].label) || 'this one';
    const label = opts.label || kindLabel;
    let job = null;
    try {
      job = await ui.pickJob({title: 'Choose a picture for ' + label});
    } catch (err) {
      StudioMac.router.reportError(err);
      return;
    }
    if (!job) return;
    try {
      await StudioMac.api.patch(coverPath(kind, itemId), {job_id: job.job_id});
      ui.toast('Picture set.');
      if (typeof opts.onDone === 'function') opts.onDone();
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
    }
  }

  /* The job that is making a picture is watched until it is done. */
  function watchJob(jobId, onDone) {
    if (!jobId) return;
    ui.pollJob(jobId).then(() => {
      if (typeof onDone === 'function') onDone();
    }, () => {
      if (typeof onDone === 'function') onDone();
    });
  }

  /* The pictures that stand for the things of one kind, by the id of
     the thing. */
  async function linksOf(kind) {
    const found = {};
    try {
      const answer = await StudioMac.api.get(
        '/api/covers/links?kind=' + encodeURIComponent(kind));
      const items = (answer && Array.isArray(answer.items)) ? answer.items : [];
      items.forEach((item) => {
        if (!item || !item.item_id) return;
        found[item.item_id] = item.thumb_url || null;
      });
    } catch (err) {
      /* The Mac did not answer: the things have no picture for now. */
      return {};
    }
    return found;
  }

  /* How far the sweep of the pictures has come. */
  function sweepOf(answer) {
    if (!answer) return {running: false, done: 0, total: 0, kinds: []};
    return {
      running: answer.running === true,
      done: Number(answer.done || 0),
      total: Number(answer.total || 0),
      kinds: Array.isArray(answer.kinds) ? answer.kinds : []
    };
  }

  async function sweepState() {
    try {
      return sweepOf(await StudioMac.api.get('/api/covers'));
    } catch (err) {
      return sweepOf(null);
    }
  }

  /* Start the sweep of the pictures of these kinds. Without a name the
     sweep takes every kind this Mac keeps a picture for. */
  async function startSweep(kinds, options) {
    const opts = options || {};
    try {
      const answer = await StudioMac.api.post(
        '/api/covers/start',
        kinds && kinds.length ? {kinds: kinds} : {}
      );
      const sweep = sweepOf(answer);
      if (typeof opts.onDone === 'function') opts.onDone(sweep);
      return sweep;
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
      return null;
    }
  }

  /* Stop the sweep. */
  async function stopSweep(options) {
    const opts = options || {};
    try {
      const answer = await StudioMac.api.post('/api/covers/stop', {});
      const sweep = sweepOf(answer);
      if (typeof opts.onDone === 'function') opts.onDone(sweep);
      return sweep;
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
      return null;
    }
  }

  /* The sweep is watched here, so that every screen keeps up with the
     pictures that are being made the same way.

     ``onState`` is called with the state of the sweep every few seconds,
     until the sweep is not running any more. The disposer that comes
     back stops the watching: the screen calls it when it goes away.

     ``options.sweep`` is the state the screen already knows. When it says
     the sweep is not running, the Mac is not asked at all. */
  function watchSweep(onState, options) {
    const opts = options || {};
    let timer = null;
    let stopped = false;

    function dispose() {
      stopped = true;
      if (timer) {
        global.clearTimeout(timer);
        timer = null;
      }
    }

    const known = opts.sweep || null;
    if (known && known.running !== true) return dispose;

    async function refresh() {
      if (stopped) return;
      const sweep = sweepOf(await sweepState());
      if (stopped) return;
      if (typeof onState === 'function') {
        try {
          await onState(sweep);
        } catch (err) {
          StudioMac.router.reportError(err);
        }
      }
      if (stopped) return;
      if (!sweep.running) return;
      timer = global.setTimeout(refresh, WATCH_MS);
    }

    timer = global.setTimeout(refresh, WATCH_MS);
    return dispose;
  }

  StudioMac.covers = {
    linksOf: linksOf,
    makePicture: makePicture,
    pickGalleryPicture: pickGalleryPicture,
    startSweep: startSweep,
    stopSweep: stopSweep,
    sweepOf: sweepOf,
    sweepState: sweepState,
    watchSweep: watchSweep
  };
})(window);
