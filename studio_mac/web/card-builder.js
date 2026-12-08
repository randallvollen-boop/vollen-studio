/* Studio Mac — the card builder.
   Up to nine pictures are cropped into one reference card: a 2x2 or a 3x3
   grid of square or portrait cells. Every picture fills its cell and can be
   panned and zoomed. Nothing leaves this browser until the finished card is
   imported into the gallery, the way the cropped picture in crop.js is. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;

  /* The width of one cell of the finished card, in pixels. */
  const CELL_WIDTH = 768;

  /* The two cell shapes. A portrait cell is two to three. */
  const SQUARE_HEIGHT = 768;
  const PORTRAIT_HEIGHT = 1152;

  /* The two grids. */
  const LAYOUTS = [
    {id: '2x2', label: '2 × 2', rows: 2, cols: 2},
    {id: '3x3', label: '3 × 3', rows: 3, cols: 3}
  ];

  /* The colour behind the empty cells. */
  const BACKGROUNDS = [
    {id: 'white', label: 'White', color: '#ffffff'},
    {id: 'black', label: 'Black', color: '#000000'},
    {id: 'grey', label: 'Grey', color: '#7f7f7f'}
  ];

  /* The gap between the cells, in pixels. */
  const GAP_MIN = 0;
  const GAP_MAX = 32;
  const GAP_DEFAULT = 12;

  /* How far a picture may be zoomed in. */
  const ZOOM_MAX = 4;

  /* The width the preview fits into on a phone. */
  const PREVIEW_WIDTH = 340;

  function clamp(value, low, high) {
    if (value < low) return low;
    if (value > high) return high;
    return value;
  }

  StudioMac.screens['#card-builder'] = {
    title: 'Card builder',

    mount: function (root) {
      const model = {
        layout: LAYOUTS[0],
        shape: 'square',
        gap: GAP_DEFAULT,
        background: BACKGROUNDS[0],
        cells: [],
        stopped: false
      };

      /* The parts of a cell this screen keeps a handle on. */
      const views = [];

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'card-builder');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Card builder'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', 'Crop pictures into one reference card. It stays on ' +
        StudioMac.wording.this() + '.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('reference-cards'));
      const options = ui.optionsPanel({
        testid: 'card-builder-options',
        closeTestid: 'card-builder-options-close',
        paint: (host) => paintOptions(host)
      });
      header.appendChild(options.gear);
      screen.appendChild(header);

      /* ---- the controls ---- */

      const layoutRow = ui.el('div', 'chips');
      layoutRow.setAttribute('data-testid', 'cardb-layout');

      const shapeRow = ui.el('div', 'chips');
      shapeRow.setAttribute('data-testid', 'cardb-shape');

      /* The layout of the card itself: the space between the cells and
         the colour behind them. It waits until it is wanted. */
      const layoutBox = ui.el('div', 'stack');
      layoutBox.setAttribute('data-testid', 'cardb-layout-box');
      const layoutBody = ui.el('div', 'step-body');
      layoutBox.appendChild(layoutBody);

      const gapField = ui.el('label', 'field');
      gapField.appendChild(ui.el('span', 'field-label', 'Space between pictures'));
      const gap = ui.el('input', 'input');
      gap.type = 'range';
      gap.min = String(GAP_MIN);
      gap.max = String(GAP_MAX);
      gap.step = '1';
      gap.value = String(model.gap);
      gap.setAttribute('data-testid', 'cardb-gap');
      gap.addEventListener('input', () => {
        const value = Number(gap.value);
        model.gap = isNaN(value) ? GAP_DEFAULT : clamp(value, GAP_MIN, GAP_MAX);
        paint();
      });
      gapField.appendChild(gap);
      gapField.appendChild(ui.el('div', 'field-hint', 'The space between the cells, in pixels.'));
      layoutBody.appendChild(gapField);

      const backgroundRow = ui.el('div', 'chips');
      backgroundRow.setAttribute('data-testid', 'cardb-background');
      layoutBody.appendChild(backgroundRow);

      /* The one line that says a picture may be moved. It is said once,
         above the grid, and not again in every cell. */
      const dragHint = ui.el('div', 'field-hint', 'Drag a picture to move it.');
      dragHint.setAttribute('data-testid', 'cardb-drag-hint');
      dragHint.hidden = true;
      screen.appendChild(dragHint);

      /* ---- the cells ---- */

      const cellsBox = ui.el('div');
      cellsBox.setAttribute('data-testid', 'cardb-cells');
      cellsBox.style.display = 'grid';
      cellsBox.style.gap = 'var(--studio-space-2)';
      screen.appendChild(cellsBox);

      /* ---- the preview ---- */

      const previewBox = ui.el('div');
      previewBox.style.display = 'flex';
      previewBox.style.flexDirection = 'column';
      previewBox.style.gap = 'var(--studio-space-2)';
      screen.appendChild(previewBox);

      const preview = ui.el('canvas');
      preview.setAttribute('data-testid', 'cardb-preview');
      preview.style.display = 'block';
      preview.style.maxWidth = '100%';
      preview.style.height = 'auto';
      previewBox.appendChild(preview);

      /* Until a picture is chosen there is no card to show: a small line
         takes the place of the big empty one. */
      const previewPlaceholder = ui.el('div', 'card-builder-placeholder',
        'The card appears here once you add a picture.');
      previewPlaceholder.setAttribute('data-testid', 'cardb-placeholder');
      previewBox.appendChild(previewPlaceholder);

      const size = ui.el('div', 'field-hint');
      size.setAttribute('data-testid', 'cardb-size');
      previewBox.appendChild(size);

      const save = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Save to Gallery', () => saveCard(), {icon: 'download'});
      save.setAttribute('data-testid', 'cardb-save');
      save.disabled = true;
      screen.appendChild(save);

      const status = ui.el('div', 'status');
      status.setAttribute('role', 'status');
      screen.appendChild(status);

      root.appendChild(screen);

      /* ---- the controls ---- */

      function paintOptions(host) {
        host.appendChild(ui.pictureOptions({
          groups: [
            {title: 'Card layout', node: layoutRow, testid: 'cardb-layout-options'},
            {title: 'Cell shape', node: shapeRow, testid: 'cardb-shape-options'}
          ],
          more: [layoutBox],
          moreTestid: 'cardb-options-more',
          summary: [
            {label: 'Destination', value: 'Gallery'},
            {label: 'Privacy', value: 'Stays on this device'},
            {label: 'Time', value: 'Ready as soon as it is saved'}
          ]
        }));
      }

      function paintLayout() {
        ui.clear(layoutRow);
        LAYOUTS.forEach((entry) => {
          const chip = ui.button('chip', entry.label, () => {
            model.layout = entry;
            ensureCells();
            paintLayout();
            paintCells();
          });
          chip.setAttribute('data-testid', 'cardb-layout-' + entry.id);
          if (model.layout.id === entry.id) chip.classList.add('is-on');
          layoutRow.appendChild(chip);
        });
      }

      function paintShape() {
        ui.clear(shapeRow);
        [['square', 'Square'], ['portrait', 'Portrait']].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => {
            model.shape = pair[0];
            paintShape();
            sizeCanvases();
            paint();
          });
          chip.setAttribute('data-testid', 'cardb-shape-' + pair[0]);
          if (model.shape === pair[0]) chip.classList.add('is-on');
          shapeRow.appendChild(chip);
        });
      }

      function paintBackground() {
        ui.clear(backgroundRow);
        BACKGROUNDS.forEach((entry) => {
          const chip = ui.button('chip', entry.label, () => {
            model.background = entry;
            paintBackground();
            paint();
          });
          chip.setAttribute('data-testid', 'cardb-bg-' + entry.id);
          if (model.background.id === entry.id) chip.classList.add('is-on');
          backgroundRow.appendChild(chip);
        });
      }

      /* ---- the cells ---- */

      /* How many cells the grid on the screen holds. */
      function cellCount() {
        return model.layout.rows * model.layout.cols;
      }

      /* The cells the grid shows. The ones it does not show are kept:
         they come back when the grid grows again. */
      function visibleCells() {
        return model.cells.slice(0, cellCount());
      }

      function ensureCells() {
        const count = cellCount();
        while (model.cells.length < count) {
          model.cells.push({image: null, zoom: 1, panX: 0, panY: 0, label: ''});
        }
        cellsBox.style.gridTemplateColumns =
          'repeat(' + model.layout.cols + ', minmax(0, 1fr))';
      }

      function paintCells() {
        ui.clear(cellsBox);
        views.length = 0;
        visibleCells().forEach((cell, index) => {
          const number = index + 1;
          const box = ui.el('div');
          box.setAttribute('data-testid', 'cardb-cell-' + number);
          box.style.display = 'flex';
          box.style.flexDirection = 'column';
          box.style.gap = 'var(--studio-space-1)';
          box.style.minWidth = '0';

          const canvas = ui.el('canvas');
          canvas.setAttribute('data-testid', 'cardb-cell-canvas-' + number);
          canvas.style.display = 'block';
          canvas.style.width = '100%';
          canvas.style.height = 'auto';
          canvas.style.borderRadius = '6px';
          canvas.style.touchAction = 'none';
          canvas.addEventListener('pointerdown', (event) => beginPan(event, cell, canvas));
          box.appendChild(canvas);

          const row = ui.el('div', 'row');
          const choose = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Choose picture', () => chooseForCell(index), {icon: 'image'});
          choose.setAttribute('data-testid', 'cardb-choose-' + number);
          row.appendChild(choose);
          /* An empty cell has nothing to clear, to zoom or to label. */
          if (cell.image) {
            const clear = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Clear', () => clearCell(index), {icon: 'close'});
            clear.setAttribute('data-testid', 'cardb-clear-' + number);
            row.appendChild(clear);
          }
          box.appendChild(row);

          if (cell.image) {
            /* The zoom: a name and a number. The way to move the picture
               is said once, above the grid. */
            const zoomField = ui.el('div', 'field');
            const zoomLabel = ui.el('span', 'field-label');
            zoomLabel.appendChild(ui.el('span', '', 'Zoom'));
            const percent = ui.el('span', 'field-hint', Math.round(cell.zoom * 100) + '%');
            zoomLabel.appendChild(percent);
            zoomField.appendChild(zoomLabel);

            const zoom = ui.el('input', 'input');
            zoom.type = 'range';
            zoom.min = '1';
            zoom.max = String(ZOOM_MAX);
            zoom.step = '0.05';
            zoom.value = String(cell.zoom);
            zoom.setAttribute('data-testid', 'cardb-zoom-' + number);
            zoom.addEventListener('input', () => {
              const value = Number(zoom.value);
              cell.zoom = isNaN(value) ? 1 : clamp(value, 1, ZOOM_MAX);
              percent.textContent = Math.round(cell.zoom * 100) + '%';
              paint();
            });
            zoomField.appendChild(zoom);
            box.appendChild(zoomField);

            const label = ui.el('input', 'input');
            label.type = 'text';
            label.maxLength = 40;
            label.placeholder = 'Label';
            label.value = cell.label;
            label.setAttribute('data-testid', 'cardb-label-' + number);
            label.addEventListener('input', () => {
              cell.label = label.value;
              paint();
            });
            box.appendChild(label);

            cellsBox.appendChild(box);
            views.push({canvas: canvas, zoom: zoom, label: label, percent: percent});
            return;
          }

          cellsBox.appendChild(box);
          views.push({canvas: canvas, zoom: null, label: null, percent: null});
        });
        sizeCanvases();
        paint();
      }

      function sizeCanvases() {
        const portrait = model.shape === 'portrait';
        views.forEach((view) => {
          view.canvas.width = portrait ? 120 : 160;
          view.canvas.height = portrait ? 180 : 160;
        });
      }

      /* Clear a cell. The picture can come back for a few seconds. */
      function clearCell(index) {
        const cell = model.cells[index];
        if (!cell) return;
        const kept = {
          image: cell.image,
          zoom: cell.zoom,
          panX: cell.panX,
          panY: cell.panY,
          label: cell.label,
          parentJobId: cell.parentJobId,
          private: cell.private
        };
        cell.image = null;
        cell.zoom = 1;
        cell.panX = 0;
        cell.panY = 0;
        /* The cell is built again: an empty cell shows only the way to
           choose a picture. */
        paintCells();
        ui.toast('Picture cleared.', null, {
          actionLabel: 'Undo',
          duration: 5000,
          onAction: () => {
            cell.image = kept.image;
            cell.zoom = kept.zoom;
            cell.panX = kept.panX;
            cell.panY = kept.panY;
            cell.label = kept.label;
            cell.parentJobId = kept.parentJobId;
            cell.private = kept.private;
            paintCells();
          }
        });
      }

      /* ---- choosing a picture ---- */

      /* Where the picture of a cell comes from: the same three tiles
         every screen uses. */
      function chooseForCell(index) {
        const body = ui.el('div');
        body.appendChild(ui.sourcePicker({
          kind: 'picture',
          testid: 'cardb-source',
          onGallery: () => {
            ui.closeDialog(sheet.dialog);
            pickForCell(index, 'gallery');
          },
          onLibrary: () => {
            ui.closeDialog(sheet.dialog);
            chooseLibraryForCell(index);
          },
          onUpload: () => {
            ui.closeDialog(sheet.dialog);
            uploadForCell(index);
          }
        }));
        const sheet = ui.openSheet({
          title: 'Choose a picture',
          body: body
        });
        return sheet;
      }

      /* The libraries of pictures: which one the picture comes from. */
      function chooseLibraryForCell(index) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-2)';
        const sources = [
          {kind: 'character', label: 'Character', icon: 'references'},
          {kind: 'pose', label: 'Pose', icon: 'references'},
          {kind: 'outfit', label: 'Outfit', icon: 'references'},
          {kind: 'location', label: 'Location', icon: 'references'}
        ];
        const sheet = ui.openSheet({
          title: 'Choose a library picture',
          body: body,
          dock: sources.map((source) => ({
            label: source.label,
            icon: source.icon,
            testid: 'cardb-source-' + source.kind,
            onClick: () => {
              ui.closeDialog(sheet.dialog);
              pickForCell(index, source.kind);
            }
          }))
        });
        return sheet;
      }

      /* A file of this device: it goes into the cell as it is. */
      async function uploadForCell(index) {
        const file = await ui.chooseFile('image/*');
        if (!file) return;
        try {
          const url = URL.createObjectURL(file);
          await loadInto(index, url);
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function pickForCell(index, kind) {
        try {
          if (kind === 'gallery') {
            const job = await ui.pickJob({title: 'Choose a picture'});
            if (!job) return;
            const artifact = (job.artifacts || [])[0];
            if (!artifact) return;
            const url = artifact.url ||
              StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false);
            await loadInto(index, url, job.job_id, job.private);
            return;
          }
          /* The pose of a card is a sheet of the Pose library: the
             gallery has no sheets, and it offers none. */
          const asset = await ui.pickAsset(kind, {
            libraryOnly: kind === 'pose',
            title: 'Choose a ' + kind
          });
          if (!asset) return;
          await loadInto(index, asset.content_url || '', asset.source_job_id, asset.private);
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      function loadInto(index, url, parentJobId, isPrivate) {
        if (!url) return Promise.resolve();
        const image = new Image();
        image.src = url;
        return new Promise((resolve) => {
          image.onload = () => {
            const cell = model.cells[index];
            if (cell) {
              cell.image = image;
              cell.parentJobId = parentJobId || null;
              cell.private = Boolean(isPrivate);
              cell.zoom = 1;
              cell.panX = 0;
              cell.panY = 0;
              /* The cell is built again: now that it holds a picture it
                 also holds the tools that work on it. */
              paintCells();
            }
            resolve();
          };
          image.onerror = () => {
            ui.toast('That picture could not be read.');
            resolve();
          };
        });
      }

      /* ---- panning ---- */

      function maxPan(cell, canvas, horizontal) {
        const image = cell.image;
        if (!image) return 0;
        const naturalW = image.naturalWidth || image.width;
        const naturalH = image.naturalHeight || image.height;
        if (!naturalW || !naturalH) return 0;
        const scale = Math.max(canvas.width / naturalW, canvas.height / naturalH) * cell.zoom;
        if (horizontal) return Math.max(0, (naturalW * scale - canvas.width) / 2);
        return Math.max(0, (naturalH * scale - canvas.height) / 2);
      }

      /* The canvas is drawn in backing pixels but the pointer speaks in
         screen pixels. This is the way from one to the other. */
      function canvasScale(canvas) {
        const rect = canvas.getBoundingClientRect();
        if (!rect || !rect.width || !rect.height) return {x: 1, y: 1};
        return {
          x: canvas.width / rect.width,
          y: canvas.height / rect.height
        };
      }

      function beginPan(event, cell, canvas) {
        if (!cell.image) return;
        event.preventDefault();
        const roomX = maxPan(cell, canvas, true);
        const roomY = maxPan(cell, canvas, false);
        const startX = event.clientX;
        const startY = event.clientY;
        const startPanX = cell.panX;
        const startPanY = cell.panY;
        const scale = canvasScale(canvas);
        const move = (moveEvent) => {
          if (roomX > 0) {
            const dx = (moveEvent.clientX - startX) * scale.x;
            cell.panX = clamp(startPanX + dx / roomX, -1, 1);
          }
          if (roomY > 0) {
            const dy = (moveEvent.clientY - startY) * scale.y;
            cell.panY = clamp(startPanY + dy / roomY, -1, 1);
          }
          paint();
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

      /* ---- the card ---- */

      function metrics() {
        const cellH = model.shape === 'portrait' ? PORTRAIT_HEIGHT : SQUARE_HEIGHT;
        return {
          cellW: CELL_WIDTH,
          cellH: cellH,
          totalW: model.layout.cols * CELL_WIDTH + (model.layout.cols - 1) * model.gap,
          totalH: model.layout.rows * cellH + (model.layout.rows - 1) * model.gap
        };
      }

      /* One picture fills one cell: it covers the cell, and the operator
         may pan and zoom it. */
      function drawCover(ctx, cell, x, y, w, h) {
        const image = cell.image;
        if (!image) return;
        const naturalW = image.naturalWidth || image.width;
        const naturalH = image.naturalHeight || image.height;
        if (!naturalW || !naturalH) return;
        const scale = Math.max(w / naturalW, h / naturalH) * cell.zoom;
        const drawW = naturalW * scale;
        const drawH = naturalH * scale;
        const roomX = Math.max(0, (drawW - w) / 2);
        const roomY = Math.max(0, (drawH - h) / 2);
        ctx.drawImage(
          image,
          x + (w - drawW) / 2 + cell.panX * roomX,
          y + (h - drawH) / 2 + cell.panY * roomY,
          drawW,
          drawH
        );
      }

      /* The label sits at the bottom of its cell, so that the card keeps
         the size the cells and the gaps make. */
      function drawLabel(ctx, text, x, y, w, h) {
        const band = Math.max(24, Math.round(h * 0.1));
        ctx.fillStyle = 'rgba(0, 0, 0, 0.55)';
        ctx.fillRect(x, y + h - band, w, band);
        ctx.fillStyle = '#ffffff';
        ctx.font = Math.round(band * 0.55) + 'px sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(text, x + w / 2, y + h - band / 2, w - 8);
      }

      function paintCard(ctx, card, scale) {
        ctx.fillStyle = model.background.color;
        ctx.fillRect(0, 0, card.totalW * scale, card.totalH * scale);
        visibleCells().forEach((cell, index) => {
          const row = Math.floor(index / model.layout.cols);
          const col = index % model.layout.cols;
          const x = col * (card.cellW + model.gap) * scale;
          const y = row * (card.cellH + model.gap) * scale;
          const w = card.cellW * scale;
          const h = card.cellH * scale;
          if (cell.image) drawCover(ctx, cell, x, y, w, h);
          if (cell.label) drawLabel(ctx, cell.label, x, y, w, h);
        });
      }

      function drawCellView(cell, canvas) {
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = model.background.color;
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        /* An empty cell says nothing: the button under it says it. */
        if (!cell.image) return;
        drawCover(ctx, cell, 0, 0, canvas.width, canvas.height);
        if (cell.label) drawLabel(ctx, cell.label, 0, 0, canvas.width, canvas.height);
      }

      function paint() {
        views.forEach((view, index) => {
          const cell = model.cells[index];
          if (cell) drawCellView(cell, view.canvas);
        });
        const card = metrics();
        const scale = Math.min(1, PREVIEW_WIDTH / card.totalW);
        preview.width = Math.max(1, Math.round(card.totalW * scale));
        preview.height = Math.max(1, Math.round(card.totalH * scale));
        const ctx = preview.getContext('2d');
        paintCard(ctx, card, scale);
        /* Until a picture is chosen there is no card to show. */
        const anyPicture = visibleCells().some((cell) => cell.image);
        preview.hidden = !anyPicture;
        preview.style.display = anyPicture ? 'block' : 'none';
        previewPlaceholder.hidden = anyPicture;
        previewPlaceholder.style.display = anyPicture ? 'none' : '';
        size.textContent = anyPicture
          ? 'The card is ' + card.totalW + ' × ' + card.totalH + ' pixels.'
          : '';
        save.disabled = !anyPicture;
        /* The way to move a picture is said once, and only when there is
           a picture to move. */
        dragHint.hidden = !anyPicture;
      }

      /* ---- saving ---- */

      async function saveCard() {
        const card = metrics();
        const canvas = document.createElement('canvas');
        canvas.width = card.totalW;
        canvas.height = card.totalH;
        const ctx = canvas.getContext('2d');
        paintCard(ctx, card, 1);
        save.disabled = true;
        status.textContent = 'Saving…';
        try {
          const sources = visibleCells().filter((cell) => cell.image && cell.parentJobId);
          const parent = sources.find((cell) => cell.private) || sources[0];
          const parentJobId = parent ? parent.parentJobId : null;
          const blob = await ui.canvasToPng(canvas);
          await ui.importPicture(blob, 'crop', parentJobId);
          status.textContent = 'Saved to Gallery';
          ui.toast('Saved to Gallery.');
        } catch (err) {
          status.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        } finally {
          save.disabled = false;
        }
      }

      /* ---- start ---- */

      ensureCells();
      paintLayout();
      paintShape();
      paintBackground();
      paintCells();

      return {
        destroy: function () {
          model.stopped = true;
        }
      };
    }
  };
})(window);
