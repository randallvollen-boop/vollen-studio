/* Studio Mac — the express setup: the short walkthrough a fresh install
   shows.

   Five steps: the welcome, the picture service on this Mac, the cloud
   services with their keys, the choices, and what works now. Where it
   stopped is kept on the Mac itself, so that the walkthrough may be
   picked up again after a restart.

   A key is never shown. It is typed into a password box, sent to the
   key route of the service it belongs to, and forgotten at once. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The five steps, in the order they are shown. */
  const STEPS = [
    {id: 1, title: 'Welcome', hint: 'Five short steps, and you are ready to make pictures.'},
    {id: 2, title: 'This Mac', hint: 'Where the pictures are made.'},
    {id: 3, title: 'Services', hint: 'The cloud services, and the keys they need.'},
    {id: 4, title: 'Choices', hint: 'What a new picture starts from.'},
    {id: 5, title: 'What works now', hint: 'What this Mac can do today.'}
  ];

  /* The address of a ComfyUI on this Mac. It is the one that is tried
     when the saved address does not answer. */
  const LOCAL_COMFY_URL = 'http://127.0.0.1:8188';

  /* The services of the Services step, in two piles.

     The first pile is the services the studio may send work to: they
     are shown right away. The second pile waits folded under "More
     services": the services that are not set up, and the services that
     carry a key but have no connector of their own. The studio cannot
     use those yet, and they are rarely wanted.

     The pile is decided by what the Mac publishes, never by the name of
     a service: the Mac may add a service and this walkthrough keeps
     up. */
  function splitServices(services) {
    const list = Array.isArray(services) ? services : [];
    return {
      working: list.filter((entry) => entry && entry.key_only !== true &&
        entry.working !== false),
      waiting: list.filter((entry) => entry && (entry.key_only === true ||
        entry.working === false))
    };
  }

  /* A restart that the operator put off for this page session. It lives
     outside one screen mount because moving to the next step mounts the
     screen again. A full reload forgets it and offers the restart again. */
  const setupSession = {
    restartDeferred: false
  };

  /* The capability each job of the last step needs. The names are the
     ones the registry publishes, so that a name that changes is caught
     here and not in a screen that says nothing works. */
  function capabilitiesOf(job) {
    if (job === 'edit') return ['edit'];
    /* A provider that publishes video_generation also gets the
       canonical t2v, and both names are asked for. */
    if (job === 'video') return ['t2v', 'video_generation'];
    if (job === 'upscale') return ['browser_upscale', 'upscale'];
    return [];
  }

  /* The step of the address: the words after the question mark. Zero
     when the address names no step. */
  function stepOf(hash) {
    const text = String(hash || '');
    const cut = text.indexOf('?');
    if (cut < 0) return 0;
    const parts = text.slice(cut + 1).split('&');
    for (let index = 0; index < parts.length; index += 1) {
      if (parts[index].indexOf('step=') !== 0) continue;
      const wanted = parseInt(parts[index].slice(5), 10);
      return isFinite(wanted) ? wanted : 0;
    }
    return 0;
  }

  /* The step of the walkthrough: one of the five. Anything else is the
     first one. */
  function clampStep(value) {
    const wanted = parseInt(value, 10);
    if (!isFinite(wanted)) return 1;
    if (wanted < 1) return 1;
    if (wanted > STEPS.length) return STEPS.length;
    return wanted;
  }

  /* ---- the steps this Mac shows ---------------------------------------- */

  /* Whether the picture service of this Mac is left out.

     An edition that has no ComfyUI among its services has no picture
     service of this Mac to look for, and the walkthrough does not ask
     for one: it never looks for a ComfyUI, never saves an address of
     one and never turns one off. A Mac without an edition shows the
     step as it always has: the operator may still point this Mac at a
     ComfyUI. */
  function thisMacStepSkipped() {
    if (!state.edition()) return false;
    const published = state.connectors().filter((spec) => spec && spec.id === 'local_comfy');
    return !published.length;
  }

  /* The steps this walkthrough shows. The This Mac step is left out
     when this Mac has no picture service of its own to look for. */
  function shownSteps() {
    if (!thisMacStepSkipped()) return STEPS;
    return STEPS.filter((step) => step.id !== 2);
  }

  /* The step this walkthrough shows for a step number: a step this Mac
     does not have is passed over, so that a walkthrough that stopped on
     it comes back on the step after it. */
  function shownStep(step) {
    const list = shownSteps();
    let wanted = clampStep(step);
    while (!list.some((item) => item.id === wanted) && wanted < STEPS.length) {
      wanted += 1;
    }
    return wanted;
  }

  /* The step after this one that this Mac shows. */
  function nextShownStep(step) {
    const list = shownSteps();
    const wanted = clampStep(step);
    const found = list.filter((item) => item.id > wanted)[0];
    return found ? found.id : wanted;
  }

  /* The step before this one that this Mac shows. */
  function previousShownStep(step) {
    const list = shownSteps();
    const wanted = clampStep(step);
    const found = list.filter((item) => item.id < wanted).pop();
    return found ? found.id : wanted;
  }

  /* The stored unfinished step is authoritative. A step in the address
     is honored only after the saved walkthrough is already complete. */
  function resumeStep(preferences, hash) {
    const setup = (preferences && preferences.express_setup) || {};
    if (setup.done !== true) return clampStep(setup.current_step);
    const fromAddress = stepOf(hash);
    if (fromAddress) return clampStep(fromAddress);
    return clampStep(setup.current_step);
  }

  /* Whether a test of the picture service found one that may be turned
     on: it answered and has everything, or it answered and only some
     engines lack their files. Those engines say so on their own and are
     greyed out; the rest of the service works, so it is not kept off. */
  function comfyAnswerUsable(answer) {
    if (!answer) return false;
    if (answer.ok === true) return true;
    return answer.code === 'missing_nodes';
  }

  /* A service that may be used right now: it is on, it is set up, and
     nothing says it cannot run. */
  function usableConnector(spec) {
    if (!spec) return false;
    if (spec.enabled === false) return false;
    /* A service that is turned off, or not set up yet, may not be
       used. A service that is only down may be used again in a
       moment. */
    if (spec.state === 'disabled' || spec.state === 'not_set_up') return false;
    if (spec.kind === 'local') {
      if (spec.configured === false) return false;
      /* This Mac's picture service that does not answer makes nothing. */
      if (spec.state === 'down') return false;
    } else if (spec.kind === 'api' && spec.key_present === false) {
      return false;
    }
    return true;
  }

  /* The capability of a service, when it may be used now. A capability
     whose engines may not run is no capability at all. */
  function usableCapability(spec, capabilityId) {
    if (!spec || !Array.isArray(spec.capabilities)) return null;
    const found = spec.capabilities.filter((cap) => cap && cap.id === capabilityId)[0];
    if (!found) return null;
    const engines = Array.isArray(found.engines) ? found.engines : [];
    if (!engines.length) return found;
    const usable = engines.filter((engine) => engine && !engine.unavailable_reason)[0];
    return usable ? found : null;
  }

  /* The first service that may do the job. */
  function serviceForJob(job, connectors) {
    const list = Array.isArray(connectors) ? connectors : [];
    const names = capabilitiesOf(job);
    for (let index = 0; index < list.length; index += 1) {
      const spec = list[index];
      if (!usableConnector(spec)) continue;
      for (let inner = 0; inner < names.length; inner += 1) {
        if (usableCapability(spec, names[inner])) return spec;
      }
    }
    return null;
  }

  StudioMac.screens['#setup'] = {
    title: 'Express setup',

    mount: function (root) {
      const model = {
        stopped: false,
        step: 1,
        /* What the Mac says: the settings, the preferences and the
           providers of the Advisor. */
        settings: null,
        preferences: null,
        options: null,
        /* Whether this Mac must start again before the change is in
           use. */
        restartNeeded: false,
        /* Whether the operator went on without that restart: some
           services may not work until this Mac starts again. */
        restartPending: false
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'setup');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Express setup'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle',
        'Five short steps, and you are ready to make pictures.'));
      header.appendChild(titleBox);
      screen.appendChild(header);

      /* The line that says where the walkthrough is. */
      const progress = ui.el('p', 'setup-progress');
      progress.setAttribute('data-testid', 'setup-progress');
      screen.appendChild(progress);

      /* The one line that says what happened. */
      const status = ui.el('p', 'settings-note settings-status');
      status.setAttribute('role', 'status');
      status.setAttribute('data-testid', 'setup-status');
      screen.appendChild(status);

      const body = ui.el('div', 'setup-body');
      screen.appendChild(body);
      root.appendChild(screen);
      /* The step is read before it is painted: the words of the Mac are
         here first. */
      body.appendChild(ui.skeletons(3));

      function setStatus(text) {
        if (!status) return;
        status.textContent = text || '';
      }

      /* ---- the words of the Mac ---- */

      /* What this Mac says about the services. */
      async function loadSettings() {
        try {
          const answer = await StudioMac.api.get('/api/settings');
          if (model.stopped) return null;
          model.settings = answer || null;
          /* The runtime file is the authority: a response from an
             earlier save may say that a restart was needed, but a later
             change may have put the running values back. */
          const runtime = (model.settings && model.settings.runtime) || {};
          const needed = runtime.restart_required === true;
          if (!needed) setupSession.restartDeferred = false;
          model.restartNeeded = needed && !setupSession.restartDeferred;
          model.restartPending = needed && setupSession.restartDeferred;
          return model.settings;
        } catch (err) {
          if (!model.stopped) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
          return null;
        }
      }

      /* The providers of the Advisor, named by the Mac. */
      async function loadOptions() {
        try {
          const answer = await StudioMac.api.get('/api/advisor/options');
          if (model.stopped) return null;
          model.options = answer || null;
          return model.options;
        } catch (err) {
          if (!model.stopped) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
          return null;
        }
      }

      /* The preferences of the operator. */
      async function loadPreferences() {
        try {
          const answer = await state.loadPreferences();
          if (model.stopped) return null;
          model.preferences = answer || null;
          return model.preferences;
        } catch (err) {
          if (!model.stopped) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
          return null;
        }
      }

      /* ---- the way through ---- */

      /* The preferences of the operator, after a change. */
      function applyPreferences(answer) {
        model.preferences = answer || model.preferences;
        state.setPreferences(answer);
      }

      /* Where the walkthrough is: the address says, and the Mac keeps
         the step it stopped at. */
      function wantedStep() {
        return shownStep(resumeStep(model.preferences, global.location.hash));
      }

      /* The step is kept on the Mac, so that a restart comes back to the
         same place. */
      async function saveStep(step) {
        const wanted = clampStep(step);
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            express_setup: {current_step: wanted}
          });
          applyPreferences(answer);
          return true;
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return false;
        }
      }

      /* The next step: the step is kept on the Mac first, so that a
         restart comes back to the same place. */
      async function goToStep(step) {
        const wanted = clampStep(step);
        setStatus('Saving…');
        if (model.step === 3 && wanted === 4 && !(await turnOnKeyedServices())) return;
        const saved = await saveStep(wanted);
        if (!saved) return;
        setStatus('');
        StudioMac.router.go('#setup?step=' + wanted);
      }

      /* The step before: the Mac keeps the step it is at, so that a
         restart does not send the operator back. */
      /* The walkthrough is done: the Mac is told so, and the walk
         through ends on the About sheet. */
      async function finish() {
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            express_setup: {done: true, current_step: 5}
          });
          applyPreferences(answer);
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        /* Settings opens the About sheet when the address asks for it.
           An edition opens on the screen it names. */
        StudioMac.router.go(setupExit(true));
      }

      /* The operator does it alone: the walkthrough is over, and
         Settings is where the rest is done. */
      async function setUpMyself() {
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            express_setup: {done: true, current_step: 1}
          });
          applyPreferences(answer);
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        StudioMac.router.go(setupExit(false));
      }

      /* Where the walkthrough ends. Without an edition it is Settings,
         and the About sheet opens with it when the walkthrough is
         finished. With one it is the screen this Mac opens on:
         Settings may not even be among them. */
      function setupExit(about) {
        if (!state.edition()) return about ? '#settings?about=1' : '#settings';
        return '#' + state.startScreen();
      }

      /* ---- the picture service of this Mac ---- */

      /* The service of the picture: the one that makes the pictures. */
      function comfyService() {
        const services = (model.settings && Array.isArray(model.settings.services))
          ? model.settings.services : [];
        return services.filter((item) => item && item.id === 'local_comfy')[0] || null;
      }

      /* The address of the picture service this Mac has. */
      function comfyUrl() {
        const service = comfyService();
        if (service && Array.isArray(service.fields)) {
          const field = service.fields.filter((item) => item && item.name === 'url')[0] || null;
          if (field && field.value) return String(field.value);
        }
        const comfy = (model.settings && model.settings.comfy) || {};
        return String(comfy.url || '');
      }

      /* Whether the picture service of this Mac is on. */
      function comfyOn() {
        const service = comfyService();
        if (!service) return false;
        if (Array.isArray(service.fields)) {
          const field = service.fields.filter((item) => item && item.name === 'enabled')[0] || null;
          if (field) return field.value === true;
        }
        return service.enabled === true;
      }

      /* One address, tried. */
      async function tryComfy(url) {
        const answer = await StudioMac.api.post('/api/settings/comfy/test', {url: url});
        return answer || {};
      }

      /* The picture service: the saved address first, and the one on
         this Mac when the saved address does not answer. */
      async function findComfy() {
        /* This Mac has no picture service of its own to look for: it is
           never asked for one. */
        if (thisMacStepSkipped()) return;
        setStatus('Looking for the picture service…');
        const saved = comfyUrl();
        const tried = [];
        if (saved) tried.push(saved);
        if (tried.indexOf(LOCAL_COMFY_URL) < 0) tried.push(LOCAL_COMFY_URL);
        let said = '';
        for (let index = 0; index < tried.length; index += 1) {
          let answer = null;
          try {
            answer = await tryComfy(tried[index]);
          } catch (err) {
            said = StudioMac.api.messageOf(err);
            answer = null;
          }
          if (comfyAnswerUsable(answer)) {
            const kept = await saveComfy(tried[index]);
            if (kept) {
              const missing = Array.isArray(answer.missing) ? answer.missing : [];
              setStatus(answer.ok || !missing.length
                ? 'The picture service is ready.'
                : 'The picture service is on. Some engines still need files ' +
                  '(' + missing.join(', ') + '); they stay greyed out until ' +
                  'they are downloaded in Settings.');
            }
            return;
          }
          if (answer && answer.message) said = answer.message;
        }
        setStatus(said || 'The picture service could not be found. You can use the cloud instead.');
      }

      /* The address and the switch of the picture service, saved. */
      async function saveComfy(url) {
        /* This Mac has no picture service of its own: no address of one
           is ever saved. */
        if (thisMacStepSkipped()) return false;
        try {
          const answer = await StudioMac.api.patch('/api/settings/runtime', {
            services: {local_comfy: {url: url, enabled: true}}
          });
          if (answer && answer.restart_required) model.restartNeeded = true;
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return false;
        }
        await loadSettings();
        paint();
        return true;
      }

      /* The pictures are made in the cloud: the picture service of this
         Mac is turned off. */
      async function cloudOnly() {
        /* This Mac has no picture service of its own: none of it is
           turned off either. */
        if (thisMacStepSkipped()) return;
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/settings/runtime', {
            services: {local_comfy: {enabled: false}}
          });
          if (answer && answer.restart_required) model.restartNeeded = true;
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        setStatus('The pictures will be made in the cloud.');
        await loadSettings();
        paint();
      }

      /* ---- the cloud services ---- */

      /* The cloud services that need a key of their own. */
      function keyedServices() {
        const services = (model.settings && Array.isArray(model.settings.services))
          ? model.settings.services : [];
        /* Describe borrows the key of the service it runs on, so it
           has no key box of its own. */
        const list = (model.settings && Array.isArray(model.settings.connectors))
          ? model.settings.connectors : [];
        const describeOnly = (id) => {
          const spec = list.filter((item) => item && item.id === id)[0];
          const caps = (spec && Array.isArray(spec.capabilities)) ? spec.capabilities : [];
          return caps.length > 0 && caps.every((cap) => cap && cap.id === 'describe');
        };
        return services.filter((item) => item && item.needs_key && item.kind === 'api' &&
          !describeOnly(item.id));
      }

      /* A service whose key was saved before, and is turned off, is turned
         on as the operator leaves this step: a saved key is a service the
         operator means to use. */
      async function turnOnKeyedServices() {
        const change = {};
        keyedServices().forEach((service) => {
          if (service.key && service.key.present && savedOff(service.id)) {
            change[service.id] = {enabled: true};
          }
        });
        if (!Object.keys(change).length) return true;
        try {
          const answer = await StudioMac.api.patch('/api/settings/runtime', {services: change});
          if (answer && answer.restart_required) model.restartNeeded = true;
          await loadSettings();
          return true;
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return false;
        }
      }

      /* One service: whether its key is saved, and the two buttons. */
      function serviceRow(service) {
        const card = ui.el('div', 'card setup-service');
        card.setAttribute('data-testid', 'setup-service-' + service.id);

        const head = ui.el('div', 'card-head');
        head.appendChild(ui.el('h3', 'section-title', service.label || service.id));
        card.appendChild(head);

        const key = service.key || {};
        const line = ui.el('p', 'settings-note');
        line.setAttribute('data-testid', 'setup-service-' + service.id + '-status');
        if (service.key_only === true) {
          /* A key the studio keeps and waits with. It says so, so that
             nobody waits for a service that cannot work yet. */
          line.textContent = key.present
            ? 'Key saved. Vollen Studio doesn\'t use this service yet.'
            : 'No key yet. Vollen Studio doesn\'t use this service yet.';
        } else {
          line.textContent = key.present ? 'A key is saved.' : 'No key yet.';
        }
        card.appendChild(line);

        /* Where a key for this service is made: the provider's own page,
           in a new tab that may not reach back into this one. */
        const keyUrl = service.key_url || service.console_url;
        if (keyUrl) {
          const getKey = ui.el('a', 'about-link',
            (key.present ? 'Replace the key at ' : 'Get a key at ') +
            (service.label || service.id) + ' ↗');
          getKey.href = keyUrl;
          getKey.target = '_blank';
          getKey.rel = 'noopener noreferrer';
          getKey.setAttribute('data-testid', 'setup-key-link-' + service.id);
          card.appendChild(getKey);
        }

        const field = ui.el('label', 'field');
        field.appendChild(ui.el('span', 'field-label', 'Key'));
        const input = ui.el('input', 'input');
        input.type = 'password';
        input.autocomplete = 'off';
        input.setAttribute('autocomplete', 'off');
        input.setAttribute('data-testid', 'setup-key-' + service.id);
        field.appendChild(input);
        card.appendChild(field);

        const buttons = ui.el('div', 'row');
        const save = ui.button('ds-btn ds-btn--primary ds-btn--sm', 'Save', async () => {
          if (!input.value) {
            setStatus('A key is needed.');
            return;
          }
          save.disabled = true;
          setStatus('Saving…');
          try {
            const answer = await StudioMac.api.put('/api/settings/services/' +
              encodeURIComponent(service.id) + '/key', {key: input.value});
            /* The key is forgotten at once: it is never shown again. */
            input.value = '';
            if (answer && answer.restart_required) model.restartNeeded = true;
            setStatus(service.key_only === true
              ? 'Key saved. Vollen Studio doesn\'t use this service yet.'
              : 'The key of ' + (service.label || service.id) + ' is saved.');
            await loadSettings();
            paint();
          } catch (err) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          } finally {
            save.disabled = false;
          }
        });
        save.setAttribute('data-testid', 'setup-key-save-' + service.id);
        buttons.appendChild(save);

        const test = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Test', async () => {
          test.disabled = true;
          setStatus('Checking…');
          try {
            const answer = await StudioMac.api.post('/api/settings/services/' +
              encodeURIComponent(service.id) + '/check', {});
            setStatus(answer && answer.checked
              ? (answer.message || 'The key works.')
              : (answer.message || 'This service cannot be checked.'));
          } catch (err) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          } finally {
            test.disabled = false;
          }
        });
        test.setAttribute('data-testid', 'setup-key-test-' + service.id);
        buttons.appendChild(test);

        card.appendChild(buttons);
        return card;
      }

      /* ---- the choices ---- */

      /* The connectors of this Mac, as the settings say them. */
      function connectors() {
        const list = (model.settings && Array.isArray(model.settings.connectors))
          ? model.settings.connectors : [];
        /* A service turned off here counts as off at once, even before
           the restart that puts the change in use. */
        return list.filter((spec) => spec && !savedOff(spec.id));
      }

      /* Whether the saved switch of a service says off. */
      function savedOff(id) {
        const services = (model.settings && Array.isArray(model.settings.services))
          ? model.settings.services : [];
        const service = services.filter((item) => item && item.id === id)[0];
        if (!service || !Array.isArray(service.fields)) return false;
        const field = service.fields.filter((item) => item && item.name === 'enabled')[0];
        return !!field && field.value === false;
      }

      /* The engines of one service that may make a picture from words. */
      function t2iEngines(spec) {
        if (!spec || !Array.isArray(spec.capabilities)) return [];
        const found = [];
        spec.capabilities.forEach((capability) => {
          if (!capability || capability.id !== 't2i') return;
          const engines = Array.isArray(capability.engines) ? capability.engines : [];
          engines.forEach((engine) => {
            if (engine && !engine.unavailable_reason) found.push(engine);
          });
        });
        return found;
      }

      /* The services that may make a new picture from words. */
      function pictureServices() {
        return connectors().filter((spec) => {
          if (!spec || spec.kind !== 'api') return false;
          if (!usableConnector(spec)) return false;
          return t2iEngines(spec).length > 0;
        });
      }

      /* The picture service of this Mac, when it may make a picture. */
      function localPictureService() {
        const spec = connectors().filter((item) => item && item.kind === 'local')[0] || null;
        if (!spec || !usableConnector(spec)) return null;
        return t2iEngines(spec).length ? spec : null;
      }

      /* The service that is chosen for a new picture. */
      function chosenPictureService() {
        const preferences = model.preferences || {};
        const defaults = preferences.defaults || {};
        const wanted = String(defaults.connector || '');
        if (!wanted) {
          /* Nothing saved: this Mac when it can, else the first cloud
             service, as Create does. */
          return localPictureService() || pictureServices()[0] || null;
        }
        const spec = connectors().filter((item) => item && item.id === wanted)[0] || null;
        if (!spec || !usableConnector(spec)) return null;
        return t2iEngines(spec).length ? spec : null;
      }

      /* Where a new picture is made, and with which engine. */
      async function savePictureChoice(spec) {
        const engines = t2iEngines(spec);
        if (!engines.length) return;
        const defaults = ((model.preferences || {}).defaults) || {};
        const connector = spec.kind === 'local' ? null : spec.id;
        const sameService = String(defaults.connector || '') === String(connector || '');
        const current = sameService
          ? engines.filter((engine) => engine.id === defaults.engine)[0] || null
          : null;
        const change = {
          connector: connector,
          engine: (current || engines[0]).id
        };
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            defaults: change
          });
          applyPreferences(answer);
          setStatus('Saved.');
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        paint();
      }

      /* The providers the Advisor and Describe may use. */
      function providers() {
        const options = model.options || {};
        return Array.isArray(options.providers) ? options.providers : [];
      }

      /* The provider that is chosen for the Advisor or for Describe. */
      function chosenProvider(name) {
        const preferences = model.preferences || {};
        const wanted = String((preferences[name] || {}).provider || '');
        let found = providers().filter((item) => item && item.id === wanted)[0] || null;
        if (!found || !found.available) {
          /* The saved provider has no key: the Mac says which one stands
             in for it. */
          const inEffect = ((model.options || {}).in_effect || {})[name] || {};
          found = providers().filter((item) => item && item.id === inEffect.provider)[0] || null;
        }
        if (!found || !found.available) return null;
        return found;
      }

      /* The provider the Advisor or Describe uses from now on. */
      async function saveProviderChoice(name, provider) {
        const wantedModel = String(provider.default_model || '');
        const change = {provider: provider.id};
        if (wantedModel) change.model = wantedModel;
        if (name === 'advisor') change.enabled = true;
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            [name]: change
          });
          applyPreferences(answer);
          setStatus('Saved.');
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        paint();
      }

      /* ---- the steps ---- */

      function stepTitle() {
        const step = STEPS.filter((item) => item.id === model.step)[0] || STEPS[0];
        return step;
      }

      /* The line that says where the walkthrough is. */
      function paintProgress() {
        const step = stepTitle();
        progress.textContent = 'Step ' + step.id + ' of ' + STEPS.length + ' · ' + step.title;
      }

      /* A group of the screen: a name, and what is in it. */
      function groupCard(title, key) {
        const card = ui.el('section', 'card settings-group-card');
        card.setAttribute('data-testid', 'setup-group-' + key);
        const head = ui.el('div', 'settings-group-head');
        head.appendChild(ui.el('h2', 'settings-group-heading', title));
        card.appendChild(head);
        const list = ui.el('div', 'setup-group-body');
        card.appendChild(list);
        return {node: card, list: list};
      }

      /* The line that says that some services need a restart before they
         work. It is there when the operator went on without one. */
      function pendingNote() {
        if (!model.restartPending) return null;
        return ui.el('p', 'settings-note',
          'Some services will not work until this Mac starts again.');
      }

      /* The way on: the next step. */
      function continueRow(next) {
        const row = ui.el('div', 'row');
        const button = ui.button('ds-btn ds-btn--primary', 'Continue', () => goToStep(next));
        button.setAttribute('data-testid', 'setup-continue');
        row.appendChild(button);
        if (model.step > 1) {
          const back = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Back',
            () => goToStep(previousShownStep(model.step)));
          back.setAttribute('data-testid', 'setup-back');
          row.appendChild(back);
        }
        return row;
      }

      /* Step one: the welcome. */
      function welcomeStep() {
        const group = groupCard('Welcome', 'welcome');
        group.list.appendChild(ui.el('p', 'settings-note', stepTitle().hint));
        group.list.appendChild(ui.el('p', 'settings-note',
          'This walkthrough shows what this Mac can do and how to make it ' +
          'ready. You may stop at any step and come back later.'));

        const buttons = ui.el('div', 'row');
        const start = ui.button('ds-btn ds-btn--primary', 'Express setup',
          () => goToStep(nextShownStep(1)));
        start.setAttribute('data-testid', 'setup-start');
        buttons.appendChild(start);
        const alone = ui.button('ds-btn ds-btn--secondary', 'I\'ll set it up myself',
          () => setUpMyself());
        alone.setAttribute('data-testid', 'setup-myself');
        buttons.appendChild(alone);
        group.list.appendChild(buttons);

        body.appendChild(group.node);
      }

      /* Step two: the picture service of this Mac. */
      function thisMacStep() {
        const group = groupCard('This Mac', 'this-mac');
        group.list.appendChild(ui.el('p', 'settings-note', stepTitle().hint));

        const url = comfyUrl();
        const list = ui.el('div', 'definition-list');
        const line = ui.el('div', 'definition-row');
        line.appendChild(ui.el('span', 'definition-term', 'Address'));
        const cell = ui.el('span', 'definition-value');
        cell.textContent = url || 'Not known';
        line.appendChild(cell);
        list.appendChild(line);
        group.list.appendChild(list);

        const state_line = ui.el('p', 'settings-note');
        state_line.setAttribute('data-testid', 'setup-comfy-state');
        state_line.textContent = comfyOn()
          ? 'The picture service of this Mac is on.'
          : 'The picture service of this Mac is off.';
        group.list.appendChild(state_line);

        const on = comfyOn();
        const buttons = ui.el('div', 'row');
        if (!on && url) {
          /* Cloud only was chosen (maybe by mistake): one tap turns this
             Mac back on at the address it already has. */
          const useMac = ui.button('ds-btn ds-btn--primary', 'Use this Mac again',
            () => saveComfy(url).then((kept) => {
              if (kept) setStatus('The picture service of this Mac is on again.');
            }));
          useMac.setAttribute('data-testid', 'setup-comfy-use-mac');
          buttons.appendChild(useMac);
        }
        const find = ui.button(on || !url ? 'ds-btn ds-btn--primary' : 'ds-btn ds-btn--secondary',
          'Find ComfyUI', () => findComfy(), {icon: 'refresh'});
        find.setAttribute('data-testid', 'setup-comfy-find');
        buttons.appendChild(find);
        if (on) {
          const cloud = ui.button('ds-btn ds-btn--secondary', 'Cloud only',
            () => cloudOnly());
          cloud.setAttribute('data-testid', 'setup-comfy-cloud');
          buttons.appendChild(cloud);
        }
        group.list.appendChild(buttons);

        group.list.appendChild(ui.el('p', 'field-hint', on
          ? 'Cloud only means the pictures are made in the cloud and never on ' +
            'this Mac. You can switch this Mac back on here at any time.'
          : 'Cloud only is chosen: no pictures are made on this Mac. ' +
            '"Use this Mac again" turns it back on.'));

        body.appendChild(group.node);
      }

      /* Step three: the cloud services and their keys. */
      function servicesStep() {
        const group = groupCard('Services', 'services');
        group.list.appendChild(ui.el('p', 'settings-note', stepTitle().hint));

        const services = keyedServices();
        /* The services the studio may send work to are shown right away.
           The ones that are not set up, and the ones that carry a key
           without a connector of their own, wait folded. */
        const piles = splitServices(services);
        const working = piles.working;
        const waiting = piles.waiting;
        if (!services.length) {
          group.list.appendChild(ui.el('p', 'settings-note',
            'No cloud service needs a key on this Mac.'));
        } else {
          group.list.appendChild(ui.el('p', 'settings-note',
            'A key is never shown again. You may leave every one of them ' +
            'empty and use this Mac as it is.'));
          working.forEach((service) => {
            group.list.appendChild(serviceRow(service));
          });
          if (waiting.length) {
            const more = ui.el('details', 'step step--quiet');
            more.setAttribute('data-testid', 'setup-more-services');
            more.appendChild(ui.el('summary', '',
              'More services (' + waiting.length + ')'));
            const inner = ui.el('div', 'step-body');
            more.appendChild(inner);
            waiting.forEach((service) => inner.appendChild(serviceRow(service)));
            group.list.appendChild(more);
          }
        }

        body.appendChild(group.node);
      }

      /* Step four: the choices. */
      function choicesStep() {
        const group = groupCard('Choices', 'choices');
        group.list.appendChild(ui.el('p', 'settings-note', stepTitle().hint));
        const note = pendingNote();
        if (note) group.list.appendChild(note);

        /* Where a new picture is made. The row is only here when this
           Mac has the screen that makes new pictures. */
        if (state.allowsScreen('create')) {
          const pictures = groupCard('New pictures', 'new-pictures');
          const chips = ui.el('div', 'chips');
          const local = localPictureService();
          const preferences = model.preferences || {};
          const inUse = chosenPictureService();
          const chosen = inUse && inUse !== local ? inUse.id : '';
          if (local) {
            const chip = ui.button('chip', 'This Mac', () => savePictureChoice(local));
            chip.setAttribute('data-testid', 'setup-choice-local');
            if (inUse === local) chip.classList.add('is-on');
            chips.appendChild(chip);
          }
          pictureServices().forEach((spec) => {
            const chip = ui.button('chip', spec.label || spec.id,
              () => savePictureChoice(spec));
            chip.setAttribute('data-testid', 'setup-choice-' + spec.id);
            if (chosen === spec.id) chip.classList.add('is-on');
            chips.appendChild(chip);
          });
          if (!chips.childNodes.length) {
            pictures.list.appendChild(ui.el('p', 'settings-note',
              'No service on this Mac can make a picture from words yet.'));
          } else {
            pictures.list.appendChild(chips);
          }
          group.list.appendChild(pictures.node);
        }

        /* The Advisor and Describe: the cloud model they use. */
        [['advisor', 'Advisor'], ['describe', 'Describe']].forEach((entry) => {
          const name = entry[0];
          const title = entry[1];
          const group2 = groupCard(title, name);
          const providerChips = ui.el('div', 'chips');
          const inUse = chosenProvider(name);
          const wanted = inUse ? inUse.id : '';
          providers().forEach((provider) => {
            if (!provider || !provider.available) return;
            const chip = ui.button('chip', provider.label || provider.id,
              () => saveProviderChoice(name, provider));
            chip.setAttribute('data-testid', 'setup-' + name + '-' + provider.id);
            if (wanted === provider.id) chip.classList.add('is-on');
            providerChips.appendChild(chip);
          });
          if (!providerChips.childNodes.length) {
            group2.list.appendChild(ui.el('p', 'settings-note',
              'No provider has a key yet. ' + title +
              ' will not work until one does.'));
          } else {
            group2.list.appendChild(providerChips);
          }
          group.list.appendChild(group2.node);
        });

        body.appendChild(group.node);
      }

      /* Step five: what works now. */
      function whatWorksStep() {
        const group = groupCard('What works now', 'what-works');
        group.list.appendChild(ui.el('p', 'settings-note', stepTitle().hint));
        const note = pendingNote();
        if (note) group.list.appendChild(note);

        const list = ui.el('div', 'setup-results');
        const all = connectors();

        /* The rows are the ones this Mac has always shown. A row of a
           screen this Mac does not have is left out: it would promise
           something that cannot be asked for. */

        if (state.allowsScreen('create')) {
          const picture = chosenPictureService();
          list.appendChild(resultRow('picture', 'New picture',
            picture ? (picture.label || picture.id) : ''));
        }

        if (state.allowsScreen('photo-edits')) {
          const edit = serviceForJob('edit', all);
          list.appendChild(resultRow('edit', 'Edit a picture',
            edit ? (edit.label || edit.id) : ''));
        }

        if (state.allowsScreen('animate')) {
          const video = serviceForJob('video', all);
          list.appendChild(resultRow('video', 'Make a clip',
            video ? (video.label || video.id) : ''));
        }

        const advisorChoice = chosenProvider('advisor');
        const advisorPreferences = (model.preferences || {}).advisor || {};
        list.appendChild(resultRow('advisor', 'Advisor',
          advisorPreferences.enabled === false ? '' : (advisorChoice ? advisorChoice.label : ''),
          advisorPreferences.enabled === false ? 'It is off.' : ''));

        if (state.allowsScreen('describe')) {
          const describeChoice = chosenProvider('describe');
          list.appendChild(resultRow('describe', 'Describe',
            describeChoice ? describeChoice.label : ''));
        }

        if (state.allowsScreen('upscale')) {
          const upscale = serviceForJob('upscale', all);
          list.appendChild(resultRow('upscale', 'Upscale',
            upscale ? (upscale.label || upscale.id) : ''));
        }

        group.list.appendChild(list);
        body.appendChild(group.node);

        const buttons = ui.el('div', 'row');
        const done = ui.button('ds-btn ds-btn--primary', 'Finish', () => finish());
        done.setAttribute('data-testid', 'setup-finish');
        buttons.appendChild(done);
        body.appendChild(buttons);
      }

      /* One line of the last step: the job, and what may do it. */
      function resultRow(job, name, what, note) {
        const row = ui.el('div', 'setup-result');
        row.setAttribute('data-testid', 'setup-result-' + job);
        row.appendChild(ui.el('span', 'setup-result-job', name));
        row.appendChild(ui.el('span', 'setup-result-what',
          what || note || 'Nothing can do this yet.'));
        return row;
      }

      /* The restart: this Mac must start again before a change is in
         use. */
      function paintRestart() {
        if (!model.restartNeeded) return;
        const group = groupCard('Restart', 'restart');
        group.list.appendChild(ui.el('p', 'settings-note',
          'This Mac must start again before the change is in use.'));
        const buttons = ui.el('div', 'row');
        const now = ui.button('ds-btn ds-btn--primary', 'Restart now', async () => {
          /* The step is kept on the Mac before the Mac goes away: the
             walkthrough comes back to the same place. */
          const saved = await saveStep(model.step);
          if (!saved) return;
          setupSession.restartDeferred = false;
          await ui.restartMac((text) => setStatus(text));
        }, {icon: 'refresh'});
        now.setAttribute('data-testid', 'setup-restart');
        buttons.appendChild(now);
        const later = ui.button('ds-btn ds-btn--secondary', 'Continue without restarting',
          () => {
            setupSession.restartDeferred = true;
            model.restartNeeded = false;
            model.restartPending = true;
            setStatus('Some services will not work until this Mac starts again.');
            paint();
          });
        later.setAttribute('data-testid', 'setup-restart-later');
        buttons.appendChild(later);
        group.list.appendChild(buttons);
        body.appendChild(group.node);
      }

      /* ---- painting ---- */

      function paint() {
        ui.clear(body);
        paintProgress();
        if (model.step === 1) welcomeStep();
        else if (model.step === 2) thisMacStep();
        else if (model.step === 3) servicesStep();
        else if (model.step === 4) choicesStep();
        else whatWorksStep();
        /* The restart comes before the way on: the operator must know
           that this Mac is not ready yet. */
        paintRestart();
        const next = nextShownStep(model.step);
        if (next !== model.step) body.appendChild(continueRow(next));
      }

      /* What the step needs before it is painted. */
      async function loadStep() {
        /* The bootstrap says what this Mac has: the services it
           publishes and the screens it shows. */
        try {
          await state.load();
        } catch (err) {
          /* the Mac keeps what it has */
        }
        if (model.stopped) return;
        await loadPreferences();
        if (model.stopped) return;
        model.step = wantedStep();
        if (model.step > 1) {
          await loadSettings();
          if (model.stopped) return;
        }
        if (model.step === 4 || model.step === 5) {
          await loadOptions();
          if (model.stopped) return;
        }
        paint();
      }

      loadStep();

      return {
        destroy: function () {
          model.stopped = true;
        }
      };
    }
  };

  /* The parts of the walkthrough that other screens and the router ask
     for: the step of the address, and the step of the Mac. */
  StudioMac.setup = {
    stepOf: stepOf,
    clampStep: clampStep,
    resumeStep: resumeStep,
    capabilitiesOf: capabilitiesOf,
    usableConnector: usableConnector,
    comfyAnswerUsable: comfyAnswerUsable,
    usableCapability: usableCapability,
    splitServices: splitServices,
    thisMacStepSkipped: thisMacStepSkipped,
    shownSteps: shownSteps,
    shownStep: shownStep,
    nextShownStep: nextShownStep,
    previousShownStep: previousShownStep
  };
})(window);
