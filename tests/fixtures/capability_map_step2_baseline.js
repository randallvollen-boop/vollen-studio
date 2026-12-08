// Frozen pre-migration oracle for the Step 2 parity test; never edit it to make new code pass.
/* Studio Mac — the capability map.

   What the switched-on services can do, by task, in the words the operator
   uses. The table below is the only hand-written part: the services, the
   engines, the lengths and the sizes come from the studio itself, so the
   map never says more than the services that are running do.

   The Agent looks a task up here before it fills a screen. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  /* One task the operator may ask for.

     id: how the task is named in the code.
     name: what the operator would call it.
     words: other things the operator may say.
     screen: where the task is done.
     choice: the choice of the screen (Edit video has four).
     mode: the mode of the screen, when it has one.
     capabilities: what a service must publish to do the task.
     engines: the engines that do it, when only some of them do.
     also: another way to do the task, on a service of its own.
     only: the services the screen offers for it, when it offers only some.
     not: the services the screen hides for it.
     how: what the operator is told to do. */
  const TASKS = [
    {
      id: 'picture_from_words',
      name: 'Make a picture from words',
      words: ['make a picture', 'new picture', 'picture from words', 'generate an image',
        'make an image', 'draw a picture', 'picture'],
      screen: '#create',
      capabilities: ['t2i']
    },
    {
      id: 'picture_edit',
      name: 'Change a picture',
      words: ['edit a picture', 'edit the picture', 'change a picture', 'change the picture',
        'edit a photo', 'photo edit', 'redraw'],
      screen: '#photo-edits',
      mode: 'free',
      capabilities: ['edit']
    },
    {
      id: 'clip_from_words',
      name: 'Make a clip from words',
      words: ['make a clip', 'animate a clip', 'new clip', 'clip from words', 'make a video', 'video from words',
        'clip'],
      screen: '#animate',
      mode: 't2v',
      capabilities: ['t2v']
    },
    {
      id: 'clip_from_picture',
      name: 'Make a clip from a picture',
      words: ['animate a picture', 'animate this picture', 'clip from a picture',
        'make a clip from a picture', 'picture to clip', 'turn a picture into a clip'],
      screen: '#animate',
      mode: 'i2v',
      capabilities: ['i2v']
    },
    {
      id: 'first_last_frame',
      name: 'Make a clip from a first and a last picture',
      words: ['first and last frame', 'first and last picture', 'start and end frame',
        'first last frame'],
      screen: '#animate',
      mode: 'first_last',
      capabilities: ['first_last']
    },
    {
      id: 'clip_with_references',
      name: 'Keep the same character in a clip',
      words: ['same character', 'reference pictures', 'with references', 'keep the same person',
        'consistent character'],
      screen: '#animate',
      mode: 'refs',
      capabilities: ['refs'],
      how: "To animate a character from a reference card: Animate > the references mode, pick the card as a reference picture (not the start frame), and say 'Preserve the exact facial identity, body proportions and appearance from <Picture 1>' plus what they wear."
    },
    {
      id: 'character_swap',
      name: 'Put another person in the clip',
      words: ['character swap', 'swap the person', 'replace the person', 'face swap', 'swap',
        'put another person in the clip', 'put a person in the clip'],
      screen: '#edit-video',
      choice: 'character_swap',
      capabilities: ['replace'],
      how: 'Edit video > Character swap: the picture you pick is the person you want in the clip.',
      also: [{
        capability: 'restyle',
        connector: 'xai_grok',
        engine: 'standard',
        label: 'Grok edit',
        how: "Edit video > Change with words (Grok edit): say 'replace <who> with <new person>'. Grok's edit takes no reference picture; describe the new person in words."
      }]
    },
    {
      id: 'remove',
      name: 'Take something out of the clip',
      words: ['remove something', 'remove an object', 'take something out', 'erase something',
        'remove'],
      screen: '#edit-video',
      choice: 'remove',
      capabilities: ['box_redo'],
      engines: ['remove'],
      how: 'Edit video > Remove: name what to remove; the clip is filled where it was.'
    },
    {
      id: 'change_clip_with_words',
      name: 'Change the clip with words',
      words: ['change the clip with words', 'change a clip with words', 'say what to change',
        'change with words', 'words change'],
      screen: '#edit-video',
      choice: 'words_change',
      capabilities: ['video_edit'],
      how: 'Edit video > Change with words: say what should change; the rest of the clip stays.',
      also: [{
        capability: 'restyle',
        connector: 'xai_grok',
        engine: 'standard',
        label: 'Grok edit',
        how: 'Edit video > Change with words (Grok edit): say what should change; the rest of the clip stays.'
      }]
    },
    {
      id: 'new_look',
      name: 'Give the clip a new look',
      words: ['new look', 'change the look', 'restyle the clip', 'different style', 'into anime',
        'into a cartoon', 'cartoon style', 'anime style'],
      screen: '#edit-video',
      mode: 'restyle',
      capabilities: ['restyle'],
      /* Grok's restyle is shown as Change with words, not as New look. */
      not: ['xai_grok'],
      how: 'Edit video > More > New look: the whole clip changes its look.'
    },
    {
      id: 'extend',
      name: 'Carry the clip on',
      words: ['extend the clip', 'continue the clip', 'carry on', 'make it longer'],
      screen: '#edit-video',
      mode: 'extend',
      capabilities: ['extend']
    },
    {
      id: 'upscale',
      name: 'Make it bigger',
      words: ['upscale', 'make it bigger', 'bigger picture', 'higher resolution', 'enlarge'],
      screen: '#upscale',
      capabilities: ['upscale', 'browser_upscale']
    },
    {
      id: 'sound_effects',
      name: 'Make a sound from words',
      words: ['sound effect', 'sound effects', 'make a sound', 'music from words'],
      screen: '#sound-effects',
      capabilities: ['sfx']
    },
    {
      id: 'add_sound',
      name: 'Add sound to a clip',
      words: ['add sound', 'soundtrack', 'add music to a clip', 'put sound on a clip',
        'mix sound into a clip'],
      screen: '#add-sound',
      capabilities: ['add_sound']
    },
    {
      id: 'join',
      name: 'Join clips into one',
      words: ['join clips', 'join the clips', 'put clips together', 'stitch clips'],
      screen: '#edit-video',
      mode: 'join',
      capabilities: ['join']
    },
    {
      id: 'frame_from_clip',
      name: 'Take a picture from a clip',
      words: ['take a frame', 'frame from a clip', 'picture from a clip', 'grab a frame',
        'still from a clip'],
      screen: '#frame',
      capabilities: ['frame']
    },
    {
      id: 'cut_out',
      name: 'Cut out the background',
      words: ['cut out', 'cut the background out', 'remove the background', 'transparent picture',
        'cut out the person'],
      screen: '#cutout',
      capabilities: ['cutout', 'video_cutout']
    },
    {
      id: 'describe',
      name: 'Describe a picture',
      words: ['describe a picture', 'describe the picture', 'what is in this picture',
        'words about a picture'],
      screen: '#describe',
      capabilities: ['describe']
    },
    {
      id: 'long_clip',
      name: 'Make a long clip',
      words: ['long video', 'long clip', 'long take', 'make a long video'],
      screen: '#edit-video',
      mode: 'long_video',
      capabilities: ['long_video']
    },
    {
      id: 'reference_card',
      name: 'Make a reference card',
      words: ['reference card', 'character sheet', 'pose sheet', 'new poses of one person'],
      screen: '#ref-card',
      capabilities: ['edit'],
      how: 'Reference card: pick the picture, choose the template, then it is ready.'
    }
  ];

  /* The words that say nothing of the task. */
  const STOP_WORDS = ['a', 'an', 'the', 'of', 'my', 'me', 'it', 'to', 'in', 'on', 'with',
    'and', 'for', 'from', 'that', 'this', 'into', 'is', 'are', 'be'];

  /* The words that many tasks share: they are counted, but they never
     carry a match of their own. */
  const COMMON_WORDS = ['picture', 'clip', 'video', 'image', 'words', 'person', 'new'];

  /* ---- the services ---------------------------------------------------- */

  function connectors() {
    const state = StudioMac.state;
    if (!state || typeof state.connectors !== 'function') return [];
    const list = state.connectors();
    return Array.isArray(list) ? list : [];
  }

  /* The capability of a service that does the task, and its id. */
  function capabilityOf(connector, capabilityIds) {
    if (!connector || !Array.isArray(connector.capabilities)) return null;
    const wanted = Array.isArray(capabilityIds) ? capabilityIds : [capabilityIds];
    for (const capabilityId of wanted) {
      const found = connector.capabilities.filter(
        (item) => item && item.id === capabilityId
      )[0];
      if (found) return {id: capabilityId, spec: found};
    }
    return null;
  }

  /* A service that may run right now. */
  function isReady(connector) {
    if (!connector) return false;
    if (String(connector.state || '') !== 'active') return false;
    if (connector.configured === false) return false;
    return true;
  }

  /* Why a service may not run, in words. */
  function reasonOf(connector) {
    const reason = String((connector && connector.health_reason) || '');
    if (reason) return reason;
    if (connector && connector.configured === false) return 'It has no key yet.';
    return 'It is not ready right now.';
  }

  function serviceName(connector) {
    return String((connector && connector.label) || (connector && connector.id) || '');
  }

  /* The lengths an engine may be made in: the ones the models of the
     capability declare, and nothing else. */
  function durationsOf(capability, engineId) {
    const models = (capability && Array.isArray(capability.models)) ? capability.models : [];
    const found = new Set();
    models.forEach((model) => {
      if (!model || String(model.engine_id || '') !== String(engineId)) return;
      if (!Array.isArray(model.durations_s)) return;
      model.durations_s.forEach((seconds) => {
        const number = Number(seconds);
        if (isFinite(number) && number > 0) found.add(number);
      });
    });
    return Array.from(found).sort((one, other) => one - other);
  }

  /* The sizes an engine offers, as they are published. */
  function sizesOf(engine) {
    const list = (engine && Array.isArray(engine.sizes)) ? engine.sizes : [];
    return list.map((size) => {
      const item = size || {};
      const out = {};
      if (typeof item.width === 'number') out.width = item.width;
      if (typeof item.height === 'number') out.height = item.height;
      if (item.shape) out.shape = String(item.shape);
      if (item.tier) out.tier = String(item.tier);
      return out;
    }).filter((item) => Object.keys(item).length > 0);
  }

  /* Whether a capability carries pictures with the request. A capability
     that takes none says nothing about how many pictures it takes. */
  function takesPictures(capability) {
    if (!capability) return false;
    if (Number(capability.max_refs) > 0) return true;
    if (Number(capability.max_reference_images) > 0) return true;
    return false;
  }

  /* How many pictures an engine may carry on this Mac. */
  function maxRefsOf(engine, capabilityId) {
    const state = StudioMac.state;
    if (!state || typeof state.maxReferences !== 'function') return 0;
    const number = Number(state.maxReferences(engine, capabilityId, engine && engine.id));
    return isFinite(number) && number > 0 ? number : 0;
  }

  /* The engines of a capability, as the map gives them. A field that the
     service does not publish is left out: it is never made up. */
  function engineEntries(capability, capabilityId) {
    const list = (capability && Array.isArray(capability.engines)) ? capability.engines : [];
    return list.filter((engine) => engine && engine.id).map((engine) => {
      const entry = {id: String(engine.id), label: String(engine.label || engine.id)};
      const durations = durationsOf(capability, engine.id);
      if (durations.length) entry.durations = durations;
      const sizes = sizesOf(engine);
      if (sizes.length) entry.sizes = sizes;
      const maxRefs = takesPictures(capability) ? maxRefsOf(engine, capabilityId) : 0;
      if (maxRefs > 0) entry.maxRefs = maxRefs;
      return entry;
    });
  }

  /* ---- the tasks ------------------------------------------------------- */

  function tasks() {
    const list = connectors();
    return TASKS.map((task) => {
      const routes = [];
      const notReady = [];
      list.forEach((connector) => {
        if (!connector || !connector.id) return;
        /* The in-page tools are not services: only the upscaler of them
           is a task of its own. */
        if (String(connector.kind || '') === 'browser' && task.id !== 'upscale') return;
        /* The map says what the screen says: a service the screen does
           not offer for this task is not a way to do it. */
        if (Array.isArray(task.only) && task.only.indexOf(String(connector.id)) < 0) return;
        if (Array.isArray(task.not) && task.not.indexOf(String(connector.id)) >= 0) return;
        const found = capabilityOf(connector, task.capabilities);
        if (!found) return;
        if (!isReady(connector)) {
          notReady.push({
            service: serviceName(connector),
            connectorId: String(connector.id),
            reason: reasonOf(connector)
          });
          return;
        }
        let engines = engineEntries(found.spec, found.id);
        if (Array.isArray(task.engines) && task.engines.length) {
          engines = engines.filter((engine) => task.engines.indexOf(engine.id) >= 0);
          /* A service whose engines cannot do this task does not do it. */
          if (!engines.length) return;
        }
        const route = {
          service: serviceName(connector),
          connectorId: String(connector.id),
          engines: engines
        };
        if (task.how) route.how = String(task.how);
        routes.push(route);
      });
      /* Another way to do the task, on a service of its own. */
      (task.also || []).forEach((also) => {
        const connector = list.filter(
          (item) => item && item.id === also.connector
        )[0];
        if (!connector) return;
        const found = capabilityOf(connector, [also.capability]);
        if (!found) return;
        if (!isReady(connector)) {
          notReady.push({
            service: serviceName(connector),
            connectorId: String(connector.id),
            reason: reasonOf(connector)
          });
          return;
        }
        let engines = engineEntries(found.spec, found.id);
        if (also.engine) {
          const kept = engines.filter((engine) => engine.id === also.engine);
          if (kept.length) engines = kept;
        }
        const route = {
          service: serviceName(connector),
          connectorId: String(connector.id),
          engines: engines
        };
        if (also.how) route.how = String(also.how);
        routes.push(route);
      });
      return {
        id: task.id,
        name: task.name,
        screen: task.screen,
        choice: task.choice || task.mode || null,
        available: routes.length > 0,
        routes: routes,
        notReady: notReady
      };
    });
  }

  /* ---- the lookup ------------------------------------------------------ */

  function tokens(text) {
    return String(text || '').toLowerCase().split(/[^a-z0-9]+/).filter((word) => {
      if (!word) return false;
      return STOP_WORDS.indexOf(word) < 0;
    });
  }

  /* The words of a task: its name, its id and every other way of saying
     it. */
  function keyTokens(task) {
    const words = [task.name, String(task.id || '').replace(/_/g, ' ')].concat(
      Array.isArray(task.words) ? task.words : []
    );
    const found = new Set();
    words.forEach((word) => {
      tokens(word).forEach((token) => found.add(token));
    });
    return found;
  }

  /* Whether the words the operator used are about this task. */
  function matchesTask(task, wanted) {
    if (!wanted) return false;
    const id = String(task.id || '').toLowerCase();
    if (id && wanted.indexOf(id) >= 0) return true;
    if (id && wanted.indexOf(id.replace(/_/g, ' ')) >= 0) return true;
    const name = String(task.name || '').toLowerCase();
    if (name && wanted.indexOf(name) >= 0) return true;
    const words = Array.isArray(task.words) ? task.words : [];
    for (const word of words) {
      const text = String(word || '').toLowerCase();
      if (text && wanted.indexOf(text) >= 0) return true;
    }
    /* Two words of the task among the words of the operator are enough,
       and one of them must be a word of its own. */
    const said = new Set(tokens(wanted));
    let shared = 0;
    let own = 0;
    keyTokens(task).forEach((token) => {
      if (!said.has(token)) return;
      shared += 1;
      if (COMMON_WORDS.indexOf(token) < 0) own += 1;
    });
    return shared >= 2 && own >= 1;
  }

  /* The task the operator means, and what the services can do. */
  /* A task id finds that task; words find up to three tasks. The menu of
     every task (id, name, whether it can be done here) always comes back,
     so the Agent can ask again by id when the words matched nothing or
     the wrong thing. */
  function find(text) {
    const wanted = String(text || '').toLowerCase().trim();
    const all = tasks();
    let matches = all.filter((task) => task.id === wanted);
    if (!matches.length) {
      TASKS.forEach((definition, index) => {
        if (matches.length >= 3) return;
        if (matchesTask(definition, wanted)) matches.push(all[index]);
      });
    }
    const available = all.filter((task) => task.available)
      .map((task) => task.name).slice(0, 12);
    const menu = all.map((task) => ({id: task.id, name: task.name, available: task.available}));
    return {matches: matches, available: available, menu: menu};
  }

  StudioMac.capabilityMap = {tasks: tasks, find: find};
})(window);
