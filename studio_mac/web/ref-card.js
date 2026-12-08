/* Studio Mac — the reference card: one picture of a person, in several
   poses, on one sheet.
   The standards say how a sheet is built. This screen picks a picture, a
   standard and the speed setting, then watches the card while it is made. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* How often the screen asks how far the card has come. */
  const POLL_MS = 5000;

  /* Where a card may be drawn. The service that keeps the pictures on
     this Mac comes first. The cloud services come after it, in the order
     the Mac published them. */
  const CARD_RUN_ON_FIRST = ['local_comfy'];

  /* The service of this Mac: a card in one picture is drawn here, with
     the sheet of poses and the LoRA that goes with it. */
  const THIS_MAC = 'local_comfy';
  const RUN_ON_KEY = 'studio-mac.refcard.run-on';

  /* Whether a service may draw a card: it is on, it is set up, and it
     may edit a picture. */
  function mayDraw(spec) {
    if (!spec || !spec.id) return false;
    if (spec.state !== undefined && spec.state !== null && spec.state !== 'active') return false;
    if (spec.configured !== undefined && spec.configured !== null && spec.configured !== true) return false;
    if (Array.isArray(spec.capabilities)) {
      return spec.capabilities.some((one) => one && one.id === 'edit');
    }
    return true;
  }

  /* The services that may draw a card, in the order they are offered. */
  function runOnChoices(specs) {
    const list = (specs || []).filter(mayDraw);
    const rank = (spec) => {
      const at = CARD_RUN_ON_FIRST.indexOf(spec.id);
      return at < 0 ? CARD_RUN_ON_FIRST.length : at;
    };
    const ordered = list.slice().sort((one, other) => rank(one) - rank(other));
    return ordered.map((spec) => ({id: spec.id, label: spec.label || spec.id, spec: spec}));
  }

  /* The choice that holds: the one kept, while it is still offered;
     otherwise the first one. */
  function runOnChoice(choices, kept) {
    const list = choices || [];
    const found = list.filter((item) => item.id === kept)[0];
    return found || list[0] || null;
  }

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

  /* The services that may draw a card: on, set up, and publishing the
     edit of a picture. The in-page tools are not services. */
  function eligibleCardSpecs(world) {
    return worldConnectors(world).filter((spec) => spec &&
      spec.kind !== 'browser' && spec.state === 'active' &&
      spec.configured === true && capabilityOf(spec, 'edit'));
  }

  /* The engine a card is drawn with on one service: the one the service
     names, or the first one it offers. */
  function cardEngineOf(spec) {
    const capability = capabilityOf(spec, 'edit');
    const engines = capability && Array.isArray(capability.engines)
      ? capability.engines : [];
    const named = engines.filter((engine) => engine && engine.id === 'edit')[0];
    return named || engines[0] || null;
  }

  /* What a card costs on a service that charges for every picture: the
     price of one picture, and the number of pictures the card makes.
     The registry knows the price of the model of now; a service that
     says nothing of the kind keeps its own words. */
  function cardCost(spec, n) {
    const count = Number(n) || 0;
    const engine = cardEngineOf(spec);
    const options = {
      capability: 'edit',
      engineId: engine ? engine.id : '',
      subject: 'picture'
    };
    const said = ui.costFor(spec, Object.assign({}, options, {count: count}));
    const unit = ui.costFor(spec, Object.assign({}, options, {count: 1}));
    /* A bare price is the registry's own; words are a price only when
       they say "per picture" ("counted as $0" is not a price). */
    const found = String(unit).match(/^\$([\d.]+)$/) ||
      String(unit).match(/\$\s*(\d+(?:\.\d+)?)\s*per picture/i);
    if (!found) return count + ' pictures × Unknown per picture';
    const price = Number(found[1]);
    const total = String(said).match(/≈\s*\$([\d.]+)/);
    const sum = total ? Number(total[1]) : price * count;
    return count + ' pictures × $' + found[1] + ' ≈ $' + sum.toFixed(2);
  }

  function readRunOn() {
    try {
      return global.sessionStorage.getItem(RUN_ON_KEY) || '';
    } catch (err) {
      return '';
    }
  }

  function keepRunOn(id) {
    try {
      global.sessionStorage.setItem(RUN_ON_KEY, String(id || ''));
    } catch (err) {
      /* private mode: the choice is only for this page */
    }
  }

  /* The longest the screen waits before it asks again, when the Mac stops
     answering. */
  const MAX_BACKOFF = 30000;

  /* The ways a card may be made, and what they are called here. */
  const MODES = [
    {value: 'per_pose', label: 'One per pose (best)'},
    {value: 'single', label: 'Fast: one picture'}
  ];

  /* The layouts a standard may use, and how many poses each one holds. */
  const LAYOUTS = [
    {value: '2x2', label: '2×2 (4 poses)', cells: 4},
    {value: '3x3', label: '3×3 (9 poses)', cells: 9}
  ];

  /* The layouts of a card made from pose pictures: the panels across and
     the panels down. The layout follows the number of poses, and the
     first layout that holds them all is the one that is used. */
  const POSE_LAYOUTS = [
    {value: '2x1', label: '2×1 (2 poses)'},
    {value: '2x2', label: '2×2 (4 poses)'},
    {value: '3x2', label: '3×2 (6 poses)'},
    {value: '3x3', label: '3×3 (9 poses)'}
  ];

  /* The fewest pose pictures a card may be made from, and the most. */
  const MIN_CARD_POSES = 2;
  const MAX_CARD_POSES = 9;

  function cellCount(layout) {
    const found = LAYOUTS.filter((entry) => entry.value === layout)[0];
    return found ? found.cells : 4;
  }

  function modeLabel(mode) {
    const found = MODES.filter((entry) => entry.value === mode)[0];
    return found ? found.label : mode;
  }

  function layoutLabel(layout) {
    const found = LAYOUTS.filter((entry) => entry.value === layout)[0];
    return found ? found.label : layout;
  }

  /* Grow or shrink a list of poses to the number the layout asks for. */
  function resizeCells(cells, wanted) {
    while (cells.length > wanted) {
      cells.pop();
    }
    while (cells.length < wanted) {
      cells.push({label: '', prompt: ''});
    }
    return cells;
  }

  /* The Advisor button stays hidden until the Mac has said it is on. */
  function advisorOn(preferences) {
    const stored = (preferences && preferences.advisor) || null;
    return !!stored && stored.enabled !== false;
  }

  /* The ways a card may be made: one pose at a time, the whole card in
     one picture, a card of the pose pictures of the operator, and the
     sheet of one picture. The sheet of one picture is drawn by this Mac:
     the sheet of poses and its LoRA are here, and nowhere else. */
  const CARD_VARIANTS = [
    {
      mode: 'card',
      choice: 'per_pose',
      capability: 'edit',
      inputs: {required: ['reference_image'], optional: []}
    },
    {
      mode: 'card',
      choice: 'single',
      capability: 'edit',
      inputs: {required: ['reference_image'], optional: []}
    },
    {
      mode: 'card',
      choice: 'pose',
      capability: 'edit',
      inputs: {required: ['reference_image'], optional: ['reference_images']}
    },
    {
      mode: 'card',
      choice: 'sheet',
      capability: 'edit',
      only: [THIS_MAC],
      inputs: {required: ['reference_image'], optional: ['reference_images']}
    }
  ];

  /* What this screen would offer right now: the services that may draw a
     card, and the engine the card is drawn with. A card in one picture
     is drawn by this Mac alone. */
  function offers(world) {
    const list = [];
    const specs = eligibleCardSpecs(world);
    const ordinary = runOnChoices(specs);
    const here = runOnChoices(specs.filter((spec) => spec && spec.id === THIS_MAC));
    CARD_VARIANTS.forEach((variant) => {
      const services = variant.choice === 'sheet' ? here : ordinary;
      services.forEach((choice) => {
        const engine = cardEngineOf(choice.spec);
        list.push({
          screen: '#ref-card',
          mode: variant.mode,
          choice: variant.choice,
          connectorId: choice.id,
          capability: 'edit',
          engineId: engine ? engine.id : null,
          usable: Boolean(engine) && state.engineUsable(engine)
        });
      });
    });
    return list;
  }

  StudioMac.screens['#ref-card'] = {
    title: 'Reference card',

    /* What this screen is: it draws one person in several poses, on one
       sheet. An ordinary card may be drawn by any service that may edit
       a picture; a card in one picture is drawn by this Mac. */
    contract: {
      variants: CARD_VARIANTS.slice()
    },

    /* The services this screen would offer right now, and the engines
       they draw with. */
    offers: offers,

    mount: function (root) {
      const model = {
        runOn: readRunOn(),
        source: null,
        standards: [],
        standardId: null,
        /* A card may be made from pose pictures instead of from a named
           template: the pose pictures are the panels of the sheet, in the
           order they stand on it. */
        poses: [],
        poseMode: false,
        /* A card may also be made in one picture: a sheet of skeletons is
           the guide, and the model draws the whole sheet at once. */
        sheetMode: false,
        sheet: null,
        sheetWords: '',
        sheetWordsInput: null,
        sheetInfo: null,
        speedLora: false,
        speedLoraTouched: false,
        cardId: null,
        progress: null,
        resultUrl: '',
        timer: null,
        stopped: false,
        startedAt: 0,
        lost: false,
        delay: POLL_MS,
        estimate: null,
        estimateKey: '',
        estimateFailed: false,
        submitting: false
      };

      /* The timer of the estimate. */
      let estimateTimer = null;

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'ref-card');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Reference card'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', 'One picture of a person, in several poses, on one sheet.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('reference-cards'));
      const options = ui.optionsPanel({
        testid: 'ref-card-options',
        closeTestid: 'ref-card-options-close',
        paint: () => paint()
      });
      header.appendChild(options.gear);
      screen.appendChild(header);

      const body = ui.el('div');
      body.style.display = 'flex';
      body.style.flexDirection = 'column';
      body.style.gap = 'var(--studio-space-4)';
      screen.appendChild(body);

      root.appendChild(screen);

      /* ---- the state the screen shows ------------------------------------ */

      function currentStandard() {
        const found = model.standards.filter(
          (item) => item.standard_id === model.standardId
        );
        return found.length ? found[0] : null;
      }

      /* How many poses the card holds: the cells of the template, or the
         pose pictures that were picked. A card made in one picture holds
         one render: the whole sheet. */
      function poseCount() {
        if (model.sheetMode) return 1;
        if (model.poseMode) return model.poses.length;
        const standard = currentStandard();
        if (!standard) return 0;
        return standard.mode === 'single' ? 1 : standard.cells.length;
      }

      /* The name of the pose that is being made, for the line that says
         how far the card has come. */
      function poseLabel(index) {
        if (model.poseMode) {
          const pose = model.poses[index];
          return pose ? pose.name : 'working';
        }
        const standard = currentStandard();
        const cell = (standard && standard.cells[index]) ? standard.cells[index] : null;
        return cell ? cell.label : 'working';
      }

      /* How long the whole card takes: the number that sits beside the
         Make card button. */
      function estimateText() {
        if (!poseCount()) return '';
        if (!model.estimate) {
          return model.estimateFailed ? 'How long this takes is not known yet.'
            : 'Working out how long this takes…';
        }
        const low = model.estimate.low_s;
        const high = model.estimate.high_s;
        const standard = currentStandard();
        if (model.sheetMode) {
          return StudioMac.fmt.range(low, high);
        }
        if (standard && standard.mode === 'single' && !model.poseMode) {
          return StudioMac.fmt.range(low, high);
        }
        const count = poseCount();
        return StudioMac.fmt.range(count * low, count * high);
      }

      /* How long one pose takes: a short second line under the choices. */
      /* The services this Mac can draw a card on right now. */
      function cardChoices() {
        return runOnChoices(eligibleCardSpecs());
      }

      /* Where the card is drawn now. A card in one picture is always
         drawn on this Mac. */
      function currentRunOn() {
        return runOnChoice(cardChoices(), model.runOn);
      }

      /* The service of this Mac: the one that draws the sheet of poses. */
      function thisMacSpec() {
        const found = cardChoices().filter((choice) => choice.id === THIS_MAC)[0];
        return found ? found.spec : null;
      }

      /* The engine card: the engine that draws the card, the service it
         runs on and what the card costs. It is the first thing in the
         form, so that the operator knows what makes the card before they
         fill it in. Its Change opens the options of this screen, where
         the service is chosen.

         A card in one picture is drawn on this Mac: the card says so, and
         it has no Change, because there is nothing to change. */
      function paintEngineCard() {
        const chosen = currentRunOn();
        const spec = model.sheetMode ? thisMacSpec() : (chosen || {}).spec;
        const engine = spec ? cardEngineOf(spec) : null;
        const card = ui.engineCard({
          testid: 'ref-card-engine',
          name: engine ? (engine.label || engine.id) : 'No service ready',
          where: engineCardWhere(spec),
          onChange: model.sheetMode ? null : () => options.open(),
          changeTestid: 'ref-card-engine-change'
        });
        return card.root;
      }

      /* The second line of the card: the service the card is drawn on, and
         what it costs. A service that keeps the pictures here costs
         nothing; one that takes them away has a price. */
      function engineCardWhere(spec) {
        const chosen = currentRunOn();
        const service = model.sheetMode
          ? StudioMac.wording.This()
          : ((chosen && chosen.label) || StudioMac.wording.This());
        /* A card in one picture is drawn on this Mac, and it costs
           nothing. */
        if (model.sheetMode) {
          return spec ? service + ' · Free' : service;
        }
        const capability = spec ? capabilityOf(spec, 'edit') : null;
        if (capability && capability.free === true) return service + ' · Free';
        /* The card does not know how many pictures it makes yet: it says
           the service alone until it does. */
        const count = poseCount();
        if (!count) return service;
        const cost = (spec && ui.needsConsent(spec)) ? cardCost(spec, count) : '';
        return cost ? service + ' · ' + cost : service;
      }

      function estimatePerPose() {
        if (!model.estimate) return '';
        if (model.sheetMode) return '';
        const standard = currentStandard();
        if (standard && standard.mode === 'single' && !model.poseMode) return '';
        return StudioMac.fmt.rangeWords(model.estimate.low_s, model.estimate.high_s) +
          ' per pose.';
      }

      /* The estimate of one pose: a pose is an edit with one picture. It is
         asked for again when the speed setting changes. */
      function scheduleEstimate() {
        if (model.stopped) return;
        const key = estimateKeyOf();
        if (key === model.estimateKey) return;
        if (estimateTimer) global.clearTimeout(estimateTimer);
        estimateTimer = global.setTimeout(refreshEstimate, 300);
      }

      /* The kind of render the estimate is about: a card made in one
         picture carries two pictures, the sheet of poses and the person. */
      function estimateKeyOf() {
        const speed = model.speedLora ? '1' : '0';
        const pictures = model.sheetMode ? '2' : '1';
        const where = model.sheetMode ? '' : ((currentRunOn() || {}).id || '');
        return speed + pictures + where;
      }

      async function refreshEstimate() {
        estimateTimer = null;
        if (model.stopped) return;
        model.estimateKey = estimateKeyOf();
        const where = model.sheetMode ? null : currentRunOn();
        const value = await StudioMac.api.estimate({
          connectorId: where ? where.id : undefined,
          engineId: 'edit',
          capability: 'edit',
          refs: model.sheetMode ? 2 : 1,
          speedLora: model.speedLora
        });
        if (model.stopped) return;
        model.estimate = value;
        /* The Mac did not answer: the estimate is asked for again the next
           time something changes. */
        model.estimateFailed = !value;
        if (!value) model.estimateKey = '';
        paint();
      }

      function progressText() {
        const progress = model.progress;
        if (!progress) return '';
        if (progress.state === 'completed') return 'The card is ready.';
        if (progress.state === 'failed') {
          return (progress.error && progress.error.message)
            ? progress.error.message
            : 'The card could not be made.';
        }
        if (progress.state === 'cancelled') return 'The card was stopped.';
        const parts = [];
        const place = StudioMac.fmt.ordinal(progress.queue_position);
        if (place) {
          /* The card waits for its turn: the queue says where it stands. */
          parts.push('Waiting · ' + place + ' in line');
          const eta = StudioMac.fmt.eta(progress.eta_s);
          if (eta) parts.push(eta);
          parts.push('Pose ' + (progress.done + 1) + ' of ' + progress.total);
          return parts.join(' · ');
        }
        const standard = currentStandard();
        const cell = (standard && standard.cells[progress.done])
          ? standard.cells[progress.done]
          : null;
        if (progress.state === 'composing') {
          parts.push('Laying the poses out…');
        } else if (model.sheetMode) {
          parts.push('Drawing the sheet…');
        } else {
          parts.push('Pose ' + (progress.done + 1) + ' of ' + progress.total + ': ' +
            (model.poseMode ? poseLabel(progress.done)
              : (cell ? cell.label : 'working')) + '…');
        }
        parts.push(StudioMac.fmt.clock(elapsedSeconds()));
        const left = progress.remaining_s;
        if (typeof left === 'number' && left > 0) {
          parts.push('about ' + StudioMac.fmt.minutes(left) + ' left');
        }
        return parts.join(' · ');
      }

      /* How long the card has been going on. */
      function elapsedSeconds() {
        if (!model.startedAt) return 0;
        return Math.max(0, Math.floor((Date.now() - model.startedAt) / 1000));
      }

      /* Whether the card is still being made. */
      function isRunning() {
        const progress = model.progress;
        if (!progress) return false;
        return progress.state === 'queued' ||
          progress.state === 'running' ||
          progress.state === 'composing';
      }

      /* ---- the screen ---------------------------------------------------- */

      function paint() {
        ui.clear(body);
        const optionsHost = options.host();
        if (optionsHost) ui.clear(optionsHost);

        /* The engine card stands at the top of the form: what makes the
           card is said before the card is filled in. */
        body.appendChild(paintEngineCard());

        /* The picture the card is made from. */
        const sourceCard = ui.el('div', 'card');
        sourceCard.appendChild(ui.el('div', 'field-label', 'The picture'));
        if (model.source) {
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = model.source.url;
          image.alt = 'The picture the card is made from';
          preview.appendChild(image);
          sourceCard.appendChild(preview);
        } else {
          sourceCard.appendChild(ui.el('div', 'field-hint', 'No picture chosen yet.'));
        }
        /* Where the picture comes from: the same three tiles every
           screen uses. */
        const sourceRow = ui.sourcePicker({
          kind: 'picture',
          testid: 'refcard',
          onGallery: () => chooseFromGallery(),
          onLibrary: () => chooseFromLibrary(),
          onUpload: () => uploadSource()
        });
        sourceRow.setAttribute('data-agent-control', 'picture');
        sourceCard.appendChild(sourceRow);
        body.appendChild(sourceCard);

        /* The standard: which sheet to build, and what is in it. A card
           may also be made from pose pictures: the pictures stand on the
           sheet in the order they were picked, and the layout follows how
           many there are. */
        const standardCard = ui.el('div', 'card');
        standardCard.appendChild(ui.el('div', 'field-label', 'Standard'));
        const chips = ui.el('div', 'chips');
        chips.setAttribute('data-testid', 'refcard-standard-list');
        chips.setAttribute('data-agent-control', 'template');
        model.standards.forEach((entry) => {
          const chip = ui.button('chip', entry.name, () => {
            model.standardId = entry.standard_id;
            model.poseMode = false;
            model.sheetMode = false;
            paint();
            scheduleEstimate();
          });
          chip.setAttribute('data-testid', 'refcard-standard');
          chip.setAttribute('data-standard-id', entry.standard_id);
          if (!model.poseMode && !model.sheetMode &&
              entry.standard_id === model.standardId) {
            chip.classList.add('is-on');
          }
          chips.appendChild(chip);
        });
        standardCard.appendChild(chips);

        const fromPoses = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'From pose pictures', () => {
            model.poseMode = true;
            model.sheetMode = false;
            paint();
            scheduleEstimate();
          }, {icon: 'create'});
        fromPoses.setAttribute('data-testid', 'refcard-from-poses');
        if (model.poseMode) fromPoses.classList.add('is-on');
        /* The third way: the whole sheet is drawn in one render. */
        const onePicture = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'One picture (sheet)', () => {
            model.sheetMode = true;
            model.poseMode = false;
            paint();
            refreshSheetInfo();
            scheduleEstimate();
          }, {icon: 'image'});
        onePicture.setAttribute('data-testid', 'refcard-one-picture');
        if (model.sheetMode) onePicture.classList.add('is-on');
        const sheetReady = !model.sheetInfo || model.sheetInfo.available;
        if (!sheetReady) {
          onePicture.disabled = true;
          onePicture.setAttribute('title', model.sheetInfo.reason || '');
        }
        const posesRow = ui.el('div', 'row');
        posesRow.appendChild(fromPoses);
        posesRow.appendChild(onePicture);
        standardCard.appendChild(posesRow);
        if (!sheetReady && model.sheetInfo.reason) {
          standardCard.appendChild(ui.el('div', 'field-hint',
            model.sheetInfo.reason));
        }

        const standard = currentStandard();
        if (model.sheetMode) {
          standardCard.appendChild(sheetPanel());
        } else if (model.poseMode) {
          const choose = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
            'Choose pose pictures', () => choosePosePictures(), {icon: 'image'});
          choose.setAttribute('data-testid', 'refcard-choose-poses');
          const chooseRow = ui.el('div', 'row');
          chooseRow.appendChild(choose);
          standardCard.appendChild(chooseRow);
          if (model.poses.length) {
            standardCard.appendChild(ui.el('div', 'field-hint',
              model.poses.length + ' pose pictures · ' + poseLayoutLabel()));
            if (model.poses.length > MAX_CARD_POSES) {
              standardCard.appendChild(ui.el('div', 'field-hint',
                'A card holds at most nine pose pictures.'));
            }
            standardCard.appendChild(poseGrid());
          } else {
            standardCard.appendChild(ui.el('div', 'field-hint',
              'No pose pictures yet. The person of the card is drawn in ' +
              'the pose of each one.'));
          }
        } else if (standard) {
          standardCard.appendChild(ui.el('div', 'field-hint',
            layoutLabel(standard.layout) + ' · ' + modeLabel(standard.mode)));
          standardCard.appendChild(gridOf(standard.cells, standard.layout));
        } else {
          standardCard.appendChild(ui.el('div', 'field-hint', 'No standard yet.'));
        }
        const moreOptions = ui.el('div');
        const choices = cardChoices();
        const chosen = currentRunOn();
        const groups = [{title: 'Template', node: standardCard,
          testid: 'refcard-template-options'}];
        /* Where the card is drawn: shown only when there is a choice. A
           card in one picture is drawn on this Mac. */
        if (choices.length >= 2 && !model.sheetMode) {
          const row = ui.el('div', 'chips');
          row.setAttribute('data-testid', 'refcard-run-on');
          row.setAttribute('data-agent-control', 'service');
          choices.forEach((choice) => {
            const chip = ui.button('chip', choice.label, () => {
              model.runOn = choice.id;
              keepRunOn(choice.id);
              model.estimateKey = '';
              scheduleEstimate();
              paint();
            });
            chip.setAttribute('data-option-id', choice.id);
            if (chosen && chosen.id === choice.id) chip.classList.add('is-on');
            row.appendChild(chip);
          });
          groups.unshift({title: 'Run on', node: row, testid: 'refcard-options-run-on'});
        }
        if (optionsHost) {
          optionsHost.appendChild(ui.pictureOptions({
            groups: groups,
            more: [moreOptions],
            moreTestid: 'refcard-options-more',
            summary: [
              {label: 'Runs on', value: chosen && !model.sheetMode
                ? chosen.label : StudioMac.wording.This()},
              {label: 'Privacy', value: chosen && !model.sheetMode && chosen.id !== 'local_comfy'
                ? ui.privacyOf(chosen.spec) : 'Stays on this device'},
              {label: 'Time', value: estimatePerPose() || estimateText(),
                testid: 'refcard-estimate-pose'}
            ]
          }));
        }

        /* The picture options: the fast mode waits under "More", and the
           time the card takes stays visible. It is the same helper the
           other screens that make a picture use. */
        const loraRow = ui.el('label', 'switch-row');
        const loraLabel = ui.el('span', 'switch-row-label', 'Fast mode');
        loraLabel.setAttribute('title', 'Fast mode is about 3x quicker.');
        loraRow.appendChild(loraLabel);
        const loraBox = ui.el('input');
        loraBox.type = 'checkbox';
        loraBox.checked = model.speedLora === true;
        loraBox.setAttribute('data-testid', 'refcard-speed-lora');
        loraBox.addEventListener('change', () => {
          model.speedLora = loraBox.checked;
          model.speedLoraTouched = true;
          paint();
          scheduleEstimate();
        });
        loraRow.appendChild(loraBox);
        /* Fast mode is a rarely changed template option. A card made in
           one picture is always drawn in the fast steps. */
        if (optionsHost && !model.sheetMode) {
          moreOptions.appendChild(loraRow);
        }

        /* The action: a bar that sticks to the bottom of the view, with
           the pose templates beside it and the time it takes next to the
           button. */
        const running = isRunning();
        const actions = ui.el('div', 'create-bar');
        /* The layout of the card: the one button that had no words of its
           own now says what it is. */
        const standardsButton = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Layout', () => openStandards(), {icon: 'grid'});
        standardsButton.setAttribute('data-testid', 'refcard-standards');
        actions.appendChild(standardsButton);
        const estimate = ui.el('span', 'bar-note', estimateText());
        estimate.setAttribute('data-testid', 'refcard-estimate');
        actions.appendChild(estimate);
        const make = ui.button('ds-btn ds-btn--primary', 'Make card', () => makeCard(), {icon: 'card'});
        make.setAttribute('data-testid', 'refcard-make');
        make.disabled = !model.source || !canMake() || running || model.submitting;
        actions.appendChild(make);
        body.appendChild(actions);
        if (running) {
          const cancel = ui.button('ds-btn ds-btn--secondary', 'Cancel', () => cancelCard(), {icon: 'close'});
          cancel.setAttribute('data-testid', 'refcard-cancel');
          body.appendChild(cancel);
        }

        /* How far the card has come. */
        const status = ui.el('div', 'status');
        status.setAttribute('role', 'status');
        status.setAttribute('data-testid', 'refcard-progress');
        if (model.lost) {
          /* The Mac did not answer: the card may still be on its way. */
          status.className = 'status status--warn';
          status.textContent = 'Connection lost. Your ' +
            (StudioMac.wording.isMac() ? 'Mac' : 'computer') +
            ' may still be working.';
        } else {
          status.textContent = progressText();
        }
        body.appendChild(status);

        if (model.lost) {
          const check = ui.button('ds-btn ds-btn--secondary', 'Check again', () => checkAgain(), {icon: 'refresh'});
          check.setAttribute('data-testid', 'refcard-check-again');
          body.appendChild(check);
        }

        /* The card itself. */
        if (model.progress && model.progress.state === 'completed' && model.resultUrl) {
          const result = ui.el('div', 'card');
          result.setAttribute('data-testid', 'refcard-result');
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = model.resultUrl;
          image.alt = 'The reference card';
          preview.appendChild(image);
          result.appendChild(preview);
          const resultActions = ui.el('div', 'row');
          const open = ui.button('ds-btn ds-btn--primary', 'Open in Gallery', () => {
            StudioMac.router.go('#gallery');
          }, {icon: 'image'});
          open.setAttribute('data-testid', 'refcard-open-gallery');
          resultActions.appendChild(open);
          result.appendChild(resultActions);
          body.appendChild(result);
        }
      }

      /* A small grid of the pose names of the chosen standard. */
      function gridOf(cells, layout) {
        const grid = ui.el('div');
        grid.style.display = 'grid';
        /* The names sit the way the poses sit on the sheet: 2 or 3 across. */
        const across = Math.round(Math.sqrt(cellCount(layout))) || 1;
        grid.style.gridTemplateColumns = 'repeat(' + across + ', minmax(0, 1fr))';
        grid.style.gap = 'var(--studio-space-2)';
        grid.setAttribute('data-testid', 'refcard-standard-preview');
        cells.forEach((cell) => {
          const name = ui.el('div', 'field-hint', cell.label);
          name.style.overflowWrap = 'normal';
          name.style.wordBreak = 'normal';
          grid.appendChild(name);
        });
        return grid;
      }

      /* The layout of a card made from this many pose pictures. It is the
         rule the Mac uses, so that the screen and the sheet agree. */
      function poseLayout(count) {
        if (count <= 2) return '2x1';
        if (count <= 4) return '2x2';
        if (count <= 6) return '3x2';
        return '3x3';
      }

      function poseLayoutLabel() {
        const wanted = poseLayout(model.poses.length);
        const found = POSE_LAYOUTS.filter((entry) => entry.value === wanted)[0];
        return found ? found.label : wanted;
      }

      /* The pose pictures of the card, in the order they stand on it. */
      function poseGrid() {
        const grid = ui.el('div');
        grid.style.display = 'grid';
        grid.style.gridTemplateColumns = 'repeat(3, minmax(0, 1fr))';
        grid.style.gap = 'var(--studio-space-2)';
        grid.setAttribute('data-testid', 'refcard-pose-grid');
        model.poses.forEach((pose, index) => {
          const cell = ui.el('div', 'card');
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = pose.url;
          image.alt = pose.name;
          preview.appendChild(image);
          cell.appendChild(preview);
          cell.appendChild(ui.el('div', 'field-hint',
            (index + 1) + '. ' + pose.name));
          grid.appendChild(cell);
        });
        return grid;
      }

      /* The way a card is made in one picture: the sheet of poses that is
         the guide, and the words of the operator. */
      function sheetPanel() {
        const panel = ui.el('div');
        const choose = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Choose pose', () => choosePoseSheet(), {icon: 'image'});
        choose.setAttribute('data-testid', 'refcard-choose-sheet');
        const row = ui.el('div', 'row');
        row.appendChild(choose);
        panel.appendChild(row);
        if (model.sheet && model.sheet.poseSource === 'other') {
          panel.appendChild(ui.el('div', 'field-hint',
            'A photo used as a pose may be copied instead of followed. ' +
            'A stick-figure sheet or a Pose maker picture works best.'));
        }
        if (model.sheet) {
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = model.sheet.url;
          image.alt = model.sheet.name;
          preview.appendChild(image);
          panel.appendChild(preview);
          panel.appendChild(ui.el('div', 'field-hint', model.sheet.name));
        } else {
          panel.appendChild(ui.el('div', 'field-hint',
            'No sheet of poses yet. The person is drawn into the poses of ' +
            'the sheet, in one picture.'));
        }
        const wordsField = ui.el('label', 'field');
        wordsField.appendChild(ui.el('span', 'field-label', 'Extra words'));
        /* The field is kept between the repaints: the words of the
           operator are not lost while the screen is painted again. */
        let words = model.sheetWordsInput;
        if (!words) {
          words = ui.el('input', 'input');
          words.type = 'text';
          words.maxLength = 600;
          words.placeholder = 'wearing a black hoodie';
          words.setAttribute('data-testid', 'refcard-sheet-words');
          words.addEventListener('input', () => {
            model.sheetWords = words.value;
          });
          model.sheetWordsInput = words;
        }
        if (words.value !== model.sheetWords) words.value = model.sheetWords;
        wordsField.appendChild(words);
        wordsField.appendChild(ui.el('div', 'field-hint',
          'Anything else the sheet should show.'));
        panel.appendChild(wordsField);
        return panel;
      }

      /* Whether the card may be made: a card from a template needs one,
         and a card from pose pictures needs two of them or more. A card
         made in one picture needs its sheet of poses, and this Mac must
         be able to draw it. */
      function canMake() {
        if (model.sheetMode) {
          if (model.sheetInfo && !model.sheetInfo.available) return false;
          return Boolean(model.sheet);
        }
        if (model.poseMode) {
          return model.poses.length >= MIN_CARD_POSES &&
            model.poses.length <= MAX_CARD_POSES;
        }
        return Boolean(currentStandard());
      }

      /* ---- the picture --------------------------------------------------- */

      async function chooseFromGallery() {
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose a picture for the card'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        const picture = state.selectedPicture(job);
        if (!picture) return;
        model.source = picture;
        paint();
      }

      async function chooseFromLibrary() {
        let asset = null;
        try {
          asset = await ui.pickAsset('character', {title: 'Choose a library picture'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        const picture = state.selectedPicture(asset);
        if (!picture) return;
        model.source = picture;
        paint();
      }

      async function uploadSource() {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        try {
          const png = await ui.toPng(file, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          model.source = state.selectedPicture(job);
          paint();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* ---- the pose pictures ---------------------------------------------- */

      /* The pose pictures of a card: they are picked from the Pose
         library, in the order they stand on the sheet. */
      async function choosePosePictures() {
        let body = null;
        try {
          body = await StudioMac.api.get('/api/assets?kind=pose');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        const assets = (body && Array.isArray(body.items)) ? body.items : [];
        if (!assets.length) {
          ui.toast('There are no poses in the Pose library yet.');
          return;
        }
        const picked = await ui.pickPictures({
          title: 'Choose the pose pictures',
          items: assets.map((asset) => ({
            key: asset.asset_id,
            label: asset.display_name || 'Pose',
            thumb: asset.content_url || ''
          }))
        });
        if (!picked || !picked.length) {
          paint();
          return;
        }
        model.poses = picked.map((item) => ({
          asset_id: item.key,
          name: item.label || 'Pose',
          url: item.thumb || ''
        }));
        paint();
      }

      /* ---- the sheet of poses -------------------------------------------- */

      /* The pose pictures of the Pose library: the sheets of poses are
         among them, and they are the guide of a card made in one
         picture. */
      async function poseAssets() {
        const body = await StudioMac.api.get('/api/assets?kind=pose');
        return (body && Array.isArray(body.items)) ? body.items : [];
      }

      /* The sheet of poses a card made in one picture starts from: the
         one the Mac suggests, unless the operator picks another one. */
      async function defaultSheet() {
        if (model.sheet) return;
        const wanted = (model.sheetInfo && model.sheetInfo.default_asset_id) || '';
        if (!wanted) return;
        try {
          const assets = await poseAssets();
          const found = assets.filter(
            (asset) => asset.asset_id === wanted
          )[0];
          if (!found) return;
          model.sheet = {
            asset_id: found.asset_id,
            name: found.display_name || 'Pose',
            url: found.content_url || '',
            poseSource: found.pose_source || 'other'
          };
        } catch (err) {
          StudioMac.router.reportError(err);
        }
      }

      /* The sheet of poses the operator picks. */
      async function choosePoseSheet() {
        let assets = [];
        try {
          assets = await poseAssets();
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!assets.length) {
          ui.toast('There are no poses in the Pose library yet.');
          return;
        }
        const asset = await ui.pickAsset('pose', {
          libraryOnly: true,
          title: 'Choose a pose'
        });
        if (!asset) return;
        model.sheet = {
          asset_id: asset.asset_id,
          name: asset.display_name || 'Pose',
          url: asset.content_url || '',
          poseSource: asset.pose_source || 'other'
        };
        paint();
      }

      /* What the card made in one picture needs, and whether this Mac can
         draw it. The answer comes from the Mac: the browser holds no
         name of a model and no name of a file. */
      async function refreshSheetInfo() {
        try {
          const answer = await StudioMac.api.get('/api/cards/sheet');
          model.sheetInfo = answer || null;
        } catch (err) {
          model.sheetInfo = null;
        }
        if (model.sheetMode) {
          await defaultSheet();
        }
        paint();
      }

      /* ---- the card ------------------------------------------------------ */

      async function makeCard() {
        if (!model.source || !canMake()) return;
        if (model.submitting || isRunning() || model.stopped) return;
        model.submitting = true;
        paint();
        const payload = {source: {asset_id: model.source.assetId}, speed_lora: model.speedLora};
        const where = currentRunOn();
        if (where && !model.sheetMode) {
          payload.connector_id = where.id;
          /* A card on a cloud service sends one picture per pose away from
             this Mac, and every one of them is paid for. One OK covers the
             whole card. */
          if (StudioMac.ui.needsConsent(where.spec)) {
            const spec = where.spec;
            const count = poseCount();
            const agreed = await StudioMac.ui.confirmEgress({
              label: spec.label,
              privacy: StudioMac.ui.privacyOf ? StudioMac.ui.privacyOf(spec) : undefined,
              cost: cardCost(spec, count),
              subject: 'card',
              extra: 'This card makes ' + count + ' pictures, one per pose. One OK covers the whole card.',
              confirmLabel: 'Send card'
            });
            if (!agreed) {
              model.submitting = false;
              paint();
              return;
            }
            payload.offbox_consent = true;
            payload.speed_lora = false;
          }
        }
        if (model.sheetMode) {
          /* The sheet of poses is the guide, and the words of the operator
             are the last thing of the sentence. */
          payload.sheet_asset_id = model.sheet ? model.sheet.asset_id : '';
          payload.sheet_words = model.sheetWords || '';
        } else if (model.poseMode) {
          /* The pose pictures are the panels of the sheet, in the order
             they were picked. */
          payload.pose_references = model.poses.map((pose) => ({
            asset_id: pose.asset_id
          }));
        } else {
          payload.standard_id = currentStandard().standard_id;
        }
        try {
          const card = await StudioMac.api.post('/api/cards', payload);
          model.cardId = card.card_id;
          model.progress = card;
          model.resultUrl = '';
          model.startedAt = Date.now();
          model.lost = false;
          model.delay = POLL_MS;
          StudioMac.agentEvents.emit('jobSubmitted', {
            cardId: card.card_id, route: '#ref-card', toolId: 'ref-card'
          });
          /* The card is remembered: this screen finds it again. */
          ui.saveWork(ui.WORK_KEYS.card, {cardId: card.card_id, startedAt: model.startedAt});
          paint();
          watch(card.card_id);
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        } finally {
          model.submitting = false;
          paint();
        }
      }

      async function cancelCard() {
        if (!model.cardId) return;
        try {
          const progress = await StudioMac.api.post(
            '/api/cards/' + encodeURIComponent(model.cardId) + '/cancel', {}
          );
          model.progress = progress;
          ui.clearWork(ui.WORK_KEYS.card);
          paint();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      function watch(cardId) {
        if (model.timer) global.clearTimeout(model.timer);
        model.timer = global.setTimeout(() => {
          poll(cardId);
        }, model.delay);
      }

      /* Ask the card now, without waiting for the next turn. */
      function checkAgain() {
        if (model.timer) global.clearTimeout(model.timer);
        model.timer = null;
        model.lost = false;
        model.delay = POLL_MS;
        poll(model.cardId);
      }

      async function poll(cardId) {
        if (model.stopped) return;
        try {
          const progress = await StudioMac.api.get(
            '/api/cards/' + encodeURIComponent(cardId)
          );
          model.progress = progress;
          model.lost = false;
          model.delay = POLL_MS;
          if (progress.state === 'completed' && progress.job_id) {
            await loadResult(progress.job_id);
            ui.clearWork(ui.WORK_KEYS.card);
          }
          paint();
          if (isRunning()) {
            watch(cardId);
          }
        } catch (err) {
          /* The Mac did not answer. The card may still be on its way: the
             screen says so, and it looks again a little later. */
          model.lost = true;
          paint();
          StudioMac.router.reportError(err);
          if (isRunning()) {
            model.delay = Math.min(model.delay * 2, MAX_BACKOFF);
            watch(cardId);
          }
        }
      }

      /* The card this screen had in hand when it was left: it is found
         again instead of being started over. */
      async function resumeWork() {
        const saved = ui.readWork(ui.WORK_KEYS.card);
        if (!saved || !saved.cardId) return;
        try {
          const progress = await StudioMac.api.get(
            '/api/cards/' + encodeURIComponent(saved.cardId)
          );
          if (model.stopped) return;
          model.cardId = saved.cardId;
          model.startedAt = saved.startedAt || Date.now();
          model.progress = progress;
          if (isRunning()) {
            paint();
            watch(saved.cardId);
            return;
          }
          ui.clearWork(ui.WORK_KEYS.card);
          if (progress.state === 'completed' && progress.job_id) {
            await loadResult(progress.job_id);
            paint();
          }
        } catch (err) {
          if (model.stopped) return;
          if (StudioMac.api.codeOf(err) === 'not_found') {
            /* The card is gone: there is nothing to wait for. */
            ui.clearWork(ui.WORK_KEYS.card);
            return;
          }
          /* The Mac did not answer: the card may still be on its way. */
          model.cardId = saved.cardId;
          model.startedAt = saved.startedAt || Date.now();
          model.lost = true;
          paint();
          watch(saved.cardId);
          StudioMac.router.reportError(err);
        }
      }

      /* The picture of the finished card, as the gallery publishes it. */
      async function loadResult(jobId) {
        try {
          const job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(jobId));
          const artifact = (job && job.artifacts && job.artifacts[0])
            ? job.artifacts[0]
            : null;
          model.resultUrl = artifact
            ? (artifact.url ||
              StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false))
            : '';
        } catch (err) {
          model.resultUrl = '';
          StudioMac.router.reportError(err);
        }
      }

      /* ---- the standards ------------------------------------------------- */

      async function refreshStandards() {
        try {
          const answer = await StudioMac.api.get('/api/card-standards');
          model.standards = (answer && Array.isArray(answer.items))
            ? answer.items
            : [];
          if (!currentStandard()) {
            model.standardId = model.standards.length
              ? model.standards[0].standard_id
              : null;
          }
          paint();
        } catch (err) {
          StudioMac.router.reportError(err);
        }
      }

      function openStandards() {
        const sheetBody = ui.el('div', 'stack');
        sheetBody.style.display = 'flex';
        sheetBody.style.flexDirection = 'column';
        sheetBody.style.gap = 'var(--studio-space-3)';
        const sheet = ui.openSheet({title: 'Pose templates', body: sheetBody, size: 'full'});

        function paintList(items) {
          ui.clear(sheetBody);
          if (!items.length) {
            sheetBody.appendChild(ui.emptyState('No standards yet.'));
          }
          items.forEach((standard) => {
            const card = ui.el('div', 'card');
            card.setAttribute('data-testid', 'refcard-standard-item');
            card.appendChild(ui.el('div', 'field-label', standard.name));
            card.appendChild(ui.el('div', 'field-hint',
              layoutLabel(standard.layout) + ' · ' + modeLabel(standard.mode) +
              ' · ' + standard.cells.length + ' poses'));
            /* What may be done with one template lives in its ⋯. */
            const actions = ui.el('div', 'row row--end');
            const more = ui.iconButton('more', 'More actions', () => {
              ui.overflowMenu([
                {
                  label: 'Edit',
                  icon: 'edit',
                  testid: 'refcard-standard-edit',
                  onClick: () => openEditor(standard)
                },
                {
                  label: 'Copy',
                  icon: 'copy',
                  testid: 'refcard-standard-copy',
                  onClick: () => copyStandard(standard)
                },
                {
                  label: 'Delete',
                  icon: 'trash',
                  danger: true,
                  testid: 'refcard-standard-delete',
                  onClick: () => armDeleteStandard(standard)
                }
              ], {title: standard.name});
            }, {testid: 'refcard-standard-more'});
            actions.appendChild(more);
            card.appendChild(actions);
            sheetBody.appendChild(card);
          });
          /* One New, and it asks how the template is made. */
          const create = ui.button('ds-btn ds-btn--primary ds-btn--block', 'New', () => openNewStandard(), {icon: 'plus'});
          create.setAttribute('data-testid', 'refcard-standard-new');
          sheetBody.appendChild(create);
        }

        /* The ways a template may be made: an empty one, or one made of
           poses in words. */
        function openNewStandard() {
          ui.overflowMenu([
            {
              label: 'Blank template',
              icon: 'grid',
              testid: 'refcard-standard-new-blank',
              onClick: () => openEditor(null)
            },
            {
              /* A template made of poses in words: the poses are picked
                 in words, and the template is made of them. */
              label: 'From word poses',
              icon: 'create',
              testid: 'refcard-standard-new-words',
              onClick: () => newFromWordPoses()
            }
          ], {title: 'New template'});
        }

        /* A template is deleted for good: the operator is asked once. */
        async function armDeleteStandard(standard) {
          const yes = await ui.confirmDanger(
            'Delete this template?',
            'The template "' + standard.name + '" is deleted for good.',
            'Delete',
            {testid: 'refcard-standard-delete-confirm'}
          );
          if (!yes) return;
          await deleteStandard(standard);
        }

        /* The poses in words of the operator: a name and the words. The
           pictures that stand for them are read as well: a pose with a
           picture is picked by its picture. */
        let wordPoseCache = null;
        let wordPoseLinks = null;
        async function wordPoseList() {
          if (wordPoseCache) return wordPoseCache;
          try {
            const answer = await StudioMac.api.get('/api/preferences');
            const items = (answer && answer.word_poses &&
              Array.isArray(answer.word_poses.items))
              ? answer.word_poses.items
              : [];
            wordPoseCache = items;
            wordPoseLinks = await StudioMac.covers.linksOf('word_pose');
            return items;
          } catch (err) {
            StudioMac.router.reportError(err);
            return [];
          }
        }

        /* The picture of a pose in words, when it has one. */
        function wordPosePicture(entry) {
          const links = wordPoseLinks || {};
          const thumb = links[entry.id];
          if (!thumb) return null;
          const image = ui.el('img');
          image.src = thumb;
          image.alt = '';
          image.loading = 'lazy';
          return image;
        }

        /* Whether the poses are shown as pictures: they are, when one of
           them has a picture. */
        function wordPosesHavePictures() {
          return Object.keys(wordPoseLinks || {}).length > 0;
        }

        /* A new template made of poses in words. The poses are picked in
           order, and the layout follows how many there are. The template
           is not saved yet: the operator may change the name and the
           cells before it is. */
        async function newFromWordPoses() {
          const poses = await wordPoseList();
          if (!poses.length) {
            ui.toast('There are no poses in words yet.');
            return;
          }
          const picked = [];
          ui.openPicker({
            title: 'Choose the poses in words',
            items: poses,
            multi: true,
            emptyText: 'There are no poses in words yet.',
            grid: wordPosesHavePictures(),
            render: wordPosesHavePictures() ? wordPosePicture : null,
            labelOf: (entry) => entry.label,
            onPick: (entry, on) => {
              const index = picked.findIndex((item) => item.id === entry.id);
              if (on && index < 0) {
                if (picked.length >= 9) {
                  ui.toast('A template holds at most nine poses.');
                  return;
                }
                picked.push(entry);
              } else if (!on && index >= 0) {
                picked.splice(index, 1);
              }
            },
            onClose: async () => {
              if (picked.length < 4) {
                if (picked.length) {
                  ui.toast('Choose four poses in words, or more.');
                }
                return;
              }
              try {
                const draft = await StudioMac.api.post(
                  '/api/card-standards/word-poses/template',
                  {word_pose_ids: picked.map((entry) => entry.id)}
                );
                openEditor(null, draft);
              } catch (err) {
                ui.toast(StudioMac.api.messageOf(err));
                StudioMac.router.reportError(err);
              }
            }
          });
        }

        async function loadList() {
          ui.clear(sheetBody);
          sheetBody.appendChild(ui.skeletons(3));
          try {
            const answer = await StudioMac.api.get('/api/card-standards');
            const items = (answer && Array.isArray(answer.items)) ? answer.items : [];
            paintList(items);
          } catch (err) {
            ui.clear(sheetBody);
            sheetBody.appendChild(ui.errorPanel(
              'The standards could not be read.', () => loadList(), 'Try again'
            ));
            StudioMac.router.reportError(err);
          }
        }

        async function copyStandard(standard) {
          try {
            await StudioMac.api.post(
              '/api/card-standards/' + encodeURIComponent(standard.standard_id) + '/copy', {}
            );
            await refreshStandards();
            await loadList();
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
        }

        async function deleteStandard(standard) {
          try {
            await StudioMac.api.del(
              '/api/card-standards/' + encodeURIComponent(standard.standard_id)
            );
            await refreshStandards();
            await loadList();
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
        }

        function openEditor(standard, ready) {
          ui.clear(sheetBody);
          const draft = ready ? {
            name: ready.name,
            layout: ready.layout,
            mode: ready.mode,
            background: ready.background,
            cells: ready.cells.map((cell) => ({
              label: cell.label,
              prompt: cell.prompt
            }))
          } : {
            name: standard ? standard.name : 'My standard',
            layout: standard ? standard.layout : '2x2',
            mode: standard ? standard.mode : 'per_pose',
            background: standard ? standard.background : '',
            cells: standard
              ? standard.cells.map((cell) => ({
                label: cell.label,
                prompt: cell.prompt
              }))
              : resizeCells([], cellCount('2x2'))
          };

          const form = ui.el('div', 'stack');
          form.style.display = 'flex';
          form.style.flexDirection = 'column';
          form.style.gap = 'var(--studio-space-3)';

          /* The row under a box: the Improve button of the Advisor and the
             chip that shows its level. They stay hidden until the Mac has
             said the Advisor is on. */
          function advisorRow(testid, readPrompt, onApply, onRevert, index) {
            const row = ui.el('div', 'row prompt-tools');
            const improve = ui.advisor.button(() => {
              ui.advisor.improve({
                readPrompt: readPrompt,
                mode: 'picture',
                details: () => ({capability: 't2i', references: []}),
                pictures: () => 0,
                button: improve,
                onApply: onApply,
                onRevert: onRevert
              });
            });
            improve.setAttribute('data-testid', testid);
            improve.setAttribute('data-advisor-bit', '1');
            const chip = ui.advisor.levelChip();
            chip.setAttribute('data-testid', testid + '-level');
            chip.setAttribute('data-advisor-bit', '1');
            if (typeof index === 'number') {
              improve.setAttribute('data-index', String(index));
              chip.setAttribute('data-index', String(index));
            }
            const on = advisorOn(state.preferences());
            improve.hidden = !on;
            chip.hidden = !on;
            row.appendChild(improve);
            row.appendChild(chip);
            return row;
          }

          const nameField = ui.el('label', 'field');
          nameField.appendChild(ui.el('span', 'field-label', 'Name'));
          const nameInput = ui.el('input', 'input');
          nameInput.type = 'text';
          nameInput.maxLength = 60;
          nameInput.value = draft.name;
          nameInput.setAttribute('data-testid', 'refcard-standard-name');
          nameField.appendChild(nameInput);
          form.appendChild(nameField);

          const layoutField = ui.el('label', 'field');
          layoutField.appendChild(ui.el('span', 'field-label', 'Layout'));
          const layoutSelect = ui.el('select', 'input');
          layoutSelect.setAttribute('data-testid', 'refcard-standard-layout');
          LAYOUTS.forEach((entry) => {
            const option = ui.el('option', '', entry.label);
            option.value = entry.value;
            if (entry.value === draft.layout) option.selected = true;
            layoutSelect.appendChild(option);
          });
          layoutField.appendChild(layoutSelect);
          form.appendChild(layoutField);

          const modeField = ui.el('label', 'field');
          modeField.appendChild(ui.el('span', 'field-label', 'How it is made'));
          const modeSelect = ui.el('select', 'input');
          modeSelect.setAttribute('data-testid', 'refcard-standard-mode');
          MODES.forEach((entry) => {
            const option = ui.el('option', '', entry.label);
            option.value = entry.value;
            if (entry.value === draft.mode) option.selected = true;
            modeSelect.appendChild(option);
          });
          modeField.appendChild(modeSelect);
          form.appendChild(modeField);

          const backgroundField = ui.el('label', 'field');
          backgroundField.appendChild(ui.el('span', 'field-label', 'Background'));
          const backgroundInput = ui.el('textarea', 'textarea');
          backgroundInput.rows = 3;
          backgroundInput.maxLength = 600;
          backgroundInput.value = draft.background;
          backgroundInput.setAttribute('data-testid', 'refcard-standard-background');
          backgroundField.appendChild(ui.withClear(backgroundInput));
          form.appendChild(backgroundField);

          /* The Advisor: better words for the same background. */
          form.appendChild(advisorRow(
            'refcard-background-advisor',
            () => backgroundInput.value,
            (suggestion) => {
              backgroundInput.value = suggestion;
              draft.background = suggestion;
            },
            (before) => {
              backgroundInput.value = before;
              draft.background = before;
            }
          ));

          const cellsBox = ui.el('div', 'stack');
          cellsBox.style.display = 'flex';
          cellsBox.style.flexDirection = 'column';
          cellsBox.style.gap = 'var(--studio-space-2)';
          form.appendChild(cellsBox);

          function paintCells() {
            ui.clear(cellsBox);
            draft.cells.forEach((cell, index) => {
              const row = ui.el('div', 'card');
              /* The name of the pose and the button that fills the cell
                 from a pose in words. */
              const head = ui.el('div', 'row');
              head.appendChild(ui.el('div', 'field-label', 'Pose ' + (index + 1)));
              const fromWords = ui.button('ds-btn ds-btn--ghost ds-btn--sm',
                'From word poses', () => fillCellFromWordPose(index),
                {icon: 'create'});
              fromWords.setAttribute('data-testid', 'refcard-cell-word-pose');
              fromWords.setAttribute('data-index', String(index));
              head.appendChild(fromWords);
              row.appendChild(head);
              const labelField = ui.el('label', 'field');
              labelField.appendChild(ui.el('span', 'field-label', 'Pose ' + (index + 1)));
              const labelInput = ui.el('input', 'input');
              labelInput.type = 'text';
              labelInput.maxLength = 40;
              labelInput.value = cell.label;
              labelInput.setAttribute('data-testid', 'refcard-cell-label');
              labelInput.setAttribute('data-index', String(index));
              labelInput.addEventListener('input', () => {
                cell.label = labelInput.value;
              });
              labelField.appendChild(labelInput);
              row.appendChild(labelField);

              const promptField = ui.el('label', 'field');
              promptField.appendChild(ui.el('span', 'field-label', 'What to draw'));
              const promptInput = ui.el('textarea', 'textarea');
              promptInput.rows = 2;
              promptInput.maxLength = 600;
              promptInput.value = cell.prompt;
              promptInput.setAttribute('data-testid', 'refcard-cell-prompt');
              promptInput.setAttribute('data-index', String(index));
              promptInput.addEventListener('input', () => {
                cell.prompt = promptInput.value;
              });
              promptField.appendChild(ui.withClear(promptInput));
              row.appendChild(promptField);
              /* The Advisor: better words for the same pose. */
              row.appendChild(advisorRow(
                'refcard-cell-advisor',
                () => promptInput.value,
                (suggestion) => {
                  promptInput.value = suggestion;
                  cell.prompt = suggestion;
                },
                (before) => {
                  promptInput.value = before;
                  cell.prompt = before;
                },
                index
              ));
              cellsBox.appendChild(row);
            });
          }
          paintCells();
          ui.advisor.paintLevel();

          /* The Mac's own settings: the Advisor is one of them. The button
             and the chip of every box appear once the answer arrives. */
          state.loadPreferences().then((answer) => {
            if (model.stopped) return;
            const on = advisorOn(answer);
            form.querySelectorAll('[data-advisor-bit]').forEach((node) => {
              node.hidden = !on;
            });
            ui.advisor.paintLevel();
          }, () => {
            /* the shipped default stays */
          });

          /* One cell is filled from a pose in words: the name of the pose
             is the label of the cell, and the words of the pose are what
             the cell asks for. The operator may change both afterwards.
             The link is a copy: the word pose keeps its own words. */
          async function fillCellFromWordPose(index) {
            const poses = await wordPoseList();
            if (!poses.length) {
              ui.toast('There are no poses in words yet.');
              return;
            }
            ui.openPicker({
              title: 'Choose a pose in words',
              items: poses,
              emptyText: 'There are no poses in words yet.',
              grid: wordPosesHavePictures(),
              render: wordPosesHavePictures() ? wordPosePicture : null,
              labelOf: (entry) => entry.label,
              onPick: (entry) => {
                if (index >= draft.cells.length) return;
                draft.cells[index].label = entry.label;
                draft.cells[index].prompt = entry.phrase;
                paintCells();
              }
            });
          }

          layoutSelect.addEventListener('change', () => {
            draft.layout = layoutSelect.value;
            resizeCells(draft.cells, cellCount(draft.layout));
            paintCells();
          });

          const status = ui.el('div', 'status');
          status.setAttribute('role', 'status');
          form.appendChild(status);

          const actions = ui.el('div', 'row');
          const back = ui.button('ds-btn ds-btn--ghost', 'Back', () => loadList(), {icon: 'back'});
          back.setAttribute('data-testid', 'refcard-standard-back');
          const save = ui.button('ds-btn ds-btn--primary', 'Save', () => saveStandard(), {icon: 'check'});
          save.setAttribute('data-testid', 'refcard-standard-save');
          actions.appendChild(back);
          actions.appendChild(save);
          form.appendChild(actions);

          sheetBody.appendChild(form);

          async function saveStandard() {
            const payload = {
              name: nameInput.value.trim(),
              layout: layoutSelect.value,
              mode: modeSelect.value,
              background: backgroundInput.value,
              cells: draft.cells.map((cell) => ({
                label: cell.label,
                prompt: cell.prompt
              }))
            };
            save.disabled = true;
            status.textContent = 'Saving…';
            try {
              if (standard) {
                await StudioMac.api.patch(
                  '/api/card-standards/' + encodeURIComponent(standard.standard_id),
                  payload
                );
              } else {
                await StudioMac.api.post('/api/card-standards', payload);
              }
              ui.closeDialog(sheet.dialog);
              await refreshStandards();
            } catch (err) {
              status.textContent = StudioMac.api.messageOf(err);
              StudioMac.router.reportError(err);
            } finally {
              save.disabled = false;
            }
          }
        }

        loadList();
      }

      function agentState() {
        const choices = cardChoices().map((choice) => ({id: choice.id, label: choice.label}));
        const standard = currentStandard();
        const missing = [];
        if (!model.source) missing.push('Choose the picture for the card.');
        if (model.poseMode) missing.push('A card from pose pictures is made by the operator.');
        else if (model.sheetMode) missing.push('A card in one picture is made by the operator.');
        else if (!standard) missing.push('Choose a template for the card.');
        if (!currentRunOn()) missing.push('No service can draw a card right now.');
        if (isRunning()) missing.push('The card is being made.');
        if (model.submitting) missing.push('The card is being sent.');
        const source = model.source ? [{job_id: model.source.jobId || null,
          library_id: model.source.jobId ? null : model.source.assetId || null, label: 'picture'}] : [];
        const controls = {};
        if (model.standards.length) controls.template = {label: 'Template', kind: 'choice',
          value: model.standardId || '', choices: model.standards.map((item) => ({id: item.standard_id, label: item.name}))};
        if (choices.length) controls.service = {label: 'Run on', kind: 'choice',
          value: currentRunOn() ? currentRunOn().id : '', choices: choices};
        return {route: '#ref-card', mode: null, modes: [], controls: controls,
          inputs: {picture: {label: 'Picture', media: 'picture', required: true, max: 1, items: source}},
          missing: missing, ready: !missing.length,
          summary: {service: currentRunOn() ? currentRunOn().label : '', engine: '', estimate: estimateText()}};
      }

      function agentResult(ok, error) { return {ok: ok, error: error, state: agentState()}; }
      async function agentPickInput(role, item) {
        if (String(role || '') !== 'picture') return agentResult(false, 'No such role.');
        const wanted = item || {};
        try {
          if (wanted.source === 'library') {
            if (String(wanted.kind || '') !== 'character') return agentResult(false, 'That is not a character.');
            const assets = await StudioMac.api.get('/api/assets?kind=character');
            const asset = ((assets && assets.items) || []).filter((x) => x && x.asset_id === String(wanted.id))[0];
            const picture = asset && state.selectedPicture(asset);
            if (!picture) return agentResult(false, 'That library picture cannot be used.');
            model.source = picture;
          } else {
            if (!wanted.job_id || String(wanted.media_type || '') !== 'image') return agentResult(false, 'That is not a picture.');
            const job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(String(wanted.job_id)));
            const picture = job && job.artifacts && job.artifacts[0] && state.selectedPicture(job);
            if (!picture) return agentResult(false, 'That job has no picture.');
            model.source = picture;
          }
          paint();
          return agentResult(true);
        } catch (err) { return agentResult(false, StudioMac.api.messageOf(err)); }
      }
      function agentSetControl(name, value) {
        if (name === 'template') {
          const item = model.standards.filter((x) => x.standard_id === String(value))[0];
          if (!item) return Promise.resolve(agentResult(false, 'No such template.'));
          model.standardId = item.standard_id; model.poseMode = false; model.sheetMode = false;
        } else if (name === 'service') {
          const item = cardChoices().filter((x) => x.id === String(value))[0];
          if (!item) return Promise.resolve(agentResult(false, 'No such service.'));
          model.runOn = item.id; keepRunOn(item.id); model.estimateKey = '';
        } else return Promise.resolve(agentResult(false, 'No such control.'));
        paint(); scheduleEstimate(); return Promise.resolve(agentResult(true));
      }
      let readyResolve;
      const agentReady = new Promise((resolve) => { readyResolve = resolve; });
      const unregisterAgent = StudioMac.agentScreens.register('#ref-card', {
        ready: agentReady, readState: agentState,
        setMode: () => Promise.resolve(agentResult(false, 'No such mode.')),
        setControl: agentSetControl, pickInput: agentPickInput,
        clearInput: (role) => { if (String(role || '') !== 'picture') return Promise.resolve(agentResult(false, 'No such role.')); model.source = null; paint(); return Promise.resolve(agentResult(true)); },
        clear: () => { model.source = null; model.standardId = model.standards.length ? model.standards[0].standard_id : null; model.poseMode = false; model.sheetMode = false; paint(); return Promise.resolve(agentResult(true)); },
        make: async () => { if (!agentState().ready) return agentResult(false, 'The card is not ready yet.'); await makeCard(); return agentResult(true); },
        highlight: (name) => { const node = global.document && global.document.querySelector('[data-agent-control="' + String(name || '') + '"]'); if (!node) return Promise.resolve(agentResult(false)); node.classList.add('agent-highlight'); global.setTimeout(() => node.classList.remove('agent-highlight'), 3000); return Promise.resolve(agentResult(true)); }
      });

      refreshStandards().then(readyResolve, readyResolve);
      /* What the card made in one picture needs, and whether this Mac can
         draw it. */
      refreshSheetInfo();
      /* The estimate of one pose on this Mac. */
      scheduleEstimate();
      resumeWork();

      /* The fast mode the operator saved in Settings. */
      state.loadPreferences().then((answer) => {
        if (model.stopped) return;
        const defaults = (answer && answer.defaults) || {};
        if (model.speedLoraTouched) return;
        if (typeof defaults.fast_mode_cards !== 'boolean') return;
        model.speedLora = defaults.fast_mode_cards;
        paint();
        scheduleEstimate();
      }, () => {
        /* the shipped default stays */
      });

      return {
        destroy: function () {
          unregisterAgent();
          model.stopped = true;
          if (model.timer) global.clearTimeout(model.timer);
          if (estimateTimer) global.clearTimeout(estimateTimer);
        }
      };
    }
  };

  /* The parts of this screen that are pure, for the tests. */
  StudioMac.refCard = {
    runOnChoices: runOnChoices,
    runOnChoice: runOnChoice,
    cardCost: cardCost,
    eligibleCardSpecs: eligibleCardSpecs,
    cardEngineOf: cardEngineOf,
    offers: offers
  };
})(window);
