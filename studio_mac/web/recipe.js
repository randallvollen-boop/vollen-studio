/* Studio Mac — Recipes: a short row of pictures, clips and keeps. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The Advisor button stays hidden until the Mac has said it is on. */
  function advisorOn(preferences) {
    const stored = (preferences && preferences.advisor) || null;
    return !!stored && stored.enabled !== false;
  }

  function connectorsOf(registryView) {
    if (registryView && Array.isArray(registryView.connectors)) return registryView.connectors;
    if (registryView && typeof registryView.connectors === 'function') return registryView.connectors();
    return [];
  }

  function firstEngine(registryView, capability) {
    const connector = connectorsOf(registryView).filter((item) => {
      if (!item || item.kind === 'browser') return false;
      if (item.state && item.state !== 'active') return false;
      if (item.configured === false) return false;
      return Array.isArray(item.capabilities) && item.capabilities.some((cap) => cap && cap.id === capability &&
        Array.isArray(cap.engines) && cap.engines.length);
    })[0];
    if (!connector) return {connector_id: '', engine_id: ''};
    const cap = connector.capabilities.filter((item) => item && item.id === capability)[0];
    const engine = cap.engines.filter((item) => item && item.proven !== false)[0] || cap.engines[0];
    return {connector_id: connector.id, engine_id: engine ? engine.id : ''};
  }

  function nextCardId(cards) {
    const used = (cards || []).map((card) => card && card.card_id);
    let number = used.length + 1;
    while (used.indexOf('card-' + number) >= 0) number += 1;
    return 'card-' + number;
  }

  function previousCard(cards, types) {
    const found = (cards || []).filter((card) => card && types.indexOf(card.type) >= 0);
    return found.length ? found[found.length - 1] : null;
  }

  /* The cards that make a clip: a clip, a join, or a clip with a new sound. */
  const VIDEO_CARD_TYPES = ['clip', 'join', 'add_sound'];

  function defaultCard(type, cards, registryView) {
    const list = Array.isArray(cards) ? cards : [];
    const card = {
      card_id: nextCardId(list), type: type, title: {
        picture: 'Picture', save: 'Save to library', clip: 'Clip', frame: 'Frame', join: 'Join',
        add_sound: 'Add sound'
      }[type] || 'Card', request: {}, inputs: [], status: 'waiting', job_id: null,
      output: null, error: null, started_at: null, pause_after: false
    };
    if (type === 'picture' || type === 'clip') {
      const capability = type === 'picture' ? 't2i' : 't2v';
      const engine = firstEngine(registryView, capability);
      card.request = {connector_id: engine.connector_id, capability: capability,
        engine_id: engine.engine_id, prompt: ''};
    }
    if (type === 'save') {
      const source = previousCard(list, ['picture', 'frame']);
      card.library_kind = 'character';
      card.library_name = '';
      if (source) card.inputs = [{role: 'reference_image', from_card: source.card_id, slot: 'source'}];
    }
    if (type === 'frame') {
      const source = previousCard(list, VIDEO_CARD_TYPES);
      card.at_seconds = null;
      if (source) card.inputs = [{role: 'source_video', from_card: source.card_id, slot: 'source'}];
    }
    if (type === 'join') {
      card.inputs = list.filter((item) => item && VIDEO_CARD_TYPES.indexOf(item.type) >= 0)
        .map((item) => ({role: 'source_video', from_card: item.card_id, slot: 'source'}));
    }
    if (type === 'add_sound') {
      /* The sound is put into the clip on this Mac. */
      card.request = {connector_id: 'local_ffmpeg', capability: 'add_sound', engine_id: 'ffmpeg',
        sound_start_s: 0, sound_volume: 1, sound_mode: 'replace'};
      const clip = previousCard(list, VIDEO_CARD_TYPES);
      if (clip) card.inputs.push({role: 'source_video', from_card: clip.card_id, slot: 'source'});
    }
    return card;
  }

  function needsOperator(card, slots) {
    const inputs = Array.isArray(card && card.inputs) ? card.inputs : [];
    const missingUpload = inputs.some((input) => input && input.source === 'upload' && !input.id);
    if (missingUpload) return 'Needs your picture/clip';
    if (card && card.type === 'add_sound') {
      /* Both the clip and the sound are needed, even before the Mac has said
         what it can do. */
      const has = (role) => inputs.some((input) => input && input.role === role &&
        (input.from_card || input.id));
      if (!has('source_video')) return 'Needs your clip';
      if (!has('audio')) return 'Needs your sound';
    }
    const required = (Array.isArray(slots) ? slots : []).filter((slot) => slot && slot.required !== false);
    const missing = required.some((slot) => !inputs.some((input) => input && input.role === slot.role &&
      (input.from_card || input.id)));
    if (missing) return 'Needs your picture/clip';
    if (card && card.type === 'save' && !inputs.length) return 'Needs your picture';
    if (card && card.type === 'frame' && !inputs.length) return 'Needs your clip';
    if (card && card.type === 'join' && inputs.length < 2) return 'Needs two clips';
    return '';
  }

  function routeForCard(card) {
    if (!card) return '#recipe';
    if (card.type === 'picture') return '#create';
    if (card.type !== 'clip') return '#recipe';
    const capability = String((card.request || {}).capability || '');
    return ['t2v', 'i2v', 'first_last', 'refs'].indexOf(capability) >= 0 ? '#animate' : '#edit-video';
  }

  function applySavedCard(doc, cardId, saved) {
    const next = Object.assign({}, doc || {});
    next.cards = (doc && Array.isArray(doc.cards) ? doc.cards : []).map((card) => {
      if (!card || card.card_id !== cardId) return card;
      return Object.assign({}, card, {
        request: (saved && saved.request) || {},
        inputs: (saved && saved.inputs) || []
      });
    });
    return next;
  }

  function inputSummary(input, cards) {
    const item = input || {};
    if (item.from_card) {
      const list = Array.isArray(cards) ? cards : [];
      const number = list.findIndex((card) => card && card.card_id === item.from_card) + 1;
      const card = number ? list[number - 1] : null;
      return 'From card ' + (number || '?') + (card && card.title ? ' · ' + card.title : '');
    }
    if (item.label) return item.label;
    if (item.source === 'video_library') return 'Your clip';
    if (item.source === 'library_asset') return 'Library picture';
    if (item.source === 'upload') return 'Your picture/clip';
    return item.id ? String(item.id) : 'Needs your picture/clip';
  }

  const TYPE_LABELS = {picture: 'Picture', save: 'Save to library', clip: 'Clip', frame: 'Frame',
    join: 'Join', add_sound: 'Add sound'};
  /* The clip modes as the operator knows them from Animate and Edit video. */
  const MODE_LABELS = {t2v: 'From words', i2v: 'From picture', first_last: 'First + last',
    refs: 'Same character', extend: 'Extend', restyle: 'Change with words',
    replace: 'New person', motion_ref: 'Copy moves', upscale: 'Upscale clip',
    audio: 'Sound', join: 'Join'};

  StudioMac.recipeCore = {defaultCard: defaultCard, needsOperator: needsOperator,
    routeForCard: routeForCard, applySavedCard: applySavedCard, inputSummary: inputSummary};

  StudioMac.screens['#recipe'] = {
    title: 'Recipes',
    mount: function (root) {
      const model = {doc: null, list: [], stopped: false, poll: null, saveTimer: null, note: '',
        results: {}, waiting: {}, renaming: '', renameDraft: null, saveChain: Promise.resolve(),
        editVersion: 0, saveState: '', openTakes: {}, compareChoice: {}, openSoundSettings: {}};
      const handoff = state.takeHandoff();
      /* The Improve buttons of this screen: they wait for the preferences
         of the Mac before they show themselves. */
      const improveButtons = [];

      function showError(err) {
        const message = StudioMac.api.messageOf(err);
        if (err && err.status === 409) {
          model.note = 'This recipe changed; try again.';
          if (model.doc) loadRecipe(model.doc.recipe_id);
        } else model.note = message;
        paint();
      }

      function slotsFor(card) {
        const request = (card && card.request) || {};
        const cap = state.capability(request.connector_id || request.service, request.capability);
        return cap && Array.isArray(cap.inputs) ? cap.inputs : [];
      }

      function enginesOfConnector(connectorId, capability) {
        const cap = state.capability(connectorId, capability);
        return cap && Array.isArray(cap.engines) ? cap.engines : [];
      }

      function enginesFor(card) {
        const request = (card && card.request) || {};
        const cap = state.capability(request.connector_id || request.service, request.capability);
        return cap && Array.isArray(cap.engines) ? cap.engines : [];
      }

      /* The first artifact of a finished card's job, looked up once.

         It answers null while the job is still being asked for, and the
         artifact once it is known. `onReady` is called when the answer
         arrives, so a sheet that shows the result can draw itself again. */
      function resultOf(jobId, onReady) {
        const known = model.results[jobId];
        if (known !== undefined && known !== null) return known;
        if (known === undefined) {
          model.results[jobId] = null;
          StudioMac.api.get('/api/jobs/' + encodeURIComponent(jobId)).then((job) => {
            const first = job && Array.isArray(job.artifacts) ? job.artifacts[0] : null;
            model.results[jobId] = first
              ? {artifact_id: first.artifact_id, media_type: first.media_type}
              : {artifact_id: '', media_type: ''};
            paint();
            resultReady(jobId);
          }, () => {
            model.results[jobId] = {artifact_id: '', media_type: ''};
            paint();
            resultReady(jobId);
          });
        }
        if (typeof onReady === 'function') {
          (model.waiting[jobId] = model.waiting[jobId] || []).push(onReady);
        }
        return null;
      }

      /* Everyone who was waiting for a result is told that it is here. */
      function resultReady(jobId) {
        const waiters = model.waiting[jobId] || [];
        model.waiting[jobId] = [];
        waiters.forEach((fn) => {
          if (typeof fn === 'function') fn(model.results[jobId]);
        });
      }

      /* The small picture of a finished result. */
      function thumbUrl(jobId, result) {
        return '/api/jobs/' + encodeURIComponent(jobId) + '/artifacts/' +
          encodeURIComponent(result.artifact_id) +
          (result.media_type === 'video' ? '/poster' : '/thumbnail');
      }

      /* The sound of a finished result, to listen to. A sound has no
         picture of its own. */
      function audioPlayer(jobId, result) {
        const audio = ui.el('audio', 'recipe-audio');
        audio.controls = true;
        audio.preload = 'metadata';
        audio.src = StudioMac.api.artifactUrl(jobId, result.artifact_id, false);
        return audio;
      }

      function scheduleSave() {
        model.editVersion += 1;
        if (model.saveTimer) global.clearTimeout(model.saveTimer);
        model.saveTimer = global.setTimeout(() => saveRecipe(), 600);
      }

      async function saveRecipe() {
        if (!model.doc) return false;
        if (model.doc.running) {
          model.note = 'Wait for the recipe to finish, or stop it, before changing it.';
          paint();
          return false;
        }
        if (model.saveTimer) {
          global.clearTimeout(model.saveTimer);
          model.saveTimer = null;
        }
        const version = model.editVersion;
        model.saveState = 'Saving…';
        paint();
        model.saveChain = model.saveChain.then(async () => {
          if (!model.doc) return false;
          const saved = await StudioMac.api.put('/api/recipes/' + encodeURIComponent(model.doc.recipe_id), {
            name: model.doc.name, cards: model.doc.cards, revision: model.doc.revision
          });
          if (version === model.editVersion) model.doc = saved;
          else model.doc.revision = saved.revision;
          model.note = '';
          model.saveState = version === model.editVersion ? 'Saved' : 'Saving…';
          paint();
          return true;
        }).catch((err) => { showError(err); return false; });
        return model.saveChain;
      }

      async function loadList() {
        try {
          const body = await StudioMac.api.get('/api/recipes');
          const items = Array.isArray(body && body.items) ? body.items : [];
          model.list = await Promise.all(items.map(async (item) => {
            try {
              const doc = await StudioMac.api.get('/api/recipes/' + encodeURIComponent(item.recipe_id));
              return Object.assign({}, item, {card_count: (doc.cards || []).length});
            } catch (err) { return Object.assign({}, item, {card_count: 0}); }
          }));
          paint();
        } catch (err) { model.note = StudioMac.api.messageOf(err); paint(); }
      }

      async function loadRecipe(recipeId) {
        try {
          model.doc = await StudioMac.api.get('/api/recipes/' + encodeURIComponent(recipeId));
          model.note = '';
          paint();
          watch();
        } catch (err) { showError(err); }
      }

      function watch() {
        if (model.poll) { global.clearInterval(model.poll); model.poll = null; }
        if (!model.doc || !model.doc.running) return;
        model.poll = global.setInterval(() => {
          if (model.doc) loadRecipe(model.doc.recipe_id);
        }, 2000);
      }

      async function createRecipe() {
        const first = defaultCard('picture', [], state);
        try {
          model.doc = await StudioMac.api.post('/api/recipes', {name: 'New recipe', cards: [first]});
          paint();
        } catch (err) { showError(err); }
      }

      async function deleteRecipe(recipe) {
        const yes = await ui.confirmDanger('Delete this recipe?', 'The recipe is deleted for good.', 'Delete');
        if (!yes) return;
        try {
          await StudioMac.api.del('/api/recipes/' + encodeURIComponent(recipe.recipe_id));
          model.doc = null;
          loadList();
        } catch (err) { showError(err); }
      }

      /* The project file: the recipe and its chosen results, as one zip.
         The browser fetches the file itself, so the whole of it never sits
         in the memory of the page. */
      async function exportProject() {
        if (!model.doc || model.doc.running) return;
        const recipeId = model.doc.recipe_id;
        if (!await saveRecipe()) return;
        if (model.stopped || !model.doc || model.doc.recipe_id !== recipeId || model.doc.running) return;
        const link = ui.el('a', 'recipe-download');
        link.href = '/api/recipes/' + encodeURIComponent(recipeId) + '/export';
        link.download = 'recipe-project.zip';
        const body = global.document && global.document.body;
        if (body) body.appendChild(link);
        if (typeof link.click === 'function') link.click();
        if (body) body.removeChild(link);
      }

      /* A project file from another Mac: the recipe it holds is opened
         here, ready to run. */
      async function importProject() {
        if (model.doc || model.stopped) return;
        const file = await ui.chooseFile('.zip,application/zip');
        if (!file || model.doc || model.stopped) return;
        try {
          const imported = await StudioMac.api.upload('/api/recipes/import', file,
            {'Content-Type': 'application/zip'});
          if (model.doc || model.stopped) return;
          if (!imported || !imported.recipe_id) {
            model.note = 'That file is not a recipe project.';
            paint();
            return;
          }
          model.doc = imported;
          model.note = '';
          model.saveState = '';
          paint();
          watch();
          loadList();
        } catch (err) { showError(err); }
      }

      function addCard() {
        const body = ui.el('div', 'recipe-add-choices');
        const types = ['picture', 'save', 'clip', 'frame', 'join', 'add_sound'];
        types.forEach((type) => {
          const label = {picture: 'Picture', save: 'Save to library', clip: 'Clip', frame: 'Frame',
            join: 'Join', add_sound: 'Add sound'}[type];
          body.appendChild(ui.button('ds-btn ds-btn--secondary', label, async () => {
            const card = defaultCard(type, model.doc.cards, state);
            model.doc.cards.push(card);
            ui.closeDialog(sheet.dialog);
            paint();
            if (type === 'picture' || type === 'clip') {
              const saved = await saveRecipe();
              if (saved && model.doc && model.doc.cards.some((item) => item.card_id === card.card_id)) {
                editCard(card, model.doc.cards.length);
              }
            } else scheduleSave();
          }));
        });
        const sheet = ui.openSheet({title: 'Add card', body: body});
      }

      function editCard(card, number) {
        const route = routeForCard(card);
        if (route === '#recipe') return;
        /* A "From card N" input carries that card's title, so the screen
           can name it. */
        const labelled = Object.assign({}, card, {inputs: (card.inputs || []).map((input) => {
          if (!input || !input.from_card) return input;
          const source = model.doc.cards.filter((item) => item.card_id === input.from_card)[0];
          return Object.assign({}, input, {label: source ? source.title : input.label});
        })});
        state.setHandoff({intent: 'recipe-card', recipeId: model.doc.recipe_id, recipeName: model.doc.name,
          cardId: card.card_id, cardNumber: number, card: labelled});
        StudioMac.router.go(route);
      }

      async function removeCard(card) {
        const yes = await ui.confirmDanger('Remove this card?', 'Its saved result stays in the Gallery.', 'Remove');
        if (!yes) return;
        if (model.doc.cards.length <= 1) {
          model.note = 'A recipe needs one card.';
          paint();
          return;
        }
        model.doc.cards = model.doc.cards.filter((item) => item.card_id !== card.card_id);
        paint();
        saveRecipe();
      }

      async function run(fromCardId, consent) {
        if (!model.doc) return;
        if (!await saveRecipe()) return;
        try {
          const payload = {consent: Boolean(consent)};
          let path = '/api/recipes/' + encodeURIComponent(model.doc.recipe_id);
          if (fromCardId) payload.from_card_id = fromCardId;
          path += '/run';
          model.doc = await StudioMac.api.post(path, payload);
          paint();
          watch();
        } catch (err) {
          if (err && StudioMac.api.codeOf(err) === 'recipe_needs_consent') {
            const agreed = await new Promise((resolve) => {
              const body = ui.el('p', '', StudioMac.api.messageOf(err));
              const cancel = ui.button('ds-btn ds-btn--secondary', 'Cancel', () => {
                ui.closeDialog(sheet.dialog); resolve(false);
              });
              const agree = ui.button('ds-btn ds-btn--primary', 'Agree', () => {
                ui.closeDialog(sheet.dialog); resolve(true);
              });
              const sheet = ui.openSheet({title: 'Send this recipe?', body: body, actions: [cancel, agree]});
            });
            if (agreed) run(fromCardId, true);
            return;
          }
          showError(err);
        }
      }

      async function stop() {
        if (!model.doc) return;
        try {
          model.doc = await StudioMac.api.post('/api/recipes/' + encodeURIComponent(model.doc.recipe_id) + '/stop', {});
          paint();
          watch();
        } catch (err) { showError(err); }
      }

      /* The results a card made, oldest first. */
      function takesOf(card) {
        const list = card && Array.isArray(card.takes) ? card.takes : [];
        return list.filter((take) => take && take.take_id);
      }

      function takeName(index) {
        return 'Take ' + (index + 1);
      }

      function currentCard(cardId) {
        const cards = model.doc && Array.isArray(model.doc.cards) ? model.doc.cards : [];
        return cards.filter((card) => card && card.card_id === cardId)[0] || null;
      }

      /* The two results to put side by side: the newest and the one before. */
      function compareChoice(card, takes) {
        const saved = model.compareChoice[card.card_id];
        const known = (id) => takes.some((take) => take.take_id === id);
        if (saved && known(saved.left) && known(saved.right) && saved.left !== saved.right) {
          return saved;
        }
        return {left: takes[takes.length - 2].take_id, right: takes[takes.length - 1].take_id};
      }

      /* The results of one card, folded away until they are wanted. */
      function paintTakes(card) {
        const takes = takesOf(card);
        if (!takes.length) return null;
        const box = ui.el('details', 'recipe-takes');
        box.open = Boolean(model.openTakes[card.card_id]);
        box.appendChild(ui.el('summary', 'recipe-takes-summary',
          'Takes · ' + takes.length + (card.selected_take_id ? ' · one kept' : '')));
        box.addEventListener('toggle', () => { model.openTakes[card.card_id] = box.open; });
        const list = ui.el('div', 'recipe-takes-list');
        takes.forEach((take, index) => {
          const row = ui.el('div', 'recipe-take');
          row.appendChild(ui.el('span', 'recipe-take-name', takeName(index)));
          const result = take.job_id ? resultOf(take.job_id) : null;
          if (result && result.artifact_id) {
            if (result.media_type === 'audio') {
              row.appendChild(audioPlayer(take.job_id, result));
            } else {
              const thumb = ui.el('img', 'recipe-take-thumb');
              thumb.alt = '';
              thumb.loading = 'lazy';
              thumb.src = thumbUrl(take.job_id, result);
              row.appendChild(thumb);
            }
          }
          if (card.selected_take_id === take.take_id) {
            row.appendChild(ui.el('span', 'recipe-take-kept', 'Kept'));
          } else if (!model.doc.running) {
            row.appendChild(ui.button('ds-btn ds-btn--secondary', 'Keep this one',
              () => keepTake(card, take.take_id)));
          }
          list.appendChild(row);
        });
        box.appendChild(list);
        const media = takes.filter((take) => take.job_id);
        if (media.length > 1) box.appendChild(paintComparePicks(card, media));
        return box;
      }

      function paintComparePicks(card, takes) {
        const row = ui.el('div', 'recipe-takes-picks');
        const choice = compareChoice(card, takes);
        const left = ui.el('select', 'select');
        const right = ui.el('select', 'select');
        left.setAttribute('aria-label', 'Left take');
        right.setAttribute('aria-label', 'Right take');
        takes.forEach((take, index) => {
          [left, right].forEach((pick) => {
            const option = ui.el('option', '', takeName(index));
            option.value = take.take_id;
            pick.appendChild(option);
          });
        });
        left.value = choice.left;
        right.value = choice.right;
        const changed = () => {
          choice.left = left.value;
          choice.right = right.value;
          model.compareChoice[card.card_id] = choice;
          paint();
        };
        left.addEventListener('change', changed);
        right.addEventListener('change', changed);
        row.appendChild(left);
        row.appendChild(right);
        const compare = ui.button('ds-btn ds-btn--secondary', 'Compare', () => openCompare(card));
        compare.disabled = choice.left === choice.right;
        row.appendChild(compare);
        return row;
      }

      /* Two results of a card, side by side. */
      function openCompare(card) {
        const takes = takesOf(card).filter((take) => take.job_id);
        if (takes.length < 2) return;
        const choice = compareChoice(card, takes);
        const content = ui.el('div', 'recipe-compare');
        ui.openSheet({title: 'Compare results', body: content, size: 'full'});
        function render() {
          ui.clear(content);
          const grid = ui.el('div', 'recipe-compare-grid');
          const current = currentCard(card.card_id) || card;
          grid.appendChild(compareSide(current, choice.left, render));
          grid.appendChild(compareSide(current, choice.right, render));
          content.appendChild(grid);
        }
        render();
      }

      function compareSide(card, takeId, onReady) {
        const takes = takesOf(card);
        const take = takes.filter((item) => item.take_id === takeId)[0];
        const side = ui.el('div', 'recipe-compare-side');
        if (!take) {
          side.appendChild(ui.el('p', 'field-hint', 'That result is not here any more.'));
          return side;
        }
        const index = takes.indexOf(take);
        side.appendChild(ui.el('h3', 'recipe-compare-name', takeName(index)));
        const media = ui.el('div', 'recipe-compare-media');
        const result = take.job_id ? resultOf(take.job_id, onReady) : null;
        if (!take.job_id) {
          media.appendChild(ui.el('p', 'field-hint',
            'This result is a library picture: there is nothing to compare.'));
        } else if (!result) {
          media.appendChild(ui.el('p', 'field-hint', 'Looking for the result…'));
        } else if (!result.artifact_id) {
          media.appendChild(ui.el('p', 'field-hint', 'That result is not available any more.'));
        } else if (result.media_type === 'video') {
          const video = ui.el('video', 'recipe-compare-video');
          video.controls = true;
          video.playsInline = true;
          video.preload = 'metadata';
          video.poster = thumbUrl(take.job_id, result);
          video.src = StudioMac.api.artifactUrl(take.job_id, result.artifact_id, false);
          media.appendChild(video);
        } else if (result.media_type === 'audio') {
          media.appendChild(audioPlayer(take.job_id, result));
        } else {
          const image = ui.el('img', 'recipe-compare-image');
          image.alt = takeName(index);
          image.src = StudioMac.api.artifactUrl(take.job_id, result.artifact_id, false);
          media.appendChild(image);
        }
        side.appendChild(media);
        if (card.selected_take_id === take.take_id) {
          side.appendChild(ui.el('p', 'recipe-compare-kept', 'Kept'));
        } else {
          const keep = ui.button('ds-btn ds-btn--primary', 'Keep this one',
            () => keepTake(card, take.take_id, onReady));
          keep.disabled = Boolean(model.doc && model.doc.running);
          side.appendChild(keep);
        }
        return side;
      }

      /* Choose one result of a card; the cards after it start again. */
      async function keepTake(card, takeId, onReady) {
        if (!model.doc || model.doc.running) return;
        if (!await saveRecipe()) return;
        try {
          const kept = await StudioMac.api.post(
            '/api/recipes/' + encodeURIComponent(model.doc.recipe_id) + '/cards/' +
            encodeURIComponent(card.card_id) + '/keep', {take_id: takeId});
          model.doc = kept;
          paint();
          if (typeof onReady === 'function') onReady();
        } catch (err) { showError(err); }
      }

      function field(label, value, onInput, type) {
        const wrap = ui.el('label', 'field');
        wrap.appendChild(ui.el('span', 'field-label', label));
        const input = ui.el('input', 'input');
        input.type = type || 'text';
        input.value = value || '';
        input.addEventListener('input', () => onInput(input.value));
        wrap.appendChild(input);
        return wrap;
      }

      /* The title reads as text; the pencil renames it in place. */
      function paintTitle(card) {
        if (model.renaming === card.card_id) {
          const input = ui.el('input', 'input recipe-title-input');
          /* A repaint while typing (a thumbnail arriving) keeps the words. */
          input.value = model.renameDraft !== null ? model.renameDraft : (card.title || '');
          input.setAttribute('aria-label', 'Card name');
          input.addEventListener('input', () => { model.renameDraft = input.value; });
          const done = () => {
            if (model.renaming !== card.card_id) return;
            model.renaming = '';
            model.renameDraft = null;
            const value = input.value.trim();
            if (value && value !== card.title) {
              card.title = value.slice(0, 80);
              scheduleSave();
            }
            paint();
          };
          input.addEventListener('keydown', (event) => {
            if (event.key === 'Enter') done();
            if (event.key === 'Escape') { model.renaming = ''; model.renameDraft = null; paint(); }
          });
          input.addEventListener('blur', done);
          global.setTimeout(() => { input.focus(); input.select(); }, 0);
          return input;
        }
        const row = ui.el('div', 'recipe-title');
        row.appendChild(ui.el('h3', 'recipe-title-text', card.title || 'Card'));
        row.appendChild(ui.iconButton('edit', 'Rename', () => { model.renaming = card.card_id; paint(); }));
        return row;
      }

      /* The card as it is now, if the recipe is still the one being edited
         and it is not running. An answer that comes late must not change a
         card of another recipe. */
      function liveCard(recipeId, cardId) {
        if (model.stopped || !model.doc || model.doc.running) return null;
        if (model.doc.recipe_id !== recipeId) return null;
        const found = (model.doc.cards || []).filter((item) => item && item.card_id === cardId);
        return found.length ? found[0] : null;
      }

      function inputOfRole(card, role) {
        const found = (card.inputs || []).filter((input) => input && input.role === role);
        return found.length ? found[0] : null;
      }

      /* One role, one input: the clip of a card, or its sound. */
      function setInput(card, role, input) {
        const kept = (card.inputs || []).filter((item) => item && item.role !== role);
        const next = kept.concat(input ? [input] : []);
        card.inputs = next.filter((item) => item.role === 'source_video')
          .concat(next.filter((item) => item.role !== 'source_video'));
      }

      function earlierCards(number, types) {
        const cards = model.doc && Array.isArray(model.doc.cards) ? model.doc.cards : [];
        return cards.slice(0, number - 1).filter((item) => item && types.indexOf(item.type) >= 0);
      }

      /* The earlier cards a role may take, as a list to choose from. */
      function cardChoices(card, number, role, types, label) {
        const row = ui.el('div', 'recipe-pick');
        row.appendChild(ui.el('span', 'field-label', label));
        const select = ui.el('select', 'select');
        select.setAttribute('aria-label', label);
        select.disabled = Boolean(model.doc && model.doc.running);
        const none = ui.el('option', '', 'Choose one');
        none.value = '';
        select.appendChild(none);
        const current = inputOfRole(card, role);
        const sources = earlierCards(number, types);
        sources.forEach((source) => {
          const option = ui.el('option', '', 'Card ' + (model.doc.cards.indexOf(source) + 1) +
            ' · ' + (source.title || ''));
          option.value = source.card_id;
          if (current && current.from_card === source.card_id) option.selected = true;
          select.appendChild(option);
        });
        select.addEventListener('change', () => {
          const source = sources.filter((item) => item.card_id === select.value)[0];
          if (source) {
            setInput(card, role, {role: role, from_card: source.card_id, slot: 'source'});
          } else {
            setInput(card, role, null);
          }
          paint();
          scheduleSave();
        });
        row.appendChild(select);
        return row;
      }

      /* A number the operator types: no negative number, and no number that
         is not a number. Zero is a number. */
      function numberField(label, value, onInput) {
        const wrap = ui.el('label', 'field');
        wrap.appendChild(ui.el('span', 'field-label', label));
        const input = ui.el('input', 'input');
        input.type = 'number';
        input.min = '0';
        input.step = '0.1';
        input.value = value === null || value === undefined ? '' : String(value);
        input.disabled = Boolean(model.doc && model.doc.running);
        input.addEventListener('input', () => {
          if (input.value === '') return;
          const number = Number(input.value);
          if (!Number.isFinite(number) || number < 0) return;
          onInput(number);
        });
        wrap.appendChild(input);
        return wrap;
      }

      /* The service a card runs on, said by its name. The tools of this
         Mac are "This Mac", whatever the Mac calls them. */
      function serviceLabel(request) {
        const connectorId = (request && (request.connector_id || request.service)) || '';
        if (connectorId === 'local_ffmpeg') return 'This Mac';
        const connector = state.connector(connectorId);
        return connector && connector.label ? connector.label : '';
      }

      /* Where the card runs, in words the operator knows. */
      function runOnLabel(request) {
        const service = serviceLabel(request);
        return service ? 'Run on ' + service : 'Run on this Mac';
      }

      /* The second line of the engine card: the service the card runs on,
         and what it costs. A service that does the work here, for nothing,
         says so. */
      function engineWhere(request) {
        const connectorId = (request && (request.connector_id || request.service)) || '';
        const service = serviceLabel(request);
        if (!service) return '';
        const capability = state.capability(connectorId, (request && request.capability) || '');
        if (capability && capability.free === true) return service + ' · Free';
        return service;
      }

      /* The engine card of a card of the recipe: the engine that makes it,
         the service it runs on and what it costs. It is at the top of the
         card, so that the operator knows what makes it before they fill it
         in. Its Change opens the list of the engines of the card. */
      function paintEngineCard(card, number, onChange) {
        const request = card.request || {};
        const engines = enginesFor(card);
        const engine = engines.filter((item) => item && item.id === request.engine_id)[0];
        const connector = state.connector(request.connector_id || request.service);
        const built = ui.engineCard({
          testid: 'recipe-engine-card-' + number,
          name: engine ? state.engineLabel(engine)
            : (connector ? 'No engine ready' : 'No service ready'),
          where: engineWhere(request),
          onChange: typeof onChange === 'function' ? onChange : null,
          changeTestid: 'recipe-engine-change-' + number
        });
        built.root.classList.add('recipe-engine-card');
        return built.root;
      }

      /* The list of the engines of a card. It stays out of the way until
         Change opens it, and picking an engine closes it and repaints the
         card. */
      function paintEngineSelect(card) {
        const request = card.request || {};
        const engines = enginesFor(card);
        const select = ui.el('select', 'select recipe-engine');
        select.hidden = true;
        select.disabled = Boolean(model.doc && model.doc.running);
        engines.forEach((engine) => {
          const option = ui.el('option', '', state.engineLabel(engine));
          option.value = engine.id;
          if (engine.id === request.engine_id) option.selected = true;
          select.appendChild(option);
        });
        select.addEventListener('change', () => {
          request.engine_id = select.value;
          select.hidden = true;
          paint();
          scheduleSave();
        });
        return select;
      }

      /* The card that puts a sound into a clip: the clip, the sound, and the
         few numbers that say how. */
      function paintAddSound(card, number) {
        const box = ui.el('div', 'recipe-sound');
        const request = card.request || {};
        /* The sound is added by ffmpeg, here on this Mac: the card says
           so, and there is nothing to change. */
        const engines = enginesFor(card);
        if (engines.length) {
          box.appendChild(paintEngineCard(card, number));
        } else {
          box.appendChild(ui.el('div', 'field-hint', 'Run on This Mac'));
        }
        box.appendChild(cardChoices(card, number, 'source_video', VIDEO_CARD_TYPES, 'The clip'));
        const clipActions = ui.el('div', 'action-dock');
        clipActions.appendChild(ui.button('ds-btn ds-btn--secondary', 'Gallery clip',
          () => pickClipFor(card), {disabled: Boolean(model.doc.running)}));
        clipActions.appendChild(ui.button('ds-btn ds-btn--secondary', 'Videos library',
          () => pickVideoFor(card), {disabled: Boolean(model.doc.running)}));
        box.appendChild(clipActions);
        const soundActions = ui.el('div', 'action-dock');
        soundActions.appendChild(ui.button('ds-btn ds-btn--secondary', 'Gallery sound',
          () => pickSoundFor(card), {disabled: Boolean(model.doc.running)}));
        soundActions.appendChild(ui.button('ds-btn ds-btn--secondary', 'Upload sound',
          () => uploadSoundFor(card), {disabled: Boolean(model.doc.running)}));
        box.appendChild(soundActions);
        const settings = ui.el('details');
        settings.open = Boolean(model.openSoundSettings[card.card_id]);
        settings.addEventListener('toggle', () => { model.openSoundSettings[card.card_id] = settings.open; });
        settings.appendChild(ui.el('summary', 'field-label', 'Sound settings'));
        settings.appendChild(numberField('Start (seconds)', request.sound_start_s ?? 0,
          (value) => { request.sound_start_s = value; scheduleSave(); }));
        settings.appendChild(numberField('Volume', request.sound_volume ?? 1,
          (value) => { request.sound_volume = value; scheduleSave(); }));
        const modes = ui.el('div', 'chips');
        modes.appendChild(ui.button(request.sound_mode === 'mix' ? 'chip' : 'chip is-on',
          'Replace', () => { request.sound_mode = 'replace'; paint(); scheduleSave(); },
          {disabled: Boolean(model.doc.running)}));
        modes.appendChild(ui.button(request.sound_mode === 'mix' ? 'chip is-on' : 'chip',
          'Mix with the sound of the clip',
          () => { request.sound_mode = 'mix'; paint(); scheduleSave(); },
          {disabled: Boolean(model.doc.running)}));
        settings.appendChild(modes);
        box.appendChild(settings);
        return box;
      }

      /* The card as it is now: a save that came back while the operator
         was writing has replaced the recipe, and the words must land on
         the card that is there. */
      function currentCard(card) {
        const cards = (model.doc && Array.isArray(model.doc.cards)) ? model.doc.cards : [];
        return cards.find((item) => item && item.card_id === card.card_id);
      }

      /* The card that makes a sound from words. */
      function paintSound(card, number) {
        const box = ui.el('div', 'recipe-sound');
        /* The words belong to the card itself, so that a repaint does not
           lose them. */
        const request = card.request || (card.request = {});
        /* The engine card is at the top of the card: the operator knows
           what makes the sound before they write it. */
        const engines = enginesFor(card);
        if (engines.length) {
          const select = paintEngineSelect(card);
          const change = () => { select.hidden = false; };
          box.appendChild(paintEngineCard(card, number, engines.length > 1 ? change : null));
          box.appendChild(select);
        } else {
          box.appendChild(ui.el('p', 'field-hint recipe-no-engine',
            'No service can make this sound here'));
        }
        const words = ui.el('textarea', 'textarea');
        words.rows = 2;
        words.maxLength = 2000;
        words.value = request.prompt || '';
        words.placeholder = 'e.g. rain on a tin roof';
        words.setAttribute('aria-label', 'The sound');
        /* The name of the field is what finds it again after a repaint.
           The place in the row is not, because the row moves. */
        words.setAttribute('data-testid', 'recipe-sound-words-' + card.card_id);
        words.disabled = Boolean(model.doc && model.doc.running);
        const setWords = (value) => {
          const current = currentCard(card);
          if (!current || model.stopped || model.doc.running) return;
          current.request = current.request || {};
          current.request.prompt = value;
          const field = root.querySelector('[data-testid="recipe-sound-words-' + card.card_id + '"]');
          if (field) field.value = value;
          scheduleSave();
        };
        words.addEventListener('input', () => setWords(words.value));
        box.appendChild(words);
        /* The Advisor: better words for the same sound. The button stays
           hidden until the preferences say the Advisor is on, and it is
           out of the way while the recipe is running. */
        const tools = ui.el('div', 'row prompt-tools');
        const improve = ui.advisor.button(() => {
          ui.advisor.improve({
            readPrompt: () => words.value,
            mode: 'sound',
            details: () => ({capability: 'audio', references: []}),
            pictures: () => 0,
            button: improve,
            onApply: setWords,
            onRevert: setWords
          });
        });
        improve.hidden = !advisorOn(state.preferences());
        improve.disabled = Boolean(model.doc && model.doc.running);
        improveButtons.push(improve);
        tools.appendChild(improve);
        box.appendChild(tools);
        const lengths = ui.el('div', 'chips');
        [5, 10, 20].forEach((seconds) => {
          const on = Number(request.sound_seconds) === seconds;
          lengths.appendChild(ui.button(on ? 'chip is-on' : 'chip', seconds + ' s', () => {
            request.sound_seconds = seconds;
            paint();
            scheduleSave();
          }, {disabled: Boolean(model.doc.running)}));
        });
        box.appendChild(lengths);
        return box;
      }

      function paintLongVideo(card) {
        const box = ui.el('div', 'recipe-long-video stack');
        const parts = Array.isArray(card.parts) ? card.parts : (card.parts = ['', '']);
        parts.forEach((part, index) => {
          box.appendChild(ui.el('div', 'field-label', 'Part ' + (index + 1)));
          const words = ui.el('textarea', 'textarea');
          words.setAttribute('aria-label', 'Part ' + (index + 1));
          words.rows = 2; words.maxLength = 2000; words.value = part || '';
          words.placeholder = 'Describe this part';
          words.setAttribute('data-testid', 'recipe-long-part-' + (index + 1));
          words.disabled = Boolean(model.doc && model.doc.running);
          words.addEventListener('input', () => { card.parts[index] = words.value; scheduleSave(); });
          box.appendChild(words);
        });
        const partActions = ui.el('div', 'action-dock');
        const add = ui.button('ds-btn ds-btn--secondary', 'Add part', () => {
          if (parts.length >= 12) return;
          card.parts.push(''); paint(); scheduleSave();
        }, {disabled: Boolean(model.doc && model.doc.running) || parts.length >= 12});
        add.setAttribute('data-testid', 'recipe-long-add'); partActions.appendChild(add);
        const remove = ui.button('ds-btn ds-btn--secondary', 'Remove part', () => {
          if (parts.length <= 2) return;
          card.parts.pop(); paint(); scheduleSave();
        }, {disabled: Boolean(model.doc && model.doc.running) || parts.length <= 2});
        remove.setAttribute('data-testid', 'recipe-long-remove'); partActions.appendChild(remove);
        box.appendChild(partActions);
        const shapes = ui.el('div', 'chips');
        ['landscape', 'portrait'].forEach((shape) => {
          const button = ui.button(card.shape === shape ? 'chip is-on' : 'chip',
            shape === 'landscape' ? 'Landscape' : 'Portrait', () => {
            card.shape = shape; paint(); scheduleSave();
          }, {disabled: Boolean(model.doc && model.doc.running)});
          button.setAttribute('data-testid', 'recipe-long-shape-' + shape);
          shapes.appendChild(button);
        });
        box.appendChild(shapes);
        box.appendChild(ui.el('div', 'field-label', 'Seed'));
        const seed = ui.el('input', 'input');
        seed.setAttribute('aria-label', 'Seed');
        seed.type = 'number'; seed.min = '0'; seed.max = '4294967295';
        seed.value = String((card.request || {}).seed ?? 0);
        seed.setAttribute('data-testid', 'recipe-long-seed');
        seed.disabled = Boolean(model.doc && model.doc.running);
        seed.addEventListener('change', () => {
          const value = Number(seed.value);
          if (Number.isInteger(value) && value >= 0 && value <= 4294967295) {
            card.request.seed = value; scheduleSave();
          }
        });
        box.appendChild(seed);
        box.appendChild(ui.el('p', 'field-hint', 'One long take, made 5 seconds at a time. You approve each part before the next is made. Write each part so it carries on from the one before: same place, same action. A new place in a part makes a hard cut.'));
        box.appendChild(ui.el('p', 'field-hint', 'About ' +
          Math.round((124 + 85 * (parts.length - 1)) / 24) + ' s in all. About 3 minutes per part.'));
        box.appendChild(ui.el('div', 'field-hint', runOnLabel(card.request)));
        return box;
      }

      /* The clip the sound goes into, from the Gallery. */
      async function pickClipFor(card) {
        const recipeId = model.doc ? model.doc.recipe_id : '';
        try {
          const job = await ui.pickJob({title: 'Choose a clip', mediaType: 'video'});
          const live = liveCard(recipeId, card.card_id);
          if (!job || !live) return;
          const artifact = (job.artifacts && job.artifacts[0]) || null;
          const artifactId = job.picked_artifact_id || (artifact && artifact.artifact_id);
          if (!artifactId) return;
          setInput(live, 'source_video', {role: 'source_video', source: 'job_artifact',
            id: job.job_id, artifact_id: artifactId, label: 'Gallery clip'});
          paint();
          scheduleSave();
        } catch (err) { showError(err); }
      }

      /* The clip the sound goes into, from the Videos library. */
      async function pickVideoFor(card) {
        const recipeId = model.doc ? model.doc.recipe_id : '';
        try {
          const video = await ui.pickVideo({title: 'Choose a clip'});
          const live = liveCard(recipeId, card.card_id);
          if (!video || !live) return;
          setInput(live, 'source_video', {role: 'source_video', source: 'video_library',
            id: video.video_id});
          paint();
          scheduleSave();
        } catch (err) { showError(err); }
      }

      /* The sound, from the Gallery. */
      async function pickSoundFor(card) {
        const recipeId = model.doc ? model.doc.recipe_id : '';
        try {
          const job = await ui.pickJob({title: 'Choose a sound', mediaType: 'audio'});
          const live = liveCard(recipeId, card.card_id);
          if (!job || !live) return;
          const artifact = (job.artifacts && job.artifacts[0]) || null;
          const artifactId = job.picked_artifact_id || (artifact && artifact.artifact_id);
          if (!artifactId) return;
          setInput(live, 'audio', {role: 'audio', source: 'job_artifact',
            id: job.job_id, artifact_id: artifactId, label: 'Gallery sound'});
          paint();
          scheduleSave();
        } catch (err) { showError(err); }
      }

      /* The sound, from a file of the operator's own. */
      async function uploadSoundFor(card) {
        const recipeId = model.doc ? model.doc.recipe_id : '';
        const file = await ui.chooseFile('audio/*');
        if (!file) return;
        if (!liveCard(recipeId, card.card_id)) return;
        try {
          const suffix = String(file.name || '').split('.').pop().toLowerCase();
          const kinds = {wav: 'audio/wav', mp3: 'audio/mpeg', m4a: 'audio/mp4', flac: 'audio/flac'};
          const job = await StudioMac.api.upload('/api/jobs/input', file,
            {'Content-Type': file.type || kinds[suffix] || 'application/octet-stream'});
          const live = liveCard(recipeId, card.card_id);
          if (!job || !live) return;
          setInput(live, 'audio', {role: 'audio', source: 'upload', id: job.job_id, ordinal: 0, label: 'Your sound'});
          paint();
          scheduleSave();
        } catch (err) { showError(err); }
      }

      function paintCard(card, number) {
        const node = ui.el('article', 'recipe-card');
        node.appendChild(ui.el('div', 'recipe-card-type', number + ' · ' + (TYPE_LABELS[card.type] || card.type)));
        node.appendChild(paintTitle(card));
        const request = card.request || {};
        const words = request.prompt || request.words || '';
        if (card.type === 'picture' || card.type === 'clip') {
          /* The engine card is at the top of the card: the operator knows
             what makes it before they fill it in. A card that no service
             can make has no engine to name, and the hint says so. */
          const engines = enginesFor(card);
          if (engines.length) {
            const select = paintEngineSelect(card);
            const change = () => { select.hidden = false; };
            node.appendChild(paintEngineCard(card, number, engines.length > 1 ? change : null));
            node.appendChild(select);
          } else {
            node.appendChild(ui.el('p', 'field-hint recipe-no-engine', 'No service can run this here'));
          }
          const mode = MODE_LABELS[request.capability] || request.capability || 'Clip';
          const summary = card.type === 'clip' ? mode + (words ? ' · ' + words : '') : words;
          node.appendChild(ui.el('p', 'recipe-card-summary', summary || 'No words yet.'));
          if (card.type === 'clip') {
            /* The mode decides the screen Edit opens: a new clip on
               Animate, a change of a clip on Edit video. */
            const modes = ui.el('select', 'select recipe-mode');
            Object.keys(MODE_LABELS).filter((id) => id !== 'join').forEach((id) => {
              if (!enginesOfConnector(request.connector_id, id).length && id !== request.capability) return;
              const option = ui.el('option', '', MODE_LABELS[id]);
              option.value = id;
              if (id === request.capability) option.selected = true;
              modes.appendChild(option);
            });
            modes.addEventListener('change', () => {
              request.capability = modes.value;
              const engines = enginesOfConnector(request.connector_id, modes.value);
              if (!engines.some((engine) => engine.id === request.engine_id)) {
                const first = firstEngine(state, modes.value);
                request.connector_id = first.connector_id || request.connector_id;
                request.engine_id = first.engine_id;
              }
              paint();
              scheduleSave();
            });
            node.appendChild(modes);
          }
        }
        const inputs = ui.el('div', 'recipe-inputs');
        (card.inputs || []).forEach((input) => inputs.appendChild(ui.el('span', 'chip', inputSummary(input, model.doc.cards))));
        const missing = needsOperator(card, slotsFor(card));
        if (missing) inputs.appendChild(ui.el('div', 'recipe-needs', missing));
        node.appendChild(inputs);
        if (card.type === 'frame') {
          const last = ui.el('label', 'recipe-frame-last');
          const toggle = ui.el('input');
          toggle.type = 'checkbox'; toggle.checked = card.at_seconds === null || card.at_seconds === undefined;
          toggle.addEventListener('change', () => { card.at_seconds = toggle.checked ? null : 0; paint(); scheduleSave(); });
          last.appendChild(toggle); last.appendChild(ui.el('span', '', 'Last frame'));
          node.appendChild(last);
          if (!toggle.checked) node.appendChild(field('Seconds', String(card.at_seconds), (value) => {
            card.at_seconds = Number(value) || 0; scheduleSave();
          }, 'number'));
        }
        if (card.type === 'save') {
          const kind = ui.el('select', 'select');
          ['character', 'pose', 'outfit', 'location'].forEach((value) => {
            const option = ui.el('option', '', value.charAt(0).toUpperCase() + value.slice(1));
            option.value = value; option.selected = card.library_kind === value; kind.appendChild(option);
          });
          kind.addEventListener('change', () => { card.library_kind = kind.value; scheduleSave(); });
          node.appendChild(kind);
          node.appendChild(field('Name', card.library_name, (value) => { card.library_name = value; scheduleSave(); }));
        }
        if (card.type === 'join') {
          const picks = ui.el('div', 'recipe-join-picks');
          model.doc.cards.slice(0, number - 1).filter((item) => VIDEO_CARD_TYPES.indexOf(item.type) >= 0).forEach((source) => {
            const label = ui.el('label', 'recipe-check');
            const box = ui.el('input'); box.type = 'checkbox';
            box.checked = (card.inputs || []).some((input) => input.from_card === source.card_id);
            box.addEventListener('change', () => {
              const selected = (card.inputs || []).filter((input) => input.from_card !== source.card_id);
              if (box.checked) selected.push({role: 'source_video', from_card: source.card_id, slot: 'source'});
              card.inputs = model.doc.cards.filter((item) => selected.some((input) => input.from_card === item.card_id))
                .map((item) => selected.filter((input) => input.from_card === item.card_id)[0]);
              scheduleSave();
            });
            label.appendChild(box); label.appendChild(ui.el('span', '', 'Card ' + (model.doc.cards.indexOf(source) + 1) + ' · ' + source.title));
            picks.appendChild(label);
          });
          node.appendChild(picks);
        }
        if (card.type === 'add_sound') node.appendChild(paintAddSound(card, number));
        if (card.type === 'sound') node.appendChild(paintSound(card, number));
        if (card.type === 'long_video') node.appendChild(paintLongVideo(card));
        const status = card.status === 'making' ? 'Making…' : card.status === 'done' ? 'Done' :
          card.status === 'failed' ? 'Failed' : 'Waiting';
        node.appendChild(ui.statusBadge(status, card.status === 'failed' ? 'error' : card.status === 'done' ? 'ok' : ''));
        if (card.error) node.appendChild(ui.el('p', 'field-hint', card.error));
        if (card.status === 'done' && card.job_id) {
          const result = resultOf(card.job_id);
          if (result && result.artifact_id) {
            if (result.media_type === 'audio') {
              node.appendChild(audioPlayer(card.job_id, result));
            } else {
              const thumb = ui.el('img', 'recipe-thumb');
              thumb.alt = ''; thumb.loading = 'lazy';
              thumb.src = thumbUrl(card.job_id, result);
              node.appendChild(thumb);
            }
          }
        }
        const takes = paintTakes(card);
        if (takes) node.appendChild(takes);
        const pause = ui.el('label', 'recipe-pause');
        const pauseBox = ui.el('input');
        pauseBox.type = 'checkbox';
        pauseBox.checked = Boolean(card.pause_after);
        pauseBox.disabled = Boolean(model.doc.running);
        pauseBox.setAttribute('aria-label', 'Pause after this card');
        pauseBox.addEventListener('change', () => {
          card.pause_after = pauseBox.checked;
          scheduleSave();
        });
        pause.appendChild(pauseBox);
        pause.appendChild(ui.el('span', '', 'Pause after this card'));
        node.appendChild(pause);
        const actions = ui.el('div', 'recipe-card-actions');
        if (routeForCard(card) !== '#recipe') actions.appendChild(ui.button('ds-btn ds-btn--secondary', 'Edit', () => editCard(card, number)));
        const rerun = ui.button('ds-btn ds-btn--secondary', 'Re-run from here', () => run(card.card_id, false));
        rerun.disabled = Boolean(model.doc.running);
        actions.appendChild(rerun);
        actions.appendChild(ui.button('ds-btn ds-btn--ghost', 'Remove', () => removeCard(card)));
        node.appendChild(actions);
        return node;
      }

      function paintList(screen) {
        screen.appendChild(ui.el('h1', 'screen-title', 'Recipes'));
        screen.appendChild(ui.el('p', 'screen-subtitle', 'Make a row once, then run it from here.'));
        const add = ui.button('ds-btn ds-btn--primary', 'New recipe', () => createRecipe());
        screen.appendChild(add);
        screen.appendChild(ui.button('ds-btn ds-btn--secondary', 'Import project', () => importProject()));
        const list = ui.el('div', 'recipe-list');
        model.list.forEach((recipe) => {
          const row = ui.el('article', 'card recipe-list-item');
          const open = ui.button('ds-btn ds-btn--ghost recipe-list-open', recipe.name, () => loadRecipe(recipe.recipe_id));
          row.appendChild(open);
          row.appendChild(ui.el('div', 'field-hint', recipe.card_count + ' cards · Updated ' + String(recipe.updated_at || '').slice(0, 10)));
          row.appendChild(ui.button('ds-btn ds-btn--ghost', 'Delete', () => deleteRecipe(recipe)));
          list.appendChild(row);
        });
        if (!model.list.length) list.appendChild(ui.emptyState('No recipes yet.'));
        screen.appendChild(list);
      }

      function paintRecipe(screen) {
        const header = ui.el('header', 'screen-header');
        const title = ui.el('div');
        title.appendChild(ui.el('h1', 'screen-title', 'Recipe'));
        title.appendChild(field('Name', model.doc.name, (value) => { model.doc.name = value; scheduleSave(); }));
        header.appendChild(title);
        const exportButton = ui.button('ds-btn ds-btn--secondary', 'Export project',
          () => exportProject());
        exportButton.disabled = Boolean(model.doc.running);
        header.appendChild(exportButton);
        header.appendChild(ui.button('ds-btn ds-btn--secondary', 'All recipes', async () => {
          if (!await saveRecipe()) return;
          model.doc = null;
          loadList();
        }));
        screen.appendChild(header);
        const waiting = Boolean(model.doc.paused_after_card_id);
        if (waiting || model.doc.paused_after_restart) {
          const banner = ui.el('div', 'system-banner system-banner--warn');
          const words = [];
          if (model.doc.paused_after_restart) words.push('Stopped when the Mac restarted.');
          if (waiting) {
            words.push('Waiting for you. Compare takes or continue.');
          }
          banner.appendChild(ui.el('span', '', words.join(' ')));
          banner.appendChild(ui.button('ds-btn ds-btn--secondary', 'Continue', () => run(null, false)));
          screen.appendChild(banner);
        }
        const cards = ui.el('div', 'recipe-cards');
        model.doc.cards.forEach((card, index) => {
          cards.appendChild(paintCard(card, index + 1));
          if (index < model.doc.cards.length - 1) cards.appendChild(ui.el('span', 'recipe-arrow', '→'));
        });
        screen.appendChild(cards);
        screen.appendChild(ui.button('ds-btn ds-btn--secondary', 'Add card', () => addCard()));
        const reason = model.doc.cards.map((card) => needsOperator(card, slotsFor(card))).filter(Boolean)[0] || '';
        if (reason) screen.appendChild(ui.el('p', 'field-hint', reason));
        const runButton = ui.button('ds-btn ds-btn--primary', waiting ? 'Continue' : 'Make all', () => run(null, false));
        runButton.disabled = Boolean(reason) || model.doc.running;
        screen.appendChild(runButton);
        if (model.doc.running) screen.appendChild(ui.button('ds-btn ds-btn--danger', 'Stop', () => stop()));
      }

      /* The field the operator is typing in, so that a repaint does not
         take the caret away. Only a field of this screen is kept: the
         focus of another screen is none of this one's business. The name
         of the field is what finds it again; the place in the row is
         not, because the row moves. */
      function snapshotFocus() {
        const doc = global.document;
        const active = doc && doc.activeElement;
        if (!active || !root.contains(active)) return null;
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
        const field = root.querySelector('[data-testid="' + snapshot.testid + '"]');
        if (!field) return;
        if (typeof field.focus === 'function') field.focus();
        if (typeof field.setSelectionRange === 'function') {
          field.setSelectionRange(snapshot.start, snapshot.end, snapshot.direction);
        }
        field.scrollTop = snapshot.scrollTop;
      }

      function paint() {
        if (model.stopped) return;
        const focus = snapshotFocus();
        improveButtons.length = 0;
        ui.clear(root);
        /* A recipe's row of cards takes the whole width and scrolls in itself. */
        const screen = ui.el('section', 'screen screen--wide recipe-screen');
        screen.setAttribute('data-screen', 'recipe');
        if (model.note) screen.appendChild(ui.el('div', 'status status--error', model.note));
        if (model.saveState) screen.appendChild(ui.el('div', 'field-hint', model.saveState));
        if (model.doc) paintRecipe(screen); else paintList(screen);
        root.appendChild(screen);
        restoreFocus(focus);
      }

      state.load().then(async () => {
        if (handoff && handoff.intent === 'recipe-card-saved') {
          await loadRecipe(handoff.recipeId);
          if (model.doc) {
            model.doc = applySavedCard(model.doc, handoff.cardId, handoff.card);
            saveRecipe();
          }
        } else if (handoff && handoff.intent === 'recipe-open') {
          loadRecipe(handoff.recipeId);
        } else loadList();
      }, (err) => { model.note = StudioMac.api.messageOf(err); paint(); });
      /* The Mac's own settings: the Advisor is one of them. The button
         appears once the answer arrives. */
      state.loadPreferences().then((answer) => {
        if (model.stopped) return;
        const on = advisorOn(answer);
        improveButtons.forEach((node) => { node.hidden = !on; });
      }, () => {
        /* the shipped default stays */
      });
      paint();
      return {destroy: function () {
        if (model.poll) global.clearInterval(model.poll);
        if (model.saveTimer) global.clearTimeout(model.saveTimer);
        saveRecipe().finally(() => { model.stopped = true; });
      }};
    }
  };
})(window);
