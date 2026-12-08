/* Studio Mac — Frame from a video: one frame of a clip, kept as a picture.

   The clip never leaves this Mac: the frame is drawn on a canvas in the
   browser, and only the picture is imported into the gallery. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;

  /* The length of one frame, for a clip that does not say how fast it
     runs: thirty frames a second. */
  const DEFAULT_FRAME_S = 1 / 30;

  StudioMac.screens['#frame'] = {
    title: 'Frame from a video',

    /* What this screen is: it takes a frame out of a clip. The work is
       done here in the page - the clip is drawn on a canvas of this
       browser - so the screen says that it runs in the browser.

       The FFmpeg service publishes a frame capability of its own. That
       one is not this screen: this screen never asks a service to do
       anything, and the clip never leaves this Mac. */
    contract: {
      browser: true,
      variants: [
        {capability: 'frame'}
      ]
    },

    mount: function (root) {
      const model = {
        job: null,
        artifact: null,
        /* Where the clip is: a clip of the gallery, a clip of the Videos
           library, or a file of this device. */
        url: '',
        objectUrl: '',
        video: null,
        scrub: null,
        /* The length of one frame of the clip. */
        frameS: DEFAULT_FRAME_S,
        /* Whether the clip has said how long it is and how big it is. */
        ready: false,
        stopped: false
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'frame');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Frame from a video'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle',
        'Stop on the frame you want and save it to the gallery.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('photo-tools'));
      screen.appendChild(header);

      const pickerRow = ui.sourcePicker({
        kind: 'video',
        testid: 'frame',
        onGallery: () => chooseGalleryClip(),
        onLibrary: () => chooseLibraryClip(),
        onUpload: () => uploadClip()
      });
      screen.appendChild(pickerRow);

      /* The clip, and the slider that moves through it. */
      const stage = ui.el('div', 'frame-stage');
      screen.appendChild(stage);

      /* Where the clip stands, and which frame that is. */
      const time = ui.el('div', 'field-hint');
      time.setAttribute('data-testid', 'frame-time');
      time.textContent = '0.000 s · frame 0';
      screen.appendChild(time);

      /* The buttons that step through the clip: a frame at a time, or a
         second at a time, and the two ends of the clip. */
      const steps = ui.el('div', 'frame-steps');
      screen.appendChild(steps);

      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      screen.appendChild(status);

      const save = ui.button('ds-btn ds-btn--primary ds-btn--block',
        'Save this frame', () => saveFrame(), {icon: 'download'});
      save.setAttribute('data-testid', 'frame-save');
      save.disabled = true;
      screen.appendChild(save);

      root.appendChild(screen);

      /* The buttons that move to a neighbouring frame. They are in the
         order the operator reads them: back, forward, and the two ends
         of the clip. */
      [
        {label: '−1 s', testid: 'frame-back-second', action: () => stepBy(-1)},
        {label: '−1 frame', testid: 'frame-back', action: () => stepBy(-model.frameS)},
        {label: '+1 frame', testid: 'frame-forward', action: () => stepBy(model.frameS)},
        {label: '+1 s', testid: 'frame-forward-second', action: () => stepBy(1)},
        {label: 'First', testid: 'frame-first', action: () => seekTo(0)},
        {
          label: 'Last',
          testid: 'frame-last',
          action: () => seekTo(duration() - model.frameS)
        }
      ].forEach((item) => {
        const node = ui.button('ds-btn ds-btn--secondary', item.label, () => {
          if (!model.ready) return;
          item.action();
        });
        node.setAttribute('data-testid', item.testid);
        steps.appendChild(node);
      });

      /* The length of the clip, in seconds. */
      function duration() {
        const value = Number(model.video && model.video.duration);
        return isFinite(value) && value > 0 ? value : 0;
      }

      /* The clip and the slider, built for the clip that is on now. The
         stage is built from scratch every time: a new clip is a new
         video. */
      function paintStage() {
        /* The clip that was on before is let go: it does not play on
           under the new one. */
        if (model.video) model.video.pause();
        ui.clear(stage);
        model.video = null;
        model.scrub = null;
        if (!model.url) {
          stage.appendChild(ui.emptyState('Choose a clip to take a frame from.'));
          return;
        }
        const video = ui.el('video');
        video.setAttribute('data-testid', 'frame-video');
        video.setAttribute('playsinline', 'playsinline');
        video.muted = true;
        video.controls = true;
        video.preload = 'auto';
        video.addEventListener('loadedmetadata', onMetadata);
        video.addEventListener('error', onError);
        video.addEventListener('timeupdate', paintTime);
        video.addEventListener('seeked', paintTime);
        video.src = model.url;
        stage.appendChild(video);
        model.video = video;

        /* The slider is for the long moves: it is dragged to the place
           the operator wants, and the clip goes there. */
        const scrub = ui.el('input', 'frame-scrub');
        scrub.setAttribute('type', 'range');
        scrub.setAttribute('data-testid', 'frame-scrub');
        scrub.setAttribute('aria-label', 'Move through the clip');
        scrub.min = '0';
        scrub.max = '0';
        scrub.step = '0.001';
        scrub.value = '0';
        scrub.addEventListener('input', onScrub);
        stage.appendChild(scrub);
        model.scrub = scrub;
      }

      /* The clip has said how long it is and how big it is: the screen
         may be used now. */
      function onMetadata() {
        model.ready = true;
        save.disabled = false;
        if (model.scrub) model.scrub.max = String(duration());
        status.textContent =
          'The clip is ready. The frame you save is a new picture in the Gallery.';
        paintTime();
        measureFrameSeconds();
      }

      /* The clip cannot be played here. */
      function onError() {
        model.ready = false;
        save.disabled = true;
        status.textContent = 'This browser cannot play that clip.';
      }

      /* The slider was moved: the clip goes to that place. */
      function onScrub() {
        if (!model.video || !model.ready) return;
        model.video.pause();
        seekTo(Number(model.scrub.value));
      }

      /* Where the clip stands, and which frame that is. */
      function paintTime() {
        const video = model.video;
        if (!video) return;
        const seconds = Number(video.currentTime) || 0;
        const frame = Math.round(seconds / model.frameS);
        time.textContent = seconds.toFixed(3) + ' s · frame ' + frame;
        /* The slider is not moved under the hand of the operator. */
        if (model.scrub && document.activeElement !== model.scrub) {
          model.scrub.value = String(seconds);
        }
      }

      /* Move to another place in the clip. The clip is held still
         first: the operator is looking for one frame. */
      function seekTo(where) {
        const video = model.video;
        if (!video) return;
        video.pause();
        const wanted = Math.min(Math.max(0, where), duration());
        try {
          video.currentTime = wanted;
        } catch (err) {
          /* the clip may not be ready to be moved yet */
        }
        paintTime();
      }

      /* One step of the clip: a frame, or a second. */
      function stepBy(seconds) {
        const video = model.video;
        if (!video) return;
        seekTo(Number(video.currentTime) + seconds);
      }

      /* How long one frame lasts. The browser says the time of every
         frame it shows, and the gap between two of them is the length
         of one frame. The clip plays for a moment, muted, to be
         measured; a clip that will not play is measured as thirty
         frames a second. */
      function measureFrameSeconds() {
        const video = model.video;
        if (!video) return;
        if (typeof video.requestVideoFrameCallback !== 'function') {
          model.frameS = DEFAULT_FRAME_S;
          paintTime();
          return;
        }
        const was = Number(video.currentTime) || 0;
        let first = null;
        let done = false;
        let timer = null;
        const finish = (value) => {
          if (done) return;
          done = true;
          if (timer) {
            global.clearTimeout(timer);
            timer = null;
          }
          if (model.stopped) return;
          video.pause();
          model.frameS = value;
          try {
            video.currentTime = was;
          } catch (err) {
            /* the clip may not be ready to be moved yet */
          }
          paintTime();
        };
        /* A browser may skip a frame now and then, so several gaps are
           read and the shortest one is the length of a frame. */
        let shortest = Infinity;
        let seen = 0;
        const onFrame = (now, meta) => {
          if (first !== null) {
            const gap = meta.mediaTime - first;
            if (gap > 0.001 && gap < shortest) shortest = gap;
            seen += 1;
          }
          first = meta.mediaTime;
          if (seen >= 8) {
            finish(isFinite(shortest) ? shortest : DEFAULT_FRAME_S);
            return;
          }
          video.requestVideoFrameCallback(onFrame);
        };
        video.requestVideoFrameCallback(onFrame);
        const started = video.play();
        if (started && typeof started.catch === 'function') {
          started.catch(() => {
            /* a clip that may not play is measured the usual way */
          });
        }
        timer = global.setTimeout(
          () => finish(isFinite(shortest) ? shortest : DEFAULT_FRAME_S), 2000);
      }

      /* The arrow keys move one frame at a time, or one second when the
         shift key is held. */
      function onKeyDown(event) {
        if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
        const target = event.target;
        const tag = (target && target.tagName) || '';
        /* A box that is being typed in keeps its own arrow keys. */
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
        if (target && target.isContentEditable) return;
        if (!model.ready) return;
        event.preventDefault();
        const back = event.key === 'ArrowLeft';
        const amount = event.shiftKey ? 1 : model.frameS;
        stepBy(back ? -amount : amount);
      }

      /* One clip of the gallery, chosen in the shared picker. */
      async function chooseGalleryClip() {
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose a clip', mediaType: 'video'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!job) return;
        model.job = job;
        model.artifact = job.artifacts[0];
        const url = model.artifact.url ||
          StudioMac.api.artifactUrl(job.job_id, model.artifact.artifact_id, false);
        openClip(url);
      }

      /* One clip of the Videos library: it is read where it lies. */
      async function chooseLibraryClip() {
        let clip = null;
        try {
          clip = await ui.pickVideo({title: 'Choose a clip'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!clip) return;
        openClip(clip.content_url || '');
      }

      /* A clip of this device. It is not sent anywhere: the browser
         reads the file where it is, and only the frame is saved. */
      async function uploadClip() {
        const file = await ui.chooseFile('video/*');
        if (!file) return;
        model.job = null;
        model.artifact = null;
        revokeClip();
        model.objectUrl = URL.createObjectURL(file);
        openClip(model.objectUrl);
      }

      /* The old file of this device is let go: the browser keeps it in
         memory as long as its address lives. */
      function revokeClip() {
        if (!model.objectUrl) return;
        URL.revokeObjectURL(model.objectUrl);
        model.objectUrl = '';
      }

      /* A clip is on the screen now. */
      function openClip(url) {
        if (!url) return;
        status.textContent = 'Reading the clip…';
        model.url = url;
        model.ready = false;
        model.frameS = DEFAULT_FRAME_S;
        save.disabled = true;
        paintStage();
      }

      /* The picture of the frame the clip stands on. The browser shows
         it when it has been sent to the place that was asked for. */
      function waitForFrame(video) {
        if (!video.seeking && video.readyState >= 2) return Promise.resolve();
        return new Promise((resolve) => {
          const done = () => {
            video.removeEventListener('seeked', done);
            video.removeEventListener('loadeddata', done);
            video.removeEventListener('canplay', done);
            video.removeEventListener('error', done);
            resolve();
          };
          video.addEventListener('seeked', done);
          video.addEventListener('loadeddata', done);
          video.addEventListener('canplay', done);
          video.addEventListener('error', done);
        });
      }

      /* A clip of another site cannot be read by this page: the canvas
         is marked, and the browser refuses to give the picture out. */
      function isSecurityError(err) {
        return Boolean(err) && err.name === 'SecurityError';
      }

      /* The frame that is on now, drawn on a canvas the size of the
         clip, and kept in the gallery. */
      async function saveFrame() {
        const video = model.video;
        if (!video || !model.ready) return;
        /* The clip the frame is taken from is the one of now: another
           clip picked while the frame is being drawn changes nothing. */
        const parentJobId = model.job ? model.job.job_id : null;
        save.disabled = true;
        status.textContent = 'Saving…';
        try {
          video.pause();
          await waitForFrame(video);
          const canvas = document.createElement('canvas');
          canvas.width = video.videoWidth || 1;
          canvas.height = video.videoHeight || 1;
          canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
          const blob = await ui.canvasToPng(canvas);
          /* The clip of the gallery keeps its name: the frame says which
             clip it was taken from, and a Private clip gives a Private
             frame. */
          await ui.importPicture(blob, 'frame', parentJobId);
          status.textContent = canvas.width + ' × ' + canvas.height;
          ui.toast('Saved to the gallery.');
        } catch (err) {
          const message = isSecurityError(err)
            ? 'This clip cannot be read here. Save it to Videos first, then try again.'
            : StudioMac.api.messageOf(err);
          status.textContent = message;
          ui.toast(message);
          StudioMac.router.reportError(err);
        } finally {
          save.disabled = !model.ready;
        }
      }

      paintStage();
      paintTime();
      global.addEventListener('keydown', onKeyDown);

      return {
        destroy: function () {
          model.stopped = true;
          if (model.video) model.video.pause();
          revokeClip();
          global.removeEventListener('keydown', onKeyDown);
        }
      };
    }
  };
})(window);
