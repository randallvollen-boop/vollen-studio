/* Studio Mac — Animate: a short clip is made from words and pictures.

   The clip is made off this Mac: the picture and the words leave, so the
   operator confirms every time, and the cost of the clip is said before
   anything is sent. The gear opens the video options: where it runs,
   which model, how long and how sharp.

   The modes of this screen are the ones a service may do: From words,
   From picture, First + last and Extend are the four that are shown,
   and the rest wait under "More". The words of a mode, the slots it
   takes and its price are all declared by the service that was chosen:
   there is one rule for every service, and no rule per service.

   A mode is shown when a service of this Mac does it, and it is never
   guessed from the media that happens to be attached. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The tool the jobs of this screen carry. */
  const TOOL_ID = 'animate';

  /* Where the choices of the operator are kept. They are kept on this
     device, the way the gallery keeps its favourites: the next clip is
     made the way the last one was. They are only a fallback: when the
     operator has saved defaults of their own in Settings, those are
     used instead and nothing is kept here. */
  const CHOICES_KEY = 'studio-mac-animate-choices';

  /* The choices when the operator has not made any. */
  const DEFAULT_CHOICES = {
    quality: 'lite',
    duration: 4,
    resolution: '480p',
    sound: false
  };

  /* The defaults of a new clip that the operator saved in Settings. They
     are kept on this Mac, so every device starts its next clip the same
     way. Nothing is saved when no service is named: there is then no
     clip to start, and this screen works the way it always has. */
  function savedVideoDefaults(connectorId, engineId) {
    const preferences = state.preferences();
    const saved = (preferences && preferences.video_defaults) || null;
    if (!saved || !saved.connector) return null;
    const chosenConnector = connectorId === undefined ? String(saved.connector) : String(connectorId || '');
    const chosenEngine = engineId === undefined ? String(saved.engine || '') : String(engineId || '');
    const key = chosenConnector + ':' + chosenEngine;
    const engine = (saved.per_engine && saved.per_engine[key]) || {};
    const isDefault = chosenConnector === String(saved.connector) && chosenEngine === String(saved.engine || '');
    return {
      connectorId: chosenConnector,
      engine: chosenEngine,
      modelId: saved.quality ? String(saved.quality) : '',
      mode: saved.mode === 'i2v' ? 'i2v' : 't2v',
      duration: typeof engine.duration === 'number' ? engine.duration :
        (isDefault && typeof saved.duration === 'number' ? saved.duration : null),
      resolution: engine.resolution ? String(engine.resolution) :
        (isDefault && saved.resolution ? String(saved.resolution) : ''),
      sound: typeof engine.sound === 'boolean' ? engine.sound : (isDefault && saved.sound === true)
    };
  }

  /* The service the operator saved for a screen, when they saved one in
     Settings. A service that is switched off keeps its place in the
     memory: the screen asks the Mac what is on offer and puts another
     choice in its place. */
  function savedRunOn(screen) {
    const preferences = state.preferences();
    const saved = (preferences && preferences.run_on_by_screen) || null;
    const id = saved ? saved[screen] : null;
    return id ? String(id) : null;
  }

  /* The modes of this screen, in the order they are shown. The four
     primary ones are in the row; the rest wait under "More", grouped
     by what they do to a clip. A mode is shown when a service of this
     Mac publishes it. */
  const MODES = [
    {id: 't2v', label: 'From words', group: 'primary'},
    {id: 'i2v', label: 'From picture', group: 'primary'},
    {id: 'first_last', label: 'First + last', group: 'primary'},
    {id: 'extend', label: 'Extend', group: 'primary'},
    {id: 'refs', label: 'Same character', group: 'make'},
    {id: 'restyle', group: 'change'},
    {id: 'replace', group: 'change'},
    {id: 'motion_ref', group: 'change'},
    {id: 'upscale', label: 'Upscale clip', group: 'finish'},
    {id: 'audio', label: 'Sound', group: 'finish'},
    {id: 'join', label: 'Join', group: 'finish'}
  ];

  /* The big choices of Edit video. Each one is a way of changing
     a clip and not a mode of its own: the mode and the engine behind
     it are the ones a service publishes, and the choice says only
     which of them the operator wants.

     An engine that belongs to no choice yet is kept: it waits under
     the choice that takes what is left of its way of doing it. The
     names are the ones the operator reads for the engines of this Mac; an
     engine that is not named here keeps the name its own service gives
     it, with the service that makes it. The page never names a provider
     or a model of a service: the server says them. */
  const EDIT_CHOICES = [
    {
      id: 'character_swap',
      label: 'Character swap',
      hint: 'Puts the person of your picture into the clip.',
      mode: 'replace',
      /* Every other engine of a swap waits here: a service that is
         added later keeps its place. */
      rest: true
    },
    {
      id: 'words_change',
      label: 'Change with words',
      hint: 'Tell it what to change: the rest of the clip stays.',
      /* The Grok edit changes a clip by words, and it is a restyle
         there: the words say what should change, and the rest of the
         clip stays. */
      mode: 'restyle',
      engine: 'standard',
      names: {
        standard: 'Grok edit'
      }
    }
  ];

  /* One line under the row of the modes: what the chosen mode does. */
  const MODE_HINTS = {
    t2v: 'The words are the whole of the clip.',
    i2v: 'The picture is the first frame of the clip.',
    first_last: 'The two pictures are the first and the last frame.',
    extend: 'The clip carries on where it stops.',
    restyle: 'Tell it what to change: the rest of the clip stays.',
    replace: 'Keeps your clip and puts the person of your picture in it.',
    motion_ref: 'Your picture does the moves of the clip, in its own scene.',
    refs: 'Same character keeps one person the same in every shot.',
    upscale: 'Upscale makes the clip bigger.',
    audio: 'Sound adds a soundtrack of its own to the clip.',
    join: 'Join puts the clips one after the other, as one clip.'
  };

  /* The label of the words box. The words of a mode say what they are
     for: a restyle changes a clip, an extend says what happens next. */
  const WORDS_LABELS = {
    restyle: 'What changes',
    extend: 'What happens next'
  };

  /* The modes whose length is the length of the clip they were given.
     The gear says so, and it offers a way to trim the clip. A service
     that says how long its clips are chooses the length itself, so the
     mode alone does not settle it. */
  const SOURCE_LENGTH_MODES = ['motion_ref', 'replace', 'restyle', 'upscale'];

  /* A box of words grows with the words: three rows to begin with, as
     many as the text needs, and twenty at most.  A longer text scrolls
     inside the box. */
  const GROW_MIN_ROWS = 3;
  const GROW_MAX_ROWS = 20;

  /* The name an H3 prompt gives to the words of the clip. */
  const H3_PART_WORDS = 'integrated_multimodal_description';

  /* Whether a text is a prompt of H3: it says which part is which. */
  function isH3Prompt(text) {
    const body = String(text || '');
    if (!body) return false;
    return body.toLowerCase().indexOf(H3_PART_WORDS + ':') >= 0;
  }

  /* The rows a box of words needs: as many as the words take, three at
     least and twenty at most.  The browser knows how tall the words
     are; the count of lines is the answer when it does not. */
  function growBox(box) {
    if (!box) return;
    const text = String(box.value || '');
    let lines = text.split('\n').length;
    const height = Number(box.scrollHeight);
    const one = Number(box.clientHeight);
    const rows = Number(box.rows);
    if (isFinite(height) && height > 0 && isFinite(one) && one > 0 && rows > 0) {
      lines = Math.max(lines, Math.ceil(height / (one / rows)));
    }
    const wanted = Math.max(GROW_MIN_ROWS, Math.min(GROW_MAX_ROWS, lines));
    if (box.rows !== wanted) box.rows = wanted;
  }

  /* The count of a box of words: how many there are, and how many there
     may be.  It is only said when the words are near the limit, so that
     the screen stays quiet until it matters. */
  function countNode(testid) {
    const node = ui.el('div', 'field-hint');
    node.setAttribute('data-testid', testid);
    node.hidden = true;
    return node;
  }

  function showCount(node, count, limit) {
    if (!node) return;
    if (!(count > limit * 0.8)) {
      node.hidden = true;
      node.textContent = '';
      node.style.color = '';
      return;
    }
    node.hidden = false;
    node.textContent = withCommas(count) + ' / ' + withCommas(limit);
    node.style.color = count > limit ? 'var(--studio-status-danger)' : '';
  }

  /* A number the way it is read: 5,210 and not 5210. */
  function withCommas(value) {
    return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }

  /* The example words of a mode: a mode that changes a clip says the
     kind of words it wants. */
  const WORDS_PLACEHOLDERS = {
    restyle: 'Hand-drawn 2D anime: flat cel shading, clean ink outlines, bright flat colours.'
  };

  /* The words of a slot. The role of a slot says what the input is
     for; this says it the way the operator reads it. */
  const ROLE_LABELS = {
    start_frame: 'Start frame',
    end_frame: 'End frame',
    source_video: 'The clip',
    motion_video: 'Motion clip',
    reference_image: 'Reference picture',
    reference_images: 'Reference pictures',
    audio: 'Sound'
  };

  /* The same slot, said in a sentence: what the operator is asked to
     add. */
  const ROLE_REASONS = {
    start_frame: 'the first picture',
    end_frame: 'the last picture',
    source_video: 'the clip',
    motion_video: 'the motion clip',
    reference_image: 'a reference picture',
    reference_images: 'the reference pictures',
    audio: 'a sound'
  };

  /* The voices of a model: the voices it speaks with, and how many of
     them it takes at once. A model that names no voice has no voice
     group at all: the group is hidden, not empty. */
  /* The saved prompts that show as chips: a prompt the operator turned
     off stays in the library and in the Manage sheet. */
  function shownPresets(list) {
    return (Array.isArray(list) ? list : []).filter((item) => item && item.show_chip !== false);
  }

  /* The shipped starters that show as chips: a hidden one is named in
     the preferences and stays in the Manage sheet. */
  function shownStarters(list, hidden) {
    const names = Array.isArray(hidden) ? hidden : [];
    return (Array.isArray(list) ? list : []).filter((item) => item && names.indexOf(item.name) < 0);
  }

  /* The hidden starter names after one is hidden or shown again. */
  function toggledNames(hidden, name, hide) {
    const rest = (Array.isArray(hidden) ? hidden : []).filter((item) => item !== name);
    return hide ? rest.concat([name]) : rest;
  }

  function hiddenStarterNames() {
    const preferences = state.preferences();
    return preferences && Array.isArray(preferences.hidden_starters)
      ? preferences.hidden_starters
      : [];
  }

  function voiceGroup(declared) {
    if (!declared || !Array.isArray(declared.voices)) return null;
    const names = declared.voices
      .map((voice) => String(voice || ''))
      .filter((voice) => voice);
    if (!names.length) return null;
    const limit = Number(declared.max_voices);
    const max = Number.isSafeInteger(limit) && limit > 0 ? limit : 0;
    return {
      voices: names.map((voice) => ({
        id: voice,
        label: voice.charAt(0).toUpperCase() + voice.slice(1)
      })),
      max: max
    };
  }

  /* A voice is taken or put back. The words say which voice is which:
     the tag of a voice is its place in the chosen ones, counted from
     zero. */
  function withVoice(chosen, voice, limit) {
    const list = Array.isArray(chosen) ? chosen.slice() : [];
    const at = list.indexOf(voice);
    if (at >= 0) {
      list.splice(at, 1);
      return {voices: list, added: -1, removed: at, full: false};
    }
    const max = Number.isSafeInteger(limit) && limit > 0 ? limit : 0;
    if (list.length >= max) {
      return {voices: list, added: -1, full: true};
    }
    return {voices: list.concat([voice]), added: list.length, full: false};
  }

  /* The words name the voice that is used: a voice the words do not
     name yet is named. The tag of a voice is its place in the chosen
     ones, counted from zero. */
  function withVoiceClause(text, index) {
    const tag = '<AUDIO_' + index + '>';
    const clean = String(text || '').trim();
    if (clean.indexOf(tag) >= 0) return clean;
    const clause = ' speaking with the voice from ' + tag;
    return clean ? clean + clause : clause.trim();
  }

  /* A voice was put back: its clause leaves the words, and the voices
     after it move up one place, so their tags move up with them. */
  function withoutVoiceClause(text, index) {
    const clause = ' speaking with the voice from <AUDIO_' + index + '>';
    let clean = String(text || '').split(clause).join('');
    clean = clean.split('speaking with the voice from <AUDIO_' + index + '>').join('');
    return clean.replace(/<AUDIO_(\d+)>/g, (whole, number) => {
      const place = Number(number);
      return place > index ? '<AUDIO_' + (place - 1) + '>' : whole;
    }).trim();
  }

  /* A tag of a provider that counts from zero: the first picture is
     <IMAGE_0> and the first voice is <AUDIO_0>. */
  function zeroTag(kind) {
    return function (whole, number) {
      const index = Number(number) - 1;
      if (index < 0) return whole;
      return '<' + kind + '_' + index + '>';
    };
  }

  /* The words of a starter, in the way the chosen model wants media
     named in them. */
  function wordsInStyle(text, style) {
    const words = String(text || '');
    if (style === 'zero_tags') {
      return words
        .replace(/@image(\d+)/gi, zeroTag('IMAGE'))
        .replace(/@audio(\d+)/gi, zeroTag('AUDIO'));
    }
    if (style !== 'angle_brackets' && style !== 'picture_brackets') {
      return words;
    }
    const picture = style === 'picture_brackets' ? 'Picture' : 'Image';
    return words
      .replace(/@image(\d+)/gi, '<' + picture + ' $1>')
      .replace(/@video(\d+)/gi, '<Video $1>')
      .replace(/@audio(\d+)/gi, '<Audio $1>');
  }

  /* The camera moves: a clause that is added to the words when it is
     picked. They wait folded: most clips do not need one. */
  const CAMERA_MOVES = [
    {id: 'static', label: 'Static', clause: 'The camera holds still.'},
    {id: 'tracking', label: 'Tracking', clause: 'The camera tracks the subject.'},
    {id: 'push_in', label: 'Push In', clause: 'The camera slowly pushes in.'},
    {id: 'push_out', label: 'Push Out', clause: 'The camera slowly pulls back.'},
    {id: 'pan_left', label: 'Pan Left', clause: 'The camera pans left.'},
    {id: 'pan_right', label: 'Pan Right', clause: 'The camera pans right.'},
    {id: 'tilt_up', label: 'Tilt Up', clause: 'The camera tilts up.'},
    {id: 'tilt_down', label: 'Tilt Down', clause: 'The camera tilts down.'},
    {id: 'arc', label: 'Arc', clause: 'The camera arcs around the subject.'},
    {id: 'handheld', label: 'Handheld', clause: 'Handheld camera, natural sway.'}
  ];

  /* The choices of this browser: the last ones, so that the next clip is
     made the way the last one was. They are only kept when the operator
     has saved no defaults of their own. */
  function readChoices() {
    try {
      const raw = global.localStorage.getItem(CHOICES_KEY);
      const parsed = raw ? JSON.parse(raw) : null;
      if (!parsed || typeof parsed !== 'object') {
        return Object.assign({}, DEFAULT_CHOICES);
      }
      return {
        quality: String(parsed.quality || DEFAULT_CHOICES.quality),
        duration: Number(parsed.duration) || DEFAULT_CHOICES.duration,
        resolution: String(parsed.resolution || DEFAULT_CHOICES.resolution),
        sound: parsed.sound === true
      };
    } catch (err) {
      return Object.assign({}, DEFAULT_CHOICES);
    }
  }

  /* The draft of this screen: what was left on it, kept for this
     browser session so that leaving the screen and coming back, or
     trying another mode, loses nothing. Clear all empties it. */
  const DRAFT_FIELDS = ['mode', 'connectorId', 'quality', 'modelId', 'duration',
    'resolution', 'sound', 'voices', 'prompt', 'camera', 'inputs', 'who',
    'spare', 'replaceDescribe', 'box', 'boxFollow', 'boxFind', 'appId', 'appValues',
    'smoothFactor', 'smoothSlow', 'background',
    'cameraAzimuth', 'cameraElevation', 'cameraDistance',
    'spectrum', 'kitchenAttention',
    'longParts', 'longOrientation', 'longRun', 'longStatus', 'longPreviews',
    'longBlended', 'longParentJob', 'longNotice'];

  function readDraft(key) {
    try {
      const raw = global.sessionStorage.getItem(key);
      const parsed = raw ? JSON.parse(raw) : null;
      return parsed && typeof parsed === 'object' ? parsed : null;
    } catch (err) {
      return null;
    }
  }

  function writeDraft(key, model) {
    if (model && model.recipeEdit) return;
    try {
      const draft = {};
      DRAFT_FIELDS.forEach((key) => { draft[key] = model[key]; });
      global.sessionStorage.setItem(key, JSON.stringify(draft));
    } catch (err) {
      /* private mode: the draft is for this visit only */
    }
  }

  function clearDraft(key) {
    try {
      global.sessionStorage.removeItem(key);
    } catch (err) {
      /* nothing was kept */
    }
  }

  function writeChoices(choices) {
    try {
      global.localStorage.setItem(CHOICES_KEY, JSON.stringify(choices));
    } catch (err) {
      /* private mode: the choices are for this visit only */
    }
  }

  /* The name of a role, in words. */
  function roleLabel(role) {
    const known = ROLE_LABELS[String(role || '')];
    if (known) return known;
    const text = String(role || '').replace(/_/g, ' ');
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : 'Input';
  }

  /* Two screens share this code: Animate makes a new clip, Edit video
     changes a clip you have. Each shows its own modes and keeps its own
     draft. */
  const VIDEO_SCREENS = {
    make: {
      title: 'Animate',
      subtitle: 'Make a short clip from words or pictures.',
      modes: ['t2v', 'i2v', 'first_last', 'refs'],
      draftKey: 'studio-mac-animate-draft',
      dataScreen: 'animate'
    },
    edit: {
      title: 'Edit video',
      subtitle: 'Change a clip you have: swap a character, tell it what to change, or give a picture the moves of the clip.',
      modes: ['replace', 'restyle', 'motion_ref', 'extend', 'upscale', 'audio', 'join'],
      draftKey: 'studio-mac-edit-video-draft',
      dataScreen: 'edit-video'
    }
  };

  /* The Advisor button stays hidden until the Mac has said it is on. */
  function advisorOn(preferences) {
    const stored = (preferences && preferences.advisor) || null;
    return !!stored && stored.enabled !== false;
  }

  /* One clip that did not finish: the reason, and the details of the
     job when there is one. A failure before the job was made has no
     job of its own, and says nothing more. */
  function failureNote(item) {
    const note = ui.el('div', 'field-hint');
    note.appendChild(ui.el('span', '', (item && item.reason) || ''));
    if (item && item.jobId) {
      note.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm',
        'Job details', () => {
          StudioMac.jobDetail.open(item.jobId);
        }, {testid: 'animate-failure-details'}));
    }
    return note;
  }

  /* ---- the services and the engines ------------------------------------ */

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

  /* The engines of one service for one mode: the mode is asked for by
     name, so a service of another mode is not. */
  function enginesOfMode(spec, modeId) {
    const capability = capabilityOf(spec, modeId);
    if (!capability || !Array.isArray(capability.engines)) return [];
    return capability.engines;
  }

  /* The services that may do one mode: the ones that are on and
     configured, and that publish it. */
  function connectorsOfMode(modeId, connectors) {
    return (connectors || []).filter((connector) => connector &&
      connector.state === 'active' && connector.configured === true &&
      connector.kind !== 'browser' &&
      capabilityOf(connector, modeId));
  }

  /* The services that may do one mode of a clip: the ones that are on and
     configured, and that publish it. The upscaler of the browser is the
     one tool of the browser that may make a clip bigger. */
  function modeConnectorsOf(modeId, connectors) {
    return (connectors || []).filter((connector) => connector &&
      connector.state === 'active' && connector.configured === true &&
      (connector.kind !== 'browser' || modeId === 'upscale') &&
      capabilityOf(connector, modeId));
  }

  /* Whether a service runs in the cloud: its clips leave the Mac and it
     is paid for. A service of the operator's own is not the cloud, and
     it costs nothing. */
  function isCloud(connector) {
    return !!connector && connector.kind === 'api' &&
      connector.privacy_class === 'offbox_media';
  }

  /* Whether an engine can run now: the service says when it cannot, and
     why. */
  function usable(engine) {
    return !!engine && engine.proven !== false;
  }

  /* The choice an engine belongs to: the one that opens with it, the one
     that claims it, or the one that takes what is left of that way of
     doing it. */
  function ownerOfEngine(modeId, engineId) {
    const choices = EDIT_CHOICES.filter((choice) => choice.mode === modeId);
    for (const choice of choices) {
      if (choice.engine === engineId || choice.quality === engineId) return choice;
    }
    for (const choice of choices) {
      if ((choice.claims || []).indexOf(engineId) >= 0) return choice;
    }
    for (const choice of choices) {
      if (choice.rest) return choice;
    }
    return null;
  }

  /* The name of an engine, as the operator reads it. */
  function choiceName(choice, engine, connector) {
    const known = (choice.names || {})[engine.id];
    if (known) return known;
    const own = String(engine.flavor || engine.label || engine.id);
    if (isCloud(connector)) return own + ' · ' + (connector.label || connector.id);
    return own;
  }

  /* The engines of one choice: the one it opens with, the one that is the
     same thing made better, and every other engine of the same way of
     doing it that a service of this Mac has. */
  function choiceEngines(choice, world) {
    const connectors = worldConnectors(world);
    const members = [];
    const seen = {};
    const add = (mode, engine, connector, name) => {
      /* Two services may have an engine of the same name: the service is
         part of what is chosen. */
      const key = mode + '|' + connector.id + '|' + engine.id;
      if (seen[key]) return;
      seen[key] = true;
      members.push({
        mode: mode,
        engineId: engine.id,
        connectorId: connector.id,
        connector: connector,
        engine: engine,
        label: name,
        cloud: isCloud(connector),
        quality: engine.id === choice.quality,
        usable: usable(engine)
      });
    };
    connectorsOfMode(choice.mode, connectors).forEach((connector) => {
      enginesOfMode(connector, choice.mode).forEach((engine) => {
        if (ownerOfEngine(choice.mode, engine.id) !== choice) return;
        add(choice.mode, engine, connector, choiceName(choice, engine, connector));
      });
    });
    /* The engines the choice names that are made another way: the Grok
       edit of the words. It is made by the xAI service, and only by it. */
    (choice.also || []).forEach((entry) => {
      const connector = connectorsOfMode(entry.mode, connectors).filter((item) =>
        (!entry.connector || item.id === entry.connector) &&
        enginesOfMode(item, entry.mode).some(
          (engine) => engine.id === entry.engine))[0];
      if (!connector) return;
      const engine = enginesOfMode(connector, entry.mode).filter(
        (item) => item.id === entry.engine)[0];
      add(entry.mode, engine, connector, entry.label);
    });
    /* Two services may have an engine of the same name: each one is told
       apart by the service that makes it. */
    const counts = {};
    members.forEach((member) => {
      counts[member.label] = (counts[member.label] || 0) + 1;
    });
    const same = {};
    members.forEach((member) => {
      const key = member.connectorId + '|' + member.label;
      same[key] = (same[key] || 0) + 1;
    });
    members.forEach((member) => {
      if (same[member.connectorId + '|' + member.label] > 1 && member.engine.label) {
        /* Two engines of one service with one flavor: the service's own
           full name for each tells them apart. */
        member.label = String(member.engine.label);
        if (member.cloud) {
          member.label += ' · ' + (member.connector.label || member.connector.id);
        }
      } else if (counts[member.label] > 1) {
        member.label = member.label + ' · ' +
          (member.connector.label || member.connector.id);
      }
    });
    return members;
  }

  /* The restyle engines that the change-with-words choice shows: the Grok
     edit and nothing else. */
  function wordsRestyleMembers(world) {
    const words = EDIT_CHOICES.filter((choice) => choice.id === 'words_change')[0];
    if (!words) return [];
    return choiceEngines(words, world).filter((member) => member.mode === 'restyle');
  }

  /* The modes the choices stand for: they are not chips of their
     own, the choice says what they are. */
  function choiceCoversMode(modeId) {
    return EDIT_CHOICES.some((choice) => choice.mode === modeId);
  }

  /* The engine a main choice opens with.

     A choice that names an engine of its own opens with it. A choice
     that names none takes the first engine that may run, and a service
     of this Mac comes before a paid cloud one. An engine that is named
     by the operator is always taken: this is about what a choice takes
     by itself. */
  function pickForChoice(choiceId, world) {
    const choice = EDIT_CHOICES.filter((item) => item.id === choiceId)[0];
    if (!choice) return null;
    const usableMembers = choiceEngines(choice, worldConnectors(world))
      .filter((member) => member.usable);
    const local = usableMembers.filter((member) => !member.cloud);
    const members = local.length ? local : usableMembers;
    const own = members.find((member) => member.engineId === choice.engine)
      || members.find((member) => member.engineId === choice.quality)
      || members[0];
    return own || null;
  }

  /* ---- the contract of a video screen ---------------------------------- */

  /* The roles a mode is made of: the screen says which ones it knows, and
     the service says how many of them it takes. */
  const MODE_INPUTS = {
    t2v: {required: [], optional: []},
    i2v: {required: ['start_frame'], optional: []},
    first_last: {required: ['start_frame', 'end_frame'], optional: []},
    refs: {required: ['reference_images'], optional: []},
    replace: {required: ['source_video', 'reference_images'], optional: []},
    restyle: {required: ['source_video'], optional: ['reference_image', 'reference_images']},
    motion_ref: {required: ['reference_image', 'motion_video'], optional: []},
    extend: {required: ['source_video'], optional: []},
    upscale: {required: ['source_video'], optional: []},
    audio: {required: [], optional: ['source_video']},
    join: {required: ['source_video'], optional: []}
  };

  function inputsOfMode(modeId) {
    return MODE_INPUTS[modeId] || {required: [], optional: []};
  }

  /* The engines a choice fixes: the one it opens with, and the ones it
     claims. A choice that takes what is left of a way of doing it does
     not fix its engines. */
  function ownedEngines(choice) {
    if (!choice || choice.rest) return [];
    const ids = [];
    if (choice.engine) ids.push(choice.engine);
    (choice.claims || []).forEach((id) => {
      if (ids.indexOf(id) < 0) ids.push(id);
    });
    return ids;
  }

  /* The contract of a video screen: the modes it offers, and the choices
     that stand for some of them.

     A variant that names its engines accepts only those; a variant
     without engines accepts every engine of its capability that no other
     variant owns. */
  function videoContract(kind) {
    const variants = [];
    const screen = VIDEO_SCREENS[kind];
    /* The four big choices of Edit video: they say what the operator wants
       done, and the mode behind each of them. */
    if (kind === 'edit') {
      EDIT_CHOICES.forEach((choice) => {
        const variant = {
          mode: choice.mode,
          choice: choice.id,
          capability: choice.mode,
          inputs: inputsOfMode(choice.mode)
        };
        const owned = ownedEngines(choice);
        if (owned.length) variant.engines = owned;
        variants.push(variant);
        /* The engines a choice names that are made another way: the Grok
           edit of the words. It is a restyle of the cloud, and it is
           made by the xAI service only. */
        (choice.also || []).forEach((entry) => {
          const also = {
            mode: entry.mode,
            choice: choice.id,
            capability: entry.mode,
            inputs: inputsOfMode(entry.mode)
          };
          if (entry.connector) also.only = [entry.connector];
          if (entry.engine) also.engines = [entry.engine];
          variants.push(also);
        });
      });
    }
    /* The modes of the screen. A mode that a choice stands for is not a
       mode of its own. */
    screen.modes.forEach((modeId) => {
      if (kind === 'edit' && choiceCoversMode(modeId)) return;
      variants.push({
        mode: modeId,
        choice: modeId,
        capability: modeId,
        inputs: inputsOfMode(modeId)
      });
    });
    return {variants: variants};
  }

  /* What a video screen would offer right now: the services that may do
     each mode, and the engines they do it with. The engines of a choice
     belong to that choice, and a mode that a choice stands for is not
     offered again. */
  function videoOffers(kind, world) {
    const connectors = worldConnectors(world);
    const screen = VIDEO_SCREENS[kind];
    const list = [];
    const add = (mode, choice, spec, engine) => {
      list.push({
        screen: kind === 'make' ? '#animate' : '#edit-video',
        mode: mode,
        choice: choice,
        connectorId: spec.id,
        capability: mode,
        engineId: engine ? engine.id : null,
        usable: usable(engine)
      });
    };
    if (kind === 'edit') {
      EDIT_CHOICES.forEach((choice) => {
        choiceEngines(choice, connectors).forEach((member) => {
          add(member.mode, choice.id, member.connector, member.engine);
        });
      });
    }
    screen.modes.forEach((modeId) => {
      if (kind === 'edit' && choiceCoversMode(modeId)) return;
      modeConnectorsOf(modeId, connectors).forEach((spec) => {
        enginesOfMode(spec, modeId).forEach((engine) => {
          add(modeId, modeId, spec, engine);
        });
      });
    });
    return list;
  }

  function videoScreen(kind) {
  const SCREEN = VIDEO_SCREENS[kind];
  return {
    title: SCREEN.title,

    /* What this screen is: the modes it offers, and the choices that
       stand for some of them. */
    contract: videoContract(kind),

    /* The services this screen would offer right now, and the engines
       they do it with. */
    offers: function (world) { return videoOffers(kind, world); },

    mount: function (root) {
      const saved = readChoices();
      /* The defaults the operator saved in Settings. They are not known
         yet when this screen is built: the Mac is asked for them below,
         and they are put in place before the first clip is offered. */
      let videoDefaults = null;
      const model = {
        /* The mode of the clip: what the service is asked to do. It is
           chosen here, and never worked out from the media. */
        mode: SCREEN.modes[0],
        /* Where the clip is made. */
        connectorId: '',
        quality: saved.quality,
        /* The model behind the engine. An engine may carry more than one
           model, and this says which one is meant. */
        modelId: '',
        duration: saved.duration,
        resolution: saved.resolution,
        /* Whether the clip is made with a soundtrack of its own. It is
           off until the operator turns it on, and it is remembered. */
        sound: saved.sound,
        /* The voices the clip is spoken with, in the order they were
           chosen. A model that speaks with no voice keeps none. */
        voices: [],
        /* The words: what moves. */
        prompt: '',
        /* The camera move that was added to the words, if one was. */
        camera: '',
        /* Who in the clip a New person replaces, in words. */
        who: '',
        /* Picks a mode had no room for, per role: they come back when a
           mode with more room is chosen again. */
        spare: {},
        /* The inputs of the job: one list per role, in the order they
           were picked. */
        inputs: {},
        /* The starters of the old studio: the prompts that may be used
           at once. They are a help, and the screen works without them. */
        starters: [],
        /* The apps: the ready-made clips, and the one that is chosen with
           the words that filled it. */
        apps: [],
        appId: '',
        appValues: {},
        appQuery: '',
        /* The saved prompts of the library that are for clips. */
        saved: [],
        /* The money: the limit and the estimates, as the Mac published
           them. */
        spend: null,
        stopped: false,
        message: '',
        /* Whether a clip is on its way to the service: the sending flag
           stops a second Make while the first one is being sent. */
        sending: false,
        browserWork: null,
        /* The clips that are being made: one entry for each of them,
           with its own row, its own clock and its own job. */
        jobs: [],
        /* The clips that were made: each one keeps the job it came
           from, and opens in the Gallery by itself. */
        results: [],
        /* The clips that did not finish: they wait folded away at the
           foot of the screen, with the reason of each. */
        failures: [],
        /* Whether the operator has asked for a clip already. A slot that
           is needed says so only after that. */
        asked: false,
        recipeEdit: null,
        /* The time the Mac says this clip edit takes. */
        timeEstimate: null
      };

      /* The estimate of the clip edit has a request lifecycle of its own. */
      const clipEstimates = ui.estimateRequest({
        load: requestEstimate,
        apply: (answer) => { model.timeEstimate = answer; paint(); }
      });

      const recipeHandoff = state.peekHandoff();
      if (recipeHandoff && recipeHandoff.intent === 'recipe-card') {
        state.takeHandoff();
        model.recipeEdit = recipeHandoff;
      }

      /* The route this screen answers for: Animate makes a new clip,
         Edit video changes one. */
      const ROUTE = SCREEN.dataScreen === 'animate' ? '#animate' : '#edit-video';

      const screen = ui.el('section', 'screen video-page');
      screen.setAttribute('data-screen', SCREEN.dataScreen);

      /* One Video screen: Create video and Edit video are two tabs of
         it, and Motion control waits as a third. The route still names
         the tab, so #animate and #edit-video open where they always did. */
      const header = ui.el('header', 'screen-header video-header');
      const titleBox = ui.el('div', 'video-header-title');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Video'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', SCREEN.subtitle));
      header.appendChild(titleBox);
      /* The one gear: the video options, like every other tool. It sits
         with the guide at the right, so that it is never crowded out. */
      const options = ui.optionsPanel({
        title: 'Clip options',
        testid: 'animate-options',
        closeTestid: 'animate-options-close',
        paint: () => paint()
      });
      const headerTools = ui.el('div', 'screen-header-actions video-header-actions');
      /* A phone has no room for the workspace under the form: History is
         a button of the header row that opens it in a sheet. */
      const historyOpen = ui.button('ds-btn ds-btn--secondary ds-btn--sm video-history-open',
        'History', () => openHistorySheet(), {icon: 'history', testid: 'video-history-open'});
      const historyRunning = ui.el('span', 'video-history-running');
      historyRunning.setAttribute('data-testid', 'video-history-running');
      historyRunning.hidden = true;
      historyOpen.appendChild(historyRunning);
      headerTools.appendChild(historyOpen);
      headerTools.appendChild(ui.guideButton('animation'));
      headerTools.appendChild(options.gear);
      header.appendChild(headerTools);
      screen.appendChild(header);

      /* Two columns on a desktop: the form card at the left and the
         workspace (History, How it works) at the right. A phone stacks
         them, the form first. */
      const columns = ui.el('div', 'video-columns');
      const formCard = ui.el('div', 'video-form');
      formCard.setAttribute('data-testid', 'video-form');
      const tabStrip = paintVideoTabs();
      formCard.appendChild(tabStrip);
      const body = ui.el('div', 'animate-body');
      formCard.appendChild(body);
      const motionHost = ui.el('div', 'video-motion-soon');
      motionHost.setAttribute('data-testid', 'video-motion-soon');
      motionHost.hidden = true;
      formCard.appendChild(motionHost);
      columns.appendChild(formCard);
      const workspace = ui.el('aside', 'video-workspace');
      workspace.setAttribute('data-testid', 'video-workspace');
      workspace.setAttribute('aria-label', 'Workspace');
      columns.appendChild(workspace);
      screen.appendChild(columns);

      root.appendChild(screen);

      /* The tabs of the form: the route says which one is on. Motion
         control is shown and says it is coming; it runs nothing. */
      function paintVideoTabs() {
        const strip = ui.el('div', 'tabs video-tabs');
        strip.setAttribute('role', 'tablist');
        strip.setAttribute('data-testid', 'video-tabs');
        const here = SCREEN.dataScreen === 'animate' ? 'create' : 'edit';
        [
          {id: 'create', label: 'Create video', route: '#animate'},
          {id: 'edit', label: 'Edit video', route: '#edit-video'},
          {id: 'motion', label: 'Motion control', soon: true}
        ].forEach((tab) => {
          const node = ui.button('tab', tab.label, () => {
            if (tab.soon) showMotionSoon(true);
            else if (tab.id === here) showMotionSoon(false);
            else StudioMac.router.go(tab.route);
          });
          node.setAttribute('role', 'tab');
          node.setAttribute('data-tab', tab.id);
          node.setAttribute('data-testid', 'video-tab-' + tab.id);
          node.setAttribute('aria-selected', tab.id === here ? 'true' : 'false');
          if (tab.soon) node.appendChild(ui.el('span', 'video-soon-badge', 'Soon'));
          strip.appendChild(node);
        });
        return strip;
      }

      /* Motion control: the tab is there, and it says what it will do.
         Nothing on it may be run. */
      function showMotionSoon(on) {
        const here = SCREEN.dataScreen === 'animate' ? 'create' : 'edit';
        Array.prototype.forEach.call(tabStrip.querySelectorAll('[role="tab"]'), (node) => {
          const id = node.getAttribute('data-tab');
          node.setAttribute('aria-selected', (on ? id === 'motion' : id === here) ? 'true' : 'false');
        });
        body.hidden = on;
        motionHost.hidden = !on;
        ui.clear(motionHost);
        if (!on) return;
        motionHost.appendChild(ui.el('div', 'video-soon-title', 'Coming soon'));
        motionHost.appendChild(ui.el('p', 'field-hint',
          'Motion control will make the person in your picture move the way the person in a clip moves: ' +
          'add a picture and a motion clip, and get your picture acting out that motion.'));
        motionHost.appendChild(ui.el('p', 'field-hint',
          'We are still working on it. Create video and Edit video work today.'));
      }

      /* ---- the modes ---------------------------------------------------- */

      /* The modes a service of this Mac does. A mode that no service
         does any more is not kept: the first one that is left takes its
         place. */
      function availableModes() {
        const enabled = state.connectors().filter(
          (connector) => connector && connector.enabled === true
        );
        return MODES.filter((mode) => SCREEN.modes.indexOf(mode.id) >= 0 && enabled.some(
          (connector) => (connector.kind !== 'browser' || mode.id === 'upscale') &&
            Boolean(state.capability(connector.id, mode.id))
        )).map((mode) => Object.assign({}, mode, {
          label: mode.label || state.jobModeName(mode.id, 'video')
        }));
      }

      function currentMode() {
        const modes = availableModes();
        const found = modes.filter((mode) => mode.id === model.mode)[0];
        return found || modes[0] || null;
      }

      /* The services that may do the mode of the clip. The mode is asked
         for by name: it is never worked out from the media attached. */
      function modeConnectors() {
        const mode = currentMode();
        if (!mode) return [];
        const list = modeConnectorsOf(mode.id, state.connectors());
        /* A card of the browser is not made by the browser. */
        if (!model.recipeEdit) return list;
        return list.filter((connector) => connector.kind !== 'browser');
      }

      function currentConnector() {
        const list = modeConnectors();
        if (!list.length) return null;
        const found = list.filter((item) => item.id === model.connectorId)[0];
        return found || list[0];
      }

      /* The engines of one service for the mode of the clip: the models
         it may make a clip with. */
      function enginesOf(connectorId) {
        const mode = currentMode();
        if (!mode) return [];
        const capability = state.capability(connectorId, mode.id);
        if (!capability || !Array.isArray(capability.engines)) return [];
        return capability.engines;
      }

      /* The choices a service of this Mac can offer. */
      function availableChoices() {
        return EDIT_CHOICES.filter((choice) => choiceEngines(choice).length);
      }

      /* Whether a member of a choice is the one of now: the service,
         the mode and the engine are all named. */
      function isCurrentMember(member) {
        return member.mode === model.mode &&
          member.connectorId === model.connectorId &&
          member.engineId === model.quality;
      }

      /* The choice that is on: the one whose service, mode and engine
         are the ones of now. */
      function currentChoice() {
        return shownChoice() || ownCurrentChoice();
      }

      function ownCurrentChoice() {
        for (const choice of EDIT_CHOICES) {
          const found = choiceEngines(choice).filter(isCurrentMember)[0];
          if (found) return choice;
        }
        return null;
      }

      /* The kind a chip showed last when no engine of it could be taken:
         it is only shown, the draft is not moved by it. */
      function shownChoice() {
        const id = String(model.shownChoiceId || '');
        if (!id) return null;
        return EDIT_CHOICES.filter((choice) => choice.id === id)[0] || null;
      }

      /* How an engine does a change of a clip, in a word or two: the
         service says it. An engine that says nothing is its own flavor. */
      function flavorOf(engine) {
        return String(engine.flavor || engine.label || engine.id);
      }

      function isChangeMode() {
        const mode = currentMode();
        return !!mode && (mode.group === 'change' || mode.id === 'upscale');
      }

      /* A change of a clip is chosen by its flavor: one chip for each
         service and each way it does the change. */
      function flavorChoices() {
        const choices = [];
        modeConnectors().forEach((connector) => {
          enginesOf(connector.id).forEach((engine) => {
            const flavor = flavorOf(engine);
            const id = connector.id + '|' + flavor;
            const known = choices.filter((choice) => choice.id === id)[0];
            if (known) {
              /* A flavor starts on its first engine that can run. */
              if (!known.usable && usable(engine)) {
                known.engineId = engine.id;
                known.usable = true;
              }
              return;
            }
            choices.push({
              usable: usable(engine),
              id: id,
              label: flavor === 'On this Mac'
                ? flavor : flavor + ' \u00b7 ' + (connector.label || connector.id),
              connectorId: connector.id,
              engineId: engine.id
            });
          });
        });
        return choices;
      }

      /* The flavor chip that is on: the service and the flavor of the
         chosen engine. */
      function currentFlavorId() {
        const engine = enginesOf(model.connectorId)
          .filter((item) => item.id === model.quality)[0];
        return engine ? model.connectorId + '|' + flavorOf(engine) : '';
      }

      function pickFlavor(choice) {
        model.connectorId = choice.connectorId;
        model.quality = choice.engineId;
        if (choice.connectorId === 'browser_upscale') {
          const balanced = enginesOf(choice.connectorId).filter(
            (engine) => engine.id === 'balanced')[0];
          if (balanced) model.quality = balanced.id;
        }
        model.modelId = '';
        applyEngineDefaults();
        sync();
        saveChoices();
        paint();
      }

      /* The slots of the clip: what the chosen service declares it
         takes, in the order it declares them. */
      function slotsOf() {
        const connector = currentConnector();
        const mode = currentMode();
        if (!connector || !mode) return [];
        const capability = state.capability(connector.id, mode.id);
        if (!capability || !Array.isArray(capability.inputs)) return [];
        return capability.inputs;
      }

      /* The picks of one role, in the order they were made. */
      function picksOf(role) {
        const list = model.inputs[String(role || '')];
        return Array.isArray(list) ? list : [];
      }

      function isRecipePlaceholder(item) {
        return StudioMac.recipeCard && StudioMac.recipeCard.isPlaceholder(item);
      }

      function fillsSlot(item) {
        return !isRecipePlaceholder(item) || Boolean(model.recipeEdit);
      }

      function recipePlaceholderLabel(item) {
        const number = String(item.from_card || '').replace(/^card-/, '');
        return 'From card ' + number + ' · ' + (item.label || 'Card ' + number);
      }

      /* What the Advisor may be told about this clip. Picture picks keep
         their slot order: the first is the source and later ones are
         references. Videos never leave the Mac through the Advisor. */
      function advisorCapability() {
        const mode = currentMode();
        const id = mode ? mode.id : '';
        if (['t2v', 'i2v', 'first_last', 'refs', 'audio'].indexOf(id) >= 0) return id;
        return 'v2v';
      }

      function advisorDetails() {
        const mode = currentMode();
        const details = {capability: advisorCapability(), references: [],
          mode_id: mode ? mode.id : model.mode, duration: model.duration};
        if (model.quality) details.engine_id = model.quality;
        /* The service tells the Advisor whether the clip is H3's, whose
           sound comes from the words. */
        const service = currentConnector();
        const serviceId = service ? service.id : String(model.connectorId || '');
        if (serviceId) details.connector_id = serviceId;
        slotsOf().forEach((slot) => {
          if (String(slot.media_kind || '') !== 'picture') return;
          picksOf(slot.role).forEach((pick) => {
            if (isRecipePlaceholder(pick)) return;
            if (details.references.length >= 16) return;
            const gallery = pick.source === 'job_artifact';
            const known = ['character', 'pose', 'outfit', 'location'];
            let role = known.indexOf(pick.kind) >= 0 ? pick.kind
              : (details.references.length === 0 ? 'source' : 'reference');
            if (details.mode_id === 'first_last') {
              role = details.references.length === 0 ? 'first' : 'last';
            }
            details.references.push({
              n: details.references.length + 1,
              role: role,
              job_id: gallery ? pick.id : null,
              asset_id: gallery ? null : pick.id,
              artifact_id: gallery ? (pick.artifact_id || null) : null,
              ordinal: gallery && !pick.artifact_id ? Number(pick.ordinal || 0) : null
            });
          });
        });
        /* Clips and sounds never go to the Advisor, but it is told they
           are there so it keeps @Video1 and @Audio1 in the words. */
        let videos = 0;
        let sounds = 0;
        slotsOf().forEach((slot) => {
          const kind = String(slot.media_kind || '');
          if (kind === 'video') videos += picksOf(slot.role).filter(
            (pick) => !isRecipePlaceholder(pick)).length;
          if (kind === 'audio') sounds += picksOf(slot.role).filter(
            (pick) => !isRecipePlaceholder(pick)).length;
        });
        if (videos) details.videos = Math.min(videos, 16);
        if (sounds) details.sounds = Math.min(sounds, 16);
        return details;
      }

      function advisorPictureCount() {
        return advisorDetails().references.length;
      }

      /* Whether the mode of the clip needs words. An operation that
         does not (the upscale of a clip) has no words box, and is made
         without them. */
      function promptRequired() {
        const connector = currentConnector();
        const mode = currentMode();
        if (!connector || !mode) return true;
        const capability = state.capability(connector.id, mode.id);
        if (!capability) return true;
        return capability.prompt_required !== false;
      }


      function hasPick() {
        return slotsOf().some((slot) => picksOf(slot.role).some(fillsSlot));
      }

      /* How many inputs are chosen, in every slot together. */
      function pickCount() {
        return slotsOf().reduce(
          (total, slot) => total + picksOf(slot.role).filter(fillsSlot).length, 0
        );
      }

      /* The number of inputs the service declares it needs: a join
         needs two clips. */
      function minInputs() {
        const connector = currentConnector();
        const mode = currentMode();
        if (!connector || !mode) return 0;
        const capability = state.capability(connector.id, mode.id);
        const wanted = Number(capability && capability.min_refs);
        return Number.isSafeInteger(wanted) && wanted > 0 ? wanted : 0;
      }

      /* Whether the service does the work here, for nothing. A join is
         made by this Mac, and it costs nothing. */
      function isFree() {
        const connector = currentConnector();
        const mode = currentMode();
        if (!connector || !mode) return false;
        const capability = state.capability(connector.id, mode.id);
        return Boolean(capability && capability.free === true);
      }

      /* Every slot the service says it needs must be filled. */
      function requiredSlotsFilled() {
        return slotsOf().every(
          (slot) => !slot.required || picksOf(slot.role).some(fillsSlot)
        );
      }

      /* The defaults the operator saved in Settings: the service, the
         model, the mode, the length, the resolution and the sound. A
         choice that is not on offer any more is put back by the sync
         below, so a default of another day never stops a clip. */
      function applyVideoDefaults() {
        videoDefaults = savedVideoDefaults();
        if (!videoDefaults) return;
        model.mode = videoDefaults.mode;
        /* Edit video has a Run on of its own: the service of a new clip
           is not the service a change of a clip starts on. */
        if (SCREEN.dataScreen !== 'edit-video') {
          model.connectorId = videoDefaults.connectorId;
        }
        if (videoDefaults.engine) model.quality = videoDefaults.engine;
        model.modelId = videoDefaults.modelId;
        if (videoDefaults.duration) model.duration = videoDefaults.duration;
        if (videoDefaults.resolution) model.resolution = videoDefaults.resolution;
        model.sound = videoDefaults.sound;
      }

      /* Changing engines reapplies only that engine's saved values. Values
         changed while this engine remains selected are deliberately kept. */
      function applyEngineDefaults() {
        const saved = savedVideoDefaults(model.connectorId, model.quality);
        if (!saved) return;
        if (saved.duration && lengthChoices().indexOf(saved.duration) >= 0) model.duration = saved.duration;
        if (saved.resolution && resolutionChoices().indexOf(saved.resolution) >= 0) model.resolution = saved.resolution;
        model.sound = saved.sound;
      }

      /* The service, the quality and the inputs of the mode. A role the
         service does not take is dropped, and so is a pick of another
         kind of media. */
      function sync() {
        const mode = currentMode();
        if (mode && model.mode !== mode.id) model.mode = mode.id;
        const list = modeConnectors();
        const found = list.filter((item) => item.id === model.connectorId)[0];
        model.connectorId = found ? found.id : (list[0] ? list[0].id : '');
        syncQuality();
        const slots = slotsOf();
        /* The picks of the other modes are kept: going back to a mode
           finds them again. An empty slot of this mode takes the picks
           of the same kind that were made for another mode. */
        const kept = Object.assign({}, model.inputs);
        const roles = slots.map((slot) => slot.role);
        const spare = Object.assign({}, model.spare || {});
        slots.forEach((slot) => {
          let list2 = picksOf(slot.role).concat(spare[slot.role] || []).filter(
            (item) => item.media === slot.media_kind
          );
          if (!list2.length) {
            const seen = {};
            Object.keys(model.inputs).forEach((role) => {
              if (roles.indexOf(role) >= 0) return;
              picksOf(role).forEach((item) => {
                const key = item.source + ':' + item.id + ':' + (item.ordinal || 0);
                if (item.media === slot.media_kind && !seen[key]) {
                  seen[key] = true;
                  list2.push(item);
                }
              });
            });
          }
          kept[slot.role] = list2.slice(0, slotMaxCount(slot));
          spare[slot.role] = list2.slice(slotMaxCount(slot));
        });
        model.inputs = kept;
        model.spare = spare;
      }

      function syncQuality() {
        const engines = model.connectorId ? enginesOf(model.connectorId) : [];
        if (!engines.length) {
          model.quality = '';
          model.voices = [];
          return;
        }
        const found = engines.filter((engine) => engine.id === model.quality)[0];
        if (!found || (!usable(found) && engines.some(usable))) {
          model.quality = (engines.filter(usable)[0] || engines[0]).id;
          /* Another engine is another model: the model that was named
             does not belong to it. */
          model.modelId = '';
        }
        const durations = lengthChoices();
        if (durations.indexOf(model.duration) < 0 && durations.length) {
          model.duration = durations[0];
        }
        const resolutions = resolutionChoices();
        if (resolutions.indexOf(model.resolution) < 0 && resolutions.length) {
          model.resolution = preferredResolution(model.quality, resolutions, startPicturePortrait());
        }
        syncVoices();
      }

      function startPicturePortrait() {
        const picture = Object.keys(model.inputs).reduce((found, role) => found ||
          picksOf(role).filter((item) => item.media === 'picture' || item.media === 'image')[0], null);
        return Boolean(picture && Number(picture.height) > Number(picture.width));
      }

      /* ---- the state the screen shows ------------------------------------ */

      /* What a second of the chosen clip costs, or nothing when the
         service does not say. The price is the service's own: the
         declaration of the model and the formula of the capability. */
      function rateTicks() {
        const connector = currentConnector();
        const capability = connector && state.capability(connector.id, model.mode);
        const formula = capability && capability.cost_formula;
        const declared = modelOfEngine(model.quality);
        const byModel = formula && formula.ticks_per_second_by_model_resolution;
        const rates = declared && byModel && byModel[declared.id];
        const rate = Number(rates && rates[model.resolution]);
        return Number.isSafeInteger(rate) && rate >= 0 ? rate : null;
      }

      /* The price of the clip as a whole, when the service says so: a
         model that has one price for every clip, whatever its length.
         Nothing when the service prices a second instead. */
      function fixedTicks() {
        const connector = currentConnector();
        const capability = connector && state.capability(connector.id, model.mode);
        const formula = capability && capability.cost_formula;
        const declared = modelOfEngine(model.quality);
        if (!declared) return null;
        const fixed = (formula && formula.fixed_ticks_by_model) || {};
        const price = Number(fixed[declared.id]);
        return Number.isSafeInteger(price) && price >= 0 ? price : null;
      }

      /* The least the service bills, when it says so. A clip of one
         second is not free when the provider charges for the clip as a
         whole. */
      function minBillableTicks() {
        const connector = currentConnector();
        if (!connector) return 0;
        const capability = state.capability(connector.id, model.mode);
        const formula = capability && capability.cost_formula;
        const value = Number(formula && formula.min_billable_ticks);
        return Number.isSafeInteger(value) && value > 0 ? value : 0;
      }

      function estimateTicks() {
        /* A clip with one price for the whole of it is priced that way:
           the length of the clip is not a price. */
        const fixed = fixedTicks();
        if (fixed !== null) return Math.max(fixed, minBillableTicks());
        const rate = rateTicks();
        if (rate === null) return null;
        return Math.max(rate * model.duration, minBillableTicks());
      }

      function promptLimit() {
        const declared = modelOfEngine(model.quality);
        const limit = Number(declared && declared.prompt_max_chars);
        if (Number.isSafeInteger(limit) && limit > 0) return limit;
        return 6000;
      }

      /* The words that are too long to go out. Nothing is cut: the screen
         says how long they may be, and the clip is not made until they
         are short enough. */
      function wordsOverLimit() {
        return String(model.prompt || '').length > promptLimit();
      }

      function estimateText() {
        if (isFree()) return 'Free';
        const value = estimateTicks();
        if (value === null) return 'The cost of this service is not known';
        return 'About $' + (value / 10000000000).toFixed(2);
      }

      /* What the clip of now costs. The registry knows the price of the
         model of now, and that is the honest one. A service that prices
         a second instead says so in the estimate of the screen: the
         price of a picture is never the price of a clip. */
      function clipCost(connector) {
        if (fixedTicks() === null) return estimateText();
        return ui.costFor(connector, {
          capability: model.mode,
          engineId: model.quality,
          subject: 'clip'
        }) || estimateText();
      }

      function limitTicks() {
        if (!model.spend) return null;
        const caps = model.spend.provider_job_cap_ticks || {};
        const connector = currentConnector();
        const value = connector ? Number(caps[connector.id]) : NaN;
        return Number.isSafeInteger(value) && value >= 0 ? value : null;
      }

      /* Whether the clip would cost more than the operator allows. The
         button says so instead of letting the Mac refuse it later. */
      function overLimit() {
        const value = estimateTicks();
        const limit = limitTicks();
        if (value === null || limit === null) return false;
        return value > limit;
      }

      /* The line under the Make button: where it goes, how long it is and
         what it may cost. A restyle is priced by the clip it is given,
         so its length is not said here. */
      function destinationText() {
        const connector = currentConnector();
        const parts = [];
        /* A service that makes the clip here, for nothing, says so in
           its own words: the line under the button is the whole truth. */
        if (isFree()) {
          parts.push('Free · on ' + (connector ? (connector.label || connector.id) : 'this Mac'));
        } else {
          parts.push(connector ? (connector.label || connector.id) : 'No service');
          if (model.mode !== 'restyle' && lengthChoices().length) {
            parts.push(model.duration + ' s');
          }
          if (resolutionChoices().length) parts.push(model.resolution);
          parts.push(estimateText());
          if (overLimit()) {
            parts.push('over your limit of $' +
              (limitTicks() / 10000000000).toFixed(2));
          }
        }
        /* The time the clip edit takes: the range the Mac said, when it
           said one. */
        const words = clipEstimateLine();
        if (words) parts.push(words);
        return parts.join(' · ');
      }

      /* The one reason why the clip cannot be made yet. There is one
         line, and it names the first thing that is missing. */
      function blockReason() {
        if (model.sending) return '';
        if (!currentConnector()) {
          return 'No service on this Mac can make this clip.';
        }
        if (!model.quality) return 'Choose a model first.';
        const missing = slotsOf().filter(
          (slot) => slot.required && !picksOf(slot.role).some(fillsSlot)
        );
        if (missing.length) {
          const wanted = ROLE_REASONS[missing[0].role];
          return 'Add ' + (wanted || 'the input') + '.';
        }
        if (pickCount() < minInputs()) return 'Add more clips.';
        if (promptRequired() && !hasPick() &&
            !String(model.prompt || '').trim()) {
          return 'Write the words.';
        }
        /* Nothing is cut: a clip whose words are too long is not made,
           and the screen says how long they may be. */
        if (wordsOverLimit()) {
          return 'The words are over ' + withCommas(promptLimit()) +
            ' characters: shorten them.';
        }
        if (overLimit()) return 'This clip costs more than you allow.';
        return '';
      }

      /* ---- the screen ---------------------------------------------------- */

      /* The boxes of words on the screen: they grow with what is written
         in them, once the screen is on the page and the browser knows
         how tall the words are. */
      const wordBoxes = [];

      function growWordBoxes() {
        wordBoxes.forEach((box) => growBox(box));
        wordBoxes.length = 0;
      }

      function paint() {
        /* The time of this clip edit is asked for when the question
           changes: the source, the service, the mode, the engine or the
           sharpness. */
        refreshClipEstimate();
        const active = global.document && global.document.activeElement;
        const activePrompt = active && body.contains(active) &&
          typeof active.selectionStart === 'number' &&
          /^(INPUT|TEXTAREA)$/.test(active.tagName) && active.getAttribute('data-testid');
        const selection = activePrompt ? {
          start: global.document.activeElement.selectionStart,
          end: global.document.activeElement.selectionEnd,
          direction: active.selectionDirection,
          scrollTop: active.scrollTop
        } : null;
        writeDraft(SCREEN.draftKey, model);
        ui.clear(body);
        moreMenuPlaced = false;
        const optionsHost = options.host();
        if (optionsHost) ui.clear(optionsHost);

        if (model.recipeEdit) body.appendChild(paintRecipeBar());

        /* The model card: what makes the clip, and where. */
        body.appendChild(paintModelCard());

        /* Create video: what is filled in says what the clip is. Edit
           video: the kind of change sits above the clip it changes. */
        if (SCREEN.dataScreen === 'animate') {
          paintCreateBody();
          startersWanted = true;
        } else {
          startersWanted = false;
          body.appendChild(paintModes());
          paintClipBody();
        }

        /* The settings: Model, Aspect, Length and Resolution, two by two. */
        const grid = paintSettingsGrid();
        if (grid) body.appendChild(grid);

        /* The line that says what is happening. */
        if (model.message) {
          const status = ui.el('div', 'status');
          status.setAttribute('role', 'status');
          status.setAttribute('data-testid', 'animate-status');
          status.textContent = model.message;
          body.appendChild(status);
        }
        if (model.browserWork) body.appendChild(paintBrowserWork(model.browserWork));

        /* The action: the estimate, the one button, and the one reason
           why it cannot be made yet. */
        body.appendChild(model.recipeEdit ? paintRecipeActions() : paintActions());
        /* More sits next to Improve; a form with no words box has its
           own row for it. */
        if (!moreMenuPlaced) {
          const moreRow = ui.el('div', 'row video-clear-row');
          moreRow.appendChild(paintMoreButton(null));
          body.appendChild(moreRow);
        }

        /* The workspace: the clips on their way, the ones that did not
           finish and the ones just made sit at the top of History. */
        paintWorkspace();

        /* The video options: the same sheet every tool opens. */
        if (optionsHost) {
          optionsHost.appendChild(ui.pictureOptions(videoOptions()));
          /* The rows the Agent panel may point at. */
          markAgentNode('service', optionsHost.querySelector('[data-testid="animate-run-run"]'));
          markAgentNode('quality', optionsHost.querySelector('[data-testid="animate-options-quality"]'));
          markAgentNode('duration', optionsHost.querySelector('[data-testid="animate-options-length"]'));
          markAgentNode('resolution', optionsHost.querySelector('[data-testid="animate-options-resolution"]'));
          markAgentNode('sound', optionsHost.querySelector('[data-testid="animate-options-sound"]'));
        }
        if (selection) {
          const prompt = body.querySelector('[data-testid="' + activePrompt + '"]');
          if (prompt) {
            prompt.focus();
            prompt.setSelectionRange(selection.start, selection.end);
            prompt.selectionDirection = selection.direction;
            prompt.scrollTop = selection.scrollTop;
          }
        }
        /* The boxes of words are as tall as the words they hold. */
        growWordBoxes();
      }

      /* The body of a clip: the slots the service takes, the choices of
         the mode, and the words that say what moves. */
      function paintClipBody() {
        startersWanted = false;
        /* The slots: what the chosen service takes. Edit video shows the
           clip to change as one large box, and the rest two by two. */
        const slots = slotsOf();
        if (SCREEN.dataScreen === 'edit-video') {
          const source = slots.filter((slot) => slot.role === 'source_video')[0];
          if (source) {
            body.appendChild(paintDropBox(source, 'Add video to edit', {large: true}));
          }
          const rest = slots.filter((slot) => slot !== source);
          if (rest.length) {
            const grid = ui.el('div', 'video-drop-grid');
            rest.forEach((slot) => {
              grid.appendChild(paintDropBox(slot, editSlotLabel(slot)));
            });
            body.appendChild(grid);
          }
        } else {
          slots.forEach((slot) => {
            body.appendChild(paintSlot(slot));
          });
        }
        /* The apps: the clips that may be made from a recipe. */
        if (SCREEN.dataScreen === 'animate' && model.mode === 'i2v' && model.apps.length) {
          body.appendChild(paintApps());
        }
        /* The words: what moves. A mode that does not need words has no
           box for them. */
        if (model.mode === 'replace') body.appendChild(paintWho());
        if (promptRequired() || model.mode === 'replace') {
          body.appendChild(paintWords());
          /* A clip restyle may start from a style, as a picture does. */
          if (model.mode === 'restyle') body.appendChild(paintStyles());
          /* The starters of this mode and the camera moves wait folded
             at the foot of the form. */
          startersWanted = true;
        }
      }

      /* ---- the Video page: the form card --------------------------------- */

      /* Whether this paint has prompt ideas to offer in More. */
      let startersWanted = false;
      /* Whether this paint put the More button beside Improve. */
      let moreMenuPlaced = false;

      /* The model card: the model that makes the clip and the service it
         runs on. Change opens the clip options, where the service, the
         model and the rest are chosen. */
      function paintModelCard() {
        const connector = currentConnector();
        const engine = engineOfNow();
        const where = [];
        if (connector) where.push(connector.label || connector.id);
        if (connector) where.push(isFree() ? 'Free' : estimateText());
        const card = ui.engineCard({
          testid: 'video-model-card',
          nameTestid: 'video-model-name',
          whereTestid: 'video-model-where',
          name: engine ? (engine.label || engine.id)
            : (connector ? 'No model ready' : 'No service ready'),
          where: where.join(' · '),
          onChange: () => options.open(),
          changeTestid: 'video-model-change'
        });
        return card.root;
      }

      /* The name of a box of Edit video: what it asks for. */
      function editSlotLabel(slot) {
        const kind = String(slot.media_kind || '');
        const many = Number(slot.max_count || 1) > 1;
        if (slot.role === 'reference_images' || slot.role === 'reference_image') {
          return many ? 'Add reference images' : 'Add reference image';
        }
        if (kind === 'video') return 'Add reference video';
        if (kind === 'sound') return 'Add sound';
        return roleLabel(slot.role);
      }

      /* Create video: the mode is what is filled in. No frame makes a
         clip from words, a start frame makes one from a picture, both
         frames make one from first to last, and reference pictures make
         one with the same character. */
      function createModeOfPicks() {
        if (picksOf('reference_images').length) return 'refs';
        if (picksOf('end_frame').length) return 'first_last';
        if (picksOf('start_frame').length) return 'i2v';
        return 't2v';
      }

      /* The mode follows the picks. A mode no service offers keeps the
         mode that was on, and the Make says what is missing. */
      function followCreatePicks() {
        if (SCREEN.dataScreen !== 'animate') return;
        const wanted = createModeOfPicks();
        if (wanted === model.mode) return;
        if (!availableModes().some((item) => item.id === wanted)) return;
        model.mode = wanted;
        model.modelId = '';
        sync();
      }

      /* The slot a box of Create stands for: the one the service
         publishes for it, or a plain one of a single picture. */
      function createSlot(modeId, role, fallbackKind) {
        const connector = currentConnector();
        const capability = connector ? state.capability(connector.id, modeId) : null;
        const found = capability && Array.isArray(capability.inputs)
          ? capability.inputs.filter((slot) => slot.role === role)[0] : null;
        const slot = found || {role: role, media_kind: fallbackKind || 'picture', max_count: 1};
        /* Every box of Create is optional: an empty one changes the mode. */
        return Object.assign({}, slot, {required: false});
      }

      function paintCreateBody() {
        followCreatePicks();
        const refsOn = model.mode === 'refs';
        const frames = ui.el('div', 'video-drop-grid');
        frames.appendChild(paintDropBox(createSlot('first_last', 'start_frame'), 'Start frame', {
          muted: refsOn
        }));
        frames.appendChild(paintDropBox(createSlot('first_last', 'end_frame'), 'End frame', {
          muted: refsOn,
          note: picksOf('end_frame').length && !picksOf('start_frame').length
            ? 'Add a start frame too.' : ''
        }));
        body.appendChild(frames);
        if (refsOn && (picksOf('start_frame').length || picksOf('end_frame').length)) {
          body.appendChild(ui.el('div', 'field-hint',
            'Start and end frames are not used while reference pictures are added.'));
        }
        body.appendChild(paintReferenceBox());
        /* The ready-made clips of a picture, when a start frame is in. */
        if (model.mode === 'i2v' && model.apps.length) body.appendChild(paintApps());
        body.appendChild(paintWords());
      }

      /* One tap target of an empty box: the icon, what the box takes and
         its Optional badge. A tap opens the sheet that says where the
         picture, the clip or the sound comes from. */
      function sourceTap(testid, label, optional, iconName, onClick) {
        const tap = ui.el('button', 'video-drop-tap');
        tap.type = 'button';
        tap.setAttribute('data-testid', testid);
        tap.appendChild(ui.icon(iconName));
        tap.appendChild(ui.el('span', 'video-drop-label', label));
        if (optional) tap.appendChild(ui.el('span', 'video-drop-badge', 'Optional'));
        tap.addEventListener('click', onClick);
        return tap;
      }

      /* The ways to fill one slot: the gallery, a library or an upload.
         A sound has only the file. The names of the rows are the names
         the inline buttons had. */
      function sourceItems(slot, kind) {
        const id = 'animate-slot-' + slot.role;
        const items = [];
        if (kind !== 'sound') {
          items.push({
            label: 'Gallery', icon: kind === 'video' ? 'film' : 'image',
            testid: id + '-gallery', onClick: () => pickFromGallery(slot, kind)
          });
          items.push({
            label: 'Library', icon: 'references',
            testid: id + '-library', onClick: () => pickFromLibrary(slot, kind)
          });
        }
        items.push({
          label: 'Upload', icon: 'upload',
          testid: id + '-upload', onClick: () => uploadInto(slot, kind)
        });
        return items;
      }

      function openSourceSheet(title, items) {
        return ui.overflowMenu(items, {title: title});
      }

      /* One drop box: empty, it is one tap target that opens the picker
         sheet (Gallery, Library, Upload); filled, it shows the pick. */
      function paintDropBox(slot, label, extra) {
        const opts = extra || {};
        const kind = String(slot.media_kind || 'picture');
        const box = ui.el('div', 'video-drop' + (opts.large ? ' video-drop--large' : '') +
          (opts.muted ? ' is-muted' : ''));
        box.setAttribute('data-testid', 'animate-slot-' + slot.role);
        box.setAttribute('data-media-kind', kind);
        box.setAttribute('data-required', slot.required ? 'yes' : 'no');
        markAgentNode(slot.role, box);
        const picks = picksOf(slot.role);
        const iconName = kind === 'video' ? 'film' : kind === 'sound' ? 'audio' : 'image';
        const room = picks.length < Math.max(1, Number(slot.max_count || 1));
        const ask = () => openSourceSheet(label, sourceItems(slot, kind));
        if (!picks.length) {
          box.classList.add('video-drop--tap');
          box.appendChild(sourceTap('animate-slot-' + slot.role + '-open', label,
            !slot.required, iconName, ask));
        } else {
          const head = ui.el('div', 'video-drop-head');
          head.appendChild(ui.icon(iconName));
          head.appendChild(ui.el('span', 'video-drop-label', label));
          if (!slot.required) head.appendChild(ui.el('span', 'video-drop-badge', 'Optional'));
          box.appendChild(head);
          picks.forEach((item, index) => {
            box.appendChild(paintPick(slot, item, index));
          });
        }
        if (!picks.length && slot.required && model.asked) {
          const needed = ui.el('div', 'field-hint', 'Needed');
          needed.setAttribute('data-testid', 'animate-slot-' + slot.role + '-needed');
          box.appendChild(needed);
        }
        if (opts.note) box.appendChild(ui.el('div', 'field-hint', opts.note));
        if (picks.length && room) {
          box.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Add another', ask,
            {icon: 'plus', testid: 'animate-slot-' + slot.role + '-open'}));
        }
        return box;
      }

      /* Add reference media: pictures of the character, and the clips
         and sounds the service takes with them. All of it is optional. */
      function paintReferenceBox() {
        const pictures = createSlot('refs', 'reference_images');
        const connector = currentConnector();
        const capability = connector ? state.capability(connector.id, 'refs') : null;
        const extras = capability && Array.isArray(capability.inputs)
          ? capability.inputs.filter((slot) => slot.role !== 'reference_images') : [];
        const box = ui.el('div', 'video-drop video-drop--refs');
        box.setAttribute('data-testid', 'animate-slot-reference_images');
        box.setAttribute('data-media-kind', 'picture');
        markAgentNode('reference_images', box);
        if (!capability) {
          const head = ui.el('div', 'video-drop-head');
          head.appendChild(ui.icon('plus'));
          head.appendChild(ui.el('span', 'video-drop-label', 'Add reference media'));
          head.appendChild(ui.el('span', 'video-drop-badge', 'Optional'));
          box.appendChild(head);
          box.appendChild(ui.el('div', 'field-hint', 'This service takes no reference media.'));
          return box;
        }
        const shown = [pictures].concat(extras);
        const anyPick = shown.some((slot) => picksOf(slot.role).length);
        /* What may still be added: a picture while there is room, and a
           clip or a sound of the service while it has none. */
        const items = [];
        if (picksOf('reference_images').length < pictureRoom(pictures) ||
            !picksOf('reference_images').length) {
          sourceItems(pictures, 'picture').forEach((item) => items.push(item));
        }
        extras.forEach((slot) => {
          if (picksOf(slot.role).length >= Math.max(1, Number(slot.max_count || 1))) return;
          const isVideo = slot.media_kind === 'video';
          items.push({
            label: isVideo ? 'Clip' : 'Sound',
            icon: isVideo ? 'film' : 'audio',
            testid: 'animate-slot-' + slot.role + '-add',
            onClick: () => (isVideo ? pickFromGallery(slot, 'video') : uploadInto(slot, 'sound'))
          });
        });
        const ask = () => openSourceSheet('Add reference media', items);
        if (!anyPick && items.length) {
          box.classList.add('video-drop--tap');
          box.appendChild(sourceTap('animate-slot-reference_images-open',
            'Add reference media', true, 'plus', ask));
        } else {
          const head = ui.el('div', 'video-drop-head');
          head.appendChild(ui.icon('plus'));
          head.appendChild(ui.el('span', 'video-drop-label', 'Add reference media'));
          head.appendChild(ui.el('span', 'video-drop-badge', 'Optional'));
          box.appendChild(head);
        }
        const kinds = ['pictures'].concat(extras.map((slot) =>
          slot.media_kind === 'video' ? 'clips' : slot.media_kind === 'sound' ? 'sounds' : slot.role));
        box.appendChild(ui.el('div', 'field-hint', 'Keeps a character the same: ' + kinds.join(', ') + '.'));
        const list = ui.el('div', 'video-ref-picks');
        shown.forEach((slot) => {
          picksOf(slot.role).forEach((item, index) => {
            list.appendChild(paintPick(slot, item, index));
          });
        });
        if (list.childNodes.length) box.appendChild(list);
        if (anyPick && items.length) {
          box.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Add another', ask,
            {icon: 'plus', testid: 'animate-slot-reference_images-open'}));
        }
        if (extras.length && !picksOf('reference_images').length &&
            extras.some((slot) => picksOf(slot.role).length)) {
          box.appendChild(ui.el('div', 'field-hint',
            'Reference clips and sounds go with at least one reference picture.'));
        }
        return box;
      }

      /* One setting of the grid: its name above, its value in a menu. */
      function settingField(title, testid, choices, value, onPick) {
        const field = ui.el('label', 'video-setting');
        field.setAttribute('data-testid', testid);
        field.appendChild(ui.el('span', 'video-setting-title', title));
        const select = ui.el('select', 'video-setting-select');
        select.setAttribute('data-testid', testid + '-select');
        choices.forEach((choice) => {
          const option = ui.el('option', '', choice.label);
          option.value = choice.id;
          if (choice.disabled) option.disabled = true;
          if (choice.id === value) option.selected = true;
          select.appendChild(option);
        });
        select.addEventListener('change', () => {
          const picked = choices.filter((choice) => choice.id === select.value)[0];
          if (picked) onPick(picked);
        });
        field.appendChild(select);
        return field;
      }

      function settingNote(title, testid, text) {
        const field = ui.el('div', 'video-setting');
        field.setAttribute('data-testid', testid);
        field.appendChild(ui.el('span', 'video-setting-title', title));
        field.appendChild(ui.el('span', 'video-setting-value', text));
        return field;
      }

      /* The quick settings, two by two: Model, Aspect, Length and
         Resolution. They set what the clip options set; the options keep
         the rest (the service, the voices, the speed switches). */
      function paintSettingsGrid() {
        const connector = currentConnector();
        if (!connector) return null;
        const grid = ui.el('div', 'video-settings');
        grid.setAttribute('data-testid', 'video-settings');
        const flavorId = isChangeMode() ? currentFlavorId() : '';
        const engines = enginesOf(connector.id).filter((engine) =>
          !flavorId || connector.id + '|' + flavorOf(engine) === flavorId);
        /* A kind of change of Edit video shows its engines as chips:
           they are its models, and the grid does not say them twice. */
        const kindPicksModel = SCREEN.dataScreen === 'edit-video' && Boolean(currentChoice());
        if (engines.length && !kindPicksModel) {
          grid.appendChild(settingField('Model', 'video-setting-model', engines.map((engine) => ({
            id: engine.id,
            label: (engine.label || engine.id) + (usable(engine) ? '' : ' (not ready)'),
            disabled: !usable(engine)
          })), model.quality, (choice) => pickQuality(choice.id)));
        }
        const resolutions = resolutionChoices();
        const groups = resolutions.length ? clipSizeGroups(resolutions) : null;
        const sized = groups ? clipSizeChoice(groups) : null;
        if (groups && groups.length > 1) {
          grid.appendChild(settingField('Aspect', 'video-setting-aspect', groups.map((group) => ({
            id: group.key, label: group.chipLabel
          })), sized.group.key, (choice) => {
            pickClipShape(groups.filter((group) => group.key === choice.id)[0], sized);
          }));
        }
        if (lengthFollowsSource()) {
          grid.appendChild(settingNote('Length', 'video-setting-length', 'Same as your clip'));
        } else {
          const durations = lengthChoices();
          if (durations.length) {
            grid.appendChild(settingField('Length', 'video-setting-length', durations.map((seconds) => ({
              id: String(seconds), label: seconds + ' s'
            })), String(model.duration), (choice) => {
              model.duration = Number(choice.id) || model.duration;
              saveChoices();
              paint();
            }));
          }
        }
        if (groups) {
          const sizes = sized.group.sizes;
          grid.appendChild(settingField('Resolution', 'video-setting-resolution', sizes.map((size, index) => ({
            id: size.id,
            label: (clipTierLabel(index, sizes.length) || size.id) + ' · ' + size.width + '×' + size.height
          })), model.resolution, (choice) => pickResolution(choice.id)));
        } else if (resolutions.length) {
          grid.appendChild(settingField('Resolution', 'video-setting-resolution', resolutions.map((name) => ({
            id: name, label: name
          })), model.resolution, (choice) => pickResolution(choice.id)));
        }
        return grid.childNodes.length ? grid : null;
      }

      function pickResolution(id) {
        model.resolution = id;
        model.resolutionChosen = true;
        saveChoices();
        paint();
      }

      /* Another model: what the Model chips of the options do. */
      function pickQuality(id) {
        model.quality = id;
        /* Another engine is another model: the model that was named
           does not belong to it. */
        model.modelId = '';
        applyEngineDefaults();
        /* A resolution the new model does not make is put back. */
        if (resolutionsOfEngine(id).indexOf(model.resolution) < 0) {
          model.resolution = preferredResolution(id, resolutionsOfEngine(id), startPicturePortrait()) || model.resolution;
        }
        /* The voices of one model are not the voices of another. */
        syncVoices();
        saveChoices();
        paint();
      }

      /* ---- the Video page: the workspace --------------------------------- */

      const HISTORY_PAGE = 12;
      const history = {
        tab: '',
        filter: 'all',
        view: 'grid',
        items: null,
        loading: false,
        failed: false,
        request: 0,
        seenResults: '-',
        /* Whether the operator picked a segment: until then the
           workspace opens on History, or on How it works when History
           is empty. */
        chosen: false,
        prompts: {},
        recipes: {}
      };
      const liveHost = ui.el('div', 'video-live');
      liveHost.setAttribute('data-testid', 'video-live');
      const historyHost = ui.el('div', 'video-history');

      function paintWorkspace() {
        if (!history.tab) {
          paintWorkspaceFrame();
          loadHistory();
        }
        /* A clip that was just made is in History: it is read again. */
        const resultKey = model.results.map((result) => result.jobId).join('|');
        if (history.seenResults !== resultKey) {
          if (history.seenResults !== '-') loadHistory();
          history.seenResults = resultKey;
        }
        paintLive();
        /* A clip on its way is History's news: the segment shows it. */
        if (model.jobs.length && history.tab !== 'history') showWorkspace('history');
        updateHistoryButton();
      }

      /* The clips on their way, the ones that did not finish, and the
         ones just made. A clip that History already shows is not shown a
         second time. */
      function paintLive() {
        ui.clear(liveHost);
        model.jobs.forEach((entry) => {
          liveHost.appendChild(paintVideoWork(entry));
        });
        const failures = paintFailures();
        if (failures) liveHost.appendChild(failures);
        const inHistory = {};
        visibleHistory().forEach((job) => { inHistory[job.job_id] = true; });
        model.results.forEach((result) => {
          if (inHistory[result.jobId]) return;
          liveHost.appendChild(paintVideoResult(result));
        });
      }

      /* The jobs History shows: private ones stay out. */
      function visibleHistory() {
        return (history.items || []).filter((job) => !job.private &&
          job.artifacts && job.artifacts.length);
      }

      /* The History button of the header says how many clips are being
         made, because a phone does not show the workspace. */
      function updateHistoryButton() {
        const count = model.jobs.length;
        historyRunning.hidden = !count;
        historyRunning.textContent = count ? String(count) : '';
        if (count) historyOpen.setAttribute('aria-label', 'History, ' + count + ' being made');
        else historyOpen.removeAttribute('aria-label');
      }

      /* History in a sheet: the workspace of a phone. It holds the same
         nodes the workspace holds, and gives them back when it closes. */
      let historySheet = null;

      function openHistorySheet() {
        if (historySheet && historySheet.dialog.parentNode) return;
        historySheet = ui.openSheet({
          title: 'History',
          size: 'full',
          closeTestid: 'video-history-close',
          onClose: () => {
            historySheet = null;
            showWorkspace(history.tab || 'history');
          }
        });
        mountHistory(historySheet.body);
        if (history.items === null) loadHistory();
      }

      function mountHistory(container) {
        ui.clear(container);
        container.appendChild(paintHistoryBar());
        container.appendChild(liveHost);
        container.appendChild(historyHost);
        paintHistory();
      }

      function paintWorkspaceFrame() {
        ui.clear(workspace);
        const segments = ui.el('div', 'video-segments');
        segments.setAttribute('role', 'tablist');
        segments.setAttribute('data-testid', 'video-workspace-tabs');
        [
          {id: 'history', label: 'History', icon: 'history'},
          {id: 'how', label: 'How it works', icon: 'learn'}
        ].forEach((item) => {
          const node = ui.button('video-segment', item.label, () => {
            history.chosen = true;
            showWorkspace(item.id);
          },
            {icon: item.icon, testid: 'video-workspace-' + item.id});
          node.setAttribute('role', 'tab');
          node.setAttribute('data-segment', item.id);
          segments.appendChild(node);
        });
        workspace.appendChild(segments);
        const panel = ui.el('div', 'video-workspace-panel');
        workspace.appendChild(panel);
        showWorkspace('history');
      }

      /* The first read of History says which segment is the first: History
         when it has something or a clip is being made, else How it works. */
      function settleWorkspaceTab() {
        if (history.chosen || history.items === null || history.failed || historySheet) return;
        const busy = visibleHistory().length || model.jobs.length || model.results.length;
        if (!busy && history.tab === 'history') showWorkspace('how');
        else if (busy && history.tab === 'how') showWorkspace('history');
      }

      function showWorkspace(tab) {
        if (historySheet) {
          mountHistory(historySheet.body);
          return;
        }
        history.tab = tab;
        const panel = workspace.querySelector('.video-workspace-panel');
        if (!panel) return;
        Array.prototype.forEach.call(workspace.querySelectorAll('.video-segment'), (node) => {
          node.setAttribute('aria-selected', node.getAttribute('data-segment') === tab ? 'true' : 'false');
        });
        ui.clear(panel);
        if (tab === 'how') {
          panel.appendChild(paintHowItWorks());
          return;
        }
        mountHistory(panel);
      }

      /* How it works: three steps, in the words of this tab. */
      function paintHowItWorks() {
        const editing = SCREEN.dataScreen === 'edit-video';
        const box = ui.el('div', 'video-how');
        box.setAttribute('data-testid', 'video-how');
        box.appendChild(ui.el('h2', 'video-how-title', editing ? 'Work on a clip' : 'Make a clip'));
        box.appendChild(ui.el('p', 'video-how-lead', editing
          ? 'Add your clip, choose the settings, and get the result in your workspace.'
          : 'Describe it, add frames or references if you like, and get the clip in your workspace.'));
        const steps = ui.el('ol', 'video-how-steps');
        (editing ? [
          {icon: 'film', title: 'Add your clip', text: 'Pick the clip you want to work on from the Gallery, the Library or an upload.'},
          {icon: 'settings', title: 'Choose settings', text: 'Pick the kind of change and the model, and describe the change when it takes words.'},
          {icon: 'play', title: 'Get video', text: 'Press the button. Finished clips land in History.'}
        ] : [
          {icon: 'image', title: 'Add frames or words', text: 'Words alone make a clip. A start frame, both frames or reference pictures steer it.'},
          {icon: 'settings', title: 'Choose settings', text: 'Model, aspect, length and resolution. Change picks the service.'},
          {icon: 'play', title: 'Get video', text: 'Press Make clip. Finished clips land in History.'}
        ]).forEach((step) => {
          const item = ui.el('li', 'video-how-step');
          const art = ui.el('div', 'video-how-art');
          art.appendChild(ui.icon(step.icon, {size: 'lg'}));
          item.appendChild(art);
          item.appendChild(ui.el('div', 'video-how-step-title', step.title));
          item.appendChild(ui.el('p', 'field-hint', step.text));
          steps.appendChild(item);
        });
        box.appendChild(steps);
        return box;
      }

      function paintHistoryBar() {
        const bar = ui.el('div', 'video-history-bar');
        bar.appendChild(ui.el('div', 'video-history-title', 'Your creations'));
        const tools = ui.el('div', 'video-history-tools');
        const filter = ui.el('select', 'video-history-filter');
        filter.setAttribute('aria-label', 'Filter');
        filter.setAttribute('data-testid', 'video-history-filter');
        [['all', 'All'], ['video', 'Clips'], ['image', 'Pictures']].forEach((pair) => {
          const option = ui.el('option', '', pair[1]);
          option.value = pair[0];
          if (history.filter === pair[0]) option.selected = true;
          filter.appendChild(option);
        });
        filter.addEventListener('change', () => {
          history.filter = filter.value;
          loadHistory();
        });
        tools.appendChild(filter);
        const view = ui.button('ds-btn ds-btn--ghost ds-btn--sm',
          history.view === 'grid' ? 'List' : 'Grid', () => {
            history.view = history.view === 'grid' ? 'list' : 'grid';
            showWorkspace('history');
          }, {icon: history.view === 'grid' ? 'list' : 'grid', testid: 'video-history-view'});
        tools.appendChild(view);
        tools.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Refresh',
          () => loadHistory(), {icon: 'refresh', testid: 'video-history-refresh'}));
        bar.appendChild(tools);
        return bar;
      }

      /* History: the newest clips and pictures of this Mac. Private
         ones stay out: the gallery leaves them out unless asked. */
      async function loadHistory() {
        const request = ++history.request;
        history.loading = true;
        history.failed = false;
        paintHistory();
        let query = '/api/jobs?view=pictures&limit=' + HISTORY_PAGE + '&page=1';
        if (history.filter !== 'all') query += '&media_type=' + history.filter;
        try {
          const answer = await StudioMac.api.get(query);
          if (request !== history.request || model.stopped) return;
          history.items = (answer && Array.isArray(answer.items)) ? answer.items : [];
        } catch (err) {
          if (request !== history.request || model.stopped) return;
          history.failed = true;
          history.items = history.items || [];
        }
        history.loading = false;
        paintLive();
        paintHistory();
        settleWorkspaceTab();
      }

      function paintHistory() {
        ui.clear(historyHost);
        historyHost.setAttribute('data-view', history.view);
        if (history.failed) {
          historyHost.appendChild(ui.errorPanel('History could not be read.',
            () => loadHistory(), 'Try again'));
          return;
        }
        if (history.items === null) {
          historyHost.appendChild(ui.skeletons(3));
          return;
        }
        const items = visibleHistory();
        if (!items.length) {
          historyHost.appendChild(ui.emptyState('Nothing here yet. What you make lands here.'));
          /* A phone has no How it works segment: the empty History says
             it under the empty state. */
          if (historySheet && !model.jobs.length) historyHost.appendChild(paintHowItWorks());
          return;
        }
        const grid = ui.el('ul', 'video-history-grid');
        grid.setAttribute('data-testid', 'video-history');
        items.forEach((job) => grid.appendChild(paintHistoryCard(job)));
        historyHost.appendChild(grid);
      }

      function paintHistoryCard(job) {
        const artifact = job.artifacts[0];
        const isVideo = job.media_type === 'video' || artifact.media_type === 'video' ||
          /^video\//.test(String(artifact.mime_type || ''));
        const card = ui.el('li', 'video-history-card');
        card.setAttribute('data-testid', 'video-history-card');
        card.setAttribute('data-job-id', job.job_id);
        const media = ui.el('button', 'video-history-media');
        media.type = 'button';
        media.setAttribute('aria-label', 'Open the details of this ' + (isVideo ? 'clip' : 'picture'));
        media.addEventListener('click', () => {
          if (StudioMac.jobDetail) StudioMac.jobDetail.open(job.job_id);
        });
        const thumb = artifact.thumbnail_url ||
          StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, true);
        const image = ui.el('img');
        image.src = thumb;
        image.alt = '';
        image.loading = 'lazy';
        media.appendChild(image);
        media.appendChild(ui.el('span', 'video-history-badge', isVideo ? 'Video' : 'Image'));
        card.appendChild(media);
        const words = ui.el('p', 'video-history-prompt', history.prompts[job.job_id] || '');
        card.appendChild(words);
        if (history.prompts[job.job_id] === undefined) loadHistoryPrompt(job, words);
        card.appendChild(ui.el('div', 'video-history-when',
          StudioMac.fmt ? StudioMac.fmt.when(job.created_at) : ''));
        card.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Reuse',
          () => reuseFromHistory(job, artifact, isVideo),
          {icon: 'refresh', testid: 'video-history-reuse'}));
        return card;
      }

      /* The words of a job are in its recipe: they are read once. */
      function loadHistoryPrompt(job, node) {
        history.prompts[job.job_id] = '';
        StudioMac.api.get('/api/jobs/' + encodeURIComponent(job.job_id) + '/recipe').then((answer) => {
          const recipe = answer && (answer.recipe || answer);
          history.recipes[job.job_id] = recipe || null;
          const text = String((recipe && recipe.prompt) || '').trim();
          history.prompts[job.job_id] = text;
          node.textContent = text;
          node.title = text;
        }, () => { history.recipes[job.job_id] = null; });
      }

      /* Reuse: a clip fills the form it was made on again, inputs and
         words; a picture becomes the start frame of a new clip. */
      async function reuseFromHistory(job, artifact, isVideo) {
        if (!isVideo) {
          state.setHandoff({intent: 'animate-source', jobId: job.job_id, artifactId: artifact.artifact_id});
          if (SCREEN.dataScreen === 'animate') {
            showMotionSoon(false);
            takeHandoff();
          } else {
            StudioMac.router.go('#animate');
          }
          return;
        }
        let recipe = history.recipes[job.job_id];
        if (recipe === undefined) {
          try {
            const answer = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(job.job_id) + '/recipe');
            recipe = answer && (answer.recipe || answer);
          } catch (err) {
            recipe = null;
          }
        }
        if (!recipe || !recipe.capability) {
          ui.toast('This clip has no recipe to reuse.');
          return;
        }
        state.setHandoff({intent: 'recipe', recipe: recipe});
        if (recipe.tool_id === TOOL_ID && SCREEN.modes.indexOf(recipe.capability) >= 0) {
          showMotionSoon(false);
          takeReuse();
          return;
        }
        const edited = StudioMac.animate.editModes;
        StudioMac.router.go(recipe.tool_id === TOOL_ID && edited.indexOf(recipe.capability) >= 0
          ? '#edit-video' : '#animate');
      }

      /* The row of one clip that is being made: the clock of it, the way
         to stop it, and the details of the job it belongs to. */
      function paintVideoWork(entry) {
        const row = ui.el('div', 'stack');
        row.setAttribute('data-testid', 'animate-job');
        row.setAttribute('data-job-id', entry.jobId);
        row.appendChild(entry.work.node);
        const actions = ui.el('div', 'row');
        actions.appendChild(ui.button('ds-btn ds-btn--secondary', 'Cancel',
          () => cancelVideo(entry.jobId), {icon: 'close', testid: 'animate-cancel'}));
        actions.appendChild(ui.button('ds-btn ds-btn--ghost', 'Job details',
          () => StudioMac.jobDetail.open(entry.jobId), {testid: 'animate-job-details'}));
        row.appendChild(actions);
        return row;
      }

      function paintBrowserWork(work) {
        const row = ui.el('div', 'stack');
        row.setAttribute('data-testid', 'animate-browser-work');
        const progress = ui.el('div', 'field-hint', work.message ||
          'Loading clip… Keep this page open.');
        progress.setAttribute('data-testid', 'animate-browser-progress');
        work.progressNode = progress;
        row.appendChild(progress);
        row.appendChild(ui.button('ds-btn ds-btn--secondary', 'Stop', () => {
          work.stopping = true;
          work.message = 'Stopping… Keep this page open.';
          if (work.progressNode) work.progressNode.textContent = work.message;
          work.controller.abort();
        }, {icon: 'close', testid: 'animate-browser-stop'}));
        return row;
      }

      /* The clip that was made: it plays here, and it opens in the
         Gallery, where it belongs to its own job. */
      function paintVideoResult(result) {
        const card = ui.el('div', 'card');
        card.setAttribute('data-testid', 'animate-result');
        card.setAttribute('data-job-id', result.jobId);
        const preview = ui.el('div', 'preview');
        const video = ui.el('video');
        video.className = 'viewer-media';
        video.controls = true;
        video.setAttribute('playsinline', 'playsinline');
        video.src = result.url;
        preview.appendChild(video);
        card.appendChild(preview);
        const resultActions = ui.el('div', 'row');
        const open = ui.button('ds-btn ds-btn--primary', 'Open in Gallery',
          () => {
            /* The Gallery opens the job of this clip, and no other. */
            state.setHandoff({intent: 'open-job', jobId: result.jobId});
            StudioMac.router.go('#gallery');
          }, {icon: 'image'});
        open.setAttribute('data-testid', 'animate-open-gallery');
        resultActions.appendChild(open);
        card.appendChild(resultActions);
        return card;
      }

      /* The modes, as a row of chips. The four that are used most are
         in the row; the rest wait under "More". */
      function paintModes() {
        /* Edit video shows its four big choices instead of a row of
           modes: the choices say what the operator wants done, and the
           modes they stand for are not chips of their own. */
        if (SCREEN.dataScreen === 'edit-video') return paintEditChoices();
        const modes = availableModes();
        const card = ui.el('div', 'card');
        card.setAttribute('data-testid', 'animate-modes-card');
        markAgentNode('mode', card);
        card.appendChild(ui.el('div', 'field-label', 'What the clip is'));
        const row = ui.el('div', 'chips');
        row.setAttribute('data-testid', 'animate-modes');
        /* Every mode of this screen is in the row: each screen has few. */
        modes.forEach((mode) => {
          row.appendChild(modeChip(mode));
        });
        if (!modes.length) {
          row.appendChild(ui.el('span', 'field-hint',
            'Not available with your services.'));
        }
        card.appendChild(row);
        const hint = paintModeHint();
        if (hint) card.appendChild(hint);
        /* A change of a clip shows its flavors under the hint: how it is
           done and where. */
        if (isChangeMode()) {
          const flavors = flavorChoices();
          if (flavors.length) {
            card.appendChild(chipsOf(flavors, currentFlavorId(),
              'animate-flavor', pickFlavor));
          }
        }
        return card;
      }

      /* One line under the row of the modes: what the chosen mode does. */
      function paintModeHint() {
        const hint = MODE_HINTS[model.mode];
        if (!hint) return null;
        const line = ui.el('div', 'field-hint', hint);
        line.setAttribute('data-testid', 'animate-mode-hint');
        return line;
      }

      /* The four big choices of Edit video, and the rest of the ways of
         changing a clip folded away under More. */
      function paintEditChoices() {
        const card = ui.el('div', 'card');
        card.setAttribute('data-testid', 'animate-choices-card');
        markAgentNode('mode', card);
        card.appendChild(ui.el('div', 'field-label', 'What you want to change'));
        /* The kinds of change are chips; the engines of the one that is
           on sit under them, and are the models it may be made with. */
        const list = ui.el('div', 'chips video-kinds');
        list.setAttribute('data-testid', 'animate-choices');
        const choices = availableChoices();
        const current = currentChoice();
        choices.forEach((choice) => {
          const chip = ui.button('chip', choice.label, () => chooseChoice(choice));
          chip.setAttribute('data-testid', 'animate-choice-' + choice.id);
          chip.setAttribute('aria-pressed', current === choice ? 'true' : 'false');
          if (current === choice) chip.classList.add('is-on');
          list.appendChild(chip);
        });
        if (!choices.length) {
          list.appendChild(ui.el('span', 'field-hint',
            'Not available with your services.'));
        }
        card.appendChild(list);
        if (current) {
          card.appendChild(ui.el('div', 'field-hint', current.hint));
          card.appendChild(paintChoiceEngines(current));
        } else {
          const hint = paintModeHint();
          if (hint) card.appendChild(hint);
        }
        card.appendChild(paintMoreModes());
        return card;
      }

      /* The engines of one choice: the one it opens with, and every
         other engine of the same way of doing it. */
      function paintChoiceEngines(choice) {
        const members = choiceEngines(choice);
        const own = members.filter((member) => member.engineId === choice.engine);
        const others = members.filter((member) =>
          member.engineId !== choice.engine && member.engineId !== choice.quality);
        const box = ui.el('div');
        box.setAttribute('data-testid', 'animate-choice-engines-' + choice.id);
        const row = ui.el('div', 'chips');
        row.setAttribute('data-testid', 'animate-choice-own-' + choice.id);
        own.forEach((member) => row.appendChild(choiceEngineChip(choice, member)));
        const quality = qualitySwitch(choice);
        if (quality) row.appendChild(quality);
        if (own.length || quality) box.appendChild(row);
        if (others.length) {
          /* The label is on every group: the engines of a choice are
             the same whether the choice is the one of now or not. */
          const label = ui.el('div', 'field-label', 'Other engines');
          label.setAttribute('data-testid', 'animate-choice-others-label-' + choice.id);
          box.appendChild(label);
          const otherRow = ui.el('div', 'chips');
          otherRow.setAttribute('data-testid', 'animate-choice-others-' + choice.id);
          others.forEach((member) => otherRow.appendChild(choiceEngineChip(choice, member)));
          box.appendChild(otherRow);
        }
        return box;
      }

      /* The Quality switch of the character swap: the same H3, made
         better. It is a switch and not an engine of the row: the row
         shows the fast one, and the switch says which of the two is
         used. It is shown only while that H3 is the one of now. */
      function qualitySwitch(choice) {
        if (!choice.quality) return null;
        if (model.mode !== choice.mode) return null;
        const engine = String(model.quality || '');
        if (engine !== choice.engine && engine !== choice.quality) return null;
        const member = choiceEngines(choice).filter((item) =>
          item.connectorId === model.connectorId && item.engineId === choice.quality)[0];
        if (!member) return null;
        const wrap = ui.el('label', 'chip chip--sized');
        wrap.setAttribute('data-testid', 'animate-quality-switch');
        const toggle = ui.el('input');
        toggle.type = 'checkbox';
        toggle.checked = engine === choice.quality;
        const target = choiceEngines(choice).find((item) => item.connectorId === model.connectorId &&
          item.engineId === (toggle.checked ? choice.engine : choice.quality));
        toggle.disabled = !target || !target.usable;
        toggle.setAttribute('data-testid', 'animate-quality-toggle');
        toggle.addEventListener('change', () => {
          const wanted = toggle.checked ? choice.quality : choice.engine;
          const next = choiceEngines(choice).filter((item) =>
            item.connectorId === model.connectorId && item.engineId === wanted)[0];
          if (!next) return;
          selectMember(next);
        });
        wrap.appendChild(toggle);
        wrap.appendChild(ui.el('span', 'chip-label', 'Quality'));
        if (toggle.checked) wrap.classList.add('is-on');
        return wrap;
      }

      /* One engine of a choice, as a chip. An engine of the cloud says
         so, and an engine that cannot run now says why. */
      function choiceEngineChip(choice, member) {
        const chip = ui.button('chip chip--sized', '', () => selectMember(member));
        chip.appendChild(ui.el('span', 'chip-label', member.label));
        if (member.cloud) chip.appendChild(ui.el('span', 'chip-note', 'Cloud · paid'));
        chip.setAttribute('data-testid', 'animate-engine-' + choice.id + '-' +
          member.connectorId + '-' + member.engineId);
        chip.setAttribute('data-option-id', member.engineId);
        chip.setAttribute('data-connector-id', member.connectorId);
        if (isCurrentMember(member)) chip.classList.add('is-on');
        if (!member.usable) {
          chip.disabled = true;
          chip.setAttribute('aria-disabled', 'true');
          chip.setAttribute('title',
            String(member.engine.unavailable_reason || 'Not ready'));
        } else if (member.cloud) {
          chip.setAttribute('title', 'The clip leaves this Mac, and it is paid for.');
        }
        return chip;
      }

      /* The rest of the ways of changing a clip, folded away under
         More. The one that is on is shown, so that it is never hidden
         away from the operator. */
      function paintMoreModes() {
        const details = ui.el('details', 'step step--quiet');
        details.setAttribute('data-testid', 'animate-more');
        details.appendChild(ui.el('summary', '', 'More'));
        const inner = ui.el('div', 'step-body');
        const row = ui.el('div', 'chips');
        row.setAttribute('data-testid', 'animate-more-modes');
        moreModes().forEach((mode) => {
          row.appendChild(moreModeChip(mode));
        });
        inner.appendChild(row);
        /* A change of a clip shows its flavors under its modes: how it
           is done and where. The Grok edit waits under Change with words,
           so it does not also wait under More. */
        if (isChangeMode() && !choiceCoversMode(model.mode)) {
          const flavors = moreFlavorChoices();
          if (flavors.length) {
            inner.appendChild(chipsOf(flavors, currentFlavorId(),
              'animate-flavor', pickFlavor));
          }
        }
        details.appendChild(inner);
        details.open = Boolean(moreModeOn());
        return details;
      }

      /* The modes of More: the ones that no choice stands for. */
      function moreModes() {
        return availableModes().filter((mode) => !choiceCoversMode(mode.id));
      }

      /* The flavors of the mode of now, minus the ones that wait under
         the change-with-words choice. */
      function moreFlavorChoices() {
        const choices = flavorChoices();
        const shown = wordsRestyleMembers();
        if (!shown.length) return choices;
        return choices.filter((choice) => !shown.some((member) =>
          member.connectorId === choice.connectorId &&
          member.engineId === choice.engineId));
      }

      /* The mode of More that is on: the one the clip is made in. A
         mode that a choice stands for is never one of them. */
      function moreModeOn() {
        if (currentChoice()) return '';
        return model.mode;
      }

      /* One mode of More, as a chip of the row. */
      function moreModeChip(mode) {
        const chip = ui.button('chip', mode.label, () => chooseMoreMode(mode));
        chip.setAttribute('data-testid', 'animate-mode-' + mode.id);
        chip.setAttribute('data-option-id', mode.id);
        if (moreModeOn() === mode.id) chip.classList.add('is-on');
        return chip;
      }

      /* A mode of More is chosen: the mode it is made in. */
      function chooseMoreMode(mode) {
        model.mode = mode.id;
        model.shownChoiceId = '';
        model.modelId = '';
        sync();
        applyEngineDefaults();
        saveChoices();
        paint();
      }

      /* The engine of one choice is chosen: the service that makes the
         clip and the model that draws it are both named. */
      function selectMember(member) {
        model.mode = member.mode;
        model.connectorId = member.connectorId;
        model.quality = member.engineId;
        if (model.shownChoiceId && !choiceEngines(
          EDIT_CHOICES.filter((choice) => choice.id === model.shownChoiceId)[0] || {}
        ).some(isCurrentMember)) model.shownChoiceId = '';
        /* Another engine is another model: the model that was named
           does not belong to it. */
        model.modelId = '';
        sync();
        applyEngineDefaults();
        saveChoices();
        paint();
      }

      /* A choice takes the engine it names, or the first one that may
         run. The rule itself is the seam pickForChoice, and this is
         only the hand that takes it. */
      function chooseChoice(choice) {
        const own = pickForChoice(choice.id);
        model.shownChoiceId = choice.id;
        if (own) selectMember(own);
        else paint();
      }

      /* The choice a new clip of Edit video starts from: the fast
         character swap on the service the operator saved for this
         screen, or on the first service this Mac publishes. A draft, a
         recipe or a hand-over says otherwise, and then it wins. */
      function applyFreshChoice() {
        if (SCREEN.dataScreen !== 'edit-video') return false;
        const swap = EDIT_CHOICES.filter((choice) => choice.id === 'character_swap')[0];
        if (!swap) return false;
        const members = choiceEngines(swap).filter((member) => member.usable);
        if (!members.length) return false;
        const wanted = state.pickRunOn(
          members.map((member) => ({id: member.connectorId})),
          null,
          savedRunOn('edit_video'));
        const ofService = members.filter((member) => member.connectorId === wanted);
        const own = ofService.filter((member) => member.engineId === swap.engine)[0]
          || ofService[0];
        if (!own) return false;
        model.mode = swap.mode;
        model.connectorId = own.connectorId;
        model.quality = own.engineId;
        model.modelId = '';
        return true;
      }


      /* One mode, as a chip of the row. */
      function modeChip(mode) {
        const chip = ui.button('chip', mode.label, () => {
          if (model.mode === mode.id) return;
          model.mode = mode.id;
          /* Another mode has other models: the model that was named does
             not belong to it. */
          model.modelId = '';
          sync();
          paint();
        });
        chip.setAttribute('data-testid', 'animate-mode-' + mode.id);
        chip.setAttribute('data-option-id', mode.id);
        if (mode.id === model.mode) chip.classList.add('is-on');
        return chip;
      }

      /* One slot of the clip: what the service declared it takes. */
      function paintSlot(slot) {
        const card = ui.el('div', 'card');
        card.setAttribute('data-testid', 'animate-slot-' + slot.role);
        markAgentNode(slot.role, card);
        card.setAttribute('data-media-kind', String(slot.media_kind || ''));
        card.setAttribute('data-required', slot.required ? 'yes' : 'no');
        card.appendChild(ui.el('div', 'field-label', roleLabel(slot.role)));
        const picks = picksOf(slot.role);
        picks.forEach((item, index) => {
          card.appendChild(paintPick(slot, item, index));
        });
        if (!picks.length) {
          /* A slot that is needed says so only once the operator has
             asked for a clip. A slot that is optional says that it is
             optional, and nothing more. */
          if (slot.required && model.asked) {
            const needed = ui.el('div', 'field-hint', 'Needed');
            needed.setAttribute('data-testid', 'animate-slot-' + slot.role + '-needed');
            card.appendChild(needed);
          } else if (!slot.required) {
            card.appendChild(ui.el('div', 'field-hint', 'Optional'));
          }
        }
        const kind = String(slot.media_kind || 'picture');
        card.appendChild(ui.sourcePicker({
          kind: kind,
          testid: 'animate-slot-' + slot.role,
          onGallery: () => pickFromGallery(slot, kind),
          onLibrary: () => pickFromLibrary(slot, kind),
          onUpload: () => uploadInto(slot, kind)
        }));
        /* A model that takes fewer pictures than the service says says so
           here: the slot is the cap of the model, and the operator sees
           it before the pictures are chosen. */
        const cap = modelPictureCap();
        if (kind === 'picture' && cap !== null &&
            cap < Math.max(1, Number(slot.max_count || 1))) {
          const note = ui.el('div', 'field-hint',
            cap === 1 ? 'This model takes one picture.'
              : 'This model takes at most ' + cap + ' pictures.');
          note.setAttribute('data-testid',
            'animate-slot-' + slot.role + '-cap');
          card.appendChild(note);
        }
        return card;
      }

      /* ---- the apps ---- */

      /* The apps: the ready-made clips, and the words of the one that is
         chosen. They are a help, and the screen works without them. */
      function paintApps() {
        const details = ui.el('details', 'step step--quiet');
        details.setAttribute('data-testid', 'animate-apps');
        details.open = Boolean(model.appId);
        details.appendChild(ui.el('summary', '', 'Apps'));
        const step = ui.el('div', 'step-body');
        details.appendChild(step);

        const search = ui.el('input', 'input');
        search.placeholder = 'Search apps';
        search.value = model.appQuery;
        search.setAttribute('data-testid', 'animate-apps-search');
        const chips = ui.el('div', 'chips');
        chips.setAttribute('data-testid', 'animate-apps-list');
        markAgentNode('app', chips);
        search.addEventListener('input', () => {
          model.appQuery = search.value;
          fillAppChips(chips);
        });
        step.appendChild(search);
        step.appendChild(chips);
        fillAppChips(chips);

        const app = currentApp();
        if (app) {
          step.appendChild(appFields(app));
          /* The words stay: the app is put down, the words are not. */
          step.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'No app', () => {
            model.appId = '';
            model.appValues = {};
            paint();
          }, {testid: 'animate-app-clear'}));
        }
        return details;
      }

      /* The apps that hold the words of the search. */
      function fillAppChips(row) {
        drawAppChips(row, model.apps, model.appQuery, model.appId, chooseApp);
      }

      /* The app that is chosen, when it is still one of the apps. */
      function currentApp() {
        if (!model.appId) return null;
        return model.apps.filter((app) => app.id === model.appId)[0] || null;
      }

      /* The app that is chosen: its words are the words of the clip, and
         it starts with the choices of its own defaults. */
      function chooseApp(app) {
        model.appId = app.id;
        model.appValues = StudioMac.apps.defaults(app);
        applyApp(true);
        paint();
      }

      /* The inputs of the app that is chosen: the choices and the words. */
      function appFields(app) {
        const box = ui.el('div');
        (app.inputs || []).forEach((input) => {
          if (!input || !input.id) return;
          if (input.type === 'select') {
            /* The shape of the clip is the one of the service. */
            if (input.id === 'aspect') return;
            box.appendChild(appChips(input));
          } else if (input.type === 'text' || input.type === 'textarea') {
            box.appendChild(appText(input));
          }
        });
        return box;
      }

      /* A choice of the app: the chips of its options. */
      function appChips(input) {
        const group = ui.el('div');
        markAgentNode('app_' + input.id, group);
        group.appendChild(ui.el('div', 'field-label', input.label));
        const row = ui.el('div', 'chips');
        (input.options || []).forEach((option) => {
          const chip = ui.button('chip', option.label || option.value, () => {
            model.appValues[input.id] = option.value;
            applyApp(false);
            paint();
          }, {testid: 'animate-app-input-' + input.id});
          if (model.appValues[input.id] === option.value) chip.classList.add('is-on');
          row.appendChild(chip);
        });
        group.appendChild(row);
        return group;
      }

      /* The words of the app: a box to write them in. */
      function appText(input) {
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
        box.setAttribute('data-testid', 'animate-app-input-' + input.id);
        box.addEventListener('input', () => {
          model.appValues[input.id] = box.value;
          applyApp(false);
        });
        field.appendChild(box);
        /* The Advisor: better words for the same clip. The button stays
           hidden until the preferences say the Advisor is on. */
        const app = currentApp();
        const updateWords = (value) => {
          if (model.stopped || currentApp() !== app) return;
          model.appValues[input.id] = value;
          applyApp(false);
          paint();
        };
        const tools = ui.el('div', 'row prompt-tools');
        const improve = ui.advisor.button(() => {
          ui.advisor.improve({
            readPrompt: () => box.value,
            mode: SCREEN.dataScreen === 'animate' ? 'video' : 'video_edit',
            details: advisorDetails,
            pictures: advisorPictureCount,
            button: improve,
            onApply: updateWords,
            onRevert: updateWords
          });
        });
        improve.hidden = !advisorOn(state.preferences());
        tools.appendChild(improve);
        field.appendChild(tools);
        return field;
      }

      /* The words of the app fill the words box. The first time, the
         length of the clip is the one the app asks for. */
      function applyApp(first) {
        const app = currentApp();
        if (!app) return;
        model.prompt = StudioMac.apps.promptOf(app, model.appValues, {single: true});
        if (first) {
          const slider = (app.inputs || []).filter(
            (input) => input && input.type === 'slider' && input.id === 'duration')[0];
          if (slider && lengthChoices().length) {
            model.duration = nearestDuration(lengthChoices(), Number(slider.default));
          }
        }
        writeDraft(SCREEN.draftKey, model);
        const box = body.querySelector('[data-testid="animate-prompt"]');
        if (box) box.value = model.prompt;
      }

      /* The label of the words of the mode of now. */
      function wordsLabel() {
        return WORDS_LABELS[model.mode] || 'What moves';
      }

      /* The words: what moves, what changes or what happens next. */
      function paintWords() {
        const card = ui.el('div', 'card');
        markAgentNode('words', card);
        card.appendChild(ui.el('div', 'field-label', wordsLabel()));
        const words = ui.el('textarea', 'textarea');
        words.rows = GROW_MIN_ROWS;
        words.placeholder = WORDS_PLACEHOLDERS[model.mode] ||
          'Their hair lifts gently in the wind, the camera holds still';
        words.value = model.prompt;
        words.setAttribute('data-testid', 'animate-prompt');
        /* The count of the words: nothing is cut, and the screen says
           when the words are near the limit. */
        const count = countNode('animate-prompt-count');
        words.addEventListener('input', () => {
          model.prompt = words.value;
          writeDraft(SCREEN.draftKey, model);
          growBox(words);
          showCount(count, words.value.length, promptLimit());
          updateMakeReady();
        });
        /* A paste that the browser would mangle is cleaned first: the
           escapes of a link are read, and the label that came in front
           of a prompt of H3 is taken away. A paste that needs nothing
           is the browser's own. */
        words.addEventListener('paste', (event) => {
          const text = pastedText(event);
          if (!text) return;
          if (!isH3Prompt(text) && text === rawPastedText(event)) return;
          event.preventDefault();
          if (typeof words.setRangeText === 'function') {
            words.setRangeText(text, words.selectionStart, words.selectionEnd, 'end');
          } else {
            words.value = String(words.value || '') + text;
          }
          if (global.Event && typeof words.dispatchEvent === 'function') {
            words.dispatchEvent(new global.Event('input', {bubbles: true}));
          }
        });
        growBox(words);
        showCount(count, words.value.length, promptLimit());
        wordBoxes.push(words);
        card.appendChild(words);
        card.appendChild(count);
        {
          const promptTools = ui.el('div', 'row prompt-tools');
          const improvePrompt = ui.advisor.button(() => {
            ui.advisor.improve({
              readPrompt: () => words.value,
              mode: SCREEN.dataScreen === 'animate' ? 'video' : 'video_edit',
              details: advisorDetails,
              pictures: advisorPictureCount,
              button: improvePrompt,
              onApply: (suggestion) => {
                words.value = suggestion;
                model.prompt = suggestion;
                growBox(words);
                showCount(count, suggestion.length, promptLimit());
                writeDraft(SCREEN.draftKey, model);
              },
              onRevert: (before) => {
                words.value = before;
                model.prompt = before;
                growBox(words);
                showCount(count, before.length, promptLimit());
                writeDraft(SCREEN.draftKey, model);
              }
            });
          });
          improvePrompt.hidden = !advisorOn(state.preferences());
          promptTools.appendChild(improvePrompt);
          /* What the Advisor sees is a row of More: the chip stays
             here, out of sight, as the thing that row presses. */
          const advisorLevelChip = ui.advisor.levelChip();
          advisorLevelChip.hidden = true;
          promptTools.appendChild(advisorLevelChip);
          promptTools.appendChild(paintSoundPills());
          promptTools.appendChild(paintMoreButton(advisorOn(state.preferences()) ? advisorLevelChip : null));
          moreMenuPlaced = true;
          card.appendChild(promptTools);
          ui.advisor.paintLevel();
        }
        if (model.mode === 'replace') {
          card.appendChild(ui.el('div', 'field-hint',
            'Name them like: Replace the person in <Video 1> with the person in <Image 1>.'));
        }
        return card;
      }

      /* The sound pill, inside the row of the words. A model with a
         sound switch turns its soundtrack on and off here. */
      function paintSoundPills() {
        const pills = ui.el('span', 'video-sound-pills');
        const declaredSound = modelOfEngine(model.quality);
        if (declaredSound && declaredSound.sound_choice) {
          const pill = ui.button('video-sound-pill', model.sound ? 'Sound on' : 'Sound off', () => {
            model.sound = !model.sound;
            saveChoices();
            paint();
          }, {icon: 'speaker', testid: 'video-sound-pill'});
          pill.setAttribute('aria-pressed', model.sound ? 'true' : 'false');
          pills.appendChild(pill);
        }
        return pills;
      }

      /* More: what the form folds away. The reason the clip cannot be
         made yet is in it too, as the one idle line; pressing Make says
         the same reason under the button. */
      function paintMoreButton(levelChip) {
        const more = ui.button('ds-btn ds-btn--sm ds-btn--ghost', 'More', () => openMoreMenu(levelChip),
          {icon: 'more', testid: 'video-more'});
        more.setAttribute('aria-haspopup', 'menu');
        return more;
      }

      function openMoreMenu(levelChip) {
        const items = [];
        const why = blockReason();
        if (why) {
          items.push({label: why, testid: 'video-more-reason', disabled: true});
        }
        if (startersWanted) {
          items.push({label: 'Prompt ideas', icon: 'create', testid: 'video-ideas', onClick: () => openIdeasSheet()});
        }
        if (levelChip) {
          const level = String(levelChip.textContent || '').replace(/\s*▾\s*$/, '');
          items.push({
            label: 'Advisor sees: ' + level, icon: 'random', testid: 'video-more-advisor-level',
            onClick: () => levelChip.click()
          });
        }
        const words = body.querySelector('[data-testid="animate-prompt"]');
        if (words) {
          /* The camera: the words of the shot go after the words of the
             operator, and the words of the operator stay as they are. */
          const camera = cameraPicker();
          if (camera) {
            items.push({
              label: 'Camera', icon: camera.iconName(), testid: 'video-camera-open',
              onClick: () => openCameraSheet(words)
            });
          }
          items.push({
            label: 'Clear the words', icon: 'close', testid: 'animate-prompt-clear',
            onClick: () => {
              words.value = '';
              words.dispatchEvent(new global.Event('input', {bubbles: true}));
            }
          });
        }
        items.push({label: 'Clear all', icon: 'refresh', testid: 'animate-clear-all', onClick: () => clearAll()});
        ui.overflowMenu(items, {title: 'More'});
      }

      /* The camera picker, when the file that holds it is on the page. */
      function cameraPicker() {
        return (StudioMac && StudioMac.camera) ? StudioMac.camera : null;
      }

      /* The camera: the phrase of the choice goes after the words of the
         operator, and the words of the operator stay as they are. */
      function openCameraSheet(words) {
        const camera = cameraPicker();
        if (!camera) return;
        camera.openSheet({
          read: () => (words ? words.value : model.prompt),
          write: (text) => {
            if (!words) {
              model.prompt = text;
              writeDraft(SCREEN.draftKey, model);
              return;
            }
            words.value = text;
            words.dispatchEvent(new global.Event('input', {bubbles: true}));
          }
        });
      }

      /* The prompt ideas: saved prompts, starters and camera moves, in a
         sheet. A press on one of them is taken, and the sheet goes. */
      function openIdeasSheet() {
        const content = paintStarters();
        const sheet = ui.openSheet({title: 'Prompt ideas', body: content, closeTestid: 'video-ideas-close'});
        content.addEventListener('click', (event) => {
          const target = event && event.target;
          if (target && typeof target.closest === 'function' && target.closest('button')) sheet.close();
        });
      }

      /* What the clipboard holds as plain text, exactly. */
      function rawPastedText(event) {
        const clipboard = event && (event.clipboardData || global.clipboardData);
        if (!clipboard || typeof clipboard.getData !== 'function') return '';
        const text = clipboard.getData('text/plain');
        return text === undefined || text === null ? '' : String(text);
      }

      /* The text of a paste, cleaned of what the app it came from added:
         a link's %20 escapes, formatting when only that was copied, and a
         leading "Prompt:" in front of the H3 labels. */
      function pastedText(event) {
        let text = rawPastedText(event);
        if (!text) {
          const clipboard = event && (event.clipboardData || global.clipboardData);
          const html = clipboard && typeof clipboard.getData === 'function'
            ? String(clipboard.getData('text/html') || '') : '';
          if (html && global.DOMParser) {
            const parsed = new global.DOMParser().parseFromString(html, 'text/html');
            text = String((parsed.body && (parsed.body.innerText || parsed.body.textContent)) || '');
          }
        }
        if (/%(20|0A|0D|2C|3A)/i.test(text) && !/ /.test(text.slice(0, 200))) {
          try { text = decodeURIComponent(text.replace(/\+/g, ' ')); } catch (err) { /* left as it is */ }
        }
        return text.replace(
          new RegExp('^\\s*prompt\\s*:\\s*(?=' + H3_PART_WORDS + '\\s*:)', 'i'), '');
      }

      /* The button says whether the clip can be made. The words of the
         box change that answer, and it is said without painting the
         screen again, so the cursor stays where it is. */
      function updateMakeReady() {
        const make = body.querySelector('[data-testid="animate-make"]');
        if (make) {
          if (canMake()) {
            make.removeAttribute('aria-disabled');
            make.classList.remove('ds-btn--not-ready');
          } else {
            make.setAttribute('aria-disabled', 'true');
            make.classList.add('ds-btn--not-ready');
          }
        }
        const reason = body.querySelector('[data-testid="animate-reason"]');
        if (reason) reason.textContent = model.asked ? blockReason() : '';
      }

      /* Who in the clip is replaced. A cloud service reads these words
         with the rest of the words. */
      function paintWho() {
        const card = ui.el('div', 'card');
        markAgentNode('who', card);
        card.appendChild(ui.el('div', 'field-label', 'Who to replace'));
        const box = ui.el('input', 'input');
        box.type = 'text';
        box.maxLength = 200;
        box.placeholder = 'e.g. the person in the red jacket (empty: the main person)';
        box.value = model.who || '';
        box.setAttribute('data-testid', 'animate-who');
        box.addEventListener('input', () => {
          model.who = box.value;
          writeDraft(SCREEN.draftKey, model);
        });
        card.appendChild(ui.withClear(box, {label: 'Clear who to replace'}));
        return card;
      }

      /* The starters of this mode, and the camera moves that wait folded
         away under them. */
      function paintStarters() {
        const all = startersFor(model.mode);
        const starters = shownStarters(all, hiddenStarterNames());
        const saved = shownPresets(model.saved);
        const card = ui.el('div', 'card');
        card.setAttribute('data-testid', 'animate-starters-card');
        if (saved.length) {
          card.appendChild(ui.el('div', 'field-label', 'Saved prompts'));
          const row = ui.el('div', 'chips');
          row.setAttribute('data-testid', 'animate-saved-prompts');
          saved.forEach((preset) => {
            const chip = ui.button('chip', String(preset.name || 'Prompt'), () => useStarter(preset));
            chip.setAttribute('data-testid', 'animate-saved-prompt');
            row.appendChild(chip);
          });
          card.appendChild(row);
        }
        if (all.length || model.saved.length) {
          card.appendChild(ui.el('div', 'field-label', 'Start with'));
          const row = ui.el('div', 'chips');
          row.setAttribute('data-testid', 'animate-starters');
          starters.forEach((starter) => {
            const chip = ui.button('chip', starter.name, () => useStarter(starter));
            chip.setAttribute('data-testid', 'animate-starter');
            chip.setAttribute('data-option-id', starter.name);
            row.appendChild(chip);
          });
          /* Which prompts show here is the operator's choice. */
          const manage = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Manage', () => openChipManager());
          manage.setAttribute('data-testid', 'animate-chips-manage');
          row.appendChild(manage);
          card.appendChild(row);
        }
        card.appendChild(paintCameraMoves());
        return card;
      }

      /* The styles of a clip restyle: they wait folded. A chip writes the
         words; the words stay the operator's to change. */
      function paintStyles() {
        const box = ui.el('details', 'step step--quiet');
        box.setAttribute('data-testid', 'animate-styles');
        if (model.style) box.open = true;
        box.appendChild(ui.el('summary', '', 'Style'));
        const inner = ui.el('div', 'step-body');
        box.appendChild(inner);
        const choices = styleChoices();
        [['Looks', choices.looks], ['Artists', choices.artists]].forEach((group) => {
          if (!group[1].length) return;
          inner.appendChild(ui.el('div', 'field-label', group[0]));
          const row = ui.el('div', 'chips');
          group[1].forEach((choice) => {
            const chip = ui.button('chip', choice.name, () => useStyle(choice.name, choice.phrase));
            chip.setAttribute('data-option-id', choice.name);
            if (model.style === choice.name) chip.classList.add('is-on');
            row.appendChild(chip);
          });
          inner.appendChild(row);
        });
        const other = ui.el('input', 'input');
        other.type = 'text';
        other.maxLength = 80;
        other.placeholder = 'Other style, e.g. low poly';
        other.setAttribute('data-testid', 'animate-style-other');
        other.addEventListener('change', () => {
          const phrase = other.value.trim();
          if (phrase) useStyle(phrase, phrase);
        });
        inner.appendChild(other);
        return box;
      }

      function useStyle(name, phrase) {
        model.style = name;
        model.prompt = styleWords(phrase);
        writeDraft(SCREEN.draftKey, model);
        paint();
      }

      /* The camera moves: they wait folded, because most clips do not
         need one. */
      function paintCameraMoves() {
        const box = ui.el('details', 'step step--quiet');
        box.setAttribute('data-testid', 'animate-camera');
        box.appendChild(ui.el('summary', '', 'Camera'));
        const inner = ui.el('div', 'step-body');
        box.appendChild(inner);
        const row = ui.el('div', 'chips');
        CAMERA_MOVES.forEach((move) => {
          const chip = ui.button('chip', move.label, () => useCamera(move));
          chip.setAttribute('data-testid', 'animate-camera-' + move.id);
          chip.setAttribute('data-option-id', move.id);
          if (model.camera === move.id) chip.classList.add('is-on');
          row.appendChild(chip);
        });
        inner.appendChild(row);
        return box;
      }

      /* The action: the button, the line of the cost, and the one
         reason why the clip cannot be made yet. */
      function paintActions() {
        const actions = ui.el('div', 'create-bar create-bar--stack');
        const line = ui.el('div', 'create-bar-line');
        /* The cost line opens the video options: that is where the
           model, the length and the price are. */
        const note = ui.el('button', 'bar-note bar-note--link');
        note.type = 'button';
        note.textContent = destinationText();
        note.setAttribute('data-testid', 'animate-destination');
        note.addEventListener('click', () => options.open());
        line.appendChild(note);
        const make = ui.button('ds-btn ds-btn--primary', 'Make clip',
          () => makeVideo(), {icon: 'film'});
        make.setAttribute('data-testid', 'animate-make');
        if (model.sending) {
          /* The clip is on its way: the button waits for the answer, so
             that one press is one clip. */
          make.disabled = true;
        } else if (!currentConnector()) {
          make.disabled = true;
        } else if (!canMake()) {
          /* The button cannot make the clip yet. It stays tappable: a tap
             says what is missing, and the slot that is needed says so
             too. */
          make.setAttribute('aria-disabled', 'true');
          make.classList.add('ds-btn--not-ready');
        }
        line.appendChild(make);
        actions.appendChild(line);
        const reason = ui.el('div', 'bar-reason');
        reason.setAttribute('data-testid', 'animate-reason');
        /* The idle hint is a row of More. The reason is said here once the
           button was pressed and something was missing. */
        const why = blockReason();
        if (why && model.asked) reason.textContent = why;
        actions.appendChild(reason);
        return actions;
      }

      function paintRecipeBar() {
        const bar = ui.el('div', 'system-banner');
        const number = model.recipeEdit.cardNumber || '';
        bar.appendChild(ui.el('span', '', 'Card ' + number + ' of ' +
          (model.recipeEdit.recipeName || 'recipe')));
        const actions = ui.el('span', 'row');
        actions.appendChild(ui.button('ds-btn ds-btn--primary ds-btn--sm', 'Save card',
          () => saveRecipeCard(), {testid: 'recipe-save-card'}));
        actions.appendChild(ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Cancel',
          () => cancelRecipeCard(), {testid: 'recipe-cancel-card'}));
        bar.appendChild(actions);
        return bar;
      }

      function paintRecipeActions() {
        return ui.el('div');
      }

      /* The clips that did not finish: they wait folded at the foot of
         the screen, with the reason of each. */
      function paintFailures() {
        if (!model.failures.length) return null;
        const box = ui.el('details', 'step');
        box.setAttribute('data-testid', 'animate-unfinished');
        box.appendChild(ui.el('summary', '',
          "Didn't finish (" + model.failures.length + ')'));
        const inner = ui.el('div', 'step-body');
        box.appendChild(inner);
        model.failures.forEach((item) => {
          inner.appendChild(failureNote(item));
        });
        return box;
      }

      /* One picked input: the picture, the clip, or the name of the
         sound. */
      function paintPick(slot, item, index) {
        const box = ui.el('div');
        box.setAttribute('data-testid', 'animate-pick-' + slot.role + '-' + index);
        if (isRecipePlaceholder(item)) {
          box.appendChild(ui.el('div', 'field-hint', recipePlaceholderLabel(item)));
        } else if (item.media === 'picture' && item.url) {
          const preview = ui.el('div', 'preview');
          const image = ui.el('img');
          image.src = item.url;
          image.alt = '';
          preview.appendChild(image);
          box.appendChild(preview);
        } else if (item.media === 'video' && item.url) {
          const preview = ui.el('div', 'preview');
          const clip = ui.el('video');
          clip.className = 'viewer-media';
          clip.controls = true;
          clip.setAttribute('playsinline', 'playsinline');
          clip.src = item.url;
          preview.appendChild(clip);
          box.appendChild(preview);
        } else {
          box.appendChild(ui.el('div', 'field-hint', item.name || 'Chosen'));
        }
        const maximum = maxSecondsFor(slot);
        const seconds = Number(item.duration_ms) / 1000;
        if (maximum !== null && isFinite(seconds) && seconds > maximum) {
          box.appendChild(paintClipLengthNote(slot, item, index, seconds, maximum));
        }
        const row = ui.el('div', 'action-dock');
        /* The clips of a join may be put in another order: the join
           makes them in the order they are shown. */
        if (model.mode === 'join') {
          row.appendChild(ui.dockAction('Up', {
            testid: 'animate-up-' + slot.role + '-' + index,
            onClick: () => movePick(slot, index, -1)
          }));
          row.appendChild(ui.dockAction('Down', {
            testid: 'animate-down-' + slot.role + '-' + index,
            onClick: () => movePick(slot, index, 1)
          }));
        }
        row.appendChild(ui.dockAction('Remove', {
          icon: 'close',
          testid: 'animate-remove-' + slot.role + '-' + index,
          onClick: () => {
            const list = picksOf(slot.role).slice();
            list.splice(index, 1);
            model.inputs[slot.role] = list;
            paint();
          }
        }));
        box.appendChild(row);
        return box;
      }

      /* A selected model may declare a longer source than the operation's
         ordinary input declaration. The declaration stays the authority. */
      function maxSecondsFor(slot) {
        const declared = modelOfEngine(model.quality);
        if (slot.role === 'source_video') {
          const modelMaximum = Number(declared && declared.source_duration_max_s);
          if (isFinite(modelMaximum) && modelMaximum > 0) return modelMaximum;
        }
        const maximum = Number(slot.max_seconds);
        return isFinite(maximum) && maximum > 0 ? maximum : null;
      }

      /* One calm line below an overlong picked clip, with a direct way to
         trim library clips. Gallery clips must be saved before they can be
         changed. */
      function paintClipLengthNote(slot, item, index, seconds, maximum) {
        const note = ui.el('div', 'field-hint');
        note.setAttribute('data-testid',
          'animate-clip-length-' + slot.role + '-' + index);
        const keepEnd = model.clipKeep === 'end';
        note.appendChild(document.createTextNode(
          'This clip is ' + clipSecondsText(seconds) + ' s; the ' +
          (keepEnd ? 'last ' : 'first ') + clipSecondsText(maximum) + ' s will be used. '
        ));
        /* Which part is kept: the start of the clip, or its end. */
        const keep = ui.el('div', 'chips');
        [['start', 'Keep the start'], ['end', 'Keep the end']].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => {
            model.clipKeep = pair[0];
            paint();
          });
          chip.setAttribute('data-testid', 'animate-clip-keep-' + pair[0]);
          if ((model.clipKeep || 'start') === pair[0]) chip.classList.add('is-on');
          keep.appendChild(chip);
        });
        note.appendChild(keep);
        if (item.source === 'video_library') {
          note.appendChild(trimLink(item, 'animate-trim-library-' + slot.role + '-' + index));
        } else {
          note.appendChild(document.createTextNode('Save it to Videos to trim it.'));
        }
        return note;
      }

      /* The clip this edit changes: the source clip that is picked. */
      function sourceClipPick() {
        return picksOf('source_video')[0] || null;
      }

      /* The question the time of this clip edit is asked with. */
      function clipEstimateChoice() {
        const connector = currentConnector();
        const clip = sourceClipPick();
        if (!connector || !clip) return null;
        return {
          connectorId: connector.id,
          capability: model.mode,
          engineId: model.quality,
          sourceDurationMs: Number(clip.duration_ms) || 0,
          videoDurationS: Number(model.duration) || 0,
          videoResolution: model.resolution,
          /* The size of the source: the clip is drawn on a canvas of
             that shape, and the time of it is told by the shape. */
          width: Number(clip.width) || 0,
          height: Number(clip.height) || 0
        };
      }

      /* Ask the Mac how long this clip edit takes. The question is asked
         again when it changes: the source, the service, the mode, the
         engine or the sharpness. */
      function refreshClipEstimate() {
        if (clipEstimates.request(clipEstimateQuery(clipEstimateChoice()))) {
          model.timeEstimate = null;
        }
      }

      /* The time of a clip edit: the wait before it starts, and the time
         it takes, kept apart. */
      function clipEstimateLine() {
        const making = clipEstimateWords(model.timeEstimate);
        if (!making) return '';
        const wait = Number((model.timeEstimate || {}).queue_wait_s) || 0;
        if (wait <= 0) return making;
        const eta = StudioMac.fmt.eta(wait);
        return (eta === 'starting soon' ? eta : 'starts in ' + eta) + ' · ' + making;
      }

      /* The way to the trim of a clip of the Videos library. */
      function trimLink(item, testid) {
        const link = ui.el('a');
        link.href = '#libraries?tab=video';
        link.textContent = 'Trim';
        link.setAttribute('data-testid', testid);
        link.addEventListener('click', (event) => {
          event.preventDefault();
          state.setHandoff({intent: 'trim-video', videoId: item.id});
          StudioMac.router.go('#libraries?tab=video');
        });
        return link;
      }

      function clipSecondsText(seconds) {
        const rounded = Math.round(Number(seconds) * 10) / 10;
        return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
      }

      /* One pick moved up or down: the order of the picks is the order
         the clips are made in. */
      function movePick(slot, index, step) {
        const list = picksOf(slot.role).slice();
        const to = index + step;
        if (to < 0 || to >= list.length) return;
        const moved = list.splice(index, 1)[0];
        list.splice(to, 0, moved);
        model.inputs[slot.role] = list;
        paint();
      }

      /* One more pick of a slot: the slot takes as many as the service
         says, and the order of the picks is kept. A join may take the
         same clip twice: a join of a clip with itself is a join, and the
         Mac lets it through. A model that takes fewer pictures than the
         operation says is the cap of that slot: the pick is refused, and
         the caller says so. */
      function addPick(slot, item) {
        const list = picksOf(slot.role).slice();
        const isPicture = String(slot.media_kind || '') === 'picture';
        const maximum = isPicture
          ? pictureRoom(slot)
          : Math.max(1, Number(slot.max_count || 1));
        if (maximum <= 0) return false;
        if (list.length < maximum) {
          list.push(item);
        } else {
          list[list.length - 1] = item;
        }
        model.inputs[slot.role] = list;
        measurePicture(item);
        return true;
      }

      /* A picked picture's real size, read from the picture itself: an
         upright start turns H3's draft upright. */
      function measurePicture(item) {
        const media = item && item.media;
        if ((media !== 'picture' && media !== 'image') || item.width || !item.url) return;
        const img = new Image();
        img.onload = () => {
          if (model.stopped) return;
          item.width = img.naturalWidth;
          item.height = img.naturalHeight;
          fitDraftToPicture();
          paint();
        };
        img.src = item.url;
      }

      function fitDraftToPicture() {
        /* A size the operator or the Agent chose is kept: a picture that
           finishes loading later never switches it. */
        if (model.resolutionChosen) return;
        if (String(model.quality || '').toLowerCase().indexOf('h3') < 0) return;
        if (['832x480', '480x832'].indexOf(model.resolution) < 0) return;
        model.resolution = preferredResolution(model.quality, resolutionChoices(),
          startPicturePortrait()) || model.resolution;
      }

      /* The groups of the video options: where it runs, which model, how
         long and how sharp. */
      function engineOfNow() {
        const connector = currentConnector();
        const engines = connector ? enginesOf(connector.id) : [];
        return engines.filter((item) => item.id === model.quality)[0] || null;
      }

      function videoOptions() {
        const connector = currentConnector();
        const engines = connector ? enginesOf(connector.id) : [];
        const groups = [];

        /* Run on: the services that may do the mode of the clip. */
        const runChoices = modeConnectors().map((item) => ({
          id: item.id,
          label: item.label || item.id
        }));

        /* Model: the models behind the clip. The service says what it
           takes: the price and the length come with the model. */
        const flavorId = isChangeMode() ? currentFlavorId() : '';
        const shown = flavorId
          ? engines.filter((engine) =>
            connector.id + '|' + flavorOf(engine) === flavorId)
          : engines;
        const qualityChoices = shown.map((engine) => {
          const declared = modelOfEngine(engine.id);
          return {
            id: engine.id,
            label: engine.label || engine.id,
            hint: usable(engine) ? (declared ? declared.id : '')
              : String(engine.unavailable_reason || 'Not ready'),
            disabled: !usable(engine)
          };
        });
        /* A flavor with one model in it has no model to choose. */
        if (!flavorId || shown.length > 1) groups.push({
          title: 'Model',
          testid: 'animate-options-quality',
          node: chipsOf(qualityChoices, model.quality, 'animate-quality',
            (choice) => pickQuality(choice.id))
        });

        /* Length: the chips of the seconds. A model that takes no length
           of its own has no length to choose. A clip that follows the
           clip it was given has no length of its own either: it says
           so, and it offers the trim of that clip. */
        if (lengthFollowsSource()) {
          groups.push({
            title: 'Length: same as your clip',
            testid: 'animate-options-length',
            node: lengthNote()
          });
        } else {
          const durations = lengthChoices();
          const durationChips = durations.map((seconds) => ({
            id: String(seconds),
            label: seconds + ' s'
          }));
          if (durationChips.length) {
            const lengthBox = ui.el('div');
            lengthBox.appendChild(chipsOf(
              durationChips,
              String(model.duration),
              'animate-length',
              (choice) => {
                model.duration = Number(choice.id) || model.duration;
                saveChoices();
                paint();
              }
            ));
            const shortest = Math.min.apply(null, durations);
            if (isFinite(shortest) && shortest > 1) {
              const note = ui.el('div', 'field-hint',
                'Shortest this model makes: ' + shortest + ' s');
              note.setAttribute('data-testid', 'animate-shortest-duration');
              lengthBox.appendChild(note);
            }
            groups.push({
              title: 'Length',
              testid: 'animate-options-length',
              node: lengthBox
            });
          }
        }

        /* Resolution: what the clip is made in. */
        const resolutionBox = resolutionNode();
        if (resolutionBox) {
          groups.push({
            title: 'Resolution',
            testid: 'animate-options-resolution',
            node: resolutionBox
          });
        }

        /* Sound: whether the clip is made with a soundtrack of its own.
           Only a model that has such a choice shows the switch. */
        const declared = modelOfEngine(model.quality);
        if (declared && declared.sound_choice) {
          groups.push({
            title: 'Sound',
            testid: 'animate-options-sound',
            node: chipsOf([
              {id: 'off', label: 'Off'},
              {id: 'on', label: 'On'}
            ], model.sound ? 'on' : 'off', 'animate-sound', (choice) => {
              model.sound = choice.id === 'on';
              saveChoices();
              paint();
            })
          });
        }

        /* Voice: the voices the clip is spoken with. Only a model that
           names voices shows them, and none is chosen to begin with. */
        const voice = voiceGroup(declared);
        if (voice) {
          groups.push({
            title: 'Voice',
            testid: 'animate-options-voice',
            node: voiceChips(voice)
          });
        }

        return {
          runOn: isChangeMode() ? {
            title: 'Flavor',
            choices: flavorChoices(),
            value: currentFlavorId(),
            testid: 'animate-run',
            empty: 'No service on this Mac can make a clip right now.',
            note: estimateText(),
            onPick: pickFlavor
          } : {
            choices: runChoices,
            value: model.connectorId,
            testid: 'animate-run',
            empty: 'No service on this Mac can make a clip right now.',
            /* What the clip may cost: the operator sees it before the
               picture leaves the Mac. */
            note: estimateText(),
            onPick: (choice) => {
              model.connectorId = choice.id;
              sync();
              saveChoices();
              paint();
            }
          },
          groups: groups,
          summary: summaryRows(connector)
        };
      }

      /* The line under the length of a clip that follows another one:
         the length of the source, and the way to trim it. */
      function lengthNote() {
        const box = ui.el('div');
        const clip = sourceClip();
        if (clip) {
          box.appendChild(ui.el('div', 'field-hint',
            'The clip is ' + clipSecondsText(Number(clip.duration_ms) / 1000) + ' s.'));
          box.appendChild(trimLink(clip, 'animate-trim-link'));
        } else {
          box.appendChild(ui.el('div', 'field-hint',
            'The clip is as long as the clip you chose.'));
        }
        return box;
      }

      /* The clip of the Videos library that the clip follows. It is the
         clip in the slot that takes a clip: the source of a replace, the
         motion of a motion, the clip of an upscale. */
      function sourceClip() {
        const slots = slotsOf().filter(
          (slot) => String(slot.media_kind || '') === 'video'
        );
        for (let index = 0; index < slots.length; index += 1) {
          const found = picksOf(slots[index].role).filter(
            (item) => item.source === 'video_library'
          )[0];
          if (found) return found;
        }
        return null;
      }

      /* Whether the length of the clip follows the clip it was given.

         A service that says how long its clips are chooses the length:
         the operator picks it. A service that says nothing takes the
         length of the clip it was given. */
      function lengthFollowsSource() {
        if (SOURCE_LENGTH_MODES.indexOf(model.mode) < 0) return false;
        return lengthChoices().length === 0;
      }

      /* The rows the sheet shows at the bottom: what runs, where it
         goes, how long and how sharp, and what it may cost. A model
         with no length and no resolution of its own says neither. */
      function summaryRows(connector) {
        const rows = [
          {label: 'Runs on', value: connector ? (connector.label || connector.id) : '—'},
          {label: 'Privacy', value: ui.privacyOf(connector)}
        ];
        if (lengthFollowsSource()) {
          rows.push({label: 'Length', value: 'Same as your clip'});
        } else if (lengthChoices().length) {
          rows.push({label: 'Length', value: model.duration + ' s'});
        }
        if (resolutionChoices().length) {
          rows.push({label: 'Resolution', value: model.resolution});
        }
        rows.push({label: 'Cost', value: estimateText(), testid: 'animate-estimate'});
        /* The time the clip edit takes: the wait before it starts, and
           the time it takes, kept apart. */
        const time = clipEstimateLine();
        if (time) {
          rows.push({label: 'Estimate', value: time, testid: 'animate-time-estimate'});
        }
        return rows;
      }

      /* The model behind an engine, as the service declares it. The
         definition of a service is the truth about what it takes. An
         engine may carry more than one model, and the one that was
         chosen is the one this screen names. */
      function modelOfEngine(engineId) {
        const connector = currentConnector();
        const mode = currentMode();
        if (!connector || !mode) return null;
        const capability = state.capability(connector.id, mode.id);
        if (!capability || !Array.isArray(capability.models)) return null;
        const found = capability.models.filter(
          (item) => item && item.engine_id === engineId
        );
        if (!found.length) {
          return enginesOf(connector.id).filter((item) => item && item.id === engineId)[0] || null;
        }
        const chosen = found.filter((item) => item.id === model.modelId)[0];
        return chosen || found[0];
      }

      /* The lengths an engine may be made in. They are the ones the
         model declares, and nothing else: a service that declares no
         length has no length to choose. */
      function durationsOfEngine(engineId) {
        const declared = modelOfEngine(engineId);
        if (!declared || !Array.isArray(declared.durations_s)) return [];
        return declared.durations_s;
      }

      /* The resolutions an engine may be made in. */
      function resolutionsOfEngine(engineId) {
        const declared = modelOfEngine(engineId);
        if (!declared || !Array.isArray(declared.resolutions)) return [];
        return declared.resolutions;
      }

      /* The lengths and the resolutions of the chosen model. A model
         that declares many lengths shows only a few of them: a phone
         has room for a handful of chips. */
      function lengthChoices() {
        return ui.lengthChoicesOf(durationsOfEngine(model.quality));
      }

      function resolutionChoices() {
        return resolutionsOfEngine(model.quality);
      }

      /* The resolution: what the clip is made in. A model that names its
         sizes in pixels gets them in two rows - the shape, and the size
         of that shape. A model that names its sizes in any other way
         ("480p") keeps the plain row of chips it had before. */
      function resolutionNode() {
        const resolutions = resolutionChoices();
        if (!resolutions.length) return null;
        const groups = clipSizeGroups(resolutions);
        if (!groups) {
          const chips = resolutions.map((name) => ({id: name, label: name}));
          return chipsOf(chips, model.resolution, 'animate-resolution',
            (choice) => {
              model.resolution = choice.id; model.resolutionChosen = true;
              saveChoices();
              paint();
            });
        }
        const choice = clipSizeChoice(groups);
        const box = ui.el('div');

        /* The shape: how the frame lies. */
        box.appendChild(ui.el('div', 'field-label', 'Shape'));
        const shapeRow = ui.el('div', 'chips');
        shapeRow.setAttribute('data-testid', 'animate-resolution-shape');
        groups.forEach((group) => {
          const chip = ui.button('chip', group.chipLabel, () => {
            pickClipShape(group, choice);
          });
          chip.setAttribute('data-testid', 'animate-resolution-shape-' + group.key);
          chip.setAttribute('data-option-id', group.key);
          if (choice.group.key === group.key) chip.classList.add('is-on');
          shapeRow.appendChild(chip);
        });
        box.appendChild(shapeRow);

        /* The size of that shape: from the smallest to the largest. */
        const sizes = choice.group.sizes;
        if (sizes.length > 1) {
          box.appendChild(ui.el('div', 'field-label', 'Size'));
          const sizeRow = ui.el('div', 'chips');
          sizeRow.setAttribute('data-testid', 'animate-resolution');
          sizes.forEach((size, index) => {
            const chip = ui.button('chip', clipTierLabel(index, sizes.length), () => {
              model.resolution = size.id; model.resolutionChosen = true;
              saveChoices();
              paint();
            });
            chip.setAttribute('data-testid', 'animate-resolution-' + size.id);
            chip.setAttribute('data-option-id', size.id);
            chip.setAttribute('data-size', size.id);
            chip.setAttribute('title', size.width + ' × ' + size.height);
            if (model.resolution === size.id) chip.classList.add('is-on');
            sizeRow.appendChild(chip);
          });
          box.appendChild(sizeRow);
        }

        /* The one line that says what the clip is made in. */
        const readout = ui.el('div', 'status');
        readout.setAttribute('role', 'status');
        readout.setAttribute('data-testid', 'animate-resolution-readout');
        readout.textContent = clipReadout(choice);
        box.appendChild(readout);
        return box;
      }

      /* The size the screen is on: the shape it belongs to and the place
         it holds in that shape. A size the model does not make is put
         back, the way the other choices are. */
      function clipSizeChoice(groups) {
        let found = null;
        groups.forEach((group) => {
          const index = group.sizes.map((size) => size.id).indexOf(model.resolution);
          if (index >= 0 && !found) found = {group: group, index: index};
        });
        if (found) return found;
        const group = groups[0];
        model.resolution = group.sizes[0].id;
        return {group: group, index: 0};
      }

      /* Another shape: the clip keeps the size it had, or the one
         nearest to it. A Large clip stays Large when the other shape
         has a Large size of its own. */
      function pickClipShape(group, choice) {
        const sizes = group.sizes;
        const tier = clipTierLabel(choice.index, choice.group.sizes.length);
        let index = -1;
        for (let place = 0; place < sizes.length; place += 1) {
          if (clipTierLabel(place, sizes.length) === tier) {
            index = place;
            break;
          }
        }
        if (index < 0) index = Math.min(choice.index, sizes.length - 1);
        model.resolution = sizes[index].id;
        model.resolutionChosen = true;
        saveChoices();
        paint();
      }

      /* The one line that says what the clip is made in: the pixels, the
         shape, and the size of that shape. */
      function clipReadout(choice) {
        const size = choice.group.sizes[choice.index];
        const parts = [size.width + ' × ' + size.height, choice.group.readoutLabel];
        const tier = clipTierLabel(choice.index, choice.group.sizes.length);
        if (tier) parts.push(tier);
        return parts.join(' · ');
      }

      /* The voices of the chosen model, and how many of them it takes.
         A model that names no voice has none at all. */
      function voicesOfModel() {
        return voiceGroup(modelOfEngine(model.quality));
      }

      /* The voices of the clip, in the order they were chosen. A model
         that speaks with none is sent no voice at all. */
      function chosenVoices() {
        const group = voicesOfModel();
        if (!group) return undefined;
        const allowed = group.voices.map((voice) => voice.id);
        const chosen = model.voices.filter(
          (voice) => allowed.indexOf(voice) >= 0
        );
        return chosen.length ? chosen : undefined;
      }

      /* The voices of one model are not the voices of another: only the
         voices the chosen model speaks with are kept, and no more of
         them than it takes. */
      function syncVoices() {
        const group = voicesOfModel();
        if (!group) {
          model.voices = [];
          return;
        }
        const allowed = group.voices.map((voice) => voice.id);
        model.voices = model.voices
          .filter((voice) => allowed.indexOf(voice) >= 0)
          .slice(0, group.max);
      }

      /* The voices of the model, as a row of chips. A voice that is
         chosen is lit, and may be put back. */
      function voiceChips(group) {
        const row = ui.el('div', 'chips');
        row.setAttribute('data-testid', 'animate-voice');
        group.voices.forEach((voice) => {
          const chip = ui.button('chip', voice.label, () => toggleVoice(voice.id));
          chip.setAttribute('data-testid', 'animate-voice-' + voice.id);
          chip.setAttribute('data-option-id', voice.id);
          if (model.voices.indexOf(voice.id) >= 0) chip.classList.add('is-on');
          row.appendChild(chip);
        });
        return row;
      }

      /* A voice is taken or put back. The words say which voice is
         which: a voice the words do not name yet is named. */
      function toggleVoice(voice) {
        const group = voicesOfModel();
        if (!group) return;
        const result = withVoice(model.voices, voice, group.max);
        if (result.full) {
          model.message = 'This model takes at most ' + group.max + ' voices.';
          paint();
          return;
        }
        model.voices = result.voices;
        if (result.added >= 0) {
          model.prompt = withVoiceClause(model.prompt, result.added);
        } else if (result.removed >= 0) {
          model.prompt = withoutVoiceClause(model.prompt, result.removed);
        }
        paint();
      }

      /* The most reference pictures the chosen model takes. A model that
         declares a cap of its own says so; the count of the operation
         is the cap when it says nothing. */
      function modelPictureCap() {
        const declared = modelOfEngine(model.quality);
        const cap = Number(declared && declared.max_reference_images);
        return Number.isSafeInteger(cap) && cap > 0 ? cap : null;
      }

      /* The pictures the clip carries, in every slot together. */
      function pictureCount() {
        return slotsOf().reduce((total, slot) => {
          if (String(slot.media_kind || '') !== 'picture') return total;
          return total + picksOf(slot.role).length;
        }, 0);
      }

      /* How many pictures one slot may hold: the count of the operation,
         and the cap of the model when it names one. */
      function slotMaxCount(slot) {
        const maximum = Math.max(1, Number(slot.max_count || 1));
        if (String(slot.media_kind || '') !== 'picture') return maximum;
        const cap = modelPictureCap();
        return cap === null ? maximum : Math.min(maximum, cap);
      }

      /* How many more pictures may be added to one slot: the cap of the
         model is for the whole of the clip, and the pictures of the
         other slots are counted with it. */
      function pictureRoom(slot) {
        const maximum = slotMaxCount(slot);
        const cap = modelPictureCap();
        if (cap === null) return maximum;
        const elsewhere = pictureCount() - picksOf(slot.role).length;
        return Math.max(0, Math.min(maximum, cap - elsewhere));
      }

      /* How much room is left in one slot: the room of the slot and the
         room of the whole clip together. */
      function pictureRoomLeft(slot) {
        return Math.max(0, pictureRoom(slot) - picksOf(slot.role).length);
      }

      /* A row of chips: one per choice, the chosen one lit. */
      function chipsOf(choices, value, testid, onPick) {
        const row = ui.el('div', 'chips');
        row.setAttribute('data-testid', testid);
        (choices || []).forEach((choice) => {
          const chip = ui.button('chip', choice.label, () => onPick(choice));
          if (choice.disabled) {
            chip.disabled = true;
            chip.setAttribute('aria-disabled', 'true');
          }
          chip.setAttribute('data-testid', testid + '-' + choice.id);
          chip.setAttribute('data-option-id', String(choice.id));
          if (choice.hint) chip.setAttribute('title', choice.hint);
          if (String(choice.id) === String(value)) chip.classList.add('is-on');
          row.appendChild(chip);
        });
        if (!choices || !choices.length) {
          row.appendChild(ui.el('span', 'field-hint', 'Nothing to choose yet.'));
        }
        return row;
      }

      /* The choices of this browser are only kept when the operator has
         saved no defaults of their own. The defaults in Settings belong
         to the operator: a change here never touches them. */
      function saveChoices() {
        if (videoDefaults) return;
        writeChoices({
          quality: model.quality,
          duration: model.duration,
          resolution: model.resolution,
          sound: Boolean(model.sound)
        });
      }

      /* ---- the starters -------------------------------------------------- */

      /* The starters of this mode: the prompts of the old studio that
         name this mode. A starter that names no mode is a prompt of the
         library only. */
      function startersFor(mode) {
        return model.starters.filter((item) => item && item.kind === 'video' &&
          Array.isArray(item.modes) && item.modes.indexOf(mode) >= 0);
      }

      /* A starter puts its words into the box. The words that are kept
         are the ones that were written down: only the names of the
         pictures and the clips are changed, and only for a model that
         wants them written that way. */
      /* The sheet that says which prompts show as chips: the starters of
         this mode and the saved prompts for clips. Nothing is deleted
         here; a hidden one is turned back on in the same place. */
      function openChipManager() {
        const body = ui.el('div', 'stack');
        body.setAttribute('data-testid', 'animate-chips-sheet');

        function toggleRow(label, on, onToggle, testid, extra) {
          const row = ui.el('div', 'chip-manage-row');
          row.appendChild(ui.iconButton('pin',
            on ? 'Shown as a chip: tap to hide' : 'Hidden: tap to show',
            onToggle,
            {className: 'chip-toggle' + (on ? ' is-on' : ''), testid: testid}));
          row.appendChild(ui.el('span', 'chip-manage-name', label));
          if (extra) row.appendChild(extra);
          return row;
        }

        function fill() {
          ui.clear(body);
          const hidden = hiddenStarterNames();
          const starters = startersFor(model.mode);
          if (starters.length) {
            body.appendChild(ui.el('div', 'field-label', 'Start with'));
            starters.forEach((starter) => {
              const on = hidden.indexOf(starter.name) < 0;
              const copy = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Save a copy to my prompts',
                () => saveStarterCopy(starter));
              copy.setAttribute('data-testid', 'animate-starter-copy');
              body.appendChild(toggleRow(starter.name, on,
                () => setStarterHidden(starter.name, on), 'animate-starter-toggle', copy));
            });
          }
          if (model.saved.length) {
            body.appendChild(ui.el('div', 'field-label', 'Saved prompts'));
            model.saved.forEach((preset) => {
              const on = preset.show_chip !== false;
              body.appendChild(toggleRow(String(preset.name || 'Prompt'), on,
                () => setPresetChip(preset, !on), 'animate-saved-toggle'));
            });
          }
        }

        async function setStarterHidden(name, hide) {
          try {
            const answer = await StudioMac.api.patch('/api/preferences', {
              hidden_starters: toggledNames(hiddenStarterNames(), name, hide)
            });
            state.setPreferences(answer);
            fill();
            paint();
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
        }

        async function setPresetChip(preset, on) {
          try {
            const answer = await StudioMac.api.patch(
              '/api/presets/' + encodeURIComponent(preset.preset_id),
              {name: preset.name, prompt: preset.prompt, kind: preset.kind, show_chip: on});
            model.saved = model.saved.map((item) =>
              item.preset_id === preset.preset_id ? answer : item);
            fill();
            paint();
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
        }

        /* A starter is built into Studio: the copy is the operator's own
           prompt, to change as they like. */
        async function saveStarterCopy(starter) {
          let name = starter.name + ' (copy)';
          for (let tries = 2; tries <= 6; tries += 1) {
            try {
              await StudioMac.api.post('/api/presets', {
                name: name, prompt: String(starter.prompt || ''), kind: 'video'
              });
              ui.toast('Saved "' + name + '" to your prompts. Edit it in Libraries.');
              await loadSaved();
              fill();
              return;
            } catch (err) {
              if (StudioMac.api.codeOf(err) !== 'duplicate_name') {
                ui.toast(StudioMac.api.messageOf(err));
                StudioMac.router.reportError(err);
                return;
              }
              name = starter.name + ' (copy ' + tries + ')';
            }
          }
          ui.toast('There are already several copies of this starter.');
        }

        fill();
        ui.openSheet({title: 'Prompt chips', body: body});
      }

      function useStarter(starter) {
        model.prompt = wordsOfStarter(starter);
        model.camera = '';
        paint();
      }

      function wordsOfStarter(starter) {
        const text = String((starter && starter.prompt) || '');
        const declared = modelOfEngine(model.quality);
        const style = declared && declared.prompt_reference_style;
        return wordsInStyle(text, style);
      }

      /* The camera move: its clause is added to the words, and taken
         away again when it is picked a second time. */
      function useCamera(move) {
        if (model.camera === move.id) {
          model.camera = '';
          model.prompt = withoutClause(model.prompt, move.clause);
        } else {
          model.camera = move.id;
          model.prompt = withClause(model.prompt, move.clause);
        }
        paint();
      }

      function withClause(text, clause) {
        const clean = String(text || '').trim();
        if (!clean) return clause;
        if (clean.indexOf(clause) >= 0) return clean;
        return clean + '\n\n' + clause;
      }

      function withoutClause(text, clause) {
        const clean = String(text || '').trim();
        if (clean.indexOf(clause) < 0) return clean;
        return clean.split(clause).join('').trim();
      }

      /* The words that say how a character looks. They go into the words
         of the clip with the same clause the camera moves use, so they
         are added once and never twice. */
      function appearanceClause(asset) {
        const note = String((asset && asset.appearance_note) || '').trim();
        if (!note) return '';
        return 'Character appearance: ' + note;
      }

      /* ---- the pictures -------------------------------------------------- */

      /* One more pick of a slot. A model that takes fewer pictures than
         the service says refuses the pick, and the operator is told
         why. */
      function takePick(slot, item) {
        if (addPick(slot, item)) {
          model.message = '';
          return true;
        }
        model.message = 'This model takes at most ' + modelPictureCap() +
          ' pictures.';
        return false;
      }

      async function pickFromGallery(slot, kind) {
        if (kind === 'video') {
          const job = await pickVideoJob(maxSecondsFor(slot));
          if (!job) return;
          takePick(slot, {
            source: 'job_artifact',
            id: job.job_id,
            artifact_id: job.artifact_id,
            media: 'video',
            duration_ms: job.duration_ms,
            url: job.url
          });
        } else {
          const job = await pickPictureJob();
          if (!job) return;
          takePick(slot, {
            source: 'job_artifact',
            id: job.job_id,
            artifact_id: job.artifact_id,
            media: 'picture',
            url: job.url
          });
        }
        paint();
      }

      async function pickFromLibrary(slot, kind) {
        if (kind === 'video') {
          const video = await pickVideo(maxSecondsFor(slot));
          if (!video) return;
          takePick(slot, {
            source: 'video_library',
            id: video.video_id,
            media: 'video',
            duration_ms: video.duration_ms,
            url: video.content_url || ''
          });
        } else {
          /* Characters, poses, outfits and locations in one sheet; tick as
             many as the slot has room for. */
          const remaining = pictureRoomLeft(slot);
          if (!remaining) return;
          let assets = [];
          try {
            assets = await ui.pickAssets('', {title: 'Choose from the library', max: remaining});
          } catch (err) {
            StudioMac.router.reportError(err);
            return;
          }
          /* A character brings its other views with it. The front picture
             of every pick comes first: a pick the operator made is never
             pushed out by a second view of another pick. */
          const taken = [];
          state.referencePicturesWithin(assets, remaining).forEach((entry) => {
            const accepted = takePick(slot, {
              source: 'library_asset',
              id: entry.picture.asset_id,
              kind: entry.picture.asset_id === entry.asset.asset_id
                ? String(entry.asset.kind || '') : '',
              media: 'picture',
              url: entry.picture.content_url || ''
            });
            if (accepted && entry.asset) taken.push(entry.asset);
          });
          /* The words that say how a character looks go into the words of
             the clip, once, and only for a character that came with it. */
          const said = [];
          taken.forEach((asset) => {
            if (String((asset && asset.kind) || '') !== 'character') return;
            if (said.indexOf(asset) >= 0) return;
            said.push(asset);
            const clause = appearanceClause(asset);
            if (!clause) return;
            model.prompt = withClause(model.prompt, clause);
          });
        }
        paint();
      }


      async function uploadInto(slot, kind) {
        if (kind === 'video') {
          const file = await ui.chooseFile('video/*');
          if (!file) return;
          try {
            const video = await StudioMac.api.upload(
              '/api/videos?name=' + encodeURIComponent(file.name || 'clip'),
              file,
              {'Content-Type': file.type || 'video/mp4'}
            );
            takePick(slot, {
              source: 'video_library',
              id: video.video_id,
              media: 'video',
              duration_ms: video.duration_ms,
              url: video.content_url || ''
            });
            paint();
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
          return;
        }
        if (kind === 'sound') {
          await uploadSound(slot);
          return;
        }
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        try {
          const png = await ui.toPng(file, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          const artifact = (job && job.artifacts && job.artifacts[0]) || null;
          takePick(slot, {
            source: 'job_artifact',
            id: job.job_id,
            ordinal: 0,
            media: 'picture',
            url: artifact
              ? (artifact.url ||
                StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false))
              : ''
          });
          paint();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* One picture of the gallery, chosen in the shared picker. */
      async function pickPictureJob() {
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose a picture to animate'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return null;
        }
        if (!job) return null;
        const artifact = (job.artifacts && job.artifacts[0]) || null;
        if (!artifact) return null;
        return {
          job_id: job.job_id,
          artifact_id: artifact.artifact_id,
          ordinal: Number(job.picked_artifact_ordinal || 0),
          url: artifact.url ||
            StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)
        };
      }

      /* One clip of the gallery, chosen in the shared picker. */
      async function pickVideoJob(maxSeconds) {
        let job = null;
        try {
          job = await ui.pickJob({
            title: 'Choose a clip',
            mediaType: 'video',
            maxSeconds: maxSeconds
          });
        } catch (err) {
          StudioMac.router.reportError(err);
          return null;
        }
        if (!job) return null;
        const artifact = (job.artifacts && job.artifacts[0]) || null;
        if (!artifact) return null;
        return {
          job_id: job.job_id,
          artifact_id: artifact.artifact_id,
          ordinal: Number(job.picked_artifact_ordinal || 0),
          duration_ms: artifact.duration_ms,
          url: artifact.url ||
            StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)
        };
      }


      /* One clip of the Videos library, chosen in the shared picker. */
      async function pickVideo(maxSeconds) {
        let video = null;
        try {
          video = await ui.pickVideo({
            title: 'Choose a clip',
            maxSeconds: maxSeconds
          });
        } catch (err) {
          StudioMac.router.reportError(err);
          return null;
        }
        return video;
      }

      /* ---- the sound ----------------------------------------------------- */

      /* The sound types a provider takes: a WAV or an MP3. */
      const SOUND_TYPES = [
        'audio/wav',
        'audio/x-wav',
        'audio/wave',
        'audio/mpeg',
        'audio/mp3'
      ];

      /* The most a sound file may weigh. */
      const SOUND_MAX_BYTES = 15 * 1024 * 1024;

      async function uploadSound(slot) {
        const file = await ui.chooseFile('audio/*');
        if (!file) return;
        const kind = String(file.type || '').toLowerCase();
        if (SOUND_TYPES.indexOf(kind) < 0) {
          ui.toast('That sound type is not supported. Use a WAV or an MP3.');
          return;
        }
        if (Number(file.size || 0) > SOUND_MAX_BYTES) {
          ui.toast('That sound file is too large. It may be 15 MB at most.');
          return;
        }
        try {
          const job = await StudioMac.api.upload(
            '/api/jobs/input',
            file,
            {'Content-Type': file.type}
          );
          takePick(slot, {
            source: 'upload',
            id: job.job_id,
            ordinal: 0,
            media: 'sound',
            name: file.name || 'Sound'
          });
          paint();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* ---- the clip ------------------------------------------------------ */

      function canMake() {
        if (model.sending) return false;
        if (!currentConnector()) return false;
        if (!model.quality) return false;
        /* A long take is made of parts, and every part says what happens
           in it: it is ready when the parts are written and there is no
           take yet. The parts after the first are kept by hand. */
        /* A clip whose words are too long is not made: nothing is cut. */
        if (wordsOverLimit()) return false;
        /* Every slot the service says it needs must be filled. */
        if (!requiredSlotsFilled()) return false;
        /* The service says how many inputs it needs: a join needs two
           clips. */
        if (pickCount() < minInputs()) return false;
        /* The words are needed when there is nothing else: a clip from
           words has nothing but the words. A mode that needs no words
           (an upscale) is made without them. */
        if (promptRequired() && !hasPick() &&
            !String(model.prompt || '').trim()) return false;
        /* A clip over the limit is not made: the Mac would refuse it. */
        if (overLimit()) return false;
        return true;
      }

      /* The soundtrack the operator asked for. It is said only when the
         chosen model has such a choice: a model without one is sent no
         flag at all. */
      function soundValue() {
        const declared = modelOfEngine(model.quality);
        if (!declared || !declared.sound_choice) return undefined;
        return Boolean(model.sound);
      }

      /* The words of one part of a take, with the sound of the take: it
         travels with every part. */
      function longPartWords(words) {
        return String(words || '');
      }

      /* The inputs of the job: every pick of every slot, with the role
         it was picked for and the place it was picked in. */
      function jobInputs() {
        const inputs = [];
        slotsOf().forEach((slot) => {
          picksOf(slot.role).forEach((item) => {
            if (isRecipePlaceholder(item)) return;
            const input = {
              role: slot.role,
              source: item.source,
              id: item.id
            };
            if (item.artifact_id) {
              input.artifact_id = item.artifact_id;
            } else if (item.source === 'job_artifact' || item.source === 'upload') {
              input.ordinal = Number(item.ordinal || 0);
            }
            inputs.push(input);
          });
        });
        return inputs;
      }

      function buildVideoRequest(consent) {
        const connector = currentConnector();
        const request = {
          tool_id: TOOL_ID,
          /* The part of an overlong clip a service keeps. */
          clip_keep: model.clipKeep === 'end' ? 'end' : 'start',
          /* A recipe card is saved even while its service is away. */
          connector_id: connector ? connector.id : String(model.connectorId || ''),
          capability: model.mode,
          /* @Image1, @Video1 and @Audio1 typed in the words become the
             engine's own way of naming them, in any case. */
          prompt: wordsInStyle(String(model.prompt || '').trim(),
            (modelOfEngine(model.quality) || {}).prompt_reference_style),
          engine_id: model.quality,
          video_sound: soundValue(),
          video_voices: chosenVoices(),
          inputs: jobInputs(),
          offbox_consent: consent
        };
        /* A clip that has a length and a sharpness of its own says
           them: a join has neither. */
        if (lengthChoices().length) {
          request.video_duration_s = model.duration;
        }
        if (resolutionChoices().length) {
          request.video_resolution = model.resolution;
        }
        const who = String(model.who || '').trim();
        if (model.mode === 'replace' && who) request.replace_who = who;
        /* A clip made from an app says which app it is, and the words
           that filled it. */
        if (model.appId && model.mode === 'i2v' && SCREEN.dataScreen === 'animate') {
          request.app_id = model.appId;
          request.app_values = model.appValues;
        }
        return request;
      }

      function videoWorkKey() {
        return SCREEN.dataScreen === 'animate' ? ui.WORK_KEYS.animate : ui.WORK_KEYS.editVideo;
      }

      /* The clips that are being made, as they are kept on this device.
         The old screen kept one clip at a time: that one is still read,
         so a clip made before the change is not lost. */
      function savedVideoJobs() {
        const saved = ui.readWork(videoWorkKey());
        if (!saved) return [];
        const list = Array.isArray(saved) ? saved
          : (Array.isArray(saved.jobs) ? saved.jobs
            : (saved.jobId ? [saved] : []));
        const found = [];
        list.forEach((entry) => {
          if (!entry || !entry.jobId) return;
          const jobId = String(entry.jobId);
          /* The same clip twice is one clip. */
          if (found.some((item) => item.jobId === jobId)) return;
          found.push({jobId: jobId, startedAt: Number(entry.startedAt) || Date.now()});
        });
        return found;
      }

      /* A clip that was accepted is kept on this device, so that coming
         back to the screen finds it again. What is kept is read first:
         the clips of another visit are never lost by this one. */
      function rememberVideoJob(jobId, startedAt) {
        const list = savedVideoJobs().filter((entry) => entry.jobId !== jobId);
        list.push({jobId: jobId, startedAt: startedAt || Date.now()});
        ui.saveWork(videoWorkKey(), list);
      }

      /* A clip that is finished is not waited for any more. */
      function forgetVideoJob(jobId) {
        const list = savedVideoJobs();
        const kept = list.filter((entry) => entry.jobId !== jobId);
        if (kept.length === list.length) return;
        if (kept.length) ui.saveWork(videoWorkKey(), kept);
        else ui.clearWork(videoWorkKey());
      }

      /* The row of one clip that is being made. */
      function videoJobEntry(jobId) {
        const found = model.jobs.filter((entry) => entry.jobId === jobId)[0];
        return found || null;
      }

      /* A clip begins to be made: it gets a row of its own, a clock of
         its own and a place of its own on this device. */
      function startVideoWork(jobId, startedAt) {
        const existing = videoJobEntry(jobId);
        if (existing) return existing;
        const entry = {
          jobId: jobId,
          startedAt: startedAt,
          work: ui.workingStatus({startedAt: startedAt}),
          controller: null
        };
        model.jobs.push(entry);
        model.message = '';
        rememberVideoJob(jobId, startedAt);
        return entry;
      }

      /* A clip is finished: only that one stops and goes away. */
      function finishVideoWork(jobId) {
        const entry = videoJobEntry(jobId);
        if (entry) {
          if (entry.work) entry.work.stop();
          if (entry.controller) entry.controller.abort();
          model.jobs = model.jobs.filter((item) => item.jobId !== jobId);
        }
        /* It is not waited for any more, by this visit or the next. */
        forgetVideoJob(jobId);
        return entry;
      }

      /* The clip is watched until it is finished. The row of it says
         where it stands, and only that row is touched. The watching
         never touches the sending flag: another clip may be on its way
         while this one is being watched. */
      function watchVideo(jobId, startedAt) {
        const entry = startVideoWork(jobId, startedAt);
        const controller = new global.AbortController();
        entry.controller = controller;
        paint();
        return ui.pollJob(jobId, {
          interval: 3000,
          signal: controller.signal,
          onLost: (err, retryNow) => {
            if (model.stopped) return;
            const current = videoJobEntry(jobId);
            if (!current) return;
            if (current.work) {
              current.work.running = false;
              current.work.lost(err, retryNow);
            }
            StudioMac.router.reportError(err);
          },
          onUpdate: (current) => {
            if (model.stopped) return;
            const watched = videoJobEntry(jobId);
            if (!watched || !watched.work) return;
            if (current.state === 'queued') {
              /* It waits for its turn: the queue says where it stands. */
              watched.work.running = false;
              watched.work.set(StudioMac.fmt.waiting(current));
            } else {
              if (!watched.work.running) {
                /* The render has started: the clock counts the render. */
                watched.work.running = true;
                const began = current.started_at ? Date.parse(current.started_at) : NaN;
                watched.work.since(isNaN(began) ? startedAt : began);
              }
              /* A job that says how far it has come ("Piece 3 of 12")
                 has it shown beside the clock. */
              if (typeof watched.work.setProgress === 'function') {
                watched.work.setProgress(current.progress_text || '');
              }
            }
          }
        }).then((finished) => {
          onVideoFinished(jobId, finished);
          return finished;
        }, (err) => {
          onVideoFailed(jobId, err);
          return null;
        });
      }

      /* One clip is stopped: only that one is named. */
      async function cancelVideo(jobId) {
        if (!jobId) return;
        try {
          await StudioMac.api.post('/api/jobs/' + encodeURIComponent(jobId) + '/cancel', {});
          if (model.stopped) return;
          const entry = videoJobEntry(jobId);
          if (entry && entry.work) entry.work.set('The clip was cancelled.');
        } catch (err) {
          if (model.stopped) return;
          const entry = videoJobEntry(jobId);
          if (entry && entry.work) entry.work.set(StudioMac.api.messageOf(err), 'error');
        }
      }

      /* A clip is finished: it goes off the screen, and its result or
         its reason stays with the job it belongs to. */
      function onVideoFinished(jobId, finished) {
        if (model.stopped) return;
        finishVideoWork(jobId);
        if (finished && finished.state === 'completed') {
          clipEstimates.clear();
          const artifact = (finished.artifacts && finished.artifacts[0]) || null;
          model.results.push({
            url: artifact
              ? (artifact.url ||
                StudioMac.api.artifactUrl(finished.job_id, artifact.artifact_id, false))
              : '',
            jobId: finished.job_id || jobId
          });
          model.message = 'The clip is ready.';
        } else if (finished && finished.state === 'cancelled') {
          /* A clip that was stopped is kept with its job: the details
             of it are one tap away. */
          model.failures.push({reason: 'The clip was stopped.', jobId: jobId});
          model.message = 'The clip was stopped.';
        } else {
          /* A clip that did not finish waits folded at the foot of the
             screen, with the reason of the service. */
          model.message = '';
          model.failures.push({
            reason: (finished && finished.error && finished.error.message)
              ? finished.error.message
              : 'The clip could not be made.',
            jobId: jobId
          });
        }
        paint();
      }

      /* A clip could not be watched any more: only that one stops and
         goes away, and only that one is remembered as a failure. The
         sending flag is not touched: another clip may be on its way. */
      function onVideoFailed(jobId, err) {
        /* An old visit says nothing: the screen is gone, and what it
           was watching is still watched by the next one. */
        if (model.stopped) return;
        if (err && err.name === 'AbortError') return;
        const entry = videoJobEntry(jobId);
        if (entry) {
          if (entry.work) entry.work.stop();
          model.jobs = model.jobs.filter((item) => item.jobId !== jobId);
          forgetVideoJob(jobId);
          model.failures.push({
            reason: StudioMac.api.messageOf(err),
            jobId: jobId
          });
          paint();
        }
        StudioMac.router.reportError(err);
      }

      /* The work this screen had in hand when it was left: it is found
         again instead of being started over. Every clip is found on its
         own, and none of them waits for another. */
      function resumeVideoWork() {
        savedVideoJobs().forEach((entry) => {
          /* A clip that is watched already is not watched twice. */
          if (videoJobEntry(entry.jobId)) return;
          resumeVideoJob(entry.jobId, entry.startedAt).catch((err) => {
            onVideoFailed(entry.jobId, err);
          });
        });
      }

      /* One clip that was left: it is looked for, and then watched. */
      async function resumeVideoJob(jobId, startedAt) {
        let current = null;
        try {
          current = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(jobId));
        } catch (err) {
          if (StudioMac.api.codeOf(err) === 'not_found' ||
              StudioMac.api.codeOf(err) === 'job_not_found') {
            /* The job is gone: there is nothing to wait for, and only
               this one is put away. */
            if (model.stopped) return;
            forgetVideoJob(jobId);
            paint();
            return;
          }
          /* The Mac did not answer: the clip may still be being made. */
        }
        if (model.stopped) return;
        if (current && ['completed', 'failed', 'cancelled'].indexOf(current.state) >= 0) {
          /* The clip is already finished: its result or its reason is
             shown, and it does not vanish. */
          onVideoFinished(jobId, current);
          return;
        }
        /* The clip is watched to its end: the watching itself says what
           happened to it. A poll that stops is caught here, so that
           nothing is left unanswered. */
        try {
          await watchVideo(jobId, startedAt);
        } catch (err) {
          onVideoFailed(jobId, err);
        }
      }

      async function makeBrowserUpscale() {
        const clip = sourceClipPick();
        if (!clip || !clip.url || model.browserWork) return;
        const controller = new global.AbortController();
        const input = {
          url: clip.url,
          parentId: clip.source === 'job_artifact' ? clip.id : '',
          sourceArtifactId: clip.source === 'job_artifact' ? clip.artifact_id : '',
          sourceVideoId: clip.source === 'video_library' ? clip.id : ''
        };
        const runMode = model.quality || 'balanced';
        const work = {controller: controller, message: 'Loading clip… Keep this page open.'};
        model.browserWork = work;
        model.sending = true;
        paint();

        function isCurrent() {
          return !controller.signal.aborted && !model.stopped && model.browserWork === work;
        }

        function setProgress(message) {
          if (!isCurrent()) return;
          work.message = String(message || 'Working…');
          if (!work.message.includes('Keep this page open')) work.message += ' Keep this page open.';
          if (work.progressNode) work.progressNode.textContent = work.message;
        }

        try {
          const response = await global.fetch(input.url, {signal: controller.signal});
          if (!isCurrent()) return;
          if (!response.ok) throw new Error('Could not read that clip.');
          const source = await response.blob();
          if (!isCurrent()) return;
          const result = await StudioMac.upscaleWebSR.upscaleClip(source, {
            mode: runMode,
            signal: controller.signal,
            onProgress: (progress) => setProgress(progress && progress.message)
          });
          if (!isCurrent()) return;
          setProgress('Saving clip to Gallery…');
          const imported = await ui.importDerived(result.blob, 'browser-upscale-clip',
            input.parentId, {
              mode: result.mode || runMode,
              sourceVideoId: input.sourceVideoId,
              sourceArtifactId: input.sourceArtifactId,
              signal: controller.signal
            });
          if (!isCurrent()) return;
          const artifact = (imported.artifacts && imported.artifacts[0]) || null;
          model.results.push({
            url: artifact ? (artifact.url || StudioMac.api.artifactUrl(imported.job_id, artifact.artifact_id, false)) : '',
            jobId: imported.job_id
          });
          model.message = 'The clip is ready.';
          StudioMac.agentEvents.emit('jobSubmitted', {
            jobId: imported.job_id,
            route: ROUTE,
            toolId: TOOL_ID
          });
        } catch (error) {
          if (isCurrent() && error.name !== 'AbortError') {
            model.failures.push({reason: StudioMac.api.messageOf(error), jobId: ''});
            StudioMac.router.reportError(error);
          }
        } finally {
          if (model.browserWork === work) model.browserWork = null;
          model.sending = false;
          if (!model.stopped) paint();
        }
      }

      async function makeVideo() {
        /* A recipe card is saved, never made: the recipe makes it. */
        if (model.recipeEdit) return;
        const connector = currentConnector();
        if (!connector || !model.quality) return;
        model.asked = true;
        if (!canMake()) {
          paint();
          return;
        }
        if (model.mode === 'upscale' && connector.id === 'browser_upscale') {
          await makeBrowserUpscale();
          return;
        }
        /* The clip leaves this Mac: the operator agrees before it goes. */
        let consent = false;
        if (ui.needsConsent(connector)) {
          const agreed = await ui.confirmEgress({
            label: connector.label || connector.id,
            privacy: ui.privacyOf(connector),
            cost: clipCost(connector),
            /* A clip from words sends only the words; otherwise the
               words go with the picture. */
            lead: model.mode === 't2v' ? 'Your words' : '',
            extra: model.mode === 't2v' ? '' : 'The words you wrote go with it.',
            confirmLabel: 'Send the clip'
          });
          if (!agreed) return;
          consent = true;
        }
        /* The screen may be gone while the operator was deciding: an old
           screen sends nothing. */
        if (model.stopped) return;
        /* One clip is on its way at a time: a second Make waits for the
           first one to be away. */
        if (model.sending) {
          paint();
          return;
        }
        model.sending = true;
        paint();
        /* The job of this make, and of no other: a failure before the
           job was made must not point at an older one. */
        let job = null;
        try {
          const request = buildVideoRequest(consent);
          job = await StudioMac.api.post('/api/jobs', request);
        } catch (err) {
          /* The clip never left this Mac: only the sending flag is
             cleared, and no other clip is touched. */
          model.sending = false;
          if (model.stopped) return;
          model.failures.push({
            reason: StudioMac.api.messageOf(err),
            jobId: ''
          });
          paint();
          StudioMac.router.reportError(err);
          return;
        }
        const startedAt = Date.now();
        /* The clip is away: another one may be made while this one is
           being rendered. */
        model.sending = false;
        /* The Agent panel sees every Make, pressed by hand or by the
           panel. */
        StudioMac.agentEvents.emit('jobSubmitted', {
          jobId: job.job_id,
          route: ROUTE,
          toolId: TOOL_ID
        });
        if (model.stopped) {
          /* The screen is gone: the clip is kept on this device, so
             that the next visit finds it again. */
          rememberVideoJob(job.job_id, startedAt);
          return;
        }
        /* The clip is watched to its end: the watching itself says what
           happened to it. */
        try {
          await watchVideo(job.job_id, startedAt);
        } catch (err) {
          onVideoFailed(job.job_id, err);
        }
      }

      /* A card of a recipe: the words, the service and the inputs of
         the clip it makes. */
      function loadCard(card) {
        const request = (card && card.request) || {};
        model.mode = request.capability || model.mode;
        model.connectorId = request.connector_id || model.connectorId;
        model.quality = request.engine_id || model.quality;
        if (request.video_duration_s) model.duration = Number(request.video_duration_s);
        if (request.video_resolution) { model.resolution = request.video_resolution; model.resolutionChosen = true; }
        model.sound = request.video_sound === true;
        model.voices = Array.isArray(request.video_voices) ? request.video_voices.slice() : [];
        model.prompt = String(request.prompt || '');
        model.who = String(request.replace_who || '');
        model.appId = String(request.app_id || '');
        model.appValues = request.app_values && typeof request.app_values === 'object'
          ? Object.assign({}, request.app_values) : {};
        const inputs = {};
        (card.inputs || []).forEach((input) => {
          if (!input || !input.role) return;
          const slot = slotsOf().filter((item) => item.role === input.role)[0];
          const media = (slot && slot.media_kind) || 'picture';
          const pick = input.from_card
            ? {source: 'recipe_card', from_card: input.from_card, label: input.label || '', media: media}
            : {source: input.source, id: input.id, artifact_id: input.artifact_id,
              ordinal: input.ordinal, name: input.label || '', media: media,
              url: input.source === 'library_asset'
                ? '/api/assets/' + encodeURIComponent(input.id) + '/content'
                : (input.source === 'video_library'
                  ? '/api/videos/' + encodeURIComponent(input.id) + '/content' : '')};
          (inputs[input.role] = inputs[input.role] || []).push(pick);
        });
        model.inputs = inputs;
      }

      function exportCard() {
        if (model.mode === 'upscale' && model.connectorId === 'browser_upscale') {
          throw new Error('Keep this page open to finish On this Mac upscales; browser work cannot be saved as a recipe card.');
        }
        const request = buildVideoRequest(false);
        delete request.inputs;
        delete request.offbox_consent;
        return {request: request,
          inputs: StudioMac.recipeCard.cardInputsFrom(model.inputs, slotsOf())};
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

      /* ---- the first paint ------------------------------------------------ */

      /* The money and the services come from the Mac: the screen never
         makes up a price. */
      function loadSpend() {
        return StudioMac.api.get('/api/spend').then((answer) => {
          if (model.stopped) return;
          model.spend = answer || null;
          sync();
          saveChoices();
          paint();
        }, (err) => {
          if (model.stopped) return;
          StudioMac.router.reportError(err);
          paint();
        });
      }

      /* The starters of the old studio: they are a help, and the screen
         works without them. */
      function loadStarters() {
        return StudioMac.api.get('/api/starters').then((answer) => {
          if (model.stopped) return;
          model.starters = (answer && Array.isArray(answer.items))
            ? answer.items
            : [];
          paint();
        }, () => {
          /* the starters are a help; the screen is not broken without them */
        });
      }

      /* The apps: the clips that may be made from a recipe. They are a
         help, and the screen works without them. */
      function loadApps() {
        return StudioMac.apps.load().then((answer) => {
          if (model.stopped) return;
          model.apps = answer.video;
          paint();
        }, () => {
          /* the apps are a help; the screen works without them */
        });
      }

      /* The saved prompts for clips: Create shows the ones for pictures,
         this screen the ones for clips. */
      function loadSaved() {
        return StudioMac.api.get('/api/presets').then((answer) => {
          if (model.stopped) return;
          model.saved = ((answer && answer.items) || []).filter(
            (preset) => preset && preset.kind === 'video' && preset.prompt
          );
          paint();
        }, () => { /* a help; the screen works without them */ });
      }

      /* What was left on the screen comes back. */
      function restoreDraft() {
        const draft = readDraft(SCREEN.draftKey);
        if (!draft) return null;
        DRAFT_FIELDS.forEach((key) => {
          if (draft[key] !== undefined && draft[key] !== null) model[key] = draft[key];
        });
        if (!model.inputs || typeof model.inputs !== 'object') model.inputs = {};
        if (!Array.isArray(model.voices)) model.voices = [];
        if (!model.appValues || typeof model.appValues !== 'object') model.appValues = {};
        return true;
      }

      /* Clear all: the words, the picks and the camera go; the mode and
         the video options stay. */
      function clearAll() {
        model.resolutionChosen = false;
        model.prompt = '';
        model.who = '';
        model.camera = '';
        model.inputs = {};
        model.spare = {};
        model.voices = [];
        model.appId = '';
        model.appValues = {};
        model.results = [];
        model.message = '';
        if (!model.recipeEdit) clearDraft(SCREEN.draftKey);
        sync();
        paint();
      }

      /* Replace person in the Videos library: the clip goes in New
         person on the service and engine used last; the new person and
         who is replaced are picked here. */
      function takeReplacePerson() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'replace-person' || !handoff.video) return;
        if (SCREEN.modes.indexOf('replace') < 0) return;
        state.takeHandoff();
        const video = handoff.video;
        model.mode = 'replace';
        model.modelId = '';
        model.prompt = '';
        model.who = '';
        model.results = [];
        model.inputs = Object.assign({}, model.inputs, {
          source_video: [{
            source: 'video_library',
            id: video.video_id,
            media: 'video',
            duration_ms: video.duration_ms,
            url: video.content_url || ''
          }],
          reference_images: []
        });
        sync();
        paint();
      }

      /* Reuse in the Gallery: a clip made here opens here again, in its
         mode, with its words, its inputs and its video options. */
      function takeReuse() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'recipe' || !handoff.recipe) return;
        const recipe = handoff.recipe;
        if (recipe.tool_id !== TOOL_ID) return;
        if (SCREEN.modes.indexOf(recipe.capability) < 0) return;
        state.takeHandoff();
        if (recipe.capability) model.mode = recipe.capability;
        if (recipe.connector_id) model.connectorId = recipe.connector_id;
        if (recipe.engine_id) model.quality = recipe.engine_id;
        model.modelId = '';
        if (recipe.video_duration_s) model.duration = Number(recipe.video_duration_s);
        if (recipe.video_resolution) { model.resolution = recipe.video_resolution; model.resolutionChosen = true; }
        if (typeof recipe.video_sound === 'boolean') model.sound = recipe.video_sound;
        model.prompt = String(recipe.prompt || '');
        model.who = String(recipe.replace_who || '');
        model.spare = {};
        model.camera = '';
        model.voices = [];
        /* An app that was chosen says so: the words stay as they were. */
        model.appId = String(recipe.app_id || '');
        model.appValues = (recipe.app_values && typeof recipe.app_values === 'object')
          ? Object.assign({}, recipe.app_values)
          : {};
        model.results = [];
        const inputs = {};
        (recipe.inputs || []).forEach((item) => {
          if (!item || !item.role) return;
          const pick = {
            source: item.source,
            id: item.id,
            media: item.media || 'picture',
            url: item.url || ''
          };
          if (item.artifact_id) {
            pick.artifact_id = item.artifact_id;
          } else if (item.source === 'job_artifact' || item.source === 'upload') {
            pick.ordinal = Number(item.ordinal || 0);
          }
          if (item.duration_ms) pick.duration_ms = item.duration_ms;
          (inputs[item.role] = inputs[item.role] || []).push(pick);
        });
        model.inputs = inputs;
        sync();
        paint();
      }

      /* A picture may be handed over by the Gallery: the Animate entry
         in its menu. The handoff says which picture it is, so the mode
         is the one that makes a clip of a picture. */
      function takeHandoff() {
        const handoff = state.peekHandoff();
        if (!handoff) return;
        if (handoff.intent !== 'animate-source' || !handoff.jobId) return;
        if (SCREEN.modes.indexOf('i2v') < 0) return;
        state.takeHandoff();
        StudioMac.api.get('/api/jobs/' + encodeURIComponent(handoff.jobId))
          .then((job) => {
            if (model.stopped || !job) return;
            const artifacts = (job.artifacts && job.artifacts) || [];
            const artifact = artifacts.filter((item) =>
              item && item.artifact_id === handoff.artifactId)[0] || artifacts[0] || null;
            if (!artifact) return;
            model.mode = 'i2v';
            model.inputs = {
              start_frame: [{
                source: 'job_artifact',
                id: job.job_id,
                artifact_id: artifact.artifact_id,
                media: 'picture',
                width: artifact.width,
                height: artifact.height,
                url: artifact.url ||
                  StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)
              }]
            };
            fitDraftToPicture();
            sync();
            paint();
          }, (err) => {
            if (model.stopped) return;
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          });
      }

      /* The Agent panel waits for the first loads of this screen before
         it touches anything. */
      let readyResolve;
      const ready = new Promise((resolve) => { readyResolve = resolve; });

      state.load().then(() => {
        if (model.stopped) return null;
        /* The defaults of a new clip are on this Mac: they are asked for
           before the screen offers its first clip. */
        return state.loadPreferences().catch(() => null);
      }).then(() => {
        if (model.stopped) return null;
        /* The chip shows the level the Mac holds once preferences arrive. */
        ui.advisor.paintLevel();
        applyVideoDefaults();
        const waiting = state.peekHandoff();
        const restored = (!model.recipeEdit && (!waiting || waiting.intent === 'replace-person'))
          ? restoreDraft() : null;
        if (model.recipeEdit) loadCard(model.recipeEdit.card);
        /* A new clip of Edit video starts from the character swap on the
           service the operator saved. A draft, a recipe or a hand-over
           says otherwise, and then it wins. */
        if (!restored && !model.recipeEdit &&
            (!waiting || waiting.intent === 'replace-person')) applyFreshChoice();
        sync();
        /* The money of the Mac is asked for as well: the panel waits for
           it before it reads the screen. */
        const spent = loadSpend();
        loadStarters();
        loadApps();
        loadSaved();
        takeHandoff();
        takeReuse();
        takeReplacePerson();
        resumeVideoWork();
        loadLongStatus();
        return spent;
      }, (err) => {
        if (model.stopped) return null;
        StudioMac.router.reportError(err);
        paint();
        return null;
      }).then(() => {
        readyResolve();
      }, () => {
        readyResolve();
      });

      /* ---- the agent seam ---- */

      /* The Agent panel works this screen through the seam: it asks the
         screen what it holds, changes it the way a tap would, and makes
         the clip only when it is told to. */

      /* The nodes the Agent panel may point at: the row of the chips, the
         card of a choice. They are marked when the screen paints, and
         the mark is nothing but a name. */
      const agentNodes = {};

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

      /* The on or off of a switch, whatever the panel sends. */
      function switchOn(value) {
        if (value === true || value === 'on' || value === 'true') return true;
        if (value === false || value === 'off' || value === 'false') return false;
        return Boolean(value);
      }

      /* Whether two picks are the same one: the same thing of the same
         place, in the same place of the list. */
      function samePick(one, other) {
        if (!one || !other) return false;
        return one.source === other.source && one.id === other.id &&
          Number(one.ordinal || 0) === Number(other.ordinal || 0);
      }

      /* The service of the clip, and its flavor when the mode is a change
         of a clip: that is how the screen names it. */
      function serviceLabel() {
        if (isChangeMode()) {
          const flavor = flavorChoices().filter(
            (choice) => choice.id === currentFlavorId())[0];
          if (flavor) return flavor.label;
        }
        const connector = currentConnector();
        return connector ? (connector.label || connector.id) : '';
      }

      /* The controls of the mode of now: the ones the operator chooses on
         the screen, and no more. */
      function controlsOf() {
        const controls = {};

        /* Where the clip is made, and by which flavor. */
        if (isChangeMode()) {
          controls.service = {
            label: 'Run on',
            kind: 'choice',
            value: currentFlavorId(),
            choices: flavorChoices().filter((choice) => choice.connectorId !== 'browser_upscale').map((choice) => ({
              id: choice.id,
              label: choice.label
            }))
          };
        } else {
          controls.service = {
            label: 'Run on',
            kind: 'choice',
            value: model.connectorId,
            choices: modeConnectors().filter((item) => item.id !== 'browser_upscale').map((item) => ({
              id: item.id,
              label: item.label || item.id
            }))
          };
        }
        controls.quality = {
          label: 'Quality',
          kind: 'choice',
          value: model.quality,
          choices: enginesOf(model.connectorId).map((engine) => ({
            id: engine.id,
            label: engine.label || engine.id
          }))
        };

        /* How long the clip is, and how sharp it is. */
        if (lengthChoices().length) {
          controls.duration = {
            label: 'Length',
            kind: 'choice',
            value: String(model.duration),
            choices: lengthChoices().map((seconds) => ({
              id: String(seconds),
              label: seconds + ' s'
            }))
          };
        }
        if (resolutionChoices().length) {
          controls.resolution = {
            label: 'Resolution',
            kind: 'choice',
            value: model.resolution,
            choices: resolutionChoices().map((name) => ({id: name, label: name}))
          };
        }
        if (soundValue() !== undefined) {
          controls.sound = {
            label: 'Sound',
            kind: 'toggle',
            value: Boolean(model.sound)
          };
        }

        /* The words: what moves, what changes or what happens next. */
        if (promptRequired() || model.mode === 'replace') {
          controls.words = {
            label: wordsLabel(),
            kind: 'text',
            value: model.prompt || ''
          };
        }
        if (model.mode === 'replace') {
          controls.who = {
            label: 'Who to replace',
            kind: 'text',
            value: model.who || ''
          };
        }

        /* The apps: the one that is chosen, and the words that fill it. */
        if (SCREEN.dataScreen === 'animate' && model.mode === 'i2v' && model.apps.length) {
          controls.app = {
            label: 'App',
            kind: 'choice',
            value: model.appId,
            choices: StudioMac.apps.search(model.apps, '').map((app) => ({
              id: app.id,
              label: app.name
            }))
          };
          const app = currentApp();
          if (app) {
            (app.inputs || []).forEach((input) => {
              if (!input || !input.id) return;
              if (input.type === 'select') {
                /* The shape of the clip is the one of the service. */
                if (input.id === 'aspect') return;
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
        return controls;
      }

      /* The inputs of the mode of now: every slot the service declares. */
      function inputsOf() {
        const inputs = {};
        slotsOf().forEach((slot) => {
          inputs[slot.role] = {
            label: roleLabel(slot.role),
            media: slot.media_kind || 'picture',
            required: Boolean(slot.required),
            max: Number(slot.max_count || 1),
            items: picksOf(slot.role).map((pick) => ({
              job_id: pick.source === 'job_artifact' ? pick.id : null,
              label: isRecipePlaceholder(pick) ? recipePlaceholderLabel(pick) : (pick.media || 'item')
            }))
          };
        });
        return inputs;
      }

      /* What is missing, in words: the first reason the screen gives, and
         the words too when they are also still to write, so an empty input
         never hides empty words. */
      function missingReasons(why) {
        const reasons = why ? [why] : [];
        if (why && why !== 'Write the words.' && !model.sending && currentConnector() &&
            promptRequired() && !hasPick() && !String(model.prompt || '').trim()) {
          reasons.push('Write the words.');
        }
        return reasons;
      }

      function browserAgentReason(connectorId) {
        return model.mode === 'upscale' && (connectorId || model.connectorId) === 'browser_upscale'
          ? 'On this Mac upscale runs in the page. Start it yourself, or choose another Run on option for the Agent.'
          : '';
      }

      function readState() {
        const why = browserAgentReason() || blockReason();
        const engine = enginesOf(model.connectorId).filter(
          (item) => item.id === model.quality)[0];
        /* On Edit video the Agent sees what the operator sees: the four
           choices first (Remove is a choice, not a mode of its own), then
           the modes under More. */
        const editScreen = SCREEN.dataScreen === 'edit-video';
        const onChoice = editScreen ? currentChoice() : null;
        const modeList = (editScreen
          ? availableChoices().map((choice) => ({id: choice.id, label: choice.label, hint: choice.hint || ''}))
          : []).concat(availableModes()
          .filter((mode) => !(editScreen && choiceCoversMode(mode.id)))
          .map((mode) => ({id: mode.id, label: mode.label, hint: MODE_HINTS[mode.id] || ''})));
        return {
          route: ROUTE,
          mode: onChoice ? onChoice.id : model.mode,
          modes: modeList,
          controls: controlsOf(),
          inputs: inputsOf(),
          missing: missingReasons(why),
          ready: !browserAgentReason() && canMake(),
          summary: {
            service: serviceLabel(),
            engine: engine ? (engine.label || engine.id) : '',
            estimate: destinationText() || ''
          }
        };
      }

      function setMode(id) {
        const choice = SCREEN.dataScreen === 'edit-video'
          ? availableChoices().filter((item) => item.id === id)[0] : null;
        if (choice) {
          chooseChoice(choice);
          model.modelId = '';
          sync();
          paint();
          return Promise.resolve(changed());
        }
        const mode = availableModes().filter((item) => item.id === id)[0];
        if (!mode) return Promise.resolve(refused('No such mode.'));
        model.mode = mode.id;
        /* Another mode has other models: the model that was named does
           not belong to it. */
        model.modelId = '';
        sync();
        paint();
        return Promise.resolve(changed());
      }

      function setControl(name, value) {
        const controls = controlsOf();
        const control = controls[name];
        if (!control) return Promise.resolve(refused('No such control.'));

        if (name === 'service') {
          const reason = browserAgentReason(String(value).split('|')[0]);
          if (reason) return Promise.resolve(refused(reason));
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          /* The service it already runs on is no change: the engine of the
             choice stays (Remove stays Remove). */
          if (found.id === control.value) return Promise.resolve(changed());
          if (isChangeMode()) {
            const flavor = flavorChoices().filter(
              (choice) => choice.id === found.id)[0];
            if (!flavor) return Promise.resolve(refused('No such control.'));
            pickFlavor(flavor);
            return Promise.resolve(changed());
          }
          model.connectorId = found.id;
          sync();
          applyEngineDefaults();
          saveChoices();
          paint();
          return Promise.resolve(changed());
        }

        if (name === 'quality') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          model.quality = found.id;
          /* Another engine is another model: the model that was named
             does not belong to it. */
          model.modelId = '';
          applyEngineDefaults();
          /* A resolution the new model does not make is put back. */
          if (resolutionsOfEngine(found.id).indexOf(model.resolution) < 0) {
            model.resolution = preferredResolution(found.id, resolutionsOfEngine(found.id), startPicturePortrait()) || model.resolution;
          }
          /* The voices of one model are not the voices of another. */
          syncVoices();
          saveChoices();
          paint();
          return Promise.resolve(changed());
        }

        if (name === 'duration') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          model.duration = Number(found.id) || model.duration;
          saveChoices();
          paint();
          return Promise.resolve(changed());
        }

        if (name === 'resolution') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          model.resolution = found.id; model.resolutionChosen = true;
          saveChoices();
          paint();
          return Promise.resolve(changed());
        }

        if (name === 'sound') {
          model.sound = switchOn(value);
          saveChoices();
          paint();
          return Promise.resolve(changed());
        }

        if (name === 'words') {
          model.prompt = String(value === undefined || value === null ? '' : value);
          writeDraft(SCREEN.draftKey, model);
          paint();
          return Promise.resolve(changed());
        }

        if (name === 'who') {
          model.who = String(value === undefined || value === null ? '' : value);
          writeDraft(SCREEN.draftKey, model);
          paint();
          return Promise.resolve(changed());
        }

        if (name === 'app') {
          const found = control.choices.filter(
            (choice) => choice.id === String(value))[0];
          if (!found) return Promise.resolve(refused('No such control.'));
          const app = model.apps.filter((item) => item.id === found.id)[0];
          if (!app) return Promise.resolve(refused('No such control.'));
          chooseApp(app);
          return Promise.resolve(changed());
        }

        if (name.indexOf('app_') === 0) {
          const inputId = name.slice(4);
          const app = currentApp();
          const input = (app && app.inputs || []).filter(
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
          applyApp(false);
          writeDraft(SCREEN.draftKey, model);
          paint();
          return Promise.resolve(changed());
        }

        return Promise.resolve(refused('No such control.'));
      }

      async function pickInput(role, job) {
        const slot = slotsOf().filter((item) => item.role === role)[0];
        /* A library item: a picture of the library or a reference video,
           taken the way the Library tile takes it. */
        if (slot && job && job.source === 'library' && job.id) {
          const isVideo = job.kind === 'video';
          if ((isVideo ? 'video' : 'picture') !== String(slot.media_kind || 'picture')) {
            return refused('That is not what this slot takes.');
          }
          if (isVideo) {
            const took = takePick(slot, {source: 'video_library', id: job.id, media: 'video',
              url: '/api/videos/' + encodeURIComponent(job.id) + '/content'});
            sync();
            paint();
            return took ? changed() : refused(model.message || 'That input was refused.');
          }
          /* A character brings its other views with it. The room of the
             slot and of the whole clip says how many of them come. The
             library is asked for as a list: there is no address for one
             picture of it. */
          let asset = null;
          try {
            const body = await StudioMac.api.get('/api/assets');
            const items = (body && Array.isArray(body.items)) ? body.items : [];
            asset = items.filter((item) =>
              String(item && item.asset_id) === String(job.id))[0] || null;
          } catch (err) {
            return refused(StudioMac.api.messageOf(err));
          }
          if (!asset) return refused('That library item was not found.');
          /* A full slot still accepts a replacement, just as a gallery pick does. */
          const room = pictureRoomLeft(slot) || (pictureRoom(slot) > 0 ? 1 : 0);
          let took = false;
          state.referencePicturesWithin([asset], room).forEach((entry) => {
            if (takePick(slot, {
              source: 'library_asset',
              id: entry.picture.asset_id,
              kind: entry.picture.asset_id === entry.asset.asset_id
                ? String(entry.asset.kind || '') : '',
              media: 'picture',
              url: entry.picture.content_url || ''
            })) took = true;
          });
          /* The words that say how the character looks go into the words
             of the clip, once, and only when a picture of it came. */
          if (took && String((asset && asset.kind) || '') === 'character') {
            const clause = appearanceClause(asset);
            if (clause) model.prompt = withClause(model.prompt, clause);
          }
          sync();
          paint();
          return took ? changed() : refused(model.message || 'That input was refused.');
        }
        if (!slot || !job || !job.job_id) {
          return refused('No such role.');
        }
        const kind = String(slot.media_kind || 'picture');
        const media = String(job.media_type || '');
        const wanted = media === 'video' ? 'video' : (media === 'image' ? 'picture' : '');
        if (!wanted || wanted !== kind) {
          return refused('That is not what this slot takes.');
        }
        let full = null;
        try {
          full = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(job.job_id));
        } catch (err) {
          return refused(StudioMac.api.messageOf(err));
        }
        const artifact = (full && full.artifacts && full.artifacts[0]) || null;
        if (!artifact) return refused('That job has nothing to show.');
        const took = takePick(slot, {
          source: 'job_artifact',
          id: job.job_id,
          artifact_id: artifact.artifact_id,
          ordinal: 0,
          media: kind,
          duration_ms: job.duration_ms,
          url: artifact.url ||
            StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false)
        });
        sync();
        paint();
        if (!took) {
          return refused(model.message || 'That input was refused.');
        }
        /* A clip that is longer than the mode takes is still taken: the
           screen says what will happen to it. */
        const maximum = maxSecondsFor(slot);
        const seconds = Number(job.duration_ms) / 1000;
        if (maximum !== null && isFinite(seconds) && seconds > maximum) {
          return changed({
            warning: 'The clip is longer than this mode takes; it will be trimmed or refused.'
          });
        }
        return changed();
      }

      function clearInput(role, index) {
        const slot = slotsOf().filter((item) => item.role === role)[0];
        if (!slot) return Promise.resolve(refused('No such role.'));
        const list = picksOf(role).slice();
        if (index === undefined || index === null) {
          model.inputs[role] = [];
          /* The picks that wait for a slot with room are put back too,
             or the sync would bring them again. */
          if (model.spare) delete model.spare[role];
        } else {
          const at = Number(index);
          if (!isFinite(at) || at < 0 || at >= list.length) {
            return Promise.resolve(refused('No such input.'));
          }
          const gone = list[at];
          list.splice(at, 1);
          model.inputs[role] = list;
          /* The pick that was taken off is put out of the ones that wait
             for room, or the sync would bring it back. */
          if (model.spare && Array.isArray(model.spare[role])) {
            model.spare[role] = model.spare[role].filter(
              (item) => !samePick(item, gone));
          }
        }
        sync();
        paint();
        return Promise.resolve(changed());
      }

      function clearScreen() {
        clearAll();
        return Promise.resolve(changed());
      }

      /* The Make of this screen, as the button does it. */
      function makeClip() {
        const reason = browserAgentReason();
        if (reason) return Promise.reject(new Error(reason));
        return makeVideo();
      }

      /* The controller of this screen: what the Agent panel talks to. */
      const controller = {
        ready: ready,
        readState: readState,
        setMode: setMode,
        setControl: setControl,
        pickInput: pickInput,
        clearInput: clearInput,
        clear: clearScreen,
        make: makeClip,
        highlight: highlightControl,
        loadCard: loadCard,
        exportCard: exportCard
      };
      const unregisterAgent = StudioMac.agentScreens.register(ROUTE, controller);

      return {
        destroy: function () {
          unregisterAgent();
          model.stopped = true;
          clipEstimates.dispose();
          if (model.browserWork) model.browserWork.controller.abort();
          /* The clocks and the polls of this visit stop here. The clips
             themselves are kept on this device: the next visit finds
             them again. */
          model.jobs.forEach((entry) => {
            if (entry.work) entry.work.stop();
            if (entry.controller) entry.controller.abort();
          });
        }
      };
    }
  };
  }

  /* The length of a clip that is nearest to the one an app asks for. The
     smaller one wins when two are as near. */
  function nearestDuration(choices, seconds) {
    const list = Array.isArray(choices) ? choices : [];
    if (!list.length) return undefined;
    const wanted = Number(seconds);
    if (!isFinite(wanted)) return list[0];
    let best = list[0];
    let bestGap = Math.abs(Number(list[0]) - wanted);
    for (let index = 1; index < list.length; index += 1) {
      const gap = Math.abs(Number(list[index]) - wanted);
      if (gap < bestGap ||
          (gap === bestGap && Number(list[index]) < Number(best))) {
        best = list[index];
        bestGap = gap;
      }
    }
    return best;
  }

  /* H3's small canvas is its draft. A starting portrait turns that canvas
     upright; all larger published canvases remain choices. */
  function preferredResolution(engineId, choices, portrait) {
    const list = Array.isArray(choices) ? choices : [];
    const draft = portrait ? '480x832' : '832x480';
    if (String(engineId || '').toLowerCase().indexOf('h3') >= 0 && list.indexOf(draft) >= 0) {
      return draft;
    }
    return list[0];
  }

  /* The shapes a clip may be made in, in the order they are shown: the
     one that lies down, the one that stands up, the one that is
     square, and the one that is a little taller than it is wide. */
  const CLIP_SHAPES = [
    {id: 'landscape', label: 'Landscape'},
    {id: 'portrait', label: 'Portrait'},
    {id: 'square', label: 'Square'},
    {id: 'tall', label: '4:5'}
  ];

  /* The ratios a shape may be named by. A size is named after the one
     of these it is nearest to. */
  const CLIP_RATIOS = [
    {label: '16:9', value: 16 / 9},
    {label: '9:16', value: 9 / 16},
    {label: '1:1', value: 1},
    {label: '4:5', value: 4 / 5},
    {label: '5:4', value: 5 / 4},
    {label: '4:3', value: 4 / 3},
    {label: '3:4', value: 3 / 4},
    {label: '2:3', value: 2 / 3},
    {label: '3:2', value: 3 / 2}
  ];

  /* One size of a model, read out of a name like "1344x768". A name
     that does not say that is no size a picker can group. */
  function clipSizeOf(name) {
    const match = /^(\d+)x(\d+)$/.exec(String(name || '').trim());
    if (!match) return null;
    const width = Number(match[1]);
    const height = Number(match[2]);
    if (!width || !height) return null;
    return {id: String(name), width: width, height: height, pixels: width * height};
  }

  /* The shape a size is: it lies down, it stands up, it is square, or
     it is a little taller than it is wide. */
  function clipFrameOf(size) {
    if (size.width > size.height) return 'landscape';
    if (size.width === size.height) return 'square';
    return (size.width / size.height) < 0.75 ? 'portrait' : 'tall';
  }

  /* The ratio of a size, by the one of the known ratios it is nearest
     to. The ratio is the reduced one: 1344x768 is seven by four, and
     that is nearest to sixteen by nine. */
  function clipRatioOf(size) {
    let divisor = size.width;
    let rest = size.height;
    while (rest) {
      const next = divisor % rest;
      divisor = rest;
      rest = next;
    }
    const value = (size.width / divisor) / (size.height / divisor);
    let nearest = CLIP_RATIOS[0];
    let gap = Infinity;
    CLIP_RATIOS.forEach((ratio) => {
      const distance = Math.abs(ratio.value - value);
      if (distance < gap) {
        gap = distance;
        nearest = ratio;
      }
    });
    return nearest.label;
  }

  /* The name of a size of a shape: the smallest is Small, the one
     after it Medium, and then Large, XL and so on. Two sizes are Small
     and Large; one size of a shape has no name at all. */
  function clipTierLabel(index, count) {
    if (count < 2) return '';
    if (count === 2) return index === 0 ? 'Small' : 'Large';
    if (index < 3) return ['Small', 'Medium', 'Large'][index];
    return 'X'.repeat(index - 2) + 'L';
  }

  /* The shapes of a model: one group for each shape and ratio it makes,
     with the sizes of the group from the smallest to the largest. A
     model whose sizes are not all in pixels has no groups: it keeps the
     plain row of chips. */
  function clipSizeGroups(names) {
    const sizes = (names || []).map(clipSizeOf);
    if (!sizes.length) return null;
    for (const size of sizes) {
      if (!size) return null;
    }
    const groups = [];
    CLIP_SHAPES.forEach((shape) => {
      const inShape = sizes.filter((size) => clipFrameOf(size) === shape.id);
      if (!inShape.length) return;
      const byRatio = [];
      inShape.forEach((size) => {
        const ratio = clipRatioOf(size);
        let group = byRatio.filter((item) => item.ratio === ratio)[0];
        if (!group) {
          group = {shape: shape, ratio: ratio, sizes: []};
          byRatio.push(group);
        }
        group.sizes.push(size);
      });
      byRatio.forEach((group) => {
        group.sizes.sort((one, other) => (one.pixels - other.pixels) ||
          (one.width - other.width) || (one.height - other.height));
        group.key = shape.id + '-' + group.ratio.replace(/:/g, '-');
        /* A shape with two ratios says which ratio it is on the chip. */
        group.chipLabel = byRatio.length > 1 ?
          shape.label + ' ' + group.ratio : shape.label;
        /* The line under the rows names the shape and its ratio. */
        group.readoutLabel = group.ratio === shape.label ? shape.label :
          shape.label + ' ' + group.ratio;
        groups.push(group);
      });
    });
    return groups;
  }

  /* The styles a clip may be redrawn in: the same looks and artists as
     a picture's "Change the style". A look is said as "a <look> style";
     an artist carries its own words. */
  function styleChoices() {
    const styles = StudioMac.styles || {};
    const phraseOf = styles.lookPhrase || ((name) => 'a ' + name + ' style');
    const looks = (styles.looks || []).map((name) => ({name: name, phrase: phraseOf(name)}));
    const artists = (styles.artists || []).map((item) => ({name: item.name, phrase: item.phrase}));
    return {looks: looks, artists: artists};
  }

  /* The words of a clip restyle: the clip keeps what moves in it. */
  function styleWords(phrase) {
    const words = String(phrase || '').trim().replace(/[.\s]+$/, '');
    if (!words) return '';
    return 'Restyle this clip in ' + words + '. Keep the same people, motion and camera.';
  }

  /* The question the Mac is asked about the time of a clip edit. A clip
     whose length is not known is not asked about. */
  function clipEstimateQuery(choice) {
    const info = choice || {};
    const duration = Number(info.sourceDurationMs);
    if (!(duration > 0)) return null;
    const query = {
      connectorId: String(info.connectorId || ''),
      capability: String(info.capability || ''),
      engineId: String(info.engineId || ''),
      sourceDurationMs: duration,
      videoResolution: String(info.videoResolution || '480p')
    };
    const videoDuration = Number(info.videoDurationS);
    if (videoDuration > 0) query.videoDurationS = videoDuration;
    const width = Number(info.width) || 0;
    const height = Number(info.height) || 0;
    if (width > 0 && height > 0) {
      query.width = width;
      query.height = height;
    }
    return query;
  }

  /* The time the Mac says a clip edit takes, or nothing. The question
     is asked for by the caller: the shape of the clip is decided once,
     and the same question is the key of the answer. */
  function requestClipEstimate(choice) {
    return requestEstimate(clipEstimateQuery(choice));
  }

  async function requestEstimate(query) {
    if (!query) return null;
    if (!StudioMac.api || typeof StudioMac.api.estimate !== 'function') return null;
    const answer = await StudioMac.api.estimate(query);
    if (!answer || typeof answer.estimate_s !== 'number') return null;
    return answer;
  }

  /* The words for the time a clip edit takes: the range the Mac said. */
  function clipEstimateWords(estimate) {
    const info = estimate || {};
    const low = Number(info.low_s);
    const high = Number(info.high_s);
    if (!isFinite(low) || !isFinite(high)) return '';
    return StudioMac.fmt.rangeWords(low, high) + ' to make';
  }

  /* The apps of the clip picker, drawn into the row of chips: the apps of
     a group under the name of the group, and the apps with no group of
     their own as they were. The search holds across every app, and a
     group whose apps are all gone keeps no heading. */
  function drawAppChips(row, apps, query, chosenId, onChoose) {
    ui.clear(row);
    StudioMac.apps.groupsOf(StudioMac.apps.search(apps, query)).forEach((group) => {
      if (group.name) row.appendChild(appGroupHeading(group.name));
      group.apps.forEach((app) => {
        const chip = ui.button('chip', app.name, () => onChoose(app), {
          testid: 'animate-app',
          title: app.summary || ''
        });
        chip.setAttribute('data-option-id', app.id);
        if (app.id === chosenId) chip.classList.add('is-on');
        row.appendChild(chip);
      });
    });
  }

  /* The name of a group of apps: a small heading over the apps of it. */
  function appGroupHeading(name) {
    const head = ui.el('div', 'field-label', name);
    head.setAttribute('data-testid', 'apps-group-' + String(name).toLowerCase());
    /* The heading is a line of its own, above the chips of the group. */
    head.style.flexBasis = '100%';
    return head;
  }

  StudioMac.screens['#animate'] = videoScreen('make');
  StudioMac.screens['#edit-video'] = videoScreen('edit');

  /* The parts of this screen that are pure: the voices of a model and
     the words that name them, and the tags of a provider that counts
     from zero. */
  StudioMac.animate = {
    voiceGroup: voiceGroup,
    withVoice: withVoice,
    withVoiceClause: withVoiceClause,
    wordsInStyle: wordsInStyle,
    styleChoices: styleChoices,
    styleWords: styleWords,
    shownPresets: shownPresets,
    shownStarters: shownStarters,
    toggledNames: toggledNames,
    editModes: VIDEO_SCREENS.edit.modes.slice(),
    failureNote: failureNote,
    nearestDuration: nearestDuration,
    preferredResolution: preferredResolution,
    clipSizeGroups: clipSizeGroups,
    clipSizeOf: clipSizeOf,
    clipTierLabel: clipTierLabel,
    savedVideoDefaults: savedVideoDefaults,
    clipEstimateQuery: clipEstimateQuery,
    requestClipEstimate: requestClipEstimate,
    clipEstimateWords: clipEstimateWords,
    ownerOfEngine: ownerOfEngine,
    choiceEngines: choiceEngines,
    choiceCoversMode: choiceCoversMode,
    wordsRestyleMembers: wordsRestyleMembers,
    pickForChoice: pickForChoice,
    videoContract: videoContract,
    videoOffers: videoOffers,
    drawAppChips: drawAppChips
  };
})(window);
