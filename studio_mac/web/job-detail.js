/* Studio Mac — the details of one job: what it was run with, and how
   long it will take.

   The sheet is opened from the queue of the header and from the box of
   the jobs that did not finish in the gallery. It looks the job again
   every two seconds while it is open, and it stops when the job is done
   or when the sheet is closed.

   The settings come from the recipe of the job
   (GET /api/jobs/{id}/recipe) and the times from the job itself
   (GET /api/jobs/{id}). The sheet may cancel the job it shows, check
   its service again, or retry its stored request as a new job. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* How often the job is looked at again while the sheet is open. */
  const POLL_MS = 2000;

  /* How often the clock of the sheet moves. */
  const TICK_MS = 1000;

  /* The states a job may still move on from. */
  const ACTIVE_STATES = ['queued', 'submitted', 'running', 'fetching'];

  /* The states a job never leaves. */
  const DONE_STATES = ['completed', 'failed', 'cancelled'];

  /* The names the shapes and the tiers of a size are shown under. */
  const SHAPE_LABELS = {
    square: 'Square',
    portrait: 'Portrait',
    landscape: 'Landscape',
    wide: 'Wide'
  };
  const TIER_LABELS = {
    small: 'Small',
    standard: 'Standard',
    large: 'Large'
  };

  /* The one sheet of the app: there is only ever one. */
  const model = {
    open: false,
    dialog: null,
    jobId: null,
    job: null,
    recipe: null,
    paintedRecipe: null,
    mediaArtifactId: null,
    paintedWords: null,
    promptText: null,
    pollTimer: null,
    tickTimer: null,
    nodes: null,
    sheet: null,
    /* What the dock of the sheet holds now, so that it is only drawn
       again when it really has changed. */
    dockActions: []
    ,requestGeneration: 0
    /* Whether a job is being tried again right now: the button waits
       while the Mac makes the new one. */
    ,retrying: false
  };

  /* ---- the sheet -------------------------------------------------------- */

  /* The details of one job, drawn: the state of the job first, and the
     numbers of the run folded away under one line. */
  function buildBody() {
    const body = ui.el('div', 'job-detail');

    const status = ui.el('div', 'job-detail-status', 'Reading…');
    status.setAttribute('data-testid', 'job-detail-status');
    body.appendChild(status);

    const note = ui.el('div', 'field-hint');
    note.setAttribute('data-testid', 'job-detail-note');
    note.hidden = true;
    body.appendChild(note);

    const elapsed = ui.el('div', 'job-detail-line');
    elapsed.setAttribute('data-testid', 'job-detail-elapsed');
    body.appendChild(elapsed);

    const left = ui.el('div', 'job-detail-line job-detail-line--quiet');
    left.setAttribute('data-testid', 'job-detail-left');
    left.hidden = true;
    body.appendChild(left);

    const range = ui.el('div', 'job-detail-line job-detail-line--quiet');
    range.setAttribute('data-testid', 'job-detail-range');
    range.hidden = true;
    body.appendChild(range);

    const media = ui.el('div', 'job-detail-media');
    media.setAttribute('data-testid', 'job-detail-media');
    media.hidden = true;
    body.appendChild(media);

    /* The words of a job that made words: the transcript of a sound. */
    const words = ui.el('div', 'job-detail-words');
    words.setAttribute('data-testid', 'job-detail-words');
    words.hidden = true;
    body.appendChild(words);

    /* The settings of the job and the pictures that went in are folded
       away under one line: the state of the job comes first. */
    const details = ui.el('details', 'step step--quiet job-detail-details');
    details.setAttribute('data-testid', 'job-detail-details');
    details.appendChild(ui.el('summary', '', 'Details'));
    const detailsBody = ui.el('div', 'step-body');

    const settings = ui.el('div', 'job-detail-settings');
    settings.setAttribute('data-testid', 'job-detail-settings');
    detailsBody.appendChild(settings);

    const attached = ui.el('div', 'job-detail-attached');
    attached.setAttribute('data-testid', 'job-detail-attached');
    attached.hidden = true;
    detailsBody.appendChild(attached);

    details.appendChild(detailsBody);
    body.appendChild(details);

    const promptBox = ui.el('details', 'step step--quiet job-detail-prompt');
    promptBox.setAttribute('data-testid', 'job-detail-prompt');
    promptBox.hidden = true;
    body.appendChild(promptBox);

    /* The actions of the job, when the details are not in a sheet of
       their own: they stand at the end of the place. */
    const dock = ui.el('div', 'job-detail-dock');
    body.appendChild(dock);

    return {
      root: body,
      status: status,
      note: note,
      elapsed: elapsed,
      left: left,
      range: range,
      media: media,
      words: words,
      settings: settings,
      attached: attached,
      prompt: promptBox,
      dock: dock
    };
  }

  /* Open the details of one job. There is only one sheet: opening
     another one closes the first. */
  function open(jobId) {
    if (!jobId) return;
    close();
    /* The timers of the sheet that is going away stop at once, whatever
       the browser does with the close event of its dialog. */
    stopTimers();
    model.jobId = String(jobId);
    model.requestGeneration += 1;
    model.job = null;
    model.recipe = null;
    model.paintedRecipe = null;
    model.paintedInputs = null;
    model.mediaArtifactId = null;
    model.promptText = null;
    model.dockActions = [];

    const nodes = buildBody();

    let sheet = null;
    sheet = ui.openSheet({
      title: 'Job details',
      body: nodes.root,
      closeTestid: 'job-detail-close',
      onClose: () => stop(sheet ? sheet.dialog : null)
    });
    sheet.dialog.setAttribute('data-testid', 'job-detail');
    model.dialog = sheet.dialog;
    model.sheet = sheet;
    model.nodes = nodes;
    model.open = true;

    readRecipe();
    readJob().then(schedulePoll, schedulePoll);
    /* The clock of the sheet moves on its own: the time that has been
       going by does not wait for the Mac to answer. */
    model.tickTimer = global.setInterval(tick, TICK_MS);
  }

  /* The details of one job, drawn into a place of the page: the queue
     of the header uses it, so that the queue does not open a sheet on
     top of itself. */
  function mount(jobId, container) {
    if (!jobId || !container) return null;
    stopTimers();
    model.jobId = String(jobId);
    model.requestGeneration += 1;
    model.job = null;
    model.recipe = null;
    model.paintedRecipe = null;
    model.paintedInputs = null;
    model.mediaArtifactId = null;
    model.promptText = null;
    model.dockActions = [];

    const nodes = buildBody();
    nodes.host = container;
    ui.clear(container);
    container.appendChild(nodes.root);
    model.dialog = null;
    model.sheet = null;
    model.nodes = nodes;
    model.open = true;

    readRecipe();
    readJob().then(schedulePoll, schedulePoll);
    model.tickTimer = global.setInterval(tick, TICK_MS);
    return {stop: () => stop(null)};
  }

  /* The actions of the sheet: a red Cancel while the job is still
     running, and a View when it is done. There is no Close in the
     dock: the Close is in the header. */
  function jobDock(job) {
    const actions = [];
    if (isActive(job)) {
      actions.push({
        label: 'Cancel',
        icon: 'close',
        modifier: 'danger',
        testid: 'job-detail-cancel',
        onClick: () => cancelJob()
      });
    }
    /* A job that did not finish may be tried again: the Mac keeps the
       request it was given and makes a new job out of it. */
    if (canRetry(job)) {
      actions.push({
        label: 'Try again',
        icon: 'play',
        modifier: 'secondary',
        testid: 'job-detail-retry',
        disabled: model.retrying,
        onClick: () => retryJob()
      });
    }
    if (job && job.state === 'failed' && job.error &&
        (job.error.code === 'comfyui_unreachable' ||
         job.error.code === 'connector_timeout')) {
      actions.push({
        label: 'Check again',
        icon: 'refresh',
        modifier: 'secondary',
        testid: 'job-detail-check-again',
        onClick: () => checkAgain()
      });
    }
    if (hasPicture(job)) {
      actions.push({
        label: 'View',
        icon: 'image',
        modifier: 'primary',
        testid: 'job-detail-open-picture',
        onClick: () => openThePicture()
      });
    }
    /* Fix a spot: only a picture that is finished may be fixed, and
       only a picture and not a clip or a sound. */
    if (imageArtifactOf(job)) {
      actions.push({
        label: 'Fix a spot',
        icon: 'edit',
        modifier: 'secondary',
        testid: 'job-detail-fix-spot',
        onClick: () => fixThePicture()
      });
    }
    return actions;
  }

  /* Close the sheet. The timers stop with it. */
  function close() {
    if (model.dialog) {
      const dialog = model.dialog;
      ui.closeDialog(dialog);
      /* The timers stop at once, whatever the browser does with the
         close event of the dialog. */
      stop(dialog);
      return;
    }
    stop(null);
  }

  /* Stop everything: the poll of the job and the clock of the sheet.

     A sheet that is not the one on now is left alone: its close event
     may come late, and it must not stop the sheet that took its
     place. */
  function stop(dialog) {
    if (dialog && model.dialog && dialog !== model.dialog) return;
    model.open = false;
    stopTimers();
    model.dialog = null;
    model.sheet = null;
    model.nodes = null;
  }

  /* The two timers of the sheet: the poll of the job and its clock. */
  function stopTimers() {
    if (model.pollTimer) {
      global.clearTimeout(model.pollTimer);
      model.pollTimer = null;
    }
    if (model.tickTimer) {
      global.clearInterval(model.tickTimer);
      model.tickTimer = null;
    }
  }

  /* ---- the job and the recipe ------------------------------------------ */

  /* The job as it is now. */
  async function readJob() {
    if (!model.open || !model.jobId) return null;
    const jobId = model.jobId;
    const generation = model.requestGeneration;
    try {
      const job = await StudioMac.api.get(
        '/api/jobs/' + encodeURIComponent(jobId)
      );
      if (!model.open || model.jobId !== jobId || model.requestGeneration !== generation) return null;
      model.job = job || null;
      paint();
      return model.job;
    } catch (err) {
      /* The Mac did not answer. The job is asked again later. */
      return null;
    }
  }

  /* The recipe of the job: what it was run with. It is read once. */
  async function readRecipe() {
    if (!model.open || !model.jobId) return;
    const jobId = model.jobId;
    const generation = model.requestGeneration;
    try {
      const recipe = await StudioMac.api.get(
        '/api/jobs/' + encodeURIComponent(jobId) + '/recipe'
      );
      if (!model.open || model.jobId !== jobId || model.requestGeneration !== generation) return;
      model.recipe = recipe || null;
      paint();
    } catch (err) {
      if (!model.open || model.jobId !== jobId || model.requestGeneration !== generation) return;
      ui.clear(model.nodes.settings);
      model.nodes.settings.appendChild(
        ui.el('div', 'field-hint', 'The settings of this job could not be read.')
      );
    }
  }

  /* Look the job again in a moment. The poll stops when the job is
     done, and the timer is cleared when the sheet is closed. */
  function schedulePoll() {
    if (model.pollTimer) {
      global.clearTimeout(model.pollTimer);
      model.pollTimer = null;
    }
    if (!model.open) return;
    const job = model.job;
    if (job && isDone(job)) return;
    model.pollTimer = global.setTimeout(poll, POLL_MS);
  }

  async function poll() {
    model.pollTimer = null;
    if (!model.open) return;
    await readJob();
    schedulePoll();
  }

  /* The clock of the sheet: the time that has been going by moves even
     when the Mac does not answer. */
  function tick() {
    if (!model.open || !model.nodes) return;
    paintTimes();
  }

  /* ---- the words -------------------------------------------------------- */

  function isActive(job) {
    return Boolean(job) && ACTIVE_STATES.indexOf(job.state) >= 0;
  }

  function isDone(job) {
    return Boolean(job) && DONE_STATES.indexOf(job.state) >= 0;
  }

  /* A job that did not finish may be tried again. */
  function canRetry(job) {
    if (!job) return false;
    return job.state === 'failed' || job.state === 'cancelled';
  }

  function numberOf(value) {
    if (value === null || value === undefined) return null;
    const number = Number(value);
    if (!isFinite(number)) return null;
    return number;
  }

  /* How long the job has been going by, in seconds. A job that waits
     counts from the moment it was asked for; a job that runs counts
     from the moment the Mac took it up. A job that is done counts what
     it really took. */
  function elapsedOf(job) {
    if (!job) return 0;
    const since = job.started_at || job.created_at;
    /* A job that is over stops where it stopped: failed and cancelled
       too, not only done. */
    if (DONE_STATES.indexOf(job.state) >= 0) {
      const until = job.completed_at || job.updated_at;
      return since && until ? secondsBetween(since, until) : 0;
    }
    if (!since) return 0;
    const started = Date.parse(since);
    if (isNaN(started)) return 0;
    return Math.max(0, Math.floor((Date.now() - started) / 1000));
  }

  function secondsBetween(from, to) {
    const first = Date.parse(from);
    const last = Date.parse(to);
    if (isNaN(first) || isNaN(last)) return 0;
    return Math.max(0, Math.floor((last - first) / 1000));
  }

  /* The state of the job, in words. */
  function statusText(job) {
    if (!job) return 'Reading…';
    if (job.state === 'queued') {
      const place = StudioMac.fmt.ordinal(job.queue_position);
      return place ? 'Waiting (' + place + ' in line)' : 'Waiting';
    }
    if (job.state === 'submitted' || job.state === 'running') return 'Running';
    if (job.state === 'fetching') return 'Fetching';
    if (job.state === 'completed') return 'Done';
    if (job.state === 'cancelled') return 'Cancelled';
    if (job.state === 'failed') return 'Failed';
    return String(job.state || '');
  }

  /* The time that has been going by, in words. */
  function elapsedText(job) {
    if (!job) return '';
    const seconds = elapsedOf(job);
    if (job.state === 'queued') return 'Waiting for ' + StudioMac.fmt.clock(seconds);
    if (job.state === 'completed') return 'Took ' + StudioMac.fmt.clock(seconds);
    if (job.state === 'failed' || job.state === 'cancelled') {
      return 'Ran for ' + StudioMac.fmt.clock(seconds);
    }
    if (job.state === 'fetching') return 'Fetching for ' + StudioMac.fmt.clock(seconds);
    return 'Running for ' + StudioMac.fmt.clock(seconds);
  }

  /* What is left of the wait: the time the render still needs, or the
     time the job still waits for its turn. Nothing is said when the
     Mac has no estimate - a service that runs elsewhere keeps its own
     words. */
  function leftText(job) {
    if (!job || !isActive(job)) return '';
    if (job.state === 'queued') {
      const eta = numberOf(job.eta_s);
      if (eta === null) return '';
      if (eta < 60) return 'Starts soon';
      return 'Starts in about ' + StudioMac.fmt.minutes(eta);
    }
    /* A job that says how far it has come is believed over an estimate. */
    if (job.progress_text) return String(job.progress_text);
    const estimate = numberOf(job.estimate_s);
    if (estimate === null) return '';
    const left = Math.max(0, estimate - elapsedOf(job));
    return 'About ' + StudioMac.fmt.clock(left) + ' left';
  }

  /* The time this kind of picture usually takes. A job that runs past
     the time says so instead of promising a time that has passed. */
  function rangeText(job) {
    if (!job || !isActive(job)) return '';
    const low = numberOf(job.low_s);
    const high = numberOf(job.high_s);
    if (low === null || high === null) return '';
    if (high > 0 && elapsedOf(job) > high) return 'Taking longer than usual';
    return 'Usually ' + StudioMac.fmt.clock(low) + '–' + StudioMac.fmt.clock(high);
  }

  /* ---- the settings ---------------------------------------------------- */

  /* The settings of the job, in two columns. */
  function settingsRows(recipe, job) {
    const rows = [];
    if (isClip(recipe, job)) {
      rows.push(
        ['Tool', toolText(recipe, job)],
        ['Engine', engineText(recipe)],
        ['Size', clipSizeText(recipe)],
        ['Video', videoDetailsText(recipe)],
        ['References', referencesText(recipe.references)]
      );
    } else {
      rows.push(
        ['Tool', toolText(recipe, job)],
        ['Engine', engineText(recipe)],
        ['Size', sizeText(recipe)],
        ['Seed', numberText(recipe && recipe.seed)],
        ['References', referencesText(recipe && recipe.references)],
        ['LoRAs', loraText(recipe)],
        ['Speed LoRA', speedText(recipe)]
      );
    }
    const made = madeFromRow(job);
    if (made) rows.push(made);
    return rows;
  }

  /* The job this one was made from, when it says so itself. The row is
     a way into that job: the same sheet the gallery opens. */
  function madeFromRow(job) {
    const parentId = job && job.parent_job_id ? String(job.parent_job_id) : '';
    if (!parentId) return null;
    const value = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
      'Open the job it came from', () => open(parentId),
      {testid: 'job-detail-made-from'});
    return ['Made from', value];
  }

  function orNotKnown(text) {
    const value = String(text || '').trim();
    return value || 'Not known';
  }

  function toolText(recipe, job) {
    if (recipe && recipe.tool_label) return String(recipe.tool_label);
    if (recipe && recipe.tool_id) return String(recipe.tool_id);
    if (job && job.tool_id) return String(job.tool_id);
    return 'Not known';
  }

  /* The engine in full: the model family, the engine of it, and the
     machine or service it runs on. */
  function engineText(recipe) {
    if (!recipe) return 'Not known';
    const family = String(recipe.engine_family || '').trim();
    const engine = String(recipe.engine_label || recipe.engine_id || '').trim();
    const parts = [];
    if (family) parts.push(family);
    if (engine && engine.toLowerCase() !== family.toLowerCase()) parts.push(engine);
    const where = String(recipe.connector_label || '').trim();
    if (!parts.length) return where || 'Not known';
    return parts.join(' · ') + (where ? ' on ' + where : '');
  }

  /* A clip: the job makes a video, finished or not. */
  function isClip(recipe, job) {
    if (job && job.media_type === 'video') return true;
    if (!recipe) return false;
    return recipe.capability === 'video_generation' ||
      recipe.video_duration_s !== null && recipe.video_duration_s !== undefined ||
      Boolean(recipe.video_resolution);
  }

  /* The frame of a clip: the resolution it was asked for, and its shape.
     The width and height of a clip's request may be the size of a
     picture that went in, so the resolution comes first. */
  function clipSizeText(recipe) {
    const text = String((recipe && recipe.video_resolution) || '').trim();
    const match = /^(\d+)\s*[x×]\s*(\d+)$/.exec(text);
    if (match) {
      const width = Number(match[1]);
      const height = Number(match[2]);
      const shape = width === height ? 'Square' : (width > height ? 'Landscape' : 'Portrait');
      return width + ' × ' + height + ' · ' + shape;
    }
    if (text) return text;
    return sizeText(recipe);
  }

  /* The size of the picture, and the shape and the tier it belongs to. */
  function sizeText(recipe) {
    if (!recipe) return 'Not known';
    const width = numberOf(recipe.width);
    const height = numberOf(recipe.height);
    if (width === null || height === null) return 'Not known';
    let text = width + ' × ' + height;
    const shape = SHAPE_LABELS[String(recipe.shape || '')];
    const tier = TIER_LABELS[String(recipe.tier || '')];
    if (shape && tier) text += ' · ' + shape + ' ' + tier;
    else if (shape) text += ' · ' + shape;
    else if (tier) text += ' · ' + tier;
    return text;
  }

  function numberText(value) {
    const number = numberOf(value);
    if (number === null) return 'Not known';
    return String(number);
  }

  /* The pictures that went in: how many, and their names. */
  function referencesText(references) {
    const list = Array.isArray(references) ? references : [];
    if (!list.length) return 'None';
    const names = list.map((reference) => {
      if (!reference) return '';
      if (reference.name) return String(reference.name);
      return reference.kind === 'asset' ? 'Library picture' : 'Picture';
    }).filter((name) => name);
    const count = list.length + (list.length === 1 ? ' picture' : ' pictures');
    return names.length ? count + ' · ' + names.join(', ') : count;
  }

  /* The LoRAs of the operator, and how hard each of them pushed. */
  function loraText(recipe) {
    const list = loraList(recipe);
    if (!list.length) return 'None';
    return list.map((lora) => {
      const strength = numberOf(lora.strength);
      const push = strength === null ? '' : ' at ' + (Math.round(strength * 100) / 100);
      return String(lora.lora_name || 'LoRA') + push;
    }).join(', ');
  }

  /* The LoRAs of a recipe. The list of the recipe is the only shape: the
     Mac reads the old pair of fields of an old job and puts them in the
     list before it answers. */
  function loraList(recipe) {
    if (!recipe) return [];
    const list = Array.isArray(recipe.loras) ? recipe.loras : [];
    return list.filter((item) => item && item.lora_id);
  }

  function speedText(recipe) {
    if (!recipe) return 'Not stated';
    if (recipe.speed_lora === true) return 'On';
    if (recipe.speed_lora === false) return 'Off';
    return 'Not stated';
  }

  /* The clip settings in the short words used throughout the studio. */
  function videoDetailsText(recipe) {
    const parts = [];
    const seconds = numberOf(recipe && recipe.video_duration_s);
    if (seconds !== null) parts.push('Length ' + seconds + ' s');
    const modelName = videoModelText(recipe);
    if (modelName) parts.push(modelName);
    const cost = videoCostText(recipe);
    if (cost) parts.push(cost);
    return parts.length ? parts.join(' · ') : 'Not known';
  }

  /* What the clip cost, and whether that is what the provider said or
     what the studio held back. The money is counted in ticks: a
     ten-billionth of a dollar. */
  function videoCostText(recipe) {
    if (!recipe) return '';
    let amount = numberOf(recipe.video_cost_usd);
    if (amount === null) {
      const ticks = numberOf(recipe.video_cost_ticks);
      if (ticks === null) return '';
      amount = ticks / 10000000000;
    }
    const text = '$' + amount.toFixed(2);
    if (String(recipe.video_cost_source || '') === 'estimate') {
      return text + ' (estimate)';
    }
    return text;
  }

  function videoModelText(recipe) {
    const quality = String((recipe && recipe.engine_id) || '').toLowerCase();
    const providerModel = String((recipe && recipe.video_model) || '').toLowerCase();
    if (quality === 'lite' || providerModel.indexOf('-lite') >= 0) return 'Lite';
    if (quality === 'standard' || providerModel === 'grok-imagine-video-1.5' ||
        providerModel === 'grok-imagine-video') return 'Standard';
    return recipe && recipe.video_model ? String(recipe.video_model) : '';
  }

  /* ---- the painting ---------------------------------------------------- */

  function inputsKey(job) {
    return job ? JSON.stringify([job.inputs_summary || [], job.inputs || []]) : '';
  }

  function paint() {
    if (!model.open || !model.nodes) return;
    const job = model.job;
    model.nodes.status.textContent = statusText(job);
    const message = job && job.error && job.error.message ? job.error.message : '';
    model.nodes.note.textContent = message;
    model.nodes.note.hidden = !message;
    paintTimes();
    paintMedia(job);
    paintWords(job);
    /* The settings and the prompt are drawn once: a repaint must not
       fold the prompt away again, nor lose the place of the operator. */
    if (model.paintedRecipe !== model.recipe) {
      model.paintedRecipe = model.recipe;
      paintSettings();
      paintAttached();
      model.paintedInputs = inputsKey(job);
    } else if (model.paintedInputs !== inputsKey(job)) {
      /* A job without a recipe (one that failed early) still shows what
         was attached, once the job itself has arrived. */
      model.paintedInputs = inputsKey(job);
      paintAttached();
    }
    paintPrompt();
    paintDock(job);
  }

  /* A completed clip plays inside Job details, including on iPhone. A
     sound plays there too: the voice of a job, and what was taken away
     from it. */
  function paintMedia(job) {
    const box = model.nodes.media;
    const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
    const artifact = artifacts.filter((item) => item && item.media_type === 'video')[0];
    const sounds = artifacts.filter((item) => item && item.media_type === 'audio');
    /* The box is drawn again when the files of the job change, and not
       when it is looked at again. */
    const key = artifacts
      .map((item) => item && String(item.artifact_id || item.url || ''))
      .join('|');
    if (model.mediaArtifactId === key) return;
    model.mediaArtifactId = key;
    ui.clear(box);
    box.hidden = !artifact && !sounds.length;
    if (artifact) {
      const player = ui.el('video', 'preview-video');
      player.controls = true;
      player.preload = 'metadata';
      player.setAttribute('playsinline', 'playsinline');
      player.setAttribute('data-testid', 'job-detail-video-player');
      player.src = artifact.url || '';
      if (artifact.thumbnail_url) player.poster = artifact.thumbnail_url;
      player.addEventListener('play', () => {
        document.querySelectorAll('video').forEach((other) => {
          if (other !== player) other.pause();
        });
      });
      box.appendChild(player);
    }
    sounds.forEach((sound) => {
      const line = ui.el('div', 'voice-result');
      const player = ui.el('audio', 'preview-audio');
      player.controls = true;
      player.preload = 'metadata';
      player.setAttribute('data-testid', 'job-detail-audio-player');
      player.src = sound.url || '';
      line.appendChild(player);
      const download = ui.el('a', 'ds-btn ds-btn--secondary ds-btn--sm', 'Download');
      download.href = sound.url || '';
      download.setAttribute('download', 'sound.wav');
      download.setAttribute('data-testid', 'job-detail-audio-download');
      line.appendChild(download);
      box.appendChild(line);
    });
  }

  /* The words of a job that made words: the transcript of a sound. They
     may be copied, and they may be kept as a file of the job. */
  function paintWords(job) {
    const box = model.nodes.words;
    if (!box) return;
    const text = job && typeof job.text === 'string' ? job.text : '';
    if (!text) {
      if (model.paintedWords !== null) {
        model.paintedWords = null;
        ui.clear(box);
        box.hidden = true;
      }
      return;
    }
    if (model.paintedWords === text) return;
    model.paintedWords = text;
    ui.clear(box);
    box.hidden = false;
    box.appendChild(ui.el('h3', 'section-title', 'The words'));
    const area = ui.el('textarea', 'textarea');
    area.rows = 8;
    area.readOnly = true;
    area.value = text;
    area.setAttribute('aria-label', 'The words of the job');
    area.setAttribute('data-testid', 'job-detail-words-text');
    box.appendChild(area);
    const row = ui.el('div', 'row');
    const copy = ui.button('ds-btn ds-btn--secondary', 'Copy words',
      () => copyWords(area), {icon: 'copy'});
    copy.setAttribute('data-testid', 'job-detail-words-copy');
    row.appendChild(copy);
    const artifact = wordsArtifactOf(job);
    if (artifact) {
      const download = ui.el('a', 'ds-btn ds-btn--secondary', 'Download .txt');
      download.href = artifact.url || '';
      download.setAttribute('download', 'words.txt');
      download.setAttribute('data-testid', 'job-detail-words-download');
      row.appendChild(download);
    }
    box.appendChild(row);
  }

  /* The file of the words, when the job made one. */
  function wordsArtifactOf(job) {
    const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
    const found = artifacts.filter((item) => item &&
      (item.media_type === 'text' || item.mime_type === 'text/plain'))[0];
    return found || null;
  }

  async function copyWords(area) {
    const copied = await ui.copyText(area.value, area);
    const note = model.nodes.note;
    if (!note) return;
    note.textContent = copied
      ? 'The words are copied.'
      : 'Copy was blocked. Select and copy the words below.';
    note.hidden = false;
  }

  /* The dock of the sheet: it changes when the job does. It is only
     drawn again when it really has changed. */
  function paintDock(job) {
    if (!model.open || !model.nodes) return;
    const wanted = jobDock(job);
    /* The dock is drawn again when what it may do has changed: the same
       actions, one of them waiting for the Mac, is a change too. */
    const same = wanted.length === model.dockActions.length &&
      wanted.every((action, index) =>
        action.testid === model.dockActions[index].testid &&
        Boolean(action.disabled) === Boolean(model.dockActions[index].disabled));
    if (same) return;
    model.dockActions = wanted;
    if (model.sheet) {
      model.sheet.setDock(wanted);
      return;
    }
    /* The details are not in a sheet of their own: the dock goes at the
       end of the place they are drawn in. */
    const holder = model.nodes.dock;
    if (!holder) return;
    ui.clear(holder);
    if (!wanted.length) return;
    holder.appendChild(ui.dockFooter(wanted));
  }

  function paintTimes() {
    if (!model.open || !model.nodes) return;
    const job = model.job;
    model.nodes.elapsed.textContent = elapsedText(job);
    const left = leftText(job);
    model.nodes.left.textContent = left;
    model.nodes.left.hidden = !left;
    const range = rangeText(job);
    model.nodes.range.textContent = range;
    model.nodes.range.hidden = !range;
  }

  function paintSettings() {
    const box = model.nodes.settings;
    ui.clear(box);
    const recipe = model.recipe;
    if (!recipe) {
      box.appendChild(ui.el('div', 'field-hint', 'Reading the settings…'));
      return;
    }
    settingsRows(recipe, model.job).forEach((row) => {
      const line = ui.el('div', 'job-detail-row');
      line.appendChild(ui.el('span', 'job-detail-key', row[0]));
      /* A value may be a button: a row that opens another job. */
      if (row[1] && typeof row[1] === 'object' && row[1].nodeType === 1) {
        line.appendChild(row[1]);
      } else {
        line.appendChild(ui.el('span', 'job-detail-value', row[1]));
      }
      box.appendChild(line);
    });
  }

  /* The pictures and words attached to the request. Thumbnails use the
     small server routes; the full picture is loaded only after a tap. */
  function paintAttached() {
    const box = model.nodes.attached;
    const recipe = model.recipe;
    const references = recipe && Array.isArray(recipe.references) ? recipe.references : [];
    const inputs = model.job && Array.isArray(model.job.inputs_summary) ? model.job.inputs_summary : [];
    const hasWords = Boolean(recipe && recipe.word_pose);
    const loras = loraList(recipe);
    const hasLora = loras.length > 0;
    const characters = characterLabels(recipe);
    ui.clear(box);
    box.hidden = !references.length && !inputs.length && !hasWords && !hasLora;
    if (box.hidden) return;
    box.appendChild(ui.el('h3', 'section-title job-detail-attached-title', 'Attached'));
    if (references.length) {
      const pictures = ui.el('div', 'job-detail-thumbnails');
      references.forEach((reference, index) => {
        const item = ui.el('button', 'job-detail-attachment');
        item.type = 'button';
        const image = ui.el('img', 'job-detail-thumbnail');
        image.alt = '';
        image.loading = 'lazy';
        if (reference.thumbnail_url) image.src = reference.thumbnail_url;
        item.appendChild(image);
        /* The characters of the picture are told apart: the first one and
           the second one are two people. */
        const name = characters[String(reference.id)] ||
          (reference.source ? titleCase(reference.source) : '');
        const origin = name ? name + ' · ' : '';
        item.appendChild(ui.el('span', 'field-hint',
          '#' + (index + 1) + ' ' + origin + (reference.name || 'Uploaded picture')));
        item.addEventListener('click', () => openAttachment(reference));
        pictures.appendChild(item);
      });
      box.appendChild(pictures);
    }
    /* The typed inputs, each with its small picture: the thumbnails come
       in the same order as the names. */
    const thumbs = model.job && Array.isArray(model.job.inputs) ? model.job.inputs : [];
    const inputRow = ui.el('div', 'job-detail-thumbnails');
    inputs.forEach((input, index) => {
      if (!input) return;
      const kind = input.kind === 'video' ? 'Clip' :
        (input.kind === 'sound' ? 'Sound' : 'Picture');
      const words = kind + ' · ' + String(input.label || 'From the gallery');
      const thumb = thumbs[index] && thumbs[index].thumbnail_url;
      if (!thumb) {
        box.appendChild(ui.el('div', 'job-detail-attachment-text', words));
        return;
      }
      const item = ui.el('div', 'job-detail-attachment');
      const image = ui.el('img', 'job-detail-thumbnail');
      image.alt = '';
      image.loading = 'lazy';
      image.src = thumb;
      item.appendChild(image);
      item.appendChild(ui.el('span', 'field-hint', words));
      inputRow.appendChild(item);
    });
    if (inputRow.childNodes.length) box.appendChild(inputRow);
    if (hasLora) box.appendChild(ui.el('div', 'job-detail-attachment-text',
      (loras.length > 1 ? 'LoRAs · ' : 'LoRA · ') + loraText(recipe)));
    if (hasWords) box.appendChild(ui.el('div', 'job-detail-attachment-text',
      'Pose or expression · ' + String(recipe.word_pose)));
  }

  /* The characters of the picture, by the picture they are: the recipe
     says which reference is Character 1 and which is Character 2. */
  function characterLabels(recipe) {
    const labels = {};
    const list = recipe && Array.isArray(recipe.characters) ? recipe.characters : [];
    list.forEach((entry) => {
      if (!entry || !entry.asset_id) return;
      labels[String(entry.asset_id)] = 'Character ' + String(entry.number || 1);
    });
    return labels;
  }

  function titleCase(text) {
    const value = String(text || '');
    return value ? value.charAt(0).toUpperCase() + value.slice(1) : '';
  }

  /* Use the app's picture-viewer presentation for an attachment. */
  function openAttachment(reference) {
    if (!reference || !reference.content_url) return;
    const dialog = ui.el('dialog', 'viewer');
    dialog.setAttribute('data-testid', 'job-detail-attachment-viewer');
    dialog.appendChild(ui.iconButton('close', 'Close', () => ui.closeDialog(dialog), {
      className: 'viewer-close'
    }));
    const stage = ui.el('div', 'viewer-stage');
    const image = ui.el('img', 'viewer-media');
    image.src = reference.content_url;
    image.alt = reference.name || 'Attached picture';
    stage.appendChild(image);
    dialog.appendChild(stage);
    ui.openDialog(dialog);
  }

  /* The prompt of the operator, folded away. The words stay on this
     Mac: nothing here sends them anywhere. */
  function paintPrompt() {
    const box = model.nodes.prompt;
    const recipe = model.recipe;
    const prompt = recipe && recipe.prompt ? String(recipe.prompt) : '';
    if (prompt === model.promptText) return;
    model.promptText = prompt;
    ui.clear(box);
    if (!prompt) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.appendChild(ui.el('summary', '', 'Prompt'));
    const body = ui.el('div', 'step-body');
    body.appendChild(ui.el('p', 'job-detail-prompt-text', prompt));
    body.appendChild(ui.el('div', 'field-hint',
      'Your own words. They stay on this Mac.'));
    box.appendChild(body);
  }

  function hasPicture(job) {
    if (!job || job.state !== 'completed') return false;
    return Array.isArray(job.artifacts) && job.artifacts.length > 0;
  }

  /* The picture of a job that is done: the one thing that may be
     fixed. A clip and a sound are not pictures, and a job that is still
     on its way has no picture yet. */
  function imageArtifactOf(job) {
    if (!job || job.state !== 'completed') return null;
    const artifacts = Array.isArray(job.artifacts) ? job.artifacts : [];
    const found = artifacts.filter((item) => item && item.media_type === 'image')[0];
    return found || null;
  }

  /* ---- the actions ----------------------------------------------------- */

  /* Stop the job. The same way the queue stops it: the Mac is told, and
     the sheet says that it is done. */
  async function cancelJob() {
    const jobId = model.job && model.job.job_id;
    if (!jobId) return;
    try {
      await StudioMac.api.post(
        '/api/jobs/' + encodeURIComponent(jobId) + '/cancel', {}
      );
      ui.toast('The job was cancelled.');
      await readJob();
      schedulePoll();
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
    }
  }

  async function checkAgain() {
    const jobId = model.jobId;
    if (!jobId) return;
    try {
      await StudioMac.api.post(
        '/api/jobs/' + encodeURIComponent(jobId) + '/check-again', {}
      );
      await readJob();
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
    }
  }

  /* Try the job again.

     The Mac keeps the request the job was made with, so the old job is
     left alone and a new one is made out of what was stored. The
     details then follow the new job, in this same place. */
  async function retryJob() {
    /* The job and the view are remembered before the Mac is asked: the
       operator may open another job while this one waits. */
    const jobId = model.jobId;
    const generation = model.requestGeneration;
    const job = model.job;
    if (!jobId || !job || model.retrying) return null;
    model.retrying = true;
    /* The button waits while the Mac makes the new job. */
    paint();
    let created = null;
    try {
      created = await StudioMac.ui.retryJob(job);
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
    }
    model.retrying = false;
    if (!model.open) return created;
    /* Another job was opened while this one waited: the new job is not
       shown here. */
    if (model.jobId !== jobId || model.requestGeneration !== generation) {
      paintDock(model.job);
      return null;
    }
    /* Nothing was made: the operator said no, or the Mac refused. */
    if (!created) {
      paint();
      return null;
    }
    /* The details now follow the new job. */
    model.jobId = String(created.job_id);
    model.requestGeneration += 1;
    model.job = created;
    clearRenderedJob();
    paint();
    readRecipe();
    schedulePoll();
    return created;
  }

  /* What was drawn for the job that is gone: its settings, its media and
     its words are of another job now. */
  function clearRenderedJob() {
    model.recipe = null;
    model.paintedRecipe = undefined;
    model.paintedInputs = null;
    model.mediaArtifactId = null;
    model.promptText = null;
    model.paintedWords = undefined;
  }

  /* The picture of a job that is done: the gallery shows it. */
  function openThePicture() {
    const jobId = model.jobId;
    if (!jobId) return;
    close();
    state.setHandoff({intent: 'open-job', jobId: jobId});
    StudioMac.router.go('#gallery');
  }

  /* Fix a spot: the picture goes to Photo edits, which knows which
     picture of the job it is. The job on the screen now is the one that
     is fixed, even when the dock was drawn a moment ago. */
  function fixThePicture() {
    const job = model.job;
    if (!job) return;
    const artifact = imageArtifactOf(job);
    if (!artifact) return;
    close();
    state.setHandoff({
      intent: 'fix-spot',
      jobId: job.job_id,
      artifactId: artifact.artifact_id
    });
    StudioMac.router.go('#photo-edits');
  }

  StudioMac.jobDetail = {
    open: open,
    mount: mount,
    close: close,
    isOpen: function () { return model.open; },
    elapsedOf: elapsedOf
  };
})(window);
