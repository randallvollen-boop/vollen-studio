/* Studio Mac — in-memory session state.
   The bootstrap payload is the only authority for what a tool, connector,
   engine or size may offer. Session results and handoffs live in memory
   only: a reload clears them. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};
  const THEME_KEY = 'studio-mac-theme';

  /* The screen the app opens on when the address names none. The router
     has the same one: it is the app's own default, and an edition says
     another. */
  const DEFAULT_SCREEN = 'create';

  /* The screen registry. It lives here so that a screen loaded before the
     router can register itself. */
  StudioMac.screens = StudioMac.screens || {};

  const state = {
    bootstrap: null,
    settings: null,
    preferences: null,
    preferencesReady: null,
    results: [],
    handoff: null,
    create: null,
    ready: null
  };

  /* ---- bootstrap --------------------------------------------------------- */

  function load() {
    if (!state.ready) {
      state.ready = StudioMac.api.get('/api/bootstrap').then((body) => {
        state.bootstrap = body || {};
        return state.bootstrap;
      }, (err) => {
        state.ready = null;
        throw err;
      });
    }
    return state.ready;
  }

  /* The bootstrap again: a change on this Mac may have moved what it
     says - the limits of the engines move with the operator's own
     settings - so the payload is fetched once more. */
  function reload() {
    state.ready = null;
    return load();
  }

  function tools() {
    return (state.bootstrap && Array.isArray(state.bootstrap.tools)) ? state.bootstrap.tools : [];
  }

  function tool(toolId) {
    const found = tools().filter((item) => item && item.id === toolId);
    return found.length ? found[0] : null;
  }

  function connectors() {
    return (state.bootstrap && Array.isArray(state.bootstrap.connectors))
      ? state.bootstrap.connectors : [];
  }

  function connector(connectorId) {
    const found = connectors().filter((item) => item && item.id === connectorId);
    return found.length ? found[0] : null;
  }

  /* The outcomes the operator may ask for: the catalog of what can be
     done and where. It is read every time it is asked for, so that a
     bootstrap that was fetched again brings the table of now and not
     the one that was here before. */
  function outcomes() {
    return (state.bootstrap && Array.isArray(state.bootstrap.outcomes))
      ? state.bootstrap.outcomes : [];
  }

  /* The tasks this Mac's edition took away. They are named and nothing
     else: the map uses them to say that a task is not in this edition,
     and they carry no route that could be made. They are read every
     time they are asked for, like the outcomes above. */
  function excludedOutcomes() {
    return (state.bootstrap && Array.isArray(state.bootstrap.excluded_outcomes))
      ? state.bootstrap.excluded_outcomes : [];
  }

  /* ---- the edition ------------------------------------------------------ */

  /* The edition of this Mac: the services and the screens it has, as
     the server published them. It is null when this Mac is the whole
     product, and then nothing is taken away and nothing is added. */
  function edition() {
    const book = state.bootstrap && state.bootstrap.edition;
    if (!book || typeof book !== 'object') return null;
    return book;
  }

  /* Whether this Mac shows that screen.

     The address of a screen may carry its '#': both forms name the
     same screen. A Mac with no edition shows every screen it has. */
  function allowsScreen(screenId) {
    const book = edition();
    if (!book) return true;
    const screens = Array.isArray(book.screens) ? book.screens : [];
    const wanted = String(screenId || '').replace(/^#/, '').trim();
    return screens.indexOf(wanted) >= 0;
  }

  /* The screen this Mac opens on: the one its edition names, or the
     screen the app has always opened on. */
  function startScreen() {
    const book = edition();
    const wanted = book && book.start_screen
      ? String(book.start_screen) : DEFAULT_SCREEN;
    return wanted.replace(/^#/, '').trim();
  }

  /* Whether this Mac may use that service. A Mac with no edition may
     use every service it has. */
  function allowsService(serviceId) {
    const book = edition();
    if (!book) return true;
    const services = Array.isArray(book.services) ? book.services : [];
    return services.indexOf(String(serviceId || '')) >= 0;
  }

  /* One capability of one service. The names are canonical: the registry
     publishes `t2i` and `edit` itself, so there is nothing to work out
     here and nothing to disagree about. */
  function capability(connectorId, capabilityId) {
    const spec = connector(connectorId);
    if (!spec || !Array.isArray(spec.capabilities)) return null;
    const found = spec.capabilities.filter((item) => item && item.id === capabilityId);
    return found.length ? found[0] : null;
  }

  function engine(connectorId, capabilityId, engineId) {
    const cap = capability(connectorId, capabilityId);
    if (!cap || !Array.isArray(cap.engines)) return null;
    const found = cap.engines.filter((item) => item && item.id === engineId);
    return found.length ? found[0] : null;
  }

  /* A connector that can actually run the capability right now. */
  function eligible(operationId, inputRoles) {
    const roles = Array.isArray(inputRoles) ? inputRoles.map(String) : null;
    return connectors().filter((spec) => {
      if (!spec || spec.kind === 'browser') return false;
      if (spec.state !== 'active' || spec.configured !== true) return false;
      const cap = capability(spec.id, operationId);
      if (!cap) return false;
      if (roles === null) return true;
      const required = Array.isArray(cap.required_roles) ? cap.required_roles : [];
      const optional = Array.isArray(cap.optional_roles) ? cap.optional_roles : [];
      const allowed = required.concat(optional);
      if (!required.every((role) => roles.indexOf(role) >= 0)) return false;
      if (!roles.every((role) => allowed.indexOf(role) >= 0)) return false;
      const imageRoles = ['start_frame', 'end_frame', 'reference_image', 'reference_images'];
      const videoRoles = ['source_video', 'motion_video'];
      const imageCount = roles.filter((role) => imageRoles.indexOf(role) >= 0).length;
      const videoCount = roles.filter((role) => videoRoles.indexOf(role) >= 0).length;
      if (Number(cap.max_reference_images || 0) < imageCount) return false;
      if (Number(cap.max_reference_videos || 0) < videoCount) return false;
      return true;
    });
  }

  function localConnector() {
    const found = connectors().filter((spec) => spec && spec.kind === 'local');
    return found.length ? found[0] : null;
  }

  /* The service a screen starts on.

     The choice of the operator comes first: the service they picked on
     this screen, or the one a draft, a hand-over or a recipe named. Then
     the service they saved for that screen in Settings, when this Mac
     offers it. Then the first service the Mac publishes, so that a Mac
     with one service - only Grok, only ChatGPT - still opens on it. A
     screen with no service at all says so. */
  function pickRunOn(list, current, saved) {
    const services = Array.isArray(list) ? list : [];
    const offers = (id) => id !== null && id !== undefined && id !== '' &&
      services.some((spec) => spec && spec.id === id);
    if (current && offers(current)) return current;
    if (saved && offers(saved)) return saved;
    if (!services.length) return null;
    const first = services[0] && services[0].id;
    return first === undefined || first === null ? null : first;
  }

  /* Whether the picture service is somewhere else than this Mac.

     A ComfyUI on another machine of the operator's own keeps its own
     folders: the screens that read a folder of this Mac (the ComfyUI
     output folder, the LoRA library) are not offered then. */
  function comfyIsRemote() {
    const spec = connector('local_comfy');
    if (!spec) return false;
    const privacy = String(spec.privacy_class || '');
    return privacy === 'private_network' || privacy === 'offbox_media';
  }

  /* ---- the engine and the LoRAs ------------------------------------------ */
  /* The pure operations of the screens: what an engine is called, whether
     it may run here, how many pictures it may carry, and what the list of
     the operator's LoRAs looks like. A screen keeps the repaint and the
     draft; the rules are here, so that Quick Create and Photo edits say
     the same thing. */

  /* How many pictures a request may carry when this Mac says nothing. */
  const SHIPPED_REFERENCE_LIMIT = 3;

  /* How many LoRAs one picture may carry. The Mac refuses a fifth one. */
  const MAX_LORAS = 4;

  /* Why an engine cannot run here, in words the operator knows. */
  function engineReason(engine) {
    const reason = String((engine && engine.unavailable_reason) || '');
    if (!reason) return '';
    if (reason.toLowerCase().indexOf('proven') >= 0) return 'Not tested here';
    return reason;
  }

  /* Whether an engine may be used here: it is offered, it has been proven
     on this Mac, and nothing says it cannot run. */
  function engineUsable(engine) {
    if (!engine) return false;
    if (engine.proven === false) return false;
    if (engine.unavailable_reason) return false;
    return true;
  }

  /* The name of an engine, said by what it does. */
  function engineLabel(engine) {
    return String((engine && engine.label) || (engine && engine.id) || '');
  }

  /* The name of an engine this capability does not offer: its id, said
     the way a name is said. */
  function engineNameOf(id) {
    const text = String(id || '');
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : '';
  }

  /* The engine the request rides.

     The engine that was named comes first, and then the one the operator
     saved, when this Mac has it. An engine that cannot run here is not
     kept: another engine takes its place.

     The answer says which engine was wanted and which one is used, so
     that the screen can say when one took the place of the other. */
  function chooseEngine(engines, options) {
    const opts = options || {};
    const list = Array.isArray(engines) ? engines : [];
    let engine = list.filter((item) => item && item.id === opts.wantedId)[0] || null;
    if (!engine && opts.savedId) {
      engine = list.filter((item) => item && item.id === opts.savedId)[0] || null;
    }
    const wanted = engine;
    const wantedId = engine ? engine.id : String(opts.wantedId || opts.savedId || '');
    if (!engineUsable(engine)) {
      const usable = list.filter(engineUsable);
      engine = usable.length ? usable[0] : (list[0] || null);
    }
    return {
      engine: engine,
      wanted: wanted,
      wantedId: wantedId,
      replaced: !!(wantedId && engine && engine.id !== wantedId)
    };
  }

  /* How many pictures an engine may carry on this Mac: the model says
     what it can take and the operator says how many this Mac will do.
     The bootstrap carries the limit of every engine, so the number is
     never guessed here. */
  function maxReferences(engine, capability, engineId) {
    const limits = (state.bootstrap && state.bootstrap.limits) || {};
    const perEngine = limits.max_references_per_engine || {};
    const wanted = perEngine[String((engine && engine.id) || engineId || '')];
    if (typeof wanted === 'number' && wanted > 0) return wanted;
    const studio = limits.max_references;
    if (typeof studio === 'number' && studio > 0) return studio;
    const limit = engine && typeof engine.max_refs === 'number' ? engine.max_refs : 0;
    if (capability === 'edit' && limit > 0) return limit;
    return SHIPPED_REFERENCE_LIMIT;
  }

  /* ---- the pictures of a library item ---- */

  /* The pictures of one library pick. A character has a set of ordered
     pictures - the first one is the front - and every other picture of
     a library brings itself. */
  function referencePictures(asset) {
    const list = (asset && Array.isArray(asset.reference_images))
      ? asset.reference_images : [];
    if (list.length) return list.slice();
    if (!asset || !asset.asset_id) return [];
    return [{
      asset_id: String(asset.asset_id),
      content_url: asset.content_url || '',
      thumbnail_url: asset.thumbnail_url || ''
    }];
  }

  /* The pictures a set of library picks brings, and the library item
     each of them came from.

     Every pick keeps its own front picture: a pick the operator made is
     never pushed out by a second view of another pick. The other views
     of the characters fill the room that is left over. */
  function referencePicturesWithin(assets, room) {
    const wanted = Math.max(0, Number(room) || 0);
    if (!wanted) return [];
    const list = Array.isArray(assets) ? assets : [assets];
    const fronts = [];
    const views = [];
    list.forEach((asset) => {
      const pictures = referencePictures(asset);
      if (!pictures.length) return;
      fronts.push({picture: pictures[0], asset: asset});
      for (let index = 1; index < pictures.length; index += 1) {
        views.push({picture: pictures[index], asset: asset});
      }
    });
    const chosen = [];
    fronts.forEach((entry) => {
      if (chosen.length < wanted) chosen.push(entry);
    });
    views.forEach((entry) => {
      if (chosen.length < wanted) chosen.push(entry);
    });
    return chosen;
  }

  /* ---- the pictures of the gallery ---------------------------------------- */

  /* A picture of the gallery has an address of its own: the job that
     made it, and the picture inside that job. The address says which
     job the picture came from and which picture of that job it is: the
     library does not hold it, and a screen that borrows it needs
     nothing else to find it. */
  function galleryPicture(assetId) {
    const text = String(assetId || '');
    if (text.indexOf('gallery:') !== 0) return null;
    const parts = text.split(':');
    if (parts.length !== 3) return null;
    const jobId = parts[1];
    const artifactId = parts[2];
    if (!jobId || !artifactId) return null;
    return {jobId: jobId, artifactId: artifactId};
  }

  /* The source of an edit that starts from a picture of the gallery: the
     job, the picture inside that job, and where the picture may be
     seen. The picture is used where it is: it is not read again and it
     is not brought in a second time. */
  function gallerySource(asset) {
    const picture = galleryPicture(asset && asset.asset_id);
    if (!picture) return null;
    return {
      jobId: picture.jobId,
      artifactId: picture.artifactId,
      url: asset.content_url ||
        StudioMac.api.artifactUrl(picture.jobId, picture.artifactId, false)
    };
  }

  /* The descriptor of a borrowed picture: the words it carries, and the
     one picture it is. A picture of the gallery is borrowed and not
     owned: it brings no words of its own, and it has no other views. */
  function galleryDescriptor(assetId, kind, name) {
    const picture = galleryPicture(assetId);
    if (!picture) return null;
    const id = String(assetId);
    return {
      id: id,
      source_id: 'gallery',
      kind: kind,
      name: name || 'Picture',
      origin: 'asset:' + id,
      materialization: 'image',
      modes: ['picture'],
      prompt_fragment: '',
      reference_images: [{
        asset_id: id,
        content_url: StudioMac.api.artifactUrl(picture.jobId, picture.artifactId, false),
        thumbnail_url: StudioMac.api.artifactUrl(picture.jobId, picture.artifactId, true)
      }]
    };
  }

  /* A selected original picture, with its identity and copied-result parent. */
  function selectedPicture(picture) {
    if (!picture) return null;
    const artifact = (picture.artifacts || [])[0];
    const assetId = artifact && picture.job_id && artifact.artifact_id
      ? 'gallery:' + picture.job_id + ':' + artifact.artifact_id
      : picture.asset_id;
    if (!assetId) return null;
    const source = gallerySource({asset_id: assetId,
      content_url: artifact ? artifact.url : picture.content_url});
    return {
      url: source ? source.url : (picture.content_url || ''),
      assetId: assetId,
      jobId: source ? source.jobId : '',
      artifactId: source ? source.artifactId : '',
      parentJobId: source ? source.jobId : (picture.source_job_id || ''),
      private: Boolean(picture.private)
    };
  }

  /* ---- the operator's LoRAs ---- */

  /* The LoRAs the operator has chosen: a list of {loraId, strength}. */
  function chosenLoras(list) {
    return Array.isArray(list) ? list : [];
  }

  /* One LoRA of the library, by its id. */
  function loraById(library, loraId) {
    const wanted = String(loraId || '');
    const items = Array.isArray(library) ? library : [];
    return items.filter((item) => String(item.lora_id) === wanted)[0] || null;
  }

  /* The strength a LoRA starts at: the one it was saved with. */
  function savedStrength(lora) {
    const number = Number(lora && lora.default_strength);
    if (!isFinite(number)) return 1;
    return number;
  }

  /* The strength one chosen LoRA pushes with. A strength that was not set
     yet is the one the LoRA was saved with. */
  function strengthOf(list, library, item) {
    if (item && typeof item.strength === 'number' && isFinite(item.strength)) {
      return item.strength;
    }
    return savedStrength(loraById(library, item && item.loraId));
  }

  /* A chip turns its LoRA on, and off again. A fifth LoRA is refused: the
     screen says so rather than losing the tap. */
  function toggleLora(list, lora, max) {
    const limit = max || MAX_LORAS;
    const id = String(lora.lora_id);
    const next = chosenLoras(list).slice();
    const at = next.map((item) => item.loraId).indexOf(id);
    if (at >= 0) {
      next.splice(at, 1);
      return {list: next, said: ''};
    }
    if (next.length >= limit) {
      return {list: next, said: 'Up to ' + limit + ' LoRAs at once'};
    }
    next.push({loraId: id, strength: savedStrength(lora)});
    return {list: next, said: ''};
  }

  /* The strength of one chosen LoRA. */
  function setLoraStrength(list, loraId, value) {
    const next = chosenLoras(list).slice();
    const at = next.map((item) => item.loraId).indexOf(String(loraId));
    if (at < 0) return next;
    next[at] = {loraId: next[at].loraId, strength: value};
    return next;
  }

  /* The family of the engine, when it is a family this Mac draws with. An
     engine of another service has none: it draws somewhere else, and the
     weights of this Mac do not go with it. */
  function familyOfEngine(engine) {
    return String((engine && engine.family_id) || '');
  }

  /* The LoRAs that fit an engine are the ones the Mac says: the client
     never filters them by family, because the Mac knows the family of the
     engine and the families the machine itself has. */

  /* A LoRA of another model is not kept: the engine may not draw with it.
     The answer carries the list that is kept and the names of the ones
     that were put back, so that the screen can say so.

     `loaded` is the list the Mac says fits the engine of now: a chosen
     LoRA that is not in it is put back. `previous` is the list it was
     chosen from: it says the name of the ones that are put back. */
  function dropForeignLoras(list, loaded, previous) {
    const kept = [];
    const dropped = [];
    chosenLoras(list).forEach((item) => {
      if (loraById(loaded, item.loraId)) {
        kept.push(item);
        return;
      }
      /* The LoRA is not in the list of the engine any more. */
      const lora = loraById(previous || loaded, item.loraId);
      dropped.push(lora ? '"' + lora.name + '"' : '');
    });
    let said = '';
    if (dropped.length === 1) {
      said = dropped[0] ? 'The LoRA ' + dropped[0] : 'The LoRA';
    } else if (dropped.length > 1) {
      said = 'The LoRAs ' + dropped.filter(Boolean).join(' and ');
    }
    return {list: kept, said: said};
  }

  /* The small note a LoRA row carries: where it comes from. A LoRA of
     the machine itself says so, and a LoRA whose family nobody knows
     says that too. */
  function loraNote(item, connectorLabel) {
    const notes = [];
    if (String((item && item.source) || '') === 'machine') {
      const label = String(connectorLabel || '');
      if (label) notes.push(label);
    }
    if (String((item && item.family_label) || '') === 'Family unknown') {
      notes.push('Family unknown');
    }
    if (!notes.length) return '';
    return '· ' + notes.join(' · ');
  }

  /* The LoRAs of one service and one engine.

     The Mac is asked again every time the service or the engine changes,
     and an answer that came from an older question is put away: it says
     nothing about the service and the engine of now.

     The list belongs to the service and the engine that were asked for.
     `itemsFor` says the list of another service or another engine as an
     empty list, so that nothing of the last answer is shown. */
  function loraPicker(fetcher) {
    const ask = fetcher || function (path) { return StudioMac.api.get(path); };
    let ticket = 0;
    let key = '';
    let items = [];
    let ready = false;
    let pending = null;

    function pair(connectorId, engineId) {
      return String(connectorId || '') + '|' + String(engineId || '');
    }

    function load(connectorId, engineId) {
      const wanted = pair(connectorId, engineId);
      /* The same question is not asked twice: the answer that is on its
         way is the answer. */
      if (pending && key === wanted) return pending;
      const mine = ticket + 1;
      ticket = mine;
      key = wanted;
      ready = false;
      const path = '/api/loras/picker?connector_id=' +
        encodeURIComponent(String(connectorId || '')) +
        '&engine_id=' + encodeURIComponent(String(engineId || ''));
      pending = ask(path).then(function (body) {
        /* An answer of an older question is put away: it says nothing
           about the service and the engine of now. */
        if (mine !== ticket) return null;
        pending = null;
        ready = true;
        items = (body && Array.isArray(body.items)) ? body.items : [];
        return items;
      }, function (err) {
        if (mine !== ticket) return null;
        pending = null;
        key = '';
        ready = false;
        throw err;
      });
      return pending;
    }

    return {
      load: load,
      /* The list of the service and the engine of now: an empty list
         when the answer has not come, or when another service or
         another engine was asked for. */
      itemsFor: function (connectorId, engineId) {
        if (!ready) return [];
        if (key !== pair(connectorId, engineId)) return [];
        return items;
      },
      /* The list of the last answer: the LoRAs that were on the screen
         before the question of now. */
      lastItems: function () { return items; },
      /* Whether the Mac has already been asked about this service and
         this engine. */
      askedFor: function (connectorId, engineId) {
        return key === pair(connectorId, engineId);
      },
      /* Whether the answer for this service and this engine has come. */
      readyFor: function (connectorId, engineId) {
        return ready && key === pair(connectorId, engineId);
      },
      /* The answer that is on its way, when there is one. */
      waiting: function () { return pending || Promise.resolve(null); }
    };
  }

  /* ---- notices ---------------------------------------------------------- */

  function systemNotices() {
    const notices = [];
    if (!state.bootstrap) return notices;
    const system = state.bootstrap.system || {};
    const limits = state.bootstrap.limits || {};

    const free = typeof system.disk_free_bytes === 'number' ? system.disk_free_bytes : null;
    const floor = typeof limits.render_min_free_bytes === 'number' ? limits.render_min_free_bytes : null;
    if (free !== null && floor !== null && free < floor) {
      notices.push({
        kind: 'warn',
        text: StudioMac.wording.This() + ' is low on free disk space. It needs ' +
          StudioMac.fmt.bytes(floor) + ' free to make pictures.'
      });
    }

    const local = localConnector();
    let serviceDown = false;
    /* A picture service that was turned off on purpose is not broken: it
       is off, and the operator chose that. Nothing is warned about. */
    const turnedOff = !!(local && local.state === 'disabled');
    if (local && local.state !== 'active' && !turnedOff) {
      serviceDown = true;
      notices.push({
        kind: 'warn',
        text: local.health_reason
          ? local.health_reason
          : 'The picture service on ' + StudioMac.wording.this() + ' is not ready right now.'
      });
    }

    if (!serviceDown && !turnedOff) {
      /* The picture service is the one that has a state here. The other
         names of the system are not services.

         It is only asked about when this Mac has one: an edition that
         leaves the ComfyUI out has no service that could be not ready,
         and a Mac without an edition is warned as it has always been. */
      const comfy = system.comfyui;
      if (comfyIsPublished() && typeof comfy === 'string' && comfy.toLowerCase() !== 'ok') {
        notices.push({
          kind: 'warn',
          text: 'A service ' + StudioMac.wording.this() + ' needs is not ready right now.'
        });
      }
    }
    return notices;
  }

  /* Whether the picture service is among the services this Mac
     publishes. An edition that names no ComfyUI has none, and nothing
     of it is asked. A Mac without an edition has every service it has,
     and the warning of the picture service stays as it has always been. */
  function comfyIsPublished() {
    const book = edition();
    if (!book) return true;
    const services = Array.isArray(book.services) ? book.services : [];
    return services.indexOf('local_comfy') >= 0;
  }

  /* ---- preferences ------------------------------------------------------ */

  /* The operator's own settings: the Quick Create sections that start
     open. They are read once per session and kept in memory, so that
     every screen reads the same answer. Settings refreshes them when it
     saves a change. */

  function loadPreferences() {
    if (!state.preferencesReady) {
      state.preferencesReady = StudioMac.api.get('/api/preferences').then((body) => {
        state.preferences = body || null;
        return state.preferences;
      }, (err) => {
        state.preferencesReady = null;
        throw err;
      });
    }
    return state.preferencesReady;
  }

  function setPreferences(body) {
    state.preferences = body || null;
    state.preferencesReady = Promise.resolve(state.preferences);
    return state.preferences;
  }

  /* The preferences the Mac holds, or null when they have not been read
     yet. Every screen reads them from here, so that they all see the same
     answer. */
  function preferences() {
    return state.preferences || null;
  }

  /* ---- session results and handoffs -------------------------------------- */

  function addResult(result) {
    state.results.unshift(result);
    if (state.results.length > 40) state.results.length = 40;
    return result;
  }

  function setHandoff(handoff) {
    state.handoff = handoff;
  }

  function takeHandoff() {
    const handoff = state.handoff;
    state.handoff = null;
    return handoff;
  }

  /* The handoff that waits, without taking it. A screen that is not the
     one the handoff is meant for looks at it this way, and leaves it
     where it is. */
  function peekHandoff() {
    return state.handoff || null;
  }

  /* ---- the jobs that did not finish -------------------------------------- */

  /* The moment the operator looked at the jobs that did not finish. It
     is kept on this device: the badge asks about the failures that came
     after it, and nothing else. */
  const UNFINISHED_SEEN_KEY = 'studio-mac-unfinished-seen';

  /* The moment is kept in memory as well: a browser that will not keep
     it still remembers it for this visit. */
  let unfinishedSeen = 0;

  function unfinishedSeenAt() {
    try {
      const raw = global.localStorage.getItem(UNFINISHED_SEEN_KEY);
      const at = Date.parse(raw || '');
      if (!isNaN(at)) return Math.max(at, unfinishedSeen);
      const number = Number(raw);
      if (isFinite(number) && number > 0) return Math.max(number, unfinishedSeen);
    } catch (err) {
      /* private mode: the moment is only for this visit */
    }
    return unfinishedSeen;
  }

  function markUnfinishedSeen() {
    const now = Date.now();
    unfinishedSeen = now;
    try {
      global.localStorage.setItem(UNFINISHED_SEEN_KEY, new Date(now).toISOString());
    } catch (err) {
      /* private mode: the moment is only for this visit */
    }
    return now;
  }

  /* The moment a job stopped, when it stopped: a job that was made long
     ago and failed just now is new. */
  function jobMoment(job) {
    if (!job) return 0;
    const raw = job.completed_at || job.updated_at || job.created_at;
    const at = Date.parse(raw || '');
    return isNaN(at) ? 0 : at;
  }

  /* How many jobs failed that the operator has not looked at yet: the
     failures of the last day that came after the moment they looked. */
  function failedSince(jobs, seenAt, windowMs) {
    const list = Array.isArray(jobs) ? jobs : [];
    const since = Number(seenAt) || 0;
    const span = Number(windowMs) || 0;
    const now = Date.now();
    let count = 0;
    list.forEach((job) => {
      if (!job || job.state !== 'failed') return;
      const at = jobMoment(job);
      if (!at || at <= since) return;
      if (span && now - at > span) return;
      count += 1;
    });
    return count;
  }

  /* Every job that did not finish, and not only the first page of
     them: the count that is shown is the count of all of them. */
  async function unfinishedJobs(options) {
    const opts = options || {};
    const showPrivate = Boolean(opts.showPrivate);
    const items = [];
    let total = 0;
    let page = 1;
    let pages = 1;
    while (page <= pages) {
      const query = '/api/jobs?view=unfinished&limit=200&page=' + page +
        (showPrivate ? '&show_private=1' : '');
      const body = await StudioMac.api.get(query);
      const batch = (body && Array.isArray(body.items)) ? body.items : [];
      items.push.apply(items, batch);
      total = (body && typeof body.total === 'number') ? body.total : items.length;
      pages = (body && typeof body.pages === 'number') ? body.pages : 1;
      page += 1;
      if (!batch.length) break;
    }
    return {items: items, total: total};
  }

  /* ---- the names of a job ---------------------------------------------- */

  /* The plain name of a mode: the words the operator knows, not the
     names the tools carry in the code. */
  const JOB_MODE_NAMES = {
    t2i: 'From words',
    edit: 'Edit picture',
    t2v: 'From words',
    i2v: 'From picture',
    first_last: 'First + last',
    refs: 'Same character',
    restyle: 'Change with words',
    motion_ref: 'Copy moves',
    extend: 'Continue',
    replace: 'Character swap',
    upscale: 'Upscale',
    cutout: 'Cut out',
    audio: 'Add sound',
    join: 'Join clips',
    describe: 'Describe',
    voice_clean: 'Clean voice',
    speech_to_text: 'Words from sound',
    trim: 'Trim',
    frame: 'Take a picture',
    image_generation: 'Make a picture',
    video_generation: 'Make a clip',
    browser_upscale: 'Upscale',
    image_upscale: 'Upscale'
  };

  /* The modes that belong to Edit video and not to Animate. The screen
     of Animate may say which of them is meant; these are the ones of
     Edit video when it does not. */
  const EDIT_VIDEO_MODES = ['replace', 'restyle', 'motion_ref', 'extend', 'upscale',
    'audio', 'join'];

  /* Video and picture tools share ids, but not always display names. */
  function jobModeName(mode, medium) {
    const id = String(mode || '');
    if (id === 'restyle' && medium !== 'video') return 'Same style';
    return JOB_MODE_NAMES[id] || id.replace(/[_-]/g, ' ');
  }

  /* The tool of the Tools screen a job came from. The modes of Edit video
     are its own: they say that screen and not the tool they are made with. */
  function jobToolId(job) {
    const toolId = String((job && job.tool_id) || '');
    const mode = String((job && job.capability) || '');
    const edited = (StudioMac.animate && StudioMac.animate.editModes) || EDIT_VIDEO_MODES;
    if (toolId === 'animate' && edited.indexOf(mode) >= 0) return 'edit-video';
    return toolId;
  }

  /* The name of that screen. */
  function jobScreenName(job) {
    const toolId = String((job && job.tool_id) || '');
    if (jobToolId(job) === 'edit-video' && toolId === 'animate') return 'Edit video';
    const screenTool = tool(toolId);
    return (screenTool && screenTool.label) || toolId.replace(/[_-]/g, ' ') || 'Job';
  }

  /* What a job is called: the screen it came from and the plain name of
     the mode it was made in. The words are the same wherever the job is
     named, so that a failure says the same thing in the gallery and in
     the notice that says it out loud. */
  function jobName(job) {
    const screen = jobScreenName(job);
    const mode = jobModeName(job && job.capability,
      job && (job.media_type || (job.tool_id === 'animate' ? 'video' : 'image')));
    if (!mode) return screen;
    /* A step of a long take says which part it made. */
    const step = job && job.long_step ? ' · ' + job.long_step : '';
    return screen + ' · ' + mode + step;
  }

  /* The service a job ran on, as the Mac names it. */
  function jobServiceName(job) {
    const id = String((job && job.connector_id) || '');
    const where = connector(id);
    return (where && where.label) || id;
  }

  /* The state of a job, in the words the operator knows. */
  const JOB_STATE_NAMES = {
    queued: 'Waiting',
    submitted: 'Working',
    running: 'Working',
    fetching: 'Working',
    completed: 'Done',
    failed: 'Failed',
    cancelled: 'Stopped'
  };

  function jobStateName(job) {
    const id = String((job && job.state) || '');
    if (!id) return '';
    return JOB_STATE_NAMES[id] || id;
  }

  /* A stretch of time, said plainly. */
  function durationText(milliseconds) {
    const total = Math.max(0, Math.round(Number(milliseconds) / 1000));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const seconds = total % 60;
    if (hours) return hours + ' h ' + minutes + ' min';
    if (minutes) return minutes + ' min ' + seconds + ' s';
    return seconds + ' s';
  }

  /* How long a job took, or has been taking. It begins when the job
     began to run, or when it was made when it never began to run, and it
     ends when the job finished, or now when it is still going. A job
     whose length is not known says nothing: it never says 0. */
  function jobDuration(job, now) {
    if (!job) return '';
    const started = Date.parse(job.started_at || job.created_at || '');
    if (isNaN(started)) return '';
    const active = ['queued', 'submitted', 'running', 'fetching'].indexOf(job.state) >= 0;
    const ended = Date.parse(job.completed_at || (!active && job.updated_at) || '');
    if (!active && isNaN(ended)) return '';
    const clock = isNaN(ended) ? (typeof now === 'number' ? now : Date.now()) : ended;
    const span = clock - started;
    if (!isFinite(span) || span < 0) return '';
    return durationText(span);
  }

  /* ---- the filter of the gallery ---------------------------------------- */

  /* Where the filter of the gallery is kept, for this visit only. The
     gallery reads it when it opens, and the screens that are not the
     gallery set it when they send the operator there. */
  const GALLERY_FILTER_KEY = 'studio-mac-gallery-filter';

  function setGalleryFilter(kind) {
    try {
      global.sessionStorage.setItem(GALLERY_FILTER_KEY, String(kind));
    } catch (err) {
      /* private mode: the filter is only for this visit */
    }
  }

  /* ---- theme ------------------------------------------------------------- */

  function storedTheme() {
    try {
      const value = global.localStorage.getItem(THEME_KEY);
      return value === 'light' || value === 'dark' ? value : null;
    } catch (err) {
      return null;
    }
  }

  function applyTheme(theme) {
    const root = global.document.documentElement;
    if (theme === 'light' || theme === 'dark') {
      root.setAttribute('data-theme', theme);
      try { global.localStorage.setItem(THEME_KEY, theme); } catch (err) { /* private mode */ }
    } else {
      root.removeAttribute('data-theme');
      try { global.localStorage.removeItem(THEME_KEY); } catch (err) { /* private mode */ }
    }
    state.theme = theme || 'auto';
  }

  StudioMac.state = {
    THEME_KEY: THEME_KEY,
    DEFAULT_SCREEN: DEFAULT_SCREEN,
    data: state,
    load: load,
    reload: reload,
    tools: tools,
    tool: tool,
    connectors: connectors,
    connector: connector,
    outcomes: outcomes,
    excludedOutcomes: excludedOutcomes,
    edition: edition,
    allowsScreen: allowsScreen,
    allowsService: allowsService,
    startScreen: startScreen,
    capability: capability,
    engine: engine,
    eligible: eligible,
    localConnector: localConnector,
    pickRunOn: pickRunOn,
    comfyIsRemote: comfyIsRemote,
    engineReason: engineReason,
    engineUsable: engineUsable,
    engineLabel: engineLabel,
    engineNameOf: engineNameOf,
    chooseEngine: chooseEngine,
    maxReferences: maxReferences,
    referencePictures: referencePictures,
    referencePicturesWithin: referencePicturesWithin,
    galleryPicture: galleryPicture,
    gallerySource: gallerySource,
    galleryDescriptor: galleryDescriptor,
    selectedPicture: selectedPicture,
    chosenLoras: chosenLoras,
    loraById: loraById,
    savedStrength: savedStrength,
    strengthOf: strengthOf,
    toggleLora: toggleLora,
    setLoraStrength: setLoraStrength,
    familyOfEngine: familyOfEngine,
    dropForeignLoras: dropForeignLoras,
    loraNote: loraNote,
    loraPicker: loraPicker,
    systemNotices: systemNotices,
    loadPreferences: loadPreferences,
    setPreferences: setPreferences,
    preferences: preferences,
    addResult: addResult,
    setHandoff: setHandoff,
    takeHandoff: takeHandoff,
    peekHandoff: peekHandoff,
    UNFINISHED_SEEN_KEY: UNFINISHED_SEEN_KEY,
    unfinishedSeenAt: unfinishedSeenAt,
    markUnfinishedSeen: markUnfinishedSeen,
    jobMoment: jobMoment,
    failedSince: failedSince,
    unfinishedJobs: unfinishedJobs,
    JOB_MODE_NAMES: JOB_MODE_NAMES,
    EDIT_VIDEO_MODES: EDIT_VIDEO_MODES,
    jobModeName: jobModeName,
    jobScreenName: jobScreenName,
    jobToolId: jobToolId,
    jobName: jobName,
    jobServiceName: jobServiceName,
    jobStateName: jobStateName,
    durationText: durationText,
    jobDuration: jobDuration,
    GALLERY_FILTER_KEY: GALLERY_FILTER_KEY,
    setGalleryFilter: setGalleryFilter,
    storedTheme: storedTheme,
    applyTheme: applyTheme
  };
})(window);
