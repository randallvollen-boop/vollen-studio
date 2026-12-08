/* Studio Mac — the prompt library: the saved prompts, their pictures and
   the sweep that makes them.

   The shelf is a grid: by the name of a prompt, or by the picture that
   stands for it. A tap on a tile uses the prompt; the small button in
   its corner holds everything else. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;
  const covers = StudioMac.covers;
  const KIND_KEY = 'prompts.kind';

  function presetIdOf(preset) {
    return preset && (preset.preset_id || preset.id) ? String(preset.preset_id || preset.id) : '';
  }

  /* The name of a prompt as it is shown. The "Example: " in front of it
     marks the shelf it came from; it is not part of the name, and the
     name that is stored is left alone. */
  function displayName(preset) {
    const name = String((preset && preset.name) || '').trim();
    return name.replace(/^example:\s*/i, '');
  }

  function readKind() {
    try {
      const wanted = global.localStorage.getItem(KIND_KEY);
      return wanted === 'picture' || wanted === 'video' ? wanted : 'all';
    } catch (err) {
      return 'all';
    }
  }

  function writeKind(kind) {
    try {
      global.localStorage.setItem(KIND_KEY, kind);
    } catch (err) {
      /* The filter remains in effect for this visit. */
    }
  }

  /* The Advisor button stays hidden until the Mac has said it is on. */
  function advisorOn(preferences) {
    const stored = (preferences && preferences.advisor) || null;
    return !!stored && stored.enabled !== false;
  }

  StudioMac.screens['#prompts'] = {
    title: 'Prompts',

    mount: function (root) {
      const model = {
        items: [],
        query: '',
        kind: readKind(),
        stopped: false,
        /* The sheet of one prompt, when it is open. */
        sheet: null,
        /* How far the sweep of the prompt pictures has come. */
        sweep: {running: false, done: 0, total: 0, kinds: []},
        /* The watcher of that sweep, and the way to stop it. */
        stopWatch: null
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'prompts');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Prompts'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('prompts'));
      const create = ui.button('ds-btn ds-btn--primary', 'New prompt', () => openEditor(null), {icon: 'plus'});
      create.setAttribute('data-testid', 'prompts-new');
      const screenMenu = ui.iconButton('more', 'More actions', () => openScreenMenu(), {
        testid: 'prompts-screen-menu'
      });
      const actionsBox = ui.el('div', 'screen-header-actions');
      actionsBox.appendChild(create);
      actionsBox.appendChild(screenMenu);
      header.appendChild(actionsBox);
      screen.appendChild(header);

      const searchField = ui.el('label', 'field');
      searchField.appendChild(ui.el('span', 'field-label', 'Search'));
      const search = ui.el('input', 'input');
      search.type = 'search';
      search.placeholder = 'Name or words';
      search.setAttribute('aria-label', 'Search the prompts');
      search.setAttribute('data-testid', 'prompts-search');
      search.addEventListener('input', () => {
        model.query = String(search.value || '').trim().toLowerCase();
        paint();
      });
      searchField.appendChild(search);
      screen.appendChild(searchField);

      const kindRow = ui.el('div', 'chips');
      kindRow.setAttribute('data-testid', 'prompts-kind');
      screen.appendChild(kindRow);

      /* The switch that says how the shelf is read: by the name of a
         prompt, or by the picture that stands for it. It lives here, on
         the screen that shows it. */
      const viewRow = ui.el('div', 'chips');
      viewRow.setAttribute('data-testid', 'prompts-view');
      screen.appendChild(viewRow);

      /* The sweep of the prompt pictures: the button that starts it, and
         the line that says how far it has come. */
      const runner = ui.el('div', 'prompt-runner');
      runner.setAttribute('data-testid', 'prompts-runner');
      screen.appendChild(runner);

      /* The shelf: a grid of tiles, like the pickers of pictures. */
      const list = ui.el('ul', 'picker-list picker-list--grid prompt-grid');
      list.setAttribute('data-testid', 'prompts-list');
      screen.appendChild(list);

      root.appendChild(screen);

      /* How the shelf is read: by the name of a prompt, or by the
         picture that stands for it. The name is the shipped choice. */
      function view() {
        const preferences = state.preferences();
        const defaults = (preferences && preferences.defaults) || null;
        const wanted = defaults ? defaults.prompt_view : null;
        return wanted === 'picture' ? 'picture' : 'name';
      }

      /* The switch that says how the shelf is read. The choice is kept
         by the Mac, so that every device reads the shelf the same way. */
      function paintView() {
        ui.clear(viewRow);
        [['name', 'Name'], ['picture', 'Picture']].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => setView(pair[0]));
          chip.setAttribute('data-testid', 'settings-prompt-view-' + pair[0]);
          if (view() === pair[0]) chip.classList.add('is-on');
          viewRow.appendChild(chip);
        });
      }

      /* The shelf is read another way: the choice is saved at once. */
      async function setView(wanted) {
        if (view() === wanted) return;
        try {
          const answer = await StudioMac.api.patch('/api/preferences',
            {defaults: {prompt_view: wanted}});
          state.setPreferences(answer);
          paint();
        } catch (err) {
          StudioMac.router.reportError(err);
          paint();
        }
      }

      function paintKind() {
        ui.clear(kindRow);
        [['all', 'All'], ['picture', 'Pictures'], ['video', 'Videos']].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => setKind(pair[0]));
          chip.setAttribute('data-testid', 'prompts-kind-' + pair[0]);
          if (model.kind === pair[0]) chip.classList.add('is-on');
          kindRow.appendChild(chip);
        });
      }

      function setKind(wanted) {
        model.kind = wanted;
        writeKind(wanted);
        paint();
      }

      /* The prompts that match both the kind and the search box. */
      function matching() {
        return model.items.filter((preset) => {
          if (model.kind !== 'all' && preset.kind !== model.kind) return false;
          if (!model.query) return true;
          const name = String(preset.name || '').toLowerCase();
          const text = String(preset.prompt || '').toLowerCase();
          return name.indexOf(model.query) >= 0 || text.indexOf(model.query) >= 0;
        });
      }

      function paint() {
        ui.clear(list);
        paintKind();
        paintView();
        list.className = 'picker-list picker-list--grid prompt-grid prompt-grid--' + view();
        const found = matching();
        if (!model.items.length) {
          list.appendChild(ui.emptyState('No prompts yet. Save one from Quick Create, or write a new one.'));
          return;
        }
        if (!found.length) {
          list.appendChild(ui.emptyState('No prompt matches that search.'));
          return;
        }
        found.forEach((preset) => list.appendChild(tileFor(preset)));
      }

      /* One prompt on the shelf: its picture when there is one, its
         name under it, and the small button that holds the rest. */
      function tileFor(preset) {
        const tile = ui.el('li', 'picker-item prompt-tile prompt-tile--' + view());
        const main = ui.el('button', 'prompt-tile-main');
        main.type = 'button';
        main.setAttribute('data-testid', 'prompts-use');
        main.setAttribute('aria-label', 'Use ' + (displayName(preset) || 'this prompt'));
        if (view() === 'picture' && preset.cover_thumb_url) {
          const image = ui.el('img', 'prompt-tile-image');
          image.src = preset.cover_thumb_url;
          image.alt = '';
          image.loading = 'lazy';
          main.appendChild(image);
        }
        main.appendChild(ui.el('span', 'picker-item-label', displayName(preset)));
        /* Where the prompt came from, when it says so: the note is a
           label, and it says nothing about the words. */
        if (preset.note) {
          main.appendChild(ui.el('span', 'prompt-tile-note', preset.note));
        }
        if (model.kind === 'all' && preset.kind === 'video') {
          main.appendChild(ui.statusBadge('Video'));
        }
        main.addEventListener('click', () => useInCreate(preset));
        tile.appendChild(main);
        const more = ui.iconButton('more', 'More actions', () => openActions(preset), {
          className: 'prompt-tile-menu',
          testid: 'prompts-menu'
        });
        tile.appendChild(more);
        /* Whether the prompt shows as a chip on Create and the clip
           screens. Off keeps it here; it only leaves the chip rows. */
        const chipOn = preset.show_chip !== false;
        const pin = ui.iconButton('pin',
          chipOn ? 'Shown as a chip: tap to hide it from the chips' : 'Not shown as a chip: tap to show it',
          () => toggleChip(preset),
          {className: 'tile-lock prompt-tile-chip' + (chipOn ? ' is-on' : ''), testid: 'prompts-chip-toggle'});
        tile.appendChild(pin);
        return tile;
      }

      async function toggleChip(preset) {
        try {
          const answer = await StudioMac.api.patch('/api/presets/' + encodeURIComponent(presetIdOf(preset)), {
            name: preset.name,
            prompt: preset.prompt,
            kind: preset.kind,
            show_chip: preset.show_chip === false
          });
          model.items = model.items.map((item) =>
            presetIdOf(item) === presetIdOf(preset) ? answer : item);
          paint();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* The other things one can do with a prompt: they live in a small
         sheet, so that the tile reads like a prompt and not like a row
         of tools. The words of the prompt come first; the actions are
         in the dock at the bottom. */
      function openActions(preset) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-2)';
        const excerpt = ui.el('div', 'prompt-excerpt');
        excerpt.setAttribute('data-testid', 'prompts-excerpt');
        excerpt.textContent = excerptOf(preset);
        body.appendChild(excerpt);
        /* Where the prompt came from, when it says so. */
        if (preset.note) {
          const note = ui.el('p', 'prompt-tile-note');
          note.textContent = preset.note;
          body.appendChild(note);
        }
        const sheet = ui.openSheet({
          title: displayName(preset) || 'Prompt',
          body: body,
          dock: promptDock(preset)
        });
        model.sheet = sheet;
        return sheet;
      }

      /* The first words of a prompt: enough to tell one from another. */
      function excerptOf(preset) {
        const words = String((preset && preset.prompt) || '').trim();
        if (!words) return 'This prompt has no words yet.';
        return words.length > 280 ? words.slice(0, 280).trim() + '…' : words;
      }

      /* The dock of one prompt: Edit, Copy, More and Delete. The things
         about the picture of the prompt live in More. */
      function promptDock(preset) {
        return [
          {
            label: 'Edit',
            icon: 'edit',
            testid: 'prompts-edit',
            onClick: () => {
              closeSheet();
              openEditor(preset);
            }
          },
          {
            label: 'Copy',
            icon: 'copy',
            testid: 'prompts-copy',
            onClick: () => copyPrompt(preset)
          },
          {
            label: 'More',
            icon: 'more',
            title: 'More actions',
            ariaLabel: 'More actions',
            testid: 'prompts-more',
            onClick: () => ui.overflowMenu([
              {
                label: 'Make picture',
                icon: 'image',
                testid: 'prompts-make-picture',
                onClick: () => {
                  closeSheet();
                  makePicture(preset);
                }
              },
              {
                label: 'Use a gallery picture',
                icon: 'references',
                testid: 'prompts-use-gallery-picture',
                onClick: () => {
                  closeSheet();
                  pickGalleryPicture(preset);
                }
              }
            ], {title: displayName(preset) || 'Prompt'})
          },
          {
            label: 'Delete',
            icon: 'trash',
            modifier: 'danger',
            testid: 'prompts-delete',
            onClick: () => armDelete(preset)
          }
        ];
      }

      /* The sheet that is open now is closed before another one comes. */
      function closeSheet() {
        if (model.sheet) {
          const sheet = model.sheet;
          model.sheet = null;
          ui.closeDialog(sheet.dialog);
        }
      }

      /* The menu of the screen: the things that are done to the whole
         shelf rather than to one prompt. The sweep of the pictures is
         here, and nowhere else. */
      function openScreenMenu() {
        ui.overflowMenu([
          {
            label: 'Import prompts',
            icon: 'globe',
            testid: 'prompts-import',
            onClick: () => openImport()
          },
          {
            label: 'Make prompt pictures',
            icon: 'image',
            testid: 'prompts-menu-make-pictures',
            labelTestid: 'prompts-runner-start',
            onClick: () => startSweep()
          }
        ], {title: 'Prompts'});
      }

      /* The prompt goes to Quick Create, in the box the operator writes in. */
      function useInCreate(preset) {
        state.setHandoff({intent: 'prompt', prompt: preset.prompt || ''});
        StudioMac.router.go('#create');
      }

      /* Copy the words to the clipboard. When the clipboard is refused
         the words are shown instead, so that they can be copied by
         hand. */
      async function copyPrompt(preset) {
        const copied = await ui.copyText(preset.prompt || '', null);
        if (copied) {
          ui.toast('Prompt copied.');
          return;
        }
        showWords(preset);
      }

      /* The words of a prompt, in a sheet, ready to be copied by hand. */
      function showWords(preset) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-2)';
        const area = ui.el('textarea', 'textarea');
        area.rows = 8;
        area.readOnly = true;
        area.value = preset.prompt || '';
        area.setAttribute('data-testid', 'prompts-words');
        body.appendChild(area);
        const sheet = ui.openSheet({title: displayName(preset) || 'Prompt', body: body});
        area.focus();
        area.select();
      }

      /* The picture of one prompt, made now. */
      async function makePicture(preset) {
        await covers.makePicture('prompt', presetIdOf(preset), {
          onDone: () => { load(); watch(); }
        });
      }

      /* A picture of the gallery stands for this prompt from now on. */
      async function pickGalleryPicture(preset) {
        await covers.pickGalleryPicture('prompt', presetIdOf(preset), {
          label: displayName(preset) || 'this prompt',
          onDone: () => load()
        });
      }

      /* ---- the sweep of the prompt pictures ---- */

      /* The sweep of this Mac may be making pictures of other kinds of
         thing as well. This screen only speaks about the saved
         prompts. */
      function sweepOf(answer) {
        const sweep = covers.sweepOf(answer);
        if (sweep.kinds.length && sweep.kinds.indexOf('prompt') < 0) {
          return {running: false, done: 0, total: 0, kinds: sweep.kinds};
        }
        return sweep;
      }

      /* The line that says how far the sweep has come. The sweep itself
         is started from the ⋯ menu of the screen, so that it is in one
         place only. */
      function paintRunner() {
        ui.clear(runner);
        if (model.sweep.running) {
          const line = ui.el('div', 'status');
          line.setAttribute('role', 'status');
          line.setAttribute('data-testid', 'prompts-runner-state');
          line.textContent = 'Making prompt pictures: ' + model.sweep.done + ' of ' + model.sweep.total;
          runner.appendChild(line);
          const stop = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Stop', () => stopSweep(), {icon: 'close'});
          stop.setAttribute('data-testid', 'prompts-runner-stop');
          runner.appendChild(stop);
          return;
        }
        const missing = model.items.filter((preset) => !preset.cover_thumb_url).length;
        if (!missing) return;
        runner.appendChild(ui.el('div', 'field-hint',
          missing + (missing === 1 ? ' prompt has no picture yet.' : ' prompts have no picture yet.')));
      }

      async function startSweep() {
        const sweep = await covers.startSweep(['prompt']);
        if (!sweep) return;
        model.sweep = sweepOf(sweep);
        paintRunner();
        ui.toast('Making the prompt pictures.');
        watch();
      }

      async function stopSweep() {
        const sweep = await covers.stopSweep();
        if (!sweep) return;
        model.sweep = sweepOf(sweep);
        paintRunner();
        ui.toast('Stopped.');
      }

      /* The screen keeps up with the pictures that are being made. */
      function watch() {
        if (model.stopWatch) {
          model.stopWatch();
          model.stopWatch = null;
        }
        model.stopWatch = covers.watchSweep(async (sweep) => {
          model.sweep = sweep;
          await load();
          paintRunner();
        }, {sweep: model.sweep});
      }

      function openEditor(preset) {
        const isNew = !preset;
        let kind = !isNew && preset.kind === 'video' ? 'video' : 'picture';
        let showChip = isNew || preset.show_chip !== false;
        const dialog = ui.el('dialog', 'preset-editor');
        dialog.setAttribute('data-testid', 'prompts-editor');
        dialog.appendChild(ui.el('h2', 'sheet-title', isNew ? 'New prompt' : 'Edit prompt'));

        const nameField = ui.el('label', 'field');
        nameField.appendChild(ui.el('span', 'field-label', 'Name'));
        const name = ui.el('input', 'input');
        name.type = 'text';
        name.maxLength = 80;
        name.value = isNew ? '' : (preset.name || '');
        name.setAttribute('data-testid', 'prompts-name');
        nameField.appendChild(name);
        dialog.appendChild(nameField);

        const promptField = ui.el('label', 'field');
        promptField.appendChild(ui.el('span', 'field-label', 'Prompt'));
        const text = ui.el('textarea', 'textarea');
        text.rows = 8;
        text.maxLength = 6000;
        text.value = isNew ? '' : (preset.prompt || '');
        text.setAttribute('data-testid', 'prompts-text');
        promptField.appendChild(ui.withClear(text));
        dialog.appendChild(promptField);

        /* The Advisor: better words for the same prompt. The button and
           the chip stay hidden until the preferences say the Advisor is on. */
        const promptTools = ui.el('div', 'row prompt-tools');
        const improvePrompt = ui.advisor.button(() => {
          ui.advisor.improve({
            readPrompt: () => text.value,
            mode: 'picture',
            details: () => ({capability: 't2i', references: []}),
            pictures: () => 0,
            button: improvePrompt,
            onApply: (suggestion) => {
              text.value = suggestion;
            },
            onRevert: (before) => {
              text.value = before;
            }
          });
        });
        improvePrompt.setAttribute('data-testid', 'prompts-advisor');
        improvePrompt.hidden = !advisorOn(state.preferences());
        promptTools.appendChild(improvePrompt);
        const advisorLevelChip = ui.advisor.levelChip();
        advisorLevelChip.setAttribute('data-testid', 'prompts-advisor-level');
        advisorLevelChip.hidden = !advisorOn(state.preferences());
        promptTools.appendChild(advisorLevelChip);
        dialog.appendChild(promptTools);
        ui.advisor.paintLevel();

        /* The Mac's own settings: the Advisor is one of them. The button
           and the chip appear once the answer arrives. */
        state.loadPreferences().then((answer) => {
          if (model.stopped) return;
          improvePrompt.hidden = !advisorOn(answer);
          advisorLevelChip.hidden = !advisorOn(answer);
          ui.advisor.paintLevel();
        }, () => {
          /* the shipped default stays */
        });

        const kindField = ui.el('div', 'field');
        kindField.appendChild(ui.el('span', 'field-label', 'Makes'));
        const makes = ui.el('div', 'chips');
        kindField.appendChild(makes);
        dialog.appendChild(kindField);

        function paintMakes() {
          ui.clear(makes);
          [['picture', 'Picture'], ['video', 'Video']].forEach((pair) => {
            const chip = ui.button('chip', pair[1], () => {
              kind = pair[0];
              paintMakes();
            });
            chip.setAttribute('data-testid', 'prompts-makes-' + pair[0]);
            if (kind === pair[0]) chip.classList.add('is-on');
            makes.appendChild(chip);
          });
        }
        paintMakes();

        const chipRow = ui.el('label', 'gallery-private-box');
        const chipBox = ui.el('input');
        chipBox.type = 'checkbox';
        chipBox.checked = showChip;
        chipBox.setAttribute('data-testid', 'prompts-show-chip');
        chipBox.addEventListener('change', () => { showChip = chipBox.checked; });
        chipRow.appendChild(chipBox);
        chipRow.appendChild(ui.el('span', '', 'Show as chip'));
        dialog.appendChild(chipRow);

        const status = ui.el('div', 'status');
        status.setAttribute('role', 'status');
        dialog.appendChild(status);

        const actions = ui.el('div', 'row row--end');
        const cancel = ui.button('ds-btn ds-btn--ghost', 'Cancel', () => ui.closeDialog(dialog), {icon: 'close'});
        const save = ui.button('ds-btn ds-btn--primary', 'Save', () => savePreset(isNew, preset, name.value, text.value, kind, status, dialog, showChip), {icon: 'check'});
        save.setAttribute('data-testid', 'prompts-save');
        actions.appendChild(cancel);
        actions.appendChild(save);
        dialog.appendChild(actions);

        ui.openDialog(dialog);
        name.focus();
      }

      async function savePreset(isNew, preset, nameValue, textValue, kind, status, dialog, showChip) {
        const cleanName = String(nameValue || '').trim();
        const cleanText = String(textValue || '').trim();
        if (!cleanName) {
          status.className = 'status status--error';
          status.textContent = 'Give the prompt a name.';
          return;
        }
        if (!cleanText) {
          status.className = 'status status--error';
          status.textContent = 'The prompt is empty.';
          return;
        }
        status.className = 'status';
        status.textContent = 'Saving…';
        try {
          if (isNew) {
            const made = await StudioMac.api.post('/api/presets', {
              name: cleanName,
              prompt: cleanText,
              kind: kind
            });
            /* A new prompt shows as a chip; the box can say otherwise. */
            if (showChip === false && made) {
              await StudioMac.api.patch('/api/presets/' + encodeURIComponent(presetIdOf(made)), {
                name: cleanName, prompt: cleanText, kind: kind, show_chip: false
              });
            }
          } else {
            await StudioMac.api.patch('/api/presets/' + encodeURIComponent(presetIdOf(preset)), {
              name: cleanName,
              prompt: cleanText,
              kind: kind,
              show_chip: showChip !== false
            });
          }
          ui.closeDialog(dialog);
          await load();
          ui.toast('Saved.');
        } catch (err) {
          const code = StudioMac.api.codeOf(err);
          status.className = 'status status--error';
          status.textContent = code === 'duplicate_name'
            ? 'Another prompt already has that name.'
            : StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        }
      }

      /* The delete asks once: a small sheet with Cancel and Delete. */
      async function armDelete(preset) {
        const yes = await ui.confirmDanger(
          'Delete this prompt?',
          'The prompt and the picture that stands for it are deleted for good.',
          'Delete',
          {testid: 'prompts-delete-confirm'}
        );
        if (!yes) return;
        closeSheet();
        await deletePreset(preset);
      }

      async function deletePreset(preset) {
        try {
          await StudioMac.api.del('/api/presets/' + encodeURIComponent(presetIdOf(preset)));
          model.items = model.items.filter((item) => presetIdOf(item) !== presetIdOf(preset));
          paint();
          paintRunner();
          ui.toast('Deleted.');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* Import from a website: paste a link, tick the prompts to keep. */
      function openImport() {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        body.appendChild(ui.el('p', 'settings-note',
          'Paste a link to a public page with prompts. The page text is read on ' +
          StudioMac.wording.this() +
          ' and sent to the cloud describer to pick out the prompts; nothing is saved until you choose.'));
        const url = ui.el('input', 'text-input');
        url.type = 'url';
        url.placeholder = 'https://…';
        url.setAttribute('aria-label', 'Web address');
        url.setAttribute('data-testid', 'prompts-import-url');
        body.appendChild(url);
        const status = ui.el('p', 'settings-note');
        status.setAttribute('role', 'status');
        body.appendChild(status);
        const results = ui.el('div', 'stack');
        results.style.display = 'flex';
        results.style.flexDirection = 'column';
        results.style.gap = 'var(--studio-space-2)';
        body.appendChild(results);
        const read = ui.button('ds-btn ds-btn--primary', 'Find prompts', () => readPage(), {icon: 'search'});
        read.setAttribute('data-testid', 'prompts-import-read');
        const save = ui.button('ds-btn ds-btn--primary', 'Save selected', () => saveSelected(), {icon: 'check'});
        save.setAttribute('data-testid', 'prompts-import-save');
        save.hidden = true;
        const sheet = ui.openSheet({title: 'Import prompts', body: body, actions: [read, save], size: 'full'});
        let found = [];

        async function readPage() {
          const link = url.value.trim();
          if (!link) { status.textContent = 'Paste a web address first.'; return; }
          read.disabled = true;
          status.textContent = 'Reading the page… this can take up to a minute.';
          ui.clear(results);
          save.hidden = true;
          try {
            const answer = await StudioMac.api.post('/api/presets/import/preview', {url: link});
            found = (answer && Array.isArray(answer.candidates)) ? answer.candidates : [];
            if (!found.length) {
              status.textContent = 'No prompts were found on that page.';
              return;
            }
            status.textContent = found.length + ' found on ' + (answer.source || 'that page') +
              (answer.method === 'ai' ? '' : ' (simple scan: check them before saving)') + '. Untick any you do not want.';
            found.forEach((item, index) => {
              const row = ui.el('label', 'import-row');
              row.style.display = 'flex';
              row.style.gap = 'var(--studio-space-2)';
              row.style.alignItems = 'flex-start';
              const box = ui.el('input');
              box.type = 'checkbox';
              box.checked = true;
              box.dataset.index = String(index);
              box.setAttribute('data-testid', 'prompts-import-item');
              const text = ui.el('span');
              text.appendChild(ui.el('strong', '', item.name));
              text.appendChild(ui.el('div', 'settings-note', item.prompt));
              row.appendChild(box);
              row.appendChild(text);
              results.appendChild(row);
            });
            save.hidden = false;
          } catch (err) {
            status.textContent = StudioMac.api.messageOf(err);
          } finally {
            read.disabled = false;
          }
        }

        async function saveSelected() {
          const picked = Array.prototype.slice.call(results.querySelectorAll('input[type=checkbox]'))
            .filter((box) => box.checked)
            .map((box) => found[Number(box.dataset.index)]);
          if (!picked.length) { status.textContent = 'Tick at least one prompt.'; return; }
          save.disabled = true;
          let saved = 0;
          for (const item of picked) {
            try {
              await StudioMac.api.post('/api/presets', {name: item.name, prompt: item.prompt});
              saved += 1;
            } catch (err) {
              StudioMac.router.reportError(err);
            }
          }
          status.textContent = 'Saved ' + saved + ' of ' + picked.length + '.';
          save.disabled = false;
          load();
          if (saved === picked.length) sheet.close();
        }
      }

      async function load() {
        try {
          const body = await StudioMac.api.get('/api/presets');
          if (model.stopped) return;
          model.items = (body && Array.isArray(body.items)) ? body.items : [];
          paint();
          paintRunner();
        } catch (err) {
          if (model.stopped) return;
          ui.clear(list);
          list.appendChild(ui.errorPanel('The prompts could not be read.', () => load(), 'Try again'));
          StudioMac.router.reportError(err);
        }
      }

      list.appendChild(ui.skeletons(3));
      load();
      /* How the shelf is read is the operator's own setting: it is
         asked for once, and the tiles are drawn again when it arrives. */
      state.loadPreferences().then(() => {
        if (model.stopped) return;
        paint();
      }, () => {});
      /* The sweep may still be at work from before the screen was
         opened: the line under the search says so. */
      covers.sweepState().then((answer) => {
        if (model.stopped) return;
        model.sweep = sweepOf(answer);
        paintRunner();
        watch();
      }, () => {});

      return {
        destroy: function () {
          model.stopped = true;
          if (model.stopWatch) {
            model.stopWatch();
            model.stopWatch = null;
          }
        }
      };
    }
  };
})(window);
