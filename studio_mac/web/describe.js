/* Studio Mac — describe a picture.
   The description runs off this Mac, so the operator confirms it every
   time before the picture is sent. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The custom service: the chat service of the operator, with an
     address of its own. It may be at home, on the tailnet, or somewhere
     else. */
  const CUSTOM_PROVIDER = 'custom';

  function describeConnector() {
    const list = state.eligible('describe');
    return list.length ? list[0] : null;
  }

  /* The engine is saved, then the services are fetched again: the
     description service carries the chosen engine's name and cost, so
     the next confirm names the new engine. A failed fetch only leaves
     the old wording until the page is loaded again. */
  async function storeEngine(api, store, provider, modelId) {
    const answer = await api.patch('/api/preferences', {
      describe: {provider: provider, model: modelId}
    });
    store.setPreferences(answer);
    try {
      await store.reload();
    } catch (err) {
      /* The old wording stays. */
    }
    return answer;
  }

  const NO_CLIPBOARD_PICTURE = 'There is no picture on the clipboard. Copy one in Photos first.';

  /* The first picture on the clipboard, as a File, or null. Reading it
     needs a tap, and the browser may ask the person first. */
  async function clipboardPicture(navigatorObject) {
    const clipboard = navigatorObject && navigatorObject.clipboard;
    if (!clipboard || typeof clipboard.read !== 'function') return null;
    let items;
    try {
      items = await clipboard.read();
    } catch (err) {
      return null;
    }
    for (const item of items || []) {
      const type = (item.types || []).filter((name) => String(name).indexOf('image/') === 0)[0];
      if (!type) continue;
      try {
        const blob = await item.getType(type);
        return new global.File([blob], 'pasted.' + (type.split('/')[1] || 'png'), {type: type});
      } catch (err) {
        return null;
      }
    }
    return null;
  }

  /* The picture of a paste event, or null when it carries none. */
  function pastedPicture(event) {
    const data = event && event.clipboardData;
    const files = data && data.files ? Array.prototype.slice.call(data.files) : [];
    return files.filter((file) => String(file.type || '').indexOf('image/') === 0)[0] || null;
  }

  StudioMac.describe = {
    storeEngine: storeEngine,
    clipboardPicture: clipboardPicture,
    pastedPicture: pastedPicture
  };

  StudioMac.screens['#describe'] = {
    title: 'Describe a picture',

    /* What this screen is: it turns a picture into words. The service
       that does it may have no engine of its own, and the screen does
       not ask for one. */
    contract: {
      variants: [
        {capability: 'describe'}
      ]
    },

    mount: function (root) {
      const model = {job: null, artifact: null, asset: null, stopped: false};

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'describe');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Describe a picture'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', 'Turn a picture into words you can reuse.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('photo-tools'));
      /* The gear: which engine describes. It is Describe's own choice,
         the same one Settings > Describe holds. */
      const options = ui.optionsPanel({
        title: 'Describe options',
        testid: 'describe-settings',
        closeTestid: 'describe-settings-close',
        paint: (host) => paintEngines(host)
      });
      header.appendChild(options.gear);
      screen.appendChild(header);

      /* The engine card: the chat service that describes the picture, and
         the model it uses. Change opens the options of the screen, where
         the service and the model are chosen. */
      const engineCard = ui.engineCard({
        testid: 'describe-engine',
        name: 'The chat service',
        where: '',
        onChange: () => options.open(),
        changeTestid: 'describe-engine-change'
      });
      screen.appendChild(engineCard.root);

      screen.appendChild(ui.el('p', 'field-hint', 'Choose a picture to turn it into a reusable prompt.'));

      /* Where the picture comes from: the same three tiles every screen
         uses. */
      const pickerRow = ui.sourcePicker({
        kind: 'picture',
        testid: 'describe',
        onGallery: () => choosePicture(),
        onLibrary: () => chooseLibraryPicture(),
        onUpload: () => uploadPicture()
      });
      screen.appendChild(pickerRow);

      /* A picture copied in Photos (or anywhere) comes in from the
         clipboard: a tap on Paste, or Cmd-V on a computer. */
      const pasteButton = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Paste a picture',
        () => pasteFromClipboard(), {icon: 'image'});
      pasteButton.setAttribute('data-testid', 'describe-paste');
      screen.appendChild(pasteButton);

      const preview = ui.el('div', 'preview selected-preview');
      screen.appendChild(preview);

      /* What the description should focus on, in the operator's words. */
      const directionField = ui.el('label', 'field');
      directionField.appendChild(ui.el('span', 'field-label', 'What to focus on (optional)'));
      const direction = ui.el('textarea', 'textarea');
      direction.rows = 2;
      direction.maxLength = 500;
      direction.placeholder = 'e.g. only the outfit, or ignore the background';
      direction.setAttribute('data-testid', 'describe-direction');
      directionField.appendChild(ui.withClear(direction, {label: 'Clear the focus'}));
      screen.appendChild(directionField);

      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      screen.appendChild(status);

      const describe = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Describe picture', () => run(), {icon: 'card'});
      describe.setAttribute('data-testid', 'describe-run');
      describe.disabled = true;
      screen.appendChild(describe);

      /* The notice: which engine the picture goes to. */
      const notice = ui.el('p', 'field-hint');
      notice.setAttribute('data-testid', 'describe-engine-notice');
      screen.appendChild(notice);

      const output = ui.el('textarea', 'textarea');
      output.rows = 8;
      output.readOnly = true;
      output.hidden = true;
      output.style.display = 'none';
      output.setAttribute('aria-label', 'Picture description');
      output.setAttribute('data-testid', 'describe-output');
      screen.appendChild(output);

      const copy = ui.button('ds-btn ds-btn--secondary', 'Copy description', () => copyDescription(), {icon: 'copy'});
      copy.setAttribute('data-testid', 'describe-copy');
      copy.hidden = true;
      copy.style.display = 'none';
      screen.appendChild(copy);

      /* What can be done with the description once it is here. */
      const resultActions = ui.el('div', 'row');
      resultActions.hidden = true;
      resultActions.style.display = 'none';
      const useInCreate = ui.button('ds-btn ds-btn--primary', 'Use', () => {
        state.setHandoff({intent: 'prompt', prompt: output.value});
        StudioMac.router.go('#create');
      }, {icon: 'create'});
      useInCreate.setAttribute('data-testid', 'describe-use-create');
      resultActions.appendChild(useInCreate);
      const saveAsPromptBtn = ui.button('ds-btn ds-btn--secondary', 'Save as prompt', () => saveAsPrompt(), {icon: 'bookmark'});
      saveAsPromptBtn.setAttribute('data-testid', 'describe-save-prompt');
      resultActions.appendChild(saveAsPromptBtn);
      screen.appendChild(resultActions);

      root.appendChild(screen);
      paintNotice();

      /* The engines that may describe: every provider with a key, and the
         custom service once it is set up. */
      async function engineOptions() {
        const answer = await ui.advisor.options();
        const all = (answer && answer.providers) || [];
        /* The custom service counts once it has published its models. */
        const providers = all.filter((item) =>
          item.available && (item.id !== CUSTOM_PROVIDER || (item.models || []).length));
        const now = (answer && answer.in_effect && answer.in_effect.describe) || {};
        /* Whether the custom service stays on this network: the card says
           Free when it does. */
        const home = !!(answer && answer.agent && answer.agent.custom_local);
        return {providers: providers, all: all, provider: now.provider, model: now.model,
          home: home};
      }

      function nameOf(item, modelId) {
        const models = Array.isArray(item.models) ? item.models : [];
        const model = models.filter((m) => m.id === modelId)[0];
        return models.length > 1 && model ? item.label + ' · ' + model.label : item.label;
      }

      /* The name of the service that describes: the short one the Mac
         gives, so that the card says the plain name. */
      function serviceNameOf(item) {
        return item ? (item.short || item.label || item.id) : 'The chat service';
      }

      /* The name of the model that describes, as the Mac names it. */
      function modelNameOf(item, modelId) {
        const models = item && Array.isArray(item.models) ? item.models : [];
        const model = models.filter((m) => m.id === modelId)[0];
        return model ? model.label : '';
      }

      /* Where the describing runs, and what it costs. A cloud service uses
         the key of the operator. The custom service at home, on the
         tailnet or on this Mac, is free and keeps the picture in the
         house. Any other service takes the picture, and the card says
         so. */
      function whereOf(now, item) {
        if (!item) return 'Your picture goes to this service, and nowhere else.';
        const parts = [];
        /* The model is said once: a service whose short name has it
           already does not say it again. */
        const model = modelNameOf(item, now.model);
        if (model && serviceNameOf(item).indexOf(model) < 0) parts.push(model);
        if (item.id === CUSTOM_PROVIDER) {
          parts.push(now.home ? 'At home · Free'
            : 'Your picture goes to this service, and nowhere else.');
        } else {
          parts.push('Cloud · uses your key');
        }
        return parts.join(' · ');
      }

      /* The engine card: the chat service that describes, the model it
         uses, and where the picture goes. The service is looked for in
         every provider the Mac names, and not only in the ones that may
         be chosen: the card says what is in force. */
      function paintEngineCard(now, item) {
        if (!now) {
          engineCard.set('The chat service', 'The service could not be read.');
          return;
        }
        engineCard.set(serviceNameOf(item), whereOf(now, item));
      }

      async function paintNotice() {
        try {
          const now = await engineOptions();
          if (model.stopped) return;
          const item = now.providers.filter((p) => p.id === now.provider)[0];
          notice.textContent = item ? 'Describe with ' + nameOf(item, now.model) : '';
          const chosen = now.all.filter((p) => p.id === now.provider)[0];
          paintEngineCard(now, chosen);
        } catch (err) {
          notice.textContent = '';
          paintEngineCard(null, null);
        }
      }

      async function saveEngine(provider, modelId) {
        try {
          await storeEngine(StudioMac.api, state, provider, modelId);
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
        options.refresh();
        paintNotice();
      }

      async function paintEngines(host) {
        const now = await engineOptions();
        if (model.stopped) return;
        const groups = [];
        const engineGroup = ui.el('div', 'settings-group');
        engineGroup.appendChild(ui.el('div', 'settings-group-title', 'Engine'));
        const engineChips = ui.el('div', 'chips');
        now.providers.forEach((item) => {
          const models = Array.isArray(item.models) ? item.models : [];
          const chip = ui.button('chip', item.label, () => {
            if (item.id === now.provider) return;
            saveEngine(item.id, models.length ? models[0].id : now.model);
          });
          chip.setAttribute('data-testid', 'describe-engine-' + item.id);
          if (item.id === now.provider) chip.classList.add('is-on');
          engineChips.appendChild(chip);
        });
        engineGroup.appendChild(engineChips);
        groups.push(engineGroup);
        const chosen = now.providers.filter((p) => p.id === now.provider)[0];
        const models = chosen && Array.isArray(chosen.models) ? chosen.models : [];
        if (models.length > 1) {
          const modelGroup = ui.el('div', 'settings-group');
          modelGroup.appendChild(ui.el('div', 'settings-group-title', 'Model'));
          const modelChips = ui.el('div', 'chips');
          models.forEach((item) => {
            const chip = ui.button('chip', item.label, () => {
              if (item.id === now.model) return;
              saveEngine(chosen.id, item.id);
            });
            chip.setAttribute('data-testid', 'describe-model-' + item.id);
            if (item.id === now.model) chip.classList.add('is-on');
            modelChips.appendChild(chip);
          });
          modelGroup.appendChild(modelChips);
          groups.push(modelGroup);
        }
        groups.push(ui.el('p', 'field-hint', 'The picture goes to this service. Settings > Describe holds the same choice.'));
        groups.forEach((node) => host.appendChild(node));
      }

      function paintPreview() {
        ui.clear(preview);
        if (model.asset) {
          const image = ui.el('img');
          image.src = model.asset.content_url || '';
          image.alt = 'The picture to describe';
          preview.appendChild(image);
          return;
        }
        if (!model.job) return;
        const image = ui.el('img');
        image.src = model.artifact.url ||
          StudioMac.api.artifactUrl(model.job.job_id, model.artifact.artifact_id, false);
        image.alt = 'The picture to describe';
        preview.appendChild(image);
      }

      async function choosePicture() {
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose a picture to describe'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!job) return;
        model.job = job;
        model.artifact = job.artifacts[0];
        model.asset = null;
        paintPreview();
        describe.disabled = false;
        status.textContent = '';
      }

      /* A picture of one of the libraries: it is described where it
         lies, and nothing is copied into the gallery. */
      async function chooseLibraryPicture() {
        let asset = null;
        try {
          asset = await ui.pickAsset('character', {
            title: 'Choose a library picture'
          });
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!asset) return;
        model.job = null;
        model.artifact = null;
        model.asset = asset;
        paintPreview();
        describe.disabled = false;
        status.textContent = '';
      }

      /* A file of this device: it is imported into the gallery first,
         so that the description has the same picture to work on. */
      async function uploadPicture() {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        await takeFile(file);
      }

      /* The picture on the clipboard, read when Paste is tapped. */
      async function pasteFromClipboard() {
        const file = await StudioMac.describe.clipboardPicture(global.navigator);
        if (!file) {
          status.className = 'status status--error';
          status.textContent = NO_CLIPBOARD_PICTURE;
          return;
        }
        await takeFile(file);
      }

      /* Cmd-V anywhere on this screen: a picture on the clipboard is taken
         as if it was uploaded. Words being typed are left alone. */
      function onPaste(event) {
        if (model.stopped) return;
        const file = StudioMac.describe.pastedPicture(event);
        if (!file) return;
        event.preventDefault();
        takeFile(file);
      }
      global.document.addEventListener('paste', onPaste);

      async function takeFile(file) {
        try {
          const png = await ui.toPng(file, 1600);
          const job = await ui.importPicture(png, 'gallery-upload');
          if (!job || !job.artifacts || !job.artifacts.length) return;
          model.job = job;
          model.artifact = job.artifacts[0];
          model.asset = null;
          paintPreview();
          describe.disabled = false;
          status.className = 'status';
          status.textContent = '';
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function run() {
        if (!model.job && !model.asset) return;
        const spec = describeConnector();
        if (!spec) {
          status.className = 'status status--error';
          status.textContent = 'The description service is not ready on ' +
            StudioMac.wording.this() + '.';
          return;
        }
        /* The same switch as the Advisor: when the operator turned the
           question off in Settings, the description goes without a sheet. */
        let quiet = false;
        try {
          const prefs = await StudioMac.state.loadPreferences();
          quiet = !!(prefs && prefs.advisor && prefs.advisor.ask_each_time === false);
        } catch (err) {
          quiet = false;
        }
        const words = String(direction.value || '').trim();
        /* The words go with the picture: the sheet says so. */
        const agreed = await ui.confirmOffBox(spec, {
          ask: !quiet,
          capability: 'describe',
          subject: words ? 'picture and your words' : 'picture'
        });
        if (!agreed) return;
        describe.disabled = true;
        output.hidden = true;
        output.style.display = 'none';
        copy.hidden = true;
        copy.style.display = 'none';
        resultActions.hidden = true;
        resultActions.style.display = 'none';
        status.className = 'status';
        status.textContent = 'Describing…';
        try {
          const body = await StudioMac.api.post('/api/describe', {
            artifact_job_id: model.job ? model.job.job_id : null,
            asset_id: model.asset ? model.asset.asset_id : null,
            profile: 'caption',
            direction: words || null,
            offbox_consent: true
          });
          if (model.stopped) return;
          const text = body && typeof body.description === 'string' ? body.description : '';
          if (!text.trim()) throw new Error('No description came back. Try again.');
          output.value = text;
          output.hidden = false;
          output.style.display = '';
          copy.hidden = false;
          copy.style.display = '';
          resultActions.hidden = false;
          resultActions.style.display = '';
          status.textContent = 'Description ready.';
        } catch (err) {
          status.className = 'status status--error';
          status.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          if (!model.stopped) describe.disabled = false;
        }
      }

      async function copyDescription() {
        const copied = await ui.copyText(output.value, output);
        status.className = 'status' + (copied ? ' status--ok' : '');
        status.textContent = copied
          ? 'Description copied.'
          : 'Copy was blocked. Select and copy the description below.';
      }

      /* The description becomes a saved prompt. */
      async function saveAsPrompt() {
        const text = String(output.value || '').trim();
        if (!text) return;
        try {
          await StudioMac.api.post('/api/presets', {name: text.slice(0, 40), prompt: text});
          ui.toast('Saved as a prompt.');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      return {
        destroy: function () {
          model.stopped = true;
          global.document.removeEventListener('paste', onPaste);
        }
      };
    }
  };
})(window);
