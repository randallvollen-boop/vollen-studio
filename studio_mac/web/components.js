/* Studio Mac — shared UI helpers: elements, buttons, cards, sheets,
   pickers, status text and the off-box confirmation sheet.
   Every string that came from the server is written with textContent. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  /* ---- elements --------------------------------------------------------- */

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  /* A button. `options.icon` puts a decorative icon in front of the
     words; `options.ariaLabel` and `options.title` keep the name of a
     button that shows nothing but an icon. */
  function button(className, label, onClick, options) {
    const opts = options || {};
    const node = el('button', className || 'ds-btn ds-btn--secondary');
    node.type = 'button';
    if (opts.icon) node.appendChild(icon(opts.icon, {size: opts.iconSize || 'sm'}));
    if (label !== undefined && label !== null && label !== '') {
      node.appendChild(el('span', 'btn-label', String(label)));
    }
    if (opts.testid) node.setAttribute('data-testid', opts.testid);
    if (opts.disabled) node.disabled = true;
    if (opts.ariaLabel) node.setAttribute('aria-label', opts.ariaLabel);
    if (opts.title) node.setAttribute('title', opts.title);
    if (typeof onClick === 'function') node.addEventListener('click', onClick);
    return node;
  }

  /* The engine card: the engine that makes the thing, the service it runs
     on and what it costs. Every screen that may change its engine shows
     this card at the top of its form.

     The card is one box with two lines of words and a Change button. The
     button opens the options of the screen, where the engine is chosen.
     `set` puts new words in the two lines, in place.

     `opts.nameTestid` and `opts.whereTestid` name the two lines, for the
     screens that named them before the card was shared. */
  function engineCard(options) {
    const opts = options || {};
    const testid = opts.testid || 'engine-card';
    const root = el('div', 'engine-card');
    root.setAttribute('data-testid', testid);
    const words = el('div', 'engine-card-words');
    const name = el('div', 'engine-card-name', opts.name || '');
    name.setAttribute('data-testid', opts.nameTestid || (testid + '-name'));
    const where = el('div', 'engine-card-where', opts.where || '');
    where.setAttribute('data-testid', opts.whereTestid || (testid + '-where'));
    words.appendChild(name);
    words.appendChild(where);
    root.appendChild(words);
    if (typeof opts.onChange === 'function') {
      root.appendChild(button('ds-btn ds-btn--secondary ds-btn--sm', 'Change',
        opts.onChange, {icon: 'edit', testid: opts.changeTestid}));
    }
    /* The two lines again, in place: the name of the engine, and where it
       runs. */
    function set(nameText, whereText) {
      name.textContent = nameText === undefined || nameText === null ? '' : String(nameText);
      where.textContent = whereText === undefined || whereText === null ? '' : String(whereText);
    }
    return {root: root, set: set};
  }

  /* A prompt box with a Clear button beside it, in the same look as
     Create's own Clear. The field keeps its own listeners: clearing it
     sends the same 'input' event typing does, so every screen's state
     follows. Callers append what this returns in place of the field. */
  /* A picture with a box drawn on it: drag to draw, drag again to draw
     a new one. The box is kept as shares of the picture, from its
     top-left corner. `opts.get` and `opts.set` read and keep the box. */
  function boxPicker(opts) {
    const wrap = el('div', 'preview');
    wrap.style.position = 'relative';
    wrap.style.touchAction = 'none';
    wrap.style.userSelect = 'none';
    const image = el('img');
    image.src = opts.url || '';
    image.alt = opts.alt || 'The picture to edit';
    image.draggable = false;
    image.style.display = 'block';
    image.style.width = '100%';
    wrap.appendChild(image);
    const frame = el('div');
    frame.setAttribute('data-testid', opts.testid || 'recipe-box');
    frame.style.position = 'absolute';
    frame.style.border = '2px solid var(--accent, #2F6F6B)';
    frame.style.background = 'rgba(47,111,107,.18)';
    frame.style.pointerEvents = 'none';
    wrap.appendChild(frame);
    function show() {
      const b = opts.get();
      frame.hidden = !b;
      if (!b) return;
      frame.style.left = (b.x * 100) + '%';
      frame.style.top = (b.y * 100) + '%';
      frame.style.width = (b.width * 100) + '%';
      frame.style.height = (b.height * 100) + '%';
    }
    let start = null;
    function at(event) {
      const rect = image.getBoundingClientRect();
      return {
        x: Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
        y: Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height))
      };
    }
    wrap.addEventListener('pointerdown', (event) => {
      start = at(event);
      wrap.setPointerCapture(event.pointerId);
      event.preventDefault();
    });
    wrap.addEventListener('pointermove', (event) => {
      if (!start) return;
      const now = at(event);
      opts.set({
        x: Math.min(start.x, now.x),
        y: Math.min(start.y, now.y),
        width: Math.max(0.001, Math.abs(now.x - start.x)),
        height: Math.max(0.001, Math.abs(now.y - start.y))
      });
      show();
    });
    wrap.addEventListener('pointerup', () => {
      start = null;
      const b = opts.get();
      if (b && (b.width < 0.02 || b.height < 0.02)) opts.set(null);
      if (typeof opts.onDone === 'function') opts.onDone();
      show();
    });
    show();
    return wrap;
  }

  function withClear(field, options) {
    const opts = options || {};
    const box = el('div', 'field-with-clear');
    box.appendChild(field);
    const tools = el('div', 'row prompt-clear');
    const testid = field.getAttribute && field.getAttribute('data-testid');
    const clear = button('ds-btn ds-btn--sm ds-btn--ghost', 'Clear', () => {
      field.value = '';
      field.dispatchEvent(new global.Event('input', {bubbles: true}));
      if (typeof field.focus === 'function') field.focus();
    }, {
      icon: 'close',
      ariaLabel: opts.label || 'Clear',
      testid: testid ? testid + '-clear' : undefined
    });
    tools.appendChild(clear);
    box.appendChild(tools);
    return box;
  }

  /* The words of a button, without taking the icon away from it. */
  function setLabel(node, text) {
    if (!node) return node;
    const label = node.querySelector('.btn-label');
    if (label) label.textContent = String(text);
    else node.textContent = String(text);
    return node;
  }

  /* An icon button (C02): the icon alone, with the words kept in the
     name of the button for the screen reader and the tooltip. */
  function iconButton(name, label, onClick, options) {
    const opts = options || {};
    const node = el('button', 'icon-btn' + (opts.className ? ' ' + opts.className : ''));
    node.type = 'button';
    node.appendChild(icon(name, {size: opts.size || 'md', filled: opts.iconFilled}));
    const accessible = opts.ariaLabel || label || name;
    node.setAttribute('aria-label', accessible);
    node.setAttribute('title', opts.title || accessible);
    if (opts.testid) node.setAttribute('data-testid', opts.testid);
    if (opts.disabled) node.disabled = true;
    if (typeof onClick === 'function') node.addEventListener('click', onClick);
    return node;
  }

  /* One action in a row of actions (the original's phone dock): the
     icon on top, the word under it, every action the same width. */
  function dockAction(label, options) {
    const opts = options || {};
    const node = el(opts.href ? 'a' : 'button',
      'action-dock-item' + (opts.modifier ? ' action-dock-item--' + opts.modifier : ''));
    if (opts.href) node.href = opts.href;
    else node.type = 'button';
    if (opts.icon) node.appendChild(icon(opts.icon, {size: 'md', filled: opts.iconFilled}));
    node.appendChild(el('span', 'action-dock-label', label || ''));
    if (opts.ariaLabel) node.setAttribute('aria-label', opts.ariaLabel);
    if (opts.title) node.setAttribute('title', opts.title);
    if (opts.testid) node.setAttribute('data-testid', opts.testid);
    if (opts.download !== undefined && opts.download !== null) {
      node.setAttribute('download', opts.download);
    }
    if (opts.disabled) node.disabled = true;
    if (typeof opts.onClick === 'function') node.addEventListener('click', opts.onClick);
    return node;
  }

  /* Where a picture or a clip comes from: the same three tiles
     everywhere - the gallery, a library, or a file of this device. One
     picker for every screen, so that the words and the order are the
     same wherever a picture is asked for.

     A sound has only the file: there is no gallery of sounds and no
     library of them. Its one tile keeps the grid it stands in.

       kind:      'picture' | 'video' | 'sound'
     onGallery: what the gallery tile does
     onLibrary: what the library tile does
     onCharacters: what the multi-character tile does (picture slots only)
     onUpload:  what the upload tile does
       testid:    the name of this picker
  */
  function sourcePicker(options) {
    const opts = options || {};
    const kind = String(opts.kind || 'picture');
    const testid = opts.testid || 'source-picker';
    const row = el('div', 'action-dock source-picker' +
      (kind === 'sound' ? ' source-picker--single' : ''));
    row.setAttribute('data-testid', testid);
    row.setAttribute('data-media-kind', kind);
    if (kind !== 'sound') {
      row.appendChild(dockAction(opts.galleryLabel || 'Gallery', {
        icon: kind === 'video' ? 'film' : 'image',
        testid: testid + '-gallery',
        onClick: opts.onGallery
      }));
      row.appendChild(dockAction(opts.libraryLabel || 'Library', {
        icon: 'references',
        testid: testid + '-library',
        onClick: opts.onLibrary
      }));
      if (typeof opts.onCharacters === 'function') {
        row.appendChild(dockAction(opts.charactersLabel || 'Characters', {
          icon: 'references',
          testid: testid + '-characters',
          onClick: opts.onCharacters
        }));
      }
    }
    row.appendChild(dockAction(opts.uploadLabel || 'Upload', {
      icon: 'upload',
      testid: testid + '-upload',
      onClick: opts.onUpload
    }));
    return row;
  }

  /* The public support links from About. This builder keeps their order,
     safe external-link attributes and empty-link handling together. */
  function supportLinks(payload, options) {
    const opts = options || {};
    const node = el(opts.tag || 'div', opts.containerClass || 'support-links');
    const donate = Array.isArray(payload && payload.donate) ? payload.donate : [];
    donate.forEach((entry) => {
      const url = String((entry && entry.url) || '').trim();
      if (!url) return;
      const link = el('a', opts.linkClass || 'ds-btn ds-btn--secondary',
        entry.label || 'Support');
      link.href = url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      node.appendChild(link);
    });
    return node;
  }

  /* A chip that can be taken away: the cross is a button of its own. */
  function removableChip(label, onRemove, options) {
    const opts = options || {};
    const node = el('span', 'chip chip--removable' + (opts.className ? ' ' + opts.className : ''));
    if (opts.thumb) {
      /* A tiny picture says which one it is faster than a name. */
      const thumb = el('img', 'chip-thumb');
      thumb.src = opts.thumb;
      thumb.alt = '';
      thumb.loading = 'lazy';
      node.appendChild(thumb);
    }
    if (opts.number) node.appendChild(el('span', 'chip-number', String(opts.number)));
    node.appendChild(el('span', 'chip-text', label || ''));
    const remove = el('button', 'chip-remove');
    remove.type = 'button';
    remove.appendChild(icon('close', {size: 'sm'}));
    const accessible = opts.ariaLabel || ('Remove ' + (label || ''));
    remove.setAttribute('aria-label', accessible);
    remove.setAttribute('title', accessible);
    if (opts.testid) remove.setAttribute('data-testid', opts.testid);
    if (typeof onRemove === 'function') remove.addEventListener('click', onRemove);
    node.appendChild(remove);
    return node;
  }

  /* A state in words and a dot (C04). Never colour on its own. */
  function statusBadge(word, kind) {
    const node = el('span', 'status-badge' + (kind ? ' status-badge--' + kind : ''));
    node.appendChild(el('span', 'dot'));
    node.appendChild(el('span', 'status-badge-word', word || ''));
    return node;
  }

  function icon(name, options) {
    const opts = options || {};
    if (global.Studio && global.Studio.icons) return global.Studio.icons.svg(name, opts);
    const span = el('span', 'ds-icon');
    return span;
  }

  /* ---- the lockup ------------------------------------------------------- */

  /* The words under the name. They are the same everywhere the name is. */
  const BRAND_SUBLINE = 'powered by Vollen Data';

  /* The mark of Vollen Studio: the geometric V that stands for the first
     letter. It is the shape of the file in img/brand, drawn here so it
     can take the colour of the words beside it. */
  function brandMark() {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 446 445');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    svg.setAttribute('class', 'brand-mark-svg');
    const group = document.createElementNS(ns, 'g');
    group.setAttribute('fill', 'currentColor');
    const outer = document.createElementNS(ns, 'path');
    outer.setAttribute('fill-rule', 'evenodd');
    outer.setAttribute('d', 'M0 0H446L224 445Z M82 0H366L224 284Z');
    const inner = document.createElementNS(ns, 'path');
    inner.setAttribute('d', 'M104 0H148L246 196L224 240Z');
    group.appendChild(outer);
    group.appendChild(inner);
    svg.appendChild(group);
    return svg;
  }

  /* The lockup: the V, then the rest of the name. To a screen reader the
     whole of it is one picture called Vollen Studio, so the parts inside
     it are quiet. */
  function brandLockup(options) {
    const opts = options || {};
    const node = el('span', 'brand-lockup' + (opts.className ? ' ' + opts.className : ''));
    node.setAttribute('role', 'img');
    node.setAttribute('aria-label', 'Vollen Studio');
    const mark = el('span', 'brand-mark');
    mark.setAttribute('aria-hidden', 'true');
    mark.appendChild(brandMark());
    node.appendChild(mark);
    const word = el('span', 'brand-word', 'ollen Studio');
    word.setAttribute('aria-hidden', 'true');
    node.appendChild(word);
    return node;
  }

  /* The words under the name, as a line of their own. */
  function brandSubline(className) {
    return el('p', className || 'screen-subtitle brand-subline', BRAND_SUBLINE);
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
    return node;
  }

  function mount(parent, ...children) {
    children.forEach((child) => {
      if (child === null || child === undefined) return;
      parent.appendChild(child);
    });
    return parent;
  }

  /* ---- the size picker -------------------------------------------------- */

  /* The size of a picture: a shape and a tier of the table, a size of one's
     own, or - for an edit - the size of the first picture.

     The picker keeps no table of its own. The shapes, the tiers, the pixels
     and the bounds all come from the engine as the registry publishes it,
     so a Mac that offers other sizes offers them here too.

     The choice is a small object: {mode, shape, tier, width, height}. The
     mode is 'shape' (a size of the table), 'custom' (a size of one's own)
     or 'match' (the picture follows the first one - an edit only). */

  const SIZE_SHAPES = ['square', 'portrait', 'landscape', 'wide'];
  const SIZE_TIERS = ['small', 'standard', 'large'];

  function defaultSizeValue() {
    return {
      mode: 'shape',
      shape: 'portrait',
      tier: 'standard',
      width: 832,
      height: 1216
    };
  }

  function sizeShapeIds(engine) {
    const table = engine && engine.size_table;
    if (table && Array.isArray(table.shapes) && table.shapes.length) {
      return table.shapes.map((item) => item.id);
    }
    const declared = engine && Array.isArray(engine.sizes) ? engine.sizes : [];
    const shapes = declared.map((item) => item && item.shape).filter((item) => item);
    if (shapes.length) return shapes.filter((item, index) => shapes.indexOf(item) === index);
    return SIZE_SHAPES.slice();
  }

  function sizeTierIds(engine) {
    const table = engine && engine.size_table;
    if (table && Array.isArray(table.tiers) && table.tiers.length) {
      return table.tiers.map((item) => item.id);
    }
    const declared = engine && Array.isArray(engine.sizes) ? engine.sizes : [];
    const tiers = declared.map((item) => item && item.tier).filter((item) => item);
    if (tiers.length) return tiers.filter((item, index) => tiers.indexOf(item) === index);
    return SIZE_TIERS.slice();
  }

  function sizeNameOf(engine, list, id, fallback) {
    const table = engine && engine.size_table;
    const rows = (table && table[list]) || [];
    const found = rows.filter((item) => item && item.id === id)[0];
    if (found && found.label) return found.label;
    return fallback || id;
  }

  /* A name of the size itself, when the engine has no table to say it. */
  function titleOf(id, fallback) {
    const text = String(id || '');
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : fallback;
  }

  function shapeLabel(engine, shape) {
    return sizeNameOf(engine, 'shapes', shape, titleOf(shape, 'Square'));
  }

  function tierLabel(engine, tier) {
    return sizeNameOf(engine, 'tiers', tier, titleOf(tier, 'Standard'));
  }

  /* Every size the engine offers: the whole table when it has one. */
  function engineSizes(engine) {
    const table = engine && engine.size_table;
    if (table && Array.isArray(table.sizes) && table.sizes.length) {
      return table.sizes;
    }
    return (engine && Array.isArray(engine.sizes)) ? engine.sizes : [];
  }

  /* The published size of one shape and tier, when the engine has it. */
  function publishedSize(engine, shape, tier) {
    const rows = engineSizes(engine);
    const found = rows.filter((item) =>
      item && item.shape === shape && item.tier === tier)[0];
    return found || null;
  }

  /* The bounds of a size of one's own. */
  function customBounds(engine) {
    const table = engine && engine.size_table;
    const custom = (table && table.custom) || null;
    return {
      min: custom && custom.min ? custom.min : 256,
      max: custom && custom.max ? custom.max : 2048,
      step: custom && custom.step ? custom.step : 32,
      warn: custom && custom.warn_megapixels ? custom.warn_megapixels : 2
    };
  }

  function clampSide(value, bounds) {
    let side = Number(value);
    if (!isFinite(side)) return bounds.min;
    side = Math.round(side / bounds.step) * bounds.step;
    if (side < bounds.min) return bounds.min;
    if (side > bounds.max) return bounds.max;
    return side;
  }

  function sizeMegapixels(width, height) {
    return (Number(width) || 0) * (Number(height) || 0) / 1000000;
  }

  /* The one line that says the size: the shape and a number. */
  function sizeSummary(value, engine) {
    if (!value) return '';
    if (value.mode === 'match') return 'Same as the picture';
    if (value.mode === 'custom') {
      return 'Custom ' + value.width + ' × ' + value.height;
    }
    const label = shapeLabel(engine, value.shape);
    const width = Number(value.width) || 0;
    const height = Number(value.height) || 0;
    if (!width || !height) return label;
    return label + ' ' + Math.min(width, height);
  }

  /* The choice the saved default describes. */
  function sizeValueOf(defaults) {
    const stored = defaults || {};
    const shape = stored.shape || 'portrait';
    const tier = stored.tier || 'standard';
    const customWidth = typeof stored.custom_width === 'number' ? stored.custom_width : null;
    const customHeight = typeof stored.custom_height === 'number' ? stored.custom_height : null;
    if (customWidth && customHeight) {
      return {
        mode: 'custom',
        shape: shape,
        tier: tier,
        width: customWidth,
        height: customHeight
      };
    }
    return {
      mode: 'shape',
      shape: shape,
      tier: tier,
      width: typeof stored.width === 'number' ? stored.width : 832,
      height: typeof stored.height === 'number' ? stored.height : 1216
    };
  }

  /* What the saved default becomes when this choice is made. */
  function sizeDefaultsOf(value) {
    if (!value) return {};
    const custom = value.mode === 'custom';
    return {
      shape: value.shape,
      tier: value.tier,
      width: value.width,
      height: value.height,
      custom_width: custom ? value.width : null,
      custom_height: custom ? value.height : null
    };
  }

  /* The picker itself. It draws the choice it is given and asks for the
     next one: the screen keeps the choice and draws the picker again.

     It is built from two parts, so that a screen may show them apart:
     the shape and the size stay at the top of the picture options, and a
     size of one's own waits under "More". */
  function sizePicker(options) {
    const opts = options || {};
    const box = el('div', 'settings-group');

    /* The first choice of an edit: the picture follows the first one. */
    if (opts.match) {
      const matchRow = el('div', 'chips');
      const match = button('chip', 'Match first picture', () => {
        sizeOnChange(opts)({
          mode: 'match',
          shape: sizeValue(opts).shape,
          tier: sizeValue(opts).tier,
          width: sizeValue(opts).width,
          height: sizeValue(opts).height
        });
      });
      match.setAttribute('data-testid', sizeTestid(opts) + '-match');
      if (sizeValue(opts).mode === 'match') match.classList.add('is-on');
      matchRow.appendChild(match);
      box.appendChild(matchRow);
    }

    sizeTierRows(opts).forEach((node) => box.appendChild(node));
    sizeCustomRows(opts).forEach((node) => box.appendChild(node));
    return box;
  }

  /* The choice the picker is given. */
  function sizeValue(opts) {
    return (opts && opts.value) || defaultSizeValue();
  }

  /* The name the chips of the picker carry. */
  function sizeTestid(opts) {
    return (opts && opts.testid) || 'size';
  }

  /* The way a new size is asked for. */
  function sizeOnChange(opts) {
    return typeof opts.onChange === 'function' ? opts.onChange : function () {};
  }

  /* The shape and the size of a picture: two rows of chips. They are the
     part of the size that every picture has, and they stay at the top of
     the picture options. */
  function sizeTierRows(options) {
    const opts = options || {};
    const engine = opts.engine || null;
    const value = sizeValue(opts);
    const onChange = sizeOnChange(opts);
    const testid = sizeTestid(opts);
    /* The name the tier chips carry. It may name the size itself, so that
       a screen that used to name every size still finds them. */
    const tierTestid = opts.tierTestid || (testid + '-tier');
    const nodes = [];

    /* The shape: what the picture looks like. */
    const shapeRow = el('div', 'chips');
    sizeShapeIds(engine).forEach((shape) => {
      const chip = button('chip', shapeLabel(engine, shape), () => {
        const published = publishedSize(engine, shape, value.tier);
        onChange({
          mode: 'shape',
          shape: shape,
          tier: value.tier,
          width: published ? published.width : value.width,
          height: published ? published.height : value.height
        });
      });
      chip.setAttribute('data-testid', testid + '-shape');
      if (value.mode === 'shape' && value.shape === shape) chip.classList.add('is-on');
      shapeRow.appendChild(chip);
    });
    nodes.push(el('div', 'field-label', 'Shape'));
    nodes.push(shapeRow);

    /* The tier: how big it is. The pixels under the name belong to the
       shape that is chosen. */
    const tierRow = el('div', 'chips');
    let published = 0;
    /* The pixels live behind an info button, so the chips stay short. */
    const facts = [];
    sizeTierIds(engine).forEach((tier) => {
      const size = publishedSize(engine, value.shape, tier);
      const chip = button('chip', '', () => {
        if (!size) return;
        onChange({
          mode: 'shape',
          shape: value.shape,
          tier: tier,
          width: size.width,
          height: size.height
        });
      });
      chip.appendChild(el('span', 'chip-label', tierLabel(engine, tier)));
      if (size) {
        published += 1;
        chip.setAttribute('title', size.width + ' × ' + size.height);
        /* A size this Mac has not made is still allowed; the info line
           says so, and a small mark on the chip hints at it. */
        if (size.proven === false) chip.classList.add('chip--untested');
        facts.push(tierLabel(engine, tier) + ' ' + size.width + ' × ' + size.height +
          (size.proven === false ? ' (not tested here)' : ''));
      }
      chip.setAttribute('data-testid', typeof tierTestid === 'function'
        ? tierTestid(size, tier)
        : tierTestid);
      if (size) chip.setAttribute('data-size', size.width + 'x' + size.height);
      if (value.mode === 'shape' && value.tier === tier && size) {
        chip.classList.add('is-on');
      }
      tierRow.appendChild(chip);
    });
    const sizeHead = el('div', 'row size-head');
    sizeHead.appendChild(el('span', 'field-label', 'Size'));
    const factsLine = el('div', 'settings-note size-facts');
    factsLine.textContent = facts.join(' · ');
    factsLine.hidden = true;
    factsLine.setAttribute('data-testid', testid + '-facts');
    const info = iconButton('info', 'Sizes in pixels', () => {
      factsLine.hidden = !factsLine.hidden;
      info.setAttribute('aria-expanded', String(!factsLine.hidden));
    }, {size: 'sm', className: 'icon-btn--sm', testid: testid + '-info'});
    info.setAttribute('aria-expanded', 'false');
    if (facts.length) sizeHead.appendChild(info);
    nodes.push(sizeHead);
    nodes.push(tierRow);
    nodes.push(factsLine);
    if (!published) {
      nodes.push(el('div', 'settings-note', 'This service has no sizes of its own.'));
    }
    return nodes;
  }

  /* A size of one's own: the chip that asks for it, the two boxes when
     it is asked for, and the warning a big picture carries. It waits
     under "More" in the picture options. */
  function sizeCustomRows(options) {
    const opts = options || {};
    const engine = opts.engine || null;
    const value = sizeValue(opts);
    const onChange = sizeOnChange(opts);
    const testid = sizeTestid(opts);
    const bounds = customBounds(engine);
    const nodes = [];

    /* A size of one's own. */
    const customRow = el('div', 'chips');
    const custom = button('chip', 'Custom', () => {
      const size = publishedSize(engine, value.shape, value.tier);
      onChange({
        mode: 'custom',
        shape: value.shape,
        tier: value.tier,
        width: value.mode === 'custom' ? value.width : (size ? size.width : value.width),
        height: value.mode === 'custom' ? value.height : (size ? size.height : value.height)
      });
    });
    custom.setAttribute('data-testid', testid + '-custom');
    if (value.mode === 'custom') custom.classList.add('is-on');
    customRow.appendChild(custom);
    nodes.push(customRow);

    if (value.mode === 'custom') {
      const row = el('div', 'row');
      const widthInput = el('input', 'input');
      widthInput.type = 'number';
      widthInput.min = String(bounds.min);
      widthInput.max = String(bounds.max);
      widthInput.step = String(bounds.step);
      widthInput.value = String(value.width);
      widthInput.setAttribute('data-testid', testid + '-width');
      widthInput.addEventListener('change', () => {
        onChange({
          mode: 'custom',
          shape: value.shape,
          tier: value.tier,
          width: clampSide(widthInput.value, bounds),
          height: value.height
        });
      });
      const heightInput = el('input', 'input');
      heightInput.type = 'number';
      heightInput.min = String(bounds.min);
      heightInput.max = String(bounds.max);
      heightInput.step = String(bounds.step);
      heightInput.value = String(value.height);
      heightInput.setAttribute('data-testid', testid + '-height');
      heightInput.addEventListener('change', () => {
        onChange({
          mode: 'custom',
          shape: value.shape,
          tier: value.tier,
          width: value.width,
          height: clampSide(heightInput.value, bounds)
        });
      });
      row.appendChild(widthInput);
      row.appendChild(heightInput);
      nodes.push(row);
    }

    /* A big picture may take longer than the time above, and it may come
       out different from the usual ones. */
    if (sizeMegapixels(value.width, value.height) > bounds.warn) {
      nodes.push(el('div', 'status status--warn',
        'That is a big picture. It may take longer than the time above, ' +
        'and it may look different.'));
    }
    return nodes;
  }

  /* ---- the lengths of a clip --------------------------------------------- */

  /* The lengths a model of a clip may be made in, as the chips show them:
     the ones the model declares, or a short list when it declares many. A
     model that takes fifteen lengths does not get fifteen chips. */
  const SHORT_LENGTHS = [1, 2, 4, 6, 8, 10, 15];
  const MANY_LENGTHS = 6;

  function lengthChoicesOf(durations) {
    const declared = Array.isArray(durations) ? durations : [];
    if (declared.length <= MANY_LENGTHS) return declared;
    return SHORT_LENGTHS.filter((seconds) => declared.indexOf(seconds) >= 0);
  }

  /* ---- the picture options ---------------------------------------------- */

  /* A service may publish each model/quality pair as an engine. When every
     label says both parts, turn the long engine list into the two choices a
     person is actually making. The original choices are kept intact so the
     picked value remains the engine id. */
  function groupEngineChoices(choices, value) {
    const source = Array.isArray(choices) ? choices : [];
    const parsed = [];
    for (let index = 0; index < source.length; index += 1) {
      const choice = source[index];
      const parts = String((choice && choice.label) || '').split(' · ');
      if (parts.length !== 2 || !parts[0].trim() || !parts[1].trim()) return null;
      parsed.push({
        choice: choice,
        model: parts[0].trim(),
        quality: parts[1].trim()
      });
    }

    const models = [];
    parsed.forEach((item) => {
      let model = models.filter((entry) => entry.label === item.model)[0];
      if (!model) {
        model = {label: item.model, choices: []};
        models.push(model);
      }
      model.choices.push(item);
    });
    if (models.length < 2) return null;

    const selected = parsed.filter((item) => item.choice.id === value)[0] || parsed[0];
    const selectedModel = models.filter((entry) => entry.label === selected.model)[0];
    return {
      model: selected.model,
      quality: selected.quality,
      models: models.map((entry) => {
        const sameQuality = entry.choices.filter((item) =>
          item.quality === selected.quality)[0];
        return {
          label: entry.label,
          choice: (sameQuality || entry.choices[0]).choice
        };
      }),
      qualities: selectedModel.choices.map((item) => ({
        label: item.quality,
        choice: item.choice
      }))
    };
  }

  /* The options of one picture: where it runs, which engine draws it, how
     big it is, the LoRAs it carries and the rest under "More".

     The screens that make a picture share this one builder - Quick
     Create, Photo edits and the reference card - so that the words and
     the shape are the same everywhere.

     Every part is optional:

       runOn:   {choices, value, onPick, testid, note, empty}
       engines: {choices, value, onPick, testid, hidden}
       size:    {engine, value, match, onChange, testid}
       lora:    {node, count, testid}
       groups:  [{title, node, testid}]
       more:    [nodes]
       summary: [{label, value, testid}]

     A choice is {id, label, hint, reason}. A group with one choice in it
     is not shown: one destination is not a choice. The summary always is. */
  function pictureOptions(options) {
    const opts = options || {};
    const body = el('div', 'picture-options');
    body.setAttribute('data-testid', opts.testid || 'picture-options');

    /* Where the picture runs. */
    if (opts.runOn) {
      const run = opts.runOn;
      const choices = run.choices || [];
      const group = el('div', 'settings-group');
      group.setAttribute('data-testid', (run.testid || 'picture-options') + '-run');
      group.appendChild(el('div', 'settings-group-title', run.title || 'Run on'));
      const row = el('div', 'chips');
      choices.forEach((choice) => {
        const chip = button('chip', choice.label, () => {
          if (typeof run.onPick === 'function') run.onPick(choice);
        });
        chip.setAttribute('data-testid', run.testid || 'picture-options-run');
        chip.setAttribute('data-option-id', String(choice.id));
        if (choice.hint) chip.setAttribute('title', choice.hint);
        if (choice.id === run.value) chip.classList.add('is-on');
        row.appendChild(chip);
      });
      group.appendChild(row);
      if (!choices.length && run.empty) {
        group.appendChild(el('span', 'field-hint', run.empty));
      }
      /* What a service costs is never hidden: it is the warning the
         operator needs before the picture leaves this Mac. */
      if (run.note) group.appendChild(el('div', 'field-hint', run.note));
      /* One destination is not a choice: the group goes away, and the
         summary below says where the picture goes. */
      group.hidden = choices.length === 1 && !run.note;
      body.appendChild(group);
    }

    /* The engine that draws the picture. */
    if (opts.engines) {
      const eng = opts.engines;
      const group = el('div', 'settings-group');
      group.setAttribute('data-testid', (eng.testid || 'picture-options') + '-engine');
      const grouped = groupEngineChoices(eng.choices, eng.value);

      function engineChip(choice, label, selected) {
        const chip = button('chip', label, () => {
          if (typeof eng.onPick === 'function') eng.onPick(choice);
        });
        chip.setAttribute('data-testid', eng.testid || 'picture-options-engine');
        chip.setAttribute('data-option-id', String(choice.id));
        if (choice.hint) chip.setAttribute('title', choice.hint);
        const reason = choice.reason;
        if (reason) {
          chip.disabled = true;
          chip.setAttribute('aria-disabled', 'true');
          chip.setAttribute('title', reason);
          /* The reason sits in the chip it belongs to, like a size's pixels. */
          chip.appendChild(el('span', 'chip-note', reason));
        }
        if (selected) chip.classList.add('is-on');
        return chip;
      }

      if (grouped) {
        group.appendChild(el('div', 'settings-group-title', 'Model'));
        const modelRow = el('div', 'chips');
        grouped.models.forEach((entry) => {
          modelRow.appendChild(engineChip(
            entry.choice, entry.label, entry.label === grouped.model));
        });
        group.appendChild(modelRow);

        group.appendChild(el('div', 'settings-group-title', 'Quality'));
        const qualityRow = el('div', 'chips');
        grouped.qualities.forEach((entry) => {
          qualityRow.appendChild(engineChip(
            entry.choice, entry.label, entry.choice.id === eng.value));
        });
        group.appendChild(qualityRow);
      } else {
        group.appendChild(el('div', 'settings-group-title', eng.title || 'Engine'));
        const row = el('div', 'chips');
        (eng.choices || []).forEach((choice) => {
          row.appendChild(engineChip(choice, choice.label, choice.id === eng.value));
        });
        group.appendChild(row);
      }
      group.hidden = eng.hidden === true;
      body.appendChild(group);
    }

    /* The size of the picture: the shape and the size itself. */
    if (opts.size) {
      const size = opts.size;
      const value = sizeValue(size);
      const group = el('div', 'settings-group');
      group.setAttribute('data-testid', (size.testid || 'picture-options') + '-size');
      group.appendChild(el('div', 'settings-group-title', 'Size'));
      /* An edit may follow its first picture instead of taking a size of
         its own. A picture from words always takes one. */
      if (size.match) {
        const matchRow = el('div', 'chips');
        const match = button('chip', 'Match first picture', () => {
          sizeOnChange(size)({
            mode: 'match',
            shape: value.shape,
            tier: value.tier,
            width: value.width,
            height: value.height
          });
        });
        match.setAttribute('data-testid', sizeTestid(size) + '-match');
        if (value.mode === 'match') match.classList.add('is-on');
        matchRow.appendChild(match);
        group.appendChild(matchRow);
      }
      sizeTierRows(size).forEach((node) => group.appendChild(node));
      body.appendChild(group);
    }

    /* The LoRAs of the operator. They wait folded: one line says how
       many ride the picture, and the line opens the chips. */
    if (opts.lora && opts.lora.node) {
      const lora = opts.lora;
      const count = typeof lora.count === 'function'
        ? lora.count()
        : Number(lora.count || 0);
      const group = el('div', 'settings-group');
      group.setAttribute('data-testid', 'picture-options-lora');
      group.appendChild(el('div', 'settings-group-title', 'LoRA'));
      const box = el('details', 'step step--quiet');
      box.setAttribute('data-testid', lora.testid || 'picture-options-lora');
      box.appendChild(el('summary', '', typeof lora.summary === 'function'
        ? lora.summary(count)
        : loraSummary(count)));
      const inner = el('div', 'step-body');
      box.appendChild(inner);
      inner.appendChild(lora.node);
      group.appendChild(box);
      body.appendChild(group);
    }

    /* The rows of the tool itself. A tool with settings of its own - a
       template, a fast mode, a shape - gives them here, each one in a
       group with its own name, and the picture options around them stay
       the same on every screen. */
    if (opts.groups && opts.groups.length) {
      opts.groups.forEach((entry) => {
        if (!entry || !entry.node) return;
        const group = el('div', 'settings-group');
        if (entry.testid) group.setAttribute('data-testid', entry.testid);
        if (entry.title) {
          group.appendChild(el('div', 'settings-group-title', entry.title));
        }
        group.appendChild(entry.node);
        body.appendChild(group);
      });
    }

    /* The rest: a size of one's own, the speed LoRA, the seed. */
    if (opts.more && opts.more.length) {
      const more = el('details', 'step step--quiet');
      more.setAttribute('data-testid', opts.moreTestid || 'picture-options-more');
      more.appendChild(el('summary', '', opts.moreLabel || 'More'));
      const inner = el('div', 'step-body');
      more.appendChild(inner);
      opts.more.forEach((node) => {
        if (node) inner.appendChild(node);
      });
      body.appendChild(more);
    }

    /* Where the picture goes, what leaves this Mac and how long it
       takes. This is never hidden. */
    if (opts.summary && opts.summary.length) {
      const group = el('div', 'settings-group');
      group.setAttribute('data-testid', 'picture-options-summary');
      group.appendChild(el('div', 'settings-group-title', 'Summary'));
      const list = el('div', 'definition-list');
      opts.summary.forEach((entry) => {
        const line = el('div', 'definition-row');
        line.appendChild(el('span', 'definition-term', entry.label));
        const cell = el('span', 'definition-value');
        cell.textContent = entry.value === undefined || entry.value === null || entry.value === ''
          ? '—'
          : String(entry.value);
        if (entry.testid) cell.setAttribute('data-testid', entry.testid);
        line.appendChild(cell);
        list.appendChild(line);
      });
      group.appendChild(list);
      body.appendChild(group);
    }

    return body;
  }

  /* The one line of the LoRAs: how many ride the picture. */
  function loraSummary(count) {
    const number = Number(count) || 0;
    if (!number) return 'No LoRAs on';
    return number + (number === 1 ? ' LoRA on' : ' LoRAs on');
  }

  /* ---- the one gear ---------------------------------------------------- */

  /* Every tool that makes a picture carries one gear, and the gear opens
     the picture options: the same sheet, in the same place, in the same
     shape. The words of the gear are the same too, so that a screen
     reader says the same thing on every screen.

     A tool that makes something else says so: the clip tool opens the
     sheet of "Video options" instead. The title is the one word that
     changes.

     `options.paint(host)` fills the sheet, `options.refresh()` fills it
     again when a setting has changed, and `options.close()` puts it away. */
  function optionsPanel(options) {
    const opts = options || {};
    /* The words of the sheet: "Picture options" everywhere, and "Video
       options" on the tool that makes a clip. */
    const title = opts.title || 'Picture options';
    let sheet = null;
    let host = null;

    function refresh() {
      if (!host) return;
      clear(host);
      if (typeof opts.paint === 'function') opts.paint(host);
    }

    function open() {
      /* The options are already open: they are not opened twice. */
      if (sheet) {
        refresh();
        return sheet;
      }
      /* The picture options are a sheet of their own: the page behind it
         stays visible, and the words scroll inside it. The Close is in
         the header of the sheet, and nowhere else. */
      host = el('div', 'stack');
      host.style.display = 'flex';
      host.style.flexDirection = 'column';
      host.style.gap = 'var(--studio-space-3)';
      sheet = openSheet({
        title: title,
        body: host,
        size: 'auto',
        closeTestid: opts.closeTestid || 'picture-options-close',
        onClose: function () {
          sheet = null;
          host = null;
        }
      });
      refresh();
      return sheet;
    }

    function close() {
      if (!sheet) return;
      closeDialog(sheet.dialog);
      sheet = null;
      host = null;
    }

    const gear = iconButton('settings', title, open, {
      testid: opts.testid || 'picture-options'
    });
    gear.setAttribute('data-open-settings-card', 'true');

    return {
      gear: gear,
      open: open,
      refresh: refresh,
      close: close,
      /* The words of the open sheet, and the sheet itself. */
      host: function () { return host; },
      sheet: function () { return sheet; }
    };
  }

  /* ---- formatting ------------------------------------------------------- */

  /* The time zone of the operator: the times of the jobs and of the
     gallery are told in it. The shipped zone is used when the
     preferences have not been read yet. */
  function timeZone() {
    const stored = (StudioMac.state && typeof StudioMac.state.preferences === 'function')
      ? StudioMac.state.preferences()
      : null;
    const zone = (stored && stored.time_zone) ? String(stored.time_zone) : '';
    return zone || 'America/New_York';
  }

  const fmt = {
    bytes: function (value) {
      if (typeof value !== 'number' || !isFinite(value)) return 'an unknown amount';
      const units = ['bytes', 'KB', 'MB', 'GB', 'TB'];
      let size = value;
      let index = 0;
      while (size >= 1024 && index < units.length - 1) {
        size = size / 1024;
        index += 1;
      }
      const rounded = index === 0 ? Math.round(size) : Math.round(size * 10) / 10;
      return rounded + ' ' + units[index];
    },
    when: function (iso) {
      if (!iso) return '';
      const then = new Date(iso);
      if (isNaN(then.getTime())) return '';
      const seconds = Math.max(0, Math.round((Date.now() - then.getTime()) / 1000));
      if (seconds < 60) return 'just now';
      const minutes = Math.round(seconds / 60);
      if (minutes < 60) return minutes + (minutes === 1 ? ' minute ago' : ' minutes ago');
      const hours = Math.round(minutes / 60);
      if (hours < 24) return hours + (hours === 1 ? ' hour ago' : ' hours ago');
      const days = Math.round(hours / 24);
      return days + (days === 1 ? ' day ago' : ' days ago');
    },
    /* The moment a thing happened, in the time zone of the operator:
       "Nov 27, 2026, 9:14 PM EST". An empty string says nothing: a
       missing or a broken time is never shown as a moment. */
    dateTime: function (iso) {
      if (!iso) return '';
      const then = new Date(iso);
      if (isNaN(then.getTime())) return '';
      let parts;
      try {
        parts = new Intl.DateTimeFormat('en-US', {
          timeZone: timeZone(),
          year: 'numeric',
          month: 'short',
          day: 'numeric',
          hour: 'numeric',
          minute: '2-digit',
          timeZoneName: 'short'
        }).formatToParts(then);
      } catch (err) {
        /* A zone this browser does not know says nothing. */
        return '';
      }
      const found = {};
      parts.forEach((part) => {
        if (part.type === 'literal') return;
        if (found[part.type] === undefined) found[part.type] = part.value;
      });
      if (!found.year || !found.month || !found.day || !found.hour) return '';
      const clock = found.hour + ':' + (found.minute || '00');
      const meridiem = found.dayPeriod ? ' ' + found.dayPeriod : '';
      const zone = found.timeZoneName ? ' ' + found.timeZoneName : '';
      return found.month + ' ' + found.day + ', ' + found.year + ', ' +
        clock + meridiem + zone;
    },
    /* The compact length on every clip tile: minutes and two-digit
       seconds, including clips shorter than a minute. */
    clipLength: function (milliseconds) {
      const total = Math.max(0, Math.round((Number(milliseconds) || 0) / 1000));
      const minutes = Math.floor(total / 60);
      const seconds = total % 60;
      return minutes + ':' + (seconds < 10 ? '0' : '') + seconds;
    },
    count: function (value) {
      return typeof value === 'number' ? String(value) : '0';
    },

    /* The time that has been going by, as minutes and seconds. */
    clock: function (seconds) {
      const total = Math.max(0, Math.floor(Number(seconds) || 0));
      const minutes = Math.floor(total / 60);
      const rest = total % 60;
      return minutes + ':' + (rest < 10 ? '0' : '') + rest;
    },

    /* The words for a stretch of time: "under a minute", "5 min",
       "19-24 min". The low end rounds down and the high end rounds up,
       so the words never promise more than the time there is. */
    rangeWords: function (low_s, high_s) {
      const low = Math.max(0, Number(low_s) || 0);
      const high = Math.max(low, Number(high_s) || 0);
      if (high < 60) return 'under a minute';
      const lowMinutes = Math.max(1, Math.floor(low / 60));
      const highMinutes = Math.max(lowMinutes, Math.round(high / 60));
      if (lowMinutes === highMinutes) return lowMinutes + ' min';
      return lowMinutes + '-' + highMinutes + ' min';
    },

    /* How long a render takes, in words: "about 5 min", "about 19-24 min". */
    range: function (low_s, high_s) {
      const words = fmt.rangeWords(low_s, high_s);
      if (words === 'under a minute') return words;
      return 'about ' + words;
    },

    /* One number of minutes, never zero: "5 min". */
    minutes: function (seconds) {
      const total = Math.max(0, Math.floor(Number(seconds) || 0));
      return Math.max(1, Math.round(total / 60)) + ' min';
    },

    /* How long the work has been going on, and how much of it is left.
       The estimate says what this Mac expects; when the work goes past
       it, the line says so instead of promising a time that has passed. */
    working: function (startedAt, estimate, progress) {
      const elapsed = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
      const text = 'Working… ' + fmt.clock(elapsed);
      /* A job that says how far it has come ("Piece 3 of 12, about 4 min
         left") is believed over any estimate. */
      if (progress) return text + ' · ' + progress;
      const info = estimate || {};
      const expected = Number(info.estimate_s) || 0;
      const high = Number(info.high_s) || 0;
      if (!expected && !high) return text;
      if (elapsed < expected) {
        const left = Math.max(1, Math.ceil((expected - elapsed) / 60));
        return text + ' · about ' + left + ' min left';
      }
      if (elapsed < high) return text + ' · almost done';
      return text + ' · taking longer than usual';
    },

    /* The place of a job in the queue: "1st", "2nd", "3rd", "11th". */
    ordinal: function (position) {
      const value = Math.floor(Number(position) || 0);
      if (value <= 0) return '';
      const rest = value % 100;
      let suffix = 'th';
      if (rest < 11 || rest > 13) {
        const one = value % 10;
        if (one === 1) suffix = 'st';
        else if (one === 2) suffix = 'nd';
        else if (one === 3) suffix = 'rd';
      }
      return value + suffix;
    },

    /* How long a job may still wait, in words. It is always an estimate:
       "starting soon", "about 6 min", "about 1 h 10 min". */
    eta: function (seconds) {
      if (seconds === null || seconds === undefined) return '';
      const total = Math.max(0, Math.floor(Number(seconds) || 0));
      if (total < 60) return 'starting soon';
      const minutes = Math.round(total / 60);
      if (minutes < 60) return 'about ' + fmt.minutes(total);
      const hours = Math.floor(minutes / 60);
      const rest = minutes % 60;
      if (rest) return 'about ' + hours + ' h ' + rest + ' min';
      return 'about ' + hours + ' h';
    },

    /* The line a waiting job shows: "Waiting · 2nd in line · about 6 min". */
    waiting: function (job) {
      if (!job) return 'Waiting';
      const parts = ['Waiting'];
      const place = fmt.ordinal(job.queue_position);
      if (place) parts.push(place + ' in line');
      const eta = fmt.eta(job.eta_s);
      if (eta) parts.push(eta);
      return parts.join(' · ');
    },

    /* The line a running job shows: "Running · 2:14 · about 3 min
       left". The time left comes from the job's estimate; past it, the
       job is "almost done". */
    running: function (job, now) {
      const started = job && job.started_at ? Date.parse(job.started_at) : NaN;
      const clock = typeof now === 'number' ? now : Date.now();
      const seconds = isNaN(started)
        ? 0
        : Math.max(0, Math.floor((clock - started) / 1000));
      const parts = ['Running', fmt.clock(seconds)];
      if (job && job.progress_text) {
        parts.push(job.progress_text);
        return parts.join(' · ');
      }
      const left = fmt.left(job && job.estimate_s, seconds);
      if (left) parts.push(left);
      return parts.join(' · ');
    },

    /* What is left of an estimate: "about 3 min left", "under a minute
       left", "almost done". Nothing when there is no estimate. */
    left: function (estimate, elapsed) {
      const total = Number(estimate);
      if (!(total > 0)) return '';
      const remaining = total - Math.max(0, Number(elapsed) || 0);
      if (remaining <= 0) return 'almost done';
      if (remaining < 60) return 'under a minute left';
      return 'about ' + Math.ceil(remaining / 60) + ' min left';
    }
  };

  /* ---- states ----------------------------------------------------------- */

  function emptyState(text, action) {
    const box = el('div', 'empty-state');
    box.appendChild(el('div', '', text));
    if (action) box.appendChild(action);
    return box;
  }

  function errorPanel(message, onRetry, retryLabel) {
    const box = el('div', 'error-panel');
    box.setAttribute('role', 'alert');
    box.appendChild(el('div', '', message));
    if (typeof onRetry === 'function') {
      box.appendChild(button('ds-btn ds-btn--secondary', retryLabel || 'Try again', onRetry));
    }
    return box;
  }

  function skeletons(count) {
    const box = el('div', 'tool-grid');
    for (let index = 0; index < count; index += 1) {
      box.appendChild(el('div', 'skeleton'));
    }
    return box;
  }

  /* The state of a job that waits for its turn: where it stands in the
     queue and how long it may wait. */
  function waitingState(job, options) {
    const opts = options || {};
    const node = el('span', 'queue-waiting' + (opts.className ? ' ' + opts.className : ''));
    node.setAttribute('data-testid', opts.testid || 'queue-waiting');
    node.textContent = fmt.waiting(job);
    return node;
  }

  /* A short message. It may carry one action, for instance an Undo. */
  function toast(message, kind, options) {
    const opts = options || {};
    const root = document.getElementById('toast-root');
    if (!root) return;
    const node = el('div', 'toast' + (kind ? ' toast--' + kind : ''));
    node.appendChild(el('span', 'toast-text', message));
    if (opts.actionLabel && typeof opts.onAction === 'function') {
      const action = button('toast-action', opts.actionLabel, () => {
        opts.onAction();
        if (node.parentNode) node.parentNode.removeChild(node);
      });
      action.setAttribute('data-testid', 'toast-action');
      node.appendChild(action);
    }
    root.appendChild(node);
    global.setTimeout(() => {
      if (node.parentNode) node.parentNode.removeChild(node);
    }, opts.duration || 4000);
  }

  /* ---- the failures that must not be lost ------------------------------- */

  /* The failures that are on now, and the jobs that were already said.
     A failure is said once: it is not said again at the next poll, and
     it does not come back after the operator has dismissed it. The list
     of the jobs that were said is kept in memory, for this visit only:
     there is no setting and no cache of it. */
  const failures = {
    pending: [],
    seen: new Set(),
    host: null
  };

  /* The place the failures live. It is outside the screen that is on
     now: a failure belongs to no screen, and it waits there until the
     operator deals with it. */
  function failureHost() {
    if (failures.host) return failures.host;
    const node = el('div', 'failure-notices');
    node.setAttribute('data-testid', 'failure-notices');
    node.setAttribute('role', 'status');
    node.setAttribute('aria-live', 'polite');
    node.hidden = true;
    const parent = document.body || document.documentElement;
    if (parent) parent.appendChild(node);
    failures.host = node;
    return node;
  }

  /* The reason of a failure: its first line, and nothing else. */
  function firstLine(text) {
    const lines = String(text === undefined || text === null ? '' : text).split(/[\r\n]/);
    return String(lines[0] || '').trim();
  }

  /* One failure that is on now: what failed, where it failed, why it
     failed, and the way to see the job of it. */
  function failureNotice(failure) {
    const note = el('div', 'failure-notice');
    note.setAttribute('data-testid', 'failure-notice');
    note.setAttribute('data-job-id', failure.jobId);
    const words = el('div', 'grow');
    words.appendChild(el('div', 'failure-notice-title', failure.title));
    if (failure.reason) {
      words.appendChild(el('div', 'failure-notice-reason', failure.reason));
    }
    note.appendChild(words);
    const actions = el('div', 'row');
    actions.appendChild(button('ds-btn ds-btn--secondary ds-btn--sm', 'See why', () => {
      if (StudioMac.jobDetail && typeof StudioMac.jobDetail.open === 'function') {
        StudioMac.jobDetail.open(failure.jobId);
      }
    }, {testid: 'failure-notice-why'}));
    actions.appendChild(button('ds-btn ds-btn--ghost ds-btn--sm', 'Dismiss', () => {
      dismissFailures();
    }, {testid: 'failure-notice-dismiss'}));
    note.appendChild(actions);
    return note;
  }

  /* More than one failure at a time: they are counted, and the operator
     is sent to the ones that failed. */
  function failedJobsNotice(count) {
    const note = el('div', 'failure-notice');
    note.setAttribute('data-testid', 'failure-notice');
    const words = el('div', 'grow');
    words.appendChild(el('div', 'failure-notice-title', count + ' jobs failed'));
    note.appendChild(words);
    const actions = el('div', 'row');
    actions.appendChild(button('ds-btn ds-btn--secondary ds-btn--sm', 'See them', () => {
      seeFailedJobs();
    }, {testid: 'failure-notice-them'}));
    actions.appendChild(button('ds-btn ds-btn--ghost ds-btn--sm', 'Dismiss', () => {
      dismissFailures();
    }, {testid: 'failure-notice-dismiss'}));
    note.appendChild(actions);
    return note;
  }

  /* The jobs that failed: the gallery opens on them. */
  function seeFailedJobs() {
    if (StudioMac.state && typeof StudioMac.state.setGalleryFilter === 'function') {
      StudioMac.state.setGalleryFilter('unfinished');
    }
    if (StudioMac.router && typeof StudioMac.router.go === 'function') {
      StudioMac.router.go('#gallery');
    }
  }

  /* The failures that are on now are let go. The ones that come after
     this are new, and they are said then. */
  function dismissFailures() {
    failures.pending = [];
    paintFailures();
    /* Dismissed means seen: the Gallery badge and the next visit do not
       bring these failures back. They stay under Didn't finish. */
    if (StudioMac.state && typeof StudioMac.state.markUnfinishedSeen === 'function') {
      StudioMac.state.markUnfinishedSeen();
    }
    global.document.querySelectorAll('[data-testid="nav-gallery-badge"]').forEach((node) => {
      node.hidden = true;
    });
  }

  function paintFailures() {
    const host = failureHost();
    clear(host);
    if (!failures.pending.length) {
      host.hidden = true;
      return;
    }
    host.hidden = false;
    if (failures.pending.length === 1) {
      host.appendChild(failureNotice(failures.pending[0]));
      return;
    }
    host.appendChild(failedJobsNotice(failures.pending.length));
  }

  /* One failure, said once. A job that was already said is not said
     again, and it does not come back after it was dismissed. */
  function addFailure(failure) {
    if (!failure || !failure.jobId) return false;
    const id = String(failure.jobId);
    if (failures.seen.has(id)) return false;
    failures.seen.add(id);
    failures.pending.push({
      jobId: id,
      title: String(failure.title || 'A job failed'),
      reason: firstLine(failure.reason)
    });
    paintFailures();
    return true;
  }

  /* ---- the guide -------------------------------------------------------- */

  /* The link to the page of the guide that belongs to a screen, as the
     small "?" button that sits in the header. The words stay in the name
     of the button. */
  function guideButton(page, label) {
    const link = el('a', 'icon-btn guide-btn');
    link.href = page === 'index' ? '/guide/' : '/guide/' + page;
    link.setAttribute('data-testid', 'guide-link');
    const accessible = label || 'How to use this';
    link.setAttribute('aria-label', accessible);
    link.setAttribute('title', accessible);
    link.appendChild(icon('help', {size: 'md'}));
    return link;
  }

  /* ---- work that is being made ----------------------------------------- */

  /* Where the id of the work a screen has in hand is kept, so that coming
     back to the screen finds that work again instead of a new one. */
  const WORK_KEYS = {
    create: 'studio-mac-create-work',
    animate: 'studio-mac-animate-work',
    editVideo: 'studio-mac-edit-video-work',
    edits: 'studio-mac-photo-edits-work',
    card: 'studio-mac-refcard-work',
    pose: 'studio-mac-libraries-pose-work'
  };

  function saveWork(key, value) {
    try {
      global.sessionStorage.setItem(key, JSON.stringify(value));
    } catch (err) {
      /* this page only */
    }
  }

  function readWork(key) {
    try {
      const raw = global.sessionStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (err) {
      return null;
    }
  }

  function clearWork(key) {
    try {
      global.sessionStorage.removeItem(key);
    } catch (err) {
      /* this page only */
    }
  }

  /* The status of a job that is being made: the time that has gone by,
     the time that is left, and - when the Mac stops answering - a way to
     try again without starting the work over. */
  function workingStatus(options) {
    const opts = options || {};
    const box = el('div', 'stack');
    box.style.display = 'flex';
    box.style.flexDirection = 'column';
    box.style.gap = 'var(--studio-space-2)';
    const line = el('div', 'status');
    line.setAttribute('role', 'status');
    line.setAttribute('data-testid', 'work-status');
    let ticker = null;
    let startedAt = opts.startedAt || Date.now();
    /* What the job says about how far it has come; the ticker shows it. */
    let progressText = '';

    function stopTicker() {
      if (ticker) {
        ticker();
        ticker = null;
      }
    }

    function resetLine() {
      stopTicker();
      clear(box);
      box.appendChild(line);
      line.className = 'status';
      line.textContent = '';
    }

    function startWorking() {
      resetLine();
      const estimate = typeof opts.estimate === 'function'
        ? opts.estimate()
        : (opts.estimate || null);
      ticker = workingTicker(line, {
        startedAt: startedAt,
        estimate: estimate,
        progress: () => progressText
      });
    }

    /* The Mac did not answer. The work may still be going on. */
    function connectionLost(err, retryNow) {
      resetLine();
      line.className = 'status status--warn';
      line.textContent = 'Connection lost. Your ' +
        (StudioMac.wording.isMac() ? 'Mac' : 'computer') + ' may still be working.';
      const check = button('ds-btn ds-btn--secondary', 'Check again', () => {
        startWorking();
        if (typeof retryNow === 'function') retryNow();
      });
      check.setAttribute('data-testid', 'work-check-again');
      box.appendChild(check);
    }

    function setText(text, kind) {
      resetLine();
      line.className = 'status' + (kind ? ' status--' + kind : '');
      line.textContent = text || '';
    }

    function setProgress(text) {
      progressText = String(text || '');
    }

    function since(moment) {
      startedAt = moment || Date.now();
      startWorking();
    }

    startWorking();
    return {
      node: box,
      start: startWorking,
      lost: connectionLost,
      set: setText,
      since: since,
      setProgress: setProgress,
      stop: stopTicker
    };
  }

  /* A ticker that keeps the working line up to date. */
  function workingTicker(node, options) {
    const opts = options || {};
    const startedAt = opts.startedAt || Date.now();
    let timer = null;
    let misses = 0;
    const stop = function () {
      if (timer) global.clearInterval(timer);
      timer = null;
    };
    /* The line may not be on the screen yet when the ticker starts, so a
       few misses are allowed before the ticker gives up. */
    const isOnScreen = function () {
      if (node.isConnected === undefined) return Boolean(node.parentNode);
      return node.isConnected;
    };
    const tick = function () {
      if (!isOnScreen()) {
        misses += 1;
        if (misses > 10) stop();
        return;
      }
      misses = 0;
      const estimate = typeof opts.estimate === 'function'
        ? opts.estimate()
        : (opts.estimate || null);
      node.textContent = fmt.working(
        startedAt, estimate,
        typeof opts.progress === 'function' ? opts.progress() : ''
      );
    };
    tick();
    timer = global.setInterval(tick, 1000);
    return stop;
  }

  /* ---- dialogs and sheets ----------------------------------------------- */

  function openDialog(node, options) {
    const opts = options || {};
    const overlay = document.getElementById('overlay-root');
    overlay.appendChild(node);
    if (typeof node.showModal === 'function') {
      node.showModal();
    } else {
      node.setAttribute('open', 'open');
    }
    node.addEventListener('close', () => {
      if (node.parentNode) node.parentNode.removeChild(node);
      if (typeof opts.onClose === 'function') opts.onClose();
    });
    return node;
  }

  function closeDialog(node) {
    if (!node) return;
    if (typeof node.close === 'function') node.close();
    else if (node.parentNode) node.parentNode.removeChild(node);
  }

  /* A sheet: a titled panel with a body and a row of actions.

     `opts.size` says how big the sheet is:
       'auto'  as tall as its content, at the bottom of the screen; the
               page behind it stays visible
       'full'  the whole screen, for editing and browsing
     `opts.dock` is the row of actions at the bottom of an ordinary
     sheet: the icon over the word, out of the way of the words that
     scroll. There is never a Close in it: the Close is in the header. */
  function openSheet(options) {
    const opts = options || {};
    const size = opts.size === 'full' ? 'full' : 'auto';
    const dialog = el('dialog', 'sheet sheet--' + size);
    /* The chrome of the sheet: the name on the left, the Close on the
       right, always in the same place. */
    const head = el('div', 'sheet-head');
    const title = el('h2', 'sheet-title', opts.title || '');
    title.id = 'sheet-title-' + Math.random().toString(36).slice(2, 8);
    head.appendChild(title);
    const tools = el('div', 'sheet-head-tools');
    /* The tools of the header, before the Close: a ⋯ of its own, or a
       way back. */
    if (opts.headTools && opts.headTools.length) {
      opts.headTools.forEach((tool) => tools.appendChild(tool));
    }
    tools.appendChild(iconButton('close', 'Close', () => closeDialog(dialog), {
      testid: opts.closeTestid || 'sheet-close'
    }));
    head.appendChild(tools);
    dialog.appendChild(head);
    dialog.setAttribute('aria-labelledby', title.id);

    const body = el('div', 'stack sheet-body');
    body.style.display = 'flex';
    body.style.flexDirection = 'column';
    body.style.gap = 'var(--studio-space-3)';
    dialog.appendChild(body);
    if (opts.body) mount(body, opts.body);

    /* The dock of the sheet, when it has one. */
    let dock = null;

    if (opts.dock && opts.dock.length) {
      /* The dock stands outside the words: it is the last thing in the
         sheet, and it does not scroll away. */
      dialog.classList.add('sheet--docked');
      dock = dockFooter(opts.dock, opts);
      dialog.appendChild(dock);
    } else if (opts.actions && opts.actions.length) {
      const actions = el('div', 'sheet-actions' + (opts.actionsClass ? ' ' + opts.actionsClass : ''));
      opts.actions.forEach((action) => actions.appendChild(action));
      dialog.appendChild(actions);
    }
    openDialog(dialog, {onClose: opts.onClose});
    return {
      dialog: dialog,
      body: body,
      head: head,
      tools: tools,
      close: () => closeDialog(dialog),
      /* The dock is drawn again when what it may do has changed. */
      setDock: (actions) => {
        if (!actions || !actions.length) {
          if (dock) {
            dialog.removeChild(dock);
            dock = null;
            dialog.classList.remove('sheet--docked');
          }
          return null;
        }
        const fresh = dockFooter(actions, opts);
        if (dock) dialog.replaceChild(fresh, dock);
        else {
          dock = fresh;
          dialog.appendChild(dock);
          dialog.classList.add('sheet--docked');
        }
        return fresh;
      }
    };
  }

  /* ---- the dock of a sheet ---------------------------------------------- */

  /* How many actions a dock holds. The fifth is the overflow when there
     are more: the ⋯ counts as one of them. */
  const DOCK_MAX = 5;

  /* The dangerous action: the one that cannot be taken back. */
  function isDangerAction(action) {
    if (!action) return false;
    if (action.nodeType === 1) return action.classList.contains('action-dock-item--danger');
    return action.modifier === 'danger';
  }

  /* One action of the dock. It may be a button that is already made, or
     the plain words of what it does. */
  function dockNode(action) {
    if (!action) return null;
    if (action.nodeType === 1) return action;
    return dockAction(action.label || '', {
      icon: action.icon,
      iconFilled: action.iconFilled,
      modifier: action.modifier,
      title: action.title,
      ariaLabel: action.ariaLabel,
      testid: action.testid,
      href: action.href,
      download: action.download,
      disabled: action.disabled,
      onClick: action.onClick
    });
  }

  /* The dock of a sheet: the actions of the thing, at the bottom, out
     of the way of the words. The dangerous one is always the last. */
  function dockFooter(actions, options) {
    const opts = options || {};
    const list = (actions || []).filter(Boolean);
    const row = el('div', 'sheet-dock');
    if (opts.testid) row.setAttribute('data-testid', opts.testid);
    let shown = list;
    let rest = [];
    if (list.length > DOCK_MAX) {
      shown = list.slice(0, DOCK_MAX - 1);
      rest = list.slice(DOCK_MAX - 1);
      /* The dangerous action does not stay on the dock when the dock is
         full: it goes into the overflow, where it is the last one. */
      const dangerousOnDock = shown.filter((action) => isDangerAction(action));
      if (dangerousOnDock.length) {
        shown = shown.filter((action) => !isDangerAction(action));
        rest = rest.concat(dangerousOnDock);
      }
    }
    /* The dangerous action goes last: it is the one that cannot be
       taken back, and it must not be where the thumb falls by chance. */
    const dangerous = shown.filter((action) => isDangerAction(action));
    const safe = shown.filter((action) => !isDangerAction(action));
    safe.concat(dangerous).forEach((action) => {
      const node = dockNode(action);
      if (node) row.appendChild(node);
    });
    if (rest.length) {
      const more = dockAction(opts.overflowLabel || 'More', {
        icon: 'more',
        title: opts.overflowTitle || 'More actions',
        ariaLabel: opts.overflowTitle || 'More actions',
        testid: opts.overflowTestid || 'sheet-dock-more',
        onClick: () => overflowMenu(rest.map((action) => overflowItem(action)), {
          title: opts.overflowTitle
        })
      });
      row.appendChild(more);
    }
    return row;
  }

  /* An action, as the overflow menu wants it. */
  function overflowItem(action) {
    if (!action) return null;
    if (action.nodeType === 1) {
      const words = action.querySelector('.action-dock-label');
      return {
        label: words ? words.textContent : '',
        icon: 'more',
        danger: isDangerAction(action),
        onClick: () => action.click()
      };
    }
    return {
      label: action.label || '',
      icon: action.icon,
      danger: action.modifier === 'danger',
      testid: action.testid,
      labelTestid: action.labelTestid,
      onClick: action.onClick
    };
  }

  /* The overflow: a small sheet of compact rows, without boxes. The
     dangerous row is the last one, after a line. */
  function overflowMenu(items, options) {
    const opts = options || {};
    const list = (items || []).filter(Boolean);
    const body = el('div', 'overflow-menu');
    let sheet = null;

    function overflowRow(item) {
      const row = el('button', 'overflow-item' + (item.danger ? ' overflow-item--danger' : ''));
      row.type = 'button';
      if (item.icon) row.appendChild(icon(item.icon, {size: 'sm'}));
      const words = el('span', 'overflow-item-label', item.label || '');
      if (item.labelTestid) words.setAttribute('data-testid', item.labelTestid);
      row.appendChild(words);
      if (item.testid) row.setAttribute('data-testid', item.testid);
      if (item.disabled) {
        row.disabled = true;
        return row;
      }
      row.addEventListener('click', () => {
        if (sheet) closeDialog(sheet.dialog);
        if (typeof item.onClick === 'function') item.onClick();
      });
      return row;
    }

    const safe = list.filter((item) => !item.danger);
    const danger = list.filter((item) => item.danger);
    safe.forEach((item) => body.appendChild(overflowRow(item)));
    if (danger.length) {
      body.appendChild(el('div', 'overflow-separator'));
      danger.forEach((item) => body.appendChild(overflowRow(item)));
    }

    sheet = openSheet({
      title: opts.title || '',
      body: body,
      size: 'auto',
      onClose: opts.onClose
    });
    return sheet;
  }

  /* The confirmation of something that cannot be taken back: Cancel and
     Delete, side by side, in a small sheet. */
  function confirmDanger(title, text, label, options) {
    const opts = options || {};
    return new Promise((resolve) => {
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      const body = el('div', 'stack');
      body.style.display = 'flex';
      body.style.flexDirection = 'column';
      body.style.gap = 'var(--studio-space-2)';
      if (text) body.appendChild(el('div', '', String(text)));
      const cancel = button('ds-btn ds-btn--secondary', opts.cancelLabel || 'Cancel', () => {
        closeDialog(sheet.dialog);
        finish(false);
      }, {icon: 'close'});
      cancel.setAttribute('data-testid', opts.cancelTestid || 'confirm-danger-cancel');
      const remove = button('ds-btn ds-btn--danger', label || 'Delete', () => {
        closeDialog(sheet.dialog);
        finish(true);
      }, {icon: opts.icon || 'trash'});
      remove.setAttribute('data-testid', opts.testid || 'confirm-danger');
      const sheet = openSheet({
        title: title || 'Delete?',
        body: body,
        actions: [cancel, remove],
        actionsClass: 'confirm-danger-actions',
        size: 'auto',
        onClose: () => finish(false)
      });
    });
  }

  /* ---- the off-box consent ---------------------------------------------- */

  /* The words that name what is sent. The price of a picture is about
     pictures, the price of a clip about clips and seconds, the price of
     a sound about sound and speech. */
  const SUBJECT_WORDS = {
    picture: ['picture'],
    clip: ['clip', 'second', 'video'],
    sound: ['sound', 'speech']
  };

  /* The words of a subject, when the subject is named in more words
     ("picture and your words"): the ones it holds. */
  function subjectWords(subject) {
    const said = String(subject || 'picture').toLowerCase();
    if (SUBJECT_WORDS[said]) return SUBJECT_WORDS[said];
    const found = Object.keys(SUBJECT_WORDS).filter((name) =>
      said.indexOf(name) >= 0);
    return found.reduce((all, name) => all.concat(SUBJECT_WORDS[name]), []);
  }

  /* The one word of a subject: what a count of them is called. */
  function subjectWord(subject) {
    const said = String(subject || 'picture').toLowerCase();
    if (SUBJECT_WORDS[said]) return said;
    const found = Object.keys(SUBJECT_WORDS).filter((name) =>
      said.indexOf(name) >= 0)[0];
    return found || said.split(' ')[0] || 'picture';
  }

  /* What one model of a capability costs, in dollars. The registry says
     the price of a job of it in ticks; nothing when it says nothing. */
  function formulaDollars(spec, opts, count) {
    const state = StudioMac.state;
    if (!spec || !opts.capability || !state ||
        typeof state.capability !== 'function') return null;
    const capability = state.capability(spec.id, opts.capability);
    const formula = capability && capability.cost_formula;
    if (!formula || !formula.fixed_ticks_by_model) return null;
    const models = Array.isArray(capability.models) ? capability.models : [];
    const entry = models.filter((item) => item &&
      String(item.engine_id) === String(opts.engineId))[0];
    if (!entry) return null;
    const fixed = formula.fixed_ticks_by_model[entry.id];
    if (typeof fixed !== 'number' || !isFinite(fixed)) return null;
    return Math.max(fixed, formula.min_billable_ticks || 0) * count / 1e10;
  }

  /* What a send costs, in the words of the sheet.

     The registry knows what a model of a capability costs, and that is
     the price of the sheet. A service that says nothing of the kind
     keeps its own words, and only the words about what is sent are
     kept: the price of a sound is not the price of a picture. Nothing
     when nothing is known. */
  function costFor(spec, options) {
    const opts = options || {};
    const count = Number(opts.count) > 0 ? Number(opts.count) : 1;
    const dollars = formulaDollars(spec, opts, count);
    if (dollars !== null) {
      const price = '$' + dollars.toFixed(dollars >= 0.01 ? 2 : 4);
      if (count > 1) return count + ' ' + subjectWord(opts.subject) + 's ≈ ' + price;
      return price;
    }
    const hint = String((spec && spec.cost_hint) || '').trim();
    if (!hint) return '';
    /* The words of the service are the price of one: a batch says how many. */
    const withCount = (text) => (count > 1 ? count + ' × ' + text : text);
    const parts = hint.split(' · ');
    if (parts.length < 2) return withCount(hint);
    const words = subjectWords(opts.subject);
    const kept = parts.filter((part) => words.some((word) =>
      String(part).toLowerCase().indexOf(word) >= 0));
    return withCount(kept.length ? kept.join(' · ') : hint);
  }

  /* The wording of each privacy class: what the sheet says about it. */
  const PRIVACY_WORDS = {
    local_only: function () { return 'Local'; },
    offbox_media: function () { return StudioMac.wording.leaves(); },
    offbox_description: function () { return StudioMac.wording.leaves(); }
  };

  /* The privacy of a service, in the words of the sheet. */
  function privacyOf(spec) {
    const words = PRIVACY_WORDS[(spec && spec.privacy_class) || ''];
    return words ? words() : StudioMac.wording.leaves();
  }

  /* Whether this service needs the operator to agree before it runs. A
     service that keeps everything on this Mac needs no agreement; one
     that sends words or pictures away needs a fresh one. */
  function needsConsent(spec) {
    const kind = String((spec && spec.kind) || '');
    return kind === 'remote' || kind === 'api';
  }

  /* The consent of the operator, in one place.

     The caller says only whether the question is asked at all: the
     operator may have turned it off for this session. Everything else -
     the wording, the privacy, the cost and the sheet itself - is here,
     so that every screen asks the same question the same way. */
  async function confirmOffBox(spec, options) {
    const opts = options || {};
    if (opts.ask === false) return true;
    if (!needsConsent(spec)) return true;
    return confirmEgress({
      label: (spec && spec.label) || opts.label || 'This service',
      privacy: privacyOf(spec),
      cost: opts.cost || costFor(spec, {
        capability: opts.capability,
        engineId: opts.engineId,
        count: opts.count,
        subject: opts.subject
      }) || 'Unknown',
      subject: opts.subject || 'picture'
    });
  }

  /* The off-box confirmation sheet. A fresh confirmation per submit. */
  function confirmEgress(options) {
    const opts = options || {};
    const label = opts.label || 'This service';
    const body = el('div', 'stack');
    body.style.display = 'flex';
    body.style.flexDirection = 'column';
    body.style.gap = 'var(--studio-space-2)';
    /* What leaves: a picture, a clip, a sound - or only the words. */
    body.appendChild(el('div', '', (opts.lead || ('This ' + (opts.subject || 'picture'))) +
      ' will leave ' + StudioMac.wording.this() + ' and be sent to ' + label + '.'));
    /* What else goes with the picture, when something else does. */
    if (opts.extra) body.appendChild(el('div', '', opts.extra));
    body.appendChild(el('div', '', 'Privacy: ' + (opts.privacy || StudioMac.wording.leaves())));
    body.appendChild(el('div', '', 'Estimated cost: ' + (opts.cost || 'Unknown')));
    body.appendChild(el('div', '', 'No other connector will be tried automatically.'));
    return new Promise((resolve) => {
      /* The sheet can be answered by a button or by its own close event;
         only the first answer counts. */
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      const cancel = button('ds-btn ds-btn--ghost', 'Cancel', () => {
        closeDialog(sheet.dialog);
        finish(false);
      }, {icon: 'close'});
      const send = button('ds-btn ds-btn--primary', opts.confirmLabel || 'Send picture', () => {
        closeDialog(sheet.dialog);
        finish(true);
      }, {icon: 'share'});
      send.setAttribute('data-testid', 'egress-confirm');
      const sheet = openSheet({
        title: label,
        body: body,
        actions: [cancel, send],
        onClose: () => finish(false)
      });
    });
  }

  /* Try a job that did not finish, once more.

     The Mac kept the request the job was made with, so nothing is built
     here: the old job is left alone and a new one is made from what was
     stored. A service that sends things away asks the operator again,
     exactly as it did the first time. */
  async function retryJob(job) {
    if (!job || !job.job_id) return null;
    const connectorId = String(job.connector_id || '');
    const known = (StudioMac.state && typeof StudioMac.state.connector === 'function')
      ? StudioMac.state.connector(connectorId) : null;
    /* A service the studio has not heard of yet is asked in the same
       way: the kind of the job decides whether the operator agrees, so
       a missing bootstrap cannot let a send through unasked. */
    const spec = known || {
      id: connectorId,
      label: connectorId,
      kind: job.connector_kind
    };
    if (StudioMac.ui.needsConsent(spec)) {
      const subject = job.media_type === 'video' ? 'clip'
        : job.media_type === 'audio' ? 'sound' : 'picture';
      const agreed = await StudioMac.ui.confirmEgress({
        label: spec.label || connectorId,
        privacy: StudioMac.ui.privacyOf(spec),
        /* The job knows what it asked for: the price of that is the price
           of the sheet. A job that says nothing keeps the words of the
           service. */
        cost: costFor(spec, {
          capability: job.capability,
          engineId: job.engine_id,
          subject: subject
        }) || spec.cost_hint || 'Unknown',
        subject: subject,
        confirmLabel: 'Try again'
      });
      if (!agreed) return null;
    }
    return StudioMac.api.post(
      '/api/jobs/' + encodeURIComponent(job.job_id) + '/retry', {}
    );
  }

  /* ---- the Advisor ------------------------------------------------------ */

  /* The Advisor is a prompt helper on a cloud model. It sees the words of a
     prompt, and how much more depends on the level the operator chose.
     The operator agrees before every send unless they say not to.

     The session remembers two things: that the operator asked not to be
     asked again, and that the one-time notice has been seen. */

  const ADVISOR_DEFAULTS = {
    enabled: true,
    provider: '',
    model: '',
    style: 'light',
    level: 'structure',
    ask_each_time: true,
    max_words: 120,
    extra_guidance: ''
  };

  /* The three levels of what the Advisor sees. The words of each one are
     here, so that every screen says the same thing. Each line says what
     goes with the words at that level: nothing says that pictures never
     leave unless the level really keeps them here. */
  const ADVISOR_LEVELS = [
    {
      id: 'structure',
      label: 'Structure',
      sends: 'Your words and picture numbers'
    },
    {
      id: 'details',
      label: 'Details',
      sends: 'Your words, names and choices'
    },
    {
      id: 'pictures',
      label: 'Pictures',
      sends: 'Your words, names, choices and small copies of the attached pictures'
    }
  ];

  /* The same words inside a sentence: "It will see your words." */
  function sendsText(level) {
    const text = String((level && level.sends) || '');
    if (!text) return '';
    return text.charAt(0).toLowerCase() + text.slice(1);
  }

  /* The level of this request only. It goes back to the level in Settings
     once the request is done. */
  let advisorLevelOverride = null;

  const ADVISOR_SESSION_KEY = 'studio-mac-advisor-session';

  /* The providers and their names come from the Mac. The effective choice
     can change when a key or preference changes, so it is read fresh. */
  function advisorOptions() {
    return StudioMac.api.get('/api/advisor/options').catch(() => ({providers: []}));
  }

  async function advisorProviderName(settings) {
    const wanted = settings || advisorSettings();
    const options = await advisorOptions();
    const inEffect = (options.in_effect && options.in_effect.advisor) || {};
    const provider = inEffect.provider || wanted.provider;
    const found = (options.providers || []).filter((item) => item.id === provider)[0];
    return (found && found.short) || 'the cloud model';
  }

  /* The Advisor settings the Mac holds, over the shipped defaults. */
  function advisorSettings() {
    const stored = (StudioMac.state && typeof StudioMac.state.preferences === 'function')
      ? StudioMac.state.preferences()
      : null;
    return Object.assign({}, ADVISOR_DEFAULTS, (stored && stored.advisor) || {});
  }

  function advisorSession() {
    try {
      const raw = global.sessionStorage.getItem(ADVISOR_SESSION_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (err) {
      return null;
    }
  }

  function advisorSessionSave(value) {
    try {
      global.sessionStorage.setItem(ADVISOR_SESSION_KEY, JSON.stringify(value || {}));
    } catch (err) {
      /* this page only */
    }
  }

  /* The Improve button. It stays hidden until the preferences say the
     Advisor is on. */
  function advisorButton(onClick) {
    const node = button('ds-btn ds-btn--sm ds-btn--ghost', 'Improve', onClick, {icon: 'random'});
    node.setAttribute('data-testid', 'advisor-improve');
    node.setAttribute('aria-label', 'Improve prompt with the Advisor');
    node.hidden = true;
    return node;
  }

  /* The level in force: the one picked for this request, or the one the
     operator saved in Settings. */
  function advisorLevel() {
    const settings = advisorSettings();
    const wanted = advisorLevelOverride || settings.level || 'structure';
    const found = ADVISOR_LEVELS.filter((item) => item.id === wanted)[0];
    return found || ADVISOR_LEVELS[0];
  }

  /* The chip that shows the level and opens the sheet that changes it. */
  function advisorLevelChip() {
    const chip = button('ds-btn ds-btn--sm ds-btn--ghost', '', () => pickAdvisorLevel());
    chip.setAttribute('data-testid', 'advisor-level');
    chip.setAttribute('aria-label', 'What the Advisor sees');
    chip.hidden = true;
    paintAdvisorChip(chip, advisorLevel());
    return chip;
  }

  function paintAdvisorChip(chip, level) {
    setLabel(chip, level.label + ' ▾');
    chip.setAttribute('title', 'What the Advisor sees: ' + level.sends);
  }

  /* Every chip shows the level in force. */
  function paintAdvisorLevel() {
    const level = advisorLevel();
    document.querySelectorAll('[data-testid="advisor-level"]').forEach((chip) => {
      paintAdvisorChip(chip, level);
    });
  }

  /* The sheet that picks the level of this request only. */
  function pickAdvisorLevel() {
    const body = el('div', 'stack');
    body.style.display = 'flex';
    body.style.flexDirection = 'column';
    body.style.gap = 'var(--studio-space-2)';
    const current = advisorLevel().id;
    let sheet = null;
    ADVISOR_LEVELS.forEach((item) => {
      const row = el('div', 'stack');
      row.style.display = 'flex';
      row.style.flexDirection = 'column';
      row.style.gap = 'var(--studio-space-1)';
      const chip = button('chip', item.label, () => {
        closeDialog(sheet.dialog);
        advisorLevelOverride = item.id;
        paintAdvisorLevel();
      });
      chip.setAttribute('data-testid', 'advisor-level-' + item.id);
      if (item.id === current) chip.classList.add('is-on');
      row.appendChild(chip);
      row.appendChild(el('div', 'field-hint', item.sends));
      body.appendChild(row);
    });
    body.appendChild(el('div', 'field-hint',
      'This choice is for the next request only. Settings keeps the rest.'));
    sheet = openSheet({
      title: 'What the Advisor sees',
      body: body
    });
  }

  /* The sheet that asks whether the words may go. Resolves with true when
     they may. The operator may also say not to be asked again this
     session, and then no sheet comes up until the next session. */
  async function advisorAsk(settings, level, pictures) {
    const wanted = settings || advisorSettings();
    const session = advisorSession() || {};
    if (session.quiet) return true;
    /* The operator turned the question off in Settings: no sheet at all. */
    if (!wanted.ask_each_time) return true;
    const provider = await advisorProviderName(wanted);
    const chosen = level || advisorLevel();
    const count = Number(pictures) || 0;
    {
      return new Promise((resolve) => {
        let settled = false;
        const finish = (value) => {
          if (settled) return;
          settled = true;
          resolve(value);
        };
        const body = el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-2)';
        body.appendChild(el('div', '', 'Send this prompt to ' + provider + '?'));
        /* The sheet says what this level sends. It never says that pictures
           stay here when the level sends them. */
        body.appendChild(el('div', '', 'It will see ' + sendsText(chosen) + '.'));
        if (chosen.id === 'pictures' && count > 0) {
          body.appendChild(el('div', '', 'This request carries ' + count +
            (count === 1 ? ' picture.' : ' pictures.')));
        }
        if (chosen.id !== 'pictures') {
          body.appendChild(el('div', '', 'No picture goes with the words.'));
        }
        const quiet = button('ds-btn ds-btn--ghost ds-btn--sm',
          "Don't ask again this session", () => {
            const current = advisorSession() || {};
            current.quiet = true;
            advisorSessionSave(current);
            closeDialog(sheet.dialog);
            finish(true);
          });
        quiet.setAttribute('data-testid', 'advisor-dont-ask');
        body.appendChild(quiet);
        const cancel = button('ds-btn ds-btn--ghost', 'Cancel', () => {
          closeDialog(sheet.dialog);
          finish(false);
        }, {icon: 'close'});
        const send = button('ds-btn ds-btn--primary', 'Send', () => {
          closeDialog(sheet.dialog);
          finish(true);
        }, {icon: 'share'});
        send.setAttribute('data-testid', 'advisor-send');
        const sheet = openSheet({
          title: 'The Advisor',
          body: body,
          actions: [cancel, send],
          onClose: () => finish(false)
        });
      });
    }
  }

  /* The sheet that shows what the Advisor made of the prompt. */
  function advisorResult(answer, options) {
    const opts = options || {};
    const suggestion = String((answer && answer.suggestion) || '').trim();
    const notes = answer && Array.isArray(answer.notes) ? answer.notes : [];
    const level = opts.level || advisorLevel();
    const body = el('div', 'stack');
    body.style.display = 'flex';
    body.style.flexDirection = 'column';
    body.style.gap = 'var(--studio-space-3)';

    /* The level the request went at: what the Advisor was allowed to see. */
    const levelLine = el('div', 'field-hint',
      'The Advisor saw ' + sendsText(level) + '.');
    levelLine.setAttribute('data-testid', 'advisor-result-level');
    body.appendChild(levelLine);

    const diff = el('div', 'advisor-diff');
    diff.setAttribute('data-testid', 'advisor-diff');
    diff.appendChild(advisorDiff(String(opts.before || ''), suggestion));
    body.appendChild(diff);

    if (notes.length) {
      const list = el('ul', 'advisor-notes');
      list.setAttribute('data-testid', 'advisor-notes');
      notes.forEach((note) => {
        list.appendChild(el('li', '', String(note)));
      });
      body.appendChild(list);
    }

    const apply = button('ds-btn ds-btn--primary', 'Apply', () => {
      closeDialog(sheet.dialog);
      if (typeof opts.onApply === 'function') opts.onApply(suggestion);
      toast('Prompt improved.', '', {
        actionLabel: 'Undo',
        duration: 6000,
        onAction: () => {
          if (typeof opts.onRevert === 'function') opts.onRevert(opts.before);
        }
      });
    }, {icon: 'check'});
    apply.setAttribute('data-testid', 'advisor-apply');
    const copy = button('ds-btn ds-btn--secondary', 'Copy', async () => {
      const copied = await copyText(suggestion, null);
      toast(copied ? 'Suggestion copied.' : 'Suggestion selected: copy it from the menu.');
    }, {icon: 'copy'});
    copy.setAttribute('data-testid', 'advisor-copy');

    const sheet = openSheet({
      title: 'The Advisor',
      body: body,
      actions: [apply, copy],
      closeTestid: 'advisor-close'
    });
    sheet.dialog.setAttribute('data-testid', 'advisor-result');
  }

  /* The sheet that says what went wrong, in plain words. */
  function advisorFailure(message) {
    const body = el('div', 'stack');
    body.appendChild(el('div', '', message || 'The Advisor could not answer.'));
    const sheet = openSheet({
      title: 'The Advisor',
      body: body,
      closeTestid: 'advisor-close'
    });
    sheet.dialog.setAttribute('data-testid', 'advisor-error');
  }

  /* Ask the Advisor for better words.
     opts.readPrompt  the words to improve, read when they are needed
     opts.mode        picture, edit or style
     opts.context     a short note, such as the style the operator chose
     opts.details     what the Advisor may be told about the request
     opts.pictures    how many pictures the request carries
     opts.button      the Improve button, so that it can show it waits
     opts.onApply     called with the suggestion when it is applied
     opts.onRevert    called with the old words when the Undo is used */
  async function advisorImprove(options) {
    const opts = options || {};
    const settings = advisorSettings();
    if (!settings.enabled) return;
    const before = String(opts.readPrompt ? opts.readPrompt() : (opts.prompt || '')).trim();
    if (!before) {
      toast('There are no words to improve yet.');
      return;
    }
    /* The level of this request: the one picked for this tap, or the one
       in Settings. */
    const level = advisorLevel();
    const details = typeof opts.details === 'function' ? opts.details() : opts.details;
    const pictures = typeof opts.pictures === 'function' ? opts.pictures() : opts.pictures;
    if (typeof opts.onOpen === 'function') opts.onOpen();
    const allowed = await advisorAsk(settings, level, pictures);
    /* The pick was for this request only: the level in Settings is back. */
    advisorLevelOverride = null;
    paintAdvisorLevel();
    if (!allowed) return;
    const node = opts.button;
    if (node) {
      node.disabled = true;
      setLabel(node, 'Thinking…');
    }
    try {
      const payload = {
        prompt: before,
        mode: opts.mode || 'picture',
        level: level.id,
        offbox_consent: true
      };
      if (details) payload.details = details;
      if (opts.context) payload.context = String(opts.context).slice(0, 200);
      let answer = await StudioMac.api.post('/api/advise', payload);
      if (answer.private_pictures) {
        const choice = await new Promise((resolve) => {
          const body = el('div', '', 'Send ' + answer.private_pictures + ' Private ' +
            (answer.private_pictures === 1 ? 'picture' : 'pictures') + ' to the Advisor?');
          const finish = (value) => {
            resolve(value);
            closeDialog(sheet.dialog);
          };
          const send = button('ds-btn ds-btn--primary', 'Send', () => finish('send'));
          const skip = button('ds-btn ds-btn--secondary', 'Skip', () => finish('skip'));
          send.setAttribute('data-testid', 'advisor-private-send');
          skip.setAttribute('data-testid', 'advisor-private-skip');
          const sheet = openSheet({
            title: 'The Advisor', body: body, actions: [skip, send],
            onClose: () => resolve(null)
          });
          sheet.dialog.setAttribute('data-testid', 'advisor-private');
        });
        if (!choice) return;
        if (choice === 'send') payload.include_private = true;
        else payload.skip_private = true;
        answer = await StudioMac.api.post('/api/advise', payload);
      }
      advisorResult(answer, {
        before: before,
        level: level,
        onApply: opts.onApply,
        onRevert: opts.onRevert
      });
    } catch (err) {
      advisorFailure(StudioMac.api.messageOf(err));
    } finally {
      if (node) {
        node.disabled = false;
        setLabel(node, 'Improve');
      }
    }
  }

  /* The words that changed: the added ones are marked, the removed ones
     are struck through. The nodes are built one by one, so no word that
     came from the model is ever read as markup. */
  function advisorDiff(before, after) {
    const box = el('div', 'advisor-diff-text');
    const oldWords = advisorWords(before);
    const newWords = advisorWords(after);
    if (!oldWords.length || !newWords.length ||
        oldWords.length * newWords.length > 250000) {
      box.appendChild(document.createTextNode(String(after || '')));
      return box;
    }
    advisorSteps(oldWords, newWords).forEach((step) => {
      if (step.kind === 'same') {
        box.appendChild(document.createTextNode(step.text));
        return;
      }
      const node = document.createElement(step.kind === 'new' ? 'ins' : 'del');
      node.textContent = step.text;
      box.appendChild(node);
    });
    return box;
  }

  /* The words of a text, with the spaces kept as words of their own, so
     that the text can be put back together exactly as it was. */
  function advisorWords(text) {
    return String(text || '').split(/(\s+)/).filter((part) => part.length);
  }

  /* The steps from one text to the other: the words that stay, the words
     that go and the words that come. */
  function advisorSteps(oldWords, newWords) {
    const rows = oldWords.length;
    const columns = newWords.length;
    const table = [];
    let index = 0;
    let row = 0;
    let column = 0;
    for (index = 0; index <= rows; index += 1) {
      table.push(new Array(columns + 1).fill(0));
    }
    for (index = rows - 1; index >= 0; index -= 1) {
      for (column = columns - 1; column >= 0; column -= 1) {
        table[index][column] = oldWords[index] === newWords[column]
          ? table[index + 1][column + 1] + 1
          : Math.max(table[index + 1][column], table[index][column + 1]);
      }
    }
    const steps = [];
    row = 0;
    column = 0;
    while (row < rows && column < columns) {
      if (oldWords[row] === newWords[column]) {
        steps.push({kind: 'same', text: newWords[column]});
        row += 1;
        column += 1;
      } else if (table[row + 1][column] >= table[row][column + 1]) {
        steps.push({kind: 'old', text: oldWords[row]});
        row += 1;
      } else {
        steps.push({kind: 'new', text: newWords[column]});
        column += 1;
      }
    }
    while (row < rows) {
      steps.push({kind: 'old', text: oldWords[row]});
      row += 1;
    }
    while (column < columns) {
      steps.push({kind: 'new', text: newWords[column]});
      column += 1;
    }
    return steps;
  }

  const advisor = {
    settings: advisorSettings,
    button: advisorButton,
    level: advisorLevel,
    levelChip: advisorLevelChip,
    paintLevel: paintAdvisorLevel,
    pickLevel: pickAdvisorLevel,
    ask: advisorAsk,
    options: advisorOptions,
    providerName: advisorProviderName,
    improve: advisorImprove,
    diff: advisorDiff,
    DEFAULTS: ADVISOR_DEFAULTS,
    LEVELS: ADVISOR_LEVELS
  };

  /* ---- pickers ---------------------------------------------------------- */

  function openPicker(options) {
    const opts = options || {};
    /* A picker of pictures is a grid, like the gallery; a picker of words
       stays a list. A picker of words may ask for the grid all the same,
       when the words are tiles. */
    const grid = typeof opts.render === 'function' || opts.grid === true;
    const list = el('div', (grid ? 'picker-list picker-list--grid' : 'picker-list') +
      (opts.bodyClass ? ' ' + opts.bodyClass : ''));
    /* A picker may carry one row above its list, such as "Show private". */
    let content = list;
    if (opts.header) {
      content = el('div', 'picker-content');
      content.appendChild(opts.header);
      content.appendChild(list);
    }
    const body = list;
    /* The button that brings the next page, when the picker has one, and
       the function that brings it. Both may change while the sheet stays
       open: a picker of two sources shows one of them at a time. */
    let moreButton = null;
    let loadMoreOf = null;
    /* The words an empty list carries, and the way in beside them. */
    let emptyText = opts.emptyText || 'Nothing to choose from yet.';
    let emptyAction = opts.emptyAction || null;
    /* The page that comes next, and the button that asks for it. */
    function setPaging(page, hasMore) {
      if (moreButton && moreButton.parentNode) {
        moreButton.parentNode.removeChild(moreButton);
      }
      moreButton = null;
      loadMoreOf = typeof page === 'function' ? page : null;
      if (!loadMoreOf || hasMore === false) return;
      moreButton = button('ds-btn ds-btn--secondary', 'Load more', () => loadMore(), {icon: 'chevron-down'});
      moreButton.setAttribute('data-testid', 'picker-load-more');
      body.appendChild(moreButton);
    }
    /* A picker that takes more than one picture stays open while the
       operator picks: the Done button is what closes it. */
    let sheet = null;
    const done = button('ds-btn ds-btn--primary', 'Done', () => {
      if (sheet) closeDialog(sheet.dialog);
    });
    done.setAttribute('data-testid', 'picker-done');
    sheet = openSheet({
      title: opts.title || 'Choose',
      body: content,
      actions: opts.multi ? [done] : undefined,
      size: 'full',
      onClose: opts.onClose
    });

    function addItems(items) {
      if (!items || !items.length) {
        if (!body.querySelector('.empty-state')) {
          const empty = emptyState(emptyText);
          /* The empty state may be the way in: a way to make a picture. */
          if (emptyAction) empty.appendChild(emptyAction);
          body.insertBefore(empty, moreButton);
        }
        return;
      }
      const empty = body.querySelector('.empty-state');
      if (empty) empty.remove();
      items.forEach((item) => {
        const choose = () => {
          if (opts.multi) {
            /* The sheet stays open: more than one picture may be picked. */
            const maximum = Number(opts.maxSelected);
            /* The count is of every pick, not of the rows on this page:
               a pick made in another source still takes a place. */
            const chosen = typeof opts.selectedCount === 'function'
              ? Number(opts.selectedCount())
              : body.querySelectorAll('.picker-item.is-on').length;
            if (!row.classList.contains('is-on') && isFinite(maximum) &&
                maximum > 0 && chosen >= maximum) {
              toast('Choose at most ' + maximum + ' picture' + (maximum === 1 ? '.' : 's.'));
              return;
            }
            const on = row.classList.toggle('is-on');
            if (typeof opts.onPick === 'function') opts.onPick(item, on);
            return;
          }
          /* The sheet keeps what was picked: a close that comes before
             the pick still knows what was chosen. */
          if (sheet) sheet.picked = item;
          closeDialog(sheet.dialog);
          if (typeof opts.onPick === 'function') opts.onPick(item);
        };
        /* A tile is a labelled choice rather than a button so an overlong
           library clip may carry its own real Trim link without nesting one
           interactive element inside another. */
        const row = el('div', 'picker-item' + (opts.tileClass ? ' ' + opts.tileClass : ''));
        /* A picture that was picked before is picked again: the tile
           says so. */
        if (typeof opts.isSelected === 'function' && opts.isSelected(item)) {
          row.classList.add('is-on');
        }
        row.setAttribute('role', 'button');
        row.setAttribute('tabindex', '0');
        row.addEventListener('click', choose);
        row.addEventListener('keydown', (event) => {
          if (event.target !== row) return;
          if (event.key !== 'Enter' && event.key !== ' ') return;
          event.preventDefault();
          choose();
        });
        row.setAttribute('data-testid', 'picker-item');
        const picture = opts.render ? opts.render(item) : null;
        const durationMs = typeof opts.durationMsOf === 'function'
          ? Number(opts.durationMsOf(item))
          : NaN;
        const maximum = Number(opts.maxSeconds);
        const tooLong = isFinite(durationMs) && durationMs >= 0 &&
          isFinite(maximum) && maximum > 0 && durationMs > maximum * 1000;
        if (picture) {
          const media = el('span', 'picker-item-media');
          media.appendChild(picture);
          if (isFinite(durationMs) && durationMs >= 0) {
            const badge = el('span', 'picker-duration-badge' +
              (tooLong ? ' picker-duration-badge--warn' : ''),
              fmt.clipLength(durationMs));
            badge.setAttribute('data-testid', 'picker-duration-badge');
            if (tooLong) badge.setAttribute('data-too-long', 'yes');
            media.appendChild(badge);
          }
          row.appendChild(media);
        }
        row.appendChild(el('span', 'picker-item-label', opts.labelOf ? opts.labelOf(item) : String(item.label || '')));
        if (tooLong) {
          const warning = typeof opts.onTooLong === 'function'
            ? el('a', 'picker-too-long', 'Too long: trim it')
            : el('span', 'picker-too-long', 'Too long: trim it');
          warning.setAttribute('data-testid', 'picker-too-long');
          if (warning.tagName === 'A') {
            warning.href = '#libraries?tab=video';
            warning.addEventListener('click', (event) => {
              event.preventDefault();
              event.stopPropagation();
              closeDialog(sheet.dialog);
              opts.onTooLong(item);
            });
          }
          row.appendChild(warning);
        }
        body.insertBefore(row, moreButton);
      });
    }

    /* The next page of the list, with the same cursor the gallery uses. */
    async function loadMore() {
      if (!moreButton || moreButton.disabled) return;
      if (!loadMoreOf) return;
      const button = moreButton;
      button.disabled = true;
      setLabel(button, 'Loading…');
      try {
        const answer = await loadMoreOf();
        /* The sheet may have changed while the page was on its way: what
           came back belongs to a list that is not here any more. */
        if (button !== moreButton) return;
        const items = (answer && Array.isArray(answer.items)) ? answer.items : [];
        addItems(items);
        if (!answer || answer.hasMore === false) {
          button.remove();
          moreButton = null;
          loadMoreOf = null;
        } else {
          button.disabled = false;
          setLabel(button, 'Load more');
        }
      } catch (err) {
        if (button !== moreButton) return;
        button.disabled = false;
        setLabel(button, 'Load more');
        toast(StudioMac.api.messageOf(err));
      }
    }

    /* The items of the list, and the paging that goes with them, may be
       another set while the sheet stays open: a picker of two sources
       shows one of them at a time, in the same sheet. */
    function replaceItems(items, next) {
      const options = next || {};
      body.querySelectorAll('.picker-item, .empty-state').forEach((node) => {
        if (node.parentNode) node.parentNode.removeChild(node);
      });
      if (options.emptyText) emptyText = options.emptyText;
      if (options.emptyAction !== undefined) emptyAction = options.emptyAction;
      setPaging(options.loadMore, options.hasMore);
      addItems(items);
    }

    setPaging(opts.loadMore, opts.hasMore);
    addItems(opts.items);
    /* The sheet may be given another set of items, without being opened
       again. */
    sheet.setItems = replaceItems;
    return sheet;
  }

  /* Choose one picture, clip, or sound from the gallery. */
  async function pickJob(options) {
    const opts = options || {};
    const kind = opts.mediaType === 'video' ? 'video' :
      (opts.mediaType === 'audio' ? 'audio' : 'image');
    /* Private jobs are hidden unless the operator ticks "Show private".
       The tick is the Gallery's own, for this visit, so both agree. A job
       made from a Private pick is Private too (the runner says so). */
    const showPrivate = readPickerShowPrivate();
    const privateQuery = showPrivate ? '&show_private=1' : '';
    const body = await StudioMac.api.get('/api/jobs?limit=60&media_type=' + kind + privateQuery);
    const items = (body && Array.isArray(body.items)) ? body.items : [];
    const usableJobs = (jobs) => jobs.reduce((found, job) => {
      if (!job || job.state !== 'completed' || !Array.isArray(job.artifacts)) {
        return found;
      }
      const artifacts = job.artifacts.filter(
        (artifact) => artifact && artifact.media_type === kind
      );
      artifacts.forEach((artifact) => {
        found.push(Object.assign({}, job, {
          artifacts: [artifact],
          picked_artifact_id: artifact.artifact_id,
          picked_artifact_ordinal: job.artifacts.indexOf(artifact)
        }));
      });
      return found;
    }, []);
    const usable = usableJobs(items);
    let cursor = body ? body.next : null;
    /* An empty picture gallery is a way in: make a picture first. */
    const makePicture = button('ds-btn ds-btn--primary', 'Create a picture', () => {
      StudioMac.router.go('#create');
    }, {icon: 'create'});
    makePicture.setAttribute('data-testid', 'picker-create-picture');
    return new Promise((resolve) => {
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      /* Ticking "Show private" opens the picker again with the new list;
         the pick of the new sheet is the pick of this one. */
      let reopening = false;
      let sheet = null;
      const privateToggle = el('label', 'picker-private-toggle');
      const privateBox = el('input');
      privateBox.type = 'checkbox';
      privateBox.checked = showPrivate;
      privateBox.setAttribute('data-testid', 'picker-show-private');
      privateBox.addEventListener('change', () => {
        rememberPickerShowPrivate(privateBox.checked);
        reopening = true;
        if (sheet) closeDialog(sheet.dialog);
        pickJob(opts).then(finish, () => finish(null));
      });
      privateToggle.appendChild(privateBox);
      privateToggle.appendChild(el('span', '', 'Show private'));
      sheet = openPicker({
        title: opts.title || (kind === 'video' ? 'Choose a clip' :
          (kind === 'audio' ? 'Choose a sound' : 'Choose a picture')),
        items: usable,
        emptyText: opts.emptyText || (kind === 'video'
          ? 'There are no finished clips yet.' : (kind === 'audio'
            ? 'There are no finished sounds yet.'
            : 'There are no finished pictures yet.')),
        emptyAction: kind === 'image' ? makePicture : null,
        bodyClass: kind === 'audio' ? 'picker-list--sound' : '',
        labelOf: (job) => fmt.when(job.created_at) ||
          (kind === 'video' ? 'Clip' : (kind === 'audio' ? 'Sound' : 'Picture')),
        render: (job) => {
          const artifact = job.artifacts[0];
          if (artifact && artifact.media_type === 'video') {
            const clip = el('video');
            clip.src = StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false);
            clip.muted = true;
            clip.playsInline = true;
            clip.preload = 'metadata';
            if (artifact.thumbnail_url) clip.poster = artifact.thumbnail_url;
            return clip;
          }
          if (artifact && artifact.media_type === 'audio') {
            const sound = el('audio', 'preview-audio');
            sound.src = StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false);
            sound.controls = true;
            sound.preload = 'metadata';
            ['click', 'pointerdown'].forEach((name) => {
              sound.addEventListener(name, (event) => event.stopPropagation());
            });
            return sound;
          }
          const img = el('img');
          img.src = StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, true);
          img.alt = '';
          img.loading = 'lazy';
          return img;
        },
        durationMsOf: kind === 'video'
          ? (job) => job.artifacts[0].duration_ms
          : null,
        maxSeconds: opts.maxSeconds,
        hasMore: Boolean(cursor),
        loadMore: async () => {
          if (!cursor) return {items: [], hasMore: false};
          const page = await StudioMac.api.get(
            '/api/jobs?limit=60&media_type=' + kind + privateQuery +
            '&before=' + encodeURIComponent(cursor)
          );
          const pageItems = (page && Array.isArray(page.items)) ? page.items : [];
          cursor = page ? page.next : null;
          const pageUsable = usableJobs(pageItems);
          return {items: pageUsable, hasMore: Boolean(cursor)};
        },
        header: privateToggle,
        onPick: (job) => finish(job),
        onClose: () => {
          if (!reopening) finish(null);
        }
      });
    });
  }

  /* The Gallery's "Show private" tick, for this visit. */
  const PICKER_SHOW_PRIVATE_KEY = 'studio-mac.gallery.show-private';

  function readPickerShowPrivate() {
    try {
      return global.sessionStorage.getItem(PICKER_SHOW_PRIVATE_KEY) === '1';
    } catch (err) {
      /* private mode: the tick is only for this sheet */
      return false;
    }
  }

  function rememberPickerShowPrivate(on) {
    try {
      global.sessionStorage.setItem(PICKER_SHOW_PRIVATE_KEY, on ? '1' : '0');
    } catch (err) {
      /* private mode: the tick is only for this sheet */
    }
  }

  /* Choose one clip from the Videos library. */
  async function pickVideo(options) {
    const opts = options || {};
    const body = await StudioMac.api.get('/api/videos');
    const items = (body && Array.isArray(body.items)) ? body.items : [];
    if (!items.length) {
      toast(opts.emptyText || 'The Videos library is empty.');
      return null;
    }
    return new Promise((resolve) => {
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      openPicker({
        title: opts.title || 'Choose a clip',
        items: items,
        emptyText: opts.emptyText || 'The Videos library is empty.',
        labelOf: (video) => video.display_name || '',
        render: (video) => {
          const img = el('img');
          img.src = video.poster_url || '';
          img.alt = '';
          img.loading = 'lazy';
          return img;
        },
        durationMsOf: (video) => video.duration_ms,
        maxSeconds: opts.maxSeconds,
        onTooLong: (video) => {
          StudioMac.state.setHandoff({
            intent: 'trim-video',
            videoId: video.video_id
          });
          StudioMac.router.go('#libraries?tab=video');
        },
        onPick: (video) => finish(video),
        onClose: () => finish(null)
      });
    });
  }

  /* The source of the picture pickers, for this visit: the library or
     the gallery. The one that was used last is the one that opens. */
  const PICKER_SOURCE_KEY = 'studio-mac.picker.source';

  function readPickerSource() {
    try {
      const value = global.sessionStorage.getItem(PICKER_SOURCE_KEY);
      if (value === 'library' || value === 'gallery') return value;
    } catch (err) {
      /* private mode: the choice is only for this sheet */
    }
    return 'library';
  }

  function rememberPickerSource(source) {
    try {
      global.sessionStorage.setItem(PICKER_SOURCE_KEY,
        source === 'gallery' ? 'gallery' : 'library');
    } catch (err) {
      /* private mode: the choice is only for this sheet */
    }
  }

  /* The pictures of the library: of one kind, or of every kind. */
  async function libraryAssets(kind) {
    const body = await StudioMac.api.get(kind
      ? '/api/assets?kind=' + encodeURIComponent(kind) : '/api/assets');
    return (body && Array.isArray(body.items)) ? body.items : [];
  }

  /* The pictures of the gallery: the finished jobs, newest first, and
     every picture of a job on its own. A picture of the gallery keeps
     the name of a library picture, so that everything that takes a
     picture takes this one the same way. */
  function galleryAssets(body, kind) {
    const jobs = (body && Array.isArray(body.items)) ? body.items : [];
    const pictureKind = kind || 'character';
    const found = [];
    jobs.forEach((job) => {
      if (!job || job.state !== 'completed' || !Array.isArray(job.artifacts)) return;
      job.artifacts.forEach((artifact) => {
        if (!artifact || artifact.media_type !== 'image') return;
        found.push({
          asset_id: 'gallery:' + job.job_id + ':' + artifact.artifact_id,
          display_name: fmt.when(job.created_at) || 'Picture',
          content_url: StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false),
          thumbnail_url: artifact.thumbnail_url ||
            StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, true),
          kind: pictureKind,
          source_job_id: job.job_id,
          private: Boolean(job.private),
          source: 'gallery'
        });
      });
    });
    return found;
  }

  /* A page of the gallery: the newest pictures, and the cursor that
     brings the page after it. */
  async function galleryPage(kind, before) {
    const privateQuery = readPickerShowPrivate() ? '&show_private=1' : '';
    const body = await StudioMac.api.get('/api/jobs?limit=60&media_type=image' +
      privateQuery + (before ? '&before=' + encodeURIComponent(before) : ''));
    return {
      items: galleryAssets(body, kind),
      next: (body && body.next) ? body.next : null
    };
  }

  /* Both library pickers use this sheet. Gallery picks keep the asset
     shape, so the screens do not need to know where the picture lives.

     A pick that may only come from the library says so: the sheets of
     the pose cards are made of library pictures, and the gallery has
     none of them. Every other pick is offered both ways. */
  async function openLibraryGalleryPicker(kind, options, multi) {
    const opts = options || {};
    const libraryItems = await libraryAssets(kind);
    const libraryOnly = opts.libraryOnly === true;
    const picks = [];
    let source = libraryOnly ? 'library' : (libraryItems.length ? readPickerSource() : 'gallery');
    let generation = 0;
    let sheet = null;
    let closed = false;

    const header = el('div');
    const sourceRow = el('div', 'chips');
    const libraryButton = button('chip', 'Library', () => showSource('library'));
    libraryButton.setAttribute('data-testid', 'picker-source-library');
    const galleryButton = button('chip', 'Gallery', () => showSource('gallery'));
    galleryButton.setAttribute('data-testid', 'picker-source-gallery');
    sourceRow.appendChild(libraryButton);
    sourceRow.appendChild(galleryButton);
    if (!libraryOnly) header.appendChild(sourceRow);

    const privateToggle = el('label', 'picker-private-toggle');
    const privateBox = el('input');
    privateBox.type = 'checkbox';
    privateBox.checked = readPickerShowPrivate();
    privateBox.setAttribute('data-testid', 'picker-show-private');
    privateBox.addEventListener('change', () => {
      rememberPickerShowPrivate(privateBox.checked);
      showSource('gallery');
    });
    privateToggle.appendChild(privateBox);
    privateToggle.appendChild(el('span', '', 'Show private'));
    if (!libraryOnly) header.appendChild(privateToggle);

    async function showSource(next) {
      if (closed) return;
      source = libraryOnly ? 'library' : next;
      const token = ++generation;
      if (!libraryOnly) rememberPickerSource(source);
      libraryButton.classList.toggle('is-on', source === 'library');
      galleryButton.classList.toggle('is-on', source === 'gallery');
      libraryButton.setAttribute('aria-pressed', String(source === 'library'));
      galleryButton.setAttribute('aria-pressed', String(source === 'gallery'));
      privateToggle.hidden = source !== 'gallery';
      if (source === 'library') {
        sheet.setItems(libraryItems, {emptyText: opts.emptyText || 'That library is empty.'});
        return;
      }
      /* Clear the old rows at once, especially when Private is unticked.
         Late pages belong to the old list and must not replace this one. */
      sheet.setItems([], {emptyText: 'Loading pictures…'});
      try {
        const page = await galleryPage(kind, null);
        if (token !== generation) return;
        let cursor = page.next;
        sheet.setItems(page.items, {
          emptyText: 'There are no finished pictures yet.',
          hasMore: Boolean(cursor),
          loadMore: async () => {
            const more = await galleryPage(kind, cursor);
            if (token !== generation) return {items: [], hasMore: false};
            cursor = more.next;
            return {items: more.items, hasMore: Boolean(cursor)};
          }
        });
      } catch (err) {
        if (token !== generation) return;
        sheet.setItems([], {emptyText: 'Pictures could not be loaded.'});
        toast(StudioMac.api.messageOf(err));
      }
    }

    return new Promise((resolve) => {
      sheet = openPicker({
        title: opts.title || 'Choose',
        items: [],
        header: header,
        multi: multi,
        maxSelected: opts.max,
        selectedCount: () => picks.length,
        isSelected: (asset) => picks.some((item) => item.asset_id === asset.asset_id),
        labelOf: (asset) => {
          const name = asset.display_name || '';
          if (kind || !asset.kind || asset.source === 'gallery') return name;
          return name + ' · ' + asset.kind.charAt(0).toUpperCase() + asset.kind.slice(1);
        },
        render: (asset) => {
          const img = el('img');
          img.src = asset.thumbnail_url || asset.content_url || '';
          img.alt = '';
          img.loading = 'lazy';
          return img;
        },
        onPick: (asset, on) => {
          if (!multi) return;
          const index = picks.findIndex((item) => item.asset_id === asset.asset_id);
          if (on && index < 0) picks.push(asset);
          if (!on && index >= 0) picks.splice(index, 1);
        },
        onClose: () => {
          closed = true;
          generation += 1;
          resolve(multi ? picks.slice() : sheet.picked || null);
        }
      });
      showSource(source);
    });
  }

  /* Choose one picture from a library or from the gallery. */
  async function pickAsset(kind, options) {
    const opts = options || {};
    const asset = await openLibraryGalleryPicker(kind, opts, false);
    return asset || null;
  }

  /* Choose pictures in pick order, from the library or from the gallery.
     The shared picker owns the multi-select interaction; Done returns the
     selected pictures. */
  async function pickAssets(kind, options) {
    const opts = options || {};
    const picked = await openLibraryGalleryPicker(kind, opts, true);
    return picked || [];
  }

  /* Choose more than one picture: the libraries and the gallery in one
     sheet. The sheet stays open while the operator picks, and the Done
     button gives the picks back. */
  function pickPictures(options) {
    const opts = options || {};
    const picked = [];
    return new Promise((resolve) => {
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      openPicker({
        title: opts.title || 'Choose pictures',
        items: opts.items || [],
        emptyText: opts.emptyText || 'There are no pictures to choose from yet.',
        labelOf: (item) => item.label || '',
        render: (item) => {
          const img = el('img');
          img.src = item.thumb || '';
          img.alt = '';
          img.loading = 'lazy';
          return img;
        },
        multi: true,
        maxSelected: opts.max,
        onPick: (item, on) => {
          const index = picked.findIndex((entry) => entry.key === item.key);
          if (on && index < 0) picked.push(item);
          if (!on && index >= 0) picked.splice(index, 1);
        },
        onClose: () => finish(picked)
      });
    });
  }

  /* A hidden file input that resolves with the chosen file. */
  function chooseFile(accept) {
    return new Promise((resolve) => {
      const input = el('input');
      input.type = 'file';
      input.accept = accept || 'image/*';
      input.style.display = 'none';
      input.addEventListener('change', () => {
        const file = input.files && input.files.length ? input.files[0] : null;
        if (input.parentNode) input.parentNode.removeChild(input);
        resolve(file);
      });
      document.body.appendChild(input);
      input.click();
    });
  }

  /* A hidden file input that lets several files be chosen at once and
     resolves with all of them (an empty list when nothing was chosen). */
  function chooseFiles(accept) {
    return new Promise((resolve) => {
      const input = el('input');
      input.type = 'file';
      input.accept = accept || 'image/*';
      input.multiple = true;
      input.style.display = 'none';
      input.addEventListener('change', () => {
        const files = input.files ? Array.prototype.slice.call(input.files) : [];
        if (input.parentNode) input.parentNode.removeChild(input);
        resolve(files);
      });
      document.body.appendChild(input);
      input.click();
    });
  }

  /* Upload several files one after the other, so the Mac takes one at a
     time. The button counts them; the answer says how many went in and
     the first reason one did not. */
  const MAX_BATCH = 30;
  async function uploadEach(files, button, uploadOne) {
    const list = (files || []).slice(0, MAX_BATCH);
    const skipped = (files || []).length - list.length;
    const label = button.textContent;
    button.disabled = true;
    let done = 0;
    let firstError = null;
    try {
      for (let index = 0; index < list.length; index += 1) {
        setLabel(button, list.length > 1
          ? 'Uploading ' + (index + 1) + ' of ' + list.length + '…'
          : 'Uploading…');
        try {
          await uploadOne(list[index]);
          done += 1;
        } catch (err) {
          if (!firstError) firstError = err;
        }
      }
    } finally {
      button.disabled = false;
      setLabel(button, label);
    }
    return {done: done, failed: list.length - done, skipped: skipped, firstError: firstError};
  }

  /* The toast after a batch. */
  function batchMessage(result) {
    let text = result.done === 1 && !result.failed ? 'Uploaded.' : 'Uploaded ' + result.done + '.';
    if (result.failed) {
      text = 'Uploaded ' + result.done + ' of ' + (result.done + result.failed) + '. ' +
        StudioMac.api.messageOf(result.firstError);
    }
    if (result.skipped) text += ' ' + result.skipped + ' left out: at most ' + MAX_BATCH + ' at a time.';
    return text;
  }

  /* ---- pictures --------------------------------------------------------- */

  /* Re-encode to PNG, at most `maxLong` on the long side. */
  function toPng(file, maxLong) {
    const limit = maxLong || 1600;
    return createImageBitmap(file).then((bitmap) => {
      const scale = Math.min(1, limit / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      if (typeof bitmap.close === 'function') bitmap.close();
      return new Promise((resolve, reject) => {
        canvas.toBlob((blob) => {
          if (blob) resolve(blob);
          else reject(new Error('That picture could not be read.'));
        }, 'image/png');
      });
    });
  }

  function canvasToPng(canvas) {
    return new Promise((resolve, reject) => {
      canvas.toBlob((blob) => {
        if (blob) resolve(blob);
        else reject(new Error('That picture could not be saved.'));
      }, 'image/png');
    });
  }

  /* Share the bytes when the browser can; copy the link when it cannot. */
  function shareFile(blob, filename, linkUrl) {
    const url = linkUrl || global.location.href;
    if (navigator.share) {
      const file = new File([blob], filename || 'picture.png', {type: blob.type || 'image/png'});
      if (navigator.canShare && !navigator.canShare({files: [file]})) {
        return copyLink(url);
      }
      return navigator.share({files: [file]}).catch((err) => {
        if (err && err.name === 'AbortError') return null;
        return copyLink(url);
      });
    }
    return copyLink(url);
  }

  function copyLink(url) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(url).then(() => 'Link copied');
    }
    return Promise.reject(new Error('The link could not be copied.'));
  }

  async function copyText(text, fallbackNode) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (err) {
        /* fall through to the manual copy below */
      }
    }
    if (fallbackNode) {
      fallbackNode.focus();
      fallbackNode.select();
    }
    return false;
  }

  /* Side-by-side before and after. */
  function beforeAfter(options) {
    const opts = options || {};
    const box = el('div', 'compare');
    const beforeFigure = el('figure');
    const beforeImg = el('img');
    beforeImg.src = opts.before || '';
    beforeImg.alt = opts.beforeAlt || 'Before';
    beforeFigure.appendChild(beforeImg);
    beforeFigure.appendChild(el('figcaption', '', opts.beforeLabel || 'Before'));
    box.appendChild(beforeFigure);
    const afterFigure = el('figure');
    const afterImg = el('img');
    afterImg.src = opts.after || '';
    afterImg.alt = opts.afterAlt || 'After';
    afterFigure.appendChild(afterImg);
    afterFigure.appendChild(el('figcaption', '', opts.afterLabel || 'After'));
    box.appendChild(afterFigure);
    return box;
  }

  /* Ask for one line of text in a sheet. Resolves with null when the
     operator cancels. */
  function askText(options) {
    const opts = options || {};
    return new Promise((resolve) => {
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      const field = el('label', 'field');
      field.appendChild(el('span', 'field-label', opts.label || 'Name'));
      const input = el('input', 'input');
      input.type = 'text';
      input.value = opts.value || '';
      input.maxLength = opts.maxLength || 80;
      input.setAttribute('data-testid', 'text-input');
      field.appendChild(input);
      const save = button('ds-btn ds-btn--primary', opts.confirmLabel || 'Save', () => {
        const value = input.value.trim();
        closeDialog(sheet.dialog);
        finish(value || null);
      }, {icon: 'check'});
      save.setAttribute('data-testid', 'text-save');
      const sheet = openSheet({
        title: opts.title || 'Save',
        body: field,
        actions: [save],
        onClose: () => finish(null)
      });
      input.focus();
    });
  }

  /* The longest a failed poll waits before the next try. */
  const MAX_POLL_BACKOFF = 30000;

  /* Follow a job until it reaches a terminal state.

     A poll that does not reach the Mac is not a failed render: the work may
     still be going on. The screen is told, and the poll keeps waiting, more
     slowly, until the job answers again. */
  async function pollJob(jobId, options) {
    const opts = options || {};
    const interval = opts.interval || 2000;
    const terminal = ['completed', 'failed', 'cancelled'];
    let job = null;
    let backoff = interval;
    let wakeTimer = null;
    let wake = null;

    function waitFor(ms) {
      return new Promise((resolve) => {
        wake = resolve;
        wakeTimer = global.setTimeout(() => {
          wakeTimer = null;
          wake = null;
          resolve();
        }, ms);
      });
    }

    /* Ask the job now, without waiting for the backoff to run out. */
    function retryNow() {
      if (wakeTimer) global.clearTimeout(wakeTimer);
      wakeTimer = null;
      if (wake) {
        const finish = wake;
        wake = null;
        finish();
      }
    }

    for (;;) {
      if (opts.signal && opts.signal.aborted) return job;
      try {
        job = await StudioMac.api.get('/api/jobs/' + encodeURIComponent(jobId), {signal: opts.signal});
        backoff = interval;
        if (typeof opts.onUpdate === 'function') opts.onUpdate(job);
        if (!job || terminal.indexOf(job.state) >= 0) return job;
      } catch (err) {
        if (err && err.name === 'AbortError') throw err;
        if (typeof opts.onLost === 'function') opts.onLost(err, retryNow);
        await waitFor(backoff);
        backoff = Math.min(backoff * 2, MAX_POLL_BACKOFF);
        continue;
      }
      await new Promise((resolve) => global.setTimeout(resolve, interval));
    }
  }

  /* ---- uploads ---------------------------------------------------------- */

  /* Import bytes into the gallery. */
  function importDerived(blob, tool, parentJobId, options) {
    const opts = options || {};
    const headers = {
      'Content-Type': blob.type || 'image/png',
      'X-Studio-Tool': tool || 'gallery-upload'
    };
    if (parentJobId) headers['X-Studio-Parent-Job'] = parentJobId;
    if (opts.mode) headers['X-Studio-Upscale-Mode'] = opts.mode;
    if (opts.sourceVideoId) headers['X-Studio-Source-Video'] = opts.sourceVideoId;
    if (opts.sourceArtifactId) headers['X-Studio-Source-Artifact'] = opts.sourceArtifactId;
    return StudioMac.api.upload('/api/jobs/import', blob, headers, {signal: opts.signal});
  }

  function importPicture(blob, tool, parentJobId, options) {
    return importDerived(blob, tool, parentJobId, options);
  }

  /* ---- the strength of a LoRA -------------------------------------------- */

  /* The step of the strength: five hundredths of a whole. */
  const LORA_STRENGTH_STEP = 0.05;
  /* The bounds of the strength: zero is off, two is twice as hard. */
  const LORA_STRENGTH_MIN = 0;
  const LORA_STRENGTH_MAX = 2;
  /* How long a button is held before it repeats, and how often it does. */
  const LORA_HOLD_START_MS = 400;
  const LORA_HOLD_REPEAT_MS = 120;

  function clampLoraStrength(value) {
    const number = Number(value);
    if (!isFinite(number)) return 1;
    return Math.min(LORA_STRENGTH_MAX, Math.max(LORA_STRENGTH_MIN, number));
  }

  /* The strength of a LoRA, said in two decimal places. */
  function loraStrengthText(value) {
    return clampLoraStrength(value).toFixed(2);
  }

  /* A button that repeats while it is held: one change at once, and
     another one every few hundred milliseconds after a short wait. */
  function holdRepeat(node, action) {
    let start = null;
    let repeat = null;
    let repeated = false;
    const stop = () => {
      if (start) { clearTimeout(start); start = null; }
      if (repeat) { clearInterval(repeat); repeat = null; }
    };
    node.addEventListener('pointerdown', (event) => {
      if (event.button !== undefined && event.button !== 0) return;
      stop();
      repeated = false;
      start = setTimeout(() => {
        repeat = setInterval(() => {
          repeated = true;
          action();
        }, LORA_HOLD_REPEAT_MS);
      }, LORA_HOLD_START_MS);
    });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach((name) => {
      node.addEventListener(name, stop);
    });
    node.addEventListener('click', () => {
      if (repeated) { repeated = false; return; }
      action();
    });
  }

  /* The strength of a LoRA: how hard it pushes. A row with a minus
     button, the value, and a plus button. The step is 0.05, and the
     value stays between 0 and 2. */
  function loraStrengthRow(options) {
    const opts = options || {};
    const step = opts.step === undefined ? LORA_STRENGTH_STEP : opts.step;
    const min = opts.min === undefined ? LORA_STRENGTH_MIN : opts.min;
    const max = opts.max === undefined ? LORA_STRENGTH_MAX : opts.max;
    let current = clampLoraStrength(opts.value);
    const row = el('div', 'lora-strength-row');
    const minus = el('button', 'lora-step', '-');
    minus.type = 'button';
    minus.setAttribute('aria-label', 'Weaker');
    minus.setAttribute('data-testid', opts.minusTestid || 'lora-minus');
    const value = el('span', 'lora-strength-value', current.toFixed(2));
    value.setAttribute('data-testid', opts.valueTestid || 'lora-value');
    const plus = el('button', 'lora-step', '+');
    plus.type = 'button';
    plus.setAttribute('aria-label', 'Stronger');
    plus.setAttribute('data-testid', opts.plusTestid || 'lora-plus');
    const change = (delta) => {
      const next = Math.round(Math.min(max, Math.max(min, current + delta)) * 100) / 100;
      if (next === current) return;
      current = next;
      value.textContent = current.toFixed(2);
      if (typeof opts.onChange === 'function') opts.onChange(current);
    };
    holdRepeat(minus, () => change(-step));
    holdRepeat(plus, () => change(step));
    row.appendChild(minus);
    row.appendChild(value);
    row.appendChild(plus);
    return row;
  }

  /* The LoRA chips and selected-strength rows shared by picture screens.
     Each screen keeps its own draft and repaint behavior. */
  function loraControls(options) {
    const opts = options || {};
    const loras = Array.isArray(opts.loras) ? opts.loras : [];
    if (!loras.length) return null;
    const selected = Array.isArray(opts.selected) ? opts.selected : [];
    const group = el('div', opts.groupClass || '');
    const row = el('div', 'chips');
    loras.forEach((lora) => {
      const chip = button('chip', lora.name, () => {
        const said = opts.onToggle(lora);
        if (said) {
          toast(said);
          return;
        }
        opts.onToggled();
      });
      chip.setAttribute('data-testid', opts.chipTestid);
      chip.setAttribute('data-lora-id', String(lora.lora_id));
      const note = StudioMac.state.loraNote(lora, opts.connectorLabel);
      if (note) chip.appendChild(el('span', 'chip-note', note));
      if (selected.some((item) => String(item.loraId) === String(lora.lora_id))) {
        chip.classList.add('is-on');
      }
      row.appendChild(chip);
    });
    group.appendChild(row);
    if (!selected.length) return group;
    const rows = el('div', 'lora-rows');
    selected.forEach((item) => {
      const lora = StudioMac.state.loraById(loras, item.loraId);
      const selectedRow = el('div', 'lora-row');
      selectedRow.setAttribute('data-testid', 'lora-row');
      selectedRow.setAttribute('data-lora-id', String(item.loraId));
      selectedRow.appendChild(el('span', 'lora-row-name', lora ? lora.name : 'LoRA'));
      selectedRow.appendChild(loraStrengthRow({
        value: opts.strengthOf(item),
        onChange: (value) => opts.onStrengthChange(item, value)
      }));
      rows.appendChild(selectedRow);
    });
    group.appendChild(rows);
    return group;
  }

  /* ---- the restart ------------------------------------------------------ */

  /* Stop this Mac and start it again, then reload the page.

     The old Mac needs a moment to go away before the new one comes
     back: the page reloads when this Mac answers again. The line that
     says what happened belongs to the caller. */
  async function restartMac(report) {
    const say = typeof report === 'function' ? report : function () {};
    say('Restarting…');
    try {
      await StudioMac.api.post('/api/settings/restart', {});
    } catch (err) {
      say(StudioMac.api.messageOf(err));
      if (StudioMac.router && typeof StudioMac.router.reportError === 'function') {
        StudioMac.router.reportError(err);
      }
      return false;
    }
    await new Promise((resolve) => global.setTimeout(resolve, 3000));
    let away = false;
    for (let tries = 0; tries < 90; tries += 1) {
      try {
        await StudioMac.api.get('/api/health');
        if (away) {
          global.location.reload();
          return true;
        }
      } catch (err) {
        /* the old Mac is on its way out */
        away = true;
      }
      await new Promise((resolve) => global.setTimeout(resolve, 1000));
    }
    say(StudioMac.wording.This() + ' did not come back. Try again in a moment.');
    return false;
  }

  /* Keep only the latest question of a screen, including during its debounce. */
  function estimateRequest(options) {
    let timer = null, generation = 0, key = '', disposed = false;

    function clear() {
      generation += 1;
      if (timer !== null) global.clearTimeout(timer);
      timer = null;
      key = '';
    }

    async function ask(query, mine) {
      let answer = null;
      try { answer = await options.load(query); } catch (err) { /* Retry on the next change. */ }
      if (disposed || mine !== generation) return;
      options.apply(answer || null);
      /* A synchronous repaint must not immediately retry a failed question. */
      if (!answer && mine === generation) key = '';
    }

    return {
      request: function (query) {
        if (disposed) return false;
        const api = StudioMac.api || {};
        const next = query ? (api.estimateQuery ? api.estimateQuery(query) : JSON.stringify(query)) : '';
        if (next === key) return false;
        clear();
        key = next;
        if (query) {
          const mine = generation;
          if (options.delay) timer = global.setTimeout(() => {
            timer = null;
            ask(query, mine);
          }, options.delay);
          else ask(query, mine);
        }
        return true;
      },
      clear: clear,
      dispose: function () { disposed = true; clear(); }
    };
  }

  StudioMac.fmt = fmt;
  StudioMac.ui = {
    el: el,
    button: button,
    engineCard: engineCard,
    setLabel: setLabel,
    icon: icon,
    iconButton: iconButton,
    brandLockup: brandLockup,
    brandSubline: brandSubline,
    dockAction: dockAction,
    sourcePicker: sourcePicker,
    supportLinks: supportLinks,
    removableChip: removableChip,
    statusBadge: statusBadge,
    clear: clear,
    sizePicker: sizePicker,
    sizeCustomRows: sizeCustomRows,
    sizeSummary: sizeSummary,
    sizeValueOf: sizeValueOf,
    sizeDefaultsOf: sizeDefaultsOf,
    groupEngineChoices: groupEngineChoices,
    lengthChoicesOf: lengthChoicesOf,
    pictureOptions: pictureOptions,
    optionsPanel: optionsPanel,
    engineSizes: engineSizes,
    emptyState: emptyState,
    errorPanel: errorPanel,
    skeletons: skeletons,
    waitingState: waitingState,
    restartMac: restartMac,
    toast: toast,
    failureNotices: {
      add: addFailure,
      dismiss: dismissFailures,
      host: failureHost,
      pending: function () { return failures.pending.length; }
    },
    guideButton: guideButton,
    openDialog: openDialog,
    closeDialog: closeDialog,
    openSheet: openSheet,
    dockFooter: dockFooter,
    overflowMenu: overflowMenu,
    confirmDanger: confirmDanger,
    confirmEgress: confirmEgress,
    confirmOffBox: confirmOffBox,
    withClear: withClear,
    boxPicker: boxPicker,
    privacyOf: privacyOf,
    needsConsent: needsConsent,
    costFor: costFor,
    retryJob: retryJob,
    advisor: advisor,
    openPicker: openPicker,
    pickerShowPrivate: readPickerShowPrivate,
    pickJob: pickJob,
    pickVideo: pickVideo,
    pickAsset: pickAsset,
    pickAssets: pickAssets,
    pickPictures: pickPictures,
    chooseFile: chooseFile,
    chooseFiles: chooseFiles,
    uploadEach: uploadEach,
    batchMessage: batchMessage,
    toPng: toPng,
    canvasToPng: canvasToPng,
    shareFile: shareFile,
    copyText: copyText,
    beforeAfter: beforeAfter,
    askText: askText,
    pollJob: pollJob,
    workingStatus: workingStatus,
    clampLoraStrength: clampLoraStrength,
    loraStrengthText: loraStrengthText,
    loraStrengthRow: loraStrengthRow,
    loraControls: loraControls,
    WORK_KEYS: WORK_KEYS,
    saveWork: saveWork,
    readWork: readWork,
    clearWork: clearWork,
    importPicture: importPicture,
    importDerived: importDerived,
    estimateRequest: estimateRequest
  };
})(window);
