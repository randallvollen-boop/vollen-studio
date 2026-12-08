/* Studio Mac — Quick Create.
   Prompt starters, the Characters/Pose/Outfit/Location picks, the composed
   prompt and the submission. Every choice the operator can make comes from
   the registry: connectors, engines, sizes and the LoRA choice are read from
   the bootstrap payload, never guessed here. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  const KINDS = [
    {kind: 'character', label: 'Characters'},
    {kind: 'pose', label: 'Pose'},
    {kind: 'outfit', label: 'Outfit'},
    {kind: 'location', label: 'Location'}
  ];

  const COMPOSE_TIMEOUT_MS = 30000;

  /* How long the line that says the operator's own words are safe stays on
     the screen after the picks change. */
  const WORDS_SAFE_MS = 6000;

  /* How many LoRAs one picture may carry. The Mac refuses a fifth one,
     and the screen says so rather than losing the tap. */
  const MAX_LORAS = 4;

  /* The biggest seed the schema takes. The seeds of a set of variations
     follow the one that was asked for, so the last leaves room. */
  const MAX_SEED = 4294967295;

  /* Where the draft of this screen is kept between visits. */
  const DRAFT_KEY = 'studio-mac-create-draft';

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

  /* The services that may draw a picture of one kind: on, set up, and
     publishing it. The in-page tools are not services. */
  function pictureConnectors(capabilityId, hasSource, world) {
    const list = worldConnectors(world).filter((spec) => spec &&
      spec.kind !== 'browser' && spec.state === 'active' &&
      spec.configured === true && capabilityOf(spec, capabilityId));
    /* An edit of a picture that is already here needs a service that may
       carry a picture. */
    if (capabilityId === 'edit' && hasSource) {
      const withSource = list.filter((spec) => {
        const cap = capabilityOf(spec, 'edit');
        return cap && cap.max_refs >= 1;
      });
      return withSource.length ? withSource : list;
    }
    return list;
  }

  /* The engines of one service for one kind of picture. */
  function pictureEngines(spec, capabilityId) {
    const cap = spec ? capabilityOf(spec, capabilityId) : null;
    return (cap && cap.engines) || [];
  }

  /* Where the way of looking at a picker is kept: the words of the
     operator's own list, or the pictures that stand for them. One key
     for each kind, and the choice is kept in this browser only. */
  const PICKER_VIEW_KEYS = {
    word_pose: 'vollen-studio-picker-view-word_pose',
    expression: 'vollen-studio-picker-view-expression'
  };

  /* The two ways a picker may be looked at. The words come first: a
     picker shows its pictures only when the operator asks for them. */
  const PICKER_VIEWS = {words: 'words', pictures: 'pictures'};

  /* The choice also lives in memory. Storage may be unavailable (for
     example in a private browser), but the switch must still work for
     this visit. A missing entry means storage has not been read yet. */
  const pickerViews = {};

  /* Which Quick Create sections start open. The shipped defaults are the
     prompt starters open and the picture slots closed.

     The operator's own choice replaces them: the sections they open stay
     open, and the ones they close stay closed. The choice is kept in this
     browser alone, and a browser that keeps nothing shows the shipped
     defaults. */
  const DEFAULT_SECTIONS = {
    starter: true,
    character: false,
    pose: false,
    outfit: false,
    location: false
  };

  /* Where the open and closed sections are kept on this device. */
  const SECTIONS_KEY = 'studio-mac-create-sections';

  /* The current visit keeps the choice even when localStorage is not
     available. A value read from storage is copied here once; later
     reads use this object so a failed write does not undo the tap. */
  let rememberedSections = null;

  /* What this device remembers about the sections. */
  function storedSections() {
    if (rememberedSections) return rememberedSections;
    try {
      const raw = global.localStorage.getItem(SECTIONS_KEY);
      if (!raw) return null;
      const stored = JSON.parse(raw);
      if (!stored || typeof stored !== 'object') return null;
      rememberedSections = stored;
      return rememberedSections;
    } catch (err) {
      /* private mode: the shipped way is used */
      return null;
    }
  }

  /* Remember that a section was left open (or closed) on this device. */
  function rememberSection(key, open) {
    const stored = storedSections() || {};
    stored[key] = open === true;
    rememberedSections = stored;
    try {
      global.localStorage.setItem(SECTIONS_KEY, JSON.stringify(stored));
    } catch (err) {
      /* private mode: the choice is only remembered for this visit */
    }
  }

  /* Which sections start open: the operator's own choice, or the shipped
     defaults. */
  function sectionsOf() {
    const stored = storedSections() || {};
    const wanted = {};
    Object.keys(DEFAULT_SECTIONS).forEach((key) => {
      wanted[key] = typeof stored[key] === 'boolean'
        ? stored[key]
        : DEFAULT_SECTIONS[key];
    });
    return wanted;
  }

  /* Whether the Advisor is on. It is on unless the operator turned it
     off, but the button only appears once the Mac has said so. */
  function advisorOn(preferences) {
    const stored = (preferences && preferences.advisor) || null;
    if (!stored) return false;
    return stored.enabled !== false;
  }

  /* The operator's expression library: the entries the Mac holds. The
     chip shows the label; the phrase is what goes into the prompt. */
  function expressionEntries(preferences) {
    const stored = (preferences || state.preferences() || {}).expressions;
    if (!stored || !Array.isArray(stored.items)) return [];
    return stored.items;
  }

  /* The operator's word poses: the poses in words. The chip shows the
     label; the phrase is what goes into the prompt. */
  function wordPoseEntries(preferences) {
    const stored = (preferences || state.preferences() || {}).word_poses;
    if (!stored || !Array.isArray(stored.items)) return [];
    return stored.items;
  }

  function readDraft() {
    try {
      const raw = global.sessionStorage.getItem(DRAFT_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (err) {
      return null;
    }
  }

  function writeDraft(draft) {
    try {
      global.sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
    } catch (err) {
      /* this page only */
    }
  }

  function clearDraft() {
    try {
      global.sessionStorage.removeItem(DRAFT_KEY);
    } catch (err) {
      /* this page only */
    }
  }

  /* The way one picker is looked at: the words of the operator's own
     list, or the pictures that stand for them. The words come first: a
     picker shows its pictures only when the operator asks for them. A
     browser that keeps nothing still shows the words. */
  function pickerView(kind) {
    if (Object.prototype.hasOwnProperty.call(pickerViews, kind)) {
      return pickerViews[kind];
    }
    try {
      const found = String(global.localStorage.getItem(PICKER_VIEW_KEYS[kind]) || '');
      pickerViews[kind] = found === PICKER_VIEWS.pictures
        ? PICKER_VIEWS.pictures : PICKER_VIEWS.words;
    } catch (err) {
      /* private mode: the words stay */
      pickerViews[kind] = PICKER_VIEWS.words;
    }
    return pickerViews[kind];
  }

  /* The way a picker is looked at is kept, so that the next visit shows
     the same one. */
  function rememberPickerView(kind, view) {
    pickerViews[kind] = view === PICKER_VIEWS.pictures
      ? PICKER_VIEWS.pictures : PICKER_VIEWS.words;
    try {
      global.localStorage.setItem(PICKER_VIEW_KEYS[kind], pickerViews[kind]);
    } catch (err) {
      /* private mode: the choice is not kept */
    }
  }

  function assetIdOf(asset) {
    return asset && (asset.asset_id || asset.id) ? String(asset.asset_id || asset.id) : '';
  }

  function assetNameOf(asset) {
    return asset && (asset.display_name || asset.name) ? String(asset.display_name || asset.name) : '';
  }

  function presetIdOf(preset) {
    return preset && (preset.preset_id || preset.id) ? String(preset.preset_id || preset.id) : '';
  }

  function descriptorForAsset(asset, kind) {
    const id = assetIdOf(asset);
    return {
      id: id,
      source_id: 'library',
      kind: kind,
      name: assetNameOf(asset),
      origin: 'asset:' + id,
      materialization: 'image',
      modes: ['picture'],
      /* The words that say how a character looks go with it: the
         composition puts them under the sentence of the character. */
      prompt_fragment: kind === 'character' ? String(asset.appearance_note || '') : '',
      /* The pictures of a character: the front one and the other views
         of the same person. */
      reference_images: state.referencePictures(asset)
    };
  }

  function descriptorForPreset(preset) {
    const id = presetIdOf(preset);
    return {
      id: id,
      source_id: 'presets',
      kind: 'starter',
      name: (preset && preset.name) || '',
      origin: 'preset:' + id,
      materialization: 'none',
      modes: ['picture'],
      prompt_fragment: (preset && preset.prompt) || ''
    };
  }

  /* The name of a starter as it is shown. The "Example: " in front of it
     marks the shelf it came from; it is not part of the name, and the
     name that is stored is left alone. */
  function starterName(preset) {
    const name = String((preset && preset.name) || '').trim();
    return name.replace(/^example:\s*/i, '');
  }

  /* How the shelf of prompts is read: by the name of a prompt, or by
     the picture that stands for it. The name is the shipped choice. */
  function starterView() {
    const preferences = state.preferences();
    const defaults = (preferences && preferences.defaults) || null;
    const wanted = defaults ? defaults.prompt_view : null;
    return wanted === 'picture' ? 'picture' : 'name';
  }

  /* The picture that stands for a prompt, when the shelf is read by its
     pictures. A prompt without a picture has no picture to show. */
  function starterPicture(preset) {
    if (starterView() !== 'picture') return null;
    const url = preset && preset.cover_thumb_url ? preset.cover_thumb_url : null;
    if (!url) return null;
    const image = document.createElement('img');
    image.className = 'prompt-tile-image';
    image.src = url;
    image.alt = '';
    image.loading = 'lazy';
    return image;
  }

  /* The two kinds of picture this screen makes: a picture from words, and
     an edit of a picture that is already here. The mode of the screen is
     the same in both: it is a picture either way. */
  const CREATE_VARIANTS = [
    {
      mode: 'picture',
      choice: 't2i',
      capability: 't2i',
      inputs: {required: [], optional: []}
    },
    {
      mode: 'picture',
      choice: 'edit',
      capability: 'edit',
      inputs: {required: ['reference_image'], optional: ['reference_images']}
    }
  ];

  /* What this screen would offer right now: the services that may make a
     picture from words, and the services that may edit a picture that is
     already here. The engines are the ones of the service. */
  function offers(world) {
    const list = [];
    CREATE_VARIANTS.forEach((variant) => {
      /* An edit is an edit of a picture that is already here: the
         services that may carry one are the ones that are offered. */
      const hasSource = variant.capability === 'edit';
      pictureConnectors(variant.capability, hasSource, world).forEach((spec) => {
        pictureEngines(spec, variant.capability).forEach((engine) => {
          list.push({
            screen: '#create',
            mode: variant.mode,
            choice: variant.choice,
            connectorId: spec.id,
            capability: variant.capability,
            engineId: engine ? engine.id : null,
            usable: Boolean(engine) && state.engineUsable(engine)
          });
        });
      });
    });
    return list;
  }

  StudioMac.screens['#create'] = {
    title: 'Quick Create',

    /* What this screen is: it makes a picture from words, and it edits a
       picture that is already here when one is brought in. */
    contract: {
      variants: CREATE_VARIANTS.slice()
    },

    /* The services this screen would offer right now, and the engines
       they draw with. */
    offers: offers,

    mount: function (root) {
      /* The nodes the Agent panel may point at, marked as the screen
         paints. Declared first: the first paint runs before the seam. */
      const agentNodes = {};
      const model = {
        selection: {mode: 'picture', starter: null, characters: [], pose: null, outfit: null, location: null, word_pose: null},
        assets: {},
        prompt: '',
        manual: false,
        pending: false,
        /* Whether the screen says right now that the operator's own words
           are safe. The line shows right after the picks change and goes
           away by itself. */
        wordsSafe: false,
        presets: [],
        /* The starters of the old studio: the prompts that may be used
           at once, and what each of them makes. */
        starters: [],
        libraries: {character: [], pose: [], outfit: [], location: []},
        expressions: [],
        /* The pictures that stand for the expressions, by the id of the
           expression. */
        expressionLinks: {},
        /* The operator's word poses: the poses that are words and not
           pictures. */
        wordPoses: [],
        /* The pictures that stand for the poses in words, by the id of
           the pose. */
        wordPoseLinks: {},
        /* The LoRAs that fit the service and the engine of now: the
           chips of the LoRA row are the ones the Mac says fit. */
        picker: state.loraPicker(),
        options: {
          connectorId: null,
          engineId: null,
          width: null,
          height: null,
          shape: 'portrait',
          tier: 'standard',
          custom: false,
          editSize: null,
          speedLora: null,
          /* The LoRAs of the operator that ride the picture: each one
             with its own strength. */
          loras: [],
          seed: '',
          /* How many pictures one Make asks for. */
          variations: 1
        },
        capability: 't2i',
        toolId: 'quick',
        source: null,
        sourceUrl: '',
        /* The extra pictures of an edit: more references than the four
           slots hold. Each one says where it came from, so the request
           can name it. */
        extras: [],
        slot: null,
        recipe: null,
        recipeAssets: [],
        recipeEdit: null,
        recipePlaceholders: [],
        sections: sectionsOf(),
        estimate: null,
        estimateFailed: false,
        jobEstimate: null,
        /* The one line that says an engine was not available here and
           another one was taken instead. */
        engineNotice: '',
        /* How many picks the last change put back: the screen says so
           rather than dropping a piece quietly. */
        trimmed: 0,
        /* The prompt in the box is the studio's own writing: the
           composition wrote it, or a recipe brought it back. A sentence
           of the studio may be taken out of it; the words of the
           operator are never touched. */
        studioPrompt: false,
        /* Whether the Advisor had a look at the words of this job. */
        advisorUsed: false,
        stopped: false
      };

      /* The timer of the line that says the operator's own words are
         safe. */
      let wordsSafeTimer = null;

      const handoff = state.takeHandoff();
      /* A handoff wins: the draft is only restored when nothing was handed
         over. */
      const draft = handoff ? null : readDraft();
      if (handoff && handoff.intent === 'create') {
        if (handoff.toolId) model.toolId = handoff.toolId;
        if (handoff.capability === 'edit') model.capability = 'edit';
        if (handoff.slot) model.slot = handoff.slot;
      }
      if (handoff && handoff.intent === 'recipe-card') {
        model.recipeEdit = handoff;
      }
      if (handoff && handoff.intent === 'picks' && handoff.picks) {
        /* Picks from Libraries: each fills its slot; references mean Edit. */
        ['pose', 'outfit', 'location'].forEach((kind) => {
          const asset = handoff.picks[kind];
          const id = assetIdOf(asset);
          if (!id) return;
          model.selection[kind] = id;
          model.assets[id] = descriptorForAsset(asset, kind);
        });
        /* The character goes into the first slot: the second one is the
           operator's own choice. */
        const person = handoff.picks.character;
        const personId = assetIdOf(person);
        if (personId) {
          setCharacters([{id: personId, expression: null}]);
          model.assets[personId] = descriptorForAsset(person, 'character');
        }
        model.capability = 'edit';
      }
      if (handoff && handoff.intent === 'gallery-source') {
        model.source = {jobId: handoff.jobId || '', artifactId: handoff.artifactId || null};
        model.capability = 'edit';
        /* The edit runs where the picture was made; a service that
           cannot edit falls back to the default. */
        if (handoff.connectorId && state.connector(handoff.connectorId)) {
          model.options.connectorId = handoff.connectorId;
        }
        if (model.source.jobId) loadSourceThumbnail();
      }
      if (handoff && handoff.intent === 'recipe' && handoff.recipe) {
        model.recipe = handoff.recipe;
      }
      if (handoff && handoff.intent === 'prompt' && typeof handoff.prompt === 'string') {
        /* A prompt from the library lands in the box as the operator's own
           words: a pick never overwrites it. */
        model.prompt = handoff.prompt;
        model.manual = true;
      }

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'create');

      /* ---- header ---- */
      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Quick Create'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', 'Describe your picture. Add a character, pose, outfit or location if you like.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('quick-create'));
      /* The one gear: the picture options, in the same sheet that every
         other tool opens from its own gear. */
      const options = ui.optionsPanel({
        testid: 'create-settings',
        closeTestid: 'create-settings-close',
        paint: (host) => paintSettings(host)
      });
      header.appendChild(options.gear);
      screen.appendChild(header);

      /* The engine card: the engine that draws the picture, and the
         service it runs on. It is the first thing in the form, and Change
         opens the picture options, where the service and the engine are
         chosen. */
      const engineCard = ui.engineCard({
        testid: 'create-engine',
        name: engineCardName(),
        where: engineCardWhere(),
        onChange: () => options.open(),
        changeTestid: 'create-engine-change'
      });
      /* The card is a box of its own: it stands at the top of the form. A
         helper that answers with something else leaves the screen without
         a card. */
      if (engineCard.root) screen.appendChild(engineCard.root);

      if (model.recipeEdit) {
        const recipeBar = ui.el('div', 'system-banner');
        recipeBar.appendChild(ui.el('span', '', 'Card ' +
          (model.recipeEdit.cardNumber || '') + ' of ' +
          (model.recipeEdit.recipeName || 'recipe')));
        screen.appendChild(recipeBar);
      }

      const banner = ui.el('div');
      screen.appendChild(banner);

      /* ---- steps ---- */
      /* The steps: one column on a phone; on a wide screen the starter
         spans the width and the optional picks sit in a grid, so the whole
         form fits the window (app.css, .create-steps). */
      const steps = ui.el('div', 'create-steps');
      /* The picks and the pictures to edit share one pane. On a desktop it
         is the part that scrolls when it holds more than fits, so the
         prompt and Make picture stay in view (app.css, .create-picks). */
      const picksPane = ui.el('div', 'create-picks');
      picksPane.appendChild(steps);
      screen.appendChild(picksPane);

      const starterStep = buildStep('Start with a prompt', model.sections.starter, 'starter');
      starterStep.node.classList.add('step--starter');
      const starterChips = ui.el('div', 'chips starter-chips');
      starterStep.body.appendChild(starterChips);
      starterStep.body.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Browse prompts', () => browseStarters(), {icon: 'list'}));
      steps.appendChild(starterStep.node);

      const kindSteps = {};
      KINDS.forEach((entry) => {
        const step = buildStep(entry.label + ' (optional)', model.sections[entry.kind], entry.kind);
        step.node.classList.add('step--pick');
        if (entry.kind !== 'character') {
          step.body.appendChild(ui.el('div', 'picker-summary'));
          const row = ui.el('div', 'row');
          row.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Choose', () => chooseKind(entry.kind), {testid: 'create-' + entry.kind + '-choose', icon: 'references'}));
          row.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Upload', () => uploadKind(entry.kind), {testid: 'create-' + entry.kind + '-upload', icon: 'upload'}));
          row.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove', () => removeKind(entry.kind), {testid: 'create-' + entry.kind + '-remove', icon: 'close'}));
          step.body.appendChild(row);
        }
        steps.appendChild(step.node);
        kindSteps[entry.kind] = step;
      });

      /* The Characters step holds its own slots. The slots are painted
         again whenever the picks change, so the step is emptied here and
         filled there. */
      const characterSlotsBox = ui.el('div', 'character-slots');
      characterSlotsBox.setAttribute('data-testid', 'create-character-slots');
      kindSteps.character.body.appendChild(characterSlotsBox);

      /* The quiet line about the engine and two faces: it shows when two
         characters are picked and the engine is the one that keeps two
         faces apart less well. The engine is never changed for the
         operator. */
      const characterHint = ui.el('div', 'field-hint');
      characterHint.setAttribute('data-testid', 'create-two-character-hint');
      characterHint.hidden = true;
      characterHint.style.display = 'none';
      kindSteps.character.body.appendChild(characterHint);

      /* The word poses: under the Pose pick, the poses of the operator's
         own list, in words. A word pose and a pose picture are two poses:
         the screen puts one away when the other is picked, and says so
         in the line under the row. */
      const wordPoseRow = ui.el('div', 'word-pose-row');
      wordPoseRow.setAttribute('data-testid', 'create-word-pose');
      const poseBody = kindSteps.pose.body;
      poseBody.appendChild(wordPoseRow);
      /* The line that says what the last change put away. */
      const poseNotice = ui.el('div', 'status');
      poseNotice.setAttribute('role', 'status');
      poseNotice.setAttribute('data-testid', 'create-pose-notice');
      poseNotice.hidden = true;
      poseNotice.style.display = 'none';
      poseBody.appendChild(poseNotice);

      /* Reference pictures: any number, up to what the engine takes,
         beside the named slots. The step is there whenever the service
         can edit with pictures; adding one makes the request an edit. */
      const extraStep = buildStep('Reference pictures (optional)', false, 'extras');
      extraStep.node.classList.add('step--pick');
      extraStep.body.appendChild(ui.el('div', 'picker-summary'));
      const extraRow = ui.el('div', 'row');
      extraRow.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Choose', () => chooseExtra(), {testid: 'create-extras-choose', icon: 'references'}));
      extraRow.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Upload', () => uploadExtra(), {testid: 'create-extras-upload', icon: 'upload'}));
      extraRow.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove', () => removeExtras(), {testid: 'create-extras-remove', icon: 'close'}));
      extraStep.body.appendChild(extraRow);
      steps.appendChild(extraStep.node);

      /* ---- the pictures to edit ---- */

      const editSection = ui.el('div', 'card');
      editSection.setAttribute('data-testid', 'create-edit');
      picksPane.appendChild(editSection);

      /* ---- prompt ---- */
      const promptField = ui.el('label', 'field create-prompt-field');
      promptField.appendChild(ui.el('span', 'field-label', 'Prompt'));
      const textarea = ui.el('textarea', 'textarea');
      textarea.maxLength = 6000;
      textarea.rows = 6;
      textarea.setAttribute('data-testid', 'create-prompt');
      textarea.addEventListener('input', () => {
        model.prompt = textarea.value;
        model.manual = true;
        model.pending = false;
        paintComposeStatus();
        saveDraft();
      });
      promptField.appendChild(textarea);
      screen.appendChild(promptField);

      /* Copy or clear the prompt alone; Clear all below resets everything. */
      const promptTools = ui.el('div', 'row prompt-tools');
      /* The Advisor: better words for the same idea. The button stays
         hidden until the preferences say the Advisor is on. */
      let manualBefore = false;
      const improvePrompt = ui.advisor.button(() => {
        ui.advisor.improve({
          readPrompt: () => textarea.value,
          mode: 'picture',
          details: advisorDetails,
          pictures: advisorPictureCount,
          button: improvePrompt,
          onApply: (suggestion) => {
            manualBefore = model.manual;
            textarea.value = suggestion;
            model.prompt = suggestion;
            model.manual = true;
            model.pending = false;
            /* The Advisor had a look at the words: the job says so, and
               the recipe of the picture says it too. */
            model.advisorUsed = true;
            paintComposeStatus();
            saveDraft();
          },
          onRevert: (before) => {
            textarea.value = before;
            model.prompt = before;
            model.manual = manualBefore;
            model.advisorUsed = false;
            paintComposeStatus();
            saveDraft();
          }
        });
      });
      promptTools.appendChild(improvePrompt);
      /* The level the Advisor sees: the chip opens a sheet that changes it
         for this request only. */
      const advisorLevelChip = ui.advisor.levelChip();
      promptTools.appendChild(advisorLevelChip);
      /* The camera: a small button that opens the camera sheet. The phrase
         of the choice goes after the words of the operator. */
      const cameraButton = ui.button('ds-btn ds-btn--sm ds-btn--secondary', 'Camera',
        () => openCameraSheet(), {icon: cameraIcon()});
      cameraButton.setAttribute('data-testid', 'create-camera-open');
      promptTools.appendChild(cameraButton);
      const copyPrompt = ui.button('ds-btn ds-btn--sm ds-btn--ghost', 'Copy', () => copyPromptText(), {icon: 'copy'});
      copyPrompt.setAttribute('data-testid', 'create-copy-prompt');
      copyPrompt.setAttribute('aria-label', 'Copy prompt');
      const clearPrompt = ui.button('ds-btn ds-btn--sm ds-btn--ghost', 'Clear', () => clearPromptText(), {icon: 'close'});
      clearPrompt.setAttribute('data-testid', 'create-clear-prompt');
      clearPrompt.setAttribute('aria-label', 'Clear prompt');
      promptTools.appendChild(copyPrompt);
      promptTools.appendChild(clearPrompt);
      screen.appendChild(promptTools);

      if (model.recipeEdit) loadCard(model.recipeEdit.card);
      else if (draft) restoreDraft(draft);
      else applyRecipe();
      if (model.manual && !textarea.value) textarea.value = model.prompt;

      const composeStatus = ui.el('div', 'compose-status');
      composeStatus.setAttribute('role', 'status');
      screen.appendChild(composeStatus);

      const applyRow = ui.el('div', 'row');
      screen.appendChild(applyRow);

      /* The work that is being made: the time, and the way back to it. */
      const workBox = ui.el('div');
      workBox.setAttribute('data-testid', 'create-work');
      screen.appendChild(workBox);
      const workActions = ui.el('div', 'row');
      screen.appendChild(workActions);

      const startFresh = ui.button('ds-btn ds-btn--ghost', 'Clear all', () => startOver(), {icon: 'refresh'});
      startFresh.setAttribute('data-testid', 'create-start-fresh');
      const footerRow = ui.el('div', 'row');
      footerRow.appendChild(startFresh);
      screen.appendChild(footerRow);

      /* The one line that says what is about to happen. */
      const summary = ui.el('button', 'quick-summary');
      summary.type = 'button';
      summary.setAttribute('data-testid', 'create-summary');
      summary.addEventListener('click', () => options.open());
      screen.appendChild(summary);

      const generate = ui.button('ds-btn ds-btn--primary', 'Make picture', () => generatePicture(), {icon: 'create'});
      generate.setAttribute('data-testid', 'create-generate');
      /* Generate stays in reach: a bar that sticks above the phone dock.
         One full-width button and one icon button beside it, the way
         the original's Quick screen does it. */
      const bar = ui.el('div', 'create-bar');
      const savePrompt = ui.iconButton('bookmark', 'Save as prompt', () => saveAsPrompt());
      bar.appendChild(savePrompt);
      bar.appendChild(generate);
      if (model.recipeEdit) {
        generate.hidden = true;
        savePrompt.hidden = true;
        bar.appendChild(ui.button('ds-btn ds-btn--primary', 'Save card', () => saveRecipeCard(),
          {testid: 'recipe-save-card'}));
        bar.appendChild(ui.button('ds-btn ds-btn--ghost', 'Cancel', () => cancelRecipeCard(),
          {testid: 'recipe-cancel-card'}));
      }
      screen.appendChild(bar);

      const results = ui.el('section', 'session-results');
      results.setAttribute('data-testid', 'create-results');

      /* On a wide screen the pictures sit beside the form, in the room
         that is otherwise empty; on a phone they follow it (app.css,
         .create-layout). */
      const main = ui.el('div', 'create-main');
      Array.from(screen.children).forEach((child) => main.appendChild(child));
      screen.appendChild(main);
      screen.appendChild(results);
      screen.classList.add('create-layout');

      root.appendChild(screen);

      /* ---- helpers ---- */

      function buildStep(label, open, key) {
        const node = ui.el('details', 'step');
        if (open) node.open = true;
        const summary = ui.el('summary', '', label);
        node.appendChild(summary);
        const body = ui.el('div', 'step-body');
        node.appendChild(body);
        const step = {node: node, summary: summary, body: body, key: key, touched: false};
        /* The operator's own choice is remembered: the section they open
           stays open, and the one they close stays closed. A section that
           a handoff opened is not their choice, and is not remembered. */
        summary.addEventListener('click', () => {
          step.touched = true;
        });
        node.addEventListener('toggle', () => {
          if (!step.touched) return;
          rememberSection(key, node.open);
          /* Only this user toggle is a preference. A later handoff may
             open the section to show its new pick without changing it. */
          step.touched = false;
        });
        return step;
      }

      function paintBanner() {
        ui.clear(banner);
        state.systemNotices().forEach((notice) => {
          banner.appendChild(ui.el('div', 'system-banner system-banner--' + notice.kind, notice.text));
        });
      }

      function paintComposeStatus() {
        ui.clear(composeStatus);
        ui.clear(applyRow);
        const unavailable = !eligibleConnectors().length;
        generate.disabled = unavailable;
        if (unavailable) {
          composeStatus.appendChild(ui.el('div', 'status status--warn',
            'Not available with your services.'));
        } else if (model.pending) {
          composeStatus.appendChild(ui.el('div', 'status status--warn',
            'The picks changed.'));
          const apply = ui.button('ds-btn ds-btn--secondary', 'Apply the picks', () => {
            model.manual = false;
            model.pending = false;
            /* The operator asked for the picks to take over: the line
               that said their words were safe goes away with it. */
            model.wordsSafe = false;
            compose();
          }, {icon: 'check'});
          apply.setAttribute('data-testid', 'create-apply');
          applyRow.appendChild(apply);
        } else if (model.engineNotice) {
          /* The engine that was asked for cannot run here, and another one
             took its place. */
          composeStatus.appendChild(ui.el('div', 'status status--warn', model.engineNotice));
        }
        /* The operator's own words are safe: the line says so right after
           the picks change, and goes away by itself. */
        if (model.wordsSafe) {
          composeStatus.appendChild(ui.el('div', 'status',
            'Your own words. The picks will not overwrite them.'));
        }
      }

      /* The line that says the operator's own words are safe. It shows
         right after the picks change and goes away on the next compose,
         or after a few seconds on its own. */
      function sayWordsAreSafe() {
        model.wordsSafe = true;
        if (wordsSafeTimer) global.clearTimeout(wordsSafeTimer);
        wordsSafeTimer = global.setTimeout(() => {
          wordsSafeTimer = null;
          model.wordsSafe = false;
          paintComposeStatus();
        }, WORDS_SAFE_MS);
      }

      /* ---- the one line above the bar ---- */

      /* The engine the request would ride. */
      function currentEngine() {
        const spec = state.connector(model.options.connectorId);
        const engines = pictureEngines(spec, model.capability);
        return engines.filter((item) => item.id === model.options.engineId)[0] || null;
      }

      /* How many pictures the request may carry: the engine says, and
         this Mac says how many it will do. The bootstrap carries the
         limit of every engine, so the number is never guessed here. An
         engine the bootstrap says nothing about keeps the limit of the
         studio. */
      function maxReferences() {
        return state.maxReferences(
          currentEngine(), model.capability, model.options.engineId);
      }

      /* The name of the engine the request would ride, said by what it
         does. */
      function chosenEngineName() {
        return state.engineLabel(currentEngine()) ||
          state.engineNameOf(model.options.engineId) || 'this engine';
      }

      /* The line that says how many pictures this engine takes. */
      function referenceLimitText() {
        return 'Up to ' + maxReferences() + ' pictures with ' +
          chosenEngineName() + ': remove one to add another.';
      }

      /* The size the request would be made at, and whether it is one of
         the operator's own. An edit may follow its first picture instead. */
      function sizeChoice() {
        let mode = model.options.custom ? 'custom' : 'shape';
        if (model.capability === 'edit' && model.options.editSize === 'match') {
          mode = 'match';
        }
        return {
          mode: mode,
          shape: model.options.shape,
          tier: model.options.tier,
          width: model.options.width,
          height: model.options.height
        };
      }

      /* The choice the engine offers: a shape and a tier, or a size of
         one's own. */
      function applySizeChoice(choice) {
        model.options.shape = choice.shape;
        model.options.tier = choice.tier;
        model.options.custom = choice.mode === 'custom';
        model.options.width = choice.width;
        model.options.height = choice.height;
      }

      /* The size the request would carry. An edit that follows its first
         picture has no size of its own. */
      function sizeForRequest() {
        if (model.capability === 'edit' && model.options.editSize === 'match') {
          return {width: null, height: null};
        }
        return {width: model.options.width, height: model.options.height};
      }

      /* The name of an engine, said by what it does. A service that
         offers only its own default engine calls it "Default"; here it
         says what that engine makes. */
      function engineName(engine) {
        const label = String((engine && engine.label) || (engine && engine.id) || '');
        if (label.toLowerCase() !== 'default') return label;
        return model.capability === 'edit' ? 'Edit' : 'From words';
      }

      /* How long the picture takes. A cloud service owns its wait hint;
         this Mac's learned render time only describes work done here.
         Several pictures are made one after another here. */
      function waitText() {
        const spec = state.connector(model.options.connectorId);
        const cloud = spec && spec.kind === 'api' && spec.privacy_class === 'offbox_media';
        if (cloud) return String(spec.latency_hint || '').trim();
        if (model.estimate) {
          const count = variationCount();
          /* "about 5 min" or "under a minute": never "About under a minute". */
          const words = StudioMac.fmt.rangeWords(
            model.estimate.low_s * count, model.estimate.high_s * count);
          const under = words === 'under a minute';
          const waiting = Number(model.estimate.queue_wait_s) || 0;
          return waiting ? 'About ' + StudioMac.fmt.minutes(waiting) + ' waiting + ' + words + ' making'
            : (under ? 'Under a minute' : 'About ' + words) + ' making';
        }
        if (model.estimateFailed) return 'unknown';
        return 'estimating…';
      }

      /* The same words in the settings card, where the full hint of the
         service is shown as well. */
      function waitNote() {
        const spec = state.connector(model.options.connectorId);
        const cloud = spec && spec.kind === 'api' && spec.privacy_class === 'offbox_media';
        if (cloud) return String(spec.latency_hint || '').trim();
        if (model.estimate) {
          const count = variationCount();
          return StudioMac.fmt.range(
            model.estimate.low_s * count, model.estimate.high_s * count);
        }
        return (spec && spec.latency_hint) || 'Unknown';
      }

      /* The name on the card: the engine the request would ride, said by
         what it does. A service that offers only its own default engine
         calls it "From words" or "Edit" here. */
      function engineCardName() {
        const engine = currentEngine();
        if (!engine) return chosenEngineName();
        return engineName(engine);
      }

      /* The second line of the card: the service the picture runs on, and
         what it costs. A service that does the work here, for nothing,
         says so. */
      function engineCardWhere() {
        const spec = state.connector(model.options.connectorId);
        const service = spec ? (spec.label || StudioMac.wording.This())
          : StudioMac.wording.This();
        const capability = capabilityOf(spec, model.capability);
        if (capability && capability.free === true) return service + ' · Free';
        const cost = costText();
        return cost ? service + ' · ' + cost : service;
      }

      /* The card says the engine of now. It is painted again with the
         summary: the service and the engine may change under it. A screen
         without a card has nothing to paint. */
      function paintEngineCard() {
        if (!engineCard || typeof engineCard.set !== 'function') return;
        engineCard.set(engineCardName(), engineCardWhere());
      }

      function paintSummary() {
        paintEngineCard();
        ui.clear(summary);
        const spec = state.connector(model.options.connectorId);
        const where = spec ? (spec.label || StudioMac.wording.This())
          : StudioMac.wording.This();
        summary.appendChild(ui.el('span', 'quick-summary-name',
          summarySize()));
        summary.appendChild(ui.el('span', 'quick-summary-dot', '·'));
        summary.appendChild(ui.el('span', 'quick-summary-where', where));
        const cost = costText();
        if (cost) {
          summary.appendChild(ui.el('span', 'quick-summary-dot', '·'));
          summary.appendChild(ui.el('span', 'quick-summary-cost', cost));
        }
        const wait = waitText();
        if (wait) {
          summary.appendChild(ui.el('span', 'quick-summary-dot', '·'));
          summary.appendChild(ui.el('span', 'quick-summary-wait', wait));
        }
      }

      /* The size in one line: the shape and a number, or the words of an
         edit that follows its first picture. */
      function summarySize() {
        if (model.capability === 'edit' && model.options.editSize === 'match') {
          return 'Same as the picture';
        }
        return ui.sizeSummary(sizeChoice(), currentEngine());
      }

      /* ---- the estimate ---- */

      /* The estimate is asked for again when the engine, the size, the
         pictures, the speed setting or the two switches change. A run of
         changes asks once, not once each. */
      const estimates = ui.estimateRequest({
        delay: 300,
        load: (query) => StudioMac.api.estimate(query),
        apply: (value) => {
          model.estimate = value;
          model.estimateFailed = !value;
          paintSummary();
          paintWaitNote();
        }
      });

      /* The settings card, while it is open. */

      /* Only the source identity is needed: the server resolves its
         stored dimensions without opening the picture. */
      function estimateShape() {
        const size = sizeForRequest();
        const references = referencesFor();
        const source = {};
        return {
          connectorId: model.options.connectorId,
          engineId: model.options.engineId,
          capability: model.capability,
          refs: references.length,
          speedLora: model.options.speedLora,
          width: size.width,
          height: size.height,
          editSize: model.capability === 'edit' ? model.options.editSize : null,
          sourceJobId: source.job_id,
          sourceAssetId: source.asset_id,
          sourceArtifactId: source.artifact_id
        };
      }

      function scheduleEstimate() {
        if (model.recipeEdit) return;
        if (model.stopped) return;
        estimates.request(estimateShape());
      }

      /* The wait line of the settings card, when it is open. */
      function paintWaitNote() {
        const host = options.host();
        if (!host) return;
        const node = host.querySelector('[data-testid="create-wait"]');
        if (node) node.textContent = waitNote();
      }

      /* ---- the work that is being made ---- */

      let work = null;
      let displayedJobId = null;

      /* The estimate of the job that is running: it says how long this
         kind of picture has taken on this Mac. */
      function jobEstimateOf(job) {
        if (!job || job.estimate_s === null || job.estimate_s === undefined) return null;
        const expected = Number(job.estimate_s) || 0;
        const high = Number(job.high_s) || Math.round(expected * 1.25);
        return {estimate_s: expected, high_s: high};
      }

      function clearWork(jobId) {
        if (jobId && displayedJobId !== jobId) return;
        if (work) {
          work.stop();
          work = null;
        }
        displayedJobId = null;
        ui.clear(workBox);
        ui.clear(workActions);
        /* The button comes back: there is nothing running now. */
        generate.disabled = false;
        ui.setLabel(generate, 'Make picture');
      }

      /* Show the work: how long it has been going on, and the way to stop
         it. */
      function showWork(jobId, startedAt) {
        clearWork();
        displayedJobId = jobId;
        work = ui.workingStatus({
          startedAt: startedAt,
          estimate: function () { return model.jobEstimate; }
        });
        workBox.appendChild(work.node);
        const cancel = ui.button('ds-btn ds-btn--secondary', 'Cancel', () => cancelWork(jobId), {icon: 'close'});
        cancel.setAttribute('data-testid', 'create-cancel');
        workActions.appendChild(cancel);
        /* The picture is in the queue: the button comes back, so that
           another one may be asked for while this one waits. */
        generate.disabled = false;
        ui.setLabel(generate, 'Make picture');
      }

      /* The picture is not lost when the Mac stops answering: the poll goes
         on, more slowly, until the job answers again. */
      function watchJob(jobId, startedAt) {
        showWork(jobId, startedAt);
        return ui.pollJob(jobId, {
          onLost: (err, retryNow) => {
            if (work && displayedJobId === jobId) work.lost(err, retryNow);
            StudioMac.router.reportError(err);
          },
          onUpdate: (current) => {
            if (!work || displayedJobId !== jobId) return;
            if (current.state === 'queued') {
              /* It waits for its turn: the queue says where it stands. */
              work.set(StudioMac.fmt.waiting(current));
              return;
            }
            if (!work.running) {
              /* The render has started: the clock counts the render. */
              work.running = true;
              const started = current.started_at ? Date.parse(current.started_at) : NaN;
              work.since(isNaN(started) ? startedAt : started);
            }
            if (current.estimate_s) model.jobEstimate = jobEstimateOf(current);
            if (current.state === 'failed' && current.error) {
              work.set(current.error.message || 'The picture could not be made.', 'error');
            }
          }
        }).then((finished) => {
          if (model.stopped) return finished;
          if (displayedJobId === jobId) {
            clearWork(jobId);
            ui.clearWork(ui.WORK_KEYS.create);
          }
          return finished;
        }, (err) => {
          if (model.stopped) return null;
          if (work && displayedJobId === jobId) {
            work.set(StudioMac.api.messageOf(err), 'error');
            work.stop();
          } else {
            composeStatus.textContent = StudioMac.api.messageOf(err);
          }
          ui.clear(workActions);
          StudioMac.router.reportError(err);
          return null;
        });
      }

      async function cancelWork(jobId) {
        try {
          await StudioMac.api.post('/api/jobs/' + encodeURIComponent(jobId) + '/cancel', {});
          if (work && displayedJobId === jobId) work.set('The picture was cancelled.');
        } catch (err) {
          if (work && displayedJobId === jobId) work.set(StudioMac.api.messageOf(err), 'error');
          StudioMac.router.reportError(err);
        }
      }

      /* The work this screen had in hand when it was left: it is found
         again instead of being started over. */
      async function resumeWork() {
        const saved = ui.readWork(ui.WORK_KEYS.create);
        if (!saved || !saved.jobId) return;
        const startedAt = saved.startedAt || Date.now();
        try {
          const job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(saved.jobId));
          if (model.stopped) return;
          model.jobEstimate = jobEstimateOf(job);
          const done = job && (job.state === 'completed' || job.state === 'failed' || job.state === 'cancelled');
          if (done) {
            ui.clearWork(ui.WORK_KEYS.create);
            if (job.state === 'completed') showResult(job);
            return;
          }
          await watchJob(saved.jobId, startedAt);
        } catch (err) {
          if (model.stopped) return;
          if (StudioMac.api.codeOf(err) === 'not_found' ||
              StudioMac.api.codeOf(err) === 'job_not_found') {
            /* The job is gone: there is nothing to wait for. */
            ui.clearWork(ui.WORK_KEYS.create);
            return;
          }
          /* The Mac did not answer: the picture may still be being made. */
          await watchJob(saved.jobId, startedAt);
        }
      }

      /* The picture that was made: it joins the results of this session. */
      function showResult(job) {
        composeStatus.textContent = 'The picture is ready.';
        const artifact = (job.artifacts || [])[0];
        if (!artifact) return;
        state.addResult({
          url: artifact.url || StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false),
          when: StudioMac.fmt.when(job.completed_at || job.created_at),
          /* The job and the artifact of this picture: a fix of it must
             know which picture it is. */
          jobId: job.job_id,
          artifactId: artifact.artifact_id
        });
        paintResults();
      }

      /* ---- a fresh start ---- */

      /* Everything the operator wrote or picked is put away. The engine and
         the size stay: they are the last used ones. */
      async function copyPromptText() {
        const text = textarea.value.trim();
        if (!text) {
          ui.toast('There is no prompt to copy yet.');
          return;
        }
        const copied = await ui.copyText(text, textarea);
        ui.toast(copied ? 'Prompt copied.' : 'Prompt selected: copy it from the menu.');
      }

      function clearPromptText() {
        if (!textarea.value) return;
        const before = textarea.value;
        const wasManual = model.manual;
        /* The picks stay; a new pick writes a fresh prompt again. */
        model.prompt = '';
        model.manual = false;
        model.pending = false;
        model.wordsSafe = false;
        /* The words of the Advisor are gone with the prompt. */
        model.advisorUsed = false;
        textarea.value = '';
        paintComposeStatus();
        saveDraft();
        textarea.focus();
        ui.toast('Prompt cleared.', '', {actionLabel: 'Undo', duration: 6000, onAction: () => {
          model.prompt = before;
          model.manual = wasManual;
          textarea.value = before;
          paintComposeStatus();
          saveDraft();
        }});
      }

      /* The camera picker, when the file that holds it is on the page. */
      function cameraPicker() {
        return (StudioMac && StudioMac.camera) ? StudioMac.camera : null;
      }

      /* The icon of the camera: the one of the registry, or the film strip. */
      function cameraIcon() {
        const camera = cameraPicker();
        return camera ? camera.iconName() : 'film';
      }

      /* The camera: the phrase of the choice goes after the words of the
         operator, and the words of the operator stay as they are. */
      function openCameraSheet() {
        const camera = cameraPicker();
        if (!camera) return;
        camera.openSheet({
          read: () => textarea.value,
          write: (text) => {
            textarea.value = text;
            model.prompt = text;
            model.manual = true;
            model.pending = false;
            paintComposeStatus();
            saveDraft();
          }
        });
      }

      function startOver() {
        const snapshot = draftNow();
        if (!model.recipeEdit) clearDraft();
        model.prompt = '';
        model.manual = false;
        model.pending = false;
        model.wordsSafe = false;
        model.selection = {mode: 'picture', starter: null, characters: [], pose: null, outfit: null, location: null, word_pose: null};
        model.assets = {};
        model.source = null;
        model.sourceUrl = '';
        model.extras = [];
        model.capability = 't2i';
        model.recipe = null;
        model.recipeAssets = [];
        model.options.seed = '';
        model.trimmed = 0;
        /* The prompt is gone: nothing of the studio is in it any more. */
        model.studioPrompt = false;
        /* The words of the Advisor are gone with it. */
        model.advisorUsed = false;
        /* The words of the pose go away with the rest. */
        sayPoseNotice('');
        textarea.value = '';
        paintStarters();
        paintKindSummaries();
        paintComposeStatus();
        paintSummary();
        scheduleEstimate();
        ui.toast('Cleared everything.', '', {actionLabel: 'Undo', duration: 6000, onAction: () => {
          restoreDraft(snapshot);
          paintStarters();
          paintKindSummaries();
          paintComposeStatus();
          paintSummary();
          scheduleEstimate();
          saveDraft();
        }});
      }

      function paintKindSummaries() {
        syncCapability();
        const locked = baseReferencesFor().length >= maxReferences();
        KINDS.forEach((entry) => {
          if (entry.kind === 'character') return;
          const step = kindSteps[entry.kind];
          const summary = step.body.querySelector('.picker-summary');
          ui.clear(summary);
          const picked = model.selection[entry.kind];
          const descriptor = picked ? model.assets[picked] : null;
          if (descriptor) {
            const thumb = ui.el('img', 'chip-thumb');
            thumb.src = '/api/assets/' + encodeURIComponent(picked) + '/thumbnail';
            thumb.alt = '';
            thumb.loading = 'lazy';
            summary.appendChild(thumb);
            summary.appendChild(ui.el('span', 'picker-item-label', descriptor.name || entry.label));
          }
          const buttons = step.body.querySelectorAll('.row .ds-btn');
          if (buttons.length >= 3) {
            /* An edit takes as many pictures as the engine and this Mac
               allow. The rest cannot be chosen until one of them is
               removed. */
            const full = locked && !picked;
            buttons[0].disabled = full;
            buttons[1].disabled = full;
            buttons[2].disabled = !picked;
          }
          /* The quiet line about the room the characters leave. */
          paintRoomLine(step, !picked);
        });
        paintEditSection();
        /* The character slots have their own rows: each character gets
           the expressions of the operator's own list. */
        paintCharacterStep();
        /* The word poses belong to the Pose step: they are there whenever
           the step is open. */
        paintWordPoseRow();
        /* The extra pictures are only offered when the engine may take
           more than the slots and the source hold. */
        paintExtras();
        /* The pictures change what the request is: an edit follows its
           first picture, a picture from words takes a size. */
        paintSummary();
      }

      /* The quiet line that says how much room the characters leave
         in the picture limit. It stands under the buttons of the steps
         that are still empty, and it is the reason a step cannot be
         filled any more. */
      function paintRoomLine(step, empty) {
        let line = step.body.querySelector('.character-room');
        const wanted = (twoCharacters() && empty) ? roomText() : '';
        if (!wanted) {
          if (line) line.remove();
          /* The reason goes with the line. */
          const stale = step.body.querySelectorAll('.row .ds-btn');
          stale.forEach((button) => button.removeAttribute('title'));
          return;
        }
        if (!line) {
          line = ui.el('div', 'field-hint character-room');
          line.setAttribute('data-testid', 'create-character-room');
          /* The line stands under the buttons it is the reason of. */
          const buttons0 = step.body.querySelector('.row');
          if (buttons0 && buttons0.nextSibling) {
            step.body.insertBefore(line, buttons0.nextSibling);
          } else {
            step.body.appendChild(line);
          }
        }
        line.textContent = wanted;
        /* The reason sits in the buttons it belongs to, the way the
           reason of a size sits in its chip. */
        const buttons = step.body.querySelectorAll('.row .ds-btn');
        if (buttons.length >= 3) {
          buttons[0].setAttribute('title', wanted);
          buttons[1].setAttribute('title', wanted);
        }
      }

      /* How many pictures are still free for the picks. The other views of
         the characters do not count: they fill the room that is left,
         they never take it away from a pick. */
      function roomLeft() {
        return Math.max(0, maxReferences() - baseReferencesFor().length);
      }

      /* The line that says how many pictures the selected characters leave
         room for. */
      function roomText() {
        const room = roomLeft();
        return 'These characters leave room for ' + room +
          (room === 1 ? ' more picture.' : ' more pictures.');
      }

      /* ---- the characters ---- */

      /* The character slots of the picture, in order. A slot may be open
         and empty while the operator chooses the next character. */
      function characterSlots() {
        return Array.isArray(model.selection.characters) ? model.selection.characters : [];
      }

      /* The characters that are picked, in the order they were picked.
         They are the first pictures of the request. */
      function pickedCharacters() {
        return characterSlots().filter((entry) => entry && entry.id);
      }

      /* Whether the picture carries more than one person. */
      function twoCharacters() {
        return pickedCharacters().length >= 2;
      }

      /* The id of the entry of the operator's own list an expression came
         from, when it is one of them. The words travel with the job; the
         id is the way back to the chip. */
      function expressionIdOf(phrase) {
        if (!phrase) return null;
        const entry = (model.expressions || []).filter((item) =>
          item.phrase === phrase)[0];
        return entry ? String(entry.id) : null;
      }

      /* Put the characters in their slots. A slot that has no picture in
         it stays: the operator asked for it and has not filled it yet. */
      function setCharacters(list) {
        model.selection.characters = list.map((entry) => ({
          id: entry && entry.id ? String(entry.id) : null,
          expression: entry && entry.expression ? String(entry.expression) : null
        }));
      }

      /* The character step grows one slot at a time. The slots are built
         again whenever the picks change. */
      function paintCharacterStep() {
        ui.clear(characterSlotsBox);
        const slots = characterSlots();
        const count = Math.max(1, slots.length);
        for (let index = 0; index < count; index += 1) {
          characterSlotsBox.appendChild(characterSlot(index, slots[index] || null));
        }
        /* Add one slot after every filled run while the engine's picture
           budget still has room. */
        const picked = pickedCharacters().length;
        kindSteps.character.summary.textContent = 'Characters (optional)' +
          (picked ? ' · ' + picked + (picked === 1 ? ' character' : ' characters') : '');
        const openSlot = slots.some((entry) => !entry || !entry.id);
        if (picked > 0 && !openSlot && roomLeft() > 0) {
          const add = ui.button('ds-btn ds-btn--ghost ds-btn--sm', '+ Add character',
            () => addCharacter());
          add.setAttribute('data-testid', 'create-character-add');
          characterSlotsBox.appendChild(add);
        }
        /* The quiet line about the engine and two faces. */
        const engine = currentEngine();
        const wanted = picked >= 2 && engine
          ? String(engine.multi_character_hint || '') : '';
        characterHint.textContent = wanted;
        characterHint.hidden = !wanted;
        characterHint.style.display = wanted ? '' : 'none';
      }

      /* One character slot: the picture of the person, the buttons that
         choose it, and the row of expressions under it. */
      function characterSlot(index, entry) {
        const block = ui.el('div', 'character-slot');
        const number = index + 1;
        block.setAttribute('data-testid', 'create-character-slot-' + number);
        if (index > 0) {
          block.appendChild(ui.el('div', 'field-label', 'Character ' + number));
        }
        const summary = ui.el('div', 'picker-summary');
        block.appendChild(summary);
        const picked = entry && entry.id ? entry.id : null;
        const descriptor = picked ? model.assets[picked] : null;
        if (descriptor) {
          /* A character may bring more than one picture: the front one
             and the other views of the same person. */
          const pictures = Array.isArray(descriptor.reference_images)
            ? descriptor.reference_images : [];
          const front = pictures[0] || null;
          const thumb = ui.el('img', 'chip-thumb');
          thumb.src = (front && front.thumbnail_url) ||
            ('/api/assets/' + encodeURIComponent(picked) + '/thumbnail');
          thumb.alt = '';
          thumb.loading = 'lazy';
          summary.appendChild(thumb);
          const label = descriptor.name || 'Character';
          summary.appendChild(ui.el('span', 'picker-item-label',
            pictures.length > 1
              ? label + ' · ' + pictures.length + ' pictures'
              : label));
        }
        const row = ui.el('div', 'row');
        const suffix = index > 0 ? '-' + number : '';
        const choose = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Choose',
          () => chooseCharacter(index), {testid: 'create-character' + suffix + '-choose', icon: 'references'});
        const upload = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Upload',
          () => uploadCharacter(index), {testid: 'create-character' + suffix + '-upload', icon: 'upload'});
        const remove = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove',
          () => removeCharacter(index), {testid: 'create-character' + suffix + '-remove', icon: 'close'});
        /* A character is a picture of the request: an empty slot may not
           be filled when the picture limit is full. */
        const full = !picked && roomLeft() <= 0;
        choose.disabled = full;
        upload.disabled = full;
        remove.disabled = !picked;
        if (full) {
          choose.setAttribute('title', referenceLimitText());
          upload.setAttribute('title', referenceLimitText());
        }
        row.appendChild(choose);
        row.appendChild(upload);
        row.appendChild(remove);
        block.appendChild(row);
        /* The expression row of this character: it is only there when the
           character is picked. */
        const row2 = expressionRowFor(index, picked);
        if (row2) block.appendChild(row2);
        return block;
      }

      /* The label of a picker, with the small switch at its right end
         that says whether the picker shows the words or the pictures.
         The switch is only there when the kind has a picture to show:
         without one there is nothing to switch to.

         The choice is one for the kind, so the two characters share it:
         their two switches always agree. */
      function pickerLabelLine(kind, label, withPicture, options) {
        const opts = options || {};
        const line = ui.el('div', 'picker-label-line');
        line.appendChild(ui.el('span', 'field-label', label));
        if (!withPicture) return line;
        const pictures = pickerView(kind) === PICKER_VIEWS.pictures;
        const toggle = ui.el('button', 'picker-view-toggle');
        toggle.type = 'button';
        toggle.setAttribute('role', 'switch');
        toggle.setAttribute('data-testid', opts.testid);
        toggle.setAttribute('aria-label', 'Pictures');
        toggle.setAttribute('aria-checked', pictures ? 'true' : 'false');
        toggle.setAttribute('title', pictures
          ? 'Show the words instead'
          : 'Show the pictures instead');
        if (pictures) toggle.classList.add('is-on');
        const track = ui.el('span', 'picker-view-switch');
        track.setAttribute('aria-hidden', 'true');
        toggle.appendChild(track);
        toggle.appendChild(ui.el('span', 'picker-view-toggle-label', 'Pictures'));
        toggle.addEventListener('click', () => {
          const next = pictures ? PICKER_VIEWS.words : PICKER_VIEWS.pictures;
          rememberPickerView(kind, next);
          /* The pick that is on stays on: only the way of looking at the
             list changes. */
          if (typeof opts.repaint === 'function') opts.repaint();
        });
        line.appendChild(toggle);
        return line;
      }

      /* The expression row of one character. The words of the operator's
         own list are shown first; when one of the expressions has a
         picture, the small switch at the end of the label shows the
         pictures in a grid instead. Each row reads and changes only its
         own character slot. */
      function expressionRowFor(index, picked) {
        const row = ui.el('div', 'expression-row');
        row.setAttribute('data-testid', index > 0 ? 'create-expression-' + (index + 1) : 'create-expression');
        if (!picked) {
          row.hidden = true;
          /* The row has its own display rule, so the hidden flag alone
             would not take it off the screen. */
          row.style.display = 'none';
          return row;
        }
        const entry = characterSlots()[index] || {id: picked, expression: null};
        const chosen = entry.expression || null;
        const links = model.expressionLinks || {};
        const withPicture = model.expressions.some((item) => links[item.id]);
        /* The expression is collapsed to one quiet line: with several
           characters the full lists would fill the screen. The line says
           the expression that is on; it opens where it was left. */
        const opened = model.expressionOpen || (model.expressionOpen = {});
        const fold = ui.el('details', 'step step--quiet');
        fold.open = !!opened[index];
        fold.addEventListener('toggle', () => { opened[index] = fold.open; });
        const shown = (model.expressions.filter((item) => item.phrase === chosen)[0] || {}).label || chosen;
        fold.appendChild(ui.el('summary', '', 'Expression · ' + (shown || 'None')));
        const inner = ui.el('div', 'step-body');
        fold.appendChild(inner);
        row.appendChild(fold);
        inner.appendChild(pickerLabelLine('expression', 'Expression', withPicture, {
          testid: 'picker-view-toggle-expression',
          repaint: paintCharacterStep
        }));
        const pictures = withPicture && pickerView('expression') === PICKER_VIEWS.pictures;
        inner.appendChild(pictures
          ? expressionGrid(index, chosen, links)
          : expressionChips(index, chosen));
        /* The operator's own list: the Libraries screen, on the
           Expressions tab. */
        const edit = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Edit list',
          () => openExpressionList());
        edit.setAttribute('data-testid', index > 0 ? 'create-expression-' + (index + 1) + '-edit' : 'create-expression-edit');
        inner.appendChild(edit);
        return row;
      }

      /* The expressions that have pictures, as pictures. Entries without
         one keep a plain labelled tile in the same grid. */
      function expressionGrid(index, chosen, links) {
        const list = ui.el('div', 'picker-list picker-list--grid');
        list.setAttribute('data-testid', index > 0 ? 'create-expression-' + (index + 1) + '-grid' : 'create-expression-grid');
        model.expressions.forEach((entry) => {
          const tile = ui.el('button', 'picker-item');
          tile.type = 'button';
          tile.setAttribute('data-testid', index > 0 ? 'create-expression-' + (index + 1) + '-tile' : 'create-expression-tile');
          tile.setAttribute('title', entry.phrase);
          const thumb = links[entry.id];
          if (thumb) {
            const image = ui.el('img');
            image.src = thumb;
            image.alt = '';
            image.loading = 'lazy';
            tile.appendChild(image);
          }
          tile.appendChild(ui.el('span', 'picker-item-label', entry.label));
          if (chosen === entry.phrase) tile.classList.add('is-on');
          tile.addEventListener('click', () => setExpression(index, entry.phrase));
          list.appendChild(tile);
        });
        return list;
      }

      /* The expressions as words, in a row of chips. */
      function expressionChips(index, chosen) {
        const chips = ui.el('div', 'chips');
        const none = ui.button('chip', 'None', () => setExpression(index, null));
        none.setAttribute('data-testid', index > 0 ? 'create-expression-' + (index + 1) + '-none' : 'create-expression-none');
        if (!chosen) none.classList.add('is-on');
        chips.appendChild(none);
        let known = false;
        model.expressions.forEach((item) => {
          const chip = ui.button('chip', item.label, () => setExpression(index, item.phrase));
          chip.setAttribute('data-testid', index > 0 ? 'create-expression-' + (index + 1) + '-chip' : 'create-expression-chip');
          chip.setAttribute('title', item.phrase);
          /* Two entries may share their words: only one chip is on. */
          if (!known && chosen === item.phrase) {
            chip.classList.add('is-on');
            known = true;
          }
          chips.appendChild(chip);
        });
        if (chosen && !known) {
          /* An expression that is not in the list any more: it is still
             the one that was chosen, so it keeps a chip of its own. */
          const phrase = chosen;
          const chip = ui.button('chip', phrase, () => setExpression(index, phrase));
          chip.setAttribute('data-testid', index > 0 ? 'create-expression-' + (index + 1) + '-chip' : 'create-expression-chip');
          chip.setAttribute('title', phrase);
          chip.classList.add('is-on');
          chips.appendChild(chip);
        }
        return chips;
      }

      /* The expression the operator chose for one character: the words of
         it. The prompt is composed again, the way a change of a pick
         composes it. */
      function setExpression(index, phrase) {
        const slots = characterSlots().slice();
        const entry = slots[index] || {id: null, expression: null};
        slots[index] = {id: entry.id, expression: phrase || null};
        setCharacters(slots);
        paintKindSummaries();
        compose();
        saveDraft();
      }

      /* The operator's own list of expressions. */
      function openExpressionList() {
        StudioMac.router.go('#libraries?tab=expression');
      }

      /* ---- the word poses ---- */

      /* The word poses under the Pose pick: a chip for "None" and one for
         every entry of the operator's own list. The chip shows the name;
         the phrase is what goes into the prompt, and what the chip
         carries in its title.

         When one of the poses has a picture, the small switch at the end
         of the label shows the pictures in a grid instead: a pose is a
         picture before it is a list of words. The words come first. */
      function paintWordPoseRow() {
        ui.clear(wordPoseRow);
        const links = model.wordPoseLinks || {};
        const withPicture = model.wordPoses.some((entry) => links[entry.id]);
        wordPoseRow.appendChild(pickerLabelLine('word_pose', 'Or describe it', withPicture, {
          testid: 'picker-view-toggle-word_pose',
          repaint: paintWordPoseRow
        }));
        const pictures = withPicture && pickerView('word_pose') === PICKER_VIEWS.pictures;
        wordPoseRow.appendChild(pictures
          ? wordPoseGrid(links)
          : wordPoseChips());
        /* The operator's own list: the Libraries screen, on the Pose tab
           and its Words view. */
        const edit = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Edit list',
          () => openWordPoseList());
        edit.setAttribute('data-testid', 'create-word-pose-edit');
        wordPoseRow.appendChild(edit);
      }

      /* The poses that have a picture, as pictures. */
      function wordPoseGrid(links) {
        const list = ui.el('div', 'picker-list picker-list--grid');
        list.setAttribute('data-testid', 'create-word-pose-grid');
        model.wordPoses.forEach((entry) => {
          const tile = ui.el('button', 'picker-item');
          tile.type = 'button';
          tile.setAttribute('data-testid', 'create-word-pose-tile');
          tile.setAttribute('title', entry.phrase);
          const thumb = links[entry.id];
          if (thumb) {
            const image = ui.el('img');
            image.src = thumb;
            image.alt = '';
            image.loading = 'lazy';
            tile.appendChild(image);
          }
          tile.appendChild(ui.el('span', 'picker-item-label', entry.label));
          if (model.selection.word_pose === entry.phrase) {
            tile.classList.add('is-on');
          }
          tile.addEventListener('click', () => setWordPose(entry.phrase));
          list.appendChild(tile);
        });
        return list;
      }

      /* The poses as words, in a row of chips. */
      function wordPoseChips() {
        const chips = ui.el('div', 'chips');
        const none = ui.button('chip', 'None', () => setWordPose(null));
        none.setAttribute('data-testid', 'create-word-pose-none');
        if (!model.selection.word_pose) none.classList.add('is-on');
        chips.appendChild(none);
        let known = false;
        model.wordPoses.forEach((entry) => {
          const chip = ui.button('chip', entry.label, () => setWordPose(entry.phrase));
          chip.setAttribute('data-testid', 'create-word-pose-chip');
          chip.setAttribute('title', entry.phrase);
          /* Two entries may share their words: only one chip is on. */
          if (!known && model.selection.word_pose === entry.phrase) {
            chip.classList.add('is-on');
            known = true;
          }
          chips.appendChild(chip);
        });
        if (model.selection.word_pose && !known) {
          /* A word pose that is not in the list any more: it is still the
             one that was chosen, so it keeps a chip of its own. */
          const phrase = model.selection.word_pose;
          const chip = ui.button('chip', phrase, () => setWordPose(phrase));
          chip.setAttribute('data-testid', 'create-word-pose-chip');
          chip.setAttribute('title', phrase);
          chip.classList.add('is-on');
          chips.appendChild(chip);
        }
        return chips;
      }

      /* The pose the operator described in words. A word pose and a pose
         picture are two poses: the picture is put away when the words are
         chosen, and the line under the row says so. */
      function setWordPose(phrase) {
        const previous = model.selection.word_pose;
        model.selection.word_pose = phrase || null;
        if (model.selection.word_pose) {
          excludePosePicture();
        } else {
          /* The words are put away: the sentence they earned goes out of
             the prompt with them. */
          if (previous) takeWordPoseOutOfPrompt(previous);
          /* Nothing is put away any more: the line goes away with it. */
          sayPoseNotice('');
        }
        paintKindSummaries();
        compose();
        saveDraft();
      }

      /* A pose picture and a pose in words are two poses: the studio keeps
         one of them at a time. These two put the other one away, and the
         line under the row says which one went. Every path that brings
         a pose in - a fresh pick, an upload, a draft, a recipe - comes
         through here, so that the two are never both there. */
      function excludeWordPose() {
        const phrase = model.selection.word_pose;
        if (!phrase) return;
        model.selection.word_pose = null;
        /* The sentence the words earned goes out of the prompt with them:
           the pose picture that takes their place is then the only pose
           in the picture. */
        takeWordPoseOutOfPrompt(phrase);
        sayPoseNotice(
          'The words of the pose were put away: a pose picture was chosen.');
      }

      function excludePosePicture() {
        const id = model.selection.pose;
        if (!id) return;
        model.selection.pose = null;
        forgetAsset(id);
        model.trimmed = 0;
        sayPoseNotice(
          'The pose picture was put away: the words of the pose were chosen.');
      }

      /* The sentence the studio writes for the words of a pose. The
         composer writes it (studio_mac/compose.py, word_pose_sentence);
         both of its forms are tried here, so that the sentence comes out
         of the prompt whichever one it was written with. */
      function wordPoseSentences(phrase) {
        const words = String(phrase || '').trim().replace(/\.\s*$/, '').trim();
        if (!words) return [];
        return ['The first subject is ' + words + '.', 'They are ' + words + '.',
          'A person ' + words + '.'];
      }

      /* The words of the pose are put away, and the sentence they earned
         goes out of the prompt with them. A prompt the studio wrote is
         written again by the composition, but a prompt the operator owns
         - the one a recipe brings back - is not: the sentence has to
         come out by hand, or the picture would carry two poses. The words
         of the operator are never touched: only a sentence the studio
         wrote comes out. */
      function takeWordPoseOutOfPrompt(phrase) {
        if (!model.studioPrompt) return;
        const sentences = wordPoseSentences(phrase);
        if (!sentences.length) return;
        let text = String(model.prompt || '');
        sentences.forEach((sentence) => {
          if (text.indexOf(sentence) < 0) return;
          text = text.split(sentence).join(' ').replace(/\s{2,}/g, ' ').trim();
        });
        if (text === model.prompt) return;
        model.prompt = text;
        textarea.value = text;
      }

      /* The line under the Pose pick that says what was put away. */
      function sayPoseNotice(text) {
        poseNotice.textContent = text || '';
        poseNotice.hidden = !text;
        poseNotice.style.display = text ? '' : 'none';
      }

      /* The operator's own list of word poses. */
      function openWordPoseList() {
        StudioMac.router.go('#libraries?tab=pose&view=words');
      }

      /* ---- the pictures to edit ---- */

      /* What the request will carry: the source picture first, then the
         characters, then the other library pictures, then the extra
         pictures. The characters come first: the first character is
         image 1 and the second one is image 2.

         A picture that fills two slots is two pictures of the request:
         the character and the outfit of one and the same picture are
         two inputs, and the prompt names them as two.

         These are the pictures the operator picked. The other views of
         the characters are added by the request itself: they belong to
         the character, and they never take the room of a pick. */
      function baseReferencesFor() {
        if (model.capability !== 'edit') return [];
        const refs = [];
        if (model.source && model.source.jobId) {
          refs.push({job_id: model.source.jobId, artifact_id: model.source.artifactId || null});
        }
        pickedCharacters().forEach((entry) => {
          if (refs.length >= maxReferences()) return;
          refs.push({asset_id: entry.id});
        });
        ['pose', 'outfit', 'location'].forEach((kind) => {
          if (refs.length >= maxReferences()) return;
          const id = model.selection[kind];
          if (id) refs.push({asset_id: id});
        });
        model.extras.forEach((extra) => {
          if (refs.length >= maxReferences()) return;
          refs.push(extra.from === 'gallery'
            ? {job_id: extra.id, artifact_id: extra.artifactId || null}
            : {asset_id: extra.id});
        });
        return refs;
      }

      /* The other views of the picked characters, in the order the
         characters were picked. They are pictures of the same people,
         never people of their own. */
      function characterViews() {
        const views = [];
        pickedCharacters().forEach((entry) => {
          const descriptor = model.assets[entry.id] || {};
          const pictures = Array.isArray(descriptor.reference_images)
            ? descriptor.reference_images : [];
          for (let index = 1; index < pictures.length; index += 1) {
            views.push(pictures[index]);
          }
        });
        return views;
      }

      /* The other views of the characters that the request does not carry
         yet.

         A view that is already in the request is not taken again: a
         recipe that was made with a picture of a character may carry it
         as a picture of its own. The room that is left is what the
         engine takes, less the place of the recipe inputs that are
         still to be filled. */
      function extraCharacterViews(refs) {
        if (model.capability !== 'edit') return [];
        const taken = [];
        (refs || []).forEach((ref) => {
          if (ref && ref.asset_id) taken.push(String(ref.asset_id));
        });
        const room = Math.max(0, maxReferences() - (refs || []).length -
          model.recipePlaceholders.length);
        const views = [];
        characterViews().forEach((view) => {
          if (views.length >= room) return;
          if (!view || !view.asset_id) return;
          const id = String(view.asset_id);
          if (taken.indexOf(id) >= 0) return;
          taken.push(id);
          views.push(view);
        });
        return views;
      }

      /* What the request will carry: the picks of the operator first,
         then the other views of the characters. The views come last, so
         the numbers of the picks stay the numbers the prompt names. */
      function referencesFor() {
        const refs = baseReferencesFor();
        extraCharacterViews(refs).forEach((view) => {
          refs.push({asset_id: view.asset_id});
        });
        return refs;
      }

      function inputsFor() {
        return referencesFor().map((reference) => {
          if (reference.job_id) {
            const input = {role: 'reference_image', source: 'job_artifact',
              id: reference.job_id};
            if (reference.artifact_id) input.artifact_id = reference.artifact_id;
            else input.ordinal = 0;
            return input;
          }
          return {role: 'reference_image', source: 'library_asset', id: reference.asset_id};
        });
      }

      function recipeReferencesFor() {
        /* The card keeps the other views of the characters: they are
           pictures of the same people, and they belong to the card as
           much as the picks do. */
        const refs = referencesFor();
        const slots = [];
        if (model.source && model.source.jobId) slots.push('source');
        pickedCharacters().forEach(() => slots.push('character'));
        ['pose', 'outfit', 'location'].forEach((kind) => {
          if (model.selection[kind]) slots.push(kind);
        });
        model.extras.forEach(() => slots.push('extra'));
        return refs.map((ref, index) => {
          const slot = slots[index] || 'extra';
          const id = ref.job_id || ref.asset_id;
          const asset = ref.asset_id ? model.assets[id] : null;
          return Object.assign({}, ref, {slot: slot,
            label: ref.job_id ? 'Picture' : ((asset && asset.name) || 'Picture')});
        });
      }

      function loadCard(card) {
        const request = (card && card.request) || {};
        model.toolId = request.tool_id || model.toolId;
        model.capability = request.capability || model.capability;
        model.prompt = String(request.prompt || '');
        model.manual = true;
        model.studioPrompt = true;
        model.options.connectorId = request.connector_id || model.options.connectorId;
        model.options.engineId = request.engine_id || model.options.engineId;
        if (request.width) model.options.width = request.width;
        if (request.height) model.options.height = request.height;
        model.options.editSize = request.edit_size || model.options.editSize;
        model.options.seed = request.seed === null || request.seed === undefined ? '' : request.seed;
        model.options.speedLora = request.speed_lora;
        model.options.loras = (request.loras || []).map((item) => ({
          loraId: item.lora_id, strength: item.strength
        }));
        model.selection.word_pose = request.word_pose || null;
        const characters = (request.characters || []).map((item) => ({
          id: String(item.asset_id || ''), expression: item.expression || null
        })).filter((item) => item.id);
        setCharacters(characters);
        (card.inputs || []).forEach((input, index) => {
          if (!input || input.role !== 'reference_image') return;
          const slot = input.slot || 'extra';
          if (input.from_card) {
            model.recipePlaceholders.push({index: index, source: 'recipe_card',
              from_card: input.from_card, label: input.label || '', slot: slot});
            return;
          }
          if (input.source === 'library_asset' &&
              ['character', 'pose', 'outfit', 'location'].indexOf(slot) >= 0) {
            const id = String(input.id || '');
            if (!id) return;
            if (slot === 'character') {
              const listed = characterSlots().slice();
              if (!listed.some((entry) => entry && entry.id === id)) {
                listed.push({id: id, expression: null});
                setCharacters(listed);
              }
            } else {
              model.selection[slot] = id;
            }
            model.assets[id] = {id: id, kind: slot, name: input.label || slot};
            return;
          }
          if (slot === 'source' && input.source === 'job_artifact') {
            model.source = {jobId: String(input.id), artifactId: input.artifact_id || null};
            model.capability = 'edit';
            return;
          }
          model.extras.push({from: input.source === 'job_artifact' ? 'gallery' : 'library',
            id: String(input.id), artifactId: input.artifact_id || null,
            name: input.label || 'Picture', thumb: ''});
          model.capability = 'edit';
        });
      }

      function exportCard() {
        const request = buildPictureRequest(false);
        delete request.references;
        delete request.offbox_consent;
        return {request: request,
          inputs: StudioMac.recipeCard.typedReferences(recipeReferencesFor(),
            model.recipePlaceholders)};
      }

      function saveRecipeCard() {
        const card = exportCard();
        state.setHandoff({intent: 'recipe-card-saved', recipeId: model.recipeEdit.recipeId,
          cardId: model.recipeEdit.cardId, card: card});
        StudioMac.router.go('#recipe');
      }

      function cancelRecipeCard() {
        state.setHandoff({intent: 'recipe-open', recipeId: model.recipeEdit.recipeId});
        StudioMac.router.go('#recipe');
      }

      /* What the Advisor may be told about this request: the shape, the
         engine, and the pictures in the order they will be sent. The
         server takes away whatever the level does not allow. */
      function advisorDetails() {
        const details = {
          capability: model.capability === 'edit' ? 'edit' : 't2i',
          references: []
        };
        if (model.options.width && model.options.height) {
          details.shape = {
            width: model.options.width,
            height: model.options.height
          };
        }
        if (model.options.engineId) details.engine_id = model.options.engineId;
        let number = 0;
        /* The source picture comes first, then the library picks: the
           order referencesFor() sends them in. */
        if (model.capability === 'edit' && model.source && model.source.jobId) {
          number += 1;
          details.references.push({
            n: number,
            role: 'source',
            job_id: model.source.jobId,
            artifact_id: model.source.artifactId || null
          });
        }
        /* The characters come first: the first character is image 1 and
           the second one is image 2, and the Mac holds the name of each
           of them. */
        pickedCharacters().forEach((entry) => {
          if (number >= maxReferences()) return;
          number += 1;
          const descriptor = model.assets[entry.id] || {};
          details.references.push({
            n: number,
            role: 'character',
            asset_id: entry.id,
            name: descriptor.name || ''
          });
        });
        ['pose', 'outfit', 'location'].forEach((kind) => {
          const id = model.selection[kind];
          if (!id) return;
          if (number >= maxReferences()) return;
          number += 1;
          const descriptor = model.assets[id] || {};
          details.references.push({
            n: number,
            role: kind,
            asset_id: id,
            name: descriptor.name || ''
          });
        });
        /* The extra pictures come after the picks: they have no role of
           their own, and the Mac looks their names up itself. */
        model.extras.forEach((extra) => {
          if (number >= maxReferences()) return;
          number += 1;
          details.references.push({
            n: number,
            role: 'reference',
            asset_id: extra.from === 'gallery' ? null : extra.id,
            job_id: extra.from === 'gallery' ? extra.id : null,
            artifact_id: extra.from === 'gallery' ? (extra.artifactId || null) : null
          });
        });
        /* The other views of the characters come last: they are pictures
           of the same people, so they are references and never people.
           They are the very ones the request carries: the Advisor and
           the request must agree. */
        extraCharacterViews(details.references).forEach((view) => {
          number += 1;
          details.references.push({
            n: number,
            role: 'reference',
            asset_id: view.asset_id,
            job_id: null
          });
        });
        const starterId = model.selection.starter;
        if (starterId) {
          const descriptor = model.assets[starterId] || {};
          if (descriptor.name) {
            details.starter = String(descriptor.name).slice(0, 60);
          }
        }
        /* The words of a pose are not a picture: they go to the Advisor
           as text, so that it knows the pose without a picture of it.
           They are a pose of their own, so they go at every level: the
           structure level takes away the names and the extra words, never
           the pose. */
        const wordPose = model.selection.word_pose;
        if (wordPose) {
          details.pose_words = String(wordPose).slice(0, 200);
        }
        return details;
      }

      /* How many pictures the request carries: the Advisor says so in the
         question it asks. */
      function advisorPictureCount() {
        return advisorDetails().references.length;
      }

      /* The visible summary says the same as the picks of the operator.
         The other views of the characters are the business of the
         characters: they come after the picks and they are not a pick
         the operator may take away here. */
      function referenceSummary() {
        const rows = [];
        if (model.source && model.source.jobId) {
          rows.push({kind: 'source', label: 'Starting from this picture'});
        }
        pickedCharacters().forEach((entry, index) => {
          const descriptor = model.assets[entry.id];
          /* The small copy of a character is the front of it, and the
             mark of the picture is in the address: a character whose
             pictures moved does not show the small copy of the picture
             that was there before. */
          const pictures = (descriptor && Array.isArray(descriptor.reference_images))
            ? descriptor.reference_images : [];
          const front = pictures[0] || null;
          rows.push({kind: 'character', kindLabel: 'Character ' + (index + 1),
            label: (descriptor && descriptor.name) || 'Character',
            thumb: (front && front.thumbnail_url) ||
              ('/api/assets/' + encodeURIComponent(entry.id) + '/thumbnail'),
            remove: () => removeCharacter(index)});
        });
        ['pose', 'outfit', 'location'].forEach((kind) => {
          const id = model.selection[kind];
          if (!id) return;
          const descriptor = model.assets[id];
          const label = (KINDS.filter((entry) => entry.kind === kind)[0] || {}).label || kind;
          rows.push({kind: kind, kindLabel: label,
            label: (descriptor && descriptor.name) || label,
            thumb: '/api/assets/' + encodeURIComponent(id) + '/thumbnail',
            remove: () => removeKind(kind)});
        });
        model.extras.forEach((extra, index) => {
          rows.push({kind: 'reference', label: extra.name || 'Picture',
            thumb: extra.thumb, remove: () => removeExtra(index)});
        });
        return rows.slice(0, maxReferences());
      }

      /* Keep the picks inside the limit: the source picture counts as one
         of them. What does not fit is put back, so that the summary and
         the request always agree. */
      /* A picked picture or a source picture makes this an edit; with none
         left it is a picture from words again. Every pick goes through here,
         so the request always carries the pictures the screen shows. */
      function syncCapability() {
        const picked = pickedCharacters().length > 0 ||
          ['pose', 'outfit', 'location'].some((kind) => model.selection[kind]);
        const sourced = !!(model.source && model.source.jobId);
        const extras = model.extras.length > 0;
        model.capability = (picked || sourced || extras || model.recipePlaceholders.length)
          ? 'edit' : 't2i';
      }

      /* A picture can fill several slots. Release its descriptor only
         after the last slot or extra has let it go. */
      function forgetAsset(id) {
        if (!id) return;
        const stillUsed = characterSlots().some((entry) => entry && entry.id === id) ||
          ['pose', 'outfit', 'location'].some((kind) => model.selection[kind] === id) ||
          model.selection.starter === id ||
          model.extras.some((entry) => entry && entry.id === id);
        if (!stillUsed) delete model.assets[id];
      }

      function trimReferences() {
        syncCapability();
        let putBack = 0;
        const removedAssets = [];
        if (model.capability === 'edit') {
          let used = model.source && model.source.jobId ? 1 : 0;
          /* The characters come first: the first character keeps its
             number, and the second one is put back before the pose. */
          const slots = characterSlots().slice();
          for (let index = 0; index < slots.length; index += 1) {
            const entry = slots[index];
            if (!entry || !entry.id) continue;
            if (used >= maxReferences()) {
              slots[index] = {id: null, expression: null};
              removedAssets.push(entry.id);
              putBack += 1;
              continue;
            }
            used += 1;
          }
          setCharacters(slots);
          ['pose', 'outfit', 'location'].forEach((kind) => {
            const id = model.selection[kind];
            if (!id) return;
            if (used >= maxReferences()) {
              model.selection[kind] = null;
              forgetAsset(id);
              putBack += 1;
              return;
            }
            used += 1;
          });
          removedAssets.forEach(forgetAsset);
          /* The extra pictures come after the picks, so the last one is
             the first to be put back. */
          const removedExtras = model.extras.splice(Math.max(0, maxReferences() - used));
          putBack += removedExtras.length;
          removedExtras.forEach((extra) => forgetAsset(extra.id));
        }
        /* The picks that did not fit are said out loud, not dropped
           quietly. */
        model.trimmed = putBack;
        return putBack;
      }

      function paintEditSection() {
        ui.clear(editSection);
        if (model.capability !== 'edit') {
          editSection.hidden = true;
          /* The card has its own display rule, so the hidden flag alone
             would not take it off the screen. */
          editSection.style.display = 'none';
          return;
        }
        editSection.hidden = false;
        editSection.style.display = '';
        editSection.appendChild(ui.el('div', 'field-label', 'Pictures to edit'));
        const summary = referenceSummary();
        summary.forEach((reference, index) => {
          if (reference.kind === 'source') {
            editSection.appendChild(sourceRow());
            return;
          }
          /* A pick that can be taken away again, the same way the tray
             of Libraries does it. */
          const kindLabel = reference.kindLabel ||
            (KINDS.filter((entry) => entry.kind === reference.kind)[0] || {}).label ||
            (reference.kind === 'reference' ? 'Extra picture' : reference.kind);
          const row = ui.el('div', 'row');
          /* The number is the one the prompt uses: "the person in image 2". */
          row.appendChild(ui.removableChip(kindLabel + ': ' + reference.label, reference.remove, {
            ariaLabel: 'Remove ' + kindLabel + ' pick',
            thumb: reference.thumb,
            number: 'picture ' + (index + 1)
          }));
          editSection.appendChild(row);
        });
        model.recipePlaceholders.forEach((item, index) => {
          const number = String(item.from_card || '').replace(/^card-/, '');
          const row = ui.el('div', 'row');
          row.appendChild(ui.removableChip('From card ' + number + ' · ' +
            (item.label || 'Card ' + number), () => {
              model.recipePlaceholders.splice(index, 1);
              paintKindSummaries();
            }, {ariaLabel: 'Remove recipe card input'}));
          editSection.appendChild(row);
        });
        if (baseReferencesFor().length >= maxReferences()) {
          const note = ui.el('div', 'status status--warn', referenceLimitText());
          note.setAttribute('data-testid', 'create-reference-limit');
          editSection.appendChild(note);
        }
        /* What the last change put back: the screen says how many, so
           that no pick is lost quietly. */
        if (model.trimmed) {
          const putBack = ui.el('div', 'status status--warn',
            (model.trimmed === 1 ? 'One picture was' : model.trimmed + ' pictures were') +
            ' put back: ' + chosenEngineName() + ' takes ' +
            maxReferences() + '.');
          putBack.setAttribute('data-testid', 'create-reference-trimmed');
          editSection.appendChild(putBack);
        }
      }

      /* The picture the edit starts from: a small copy of it, what it is,
         and a way to take it away again. */
      function sourceRow() {
        const row = ui.el('div', 'row');
        row.setAttribute('data-testid', 'create-source');
        if (model.sourceUrl) {
          const thumb = ui.el('img');
          thumb.src = model.sourceUrl;
          thumb.alt = 'The picture to edit';
          thumb.style.width = '48px';
          thumb.style.height = '48px';
          thumb.style.objectFit = 'cover';
          row.appendChild(thumb);
        }
        row.appendChild(ui.el('span', 'picker-item-label', 'Starting from this picture'));
        const remove = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove', () => removeSource(), {icon: 'close'});
        remove.setAttribute('data-testid', 'create-source-remove');
        row.appendChild(remove);
        return row;
      }

      function removeSource() {
        model.source = null;
        model.sourceUrl = '';
        model.trimmed = 0;
        if (!pickedCharacters().length &&
            !['pose', 'outfit', 'location'].some((kind) => model.selection[kind]) &&
            !model.extras.length) {
          model.capability = 't2i';
        }
        paintKindSummaries();
        compose();
        saveDraft();
      }

      /* The small copy of the source picture, so the operator sees what
         they started from. */
      function loadSourceThumbnail() {
        const jobId = model.source && model.source.jobId;
        if (!jobId) return;
        StudioMac.api.get('/api/jobs/' + encodeURIComponent(jobId)).then((job) => {
          if (model.stopped) return;
          const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
          const artifact = artifacts.filter((item) => item &&
            item.artifact_id === model.source.artifactId)[0] || artifacts[0] || null;
          if (!artifact) return;
          model.sourceUrl = artifact.thumbnail_url || artifact.url ||
            StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, true);
          paintEditSection();
        }, () => { /* the picture is gone; the row stays without a copy */ });
      }

      /* The kind of a starter is carried by the saved prompt itself. */
      function starterKind(preset) {
        return String((preset && preset.kind) || 'picture');
      }

      /* Whether a prompt is one of the pictures of the old studio. */
      function isOldStudioPicture(preset) {
        const name = String((preset && preset.name) || '').trim().toLowerCase();
        return model.starters.some((item) =>
          String((item && item.kind) || '') === 'picture' &&
          String((item && item.name) || '').trim().toLowerCase() === name
        );
      }

      function paintStarters() {
        ui.clear(starterChips);
        /* The prompts of the library come first, and the clips of the old
           studio are not among them: a clip is not a picture. The
           pictures of the old studio follow, so that they are starters
           here as well. */
        /* A prompt the operator turned off in Libraries stays out of the
           chips: it is still in the library and in Browse prompts. */
        const shown = model.presets.filter((preset) => preset && preset.show_chip !== false);
        const ordinary = shown.filter(
          (preset) => starterKind(preset) !== 'video' && !isOldStudioPicture(preset)
        );
        const oldStudio = shown.filter((preset) => isOldStudioPicture(preset));
        ordinary.slice(0, 6).concat(oldStudio).forEach((preset) => {
          const chip = ui.button('chip', starterName(preset) || 'Prompt', () => useStarter(preset));
          chip.setAttribute('data-testid', 'create-starter');
          if (model.selection.starter === presetIdOf(preset)) chip.classList.add('is-on');
          starterChips.appendChild(chip);
        });
        if (!model.presets.length) {
          starterChips.appendChild(ui.el('span', 'field-hint', 'No saved prompts yet. Write your own below.'));
        }
      }

      function paintResults() {
        ui.clear(results);
        if (!state.data.results.length) return;
        results.appendChild(ui.el('h2', 'section-title', 'Results this session'));
        state.data.results.forEach((item) => {
          const card = ui.el('div', 'card result-card');
          const image = ui.el('img');
          image.src = item.url;
          image.alt = 'Picture made this session';
          card.appendChild(image);
          card.appendChild(ui.el('div', 'field-hint', item.when || ''));
          /* Fix a spot: the picture of this session may be fixed, and
             the fix knows which picture it is. */
          if (item.jobId && item.artifactId) {
            const fix = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
              'Fix a spot', () => {
                state.setHandoff({
                  intent: 'fix-spot',
                  jobId: item.jobId,
                  artifactId: item.artifactId
                });
                StudioMac.router.go('#photo-edits');
              }, {icon: 'edit', testid: 'create-fix-spot'});
            card.appendChild(fix);
          }
          results.appendChild(card);
        });
      }

      /* ---- the draft ---- */

      /* What this screen would look like if it were opened again. */
      function draftNow() {
        const names = {};
        const kinds = {};
        Object.keys(model.assets).forEach((id) => {
          const descriptor = model.assets[id];
          names[id] = descriptor.name || '';
          kinds[id] = descriptor.kind || '';
        });
        return {
          prompt: model.prompt,
          manual: model.manual,
          capability: model.capability,
          selection: {
            mode: model.selection.mode,
            starter: model.selection.starter,
            /* The characters travel with the draft: they are picks like
               any other, and each one keeps the expression it wears. */
            characters: pickedCharacters().map((entry) => ({
              id: entry.id,
              expression: entry.expression || null
            })),
            pose: model.selection.pose,
            outfit: model.selection.outfit,
            location: model.selection.location,
            /* The words of the pose travel with the draft too. */
            word_pose: model.selection.word_pose
          },
          source: model.source ? {jobId: model.source.jobId,
            artifactId: model.source.artifactId || null} : null,
          sourceUrl: model.sourceUrl,
          /* The extra pictures travel with the draft: they are picks
             like any other. */
          extras: model.extras.map((extra) => ({
            from: extra.from,
            id: extra.id,
            name: extra.name,
            thumb: extra.thumb
          })),
          names: names,
          kinds: kinds,
          options: {
            connectorId: model.options.connectorId,
            engineId: model.options.engineId,
            width: model.options.width,
            height: model.options.height,
            shape: model.options.shape,
            tier: model.options.tier,
            custom: model.options.custom,
            editSize: model.options.editSize,
            speedLora: model.options.speedLora,
            /* The LoRAs travel with the draft: they are still the ones
               that were chosen after a reload. */
            loras: chosenLoras().map((item) => ({
              loraId: item.loraId,
              strength: item.strength
            })),
            seed: model.options.seed,
            /* The number of pictures travels with the draft. */
            variations: model.options.variations
          }
        };
      }

      function saveDraft() {
        if (model.recipeEdit) return;
        writeDraft(draftNow());
      }

      function restoreDraft(saved) {
        if (!saved) return;
        if (typeof saved.prompt === 'string') {
          model.prompt = saved.prompt;
          textarea.value = saved.prompt;
        }
        model.manual = saved.manual === true;
        /* A draft that holds a prompt the studio wrote holds a sentence
           of the studio: it may be taken out of it later. */
        model.studioPrompt = !model.manual;
        if (saved.capability === 'edit' || saved.capability === 't2i') {
          model.capability = saved.capability;
        }
        const selection = saved.selection || {};
        ['starter', 'pose', 'outfit', 'location'].forEach((key) => {
          if (selection[key]) model.selection[key] = selection[key];
        });
        /* The characters of the draft: the list, or - for a draft that was
           written before the list came - the one character of before. */
        const listed = Array.isArray(selection.characters) ? selection.characters : [];
        const characters = listed.filter((entry) => entry && entry.id).map((entry) => ({
          id: String(entry.id),
          expression: entry.expression ? String(entry.expression) : null
        }));
        if (characters.length) {
          setCharacters(characters);
        } else if (selection.character) {
          setCharacters([{
            id: String(selection.character),
            expression: typeof selection.expression === 'string' && selection.expression
              ? selection.expression : null
          }]);
        }
        if (typeof selection.word_pose === 'string' && selection.word_pose) {
          model.selection.word_pose = selection.word_pose;
        }
        const names = saved.names || {};
        const kinds = saved.kinds || {};
        Object.keys(names).forEach((id) => {
          const kind = kinds[id] || '';
          model.assets[id] = {
            id: id,
            source_id: kind === 'starter' ? 'presets' : 'library',
            kind: kind,
            name: names[id] || '',
            origin: (kind === 'starter' ? 'preset:' : 'asset:') + id,
            materialization: kind === 'starter' ? 'none' : 'image',
            modes: ['picture'],
            prompt_fragment: ''
          };
        });
        /* A pose picture and a pose in words are two poses. A draft that
           carries both - one that was written before the studio kept one
           pose at a time - is normalized here: the words win, and the
           picture goes back to the library. */
        if (model.selection.word_pose) {
          excludePosePicture();
        }
        if (saved.source && saved.source.jobId) {
          model.source = {jobId: String(saved.source.jobId),
            artifactId: saved.source.artifactId || null};
          model.sourceUrl = saved.sourceUrl || '';
          /* A picture to edit means an edit. */
          model.capability = 'edit';
        }
        const extras = Array.isArray(saved.extras) ? saved.extras : [];
        extras.forEach((extra) => {
          if (!extra || !extra.id) return;
          model.extras.push({
            from: extra.from === 'gallery' ? 'gallery' : 'library',
            id: String(extra.id),
            name: extra.name || 'Picture',
            thumb: extra.thumb || ''
          });
        });
        const options = saved.options || {};
        if (options.connectorId) model.options.connectorId = options.connectorId;
        if (options.engineId) model.options.engineId = options.engineId;
        if (typeof options.width === 'number') model.options.width = options.width;
        if (typeof options.height === 'number') model.options.height = options.height;
        if (options.shape) model.options.shape = options.shape;
        if (options.tier) model.options.tier = options.tier;
        if (options.custom === true) model.options.custom = true;
        if (options.custom === false) model.options.custom = false;
        if (options.editSize === 'match' || options.editSize === 'set') {
          model.options.editSize = options.editSize;
        }
        if (options.speedLora !== undefined && options.speedLora !== null) {
          model.options.speedLora = options.speedLora;
        }
        /* The LoRAs of the draft. A draft that was written before the
           list came holds one LoRA in the old pair of fields. */
        const loras = Array.isArray(options.loras) ? options.loras : [];
        if (loras.length) {
          model.options.loras = loras.filter((item) => item && item.loraId)
            .slice(0, MAX_LORAS)
            .map((item) => ({
              loraId: String(item.loraId),
              strength: typeof item.strength === 'number' ? item.strength : null
            }));
        } else if (options.loraId) {
          model.options.loras = [{
            loraId: String(options.loraId),
            strength: typeof options.loraStrength === 'number'
              ? options.loraStrength : null
          }];
        }
        if (options.seed !== undefined && options.seed !== null) {
          model.options.seed = options.seed;
        }
        /* The number of pictures of the draft: only the three on offer. */
        if ([1, 2, 4].indexOf(Number(options.variations)) >= 0) {
          model.options.variations = Number(options.variations);
        }
      }

      /* The picks that came back with the draft get their pictures from the
         libraries again, so the summaries and the prompt are right. */
      function restoreAssetDescriptors() {
        pickedCharacters().forEach((entry) => {
          const asset = (model.libraries.character || []).filter((item) =>
            assetIdOf(item) === String(entry.id))[0];
          if (asset) model.assets[entry.id] = descriptorForAsset(asset, 'character');
        });
        ['pose', 'outfit', 'location'].forEach((kind) => {
          const id = model.selection[kind];
          if (!id) return;
          const asset = (model.libraries[kind] || []).filter((item) =>
            assetIdOf(item) === String(id))[0];
          if (asset) model.assets[id] = descriptorForAsset(asset, kind);
        });
        const starterId = model.selection.starter;
        if (starterId) {
          const preset = model.presets.filter((item) => presetIdOf(item) === String(starterId))[0];
          if (preset) model.assets[starterId] = descriptorForPreset(preset);
        }
      }

      /* ---- the picks ---- */

      function useStarter(preset) {
        const id = presetIdOf(preset);
        model.selection.starter = id;
        model.assets[id] = descriptorForPreset(preset);
        paintStarters();
        compose();
        saveDraft();
      }

      /* The whole shelf, as the grid of tiles the Prompts screen shows:
         by the name of a prompt, or by the picture that stands for it. */
      function browseStarters() {
        if (!model.presets.length) {
          ui.toast('There are no saved prompts yet.');
          return;
        }
        const view = starterView();
        ui.openPicker({
          title: 'Starters',
          items: model.presets,
          grid: true,
          bodyClass: 'prompt-grid prompt-grid--' + view,
          tileClass: 'prompt-tile prompt-tile--' + view,
          labelOf: (preset) => starterName(preset),
          render: (preset) => starterPicture(preset),
          onPick: (preset) => useStarter(preset)
        });
      }

      async function chooseKind(kind) {
        let asset = null;
        try {
          asset = await ui.pickAsset(kind, {title: 'Choose a ' + kind});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!asset) return;
        const id = assetIdOf(asset);
        model.selection[kind] = id;
        model.assets[id] = descriptorForAsset(asset, kind);
        /* A pose picture and a pose in words are two poses: the words are
           put away, and the line says so. */
        if (kind === 'pose') excludeWordPose();
        trimReferences();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      /* ---- the characters ---- */

      /* Open the next character slot while the engine's picture budget has
         room for it. */
      function addCharacter() {
        const slots = characterSlots().slice();
        if (roomLeft() <= 0) return;
        slots.push({id: null, expression: null});
        setCharacters(slots);
        paintKindSummaries();
        saveDraft();
      }

      /* The picture of one character: the library of the operator. */
      async function chooseCharacter(index) {
        let asset = null;
        try {
          asset = await ui.pickAsset('character', {
            title: index > 0 ? 'Choose character ' + (index + 1) : 'Choose a character'
          });
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!asset) return;
        const id = assetIdOf(asset);
        const slots = characterSlots().slice();
        const current = slots[index] || {id: null, expression: null};
        slots[index] = {id: id, expression: current.expression || null};
        setCharacters(slots);
        model.assets[id] = descriptorForAsset(asset, 'character');
        trimReferences();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      /* A picture of a character of the operator's own: it goes into the
         library first, and into the slot after that. */
      async function uploadCharacter(index) {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        const name = file.name ? file.name.replace(/\.[^.]+$/, '') : 'character';
        try {
          const png = await ui.toPng(file, 1600);
          const created = await StudioMac.api.upload(
            '/api/assets?kind=character&name=' + encodeURIComponent(name),
            png,
            {'Content-Type': 'image/png'}
          );
          const id = assetIdOf(created);
          const slots = characterSlots().slice();
          const current = slots[index] || {id: null, expression: null};
          slots[index] = {id: id, expression: current.expression || null};
          setCharacters(slots);
          model.assets[id] = descriptorForAsset(created || {asset_id: id, display_name: name}, 'character');
          trimReferences();
          paintKindSummaries();
          scheduleEstimate();
          compose();
          saveDraft();
        } catch (err) {
          StudioMac.router.reportError(err);
          ui.toast(StudioMac.api.messageOf(err));
        }
      }

      /* Take a character away. The one behind it takes its place: the
         first character gone leaves the second one in the first slot. */
      function removeCharacter(index) {
        const slots = characterSlots().slice();
        if (index < 0 || index >= slots.length) return;
        const gone = slots[index];
        slots.splice(index, 1);
        /* An empty slot that was opened and never filled goes away too. */
        while (slots.length && !slots[slots.length - 1].id) {
          slots.pop();
        }
        setCharacters(slots);
        if (gone && gone.id) forgetAsset(gone.id);
        model.trimmed = 0;
        syncCapability();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      async function uploadKind(kind) {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        const name = file.name ? file.name.replace(/\.[^.]+$/, '') : kind;
        try {
          const png = await ui.toPng(file, 1600);
          const created = await StudioMac.api.upload(
            '/api/assets?kind=' + encodeURIComponent(kind) + '&name=' + encodeURIComponent(name),
            png,
            {'Content-Type': 'image/png'}
          );
          const id = assetIdOf(created);
          model.selection[kind] = id;
          model.assets[id] = descriptorForAsset(created || {asset_id: id, display_name: name}, kind);
          /* A pose picture and a pose in words are two poses: the words
             are put away, and the line says so. */
          if (kind === 'pose') excludeWordPose();
          trimReferences();
          paintKindSummaries();
          compose();
          saveDraft();
        } catch (err) {
          StudioMac.router.reportError(err);
          ui.toast(StudioMac.api.messageOf(err));
        }
      }

      function removeKind(kind) {
        const id = model.selection[kind];
        if (!id) return;
        model.selection[kind] = null;
        forgetAsset(id);
        model.trimmed = 0;
        /* A pose picture that is taken away leaves nothing put away: the
           line under the row goes away with it. */
        if (kind === 'pose' && !model.selection.word_pose) sayPoseNotice('');
        syncCapability();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      /* ---- the extra pictures ---- */

      /* The pictures that may be added: the libraries and the gallery.
         The picker asks for them, so that the two are one choice. A
         picture of the gallery is used where it is: it is kept as a
         library reference under its own name, and the backend finds it
         again by that name. */
      async function chooseExtra() {
        let assets = [];
        try {
          assets = await ui.pickAssets(null, {title: 'Choose more pictures'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!assets || !assets.length) return;
        assets.forEach((asset) => addExtra({
          from: 'library',
          id: asset.asset_id,
          name: asset.display_name || 'Picture',
          /* The small copy of the picture is what the row shows: the
             whole picture is only there when there is no small one. */
          thumb: asset.thumbnail_url || asset.content_url || ''
        }));
        trimReferences();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      /* A picture of this device: it is kept in the gallery first, and
         goes out as that gallery picture. */
      async function uploadExtra() {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        try {
          const png = await ui.toPng(file, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          const artifact = (job && job.artifacts && job.artifacts[0]) || null;
          addExtra({
            from: 'gallery',
            id: job.job_id,
            name: file.name || 'Picture',
            thumb: artifact ? (artifact.thumbnail_url || artifact.url || '') : ''
          });
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        trimReferences();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      function addExtra(item) {
        const key = item.from + ':' + item.id;
        if (model.extras.some((extra) => extra.from + ':' + extra.id === key)) return;
        model.extras.push({
          from: item.from,
          id: item.id,
          name: item.name || 'Picture',
          thumb: item.thumb || ''
        });
      }

      function removeExtra(index) {
        if (index < 0 || index >= model.extras.length) return;
        const gone = model.extras.splice(index, 1)[0];
        if (gone && gone.id) forgetAsset(gone.id);
        model.trimmed = 0;
        syncCapability();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      function removeExtras() {
        if (!model.extras.length) return;
        const gone = model.extras.slice();
        model.extras = [];
        gone.forEach((extra) => {
          if (extra && extra.id) forgetAsset(extra.id);
        });
        model.trimmed = 0;
        syncCapability();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
      }

      /* The step is there when the service can edit with pictures. */
      function paintExtras() {
        const spec = state.connector(model.options.connectorId);
        const edit = spec ? state.capability(spec.id, 'edit') : null;
        const wanted = !!edit && (edit.engines || []).some((engine) =>
          (engine.max_refs || 0) >= 1 && !engine.unavailable_reason);
        extraStep.node.hidden = !wanted;
        extraStep.node.style.display = wanted ? '' : 'none';
        const summary = extraStep.body.querySelector('.picker-summary');
        ui.clear(summary);
        const count = model.extras.length;
        /* An empty slot says nothing: the step itself says what it is. */
        if (count) {
          summary.appendChild(ui.el('span', 'picker-item-label',
            count + (count === 1 ? ' picture chosen.' : ' pictures chosen.')));
        }
        /* No more may be added when the limit is reached: the pictures
           that do not fit would be put back at once. */
        const full = model.capability === 'edit' &&
          baseReferencesFor().length >= maxReferences();
        ['create-extras-choose', 'create-extras-upload'].forEach((testid) => {
          const button = extraStep.body.querySelector('[data-testid="' + testid + '"]');
          if (button) button.disabled = full;
        });
      }

      /* ---- composing ---- */

      function composeRequest() {
        const selection = {
          mode: model.selection.mode,
          starter: model.selection.starter,
          /* The characters of the picture, in the order they were picked:
             the person and the expression they wear. */
          characters: pickedCharacters().map((entry) => ({
            id: entry.id,
            expression: entry.expression || null
          })),
          pose: model.selection.pose,
          outfit: model.selection.outfit,
          location: model.selection.location,
          /* The words of the pose the operator chose: they are a pose in
             words, so they carry no picture of their own. */
          word_pose: model.selection.word_pose || null,
          /* The source picture is sent first, so the picks start at image 2. */
          source_picture: Boolean(model.source && model.source.jobId)
        };
        return {selection: selection, assets: composeAssets()};
      }

      /* The descriptors of the picks, as the composition wants them. The
         pictures of a character stay here: the composition needs the
         words of a character, not the views of it. */
      function composeAssets() {
        const assets = {};
        Object.keys(model.assets).forEach((id) => {
          const descriptor = model.assets[id];
          assets[id] = {
            id: descriptor.id,
            source_id: descriptor.source_id,
            kind: descriptor.kind,
            name: descriptor.name,
            origin: descriptor.origin,
            materialization: descriptor.materialization,
            modes: descriptor.modes,
            prompt_fragment: descriptor.prompt_fragment
          };
        });
        return assets;
      }

      function compose() {
        if (model.recipeEdit) return;
        if (model.stopped) return;
        /* The operator's own words are never overwritten by a pick: the
           new composition waits for an explicit Apply. The screen says
           so, right here and for a few seconds only. */
        if (model.manual) {
          model.pending = true;
          sayWordsAreSafe();
          paintComposeStatus();
          return;
        }
        paintComposeStatus();
        const controller = new AbortController();
        const timer = global.setTimeout(() => controller.abort(), COMPOSE_TIMEOUT_MS);
        StudioMac.api.post('/api/compose', composeRequest(), {signal: controller.signal})
          .then((body) => {
            global.clearTimeout(timer);
            if (model.stopped) return;
            if (!body || typeof body.prompt !== 'string') throw new Error('The prompt could not be composed.');
            model.prompt = body.prompt;
            model.manual = false;
            textarea.value = body.prompt;
            model.pending = false;
            /* The studio wrote this prompt: a sentence of the studio may
               be taken out of it later. */
            model.studioPrompt = true;
            /* The prompt has been written: the line that said the words
               were safe has nothing left to say. */
            model.wordsSafe = false;
            paintComposeStatus();
          }, (err) => {
            global.clearTimeout(timer);
            if (model.stopped) return;
            if (err && err.name === 'AbortError') {
              composeStatus.textContent = 'The prompt took too long to compose.';
              return;
            }
            composeStatus.textContent = StudioMac.api.messageOf(err);
          });
      }

      /* ---- the recipe handoff ---- */

      /* What came with a recipe: the prompt, the source picture and the
         library pictures it used. The engine, the size, the seed and the
         speed LoRA wait for the bootstrap: a choice is only made when the
         registry offers it. */
      function applyRecipe() {
        const recipe = model.recipe;
        if (!recipe) return;
        if (typeof recipe.prompt === 'string' && recipe.prompt) {
          model.prompt = recipe.prompt;
          textarea.value = recipe.prompt;
          model.manual = true;
          /* The studio wrote this prompt: it is the operator's own text
             now, so the picks will not touch it - but a sentence of the
             studio may still be taken out of it. */
          model.studioPrompt = true;
        }
        const references = Array.isArray(recipe.references) ? recipe.references : [];
        /* The source picture of the recipe is its first picture, and only
           when it is a picture of a job: a job picture that comes later is
           an extra picture of the request, and it keeps its place
           there. */
        const first = references[0];
        const source = first && first.kind === 'job' ? first : null;
        model.recipeAssets = references.filter((item) => item && item.id);
        if (source && source.id) {
          model.source = {jobId: String(source.id),
            artifactId: source.artifact_id || null};
          loadSourceThumbnail();
        }
        if (recipe.capability === 'edit' || source || references.length) {
          model.capability = 'edit';
        }
      }

      /* Whether a reused picture keeps the default engine of a new
         picture instead of the engine of the picture it comes from. The
         operator says so in Settings. */
      function reuseKeepsDefaultEngine() {
        const preferences = state.preferences();
        const defaults = (preferences && preferences.defaults) || {};
        return defaults.reuse_engine === 'default';
      }

      /* The engine, the size, the seed and the speed LoRA of a recipe, but
         only the ones this Mac still offers. */
      function applyRecipeOptions() {
        const recipe = model.recipe;
        if (!recipe) return;
        /* The operator may say that a reused picture keeps the default
           engine: then the service, the engine and the size are the saved
           ones, and the recipe brings the words and the LoRAs. */
        const own = reuseKeepsDefaultEngine();
        if (own) {
          /* A new picture starts on the service saved in Settings: the
             service, the engine and the size of the recipe are put away
             first, so that the saved ones take their place. */
          model.options.connectorId = null;
          model.options.engineId = null;
          model.options.width = null;
          model.options.height = null;
          model.options.custom = false;
          selectDefaults();
        }
        if (!own && recipe.connector_id && state.connector(recipe.connector_id)) {
          model.options.connectorId = recipe.connector_id;
        }
        const spec = state.connector(model.options.connectorId);
        const engines = pictureEngines(spec, model.capability);
        const engine = engines.filter((item) =>
          item.id === recipe.engine_id && item.proven !== false)[0];
        if (engine && !own) {
          model.options.engineId = engine.id;
          const sizes = ui.engineSizes(engine);
          const provenSizes = sizes.filter((item) => item.proven !== false);
          /* The size of the picture comes first, proven or not: it was
             made on this Mac once. */
          const size = sizes.filter((item) =>
            item.width === recipe.width && item.height === recipe.height)[0];
          const picked = size || (provenSizes.length ? provenSizes[0] : (sizes[0] || null));
          if (picked) {
            model.options.width = picked.width;
            model.options.height = picked.height;
            if (picked.shape) {
              model.options.shape = picked.shape;
              model.options.tier = picked.tier;
              model.options.custom = false;
            }
          }
        }
        const chosen = engines.filter((item) => item.id === model.options.engineId)[0];
        const loraOptions = (chosen && chosen.speed_lora_options) || [];
        if (typeof recipe.speed_lora === 'boolean' &&
            loraOptions.indexOf(recipe.speed_lora) >= 0) {
          model.options.speedLora = recipe.speed_lora;
        }
        if (typeof recipe.seed === 'number' && recipe.seed >= 0 && recipe.seed <= 4294967295) {
          model.options.seed = recipe.seed;
        }
      }

      /* The LoRAs of the recipe: they are used again when the Mac still
         offers them for the service and the engine of now. An engine of
         another service fits none. The list of the engine of now comes
         first, so this is asked after it has arrived. */
      function applyRecipeLoras() {
        const recipe = model.recipe;
        if (!recipe) return;
        const restored = [];
        recipeLoras(recipe).forEach((entry) => {
          const lora = loraById(entry.lora_id);
          if (!lora) return;
          restored.push({
            loraId: String(lora.lora_id),
            strength: typeof entry.strength === 'number'
              ? entry.strength : savedStrength(lora)
          });
        });
        if (restored.length) {
          model.options.loras = restored;
        }
      }

      /* Restore named slots only while they keep the recipe's input order.
         Once a picture needs an extra slot, all later pictures stay extras.
         Repeated pictures are separate inputs, including repeated characters. */
      function applyRecipeAssets() {
        const references = model.recipeAssets || [];
        const characters = recipeCharacters(model.recipe);
        if (!references.length && !characters.length) {
          applyRecipeWordPose();
          paintKindSummaries();
          return;
        }
        let next = model.source && references[0] && references[0].kind === 'job' ? 1 : 0;
        const restored = [];
        for (const entry of characters) {
          const id = String(entry.asset_id || '');
          const reference = references[next];
          if (references.length && (!reference || reference.kind !== 'asset' || reference.id !== id)) break;
          const descriptor = descriptorFor(id, 'character', entry.name);
          if (!descriptor) break;
          model.assets[id] = descriptor;
          restored.push({id: id, expression: entry.expression || null});
          if (references.length) next += 1;
        }
        setCharacters(restored);
        const namedSlots = ['pose', 'outfit', 'location'];
        let slot = -1;
        let afterExtras = false;
        const extras = [];
        references.slice(next).forEach((reference) => {
          const id = String(reference.id || '');
          if (!id) return;
          const kind = reference.kind === 'asset' ? kindOfRecipe(reference) : null;
          const place = namedSlots.indexOf(kind);
          const descriptor = place >= 0 ? descriptorFor(id, kind, reference.name) : null;
          if (!afterExtras && place > slot && descriptor && !model.selection[kind]) {
            slot = place;
            model.selection[kind] = id;
            model.assets[id] = descriptor;
            return;
          }
          afterExtras = true;
          extras.push({
            from: reference.kind === 'job' ? 'gallery' : 'library',
            id: id,
            artifactId: reference.artifact_id || null,
            name: nameOfRecipe(reference),
            thumb: String(reference.thumbnail_url || '')
          });
        });
        model.extras = extras;
        applyRecipeWordPose();
        paintKindSummaries();
      }

      /* The kind of a picture of a recipe: the recipe says which library
         the picture came from, and the library says it too when it
         still holds the picture. A picture of the gallery says nothing:
         it is in no library, and it has no kind of its own. */
      function kindOfRecipe(reference) {
        const said = String((reference && reference.source) || '');
        if (said === 'character' || said === 'pose' || said === 'outfit' ||
            said === 'location') {
          return said;
        }
        return kindOfAsset(String((reference && reference.id) || ''));
      }

      /* The name a borrowed picture goes by: the gallery names a picture
         by the moment it was made, and the screen says it in words. */
      function nameOfRecipe(reference) {
        const name = String((reference && reference.name) || '');
        if (!name) return 'Picture';
        if (!state.galleryPicture(String((reference && reference.id) || ''))) {
          return name;
        }
        const when = StudioMac.fmt && StudioMac.fmt.when
          ? StudioMac.fmt.when(name) : '';
        return when || name;
      }

      /* The characters of a recipe: the ordered list the Mac keeps. */
      function recipeCharacters(recipe) {
        const list = recipe && Array.isArray(recipe.characters) ? recipe.characters : [];
        return list.filter((entry) => entry && entry.asset_id);
      }

      /* The words of the pose come back with the recipe: the pose the
         picture was made with, in words. They go through the same
         exclusion a fresh pick goes through, so that the studio keeps one
         pose at a time: the words are the recipe's own pose, and they
         win over a picture that came with it.

         The prompt the recipe brings back is the operator's own text, and
         it still holds the sentence the words earned: the sentence and
         the pose are one thing, and they stay together. */
      function applyRecipeWordPose() {
        const recipe = model.recipe;
        if (!recipe) return;
        const phrase = typeof recipe.word_pose === 'string'
          ? recipe.word_pose.trim() : '';
        if (!phrase) return;
        /* A word pose that is not in the operator's list any more is
           dropped: the list is what may be chosen. The sentence the
           words earned goes out of the prompt with them. */
        if (model.wordPoses.length &&
            !model.wordPoses.some((entry) => entry.phrase === phrase)) {
          takeWordPoseOutOfPrompt(phrase);
          return;
        }
        model.selection.word_pose = phrase;
        excludePosePicture();
        paintWordPoseRow();
      }

      /* The library picture with this id, when the library still holds
         it, and the kind the library holds it as. */
      function libraryAssetOf(assetId) {
        const kinds = ['character', 'pose', 'outfit', 'location'];
        for (let index = 0; index < kinds.length; index += 1) {
          const found = (model.libraries[kinds[index]] || []).filter((item) =>
            assetIdOf(item) === assetId)[0];
          if (found) return {asset: found, kind: kinds[index]};
        }
        return null;
      }

      function kindOfAsset(assetId) {
        const held = libraryAssetOf(assetId);
        return held ? held.kind : null;
      }

      /* The descriptor of a picture, wherever it lives: a picture of the
         library is described by the library, and a picture of the
         gallery is described by its own address. A picture that is in
         neither is described by what the recipe said of it. */
      function descriptorFor(assetId, kind, name) {
        const borrowed = state.galleryDescriptor(assetId, kind, name);
        if (borrowed) return borrowed;
        const held = libraryAssetOf(assetId);
        if (held) return descriptorForAsset(held.asset, kind || held.kind);
        return null;
      }

      /* ---- saving a prompt ---- */

      async function saveAsPrompt() {
        try {
          const stripped = await StudioMac.api.post('/api/compose/strip', {
            prompt: model.prompt,
            selection: {
              mode: model.selection.mode,
              starter: model.selection.starter,
              /* The characters are part of the generated sentences, so the
                 strip has to know them and the faces they wear. */
              characters: pickedCharacters().map((entry) => ({
                id: entry.id,
                expression: entry.expression || null
              })),
              pose: model.selection.pose,
              outfit: model.selection.outfit,
              location: model.selection.location,
              /* The words of the pose are a part of them too. */
              word_pose: model.selection.word_pose || null
            },
            assets: composeAssets()
          });
          const text = stripped && typeof stripped.prompt === 'string' ? stripped.prompt : model.prompt;
          const name = await ui.askText({
            title: 'Save as prompt',
            label: 'Name',
            value: text.slice(0, 60),
            maxLength: 80
          });
          if (!name) return;
          await StudioMac.api.post('/api/presets', {name: name, prompt: text});
          model.presets = ((await StudioMac.api.get('/api/presets')).items || []).filter(
            (preset) => preset && preset.kind === 'picture'
          );
          paintStarters();
          ui.toast('Prompt saved.');
        } catch (err) {
          StudioMac.router.reportError(err);
          ui.toast(StudioMac.api.messageOf(err));
        }
      }

      /* ---- the settings card ---- */

      function eligibleConnectors() {
        return pictureConnectors(model.capability, Boolean(model.source));
      }

      /* The default the operator saved in Settings: the engine, the size
         and the fast mode of a new picture. */
      function savedDefaults() {
        const preferences = state.preferences();
        const defaults = (preferences && preferences.defaults) || null;
        if (!defaults) {
          return {connector: null, engine: null, width: null, height: null, shape: null,
            tier: null, customWidth: null, customHeight: null, editSize: 'match',
            fastMode: false};
        }
        return {
          connector: defaults.connector || null,
          engine: defaults.engine || null,
          width: typeof defaults.width === 'number' ? defaults.width : null,
          height: typeof defaults.height === 'number' ? defaults.height : null,
          shape: defaults.shape || null,
          tier: defaults.tier || null,
          customWidth: typeof defaults.custom_width === 'number'
            ? defaults.custom_width : null,
          customHeight: typeof defaults.custom_height === 'number'
            ? defaults.custom_height : null,
          editSize: defaults.edit_size === 'set' ? 'set' : 'match',
          fastMode: typeof defaults.fast_mode_create === 'boolean'
            ? defaults.fast_mode_create
            : false
        };
      }

      function selectDefaults() {
        const connectors = eligibleConnectors();
        if (!connectors.length) {
          model.options.connectorId = null;
          model.options.engineId = null;
          return;
        }
        const saved = savedDefaults();
        let spec = connectors.filter((item) => item.id === model.options.connectorId)[0];
        /* A new picture starts on the service saved in Settings: a cloud
           service, or this Mac when none is saved. */
        if (!spec && saved.connector) {
          spec = connectors.filter((item) => item.id === saved.connector)[0];
        }
        if (!spec) spec = connectors[0];
        model.options.connectorId = spec.id;
        const engines = pictureEngines(spec, model.capability);
        /* The saved engine belongs to the saved service: another service
           starts on its own first engine. */
        const savedHere = saved.connector ? spec.id === saved.connector : spec.kind === 'local';
        /* An engine that cannot run here is not kept: a draft or a saved
           default may name one, and this Mac says it cannot run. Another
           engine takes its place, and one line says so. */
        const choice = state.chooseEngine(engines, {
          wantedId: model.options.engineId,
          savedId: savedHere ? saved.engine : null
        });
        const engine = choice.engine;
        if (choice.replaced) {
          model.engineNotice =
            (choice.wanted ? state.engineLabel(choice.wanted) : state.engineNameOf(choice.wantedId)) +
            ' is not available here; using ' + state.engineLabel(engine) + '.';
        }
        model.options.engineId = engine ? engine.id : null;
        if (engine) {
          const sizes = ui.engineSizes(engine);
          const provenSizes = sizes.filter((size) => size.proven !== false);
          let size = null;
          if (model.options.custom && model.options.width && model.options.height) {
            /* A size of the operator's own is kept as it is. */
            size = {width: model.options.width, height: model.options.height};
          } else {
            size = sizes.filter((item) =>
              item.width === model.options.width && item.height === model.options.height)[0];
            /* A size of the operator's own, saved in Settings. */
            if (!size && saved.customWidth && saved.customHeight) {
              size = {width: saved.customWidth, height: saved.customHeight};
              model.options.custom = true;
              if (saved.shape) model.options.shape = saved.shape;
              if (saved.tier) model.options.tier = saved.tier;
            }
            /* API models name their valid sizes directly.  They do not have
               a local size table, but a saved named size is still valid. */
            if (!size && saved.width && saved.height) {
              const wanted = saved.width + 'x' + saved.height;
              const declared = (capabilityOf(spec, model.capability).models || [])
                .filter((item) => item && (item.id === engine.id || item.engine_id === engine.id))
                .some((item) => Array.isArray(item.resolutions) &&
                  item.resolutions.indexOf(wanted) >= 0);
              if (declared) size = {width: saved.width, height: saved.height};
            }
            /* The size the operator saved wins, when this engine has it. */
            if (!size && saved.shape && saved.tier) {
              const candidate = sizes.filter((item) =>
                item.shape === saved.shape && item.tier === saved.tier)[0];
              if (candidate) {
                size = candidate;
                model.options.shape = saved.shape;
                model.options.tier = saved.tier;
              }
            }
            if (!size) size = provenSizes.length ? provenSizes[0] : (sizes[0] || null);
          }
          if (size) {
            model.options.width = size.width;
            model.options.height = size.height;
            if (size.shape) {
              model.options.shape = size.shape;
              model.options.tier = size.tier;
              model.options.custom = false;
            }
          } else {
            model.options.width = null;
            model.options.height = null;
          }
          if (model.options.speedLora === null || model.options.speedLora === undefined) {
            if (saved.fastMode !== null) {
              model.options.speedLora = saved.fastMode === true;
            } else {
              model.options.speedLora = engine.default_speed_lora === true;
            }
          }
          /* How an edit takes its size: the default the operator saved,
             until the operator says otherwise on this screen. */
          if (model.options.editSize === null || model.options.editSize === undefined) {
            model.options.editSize = saved.editSize || 'match';
          }
        }
        /* The line that says an engine was not available here. */
        paintComposeStatus();
        /* The LoRAs of the service and the engine of now are asked for
           again when one of them changes. */
        syncLoras();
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

      /* One LoRA of the list of now, by its id. */
      function loraById(loraId) {
        return state.loraById(lorasOf(), loraId);
      }

      /* The strength a LoRA starts at: the one it was saved with. */
      function savedStrength(lora) {
        return state.savedStrength(lora);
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
          groupClass: 'settings-group',
          chipTestid: 'create-lora',
          onToggle: toggleLora,
          onToggled: () => {
            options.refresh();
            saveDraft();
          },
          strengthOf: strengthOf,
          onStrengthChange: (item, value) => {
            setLoraStrength(item.loraId, value);
            saveDraft();
          }
        });
      }

      /* The LoRAs of a recipe. The list of the recipe is the only shape:
         the Mac reads the old pair of fields of an old job and puts them
         in the list before it answers. */
      function recipeLoras(recipe) {
        const list = Array.isArray(recipe.loras) ? recipe.loras : [];
        return list.filter((item) => item && item.lora_id).map((item) => ({
          lora_id: String(item.lora_id),
          strength: typeof item.strength === 'number' ? item.strength : null
        }));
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
        const engines = pictureEngines(state.connector(connectorId), model.capability);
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
          paintComposeStatus();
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
          paintComposeStatus();
        }
        /* The chips of the LoRA row are the ones of the engine of now. */
        options.refresh();
      }

      /* The picture options: where the picture runs, which engine draws
         it, how big it is, the LoRAs it carries and the rest under
         "More". The sheet is the same one the other screens that make a
         picture use. */
      function paintSettings(host) {
        ui.clear(host);
        selectDefaults();
        const spec = state.connector(model.options.connectorId);
        const engines = pictureEngines(spec, model.capability);
        const engine = engines.filter((item) => item.id === model.options.engineId)[0];
        const cloud = spec && spec.kind === 'api' && spec.privacy_class === 'offbox_media';

        /* Where the picture may run. One destination is not a choice: the
           group is not shown then, and the summary says where it goes. */
        const runChoices = eligibleConnectors().map((item) => ({
          id: item.id,
          label: item.label || item.id
        }));

        /* The engines that may draw the picture. */
        const engineChoices = engines.map((item) => ({
          id: item.id,
          label: engineName(item),
          hint: String((item && item.family_label) || ''),
          reason: state.engineReason(item)
        }));

        /* The size: the shape and the size itself. A size of one's own
           waits under "More", with the speed LoRA and the seed. */
        const sizeOptions = {
          engine: engine,
          value: sizeChoice(),
          match: model.capability === 'edit',
          testid: 'settings-size',
          tierTestid: 'settings-size',
          onChange: (choice) => {
            applySizeChoice(choice);
            model.options.editSize = choice.mode === 'match' ? 'match' : 'set';
            options.refresh();
            paintSummary();
            scheduleEstimate();
            saveDraft();
          }
        };

        /* The rest: a size of one's own, the speed LoRA and the seed. */
        const more = [];

        const customGroup = ui.el('div', 'settings-group');
        customGroup.appendChild(ui.el('div', 'settings-group-title', 'Custom size'));
        ui.sizeCustomRows(sizeOptions).forEach((node) => customGroup.appendChild(node));
        more.push(customGroup);

        const speedChoices = engine && Array.isArray(engine.speed_lora_options) ? engine.speed_lora_options : [];
        if (!cloud && speedChoices.indexOf(true) >= 0 && speedChoices.indexOf(false) >= 0) {
          const loraGroup = ui.el('div', 'settings-group');
          loraGroup.appendChild(ui.el('div', 'settings-group-title', 'Speed LoRA'));
          const loraRow = ui.el('div', 'chips');
          [[true, 'On'], [false, 'Off']].forEach((pair) => {
            const chip = ui.button('chip', pair[1], () => {
              model.options.speedLora = pair[0];
              options.refresh();
              scheduleEstimate();
              saveDraft();
            });
            chip.setAttribute('data-testid', 'settings-speed-lora');
            if (model.options.speedLora === pair[0]) chip.classList.add('is-on');
            loraRow.appendChild(chip);
          });
          loraGroup.appendChild(loraRow);
          more.push(loraGroup);
        }

        /* The seed: a number for the operator who wants the same picture
           again. */
        const seedGroup = ui.el('div', 'settings-group');
        seedGroup.appendChild(ui.el('div', 'settings-group-title', 'Seed'));
        const seed = ui.el('input', 'input');
        seed.type = 'number';
        seed.min = '0';
        seed.max = '4294967295';
        seed.step = '1';
        seed.placeholder = 'Random';
        seed.value = model.options.seed === null || model.options.seed === undefined ? '' : String(model.options.seed);
        seed.setAttribute('data-testid', 'settings-seed');
        seed.addEventListener('input', () => {
          const value = seed.value.trim();
          if (value === '') {
            model.options.seed = '';
            saveDraft();
            return;
          }
          const number = Number(value);
          if (isNaN(number) || number < 0 || number > 4294967295) {
            model.options.seed = '';
            seed.setAttribute('aria-invalid', 'true');
            saveDraft();
            return;
          }
          seed.removeAttribute('aria-invalid');
          model.options.seed = number;
          saveDraft();
        });
        seedGroup.appendChild(seed);
        seedGroup.appendChild(ui.el('div', 'settings-note', 'Leave blank for a fresh variation each time.'));
        more.push(seedGroup);

        /* The variations: how many pictures one Make asks for. Each one
           is a job of its own, with a seed of its own. */
        if (!model.recipeEdit) {
          const variationGroup = ui.el('div', 'settings-group');
          variationGroup.appendChild(ui.el('div', 'settings-group-title', 'Variations'));
          const variationRow = ui.el('div', 'chips');
          [1, 2, 4].forEach((count) => {
            const chip = ui.button('chip', String(count), () => {
              model.options.variations = count;
              options.refresh();
              paintSummary();
              saveDraft();
            });
            chip.setAttribute('data-testid', 'settings-variations-' + count);
            if (variationCount() === count) chip.classList.add('is-on');
            variationRow.appendChild(chip);
          });
          variationGroup.appendChild(variationRow);
          more.push(variationGroup);
        }

        /* The operator's own LoRA: the ones that fit the service and the
           engine of now, and how hard they push. A service that takes no
           LoRA carries none: the Mac says so, and the group is not
           shown. */
        const loraNode = loraGroupFor(spec ? (spec.label || spec.id) : '');

        const where = spec ? (spec.label || StudioMac.wording.This())
          : StudioMac.wording.This();

        host.appendChild(ui.pictureOptions({
          runOn: {
            choices: runChoices,
            value: model.options.connectorId,
            testid: 'settings-connector',
            empty: 'No connector can run this right now.',
            /* What the pictures of this Make cost is never hidden. */
            note: costText(),
            onPick: (choice) => {
              model.options.connectorId = choice.id;
              model.options.engineId = null;
              model.options.width = null;
              model.options.height = null;
              model.options.custom = false;
              model.options.speedLora = null;
              options.refresh();
              paintSummary();
              scheduleEstimate();
              saveDraft();
            }
          },
          engines: {
            choices: engineChoices,
            value: model.options.engineId,
            testid: 'settings-engine',
            /* A service with one engine offers no choice: the group is not
               shown. The chip stays in the sheet, so the tools that look
               for it still find it. A service that has several engines
               offers the choice, wherever it runs: the engine of a cloud
               service is its quality. */
            hidden: engines.length < 2,
            onPick: (choice) => pickEngine(choice.id)
          },
          size: sizeOptions,
          lora: {
            node: loraNode,
            count: chosenLoras().length,
            testid: 'create-lora-summary'
          },
          more: more,
          moreTestid: 'create-settings-more',
          summary: [
            {label: 'Runs on', value: where},
            {label: 'Privacy', value: ui.privacyOf(spec)}
          ].concat(waitNote()
            ? [{label: 'Wait', value: waitNote(), testid: 'create-wait'}]
            : [])
        }));
        /* The rows the Agent panel may point at: where the picture runs,
           which engine draws it and how big it is. */
        markAgentNode('service', host.querySelector('[data-testid="settings-connector-run"]'));
        markAgentNode('quality', host.querySelector('[data-testid="settings-engine-engine"]'));
        markAgentNode('size', host.querySelector('[data-testid="settings-size-size"]'));
      }

      /* A different engine draws the picture. The new engine may take
         fewer pictures than the old one, and a LoRA of the old model does
         not fit the new one: both are said out loud. */
      function pickEngine(engineId) {
        const engines = pictureEngines(state.connector(model.options.connectorId), model.capability);
        const item = engines.filter((entry) => entry.id === engineId)[0];
        if (!item) return;
        model.options.engineId = item.id;
        model.options.width = null;
        model.options.height = null;
        model.options.custom = false;
        model.options.speedLora = item.default_speed_lora === true;
        /* The new engine may take fewer pictures than the old one. */
        const putBack = trimReferences();
        /* The pictures that did not fit are said out loud: the card
           of the pictures and the line under it are painted again,
           and the count is shown. */
        paintKindSummaries();
        options.refresh();
        paintSummary();
        /* The line under the prompt is written after the options are
           painted again: the card paints that line itself. */
        if (putBack > 0) {
          composeStatus.textContent =
            (putBack === 1 ? 'One picture was' : putBack + ' pictures were') +
            ' put back: ' + chosenEngineName() + ' takes ' + maxReferences() + '.';
        }
        scheduleEstimate();
        saveDraft();
      }

      /* ---- submitting ---- */

      function buildPictureRequest(consent) {
        const spec = state.connector(model.options.connectorId);
        /* An edit that follows its first picture has no size of its own. */
        const followsPicture = model.capability === 'edit' && model.options.editSize === 'match';
        const size = sizeForRequest();
        const request = {
          tool_id: model.toolId,
          connector_id: spec ? spec.id : model.options.connectorId,
          capability: model.capability,
          prompt: model.prompt,
          engine_id: model.options.engineId,
          width: size.width,
          height: size.height,
          edit_size: model.capability === 'edit'
            ? (followsPicture ? 'match' : 'set')
            : 'match',
          seed: model.options.seed === '' || model.options.seed === null ? null : model.options.seed,
          inputs: inputsFor(),
          /* The characters of the picture, in the order they were picked:
             the person and the expression they wear. */
          characters: pickedCharacters().map((entry) => ({
            asset_id: entry.id,
            expression: entry.expression || null,
            expression_id: expressionIdOf(entry.expression)
          })),
          /* The words of the pose travel with the job: they are no
             picture of their own, and the recipe says which pose the
             picture was made with. */
          word_pose: model.selection.word_pose || null,
          speed_lora: model.options.speedLora,
          /* The LoRAs of the operator, each one with its own strength. */
          loras: chosenLoras().map((item) => ({
            lora_id: item.loraId,
            strength: strengthOf(item)
          })),
          /* Whether the Advisor helped with the words: the job keeps
             it, and the recipe of the picture says so. */
          advisor_used: model.advisorUsed === true,
          offbox_consent: consent
        };
        return request;
      }

      /* The engine the picture of now is drawn with. */
      function engineOfNow() {
        const spec = state.connector(model.options.connectorId);
        const engines = pictureEngines(spec, model.capability);
        return engines.filter((item) => item.id === model.options.engineId)[0] || null;
      }

      /* How many pictures one Make asks for. */
      function variationCount() {
        if (model.recipeEdit) return 1;
        const count = Number(model.options.variations);
        return count === 2 || count === 4 ? count : 1;
      }

      /* The seeds of the pictures of one Make. A fixed seed is the first
         of them and the ones after it follow it; a blank seed is a fresh
         base with room for them all. */
      function planSeeds(count) {
        const raw = model.options.seed;
        const last = MAX_SEED - count + 1;
        const base = raw === '' || raw === null || raw === undefined
          ? Math.floor(Math.random() * (last + 1)) : Number(raw);
        if (!Number.isInteger(base) || base < 0 || base > last) {
          return {error: 'For ' + count + ' variations, use a whole seed between 0 and ' + last + '.'};
        }
        return {seeds: Array.from({length: count}, (_, index) => base + index)};
      }

      /* What the pictures of one Make cost. The registry says what one
         picture of the model of now costs; a service that says nothing
         about the price keeps its own words. */
      function costText() {
        const spec = state.connector(model.options.connectorId);
        const cloud = spec && spec.kind === 'api' && spec.privacy_class === 'offbox_media';
        if (!cloud) return '';
        return ui.costFor(spec, {
          capability: model.capability,
          engineId: model.options.engineId,
          count: variationCount(),
          subject: 'picture'
        });
      }

      /* A Make that is on its way asks nothing twice. */
      let sending = false;

      async function generatePicture() {
        if (model.recipeEdit) return;
        if (sending) return;
        syncCapability();
        selectDefaults();
        const spec = state.connector(model.options.connectorId);
        if (!spec) {
          composeStatus.textContent = 'No connector can run this right now.';
          return;
        }
        /* A LoRA that does not fit the engine of now is put back: the
           picture is not made without saying so. */
        const putBack = dropForeignLora(lorasReady() ? lorasOf() : null);
        if (putBack) {
          composeStatus.textContent = putBack + ' was put back: it does not fit ' +
            (state.engineLabel(currentEngine()) || 'this engine') + '.';
          return;
        }
        if (!model.prompt.trim()) {
          composeStatus.textContent = 'Write a prompt first.';
          return;
        }
        /* Never drop a picture quietly: more than the limit is refused.
           A picture that fills two slots is two pictures of the
           request, and the limit counts the pictures of the request. */
        const wanted = pickedCharacters().length +
          ['pose', 'outfit', 'location'].filter((kind) => model.selection[kind]).length +
          model.extras.length +
          (model.source && model.source.jobId ? 1 : 0);
        if (wanted > maxReferences()) {
          composeStatus.textContent = referenceLimitText();
          return;
        }
        /* How many pictures this Make asks for, and with which seeds.
           They are settled before the operator is asked. */
        const count = variationCount();
        const plan = planSeeds(count);
        if (plan.error) {
          composeStatus.textContent = plan.error;
          return;
        }
        /* The request is built before the operator is asked. */
        let consent = false;
        const body = buildPictureRequest(consent);
        sending = true;
        generate.disabled = true;
        ui.setLabel(generate, 'Making the picture…');
        let launched = false;
        try {
          if (ui.needsConsent(spec)) {
            const agreed = await ui.confirmOffBox(spec, {
              capability: model.capability,
              engineId: model.options.engineId,
              count: variationCount()
            });
            if (!agreed) return;
            consent = true;
            body.offbox_consent = consent;
          }
          if (model.stopped) return;
          launched = true;
          composeStatus.textContent = '';
          /* Every picture of this Make is a job of its own, and they all
             go at once: they wait for their turn, not for one another. */
          const running = plan.seeds.map((seed) =>
            makePicture(Object.assign({}, body, {seed: seed})));
          /* The jobs are on their way: another Make may be asked for. */
          sending = false;
          await Promise.all(running);
        } catch (err) {
          if (model.stopped) return;
          composeStatus.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          if (!launched) sending = false;
          if (!model.stopped && !sending) {
            generate.disabled = false;
            ui.setLabel(generate, 'Make picture');
          }
        }
      }

      /* One picture of this Make: it is a job of its own, and it answers
         for itself. A picture that was not taken does not stop the others. */
      async function makePicture(body) {
        try {
          const job = await StudioMac.api.post('/api/jobs', body);
          /* The Agent panel sees every Make, pressed by hand or by the
             panel. */
          StudioMac.agentEvents.emit('jobSubmitted', {
            jobId: job.job_id,
            route: '#create',
            toolId: body.tool_id
          });
          const startedAt = Date.now();
          /* The job knows what this kind of picture costs on this Mac. */
          model.jobEstimate = jobEstimateOf(job);
          /* The work is remembered: coming back to this screen finds it
             again instead of starting a second picture. */
          ui.saveWork(ui.WORK_KEYS.create, {jobId: job.job_id, startedAt: startedAt});
          const finished = await watchJob(job.job_id, startedAt);
          if (model.stopped || !finished) return;
          if (finished.state === 'completed') {
            /* The prompt and the picks stay: the next picture starts from
               them, and Start fresh clears them. */
            saveDraft();
            showResult(finished);
          } else if (finished.state === 'cancelled') {
            composeStatus.textContent = 'The picture was cancelled.';
          } else {
            const reason = finished.error ? (finished.error.message || finished.error.code) : 'The picture could not be made.';
            ui.clear(composeStatus);
            composeStatus.appendChild(ui.el('div', 'status status--warn', reason));
            /* The job that failed is the job of this make: its details
               open from here. */
            composeStatus.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm',
              'Job details', () => {
                StudioMac.jobDetail.open(job.job_id);
              }, {testid: 'create-failure-details'}));
          }
        } catch (err) {
          /* The picture was not taken: it says so, and the others go on. */
          if (model.stopped) return;
          composeStatus.textContent = StudioMac.api.messageOf(err);
          if (StudioMac.api.codeOf(err) === 'queue_full') {
            composeStatus.className = 'compose-status status status--warn';
          }
          StudioMac.router.reportError(err);
        }
      }

      /* ---- start ---- */

      trimReferences();
      paintBanner();
      paintKindSummaries();
      paintComposeStatus();
      paintResults();
      paintSummary();

      /* The Mac's own settings: the Advisor, the expression library and
         the word poses. The sections keep the state the operator left
         them in, and this browser remembers it. */
      state.loadPreferences().then(async (answer) => {
        if (model.stopped) return;
        improvePrompt.hidden = !advisorOn(answer);
        advisorLevelChip.hidden = !advisorOn(answer);
        /* The chip shows the level the Mac holds. */
        ui.advisor.paintLevel();
        /* The engine, the size and the fast mode the operator saved. */
        selectDefaults();
        paintSummary();
        /* The operator's expression library: the chips under the
           Character pick. */
        model.expressions = expressionEntries(answer);
        /* An expression that is not in the list any more is dropped: the
           list is what may be chosen. Every character has a face of its
           own, and each of them is checked on its own. */
        const slots = characterSlots().slice();
        let dropped = false;
        slots.forEach((entry, index) => {
          if (!entry || !entry.expression) return;
          if (model.expressions.some((item) => item.phrase === entry.expression)) return;
          slots[index] = {id: entry.id, expression: null};
          dropped = true;
        });
        if (dropped) {
          setCharacters(slots);
          compose();
          saveDraft();
        }
        /* The pictures that stand for expressions: when one exists, the
           expression row of each character shows its picker as pictures. */
        model.expressionLinks = await StudioMac.covers.linksOf('expression');
        if (model.stopped) return;
        paintCharacterStep();
        /* The operator's word poses: the chips under the Pose pick. */
        model.wordPoses = wordPoseEntries(answer);
        /* A word pose that is not in the list any more is dropped: the
           list is what may be chosen. The sentence the words earned goes
           out of the prompt with them. */
        const pose = model.selection.word_pose;
        if (pose && !model.wordPoses.some((entry) => entry.phrase === pose)) {
          model.selection.word_pose = null;
          takeWordPoseOutOfPrompt(pose);
          compose();
          saveDraft();
        }
        /* The pictures that stand for the poses in words: when one of
           them has a picture, the Pose step shows the pictures. */
        model.wordPoseLinks = await StudioMac.covers.linksOf('word_pose');
        if (model.stopped) return;
        paintWordPoseRow();
      }, () => {
        /* The shipped defaults stay. */
      });

      state.load().then(async (bootstrap) => {
        if (model.stopped) return;
        const limit = bootstrap && bootstrap.limits ? bootstrap.limits.max_prompt_chars : null;
        if (typeof limit === 'number') textarea.maxLength = limit;
        /* The settings of the Mac are read before the recipe is put back:
           they may choose Fast mode, or say that a reused picture keeps
           the default engine instead of the engine of the picture. */
        await state.loadPreferences().catch(() => null);
        if (model.stopped) return;
        /* The service and the engine of now are settled only after the
           settings arrive, so their Fast-mode choice is not defaulted first. */
        selectDefaults();
        if (model.stopped) return;
        applyRecipeOptions();
        if (model.stopped) return;
        /* The LoRAs of the service and the engine of now. The recipe may
           have named another engine: the Mac is asked about that one. */
        await syncLoras();
        if (model.stopped) return;
        /* The LoRAs of the recipe are used again when they fit the engine
           of now. */
        applyRecipeLoras();
        paintSummary();
        /* The estimate of this kind of picture, once the engine is known. */
        scheduleEstimate();
        try {
          const presets = await StudioMac.api.get('/api/presets');
          model.presets = ((presets && presets.items) || []).filter(
            (preset) => preset && preset.kind === 'picture'
          );
        } catch (err) {
          StudioMac.router.reportError(err);
        }
        /* The starters of the old studio: they say which of their
           prompts are pictures and which are clips. */
        try {
          const starters = await StudioMac.api.get('/api/starters');
          model.starters = (starters && starters.items) || [];
        } catch (err) {
          model.starters = [];
        }
        if (!model.stopped) paintStarters();
        /* The libraries are read before the recipe is put back, so that a
           library picture finds its own slot again. */
        await Promise.all(KINDS.map((entry) =>
          StudioMac.api.get('/api/assets?kind=' + encodeURIComponent(entry.kind)).then((body) => {
            model.libraries[entry.kind] = (body && body.items) || [];
          }, () => { model.libraries[entry.kind] = []; })));
        applyRecipeAssets();
        restoreAssetDescriptors();
        trimReferences();
        paintKindSummaries();
        /* The Agent panel may read the screen now: the settings of the
           Mac, the preferences, the prompts and the libraries are in. */
        readyResolve();
        /* Picks from Libraries: show each slot open, then build the prompt. */
        const picked = [];
        if (pickedCharacters().length) picked.push('character');
        ['pose', 'outfit', 'location'].forEach((kind) => {
          if (model.selection[kind]) picked.push(kind);
        });
        if (picked.length) {
          /* A handoff that carries picks opens the slots it filled. A
             restored draft does not: the sections start as the operator
             left them. */
          if (handoff) {
            picked.forEach((kind) => {
              const step = kindSteps[kind];
              if (!step) return;
              /* The handoff opened the slot: that is not the operator's
                 own choice, and it is not remembered as one. */
              step.node.open = true;
            });
          }
          paintKindSummaries();
          compose();
        }
        if (model.slot) {
          const step = kindSteps[model.slot];
          if (step) {
            step.node.open = true;
            const choose = step.body.querySelectorAll('.row .ds-btn')[0];
            if (choose) choose.focus();
          }
        }
        /* The picture this screen had in hand is found again. */
        await resumeWork();
      }, (err) => {
        /* The Agent panel waits for the first loads, but not for ever. */
        readyResolve();
        composeStatus.textContent = StudioMac.api.messageOf(err);
        StudioMac.router.reportError(err);
      });

      /* ---- the agent seam ---- */

      /* The Agent panel works this screen through the seam: it asks the
         screen what it holds, changes it the way a tap would, and makes
         the picture only when it is told to. */

      /* The nodes the Agent panel may point at: the field of the words,
         the row of the chips, the card of a pick. They are marked when
         the screen paints, and the mark is nothing but a name. */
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

      /* The answer of a change that went through: the screen as it is
         now, after the repaint. */
      function agentChanged(extra) {
        return Object.assign({ok: true, state: agentReadState()}, extra || {});
      }

      /* The answer of a change that was refused. */
      function agentRefused(error) {
        return {ok: false, error: error, state: agentReadState()};
      }

      /* The screen as it is now: what it holds, and what is still missing
         before the picture may be made. */
      function agentReadState() {
        const missing = agentMissing();
        const spec = state.connector(model.options.connectorId);
        const engine = currentEngine();
        return {
          route: '#create',
          mode: model.selection.mode,
          modes: [{id: 'picture', label: 'Picture', hint: 'A new picture from words, with library picks'}],
          controls: agentControls(),
          inputs: agentInputs(),
          missing: missing,
          ready: !missing.length,
          summary: {
            service: spec ? (spec.label || spec.id) : '',
            engine: engine ? state.engineLabel(engine) : '',
            estimate: agentEstimateText()
          }
        };
      }

      /* The controls of this screen: the ones the operator chooses here,
         and no more. The LoRAs, the Advisor and the consent are not
         among them. */
      function agentControls() {
        const controls = {};

        /* The words of the picture: the box the operator types in. */
        controls.words = {
          label: 'Prompt',
          kind: 'text',
          value: model.prompt || ''
        };

        /* Where the picture may run: the same services the sheet offers. */
        const services = eligibleConnectors().map((item) => ({
          id: item.id,
          label: item.label || item.id
        }));
        if (services.length) {
          controls.service = {
            label: 'Runs on',
            kind: 'choice',
            value: model.options.connectorId || '',
            choices: services
          };
        }

        /* The engine that draws the picture. */
        const spec = state.connector(model.options.connectorId);
        const engines = pictureEngines(spec, model.capability);
        if (engines.length) {
          controls.quality = {
            label: 'Engine',
            kind: 'choice',
            value: model.options.engineId || '',
            choices: engines.map((engine) => ({
              id: engine.id,
              label: state.engineLabel(engine)
            }))
          };
        }

        /* The size of the picture: the sizes the engine of now offers. */
        const sizes = agentSizes();
        if (sizes.length) {
          controls.size = {
            label: 'Size',
            kind: 'choice',
            value: agentSizeValue(),
            choices: sizes
          };
        }

        /* The starter chips of the screen. */
        const starters = agentStarters();
        if (starters.length) {
          controls.starter = {
            label: 'Start with a prompt',
            kind: 'choice',
            value: model.selection.starter || '',
            choices: starters
          };
        }
        return controls;
      }

      /* The sizes the engine of now offers: the same list the picker of
         the sheet shows. */
      function agentSizes() {
        const engine = currentEngine();
        const choices = [];
        ui.engineSizes(engine).forEach((size) => {
          if (!size || !size.width || !size.height) return;
          choices.push({
            id: String(size.width) + 'x' + String(size.height),
            label: agentSizeLabel(engine, size)
          });
        });
        /* An edit may follow its first picture instead of taking a size
           of its own: the picker offers that too. */
        if (model.capability === 'edit') {
          choices.push({id: 'match', label: 'Match first picture'});
        }
        return choices;
      }

      /* The name of a size as the picker shows it: the shape of the
         table, and the pixels of the size. */
      function agentSizeLabel(engine, size) {
        const table = engine && engine.size_table;
        const shapes = (table && Array.isArray(table.shapes)) ? table.shapes : [];
        const shape = shapes.filter((item) => item && item.id === size.shape)[0];
        const name = (shape && shape.label) || '';
        const pixels = size.width + ' × ' + size.height;
        return name ? name + ' ' + pixels : pixels;
      }

      /* The size of the picture as it is now: the pixels, or the picture
         it follows. */
      function agentSizeValue() {
        if (model.capability === 'edit' && model.options.editSize === 'match') {
          return 'match';
        }
        if (!model.options.width || !model.options.height) return '';
        return String(model.options.width) + 'x' + String(model.options.height);
      }

      /* The starter chips of the screen, as they are shown: the prompts
         of the library and the pictures of the old studio. */
      function agentStarters() {
        const shown = model.presets.filter((preset) =>
          preset && preset.show_chip !== false);
        const ordinary = shown.filter((preset) =>
          starterKind(preset) !== 'video' && !isOldStudioPicture(preset));
        const oldStudio = shown.filter((preset) => isOldStudioPicture(preset));
        return ordinary.slice(0, 6).concat(oldStudio).map((preset) => ({
          id: presetIdOf(preset),
          label: starterName(preset) || 'Prompt'
        }));
      }

      /* The pictures this screen holds: the picks of the libraries, the
         picture of the gallery the edit starts from, and the extra
         pictures of the request. */
      function agentInputs() {
        const inputs = {};
        const placeholderItems = (slot) => model.recipePlaceholders
          .filter((item) => item.slot === slot)
          .map((item) => {
            const number = String(item.from_card || '').replace(/^card-/, '');
            return {job_id: null, label: 'From card ' + number + ' · ' +
              (item.label || 'Card ' + number)};
          });
        inputs.character = {
          label: 'Character',
          media: 'picture',
          required: false,
          max: maxReferences(),
          items: pickedCharacters().map((entry) => {
            const descriptor = model.assets[entry.id] || {};
            return {job_id: null, label: descriptor.name || 'Character'};
          }).concat(placeholderItems('character'))
        };
        ['pose', 'outfit', 'location'].forEach((kind) => {
          const id = model.selection[kind];
          const descriptor = id ? model.assets[id] : null;
          const label = (KINDS.filter((entry) => entry.kind === kind)[0] || {}).label ||
            kind;
          inputs[kind] = {
            label: label,
            media: 'picture',
            required: false,
            max: 1,
            items: (descriptor ? [{job_id: null, label: descriptor.name || label}] : [])
              .concat(placeholderItems(kind))
          };
        });
        /* The picture of the gallery the edit starts from. */
        inputs.picture = {
          label: 'Starting from this picture',
          media: 'picture',
          required: false,
          max: 1,
          items: ((model.source && model.source.jobId)
            ? [{job_id: model.source.jobId, label: 'picture'}]
            : []).concat(placeholderItems('source'))
        };
        /* The extra pictures of the request. */
        inputs.reference = {
          label: 'Reference pictures',
          media: 'picture',
          required: false,
          max: maxReferences(),
          items: model.extras.map((extra) => ({
            job_id: extra.from === 'gallery' ? extra.id : null,
            label: extra.name || 'Picture'
          })).concat(placeholderItems('extra'))
        };
        return inputs;
      }

      /* The reasons the picture cannot be made yet, in the words the
         screen shows: the same checks the Make button makes, without
         sending anything. */
      function agentMissing() {
        const reasons = [];
        syncCapability();
        const spec = state.connector(model.options.connectorId);
        if (!spec) {
          /* The screen settles the service before it makes anything: what
             it cannot settle is what is missing. */
          if (!eligibleConnectors().length) {
            reasons.push('No connector can run this right now.');
            return reasons;
          }
        }
        /* A LoRA that does not fit the engine of now is put back before
           the picture is made. */
        const lora = agentForeignLora();
        if (lora) reasons.push(lora);
        if (!model.prompt.trim()) {
          reasons.push('Write a prompt first.');
        }
        const wanted = pickedCharacters().length +
          ['pose', 'outfit', 'location'].filter((kind) => model.selection[kind]).length +
          model.extras.length +
          (model.source && model.source.jobId ? 1 : 0);
        if (wanted > maxReferences()) {
          reasons.push(referenceLimitText());
        }
        return reasons;
      }

      /* The LoRA that does not fit the engine of now, said the way the
         screen says it. Nothing is put back here. */
      function agentForeignLora() {
        const list = chosenLoras();
        if (!list.length) return '';
        const loaded = lorasReady() ? lorasOf() : null;
        if (!loaded) return '';
        return state.dropForeignLoras(list, loaded).said;
      }

      /* How long the picture takes, as the line above the bar says it. A
         wait that is not known yet is nothing to say. */
      function agentEstimateText() {
        const wait = waitText();
        if (!wait || wait === 'estimating…' || wait === 'unknown') return '';
        return wait;
      }

      /* The mode of this screen: there is one, and it is the picture. */
      function agentSetMode(id) {
        const key = String(id === undefined || id === null ? '' : id);
        if (key !== 'picture' || model.selection.mode !== 'picture') {
          return Promise.resolve(agentRefused('No such mode.'));
        }
        return Promise.resolve(agentChanged());
      }

      /* A control of this screen, set the way the screen sets it. */
      function agentSetControl(name, value) {
        const controls = agentControls();
        const control = controls[name];
        if (!control) return Promise.resolve(agentRefused('No such control.'));

        /* The words of the operator: the box itself. */
        if (name === 'words') {
          const words = String(value === undefined || value === null ? '' : value);
          model.prompt = words;
          model.manual = true;
          model.pending = false;
          textarea.value = words;
          paintComposeStatus();
          saveDraft();
          return Promise.resolve(agentChanged());
        }

        /* Where the picture runs. */
        if (name === 'service') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(agentRefused('No such control.'));
          model.options.connectorId = found.id;
          model.options.engineId = null;
          model.options.width = null;
          model.options.height = null;
          model.options.custom = false;
          model.options.speedLora = null;
          /* The engine and the size of the new service are settled the
             way the sheet settles them. */
          selectDefaults();
          options.refresh();
          paintSummary();
          scheduleEstimate();
          saveDraft();
          return Promise.resolve(agentChanged());
        }

        /* The engine that draws it. */
        if (name === 'quality') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(agentRefused('No such control.'));
          pickEngine(found.id);
          return Promise.resolve(agentChanged());
        }

        /* The size of the picture. */
        if (name === 'size') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(agentRefused('No such control.'));
          if (!agentChangeSize(found.id)) {
            return Promise.resolve(agentRefused('No such control.'));
          }
          return Promise.resolve(agentChanged());
        }

        /* One of the starter chips. */
        if (name === 'starter') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(agentRefused('No such control.'));
          const preset = model.presets.filter(
            (item) => presetIdOf(item) === found.id)[0];
          if (!preset) return Promise.resolve(agentRefused('No such control.'));
          useStarter(preset);
          return Promise.resolve(agentChanged());
        }

        return Promise.resolve(agentRefused('No such control.'));
      }

      /* The size of the picture, the way the picker of the sheet sets
         it. */
      function agentChangeSize(id) {
        if (id === 'match') {
          const now = sizeChoice();
          applySizeChoice({
            mode: 'match',
            shape: now.shape,
            tier: now.tier,
            width: now.width,
            height: now.height
          });
          model.options.editSize = 'match';
        } else {
          const size = ui.engineSizes(currentEngine()).filter((item) =>
            item && String(item.width) + 'x' + String(item.height) === id)[0];
          if (!size) return false;
          applySizeChoice({
            mode: 'shape',
            shape: size.shape || model.options.shape,
            tier: size.tier || model.options.tier,
            width: size.width,
            height: size.height
          });
          model.options.editSize = 'set';
        }
        options.refresh();
        paintSummary();
        scheduleEstimate();
        saveDraft();
        return true;
      }

      /* A picture of the operator's library: it goes into its slot, the
         way the picker of that slot puts it there. */
      function agentPickInput(role, item) {
        const key = String(role === undefined || role === null ? '' : role);
        const library = (item && item.source === 'library') ? item : null;

        if (key === 'character') {
          if (!library || !library.id) {
            return Promise.resolve(agentRefused('That is not a library item.'));
          }
          if (String(library.kind || '') !== 'character') {
            return Promise.resolve(agentRefused('That is not a character.'));
          }
          return Promise.resolve(agentPickCharacter(library));
        }

        if (key === 'pose' || key === 'outfit' || key === 'location') {
          if (!library || !library.id) {
            return Promise.resolve(agentRefused('That is not a library item.'));
          }
          if (String(library.kind || '') !== key) {
            return Promise.resolve(agentRefused('That is not a ' + key + '.'));
          }
          return Promise.resolve(agentPickKind(key, library));
        }

        if (key === 'picture' || key === 'reference') {
          if (!item || !item.job_id) {
            return Promise.resolve(agentRefused('No such role.'));
          }
          if (String(item.media_type || '') !== 'image') {
            return Promise.resolve(agentRefused('That is not a picture.'));
          }
          return Promise.resolve(key === 'picture'
            ? agentPickSource(item.job_id)
            : agentPickExtra(item.job_id));
        }

        return Promise.resolve(agentRefused('No such role.'));
      }

      /* A library picture of a kind: it goes into the slot of that kind,
         the way the picker of the slot puts it there. */
      function agentPickKind(kind, item) {
        const asset = agentAssetOf(kind, item);
        model.selection[kind] = assetIdOf(asset);
        model.assets[assetIdOf(asset)] = descriptorForAsset(asset, kind);
        /* A pose picture and a pose in words are two poses: the words are
           put away, and the line says so. */
        if (kind === 'pose') excludeWordPose();
        trimReferences();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
        return agentChanged();
      }

      /* A character of the library: it goes into the first slot that is
         free, the way the picker of the slot puts it there. */
      function agentPickCharacter(item) {
        const asset = agentAssetOf('character', item);
        const id = assetIdOf(asset);
        const slots = characterSlots().slice();
        /* The character is already in the picture: nothing changes. */
        if (slots.filter((entry) => entry && entry.id === id)[0]) {
          return agentChanged();
        }
        let at = -1;
        for (let index = 0; index < slots.length; index += 1) {
          if (!slots[index] || !slots[index].id) {
            at = index;
            break;
          }
        }
        /* The engine's picture budget is the limit, as for a tap: a pick
           that does not fit is refused, nothing is replaced. */
        if (roomLeft() <= 0) {
          return agentRefused('There is no room for another picture on this engine.');
        }
        if (at < 0) at = slots.length;
        const current = slots[at] || {id: null, expression: null};
        slots[at] = {id: id, expression: current.expression || null};
        setCharacters(slots);
        model.assets[id] = descriptorForAsset(asset, 'character');
        trimReferences();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
        return agentChanged();
      }

      /* The library picture of the operator, as the screen knows it. */
      function agentAssetOf(kind, item) {
        const list = model.libraries[kind] || [];
        const found = list.filter((asset) =>
          assetIdOf(asset) === String(item.id))[0];
        if (found) return found;
        return {asset_id: String(item.id), display_name: String(item.name || '')};
      }

      /* The picture of the gallery the edit starts from. */
      function agentPickSource(jobId) {
        model.source = {jobId: String(jobId)};
        model.sourceUrl = '';
        model.capability = 'edit';
        loadSourceThumbnail();
        paintKindSummaries();
        compose();
        saveDraft();
        return agentChanged();
      }

      /* An extra picture of the request: a picture of the gallery. */
      function agentPickExtra(jobId) {
        addExtra({
          from: 'gallery',
          id: String(jobId),
          name: 'Picture',
          thumb: ''
        });
        trimReferences();
        paintKindSummaries();
        scheduleEstimate();
        compose();
        saveDraft();
        return agentChanged();
      }

      /* A pick of this screen, put away. */
      function agentClearInput(role, index) {
        const key = String(role === undefined || role === null ? '' : role);

        if (key === 'character') {
          if (index === undefined || index === null) {
            setCharacters([]);
            paintKindSummaries();
            scheduleEstimate();
            compose();
            saveDraft();
            return Promise.resolve(agentChanged());
          }
          const at = Number(index);
          const slots = characterSlots().slice();
          let seen = 0;
          let slot = -1;
          for (let number = 0; number < slots.length; number += 1) {
            if (!slots[number] || !slots[number].id) continue;
            if (seen === at) {
              slot = number;
              break;
            }
            seen += 1;
          }
          if (slot < 0) return Promise.resolve(agentRefused('No such input.'));
          removeCharacter(slot);
          return Promise.resolve(agentChanged());
        }

        if (key === 'pose' || key === 'outfit' || key === 'location') {
          if (!model.selection[key]) return Promise.resolve(agentChanged());
          removeKind(key);
          return Promise.resolve(agentChanged());
        }

        if (key === 'picture') {
          if (!model.source) return Promise.resolve(agentChanged());
          removeSource();
          return Promise.resolve(agentChanged());
        }

        if (key === 'reference') {
          if (index === undefined || index === null) {
            removeExtras();
            return Promise.resolve(agentChanged());
          }
          const at = Number(index);
          if (!isFinite(at) || at < 0 || at >= model.extras.length) {
            return Promise.resolve(agentRefused('No such input.'));
          }
          removeExtra(at);
          return Promise.resolve(agentChanged());
        }

        return Promise.resolve(agentRefused('No such role.'));
      }

      /* The screen's own Clear all. */
      function agentClear() {
        startOver();
        return Promise.resolve(agentChanged());
      }

      /* The Make of this screen, as the button does it. */
      function agentMake() {
        return generatePicture().then(() => agentChanged(), () => agentChanged());
      }

      /* The Agent panel points at a control: the row of it is marked for
         a moment, and nothing is changed. */
      function agentHighlight(name) {
        const node = agentNodeOf(name);
        if (!node) return Promise.resolve({ok: false, state: agentReadState()});
        node.classList.add('agent-highlight');
        global.setTimeout(() => {
          node.classList.remove('agent-highlight');
        }, 3000);
        return Promise.resolve({ok: true, state: agentReadState()});
      }

      /* The Agent panel waits for the first loads of this screen before
         it touches anything: the settings of the Mac, the preferences,
         the prompts and the libraries. */
      let readyResolve;
      const ready = new Promise((resolve) => { readyResolve = resolve; });

      /* The nodes of the screen the Agent panel may point at. */
      markAgentNode('words', promptField);
      markAgentNode('starter', starterChips);
      markAgentNode('character', characterSlotsBox);
      markAgentNode('picture', editSection);
      markAgentNode('reference', extraStep.node);
      KINDS.forEach((entry) => {
        if (entry.kind === 'character') return;
        const step = kindSteps[entry.kind];
        if (step) markAgentNode(entry.kind, step.node);
      });

      /* The controller of this screen: what the Agent panel talks to. */
      const controller = {
        ready: ready,
        readState: agentReadState,
        setMode: agentSetMode,
        setControl: agentSetControl,
        pickInput: agentPickInput,
        clearInput: agentClearInput,
        clear: agentClear,
        make: agentMake,
        highlight: agentHighlight,
        loadCard: loadCard,
        exportCard: exportCard
      };
      const unregisterAgent = StudioMac.agentScreens.register('#create', controller);

      return {
        destroy: function () {
          unregisterAgent();
          /* The draft stays: a picture that was made keeps the prompt and
             the picks, until Start fresh puts them away. */
          saveDraft();
          clearWork();
          model.stopped = true;
          estimates.dispose();
          if (wordsSafeTimer) global.clearTimeout(wordsSafeTimer);
          /* The picture options go with the screen. */
          options.close();
        }
      };
    }
  };
})(window);
