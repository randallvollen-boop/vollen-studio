/* Studio Mac — the upscale screen.
   A picture is made bigger in this browser, or on a service that makes
   pictures bigger for itself. This file is the host the vendored
   upscaler (upscale-quick.js) talks to: the elements, the picture
   picker, the before/after view, the import path and the screen
   registry. It is also the row of the places: the page itself, and every
   ComfyUI that publishes the picture upscale. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;

  /* The capability of the in-browser upscaler: a picture made bigger in
     this page. The clip that is made bigger is the work of Edit video,
     not of this screen. */
  const CAPABILITY = 'browser_upscale';

  /* The capability of a service that makes a picture bigger: the work is
     done there, and not in this page. */
  const SERVER_CAPABILITY = 'image_upscale';

  /* The name of the place of the browser, on the row of the places. */
  const BROWSER_PLACE = 'browser';

  /* The artifact of every job the picker has offered, so the before/after
     view can point at the picture that was picked. */
  const artifacts = {};

  /* The services of a world: the ones the Mac publishes, or the ones a
     test gives instead of them. */
  function worldConnectors(world) {
    if (Array.isArray(world)) return world.filter(Boolean);
    const source = world || StudioMac.state;
    if (!source || typeof source.connectors !== 'function') return [];
    const list = source.connectors();
    return Array.isArray(list) ? list.filter(Boolean) : [];
  }

  /* The capability of one service: the one it publishes itself. */
  function capabilityOf(spec, capabilityId) {
    if (!spec || !Array.isArray(spec.capabilities)) return null;
    const found = spec.capabilities.filter((item) => item && item.id === capabilityId);
    return found.length ? found[0] : null;
  }

  /* The in-page upscalers of this Mac. The tools of the browser are not
     services: they are not on the row of the places. */
  function browserUpscalers(world) {
    return worldConnectors(world).filter((spec) => spec &&
      spec.kind === 'browser' && capabilityOf(spec, CAPABILITY));
  }

  /* The services that may make a picture bigger: on, set up, and
     publishing the picture upscale. The in-page tools are not services. */
  function eligibleServices(world) {
    return worldConnectors(world).filter((spec) => spec &&
      spec.kind !== 'browser' && spec.state === 'active' &&
      spec.configured === true && capabilityOf(spec, SERVER_CAPABILITY));
  }

  /* The services that may make a picture bigger: the Mac's own rules. */
  function services() {
    return StudioMac.state.eligible(SERVER_CAPABILITY);
  }

  /* The name of a place: the name of the service, and what it is. */
  function placeLabel(spec) {
    const name = String((spec && spec.label) || (spec && spec.id) || '');
    return name + ' · ComfyUI';
  }

  /* What this screen would offer right now: the engines of the
     in-browser upscaler, the two ways of making a picture bigger, and the
     engines of the services that make a picture bigger for themselves. */
  function offers(world) {
    const list = [];
    browserUpscalers(world).forEach((spec) => {
      const capability = capabilityOf(spec, CAPABILITY);
      const engines = capability && Array.isArray(capability.engines)
        ? capability.engines : [];
      engines.forEach((engine) => {
        list.push({
          screen: '#upscale',
          mode: 'upscale',
          choice: 'upscale',
          connectorId: spec.id,
          capability: CAPABILITY,
          engineId: engine ? engine.id : null,
          usable: Boolean(engine) && StudioMac.state.engineUsable(engine)
        });
      });
    });
    /* The services that make a picture bigger on their own. */
    const others = world ? eligibleServices(world) : services();
    others.forEach((spec) => {
      const capability = world ? capabilityOf(spec, SERVER_CAPABILITY)
        : StudioMac.state.capability(spec.id, SERVER_CAPABILITY);
      const engines = capability && Array.isArray(capability.engines)
        ? capability.engines : [];
      engines.forEach((engine) => {
        list.push({
          screen: '#upscale',
          mode: 'upscale',
          choice: 'upscale',
          connectorId: spec.id,
          capability: SERVER_CAPABILITY,
          engineId: engine ? engine.id : null,
          usable: Boolean(engine) && StudioMac.state.engineUsable(engine)
        });
      });
    });
    return list;
  }

  const host = {
    /* The reason the tool cannot run right now, when it cannot. */
    unavailable: null,

    /* The card of the screen is painted again when the tool of the page
       does something: the mode of the upscaler may have changed. */
    onAction: null,

    /* The engines this screen offers, and the in-page upscalers they
       belong to. */
    offers: offers,
    browserUpscalers: browserUpscalers,

    el: function (tag, className, text) {
      return ui.el(tag, className, text);
    },

    button: function (className, label, onClick, options) {
      return ui.button(className, label, function () {
        if (typeof onClick === 'function') onClick();
        if (typeof host.onAction === 'function') host.onAction();
      }, options);
    },

    /* The bytes of a picture the operator picked. */
    jobUrl: function (jobId) {
      const artifactId = artifacts[jobId];
      if (!artifactId) return '';
      return StudioMac.api.artifactUrl(jobId, artifactId, false);
    },

    openGallery: function () {
      StudioMac.router.go('#gallery');
    },

    /* The server's own message, when it has one. */
    detailOf: function (payload, fallback) {
      if (payload && typeof payload.message === 'string' && payload.message) return payload.message;
      if (payload && typeof payload.detail === 'string' && payload.detail) return payload.detail;
      return fallback;
    },

    /* The picture picker: the operator chooses a finished picture. */
    picker: function (options) {
      const opts = options || {};
      const node = ui.el('div', 'hub-uq-picker picker');
      if (host.unavailable && !opts.allowUnavailable) {
        /* The tool of the page is off: the screen has already said why
           once, and there is nothing to choose here. A service that makes
           pictures bigger is not off with it, and chooses anyway. */
        return {node: node, destroy: function () {}};
      }
      const open = ui.button('ds-btn ds-btn--secondary', opts.title || 'Choose a picture', async () => {
        let job = null;
        try {
          job = await ui.pickJob({title: opts.title || 'Choose a picture to enlarge'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        if (!job) return;
        const artifact = job.artifacts[0];
        artifacts[job.job_id] = artifact.artifact_id;
        if (typeof opts.onPick === 'function') opts.onPick(job);
      }, {testid: opts.testid || 'upscale-pick'});
      node.appendChild(open);
      return {node: node, destroy: function () {}};
    },

    /* The picture that was picked, with the size it has and the size it
       will have. It stays until the result takes its place. */
    showChosen: function (node, job, factor) {
      if (!node) return null;
      ui.clear(node);
      const artifact = job && Array.isArray(job.artifacts) ? job.artifacts[0] : null;
      if (!artifact) return null;
      const box = ui.el('div', 'preview chosen-preview');
      box.setAttribute('data-testid', 'upscale-chosen');
      const image = ui.el('img');
      image.src = artifact.thumbnail_url || artifact.url ||
        StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false);
      image.alt = 'The picture to enlarge';
      box.appendChild(image);
      const width = Number(artifact.width);
      const height = Number(artifact.height);
      if (isFinite(width) && width > 0 && isFinite(height) && height > 0) {
        const times = Number(factor) > 1 ? Number(factor) : 2;
        box.appendChild(ui.el('div', 'field-hint', width + ' × ' + height +
          ' → ' + (width * times) + ' × ' + (height * times)));
      }
      node.appendChild(box);
      return box;
    },

    /* The before/after comparison. */
    beforeAfter: {
      create: function (options) {
        const node = ui.beforeAfter(options);
        return {
          node: node,
          destroy: function () {
            if (node.parentNode) node.parentNode.removeChild(node);
          }
        };
      }
    },

    /* The result goes into the gallery through Studio Mac's own import
       endpoint; the server names the file itself. */
    saveDerived: function (options) {
      const opts = options || {};
      return ui.importPicture(opts.blob, 'browser-upscale', opts.parentId, {
        mode: opts.mode,
        signal: opts.signal
      }).then((job) => {
        if (!job || !job.job_id) throw new Error('Could not save to the gallery.');
        return {job_id: job.job_id};
      });
    },

    /* The digest of the bytes that were saved. */
    contentDigestBytes: function (buffer) {
      if (global.crypto && global.crypto.subtle && global.crypto.subtle.digest) {
        return global.crypto.subtle.digest('SHA-256', buffer).then((digest) => {
          const bytes = new Uint8Array(digest);
          let out = '';
          for (let index = 0; index < bytes.length; index += 1) {
            out += bytes[index].toString(16).padStart(2, '0');
          }
          return out;
        });
      }
      return Promise.reject(new Error('The digest is not available in this browser.'));
    },

    /* Share the enlarged picture. */
    share: function (view) {
      if (!view || (!view.resultCanvas && !view.blob)) return;
      (view.blob ? Promise.resolve(view.blob) : ui.canvasToPng(view.resultCanvas)).then((blob) => {
        const url = view.resultUrl ? global.location.origin + view.resultUrl : global.location.href;
        return ui.shareFile(blob, 'upscale.png', url);
      }).then((message) => {
        if (message) ui.toast(message);
      }, (err) => {
        ui.toast(StudioMac.api.messageOf(err));
      });
    },

    /* The screen the tool lives on. */
    registerTool: function (tool) {
      StudioMac.screens['#upscale'] = {
        title: tool.label,

        /* What this screen is: it makes a picture bigger. It does it here
           in the page - the picture never leaves this Mac - or on a
           service that makes it bigger for itself. The contract is here,
           and it stays when the tool is registered. */
        contract: {
          browser: true,
          variants: [
            {
              mode: 'upscale',
              choice: 'upscale',
              capability: CAPABILITY,
              inputs: {required: ['reference_image'], optional: []}
            },
            {
              mode: 'upscale',
              choice: 'upscale',
              capability: SERVER_CAPABILITY,
              inputs: {required: ['reference_image'], optional: []}
            }
          ]
        },

        /* The engines this screen offers right now. */
        offers: offers,

        mount: function (root) {
          const screen = ui.el('section', 'screen');
          screen.setAttribute('data-screen', 'upscale');
          const header = ui.el('header', 'screen-header');
          const titleBox = ui.el('div');
          titleBox.appendChild(ui.el('h1', 'screen-title', tool.label));
          titleBox.appendChild(ui.el('p', 'screen-subtitle', tool.hint));
          header.appendChild(titleBox);
          header.appendChild(ui.guideButton('photo-tools'));
          screen.appendChild(header);

          /* The options of the screen: where the picture is made bigger,
             and with which engine. The row of the places lives in the
             sheet, and the card of the screen opens it. */
          const options = ui.optionsPanel({
            title: 'Upscale options',
            testid: 'upscale-options',
            closeTestid: 'upscale-options-close',
            paint: (host) => paintOptions(host)
          });

          /* The card of the screen: the engine that makes the picture
             bigger, and the place it runs in. It is the first thing in
             the form. */
          let card = null;

          /* Where the picture is made bigger: the row of the places. It
             goes away when there is one place only: one place is not a
             choice. The row lives in the options of the screen. */
          const runOn = ui.el('div', 'settings-group');
          runOn.setAttribute('data-testid', 'upscale-run-on');
          const place = ui.el('div');
          let chosenPlace = BROWSER_PLACE;
          let mounted = null;
          /* The two modes of the page, Balanced and Best: the engines of
             the page. They are taken out of the form and put in the
             options, like the engines of a service. */
          let browserModes = null;

          const body = ui.el('div');
          body.style.display = 'flex';
          body.style.flexDirection = 'column';
          body.style.gap = 'var(--studio-space-3)';
          body.appendChild(place);
          /* The card is under the header, before every other field. */
          paintCard();
          screen.appendChild(body);
          root.appendChild(screen);
          /* The tool of the page may change the mode of the upscaler: the
             card is painted again when it does. */
          host.onAction = () => paintCard();

          /* The places this Mac may make a picture bigger in: the page
             itself, and every service that publishes the upscale. */
          function places() {
            const list = [{id: BROWSER_PLACE, label: 'In this browser'}];
            services().forEach((spec) => {
              list.push({id: spec.id, label: placeLabel(spec), spec: spec});
            });
            return list;
          }

          function paintPlaces() {
            ui.clear(runOn);
            const list = places();
            runOn.appendChild(ui.el('div', 'settings-group-title', 'Run on'));
            const row = ui.el('div', 'chips');
            list.forEach((item) => {
              const chip = ui.button('chip', item.label, () => showPlace(item.id));
              chip.setAttribute('data-testid', 'upscale-run-on-' + item.id);
              chip.setAttribute('data-option-id', String(item.id));
              if (item.id === BROWSER_PLACE && host.unavailable) chip.disabled = true;
              if (chosenPlace === item.id) chip.classList.add('is-on');
              row.appendChild(chip);
            });
            runOn.appendChild(row);
            runOn.hidden = list.length < 2;
          }

          /* The place that is chosen is the one that is shown. */
          function showPlace(id) {
            if (mounted && mounted.destroy) mounted.destroy();
            ui.clear(place);
            if (browserModes && browserModes.parentNode) {
              browserModes.parentNode.removeChild(browserModes);
            }
            browserModes = null;
            mounted = null;
            chosenPlace = id;
            if (id === BROWSER_PLACE) {
              mounted = {destroy: function () { tool.leave(); }};
              place.appendChild(tool.render({}));
              const chip = place.querySelector('[data-testid="upscale-mode-best"]');
              if (chip && chip.parentNode) {
                browserModes = chip.parentNode;
                browserModes.parentNode.removeChild(browserModes);
              }
            } else {
              const spec = services().filter((item) => item.id === id)[0];
              const comfy = StudioMac.upscaleComfy;
              if (!spec || !comfy || typeof comfy.render !== 'function') return;
              mounted = comfy.render({spec: spec, onEngine: () => paintCard()});
              place.appendChild(mounted.node);
            }
            paintPlaces();
            paintCard();
            /* The options hold the engines of the service of now: they are
               painted again. */
            if (options.host()) options.refresh();
          }

          /* The options of the screen: the row of the places, and the
             engines of the service of now. */
          function paintOptions(host) {
            host.appendChild(runOn);
            paintPlaces();
            const engines = mounted && mounted.engines ? mounted.engines : null;
            if (engines) host.appendChild(engines);
            if (browserModes) {
              const group = ui.el('div', 'settings-group');
              group.appendChild(ui.el('div', 'settings-group-title', 'Engine'));
              group.appendChild(browserModes);
              host.appendChild(group);
            }
          }

          /* The card of the screen: the engine that makes the picture
             bigger, and the place it runs in. The card is painted again
             when the place or the engine changes. */
          function paintCard() {
            const list = places();
            const fresh = ui.engineCard({
              testid: 'upscale-engine-card',
              name: cardName(),
              where: cardWhere(),
              onChange: (list.length > 1 || browserModes) ? () => options.open() : null,
              changeTestid: 'upscale-engine-card-change'
            });
            if (card) screen.replaceChild(fresh.root, card.root);
            else screen.appendChild(fresh.root);
            card = fresh;
          }

          /* The name on the card: the engine that makes the picture
             bigger. The page has two modes, and a service has the engines
             it holds. */
          function cardName() {
            if (chosenPlace === BROWSER_PLACE) return browserMode();
            if (mounted && typeof mounted.engineName === 'function') {
              return mounted.engineName() || 'No engine ready';
            }
            return 'No engine ready';
          }

          /* The second line of the card: the place the picture is made
             bigger in. The work stays in the house: it costs nothing. */
          function cardWhere() {
            const item = places().filter((one) => one.id === chosenPlace)[0];
            return item ? item.label + ' · Free' : '';
          }

          /* The mode of the page: the chip that is on says which one it
             is. */
          function browserMode() {
            const best = browserModes
              ? browserModes.querySelector('[data-testid="upscale-mode-best"]')
              : place.querySelector('[data-testid="upscale-mode-best"]');
            return best && best.classList.contains('is-on') ? 'Best' : 'Balanced';
          }

          /* The server says whether the tool can run right now. */
          StudioMac.state.load().then(() => {
            if (!screen.parentNode) return;
            const spec = StudioMac.state.tool('upscale');
            const reason = spec && spec.available === false
              ? (spec.reason || 'Unavailable for now.')
              : '';
            host.unavailable = reason;
            if (reason) {
              /* The note is about the place of the browser only: a service
                 that makes pictures bigger is not off with it. */
              const note = ui.el('div', 'status status--warn',
                'In this browser: ' + reason);
              note.setAttribute('data-testid', 'upscale-unavailable');
              body.appendChild(note);
            }
            /* The page is the place of today. A service that makes
               pictures bigger takes over when the page cannot. */
            const list = places();
            const service = list.filter((item) => item.id !== BROWSER_PLACE)[0];
            chosenPlace = (!reason || !service) ? BROWSER_PLACE : service.id;
            showPlace(chosenPlace);
          }, (err) => {
            body.appendChild(ui.errorPanel(StudioMac.api.messageOf(err), null));
            StudioMac.router.reportError(err);
          });

          return {
            destroy: function () {
              host.unavailable = null;
              host.onAction = null;
              if (mounted && mounted.destroy) mounted.destroy();
              mounted = null;
              tool.leave();
            }
          };
        }
      };
    }
  };

  StudioMac.upscaleHost = host;
})(window);
