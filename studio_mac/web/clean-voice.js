/* Studio Mac — pull the sound from a video, clean its voice, or write
   down what was said.

   The cleaning and the pulling stay on this Mac. The words leave it: the
   service that reads a sound asks the operator first, every time. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;
  const TOOL_ID = 'clean-voice';
  const CAPABILITY = 'voice_clean';
  const WORDS_CAPABILITY = 'speech_to_text';

  const MAX_BYTES = 2 * 1024 * 1024 * 1024;
  const ACCEPT = 'audio/*,video/*';
  /* Only for a file that does not say what it is. */
  const AUDIO_SUFFIXES = [
    '.wav', '.mp3', '.m4a', '.flac', '.aac', '.aif', '.aiff', '.caf',
    '.ogg', '.opus', '.qta'
  ];
  const VIDEO_SUFFIXES = ['.mp4', '.mov', '.m4v', '.3gp', '.webm', '.mkv'];

  function voiceConnector() {
    const list = state.eligible(CAPABILITY, ['audio']);
    return list.length ? list[0] : null;
  }

  /* The engine name always comes from the Mac's registry. */
  function engineOf(spec) {
    const cap = state.capability(spec.id, CAPABILITY);
    if (!cap || !Array.isArray(cap.engines) || !cap.engines.length) return '';
    return String(cap.engines[0].id || '');
  }

  /* The service that writes a sound down, whether or not it is ready:
     the screen says why it may not be used. */
  function wordsService() {
    const found = state.connectors().filter((spec) =>
      Boolean(spec && state.capability(spec.id, WORDS_CAPABILITY)));
    return found.length ? found[0] : null;
  }

  /* The service that writes a sound down right now. */
  function wordsConnector(kind) {
    const roles = kind === 'video' ? ['source_video'] : ['audio'];
    const list = state.eligible(WORDS_CAPABILITY, roles);
    return list.length ? list[0] : null;
  }

  /* The engine of that service. The name comes from the registry too. */
  function wordsEngineOf(spec) {
    if (!spec) return '';
    const cap = state.capability(spec.id, WORDS_CAPABILITY);
    if (!cap || !Array.isArray(cap.engines) || !cap.engines.length) return '';
    return String(cap.engines[0].id || '');
  }

  function suffixOf(file) {
    const name = String((file && file.name) || '').toLowerCase();
    const dot = name.lastIndexOf('.');
    return dot < 0 ? '' : name.slice(dot);
  }

  /* What the file says it is comes first; a phone names its types in many
     ways. The name decides only when the file does not say. */
  function kindOf(file) {
    const mime = String((file && file.type) || '').toLowerCase();
    if (mime.indexOf('video/') === 0) return 'video';
    if (mime.indexOf('audio/') === 0) return 'audio';
    const suffix = suffixOf(file);
    if (VIDEO_SUFFIXES.indexOf(suffix) >= 0) return 'video';
    if (AUDIO_SUFFIXES.indexOf(suffix) >= 0) return 'audio';
    return '';
  }

  StudioMac.screens['#clean-voice'] = {
    title: 'Clean voice',

    mount: function (root) {
      const model = {
        input: null,
        name: '',
        inputKind: '',
        mode: 'clean',
        working: false,
        uploading: false,
        stopped: false,
        ready: false,
        reason: '',
        speakersReady: false,
        results: [],
        words: '',
        wordsUrl: '',
        wordsBox: null
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'clean-voice');
      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Clean voice'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle',
        'Pulls the sound from a video, then keeps the voice and removes the noise.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('tools-and-navigation'));
      screen.appendChild(header);

      const inputRow = ui.el('div', 'clean-voice-input-row');
      const drop = ui.el('div', 'clean-voice-drop');
      drop.setAttribute('role', 'button');
      drop.setAttribute('tabindex', '0');
      drop.setAttribute('data-testid', 'clean-voice-drop');
      drop.appendChild(ui.el('strong', '', 'Drop a sound or video here'));
      drop.appendChild(ui.el('span', 'field-hint',
        'or tap to choose one from this device'));
      inputRow.appendChild(drop);

      const picks = ui.el('div', 'clean-voice-picks');
      const fromGallery = ui.button('ds-btn ds-btn--secondary', 'From Gallery',
        () => pickFromGallery());
      fromGallery.setAttribute('data-testid', 'clean-voice-from-gallery');
      const fromVideos = ui.button('ds-btn ds-btn--secondary', 'From Videos',
        () => pickFromVideos());
      fromVideos.setAttribute('data-testid', 'clean-voice-from-videos');
      picks.appendChild(fromGallery);
      picks.appendChild(fromVideos);
      inputRow.appendChild(picks);

      const mode = ui.el('div', 'clean-voice-mode');
      mode.setAttribute('data-testid', 'clean-voice-mode');
      const modeHead = ui.el('div', 'clean-voice-mode-head');
      modeHead.appendChild(ui.el('span', 'field-label', 'What to make of it'));
      const help = ui.el('dl', 'settings-note clean-voice-help');
      help.hidden = true;
      help.setAttribute('data-testid', 'clean-voice-help');
      [
        ['Clean the voice', 'Keeps the voice and takes out the noise behind it. ' +
          'You get two sounds: the voice, and what was removed.'],
        ['Voice, no pauses', 'The same, and long silences in the voice are cut down ' +
          'to a short breath. Good for a voice on its own; it will no longer line up ' +
          'with the video.'],
        ['One track per person', 'Cleans the voice, then gives each person their own ' +
          'track, with silence where others talk, so it still lines up with the video. ' +
          'It finds how many people there are by itself. Where two talk at once, both ' +
          'stay on one track. Stays on this Mac.'],
        ['Just the sound', 'For a video: takes its sound off as it is, with nothing ' +
          'cleaned. Quick, and nothing leaves this Mac.'],
        ['Words', 'Writes down what was said, up to 10 minutes. The sound goes to ' +
          'the Muse service, which asks you first; about $0.18 an hour.']
      ].forEach(([term, meaning]) => {
        help.appendChild(ui.el('dt', '', term));
        help.appendChild(ui.el('dd', '', meaning));
      });
      const info = ui.iconButton('info', 'What these do', () => {
        help.hidden = !help.hidden;
        info.setAttribute('aria-expanded', String(!help.hidden));
      }, {size: 'sm', className: 'icon-btn--sm', testid: 'clean-voice-info'});
      info.setAttribute('aria-expanded', 'false');
      modeHead.appendChild(info);
      mode.appendChild(modeHead);
      mode.appendChild(help);
      const modeChips = ui.el('div', 'chips');
      const cleanChoice = ui.button('chip is-on', 'Clean the voice', () => pickMode('clean'));
      cleanChoice.setAttribute('data-testid', 'clean-voice-mode-clean');
      const tightChoice = ui.button('chip', 'Voice, no pauses', () => pickMode('tight'));
      tightChoice.setAttribute('data-testid', 'clean-voice-mode-tight');
      const speakersChoice = ui.button('chip', 'One track per person',
        () => pickMode('speakers'));
      speakersChoice.setAttribute('data-testid', 'clean-voice-mode-speakers');
      const soundChoice = ui.button('chip', 'Just the sound', () => pickMode('sound'));
      soundChoice.setAttribute('data-testid', 'clean-voice-mode-sound');
      const wordsChoice = ui.button('chip', 'Words', () => pickMode('words'));
      wordsChoice.setAttribute('data-testid', 'clean-voice-mode-words');
      modeChips.appendChild(cleanChoice);
      modeChips.appendChild(tightChoice);
      modeChips.appendChild(speakersChoice);
      modeChips.appendChild(soundChoice);
      modeChips.appendChild(wordsChoice);
      mode.appendChild(modeChips);
      /* Why the words may not be made right now. */
      const wordsNote = ui.el('div', 'field-hint');
      wordsNote.setAttribute('data-testid', 'clean-voice-words-note');
      wordsNote.hidden = true;
      mode.appendChild(wordsNote);
      const speakersNote = ui.el('div', 'field-hint');
      speakersNote.setAttribute('data-testid', 'clean-voice-speakers-note');
      speakersNote.hidden = true;
      mode.appendChild(speakersNote);
      mode.hidden = true;
      inputRow.appendChild(mode);
      screen.appendChild(inputRow);

      const chosen = ui.el('div', 'chips');
      screen.appendChild(chosen);
      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      screen.appendChild(status);
      const start = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Start',
        () => run(), {icon: 'audio'});
      start.setAttribute('data-testid', 'clean-voice-run');
      start.disabled = true;
      screen.appendChild(start);
      const results = ui.el('div');
      results.setAttribute('data-testid', 'clean-voice-results');
      screen.appendChild(results);
      root.appendChild(screen);

      function readTheState() {
        const tool = state.tool(TOOL_ID);
        model.ready = Boolean(tool && tool.available !== false);
        model.speakersReady = Boolean(tool && tool.speakers_ready);
        model.reason = model.ready ? '' : String((tool && tool.reason) ||
          ('Clean voice is not ready on ' + StudioMac.wording.this() + ' yet.'));
        if (!model.ready) {
          status.className = 'status status--error';
          status.textContent = model.reason;
        }
        paintStart();
        paintMode();
      }

      state.load().then(readTheState, (err) => {
        if (model.stopped) return;
        StudioMac.router.reportError(err);
        readTheState();
      });

      function paintStart() {
        start.disabled = !model.ready || !model.input || model.working || model.uploading;
      }

      /* The choices, and what may not be done right now. The words
         need a service that is not there on every Mac: the choice is
         greyed out, and it says why. */
      function paintMode() {
        mode.hidden = !model.input;
        soundChoice.hidden = model.inputKind !== 'video';
        const service = wordsService();
        const ready = Boolean(wordsConnector(model.inputKind));
        wordsChoice.disabled = !ready;
        if (ready) {
          wordsChoice.removeAttribute('aria-disabled');
          wordsNote.hidden = true;
          wordsNote.textContent = '';
        } else {
          wordsChoice.setAttribute('aria-disabled', 'true');
          wordsNote.textContent = service
            ? ('Needs a ' + service.label + ' key')
            : 'The service that writes words down is not ready.';
          wordsNote.hidden = false;
        }
        speakersChoice.disabled = !model.speakersReady;
        if (model.speakersReady) {
          speakersChoice.removeAttribute('aria-disabled');
          speakersNote.hidden = true;
          speakersNote.textContent = '';
        } else {
          speakersChoice.setAttribute('aria-disabled', 'true');
          speakersNote.textContent = 'Needs the one-time speaker setup.';
          speakersNote.hidden = false;
        }
        cleanChoice.classList.toggle('is-on', model.mode === 'clean');
        tightChoice.classList.toggle('is-on', model.mode === 'tight');
        speakersChoice.classList.toggle('is-on', model.mode === 'speakers');
        soundChoice.classList.toggle('is-on', model.mode === 'sound');
        wordsChoice.classList.toggle('is-on', model.mode === 'words');
      }

      function pickMode(next) {
        model.mode = ['sound', 'words', 'tight', 'speakers'].indexOf(next) >= 0
          ? next : 'clean';
        paintMode();
      }

      function clearInput() {
        model.input = null;
        model.name = '';
        model.inputKind = '';
        model.mode = 'clean';
        model.words = '';
        model.wordsUrl = '';
        pickMode('clean');
        ui.clear(chosen);
        paintStart();
      }

      function paintChosen() {
        ui.clear(chosen);
        if (!model.input) return;
        chosen.appendChild(ui.removableChip(model.name, () => {
          clearInput();
          status.className = 'status';
          status.textContent = '';
        }, {testid: 'clean-voice-remove'}));
      }

      /* A clip that is already on this Mac: nothing is uploaded. */
      function takeClip(input, name) {
        model.input = input;
        model.name = name || 'Video';
        model.inputKind = 'video';
        model.mode = 'clean';
        model.words = '';
        model.wordsUrl = '';
        pickMode('clean');
        paintChosen();
        status.className = 'status';
        status.textContent = '';
        paintStart();
      }

      async function pickFromGallery() {
        if (model.working || model.uploading) return;
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose a clip', mediaType: 'video'});
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          return;
        }
        if (!job) return;
        takeClip({role: 'source_video', source: 'job_artifact', id: job.job_id, ordinal: 0},
          'Gallery clip');
      }

      async function pickFromVideos() {
        if (model.working || model.uploading) return;
        let video = null;
        try {
          video = await ui.pickVideo({title: 'Choose a clip'});
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          return;
        }
        if (!video) return;
        takeClip({role: 'source_video', source: 'video_library', id: video.video_id},
          video.display_name || 'Videos clip');
      }

      async function chooseFile() {
        const file = await ui.chooseFile(ACCEPT);
        if (file) await takeFile(file);
      }

      async function takeFile(file) {
        if (model.working || model.uploading) return;
        const kind = kindOf(file);
        if (!kind) {
          ui.toast('That file is not a sound or a video (' +
            (file.type || suffixOf(file) || 'no type') + ').');
          return;
        }
        if (Number(file.size || 0) > MAX_BYTES) {
          ui.toast('That file is too large. It may be 2 GB at most.');
          return;
        }
        model.uploading = true;
        paintStart();
        status.className = 'status';
        status.textContent = 'Keeping the file on this Mac…';
        try {
          const job = await StudioMac.api.upload(
            '/api/jobs/clean-voice/input?name=' + encodeURIComponent(file.name || ''),
            file,
            {'Content-Type': file.type || 'application/octet-stream'}
          );
          model.input = {
            role: kind === 'video' ? 'source_video' : 'audio',
            source: 'upload',
            id: job.job_id,
            ordinal: 0
          };
          model.name = file.name || (kind === 'video' ? 'Video' : 'Sound');
          model.inputKind = kind;
          model.mode = 'clean';
          model.words = '';
          model.wordsUrl = '';
          pickMode('clean');
          paintChosen();
          status.textContent = '';
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          status.className = 'status status--error';
          status.textContent = StudioMac.api.messageOf(err);
        } finally {
          model.uploading = false;
          paintStart();
        }
      }

      drop.addEventListener('click', () => chooseFile());
      drop.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        chooseFile();
      });
      ['dragenter', 'dragover'].forEach((name) => {
        drop.addEventListener(name, (event) => {
          event.preventDefault();
          drop.classList.add('is-over');
        });
      });
      ['dragleave', 'drop'].forEach((name) => {
        drop.addEventListener(name, (event) => {
          event.preventDefault();
          drop.classList.remove('is-over');
        });
      });
      drop.addEventListener('drop', (event) => {
        const files = event.dataTransfer && event.dataTransfer.files;
        if (files && files.length) takeFile(files[0]);
      });

      async function run() {
        if (!model.input || model.working) return;
        const words = model.mode === 'words';
        const spec = words ? wordsConnector(model.inputKind) : voiceConnector();
        const engine = words ? wordsEngineOf(spec) : engineOf(spec);
        if (!spec || !engine) {
          status.className = 'status status--error';
          status.textContent = words
            ? ('The service that writes words down is not ready on ' +
                StudioMac.wording.this() + '.')
            : (model.reason ||
                ('Clean voice is not ready on ' + StudioMac.wording.this() + ' yet.'));
          return;
        }
        /* The words leave this Mac: the operator says so every time. */
        let consent = false;
        if (words && ui.needsConsent(spec)) {
          /* No capability: its formula is a reservation, not a price;
             the service's words about sound are the price. */
          const agreed = await ui.confirmOffBox(spec, {
            subject: 'sound'
          });
          if (!agreed) return;
          consent = true;
        }
        const ranVideo = model.inputKind === 'video';
        const ranMode = words ? 'words'
          : (model.mode === 'sound' && !ranVideo ? 'clean' : model.mode);
        model.working = true;
        paintStart();
        status.className = 'status';
        status.textContent = ranMode === 'sound' ? 'Pulling out the sound…' :
          (ranMode === 'words' ? 'Writing the words down…' :
            (ranMode === 'speakers' ? 'Finding who is talking…' :
              'Cleaning the voice…'));
        ui.clear(results);
        model.words = '';
        model.wordsUrl = '';
        try {
          const job = await StudioMac.api.post('/api/jobs', {
            tool_id: TOOL_ID,
            connector_id: spec.id,
            capability: words ? WORDS_CAPABILITY : CAPABILITY,
            prompt: '',
            engine_id: engine,
            inputs: [model.input],
            voice_mode: ranMode,
            offbox_consent: consent
          });
          const finished = await ui.pollJob(job.job_id, {
            interval: 3000,
            onLost: (err) => StudioMac.router.reportError(err)
          });
          if (model.stopped) return;
          if (finished && finished.state === 'completed') {
            if (ranMode === 'words') {
              model.words = String(finished.text || '');
              model.wordsUrl = wordsUrlOf(finished);
              status.className = 'status';
              status.textContent = 'The words are ready.';
            } else {
              model.results = resultsOf(finished, ranVideo, ranMode);
              status.className = 'status';
              status.textContent = model.results.length === 1
                ? 'The sound is ready.' : 'The sounds are ready.';
            }
            state.setHandoff({intent: 'open-job', jobId: finished.job_id});
          } else if (finished && finished.state === 'cancelled') {
            status.className = 'status';
            status.textContent = 'The work was stopped.';
          } else {
            status.className = 'status status--error';
            status.textContent = (finished && finished.error && finished.error.message)
              ? finished.error.message
              : (ranMode === 'words'
                ? 'The words could not be written down.'
                : 'The voice could not be cleaned.');
          }
          paintResults();
        } catch (err) {
          status.className = 'status status--error';
          status.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          model.working = false;
          if (!model.stopped) paintStart();
        }
      }

      /* The file of the words, when the job made one. */
      function wordsUrlOf(job) {
        const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
        const found = artifacts.filter((item) => item &&
          (item.media_type === 'text' || item.mime_type === 'text/plain'))[0];
        return found ? String(found.url || '') : '';
      }

      function resultsOf(job, wasVideo, ranMode) {
        const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
        const sounds = artifacts.filter((artifact) => artifact && artifact.url);
        if (ranMode === 'speakers') {
          return sounds.map((artifact, index) => {
            const background = index === sounds.length - 1;
            return {
              name: background ? 'What was removed' : ('Person ' + (index + 1)),
              url: artifact.url,
              file: background ? 'background.wav' : ('person-' + (index + 1) + '.wav')
            };
          });
        }
        const voiceName = ranMode === 'tight' ? 'The voice, no pauses' : 'The voice';
        const names = wasVideo
          ? (ranMode === 'sound'
            ? ['The sound from the video']
            : ['The sound from the video', voiceName, 'What was removed'])
          : [voiceName, 'What was removed'];
        const files = wasVideo
          ? (ranMode === 'sound'
            ? ['sound.wav'] : ['sound.wav', 'voice.wav', 'background.wav'])
          : ['voice.wav', 'background.wav'];
        return sounds.map((artifact, index) => ({
          name: names[index] || 'Sound',
          url: artifact.url,
          file: files[index] || 'sound.wav'
        }));
      }

      function paintResults() {
        ui.clear(results);
        if (model.mode === 'words') {
          paintWords();
          return;
        }
        if (!model.results.length) return;
        results.appendChild(ui.el('h3', 'section-title', 'What came out'));
        model.results.forEach((item) => {
          const box = ui.el('div', 'voice-result');
          box.appendChild(ui.el('h3', 'voice-result-title', item.name));
          const player = ui.el('audio', 'preview-audio');
          player.controls = true;
          player.preload = 'metadata';
          player.setAttribute('data-testid', 'clean-voice-audio-player');
          player.src = item.url;
          box.appendChild(player);
          const download = ui.el('a', 'ds-btn ds-btn--secondary', 'Download');
          download.href = item.url;
          download.setAttribute('download', item.file);
          download.setAttribute('data-testid', 'clean-voice-download');
          box.appendChild(download);
          /* The same sound with its dead space cut out, ready to use. */
          const tight = ui.el('a', 'ds-btn ds-btn--secondary', 'Download, no pauses');
          tight.href = item.url + '/no-pauses';
          tight.setAttribute('download', String(item.file).replace(/\.wav$/, '') + '-no-pauses.wav');
          tight.setAttribute('data-testid', 'clean-voice-download-no-pauses');
          box.appendChild(tight);
          results.appendChild(box);
        });
      }

      /* The words of the job, as text: they may be copied, and they may
         be kept as a file. */
      function paintWords() {
        if (!model.words) return;
        results.appendChild(ui.el('h3', 'section-title', 'The words'));
        const box = ui.el('textarea', 'textarea');
        box.rows = 10;
        box.readOnly = true;
        box.value = model.words;
        box.setAttribute('aria-label', 'The words of the sound');
        box.setAttribute('data-testid', 'clean-voice-words');
        model.wordsBox = box;
        results.appendChild(box);
        const row = ui.el('div', 'row');
        const copy = ui.button('ds-btn ds-btn--secondary', 'Copy words',
          () => copyWords(), {icon: 'copy'});
        copy.setAttribute('data-testid', 'clean-voice-words-copy');
        row.appendChild(copy);
        if (model.wordsUrl) {
          const download = ui.el('a', 'ds-btn ds-btn--secondary', 'Download .txt');
          download.href = model.wordsUrl;
          download.setAttribute('download', 'words.txt');
          download.setAttribute('data-testid', 'clean-voice-words-download');
          row.appendChild(download);
        }
        results.appendChild(row);
      }

      async function copyWords() {
        const copied = await ui.copyText(model.words, model.wordsBox);
        status.className = 'status' + (copied ? ' status--ok' : '');
        status.textContent = copied
          ? 'The words are copied.'
          : 'Copy was blocked. Select and copy the words below.';
      }

      return {destroy: function () { model.stopped = true; }};
    }
  };
})(window);
