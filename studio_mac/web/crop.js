/* Studio Mac — crop and resize, in the browser.
   The picture never leaves this Mac until the cropped result is imported
   into the gallery. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The downscale sizes, as the longest side in pixels. */
  const SIZES = [1600, 1200, 800, 400];
  const MIN_SIDE = 8;

  StudioMac.screens['#crop'] = {
    title: 'Crop and resize',

    mount: function (root) {
      const model = {
        job: null,
        artifact: null,
        image: null,
        rect: null,
        size: 'original',
        stopped: false,
        handles: {}
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'crop');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Crop and resize'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', 'Cut the picture down and save it to the gallery.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('photo-tools'));
      screen.appendChild(header);

      const pickerRow = ui.sourcePicker({
        kind: 'picture',
        testid: 'crop',
        onGallery: () => choosePicture(),
        onLibrary: () => chooseLibraryPicture(),
        onUpload: () => uploadPicture()
      });
      screen.appendChild(pickerRow);

      const stage = ui.el('div', 'crop-stage');
      screen.appendChild(stage);

      /* The size of the saved picture: one choice, not five. */
      const sizeField = ui.el('label', 'field');
      sizeField.appendChild(ui.el('span', 'field-label', 'Size'));
      const sizeSelect = ui.el('select', 'input');
      sizeSelect.setAttribute('data-testid', 'crop-size');
      const sizeOptions = [{value: 'original', label: 'Original'}];
      SIZES.forEach((value) => sizeOptions.push({value: String(value), label: value + ' px'}));
      sizeOptions.forEach((option) => {
        const node = ui.el('option', '', option.label);
        node.value = option.value;
        if (model.size === option.value) node.selected = true;
        sizeSelect.appendChild(node);
      });
      sizeSelect.addEventListener('change', () => {
        model.size = sizeSelect.value;
        paintOutput();
      });
      sizeField.appendChild(sizeSelect);
      screen.appendChild(sizeField);

      const sizeOut = ui.el('div', 'field-hint');
      sizeOut.setAttribute('data-testid', 'crop-output');
      screen.appendChild(sizeOut);

      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      screen.appendChild(status);

      const saveRow = ui.el('div', 'row');
      /* The reset sits beside the save: both are about the crop that is
         on the screen, and neither is wanted often. */
      const reset = ui.button('ds-btn ds-btn--secondary', 'Reset crop', () => resetCrop(), {icon: 'refresh'});
      reset.setAttribute('data-testid', 'crop-reset');
      saveRow.appendChild(reset);
      const save = ui.button('ds-btn ds-btn--primary grow', 'Save to Gallery', () => saveResult(), {icon: 'download'});
      save.setAttribute('data-testid', 'crop-save');
      save.disabled = true;
      saveRow.appendChild(save);
      screen.appendChild(saveRow);

      root.appendChild(screen);

      function displayScale() {
        const canvas = stage.querySelector('canvas');
        if (!canvas || !model.image) return 1;
        const shown = canvas.getBoundingClientRect().width || canvas.width;
        return shown / model.image.naturalWidth;
      }

      /* The picture, dimmed outside the crop, with the crop outlined. */
      function paintCanvas() {
        const canvas = stage.querySelector('canvas');
        if (!canvas || !model.image || !model.rect) return;
        const ctx = canvas.getContext('2d');
        const k = canvas.width / model.image.naturalWidth;
        const r = {x: model.rect.x * k, y: model.rect.y * k, w: model.rect.w * k, h: model.rect.h * k};
        ctx.drawImage(model.image, 0, 0, canvas.width, canvas.height);
        ctx.fillStyle = 'rgba(0, 0, 0, 0.55)';
        ctx.fillRect(0, 0, canvas.width, r.y);
        ctx.fillRect(0, r.y + r.h, canvas.width, canvas.height - r.y - r.h);
        ctx.fillRect(0, r.y, r.x, r.h);
        ctx.fillRect(r.x + r.w, r.y, canvas.width - r.x - r.w, r.h);
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = Math.max(2, Math.round(2 / displayScale() * k));
        ctx.strokeRect(r.x, r.y, r.w, r.h);
      }

      /* Move one corner; the opposite corner stays where it is. */
      function resizeFrom(start, key, dx, dy) {
        const width = model.image.naturalWidth;
        const height = model.image.naturalHeight;
        let x0 = start.x;
        let y0 = start.y;
        let x1 = start.x + start.w;
        let y1 = start.y + start.h;
        if (key.indexOf('w') >= 0) x0 = Math.max(0, Math.min(x0 + dx, x1 - MIN_SIDE));
        else x1 = Math.min(width, Math.max(x1 + dx, x0 + MIN_SIDE));
        if (key.indexOf('n') >= 0) y0 = Math.max(0, Math.min(y0 + dy, y1 - MIN_SIDE));
        else y1 = Math.min(height, Math.max(y1 + dy, y0 + MIN_SIDE));
        return {x: x0, y: y0, w: x1 - x0, h: y1 - y0};
      }

      function positionHandles() {
        if (!model.rect) return;
        const scale = displayScale();
        const points = {
          nw: {x: model.rect.x, y: model.rect.y},
          ne: {x: model.rect.x + model.rect.w, y: model.rect.y},
          sw: {x: model.rect.x, y: model.rect.y + model.rect.h},
          se: {x: model.rect.x + model.rect.w, y: model.rect.y + model.rect.h}
        };
        Object.keys(model.handles).forEach((key) => {
          const handle = model.handles[key];
          if (!handle) return;
          handle.style.left = Math.round(points[key].x * scale) + 'px';
          handle.style.top = Math.round(points[key].y * scale) + 'px';
          handle.style.transform = 'translate(' + (key.charAt(1) === 'e' ? '-100%' : '0') + ', ' +
            (key.charAt(0) === 's' ? '-100%' : '0') + ')';
        });
        paintCanvas();
        paintOutput();
      }

      function paintSizes() {
        /* The size is one choice in a list, not a row of chips: a phone
           has no room for five of them. */
        sizeSelect.value = String(model.size);
      }

      /* The size the saved picture will have. */
      function outputSize() {
        if (!model.rect) return null;
        const rect = model.rect;
        const long = Math.max(rect.w, rect.h);
        if (!long) return null;
        let target = long;
        if (model.size !== 'original') {
          const wanted = Number(model.size);
          if (isFinite(wanted) && wanted > 0) target = Math.min(long, wanted);
        }
        const scale = target / long;
        return {
          width: Math.max(1, Math.round(rect.w * scale)),
          height: Math.max(1, Math.round(rect.h * scale))
        };
      }

      function paintOutput() {
        const out = outputSize();
        if (!out) {
          sizeOut.textContent = 'Choose a picture to see the size.';
          return;
        }
        sizeOut.textContent = 'Result: ' + out.width + ' × ' + out.height + ' pixels.';
      }

      /* The crop goes back to the whole picture. */
      function resetCrop() {
        if (!model.image) return;
        model.rect = {
          x: 0,
          y: 0,
          w: model.image.naturalWidth,
          h: model.image.naturalHeight
        };
        positionHandles();
        paintOutput();
        status.textContent = 'The crop is the whole picture again.';
      }

      function paintStage() {
        ui.clear(stage);
        model.handles = {};
        if (!model.image) {
          stage.appendChild(ui.emptyState('Choose a picture to crop.'));
          save.disabled = true;
          return;
        }
        const wrap = ui.el('div', 'crop-canvas crop-overlay');
        const canvas = ui.el('canvas');
        const natural = model.image;
        const displayWidth = Math.min(natural.naturalWidth, 640);
        const scale = displayWidth / natural.naturalWidth;
        canvas.width = displayWidth;
        canvas.height = Math.max(1, Math.round(natural.naturalHeight * scale));
        canvas.getContext('2d').drawImage(natural, 0, 0, canvas.width, canvas.height);
        wrap.appendChild(canvas);

        ['nw', 'ne', 'sw', 'se'].forEach((key) => {
          const handle = ui.button('crop-handle', '', null, {ariaLabel: 'Crop corner ' + key});
          handle.setAttribute('data-testid', 'crop-handle-' + key);
          handle.addEventListener('pointerdown', (event) => beginDrag(event, key));
          handle.addEventListener('keydown', (event) => moveHandle(event, key));
          model.handles[key] = handle;
          wrap.appendChild(handle);
        });
        stage.appendChild(wrap);
        positionHandles();
        save.disabled = false;
      }

      function beginDrag(event, key) {
        event.preventDefault();
        const scale = displayScale();
        const start = {x: model.rect.x, y: model.rect.y, w: model.rect.w, h: model.rect.h};
        const origin = {x: event.clientX, y: event.clientY};

        const move = (moveEvent) => {
          const dx = Math.round((moveEvent.clientX - origin.x) / scale);
          const dy = Math.round((moveEvent.clientY - origin.y) / scale);
          model.rect = resizeFrom(start, key, dx, dy);
          positionHandles();
        };
        const end = () => {
          global.removeEventListener('pointermove', move);
          global.removeEventListener('pointerup', end);
          global.removeEventListener('pointercancel', end);
        };
        global.addEventListener('pointermove', move);
        global.addEventListener('pointerup', end);
        global.addEventListener('pointercancel', end);
      }

      function moveHandle(event, key) {
        const step = event.shiftKey ? 10 : 1;
        let dx = 0;
        let dy = 0;
        if (event.key === 'ArrowLeft') dx = -step;
        else if (event.key === 'ArrowRight') dx = step;
        else if (event.key === 'ArrowUp') dy = -step;
        else if (event.key === 'ArrowDown') dy = step;
        else return;
        event.preventDefault();
        model.rect = resizeFrom(model.rect, key, dx, dy);
        positionHandles();
      }

      async function choosePicture() {
        let job = null;
        try {
          job = await ui.pickJob({title: 'Choose a picture to crop'});
        } catch (err) {
          StudioMac.router.reportError(err);
          return;
        }
        const picture = state.selectedPicture(job);
        if (!picture) return;
        model.job = job;
        model.artifact = job.artifacts[0];
        await openPicture(picture.url, picture.parentJobId);
      }

      /* A picture of one of the libraries: it is cropped where it lies,
         and only the result is saved to the Gallery. */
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
        const picture = state.selectedPicture(asset);
        if (!picture) return;
        await openPicture(picture.url, picture.parentJobId);
      }

      async function uploadPicture() {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        model.job = null;
        model.artifact = null;
        if (model.objectUrl) URL.revokeObjectURL(model.objectUrl);
        model.objectUrl = URL.createObjectURL(file);
        await openPicture(model.objectUrl);
      }

      async function openPicture(url, parentJobId) {
        status.textContent = 'Reading the picture…';
        const image = new Image();
        image.src = url;
        let loaded = true;
        await new Promise((resolve) => {
          image.onload = resolve;
          image.onerror = () => {
            loaded = false;
            resolve();
          };
        });
        if (model.stopped) return;
        if (!loaded) {
          status.textContent = 'That picture could not be read.';
          return;
        }
        model.image = image;
        model.parentJobId = parentJobId || null;
        model.rect = {
          x: 0,
          y: 0,
          w: image.naturalWidth,
          h: image.naturalHeight
        };
        status.textContent =
          'Drag the corners to choose what to keep. Saving adds a new picture to the Gallery; the original stays.';
        paintStage();
        paintOutput();
      }

      async function saveResult() {
        if (!model.image || !model.rect) return;
        save.disabled = true;
        status.textContent = 'Saving…';
        try {
          const rect = model.rect;
          const out = outputSize();
          const canvas = document.createElement('canvas');
          canvas.width = out ? out.width : Math.max(1, Math.round(rect.w));
          canvas.height = out ? out.height : Math.max(1, Math.round(rect.h));
          canvas.getContext('2d').drawImage(
            model.image,
            rect.x, rect.y, rect.w, rect.h,
            0, 0, canvas.width, canvas.height
          );
          const parentJobId = model.parentJobId;
          const blob = await ui.canvasToPng(canvas);
          await ui.importPicture(blob, 'crop', parentJobId);
          status.textContent = 'Saved to the gallery.';
          ui.toast('Saved to the gallery.');
        } catch (err) {
          status.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          save.disabled = false;
        }
      }

      paintSizes();
      paintStage();
      paintOutput();
      global.addEventListener('resize', positionHandles);

      return {
        destroy: function () {
          model.stopped = true;
          if (model.objectUrl) URL.revokeObjectURL(model.objectUrl);
          global.removeEventListener('resize', positionHandles);
        }
      };
    }
  };
})(window);
