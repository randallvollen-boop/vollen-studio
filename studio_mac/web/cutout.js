/* Studio Mac — cut one named thing out of a picture. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;
  const TOOL_ID = 'cutout';
  const CAPABILITY = 'cutout';

  /* Where the cut-out is made. It is remembered for this visit: the
     next cut-out goes to the same place. */
  let chosenService = '';

  /* The services of a world: the ones the Mac publishes, or the ones a
     test gives instead of them. */
  function worldConnectors(world) {
    if (Array.isArray(world)) return world.filter(Boolean);
    const source = world || state;
    if (!source || typeof source.connectors !== 'function') return [];
    const list = source.connectors();
    return Array.isArray(list) ? list.filter(Boolean) : [];
  }

  /* The capability of one service: the one it publishes itself. */
  function capabilityOf(spec, capabilityId) {
    if (!spec || !Array.isArray(spec.capabilities)) return null;
    const found = spec.capabilities.filter((item) => item && item.id === capabilityId);
    return found.length ? found[0] : null;
  }

  /* The services that may cut out: on, set up, and publishing the
     cut-out. The in-page tools are not services. */
  function eligibleServices(world) {
    return worldConnectors(world).filter((spec) => spec &&
      spec.kind !== 'browser' && spec.state === 'active' &&
      spec.configured === true && capabilityOf(spec, CAPABILITY));
  }

  /* The services that may cut out: the Mac's own eligibility rules. */
  function services() {
    return state.eligible(CAPABILITY);
  }

  /* The cut-out of a published service, as the Mac's state says it. */
  function liveCapability(spec) {
    return spec ? state.capability(spec.id, CAPABILITY) : null;
  }

  /* Whether a service makes the cut-out for nothing. */
  function isFree(spec) {
    const capability = liveCapability(spec);
    return Boolean(capability && capability.free === true);
  }

  /* The service a cut-out runs on: the one that was chosen, or the free
     one when there is one. */
  function chooseService(list, wantedId, freeOf) {
    const all = Array.isArray(list) ? list.filter(Boolean) : [];
    if (!all.length) return null;
    const wanted = all.filter((item) => item.id === wantedId)[0];
    if (wanted) return wanted;
    const free = all.filter((item) => freeOf(item))[0];
    return free || all[0];
  }

  /* One place is not a choice: the row of the places goes away. */
  function showsRunOn(list) {
    return (Array.isArray(list) ? list : []).length > 1;
  }

  function connector() {
    return chooseService(services(), chosenService, isFree);
  }

  function engineOf(spec) {
    const capability = liveCapability(spec);
    const engines = capability && Array.isArray(capability.engines)
      ? capability.engines : [];
    return engines.length ? engines[0] : null;
  }

  /* What this screen would offer right now: every service that may cut
     out, with the engine the cut-out is made with - the first engine of
     the service. */
  function offers(world) {
    /* The live screen and offers() share one selector: services(). A
       test that hands in its own services reads them instead. */
    const list = world ? eligibleServices(world) : services();
    return list.map((spec) => {
      const capability = world ? capabilityOf(spec, CAPABILITY) : liveCapability(spec);
      const engines = capability && Array.isArray(capability.engines) ? capability.engines : [];
      const engine = engines.length ? engines[0] : null;
      return {
        screen: '#cutout',
        mode: 'cutout',
        choice: 'cutout',
        connectorId: spec.id,
        capability: CAPABILITY,
        engineId: engine ? engine.id : null,
        usable: Boolean(engine) && state.engineUsable(engine)
      };
    });
  }

  StudioMac.screens['#cutout'] = {
    title: 'Cut out',

    /* What this screen is: it takes one picture and cuts a thing out of
       it. The cut-out is made by the first engine of the service that is
       chosen. */
    contract: {
      variants: [
        {
          mode: 'cutout',
          choice: 'cutout',
          capability: CAPABILITY,
          inputs: {required: ['reference_image'], optional: []}
        }
      ]
    },

    /* The offers of this screen, and the services they are made by: the
       same list the screen offers in its row of places. */
    offers: offers,

    mount: function (root) {
      const model = {
        source: null,
        working: false,
        stopped: false,
        ready: false,
        reason: ''
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'cutout');
      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Cut out'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle',
        'Keep the thing you name and make everything around it transparent.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('photo-tools'));
      screen.appendChild(header);

      /* The options of the screen: where the cut-out is made. The row of
         the places lives in the sheet, and the card of the screen opens
         it. */
      const options = ui.optionsPanel({
        title: 'Cut out options',
        testid: 'cutout-options',
        closeTestid: 'cutout-options-close',
        paint: (host) => paintOptions(host)
      });

      /* The card of the screen: the engine that cuts out, and the service
         it runs on. It is the first thing in the form. */
      let card = null;
      paintCard();

      screen.appendChild(ui.el('p', 'field-hint', 'Choose one picture.'));
      const picker = ui.el('div', 'action-dock source-picker');
      picker.setAttribute('data-testid', 'cutout-source');
      picker.appendChild(ui.dockAction('Gallery', {
        icon: 'image', testid: 'cutout-gallery', onClick: () => choosePicture()
      }));
      picker.appendChild(ui.dockAction('Upload', {
        icon: 'upload', testid: 'cutout-upload', onClick: () => uploadPicture()
      }));
      screen.appendChild(picker);

      const preview = ui.el('div', 'preview selected-preview');
      preview.setAttribute('data-testid', 'cutout-preview');
      screen.appendChild(preview);

      const field = ui.el('label', 'field');
      field.appendChild(ui.el('span', 'field-label', 'What to cut out'));
      const words = ui.el('input', 'input');
      words.type = 'text';
      words.maxLength = 200;
      words.placeholder = 'the person';
      words.setAttribute('data-testid', 'cutout-words');
      field.appendChild(words);
      screen.appendChild(field);

      /* Where the cut-out is made. The row of the places goes away when
         there is only one place to make it: one place is not a choice.
         The row lives in the options of the screen. */
      const runOn = ui.el('div', 'settings-group');
      runOn.setAttribute('data-testid', 'cutout-run-on');
      runOn.hidden = true;

      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      screen.appendChild(status);

      const run = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Run',
        () => start(), {icon: 'image', testid: 'cutout-run'});
      run.disabled = true;
      screen.appendChild(run);

      const results = ui.el('div');
      results.setAttribute('data-testid', 'cutout-results');
      screen.appendChild(results);
      root.appendChild(screen);

      function paintRun() {
        run.disabled = !model.ready || !model.source || !words.value.trim() || model.working;
      }

      /* The row of the places the cut-out may be made. The free place is
         the one that is chosen first: it costs the operator nothing. */
      function paintRunOn() {
        ui.clear(runOn);
        const list = services();
        const chosen = connector();
        runOn.appendChild(ui.el('div', 'settings-group-title', 'Run on'));
        const row = ui.el('div', 'chips');
        list.forEach((item) => {
          const chip = ui.button('chip', item.label || item.id, () => {
            chosenService = item.id;
            paintRunOn();
            paintCard();
          });
          chip.setAttribute('data-testid', 'cutout-run-on-' + item.id);
          chip.setAttribute('data-option-id', String(item.id));
          if (chosen && chosen.id === item.id) chip.classList.add('is-on');
          row.appendChild(chip);
        });
        runOn.appendChild(row);
        runOn.hidden = !showsRunOn(list);
      }

      /* The options of the screen: the row of the places. The card of the
         screen opens them. */
      function paintOptions(host) {
        host.appendChild(runOn);
        paintRunOn();
      }

      /* The card of the screen: the engine that cuts out, and the service
         it runs on. The card is painted again when the service changes. */
      function paintCard() {
        const list = services();
        const spec = connector();
        const engine = engineOf(spec);
        const fresh = ui.engineCard({
          testid: 'cutout-engine',
          name: engine ? (engine.label || engine.id)
            : (spec ? 'No engine ready' : 'No service ready'),
          where: whereOf(spec),
          onChange: showsRunOn(list) ? () => options.open() : null,
          changeTestid: 'cutout-engine-change'
        });
        if (card) screen.replaceChild(fresh.root, card.root);
        else screen.appendChild(fresh.root);
        card = fresh;
      }

      /* The second line of the card: the service the cut-out runs on. A
         service that makes the cut-out for nothing says so. */
      function whereOf(spec) {
        if (!spec) return '';
        const service = spec.label || spec.id;
        return isFree(spec) ? service + ' · Free' : service;
      }

      function paintSource() {
        ui.clear(preview);
        if (!model.source) return;
        const image = ui.el('img');
        image.src = model.source.url;
        image.alt = 'The picture to cut out';
        preview.appendChild(image);
      }

      function takeJob(job, artifact) {
        if (!job || !artifact) return;
        model.source = {
          jobId: job.job_id,
          artifactId: artifact.artifact_id,
          url: artifact.url ||
            StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)
        };
        paintSource();
        status.className = 'status';
        status.textContent = '';
        paintRun();
      }

      async function choosePicture() {
        try {
          const job = await ui.pickJob({title: 'Choose a picture to cut out'});
          if (!job) return;
          takeJob(job, job.artifacts && job.artifacts[0]);
        } catch (err) {
          StudioMac.router.reportError(err);
        }
      }

      async function uploadPicture() {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        try {
          const png = await ui.toPng(file, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          takeJob(job, job && job.artifacts && job.artifacts[0]);
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      function paintResults(job) {
        ui.clear(results);
        const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
        if (artifacts.length < 2) return;
        const box = ui.el('div', 'compare');
        ['Cut out', 'Mask'].forEach((label, index) => {
          const figure = ui.el('figure');
          const image = ui.el('img');
          const artifact = artifacts[index];
          image.src = artifact.url ||
            StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false);
          image.alt = label;
          figure.appendChild(image);
          figure.appendChild(ui.el('figcaption', '', label));
          box.appendChild(figure);
        });
        results.appendChild(ui.el('h3', 'section-title', 'What came out'));
        results.appendChild(box);
      }

      async function start() {
        if (model.working || !model.source) return;
        const phrase = words.value.trim();
        if (!phrase) return;
        const spec = connector();
        const engine = engineOf(spec);
        if (!spec || !engine) {
          status.className = 'status status--error';
          status.textContent = model.reason || 'This tool is not ready.';
          return;
        }
        const agreed = await ui.confirmOffBox(spec, {
          capability: CAPABILITY,
          engineId: engine.id
        });
        if (!agreed) return;
        model.working = true;
        paintRun();
        ui.clear(results);
        status.className = 'status';
        status.textContent = 'Cutting it out…';
        try {
          const job = await StudioMac.api.post('/api/jobs', {
            tool_id: TOOL_ID,
            connector_id: spec.id,
            capability: CAPABILITY,
            prompt: phrase,
            engine_id: engine.id,
            inputs: [{
              role: 'reference_image',
              source: 'job_artifact',
              id: model.source.jobId,
              artifact_id: model.source.artifactId
            }],
            offbox_consent: true
          });
          const finished = await ui.pollJob(job.job_id, {
            interval: 2000,
            onLost: (err) => StudioMac.router.reportError(err)
          });
          if (model.stopped) return;
          if (finished && finished.state === 'completed') {
            status.className = 'status status--ok';
            status.textContent = 'The cut out and mask are ready.';
            paintResults(finished);
          } else if (finished && finished.state === 'cancelled') {
            status.textContent = 'The work was stopped.';
          } else {
            status.className = 'status status--error';
            status.textContent = finished && finished.error
              ? finished.error.message : 'The picture could not be cut out.';
          }
        } catch (err) {
          status.className = 'status status--error';
          status.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          model.working = false;
          if (!model.stopped) paintRun();
        }
      }

      function takeHandoff() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'cutout-source' || !handoff.jobId) return;
        state.takeHandoff();
        StudioMac.api.get('/api/jobs/' + encodeURIComponent(handoff.jobId)).then((job) => {
          if (model.stopped || !job) return;
          const artifacts = job.artifacts || [];
          const artifact = artifacts.filter((item) =>
            item && item.artifact_id === handoff.artifactId)[0] || artifacts[0];
          takeJob(job, artifact);
        }, (err) => {
          if (model.stopped) return;
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        });
      }

      words.addEventListener('input', paintRun);
      words.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && !run.disabled) start();
      });

      state.load().then(() => {
        if (model.stopped) return;
        const tool = state.tool(TOOL_ID);
        model.ready = Boolean(tool && tool.available !== false);
        model.reason = model.ready ? '' : String((tool && tool.reason) || '');
        if (!model.ready) {
          status.className = 'status status--warn';
          status.textContent = model.reason;
        }
        paintRunOn();
        paintCard();
        paintRun();
        takeHandoff();
      }, (err) => {
        status.className = 'status status--error';
        status.textContent = StudioMac.api.messageOf(err);
        StudioMac.router.reportError(err);
      });

      return {destroy: function () { model.stopped = true; }};
    }
  };

  /* The parts of this screen that are pure: which service a cut-out runs
     on, and whether the row of the places is shown at all. */
  StudioMac.cutout = {
    chooseService: chooseService,
    isFree: isFree,
    showsRunOn: showsRunOn,
    eligibleServices: eligibleServices,
    engineOf: engineOf,
    offers: offers
  };
})(window);
