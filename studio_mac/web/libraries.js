/* Studio Mac — Libraries: the Character, Pose, Outfit and Location
   pictures, the expression library (the words of the faces you use
   again), the reference videos (the clips of a movement to copy) and the
   LoRAs (the operator's own weights, kept for this Mac). */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;
  const covers = StudioMac.covers;

  const KINDS = [
    {kind: 'character', label: 'Character'},
    {kind: 'pose', label: 'Pose'},
    {kind: 'outfit', label: 'Outfit'},
    {kind: 'location', label: 'Location',
     empty: 'Add a place or background.'}
  ];

  /* The name of each library, said in words. */
  const KIND_LABEL = {};
  KINDS.forEach((entry) => { KIND_LABEL[entry.kind] = entry.label; });

  /* The reference videos: the clips of a movement. */
  const VIDEO_TAB = {kind: 'video', label: 'Videos'};

  /* The expression library: words, not pictures. */
  const EXPRESSION_TAB = {kind: 'expression', label: 'Expressions'};

  /* The LoRA library: the operator's own weights. */
  const LORA_TAB = {kind: 'lora', label: 'LoRAs'};

  /* Every library of this Mac: the four that hold pictures, and the
     three that hold words, clips and weights. */
  const TABS = KINDS.concat([EXPRESSION_TAB, VIDEO_TAB, LORA_TAB]);

  /* The name of every library, said in words: the heading of a library
     carries it. */
  TABS.forEach((entry) => { KIND_LABEL[entry.kind] = entry.label; });

  /* The cards that Libraries opens with: one card for each library, in
     the order they are read. A card says what the library holds, so its
     name is the name of the library in the plural. */
  const LIBRARIES = [
    {kind: 'character', label: 'Characters'},
    {kind: 'pose', label: 'Poses'},
    {kind: 'outfit', label: 'Outfits'},
    {kind: 'location', label: 'Locations'},
    {kind: 'expression', label: 'Expressions'},
    {kind: 'video', label: 'Videos'},
    {kind: 'lora', label: 'LoRAs'}
  ];

  /* The mark of each library. */
  const KIND_ICON = {
    character: 'identity',
    pose: 'create',
    outfit: 'card',
    location: 'globe',
    expression: 'list',
    video: 'film',
    lora: 'archive'
  };

  /* A ComfyUI on another machine of the operator's own keeps its LoRAs
     there, so Vollen Studio does not offer the local LoRA library. */
  function librariesOf() {
    if (!state.comfyIsRemote()) return LIBRARIES;
    return LIBRARIES.filter((entry) => entry.kind !== 'lora');
  }

  /* What a card counts: the word for one thing, and the word for more
     than one. */
  const LIBRARY_UNITS = {
    character: ['picture', 'pictures'],
    pose: ['picture', 'pictures'],
    outfit: ['picture', 'pictures'],
    location: ['picture', 'pictures'],
    expression: ['expression', 'expressions'],
    video: ['video', 'videos'],
    lora: ['LoRA', 'LoRAs'],
    prompts: ['prompt', 'prompts']
  };

  /* The expressions this Mac ships with. The Reset button puts this
     list back. */
  const SHIPPED_EXPRESSIONS = [
    {id: 'neutral', label: 'Neutral',
      phrase: 'a calm, neutral expression with relaxed features'},
    {id: 'soft-smile', label: 'Soft smile',
      phrase: 'a soft, closed-mouth smile with relaxed eyes'},
    {id: 'smile', label: 'Smile',
      phrase: 'a warm, natural smile showing a little of the teeth'},
    {id: 'laugh', label: 'Laughing',
      phrase: 'laughing openly, eyes creased with real amusement'},
    {id: 'serious', label: 'Serious',
      phrase: 'a serious, composed expression, lips relaxed and closed'},
    {id: 'confident', label: 'Confident',
      phrase: 'a confident, self-assured look, chin slightly raised'},
    {id: 'thoughtful', label: 'Thoughtful',
      phrase: 'a thoughtful, faraway look, gaze resting just past the camera'},
    {id: 'surprised', label: 'Surprised',
      phrase: 'a surprised look, eyebrows raised and lips slightly parted'},
    {id: 'playful', label: 'Playful',
      phrase: 'a playful, teasing half smile with one eyebrow slightly raised'},
    {id: 'sad', label: 'Sad',
      phrase: 'a quietly sad expression, eyes lowered'},
    {id: 'wink', label: 'Winking',
      phrase: 'winking with a small smile'},
    {id: 'sultry', label: 'Sultry',
      phrase: 'a sultry, half-lidded gaze with a faint smile'}
  ];

  /* The poses in words this Mac ships with. The Reset button puts this
     list back. */
  const SHIPPED_WORD_POSES = [
    {id: 'standing', label: 'Standing',
      phrase: 'standing upright, weight on one leg, arms relaxed at the sides'},
    {id: 'walking', label: 'Walking',
      phrase: 'walking toward the camera mid-stride, arms swinging naturally'},
    {id: 'sitting', label: 'Sitting',
      phrase: 'sitting on a chair, back straight, hands resting on the thighs'},
    {id: 'cross-legged', label: 'Cross-legged',
      phrase: 'sitting cross-legged on the floor, hands resting on the knees'},
    {id: 'leaning', label: 'Leaning',
      phrase: 'leaning one shoulder against a wall, arms loosely crossed'},
    {id: 'over-the-shoulder', label: 'Over the shoulder',
      phrase: 'standing turned away, looking back over the left shoulder'},
    {id: 'arms-crossed', label: 'Arms crossed',
      phrase: 'standing facing the camera with arms crossed'},
    {id: 'hands-in-pockets', label: 'Hands in pockets',
      phrase: 'standing relaxed with both hands in the pockets'},
    {id: 'hand-on-hip', label: 'Hand on hip',
      phrase: 'standing with one hand on the hip, the other arm relaxed'},
    {id: 'kneeling', label: 'Kneeling',
      phrase: 'kneeling on one knee, the other foot flat on the ground'},
    {id: 'lying', label: 'Lying',
      phrase: 'lying on the side, head propped on one hand'},
    {id: 'running', label: 'Running',
      phrase: 'running toward the camera, mid-stride, arms pumping'}
  ];

  const ALLOWED = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];

  /* The clip types this Mac keeps, and the limits it keeps them under. */
  const VIDEO_ALLOWED = ['video/mp4', 'video/quicktime', 'video/webm'];
  const VIDEO_ACCEPT = 'video/mp4,video/quicktime,video/webm';
  const MAX_VIDEO_BYTES = 200 * 1024 * 1024;
  const MAX_VIDEO_SECONDS = 120;

  /* The LoRA files this Mac reads: safetensors only, and two gigabytes
     each. The families a LoRA may belong to are the ones the Mac says:
     the Mac reads the header of the file and answers. */
  const LORA_ACCEPT = '.safetensors';
  const MAX_LORA_BYTES = 2 * 1024 * 1024 * 1024;

  /* The pick tray: one picture per slot, kept for this session, sent to
     Quick Create in one go (the original Hub's tray). */
  const TRAY_KEY = 'studio-mac-pick-tray';
  function readTray() {
    try { return JSON.parse(global.sessionStorage.getItem(TRAY_KEY) || '{}') || {}; } catch (_) { return {}; }
  }
  function writeTray(tray) {
    try { global.sessionStorage.setItem(TRAY_KEY, JSON.stringify(tray)); } catch (_) { /* this page only */ }
  }

  function assetIdOf(asset) {
    return asset && (asset.asset_id || asset.id) ? String(asset.asset_id || asset.id) : '';
  }

  function assetNameOf(asset) {
    return asset && (asset.display_name || asset.name) ? String(asset.display_name || asset.name) : '';
  }

  function contentUrlOf(asset) {
    if (!asset) return '';
    if (asset.content_url) return asset.content_url;
    if (asset.url) return asset.url;
    return '/api/assets/' + encodeURIComponent(assetIdOf(asset)) + '/content';
  }

  /* The small copy of a library item. A character shows the front of it.
     The picture of a character may move, and the mark of the picture is
     in the address: the old small copy must not stay on the screen. */
  function thumbnailUrlOf(asset) {
    if (!asset) return '';
    const pictures = state.referencePictures(asset);
    if (pictures.length && pictures[0].thumbnail_url) {
      return pictures[0].thumbnail_url;
    }
    return '/api/assets/' + encodeURIComponent(assetIdOf(asset)) + '/thumbnail';
  }

  function videoIdOf(video) {
    return video && video.video_id ? String(video.video_id) : '';
  }

  function videoNameOf(video) {
    return video && video.display_name ? String(video.display_name) : '';
  }

  /* Lower-case slug of a name: every run outside a-z0-9 becomes one dash. */
  function slugify(name) {
    return String(name || '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+/, '')
      .replace(/-+$/, '');
  }

  /* The tab named in the address: #libraries?tab=expression. */
  function tabFromHash() {
    const hash = String(global.location.hash || '');
    const cut = hash.indexOf('?');
    if (cut < 0) return '';
    const found = hash.slice(cut + 1).split('&').filter((part) =>
      part.indexOf('tab=') === 0)[0];
    if (!found) return '';
    const kind = decodeURIComponent(found.slice(4));
    return librariesOf().some((entry) => entry.kind === kind) ? kind : '';
  }

  /* The view named in the address: #libraries?tab=pose&view=words. The
     Pose library holds two things, and the address says which one is
     open. */
  function viewFromHash() {
    const hash = String(global.location.hash || '');
    const cut = hash.indexOf('?');
    if (cut < 0) return '';
    const found = hash.slice(cut + 1).split('&').filter((part) =>
      part.indexOf('view=') === 0)[0];
    if (!found) return '';
    const view = decodeURIComponent(found.slice(5));
    return view === 'words' ? 'words' : '';
  }

  function extensionFor(mime) {
    const known = {'video/mp4': 'mp4', 'video/quicktime': 'mov', 'video/webm': 'webm'};
    return known[String(mime || '').toLowerCase()] || 'mp4';
  }

  /* The host of an address, for the import list. */
  function hostOf(url) {
    const text = String(url || '');
    const cut = text.indexOf('://');
    if (cut < 0) return '';
    const rest = text.slice(cut + 3);
    const stop = rest.search(/[/?#]/);
    return stop < 0 ? rest : rest.slice(0, stop);
  }

  StudioMac.screens['#libraries'] = {
    title: 'Libraries',

    mount: function (root) {
      const model = {
        /* The library that is open. An empty kind means the cards: the
           libraries themselves, one card each. */
        kind: '',
        items: [],
        stopped: false,
        tray: readTray(),
        /* The Pose library holds two things: the pose pictures and the
           poses in words. This says which one is open. */
        wordView: false,
        /* Whether a pose picture is being made right now. The job it
           made is kept in the session, not here: the screen finds it
           again when it is opened. */
        makingPose: false,
        /* The model the LoRAs are shown for. An empty name means all of
           them. It is remembered for this session only. */
        loraFamily: '',
        /* The pictures that stand for the things of the word libraries,
           by the id of the thing. */
        links: {},
        /* The sheet that is open now, when there is one. */
        sheet: null,
        /* A clip handed here by Animate opens straight into Trim. */
        trimVideoId: '',
        /* How far the sweep of the pictures has come. */
        sweep: {running: false, done: 0, total: 0, kinds: []},
        /* The watcher of that sweep, and the way to stop it. */
        stopWatch: null
      };

      /* The sheet that is open now is closed before another one comes. */
      function closeSheet() {
        if (model.sheet) {
          const sheet = model.sheet;
          model.sheet = null;
          ui.closeDialog(sheet.dialog);
        }
      }
      /* The wait for a pose picture stops when the screen is left: a
         screen that is gone has nothing to wait for. */
      const posePoller = new AbortController();
      /* The tab may be named in the address, so that a link may open
         it: #libraries?tab=expression. */
      const named = tabFromHash();
      if (named) model.kind = named;
      /* The view may be named too: #libraries?tab=pose&view=words. */
      if (viewFromHash() === 'words' && model.kind === 'pose') {
        model.wordView = true;
      }
      const handoff = state.takeHandoff();
      if (handoff && handoff.intent === 'trim-video' && handoff.videoId) {
        model.kind = 'video';
        model.trimVideoId = String(handoff.videoId);
      } else if (handoff && handoff.intent === 'browse' && librariesOf().some((entry) => entry.kind === handoff.kind)) {
        /* A handoff sends the operator to one library: it opens at
           once, and the cards wait behind the arrow at the top. */
        model.kind = handoff.kind;
        /* The poses in words belong to the Pose library alone. */
        if (model.kind !== 'pose') model.wordView = false;
      } else if (handoff) {
        state.setHandoff(handoff);
      }

      const screen = ui.el('section', 'screen screen--wide');
      screen.setAttribute('data-screen', 'libraries');

      const header = ui.el('header', 'screen-header');
      /* The way back to the cards: it is only there when a library is
         open, because the cards are the way in. */
      const back = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Libraries',
        () => openCards(), {icon: 'back'});
      back.setAttribute('data-testid', 'libraries-back');
      const titleBox = ui.el('div');
      const heading = ui.el('h1', 'screen-title', 'Libraries');
      titleBox.appendChild(heading);
      titleBox.appendChild(ui.el('p', 'screen-subtitle', 'The pictures you keep on ' +
        StudioMac.wording.this() + '.'));
      header.appendChild(back);
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('libraries-outfits-poses'));
      screen.appendChild(header);

      /* The two ways in: a file from this device, or a link to a page.
         They sit on one row under the heading, and neither is cut short.
         The expression library is words: it is added and put back, not
         uploaded. */
      const upload = ui.button('ds-btn ds-btn--primary', 'Upload', () => uploadCurrent(upload), {icon: 'upload'});
      upload.setAttribute('data-testid', 'libraries-upload');
      /* The pose maker: a picture of a person becomes a plain mannequin
         in the same pose, and the result is kept in this library. */
      const makePose = ui.button('ds-btn ds-btn--secondary', 'Make pose picture',
        () => openPoseSource(), {icon: 'create'});
      makePose.setAttribute('data-testid', 'libraries-make-pose');
      const importBtn = ui.button('ds-btn ds-btn--secondary', 'Import link', () => openImport(), {icon: 'import'});
      importBtn.setAttribute('data-testid', 'libraries-import');
      const addExpression = ui.button('ds-btn ds-btn--primary', 'Add expression',
        () => openExpressionSheet(null), {icon: 'create'});
      addExpression.setAttribute('data-testid', 'libraries-expression-add');
      /* The things that are done to the whole library live in a small
         menu, so that the heading says only what the library is. */
      const expressionMenu = ui.iconButton('more', 'More actions',
        () => openExpressionMenu(), {testid: 'libraries-expression-menu'});
      /* The word poses are words too: they are added and put back, not
         uploaded. */
      const addWordPose = ui.button('ds-btn ds-btn--primary', 'Add word pose',
        () => openWordPoseSheet(null), {icon: 'create'});
      addWordPose.setAttribute('data-testid', 'libraries-word-pose-add');
      const wordPoseMenu = ui.iconButton('more', 'More actions',
        () => openWordPoseMenu(), {testid: 'libraries-word-pose-menu'});
      const headActions = ui.el('div', 'screen-actions-row screen-actions-row--wrap');
      headActions.appendChild(upload);
      headActions.appendChild(makePose);
      headActions.appendChild(importBtn);
      headActions.appendChild(addExpression);
      headActions.appendChild(expressionMenu);
      headActions.appendChild(addWordPose);
      headActions.appendChild(wordPoseMenu);
      screen.appendChild(headActions);

      /* The Pose library holds two things: the pose pictures and the
         poses in words. The strip says which one is open. */
      const poseViews = ui.el('div', 'pose-views');
      poseViews.setAttribute('data-testid', 'libraries-pose-views');
      const poseViewsLabel = ui.el('span', 'field-label', 'Pose as');
      const poseViewChips = ui.el('div', 'chips');
      poseViews.appendChild(poseViewsLabel);
      poseViews.appendChild(poseViewChips);
      screen.appendChild(poseViews);

      /* What the Mac is doing right now: an upload, mostly. */
      const status = ui.el('p', 'settings-note');
      status.setAttribute('role', 'status');
      status.setAttribute('data-testid', 'libraries-status');
      status.hidden = true;
      screen.appendChild(status);

      /* The line that says how far the sweep of the pictures has come.
         It is only there for the libraries of words. */
      const coverRunner = ui.el('div', 'prompt-runner');
      coverRunner.setAttribute('data-testid', 'libraries-cover-runner');
      screen.appendChild(coverRunner);

      /* The cards: the libraries themselves, one card each. They are
         what Libraries opens with. */
      const cards = ui.el('div', 'library-grid');
      cards.setAttribute('data-testid', 'libraries-cards');
      screen.appendChild(cards);

      /* The models the LoRAs belong to: a row of chips that says which
         one the list shows. It is only there for the LoRA library. */
      const loraFilter = ui.el('div', 'chips');
      loraFilter.setAttribute('data-testid', 'libraries-lora-models');
      loraFilter.hidden = true;
      screen.appendChild(loraFilter);

      const grid = ui.el('div', 'media-grid asset-grid');
      grid.setAttribute('data-testid', 'libraries-grid');
      screen.appendChild(grid);

      const trayBar = ui.el('div', 'create-bar pick-tray');
      trayBar.setAttribute('data-testid', 'libraries-tray');
      screen.appendChild(trayBar);

      root.appendChild(screen);

      function isVideo() {
        return model.kind === 'video';
      }

      /* The expression library: words, not pictures. */
      function isExpression() {
        return model.kind === 'expression';
      }

      /* The poses in words: the other half of the Pose library. */
      function isWords() {
        return model.kind === 'pose' && model.wordView;
      }

      /* The LoRA library: the operator's own weights. */
      function isLora() {
        return model.kind === 'lora';
      }

      /* The library is in the address, so that a link may open it and a
         reload keeps it. The view of the Pose library goes with it. */
      function rememberTab(kind) {
        const view = (kind === 'pose' && model.wordView) ? '&view=words' : '';
        try {
          global.history.replaceState(null, '',
            '#libraries?tab=' + encodeURIComponent(kind) + view);
        } catch (err) {
          /* the address stays as it is */
        }
      }

      /* A button that is not wanted in this library is taken off the
         screen: the hidden flag alone would not do it, because a button
         has its own display rule. */
      function showButton(button, wanted) {
        button.hidden = !wanted;
        button.style.display = wanted ? '' : 'none';
      }

      /* One line about what the Mac is doing now. */
      function setStatus(text) {
        status.textContent = text || '';
        status.hidden = !text;
      }

      function paintTray() {
        ui.clear(trayBar);
        const picked = KINDS.filter((k) => model.tray[k.kind]);
        trayBar.hidden = picked.length === 0;
        if (!picked.length) return;
        const chips = ui.el('div', 'chips');
        picked.forEach((entry) => {
          /* A pick that can be taken away again: the cross is its own
             button, with the words in its name. */
          const chip = ui.removableChip(entry.label + ': ' + (assetNameOf(model.tray[entry.kind]) || 'picture'), () => {
            delete model.tray[entry.kind];
            writeTray(model.tray);
            paintTray();
          }, {ariaLabel: 'Remove ' + entry.label + ' pick',
            thumb: thumbnailUrlOf(model.tray[entry.kind])});
          chips.appendChild(chip);
        });
        trayBar.appendChild(chips);
        const send = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Send to Quick Create (' + picked.length + ')', () => {
          state.setHandoff({intent: 'picks', picks: Object.assign({}, model.tray)});
          model.tray = {};
          writeTray(model.tray);
          StudioMac.router.go('#create');
        }, {icon: 'create'});
        send.setAttribute('data-testid', 'libraries-send');
        trayBar.appendChild(send);
      }

      /* Import pictures from a web page into a library. */
      function openImport() {
        if (isExpression()) return;
        if (isWords()) return;
        if (isLora()) return;
        if (isVideo()) {
          openVideoImport();
          return;
        }
        openPictureImport();
      }

      function openPictureImport() {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        body.appendChild(ui.el('p', 'settings-note', 'Paste a link to a public page with pictures, tick the ones to keep, and choose the library.'));
        const url = ui.el('input', 'text-input');
        url.type = 'url';
        url.placeholder = 'https://…';
        url.setAttribute('aria-label', 'Web address');
        url.setAttribute('data-testid', 'libraries-import-url');
        body.appendChild(url);
        let target = model.kind;
        const kinds = ui.el('div', 'chips');
        KINDS.forEach((entry) => {
          const chip = ui.button('chip' + (entry.kind === target ? ' is-on' : ''), entry.label, () => {
            target = entry.kind;
            kinds.querySelectorAll('.chip').forEach((c) => c.classList.toggle('is-on', c === chip));
          });
          chip.setAttribute('data-testid', 'libraries-import-kind-' + entry.kind);
          kinds.appendChild(chip);
        });
        body.appendChild(kinds);
        const statusLine = ui.el('p', 'settings-note');
        statusLine.setAttribute('role', 'status');
        body.appendChild(statusLine);
        const results = ui.el('div', 'media-grid');
        body.appendChild(results);
        const read = ui.button('ds-btn ds-btn--primary', 'Find pictures', () => readPage(), {icon: 'search'});
        read.setAttribute('data-testid', 'libraries-import-read');
        const save = ui.button('ds-btn ds-btn--primary', 'Save selected', () => saveSelected(), {icon: 'check'});
        save.setAttribute('data-testid', 'libraries-import-save');
        save.hidden = true;
        const sheet = ui.openSheet({title: 'Import pictures', body: body, actions: [read, save], size: 'full'});
        let found = [];

        async function readPage() {
          const link = url.value.trim();
          if (!link) { statusLine.textContent = 'Paste a web address first.'; return; }
          read.disabled = true;
          statusLine.textContent = 'Reading the page…';
          ui.clear(results);
          save.hidden = true;
          try {
            const answer = await StudioMac.api.post('/api/assets/import/preview', {url: link});
            found = (answer && Array.isArray(answer.candidates)) ? answer.candidates : [];
            if (!found.length) { statusLine.textContent = 'No pictures were found on that page.'; return; }
            statusLine.textContent = found.length + ' pictures on ' + (answer.source || 'that page') + '. Tick the ones to keep (max 30).';
            found.forEach((item, index) => {
              const cell = ui.el('label', 'media-tile');
              const img = ui.el('img');
              /* The Mac fetches the thumbnail with the import's address checks. */
              img.src = '/api/assets/import/thumb?url=' + encodeURIComponent(item.url);
              img.alt = item.name;
              img.loading = 'lazy';
              img.referrerPolicy = 'no-referrer';
              img.onerror = () => { cell.hidden = true; };
              const box = ui.el('input');
              box.type = 'checkbox';
              box.dataset.index = String(index);
              box.setAttribute('data-testid', 'libraries-import-item');
              cell.appendChild(img);
              cell.appendChild(box);
              results.appendChild(cell);
            });
            save.hidden = false;
          } catch (err) {
            statusLine.textContent = StudioMac.api.messageOf(err);
          } finally {
            read.disabled = false;
          }
        }

        async function saveSelected() {
          const picked = Array.prototype.slice.call(results.querySelectorAll('input[type=checkbox]'))
            .filter((box) => box.checked)
            .map((box) => found[Number(box.dataset.index)])
            .slice(0, 30);
          if (!picked.length) { statusLine.textContent = 'Tick at least one picture.'; return; }
          save.disabled = true;
          statusLine.textContent = 'Saving ' + picked.length + '…';
          try {
            const done = await StudioMac.api.post('/api/assets/import', {kind: target, items: picked});
            statusLine.textContent = 'Saved ' + done.saved + ' of ' + picked.length + '.' +
              (done.failed && done.failed.length ? ' Not saved: ' + done.failed.join('; ') : '');
            if (target === model.kind) load();
            if (!done.failed || !done.failed.length) sheet.close();
          } catch (err) {
            statusLine.textContent = StudioMac.api.messageOf(err);
          } finally {
            save.disabled = false;
          }
        }
      }

      /* Import videos from a web page into the reference library. */
      function openVideoImport() {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        body.appendChild(ui.el('p', 'settings-note', 'Paste a link to a public page with videos, tick the ones to keep, and save them. Up to 10 at a time, 200 MB and two minutes each.'));
        const url = ui.el('input', 'text-input');
        url.type = 'url';
        url.placeholder = 'https://…';
        url.setAttribute('aria-label', 'Web address');
        url.setAttribute('data-testid', 'libraries-video-import-url');
        body.appendChild(url);
        /* RedGifs pages point at the copy without sound: take the one
           with sound instead. The last choice is remembered here. */
        const SOUND_KEY = 'studio-mac.video-import.with-sound';
        let withSound = true;
        try { withSound = window.localStorage.getItem(SOUND_KEY) !== '0'; } catch (err) { withSound = true; }
        const soundRow = ui.el('label', 'video-import-sound');
        const soundBox = ui.el('input');
        soundBox.type = 'checkbox';
        soundBox.checked = withSound;
        soundBox.setAttribute('data-testid', 'libraries-video-import-sound');
        soundRow.appendChild(soundBox);
        soundRow.appendChild(document.createTextNode(' RedGifs: take the copy with sound'));
        body.appendChild(soundRow);
        soundBox.addEventListener('change', () => {
          withSound = soundBox.checked;
          try { window.localStorage.setItem(SOUND_KEY, withSound ? '1' : '0'); } catch (err) { /* not kept */ }
          if (found.length) readPage();
        });
        const statusLine = ui.el('p', 'settings-note');
        statusLine.setAttribute('role', 'status');
        body.appendChild(statusLine);
        const results = ui.el('div', 'stack');
        body.appendChild(results);
        const read = ui.button('ds-btn ds-btn--primary', 'Find videos', () => readPage(), {icon: 'search'});
        read.setAttribute('data-testid', 'libraries-video-import-read');
        const save = ui.button('ds-btn ds-btn--primary', 'Save selected', () => saveSelected(), {icon: 'check'});
        save.setAttribute('data-testid', 'libraries-video-import-save');
        save.hidden = true;
        const sheet = ui.openSheet({title: 'Import videos', body: body, actions: [read, save], size: 'full'});
        let found = [];

        async function readPage() {
          const link = url.value.trim();
          if (!link) { statusLine.textContent = 'Paste a web address first.'; return; }
          read.disabled = true;
          statusLine.textContent = 'Reading the page…';
          ui.clear(results);
          save.hidden = true;
          try {
            const answer = await StudioMac.api.post('/api/videos/import/preview', {url: link, with_sound: withSound});
            found = (answer && Array.isArray(answer.candidates)) ? answer.candidates : [];
            if (!found.length) { statusLine.textContent = 'No videos were found on that page.'; return; }
            statusLine.textContent = found.length + ' videos on ' + (answer.source || 'that page') + '. Tick the ones to keep (max 10).';
            found.forEach((item, index) => {
              /* No preview here: a page can point at anything, and a clip
                 that starts by itself is never what the operator wanted. */
              const cell = ui.el('label', 'video-candidate');
              const box = ui.el('input');
              box.type = 'checkbox';
              box.dataset.index = String(index);
              box.setAttribute('data-testid', 'libraries-video-import-item');
              const text = ui.el('div', 'video-candidate-text');
              text.appendChild(ui.el('div', '', item.name || 'Video'));
              text.appendChild(ui.el('div', 'video-candidate-host', hostOf(item.url)));
              cell.appendChild(box);
              cell.appendChild(text);
              results.appendChild(cell);
            });
            save.hidden = false;
          } catch (err) {
            statusLine.textContent = StudioMac.api.messageOf(err);
          } finally {
            read.disabled = false;
          }
        }

        async function saveSelected() {
          const picked = Array.prototype.slice.call(results.querySelectorAll('input[type=checkbox]'))
            .filter((box) => box.checked)
            .map((box) => found[Number(box.dataset.index)])
            .slice(0, 10);
          if (!picked.length) { statusLine.textContent = 'Tick at least one video.'; return; }
          save.disabled = true;
          statusLine.textContent = 'Saving ' + picked.length + '…';
          try {
            const done = await StudioMac.api.post('/api/videos/import', {items: picked});
            statusLine.textContent = 'Saved ' + done.saved + ' of ' + picked.length + '.' +
              (done.failed && done.failed.length ? ' Not saved: ' + done.failed.join('; ') : '');
            load();
            if (!done.failed || !done.failed.length) sheet.close();
          } catch (err) {
            statusLine.textContent = StudioMac.api.messageOf(err);
          } finally {
            save.disabled = false;
          }
        }
      }

      /* The cards: one for each library, with the number of things it
         holds and a few of its newest pictures, and one for the saved
         prompts. They are what Libraries opens with, and they replace
         the strip of tabs: a card is opened, and the library opens in
         place of the cards. */
      function paintCards(summary) {
        ui.clear(cards);
        /* The libraries that hold nothing wait at the end, dimmed: the
           ones that are in use come first. */
        const entries = librariesOf().slice().sort((one, other) => {
          const emptyOne = emptyLibrary(one.kind, summary[one.kind]) ? 1 : 0;
          const emptyOther = emptyLibrary(other.kind, summary[other.kind]) ? 1 : 0;
          return emptyOne - emptyOther;
        });
        entries.forEach((entry) => {
          const card = ui.el('button', 'library-card');
          card.type = 'button';
          card.setAttribute('data-testid', 'libraries-card-' + entry.kind);
          card.setAttribute('data-kind', entry.kind);
          const iconWrap = ui.el('span', 'library-card-icon');
          iconWrap.appendChild(ui.icon(KIND_ICON[entry.kind] || 'references', {size: 'lg'}));
          card.appendChild(iconWrap);
          card.appendChild(ui.el('span', 'library-card-label', entry.label));
          card.appendChild(ui.el('span', 'library-card-count', countText(entry.kind, summary[entry.kind])));
          const thumbs = ui.el('span', 'library-card-thumbs');
          const pictures = (summary[entry.kind] && summary[entry.kind].thumbnails) || [];
          pictures.forEach((url) => {
            const image = ui.el('img');
            image.src = url;
            image.alt = '';
            image.loading = 'lazy';
            thumbs.appendChild(image);
          });
          /* A library of words has no pictures to show. */
          if (pictures.length) card.appendChild(thumbs);
          if (emptyLibrary(entry.kind, summary[entry.kind])) {
            card.classList.add('is-empty');
          }
          card.addEventListener('click', () => openTab(entry.kind));
          cards.appendChild(card);
        });
        cards.appendChild(promptsCard(summary.prompts));
      }

      /* Whether a library holds nothing at all. */
      function emptyLibrary(kind, entry) {
        const found = entry || {};
        if (kind === 'pose') {
          return !Number(found.count || 0) && !Number(found.word_count || 0);
        }
        return !Number(found.count || 0);
      }

      /* The saved prompts are a card of their own here: they are not a
         library of pictures, but they are kept the same way, and the
         screen that holds them is one tap away. The card opens that
         screen; the prompts are still reachable from Quick Create. */
      function promptsCard(entry) {
        const found = entry || {};
        const card = ui.el('button', 'library-card');
        card.type = 'button';
        card.setAttribute('data-testid', 'libraries-card-prompts');
        card.setAttribute('data-kind', 'prompts');
        const iconWrap = ui.el('span', 'library-card-icon');
        iconWrap.appendChild(ui.icon(KIND_ICON.prompts || 'list', {size: 'lg'}));
        card.appendChild(iconWrap);
        card.appendChild(ui.el('span', 'library-card-label', 'Prompts'));
        card.appendChild(ui.el('span', 'library-card-count', countText('prompts', found)));
        const thumbs = ui.el('span', 'library-card-thumbs');
        const pictures = found.thumbnails || [];
        pictures.forEach((url) => {
          const image = ui.el('img');
          image.src = url;
          image.alt = '';
          image.loading = 'lazy';
          thumbs.appendChild(image);
        });
        /* A prompt without a picture has nothing to show. */
        if (pictures.length) card.appendChild(thumbs);
        if (emptyLibrary('prompts', found)) card.classList.add('is-empty');
        card.addEventListener('click', () => StudioMac.router.go('#prompts'));
        return card;
      }

      /* What a card says the library holds. The Pose library holds
         poses in pictures and in words, and says both. */
      function countText(kind, entry) {
        const found = entry || {};
        const count = Number(found.count || 0);
        if (kind === 'pose') {
          const parts = [];
          if (count) parts.push(plural(count, 'picture', 'pictures'));
          const words = Number(found.word_count || 0);
          if (words) parts.push(plural(words, 'word', 'words'));
          return parts.length ? parts.join(', ') : 'Nothing yet';
        }
        if (!count) return 'Nothing yet';
        const units = LIBRARY_UNITS[kind] || ['thing', 'things'];
        return plural(count, units[0], units[1]);
      }

      /* One thing, or more than one: the word that fits the number. */
      function plural(count, one, many) {
        return count + ' ' + (count === 1 ? one : many);
      }

      /* The numbers of the libraries, by kind. */
      function summaryOf(body) {
        const found = {};
        const items = (body && Array.isArray(body.items)) ? body.items : [];
        items.forEach((item) => {
          if (!item || !item.kind) return;
          found[item.kind] = item;
        });
        return found;
      }

      /* The library that is open. */
      function openTab(kind) {
        model.kind = kind;
        /* The poses in words belong to the Pose library alone. */
        if (kind !== 'pose') model.wordView = false;
        rememberTab(kind);
        paintChrome();
        load();
      }

      /* The cards again: the way back from a library. The library that
         was open is not remembered: the cards are always the way in. */
      function openCards() {
        model.kind = '';
        model.wordView = false;
        try {
          global.history.replaceState(null, '', '#libraries');
        } catch (err) {
          /* the address stays as it is */
        }
        paintChrome();
        loadSummary();
      }

      /* The chrome of the screen: the way back, the heading, the
         buttons of the library that is open, and the grid it is drawn
         in. The cards and the library never show at the same time. */
      function paintChrome() {
        const inside = Boolean(model.kind);
        showButton(back, inside);
        heading.textContent = inside ? (KIND_LABEL[model.kind] || 'Libraries') : 'Libraries';
        showButton(headActions, inside);
        showButton(cards, !inside);
        showButton(grid, inside);
        /* The row of chips belongs to the LoRA library alone. */
        loraFilter.hidden = !isLora();
        paintPoseViews();
        paintToolbar();
      }

      /* The toolbar acts on the library that is open: pictures, clips,
         the words of the expression library, the poses in words or the
         operator's own LoRAs. */
      function paintToolbar() {
        const mode = isVideo() ? 'video' : (isLora() ? 'lora' : 'picture');
        upload.setAttribute('data-mode', mode);
        importBtn.setAttribute('data-mode', mode);
        const words = isExpression();
        const poses = isWords();
        const tile = words || poses;
        showButton(upload, !tile);
        /* The pose maker belongs to the Pose library only, and to the
           pictures of it: the poses in words are not made. */
        showButton(makePose, model.kind === 'pose' && !poses);
        showButton(importBtn, !tile && !isLora());
        showButton(addExpression, words);
        showButton(expressionMenu, words);
        showButton(addWordPose, poses);
        showButton(wordPoseMenu, poses);
        /* The word libraries are a grid of pictures, like the shelf of
           the prompts. */
        grid.className = tile
          ? 'picker-list picker-list--grid ' + (words ? 'expression-grid' : 'word-pose-grid')
          : 'media-grid asset-grid' + (isLora() ? ' lora-grid' : '');
        showButton(coverRunner, tile);
      }

      /* The strip of the Pose library: the pose pictures, or the poses
         in words. It is only there on that library. */
      function paintPoseViews() {
        ui.clear(poseViewChips);
        const wanted = model.kind === 'pose';
        poseViews.hidden = !wanted;
        poseViews.style.display = wanted ? '' : 'none';
        if (!wanted) return;
        [['pictures', 'Pictures'], ['words', 'Words']].forEach((entry) => {
          const chip = ui.button('chip', entry[1], () => openPoseView(entry[0]));
          chip.setAttribute('data-testid', 'libraries-pose-view-' + entry[0]);
          if ((entry[0] === 'words') === model.wordView) chip.classList.add('is-on');
          poseViewChips.appendChild(chip);
        });
      }

      /* The Pose library, one half or the other. */
      function openPoseView(view) {
        model.wordView = view === 'words';
        rememberTab(model.kind);
        paintPoseViews();
        paintToolbar();
        load();
      }

      function tileFor(asset) {
        const tile = ui.el('button', 'media-tile');
        tile.setAttribute('data-testid', 'libraries-tile');
        tile.setAttribute('data-asset-id', assetIdOf(asset));
        const image = ui.el('img');
        image.src = contentUrlOf(asset);
        image.alt = assetNameOf(asset);
        image.loading = 'lazy';
        tile.appendChild(image);
        const meta = ui.el('div', 'media-tile-meta');
        meta.appendChild(ui.el('div', '', assetNameOf(asset)));
        tile.appendChild(meta);
        tile.addEventListener('click', () => openSheet(asset));
        return tile;
      }

      /* A reference video: the poster frame, and how long the clip is. */
      function videoTileFor(video) {
        const tile = ui.el('button', 'media-tile');
        tile.setAttribute('data-testid', 'libraries-video-tile');
        tile.setAttribute('data-video-id', videoIdOf(video));
        const frame = ui.el('div', 'media-tile-frame');
        if (video.poster_url) {
          const image = ui.el('img');
          image.src = video.poster_url;
          image.alt = videoNameOf(video);
          image.loading = 'lazy';
          frame.appendChild(image);
        } else {
          const holder = ui.el('div', 'media-tile-film');
          holder.appendChild(ui.icon('film', {size: 'lg'}));
          frame.appendChild(holder);
        }
        const play = ui.el('span', 'media-tile-play');
        play.setAttribute('data-testid', 'libraries-video-play-badge');
        play.appendChild(ui.icon('play', {size: 'md', filled: true}));
        frame.appendChild(play);
        if (video.duration_ms) {
          frame.appendChild(ui.el('span', 'media-tile-badge',
            StudioMac.fmt.clipLength(video.duration_ms)));
        }
        tile.appendChild(frame);
        const meta = ui.el('div', 'media-tile-meta');
        meta.appendChild(ui.el('div', '', videoNameOf(video)));
        tile.appendChild(meta);
        tile.addEventListener('click', () => {
          const sheet = openVideoSheet(video);
          const player = sheet && sheet.dialog.querySelector('video');
          if (player) {
            document.querySelectorAll('video').forEach((other) => {
              if (other !== player) other.pause();
            });
            const started = player.play();
            if (started && typeof started.catch === 'function') started.catch(() => {});
          }
        });
        return tile;
      }

      function paint() {
        ui.clear(grid);
        if (isExpression()) {
          paintExpressions();
          return;
        }
        if (isWords()) {
          paintWordPoses();
          return;
        }
        if (isLora()) {
          paintLoras();
          return;
        }
        if (!model.items.length) {
          /* An empty library says what it wants. The button that fills it
             is the one under the heading, so it is not repeated here. */
          if (isVideo()) {
            grid.appendChild(ui.emptyState(
              'Add your first reference video. Short clips (under 2 minutes) of a movement you want to copy work best.'));
            return;
          }
          const kind = KINDS.filter((entry) => entry.kind === model.kind)[0];
          const name = kind ? kind.label : 'picture';
          grid.appendChild(ui.emptyState((kind && kind.empty) || ('Add your first ' + name + ' picture.')));
          return;
        }
        model.items.forEach((item) => grid.appendChild(isVideo() ? videoTileFor(item) : tileFor(item)));
      }

      /* ---- the LoRA library ---- */

      /* One LoRA: its name, the model it belongs to and how hard it
         pushes. A tap on the row opens it; the ⋯ holds what else may
         be done with it. */
      function loraRow(lora) {
        const row = ui.el('div', 'card expression-entry');
        row.setAttribute('data-testid', 'libraries-lora');
        row.setAttribute('data-lora-id', String(lora.lora_id || ''));
        const words = ui.el('button', 'expression-words expression-open');
        words.type = 'button';
        words.setAttribute('data-testid', 'libraries-lora-open');
        words.setAttribute('aria-label', 'Edit ' + (lora.name || 'this LoRA'));
        words.appendChild(ui.el('div', 'expression-label', lora.name || 'LoRA'));
        const family = lora.family_label || lora.family_id || '';
        const meta = [];
        if (family) meta.push(family);
        meta.push('strength ' + ui.loraStrengthText(lora.default_strength));
        words.appendChild(ui.el('div', 'expression-phrase', meta.join(' · ')));
        words.addEventListener('click', () => openLoraSheet(lora));
        row.appendChild(words);
        const actions = ui.el('div', 'row row--end');
        const more = ui.iconButton('more', 'More actions', (event) => {
          /* The ⋯ is a thing of its own: it does not open the LoRA. */
          if (event && event.stopPropagation) event.stopPropagation();
          openLoraMenu(lora);
        }, {testid: 'libraries-lora-more'});
        actions.appendChild(more);
        row.appendChild(actions);
        return row;
      }

      /* What may be done with one LoRA: Edit, and Delete last. */
      function openLoraMenu(lora) {
        ui.overflowMenu([
          {
            label: 'Edit',
            icon: 'edit',
            testid: 'libraries-lora-edit',
            onClick: () => openLoraSheet(lora)
          },
          {
            label: 'Delete',
            icon: 'trash',
            danger: true,
            testid: 'libraries-lora-delete',
            onClick: () => armDeleteLora(lora)
          }
        ], {title: lora.name || 'LoRA'});
      }

      /* The models the LoRAs belong to: one entry for each model, in the
         order the models first appear. */
      function loraFamilies() {
        const families = [];
        model.items.forEach((item) => {
          const id = String((item && item.family_id) || '');
          if (!id) return;
          if (families.some((entry) => entry.id === id)) return;
          families.push({id: id, label: item.family_label || id});
        });
        return families;
      }

      /* The row of chips that says which model the LoRAs are shown for:
         All, and then one chip for each model the LoRAs belong to. One
         model only is no choice, and the row goes away. */
      function paintLoraFilter() {
        ui.clear(loraFilter);
        const families = loraFamilies();
        /* The model that was chosen may be gone: the list falls back to
           all of them. */
        if (model.loraFamily &&
            !families.some((entry) => entry.id === model.loraFamily)) {
          model.loraFamily = '';
        }
        if (families.length < 2) {
          loraFilter.hidden = true;
          return;
        }
        loraFilter.hidden = false;
        const chosen = model.loraFamily;
        const all = ui.button('chip', 'All', () => {
          model.loraFamily = '';
          paint();
        });
        all.setAttribute('data-testid', 'libraries-lora-filter-all');
        if (!chosen) all.classList.add('is-on');
        loraFilter.appendChild(all);
        families.forEach((family) => {
          const chip = ui.button('chip', family.label, () => {
            model.loraFamily = family.id;
            paint();
          });
          chip.setAttribute('data-testid', 'libraries-lora-filter-' + family.id);
          if (chosen === family.id) chip.classList.add('is-on');
          loraFilter.appendChild(chip);
        });
      }

      function paintLoras() {
        paintLoraFilter();
        if (!model.items.length) {
          grid.appendChild(ui.emptyState(
            'Add your first LoRA: a .safetensors file of your own. It is kept in the models folder of ComfyUI, and it may be used with the model it belongs to.'));
          return;
        }
        const chosen = model.loraFamily;
        if (chosen) {
          /* One model: the LoRAs of that model, and nothing else. */
          model.items.filter((item) =>
            String((item && item.family_id) || '') === chosen)
            .forEach((item) => grid.appendChild(loraRow(item)));
          return;
        }
        /* All of them: a name above each group, so that the LoRAs of one
           model stand together. */
        loraFamilies().forEach((family) => {
          grid.appendChild(ui.el('div', 'settings-group-title', family.label));
          model.items.filter((item) =>
            String((item && item.family_id) || '') === family.id)
            .forEach((item) => grid.appendChild(loraRow(item)));
        });
        /* The LoRAs of a model this Mac does not know: they are kept, and
           they stand together at the end of the list. */
        const unknown = model.items.filter((item) =>
          !String((item && item.family_id) || ''));
        if (unknown.length) {
          grid.appendChild(ui.el('div', 'settings-group-title', 'Unknown model'));
          unknown.forEach((item) => grid.appendChild(loraRow(item)));
        }
      }

      /* A LoRA, seen close to: its name, its strength and the words that
         switch it on. */
      function openLoraSheet(lora) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        const labelField = ui.el('label', 'field');
        labelField.appendChild(ui.el('span', 'field-label', 'Name'));
        const labelInput = ui.el('input', 'input');
        labelInput.type = 'text';
        labelInput.maxLength = 60;
        labelInput.value = lora.name || '';
        labelInput.setAttribute('data-testid', 'libraries-lora-name');
        labelField.appendChild(labelInput);
        body.appendChild(labelField);

        const strengthField = ui.el('div', 'field');
        strengthField.appendChild(ui.el('span', 'field-label', 'Strength'));
        /* The strength of a LoRA: the same minus and plus buttons the
           pictures use, in steps of 0.05. */
        let strength = ui.clampLoraStrength(
          lora.default_strength === undefined ? 1 : lora.default_strength);
        strengthField.appendChild(ui.loraStrengthRow({
          value: strength,
          minusTestid: 'libraries-lora-minus',
          plusTestid: 'libraries-lora-plus',
          valueTestid: 'libraries-lora-strength',
          onChange: (value) => { strength = value; }
        }));
        strengthField.appendChild(ui.el('div', 'field-hint',
          'How hard the LoRA pushes: 0 is off, 2 is twice as hard.'));
        body.appendChild(strengthField);

        const wordsField = ui.el('label', 'field');
        wordsField.appendChild(ui.el('span', 'field-label', 'Trigger words'));
        const wordsInput = ui.el('textarea', 'textarea');
        wordsInput.rows = 2;
        wordsInput.maxLength = 200;
        wordsInput.value = lora.trigger_words || '';
        wordsInput.setAttribute('data-testid', 'libraries-lora-words');
        wordsField.appendChild(ui.withClear(wordsInput));
        wordsField.appendChild(ui.el('div', 'field-hint',
          'Words that go into the prompt when this LoRA is used. Leave empty for none.'));
        body.appendChild(wordsField);
        body.appendChild(ui.el('div', 'settings-note',
          'Model: ' + (lora.family_label || lora.family_id || 'not known') +
          ' · ' + StudioMac.fmt.bytes(lora.size_bytes)));

        const save = ui.button('ds-btn ds-btn--primary', 'Save', () => {
          const name = labelInput.value.trim();
          if (!name) {
            ui.toast('A LoRA needs a name.');
            return;
          }
          const chosen = Number(strength);
          if (isNaN(chosen) || chosen < 0 || chosen > 2) {
            ui.toast('The strength must be between 0 and 2.');
            return;
          }
          ui.closeDialog(sheet.dialog);
          saveLora(lora, name, chosen, wordsInput.value.trim());
        }, {icon: 'check'});
        save.setAttribute('data-testid', 'libraries-lora-save');
        const sheet = ui.openSheet({
          title: lora.name || 'LoRA',
          body: body,
          actions: [save]
        });
        labelInput.focus();
      }

      async function saveLora(lora, name, strength, words) {
        try {
          await StudioMac.api.patch('/api/loras/' + encodeURIComponent(lora.lora_id), {
            name: name,
            default_strength: strength,
            trigger_words: words
          });
          ui.toast('Saved.');
          await load();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* A delete asks once: a small sheet with Cancel and Delete. */
      async function armDeleteLora(lora) {
        const yes = await ui.confirmDanger(
          'Delete this LoRA?',
          'The LoRA and the words that switch it on are deleted for good.',
          'Delete',
          {testid: 'libraries-lora-delete-confirm'}
        );
        if (!yes) return;
        await deleteLora(lora);
      }

      async function deleteLora(lora) {
        try {
          await StudioMac.api.del('/api/loras/' + encodeURIComponent(lora.lora_id));
          model.items = model.items.filter((item) =>
            String(item.lora_id) !== String(lora.lora_id));
          paint();
          ui.toast('Deleted.');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* ---- the expression library ---- */

      /* The operator's expression library: the entries the Mac holds. The
         shipped list stands in when the Mac cannot be asked. */
      function expressionEntries() {
        const preferences = state.preferences();
        const stored = preferences && preferences.expressions;
        if (!stored || !Array.isArray(stored.items)) return SHIPPED_EXPRESSIONS;
        return stored.items;
      }

      /* The library: a tile for each expression, with the picture that
         stands for it when it has one. */
      function paintExpressions() {
        if (!model.items.length) {
          grid.appendChild(ui.emptyState(
            'Add your first expression: a name for it and the words that go into the prompt.'));
          return;
        }
        model.items.forEach((entry) => grid.appendChild(coverTile(entry, 'expression')));
      }

      /* A new expression, or another look at one that is already in the
         list: the name and the words that go into the prompt. */
      function openExpressionSheet(entry) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        const labelField = ui.el('label', 'field');
        labelField.appendChild(ui.el('span', 'field-label', 'Label'));
        const labelInput = ui.el('input', 'input');
        labelInput.type = 'text';
        labelInput.maxLength = 40;
        labelInput.value = entry ? entry.label : '';
        labelInput.setAttribute('data-testid', 'libraries-expression-label');
        labelField.appendChild(labelInput);
        body.appendChild(labelField);
        const phraseField = ui.el('label', 'field');
        phraseField.appendChild(ui.el('span', 'field-label', 'Phrase'));
        const phraseInput = ui.el('textarea', 'textarea');
        phraseInput.rows = 3;
        phraseInput.maxLength = 200;
        phraseInput.value = entry ? entry.phrase : '';
        phraseInput.setAttribute('data-testid', 'libraries-expression-phrase');
        phraseField.appendChild(ui.withClear(phraseInput));
        body.appendChild(phraseField);
        body.appendChild(ui.el('div', 'field-hint',
          'The words that go into the prompt, for example: a warm, natural smile showing a little of the teeth.'));
        const save = ui.button('ds-btn ds-btn--primary', 'Save', () => {
          const label = labelInput.value.trim();
          const phrase = phraseInput.value.trim();
          if (!label || !phrase) {
            ui.toast('A label and a phrase are both needed.');
            return;
          }
          ui.closeDialog(sheet.dialog);
          saveExpression(entry, label, phrase);
        }, {icon: 'check'});
        save.setAttribute('data-testid', 'libraries-expression-save');
        const sheet = ui.openSheet({
          title: entry ? 'Edit expression' : 'Add expression',
          body: body,
          actions: [save]
        });
        labelInput.focus();
      }

      /* The id of an entry: the label as a slug, with a number when the
         name is already taken. The id is short enough for the number to
         fit beside it. */
      function expressionId(label, items) {
        const base = slugify(label).slice(0, 36).replace(/-+$/, '') || 'expression';
        const taken = items.map((item) => item.id);
        let id = base;
        let count = 2;
        while (taken.indexOf(id) >= 0) {
          id = base + '-' + count;
          count += 1;
        }
        return id;
      }

      /* The entry is saved with the list: a new one is added, an old one
         keeps its place and its id. */
      async function saveExpression(entry, label, phrase) {
        const items = model.items.map((item) => ({
          id: item.id,
          label: item.label,
          phrase: item.phrase
        }));
        if (entry) {
          const found = items.filter((item) => item.id === entry.id)[0];
          if (found) {
            found.label = label;
            found.phrase = phrase;
          }
        } else {
          items.push({id: expressionId(label, items), label: label, phrase: phrase});
        }
        await saveExpressions(items);
      }

      /* The whole list is saved at once: a patch replaces it. */
      async function saveExpressions(items) {
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            expressions: {items: items}
          });
          state.setPreferences(answer);
          await load();
          ui.toast('Saved.');
          return true;
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return false;
        }
      }

      async function deleteExpression(entry) {
        const items = model.items.filter((item) => item.id !== entry.id).map((item) => ({
          id: item.id,
          label: item.label,
          phrase: item.phrase
        }));
        await saveExpressions(items);
      }

      /* The shipped list comes back: the operator is asked once. */
      async function armResetExpressions() {
        const yes = await ui.confirmDanger(
          'Reset the list?',
          'Put the shipped list of expressions back? The list you have now is lost.',
          'Reset the list',
          {
            testid: 'libraries-expression-reset-confirm',
            cancelLabel: 'Keep mine',
            icon: 'refresh'
          }
        );
        if (!yes) return;
        await saveExpressions(SHIPPED_EXPRESSIONS.map((entry) => ({
          id: entry.id,
          label: entry.label,
          phrase: entry.phrase
        })));
      }

      /* ---- the word poses ---- */

      /* The operator's word poses: the poses of their own list, in words.
         The shipped list stands in when the Mac cannot be asked. */
      function wordPoseEntries() {
        const preferences = state.preferences();
        const stored = preferences && preferences.word_poses;
        if (!stored || !Array.isArray(stored.items)) return SHIPPED_WORD_POSES;
        return stored.items;
      }

      /* The library: a tile for each pose in words, with the picture that
         stands for it when it has one. */
      function paintWordPoses() {
        if (!model.items.length) {
          grid.appendChild(ui.emptyState(
            'Add your first word pose: a name for it and the words that go into the prompt.'));
          return;
        }
        model.items.forEach((entry) => grid.appendChild(coverTile(entry, 'word_pose')));
      }

      /* One thing of a word library on the shelf: the picture that
         stands for it when it has one, a plain tile with its name when
         it has none, and its name under it either way. */
      function coverTile(entry, kind) {
        const tile = ui.el('div', 'picker-item cover-tile');
        const main = ui.el('button', 'cover-tile-main');
        main.type = 'button';
        main.setAttribute('data-testid', 'libraries-' + kind + '-tile');
        main.setAttribute('data-' + kind + '-id', entry.id);
        const thumb = model.links[entry.id];
        if (thumb) {
          const image = ui.el('img', 'cover-tile-image');
          image.src = thumb;
          image.alt = '';
          image.loading = 'lazy';
          main.appendChild(image);
        } else {
          main.appendChild(ui.el('div', 'cover-tile-blank', entry.label));
        }
        main.appendChild(ui.el('span', 'picker-item-label', entry.label));
        main.addEventListener('click', () => openCoverSheet(kind, entry));
        tile.appendChild(main);
        return tile;
      }

      /* The thing seen close to: its words, and what may be done with
         it. A tap on a tile opens this sheet. The actions are in the
         dock; the picture of the thing is changed from the overflow. */
      function openCoverSheet(kind, entry) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-2)';
        const words = ui.el('div', 'cover-words', entry.phrase);
        words.setAttribute('data-testid', 'libraries-' + kind + '-words');
        body.appendChild(words);
        const sheet = ui.openSheet({
          title: entry.label || 'Library',
          body: body,
          dock: coverDock(kind, entry)
        });
        model.sheet = sheet;
        return sheet;
      }

      /* The dock of one thing of a word library: Edit, More and
         Delete. The picture that stands for the thing is changed from
         More. */
      function coverDock(kind, entry) {
        const isPose = kind === 'word_pose';
        return [
          {
            label: 'Edit',
            icon: 'edit',
            testid: 'libraries-' + kind + '-edit',
            onClick: () => {
              closeSheet();
              if (isPose) openWordPoseSheet(entry);
              else openExpressionSheet(entry);
            }
          },
          {
            label: 'More',
            icon: 'more',
            title: 'More actions',
            ariaLabel: 'More actions',
            testid: 'libraries-' + kind + '-more',
            onClick: () => ui.overflowMenu([
              {
                label: 'Make picture',
                icon: 'image',
                testid: 'libraries-' + kind + '-make-picture',
                onClick: () => {
                  closeSheet();
                  covers.makePicture(kind, entry.id, {onDone: () => load()});
                }
              },
              {
                label: 'Use a gallery picture',
                icon: 'references',
                testid: 'libraries-' + kind + '-use-gallery-picture',
                onClick: () => {
                  closeSheet();
                  covers.pickGalleryPicture(kind, entry.id, {onDone: () => load()});
                }
              }
            ], {title: entry.label || 'Library'})
          },
          {
            label: 'Delete',
            icon: 'trash',
            modifier: 'danger',
            testid: 'libraries-' + kind + '-delete',
            onClick: () => armDeleteCover(kind, entry)
          }
        ];
      }

      /* A delete asks once: a small sheet with Cancel and Delete. */
      async function armDeleteCover(kind, entry) {
        const name = kind === 'word_pose' ? 'pose in words' : 'expression';
        const yes = await ui.confirmDanger(
          'Delete this ' + name + '?',
          'The ' + name + ' and the picture that stands for it are deleted for good.',
          'Delete',
          {testid: 'libraries-' + kind + '-delete-confirm'}
        );
        if (!yes) return;
        closeSheet();
        if (kind === 'word_pose') await deleteWordPose(entry);
        else await deleteExpression(entry);
      }

      /* The menu of the expression library: the things that are done to
         the whole library rather than to one expression. The reset is
         last, and it is the dangerous one. */
      function openExpressionMenu() {
        ui.overflowMenu([
          {
            label: 'Make expression pictures',
            icon: 'image',
            testid: 'libraries-expression-make-pictures',
            onClick: () => startCoverSweep(['expression'])
          },
          {
            label: 'Reset to the shipped list',
            icon: 'refresh',
            danger: true,
            testid: 'libraries-expression-reset',
            onClick: () => armResetExpressions()
          }
        ], {title: 'Expressions'});
      }

      /* The menu of the poses in words. */
      function openWordPoseMenu() {
        ui.overflowMenu([
          {
            label: 'Make pose pictures',
            icon: 'image',
            testid: 'libraries-word-pose-make-pictures',
            onClick: () => startCoverSweep(['word_pose'])
          },
          {
            label: 'Reset to the shipped list',
            icon: 'refresh',
            danger: true,
            testid: 'libraries-word-pose-reset',
            onClick: () => armResetWordPoses()
          }
        ], {title: 'Poses in words'});
      }

      /* ---- the sweep of the pictures ---- */

      /* The sweep of the pictures of one kind. The line under the tiles
         says how far it has come. */
      function startCoverSweep(kinds) {
        covers.startSweep(kinds, {
          onDone: (sweep) => {
            model.sweep = sweep;
            paintCoverRunner();
            watchCoverSweep();
            /* Nothing to make: say so, rather than promise pictures. */
            if (sweep && sweep.total === 0) ui.toast('Every one already has a picture.');
            else ui.toast('Making the pictures.');
          }
        });
      }

      function paintCoverRunner() {
        ui.clear(coverRunner);
        const kind = isExpression() ? 'expression' : 'word_pose';
        if (model.sweep.running && model.sweep.kinds.indexOf(kind) >= 0) {
          const line = ui.el('div', 'status');
          line.setAttribute('role', 'status');
          line.setAttribute('data-testid', 'libraries-cover-runner-state');
          line.textContent = 'Making pictures: ' + model.sweep.done +
            ' of ' + model.sweep.total;
          coverRunner.appendChild(line);
          const stop = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Stop',
            () => stopCoverSweep(), {icon: 'close'});
          stop.setAttribute('data-testid', 'libraries-cover-runner-stop');
          coverRunner.appendChild(stop);
        }
      }

      async function stopCoverSweep() {
        const sweep = await covers.stopSweep();
        if (!sweep) return;
        model.sweep = sweep;
        paintCoverRunner();
        ui.toast('Stopped.');
      }

      /* The screen keeps up with the pictures that are being made. */
      function watchCoverSweep() {
        if (model.stopWatch) {
          model.stopWatch();
          model.stopWatch = null;
        }
        model.stopWatch = covers.watchSweep(async (sweep) => {
          model.sweep = sweep;
          await load();
          paintCoverRunner();
        }, {sweep: model.sweep});
      }

      /* A new word pose, or another look at one that is already in the
         list: the name and the words that go into the prompt. */
      function openWordPoseSheet(entry) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        const labelField = ui.el('label', 'field');
        labelField.appendChild(ui.el('span', 'field-label', 'Label'));
        const labelInput = ui.el('input', 'input');
        labelInput.type = 'text';
        labelInput.maxLength = 40;
        labelInput.value = entry ? entry.label : '';
        labelInput.setAttribute('data-testid', 'libraries-word-pose-label');
        labelField.appendChild(labelInput);
        body.appendChild(labelField);
        const phraseField = ui.el('label', 'field');
        phraseField.appendChild(ui.el('span', 'field-label', 'Phrase'));
        const phraseInput = ui.el('textarea', 'textarea');
        phraseInput.rows = 3;
        phraseInput.maxLength = 200;
        phraseInput.value = entry ? entry.phrase : '';
        phraseInput.setAttribute('data-testid', 'libraries-word-pose-phrase');
        phraseField.appendChild(ui.withClear(phraseInput));
        body.appendChild(phraseField);
        body.appendChild(ui.el('div', 'field-hint',
          'The words that go into the prompt, for example: walking toward the camera mid-stride, arms swinging naturally.'));
        const save = ui.button('ds-btn ds-btn--primary', 'Save', () => {
          const label = labelInput.value.trim();
          const phrase = phraseInput.value.trim();
          if (!label || !phrase) {
            ui.toast('A label and a phrase are both needed.');
            return;
          }
          ui.closeDialog(sheet.dialog);
          saveWordPose(entry, label, phrase);
        }, {icon: 'check'});
        save.setAttribute('data-testid', 'libraries-word-pose-save');
        const sheet = ui.openSheet({
          title: entry ? 'Edit word pose' : 'Add word pose',
          body: body,
          actions: [save]
        });
        labelInput.focus();
      }

      /* The id of an entry: the label as a slug, with a number when the
         name is already taken. */
      function wordPoseId(label, items) {
        const base = slugify(label).slice(0, 36).replace(/-+$/, '') || 'word-pose';
        const taken = items.map((item) => item.id);
        let id = base;
        let count = 2;
        while (taken.indexOf(id) >= 0) {
          id = base + '-' + count;
          count += 1;
        }
        return id;
      }

      /* The entry is saved with the list: a new one is added, an old one
         keeps its place and its id. */
      async function saveWordPose(entry, label, phrase) {
        const items = model.items.map((item) => ({
          id: item.id,
          label: item.label,
          phrase: item.phrase
        }));
        if (entry) {
          const found = items.filter((item) => item.id === entry.id)[0];
          if (found) {
            found.label = label;
            found.phrase = phrase;
          }
        } else {
          items.push({id: wordPoseId(label, items), label: label, phrase: phrase});
        }
        await saveWordPoses(items);
      }

      /* The whole list is saved at once: a patch replaces it. */
      async function saveWordPoses(items) {
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            word_poses: {items: items}
          });
          state.setPreferences(answer);
          await load();
          ui.toast('Saved.');
          return true;
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return false;
        }
      }

      async function deleteWordPose(entry) {
        const items = model.items.filter((item) => item.id !== entry.id).map((item) => ({
          id: item.id,
          label: item.label,
          phrase: item.phrase
        }));
        await saveWordPoses(items);
      }

      /* The shipped list comes back: the operator is asked once. */
      async function armResetWordPoses() {
        const yes = await ui.confirmDanger(
          'Reset the list?',
          'Put the shipped list of word poses back? The list you have now is lost.',
          'Reset the list',
          {
            testid: 'libraries-word-pose-reset-confirm',
            cancelLabel: 'Keep mine',
            icon: 'refresh'
          }
        );
        if (!yes) return;
        await saveWordPoses(SHIPPED_WORD_POSES.map((entry) => ({
          id: entry.id,
          label: entry.label,
          phrase: entry.phrase
        })));
      }

      /* One picture of a library: the picture itself, and the two things
         that may be done with it. The name is in the title of the
         sheet, not twice. */
      function openSheet(asset) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        const preview = ui.el('div', 'preview');
        const image = ui.el('img');
        image.src = contentUrlOf(asset);
        image.alt = assetNameOf(asset);
        preview.appendChild(image);
        body.appendChild(preview);

        /* A character is more than one picture: the sheet says what the
           other views are, and what the words of it are. */
        const editor = asset && asset.kind === 'character'
          ? characterEditor(asset, image) : null;
        if (editor) body.appendChild(editor.node);

        let sheet = null;
        sheet = ui.openSheet({
          title: assetNameOf(asset) || 'Picture',
          body: body,
          dock: [
            {
              label: 'Add to picks',
              icon: 'create',
              modifier: 'primary',
              testid: 'libraries-use',
              onClick: () => {
                model.tray[model.kind] = editor ? editor.fresh() : asset;
                writeTray(model.tray);
                paintTray();
                closeSheet();
              }
            },
            {
              label: 'Rename',
              icon: 'edit',
              testid: 'libraries-rename',
              onClick: () => renameAsset(editor ? editor.fresh() : asset, sheet)
            },
            {
              label: 'Delete',
              icon: 'trash',
              modifier: 'danger',
              testid: 'libraries-delete',
              onClick: () => armDelete(asset)
            }
          ]
        });
        model.sheet = sheet;
        if (editor) editor.attach(sheet);
        return sheet;
      }

      /* The editor of a character: its pictures in order, the front one
         first, and the words that say how it looks.

         The sheet keeps no list of its own: every change comes back
         from the Mac and is painted as it is. The words that are not
         saved yet stay in the box while the pictures are changed. */
      function characterEditor(asset, previewImage) {
        const node = ui.el('div', 'stack');
        node.setAttribute('data-testid', 'libraries-character-editor');
        node.style.display = 'flex';
        node.style.flexDirection = 'column';
        node.style.gap = 'var(--studio-space-3)';

        const pictures = ui.el('div', 'row');
        pictures.setAttribute('data-testid', 'libraries-character-pictures');
        node.appendChild(pictures);

        const note = ui.el('textarea', 'textarea');
        note.setAttribute('data-testid', 'libraries-character-note');
        note.rows = 3;
        note.placeholder = 'How this character looks: hair, eyes, height…';
        note.value = String(asset.appearance_note || '');
        node.appendChild(ui.el('div', 'field-label', 'Appearance'));
        node.appendChild(note);

        const saveNote = ui.button('ds-btn ds-btn--secondary', 'Save note',
          () => saveNoteNow());
        saveNote.setAttribute('data-testid', 'libraries-character-save-note');
        const noteRow = ui.el('div', 'row');
        noteRow.appendChild(saveNote);
        node.appendChild(noteRow);

        const addPicture = ui.button('ds-btn ds-btn--secondary', 'Add picture',
          () => addPictureNow(), {icon: 'upload'});
        addPicture.setAttribute('data-testid', 'libraries-character-add-picture');
        const addRow = ui.el('div', 'row');
        addRow.appendChild(addPicture);
        node.appendChild(addRow);

        /* The character as the Mac last said it. */
        let fresh = asset;
        /* A change that is on its way: the buttons wait for it. */
        let busy = false;

        function rootId() {
          return assetIdOf(fresh);
        }

        /* The words in the box that the Mac does not hold yet. */
        function noteUnsaved() {
          return String(note.value || '').trim() !==
            String(fresh.appearance_note || '').trim();
        }

        /* The character as the Mac says it now: the library and the tray
           are told, and the pictures are painted from the answer. */
        function applyFresh(answer) {
          fresh = answer;
          const id = assetIdOf(answer);
          model.items = model.items.map((item) =>
            assetIdOf(item) === id ? answer : item);
          Object.keys(model.tray).forEach((kind) => {
            if (model.tray[kind] && assetIdOf(model.tray[kind]) === id) {
              model.tray[kind] = answer;
            }
          });
          writeTray(model.tray);
          paintPictures();
          paint();
          paintTray();
        }

        /* The pictures of the character, in order. The first one is the
           front of it. */
        function paintPictures() {
          ui.clear(pictures);
          const list = state.referencePictures(fresh);
          if (previewImage) {
            previewImage.src = (list[0] && list[0].content_url) || contentUrlOf(fresh);
            previewImage.alt = assetNameOf(fresh);
          }
          list.forEach((picture, index) => {
            const cell = ui.el('div');
            cell.setAttribute('data-testid', 'libraries-character-picture');
            cell.setAttribute('data-asset-id', String(picture.asset_id || ''));
            cell.style.display = 'flex';
            cell.style.flexDirection = 'column';
            cell.style.gap = 'var(--studio-space-1)';
            const image = ui.el('img');
            image.src = picture.thumbnail_url || picture.content_url || '';
            image.alt = index === 0
              ? 'The front of the character'
              : 'Another view of the character';
            image.loading = 'lazy';
            image.style.width = '96px';
            image.style.height = '96px';
            image.style.objectFit = 'cover';
            cell.appendChild(image);
            cell.appendChild(ui.el('span', 'field-label',
              index === 0 ? 'Front' : 'View ' + index));
            const row = ui.el('div', 'row');
            const earlier = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Earlier',
              () => movePicture(index, -1));
            earlier.setAttribute('data-testid', 'libraries-character-earlier');
            earlier.disabled = index === 0 || busy;
            const later = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Later',
              () => movePicture(index, 1));
            later.setAttribute('data-testid', 'libraries-character-later');
            later.disabled = index === list.length - 1 || busy;
            const remove = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove',
              () => removePicture(picture.asset_id));
            remove.setAttribute('data-testid', 'libraries-character-remove');
            /* A character keeps at least one picture. */
            remove.disabled = busy || list.length === 1;
            row.appendChild(earlier);
            row.appendChild(later);
            row.appendChild(remove);
            cell.appendChild(row);
            pictures.appendChild(cell);
          });
          /* The words that are not saved yet stay in the box. */
          if (!noteUnsaved()) note.value = String(fresh.appearance_note || '');
          saveNote.disabled = busy;
          addPicture.disabled = busy;
        }

        /* The order the operator asks for: the same pictures in another
           order. The Mac keeps the front where it is and moves the
           pictures behind it. */
        function orderWith(index, delta) {
          const list = state.referencePictures(fresh);
          const ids = list.map((picture) => String(picture.asset_id || ''));
          const to = index + delta;
          if (to < 0 || to >= ids.length) return null;
          const moved = ids[index];
          ids.splice(index, 1);
          ids.splice(to, 0, moved);
          return ids;
        }

        async function movePicture(index, delta) {
          if (busy) return;
          const ids = orderWith(index, delta);
          if (!ids) return;
          busy = true;
          paintPictures();
          try {
            const answer = await StudioMac.api.patch(
              '/api/assets/' + encodeURIComponent(rootId()),
              {reference_asset_ids: ids}
            );
            applyFresh(answer);
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          } finally {
            busy = false;
            paintPictures();
          }
        }

        async function removePicture(pictureId) {
          if (busy) return;
          const id = String(pictureId || '');
          if (!id) return;
          busy = true;
          paintPictures();
          try {
            const answer = await StudioMac.api.del(
              '/api/assets/' + encodeURIComponent(rootId()) +
              '/references/' + encodeURIComponent(id)
            );
            applyFresh(answer);
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          } finally {
            busy = false;
            paintPictures();
          }
        }

        async function addPictureNow() {
          if (busy) return;
          let files = [];
          try {
            files = await ui.chooseFiles('image/*');
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            return;
          }
          if (!files || !files.length) return;
          busy = true;
          paintPictures();
          /* The pictures go in one after the other, and the answer says
             how many went in and the first reason one did not. */
          const result = await ui.uploadEach(files, addPicture, async (file) => {
            const body = file.type && ALLOWED.indexOf(file.type) >= 0
              ? file : await ui.toPng(file, 1600);
            const mime = body === file ? (file.type || 'image/png') : 'image/png';
            const answer = await StudioMac.api.upload(
              '/api/assets/' + encodeURIComponent(rootId()) + '/references',
              body, {'Content-Type': mime}
            );
            applyFresh(answer);
          });
          busy = false;
          paintPictures();
          if (result.firstError) {
            ui.toast(StudioMac.api.messageOf(result.firstError));
            StudioMac.router.reportError(result.firstError);
          } else {
            ui.toast(ui.batchMessage(result));
          }
        }

        async function saveNoteNow() {
          if (busy) return;
          busy = true;
          paintPictures();
          try {
            const answer = await StudioMac.api.patch(
              '/api/assets/' + encodeURIComponent(rootId()),
              {appearance_note: String(note.value || '')}
            );
            applyFresh(answer);
            ui.toast('Note saved.');
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          } finally {
            busy = false;
            paintPictures();
          }
        }

        paintPictures();

        return {
          node: node,
          fresh: function () { return fresh; },
          attach: function (sheet) {
            /* A rename keeps the sheet open: the words that are not
               saved yet are not lost by another name. */
            sheet.refresh = (answer) => {
              applyFresh(answer);
              const title = sheet.head.querySelector('.sheet-title');
              if (title) title.textContent = assetNameOf(fresh) || 'Character';
            };
          }
        };
      }

      /* The name an agent or a picker uses for this picture. */
      async function renameAsset(asset, sheet) {
        const name = await ui.askText({
          title: 'Rename',
          label: 'Name',
          value: assetNameOf(asset),
          confirmLabel: 'Save',
          maxLength: 60
        });
        if (!name) return;
        try {
          const saved = await StudioMac.api.patch('/api/assets/' + encodeURIComponent(assetIdOf(asset)), {display_name: name});
          if (sheet && typeof sheet.refresh === 'function') {
            sheet.refresh(saved);
          } else {
            model.items = model.items.map((item) => assetIdOf(item) === assetIdOf(asset) ? saved : item);
            Object.keys(model.tray).forEach((kind) => {
              if (model.tray[kind] && assetIdOf(model.tray[kind]) === assetIdOf(asset)) model.tray[kind] = saved;
            });
            writeTray(model.tray);
            closeSheet();
            paint();
            paintTray();
          }
          ui.toast('Renamed.');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* A delete asks once: a small sheet with Cancel and Delete. */
      async function armDelete(asset) {
        const yes = await ui.confirmDanger(
          'Delete this picture?',
          'The picture is deleted for good.',
          'Delete',
          {testid: 'libraries-delete-confirm'}
        );
        if (!yes) return;
        closeSheet();
        await deleteAsset(asset, null);
      }

      /* A deleted picture leaves the pick tray as well. */
      function removeFromTray(asset) {
        const id = assetIdOf(asset);
        let changed = false;
        Object.keys(model.tray).forEach((kind) => {
          if (model.tray[kind] && assetIdOf(model.tray[kind]) === id) {
            delete model.tray[kind];
            changed = true;
          }
        });
        if (!changed) return;
        writeTray(model.tray);
        paintTray();
      }

      async function deleteAsset(asset, sheet) {
        try {
          await StudioMac.api.del('/api/assets/' + encodeURIComponent(assetIdOf(asset)));
          model.items = model.items.filter((item) => assetIdOf(item) !== assetIdOf(asset));
          removeFromTray(asset);
          paint();
          if (sheet) ui.closeDialog(sheet.dialog);
          ui.toast('Deleted.');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function uploadAsset(button) {
        const files = await ui.chooseFiles('image/*');
        if (!files.length) return;
        const result = await ui.uploadEach(files, button, async (file) => {
          if (file.type && ALLOWED.indexOf(file.type) < 0) {
            throw new Error('That picture type is not supported. Use PNG, JPEG, WebP or GIF.');
          }
          const name = file.name ? file.name.replace(/\.[^.]+$/, '') : model.kind;
          const body = file.type && ALLOWED.indexOf(file.type) >= 0
            ? file
            : await ui.toPng(file, 1600);
          const mime = body === file ? (file.type || 'image/png') : 'image/png';
          await StudioMac.api.upload(
            '/api/assets?kind=' + encodeURIComponent(model.kind) + '&name=' + encodeURIComponent(name),
            body,
            {'Content-Type': mime}
          );
        });
        if (result.done) await load();
        if (result.firstError) StudioMac.router.reportError(result.firstError);
        ui.toast(ui.batchMessage(result));
      }

      /* ---- the pose maker ---- */

      /* The tool as this Mac has it: the engine that draws the pose
         picture, the size it is made at and how long it takes. */
      async function poseSettings() {
        try {
          return await StudioMac.api.get('/api/pose-maker');
        } catch (err) {
          /* The Mac did not say: the picture is still made, and the
             button says nothing about the time. */
          return null;
        }
      }

      /* How long a pose picture takes on this Mac. */
      async function poseEstimate(settings) {
        if (!settings || !settings.effective_engine) return null;
        try {
          return await StudioMac.api.estimate({
            engineId: settings.effective_engine,
            capability: 'edit',
            refs: 1,
            speedLora: settings.speed_lora === true,
            width: settings.width,
            height: settings.height
          });
        } catch (err) {
          return null;
        }
      }

      /* The estimate, said in words. */
      function estimateWords(estimate) {
        if (!estimate) return '';
        return ' ' + StudioMac.fmt.range(estimate.low_s, estimate.high_s) + '.';
      }

      /* The estimate of the job that is running. */
      function jobEstimateWords(job) {
        if (!job || job.estimate_s === null || job.estimate_s === undefined) return '';
        const expected = Number(job.estimate_s) || 0;
        const high = Number(job.high_s) || Math.round(expected * 1.25);
        return ' ' + StudioMac.fmt.range(expected, high) + '.';
      }

      /* The source of a pose picture: a picture of the gallery, a picture
         of one of the libraries, or a picture that is uploaded now. The
         sources are a dock: four choices, one tap each. */
      function openPoseSource() {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        body.appendChild(ui.el('p', 'settings-note',
          'Choose the picture the pose is copied from. The person in it is ' +
          'replaced by a plain grey mannequin in the same pose, and the result ' +
          'is kept in the Pose library.'));
        const sheet = ui.openSheet({
          title: 'Make a pose picture',
          body: body,
          dock: [
            {
              label: 'Gallery',
              icon: 'image',
              testid: 'libraries-pose-source-gallery',
              onClick: () => {
                closeSheet();
                poseFromGallery();
              }
            },
            {
              label: 'Library',
              icon: 'references',
              testid: 'libraries-pose-source-library',
              onClick: () => {
                closeSheet();
                poseFromLibrary();
              }
            },
            {
              label: 'Upload',
              icon: 'upload',
              testid: 'libraries-pose-source-upload',
              onClick: () => {
                closeSheet();
                poseFromUpload();
              }
            },
            {
              /* A card is a sheet of poses: it may be cut into panels,
                 and every panel becomes a pose picture of its own. */
              label: 'Card',
              icon: 'card',
              testid: 'libraries-pose-source-card',
              onClick: () => {
                closeSheet();
                StudioMac.poseCards.open();
              }
            }
          ]
        });
        model.sheet = sheet;
        return sheet;
      }

      /* The source is a picture of the gallery. */
      async function poseFromGallery() {
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose the picture to copy the pose from'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!job || !job.job_id) return;
        startPosePicture({job_id: job.job_id});
      }

      /* The source is a picture of one of the libraries. */
      async function poseFromLibrary() {
        let body = null;
        try {
          body = await StudioMac.api.get('/api/assets');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        const items = (body && Array.isArray(body.items)) ? body.items : [];
        if (!items.length) {
          ui.toast('There are no library pictures yet.');
          return;
        }
        ui.openPicker({
          title: 'Choose a library picture',
          items: items,
          emptyText: 'There are no library pictures yet.',
          labelOf: (asset) => {
            const kind = KIND_LABEL[asset.kind] || 'picture';
            return (asset.display_name || 'Picture') + ' · ' + kind;
          },
          render: (asset) => {
            const img = ui.el('img');
            img.src = asset.content_url || '';
            img.alt = '';
            img.loading = 'lazy';
            return img;
          },
          onPick: (asset) => startPosePicture({asset_id: asset.asset_id})
        });
      }

      /* The source is a picture that is uploaded now. */
      async function poseFromUpload() {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        try {
          const png = await ui.toPng(file, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          if (!job || !job.job_id) return;
          startPosePicture({job_id: job.job_id});
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* The pose picture is made: one edit job, and the picture lands in
         the Pose library when it is finished. */
      async function startPosePicture(reference) {
        if (model.makingPose) return;
        model.makingPose = true;
        setMakingPose(true);
        const settings = await poseSettings();
        const estimate = await poseEstimate(settings);
        const words = estimateWords(estimate);
        if (words) makePose.setAttribute('title', words.trim());
        setStatus('Making pose picture…' + words);
        let job = null;
        try {
          job = await StudioMac.api.post('/api/pose-maker', {reference: reference});
        } catch (err) {
          model.makingPose = false;
          setMakingPose(false);
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        /* The job knows what it costs on this Mac. */
        const running = jobEstimateWords(job);
        if (running) setStatus('Making pose picture…' + running);
        /* The work is remembered: leaving this screen and coming back
           finds the job again, and waits for it. */
        rememberPoseJob(job.job_id);
        const finished = await watchPoseJob(job.job_id);
        await poseJobFinished(finished, job.job_id);
      }

      /* The button says that a picture is being made, and it cannot be
         pressed again while it is. */
      function setMakingPose(on) {
        makePose.disabled = Boolean(on);
        ui.setLabel(makePose, on ? 'Making pose picture…' : 'Make pose picture');
        if (!on) makePose.removeAttribute('title');
      }

      /* The job that is making the pose picture is kept for this
         session, so that the screen finds it again. */
      function rememberPoseJob(jobId) {
        if (!jobId) return;
        ui.saveWork(ui.WORK_KEYS.pose, {jobId: jobId, startedAt: Date.now()});
      }

      /* The job is forgotten only when it is the job that was kept: a
         screen that was left and came back may be waiting for another
         job, and it may not take that one away. */
      function forgetPoseJob(jobId) {
        if (!jobId) return;
        const saved = ui.readWork(ui.WORK_KEYS.pose);
        if (!saved || saved.jobId !== jobId) return;
        ui.clearWork(ui.WORK_KEYS.pose);
      }

      /* The work is over: the button comes back, and the screen says
         what became of the picture. */
      async function poseJobFinished(finished, jobId) {
        model.makingPose = false;
        setMakingPose(false);
        if (model.stopped) return;
        forgetPoseJob(jobId);
        if (!finished) {
          setStatus('The pose picture could not be made.');
          return;
        }
        if (finished.state === 'completed') {
          setStatus('The pose picture is in the Pose library.');
          await load();
          ui.toast('The pose picture is in the Pose library.');
          return;
        }
        /* The work is over: the screen says why. The picture it was made
           from is untouched. */
        setStatus(finished.error
          ? (finished.error.message || finished.error.code)
          : 'The pose picture could not be made.');
      }

      /* The pose picture this screen had in hand when it was left: it is
         found again instead of being started over. */
      async function resumePoseWork() {
        const saved = ui.readWork(ui.WORK_KEYS.pose);
        if (!saved || !saved.jobId) return;
        /* The button is locked straight away: a second picture may not
           be started while the first one is still being made. */
        model.makingPose = true;
        setMakingPose(true);
        let job = null;
        try {
          job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(saved.jobId));
        } catch (err) {
          if (StudioMac.api.codeOf(err) === 'not_found' ||
              StudioMac.api.codeOf(err) === 'job_not_found') {
            /* The job is gone: there is nothing to wait for. */
            model.makingPose = false;
            forgetPoseJob(saved.jobId);
            setMakingPose(false);
            return;
          }
          /* The Mac did not answer: the picture may still be coming. */
          job = null;
        }
        if (model.stopped) return;
        const done = job && (job.state === 'completed' ||
                             job.state === 'failed' ||
                             job.state === 'cancelled');
        if (done) {
          /* The work was already over: the library is read again, so
             that the picture is there. */
          model.makingPose = false;
          forgetPoseJob(saved.jobId);
          setMakingPose(false);
          if (job.state === 'completed') {
            setStatus('The pose picture is in the Pose library.');
            await load();
            ui.toast('The pose picture is in the Pose library.');
          } else if (job.state === 'cancelled') {
            setStatus('The pose picture was cancelled.');
          } else {
            setStatus('The pose picture could not be made.');
          }
          return;
        }
        /* The picture is still being made: the screen waits for it, as
           if it had never been left. */
        setStatus('Making pose picture…');
        const finished = await watchPoseJob(saved.jobId);
        await poseJobFinished(finished, saved.jobId);
      }

      /* The pose picture is being made. A poll that does not reach the
         Mac is not a failed picture: the work goes on. A screen that is
         left stops waiting: the job keeps its place in the session. */
      async function watchPoseJob(jobId) {
        try {
          return await ui.pollJob(jobId, {
            signal: posePoller.signal,
            onLost: (err) => {
              StudioMac.router.reportError(err);
            },
            onUpdate: (current) => {
              if (!current || !current.estimate_s) return;
              const expected = Number(current.estimate_s) || 0;
              const high = Number(current.high_s) || Math.round(expected * 1.25);
              setStatus('Making pose picture… ' + StudioMac.fmt.range(expected, high) + '.');
            }
          });
        } catch (err) {
          /* The screen was left: nothing was lost, and nothing is said. */
          if (posePoller.signal.aborted) return null;
          StudioMac.router.reportError(err);
          return null;
        }
      }

      /* ---- the reference videos ---- */

      function uploadCurrent(button) {
        if (isExpression()) return;
        if (isWords()) return;
        if (isVideo()) {
          uploadVideo(button);
          return;
        }
        if (isLora()) {
          uploadLora(button);
          return;
        }
        uploadAsset(button);
      }

      /* ---- the LoRA upload ---- */

      /* The operator's own LoRAs: several files at a time, each one up to
         two gigabytes. The Mac reads the header of every file and says
         which model it belongs to; a file it cannot place is asked
         about, and the operator says which model it is for. */
      async function uploadLora(button) {
        const files = await ui.chooseFiles(LORA_ACCEPT);
        if (!files.length) return;
        const label = button ? button.textContent : '';
        if (button) {
          button.disabled = true;
          ui.setLabel(button, 'Uploading…');
        }
        let done = 0;
        let firstError = null;
        let note = '';
        try {
          for (let index = 0; index < files.length; index += 1) {
            const file = files[index];
            if (button) {
              ui.setLabel(button, files.length > 1
                ? 'Uploading ' + (index + 1) + ' of ' + files.length + '…'
                : 'Uploading…');
            }
            setStatus('Uploading ' + (file.name || 'LoRA') + '…');
            try {
              const answer = await sendOneLora(file);
              if (answer && answer.note && !note) note = answer.note;
              done += 1;
            } catch (err) {
              if (!firstError) firstError = err;
            }
          }
        } finally {
          if (button) {
            button.disabled = false;
            ui.setLabel(button, label);
          }
        }
        setStatus('');
        await load();
        if (firstError) {
          ui.toast(StudioMac.api.messageOf(firstError));
          StudioMac.router.reportError(firstError);
        } else {
          ui.toast(note || (done === 1 ? 'Uploaded.' : 'Uploaded ' + done + '.'));
        }
      }

      /* One file: check it, ask the Mac which model it is for, and send
         it up. */
      async function sendOneLora(file) {
        const name = String(file.name || 'lora.safetensors');
        if (!name.toLowerCase().endsWith('.safetensors')) {
          throw new Error('Only .safetensors LoRA files are read.');
        }
        if (file.size > MAX_LORA_BYTES) {
          throw new Error('That file is too large. A LoRA can be up to 2 GB.');
        }
        const family = await familyOfFile(file, name);
        if (!family) return null;
        const display = name.replace(/\.[^.]+$/, '');
        return sendLoraBytes(file, display, family, (percent) => {
          setStatus('Uploading ' + name + '… ' + percent + '%');
        });
      }

      /* The model a LoRA belongs to: the Mac reads the header and says.
         When the header says nothing the operator is asked. */
      async function familyOfFile(file, name) {
        const head = await readHeaderBytes(file);
        if (!head) {
          throw new Error('That file could not be read as a safetensors file.');
        }
        let answer = null;
        try {
          answer = await StudioMac.api.upload('/api/loras/inspect', head, {
            'Content-Type': 'application/octet-stream'
          });
        } catch (err) {
          throw new Error(StudioMac.api.messageOf(err));
        }
        if (answer && answer.family_id) return answer.family_id;
        const families = (answer && answer.families) || [];
        if (!families.length) {
          throw new Error(StudioMac.wording.This() +
            ' could not tell which model that LoRA is for.');
        }
        return await askFamily(families, name);
      }

      /* The first bytes of a file: the eight that say how long the
         header is, and the header itself. Nothing else is read. */
      async function readHeaderBytes(file) {
        let first;
        try {
          first = await file.slice(0, 8).arrayBuffer();
        } catch (err) {
          return null;
        }
        if (!first || first.byteLength < 8) return null;
        const view = new DataView(first);
        const low = view.getUint32(0, true);
        const high = view.getUint32(4, true);
        const length = low + high * 4294967296;
        if (!length || length > 64 * 1024 * 1024) return null;
        try {
          return await file.slice(0, 8 + length).arrayBuffer();
        } catch (err) {
          return null;
        }
      }

      /* The operator says which model a LoRA is for. */
      function askFamily(families, name) {
        return new Promise((resolve) => {
          let settled = false;
          const finish = (value) => {
            if (settled) return;
            settled = true;
            resolve(value);
          };
          const body = ui.el('div', 'stack');
          body.appendChild(ui.el('p', 'settings-note',
            StudioMac.wording.This() + ' could not tell which model ' + name +
            ' is for. Choose the family it belongs to.'));
          const row = ui.el('div', 'chips');
          families.forEach((family) => {
            const chip = ui.button('chip', family.label, () => {
              ui.closeDialog(sheet.dialog);
              finish(family.id);
            });
            chip.setAttribute('data-testid', 'libraries-lora-family-' + family.id);
            row.appendChild(chip);
          });
          body.appendChild(row);
          const sheet = ui.openSheet({
            title: 'Which model?',
            body: body,
            onClose: () => finish(null)
          });
        });
      }

      /* The bytes go up with an XMLHttpRequest, so that the progress of
         the upload can be shown while it happens. */
      function sendLoraBytes(file, name, family, onProgress) {
        return StudioMac.api.uploadWithProgress('/api/loras?name=' + encodeURIComponent(name) +
          '&file_name=' + encodeURIComponent(file.name) + '&family=' + encodeURIComponent(family),
        file, {'Content-Type': 'application/octet-stream'}, onProgress);
      }

      async function uploadVideo(button) {
        const file = await ui.chooseFile(VIDEO_ACCEPT);
        if (!file) return;
        if (file.type && VIDEO_ALLOWED.indexOf(file.type) < 0) {
          ui.toast('That clip type is not supported. Use MP4, MOV or WebM.');
          return;
        }
        if (file.size > MAX_VIDEO_BYTES) {
          ui.toast('That clip is too large. A reference video can be up to 200 MB.');
          return;
        }
        const name = file.name ? file.name.replace(/\.[^.]+$/, '') : 'Reference video';
        const label = button ? button.textContent : '';
        if (button) {
          button.disabled = true;
          ui.setLabel(button, 'Uploading…');
        }
        setStatus('Uploading ' + name + '…');
        try {
          await sendVideo(file, name, (percent) => {
            setStatus('Uploading ' + name + '… ' + percent + '%');
          });
          setStatus('Saved ' + name + '.');
          await load();
          ui.toast('Uploaded.');
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        } finally {
          if (button) {
            button.disabled = false;
            ui.setLabel(button, label);
          }
        }
      }

      /* The bytes go up with an XMLHttpRequest, so that the progress of
         the upload can be shown while it happens. */
      function sendVideo(file, name, onProgress) {
        return StudioMac.api.uploadWithProgress('/api/videos?name=' + encodeURIComponent(name),
          file, {'Content-Type': file.type || 'video/mp4'}, onProgress);
      }

      /* One reference video: the clip itself, and the three things that
         may be done with it. The name is in the title of the sheet. */
      function openVideoSheet(video) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        const player = ui.el('video', 'preview-video');
        player.controls = true;
        player.preload = 'metadata';
        player.setAttribute('playsinline', 'playsinline');
        player.src = video.content_url || '';
        player.setAttribute('data-testid', 'libraries-video-player');
        player.addEventListener('play', () => {
          document.querySelectorAll('video').forEach((other) => {
            if (other !== player) other.pause();
          });
        });
        body.appendChild(player);
        if (video.duration_ms) {
          body.appendChild(ui.el('p', 'settings-note', 'Length: ' +
            StudioMac.fmt.clipLength(video.duration_ms) +
            '. A reference video can be up to ' + MAX_VIDEO_SECONDS + ' seconds.'));
        }

        const sheet = ui.openSheet({
          title: videoNameOf(video) || 'Reference video',
          body: body,
          dock: [
            {
              label: 'Replace person',
              icon: 'edit',
              modifier: 'primary',
              testid: 'libraries-video-replace-person',
              onClick: () => {
                model.sheet = null;
                ui.closeDialog(sheet.dialog);
                StudioMac.state.setHandoff({intent: 'replace-person', video: video});
                StudioMac.router.go('#edit-video');
              }
            },
            {
              label: 'Trim',
              icon: 'edit',
              testid: 'libraries-video-trim',
              onClick: () => {
                model.sheet = null;
                ui.closeDialog(sheet.dialog);
                openTrimVideoSheet(video);
              }
            },
            {
              label: 'Rename',
              icon: 'edit',
              testid: 'libraries-video-rename',
              onClick: () => renameVideo(video, sheet)
            },
            {
              label: 'Download',
              icon: 'download',
              href: video.content_url || '#',
              download: (videoNameOf(video) || 'reference-video') + '.' + extensionFor(video.mime_type),
              testid: 'libraries-video-download'
            },
            {
              label: 'Delete',
              icon: 'trash',
              modifier: 'danger',
              testid: 'libraries-video-delete',
              onClick: () => armDeleteVideo(video)
            }
          ]
        });
        model.sheet = sheet;
        return sheet;
      }

      /* Keep one part of a reference clip as a new library video. The
         original is never changed. */
      function openTrimVideoSheet(video) {
        const length = Number(video.duration_ms) > 0
          ? Number(video.duration_ms) / 1000 : null;
        const body = ui.el('div', 'stack');
        body.appendChild(ui.el('p', 'settings-note',
          'The original stays in Videos. Save makes a new shorter copy.'));

        const fields = ui.el('div', 'row');
        const start = trimNumber('Start (s)', 0, 'libraries-video-trim-start');
        const end = trimNumber('End (s)', Math.min(length || 14, 14),
          'libraries-video-trim-end');
        fields.appendChild(start.wrap);
        fields.appendChild(end.wrap);
        body.appendChild(fields);

        const chips = ui.el('div', 'chips');
        [5, 10, 14].forEach((seconds) => {
          const chip = ui.button('chip', 'First ' + seconds + ' s', () => {
            end.input.value = String(seconds);
            message.textContent = '';
          });
          chip.setAttribute('data-testid', 'libraries-video-trim-first-' + seconds);
          chips.appendChild(chip);
        });
        body.appendChild(chips);
        const message = ui.el('p', 'settings-note');
        message.setAttribute('data-testid', 'libraries-video-trim-message');
        body.appendChild(message);

        const save = async function () {
          const startSeconds = Number(start.input.value);
          const endSeconds = Number(end.input.value);
          if (!isFinite(startSeconds) || !isFinite(endSeconds) || startSeconds < 0) {
            message.textContent = 'Start and End must be ordinary positive numbers.';
            return;
          }
          if (endSeconds <= startSeconds) {
            message.textContent = 'End must be after Start.';
            return;
          }
          if (length !== null && endSeconds > length) {
            message.textContent = 'End must be inside this clip.';
            return;
          }
          message.textContent = 'Saving the shorter copy…';
          try {
            await StudioMac.api.post(
              '/api/videos/' + encodeURIComponent(videoIdOf(video)) + '/trim',
              {start_s: startSeconds, end_s: endSeconds}
            );
            ui.toast('Trimmed copy saved.');
            ui.closeDialog(sheet.dialog);
            model.sheet = null;
            await load();
          } catch (err) {
            message.textContent = StudioMac.api.messageOf(err);
            StudioMac.router.reportError(err);
          }
        };

        const sheet = ui.openSheet({
          title: 'Trim ' + (videoNameOf(video) || 'video'),
          body: body,
          dock: [{
            label: 'Save',
            icon: 'save',
            testid: 'libraries-video-trim-save',
            onClick: save
          }]
        });
        model.sheet = sheet;
        return sheet;
      }

      /* One labelled box of seconds in the Trim sheet. */
      function trimNumber(label, value, testid) {
        const wrap = ui.el('label', 'field');
        wrap.appendChild(ui.el('span', 'field-label', label));
        const input = ui.el('input', 'input');
        input.type = 'number';
        input.min = '0';
        input.step = '0.1';
        input.value = String(value);
        input.setAttribute('data-testid', testid);
        wrap.appendChild(input);
        return {wrap: wrap, input: input};
      }

      /* A delete asks once: a small sheet with Cancel and Delete. */
      async function armDeleteVideo(video) {
        const yes = await ui.confirmDanger(
          'Delete this video?',
          'The video is deleted for good.',
          'Delete',
          {testid: 'libraries-video-delete-confirm'}
        );
        if (!yes) return;
        closeSheet();
        await deleteVideo(video, null);
      }

      async function deleteVideo(video, sheet) {
        try {
          await StudioMac.api.del('/api/videos/' + encodeURIComponent(videoIdOf(video)));
          model.items = model.items.filter((item) => videoIdOf(item) !== videoIdOf(video));
          paint();
          if (sheet) ui.closeDialog(sheet.dialog);
          ui.toast('Deleted.');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function renameVideo(video, sheet) {
        const name = await ui.askText({
          title: 'Rename',
          label: 'Name',
          value: videoNameOf(video),
          confirmLabel: 'Save',
          maxLength: 60
        });
        if (!name) return;
        try {
          await StudioMac.api.patch('/api/videos/' + encodeURIComponent(videoIdOf(video)), {display_name: name});
          ui.toast('Renamed.');
          await load();
          ui.closeDialog(sheet.dialog);
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function load() {
        /* The cards are open: there is no library to read, only the
           numbers on the cards. */
        if (!model.kind) {
          loadSummary();
          return;
        }
        ui.clear(grid);
        if (isExpression() || isWords()) {
          /* The word libraries are a part of the preferences: the Mac is
             asked for them, and the library is painted with what it
             holds. The pictures that stand for them are asked for as
             well. */
          const kind = isWords() ? 'word_pose' : 'expression';
          try {
            await state.loadPreferences();
          } catch (err) {
            /* The shipped list stays. */
          }
          model.links = await covers.linksOf(kind);
          if (model.stopped) return;
          model.items = isWords() ? wordPoseEntries() : expressionEntries();
          paint();
          paintCoverRunner();
          return;
        }
        grid.appendChild(ui.skeletons(4));
        try {
          const body = isVideo()
            ? await StudioMac.api.get('/api/videos')
            : (isLora()
              ? await StudioMac.api.get('/api/loras')
              : await StudioMac.api.get('/api/assets?kind=' + encodeURIComponent(model.kind)));
          if (model.stopped) return;
          model.items = (body && Array.isArray(body.items)) ? body.items : [];
          paint();
          if (isVideo() && model.trimVideoId) {
            const wanted = model.trimVideoId;
            model.trimVideoId = '';
            const video = model.items.filter(
              (item) => videoIdOf(item) === wanted
            )[0];
            if (video) openTrimVideoSheet(video);
          }
        } catch (err) {
          if (model.stopped) return;
          ui.clear(grid);
          grid.appendChild(ui.errorPanel('This library could not be read.', () => load(), 'Try again'));
          StudioMac.router.reportError(err);
        }
      }

      /* The cards, and the numbers on them. One call: the counts of
         every library, and a few of the newest pictures of each one. */
      async function loadSummary() {
        ui.clear(cards);
        const libraries = librariesOf();
        /* One skeleton for every card, and one for the prompts. */
        for (let index = 0; index <= libraries.length; index += 1) {
          cards.appendChild(ui.el('div', 'skeleton'));
        }
        try {
          const body = await StudioMac.api.get('/api/libraries/summary');
          if (model.stopped) return;
          paintCards(summaryOf(body));
        } catch (err) {
          if (model.stopped) return;
          ui.clear(cards);
          cards.appendChild(ui.errorPanel(
            'The libraries could not be read.', () => loadSummary(), 'Try again'));
          StudioMac.router.reportError(err);
        }
      }

      paintChrome();
      paintTray();
      load();
      /* The sweep of the pictures may still be at work from before the
         screen was opened: the line under the tiles says so. */
      covers.sweepState().then((answer) => {
        if (model.stopped) return;
        model.sweep = answer;
        paintCoverRunner();
        watchCoverSweep();
      }, () => {});
      /* A pose picture that was being made when this screen was left is
         found again, and waited for. */
      resumePoseWork();
      /* The same goes for a card that was being cut into poses: the cut
         is found again, and the screen waits for it. */
      if (StudioMac.poseCards && typeof StudioMac.poseCards.onProgress === 'function') {
        StudioMac.poseCards.onProgress(function (progress) {
          if (model.stopped) return;
          if (!progress) return;
          if (progress.state === 'completed') {
            setStatus(progress.total + ' poses are in the Pose library.');
            load();
            return;
          }
          if (progress.state === 'failed' || progress.state === 'cancelled') {
            setStatus(progress.state === 'failed'
              ? 'The poses could not be made.'
              : 'The cut was stopped.');
            return;
          }
          setStatus('Pose ' + Math.min(progress.done + 1, progress.total) +
            ' of ' + progress.total + '…');
        });
        StudioMac.poseCards.resume();
      }

      /* The library that was open is not remembered: the cards are always
         the way in. The address is put right when the screen is left,
         so that coming back shows the cards and not the library that
         was open. */
      function forgetTab() {
        if (!model.kind) return;
        const hash = String(global.location.hash || '');
        if (hash.indexOf('#libraries') !== 0) return;
        try {
          global.history.replaceState(null, '', '#libraries');
        } catch (err) {
          /* the address stays as it is */
        }
      }

      /* The cards and the library never show at the same time: the strip
         of tabs is gone, and the cards take its place. */
      return {
        destroy: function () {
          model.stopped = true;
          /* The wait for the pose picture stops with the screen. */
          posePoller.abort();
          /* So does the wait for the sweep of the pictures. */
          if (model.stopWatch) {
            model.stopWatch();
            model.stopWatch = null;
          }
          forgetTab();
        }
      };
    }
  };
})(window);
