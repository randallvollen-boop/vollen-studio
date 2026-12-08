/* Studio Mac — the camera of a shot, in words.

   Four choices: the body of the camera, the lens, the focal length and the
   aperture. They make one plain phrase, and the phrase goes after the words
   the operator typed. What was typed stays as it is, and a second choice
   swaps the phrase of the first one instead of piling up under it. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  /* The lists. Every entry says what it is called and what it adds to the
     prompt. An entry with no words adds nothing: "Any" is that choice. */
  const LISTS = {
    cameras: [
      {id: 'any', label: 'Any', words: ''},
      {id: 'cinema', label: 'Full-frame cinema', words: 'shot on a full-frame cinema camera'},
      {id: 'super35', label: 'Super 35 cinema', words: 'shot on a Super 35 cinema camera'},
      {id: 'large', label: 'Large-format film', words: 'shot on large-format film'},
      {id: 'film16', label: '16mm film', words: 'shot on 16mm film with soft grain'},
      {id: 'digital', label: 'Mirrorless digital', words: 'shot on a mirrorless digital camera'}
    ],
    lenses: [
      {id: 'any', label: 'Any', words: ''},
      {id: 'anamorphic', label: 'Anamorphic', words: 'with an anamorphic lens and oval bokeh'},
      {id: 'vintage', label: 'Vintage prime', words: 'with a vintage prime lens, soft and warm'},
      {id: 'clean', label: 'Clean modern', words: 'with a clean modern lens, sharp from edge to edge'},
      {id: 'soft', label: 'Soft portrait', words: 'with a soft portrait lens and smooth bokeh'},
      {id: 'macro', label: 'Macro', words: 'with a macro lens, close and detailed'}
    ],
    focal: [
      {id: '14', label: '14mm', words: '14mm lens'},
      {id: '24', label: '24mm', words: '24mm lens'},
      {id: '35', label: '35mm', words: '35mm lens'},
      {id: '50', label: '50mm', words: '50mm lens'},
      {id: '85', label: '85mm', words: '85mm lens'},
      {id: '135', label: '135mm', words: '135mm lens'}
    ],
    apertures: [
      {id: 'f14', label: 'f/1.4', words: 'f/1.4, very shallow depth of field'},
      {id: 'f28', label: 'f/2.8', words: 'f/2.8, shallow depth of field'},
      {id: 'f56', label: 'f/5.6', words: 'f/5.6, medium depth of field'},
      {id: 'f11', label: 'f/11', words: 'f/11, deep focus, everything sharp'}
    ]
  };

  /* The name of each list, and what each list offers first. */
  const LABELS = {
    cameras: 'Camera',
    lenses: 'Lens',
    focal: 'Focal length',
    apertures: 'Aperture'
  };

  const DEFAULTS = {
    cameras: 'any',
    lenses: 'any',
    focal: '35',
    apertures: 'f56'
  };

  /* The other names a choice may come under. */
  const ALIASES = {
    camera: 'cameras',
    lens: 'lenses',
    focalLength: 'focal',
    aperture: 'apertures'
  };

  /* The entry of a list that a choice names. A choice may be the name of
     the entry or the entry itself; nothing chosen is nothing. */
  function entryOf(name, wanted) {
    const list = LISTS[name] || [];
    if (wanted === undefined || wanted === null || wanted === '') return null;
    if (typeof wanted === 'object') return wanted.words ? wanted : null;
    const text = String(wanted);
    return list.filter((entry) => entry.id === text || entry.label === text)[0] || null;
  }

  /* The choice of one list, whichever name it comes under. */
  function choiceOf(chosen, name) {
    if (!chosen) return undefined;
    if (chosen[name] !== undefined) return chosen[name];
    const alias = Object.keys(ALIASES).filter((key) => ALIASES[key] === name)[0];
    return alias ? chosen[alias] : undefined;
  }

  /* The one phrase a choice makes: "shot on a full-frame cinema camera,
     35mm lens, f/2.8, shallow depth of field". Nothing chosen, nothing said. */
  function phraseOf(choice) {
    const chosen = choice || {};
    const parts = [];
    Object.keys(LISTS).forEach((name) => {
      const entry = entryOf(name, choiceOf(chosen, name));
      if (entry && entry.words) parts.push(entry.words);
    });
    return parts.join(', ');
  }

  /* The phrases we added, the last one first. A new choice takes the old
     ones out again, so the prompt holds one camera phrase and not a pile. */
  const added = [];

  /* The prompt with the phrase of a choice after the words: what was typed
     is left alone, and the phrase of an earlier choice is swapped. */
  function appendTo(prompt, phrase) {
    let base = String(prompt === undefined || prompt === null ? '' : prompt);
    const extra = String(phrase === undefined || phrase === null ? '' : phrase).trim();
    if (!extra) return base;
    added.forEach((old) => {
      const at = base.indexOf(old);
      if (at >= 0) base = base.slice(0, at) + base.slice(at + old.length);
    });
    added.push(extra);
    while (added.length > 4) added.shift();
    base = base.replace(/\s+$/, '');
    if (!base) return extra;
    return base + (/[.!?]$/.test(base) ? ' ' : '. ') + extra;
  }

  /* The icon of the camera: the one of the registry, or the film strip. */
  function iconName() {
    const icons = global.Studio && global.Studio.icons;
    if (icons && typeof icons.keys === 'function' && icons.keys().indexOf('camera') >= 0) {
      return 'camera';
    }
    return 'film';
  }

  /* The sheet: the four choices and the button that adds the phrase. The
     words of the operator are read and written through `opts`, so every
     screen keeps its own prompt. */
  function openSheet(options) {
    const opts = options || {};
    const ui = StudioMac.ui;
    if (!ui) return null;
    const body = ui.el('div', 'stack sheet-body');
    body.style.display = 'flex';
    body.style.flexDirection = 'column';
    body.style.gap = 'var(--studio-space-3)';
    const chosen = {};
    const preview = ui.el('p', 'field-hint');
    preview.setAttribute('data-testid', 'camera-preview');

    /* The phrase of the choices of now, said under them. */
    function say() {
      preview.textContent = phraseOf(chosen) || 'Nothing is added to the prompt.';
    }

    Object.keys(LISTS).forEach((name) => {
      chosen[name] = DEFAULTS[name];
      const field = ui.el('label', 'field');
      field.appendChild(ui.el('span', 'field-label', LABELS[name]));
      const select = ui.el('select', 'select');
      select.setAttribute('data-testid', 'camera-' + name);
      LISTS[name].forEach((entry) => {
        const option = ui.el('option', '', entry.label);
        option.value = entry.id;
        if (entry.id === chosen[name]) option.selected = true;
        select.appendChild(option);
      });
      select.value = chosen[name];
      select.addEventListener('change', () => {
        chosen[name] = select.value;
        say();
      });
      field.appendChild(select);
      body.appendChild(field);
    });

    say();
    body.appendChild(preview);

    let sheet = null;
    const add = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Add', () => {
      const phrase = phraseOf(chosen);
      const words = typeof opts.read === 'function' ? opts.read() : '';
      const next = appendTo(words, phrase);
      if (typeof opts.write === 'function') opts.write(next);
      if (sheet) sheet.close();
    });
    add.setAttribute('data-testid', 'camera-add');
    sheet = ui.openSheet({title: 'Camera', body: body, actions: [add]});
    return sheet;
  }

  StudioMac.camera = {
    lists: LISTS,
    phraseOf: phraseOf,
    appendTo: appendTo,
    iconName: iconName,
    openSheet: openSheet
  };
})(window);
