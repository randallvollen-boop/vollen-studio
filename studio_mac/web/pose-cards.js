/* Studio Mac — a reference card cut into poses.
   The card is cut into panels on this Mac, and every panel becomes a
   pose picture of its own, kept in the Pose library.

   The sheet asks three things: which card, how it is cut, and whether
   the card is already made of mannequins. The rest is the Mac's work:
   the cut, the pose picture of every panel, and the name each one gets. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;

  /* How often the sheet asks how far the cut has come. */
  const POLL_MS = 4000;

  /* The cuts a card may be cut into. */
  const LAYOUTS = [
    {value: '2x1', label: '2×1 (2 panels)'},
    {value: '2x2', label: '2×2 (4 panels)'},
    {value: '3x2', label: '3×2 (6 panels)'},
    {value: '3x3', label: '3×3 (9 panels)'},
    {value: '1x4', label: '1×4 (4 panels)'},
    {value: '4x1', label: '4×1 (4 panels)'}
  ];

  /* The grid of each cut: the panels across and the panels down. */
  const GRIDS = {
    '2x1': [2, 1],
    '2x2': [2, 2],
    '3x2': [3, 2],
    '3x3': [3, 3],
    '1x4': [1, 4],
    '4x1': [4, 1]
  };

  /* The work of the cut is remembered while it goes on. */
  const WORK_KEY = 'studio-mac-libraries-pose-card-work';

  /* The run this screen knows about, and the timer that watches it. */
  let run = null;
  let timer = null;
  let sheet = null;
  let pictureOptions = null;
  let stopped = false;

  /* Whether the folded-away part of the sheet is open. */
  let moreOpen = false;

  /* The screen that opened the cut may say how far it has come. */
  let listener = null;

  function gridOf(layout) {
    return GRIDS[layout] || GRIDS['2x2'];
  }

  function layoutLabel(layout) {
    const found = LAYOUTS.filter((entry) => entry.value === layout)[0];
    return found ? found.label : layout;
  }

  /* How far the cut has come, in words. */
  function progressText(progress) {
    if (!progress) return '';
    if (progress.state === 'completed') {
      return progress.total + ' poses are in the Pose library.';
    }
    if (progress.state === 'failed') {
      return (progress.error && progress.error.message)
        ? progress.error.message
        : 'The poses could not be made.';
    }
    if (progress.state === 'cancelled') return 'The cut was stopped.';
    return 'Pose ' + Math.min(progress.done + 1, progress.total) + ' of ' +
      progress.total + '…';
  }

  /* The work is remembered, so that the screen finds it again. */
  function remember(value) {
    try {
      global.sessionStorage.setItem(WORK_KEY, JSON.stringify(value));
    } catch (err) {
      /* this page only */
    }
  }

  function recall() {
    try {
      const text = global.sessionStorage.getItem(WORK_KEY);
      return text ? JSON.parse(text) : null;
    } catch (err) {
      return null;
    }
  }

  function forget() {
    try {
      global.sessionStorage.removeItem(WORK_KEY);
    } catch (err) {
      /* this page only */
    }
  }

  function tell(progress) {
    if (typeof listener === 'function') {
      try {
        listener(progress);
      } catch (err) {
        /* the screen that listens may be gone */
      }
    }
  }

  /* ---- the sheet ------------------------------------------------------- */

  function open() {
    if (sheet) {
      paint();
      return;
    }
    const body = ui.el('div', 'stack');
    body.style.display = 'flex';
    body.style.flexDirection = 'column';
    body.style.gap = 'var(--studio-space-3)';
    pictureOptions = ui.optionsPanel({
      testid: 'pose-cards-options',
      closeTestid: 'pose-cards-options-close',
      paint: function () { paint(); }
    });
    sheet = ui.openSheet({
      title: 'Cut a card into poses',
      body: body,
      size: 'full',
      headTools: [pictureOptions.gear],
      onClose: function () {
        pictureOptions.close();
        pictureOptions = null;
        sheet = null;
      }
    });
    /* A cut that is still going is found again: the sheet shows where it
       stands. */
    resume();
    paint();
  }

  function paint() {
    if (!sheet) return;
    const body = sheet.body;
    ui.clear(body);
    const optionsHost = pictureOptions && pictureOptions.host();
    if (optionsHost) ui.clear(optionsHost);

    body.appendChild(ui.el('p', 'settings-note',
      'The card is cut into panels on ' + StudioMac.wording.this() +
      ', and every panel becomes a ' +
      'pose picture of its own in the Pose library. The poses are named ' +
      'after the card: one number apart.'));

    if (run && run.state !== 'completed' && run.state !== 'failed' &&
        run.state !== 'cancelled') {
      paintRunning(body);
      return;
    }

    /* The card the poses are made from. */
    const source = ui.el('div', 'card');
    source.appendChild(ui.el('div', 'field-label', 'The card'));
    if (model.source) {
      source.appendChild(cutLines(model.source.url, model.layout));
    } else {
      source.appendChild(ui.el('div', 'field-hint', 'No card chosen yet.'));
    }
    const row = ui.el('div', 'row');
    const gallery = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Gallery',
      () => chooseGallery(), {icon: 'image'});
    gallery.setAttribute('data-testid', 'posecard-gallery');
    const library = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Library',
      () => chooseLibrary(), {icon: 'references'});
    library.setAttribute('data-testid', 'posecard-library');
    const upload = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Upload',
      () => chooseUpload(), {icon: 'upload'});
    upload.setAttribute('data-testid', 'posecard-upload');
    row.appendChild(gallery);
    row.appendChild(library);
    row.appendChild(upload);
    source.appendChild(row);
    body.appendChild(source);

    /* The cut and mannequin shortcut live behind the one picture-options
       gear in the sheet header. */
    const cut = ui.el('div', 'card');
    cut.appendChild(ui.el('div', 'field-label', 'How it is cut'));
    const chips = ui.el('div', 'chips');
    chips.setAttribute('data-testid', 'posecard-layouts');
    LAYOUTS.forEach((entry) => {
      const chip = ui.button('chip', entry.label, function () {
        model.layout = entry.value;
        paint();
      });
      chip.setAttribute('data-testid', 'posecard-layout');
      chip.setAttribute('data-layout', entry.value);
      if (entry.value === model.layout) chip.classList.add('is-on');
      chips.appendChild(chip);
    });
    cut.appendChild(chips);
    cut.appendChild(ui.el('div', 'field-hint',
      model.source
        ? layoutLabel(model.layout) + ' · ' + model.name
        : 'Choose a card first.'));

    /* A card that is already made of mannequins needs no render. */
    const mannequins = ui.el('label', 'switch-row');
    const box = ui.el('input');
    box.type = 'checkbox';
    box.checked = model.render === false;
    box.setAttribute('data-testid', 'posecard-mannequins');
    box.addEventListener('change', function () {
      model.render = !box.checked;
    });
    mannequins.appendChild(ui.el('span', 'switch-row-label',
      'The card is already mannequins: save the panels as poses'));
    mannequins.appendChild(box);
    if (optionsHost) {
      optionsHost.appendChild(ui.pictureOptions({
        groups: [{title: 'How it is cut', node: cut,
          testid: 'posecard-cut-options'}],
        more: [mannequins],
        moreTestid: 'posecard-options-more',
        summary: [
          {label: 'Destination', value: 'Pose library'},
          {label: 'Privacy', value: 'Stays on this device'},
          {label: 'Time', value: model.render === false
            ? 'Ready as soon as the panels are saved'
            : 'One render per panel'}
        ]
      }));
    }

    const status = ui.el('div', 'status');
    status.setAttribute('role', 'status');
    status.setAttribute('data-testid', 'posecard-progress');
    status.textContent = model.note || '';
    body.appendChild(status);

    const start = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Make poses',
      () => startCut(), {icon: 'create'});
    start.setAttribute('data-testid', 'posecard-start');
    start.disabled = !model.source;
    body.appendChild(start);
  }

  /* The picture with the lines of the cut on it. */
  function cutLines(url, layout) {
    const wrap = ui.el('div', 'pose-cut-preview');
    wrap.setAttribute('data-testid', 'posecard-cut');
    const image = ui.el('img');
    image.src = url;
    image.alt = 'The card the poses are cut from';
    wrap.appendChild(image);
    const grid = gridOf(layout);
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'pose-cut-lines');
    svg.setAttribute('viewBox', '0 0 100 100');
    svg.setAttribute('preserveAspectRatio', 'none');
    for (let column = 1; column < grid[0]; column += 1) {
      svg.appendChild(line(ns, (column * 100) / grid[0], 0, (column * 100) / grid[0], 100));
    }
    for (let row = 1; row < grid[1]; row += 1) {
      svg.appendChild(line(ns, 0, (row * 100) / grid[1], 100, (row * 100) / grid[1]));
    }
    wrap.appendChild(svg);
    return wrap;
  }

  function line(ns, x1, y1, x2, y2) {
    const element = document.createElementNS(ns, 'line');
    element.setAttribute('x1', String(x1));
    element.setAttribute('y1', String(y1));
    element.setAttribute('x2', String(x2));
    element.setAttribute('y2', String(y2));
    return element;
  }

  /* ---- the card -------------------------------------------------------- */

  async function chooseGallery() {
    let job = null;
    try {
      job = await ui.pickJob({title: 'Choose the card to cut into poses'});
    } catch (err) {
      StudioMac.router.reportError(err);
      return;
    }
    if (!job) return;
    const artifact = job.artifacts[0];
    await setSource({
      job_id: job.job_id
    }, artifact.url ||
      StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false));
  }

  async function chooseLibrary() {
    let body = null;
    try {
      body = await StudioMac.api.get('/api/assets');
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
      return;
    }
    const items = (body && Array.isArray(body.items)) ? body.items : [];
    if (!items.length) {
      ui.toast('There are no library pictures yet.');
      return;
    }
    ui.openPicker({
      title: 'Choose a library picture',
      items: items,
      emptyText: 'There are no library pictures yet.',
      labelOf: function (asset) {
        return (asset.display_name || 'Picture') + ' · ' + (asset.kind || '');
      },
      render: function (asset) {
        const img = ui.el('img');
        img.src = asset.content_url || '';
        img.alt = '';
        img.loading = 'lazy';
        return img;
      },
      onPick: function (asset) {
        setSource({asset_id: asset.asset_id}, asset.content_url || '');
      }
    });
  }

  async function chooseUpload() {
    const file = await ui.chooseFile('image/*');
    if (!file) return;
    try {
      const png = await ui.toPng(file, 1600);
      const job = await ui.importPicture(png, 'gallery-upload');
      const artifact = (job && job.artifacts && job.artifacts[0])
        ? job.artifacts[0]
        : null;
      await setSource({
        job_id: job.job_id
      }, artifact
        ? (artifact.url ||
          StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false))
        : '');
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
    }
  }

  /* The card is chosen: the Mac says how it would be cut. */
  async function setSource(payload, url) {
    model.source = {payload: payload, url: url};
    model.note = '';
    try {
      const query = payload.job_id
        ? 'job_id=' + encodeURIComponent(payload.job_id)
        : 'asset_id=' + encodeURIComponent(payload.asset_id);
      const answer = await StudioMac.api.get('/api/pose-cards/cut?' + query);
      model.layout = answer.layout;
      model.name = answer.name;
      model.note = '';
    } catch (err) {
      model.layout = '2x2';
      model.name = 'Card';
      model.note = StudioMac.api.messageOf(err);
    }
    paint();
  }

  /* ---- the run --------------------------------------------------------- */

  async function startCut() {
    if (!model.source) return;
    try {
      const answer = await StudioMac.api.post('/api/pose-cards', {
        source: model.source.payload,
        layout: model.layout,
        render: model.render !== false
      });
      run = {
        run_id: answer.run_id,
        state: answer.state,
        total: answer.total,
        done: answer.done,
        layout: answer.layout,
        name: answer.name
      };
      remember({
        runId: run.run_id,
        total: run.total,
        done: run.done,
        layout: run.layout,
        name: run.name
      });
      paint();
      watch();
    } catch (err) {
      model.note = StudioMac.api.messageOf(err);
      paint();
      StudioMac.router.reportError(err);
    }
  }

  function paintRunning(body) {
    const status = ui.el('div', 'status');
    status.setAttribute('role', 'status');
    status.setAttribute('data-testid', 'posecard-progress');
    status.textContent = progressText(run);
    body.appendChild(status);
    const stop = ui.button('ds-btn ds-btn--secondary ds-btn--block', 'Stop',
      () => stopCut(), {icon: 'close'});
    stop.setAttribute('data-testid', 'posecard-stop');
    body.appendChild(stop);
  }

  async function stopCut() {
    if (!run || !run.run_id) return;
    try {
      const answer = await StudioMac.api.post(
        '/api/pose-cards/' + encodeURIComponent(run.run_id) + '/cancel', {}
      );
      run.state = answer.state;
      forget();
      paint();
    } catch (err) {
      ui.toast(StudioMac.api.messageOf(err));
      StudioMac.router.reportError(err);
    }
  }

  function watch() {
    if (timer) global.clearTimeout(timer);
    if (stopped) return;
    timer = global.setTimeout(poll, POLL_MS);
  }

  async function poll() {
    if (!run || !run.run_id) return;
    try {
      const answer = await StudioMac.api.get(
        '/api/pose-cards/' + encodeURIComponent(run.run_id)
      );
      run.state = answer.state;
      run.total = answer.total;
      run.done = answer.done;
      tell(answer);
      if (answer.state === 'completed' ||
          answer.state === 'failed' ||
          answer.state === 'cancelled') {
        forget();
        model.note = progressText(answer);
        paint();
        return;
      }
      paint();
      watch();
    } catch (err) {
      /* The Mac does not know this cut any more: it is over, and there
         is nothing to wait for. */
      if (err && err.status === 404) {
        forget();
        run = null;
        model.note = 'That cut is not known on ' + StudioMac.wording.this() +
          ' any more.';
        paint();
        return;
      }
      /* The Mac did not answer: the cut may still be on its way. */
      tell(run);
      watch();
    }
  }

  /* The cut this screen had in hand when it was left. */
  function resume() {
    const saved = recall();
    if (!saved || !saved.runId) return;
    run = {
      run_id: saved.runId,
      state: 'running',
      total: saved.total || 0,
      done: saved.done || 0,
      layout: saved.layout || '2x2',
      name: saved.name || 'Card'
    };
    poll();
  }

  /* The model of the sheet: the card, the cut, and the way it is made. */
  const model = {
    source: null,
    layout: '2x2',
    name: 'Card',
    render: true,
    note: ''
  };

  StudioMac.poseCards = {
    open: open,
    resume: function () {
      resume();
    },
    /* The screen that opened the cut may say how far it has come. */
    onProgress: function (fn) {
      listener = fn;
    },
    stop: function () {
      stopped = true;
      if (timer) global.clearTimeout(timer);
    }
  };
})(window);
