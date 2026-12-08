/* Studio Mac — the small, deliberate place for model words. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const GROUPS = ['Advisor', 'Describe', 'Agent', 'Recipes'];

  function wordCount(text) {
    return String(text || '').trim().split(/\s+/).filter(Boolean).length;
  }

  StudioMac.screens['#admin'] = {
    title: 'Admin',

    mount: function (root) {
      const model = {stopped: false, items: [], dirty: {}, saving: false};
      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'admin');
      const header = ui.el('header', 'screen-header');
      const title = ui.el('div');
      title.appendChild(ui.el('h1', 'screen-title', 'Admin'));
      title.appendChild(ui.el('p', 'screen-subtitle',
        'The words Studio sends to its models. Changes apply to the next job.'));
      header.appendChild(title);
      screen.appendChild(header);

      const note = ui.el('p', 'settings-note', 'Do not paste keys or passwords here.');
      screen.appendChild(note);
      const body = ui.el('div');
      body.style.display = 'flex';
      body.style.flexDirection = 'column';
      body.style.gap = 'var(--studio-space-4)';
      screen.appendChild(body);

      const actions = ui.el('div', 'row');
      actions.style.position = 'sticky';
      actions.style.bottom = 'var(--studio-space-2)';
      const save = ui.button('ds-btn ds-btn--primary', 'Save', saveChanges, {icon: 'download'});
      save.setAttribute('data-testid', 'admin-save');
      save.disabled = true;
      actions.appendChild(save);
      screen.appendChild(actions);
      root.appendChild(screen);

      function refreshSave() {
        save.disabled = model.saving || !Object.keys(model.dirty).length;
        body.querySelectorAll('textarea, button').forEach((field) => {
          field.disabled = model.saving;
        });
      }

      function markDirty(item, text) {
        if (text === item.value) delete model.dirty[item.id];
        else model.dirty[item.id] = text;
        refreshSave();
      }

      function promptRow(item) {
        const row = ui.el('details', 'step step--quiet');
        row.setAttribute('data-testid', 'admin-prompt-' + item.id);
        const summary = ui.el('summary');
        summary.appendChild(ui.el('span', '', item.label));
        if (item.changed) summary.appendChild(ui.el('small', 'status-badge', 'Changed'));
        row.appendChild(summary);
        const inside = ui.el('div', 'step-body');
        const area = ui.el('textarea', 'textarea');
        area.value = item.value;
        area.rows = 8;
        area.spellcheck = false;
        area.setAttribute('data-testid', 'admin-prompt-text-' + item.id);
        area.addEventListener('input', () => markDirty(item, area.value));
        inside.appendChild(area);
        if (item.hint) inside.appendChild(ui.el('p', 'field-hint', item.hint));
        const reset = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Reset to default', () => {
          area.value = item.default;
          markDirty(item, area.value);
        });
        reset.setAttribute('data-testid', 'admin-prompt-reset-' + item.id);
        inside.appendChild(reset);
        row.appendChild(inside);
        return row;
      }

      /* Make without asking: the Agent presses Make once the screen is
         ready. It is saved at once, apart from the words above. */
      function autoMakeRow() {
        const state = StudioMac.state;
        const stored = (state && state.preferences && state.preferences()) || {};
        const agent = stored.agent || {};
        const row = ui.el('label', 'row');
        const box = ui.el('input');
        box.type = 'checkbox';
        box.checked = agent.auto_make !== false;
        box.setAttribute('data-testid', 'admin-agent-auto-make');
        box.addEventListener('change', async () => {
          try {
            /* The saved Agent choice is read fresh, so only this switch changes. */
            const fresh = await StudioMac.api.get('/api/preferences');
            const next = Object.assign({}, (fresh && fresh.agent) || {}, {auto_make: box.checked});
            const answer = await StudioMac.api.patch('/api/preferences', {agent: next});
            if (state && state.setPreferences && answer) state.setPreferences(answer);
            ui.toast(box.checked ? 'The Agent will press Make.' : 'You press Make.');
          } catch (err) {
            box.checked = !box.checked;
            ui.toast(StudioMac.api.messageOf(err), 'error');
          }
        });
        row.appendChild(box);
        row.appendChild(ui.el('span', '', 'Make without asking: the Agent presses Make when the screen is ready'));
        return row;
      }

      /* Pace: how fast the Agent's steps show on screen. Saved at once. */
      function paceRow() {
        const state = StudioMac.state;
        const stored = (state && state.preferences && state.preferences()) || {};
        const current = (stored.agent && stored.agent.pace) || 'normal';
        const row = ui.el('label', 'row');
        row.appendChild(ui.el('span', '', 'Agent pace: how long each step stays on screen'));
        const pick = ui.el('select', 'input');
        pick.id = 'admin-agent-pace';
        pick.setAttribute('data-testid', 'admin-agent-pace');
        [['fast', 'Fast'], ['normal', 'Normal'], ['slow', 'Slow']].forEach(([value, label]) => {
          const option = ui.el('option', '', label);
          option.value = value;
          if (value === current) option.selected = true;
          pick.appendChild(option);
        });
        let saved = current;
        pick.addEventListener('change', async () => {
          try {
            /* The saved Agent choice is read fresh, so only the pace changes. */
            const fresh = await StudioMac.api.get('/api/preferences');
            const next = Object.assign({}, (fresh && fresh.agent) || {}, {pace: pick.value});
            const answer = await StudioMac.api.patch('/api/preferences', {agent: next});
            if (state && state.setPreferences && answer) state.setPreferences(answer);
            saved = pick.value;
            ui.toast('Agent pace: ' + pick.options[pick.selectedIndex].textContent + '.');
          } catch (err) {
            pick.value = saved;
            ui.toast(StudioMac.api.messageOf(err), 'error');
          }
        });
        row.appendChild(pick);
        return row;
      }

      function previewRow(payload) {
        const row = ui.el('details', 'step step--quiet');
        row.setAttribute('data-testid', 'admin-advisor-preview');
        row.appendChild(ui.el('summary', '', 'Advisor preview (' + wordCount(payload.advisor_preview) + ' words)'));
        const inside = ui.el('div', 'step-body');
        const area = ui.el('textarea', 'textarea');
        area.readOnly = true;
        area.rows = 12;
        area.value = String(payload.advisor_preview || '');
        inside.appendChild(area);
        if (payload.fixed_note) inside.appendChild(ui.el('p', 'field-hint', payload.fixed_note));
        row.appendChild(inside);
        return row;
      }

      function paint(payload) {
        ui.clear(body);
        GROUPS.forEach((group) => {
          const items = model.items.filter((item) => item.group === group);
          const section = ui.el('section', 'card');
          section.appendChild(ui.el('h2', 'section-title', group));
          if (group === 'Agent') {
            section.appendChild(autoMakeRow());
            section.appendChild(paceRow());
          }
          items.forEach((item) => section.appendChild(promptRow(item)));
          if (group === 'Advisor') section.appendChild(previewRow(payload));
          body.appendChild(section);
        });
      }

      async function saveChanges() {
        const changes = Object.assign({}, model.dirty);
        if (!Object.keys(changes).length || model.saving) return;
        model.saving = true;
        refreshSave();
        try {
          const answer = await StudioMac.api.patch('/api/settings/prompts', {changes: changes});
          model.items = Array.isArray(answer && answer.prompts) ? answer.prompts : model.items;
          model.dirty = {};
          paint(answer || {});
          ui.toast('Saved.');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err), 'error');
        } finally {
          model.saving = false;
          refreshSave();
        }
      }

      StudioMac.api.get('/api/settings/prompts').then((payload) => {
        if (model.stopped) return;
        model.items = Array.isArray(payload && payload.prompts) ? payload.prompts : [];
        paint(payload || {});
      }, (err) => {
        if (!model.stopped) {
          ui.clear(body);
          body.appendChild(ui.errorPanel(StudioMac.api.messageOf(err)));
        }
      });
      body.appendChild(ui.skeletons(4));

      return {destroy: function () { model.stopped = true; }};
    }
  };
}(window));
