/* Studio Mac — the six photo edits.
   The instructions are the ones the contract pins: the operator's own
   words reach the engine exactly as typed. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* How many LoRAs one picture may carry. The Mac refuses a fifth one,
     and the screen says so rather than losing the tap. */
  const MAX_LORAS = 4;

  /* ---- the style edit ---- */

  /* The looks and the famous artists live in styles.js: Animate's New
     look offers the same ones. */
  const STYLE_LOOKS = StudioMac.styles.looks;
  const STYLE_ARTISTS = StudioMac.styles.artists;
  let photoRecipeWords = null;
  let photoRecipeWordsPending = null;

  function recipeWord(id, fallback, values) {
    let text = photoRecipeWords && typeof photoRecipeWords[id] === 'string'
      ? photoRecipeWords[id] : fallback;
    Object.keys(values || {}).forEach((key) => {
      text = text.replace(new RegExp('\\[\\[' + key + '\\]\\]', 'g'), String(values[key]));
    });
    return text;
  }

  function loadPhotoRecipeWords() {
    photoRecipeWordsPending = StudioMac.api.get('/api/settings/prompts').then((payload) => {
      const values = {};
      (payload && Array.isArray(payload.prompts) ? payload.prompts : []).forEach((item) => {
        if (item && String(item.id || '').indexOf('recipe.photo.') === 0) values[item.id] = item.value;
      });
      photoRecipeWords = values;
      return values;
    }, () => {
      photoRecipeWords = null;
      return null;
    });
    return photoRecipeWordsPending;
  }

  const RECIPES = [
    {
      id: 'cartoon',
      label: 'Change the style',
      hint: 'Your picture as watercolor, oil paint, cartoon, anime…',
      groups: [
        {
          key: 'look',
          label: 'Looks',
          options: STYLE_LOOKS.map(function (name) {
            return {name: name, phrase: StudioMac.styles.lookPhrase(name)};
          })
        },
        {
          key: 'artist',
          label: 'Artists',
          options: STYLE_ARTISTS
        }
      ],
      other: {label: 'Other style', placeholder: 'e.g. low poly', maxLength: 80},
      build: function (phrase) {
        return recipeWord('recipe.photo.style', 'Redraw this photo in [[style]].', {style: phrase});
      },
      keep: function () { return recipeWord('recipe.photo.style_keep', 'Keep the same people, faces, poses and composition.'); },
      and: true
    },
    {
      id: 'expression',
      label: 'Change expression',
      hint: 'Smile, laugh, serious…',
      /* The chips are the operator's own expressions: the chip shows the
         name, and the words of the entry go into the prompt. */
      chips: function () { return expressionChips(); },
      text: {label: 'Other expression', placeholder: 'e.g. a wry half smile', maxLength: 80},
      build: function (choice) {
        return recipeWord('recipe.photo.expression', 'Change only the facial expression of the person so their expression is [[expression]], looking natural.', {expression: choice});
      },
      keep: function () { return recipeWord('recipe.photo.expression_keep', 'Keep the same person, face shape, hair, clothing, pose, lighting, background and framing.'); },
      and: true
    },
    {
      id: 'free',
      label: 'Describe a change',
      hint: 'Say what should change',
      text: {
        label: 'What to change',
        placeholder: 'e.g. make it night time, or add a red scarf',
        maxLength: 6000,
        required: true
      },
      build: function (choice) { return choice; }
    },
    {
      id: 'box',
      label: 'Redo a box',
      hint: 'Draw a box, say what goes there',
      box: true,
      text: {
        label: 'What goes in the box',
        placeholder: 'e.g. a red scarf, or the dog from the second picture',
        maxLength: 600,
        required: true
      },
      build: function (choice) {
        return recipeWord('recipe.photo.box', 'Redraw this part of the picture: [[words]]. Match the lighting, colours, grain and perspective of the picture so it blends in.', {words: choice});
      }
    },
    {
      id: 'hair',
      label: 'Hair colour',
      hint: 'Try a new colour',
      chips: ['black', 'dark brown', 'blonde', 'copper red', 'silver grey', 'pastel pink'],
      text: {label: 'Other colour', placeholder: 'e.g. teal', maxLength: 40},
      build: function (choice) {
        return recipeWord('recipe.photo.hair', 'Change only the hair colour to [[colour]], natural and even, keeping the same hairstyle, length and texture.', {colour: choice});
      },
      keep: function () { return recipeWord('recipe.photo.hair_keep', 'Keep the same person, face, clothing, pose, lighting, background and framing.'); },
      and: true
    },
    {
      id: 'remove',
      label: 'Remove an object',
      hint: 'Describe what to take out',
      text: {label: 'What to remove', placeholder: 'e.g. lamp', maxLength: 80, required: true},
      build: function (choice) {
        return recipeWord('recipe.photo.remove', 'Remove the [[object]] from the picture and fill that area naturally so it matches its surroundings. Change nothing else.', {object: choice});
      }
    },
    {
      id: 'restore',
      label: 'Restore old picture',
      hint: 'Fix scratches, add colour',
      chips: ['Restore', 'Restore and colourise'],
      build: function (choice) {
        return recipeWord('recipe.photo.restore', 'Restore this old photograph: remove scratches, dust, creases and noise, and sharpen soft detail[[colourise]].', {
          colourise: choice === 'Restore and colourise'
            ? recipeWord('recipe.photo.restore_colourise', ', then colourise it with natural, period-appropriate colours')
            : ''
        });
      },
      keep: function () { return recipeWord('recipe.photo.restore_keep', 'Keep the same people, faces, composition and framing.'); },
      and: true
    },
    {
      id: 'apps',
      label: 'Apps',
      hint: 'Ready-made edits: pick one and fill it in',
      apps: true
    }
  ];

  /* The recipe of the apps: the ready-made edits. */
  const APPS_RECIPE = RECIPES.filter((recipe) => recipe.id === 'apps')[0];

  /* The recipe of the box: the one that draws a box on a picture. Fix a
     spot is this recipe in a tighter dress. */
  const BOX_RECIPE = RECIPES.filter((recipe) => recipe.id === 'box')[0];

  /* The engines a recipe may use. */
  function enginesFor(engines) {
    return (engines || []).filter(Boolean);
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

  /* The services that may do an edit: on, set up, and publishing it. The
     in-page tools are not services. */
  function eligibleEditConnectors(world) {
    return worldConnectors(world).filter((spec) => spec &&
      spec.kind !== 'browser' && spec.state === 'active' &&
      spec.configured === true && capabilityOf(spec, 'edit'));
  }

  /* The services that may do one edit. A box is redrawn with ComfyUI. */
  function editConnectorsOf(recipe, world) {
    const list = eligibleEditConnectors(world);
    if (recipe && recipe.box) {
      return list.filter((item) => String(item.id).indexOf('comfy') >= 0);
    }
    return list;
  }

  /* ---- the prompt ---- */

  /* The six expressions the studio ships with: they are shown until the
     Mac has read the operator's own list. */
  const FALLBACK_EXPRESSIONS = ['smiling', 'laughing', 'serious', 'surprised', 'sad', 'winking'];

  /* The operator's own expressions: the chip shows the name, and the
     words of the entry are what go into the prompt. */
  function expressionChips() {
    const preferences = state.preferences();
    const stored = preferences && preferences.expressions;
    const items = (stored && Array.isArray(stored.items)) ? stored.items : [];
    if (!items.length) {
      return FALLBACK_EXPRESSIONS.map((value) => ({label: value, value: value}));
    }
    return items.map((entry) => ({label: entry.label, value: entry.phrase}));
  }

  /* The chips of a recipe: a fixed list, or one the operator's own list
     decides. Each chip is a name to show and the words behind it. */
  function chipValues(recipe) {
    const chips = typeof recipe.chips === 'function' ? recipe.chips() : recipe.chips;
    if (!Array.isArray(chips)) return [];
    return chips.map((entry) => (
      typeof entry === 'string'
        ? {label: entry, value: entry}
        : {label: entry.label, value: entry.value}
    ));
  }

  /* The prompt the screen sends: the recipe's own sentence, the "and…"
     line when the operator filled it in, and the line that keeps
     everything else the same. */
  function buildPrompt(recipe, choice, andText) {
    const body = recipe.build(choice);
    if (!recipe.keep) return body;
    const extra = String(andText || '').trim().replace(/\.+$/, '');
    const keep = typeof recipe.keep === 'function' ? recipe.keep() : recipe.keep;
    if (extra) {
      /* The extra change and the "keep" line must not contradict each
         other, so the keep line lets this one go. */
      const exception = recipeWord('recipe.photo.keep_exception', ', apart from the changes above.');
      return body + ' ' + recipeWord('recipe.photo.extra', 'Also: [[words]].', {words: extra}) + ' ' +
        keep.replace(/\.$/, exception);
    }
    return body + ' ' + keep;
  }

  /* An edit that is made of choices needs one before it can run. */
  function needsChoice(recipe) {
    return chipValues(recipe).length > 0 ||
      !!(recipe.groups && recipe.groups.length);
  }

  /* Whether the Advisor is on. It is on unless the operator turned it
     off, but the button only appears once the Mac has said so. */
  function advisorOn(preferences) {
    const stored = (preferences && preferences.advisor) || null;
    if (!stored) return false;
    return stored.enabled !== false;
  }

  /* What an app is still missing: the picture it needs after the first
     one. It is empty when nothing is missing. */
  function appMissing(app, pictures) {
    const list = pictures || [];
    const images = StudioMac.apps.imageInputs(app);
    for (let index = 1; index < images.length; index += 1) {
      const input = images[index];
      if (!input || !input.required) continue;
      if (!list[index - 1]) {
        return 'Add the ' + String(input.label || 'picture').toLowerCase() + '.';
      }
    }
    return '';
  }

  /* The pictures an app edit carries: the one it starts from, and the
     ones of its own inputs. */
  function appReferences(source, pictures) {
    return [source].concat(pictures || []).filter(Boolean).map((item) => ({
      job_id: item.jobId, artifact_id: item.artifactId || undefined
    }));
  }

  /* The apps of a picker, drawn into the list: the apps of a group under
     the name of the group, and the apps with no group of their own as
     they were. The search holds across every app, and a group whose apps
     are all gone keeps no heading. */
  function drawAppList(list, apps, query, onChoose) {
    ui.clear(list);
    StudioMac.apps.groupsOf(StudioMac.apps.search(apps, query)).forEach((group) => {
      if (group.name) list.appendChild(appGroupHeading(group.name));
      group.apps.forEach((app) => {
        const row = ui.el('li');
        const card = ui.el('button', 'recipe-row');
        card.setAttribute('data-testid', 'app-' + app.id);
        card.appendChild(ui.el('span', 'recipe-row-title', app.name));
        card.appendChild(ui.el('span', 'recipe-row-hint', app.summary));
        card.addEventListener('click', () => onChoose(app));
        row.appendChild(card);
        list.appendChild(row);
      });
    });
  }

  /* The name of a group of apps: a small heading over the apps of it. */
  function appGroupHeading(name) {
    const head = ui.el('li', 'field-label', name);
    head.setAttribute('data-testid', 'apps-group-' + String(name).toLowerCase());
    return head;
  }

  /* The edits this screen offers: one for every recipe. The apps are a
     menu of the other edits and not an edit of their own, so they are
     not a variant of the screen. */
  function photoEditVariants() {
    return RECIPES.filter((recipe) => !recipe.apps).map((recipe) => {
      const variant = {
        mode: recipe.id,
        choice: recipe.id,
        capability: 'edit',
        inputs: {required: ['reference_image'], optional: ['reference_images']}
      };
      return variant;
    });
  }

  /* What this screen would offer right now: the services that may do each
     edit, and the engines the edit is made with. */
  function offers(world) {
    const list = [];
    RECIPES.filter((recipe) => !recipe.apps).forEach((recipe) => {
      editConnectorsOf(recipe, world).forEach((spec) => {
        const cap = capabilityOf(spec, 'edit');
        enginesFor((cap && cap.engines) || []).forEach((engine) => {
          list.push({
            screen: '#photo-edits',
            mode: recipe.id,
            choice: recipe.id,
            connectorId: spec.id,
            capability: 'edit',
            engineId: engine ? engine.id : null,
            usable: Boolean(engine) && state.engineUsable(engine)
          });
        });
      });
    });
    return list;
  }

  StudioMac.screens['#photo-edits'] = {
    title: 'Photo edits',

    /* What this screen is: it changes a picture in one of the ways the
       recipes name. */
    contract: {
      variants: photoEditVariants()
    },

    /* The services this screen would offer right now, and the engines
       they draw with. */
    offers: offers,

    mount: function (root) {
      const model = {
        recipe: null,
        choice: null,
        styleGroup: '',
        styleName: '',
        other: '',
        and: '',
        prompt: '',
        builtPrompt: '',
        promptEdited: false,
        promptOpen: false,
        improve: null,
        levelChip: null,
        source: null,
        /* The edits that are running, each on its own service. */
        jobs: [],
        /* Redo a box: the box, as shares of the picture (0 to 1), and the
           optional second picture to copy from. */
        box: null,
        extra: null,
        /* Fix a spot: the picture to fix, its job and its artifact, and
           whether the operator has already written in the words. It is
           a presentation of one edit, and it goes when the screen is
           left. */
        fixSpot: null,
        options: {
          connectorId: null,
          /* The service the operator chose on this screen: a draft, a
             hand-over, a recipe, or the service they picked themselves.
             It wins over the saved default; the service the screen falls
             back on does not. */
          pickedConnectorId: null,
          engineId: null,
          width: null,
          height: null,
          shape: 'portrait',
          tier: 'standard',
          custom: false,
          editSize: 'match',
          speedLora: null,
          /* The LoRAs of the operator that ride the picture: each one
             with its own strength. */
          loras: []
        },
        /* The LoRAs that fit the service and the engine of now: the
           chips of the LoRA row are the ones the Mac says fit. */
        picker: state.loraPicker(),
        /* The apps: the ready-made edits, and the one that is chosen with
           the words that filled it and its extra pictures. */
        apps: [],
        app: null,
        appValues: {},
        appPictures: [],
        appQuery: '',
        /* Whether the settings of the edit are open. */
        settingsOpen: false,
        result: null,
        submitting: false,
        stopped: false,
        estimate: null,
        estimateKey: '',
        estimateFailed: false,
        /* The one line that says an engine was not available here and
           another one was taken instead. */
        engineNotice: ''
      };

      /* The nodes the Agent panel may point at: the row of the chips, the
         field of the words. They are marked when the screen paints, and
         the mark is nothing but a name. */
      const agentNodes = {};
      /* The Improve buttons of this screen: they wait for the preferences
         of the Mac before they show themselves. */
      const improveButtons = [];

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'photo-edits');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Photo edits'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('photo-tools'));
      /* The one gear: the picture options, in the same sheet that every
         other tool opens from its own gear. */
      const options = ui.optionsPanel({
        testid: 'photo-edits-options',
        closeTestid: 'photo-edits-options-close',
        paint: (host) => paintOptions(host)
      });
      header.appendChild(options.gear);
      screen.appendChild(header);

      const body = ui.el('div');
      body.style.display = 'flex';
      body.style.flexDirection = 'column';
      body.style.gap = 'var(--studio-space-4)';
      screen.appendChild(body);

      root.appendChild(screen);

      function editConnectors() {
        return editConnectorsOf(model.recipe);
      }

      /* How many pictures an engine may carry on this Mac: the model
         says what it can take and the operator says how many this Mac
         will do. The bootstrap carries the limit of every engine, so the
         number is never guessed here. */
      function maxReferences(engine) {
        return state.maxReferences(engine, 'edit', model.options.engineId);
      }

      /* The line that says how many pictures this engine takes. */
      function referenceLimitText(engine) {
        const name = state.engineLabel(engine) ||
          state.engineNameOf(model.options.engineId) || 'this engine';
        return 'Up to ' + maxReferences(engine) + ' pictures with ' + name +
          ': remove one to add another.';
      }

      /* The service this screen starts on, when the operator saved one
         for it in Settings. A service that is switched off keeps its
         place in the memory: the screen asks the Mac what is on offer
         and puts another choice in its place. */
      function savedRunOn() {
        const preferences = state.preferences();
        const saved = (preferences && preferences.run_on_by_screen) || null;
        const id = saved ? saved.photo_edits : null;
        return id ? String(id) : null;
      }

      function selectDefaults() {
        const list = editConnectors();
        if (!list.length) {
          model.options.connectorId = null;
          model.options.engineId = null;
          model.engineNotice = 'Not available with your services.';
          return;
        }
        if (model.engineNotice === 'Not available with your services.') model.engineNotice = '';
        /* The service of the operator comes first, then the one they
           saved for this screen, then the first service this Mac
           publishes. */
        const saved = savedRunOn();
        const wanted = state.pickRunOn(list, model.options.pickedConnectorId, saved);
        let spec = list.filter((item) => item.id === wanted)[0];
        if (!spec) spec = list[0];
        const moved = spec.id !== model.options.connectorId;
        /* The screen moved to the service of Settings, and not by a
           choice of the operator: what the service before offered is not
           kept, and nothing is said about it. */
        const bySaved = !!(moved && saved && spec.id === saved &&
          !model.options.pickedConnectorId);
        model.options.connectorId = spec.id;
        const cap = state.capability(spec.id, 'edit');
        const engines = enginesFor((cap && cap.engines) || []);
        /* Another service has other engines and other sizes: what the
           service before offered is not kept, and nothing is said about
           it. */
        if (bySaved) {
          model.options.engineId = '';
          model.options.width = null;
          model.options.height = null;
          model.options.custom = false;
        }
        /* An engine that cannot run here is not kept: a draft may name one,
           and this Mac says it cannot run. Another engine takes its place,
           and one line says so. */
        const choice = state.chooseEngine(engines, {
          wantedId: model.options.engineId
        });
        const engine = choice.engine;
        if (choice.replaced) {
          model.engineNotice =
            (choice.wanted ? state.engineLabel(choice.wanted) : state.engineNameOf(choice.wantedId)) +
            ' is not available here; using ' + state.engineLabel(engine) + '.';
        }
        model.options.engineId = engine ? engine.id : null;
        if (engine && (model.options.speedLora === null || model.options.speedLora === undefined)) {
          model.options.speedLora = engine.default_speed_lora === true;
        }
        if (engine) selectSize(engine);
        /* The line that says an engine was not available here. */
        paintEngineNotice();
        /* The LoRAs of the service and the engine of now are asked for
           again when one of them changes. */
        syncLoras();
      }

      /* The size the edit starts from: the size that is chosen right now,
         or the one this Mac has proven. */
      function selectSize(engine) {
        const sizes = ui.engineSizes(engine);
        if (model.options.width && model.options.height) return;
        const proven = sizes.filter((item) => item.proven !== false);
        const size = (proven.length ? proven[0] : (sizes[0] || null));
        if (!size) return;
        model.options.width = size.width;
        model.options.height = size.height;
        if (size.shape) {
          model.options.shape = size.shape;
          model.options.tier = size.tier;
        }
      }

      /* The size the edit would be made at, and whether it follows the
         first picture instead. */
      function sizeChoice() {
        let mode = model.options.custom ? 'custom' : 'shape';
        if (model.options.editSize === 'match') mode = 'match';
        return {
          mode: mode,
          shape: model.options.shape,
          tier: model.options.tier,
          width: model.options.width,
          height: model.options.height
        };
      }

      /* The choice the operator made. */
      function applySizeChoice(choice) {
        model.options.shape = choice.shape;
        model.options.tier = choice.tier;
        model.options.custom = choice.mode === 'custom';
        model.options.width = choice.width;
        model.options.height = choice.height;
        model.options.editSize = choice.mode === 'match' ? 'match' : 'set';
      }

      /* ---- the LoRA row ---- */

      /* The LoRAs that fit the service and the engine of now. The Mac
         has already said which ones fit: the client never filters them
         by family. */
      function lorasOf() {
        return model.picker.itemsFor(model.options.connectorId, model.options.engineId);
      }

      /* Whether the list of the service and the engine of now has come. */
      function lorasReady() {
        return model.picker.readyFor(model.options.connectorId, model.options.engineId);
      }

      /* The LoRAs the operator has chosen: a list of {loraId, strength}. */
      function chosenLoras() {
        return state.chosenLoras(model.options.loras);
      }

      /* The strength one chosen LoRA pushes with. A strength that was not
         set yet is the one the LoRA was saved with. */
      function strengthOf(item) {
        return state.strengthOf(model.options.loras, lorasOf(), item);
      }

      /* A chip turns its LoRA on, and off again. A fifth LoRA is refused:
         the screen says so rather than losing the tap. */
      function toggleLora(lora) {
        const turned = state.toggleLora(model.options.loras, lora, MAX_LORAS);
        model.options.loras = turned.list;
        return turned.said;
      }

      /* The strength of one chosen LoRA. */
      function setLoraStrength(loraId, value) {
        model.options.loras = state.setLoraStrength(
          model.options.loras, loraId, value);
      }

      function loraGroupFor(connectorLabel) {
        return ui.loraControls({
          loras: lorasOf(),
          selected: chosenLoras(),
          connectorLabel: connectorLabel,
          chipTestid: 'recipe-lora',
          onToggle: toggleLora,
          onToggled: () => {
            options.refresh();
            paintRecipe();
          },
          strengthOf: strengthOf,
          onStrengthChange: (item, value) => setLoraStrength(item.loraId, value)
        });
      }

      /* A LoRA of another model is not kept: the engine may not draw with
         it. The name of the ones that were put back is returned, so that
         the screen can say so. */
      function dropForeignLora(loaded, previous) {
        const list = chosenLoras();
        if (!list.length) return '';
        /* The list of now has not come yet: nothing is put back now. */
        if (!loaded) return '';
        const dropped = state.dropForeignLoras(list, loaded, previous);
        model.options.loras = dropped.list;
        return dropped.said;
      }

      /* The engine of one service, by its id: it says the name of the
         engine in the line that says a LoRA was put back. */
      function engineOf(connectorId, engineId) {
        const cap = state.capability(connectorId, 'edit');
        const engines = enginesFor((cap && cap.engines) || []);
        return engines.filter((item) => item.id === engineId)[0] || null;
      }

      /* The LoRAs of the service and the engine of now. The Mac is asked
         again when the service or the engine changes; the answer of an
         older question is put away. */
      function syncLoras() {
        const connectorId = model.options.connectorId;
        const engineId = model.options.engineId;
        if (!connectorId || !engineId) return Promise.resolve(null);
        /* The Mac has already been asked about this service and this
           engine: the answer that is on its way is the answer. */
        if (model.picker.askedFor(connectorId, engineId)) {
          return model.picker.waiting();
        }
        return loadLoras(connectorId, engineId);
      }

      /* The LoRAs of one service and one engine. An answer of an older
         question says nothing about the service and the engine of now:
         it is put away, and the list of now is left as it is. */
      async function loadLoras(connectorId, engineId) {
        /* The list the LoRAs were chosen from: it says the name of the
           ones that are put back. */
        const previous = model.picker.lastItems();
        const engine = engineOf(connectorId, engineId);
        let items;
        try {
          items = await model.picker.load(connectorId, engineId);
        } catch (err) {
          if (model.stopped) return;
          model.engineNotice = StudioMac.api.messageOf(err);
          paintEngineNotice();
          options.refresh();
          return;
        }
        if (!items || model.stopped) return;
        /* The LoRAs that do not fit the engine of now are put back, and
           the screen says so. */
        const dropped = dropForeignLora(items, previous);
        if (dropped) {
          model.engineNotice = (model.engineNotice ? model.engineNotice + ' ' : '') +
            dropped + ' was put back: it does not fit ' +
            (state.engineLabel(engine) || state.engineNameOf(engineId)) + '.';
          paintEngineNotice();
        }
        /* The chips of the LoRA row are the ones of the engine of now. */
        options.refresh();
      }

      /* ---- the estimate ---- */

      /* An edit always carries one picture: the one it starts from. The
         estimate is asked for again when the service or the speed setting
         changes. */
      let estimateTimer = null;

      /* The size the request would carry. An edit that follows its first
         picture has no size of its own. */
      function sizeForRequest() {
        if (model.options.editSize === 'match') {
          return {width: null, height: null};
        }
        return {width: model.options.width, height: model.options.height};
      }

      function estimateKey() {
        const size = sizeForRequest();
        return [
          model.options.connectorId || '',
          model.options.engineId || '',
          size.width || '',
          size.height || '',
          model.options.speedLora === false ? '0' : '1'
        ].join('|');
      }

      function scheduleEstimate() {
        if (model.stopped) return;
        if (estimateKey() === model.estimateKey) return;
        if (estimateTimer) global.clearTimeout(estimateTimer);
        estimateTimer = global.setTimeout(refreshEstimate, 300);
      }

      async function refreshEstimate() {
        estimateTimer = null;
        if (model.stopped) return;
        model.estimateKey = estimateKey();
        const size = sizeForRequest();
        const value = await StudioMac.api.estimate({
          connectorId: model.options.connectorId,
          engineId: model.options.engineId,
          capability: 'edit',
          refs: 1,
          speedLora: model.options.speedLora,
          width: size.width,
          height: size.height
        });
        if (model.stopped) return;
        model.estimate = value;
        /* The Mac did not answer: the estimate is asked for again the next
           time something changes. */
        model.estimateFailed = !value;
        if (!value) model.estimateKey = '';
        /* The line about the waiting time is changed in place, so that
           the operator keeps what they are typing. */
        const wait = body.querySelector('[data-testid="recipe-estimate"]');
        if (wait) wait.textContent = estimateText();
        else if (model.recipe) paintRecipe();
      }

      /* How long the edit takes, in the words of this Mac's own renders. */
      function estimateText() {
        if (!model.estimate) {
          return model.estimateFailed ? 'How long this takes is not known yet.'
            : 'Working out how long this takes…';
        }
        const words = StudioMac.fmt.rangeWords(model.estimate.low_s, model.estimate.high_s);
        return (words === 'under a minute' ? 'Under a minute' : 'About ' + words) + '.';
      }

      /* The estimate of the job that is running. */
      function jobEstimateOf(job) {
        if (!job || job.estimate_s === null || job.estimate_s === undefined) return null;
        const expected = Number(job.estimate_s) || 0;
        const high = Number(job.high_s) || Math.round(expected * 1.25);
        return {estimate_s: expected, high_s: high};
      }

      /* ---- the list of recipes ---- */

      /* The status line of this screen. It is rebuilt with the screen, so
         it is looked up rather than kept. */
      function statusBox() {
        return body.querySelector('[data-testid="recipe-status"]');
      }

      /* The line that says an engine was not available here, and another
         one took its place. */
      function paintEngineNotice() {
        const box = statusBox();
        if (!box || !model.engineNotice) return;
        box.className = 'status status--warn';
        box.textContent = model.engineNotice;
      }

      /* The work that is being made: how long it has been going on, and the
         way to stop it. */
      function paintWork() {
        /* Every edit that is running has its own line and its own Cancel:
           an edit on this Mac does not hold up one on a cloud service. */
        model.jobs.forEach((entry) => {
          if (entry.work) entry.work.stop();
          const card = ui.el('div', 'card');
          card.setAttribute('data-testid', 'recipe-working');
          card.appendChild(ui.el('div', 'field-label', entry.label || 'Edit'));
          entry.work = ui.workingStatus({
            startedAt: entry.startedAt,
            estimate: function () { return entry.estimate; }
          });
          card.appendChild(entry.work.node);
          const cancel = ui.button('ds-btn ds-btn--secondary', 'Cancel', () => cancelJob(entry), {icon: 'close'});
          cancel.setAttribute('data-testid', 'recipe-cancel');
          card.appendChild(cancel);
          body.appendChild(card);
        });
      }

      /* The running edits are kept for this session, so leaving the screen
         and coming back finds them again. */
      function saveJobs() {
        if (model.jobs.length) {
          ui.saveWork(ui.WORK_KEYS.edits, {
            jobs: model.jobs.map((entry) => ({
              jobId: entry.jobId, startedAt: entry.startedAt, label: entry.label
            }))
          });
        } else {
          ui.clearWork(ui.WORK_KEYS.edits);
        }
      }

      function paintList() {
        ui.clear(body);
        paintWork();
        /* The edits are a plain list: what it is, and one sentence about
           it. The icon of every one of them said nothing. */
        const list = ui.el('ul', 'recipe-list');
        RECIPES.forEach((recipe) => {
          const row = ui.el('li');
          const card = ui.el('button', 'recipe-row');
          card.setAttribute('data-testid', 'recipe-' + recipe.id);
          card.appendChild(ui.el('span', 'recipe-row-title', recipe.label));
          if (recipe.hint) {
            card.appendChild(ui.el('span', 'recipe-row-hint', recipe.hint));
          }
          card.addEventListener('click', () => openRecipe(recipe));
          row.appendChild(card);
          list.appendChild(row);
        });
        body.appendChild(list);
      }

      /* ---- one recipe ---- */

      function openRecipe(recipe, keepFixSpot) {
        model.recipe = recipe;
        model.result = null;
        /* Fix a spot is a presentation of one edit: an ordinary recipe
           opens without it. */
        if (!keepFixSpot) model.fixSpot = null;
        /* Every recipe starts without a choice: the operator picks one. */
        model.choice = '';
        model.styleGroup = '';
        model.styleName = '';
        model.other = '';
        model.and = '';
        model.prompt = '';
        model.builtPrompt = '';
        model.promptEdited = false;
        model.promptOpen = false;
        model.box = null;
        model.extra = null;
        /* The apps start over too: no app, no words, no pictures. */
        model.app = null;
        model.appValues = {};
        model.appPictures = [];
        model.appQuery = '';
        /* A box is redrawn only where ComfyUI runs: the service follows. */
        selectDefaults();
        rebuildPrompt();
        paintRecipe();
        scheduleEstimate();
      }

      /* ---- the choices ---- */

      /* The words the operator has chosen, in the shape the recipe wants.
         It is empty when nothing has been picked yet. */
      function currentChoice(recipe) {
        if (recipe.groups) {
          /* The free box takes over from the chips when it is filled. */
          const other = String(model.other || '').trim();
          if (other) return recipeWord('recipe.photo.custom_style', 'a [[style]] style', {style: other});
          if (model.styleGroup && model.styleName) {
            const group = recipe.groups.filter((g) => g.key === model.styleGroup)[0];
            const option = group
              ? group.options.filter((o) => o.name === model.styleName)[0]
              : null;
            if (option) return option.phrase;
          }
          return '';
        }
        return String(model.choice || '').trim();
      }

      /* The prompt the edit will use, rebuilt from the choices. The
         operator's own words in the prompt box win over it. */
      function rebuildPrompt() {
        const recipe = model.recipe;
        if (!recipe) return;
        /* Fix a spot: the words of the operator are the prompt, exactly
           as they stand. The sentence of the box recipe is not wrapped
           around them. */
        if (model.fixSpot) {
          model.builtPrompt = String(model.choice || '').trim();
          if (!model.promptEdited) model.prompt = model.builtPrompt;
          return;
        }
        if (recipe.apps) {
          model.builtPrompt = model.app
            ? StudioMac.apps.promptOf(model.app, model.appValues)
            : '';
          if (!model.promptEdited) model.prompt = model.builtPrompt;
          return;
        }
        const choice = currentChoice(recipe);
        model.builtPrompt = choice ? buildPrompt(recipe, choice, model.and) : '';
        if (!model.promptEdited) model.prompt = model.builtPrompt;
      }

      /* The prompt box follows the built prompt until the operator takes
         it over with their own words. */
      function syncPromptBox() {
        const area = body.querySelector('[data-testid="recipe-prompt-text"]');
        if (area && !model.promptEdited) area.value = model.prompt || '';
      }

      /* What the Advisor may be told about this request: the engine, the
         picture the edit starts from, the style and the extra words. The
         server takes away whatever the level does not allow. */
      function advisorDetails() {
        const details = {
          capability: 'edit',
          references: []
        };
        if (model.options.engineId) details.engine_id = model.options.engineId;
        if (model.source && model.source.jobId) {
          details.references.push({
            n: 1,
            role: 'source',
            job_id: model.source.jobId,
            artifact_id: model.source.artifactId || undefined
          });
        }
        /* The style the operator chose, and the extra words with it. */
        if (model.recipe && model.recipe.id === 'cartoon') {
          const choice = currentChoice(model.recipe);
          if (choice) details.style = String(choice).slice(0, 200);
        }
        if (model.and) details.extra = String(model.and).slice(0, 300);
        return details;
      }

      /* How many pictures the request carries: the Advisor says so in the
         question it asks. */
      function advisorPictureCount() {
        return advisorDetails().references.length;
      }

      /* The chips of one group of choices. The chip shows the name; the
         words behind it are what go into the prompt. */
      function paintChips(recipe) {
        const chips = ui.el('div', 'chips');
        markAgentNode('choice', chips);
        chipValues(recipe).forEach((entry) => {
          const chip = ui.button('chip', entry.label, () => {
            model.choice = entry.value;
            rebuildPrompt();
            paintRecipe();
          });
          chip.setAttribute('data-testid', 'recipe-chip');
          if (model.choice === entry.value) chip.classList.add('is-on');
          chips.appendChild(chip);
        });
        body.appendChild(chips);
      }

      /* The style edit has two groups of chips: the looks and the famous
         artists. */
      function paintGroups(recipe) {
        recipe.groups.forEach((group) => {
          const box = ui.el('div');
          const label = ui.el('div', 'field-label', group.label);
          label.setAttribute('data-testid', 'recipe-group-' + group.key);
          box.appendChild(label);
          const chips = ui.el('div', 'chips');
          markAgentNode('style', chips);
          group.options.forEach((option) => {
            const chip = ui.button('chip', option.name, () => {
              model.styleGroup = group.key;
              model.styleName = option.name;
              /* A chip and the free box cannot both be the choice. */
              model.other = '';
              rebuildPrompt();
              paintRecipe();
            });
            chip.setAttribute('data-testid', 'recipe-chip');
            if (!String(model.other || '').trim() &&
                model.styleGroup === group.key &&
                model.styleName === option.name) {
              chip.classList.add('is-on');
            }
            chips.appendChild(chip);
          });
          box.appendChild(chips);
          body.appendChild(box);
        });
      }

      /* The recipe's own box of words. */
      /* The edit's word fields share the same Advisor and repaint path. */
      function improveField(input, apply, revert) {
        const recipe = model.recipe;
        const app = model.app;
        const update = (value, change) => {
          if (model.stopped || model.recipe !== recipe || model.app !== app) return;
          change(value);
          rebuildPrompt();
          paintRecipe();
        };
        const tools = ui.el('div', 'row prompt-tools');
        const improve = ui.advisor.button(() => {
          ui.advisor.improve({
            readPrompt: () => input.value,
            mode: recipe.id === 'cartoon' ? 'style' : 'edit',
            details: advisorDetails,
            pictures: advisorPictureCount,
            button: improve,
            onApply: (value) => update(value, apply),
            onRevert: (value) => update(value, revert || apply)
          });
        });
        improve.hidden = !advisorOn(state.preferences());
        improveButtons.push(improve);
        tools.appendChild(improve);
        return tools;
      }

      function paintText(recipe) {
        const field = ui.el('label', 'field');
        markAgentNode('words', field);
        /* Fix a spot: the words are the whole prompt, and a prompt may
           be as long as six thousand letters. */
        const fix = Boolean(model.fixSpot);
        field.appendChild(ui.el('span', 'field-label',
          fix ? 'What should change' : recipe.text.label));
        const input = (fix || recipe.text.maxLength > 200)
          ? ui.el('textarea', 'textarea') : ui.el('input', 'input');
        if (input.tagName === 'TEXTAREA') input.rows = 4;
        input.maxLength = fix ? 6000 : (recipe.text.maxLength || 80);
        input.placeholder = recipe.text.placeholder || '';
        input.value = model.choice || '';
        input.setAttribute('data-testid', 'recipe-text');
        input.addEventListener('input', () => {
          model.choice = input.value;
          /* Words the operator has written are never overwritten by an
             answer that arrives late. */
          if (model.fixSpot) model.fixSpot.typed = true;
          rebuildPrompt();
          syncPromptBox();
        });
        field.appendChild(ui.withClear(input));

        let typedBefore = false;
        field.appendChild(improveField(input, (value) => {
          typedBefore = Boolean(model.fixSpot && model.fixSpot.typed);
          model.choice = value;
          if (model.fixSpot) model.fixSpot.typed = true;
        }, (value) => {
          model.choice = value;
          if (model.fixSpot) model.fixSpot.typed = typedBefore;
        }));
        body.appendChild(field);
      }

      /* The free box of the style edit: it takes over from the chips. */
      function paintOther(recipe) {
        const box = ui.el('div', 'field');
        const label = ui.el('label', 'field-label', recipe.other.label);
        label.setAttribute('for', 'recipe-other-' + recipe.id);
        const input = ui.el('input', 'input');
        markAgentNode('other_style', input);
        input.id = 'recipe-other-' + recipe.id;
        input.maxLength = recipe.other.maxLength || 80;
        input.placeholder = recipe.other.placeholder || '';
        input.value = model.other || '';
        input.setAttribute('data-testid', 'recipe-other');
        input.addEventListener('input', () => {
          model.other = input.value;
          rebuildPrompt();
          syncPromptBox();
        });
        box.appendChild(label);
        box.appendChild(input);
        box.appendChild(improveField(input, (value) => { model.other = value; }));
        body.appendChild(box);
      }

      /* The extra change that goes with the choice. */
      function paintAnd(recipe) {
        const box = ui.el('div', 'field');
        const label = ui.el('label', 'field-label', 'and…');
        label.setAttribute('for', 'recipe-and-input');
        const input = ui.el('input', 'input');
        markAgentNode('and', input);
        input.id = 'recipe-and-input';
        input.maxLength = 300;
        input.placeholder = 'e.g. give them blue hair and add falling snow';
        input.value = model.and || '';
        input.setAttribute('data-testid', 'recipe-and');
        input.addEventListener('input', () => {
          model.and = input.value;
          rebuildPrompt();
          syncPromptBox();
        });
        box.appendChild(label);
        box.appendChild(input);
        box.appendChild(improveField(input, (value) => { model.and = value; }));
        box.appendChild(ui.el('div', 'field-hint',
          'Anything else the edit should do, in your own words.'));
        body.appendChild(box);
      }

      /* ---- the apps ---- */

      /* The apps: a list to choose from, and a search that narrows it.
         The search repaints the list only, so the words in it are not
         lost while they are typed. */
      function paintAppList() {
        const search = ui.el('input', 'input');
        search.placeholder = 'Search apps';
        search.value = model.appQuery;
        search.setAttribute('data-testid', 'apps-search');
        const list = ui.el('ul', 'recipe-list');
        list.setAttribute('data-testid', 'apps-list');
        markAgentNode('app', list);
        search.addEventListener('input', () => {
          model.appQuery = search.value;
          fillAppList(list);
        });
        body.appendChild(search);
        body.appendChild(list);
        fillAppList(list);
      }

      /* The apps that hold the words of the search. */
      function fillAppList(list) {
        if (!model.apps.length) {
          ui.clear(list);
          list.appendChild(ui.el('li', 'field-hint', 'Reading the apps…'));
          return;
        }
        drawAppList(list, model.apps, model.appQuery, chooseApp);
      }

      /* The app that is chosen: its words are the words of the edit, and
         it starts with the choices of its own defaults. */
      function chooseApp(app) {
        model.app = app;
        model.appValues = StudioMac.apps.defaults(app);
        model.appPictures = [];
        model.promptEdited = false;
        rebuildPrompt();
        paintRecipe();
      }

      /* The app that is chosen: its name, its summary and its inputs. */
      function paintApp() {
        const app = model.app;
        body.appendChild(ui.el('div', 'field-hint', app.summary || ''));
        body.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Other app', () => {
          model.app = null;
          paintRecipe();
        }, {testid: 'apps-change'}));
        (app.inputs || []).forEach((input) => {
          if (!input || !input.id || input.type === 'image') return;
          if (input.type === 'select') body.appendChild(paintAppSelect(input));
          else if (input.type === 'text' || input.type === 'textarea') {
            body.appendChild(paintAppText(input));
          }
        });
      }

      /* A choice of the app: the chips of its options. */
      function paintAppSelect(input) {
        const box = ui.el('div');
        markAgentNode('app_' + input.id, box);
        box.appendChild(ui.el('div', 'field-label', input.label));
        const chips = ui.el('div', 'chips');
        (input.options || []).forEach((option) => {
          const chip = ui.button('chip', option.label || option.value, () => {
            model.appValues[input.id] = option.value;
            rebuildPrompt();
            syncPromptBox();
            paintRecipe();
          }, {testid: 'app-input-' + input.id});
          if (model.appValues[input.id] === option.value) chip.classList.add('is-on');
          chips.appendChild(chip);
        });
        box.appendChild(chips);
        return box;
      }

      /* The words of the app: a box to write them in. */
      function paintAppText(input) {
        const field = ui.el('label', 'field');
        markAgentNode('app_' + input.id, field);
        field.appendChild(ui.el('span', 'field-label', input.label));
        const box = input.type === 'textarea'
          ? ui.el('textarea', 'textarea')
          : ui.el('input', 'input');
        if (input.type === 'textarea') box.rows = 3;
        box.maxLength = input.type === 'textarea' ? 2000 : 600;
        box.placeholder = input.help || '';
        box.value = model.appValues[input.id] || '';
        box.setAttribute('data-testid', 'app-input-' + input.id);
        box.addEventListener('input', () => {
          model.appValues[input.id] = box.value;
          rebuildPrompt();
          syncPromptBox();
        });
        field.appendChild(box);
        field.appendChild(improveField(box, (value) => { model.appValues[input.id] = value; }));
        return field;
      }

      /* The extra pictures of the app: the ones after the first. */
      function paintAppPictures() {
        const images = StudioMac.apps.imageInputs(model.app);
        const cards = [];
        for (let index = 1; index < images.length; index += 1) {
          cards.push(paintAppPicture(images[index], index));
        }
        return cards;
      }

      /* One extra picture of the app: the picture it needs. */
      function paintAppPicture(input, index) {
        const box = ui.el('div', 'card');
        box.setAttribute('data-testid', 'app-picture-' + (index + 1));
        markAgentNode('picture_' + (index + 1), box);
        box.appendChild(ui.el('div', 'field-label',
          input.label || ('Picture ' + (index + 1))));
        const picture = model.appPictures[index - 1];
        if (picture) {
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = picture.url;
          image.alt = input.label || 'The picture';
          preview.appendChild(image);
          box.appendChild(preview);
        } else {
          box.appendChild(ui.el('div', 'field-hint', 'No picture chosen yet.'));
        }
        const row = ui.el('div', 'row');
        row.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Choose', async () => {
          const job = await ui.pickJob({title: 'Choose a picture'});
          if (!job) return;
          const artifact = job.artifacts[0];
          model.appPictures[index - 1] = {
            jobId: job.job_id,
            url: artifact.url || StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)
          };
          paintRecipe();
        }, {testid: 'app-picture-choose-' + (index + 1), icon: 'image'}));
        if (picture) {
          row.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Remove', () => {
            model.appPictures[index - 1] = null;
            paintRecipe();
          }, {testid: 'app-picture-remove-' + (index + 1), icon: 'close'}));
        }
        box.appendChild(row);
        return box;
      }

      /* The name of the picture the edit starts from: the app says what
         its first picture is called. */
      function sourceLabel() {
        if (model.recipe && model.recipe.id === 'style') return 'The style picture';
        if (model.recipe && model.recipe.apps && model.app) {
          const images = StudioMac.apps.imageInputs(model.app);
          if (images[0] && images[0].label) return images[0].label;
        }
        return 'The picture';
      }

      /* The button that goes back to the list of edits. */
      function backButton() {
        return ui.iconButton('back', 'All edits', () => {
          model.recipe = null;
          /* Fix a spot is a presentation of one edit: it goes with it. */
          model.fixSpot = null;
          options.close();
          paintList();
        }, {testid: 'recipe-back'});
      }

      /* The bar of the app list: the way back, and nothing else. */
      function appBar() {
        const bar = ui.el('div', 'create-bar');
        bar.appendChild(backButton());
        return bar;
      }

      /* The operator wrote the whole prompt by hand: those words are what
         is sent, so the short "what to change" field may stay empty. */
      function ownPrompt() {
        return Boolean(!model.fixSpot && model.promptEdited &&
          String(model.prompt || '').trim());
      }

      /* ---- the prompt the operator can change ---- */

      function paintPrompt() {
        const details = ui.el('details', 'step');
        details.open = model.promptOpen;
        details.setAttribute('data-testid', 'recipe-prompt');
        details.appendChild(ui.el('summary', '', 'Edit prompt'));
        const step = ui.el('div', 'step-body');
        details.appendChild(step);

        const area = ui.el('textarea', 'textarea');
        markAgentNode('prompt', area);
        area.rows = 5;
        area.maxLength = 6000;
        area.placeholder = 'The words the edit will use.';
        area.value = model.prompt || '';
        area.setAttribute('data-testid', 'recipe-prompt-text');

        const reset = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Reset prompt', () => {
            model.promptEdited = false;
            model.prompt = model.builtPrompt;
            area.value = model.prompt;
            reset.hidden = true;
          });
        reset.setAttribute('data-testid', 'recipe-prompt-reset');
        reset.hidden = !model.promptEdited;

        /* The operator has the last word: what they type is what is
           sent, and the built prompt is kept for the reset button. */
        area.addEventListener('input', () => {
          model.prompt = area.value;
          model.promptEdited = true;
          reset.hidden = false;
        });

        /* The Advisor: better words for the same edit. The button stays
           hidden until the preferences say the Advisor is on. */
        let editedBefore = false;
        const improve = ui.advisor.button(() => {
          ui.advisor.improve({
            readPrompt: () => area.value,
            mode: model.recipe && model.recipe.id === 'cartoon' ? 'style' : 'edit',
            details: advisorDetails,
            pictures: advisorPictureCount,
            button: improve,
            onOpen: () => {
              details.open = true;
              model.promptOpen = true;
            },
            onApply: (suggestion) => {
              editedBefore = model.promptEdited;
              area.value = suggestion;
              model.prompt = suggestion;
              model.promptEdited = true;
              reset.hidden = false;
            },
            onRevert: (before) => {
              area.value = before;
              model.prompt = before;
              model.promptEdited = editedBefore;
              reset.hidden = !editedBefore;
            }
          });
        });

        step.appendChild(ui.withClear(area));
        const promptTools = ui.el('div', 'row');
        promptTools.appendChild(reset);
        promptTools.appendChild(improve);
        /* The level the Advisor sees: the chip opens a sheet that changes
           it for this request only. */
        const levelChip = ui.advisor.levelChip();
        promptTools.appendChild(levelChip);
        /* A repaint after the preferences came must show them at once,
           as the other word fields do: the load does not run again. */
        const advisorShown = advisorOn(state.preferences());
        improve.hidden = !advisorShown;
        levelChip.hidden = !advisorShown;
        model.improve = improve;
        model.levelChip = levelChip;
        step.appendChild(promptTools);
        step.appendChild(ui.el('div', 'field-hint',
          'Your own words are sent as they stand here.'));

        details.addEventListener('toggle', () => {
          if (!details.isConnected) return;
          model.promptOpen = details.open;
        });

        body.appendChild(details);
      }

      /* The field the operator is typing in, so that a repaint does not
         take the caret away. Only a field of this screen is kept: the
         focus of another screen is none of this one's business. The name
         of the field is what finds it again; the place in the list is
         not, because the list moves. */
      function snapshotFocus() {
        const doc = global.document;
        const active = doc && doc.activeElement;
        if (!active || !body.contains(active)) return null;
        const tag = String(active.tagName || '').toLowerCase();
        if (tag !== 'input' && tag !== 'textarea') return null;
        const testid = active.getAttribute && active.getAttribute('data-testid');
        if (!testid) return null;
        if (typeof active.selectionStart !== 'number' ||
            typeof active.selectionEnd !== 'number') return null;
        return {
          testid: testid,
          start: active.selectionStart,
          end: active.selectionEnd,
          direction: active.selectionDirection || 'none',
          scrollTop: Number(active.scrollTop) || 0
        };
      }

      /* The same field, with the same caret in it. */
      function restoreFocus(snapshot) {
        if (!snapshot) return;
        const field = body.querySelector('[data-testid="' + snapshot.testid + '"]');
        if (!field) return;
        if (typeof field.focus === 'function') field.focus();
        if (typeof field.setSelectionRange === 'function') {
          field.setSelectionRange(snapshot.start, snapshot.end, snapshot.direction);
        }
        field.scrollTop = snapshot.scrollTop;
      }

      /* The engine card: the engine that makes the edit, the service it
         runs on and what the edit costs. The card is the first thing in
         the form, so that the operator knows what makes the edit before
         they fill it in. Its Change opens the options of this screen,
         where the service and the engine are chosen.

         The engines of the service of now are the ones of this edit: an
         edit with an engine of its own never gets the others. */
      function paintEngineCard() {
        const spec = state.connector(model.options.connectorId);
        const engines = enginesOfService(model.options.connectorId);
        const engine = engines.filter((item) => item.id === model.options.engineId)[0];
        const where = [];
        if (spec) {
          where.push(spec.label || spec.id);
          const cost = costText();
          if (cost) where.push(cost);
        }
        const card = ui.engineCard({
          testid: 'photo-edits-engine',
          name: engine ? state.engineLabel(engine)
            : (spec ? 'No engine ready' : 'No service ready'),
          where: where.join(' · '),
          onChange: () => options.open(),
          changeTestid: 'photo-edits-engine-change'
        });
        return card.root;
      }

      /* What the edit costs: nothing for a service that says the edit is
         free, and the price the Mac knows for the engine of now. */
      function costText() {
        const spec = state.connector(model.options.connectorId);
        if (!spec) return '';
        const capability = state.capability(spec.id, 'edit');
        if (capability && capability.free === true) return 'Free';
        return ui.costFor(spec, {
          capability: 'edit',
          engineId: model.options.engineId,
          subject: 'picture'
        });
      }

      function paintRecipe() {
        const focus = snapshotFocus();
        improveButtons.length = 0;
        ui.clear(body);
        const recipe = model.recipe;
        const fix = Boolean(model.fixSpot);

        /* The engine card is at the top of the form. The list of the apps
           is a list, not a form, and has no card. */
        if (!(recipe.apps && !model.app)) body.appendChild(paintEngineCard());

        const title = fix ? 'Fix a spot'
          : ((recipe.apps && model.app) ? model.app.name : recipe.label);
        body.appendChild(ui.el('h2', 'section-title', title));

        /* The apps: first the list of them, and then the one that is
           chosen with its own inputs. */
        if (recipe.apps && !model.app) {
          paintAppList();
          body.appendChild(appBar());
          paintWork();
          restoreFocus(focus);
          return;
        }
        if (recipe.apps) {
          paintApp();
        } else {
          if (recipe.groups && recipe.groups.length) paintGroups(recipe);
          if (chipValues(recipe).length) paintChips(recipe);
          if (recipe.text) paintText(recipe);
          if (recipe.other) paintOther(recipe);
          if (recipe.and) paintAnd(recipe);
        }

        /* Fix a spot: the words in the field are the prompt, so the
           folded prompt is not shown a second time. */
        if (!fix) paintPrompt();

        const sourceBox = ui.el('div', 'card');
        markAgentNode('picture', sourceBox);
        sourceBox.appendChild(ui.el('div', 'field-label', sourceLabel()));
        if (model.source && recipe.box) {
          sourceBox.appendChild(paintBoxPicker());
        } else if (model.source) {
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = model.source.url;
          image.alt = 'The picture to edit';
          preview.appendChild(image);
          sourceBox.appendChild(preview);
        } else if (fix) {
          sourceBox.appendChild(ui.el('div', 'field-hint', 'The picture is on its way.'));
        } else {
          sourceBox.appendChild(ui.el('div', 'field-hint', 'No picture chosen yet.'));
        }
        /* Fix a spot: the picture is the one that was asked for, so it
           is not chosen again here. */
        if (!fix) sourceBox.appendChild(paintSourcePicker());
        body.appendChild(sourceBox);
        if (recipe.box && !fix) body.appendChild(paintExtra());
        if (recipe.apps) {
          paintAppPictures().forEach((card) => body.appendChild(card));
        }

        /* Run-on, engine, size and LoRA live in the header gear. */

        const status = ui.el('div', 'status');
        status.setAttribute('role', 'status');
        status.setAttribute('data-testid', 'recipe-status');
        body.appendChild(status);
        /* The line that says an engine was not available here. */
        paintEngineNotice();

        /* The bar that sticks to the bottom of the view: one full-width
           button and one icon button beside it. */
        const bar = ui.el('div', 'create-bar');
        bar.appendChild(backButton());
        const currentConnector = state.connector(model.options.connectorId);
        bar.appendChild(ui.el('span', 'bar-note',
          (currentConnector ? (currentConnector.label || currentConnector.id) : '—') +
          ' · ' + (estimateText() || 'Working out the wait…')));
        const go = ui.button('ds-btn ds-btn--primary',
          model.submitting ? 'Working…' : 'Make the edit', () => run(), {icon: 'edit'});
        go.setAttribute('data-testid', 'recipe-run');
        if (model.submitting || !currentConnector) go.disabled = true;
        bar.appendChild(go);
        body.appendChild(bar);

        paintWork();
        restoreFocus(focus);
      }

      function paintOptions(host) {
        if (!model.recipe) {
          host.appendChild(ui.el('p', 'settings-note',
            'Choose an edit first.'));
          return;
        }
        /* Where the edit runs, and what draws it. */
        const spec = state.connector(model.options.connectorId);
        const cloud = spec && spec.kind === 'api' && spec.privacy_class === 'offbox_media';
        const cap = spec ? state.capability(spec.id, 'edit') : null;
        const engines = enginesFor((cap && cap.engines) || []);
        const engine = engines.filter((item) => item.id === model.options.engineId)[0];

        /* The size of the edit: the picture it starts from, or a size of
           its own. Fix a spot keeps the size of the picture it fixes,
           so no size is offered there. */
        const sizeOptions = model.fixSpot ? null : {
          engine: engine,
          value: sizeChoice(),
          match: true,
          testid: 'recipe-size',
          onChange: (choice) => {
            applySizeChoice(choice);
            options.refresh();
            paintRecipe();
            scheduleEstimate();
          }
        };

        /* The rest: a size of one's own and the speed LoRA. */
        const more = [];
        if (sizeOptions) {
          const customGroup = ui.el('div', 'settings-group');
          customGroup.appendChild(ui.el('div', 'settings-group-title', 'Custom size'));
          ui.sizeCustomRows(sizeOptions).forEach((node) => customGroup.appendChild(node));
          more.push(customGroup);
        }

        const speedChoices = engine && Array.isArray(engine.speed_lora_options) ? engine.speed_lora_options : [];
        if (!cloud && speedChoices.indexOf(true) >= 0 && speedChoices.indexOf(false) >= 0) {
          const loraGroup = ui.el('div', 'settings-group');
          loraGroup.appendChild(ui.el('div', 'settings-group-title', 'Speed LoRA'));
          const loraRow = ui.el('div', 'chips');
          [[true, 'On'], [false, 'Off']].forEach((pair) => {
            const chip = ui.button('chip', pair[1], () => {
              model.options.speedLora = pair[0];
              options.refresh();
              paintRecipe();
              scheduleEstimate();
            });
            chip.setAttribute('data-testid', 'recipe-speed-lora');
            if (model.options.speedLora === pair[0]) chip.classList.add('is-on');
            loraRow.appendChild(chip);
          });
          loraGroup.appendChild(loraRow);
          more.push(loraGroup);
        }

        /* The operator's own LoRA: the ones that fit the service and the
           engine of now, and how hard they push. A service that takes no
           LoRA carries none: the Mac says so, and the group is not
           shown. */
        const loraNode = loraGroupFor(spec ? (spec.label || spec.id) : '');

        /* The picture options are the same ones Quick Create uses. */
        host.appendChild(ui.pictureOptions({
          runOn: {
            choices: editConnectors().map((item) => ({
              id: item.id,
              label: item.label || item.id
            })),
            value: model.options.connectorId,
            testid: 'recipe-connector',
            empty: 'No connector can edit right now.',
            note: cloud ? ui.costFor(spec, {
              capability: 'edit',
              engineId: model.options.engineId,
              subject: 'picture'
            }) : '',
            onPick: (choice) => {
              model.options.connectorId = choice.id;
              model.options.pickedConnectorId = choice.id;
              model.options.engineId = null;
              model.options.speedLora = null;
              selectDefaults();
              options.refresh();
              paintRecipe();
              scheduleEstimate();
            }
          },
          engines: {
            choices: engines.map((item) => ({
              id: item.id,
              label: item.label || item.id,
              hint: String((item && item.family_label) || ''),
              reason: state.engineReason(item)
            })),
            value: model.options.engineId,
            testid: 'recipe-engine',
            /* A service with one engine offers no choice: the group is not
               shown. A service that has several engines offers the choice,
               wherever it runs: the engine of a cloud service is its
               quality. */
            hidden: engines.length < 2,
            onPick: (choice) => {
              const item = engines.filter((entry) => entry.id === choice.id)[0];
              if (!item) return;
              model.options.engineId = item.id;
              model.options.speedLora = item.default_speed_lora === true;
              model.options.width = null;
              model.options.height = null;
              selectSize(item);
              /* The LoRAs of the engine of now are asked for again: a
                 LoRA of the old engine does not fit the new one, and the
                 screen says so when the answer comes. */
              syncLoras();
              options.refresh();
              paintRecipe();
              scheduleEstimate();
            }
          },
          size: sizeOptions,
          lora: {
            node: loraNode,
            count: chosenLoras().length,
            testid: 'recipe-lora-summary'
          },
          more: more,
          moreTestid: 'recipe-options-more',
          summary: [
            {label: 'Runs on', value: spec ? (spec.label || spec.id) : '—'},
            {label: 'Privacy', value: ui.privacyOf(spec)},
            /* How many pictures this engine takes on this Mac: the engine
               says, and this Mac says how many it will do. */
            {label: 'Pictures', value: referenceLimitText(engine)},
            {label: 'Wait', value: estimateText(), testid: 'recipe-estimate'}
          ]
        }));
        /* The rows the Agent panel may point at: where the edit runs and
           which engine draws it. */
        markAgentNode('service', host.querySelector('[data-testid="recipe-connector-run"]'));
        markAgentNode('quality', host.querySelector('[data-testid="recipe-engine-engine"]'));
      }

      /* The button stays out of the way while the job is being sent. */
      function setRunButton(busy) {
        const button = body.querySelector('[data-testid="recipe-run"]');
        if (!button) return;
        button.disabled = busy;
        ui.setLabel(button, busy ? 'Working…' : 'Make the edit');
      }

      /* The picture with the box drawn on it: drag to draw, drag again to
         draw a new one. The box is kept as shares of the picture. */
      function paintBoxPicker() {
        const wrap = ui.boxPicker({
          url: model.source.url,
          alt: 'The picture to edit',
          get: () => model.box,
          set: (box) => { model.box = box; }
        });
        const holder = ui.el('div');
        holder.appendChild(wrap);
        holder.appendChild(ui.el('div', 'field-hint',
          'Drag on the picture to draw the box. Only the box changes.'));
        return holder;
      }

      /* The second picture of a box: what to copy into it, if anything. */
      function paintExtra() {
        const box = ui.el('div', 'card');
        markAgentNode('second_picture', box);
        box.appendChild(ui.el('div', 'field-label', 'Copy from (optional)'));
        if (model.extra) {
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = model.extra.url;
          image.alt = 'The picture to copy from';
          preview.appendChild(image);
          box.appendChild(preview);
        } else {
          box.appendChild(ui.el('div', 'field-hint',
            'A person, object or outfit to put in the box.'));
        }
        const row = ui.el('div', 'row');
        row.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Choose', async () => {
          const job = await ui.pickJob({title: 'Choose a picture to copy from'});
          if (!job) return;
          const artifact = job.artifacts[0];
          model.extra = {
            jobId: job.job_id,
            url: artifact.url || StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)
          };
          paintRecipe();
        }, {testid: 'recipe-extra-choose', icon: 'image'}));
        if (model.extra) {
          row.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Remove', () => {
            model.extra = null;
            paintRecipe();
          }, {testid: 'recipe-extra-remove', icon: 'close'}));
        }
        box.appendChild(row);
        return box;
      }

      /* Where the picture comes from: the gallery, a library, or a file
         of this Mac. The same three tiles as on every other screen. The
         names the older screen used are kept, so that the agent panel
         and the tests still find the tiles. */
      function paintSourcePicker() {
        const picker = ui.sourcePicker({
          kind: 'picture',
          testid: 'recipe-source',
          onGallery: () => chooseSource(),
          onLibrary: () => pickSourceFromLibrary(),
          onUpload: () => uploadSource()
        });
        const gallery = picker.querySelector('[data-testid="recipe-source-gallery"]');
        if (gallery) gallery.setAttribute('data-testid', 'recipe-choose');
        const library = picker.querySelector('[data-testid="recipe-source-library"]');
        if (library) library.setAttribute('data-testid', 'recipe-library');
        const upload = picker.querySelector('[data-testid="recipe-source-upload"]');
        if (upload) upload.setAttribute('data-testid', 'recipe-upload');
        return picker;
      }

      async function chooseSource() {
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose a picture to edit'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        const picture = state.selectedPicture(job);
        if (!picture) return;
        model.source = picture;
        model.box = null;
        paintRecipe();
      }

      /* The picture from a library: the bytes are brought in as a job of
         their own, so that the edit asks for its picture the same way it
         asks for one from the gallery. A pick that is refused, or that
         fails on the way, leaves the picture that is there alone. */
      async function pickSourceFromLibrary() {
        let assets = [];
        try {
          assets = await ui.pickAssets('', {title: 'Choose from the library', max: 1});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        /* Nothing was chosen: the picture that is there stays. */
        const entry = state.referencePicturesWithin(assets, 1)[0];
        if (!entry) return;
        const picture = state.selectedPicture(entry.picture);
        if (!picture) return;
        if (picture.jobId && picture.artifactId) {
          model.source = picture;
          model.box = null;
          paintRecipe();
          return;
        }
        const url = picture.url;
        if (!url) return;
        try {
          const response = await global.fetch(url, {credentials: 'same-origin'});
          if (!response || !response.ok) {
            throw new Error('That picture could not be read.');
          }
          const blob = await response.blob();
          const png = await ui.toPng(blob, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          if (!job || !job.job_id) {
            throw new Error('That picture could not be brought in.');
          }
          model.source = state.selectedPicture(job);
          model.box = null;
          paintRecipe();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function uploadSource() {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        try {
          const png = await ui.toPng(file, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          model.source = state.selectedPicture(job);
          model.box = null;
          paintRecipe();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function run() {
        if (model.submitting) return;
        selectDefaults();
        const recipe = model.recipe;
        /* Fix a spot: the picture to fix, and the words of the operator,
           are the whole of this request. The picture is named here, so
           that a screen that is left while the request waits still
           sends the right one. */
        const fix = Boolean(model.fixSpot);
        const fixSource = fix
          ? {jobId: model.fixSpot.jobId, artifactId: model.fixSpot.artifactId}
          : null;
        rebuildPrompt();
        const choice = currentChoice(recipe);
        const status = statusBox();
        /* An app edit has no choices of its own: it has an app and the
           words that filled it. */
        if (recipe.apps) {
          if (!model.app) {
            if (status) {
              status.className = 'status status--error';
              status.textContent = 'Choose an app first.';
            }
            return;
          }
          const missing = appMissing(model.app, model.appPictures);
          if (missing) {
            if (status) {
              status.className = 'status status--error';
              status.textContent = missing;
            }
            return;
          }
        } else if (recipe.text && recipe.text.required && !choice && !ownPrompt()) {
          if (status) {
            status.className = 'status status--error';
            status.textContent = 'Tell the edit what to change.';
          }
          return;
        } else if (needsChoice(recipe) && !choice) {
          if (status) {
            status.className = 'status status--error';
            status.textContent = 'Choose an option first.';
          }
          return;
        }
        if (!model.source || !model.source.jobId) {
          if (status) {
            status.className = 'status status--error';
            status.textContent = 'Choose the picture to edit.';
          }
          return;
        }
        if (recipe.box && !model.box) {
          if (status) {
            status.className = 'status status--error';
            status.textContent = fix
              ? 'Draw the box on the part of the picture to change.'
              : 'Draw the box on the part of the picture to change.';
          }
          return;
        }
        const spec = state.connector(model.options.connectorId);
        if (!spec) {
          if (status) {
            status.className = 'status status--error';
            status.textContent = 'No connector can edit right now.';
          }
          return;
        }
        /* A LoRA that does not fit the engine of now is put back: the
           edit is not made without saying so. */
        const engine = engineOf(model.options.connectorId, model.options.engineId);
        const putBack = dropForeignLora(lorasReady() ? lorasOf() : null);
        if (putBack) {
          if (status) {
            status.className = 'status status--warn';
            status.textContent = putBack + ' was put back: it does not fit ' +
              (state.engineLabel(engine) || 'this engine') + '.';
          }
          return;
        }
        let consent = false;
        if (ui.needsConsent(spec)) {
          const agreed = await ui.confirmOffBox(spec, {
            capability: 'edit',
            engineId: model.options.engineId
          });
          if (!agreed) return;
          consent = true;
        }
        model.submitting = true;
        setRunButton(true);
        if (status) {
          status.className = 'status';
          status.textContent = 'Waiting for a turn on ' +
            StudioMac.wording.this() + '…';
        }
        /* An edit that follows its first picture has no size of its own.
           Fix a spot always follows the picture it fixes. */
        const followsPicture = fix || model.options.editSize === 'match';
        const size = fix ? {width: null, height: null} : sizeForRequest();
        try {
          const job = await StudioMac.api.post('/api/jobs', {
            tool_id: 'photo-edits',
            connector_id: spec.id,
            capability: 'edit',
            /* What the operator typed is the prompt, and the built prompt
               is the one they did not touch. Fix a spot: the words are
               the prompt, exactly as they stand. */
            prompt: fix
              ? String(model.choice || '').trim()
              : (String(model.prompt || '').trim() || model.builtPrompt),
            engine_id: model.options.engineId,
            width: size.width,
            height: size.height,
            edit_size: followsPicture ? 'match' : 'set',
            /* Fix a spot: the picture to fix rides as a typed input, and
               the job is the child of the job it comes from. The typed
               inputs and the old references never travel together. */
            references: fix ? undefined : (recipe.apps
              ? appReferences(model.source, model.appPictures)
              : [{job_id: model.source.jobId, artifact_id: model.source.artifactId || undefined}].concat(
                recipe.box && model.extra ? [{job_id: model.extra.jobId}] : []
              )),
            inputs: fix ? [{
              role: 'reference_image',
              source: 'job_artifact',
              id: fixSource.jobId,
              artifact_id: fixSource.artifactId
            }] : undefined,
            edit_box: recipe.box && model.box ? model.box : undefined,
            /* The picture that is fixed stays where it is; the fix is a
               job of its own, and says where it came from. */
            parent_job_id: fix ? fixSource.jobId : undefined,
            speed_lora: model.options.speedLora,
            /* The LoRAs of the operator, each one with its own strength. */
            loras: chosenLoras().map((item) => ({
              lora_id: item.loraId,
              strength: strengthOf(item)
            })),
            offbox_consent: consent,
            /* An edit made with an app says which app it is, and the
               words that filled it. */
            app_id: recipe.apps ? model.app.id : undefined,
            app_values: recipe.apps ? model.appValues : undefined
          });
          /* The Agent panel sees every Make, pressed by hand or by the
             panel. */
          StudioMac.agentEvents.emit('jobSubmitted', {
            jobId: job.job_id,
            route: '#photo-edits',
            toolId: 'photo-edits'
          });
          /* The job is accepted: the button comes back, and the work is
             remembered so that this screen finds it again. */
          const entry = {
            jobId: job.job_id,
            startedAt: Date.now(),
            /* The job knows what an edit costs on this Mac. */
            estimate: jobEstimateOf(job),
            label: recipe.label + ' · ' + (spec.label || spec.id),
            work: null
          };
          model.submitting = false;
          model.jobs.push(entry);
          saveJobs();
          setRunButton(false);
          paintRecipe();
          const finished = await watchJob(entry);
          if (model.stopped || !finished) return;
          if (finished.state === 'completed' && model.jobs.length) {
            /* Other edits are still running: this one waits in the Gallery. */
            ui.toast('An edit is ready. It is in the Gallery.');
            repaint();
          } else if (finished.state === 'completed') {
            paintResult(finished);
          } else {
            /* The work is over: the screen says why, without the clock. */
            paintRecipe();
            const box = statusBox();
            if (box) {
              box.className = 'status status--error';
              box.textContent = finished.error
                ? (finished.error.message || finished.error.code)
                : 'The edit could not be made.';
            }
          }
        } catch (err) {
          model.submitting = false;
          setRunButton(false);
          const box = statusBox();
          if (box) {
            box.className = 'status status--error';
            box.textContent = StudioMac.api.messageOf(err);
          }
          StudioMac.router.reportError(err);
        }
      }

      /* The edit is being made. A poll that does not reach the Mac is not
         a failed edit: the work goes on, and the screen says so. */
      async function watchJob(entry) {
        function done() {
          model.jobs = model.jobs.filter((other) => other !== entry);
          saveJobs();
          if (entry.work) {
            entry.work.stop();
            entry.work = null;
          }
        }
        try {
          const finished = await ui.pollJob(entry.jobId, {
            onLost: (err, retryNow) => {
              if (entry.work) entry.work.lost(err, retryNow);
              StudioMac.router.reportError(err);
            },
            onUpdate: (current) => {
              if (!entry.work) return;
              if (current.state === 'queued') {
                /* It waits for its turn: the queue says where it stands. */
                entry.work.set(StudioMac.fmt.waiting(current));
                return;
              }
              if (!entry.work.running) {
                /* The render has started: the clock counts the render. */
                entry.work.running = true;
                const started = current.started_at ? Date.parse(current.started_at) : NaN;
                entry.started = isNaN(started) ? entry.startedAt : started;
                entry.work.since(entry.started);
              }
              if (current.estimate_s) entry.estimate = jobEstimateOf(current);
            }
          });
          done();
          return finished;
        } catch (err) {
          done();
          throw err;
        }
      }

      /* The screen as it is now, painted again: the list, a recipe or a
         result stays what it was. */
      function repaint() {
        if (model.recipe && !model.result) paintRecipe();
        else if (!model.recipe) paintList();
      }

      async function cancelJob(entry) {
        if (!entry) return;
        try {
          await StudioMac.api.post('/api/jobs/' + encodeURIComponent(entry.jobId) + '/cancel', {});
          const box = statusBox();
          if (box) box.textContent = 'The edit was cancelled.';
        } catch (err) {
          const box = statusBox();
          if (box) box.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        }
      }

      /* The edit this screen had in hand when it was left: it is found
         again instead of being started over. */
      async function resumeWork() {
        const saved = ui.readWork(ui.WORK_KEYS.edits);
        /* An older page kept one edit; this one keeps a list. */
        const list = saved && Array.isArray(saved.jobs)
          ? saved.jobs
          : (saved && saved.jobId ? [saved] : []);
        ui.clearWork(ui.WORK_KEYS.edits);
        list.forEach((item) => resumeOne(item));
      }

      async function resumeOne(saved) {
        if (!saved || !saved.jobId) return;
        let job = null;
        try {
          job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(saved.jobId));
        } catch (err) {
          if (StudioMac.api.codeOf(err) === 'not_found' ||
              StudioMac.api.codeOf(err) === 'job_not_found') {
            /* The job is gone: there is nothing to wait for. */
            return;
          }
          /* The Mac did not answer: the edit may still be going on. */
          job = null;
        }
        if (model.stopped) return;
        const over = job && (job.state === 'completed' || job.state === 'failed' || job.state === 'cancelled');
        if (over) {
          if (job.state === 'completed') ui.toast('The edit is ready. It is in the Gallery.');
          else if (job.state === 'cancelled') ui.toast('The edit was cancelled.');
          else ui.toast('The edit could not be made.');
          return;
        }
        const entry = {
          jobId: saved.jobId,
          startedAt: saved.startedAt || Date.now(),
          estimate: jobEstimateOf(job),
          label: saved.label || 'Edit',
          work: null
        };
        model.jobs.push(entry);
        saveJobs();
        repaint();
        const finished = await watchJob(entry);
        if (model.stopped || !finished) return;
        /* The work is over: the screen stops counting. */
        repaint();
        if (finished.state === 'completed') ui.toast('The edit is ready. It is in the Gallery.');
        else if (finished.state === 'cancelled') ui.toast('The edit was cancelled.');
        else ui.toast('The edit could not be made.');
      }

      /* ---- the result ---- */

      function paintResult(job) {
        model.result = job;
        ui.clear(body);
        const artifact = (job.artifacts || [])[0];
        const after = artifact ? (artifact.url || StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)) : '';
        const compare = ui.beforeAfter({
          before: model.source ? model.source.url : '',
          after: after,
          beforeLabel: 'Before',
          afterLabel: 'After',
          beforeAlt: 'The picture before the edit',
          afterAlt: 'The picture after the edit'
        });
        body.appendChild(compare);

        const actions = ui.el('div', 'row');
        const gallery = ui.button('ds-btn ds-btn--primary', 'Open Gallery', () => StudioMac.router.go('#gallery'), {icon: 'image'});
        gallery.setAttribute('data-testid', 'recipe-open-gallery');
        actions.appendChild(gallery);
        const again = ui.button('ds-btn ds-btn--secondary', 'Try again', () => {
          model.result = null;
          paintRecipe();
        }, {icon: 'refresh'});
        again.setAttribute('data-testid', 'recipe-again');
        actions.appendChild(again);
        body.appendChild(actions);
      }

      /* Reuse in the Gallery: an edit made here opens here again, as a
         described change of the same picture with the same words. */
      function takeReuse() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'recipe' || !handoff.recipe) return;
        const recipe = handoff.recipe;
        if (recipe.tool_id !== 'photo-edits') return;
        state.takeHandoff();
        if (recipe.connector_id) {
          model.options.connectorId = recipe.connector_id;
          model.options.pickedConnectorId = recipe.connector_id;
        }
        if (recipe.engine_id) model.options.engineId = recipe.engine_id;
        const pictures = (recipe.references || []).filter((item) => item.kind === 'job');
        if (pictures[0]) model.source = {jobId: pictures[0].id, url: pictures[0].content_url || ''};
        /* An edit that was made with an app opens as that app. */
        if (recipe.app_id) {
          takeAppReuse(recipe, pictures);
          return;
        }
        /* A box edit opens as a box edit, with its box and second picture. */
        const kind = recipe.edit_box ? 'box' : 'free';
        const chosen = RECIPES.filter((item) => item.id === kind)[0];
        if (!chosen) return;
        openRecipe(chosen);
        if (recipe.edit_box) {
          model.box = recipe.edit_box || null;
          if (pictures[1]) model.extra = {jobId: pictures[1].id, url: pictures[1].content_url || ''};
        }
        const words = String(recipe.prompt || '');
        model.choice = recipe.edit_box ? '' : words;
        rebuildPrompt();
        if (recipe.edit_box && words) {
          model.prompt = words;
          model.promptEdited = true;
        }
        selectDefaults();
        paintRecipe();
      }

      /* An edit that was made with an app opens as that app, with the
         words that filled it and the pictures it was given. An app that
         is not here any more opens as a described change. */
      function takeAppReuse(recipe, pictures) {
        StudioMac.apps.load().then((answer) => {
          if (model.stopped) return;
          const app = answer.photo.filter((item) => item.id === recipe.app_id)[0];
          const words = String(recipe.prompt || '');
          if (!app) {
            const chosen = RECIPES.filter((item) => item.id === 'free')[0];
            openRecipe(chosen);
            model.choice = words;
            rebuildPrompt();
            selectDefaults();
            paintRecipe();
            return;
          }
          openRecipe(APPS_RECIPE);
          model.apps = answer.photo;
          model.app = app;
          model.appValues = Object.assign(
            StudioMac.apps.defaults(app), recipe.app_values || {});
          model.appPictures = pictures.slice(1).map((item) => ({
            jobId: item.id,
            url: item.content_url || ''
          }));
          if (pictures[0]) {
            model.source = {jobId: pictures[0].id, url: pictures[0].content_url || ''};
          }
          rebuildPrompt();
          /* The words of the job are the last word: they may be words the
             operator wrote themselves. */
          if (words && words !== model.builtPrompt) {
            model.prompt = words;
            model.promptEdited = true;
          }
          selectDefaults();
          paintRecipe();
        }, () => {
          /* The apps could not be read: the edit opens as a described
             change of the same picture. */
          const chosen = RECIPES.filter((item) => item.id === 'free')[0];
          openRecipe(chosen);
          model.choice = String(recipe.prompt || '');
          rebuildPrompt();
          selectDefaults();
          paintRecipe();
        });
      }

      /* Fix a spot: the picture that is to be fixed, and the words that
         went with it. The handoff says which picture it is, so the fix
         is made on that one and not on another. */
      function takeFixSpot() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'fix-spot' || !handoff.jobId) return;
        state.takeHandoff();
        const jobId = String(handoff.jobId);
        const artifactId = handoff.artifactId ? String(handoff.artifactId) : '';
        /* The tight presentation opens at once: the list of the edits is
           not shown on the way. */
        model.fixSpot = {jobId: jobId, artifactId: artifactId, typed: false};
        model.source = null;
        model.options.editSize = 'match';
        openRecipe(BOX_RECIPE, true);
        loadFixSpotPicture(jobId, artifactId);
      }

      /* The picture to fix: the one that was asked for, and not another
         one of the same job. */
      async function loadFixSpotPicture(jobId, artifactId) {
        let job = null;
        try {
          job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(jobId));
        } catch (err) {
          if (model.stopped || !model.fixSpot || model.fixSpot.jobId !== jobId) return;
          failFixSpot('The picture could not be read.');
          return;
        }
        /* The screen was left, or another picture took its place, while
           the answer was on its way. */
        if (model.stopped || !model.fixSpot || model.fixSpot.jobId !== jobId) return;
        const artifacts = (job && Array.isArray(job.artifacts)) ? job.artifacts : [];
        const artifact = artifacts.filter((item) =>
          item && String(item.artifact_id) === artifactId)[0];
        const done = job && job.state === 'completed';
        if (!artifact || artifact.media_type !== 'image' || !done) {
          failFixSpot('This picture cannot be fixed here.');
          return;
        }
        const url = artifact.url ||
          StudioMac.api.artifactUrl(jobId, artifact.artifact_id, false);
        model.source = {jobId: jobId, artifactId: artifact.artifact_id, url: url};
        paintRecipe();
        loadFixSpotWords(jobId);
      }

      /* The words of the picture that is to be fixed: they are the
         starting point of the words of the fix. A recipe that cannot be
         read leaves the field empty, and the screen is still good. */
      async function loadFixSpotWords(jobId) {
        let recipe = null;
        try {
          recipe = await StudioMac.api.get(
            '/api/jobs/' + encodeURIComponent(jobId) + '/recipe');
        } catch (err) {
          recipe = null;
        }
        if (model.stopped || !model.fixSpot || model.fixSpot.jobId !== jobId) return;
        /* Words the operator has written are never overwritten. */
        if (model.fixSpot.typed) return;
        model.choice = recipe && typeof recipe.prompt === 'string' ? recipe.prompt : '';
        rebuildPrompt();
        paintRecipe();
      }

      /* A picture that cannot be fixed: the ordinary list is shown, and
         the screen says why. */
      function failFixSpot(message) {
        model.fixSpot = null;
        model.recipe = null;
        model.source = null;
        options.close();
        paintList();
        ui.toast(message);
      }

      selectDefaults();
      paintList();
      takeReuse();
      takeFixSpot();
      /* Read the administrator's recipe words once for this screen. A
         hand-edited prompt remains the operator's words. */
      loadPhotoRecipeWords().then(() => {
        if (model.stopped || !model.recipe || model.promptEdited) return;
        rebuildPrompt();
        paintRecipe();
      });
      /* The services may not be known yet when the screen opens: once the
         Mac has said which there are, the choices and the list follow.
         The preferences come with them: the service this screen starts
         on is one of the settings. */
      state.load().then(() => state.loadPreferences().catch(() => null)).then(() => {
        if (model.stopped) return;
        selectDefaults();
        if (model.recipe) paintRecipe();
        else paintList();
      }, () => {
        /* the screen keeps what it has */
      });
      /* The estimate of an edit on this Mac, asked for once the service
         is known. */
      scheduleEstimate();
      resumeWork();

      /* The apps: the ready-made edits, read from the Mac. They are a
         help, and the screen works without them. */
      StudioMac.apps.load().then((answer) => {
        if (model.stopped) return;
        model.apps = answer.photo;
        if (model.recipe && model.recipe.apps) paintRecipe();
      }, () => {
        /* the apps are a help; the screen is not broken without them */
      });

      /* The LoRAs of the service and the engine of now: the row of the
         LoRA is painted with the ones the Mac says fit. */
      syncLoras().then(() => {
        if (model.stopped) return;
        selectDefaults();
        if (model.recipe) paintRecipe();
      });

      /* The operator's preference: the Advisor is on unless they turned
         it off. The button only appears once the Mac has said so. */
      state.loadPreferences().then((answer) => {
        if (model.stopped) return;
        const on = advisorOn(answer);
        if (model.improve) model.improve.hidden = !on;
        if (model.levelChip) model.levelChip.hidden = !on;
        /* The other Improve buttons of this screen show themselves too. */
        improveButtons.forEach((node) => { node.hidden = !on; });
        /* The chip shows the level the Mac holds. */
        ui.advisor.paintLevel();
        /* The expression chips come from the operator's own list, which
           the Mac has just read. */
        if (model.recipe && model.recipe.id === 'expression') paintRecipe();
      }, () => {
        /* The shipped defaults stay. */
      });

      /* ---- the agent seam ---- */

      /* The Agent panel works this screen through the seam: it asks the
         screen what it holds, changes it the way a tap would, and makes
         the edit only when it is told to. */

      function markAgentNode(name, node) {
        if (!name || !node || !node.setAttribute) return;
        agentNodes[name] = node;
        node.setAttribute('data-agent-control', name);
      }

      /* The node of a control, as it is on the screen now. */
      function agentNodeOf(name) {
        const key = String(name === undefined || name === null ? '' : name);
        /* A control name is plain lower_snake: anything else names nothing. */
        if (!/^[a-z0-9_]{1,60}$/.test(key)) return null;
        if (global.document && global.document.querySelector) {
          const found = global.document.querySelector(
            '[data-agent-control="' + key + '"]');
          if (found) return found;
        }
        const marked = agentNodes[key];
        return (marked && marked.isConnected) ? marked : null;
      }

      /* The Agent panel points at a control: the row of it is marked for
         a moment, and nothing is changed. */
      function highlightControl(name) {
        const node = agentNodeOf(name);
        if (!node) return Promise.resolve({ok: false, state: readState()});
        node.classList.add('agent-highlight');
        global.setTimeout(() => {
          node.classList.remove('agent-highlight');
        }, 3000);
        return Promise.resolve({ok: true, state: readState()});
      }

      /* The answer of a change that went through: the screen as it is
         now, after the repaint. */
      function changed(extra) {
        return Object.assign({ok: true, state: readState()}, extra || {});
      }

      /* The answer of a change that was refused. */
      function refused(error) {
        return {ok: false, error: error, state: readState()};
      }

      /* The screen as it is now, painted again: the recipe that is open,
         or the list of them when none is. */
      function paintNow() {
        if (model.recipe) paintRecipe();
        else paintList();
      }

      /* The edits this screen offers: the ones the list shows. */
      function listedRecipes() {
        return RECIPES.slice();
      }

      /* The engines the service of now offers for this recipe. */
      function enginesOfService(connectorId) {
        const cap = state.capability(connectorId, 'edit');
        return enginesFor((cap && cap.engines) || []);
      }

      /* The extra pictures of the app that is chosen: the ones after the
         first, each with the place it is kept in. */
      function appPictureRoles() {
        const roles = [];
        if (!model.app) return roles;
        const images = StudioMac.apps.imageInputs(model.app);
        for (let index = 1; index < images.length; index += 1) {
          roles.push({
            role: 'picture_' + (index + 1),
            input: images[index],
            index: index - 1
          });
        }
        return roles;
      }

      /* The controls of the recipe that is open: the ones the operator
         chooses on the screen, and no more. */
      function controlsOf() {
        const recipe = model.recipe;
        const controls = {};
        if (!recipe) return controls;

        /* Where the edit runs, and what draws it. */
        controls.service = {
          label: 'Run on',
          kind: 'choice',
          value: model.options.connectorId,
          choices: editConnectors().map((item) => ({
            id: item.id,
            label: item.label || item.id
          }))
        };
        controls.quality = {
          label: 'Quality',
          kind: 'choice',
          value: model.options.engineId,
          choices: enginesOfService(model.options.connectorId).map((engine) => ({
            id: engine.id,
            label: state.engineLabel(engine)
          }))
        };

        /* The looks and the artists of the style edit. */
        if (recipe.groups) {
          const choices = [];
          recipe.groups.forEach((group) => {
            group.options.forEach((option) => {
              choices.push({id: group.key + ':' + option.name, label: option.name});
            });
          });
          controls.style = {
            label: 'Style',
            kind: 'choice',
            value: model.styleGroup && model.styleName
              ? model.styleGroup + ':' + model.styleName
              : '',
            choices: choices
          };
        }
        if (recipe.other) {
          controls.other_style = {
            label: recipe.other.label,
            kind: 'text',
            value: model.other || ''
          };
        }

        /* The chips of the recipe. */
        const chips = chipValues(recipe);
        if (chips.length) {
          controls.choice = {
            label: 'Choice',
            kind: 'choice',
            value: model.choice || '',
            choices: chips.map((entry) => ({id: entry.value, label: entry.label}))
          };
        }
        if (recipe.text) {
          controls.words = {
            label: model.fixSpot ? 'What should change' : recipe.text.label,
            kind: 'text',
            value: model.choice || '',
            required: recipe.text.required === true
          };
        }
        if (recipe.and) {
          controls.and = {label: 'and…', kind: 'text', value: model.and || ''};
        }

        /* The apps: the one that is chosen, and the words that fill it. */
        if (recipe.apps) {
          controls.app = {
            label: 'App',
            kind: 'choice',
            value: model.app ? model.app.id : '',
            choices: StudioMac.apps.search(model.apps, '').map((app) => ({
              id: app.id,
              label: app.name
            }))
          };
          if (model.app) {
            (model.app.inputs || []).forEach((input) => {
              if (!input || !input.id || input.type === 'image') return;
              if (input.type === 'select') {
                controls['app_' + input.id] = {
                  label: input.label || input.id,
                  kind: 'choice',
                  value: model.appValues[input.id] || '',
                  choices: (input.options || []).map((option) => ({
                    id: option.value,
                    label: option.label || option.value
                  }))
                };
              } else if (input.type === 'text' || input.type === 'textarea') {
                controls['app_' + input.id] = {
                  label: input.label || input.id,
                  kind: 'text',
                  value: model.appValues[input.id] || ''
                };
              }
            });
          }
        }

        /* The words the edit will send, as the operator may change them.
           Fix a spot has no folded prompt: its words are the words
           above, and they are the prompt. */
        if (!model.fixSpot) {
          controls.prompt = {
            label: 'Prompt (edited)',
            kind: 'text',
            value: model.prompt || ''
          };
        }
        return controls;
      }

      /* The pictures this screen holds: the one the edit starts from, the
         one a box copies from, and the ones an app asks for. */
      function inputsOf() {
        const inputs = {};
        inputs.picture = {
          label: sourceLabel(),
          media: 'picture',
          required: true,
          max: 1,
          items: model.source
            ? [{job_id: model.source.jobId || null, label: 'picture'}]
            : []
        };
        if (model.recipe && model.recipe.box && !model.fixSpot) {
          inputs.second_picture = {
            label: 'Copy from',
            media: 'picture',
            required: false,
            max: 1,
            items: model.extra
              ? [{job_id: model.extra.jobId || null, label: 'picture'}]
              : []
          };
        }
        if (model.recipe && model.recipe.apps && model.app) {
          appPictureRoles().forEach((entry) => {
            const picture = model.appPictures[entry.index];
            inputs[entry.role] = {
              label: entry.input.label || ('Picture ' + (entry.index + 2)),
              media: 'picture',
              required: Boolean(entry.input.required),
              max: 1,
              items: picture
                ? [{job_id: picture.jobId || null, label: 'picture'}]
                : []
            };
          });
        }
        return inputs;
      }

      /* The reasons the edit cannot be made yet, in the words the screen
         shows: the same checks the Make button makes, without sending
         anything. */
      function blockReasons() {
        const recipe = model.recipe;
        if (!recipe) return [];
        const reasons = [];
        const choice = currentChoice(recipe);
        if (recipe.apps) {
          if (!model.app) {
            reasons.push('Choose an app first.');
          } else {
            const missing = appMissing(model.app, model.appPictures);
            if (missing) reasons.push(missing);
          }
        } else if (recipe.text && recipe.text.required && !choice && !ownPrompt()) {
          reasons.push('Tell the edit what to change.');
        } else if (needsChoice(recipe) && !choice) {
          reasons.push('Choose an option first.');
        }
        if (!model.source || !model.source.jobId) {
          reasons.push('Choose the picture to edit.');
        }
        if (recipe.box && !model.box) {
          reasons.push(model.fixSpot
            ? 'Draw the box on the part of the picture to change.'
            : 'Draw the box on the part of the picture to change.');
        }
        if (!state.connector(model.options.connectorId)) {
          reasons.push('No connector can edit right now.');
        }
        return reasons;
      }

      function readState() {
        const missing = blockReasons();
        const spec = state.connector(model.options.connectorId);
        const engine = enginesOfService(model.options.connectorId).filter(
          (item) => item.id === model.options.engineId)[0];
        return {
          route: '#photo-edits',
          mode: model.recipe ? model.recipe.id : null,
          modes: listedRecipes().map((recipe) => ({id: recipe.id, label: recipe.label,
            hint: recipe.hint || ''})),
          controls: controlsOf(),
          inputs: inputsOf(),
          missing: missing,
          ready: Boolean(model.recipe) && !missing.length && !model.submitting,
          summary: {
            service: spec ? (spec.label || spec.id) : '',
            engine: state.engineLabel(engine) || '',
            estimate: estimateText() || ''
          }
        };
      }

      function setMode(id) {
        const recipe = listedRecipes().filter((item) => item.id === id)[0];
        if (!recipe) return Promise.resolve(refused('No such mode.'));
        openRecipe(recipe);
        return Promise.resolve(changed());
      }

      function setControl(name, value) {
        const recipe = model.recipe;
        if (!recipe) return Promise.resolve(refused('No such control.'));
        const controls = controlsOf();
        const control = controls[name];
        if (!control) return Promise.resolve(refused('No such control.'));

        /* The words of the operator have the last word: nothing else
           touches them. */
        if (name === 'prompt') {
          model.prompt = String(value === undefined || value === null ? '' : value);
          model.promptEdited = true;
          paintNow();
          return Promise.resolve(changed());
        }

        if (name === 'service') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          model.options.connectorId = found.id;
          model.options.pickedConnectorId = found.id;
          selectDefaults();
        } else if (name === 'quality') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          model.options.engineId = found.id;
          selectDefaults();
        } else if (name === 'style') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          const at = String(found.id).indexOf(':');
          const group = recipe.groups.filter(
            (item) => item.key === String(found.id).slice(0, at))[0];
          const option = group
            ? group.options.filter(
              (item) => item.name === String(found.id).slice(at + 1))[0]
            : null;
          if (!option) return Promise.resolve(refused('No such control.'));
          model.styleGroup = group.key;
          model.styleName = option.name;
          /* A chip and the free box cannot both be the choice. */
          model.other = '';
        } else if (name === 'other_style') {
          model.other = String(value === undefined || value === null ? '' : value);
        } else if (name === 'choice') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          model.choice = found.id;
        } else if (name === 'words') {
          model.choice = String(value === undefined || value === null ? '' : value);
          /* Words that are written are never overwritten by an answer
             that arrives late. */
          if (model.fixSpot) model.fixSpot.typed = true;
        } else if (name === 'and') {
          model.and = String(value === undefined || value === null ? '' : value);
        } else if (name === 'app') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          const app = model.apps.filter((item) => item.id === found.id)[0];
          if (!app) return Promise.resolve(refused('No such control.'));
          chooseApp(app);
          return Promise.resolve(changed());
        } else if (name.indexOf('app_') === 0) {
          const inputId = name.slice(4);
          const input = (model.app && model.app.inputs || []).filter(
            (item) => item && item.id === inputId)[0];
          if (!input) return Promise.resolve(refused('No such control.'));
          if (input.type === 'select') {
            const found = control.choices.filter(
              (choice) => choice.id === String(value))[0];
            if (!found) return Promise.resolve(refused('No such control.'));
            model.appValues[input.id] = found.id;
          } else {
            model.appValues[input.id] =
              String(value === undefined || value === null ? '' : value);
          }
        } else {
          return Promise.resolve(refused('No such control.'));
        }

        /* The prompt follows the choices again. */
        model.promptEdited = false;
        rebuildPrompt();
        paintNow();
        return Promise.resolve(changed());
      }

      async function pickInput(role, job) {
        const known = role === 'picture' ||
          (model.recipe && model.recipe.box && role === 'second_picture') ||
          appPictureRoles().some((entry) => entry.role === role);
        if (known && job && job.source === 'library') {
          return refused('Photo edits takes pictures from the Gallery, not the library.');
        }
        if (!known || !job || !job.job_id) {
          return refused('No such role.');
        }
        /* Fix a spot: the picture is the one that was asked for, and it
           is not swapped for another one here. */
        if (role === 'picture' && model.fixSpot) {
          return refused('This picture is the one to fix.');
        }
        if (String(job.media_type || '') !== 'image') {
          return refused('That is not a picture.');
        }
        let full = null;
        try {
          full = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(job.job_id));
        } catch (err) {
          return refused(StudioMac.api.messageOf(err));
        }
        const artifact = (full && full.artifacts && full.artifacts[0]) || null;
        if (!artifact) return refused('That job has no picture.');
        const url = artifact.url ||
          StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false);
        if (role === 'picture') {
          model.source = {jobId: job.job_id, url: url};
          model.box = null;
        } else if (role === 'second_picture') {
          model.extra = {jobId: job.job_id, url: url};
        } else {
          const entry = appPictureRoles().filter((item) => item.role === role)[0];
          model.appPictures[entry.index] = {jobId: job.job_id, url: url};
        }
        paintNow();
        return changed();
      }

      function clearInput(role) {
        if (role === 'picture') {
          if (model.fixSpot) {
            return Promise.resolve(refused('This picture is the one to fix.'));
          }
          model.source = null;
        } else if (model.recipe && model.recipe.box && role === 'second_picture') {
          model.extra = null;
        } else {
          const entry = appPictureRoles().filter((item) => item.role === role)[0];
          if (!entry) return Promise.resolve(refused('No such role.'));
          model.appPictures[entry.index] = null;
        }
        paintNow();
        return Promise.resolve(changed());
      }

      function clearScreen() {
        model.recipe = null;
        model.choice = '';
        model.styleGroup = '';
        model.styleName = '';
        model.other = '';
        model.and = '';
        model.prompt = '';
        model.builtPrompt = '';
        model.promptEdited = false;
        model.box = null;
        model.extra = null;
        model.source = null;
        model.app = null;
        model.appValues = {};
        model.appPictures = [];
        /* Fix a spot is a presentation of one edit: a clear puts it
           away. */
        model.fixSpot = null;
        options.close();
        paintList();
        return Promise.resolve(changed());
      }

      function make() {
        return run();
      }

      /* The Agent panel waits for the first loads of this screen before
         it touches anything: the services of the Mac, the preferences,
         the apps and the LoRAs of the service of now. */
      let readyResolve;
      const ready = new Promise((resolve) => { readyResolve = resolve; });
      Promise.all([
        state.load().then(() => null, () => null),
        state.loadPreferences().then(() => null, () => null),
        StudioMac.apps.load().then(() => null, () => null)
      ]).then(() => {
        if (model.stopped) return null;
        /* The LoRAs of the service of now: the Mac is asked about them
           once the service is known. */
        return syncLoras();
      }).then(() => {
        readyResolve();
      }, () => {
        readyResolve();
      });

      /* The controller of this screen: what the Agent panel talks to. */
      const controller = {
        ready: ready,
        readState: readState,
        setMode: setMode,
        setControl: setControl,
        pickInput: pickInput,
        clearInput: clearInput,
        clear: clearScreen,
        make: make,
        highlight: highlightControl
      };
      const unregisterAgent = StudioMac.agentScreens.register('#photo-edits', controller);

      return {
        destroy: function () {
          unregisterAgent();
          model.stopped = true;
          model.jobs.forEach((entry) => { if (entry.work) entry.work.stop(); });
        }
      };
    }
  };

  /* The parts of the apps that are pure: what an app is missing, and the
     pictures it carries. */
  StudioMac.photoEditsApps = {
    appMissing: appMissing,
    appReferences: appReferences,
    enginesFor: enginesFor,
    editConnectorsOf: editConnectorsOf,
    eligibleEditConnectors: eligibleEditConnectors,
    offers: offers
  };

  /* The drawing of the app list, so that it can be looked at without a
     screen: the apps of a group under the name of the group. */
  StudioMac.photoEditsAppList = {
    draw: drawAppList
  };
})(window);
