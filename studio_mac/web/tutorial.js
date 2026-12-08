/* Studio Mac — the first-run tutorial: one of each reusable, one step at
   a time.

   The tutorial makes nothing itself. Every step says what one reusable
   is, which one control makes it, and takes the operator to the screen
   that has that control. When the operator comes back, the Mac is asked
   what the libraries hold: a step is done when its library holds one
   more thing than it held when the tutorial started.

   Where it stopped is kept on the Mac itself, so that the tutorial may
   be picked up again after a restart. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The steps, in the order they are shown. Each one names the library
     it fills, the one control that fills it, and the screen that has
     that control. The count is the name of the library in the summary
     the Mac publishes; the last step has none, because it is done when
     a job was made. */
  const STEPS = [
    {
      id: 1,
      title: 'Saved prompt',
      count: 'prompts',
      what: 'A saved prompt is a set of words you keep. It is the quickest way to make a picture again the way you liked it.',
      control: 'New prompt',
      where: 'on the Prompts screen. Give the prompt a name and its words, then save it.',
      screen: {route: '#prompts', label: 'Prompts'},
      renders: false,
      doneText: 'Done. There is one more saved prompt.'
    },
    {
      id: 2,
      title: 'Character',
      count: 'character',
      what: 'A character is one person, kept as a picture. Every later picture may use the same person.',
      control: 'To library',
      where: 'on a picture in the Gallery. Choose Character, give it a name and save it.',
      also: {route: '#create', label: 'Make the picture in Create'},
      screen: {route: '#gallery', label: 'Gallery'},
      renders: true,
      doneText: 'Done. There is one more character.'
    },
    {
      id: 3,
      title: 'Expression',
      count: 'expression',
      what: 'An expression is the look on a face, in words. It is used again in every picture of that person.',
      control: 'Add expression',
      where: 'in the Expressions library. Give it a name and the words of the look.',
      screen: {route: '#libraries?tab=expression', label: 'Expressions'},
      renders: false,
      doneText: 'Done. There is one more expression.'
    },
    {
      id: 4,
      title: 'Pose picture',
      count: 'pose',
      what: 'A pose picture is a body in one position, kept as a picture. The pictures after it copy that position.',
      control: 'Make pose picture',
      where: 'in the Poses library. Give it a picture of a person, and the pose is made and kept.',
      screen: {route: '#libraries?tab=pose', label: 'Poses'},
      renders: true,
      doneText: 'Done. There is one more pose picture.'
    },
    {
      id: 5,
      title: 'Pose in words',
      count: 'words',
      what: 'A pose in words is a body in one position, written down. It is used when there is no pose picture.',
      control: 'Add word pose',
      where: 'in the Poses library, in the words view. Give it a name and the words of the position.',
      screen: {route: '#libraries?tab=pose&view=words', label: 'Poses in words'},
      renders: false,
      doneText: 'Done. There is one more pose in words.'
    },
    {
      id: 6,
      title: 'Outfit',
      count: 'outfit',
      what: 'An outfit is the clothes one person wears, kept as a picture.',
      control: 'To library',
      where: 'on a picture in the Gallery. Choose Outfit, give it a name and save it.',
      also: {route: '#create', label: 'Make the picture in Create'},
      screen: {route: '#gallery', label: 'Gallery'},
      renders: true,
      doneText: 'Done. There is one more outfit.'
    },
    {
      id: 7,
      title: 'Location',
      count: 'location',
      what: 'A location is a place or a background, kept as a picture.',
      control: 'To library',
      where: 'on a picture in the Gallery. Choose Location, give it a name and save it.',
      also: {route: '#create', label: 'Make the picture in Create'},
      screen: {route: '#gallery', label: 'Gallery'},
      renders: true,
      doneText: 'Done. There is one more location.'
    },
    {
      id: 8,
      title: 'The first picture',
      count: '',
      what: 'Now make one picture with everything you just made.',
      control: 'Make picture',
      where: 'on the Create screen. Pick the character, the outfit, the location, the pose and the expression you just made.',
      screen: {route: '#create', label: 'Create'},
      renders: true,
      doneText: 'Done. There is a new picture in the Gallery.'
    }
  ];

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

  /* The step of the tutorial: one of the eight. Anything else is the
     first one. */
  function clampStep(value) {
    const wanted = parseInt(value, 10);
    if (!isFinite(wanted)) return 1;
    if (wanted < 1) return 1;
    if (wanted > STEPS.length) return STEPS.length;
    return wanted;
  }

  /* The step of a number: the step itself, or the first one. */
  function stepById(id) {
    const wanted = clampStep(id);
    return STEPS.filter((item) => item.id === wanted)[0] || STEPS[0];
  }

  /* What each library holds, by the name the steps use. The Pose
     library holds two things: its pictures and its words. */
  function countsFrom(summary) {
    const counts = {};
    const items = (summary && Array.isArray(summary.items)) ? summary.items : [];
    items.forEach((entry) => {
      if (!entry || !entry.kind) return;
      counts[entry.kind] = Number(entry.count) || 0;
      if (entry.kind === 'pose') counts.words = Number(entry.word_count) || 0;
    });
    return counts;
  }

  /* Whether a step is done: the operator skipped it, or its library
     holds one more thing than it held when the tutorial started. The
     last step is done when a job was made after it began. */
  function stepDone(step, counts, baseline, skipped, jobMade) {
    if (!step) return false;
    const list = Array.isArray(skipped) ? skipped : [];
    if (list.indexOf(step.id) >= 0) return true;
    if (!step.count) return jobMade === true;
    const now = (counts || {})[step.count];
    const then = (baseline || {})[step.count];
    if (typeof now !== 'number' || typeof then !== 'number') return false;
    return now > then;
  }

  /* The moment of an ISO time, as a number. Zero when it cannot be
     read. */
  function timeOf(value) {
    const text = String(value || '');
    if (!text) return 0;
    const parsed = Date.parse(text);
    if (!isNaN(parsed)) return parsed;
    /* A time the browser cannot read is compared by its words: the
       seconds of the day are enough to tell two moments apart. */
    const trimmed = Date.parse(text.slice(0, 19) + 'Z');
    return isNaN(trimmed) ? 0 : trimmed;
  }

  /* Whether something was made after a moment. */
  function madeAfter(createdAt, since) {
    const made = timeOf(createdAt);
    if (!made) return false;
    const after = timeOf(since);
    if (!after) return true;
    return made > after;
  }

  /* The moment now, as the Mac keeps it. */
  function nowIso() {
    return new Date().toISOString();
  }

  /* ---- the services of this Mac ---------------------------------------- */

  /* A service that may be used right now: it is on, it is set up, and
     nothing says it cannot run. */
  function usableConnector(spec) {
    if (!spec) return false;
    if (spec.kind === 'browser') return false;
    if (spec.enabled === false) return false;
    /* Match the execution path: the runner accepts only a configured,
       active service. A service that is down cannot make the picture
       now, whether it is on this Mac or in the cloud. */
    if (spec.state !== 'active') return false;
    if (spec.configured !== true) return false;
    if (spec.kind === 'api' && spec.key_present === false) {
      return false;
    }
    return true;
  }

  StudioMac.screens['#tutorial'] = {
    title: 'First-run tutorial',

    mount: function (root) {
      const model = {
        stopped: false,
        step: 1,
        /* What the operator's own settings say. */
        preferences: null,
        /* What each library holds now. */
        counts: {},
        /* What each library held when the tutorial started. */
        baseline: {},
        /* The steps the operator skipped. */
        skipped: [],
        /* The moment the step on now began. */
        since: '',
        /* The newest job of this Mac: the last step waits for one. */
        newestJob: null
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'tutorial');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'First-run tutorial'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle',
        'One of each reusable, one step at a time.'));
      header.appendChild(titleBox);
      screen.appendChild(header);

      /* The line that says where the walkthrough is. */
      const progress = ui.el('p', 'setup-progress');
      progress.setAttribute('data-testid', 'tutorial-progress');
      screen.appendChild(progress);

      /* The one line that says what happened. */
      const status = ui.el('p', 'settings-note settings-status');
      status.setAttribute('role', 'status');
      status.setAttribute('data-testid', 'tutorial-status');
      screen.appendChild(status);

      const body = ui.el('div', 'setup-body');
      screen.appendChild(body);
      root.appendChild(screen);
      /* The step is read before it is painted: the words of the Mac are
         here first. */
      body.appendChild(ui.skeletons(2));

      function setStatus(text) {
        if (!status) return;
        status.textContent = text || '';
      }

      /* ---- the tutorial of this Mac ---- */

      /* What the Mac holds for the operator. */
      async function loadPreferences() {
        try {
          const answer = await state.loadPreferences();
          if (model.stopped) return null;
          model.preferences = answer || null;
          readTutorial();
          return model.preferences;
        } catch (err) {
          if (!model.stopped) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
          return null;
        }
      }

      /* The tutorial of this Mac: what it holds. */
      function readTutorial() {
        const preferences = model.preferences || {};
        const tutorial = preferences.tutorial || {};
        model.baseline = (tutorial.baseline && typeof tutorial.baseline === 'object')
          ? tutorial.baseline : {};
        model.skipped = Array.isArray(tutorial.skipped) ? tutorial.skipped : [];
        model.since = String(tutorial.since || '');
        return tutorial;
      }

      /* What each library holds right now. */
      async function loadCounts() {
        try {
          const answer = await StudioMac.api.get('/api/libraries/summary');
          if (model.stopped) return null;
          model.counts = countsFrom(answer);
          return model.counts;
        } catch (err) {
          if (!model.stopped) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
          return null;
        }
      }

      /* The newest job of this Mac: the last step waits for one. */
      async function loadNewestJob() {
        try {
          const answer = await StudioMac.api.get('/api/jobs?limit=1');
          if (model.stopped) return null;
          const items = (answer && Array.isArray(answer.items)) ? answer.items : [];
          model.newestJob = items.length ? items[0] : null;
          return model.newestJob;
        } catch (err) {
          if (!model.stopped) {
            setStatus(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
          return null;
        }
      }

      /* The preferences of the operator, after a change. */
      function applyPreferences(answer) {
        model.preferences = answer || model.preferences;
        state.setPreferences(answer);
        readTutorial();
      }

      /* One change of the tutorial, kept on the Mac. */
      async function saveTutorial(patch) {
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            tutorial: patch
          });
          applyPreferences(answer);
          setStatus('');
          return true;
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return false;
        }
      }

      /* ---- the way through ---- */

      /* Whether the last step is done: a job was made after the step
         began. */
      function jobMade() {
        if (!model.newestJob) return false;
        return madeAfter(model.newestJob.created_at, model.since);
      }

      /* Whether a step is done. */
      function isDone(step) {
        return stepDone(step, model.counts, model.baseline, model.skipped,
          jobMade());
      }

      /* The step that is on now: the one the address names, or the first
         one that is not done from the step the Mac kept. The step the
         Mac kept is a floor: a step the operator skipped does not come
         back, and a step that was done does not hold the tutorial. */
      function wantedStep() {
        const named = stepOf(global.location.hash);
        if (named) return clampStep(named);
        const tutorial = (model.preferences || {}).tutorial || {};
        const stored = clampStep(tutorial.current_step);
        for (let index = 0; index < STEPS.length; index += 1) {
          const step = STEPS[index];
          if (step.id < stored) continue;
          if (!isDone(step)) return step.id;
        }
        /* Everything from the step the Mac kept is done: the last step
           says so. */
        return STEPS[STEPS.length - 1].id;
      }

      /* The tutorial starts once: the counts of the libraries are kept
         as they are now, so that a thing that was already there is not
         counted as work. */
      async function startTutorial() {
        const tutorial = (model.preferences || {}).tutorial || {};
        const baseline = tutorial.baseline || {};
        if (Object.keys(baseline).length) return true;
        /* The tutorial has not run on this Mac yet: it starts now, and
           it is not done any more. */
        const counts = {};
        Object.keys(model.counts).forEach((name) => {
          counts[name] = model.counts[name];
        });
        return saveTutorial({done: false, baseline: counts, since: nowIso()});
      }

      /* The moment the step on now began. It is written when the step
         changes, so that the last step knows which jobs are new. */
      async function touchSince() {
        const tutorial = (model.preferences || {}).tutorial || {};
        const wanted = model.step;
        if (Number(tutorial.current_step) === wanted && String(tutorial.since || '')) {
          return true;
        }
        return saveTutorial({current_step: wanted, since: nowIso()});
      }

      /* The way on: the next step. */
      async function nextStep() {
        if (model.step >= STEPS.length) {
          await finish();
          return;
        }
        StudioMac.router.go('#tutorial?step=' + (model.step + 1));
      }

      /* The way back: the step before this one. */
      function backStep() {
        if (model.step <= 1) return;
        StudioMac.router.go('#tutorial?step=' + (model.step - 1));
      }

      /* The operator does not want this step: it is remembered, so that
         it does not come back. */
      async function skipStep() {
        const skipped = model.skipped.slice();
        if (skipped.indexOf(model.step) < 0) skipped.push(model.step);
        const saved = await saveTutorial({skipped: skipped});
        if (!saved) return;
        if (model.step >= STEPS.length) {
          await finish();
          return;
        }
        StudioMac.router.go('#tutorial?step=' + (model.step + 1));
      }

      /* The tutorial is over: the Mac is told so. */
      async function finish() {
        const saved = await saveTutorial({done: true});
        if (!saved) return;
        ui.toast('The tutorial is finished. Everything you made is in the libraries.');
        StudioMac.router.go('#create');
      }

      /* The screen that has the one control. */
      function openScreen(step) {
        if (!step || !step.screen) return;
        StudioMac.router.go(step.screen.route);
      }

      /* ---- the step ---- */

      /* The connectors of this Mac, as the registry publishes them. */
      function connectors() {
        return state.connectors();
      }

      /* The engines of one service that may make a picture from words. */
      function t2iEngines(spec) {
        if (!spec || !Array.isArray(spec.capabilities)) return [];
        const found = [];
        spec.capabilities.forEach((capability) => {
          if (!capability || capability.id !== 't2i') return;
          const engines = Array.isArray(capability.engines) ? capability.engines : [];
          engines.forEach((engine) => {
            if (engine && engine.proven !== false && !engine.unavailable_reason) {
              found.push(engine);
            }
          });
        });
        return found;
      }

      /* The services that may make a new picture from words. */
      function pictureServices() {
        return connectors().filter((spec) => {
          if (!spec || spec.kind === 'local') return false;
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
        if (wanted) {
          const spec = connectors().filter((item) => item && item.id === wanted)[0] || null;
          if (spec && usableConnector(spec) && t2iEngines(spec).length) return spec;
        }
        /* The saved service cannot make a picture now: this Mac when it
           can, else the first cloud service, as Create does. */
        return localPictureService() || pictureServices()[0] || null;
      }

      /* Where the pictures run now, and what they cost. */
      function costNote() {
        const spec = chosenPictureService();
        if (!spec) {
          return 'Nothing on ' + StudioMac.wording.this() +
            ' can make a picture yet. This step may be skipped.';
        }
        if (spec.kind === 'local') {
          return 'Pictures run on ' + StudioMac.wording.this() + '. They are free.';
        }
        return 'Pictures run with ' + (spec.label || spec.id) +
          '. It costs money per picture.';
      }

      /* The line that says where the walkthrough is. */
      function paintProgress() {
        const step = stepById(model.step);
        progress.textContent = 'Step ' + step.id + ' of ' + STEPS.length +
          ' · ' + step.title;
      }

      /* The one card of the step: what the reusable is, the one control
         that makes it, and the way on. */
      function stepCard(step) {
        const card = ui.el('section', 'card settings-group-card tutorial-step');
        card.setAttribute('data-testid', 'tutorial-step');

        const head = ui.el('div', 'settings-group-head');
        head.appendChild(ui.el('h2', 'settings-group-heading', step.title));
        card.appendChild(head);

        const list = ui.el('div', 'setup-group-body');
        card.appendChild(list);

        /* What the reusable is. */
        list.appendChild(ui.el('p', 'settings-note', step.what));

        /* The one control that makes it, and where it is. */
        const control = ui.el('p', 'settings-note');
        control.appendChild(ui.el('strong', '', step.control));
        control.appendChild(document.createTextNode(' — ' + step.where));
        list.appendChild(control);

        /* The step is done elsewhere: the operator comes back here. */
        list.appendChild(ui.el('p', 'settings-note',
          'Do that, then come back here: with the back gesture, or from Settings.'));

        /* The picture that is kept is made somewhere else: the link
           takes the operator there first. */
        if (step.also) {
          const link = ui.el('a', 'tutorial-link', step.also.label);
          link.href = step.also.route;
          link.setAttribute('data-testid', 'tutorial-also');
          list.appendChild(link);
        }

        /* Where the pictures run, and what they cost. */
        if (step.renders) {
          const note = ui.el('p', 'settings-note');
          note.setAttribute('data-testid', 'tutorial-cost');
          note.textContent = costNote();
          list.appendChild(note);
        }

        /* Whether the step is done. */
        const done = isDone(step);
        const skipped = model.skipped.indexOf(step.id) >= 0;
        const stateLine = ui.el('p', 'settings-note');
        stateLine.setAttribute('data-testid', 'tutorial-state');
        stateLine.textContent = skipped ? 'Skipped.'
          : (done ? step.doneText : 'Not done yet.');
        list.appendChild(stateLine);

        /* The way on. */
        const row = ui.el('div', 'row');
        if (done) {
          const next = ui.button('ds-btn ds-btn--primary',
            (model.step >= STEPS.length ? 'Finish' : 'Next step'),
            () => nextStep());
          next.setAttribute('data-testid', 'tutorial-next');
          row.appendChild(next);
        }
        const open = ui.button('ds-btn ds-btn--' + (done ? 'secondary' : 'primary'),
          'Open ' + step.screen.label, () => openScreen(step));
        open.setAttribute('data-testid', 'tutorial-open');
        row.appendChild(open);
        const skip = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Skip this step',
          () => skipStep());
        skip.setAttribute('data-testid', 'tutorial-skip');
        row.appendChild(skip);
        if (model.step > 1) {
          const back = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Back',
            () => backStep());
          back.setAttribute('data-testid', 'tutorial-back');
          row.appendChild(back);
        }
        list.appendChild(row);
        return card;
      }

      /* ---- painting ---- */

      function paint() {
        ui.clear(body);
        paintProgress();
        const tutorial = (model.preferences || {}).tutorial || {};
        if (tutorial.done === true) {
          body.appendChild(ui.el('p', 'settings-note',
            'This tutorial is done. Settings may start it again.'));
        }
        body.appendChild(stepCard(stepById(model.step)));
      }

      /* What the step needs before it is painted. */
      async function loadStep() {
        await loadPreferences();
        if (model.stopped) return;
        /* The registry says where the pictures may run. */
        try {
          await state.load();
        } catch (err) {
          /* The studio opens as it always does: the cost of a step is
             then not known, and the step says so. */
        }
        if (model.stopped) return;
        await loadCounts();
        if (model.stopped) return;
        await loadNewestJob();
        if (model.stopped) return;
        await startTutorial();
        if (model.stopped) return;
        model.step = wantedStep();
        await touchSince();
        if (model.stopped) return;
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

  /* The parts of the tutorial that other screens and the tests ask
     for: the step of the address, the counts of the libraries and what
     a step needs to be done. */
  StudioMac.tutorial = {
    STEPS: STEPS,
    stepOf: stepOf,
    clampStep: clampStep,
    stepById: stepById,
    countsFrom: countsFrom,
    stepDone: stepDone,
    timeOf: timeOf,
    madeAfter: madeAfter,
    usableConnector: usableConnector
  };
})(window);
