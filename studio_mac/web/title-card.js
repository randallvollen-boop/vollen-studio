/* Studio Mac — a title card: the screen.

   A title card is a small program that draws on a canvas. The chat service
   writes it, it plays in a frame that has no way out, and this Mac turns its
   pictures into a clip that sits in the Gallery like any other.

   The screen has four parts. The engine card says which chat service writes
   the card, and Change opens the options the Advisor uses, because it is the
   same service and the same choice. The box of words says what the card
   should be, and the four ideas fill it. The shape says whether the card is
   wide or tall. Then the card is written, remixed, and made into a clip. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;

  /* The route of this screen, and the page of the guide that explains it. */
  const ROUTE = '#title-card';
  const GUIDE_PAGE = 'title-card';

  /* The two shapes of a card. The pixels are the ones the server takes, and
     the frame draws at them. */
  const SHAPES = [
    {id: 'landscape', label: '16:9', width: 1280, height: 720},
    {id: 'portrait', label: '9:16', width: 1080, height: 1920}
  ];

  /* The four ideas. Each one fills the box with words that start a card off,
     so that the operator may write from there. */
  const IDEAS = [
    {
      id: 'title',
      label: 'Title',
      words: 'A title card that names the film in one line, fading in on a dark background.'
    },
    {
      id: 'logo',
      label: 'Logo reveal',
      words: 'A logo reveal: the mark draws itself in the middle of the card, then settles.'
    },
    {
      id: 'chart',
      label: 'Simple chart',
      words: 'A simple chart: three bars that grow one after the other, with their numbers beside them.'
    },
    {
      id: 'end',
      label: 'End card',
      words: 'An end card: a thank you line, with a small mark in the corner.'
    }
  ];

  /* The service that writes the card is the one the Advisor uses: the same
     provider and the same model. */
  const WRITER = 'advisor';

  /* The custom service: the chat service of the operator, with an address
     of its own. It may be at home, on the tailnet, or somewhere else. */
  const CUSTOM_PROVIDER = 'custom';

  /* The clip is made on this Mac, with ffmpeg. */
  const CONNECTOR_ID = 'local_ffmpeg';
  const CAPABILITY = 'title_card';
  const ENGINE_ID = 'ffmpeg';
  const TOOL_ID = 'title-card';
  const FRAMES_FPS = 30;

  function shapeOf(id) {
    const found = SHAPES.filter((item) => item.id === id)[0];
    return found || SHAPES[0];
  }

  function ideaOf(id) {
    const found = IDEAS.filter((item) => item.id === id)[0];
    return found || null;
  }

  /* The name of one picture of a card. The order is in the name, so that the
     server may put them back in the order they were drawn.

     The name is the one the server asks for: frame_00001.png and the like,
     five digits and an underscore. The first picture is frame_00001.png, so
     that the numbers run on from one without a gap. */
  function frameName(index) {
    const number = String(index + 1);
    return 'frame_' + ('00000' + number).slice(-5) + '.png';
  }

  /* The bytes of some text, as the server reads them. */
  function utf8(text) {
    const value = String(text === undefined || text === null ? '' : text);
    const bytes = [];
    for (let index = 0; index < value.length; index += 1) {
      const code = value.charCodeAt(index);
      if (code < 0x80) {
        bytes.push(code);
      } else if (code < 0x800) {
        bytes.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
      } else {
        bytes.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
      }
    }
    return new Uint8Array(bytes);
  }

  /* The body of a multipart request: the pictures of the card, and the three
     numbers that say how big they are. The body is made here, so that the
     screen needs nothing of the browser but the bytes. */
  function multipartBody(parts) {
    const boundary = 'studio-title-card-' + Date.now().toString(36);
    const pieces = [];
    parts.forEach((part) => {
      pieces.push(utf8('--' + boundary + '\r\n' +
        'Content-Disposition: form-data; name="' + part.name + '"\r\n\r\n'));
      pieces.push(part.bytes);
      pieces.push(utf8('\r\n'));
    });
    pieces.push(utf8('--' + boundary + '--\r\n'));
    let length = 0;
    pieces.forEach((piece) => { length += piece.length; });
    const body = new Uint8Array(length);
    let at = 0;
    pieces.forEach((piece) => { body.set(piece, at); at += piece.length; });
    return {body: body, contentType: 'multipart/form-data; boundary=' + boundary};
  }

  /* The little that the screen gives to the tests and to other screens. */
  StudioMac.titleCard = {
    shapes: SHAPES,
    ideas: IDEAS,
    shapeOf: shapeOf,
    ideaOf: ideaOf,
    multipartBody: multipartBody,
    frameName: frameName
  };

  /* ---- the screen ------------------------------------------------------- */

  StudioMac.screens[ROUTE] = {
    title: 'Title card',

    mount: function (root) {
      const model = {
        shape: 'landscape',
        description: '',
        code: '',
        duration: 0,
        provider: '',
        writerModel: '',
        frame: null,
        jobId: '',
        working: false,
        agreed: false,
        stopped: false
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'title-card');

      /* The head of the screen: the name of it, and the way into the page of
         the guide that explains it. */
      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      const heading = ui.el('h1', 'screen-title', 'Title card');
      heading.setAttribute('data-testid', 'title-card-title');
      titleBox.appendChild(heading);
      titleBox.appendChild(ui.el('p', 'screen-subtitle',
        'A short card that writes itself, then becomes a clip.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton(GUIDE_PAGE));
      screen.appendChild(header);

      /* The engine card: which chat service writes the card. Change opens
         the same options the Advisor uses. */
      const options = ui.optionsPanel({
        title: 'Title card options',
        testid: 'title-card-options',
        closeTestid: 'title-card-options-close',
        paint: (host) => paintEngines(host)
      });
      const engineCard = ui.engineCard({
        testid: 'title-card-engine',
        name: 'The chat service',
        where: '',
        onChange: () => options.open(),
        changeTestid: 'title-card-engine-change'
      });
      /* The screen keeps its own name on the card, for the rule of its own
         that places the Change button. */
      engineCard.root.classList.add('title-card-engine');
      screen.appendChild(engineCard.root);

      /* The name of the service that writes the card, as the Mac names it.
         The engine card shows it, and the sheet that asks for the words
         says it too. */
      let engineName = '';

      /* What the card should say. */
      const wordsField = ui.el('label', 'field');
      wordsField.appendChild(ui.el('span', 'field-label', 'What should the card say?'));
      const words = ui.el('textarea', 'textarea');
      words.rows = 3;
      words.maxLength = 1500;
      words.placeholder = 'For example: a quiet title card for a short film';
      words.setAttribute('data-testid', 'title-card-words');
      wordsField.appendChild(words);
      screen.appendChild(wordsField);

      /* The four ideas: each one fills the box with words that start a card
         off. */
      const ideas = ui.el('div', 'chips title-card-ideas');
      IDEAS.forEach((idea) => {
        const chip = ui.button('chip', idea.label, () => {
          words.value = idea.words;
          words.dispatchEvent({type: 'input', target: words});
        }, {testid: 'title-card-idea-' + idea.id});
        ideas.appendChild(chip);
      });
      screen.appendChild(ideas);

      /* The shape of the card: wide or tall. */
      const shapeRow = ui.el('div', 'title-card-shape');
      shapeRow.setAttribute('role', 'group');
      shapeRow.setAttribute('aria-label', 'The shape of the card');
      shapeRow.setAttribute('data-testid', 'title-card-shape');
      const shapeButtons = [];
      SHAPES.forEach((item) => {
        const button = ui.button('ds-btn ds-btn--secondary', item.label, () => {
          if (model.shape === item.id) return;
          model.shape = item.id;
          paintShape();
          /* The card is drawn at the shape it was written for, so a card
             that is already there is put away: it has to be written again. */
          if (model.code) {
            forgetCard();
            say('The shape changed. Write the card again.');
          }
        }, {testid: 'title-card-shape-' + item.id});
        shapeButtons.push({id: item.id, button: button});
        shapeRow.appendChild(button);
      });
      screen.appendChild(shapeRow);

      /* The card is written from the words of the operator. */
      const writeButton = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Write it',
        () => write(), {icon: 'card', testid: 'title-card-write'});
      screen.appendChild(writeButton);

      /* The card plays here, in a frame that has no way out. */
      const stage = ui.el('div', 'title-card-stage');
      stage.setAttribute('data-testid', 'title-card-stage');
      screen.appendChild(stage);

      /* A remix: the same card, with one change in it. */
      const remixField = ui.el('label', 'field');
      remixField.appendChild(ui.el('span', 'field-label', 'What should change?'));
      const remixWords = ui.el('input', 'input');
      remixWords.type = 'text';
      remixWords.maxLength = 1000;
      remixWords.placeholder = 'For example: make the words bigger';
      remixWords.setAttribute('data-testid', 'title-card-remix-words');
      remixField.appendChild(remixWords);
      screen.appendChild(remixField);

      const remixButton = ui.button('ds-btn ds-btn--secondary ds-btn--block', 'Remix',
        () => remix(), {icon: 'refresh', testid: 'title-card-remix'});
      screen.appendChild(remixButton);

      /* The clip: the pictures of the card, made into a clip on this Mac. */
      const makeButton = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Make the video',
        () => make(), {icon: 'clapper', testid: 'title-card-make'});
      screen.appendChild(makeButton);

      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      status.setAttribute('data-testid', 'title-card-status');
      screen.appendChild(status);

      const result = ui.el('div', 'title-card-result');
      result.setAttribute('data-testid', 'title-card-result');
      screen.appendChild(result);

      root.appendChild(screen);
      paintShape();
      paintEngine();

      /* The words of the screen, in plain words. */
      function say(text, wrong) {
        status.className = wrong ? 'status status--error' : 'status';
        status.textContent = text || '';
      }

      function paintButtons() {
        writeButton.disabled = model.working;
        remixButton.disabled = model.working;
        makeButton.disabled = model.working;
      }

      function paintShape() {
        shapeButtons.forEach((entry) => {
          if (entry.id === model.shape) entry.button.classList.add('is-on');
          else entry.button.classList.remove('is-on');
        });
      }

      /* The engine card: the chat service that writes the card, where it
         runs and what it costs. The names come from the Mac, so that this
         page carries no name of its own.

         The name is the short one the Mac gives, so that it says the
         plain name and not the name with "(cloud)": the line under it says where the
         service runs. The line says nothing of the model, for the model is
         chosen in the options of the writer. */
      async function paintEngine() {
        try {
          const answer = await ui.advisor.options();
          if (model.stopped) return;
          const now = (answer && answer.in_effect && answer.in_effect[WRITER]) || {};
          const providers = (answer && answer.providers) || [];
          model.providers = providers;
          const found = providers.filter((item) => item && item.id === now.provider)[0];
          engineName = found
            ? (found.short || found.label || found.id)
            : 'The chat service';
          engineCard.set(engineName, whereOf(answer, found));
        } catch (err) {
          engineName = 'The chat service';
          engineCard.set(engineName, 'The service could not be read.');
        }
      }

      /* Where the writer runs, and what it costs. A cloud service uses the
         key of the operator. The custom service at home, on the tailnet
         or on this Mac, is free and keeps the words in the house. Any
         other service takes the words, and the card says so. */
      function whereOf(answer, found) {
        if (!found) return 'Your words go to this service, and nowhere else.';
        if (found.id === CUSTOM_PROVIDER) {
          const home = !!(answer && answer.agent && answer.agent.custom_local);
          return home
            ? 'At home · Free'
            : 'Your words go to this service, and nowhere else.';
        }
        return 'Cloud · uses your key';
      }

      /* The options of the writer: the providers of the Advisor, and the
         models of the one that is chosen. */
      async function paintEngines(host) {
        const answer = await ui.advisor.options();
        if (model.stopped) return;
        const providers = ((answer && answer.providers) || []).filter((item) => item && item.available);
        const now = (answer && answer.in_effect && answer.in_effect[WRITER]) || {};

        const providerGroup = ui.el('div', 'settings-group');
        providerGroup.appendChild(ui.el('div', 'settings-group-title', 'Provider'));
        const providerChips = ui.el('div', 'chips');
        providers.forEach((item) => {
          const chip = ui.button('chip', item.label || item.id, () => {
            if (item.id === now.provider) return;
            const choices = Array.isArray(item.models) ? item.models : [];
            saveWriter(item.id, choices.length ? choices[0].id : (now.model || ''));
          });
          chip.setAttribute('data-testid', 'title-card-provider-' + item.id);
          if (item.id === now.provider) chip.classList.add('is-on');
          providerChips.appendChild(chip);
        });
        providerGroup.appendChild(providerChips);
        host.appendChild(providerGroup);

        const chosen = providers.filter((item) => item.id === now.provider)[0];
        const models = chosen && Array.isArray(chosen.models) ? chosen.models : [];
        if (models.length > 1) {
          const modelGroup = ui.el('div', 'settings-group');
          modelGroup.appendChild(ui.el('div', 'settings-group-title', 'Model'));
          const modelChips = ui.el('div', 'chips');
          models.forEach((item) => {
            const chip = ui.button('chip', item.label || item.id, () => {
              if (item.id === now.model) return;
              saveWriter(chosen.id, item.id);
            });
            chip.setAttribute('data-testid', 'title-card-model-' + item.id);
            if (item.id === now.model) chip.classList.add('is-on');
            modelChips.appendChild(chip);
          });
          modelGroup.appendChild(modelChips);
          host.appendChild(modelGroup);
        }
        host.appendChild(ui.el('p', 'field-hint',
          'This is the service the Advisor uses. Settings > Advisor holds the same choice.'));
      }

      /* The choice is saved in the same place the Advisor keeps it. */
      async function saveWriter(provider, modelId) {
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            advisor: {provider: provider, model: modelId}
          });
          if (StudioMac.state && typeof StudioMac.state.setPreferences === 'function') {
            StudioMac.state.setPreferences(answer);
          }
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
        }
        options.refresh();
        paintEngine();
      }

      /* The words leave this Mac, so the operator is asked once. */
      async function askToSend(description) {
        if (model.agreed) return true;
        const agreed = await ui.confirmEgress({
          label: engineName || 'The chat service',
          lead: 'Your words',
          extra: 'The words of the card: ' + description,
          privacy: 'The words you type go to that service, and nowhere else.',
          cost: 'No extra cost',
          subject: 'description',
          confirmLabel: 'Send the words'
        });
        if (agreed) model.agreed = true;
        return agreed;
      }

      /* The name of the service that wrote the card, as the Mac names it. */
      function writerName() {
        const list = model.providers || [];
        const found = list.filter((item) => item && item.id === model.provider)[0];
        if (found) return found.label || found.id;
        return model.provider || 'the chat service';
      }

      /* The card is written, and it plays at once. */
      async function write() {
        const description = String(words.value || '').trim();
        if (!description) {
          say('Say what the card should be first.', true);
          return;
        }
        if (model.working) return;
        model.working = true;
        paintButtons();
        say('Writing the card…');
        try {
          const agreed = await askToSend(description);
          if (!agreed) {
            say('');
            return;
          }
          const answer = await StudioMac.api.post('/api/title-card/write', {
            description: description,
            previous_code: null,
            change: null,
            shape: model.shape,
            offbox_consent: true
          });
          if (model.stopped) return;
          model.description = description;
          model.code = String(answer.code || '');
          model.duration = Number(answer.duration) || 0;
          model.provider = String(answer.provider || '');
          model.writerModel = String(answer.model || '');
          showCode(model.code);
          say('The card is ready, written by ' + writerName() +
            '. Make the video when it looks right.');
        } catch (err) {
          say(StudioMac.api.messageOf(err), true);
        } finally {
          model.working = false;
          paintButtons();
        }
      }

      /* The card again, with one change in it. */
      async function remix() {
        const change = String(remixWords.value || '').trim();
        if (!change) {
          say('Say what should change first.', true);
          return;
        }
        if (!model.code) {
          say('Write the card first, then change it.', true);
          return;
        }
        if (model.working) return;
        model.working = true;
        paintButtons();
        say('Writing the card again…');
        try {
          const answer = await StudioMac.api.post('/api/title-card/write', {
            description: model.description || String(words.value || '').trim(),
            previous_code: model.code,
            change: change,
            shape: model.shape,
            offbox_consent: true
          });
          if (model.stopped) return;
          model.code = String(answer.code || '');
          model.duration = Number(answer.duration) || 0;
          model.provider = String(answer.provider || '');
          model.writerModel = String(answer.model || '');
          remixWords.value = '';
          showCode(model.code);
          say('The card is ready, written by ' + writerName() +
            '. Make the video when it looks right.');
        } catch (err) {
          say(StudioMac.api.messageOf(err), true);
        } finally {
          model.working = false;
          paintButtons();
        }
      }

      /* The new code goes into the frame, and the frame plays it. */
      function showCode(code) {
        const shape = shapeOf(model.shape);
        if (model.frame) {
          model.frame.destroy();
          model.frame = null;
        }
        ui.clear(stage);
        ui.clear(result);
        model.frame = StudioMac.titleCardFrame.mount(stage, {
          code: code,
          width: shape.width,
          height: shape.height,
          onError: (text) => say(text, true)
        });
        /* The frame draws at the full size of the card, and the pictures it
           sends back are that size too. On the screen the frame is as wide
           as the box it stands in, so that a phone may see it. */
        const frame = model.frame && model.frame.frame;
        if (frame) {
          frame.style.width = '100%';
          frame.style.height = 'auto';
          frame.style.aspectRatio = shape.width + ' / ' + shape.height;
        }
      }

      /* The card is put away: the frame is closed and the code is gone. */
      function forgetCard() {
        if (model.frame) {
          model.frame.destroy();
          model.frame = null;
        }
        ui.clear(stage);
        model.code = '';
        model.duration = 0;
      }

      /* The clip: the pictures of the card, made into a clip on this Mac. */
      async function make() {
        if (!model.code || !model.frame) {
          say('Write the card first.', true);
          return;
        }
        if (model.working) return;
        model.working = true;
        paintButtons();
        try {
          say('Drawing the pictures…');
          const pictures = await model.frame.render();
          say('Sending the pictures to this Mac…');
          const files = (pictures || []).map((bytes, index) => ({
            name: frameName(index),
            bytes: bytes
          }));
          if (!files.length) {
            say('The card drew no pictures.', true);
            return;
          }
          const zip = StudioMac.titleCardFrame.zipStore(files);
          const shape = shapeOf(model.shape);
          const body = multipartBody([
            {name: 'frames', bytes: zip},
            {name: 'width', bytes: utf8(String(shape.width))},
            {name: 'height', bytes: utf8(String(shape.height))},
            {name: 'fps', bytes: utf8(String(FRAMES_FPS))}
          ]);
          const kept = await StudioMac.api.upload('/api/title-card/frames', body.body, {
            'Content-Type': body.contentType
          });
          say('Making the clip…');
          const job = await StudioMac.api.post('/api/jobs', {
            tool_id: TOOL_ID,
            connector_id: CONNECTOR_ID,
            capability: CAPABILITY,
            engine_id: ENGINE_ID,
            prompt: '',
            inputs: [{
              role: (kept && kept.role) || 'source_video',
              source: 'upload',
              id: kept.job_id,
              ordinal: 0
            }]
          });
          const finished = await ui.pollJob(job.job_id, {
            interval: 2000,
            onLost: (err) => StudioMac.router.reportError(err)
          });
          if (model.stopped) return;
          if (finished && finished.state === 'completed') {
            model.jobId = finished.job_id;
            say('The clip is ready.');
            showResult(finished);
          } else if (finished && finished.state === 'cancelled') {
            say('The work was stopped.');
          } else {
            say((finished && finished.error && finished.error.message) ||
              'The clip could not be made.', true);
          }
        } catch (err) {
          say(StudioMac.api.messageOf(err), true);
        } finally {
          model.working = false;
          paintButtons();
        }
      }

      /* The clip, and the way into the Gallery. */
      function showResult(job) {
        ui.clear(result);
        const artifacts = (job && Array.isArray(job.artifacts)) ? job.artifacts : [];
        const clip = artifacts.filter((item) => item &&
          (item.media_type === 'video' || item.mime_type === 'video/mp4'))[0];
        if (!clip) {
          say('The clip is in the Gallery.', true);
          return;
        }
        const video = ui.el('video', 'title-card-clip');
        video.controls = true;
        video.setAttribute('data-testid', 'title-card-clip');
        video.src = clip.url ||
          StudioMac.api.artifactUrl(job.job_id, clip.artifact_id, false);
        result.appendChild(video);
        result.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--block',
          'Open in Gallery', () => StudioMac.router.go('#gallery'),
          {icon: 'image', testid: 'title-card-open-gallery'}));
      }

      return {
        /* The card, as it is now: used by the tests and by other screens. */
        model: model,
        write: write,
        remix: remix,
        make: make,
        stop: function () { model.stopped = true; }
      };
    }
  };
})(window);
