/* Studio Mac — put a finished sound into a finished clip on this Mac. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;
  const TOOL_ID = 'add-sound';
  const CAPABILITY = 'add_sound';

  function connector() {
    const found = state.eligible(CAPABILITY, ['source_video', 'audio']);
    return found.length ? found[0] : null;
  }

  function engineOf(spec) {
    const capability = spec && state.capability(spec.id, CAPABILITY);
    const engines = capability && capability.engines;
    return Array.isArray(engines) && engines.length ? String(engines[0].id || '') : '';
  }

  function inputOf(role, job) {
    const artifact = job && job.artifacts && job.artifacts[0];
    const artifactId = (job && job.picked_artifact_id) || (artifact && artifact.artifact_id);
    if (!job || !artifactId) return null;
    return {role: role, source: 'job_artifact', id: job.job_id, artifact_id: artifactId};
  }

  StudioMac.screens['#add-sound'] = {
    title: 'Add sound',

    /* What this screen is: it puts a finished sound into a finished
       clip. The clip and the sound are the two things it takes. */
    contract: {
      variants: [
        {capability: 'add_sound'}
      ]
    },

    mount: function (root) {
      const model = {
        clip: null,
        sound: null,
        clipName: '',
        soundName: '',
        start: 0,
        volume: 1,
        mode: 'replace',
        uploading: false,
        working: false,
        stopped: false,
        result: null
      };
      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'add-sound');
      const header = ui.el('header', 'screen-header');
      const title = ui.el('div');
      title.appendChild(ui.el('h1', 'screen-title', 'Add sound'));
      title.appendChild(ui.el('p', 'screen-subtitle',
        'Put a finished sound into a finished clip.'));
      header.appendChild(title);
      header.appendChild(ui.guideButton('tools-and-navigation'));
      screen.appendChild(header);

      const form = ui.el('div');
      form.style.display = 'flex';
      form.style.flexDirection = 'column';
      form.style.gap = 'var(--studio-space-4)';
      const clipCard = ui.el('section', 'card');
      clipCard.appendChild(ui.el('div', 'field-label', 'Clip'));
      const clipActions = ui.el('div', 'action-dock');
      clipActions.appendChild(ui.dockAction('Gallery', {
        icon: 'film', testid: 'add-sound-clip-gallery', onClick: () => pickClip()
      }));
      clipCard.appendChild(clipActions);
      const clipChosen = ui.el('div', 'chips');
      clipCard.appendChild(clipChosen);
      const clipPreview = ui.el('div');
      clipCard.appendChild(clipPreview);
      form.appendChild(clipCard);

      const soundCard = ui.el('section', 'card');
      soundCard.appendChild(ui.el('div', 'field-label', 'Sound'));
      const soundActions = ui.el('div', 'action-dock');
      soundActions.appendChild(ui.dockAction('Gallery', {
        icon: 'audio', testid: 'add-sound-sound-gallery', onClick: () => pickSound()
      }));
      soundActions.appendChild(ui.dockAction('Upload', {
        icon: 'upload', testid: 'add-sound-sound-upload', onClick: () => uploadSound()
      }));
      soundCard.appendChild(soundActions);
      const soundChosen = ui.el('div', 'chips');
      soundCard.appendChild(soundChosen);
      const soundPreview = ui.el('div');
      soundCard.appendChild(soundPreview);
      form.appendChild(soundCard);

      const controls = ui.el('section', 'card');
      const startField = ui.el('label', 'field');
      startField.appendChild(ui.el('span', 'field-label', 'Start offset (seconds)'));
      const start = ui.el('input', 'input');
      start.type = 'number';
      start.min = '0';
      start.step = '0.1';
      start.value = '0';
      start.setAttribute('data-testid', 'add-sound-start');
      start.addEventListener('input', () => { model.start = start.value; });
      startField.appendChild(start);
      controls.appendChild(startField);
      const volumeField = ui.el('label', 'field');
      volumeField.appendChild(ui.el('span', 'field-label', 'Volume (1 = original)'));
      const volume = ui.el('input', 'input');
      volume.type = 'number';
      volume.min = '0';
      volume.step = '0.1';
      volume.value = '1';
      volume.setAttribute('data-testid', 'add-sound-volume');
      volume.addEventListener('input', () => { model.volume = volume.value; });
      volumeField.appendChild(volume);
      controls.appendChild(volumeField);
      controls.appendChild(ui.el('div', 'field-label', 'Sound mode'));
      const modes = ui.el('div', 'chips');
      const replace = ui.button('chip is-on', 'Replace', () => chooseMode('replace'));
      replace.setAttribute('data-testid', 'add-sound-replace');
      const mix = ui.button('chip', 'Mix own sound', () => chooseMode('mix'));
      mix.setAttribute('data-testid', 'add-sound-mix');
      modes.appendChild(replace);
      modes.appendChild(mix);
      controls.appendChild(modes);
      form.appendChild(controls);
      const runHere = ui.el('div', 'field-hint', 'Run on This Mac');
      runHere.setAttribute('data-testid', 'add-sound-run-here');
      form.appendChild(runHere);
      screen.appendChild(form);

      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      screen.appendChild(status);
      const run = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Add sound',
        () => submit(), {icon: 'audio'});
      run.setAttribute('data-testid', 'add-sound-run');
      screen.appendChild(run);
      const result = ui.el('div');
      result.setAttribute('data-testid', 'add-sound-result');
      screen.appendChild(result);
      root.appendChild(screen);

      function paint() {
        const ready = Boolean(connector() && engineOf(connector()));
        run.disabled = !ready || !model.clip || !model.sound || model.uploading || model.working;
        replace.classList.toggle('is-on', model.mode === 'replace');
        mix.classList.toggle('is-on', model.mode === 'mix');
      }

      function paintChoice(box, preview, selected, name, kind, clear) {
        ui.clear(box);
        ui.clear(preview);
        if (!selected) return;
        box.appendChild(ui.removableChip(name, clear, {testid: 'add-sound-remove-' + kind}));
        const artifact = selected.artifact;
        if (!artifact) return;
        const media = ui.el(kind === 'clip' ? 'video' : 'audio',
          kind === 'clip' ? 'preview-video' : 'preview-audio');
        media.controls = true;
        media.preload = 'metadata';
        if (kind === 'clip') media.setAttribute('playsinline', 'playsinline');
        media.src = artifact.url || StudioMac.api.artifactUrl(selected.jobId, artifact.artifact_id, false);
        preview.appendChild(media);
      }

      function paintChoices() {
        paintChoice(clipChosen, clipPreview, model.clip, model.clipName, 'clip', () => {
          model.clip = null;
          model.clipName = '';
          paintChoices();
          paint();
        });
        paintChoice(soundChosen, soundPreview, model.sound, model.soundName, 'sound', () => {
          model.sound = null;
          model.soundName = '';
          paintChoices();
          paint();
        });
      }

      function chooseMode(mode) {
        model.mode = mode === 'mix' ? 'mix' : 'replace';
        paint();
      }

      function setClip(job) {
        const input = inputOf('source_video', job);
        const artifact = job && job.artifacts && job.artifacts[0];
        if (!input || !artifact || artifact.media_type !== 'video') return;
        model.clip = {input: input, jobId: job.job_id, artifact: artifact};
        model.clipName = 'Gallery clip';
        paintChoices();
        paint();
      }

      function setSound(job, input, name) {
        const artifact = job && job.artifacts && job.artifacts[0];
        if (!input || !artifact || artifact.media_type !== 'audio') return;
        model.sound = {input: input, jobId: job.job_id, artifact: artifact};
        model.soundName = name || 'Gallery sound';
        paintChoices();
        paint();
      }

      async function pickClip() {
        if (model.working || model.uploading) return;
        try {
          const job = await ui.pickJob({title: 'Choose a clip', mediaType: 'video'});
          if (job && !model.stopped) setClip(job);
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
        }
      }

      async function pickSound() {
        if (model.working || model.uploading) return;
        try {
          const job = await ui.pickJob({title: 'Choose a sound', mediaType: 'audio'});
          if (job && !model.stopped) setSound(job, inputOf('audio', job), 'Gallery sound');
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
        }
      }

      async function uploadSound() {
        if (model.working || model.uploading) return;
        const file = await ui.chooseFile('audio/*');
        if (!file || model.stopped) return;
        model.uploading = true;
        model.sound = null;
        model.soundName = '';
        paintChoices();
        paint();
        status.className = 'status';
        status.textContent = 'Keeping the sound on this Mac…';
        try {
          const suffix = String(file.name || '').split('.').pop().toLowerCase();
          const soundTypes = {wav: 'audio/wav', mp3: 'audio/mpeg', m4a: 'audio/mp4', flac: 'audio/flac'};
          const job = await StudioMac.api.upload('/api/jobs/input', file,
            {'Content-Type': file.type || soundTypes[suffix] || 'application/octet-stream'}
          );
          if (model.stopped) return;
          const artifact = job && job.artifacts && job.artifacts[0];
          if (!artifact || artifact.media_type !== 'audio') throw new Error('The sound could not be kept.');
          setSound(job, {role: 'audio', source: 'upload', id: job.job_id, ordinal: 0},
            file.name || 'Uploaded sound');
          status.textContent = '';
        } catch (err) {
          status.className = 'status status--error';
          status.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          model.uploading = false;
          if (!model.stopped) paint();
        }
      }

      async function takeHandoff() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'add-sound-source' || !handoff.jobId || !handoff.artifactId) return;
        try {
          const job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(handoff.jobId));
          const artifact = job && Array.isArray(job.artifacts) && job.artifacts.filter(
            (item) => item && item.artifact_id === handoff.artifactId && item.media_type === 'video'
          )[0];
          if (!job || job.state !== 'completed' || !artifact || model.stopped) return;
          state.takeHandoff();
          setClip(Object.assign({}, job, {artifacts: [artifact], picked_artifact_id: artifact.artifact_id}));
        } catch (err) {
          if (!model.stopped) StudioMac.router.reportError(err);
        }
      }

      async function submit() {
        const spec = connector();
        const engine = engineOf(spec);
        const offset = Number(model.start);
        const loudness = Number(model.volume);
        if (!spec || !engine || !model.clip || !model.sound || model.uploading || model.working ||
          !Number.isFinite(offset) || offset < 0 || !Number.isFinite(loudness) || loudness < 0) {
          status.className = 'status status--error';
          status.textContent = 'Choose a clip and sound, then use non-negative controls.';
          return;
        }
        model.working = true;
        model.result = null;
        ui.clear(result);
        status.className = 'status';
        status.textContent = 'Adding sound…';
        paint();
        try {
          const job = await StudioMac.api.post('/api/jobs', {
            tool_id: TOOL_ID,
            connector_id: spec.id,
            capability: CAPABILITY,
            engine_id: engine,
            inputs: [model.clip.input, model.sound.input],
            sound_start_s: offset,
            sound_volume: loudness,
            sound_mode: model.mode
          });
          const finished = await ui.pollJob(job.job_id, {
            interval: 1000,
            onLost: (err) => StudioMac.router.reportError(err)
          });
          if (model.stopped) return;
          if (finished && finished.state === 'completed' && finished.artifacts && finished.artifacts[0]) {
            model.result = finished;
            status.className = 'status';
            status.textContent = 'The clip is ready.';
            const artifact = finished.artifacts[0];
            const preview = ui.el('video', 'preview-video');
            preview.controls = true;
            preview.preload = 'metadata';
            preview.setAttribute('playsinline', 'playsinline');
            preview.src = artifact.url || StudioMac.api.artifactUrl(finished.job_id, artifact.artifact_id, false);
            result.appendChild(preview);
            result.appendChild(ui.button('ds-btn ds-btn--primary', 'Open in Gallery', () => {
              state.setHandoff({intent: 'open-job', jobId: finished.job_id});
              StudioMac.router.go('#gallery');
            }, {icon: 'image', testid: 'add-sound-open-gallery'}));
          } else {
            status.className = 'status status--error';
            status.textContent = (finished && finished.error && finished.error.message) ||
              'The sound could not be added.';
          }
        } catch (err) {
          status.className = 'status status--error';
          status.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          model.working = false;
          if (!model.stopped) paint();
        }
      }

      state.load().then(() => {
        if (model.stopped) return;
        paint();
        takeHandoff();
      }, (err) => {
        if (model.stopped) return;
        StudioMac.router.reportError(err);
        paint();
      });
      paint();
      return {destroy: function () { model.stopped = true; }};
    }
  };
})(window);
