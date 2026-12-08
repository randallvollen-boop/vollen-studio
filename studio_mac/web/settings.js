/* Studio Mac — the settings screen.

   Four groups: Everyday, Services & keys, Storage & media and Advanced.
   Every change is saved at once, and one line says what happened: Saving,
   Saved, Restart required, or the reason it was refused.

   A key is never shown. The screen only says whether one is there. Every
   name, every address and every model comes from the Mac itself. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The About sheet: the two licence texts, and where to read them. The
     file names come from the Mac, so a licence that is not there is not
     offered. */
  const ABOUT_LICENCE_LINKS = [
    {file: 'LICENSE', href: '/about/licence', label: 'Read the noncommercial licence'},
    {file: 'LICENSE-TRIAL', href: '/about/licence-trial', label: 'Read the free trial licence'}
  ];

  /* The names of the product are not free to use. */
  const ABOUT_TRADEMARK =
    '"Vollen Studio" and "Vollen Data" are trademarks of Randall Vollen. ' +
    'The licences grant no rights to these names; forks must use a different name and logo.';

  /* The line under the buttons. */
  const ABOUT_THANKS = 'Thank you. It keeps the studio on your own Mac.';

  /* What the support is for, above the buttons. */
  const ABOUT_SUPPORT_TEXT =
    'Everything here is free, with no ads. If it is useful to you, you can help fund ' +
    'the research and small projects.';

  /* The shipped defaults of the Advisor: on, the cloud model, a light
     touch, the lowest level of what it sees, and a question before every
     send. The instruction texts are empty here: an empty one means the
     text the Mac ships with. */
  const advisor = ui.advisor || {};
  const DEFAULT_ADVISOR = Object.assign({}, advisor.DEFAULTS, {
    rules: '',
    family_rules: {},
    picture_rules: '',
    advanced_rules: ''
  });

  /* Describe keeps its own provider and model. Existing Macs used this
     choice before it was shown in Settings. */
  const DEFAULT_DESCRIBE = {
    provider: '',
    model: ''
  };

  const DEFAULT_AGENT = {
    provider: 'xai',
    model: ''
  };

  /* The three levels of what the Advisor sees, and what each one sends. */
  const ADVISOR_LEVELS = advisor.LEVELS || [];

  /* The time zones the operator may choose from. The times of the jobs
     and of the gallery are told in the one that is chosen. */
  const TIME_ZONES = [
    {id: 'America/New_York', label: 'Eastern'},
    {id: 'America/Chicago', label: 'Central'},
    {id: 'America/Denver', label: 'Mountain'},
    {id: 'America/Los_Angeles', label: 'Pacific'},
    {id: 'UTC', label: 'UTC'},
    {id: 'Europe/London', label: 'London'}
  ];

  /* The time zone the times are told in. */
  const DEFAULT_TIME_ZONE = 'America/New_York';

  /* The same words inside a sentence: "It sends your words." */
  function sendsText(level) {
    const text = String((level && level.sends) || '');
    if (!text) return '';
    return text.charAt(0).toLowerCase() + text.slice(1);
  }

  /* The engine a service offers when it offers only one: the default of
     that service. It is not a choice the operator makes. */
  function isDefaultEngine(engine) {
    if (!engine) return true;
    if (String(engine.id || '').toLowerCase() === 'default') return true;
    return String(engine.label || '').toLowerCase() === 'default';
  }

  /* The ComfyUI of this Mac. A Mac without one has no engine of its own,
     and says so. */
  function comfyConnectors(payload) {
    const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
    return connectors.filter((spec) => spec && spec.id === 'local_comfy');
  }

  /* The ComfyUI that runs the pictures on this Mac. */
  function localComfyOf(payload) {
    const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
    return connectors.filter((spec) => spec && spec.id === 'local_comfy')[0] || null;
  }

  /* The service a new picture starts on, when the operator named none:
     the engine of this Mac when this Mac really has one, and the first
     service that is there otherwise. A Mac with only one cloud service
     has no engine of its own, and the picture starts on that service. */
  function firstServiceName(payload) {
    return comfyConnectors(payload).length
      ? 'The engine of this Mac' : 'First available service';
  }

  /* The name of the service a new picture starts on: the engine of the
     service, and the service itself. When no service is named and this
     Mac has no engine of its own, the picture starts on the first
     service that is there. */
  function defaultServiceName(payload, engine, service) {
    if (service) {
      return isDefaultEngine(engine)
        ? service.label
        : service.label + ' ' + (engine ? (engine.label || engine.id) : '');
    }
    if (engine) return engine.label || engine.id;
    return firstServiceName(payload);
  }

  /* The shape of a size of pixels: the way the table of sizes names it. */
  function shapeOfPixels(width, height) {
    if (!width || !height || width === height) return 'square';
    return height > width ? 'portrait' : 'landscape';
  }

  /* The ComfyUI whose row the Connections group shows.

     The picture service of this Mac comes first: it is the one that is
     used. */
  function comfyRowOf(payload) {
    const services = (payload && Array.isArray(payload.services)) ? payload.services : [];
    const comfy = (payload && payload.comfy) || {};
    if (!state.allowsService('local_comfy')) return null;
    const local = services.filter((item) => item && item.id === 'local_comfy')[0] || null;
    return {
      label: comfy.label || 'Picture service',
      state: local ? local.state : null,
      testid: 'settings-row-comfy'
    };
  }

  /* The sizes a service names for a picture.

     A ComfyUI keeps a table of sizes of its own, and the picker of the
     shapes shows that table. A cloud service has no table: it names the
     sizes it makes, and those are the only ones it makes. They are read
     from the capability of the service, where the model behind the
     engine publishes them. */
  function pictureSizesOf(payload, engine, connectorId) {
    if (!engine) return [];
    const own = ui.engineSizes(engine);
    if (own.length) return [];
    const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
    const spec = connectors.filter((item) => item && item.id === connectorId)[0];
    if (!spec || !Array.isArray(spec.capabilities)) return [];
    const capability = spec.capabilities.filter(
      (item) => item && item.id === 't2i')[0];
    if (!capability || !Array.isArray(capability.models)) return [];
    const model = capability.models.filter(
      (item) => item && item.engine_id === engine.id)[0];
    const resolutions = (model && Array.isArray(model.resolutions)) ? model.resolutions : [];
    return resolutions.map((name) => {
      const parts = String(name || '').split('x');
      const width = Number(parts[0]) || 0;
      const height = Number(parts[1]) || 0;
      return {
        label: String(name || ''),
        width: width,
        height: height,
        shape: shapeOfPixels(width, height)
      };
    });
  }

  /* The size of a new picture, in one line. A service that names the
     sizes it makes is named by the one that was chosen; a service with
     a table of sizes is named by its shape. */
  function pictureSizeText(payload, defaults, engine) {
    const saved = defaults || {};
    const value = ui.sizeValueOf(saved);
    const named = pictureSizesOf(payload, engine, saved.connector);
    if (named.length) {
      const found = named.filter((size) =>
        size.width === value.width && size.height === value.height)[0];
      return (found || named[0]).label;
    }
    return ui.sizeSummary(value, engine);
  }

  /* The capabilities a change of a clip may use: the ones the choices of
     Edit video stand for. */
  const EDIT_VIDEO_CAPABILITIES = ['replace', 'restyle'];

  /* The groups, in the order they are shown. */
  const GROUPS = [
    {key: 'everyday', title: 'Everyday'},
    {key: 'connections', title: 'Connections'},
    {key: 'storage', title: 'Storage'},
    {key: 'advanced', title: 'Advanced'}
  ];

  /* What the Agent panel may do in this screen.

     set: the settings it may propose a change to, and the rows that
          hold them.
     open: the rows it may only open and point at.
     draft: the rows it may draft into. It opens the row and fills the
          editor with a definition it wrote; the operator reviews it,
          tests it and saves it by hand. It never saves a draft, never
          tests one and never switches one on.

     This is the one list of this screen: nothing else says what the
     agent may touch. */
  const AGENT_SETTINGS = {
    set: [
      'appearance', 'theme',
      'picture_defaults', 'picture_service', 'picture_quality', 'picture_size',
      'video_defaults', 'video_service', 'video_quality', 'video_duration',
      'video_resolution',
      'advisor', 'advisor_enabled', 'advisor_provider', 'advisor_model',
      'describe', 'describe_provider', 'describe_model',
      'queue', 'queue_limit',
      'thumbnails',
      'express_setup', 'start_express_setup',
      'tutorial', 'start_tutorial'
    ],
    open: [
      'service_keys', 'cloud_spend', 'import_hosts', 'folders', 'storage'
    ],
    draft: [
      'custom_providers'
    ]
  };

  /* ------------------------------------------------------------------ */
  /* small helpers                                                        */
  /* ------------------------------------------------------------------ */

  /* The state of a service as a badge: a dot and a word. Never colour
     on its own. */
  function healthBadge(code) {
    return ui.statusBadge(stateWord(code), stateKind(code));
  }

  /* The state of a service in one word: the value a summary row shows. */
  function stateWord(code) {
    const value = String(code || '').toLowerCase();
    if (value === 'active') return 'Ready';
    if (value === 'down') return 'Not working';
    if (value === 'disabled') return 'Off';
    if (value === 'not_set_up') return 'Not set up';
    return 'Not known';
  }

  /* The kind of the badge that goes with the word. */
  function stateKind(code) {
    const value = String(code || '').toLowerCase();
    if (value === 'active') return 'ok';
    if (value === 'down') return 'error';
    if (value === 'not_set_up') return 'warn';
    return 'off';
  }

  /* One line of a list: a name on the left, a value on the right. */
  function row(list, term, value) {
    const line = ui.el('div', 'definition-row');
    line.appendChild(ui.el('span', 'definition-term', term));
    const cell = ui.el('span', 'definition-value');
    if (value instanceof Node) cell.appendChild(value);
    else cell.textContent = value === undefined || value === null || value === '' ? '—' : String(value);
    line.appendChild(cell);
    list.appendChild(line);
    return line;
  }

  /* One field of a service, when the Mac says it may be changed. */
  function fieldOf(service, name) {
    const fields = (service && Array.isArray(service.fields)) ? service.fields : [];
    const found = fields.filter((item) => item && item.name === name)[0];
    return found || null;
  }

  /* A switch with its label. */
  function toggleRow(label, checked, testid, onChange) {
    const line = ui.el('label', 'settings-toggle');
    line.appendChild(ui.el('span', 'settings-toggle-label', label));
    const box = ui.el('input');
    box.type = 'checkbox';
    box.checked = checked === true;
    if (testid) box.setAttribute('data-testid', testid);
    line.appendChild(box);
    box.addEventListener('change', () => onChange(box.checked, box));
    return line;
  }

  /* A text field with its label. */
  function textRow(label, value, testid, onChange, options) {
    const opts = options || {};
    const wrap = ui.el('label', 'field');
    wrap.appendChild(ui.el('span', 'field-label', label));
    const input = ui.el('input', 'input');
    input.type = opts.type || 'text';
    if (opts.password) {
      input.type = 'password';
      input.autocomplete = 'off';
      input.setAttribute('autocomplete', 'off');
    }
    if (opts.maxLength) input.maxLength = opts.maxLength;
    if (opts.placeholder) input.placeholder = opts.placeholder;
    input.value = value === undefined || value === null ? '' : String(value);
    if (testid) input.setAttribute('data-testid', testid);
    wrap.appendChild(input);
    input.addEventListener('change', () => onChange(input.value, input));
    return wrap;
  }

  /* A number field with its label, its bounds and its step. A number
     outside the bounds is pulled back inside, and a number that is not a
     number at all puts the old one back. */
  function numberRow(label, value, testid, onChange, options) {
    const opts = options || {};
    const wrap = ui.el('label', 'field');
    wrap.appendChild(ui.el('span', 'field-label', label));
    const input = ui.el('input', 'input');
    input.type = 'number';
    if (opts.min !== undefined) input.min = String(opts.min);
    if (opts.max !== undefined) input.max = String(opts.max);
    input.step = opts.step ? String(opts.step) : '1';
    input.value = value === undefined || value === null ? '' : String(value);
    if (testid) input.setAttribute('data-testid', testid);
    wrap.appendChild(input);
    input.addEventListener('change', () => {
      const parsed = parseFloat(input.value);
      if (isNaN(parsed)) {
        input.value = value === undefined || value === null ? '' : String(value);
        return;
      }
      let wanted = parsed;
      if (opts.min !== undefined) wanted = Math.max(opts.min, wanted);
      if (opts.max !== undefined) wanted = Math.min(opts.max, wanted);
      input.value = String(wanted);
      onChange(wanted, input);
    });
    return wrap;
  }

  /* The sizes a service names for itself: one chip for each size, and
     the chosen one lit. A service that names its sizes has no size of
     the operator's own: they are the only ones it makes.

     The size that is lit is the one that was saved, or - when nothing
     was saved - the first one of the service: that is the size the
     picture will have. */
  function pictureSizeRow(sizes, value, onPick) {
    const box = ui.el('div', 'stack');
    box.style.display = 'flex';
    box.style.flexDirection = 'column';
    box.style.gap = 'var(--studio-space-2)';
    box.appendChild(ui.el('div', 'field-label', 'Size'));
    const chips = ui.el('div', 'chips');
    const chosen = sizes.filter((size) =>
      size.width === value.width && size.height === value.height)[0] || sizes[0];
    sizes.forEach((size) => {
      const chip = ui.button('chip', size.label, () => onPick(size));
      chip.setAttribute('data-testid', 'settings-default-size-' + size.label);
      if (size === chosen) chip.classList.add('is-on');
      chips.appendChild(chip);
    });
    box.appendChild(chips);
    return box;
  }

  /* One row of a group: what it is, what it is now, and the way into
     the panel that changes it. */
  function summaryRowNode(title, value, onOpen, options) {
    const opts = options || {};
    const row = ui.el('button',
      'settings-row' + (opts.danger ? ' settings-row--danger' : ''));
    row.type = 'button';
    if (opts.testid) row.setAttribute('data-testid', opts.testid);
    const text = ui.el('span', 'settings-row-text');
    text.appendChild(ui.el('span', 'settings-row-title', title));
    const line = ui.el('span', 'settings-row-value');
    if (value instanceof Node) {
      line.appendChild(value);
    } else {
      line.textContent = value === undefined || value === null || value === ''
        ? '—'
        : String(value);
    }
    text.appendChild(line);
    row.appendChild(text);
    if (opts.link) {
      /* A small way out to the provider's own console. The row is a
         button, so the link is a span that opens the page itself and
         keeps the row from opening its panel. */
      const out = ui.el('span', 'settings-row-link');
      out.setAttribute('role', 'link');
      out.setAttribute('tabindex', '0');
      out.setAttribute('title', opts.link.label);
      out.setAttribute('aria-label', opts.link.label);
      out.setAttribute('data-testid', (opts.testid || 'settings-row') + '-console');
      out.appendChild(ui.icon('external', {size: 'sm'}));
      const go = (event) => {
        event.preventDefault();
        event.stopPropagation();
        window.open(opts.link.url, '_blank', 'noopener,noreferrer');
      };
      out.addEventListener('click', go);
      out.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') go(event);
      });
      row.appendChild(out);
    }
    row.appendChild(ui.el('span', 'settings-row-chevron', '›'));
    row.addEventListener('click', () => {
      if (typeof onOpen === 'function') onOpen();
    });
    return row;
  }

  /* The date of a saved key, in words a person can read. */
  function savedAtOf(value) {
    if (!value) return '';
    const when = new Date(value);
    if (isNaN(when.getTime())) return '';
    return when.toLocaleString();
  }

  /* ------------------------------------------------------------------ */
  /* the About sheet                                                      */
  /* ------------------------------------------------------------------ */

  /* The open About sheet, if there is one. */
  let aboutSheet = null;

  /* A link that leaves the page: it opens in a new tab, and the new
     tab may not reach back into this one. */
  function externalLink(href, label, className) {
    const link = ui.el('a', className || 'about-link', label);
    link.href = href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }

  /* The About payload: what this Mac is running and the only place in
     Settings that carries the ways to support it. */
  let aboutPayload = null;
  let aboutPending = null;

  function readAbout() {
    if (aboutPayload) return Promise.resolve(aboutPayload);
    if (!aboutPending) {
      aboutPending = StudioMac.api.get('/api/about').then((payload) => {
        aboutPayload = payload || null;
        aboutPending = null;
        return aboutPayload;
      }, (err) => {
        /* The mark is cleared, so the next ask tries again. */
        aboutPending = null;
        throw err;
      });
    }
    return aboutPending;
  }

  /* What this Mac is running, read from the Mac itself. */
  async function loadAbout() {
    try {
      return await readAbout();
    } catch (err) {
      StudioMac.router.reportError(err);
      return null;
    }
  }

  /* The sheet: the name, the licence, and the ways to help. Nothing
     here asks for anything.

     The walkthrough ends on this sheet, so it is opened from outside
     the Settings screen as well. */
  function openAboutSheet() {
    /* One About sheet at a time. */
    if (aboutSheet) {
      ui.closeDialog(aboutSheet.dialog);
      aboutSheet = null;
    }
    const body = ui.el('div', 'about-sheet');
    const sheet = ui.openSheet({
      title: 'About Vollen Studio',
      body: body,
      onClose: () => { aboutSheet = null; }
    });
    aboutSheet = sheet;
    body.appendChild(ui.skeletons(2));
    loadAbout().then((payload) => {
      ui.clear(body);
      if (!payload) {
        body.appendChild(ui.errorPanel(
          'The About details could not be read from this Mac.',
          () => openAboutSheet(),
          'Try again'
        ));
        return;
      }
      paintAbout(body, payload);
    });
    return sheet;
  }

  function paintAbout(body, payload) {
    const licence = payload.licence || {};
    const files = Array.isArray(licence.files) ? licence.files : [];

    /* The name, the words under it, and the version. */
    const head = ui.el('div', 'about-head');
    head.appendChild(ui.brandLockup());
    head.appendChild(ui.brandSubline('about-subline'));
    head.appendChild(ui.el('p', 'about-version', 'version ' + (payload.version || 'unknown')));
    body.appendChild(head);

    /* The licence, in one paragraph. */
    if (licence.summary) {
      body.appendChild(ui.el('p', 'about-text', licence.summary));
    }

    /* The two licences, to read in full. */
    const links = ui.el('div', 'about-links');
    ABOUT_LICENCE_LINKS.forEach((entry) => {
      if (files.indexOf(entry.file) < 0) return;
      links.appendChild(externalLink(entry.href, entry.label));
    });
    if (links.childNodes.length) body.appendChild(links);

    body.appendChild(ui.el('p', 'about-fine', ABOUT_TRADEMARK));

    /* Support the project: one button for every way to help. */
    const block = ui.el('div', 'about-donate');
    const buttons = ui.supportLinks(payload, {
      containerClass: 'about-links',
      linkClass: 'ds-btn ds-btn--secondary'
    });
    if (buttons.childNodes.length) {
      block.appendChild(ui.el('div', 'about-donate-title', 'Support the project'));
      block.appendChild(ui.el('p', 'about-fine', ABOUT_SUPPORT_TEXT));
      block.appendChild(buttons);
    }

    /* The PayPal code, small, under the buttons. */
    const qr = String(payload.qr || '').trim();
    if (qr) {
      const caption = ui.el('p', 'about-fine', 'Scan with your phone to donate with PayPal');
      const picture = ui.el('img', 'about-qr');
      picture.src = '/web/' + qr;
      picture.alt = 'The PayPal code to scan';
      picture.loading = 'lazy';
      /* A picture that is not there is not shown. */
      picture.addEventListener('error', () => {
        picture.remove();
        caption.remove();
      });
      block.appendChild(picture);
      block.appendChild(caption);
    }
    if (block.childNodes.length) body.appendChild(block);

    body.appendChild(ui.el('p', 'about-fine', ABOUT_THANKS));

    /* Business use: where a commercial licence is asked for. */
    const contact = String(licence.commercial_contact || '').trim();
    const business = ui.el('p', 'about-text');
    business.appendChild(ui.el('span', '', 'For business use: '));
    if (contact.indexOf('@') >= 0) {
      const mail = ui.el('a', 'about-mail', contact);
      mail.href = 'mailto:' + contact;
      business.appendChild(mail);
    } else {
      business.appendChild(ui.el('span', '', contact));
    }
    body.appendChild(business);
  }

  /* Whether the address asks for the About sheet: the express setup
     ends on it. */
  function aboutWanted() {
    return String(global.location.hash || '').indexOf('?about=1') >= 0;
  }

  /* ------------------------------------------------------------------ */
  /* the services                                                         */
  /* ------------------------------------------------------------------ */

  /* The services of the Connections group, in two piles.

     The first pile is the services that are set up and may be used: they
     are shown right away. The second pile waits folded under "More
     services": the services that are not set up, and the services that
     carry a key but have no connector of their own. The studio cannot
     send work to those yet, and they are rarely wanted.

     The pile is decided by what the Mac publishes, never by the name of
     a service: the Mac may add a service and this screen keeps up. */
  function splitServices(services) {
    const list = Array.isArray(services) ? services : [];
    const working = [];
    const later = [];
    list.forEach((entry) => {
      if (!entry || entry.id === 'local_comfy') return;
      if (entry.key_only === true || entry.working === false) {
        later.push(entry);
        return;
      }
      working.push(entry);
    });
    return {working: working, later: later};
  }

  /* ---- what each service can do ---------------------------------------- */

  /* What the services of this Mac can do: the map of the tasks of every
     service that is ready, and the services that are not ready, with the
     reason they may not.

     A studio that has no capability map says nothing about its
     services: then there is no map, and no row. The map is read when it
     is asked for, so it always says what the services may do now. */
  function serviceMapOf() {
    const map = StudioMac.capabilityMap;
    if (!map || typeof map.tasks !== 'function' ||
        typeof map.serviceMap !== 'function') return null;
    let found = null;
    try {
      found = map.serviceMap();
    } catch (err) {
      return null;
    }
    if (!found || !Array.isArray(found.services)) return null;
    return {
      services: found.services,
      notReady: Array.isArray(found.notReady) ? found.notReady : []
    };
  }

  /* How many services the map holds: the ones that may do something, and
     the ones that may not. */
  function serviceMapCount(map) {
    if (!map) return 0;
    return map.services.length + map.notReady.length;
  }

  /* What the row of the map says: how many services it holds. */
  function serviceMapText(map) {
    const count = serviceMapCount(map);
    if (!count) return 'No service';
    if (count === 1) return '1 service';
    return count + ' services';
  }

  /* The row of the map: what each service can do, and the way into the
     panel that says it. There is no row when the studio has no
     capability map: then it knows nothing about its services. */
  function serviceMapRow(onOpen) {
    const map = serviceMapOf();
    if (!map) return null;
    return summaryRowNode('What each service can do', serviceMapText(map), onOpen,
      {testid: 'settings-service-map'});
  }

  /* The panel of the map: every service that may do something, with the
     tasks it may do, and the services that may not, with the reason.

     Only words are written: the map says what the services may do, and
     nothing else. */
  function serviceMapPanel(host, map) {
    const found = map || serviceMapOf();
    if (!found) {
      host.appendChild(ui.el('p', 'settings-note',
        'This studio has no map of its services.'));
      return;
    }
    found.services.forEach((entry) => {
      const group = ui.el('div', 'settings-group');
      group.setAttribute('data-testid',
        'settings-service-map-' + String(entry.connectorId || ''));
      group.appendChild(ui.el('div', 'settings-group-title', entry.service));
      (entry.tasks || []).forEach((name) => {
        group.appendChild(ui.el('p', 'settings-note', name));
      });
      host.appendChild(group);
    });
    found.notReady.forEach((entry) => {
      const line = ui.el('p', 'settings-note');
      line.setAttribute('data-testid', 'settings-service-map-not-ready');
      line.textContent = String(entry.service || '') +
        ' — not ready: ' + String(entry.reason || '');
      host.appendChild(line);
    });
  }

  /* The cloud services that make a clip: the ones that publish a clip
     from words or a clip from a picture. The connector payload already
     contains only the engines the operator chose to keep visible. */
  function videoServices(payload) {
    const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
    return connectors.filter((spec) => spec &&
      Array.isArray(spec.capabilities) &&
      spec.capabilities.some((capability) => capability &&
        (capability.id === 't2v' || capability.id === 'i2v')));
  }

  function videoServiceOf(payload, connectorId) {
    if (!connectorId) return null;
    return videoServices(payload).filter((spec) => spec.id === connectorId)[0] || null;
  }

  /* What one service publishes for one mode of a clip: the engines it
     has and the models behind them. */
  function videoCapability(payload, connectorId, mode) {
    const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
    const spec = connectors.filter((item) => item && item.id === connectorId)[0];
    if (!spec || !Array.isArray(spec.capabilities)) return null;
    return spec.capabilities.filter((item) => item && item.id === mode)[0] || null;
  }

  /* The visible engines of one service for one mode of a clip. */
  function videoEngines(payload, connectorId, mode) {
    const capability = videoCapability(payload, connectorId, mode);
    if (!capability || !Array.isArray(capability.engines)) return [];
    return capability.engines;
  }

  /* One engine of the saved default, as the Mac publishes it. */
  function videoEngineOf(payload, connectorId, mode, engineId) {
    if (!engineId) return null;
    return videoEngines(payload, connectorId, mode).filter(
      (engine) => engine && engine.id === engineId
    )[0] || null;
  }

  /* The model behind an engine, as the service declares it. An engine
     may carry more than one model, and the one that was chosen is the
     one that is named. An engine that is not shown is no model at all:
     the operator has hidden it. */
  function videoModelOf(payload, connectorId, mode, engineId, modelId) {
    if (!engineId) return null;
    const shown = videoEngines(payload, connectorId, mode).filter(
      (engine) => engine && engine.id === engineId
    )[0];
    if (!shown) return null;
    const capability = videoCapability(payload, connectorId, mode);
    if (!capability || !Array.isArray(capability.models)) return null;
    const found = capability.models.filter(
      (item) => item && item.engine_id === engineId
    );
    if (!found.length) return null;
    return found.filter((item) => item.id === modelId)[0] || found[0];
  }

  /* The default of a new clip, in the one line of its Settings row. */
  function videoDefaultsSummary(payload, defaults) {
    const saved = defaults || {};
    if (!saved.connector) return 'Not saved yet';
    const service = videoServiceOf(payload, saved.connector);
    /* A service that is not published any more - it was switched off,
       or this Mac does not have it - is not named here: the row says
       what the Mac will do instead. */
    if (!service) return 'First available';
    const mode = saved.mode === 'i2v' ? 'i2v' : 't2v';
    const engine = videoEngineOf(payload, saved.connector, mode, saved.engine);
    const declared = videoModelOf(
      payload, saved.connector, mode, saved.engine, saved.quality
    );
    const parts = [service.label || service.id];
    if (engine) parts.push(engine.label || engine.id);
    parts.push(mode === 'i2v' ? 'From picture' : 'From words');
    if (saved.duration) parts.push(saved.duration + ' s');
    if (saved.resolution) parts.push(String(saved.resolution));
    if (declared && declared.sound_choice) {
      parts.push(saved.sound === true ? 'Sound on' : 'Sound off');
    }
    return parts.join(' · ');
  }

  /* ------------------------------------------------------------------ */
  /* the screen                                                           */
  /* ------------------------------------------------------------------ */

  StudioMac.screens['#settings'] = {
    title: 'Settings',

    mount: function (root) {
      const model = {
        body: null,
        preferences: null,
        /* The money this Mac may spend on the cloud. */
        spend: null,
        /* The custom providers of this Mac. */
        providers: null,
        /* A provider draft the Agent wrote, waiting for the operator. */
        draft: null,
        /* Whether a draft is open for the operator. Nothing of the draft
           itself is read out of this screen. */
        draftOpen: false,
        /* The providers the Advisor and Describe may use, as the Mac
           names them. */
        advisorOptions: null,
        /* The rows the Agent panel may open: the way into each one and
           the title it is shown with. */
        sections: {},
        stopped: false,
        status: null,
        /* Whether the "More" of the Everyday card is open. The screen is
           drawn again when a setting changes, and the box stays as the
           operator left it. */
        moreOpen: false,
        /* How far the sweep of the pictures has come. */
        thumbnails: {running: false, done: 0, total: 0, kinds: []},
        /* The watcher of that sweep, and the way to stop it. */
        stopWatch: null
      };

      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'settings');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Settings'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', 'What ' +
        StudioMac.wording.this() + ' can do, and how it is set up.'));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('settings'));
      const refresh = ui.iconButton('refresh', 'Refresh', () => load(true), {testid: 'settings-refresh'});
      header.appendChild(refresh);
      screen.appendChild(header);

      /* The one line that says what happened. */
      const status = ui.el('p', 'settings-note settings-status');
      status.setAttribute('role', 'status');
      status.setAttribute('data-testid', 'settings-status');
      screen.appendChild(status);
      model.status = status;

      const body = ui.el('div');
      body.style.display = 'flex';
      body.style.flexDirection = 'column';
      body.style.gap = 'var(--studio-space-4)';
      screen.appendChild(body);
      root.appendChild(screen);

      function setStatus(text) {
        if (!model.status) return;
        model.status.textContent = text || '';
      }

      /* The preferences the Mac holds, over the shipped defaults. */
      function applyPreferences(answer) {
        model.preferences = answer || model.preferences || {};
        state.setPreferences(answer);
        /* The limits the bootstrap carries move with these settings, so
           the payload is fetched again: the other screens read the limit
           of an engine from it. Its connectors also hold the visible
           engines, so the Settings panel takes the fresh list too. */
        state.reload().then((bootstrap) => {
          if (model.stopped || !model.body || !bootstrap ||
              !Array.isArray(bootstrap.connectors)) return;
          model.body.connectors = bootstrap.connectors;
          if (panelSheet && typeof panelSheet.repaint === 'function') {
            panelSheet.repaint();
          }
          paint();
        }, function () { /* the screens keep what they have */ });
        return model.preferences;
      }

      /* ---- saving ---- */

      /* A change to the preferences: a part of them, field by field. */
      async function savePreferences(part) {
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', part);
          applyPreferences(answer);
          setStatus('Saved.');
          return answer;
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          await loadPreferences();
          paint();
          return null;
        }
      }

      /* A change to the runtime file: it is used after a restart. */
      async function saveRuntime(changes) {
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/settings/runtime', changes);
          model.body = await StudioMac.api.get('/api/settings');
          if (StudioMac.state && typeof StudioMac.state.reload === 'function') {
            await StudioMac.state.reload();
          }
          setStatus(answer && answer.restart_required ? 'Restart required.' : 'Saved.');
          paint();
          return answer;
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          await load();
          return null;
        }
      }

      /* ---- the groups ---- */

      /* A group of the screen: a name, and the rows in it. The rows are
         summaries: a tap opens the panel that holds the settings of that
         one row. */
      function groupCard(title, key) {
        const card = ui.el('section', 'card settings-group-card');
        card.setAttribute('data-testid', 'settings-group-' + key);
        const head = ui.el('div', 'settings-group-head');
        head.appendChild(ui.el('h2', 'settings-group-heading', title));
        card.appendChild(head);
        const list = ui.el('div', 'settings-rows');
        card.appendChild(list);
        return {node: card, list: list};
      }

      /* A group that waits folded. The rows of it are rarely wanted, and
         the screen is long enough without them. */
      function foldedGroupCard(title, key) {
        const card = ui.el('details', 'card settings-group-card settings-group-card--folded');
        card.setAttribute('data-testid', 'settings-group-' + key);
        const head = ui.el('summary', 'settings-group-head');
        head.appendChild(ui.el('h2', 'settings-group-heading', title));
        card.appendChild(head);
        const list = ui.el('div', 'settings-rows');
        card.appendChild(list);
        return {node: card, list: list};
      }

      /* One row of a group: what it is, what it is now, and the way into
         the panel that changes it.

         The rows the Agent panel may open are remembered: the way into
         them, and the title each one is shown with. */
      function summaryRow(title, value, onOpen, options) {
        const opts = options || {};
        const row = summaryRowNode(title, value, onOpen, opts);
        if (opts.section) {
          model.sections[opts.section] = {
            name: opts.section,
            label: title,
            open: onOpen,
            node: row
          };
        }
        return row;
      }

      /* The panel of a row: a sheet that holds the settings of one row.
         The screen behind it stays visible, and the sheet is closed with
         the Close in its header.

         The panel is drawn again when a setting inside it changed, so that
         the choice shows at once. */
      function openPanel(title, build, options) {
        const opts = options || {};
        const inner = ui.el('div', 'stack');
        inner.style.display = 'flex';
        inner.style.flexDirection = 'column';
        inner.style.gap = 'var(--studio-space-4)';
        const sheet = ui.openSheet({
          title: title,
          body: inner,
          size: opts.size || 'auto',
          onClose: () => {
            panelSheet = null;
            if (typeof opts.onClose === 'function') opts.onClose();
          }
        });
        panelSheet = sheet;
        sheet.repaint = () => {
          ui.clear(inner);
          build(inner, sheet);
        };
        sheet.repaint();
        return sheet;
      }

      /* The panel is drawn again, and the screen behind it with it. */
      function repaintPanel(sheet) {
        if (sheet && typeof sheet.repaint === 'function') sheet.repaint();
        paint();
      }

      /* ---- Everyday ---- */

      /* The services that may do the work of a screen: the ones this Mac
         publishes with the capability that screen needs. */
      function runOnServices(payload, screen) {
        const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
        const wanted = screen === 'edit_video' ? EDIT_VIDEO_CAPABILITIES : ['edit'];
        return connectors.filter((spec) => spec && Array.isArray(spec.capabilities) &&
          spec.capabilities.some((capability) => capability &&
            wanted.indexOf(capability.id) >= 0));
      }

      /* The service a screen opens on, in one line. */
      function runOnText(payload, screen) {
        const preferences = model.preferences || {};
        const saved = (preferences.run_on_by_screen || {})[screen] || null;
        if (!saved) return 'First available';
        const found = runOnServices(payload, screen).filter((spec) => spec.id === saved)[0];
        return found ? (found.label || found.id) : saved + ' (switched off)';
      }

      /* The panel of the Run on of one screen: the services it may open
         on, and the first service that is there. */
      function runOnPanel(host, payload, sheet, screen) {
        const preferences = model.preferences || {};
        const saved = (preferences.run_on_by_screen || {})[screen] || null;
        const group = ui.el('div', 'settings-group');
        group.setAttribute('data-testid', 'settings-run-on-' + screen);
        group.appendChild(ui.el('div', 'settings-group-title',
          screen === 'edit_video' ? 'Edit video' : 'Photo edits'));
        const rows = ui.el('div', 'stack');
        rows.style.display = 'flex';
        rows.style.flexDirection = 'column';
        rows.style.gap = 'var(--studio-space-2)';
        group.appendChild(rows);
        const choices = [{id: '', label: 'First available'}].concat(
          runOnServices(payload, screen).map((spec) => ({
            id: spec.id, label: spec.label || spec.id
          })));
        /* A service that is not on offer any more is shown as it is, so
           that it is not lost without a word. */
        if (saved && !choices.some((entry) => entry.id === saved)) {
          choices.push({id: saved, label: saved + ' (switched off)'});
        }
        const chips = ui.el('div', 'chips');
        choices.forEach((choice) => {
          const chip = ui.button('chip', choice.label, () => {
            /* One key only: the other screen keeps the service it has. */
            const wanted = {run_on_by_screen: {}};
            wanted.run_on_by_screen[screen] = choice.id ? choice.id : null;
            savePreferences(wanted).then((answer) => {
              if (answer) repaintPanel(sheet);
            });
          });
          chip.setAttribute('data-testid',
            'settings-run-on-' + screen + '-' + (choice.id ? choice.id : 'first'));
          if ((choice.id || '') === (saved || '')) chip.classList.add('is-on');
          chips.appendChild(chip);
        });
        rows.appendChild(chips);
        host.appendChild(group);
      }

      /* The Everyday group: picture defaults, appearance and the two
         cloud helpers.

         A row of a screen this Mac does not have is left out: the row
         would set something that cannot be used. */
      function everydayRows(list, payload) {
        const preferences = model.preferences || {};

        if (state.allowsScreen('create')) {
          list.appendChild(summaryRow(
            'New-picture defaults',
            defaultsText(payload),
            () => openPanel('New-picture defaults', (inner, sheet) => {
              everydayDefaults(inner, payload, sheet);
            }),
            {testid: 'settings-row-defaults', section: 'picture_defaults'}
          ));
        }

        if (state.allowsScreen('animate')) {
          list.appendChild(summaryRow(
            'New-video defaults',
            videoDefaultsText(payload),
            () => openPanel('New-video defaults', (inner, sheet) => {
              videoDefaultsPanel(inner, payload, sheet);
            }),
            {testid: 'settings-row-video-defaults', section: 'video_defaults'}
          ));
        }

        if (state.allowsScreen('photo-edits')) {
          list.appendChild(summaryRow(
            'Photo edits runs on',
            runOnText(payload, 'photo_edits'),
            () => openPanel('Photo edits runs on', (inner, sheet) => {
              runOnPanel(inner, payload, sheet, 'photo_edits');
            }),
            {testid: 'settings-row-photo-edits-run-on'}
          ));
        }

        if (state.allowsScreen('edit-video')) {
          list.appendChild(summaryRow(
            'Edit video runs on',
            runOnText(payload, 'edit_video'),
            () => openPanel('Edit video runs on', (inner, sheet) => {
              runOnPanel(inner, payload, sheet, 'edit_video');
            }),
            {testid: 'settings-row-edit-video-run-on'}
          ));
        }

        list.appendChild(summaryRow(
          'Appearance',
          appearanceText(),
          () => openPanel('Appearance', (inner) => {
            inner.appendChild(appearanceGroup());
          }),
          {testid: 'settings-row-appearance', section: 'appearance'}
        ));

        list.appendChild(summaryRow(
          'Time zone',
          timeZoneText(),
          () => openPanel('Time zone', (inner, sheet) => {
            inner.appendChild(timeZoneGroup(sheet));
          }),
          {testid: 'settings-row-time-zone', section: 'time_zone'}
        ));

        /* Whether a new result keeps the Private mark of the input it
           was made from. The row is here whether or not this Mac has a
           picture screen: the mark is a rule of the gallery, not of one
           screen. */
        list.appendChild(summaryRow(
          'Private carries to edits',
          privateCarriesText(),
          () => openPanel('Private carries to edits', (inner, sheet) => {
            inner.appendChild(privateCarriesGroup(sheet));
          }),
          {testid: 'settings-row-private-carries'}
        ));

        const advisor = advisorOf(preferences);
        list.appendChild(summaryRow(
          'Advisor',
          advisorText(advisor),
          () => openPanel('Advisor', (inner, sheet) => {
            advisorPanel = sheet;
            inner.appendChild(buildAdvisorCard(advisor, payload));
          }, {
            /* The instructions are long texts that are written by hand:
               the panel takes the whole screen. */
            size: 'full',
            onClose: () => { advisorPanel = null; }
          }),
          {testid: 'settings-row-advisor', section: 'advisor'}
        ));

        const describe = describeOf(preferences);
        list.appendChild(summaryRow(
          'Describe',
          'Picture to words',
          () => openPanel('Describe', (inner, sheet) => {
            describePanel = sheet;
            inner.appendChild(buildDescribeCard(describe));
          }, {
            onClose: () => { describePanel = null; }
          }),
          {testid: 'settings-row-describe', section: 'describe'}
        ));

        const agent = agentOf(preferences);
        list.appendChild(summaryRow(
          'Agent',
          'Set up screens with words',
          () => openPanel('Agent', (inner, sheet) => {
            agentPanel = sheet;
            inner.appendChild(buildAgentCard(agent));
          }, {
            onClose: () => { agentPanel = null; }
          }),
          {testid: 'settings-row-agent'}
        ));

        /* The walkthrough again, for an operator who wants to go through
           it once more. */
        list.appendChild(summaryRow(
          'Express setup',
          'Run it again',
          () => rerunSetup(),
          {testid: 'settings-row-express-setup', section: 'express_setup'}
        ));

        /* The first-run tutorial: one of each reusable, one step at a
           time. It never opens by itself: the operator starts it here.
           A Mac that has no tutorial screen does not offer it. */
        if (state.allowsScreen('tutorial')) {
          list.appendChild(summaryRow(
            'First-run tutorial',
            tutorialText(),
            () => rerunTutorial(),
            {testid: 'settings-row-tutorial', section: 'tutorial'}
          ));
        }
      }

      /* The answer to "does a Private input carry to its edits", in one
         line. */
      function privateCarriesText() {
        const preferences = model.preferences || {};
        return preferences.private_carries_to_edits === false ? 'Off' : 'On';
      }

      /* The switch of that answer, and what it means. */
      function privateCarriesGroup(sheet) {
        const preferences = model.preferences || {};
        const confirmed = preferences.private_carries_to_edits !== false;
        const group = ui.el('div', 'settings-group');
        group.appendChild(toggleRow(
          'Private carries to edits',
          confirmed,
          'settings-private-carries-to-edits',
          async (wanted, box) => {
            box.disabled = true;
            const answer = await savePreferences({private_carries_to_edits: wanted});
            if (!answer) box.checked = confirmed;
            repaintPanel(sheet);
          }
        ));
        group.appendChild(ui.el('div', 'field-hint',
          'New results stay Private when an input is Private. ' +
          'Checked when you make the job.'));
        return group;
      }

      /* The tutorial in one line: where it stopped, or that it is
         done. */
      function tutorialText() {
        const preferences = model.preferences || {};
        const tutorial = preferences.tutorial || {};
        if (tutorial.done === true) return 'Run it again';
        const step = parseInt(tutorial.current_step, 10);
        if (isFinite(step) && step > 1) return 'Continue at step ' + step;
        return 'Start it';
      }

      /* The tutorial again, from the beginning. The Mac is told that it
         is not done, and that the libraries are counted again, so that
         the steps may be done once more. */
      async function rerunTutorial() {
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            tutorial: {
              done: false,
              current_step: 1,
              skipped: [],
              baseline: {},
              since: null
            }
          });
          applyPreferences(answer);
          setStatus('Saved.');
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        StudioMac.router.go('#tutorial');
      }

      /* The walkthrough again, from the beginning. The Mac is told that
         it is not done, so that it may be picked up again later. */
      async function rerunSetup() {
        setStatus('Saving…');
        try {
          const answer = await StudioMac.api.patch('/api/preferences', {
            express_setup: {done: false, current_step: 1}
          });
          applyPreferences(answer);
          setStatus('Saved.');
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        StudioMac.router.go('#setup?step=1');
      }

      /* The default a new picture starts from, in one line. */
      function defaultsText(payload) {
        const preferences = model.preferences || {};
        const defaults = preferences.defaults || {};
        const engine = engineOf(payload, defaults.engine, defaults.connector);
        const service = pickedServiceOf(payload, defaults.connector);
        const name = defaultServiceName(payload, engine, service);
        return name + ' · ' + pictureSizeText(payload, defaults, engine);
      }

      /* The default a new clip starts from, in one line. */
      function videoDefaultsText(payload) {
        const preferences = model.preferences || {};
        const defaults = preferences.video_defaults || {};
        return videoDefaultsSummary(payload, defaults);
      }

      /* The appearance of this device, in one line. */
      function appearanceText() {
        const current = state.storedTheme() || 'auto';
        if (current === 'light') return 'Light';
        if (current === 'dark') return 'Dark';
        return 'Auto';
      }

      /* The time zone the times are told in, in one line. */
      function timeZoneText() {
        const preferences = model.preferences || {};
        const zone = String(preferences.time_zone || DEFAULT_TIME_ZONE);
        const found = TIME_ZONES.filter((item) => item.id === zone)[0];
        return found ? found.label : zone;
      }

      /* The time zone of the operator: the times of the jobs and of the
         gallery are told in it. */
      function timeZoneGroup(sheet) {
        const preferences = model.preferences || {};
        const current = String(preferences.time_zone || DEFAULT_TIME_ZONE);
        const group = ui.el('div', 'settings-group');
        group.appendChild(ui.el('div', 'settings-group-title', 'Time zone'));
        const chips = ui.el('div', 'chips');
        TIME_ZONES.forEach((item) => {
          const chip = ui.button('chip', item.label, () => {
            savePreferences({time_zone: item.id}).then((answer) => {
              if (answer) repaintPanel(sheet);
            });
          });
          chip.setAttribute('data-testid',
            'settings-time-zone-' + item.id.replace(/\//g, '-'));
          if (current === item.id) chip.classList.add('is-on');
          chips.appendChild(chip);
        });
        group.appendChild(chips);
        group.appendChild(ui.el('div', 'field-hint',
          'The times of the jobs and of the gallery are told in this zone.'));
        return group;
      }

      /* The Advisor, in one line. */
      function advisorText(values) {
        if (!values || values.enabled === false) return 'Off';
        const style = values.style === 'rewrite' ? 'Full rewrite' : 'Light touch';
        const level = (ADVISOR_LEVELS.filter((item) => item.id === values.level)[0] ||
          ADVISOR_LEVELS[0]).label;
        return 'On · ' + style + ' · ' + level;
      }

      /* The panel of the default a new picture starts from: the engine,
         the size and the edits, with the rest under "More". */
      function everydayDefaults(host, payload, sheet) {
        const preferences = model.preferences || {};
        const defaults = preferences.defaults || {};

        /* The one default a new picture starts from. */
        const renderGroup = ui.el('div', 'settings-group');
        renderGroup.appendChild(ui.el('div', 'settings-group-title', 'New pictures'));
        const renderRows = ui.el('div', 'stack');
        renderRows.style.display = 'flex';
        renderRows.style.flexDirection = 'column';
        renderRows.style.gap = 'var(--studio-space-2)';

        /* Where a new picture runs: this Mac or a cloud service. A Mac
           without a ComfyUI of its own has no "This Mac" to offer, and
           the picture starts on the first service that is there. */
        const services = cloudServices(payload);
        const localHere = !!localComfyOf(payload);
        const inCloud = !!cloudServiceOf(payload, defaults.connector) ||
          (!localHere && !defaults.connector);
        const where = inCloud ? 'cloud' : 'local';
        const whereRow = ui.el('div', 'chips');
        const wheres = [];
        if (localHere) wheres.push(['local', 'This Mac']);
        wheres.push(['cloud', 'Cloud']);
        wheres.forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => {
            if (pair[0] === where) return;
            let wanted = null;
            if (pair[0] === 'cloud') {
              const service = services.filter(serviceUsable)[0];
              if (!service) return;
              wanted = {connector: service.id, engine: firstEngineOf(enginesOf(payload, service.id))};
            } else {
              wanted = {connector: null,
                engine: firstEngineOf(enginesOf(payload).filter((e) => !isDefaultEngine(e)))};
            }
            if (!wanted.engine) delete wanted.engine;
            savePreferences({defaults: wanted}).then((answer) => {
              if (answer) repaintPanel(sheet);
            });
          });
          chip.setAttribute('data-testid', 'settings-default-where-' + pair[0]);
          if (pair[0] === where) chip.classList.add('is-on');
          if (pair[0] === 'cloud' && !services.some(serviceUsable)) {
            chip.disabled = true;
            chip.setAttribute('title', 'No cloud service has a key.');
          }
          whereRow.appendChild(chip);
        });
        renderRows.appendChild(ui.el('div', 'field-label', 'Runs on'));
        renderRows.appendChild(whereRow);

        if (inCloud) {
          /* The cloud service, then its engine when it has more than one. */
          const serviceChips = ui.el('div', 'chips');
          services.forEach((service) => {
            const usable = serviceUsable(service);
            const chip = ui.button('chip', service.label || service.id, () => {
              if (!usable || service.id === defaults.connector) return;
              const wanted = {connector: service.id};
              const first = firstEngineOf(enginesOf(payload, service.id));
              if (first) wanted.engine = first;
              savePreferences({defaults: wanted}).then((answer) => {
                if (answer) repaintPanel(sheet);
              });
            });
            chip.setAttribute('data-testid', 'settings-default-service-' + service.id);
            if (!usable) {
              chip.disabled = true;
              chip.setAttribute('aria-disabled', 'true');
              chip.setAttribute('title', 'No key is saved for this service.');
            }
            if (service.id === defaults.connector) chip.classList.add('is-on');
            serviceChips.appendChild(chip);
          });
          renderRows.appendChild(ui.el('div', 'field-label', 'Service'));
          renderRows.appendChild(serviceChips);

          const choices = enginesOf(payload, defaults.connector)
            .filter((engine) => !isDefaultEngine(engine));
          if (choices.length > 1) {
            const pick = (engine) => {
              savePreferences({defaults: {engine: engine.id}}).then((answer) => {
                if (answer) repaintPanel(sheet);
              });
            };
            const grouped = ui.groupEngineChoices(choices, defaults.engine);
            const rows = grouped
              ? [['Model', grouped.models, (entry) => entry.label === grouped.model],
                ['Quality', grouped.qualities, (entry) => entry.choice.id === defaults.engine]]
              : [['Engine', choices.map((engine) => ({label: engine.label || engine.id, choice: engine})),
                (entry) => entry.choice.id === defaults.engine]];
            rows.forEach((row) => {
              const chips = ui.el('div', 'chips');
              row[1].forEach((entry) => {
                const chip = ui.button('chip', entry.label, () => pick(entry.choice));
                chip.setAttribute('data-testid', 'settings-default-engine-' + entry.choice.id);
                if (row[2](entry)) chip.classList.add('is-on');
                chips.appendChild(chip);
              });
              renderRows.appendChild(ui.el('div', 'field-label', row[0]));
              renderRows.appendChild(chips);
            });
          }
        } else {
          /* The engines this Mac may use for a new picture. */
          const everyEngine = enginesOf(payload);
          const engines = everyEngine.filter((engine) => !isDefaultEngine(engine));
          const engineChips = ui.el('div', 'chips');
          const engineHints = [];
          engines.forEach((engine) => {
            /* An engine that cannot run here may never be the default. */
            const reason = String((engine && engine.unavailable_reason) || '');
            const chip = ui.button('chip', engine.label || engine.id, () => {
              if (reason) return;
              /* The panel is drawn again, so that the chip of the engine
                 that is chosen is the one that is on. */
              savePreferences({defaults: {engine: engine.id}}).then((answer) => {
                if (answer) repaintPanel(sheet);
              });
            });
            chip.setAttribute('data-testid', 'settings-default-engine-' + engine.id);
            /* The chip says which model the engine rides, and why it may not
               run here. */
            const title = reason || String((engine && engine.family_label) || '');
            if (title) chip.setAttribute('title', title);
            if (reason) {
              /* An engine that cannot run here is greyed out, and the reason
                 is written under the row. */
              chip.disabled = true;
              chip.setAttribute('aria-disabled', 'true');
              engineHints.push(ui.el('div', 'field-hint',
                (engine.label || engine.id) + ': ' + reason));
            }
            if (defaults.engine === engine.id) chip.classList.add('is-on');
            engineChips.appendChild(chip);
          });
          if (!engines.length) {
            engineChips.appendChild(ui.el('span', 'field-hint',
              everyEngine.length
                ? 'Every service here has one engine, so there is nothing to choose.'
                : 'No engine is published right now.'));
          }
          renderRows.appendChild(ui.el('div', 'field-label', 'Engine'));
          renderRows.appendChild(engineChips);
          engineHints.forEach((hint) => renderRows.appendChild(hint));
        }

        const engine = engineOf(payload, defaults.engine, defaults.connector);
        const sizes = sizesOf(payload, defaults.engine, defaults.connector);
        /* The sizes a service names for itself: a cloud service has no
           table of shapes, and it says which sizes it makes. */
        const named = pictureSizesOf(payload, engine, defaults.connector);
        /* The size a new picture starts from: a shape and a tier, or a size
           of the operator's own. */
        const choice = ui.sizeValueOf(defaults);
        if (named.length) {
          renderRows.appendChild(pictureSizeRow(named, choice, (size) => {
            /* The size of the service is saved as it is: a service that
               names its sizes has no size of the operator's own. */
            savePreferences({defaults: {
              shape: size.shape,
              tier: choice.tier || 'standard',
              width: size.width,
              height: size.height,
              custom_width: null,
              custom_height: null
            }}).then((answer) => {
              if (answer) repaintPanel(sheet);
            });
          }));
        } else {
          renderRows.appendChild(ui.sizePicker({
            engine: engine,
            value: choice,
            match: false,
            testid: 'settings-default-size',
            tierTestid: (size) => size
              ? 'settings-default-size-' + size.width + 'x' + size.height
              : 'settings-default-size',
            onChange: (wanted) => {
              /* The panel is drawn again, so the choice shows at once. */
              savePreferences({defaults: ui.sizeDefaultsOf(wanted)}).then((answer) => {
                if (answer) repaintPanel(sheet);
              });
            }
          }));
        }
        if (!sizes.length && !named.length) {
          renderRows.appendChild(ui.el('span', 'field-hint', 'No size is published right now.'));
        }

        /* The size an edit takes: the size above, or the picture it starts
           from. */
        renderRows.appendChild(ui.el('div', 'field-label', 'Edits'));
        const editRow = ui.el('div', 'chips');
        [
          ['match', 'Match the first picture'],
          ['set', 'Use the size above']
        ].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => {
            savePreferences({defaults: {edit_size: pair[0]}}).then((answer) => {
              if (answer) repaintPanel(sheet);
            });
          });
          chip.setAttribute('data-testid', 'settings-default-edit-size-' + pair[0]);
          if ((defaults.edit_size || 'match') === pair[0]) chip.classList.add('is-on');
          editRow.appendChild(chip);
        });
        renderRows.appendChild(editRow);

        /* What a reused picture keeps: the engine of the picture it
           comes from, or the engine a new picture starts on. */
        renderRows.appendChild(ui.el('div', 'field-label', 'Reuse'));
        const reuseRow = ui.el('div', 'chips');
        [
          ['recipe', 'Same engine as the picture'],
          ['default', 'My default engine']
        ].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => {
            savePreferences({defaults: {reuse_engine: pair[0]}}).then((answer) => {
              if (answer) repaintPanel(sheet);
            });
          });
          chip.setAttribute('data-testid', 'settings-default-reuse-' + pair[0]);
          if ((defaults.reuse_engine || 'recipe') === pair[0]) chip.classList.add('is-on');
          reuseRow.appendChild(chip);
        });
        renderRows.appendChild(reuseRow);

        renderRows.appendChild(toggleRow(
          'Fast mode for Quick Create',
          defaults.fast_mode_create === true,
          'settings-fast-create',
          (wanted) => { savePreferences({defaults: {fast_mode_create: wanted}}); }
        ));
        renderGroup.appendChild(renderRows);
        host.appendChild(renderGroup);

        /* The settings that are used once and then left alone: they wait
           under a small "More". */
        const more = ui.el('details', 'step step--quiet');
        more.setAttribute('data-testid', 'settings-everyday-more');
        more.appendChild(ui.el('summary', '', 'More'));
        const moreBody = ui.el('div', 'step-body');
        more.appendChild(moreBody);
        more.open = model.moreOpen;
        more.addEventListener('toggle', () => {
          model.moreOpen = more.open;
        });

        moreBody.appendChild(toggleRow(
          'Fast mode for reference cards',
          defaults.fast_mode_cards === true,
          'settings-fast-cards',
          (wanted) => { savePreferences({defaults: {fast_mode_cards: wanted}}); }
        ));

        /* How many pictures an edit may carry. The model says what it
           can take; this says how many the render machine will do. */
        moreBody.appendChild(numberRow(
          'Most pictures per edit',
          defaults.max_edit_pictures === undefined ? 3 : defaults.max_edit_pictures,
          'settings-max-edit-pictures',
          (wanted) => {
            savePreferences({defaults: {max_edit_pictures: Math.round(wanted)}});
          },
          {min: 1, max: 16}
        ));
        moreBody.appendChild(ui.el('div', 'field-hint',
          'More pictures need more memory and time on the render machine. ' +
          'Each model also has its own limit.'));

        /* A pose picture only lends a body position, so it is read small.
           The size of it is the operator's own. */
        moreBody.appendChild(toggleRow(
          'Shrink pose pictures',
          defaults.shrink_pose_pictures !== false,
          'settings-shrink-pose',
          (wanted) => {
            /* The screen is drawn again, so the size shows or goes away
               with the switch. */
            savePreferences({defaults: {shrink_pose_pictures: wanted}})
              .then((answer) => { if (answer) paint(); });
          }
        ));
        moreBody.appendChild(ui.el('div', 'field-hint',
          'A pose picture only carries the body position. Turn off on a ' +
          StudioMac.wording.noun() + ' with plenty of memory.'));
        if (defaults.shrink_pose_pictures !== false) {
          moreBody.appendChild(numberRow(
            'Pose picture size',
            defaults.pose_megapixels === undefined ? 0.25 : defaults.pose_megapixels,
            'settings-pose-megapixels',
            (wanted) => {
              savePreferences({defaults: {pose_megapixels: wanted}});
            },
            {min: 0.1, max: 1, step: 0.05}
          ));
          moreBody.appendChild(ui.el('div', 'field-hint',
            'In megapixels (MP). A quarter of a megapixel is the shipped size.'));
        }

        /* The pose pictures this Mac makes for itself. */
        moreBody.appendChild(buildPosesGroup(payload));
        host.appendChild(more);
      }

      /* The model behind an engine of a clip, and the lengths and the
         resolutions it publishes. */
      function videoPartsOf(payload, connectorId, modeId, engineId, modelId) {
        const declared = videoModelOf(payload, connectorId, modeId, engineId, modelId);
        return {
          model: declared,
          lengths: ui.lengthChoicesOf(declared && declared.durations_s),
          resolutions: (declared && Array.isArray(declared.resolutions))
            ? declared.resolutions : []
        };
      }

      /* The length and the resolution, as the model publishes them. A
         value the model does not make is put back to the one it does. */
      function videoShapeOf(parts, duration, resolution) {
        return {
          duration: parts.lengths.indexOf(duration) < 0
            ? (parts.lengths.length ? parts.lengths[0] : null)
            : duration,
          resolution: parts.resolutions.indexOf(resolution) < 0
            ? (parts.resolutions.length ? parts.resolutions[0] : null)
            : resolution
        };
      }

      /* The panel of the default a new clip starts from: the service that
         makes it, the model, the mode, the length, the resolution and the
         sound. Every choice is one the Mac publishes, so a choice that is
         not on offer any more is not shown. */
      function videoDefaultsPanel(host, payload, sheet) {
        const preferences = model.preferences || {};
        const defaults = preferences.video_defaults || {};
        const mode = defaults.mode === 'i2v' ? 'i2v' : 't2v';

        const group = ui.el('div', 'settings-group');
        group.setAttribute('data-testid', 'settings-video-defaults');
        group.appendChild(ui.el('div', 'settings-group-title', 'New clips'));
        const rows = ui.el('div', 'stack');
        rows.style.display = 'flex';
        rows.style.flexDirection = 'column';
        rows.style.gap = 'var(--studio-space-2)';
        group.appendChild(rows);

        /* A row of chips: one per choice, the chosen one lit. A choice
           that may not be made is greyed out, and the reason is on it. */
        function chipRow(label, choices, value, testid, onPick) {
          rows.appendChild(ui.el('div', 'field-label', label));
          const row = ui.el('div', 'chips');
          (choices || []).forEach((choice) => {
            const chip = ui.button('chip', choice.label, () => onPick(choice));
            chip.setAttribute('data-testid', testid + '-' + choice.id);
            if (choice.id === value) chip.classList.add('is-on');
            if (choice.reason) {
              chip.disabled = true;
              chip.setAttribute('aria-disabled', 'true');
              chip.setAttribute('title', choice.reason);
            }
            row.appendChild(chip);
          });
          if (!choices || !choices.length) {
            row.appendChild(ui.el('span', 'field-hint', 'Nothing to choose yet.'));
          }
          rows.appendChild(row);
        }

        /* A change of the defaults of a clip. The panel is drawn again,
           so that the choice shows at once. */
        function save(wanted) {
          savePreferences({video_defaults: wanted}).then((answer) => {
            if (answer) repaintPanel(sheet);
          });
        }

        function engineDefaults(connectorId, engineId) {
          const saved = defaults.per_engine || {};
          return saved[String(connectorId || '') + ':' + String(engineId || '')] || {};
        }

        function saveEngine(wanted) {
          if (!defaults.connector || !defaults.engine) return;
          const key = String(defaults.connector) + ':' + String(defaults.engine);
          const perEngine = Object.assign({}, defaults.per_engine || {});
          perEngine[key] = Object.assign({}, engineDefaults(defaults.connector, defaults.engine), wanted);
          /* Global values remain the selected engine's legacy mirror. */
          save(Object.assign({}, wanted, {per_engine: perEngine}));
        }

        /* The model behind an engine, and the lengths and the resolutions
           it publishes. */
        function partsOf(connectorId, modeId, engineId, modelId) {
          const declared = videoModelOf(payload, connectorId, modeId, engineId, modelId) ||
            videoEngineOf(payload, connectorId, modeId, engineId);
          return {
            model: declared,
            lengths: ui.lengthChoicesOf(declared && declared.durations_s),
            resolutions: (declared && Array.isArray(declared.resolutions))
              ? declared.resolutions : []
          };
        }

        /* The length and the resolution, as the model publishes them. A
           value the model does not make is put back to the one it does. */
        function shapeOf(parts, duration, resolution) {
          return videoShapeOf(parts, duration, resolution);
        }

        /* Another model of the service: the model behind it is named as
           well, so that a clip starts on the model that was chosen. */
        function pickEngine(choice) {
          const parts = partsOf(defaults.connector, mode, choice.id, '');
          const saved = engineDefaults(defaults.connector, choice.id);
          const shape = shapeOf(parts, saved.duration || defaults.duration,
            saved.resolution || defaults.resolution);
          save({
            engine: choice.id,
            quality: parts.model ? parts.model.id : null,
            duration: shape.duration,
            resolution: shape.resolution
          });
        }

        /* The service that makes the clip. A service with no key saved
           for it may not be the default: a clip cannot be made there. */
        chipRow('Service', videoServices(payload).map((spec) => ({
          id: spec.id,
          label: spec.label || spec.id,
          reason: serviceUsable(spec) ? '' : 'No key is saved for this service.'
        })), defaults.connector || '', 'settings-video-service', (choice) => {
          /* Another service has other engines: the first one of it is
             the one a new clip starts on. */
          const engines = videoEngines(payload, choice.id, mode);
          const engineId = engines.length ? engines[0].id : null;
          const parts = partsOf(choice.id, mode, engineId, '');
          const shape = shapeOf(parts, defaults.duration, defaults.resolution);
          save({
            connector: choice.id,
            engine: engineId,
            quality: parts.model ? parts.model.id : null,
            duration: shape.duration,
            resolution: shape.resolution
          });
        });

        if (!defaults.connector) {
          /* Without a service there is no clip to start: the rest waits. */
          rows.appendChild(ui.el('span', 'field-hint',
            'Choose a service to see the models it offers.'));
          host.appendChild(group);
          return;
        }

        /* The model that makes the clip. A service may publish every
           model and quality as an engine: when each label says both
           parts, the long list becomes the two choices a person is
           really making. */
        const engines = videoEngines(payload, defaults.connector, mode);
        const grouped = ui.groupEngineChoices(engines, defaults.engine);
        if (grouped) {
          chipRow('Model', grouped.models.map((entry) => ({
            id: entry.choice.id,
            label: entry.label
          })), defaults.engine || '', 'settings-video-model', pickEngine);
          chipRow('Quality', grouped.qualities.map((entry) => ({
            id: entry.choice.id,
            label: entry.label
          })), defaults.engine || '', 'settings-video-quality', pickEngine);
        } else {
          chipRow('Model', engines.map((engine) => ({
            id: engine.id,
            label: engine.label || engine.id
          })), defaults.engine || '', 'settings-video-model', pickEngine);
        }

        /* How the clip starts: from words, or from a picture. A service
           that makes no clip of that kind does not offer it. */
        chipRow('Mode', [
          {id: 't2v', label: 'From words'},
          {id: 'i2v', label: 'From picture'}
        ].map((entry) => ({
          id: entry.id,
          label: entry.label,
          reason: videoEngines(payload, defaults.connector, entry.id).length
            ? '' : 'This service makes no clip of this kind.'
        })), mode, 'settings-video-mode', (choice) => {
          /* Another mode has other models: the one that was named stays
             when the service still offers it. */
          const offered = videoEngines(payload, defaults.connector, choice.id);
          const kept = offered.filter((engine) => engine.id === defaults.engine)[0];
          const engineId = kept ? kept.id : (offered.length ? offered[0].id : null);
          const parts = partsOf(defaults.connector, choice.id, engineId, '');
          const shape = shapeOf(parts, defaults.duration, defaults.resolution);
          save({
            mode: choice.id,
            engine: engineId,
            quality: parts.model ? parts.model.id : null,
            duration: shape.duration,
            resolution: shape.resolution
          });
        });

        /* The model of the clip, and the length and the resolution it
           publishes. */
        const parts = partsOf(defaults.connector, mode, defaults.engine, defaults.quality);
        const currentEngine = engineDefaults(defaults.connector, defaults.engine);
        rows.appendChild(ui.el('div', 'field-hint', 'These apply whenever ' +
          ((videoEngineOf(payload, defaults.connector, mode, defaults.engine) || {}).label || defaults.engine) + ' is chosen.'));

        chipRow('Length', parts.lengths.map((seconds) => ({
          id: String(seconds),
          label: seconds + ' s'
        })), currentEngine.duration ? String(currentEngine.duration) : (defaults.duration ? String(defaults.duration) : ''),
        'settings-video-length', (choice) => {
          saveEngine({duration: Number(choice.id)});
        });

        chipRow('Resolution', parts.resolutions.map((name) => ({
          id: name,
          label: name
        })), currentEngine.resolution || defaults.resolution || '', 'settings-video-resolution', (choice) => {
          saveEngine({resolution: choice.id});
        });

        /* The soundtrack of the clip. Only a model that has such a choice
           shows it. */
        if (parts.model && parts.model.sound_choice) {
          chipRow('Sound', [
            {id: 'off', label: 'Off'},
            {id: 'on', label: 'On'}
          ], currentEngine.sound === true || (currentEngine.sound === undefined && defaults.sound) ? 'on' : 'off', 'settings-video-sound', (choice) => {
            saveEngine({sound: choice.id === 'on'});
          });
        }

        host.appendChild(group);
      }

      /* The appearance of this device: this device keeps it. */
      function appearanceGroup() {
        const look = ui.el('div', 'settings-group');
        look.appendChild(ui.el('div', 'settings-group-title', 'Appearance'));
        const lookChips = ui.el('div', 'chips');
        [['auto', 'Auto'], ['light', 'Light'], ['dark', 'Dark']].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => {
            state.applyTheme(pair[0] === 'auto' ? null : pair[0]);
            const chips = lookChips.querySelectorAll('.chip');
            Array.prototype.forEach.call(chips, (node) => node.classList.remove('is-on'));
            chip.classList.add('is-on');
            setStatus('Saved.');
            /* The row of the screen says the new look. */
            paint();
          });
          chip.setAttribute('data-testid', 'settings-theme-' + pair[0]);
          const current = state.storedTheme() || 'auto';
          if (current === pair[0]) chip.classList.add('is-on');
          lookChips.appendChild(chip);
        });
        look.appendChild(lookChips);
        return look;
      }

      /* ---- the pose maker ---- */

      /* How pose pictures are made on this Mac: the method, the engine
         that draws them and the words that go into the prompt.

         A pose picture is a plain mannequin in the pose of a picture: the
         person of the picture is left out of it, so that the pose can be
         used again without them. */
      function buildPosesGroup(payload) {
        const preferences = model.preferences || {};
        const defaults = preferences.defaults || {};
        const maker = payload.pose_maker || null;
        const group = ui.el('div', 'settings-group');
        group.setAttribute('data-testid', 'settings-poses');
        group.appendChild(ui.el('div', 'settings-group-title', 'Poses'));
        group.appendChild(ui.el('p', 'settings-note',
          'A pose picture is a plain grey mannequin in the pose of a picture. ' +
          'The person of the picture is left out of it, so that the pose can be ' +
          'used again without them.'));

        /* The method. Only the mannequin exists today: the stick figure
           needs a pose detector, and this Mac has none. */
        group.appendChild(ui.el('div', 'field-label', 'Make pose pictures with'));
        const methods = ui.el('div', 'chips');
        const mannequin = ui.button('chip', 'Mannequin', () => {
          savePreferences({defaults: {pose_maker_method: 'mannequin'}}).then((answer) => {
            if (answer) paint();
          });
        });
        mannequin.setAttribute('data-testid', 'settings-pose-method-mannequin');
        if ((defaults.pose_maker_method || 'mannequin') === 'mannequin') {
          mannequin.classList.add('is-on');
        }
        methods.appendChild(mannequin);
        group.appendChild(methods);
        group.appendChild(ui.el('div', 'field-hint',
          'A plain mannequin. The stick figure needs a pose detector, and ' +
          StudioMac.wording.this() + ' has none.'));

        /* The engine that draws the pose picture. */
        group.appendChild(ui.el('div', 'field-label', 'Engine'));
        const engines = ui.el('div', 'chips');
        const hints = [];
        const list = (maker && Array.isArray(maker.engines)) ? maker.engines : [];

        /* The rule of this Mac: the engine that is used when the
           operator has not chosen one. */
        const automatic = ui.button('chip', 'Automatic', () => {
          savePreferences({defaults: {pose_maker_engine: null}}).then((answer) => {
            if (answer) paint();
          });
        });
        automatic.setAttribute('data-testid', 'settings-pose-engine-automatic');
        if (!defaults.pose_maker_engine) automatic.classList.add('is-on');
        engines.appendChild(automatic);

        list.forEach((engine) => {
          const reason = String((engine && engine.reason) || '');
          const chip = ui.button('chip', engine.label || engine.id, () => {
            if (reason) return;
            savePreferences({defaults: {pose_maker_engine: engine.id}}).then((answer) => {
              if (answer) paint();
            });
          });
          chip.setAttribute('data-testid', 'settings-pose-engine-' + engine.id);
          const family = String((engine && engine.family_label) || '');
          if (family) chip.setAttribute('title', family);
          if (reason) {
            /* An engine that cannot run here is greyed out, and the
               reason is written under the row. */
            chip.disabled = true;
            chip.setAttribute('aria-disabled', 'true');
            chip.setAttribute('title', reason);
            chip.appendChild(ui.el('span', 'chip-note', reason));
            hints.push(ui.el('div', 'field-hint',
              (engine.label || engine.id) + ': ' + reason));
          }
          if (defaults.pose_maker_engine === engine.id) chip.classList.add('is-on');
          engines.appendChild(chip);
        });
        group.appendChild(engines);
        hints.forEach((hint) => group.appendChild(hint));
        if (!list.length) {
          group.appendChild(ui.el('div', 'field-hint',
            'No engine on ' + StudioMac.wording.this() +
            ' may edit a picture right now.'));
        } else if (maker && maker.effective_engine) {
          const chosen = list.filter((engine) => engine.id === maker.effective_engine)[0];
          group.appendChild(ui.el('div', 'field-hint',
            'Without a choice of your own, ' + StudioMac.wording.this() + ' uses ' +
            ((chosen && chosen.label) || maker.effective_engine) + '.'));
        }

        /* The words that go into the prompt. */
        const promptField = ui.el('label', 'field');
        promptField.appendChild(ui.el('span', 'field-label', 'Pose prompt'));
        const area = ui.el('textarea', 'textarea');
        area.rows = 4;
        area.maxLength = 2000;
        area.spellcheck = false;
        if (maker && maker.default_prompt) area.placeholder = maker.default_prompt;
        area.value = defaults.pose_maker_prompt || '';
        area.setAttribute('data-testid', 'settings-pose-prompt');
        promptField.appendChild(area);
        group.appendChild(promptField);
        group.appendChild(ui.el('div', 'field-hint',
          'The words that go into the prompt of a pose picture. Leave it empty ' +
          'for the words ' + StudioMac.wording.this() + ' ships with.'));
        area.addEventListener('change', () => {
          savePreferences({defaults: {pose_maker_prompt: area.value.slice(0, 2000)}});
        });

        return group;
      }

      /* The engines that make a new picture: those of this Mac, or those
         of one service (a cloud service) when its id is given. When this
         Mac has a ComfyUI of its own, only that one speaks for it. */
      function enginesOf(payload, connectorId) {
        const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
        const local = localComfyOf(payload);
        const found = [];
        connectors.forEach((spec) => {
          if (!spec || !Array.isArray(spec.capabilities)) return;
          if (connectorId) {
            if (spec.id !== connectorId) return;
          } else if (local ? spec.id !== local.id : spec.kind !== 'local') {
            return;
          }
          spec.capabilities.forEach((capability) => {
            if (!capability || capability.id !== 't2i') return;
            if (!Array.isArray(capability.engines)) return;
            capability.engines.forEach((engine) => {
              if (engine) found.push(engine);
            });
          });
        });
        return found;
      }

      /* One engine, as the Mac publishes it. */
      function engineOf(payload, engineId, connectorId) {
        const engines = enginesOf(payload, pickedServiceOf(payload, connectorId) ? connectorId : null);
        return engines.filter((item) => item.id === engineId)[0] || null;
      }

      /* The service a saved default names: a cloud service. None means
         the ComfyUI of this Mac. */
      function pickedServiceOf(payload, connectorId) {
        if (!connectorId) return null;
        return cloudServiceOf(payload, connectorId);
      }

      /* The cloud services that make a new picture from words. */
      function cloudServices(payload) {
        const connectors = (payload && Array.isArray(payload.connectors)) ? payload.connectors : [];
        return connectors.filter((spec) => spec && spec.kind === 'api' &&
          Array.isArray(spec.capabilities) &&
          spec.capabilities.some((capability) => capability && capability.id === 't2i'));
      }

      function cloudServiceOf(payload, connectorId) {
        if (!connectorId) return null;
        return cloudServices(payload).filter((spec) => spec.id === connectorId)[0] || null;
      }

      /* A service with its key saved and switched on. */
      function serviceUsable(spec) {
        return !!(spec && spec.enabled !== false &&
          (spec.kind !== 'api' || spec.key_present !== false));
      }

      /* The first engine that can run, by id. */
      function firstEngineOf(engines) {
        const usable = engines.filter((engine) => engine && !engine.unavailable_reason);
        const engine = usable[0] || engines[0];
        return engine ? engine.id : null;
      }

      /* The sizes of one engine: the whole table, when it has one. */
      function sizesOf(payload, engineId, connectorId) {
        const engine = engineOf(payload, engineId, connectorId);
        if (!engine) return [];
        return ui.engineSizes(engine);
      }

      /* ---- the Advisor ---- */

      function advisorOf(preferences) {
        const stored = (preferences && preferences.advisor) || null;
        return Object.assign({}, DEFAULT_ADVISOR, stored || {});
      }

      function describeOf(preferences) {
        const stored = (preferences && preferences.describe) || null;
        return Object.assign({}, DEFAULT_DESCRIBE, stored || {});
      }

      function agentOf(preferences) {
        const stored = (preferences && preferences.agent) || null;
        return Object.assign({}, DEFAULT_AGENT, stored || {});
      }

      /* Where the Advisor card is when it is open: in a sheet of its
         own, or on the screen itself. The line that says what happened
         lives in it. */
      let advisorPanel = null;

      /* Describe opens beside Advisor in the Everyday group. */
      let describePanel = null;

      let agentPanel = null;

      /* The panel that is open, if one is. It goes with the screen. */
      let panelSheet = null;

      function advisorStatus(text) {
        /* The card may be in a sheet of its own: the line is looked for
           where the card is. */
        const host = advisorPanel ? advisorPanel.body : body;
        const line = host.querySelector('[data-testid="settings-advisor-status"]');
        if (line) line.textContent = text;
      }

      /* What the level in force sends: the one line that describes the
         choice without ever claiming that pictures stay here. */
      function advisorNote(values) {
        const level = ADVISOR_LEVELS.filter((item) => item.id === values.level)[0] || ADVISOR_LEVELS[0];
        return 'The Advisor rewrites your prompt words with a cloud model. It sends ' +
          sendsText(level) + '. Turn it off to stop that.';
      }

      async function saveAdvisor(values) {
        advisorStatus('Saving…');
        try {
          const answer = await StudioMac.api.put('/api/preferences', {advisor: values});
          applyPreferences(answer);
          /* The card is drawn again, so that the choice shows at once. */
          if (advisorPanel && typeof advisorPanel.repaint === 'function') {
            advisorPanel.repaint();
          } else {
            paint();
          }
          advisorStatus('Saved.');
          setStatus('Saved.');
          return true;
        } catch (err) {
          advisorStatus(StudioMac.api.messageOf(err));
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return false;
        }
      }

      async function saveDescribe(values) {
        const answer = await savePreferences({describe: values});
        if (!answer) return false;
        if (describePanel && typeof describePanel.repaint === 'function') {
          describePanel.repaint();
        } else {
          paint();
        }
        return true;
      }

      async function saveAgent(values) {
        const answer = await savePreferences({agent: values});
        if (!answer) return;
        if (agentPanel && typeof agentPanel.repaint === 'function') {
          agentPanel.repaint();
        } else {
          paint();
        }
      }

      /* Provider and model chips shared by Advisor and Describe. Names and
         curated models all come from the Mac; this screen owns none. */
      function providerModelGroups(values, name, save, allowed) {
        const host = ui.el('div', 'stack');
        host.style.display = 'flex';
        host.style.flexDirection = 'column';
        host.style.gap = 'var(--studio-space-2)';
        ui.advisor.options().then((options) => {
          if (model.stopped) return;
          ui.clear(host);
          /* The Agent's providers are the ones the Mac says may drive it. */
          const permitted = allowed === 'agent'
            ? ((options && options.agent && options.agent.providers) || [])
            : allowed;
          const entries = ((options && options.providers) || []).filter((item) => {
            if (allowed !== 'agent' && item.agent_only) return false;
            return !permitted || permitted.indexOf(item.id) >= 0;
          });
          const inEffect = (options && options.in_effect && options.in_effect[name]) || {};
          const effectiveProvider = inEffect.provider || values.provider;
          const effectiveModel = inEffect.model || values.model;

          if (allowed === 'agent') {
            /* The provider the operator saved may not be used in this
               edition. It is named, and it is not offered: the chips
               below are the ones that may be picked. */
            if (inEffect.allowed_in_edition === false) {
              const label = inEffect.label || inEffect.provider || 'the saved provider';
              const notice = ui.el('p', 'settings-note');
              notice.setAttribute('data-testid', 'settings-agent-provider-notice');
              notice.textContent = 'Saved provider: ' + label +
                ' — not usable in this edition.' +
                (entries.length ? ' Choose an allowed provider below.' : '');
              host.appendChild(notice);
            }
            /* No provider at all is said so: an empty place is never
               left without a word. */
            if (!entries.length) {
              const empty = ui.el('p', 'settings-note');
              empty.setAttribute('data-testid', 'settings-agent-no-provider');
              empty.textContent = 'No provider is allowed for the Agent in this edition.';
              host.appendChild(empty);
            }
          }

          const providerGroup = ui.el('div', 'settings-group');
          providerGroup.appendChild(ui.el('div', 'settings-group-title', 'Provider'));
          const providerChips = ui.el('div', 'chips');
          entries.forEach((item) => {
            const named = item.label + (item.note ? ' ' + item.note : '');
            const chip = ui.button('chip', named, item.available || item.id === values.provider
              ? () => {
                if (values.provider === item.id) return;
                values.provider = item.id;
                const choices = Array.isArray(item.models) ? item.models : [];
                /* A service with no models of its own yet keeps the model
                   that was chosen: there is nothing to put in the box. */
                values.model = choices.length ? choices[0].id : (values.model || '');
                save(values);
              }
              : null);
            chip.setAttribute('data-testid', 'settings-' + name + '-provider-' + item.id);
            if (!item.available && item.id !== values.provider) {
              chip.disabled = true;
              chip.setAttribute('aria-disabled', 'true');
            }
            if (effectiveProvider === item.id) chip.classList.add('is-on');
            providerChips.appendChild(chip);
          });
          providerGroup.appendChild(providerChips);
          host.appendChild(providerGroup);

          /* The custom service is set up here, under the provider chips:
             the address, the key it may want and the models it published. */
          const custom = entries.filter((item) => item.id === 'custom')[0];
          if (values.provider === 'custom' && custom) {
            host.appendChild(customChatBlock(name, custom));
          }

          const chosen = entries.filter((item) => item.id === effectiveProvider)[0];
          const choices = chosen && Array.isArray(chosen.models) ? chosen.models : [];
          const modelGroup = ui.el('div', 'settings-group');
          modelGroup.appendChild(ui.el('div', 'settings-group-title', 'Model'));
          const modelChips = ui.el('div', 'chips');
          choices.forEach((item) => {
            const chip = ui.button('chip', item.label, () => {
              if (values.provider === effectiveProvider && values.model === item.id) return;
              /* The model belongs to the provider in use, which may stand in
                 for a saved one that has no key. */
              values.provider = effectiveProvider;
              values.model = item.id;
              save(values);
            });
            chip.setAttribute('data-testid', 'settings-' + name + '-model-' + item.id);
            if (effectiveModel === item.id) chip.classList.add('is-on');
            modelChips.appendChild(chip);
          });
          modelGroup.appendChild(modelChips);
          host.appendChild(modelGroup);
        }).catch((err) => {
          host.appendChild(ui.el('p', 'settings-note', StudioMac.api.messageOf(err)));
        });
        return host;
      }

      /* What the last action of the custom service said, per lane. It is
         kept because the block is drawn again after every change, and
         the words of that change would be gone otherwise. */
      const customMessages = {advisor: '', describe: '', agent: ''};

      /* The custom service: the address of it, the key it may want and
         the models it published.

         The address is what the operator types. The models are read
         from the service itself: the Mac asks it, and the answer
         becomes the chips of the model above. The key is written once
         and never shown again.

         The words come from the Mac: this screen names no service and no
         model of its own. */
      function customChatBlock(name, entry) {
        const group = ui.el('div', 'settings-group');
        group.appendChild(ui.el('div', 'settings-group-title', 'Custom service'));
        group.appendChild(ui.el('p', 'settings-note',
          'Any service that speaks the same chat format as the cloud ones ' +
          'above: one on this Mac, one on another computer at home, or one ' +
          'in the cloud.'));

        const addressField = ui.el('label', 'field');
        addressField.appendChild(ui.el('span', 'field-label', 'Address'));
        const address = ui.el('input', 'input');
        address.type = 'text';
        address.autocomplete = 'off';
        address.value = customAddress();
        address.setAttribute('data-testid', 'settings-' + name + '-custom-address');
        addressField.appendChild(address);
        group.appendChild(addressField);
        group.appendChild(ui.el('div', 'field-hint',
          'The address of the service, with /v1 at the end. Plain http works ' +
          'for a machine at home only.'));

        const keyField = ui.el('label', 'field');
        keyField.appendChild(ui.el('span', 'field-label', 'Key'));
        const key = ui.el('input', 'input');
        key.type = 'password';
        key.autocomplete = 'off';
        key.setAttribute('autocomplete', 'off');
        key.setAttribute('data-testid', 'settings-' + name + '-custom-key');
        keyField.appendChild(key);
        group.appendChild(keyField);
        group.appendChild(ui.el('div', 'field-hint',
          'Only for a service that wants one. It is kept in the keychain and ' +
          'never shown again.'));

        const status = ui.el('p', 'settings-note');
        status.setAttribute('role', 'status');
        status.setAttribute('data-testid', 'settings-' + name + '-custom-status');
        if (customMessages[name]) {
          status.textContent = customMessages[name];
        } else if (entry.key_present) {
          status.textContent = 'A key is saved. It is never shown again.';
        }
        group.appendChild(status);

        const buttons = ui.el('div', 'row');

        const saveKey = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Save key', async () => {
            const value = key.value;
            if (!value) {
              status.textContent = 'A key is needed.';
              return;
            }
            saveKey.disabled = true;
            status.textContent = 'Saving…';
            try {
              await StudioMac.api.put('/api/settings/services/custom_chat/key',
                {key: value});
              key.value = '';
              customMessages[name] = 'Key saved.';
              status.textContent = customMessages[name];
            } catch (err) {
              status.textContent = StudioMac.api.messageOf(err);
              StudioMac.router.reportError(err);
            } finally {
              saveKey.disabled = false;
            }
          });
        saveKey.setAttribute('data-testid', 'settings-' + name + '-custom-key-save');
        buttons.appendChild(saveKey);

        const load = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Load models', async () => {
            load.disabled = true;
            status.textContent = 'Asking the service…';
            try {
              /* A key that was typed but not saved goes with the ask. */
              if (key.value) {
                await StudioMac.api.put('/api/settings/services/custom_chat/key',
                  {key: key.value});
                key.value = '';
              }
              const answer = await StudioMac.api.post('/api/advisor/custom/models',
                {base_url: address.value.trim()});
              const found = (answer && answer.models) || [];
              customMessages[name] = found.length
                ? found.length + ' models. Pick one below.'
                : 'That service published no models.';
              await loadPreferences();
              repaintCard(name);
            } catch (err) {
              status.textContent = StudioMac.api.messageOf(err);
              StudioMac.router.reportError(err);
            } finally {
              load.disabled = false;
            }
          });
        load.setAttribute('data-testid', 'settings-' + name + '-custom-load');
        buttons.appendChild(load);
        group.appendChild(buttons);

        if (name === 'describe' && entry.vision_note) {
          group.appendChild(ui.el('p', 'settings-note', entry.vision_note));
        }
        group.appendChild(ui.el('p', 'settings-note',
          'A service at home keeps the words of your prompt in the house: ' +
          'nothing goes out to the internet.'));
        return group;
      }

      /* The address of the custom service, as the Mac holds it. */
      function customAddress() {
        const stored = (model.preferences && model.preferences.custom_chat) || {};
        return String(stored.base_url || '');
      }

      /* The card is drawn again, so that the choice shows at once. */
      function repaintCard(name) {
        const panel = name === 'advisor' ? advisorPanel : (name === 'agent' ? agentPanel : describePanel);
        if (panel && typeof panel.repaint === 'function') panel.repaint();
        else paint();
      }

      async function testAdvisor(values) {
        const allowed = await ui.advisor.ask(values);
        if (!allowed) return;
        advisorStatus('Asking ' + (await ui.advisor.providerName(values)) + '…');
        try {
          const answer = await StudioMac.api.post('/api/advise', {
            prompt: 'a dog in a park',
            mode: 'picture',
            offbox_consent: true
          });
          advisorStatus(answer && answer.suggestion
            ? answer.suggestion
            : 'No words came back.');
        } catch (err) {
          advisorStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* The instruction the operator may write themselves: the rules, the
         best practice for every model this Mac knows and the rules about
         the pictures.

         Each part shows what the Mac holds, or the text it ships with
         when the operator has not written one. A text that is the same
         as the shipped one is stored as nothing, so that a later update
         of the Mac reaches the operator on its own. */

      function buildDescribeCard(values) {
        const card = ui.el('section', 'card');
        card.setAttribute('data-testid', 'settings-describe');
        card.appendChild(ui.el('h3', 'section-title', 'Describe'));
        card.appendChild(ui.el('p', 'settings-note',
          'Describe sends one small copy of the picture to the cloud vision model you choose.'));
        card.appendChild(providerModelGroups(values, 'describe', saveDescribe));
        return card;
      }

      function buildAgentCard(values) {
        const card = ui.el('section', 'card');
        card.setAttribute('data-testid', 'settings-agent');
        card.appendChild(ui.el('h3', 'section-title', 'Agent'));
        card.appendChild(ui.el('p', 'settings-note',
          'The Agent sends your words and recent job names and short previews to the model you choose. Pictures and clips never go.'));
        card.appendChild(providerModelGroups(values, 'agent', saveAgent, 'agent'));
        return card;
      }

      function buildAdvisorCard(values, payload) {
        const card = ui.el('section', 'card');
        card.setAttribute('data-testid', 'settings-advisor');
        card.appendChild(ui.el('h3', 'section-title', 'Advisor'));
        /* The note says what the level in force sends. It never promises
           that pictures stay here when the level sends them. */
        const note = ui.el('p', 'settings-note', advisorNote(values));
        note.setAttribute('data-testid', 'settings-advisor-note');
        card.appendChild(note);
        /* The words of the Advisor are edited in Admin. A Mac that has
           no Admin screen does not offer the way there. */
        if (state.allowsScreen('admin')) {
          const adminLink = ui.el('a', 'settings-note', "Edit the Advisor's words in Admin");
          adminLink.href = '#admin';
          adminLink.setAttribute('data-testid', 'settings-advisor-admin-link');
          card.appendChild(adminLink);
        }

        const rows = ui.el('div', 'stack');
        rows.style.display = 'flex';
        rows.style.flexDirection = 'column';
        rows.style.gap = 'var(--studio-space-2)';

        rows.appendChild(toggleRow('On', values.enabled === true,
          'settings-advisor-enabled', (wanted) => {
            values.enabled = wanted;
            saveAdvisor(values);
          }));

        rows.appendChild(providerModelGroups(values, 'advisor', saveAdvisor));

        /* The style: a light touch, or a full rewrite. */
        const styleGroup = ui.el('div', 'settings-group');
        styleGroup.appendChild(ui.el('div', 'settings-group-title', 'Style'));
        const styles = ui.el('div', 'chips');
        [['light', 'Light touch'], ['rewrite', 'Full rewrite']].forEach((pair) => {
          const chip = ui.button('chip', pair[1], () => {
            values.style = pair[0];
            saveAdvisor(values);
          });
          chip.setAttribute('data-testid', 'settings-advisor-style-' + pair[0]);
          if (values.style === pair[0]) chip.classList.add('is-on');
          styles.appendChild(chip);
        });
        styleGroup.appendChild(styles);
        rows.appendChild(styleGroup);

        /* What the Advisor sees. Only the level in force is described. */
        const levelGroup = ui.el('div', 'settings-group');
        levelGroup.appendChild(ui.el('div', 'settings-group-title', 'What the Advisor sees'));
        const levelChips = ui.el('div', 'chips');
        const levelNote = ui.el('div', 'field-hint');
        ADVISOR_LEVELS.forEach((item) => {
          const chip = ui.button('chip', item.label, () => {
            values.level = item.id;
            levelNote.textContent = item.sends;
            note.textContent = advisorNote(values);
            saveAdvisor(values);
          });
          chip.setAttribute('data-testid', 'settings-advisor-level-' + item.id);
          if (values.level === item.id) chip.classList.add('is-on');
          levelChips.appendChild(chip);
        });
        const chosen = ADVISOR_LEVELS.filter((item) => item.id === values.level)[0] || ADVISOR_LEVELS[0];
        levelNote.textContent = chosen.sends;
        levelGroup.appendChild(levelChips);
        levelGroup.appendChild(levelNote);
        rows.appendChild(levelGroup);

        /* Ask before each send. */
        rows.appendChild(toggleRow(
          'Ask before sending to the cloud model (Advisor and Describe)',
          values.ask_each_time !== false,
          'settings-advisor-ask',
          (wanted) => {
            values.ask_each_time = wanted;
            saveAdvisor(values);
          }
        ));

        /* The most words the answer may have. */
        const wordsField = ui.el('label', 'field');
        wordsField.appendChild(ui.el('span', 'field-label', 'Max words'));
        const wordsInput = ui.el('input', 'input');
        wordsInput.type = 'number';
        wordsInput.min = 40;
        wordsInput.max = 300;
        wordsInput.step = 10;
        wordsInput.value = String(values.max_words);
        wordsInput.setAttribute('data-testid', 'settings-advisor-max-words');
        wordsField.appendChild(wordsInput);
        rows.appendChild(wordsField);
        wordsInput.addEventListener('change', () => {
          const wanted = parseInt(wordsInput.value, 10);
          if (!wanted || wanted < 40 || wanted > 300) {
            wordsInput.value = String(values.max_words);
            return;
          }
          values.max_words = wanted;
          saveAdvisor(values);
        });

        /* The operator's own standing instructions. */
        const guidanceField = ui.el('label', 'field');
        guidanceField.appendChild(ui.el('span', 'field-label', 'Always include'));
        const guidance = ui.el('textarea', 'textarea');
        guidance.maxLength = 400;
        guidance.value = values.extra_guidance || '';
        guidance.placeholder = 'For example: always natural skin texture';
        guidance.setAttribute('data-testid', 'settings-advisor-guidance');
        guidanceField.appendChild(guidance);
        rows.appendChild(guidanceField);
        guidance.addEventListener('change', () => {
          values.extra_guidance = guidance.value.slice(0, 400);
          saveAdvisor(values);
        });

        /* A test, and the line that says what came back. */
        const advisorLine = ui.el('p', 'settings-note');
        advisorLine.setAttribute('role', 'status');
        advisorLine.setAttribute('data-testid', 'settings-advisor-status');
        const testRow = ui.el('div', 'row');
        const test = ui.button('ds-btn ds-btn--secondary', 'Test', async () => {
          test.disabled = true;
          try {
            await testAdvisor(values);
          } finally {
            test.disabled = false;
          }
        }, {icon: 'refresh'});
        test.setAttribute('data-testid', 'settings-advisor-test');
        testRow.appendChild(test);
        rows.appendChild(testRow);
        rows.appendChild(advisorLine);

        card.appendChild(rows);
        return card;
      }

      /* ---- Connections ---- */

      /* One row per service: the picture service and every other one.
         The row says whether the service is ready, and a tap opens the
         panel that changes it. The services that are not set up, the
         services that carry a key but have no connector of their own, and
         the custom providers wait folded under "More services": they are
         many, and they are rarely wanted. */
      function connectionRows(list, payload) {
        const services = (payload && Array.isArray(payload.services)) ? payload.services : [];

        /* The picture service comes first: it is the one that is used.
           Its own panel holds the key of the studio. */
        const comfyRow = comfyRowOf(payload);
        if (comfyRow) {
          list.appendChild(summaryRow(
            comfyRow.label,
            comfyRow.state ? stateWord(comfyRow.state) : 'Not known',
            () => openPanel(comfyRow.label, (inner) => {
              comfyPanel(inner, payload);
            }),
            {testid: comfyRow.testid, section: 'service_keys'}
          ));
        }

        const piles = splitServices(services);
        const later = piles.later;
        /* Every service that is published counts, even one that waits
           folded: the studio does publish it. */
        const shown = services.filter((entry) => entry &&
          entry.id !== 'local_comfy').length;
        piles.working.forEach((entry) => {
          list.appendChild(serviceRow(entry, payload));
        });
        if (!shown) {
          list.appendChild(ui.el('p', 'settings-note', 'No service is published on ' +
            StudioMac.wording.this() + '.'));
        }

        /* The services that are not set up, and the custom providers: one
           folded line holds them all. */
        const more = ui.el('details', 'step step--quiet');
        more.setAttribute('data-testid', 'settings-more-services');
        const title = later.length
          ? 'More services (' + later.length + ')'
          : 'More services';
        more.appendChild(ui.el('summary', '', title));
        const inner = ui.el('div', 'step-body');
        more.appendChild(inner);
        later.forEach((entry) => inner.appendChild(serviceRow(entry, payload)));
        /* The custom providers: one row for all of them, and the panel
           holds the whole list.

           An edition has no custom provider: the server refuses one, so
           it is not offered. */
        if (!state.edition()) {
          inner.appendChild(summaryRow(
            'Custom providers',
            customProvidersText(),
            () => openPanel('Custom providers', (inner2, sheet) => {
              customProvidersPanel(inner2, sheet);
            }),
            {testid: 'settings-row-custom-providers', section: 'custom_providers'}
          ));
        }
        /* What each service can do: one visible row at the end. It is
           not there when the studio has no capability map: then it knows
           nothing about its services. */
        const mapRow = serviceMapRow(() => openPanel('What each service can do', (panel) => {
          serviceMapPanel(panel);
        }));
        list.appendChild(more);
        if (mapRow) list.appendChild(mapRow);
      }

      /* The row of one service. */
      function serviceRow(entry, payload) {
        return summaryRow(
          entry.label || entry.id,
          serviceValue(entry),
          () => openPanel(entry.label || entry.id, (inner) => {
            inner.appendChild(serviceCard(entry, payload));
            inner.appendChild(restartBlock(payload));
          }),
          {
            testid: 'settings-row-service-' + entry.id,
            /* A service that takes a key is a place the agent may open (and
               only open): the operator types the key there. */
            section: entry.needs_key ? 'key_' + entry.id : undefined,
            link: entry.console_url
              ? {url: entry.console_url, label: 'Open the ' + (entry.label || entry.id) + ' console'}
              : null
          }
        );
      }

      /* What a row of the Connections group says: how the service is, and
         what it has cost this month. The money is said when there is
         money: a service that never cost anything says nothing about it. */
      function serviceValue(entry) {
        const state = stateWord(entry.state);
        const spent = entry.month_spend_display;
        if (!spent) return state;
        return state + ' · This month: $' + spent;
      }

      /* ---- Custom providers ---- */

      /* The row of the custom providers: how many there are. A tap opens
         the panel that holds them. */
      function customProvidersText() {
        const list = (model.providers && Array.isArray(model.providers.providers))
          ? model.providers.providers : [];
        if (!list.length) return 'None';
        if (list.length === 1) return '1 provider';
        return list.length + ' providers';
      }

      /* One field of a provider: a label, an input, and the value it
         holds now. */
      function providerField(label, value, testid, options) {
        const opts = options || {};
        const wrap = ui.el('label', 'field');
        wrap.appendChild(ui.el('span', 'field-label', label));
        const input = ui.el('input', 'input');
        input.type = opts.type || 'text';
        if (opts.readOnly) input.readOnly = true;
        if (opts.placeholder) input.placeholder = opts.placeholder;
        input.value = value === undefined || value === null ? '' : String(value);
        if (testid) input.setAttribute('data-testid', testid);
        wrap.appendChild(input);
        return {
          node: wrap,
          input: input,
          value: function () { return input.value; },
          set: function (text) {
            input.value = text === undefined || text === null ? '' : String(text);
          }
        };
      }

      /* A longer field of a provider: a label, a box of JSON, and the
         text in it. The text is JSON and it is never read as anything
         else. */
      function providerArea(label, value, testid, rows) {
        const wrap = ui.el('label', 'field');
        wrap.appendChild(ui.el('span', 'field-label', label));
        const input = ui.el('textarea', 'textarea');
        input.rows = rows || 6;
        input.value = value === undefined || value === null ? '' : String(value);
        if (testid) input.setAttribute('data-testid', testid);
        wrap.appendChild(input);
        return {
          node: wrap,
          input: input,
          value: function () { return input.value; },
          set: function (text) {
            input.value = text === undefined || text === null ? '' : String(text);
          }
        };
      }

      /* A switch with its label. */
      function providerSwitch(label, checked, testid) {
        const line = ui.el('label', 'settings-toggle');
        line.appendChild(ui.el('span', 'settings-toggle-label', label));
        const box = ui.el('input');
        box.type = 'checkbox';
        box.checked = checked === true;
        if (testid) box.setAttribute('data-testid', testid);
        line.appendChild(box);
        return {
          node: line,
          box: box,
          checked: function () { return box.checked === true; }
        };
      }

      /* A folded part of the editor: the parts that are rarely touched
         stay folded. */
      function providerFold(title, testid) {
        const fold = ui.el('details', 'step step--quiet');
        if (testid) fold.setAttribute('data-testid', testid);
        fold.appendChild(ui.el('summary', '', title));
        const body = ui.el('div', 'step-body');
        fold.appendChild(body);
        return {node: fold, body: body};
      }

      /* One text of JSON, or the word that it is not JSON. */
      function parseJson(text) {
        const raw = String(text || '').trim();
        if (!raw) return {ok: true, value: null};
        try {
          return {ok: true, value: JSON.parse(raw)};
        } catch (err) {
          return {ok: false, value: null};
        }
      }

      /* The host of an address: the part before the path, without the
         scheme and without a user name. */
      function providerHost(url) {
        const match = /^[a-z][a-z0-9+.-]*:\/\/([^/?#]*)/i.exec(String(url || '').trim());
        if (!match) return '';
        return (match[1].split('@').pop() || '');
      }

      /* The price of a model, in dollars. A tick is a ten-billionth of a
         dollar, and the money is whole. */
      function providerDollars(ticks) {
        const value = Number(ticks);
        if (!isFinite(value)) return '';
        const text = (value / 10000000000).toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
        return '$' + (text || '0');
      }

      /* What a provider would cost, per model. */
      function providerCostSummary(definition) {
        const operations = Array.isArray(definition.operations) ? definition.operations : [];
        const first = operations.filter((one) => one && one.cost_model)[0] || null;
        if (!first) return 'not stated';
        const cost = first.cost_model || {};
        const parts = [];
        const fixed = cost.fixed_ticks_by_model || {};
        Object.keys(fixed).forEach((id) => {
          parts.push(id + ' — ' + providerDollars(fixed[id]) + ' a job');
        });
        const perSecond = cost.ticks_per_second_by_model_resolution || {};
        Object.keys(perSecond).forEach((id) => {
          const rates = perSecond[id] || {};
          Object.keys(rates).forEach((resolution) => {
            parts.push(id + ' — ' + providerDollars(rates[resolution]) +
              ' a second at ' + resolution);
          });
        });
        return parts.length ? parts.join('; ') : 'not stated';
      }

      /* The hosts a provider may take a result from: the ones its own
         operations allow. A provider that carries the result inside the
         answer takes it from nowhere. */
      function providerDownloadHosts(definition) {
        const operations = Array.isArray(definition.operations) ? definition.operations : [];
        const hosts = [];
        let inside = false;
        operations.forEach((operation) => {
          if (!operation || typeof operation !== 'object') return;
          if (operation.inline_base64_selector && !operation.download_url_selector) {
            inside = true;
          }
          const policy = operation.download_policy || {};
          const allowed = Array.isArray(policy.allowed_hosts) ? policy.allowed_hosts : [];
          allowed.forEach((host) => {
            const value = String(host || '').trim();
            if (value && hosts.indexOf(value) < 0) hosts.push(value);
          });
        });
        if (!hosts.length && inside) return 'inside the reply (no download)';
        return hosts.length ? hosts.join(', ') : 'not stated';
      }

      /* The review of a draft: what the provider would do, in the
         operator's words. It is built from the fields of the draft
         itself, never from what the Agent said about it. */
      function providerReview(definition) {
        const box = ui.el('div', 'settings-group');
        box.setAttribute('data-testid', 'settings-provider-review');
        box.appendChild(ui.el('div', 'settings-group-title', 'Review this provider'));
        const list = ui.el('div', 'definition-list');
        box.appendChild(list);
        function row(label, value) {
          const line = ui.el('div', 'definition-row');
          line.setAttribute('data-testid', 'settings-provider-review-row');
          line.appendChild(ui.el('span', 'definition-term', label));
          const cell = ui.el('span', 'definition-value');
          if (value && typeof value.appendChild === 'function') {
            cell.appendChild(value);
          } else {
            cell.textContent = value === undefined || value === null ? '' : String(value);
          }
          line.appendChild(cell);
          list.appendChild(line);
          return line;
        }
        const base = String(definition.base_url || '').trim();
        const host = providerHost(base);
        row('Sends your prompts and pictures to:',
          host ? host + ' — ' + base : (base || 'not stated'));
        row('Takes results from:', providerDownloadHosts(definition));
        row('Costs:', definition.cost_unknown === true
          ? 'Unknown — spend caps cannot limit it'
          : providerCostSummary(definition));
        /* A private network is a warning: the provider may live inside
           the operator's own house. */
        if (definition.allow_private_network === true) {
          row('Private network:', ui.statusBadge('Allowed', 'warn'));
        } else {
          row('Private network:', 'not allowed');
        }
        row('Starts:', 'switched off');
        return box;
      }

      /* The panel of the custom providers: the ones that are here, and
         the way to add one. */
      async function customProvidersPanel(inner, sheet) {
        const note = ui.el('p', 'settings-note');
        note.setAttribute('role', 'status');
        inner.appendChild(note);
        const list = ui.el('div', 'stack');
        list.style.display = 'flex';
        list.style.flexDirection = 'column';
        list.style.gap = 'var(--studio-space-2)';
        inner.appendChild(list);
        /* A draft the Agent wrote waits at the top of the panel: the
           operator reads the review of it first. */
        if (model.draft) {
          const draft = model.draft;
          model.draft = null;
          list.appendChild(customProviderEditor(null, sheet, draft));
        }
        const stored = (model.providers && Array.isArray(model.providers.providers))
          ? model.providers.providers : [];
        stored.forEach((entry) => {
          list.appendChild(customProviderEditor(entry, sheet));
        });
        const add = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Add custom provider', () => {
            list.appendChild(customProviderEditor(null, sheet));
          });
        add.setAttribute('data-testid', 'settings-provider-add');
        list.appendChild(add);
      }

      /* The editor of one custom provider. A new one has nothing in it
         yet; a saved one is filled in with what the Mac holds. */
      function customProviderEditor(entry, sheet, draft) {
        const definition = (draft && typeof draft === 'object')
          ? draft
          : ((entry && entry.definition) ? entry.definition : {});
        const saved = Boolean(entry) && !draft;
        const providerId = String(definition.id || '');
        const fold = ui.el('details', 'step step--quiet');
        fold.setAttribute('data-testid',
          'settings-provider-' + (providerId || 'new'));
        /* A draft is open: the operator reads the review of it first. */
        if (draft) fold.open = true;
        fold.appendChild(ui.el('summary', '',
          saved ? (definition.display_name || providerId) : 'New custom provider'));
        const body = ui.el('div', 'step-body');
        fold.appendChild(body);

        /* A draft the Agent wrote: the operator reads what it would do
           first, and the box is built from the fields of the draft
           itself, never from what the Agent said about it. */
        if (draft) {
          body.appendChild(providerReview(definition));
          const note = ui.el('p', 'settings-note');
          note.textContent = 'It is saved switched off. Open it once it is saved and ' +
            'press Save again to switch it on.';
          body.appendChild(note);
        }

        const status = ui.el('p', 'settings-note');
        status.setAttribute('role', 'status');
        status.setAttribute('data-testid', 'settings-provider-status');
        body.appendChild(status);

        const name = providerField('Display name', definition.display_name,
          'settings-provider-name');
        body.appendChild(name.node);
        const id = providerField('Provider id', providerId,
          'settings-provider-id', {readOnly: saved});
        body.appendChild(id.node);
        const base = providerField('Base URL (http or https)', definition.base_url,
          'settings-provider-url', {placeholder: 'https://api.example.com/v1'});
        body.appendChild(base.node);
        const httpKeyWarning = ui.el('p', 'settings-note');
        httpKeyWarning.textContent = 'The key is sent unencrypted on your network.';
        httpKeyWarning.hidden = true;
        body.appendChild(httpKeyWarning);
        let keyInput = null;
        function updateHttpKeyWarning() {
          const plain = base.value().trim().toLowerCase().startsWith('http://');
          const hasKey = Boolean((entry && entry.key_present) ||
            (keyInput && keyInput.value));
          httpKeyWarning.hidden = !(plain && hasKey);
        }
        base.input.addEventListener('input', updateHttpKeyWarning);
        const account = providerField('Key account', definition.key_account,
          'settings-provider-account', {readOnly: true});
        body.appendChild(account.node);

        const advanced = providerFold('Advanced', 'settings-provider-advanced');
        const header = providerField('Authentication header', definition.auth_header,
          'settings-provider-auth-header');
        advanced.body.appendChild(header.node);
        const prefix = providerField('Key prefix', definition.auth_prefix,
          'settings-provider-auth-prefix');
        advanced.body.appendChild(prefix.node);
        const timeout = providerField('Timeout (seconds)', definition.timeout_s,
          'settings-provider-timeout', {type: 'number'});
        advanced.body.appendChild(timeout.node);
        const interval = providerField('Poll interval (seconds)',
          definition.poll_interval_s, 'settings-provider-poll-interval',
          {type: 'number'});
        advanced.body.appendChild(interval.node);
        const headers = providerArea('Headers set by hand (JSON)',
          JSON.stringify(definition.static_headers || {}, null, 2),
          'settings-provider-headers', 4);
        advanced.body.appendChild(headers.node);
        const operations = providerArea('Capabilities and operations (JSON)',
          JSON.stringify(definition.operations || [], null, 2),
          'settings-provider-operations', 10);
        advanced.body.appendChild(operations.node);
        body.appendChild(advanced.node);

        const templates = providerFold('Templates', 'settings-provider-templates');
        const models = providerArea('Models (JSON)', '[]',
          'settings-provider-models', 6);
        templates.body.appendChild(models.node);
        const request = providerArea('Request template (JSON)', '{}',
          'settings-provider-request', 8);
        templates.body.appendChild(request.node);
        const poll = providerArea('Poll template (JSON)', 'null',
          'settings-provider-poll', 8);
        templates.body.appendChild(poll.node);
        const selectors = providerArea('Result selectors (JSON)', '{}',
          'settings-provider-selectors', 6);
        templates.body.appendChild(selectors.node);
        const hosts = providerField('Download hosts (comma separated)', '',
          'settings-provider-hosts');
        templates.body.appendChild(hosts.node);
        body.appendChild(templates.node);

        const security = providerFold('Security', 'settings-provider-security');
        const privatenet = providerSwitch('Allow private network',
          definition.allow_private_network === true,
          'settings-provider-private');
        security.body.appendChild(privatenet.node);
        body.appendChild(security.node);

        const money = providerFold('Cost', 'settings-provider-cost');
        const cost = providerArea('Cost model (integer ticks)', 'null',
          'settings-provider-cost-model', 8);
        money.body.appendChild(cost.node);
        const unknown = providerSwitch('Cost unknown',
          definition.cost_unknown === true, 'settings-provider-cost-unknown');
        money.body.appendChild(unknown.node);
        const warning = ui.el('p', 'settings-note');
        warning.textContent = 'Unknown provider charges count as $0 toward ' +
          'Studio spend caps; the caps cannot limit those charges.';
        money.body.appendChild(warning);
        body.appendChild(money.node);

        /* The key of the provider. It is typed into a box that is never
           filled again, and it goes to the keystore alone. A draft has
           one too, and it is empty: the Agent never holds a key. */
        if (saved || draft) {
          const keyWrap = ui.el('label', 'field');
          keyWrap.appendChild(ui.el('span', 'field-label', 'Key'));
          keyInput = ui.el('input', 'input');
          keyInput.type = 'password';
          keyInput.autocomplete = 'off';
          keyInput.setAttribute('autocomplete', 'off');
          keyInput.setAttribute('data-testid', 'settings-provider-key');
          keyInput.addEventListener('input', updateHttpKeyWarning);
          keyWrap.appendChild(keyInput);
          body.appendChild(keyWrap);
          if (draft) {
            const note = ui.el('p', 'settings-note');
            note.textContent = 'Paste the key here. It goes to the keystore alone, ' +
              'it is never shown again, and the Agent never sees it.';
            body.appendChild(note);
          }
        }
        updateHttpKeyWarning();

        /* The first operation of the provider is the one the short
           fields above speak about. The long list of operations is the
           truth, and the short fields are a view of its first entry. */
        function readOperation() {
          const parsed = parseJson(operations.value());
          if (!parsed.ok || !Array.isArray(parsed.value) || !parsed.value.length) {
            return null;
          }
          return parsed.value[0];
        }

        function fillFromOperation() {
          const first = readOperation();
          if (!first) return;
          models.set(JSON.stringify(first.models || [], null, 2));
          request.set(JSON.stringify(first.request_template || {}, null, 2));
          poll.set(JSON.stringify(first.poll === undefined ? null : first.poll, null, 2));
          selectors.set(JSON.stringify(first.result_selectors || {}, null, 2));
          const policy = first.download_policy || {};
          hosts.set((policy.allowed_hosts || []).join(', '));
          cost.set(JSON.stringify(first.cost_model === undefined ? null : first.cost_model, null, 2));
        }

        function collect() {
          const parsed = parseJson(operations.value());
          if (!parsed.ok || !Array.isArray(parsed.value) || !parsed.value.length) {
            status.textContent = 'The capabilities and operations are not valid JSON.';
            return null;
          }
          const list = parsed.value;
          const first = list[0];
          const modelList = parseJson(models.value());
          if (!modelList.ok || !Array.isArray(modelList.value)) {
            status.textContent = 'The models are not valid JSON.';
            return null;
          }
          const template = parseJson(request.value());
          if (!template.ok || !template.value || typeof template.value !== 'object') {
            status.textContent = 'The request template is not valid JSON.';
            return null;
          }
          const pollText = parseJson(poll.value());
          if (!pollText.ok) {
            status.textContent = 'The poll template is not valid JSON.';
            return null;
          }
          const resultSelectors = parseJson(selectors.value());
          if (!resultSelectors.ok || !resultSelectors.value
              || typeof resultSelectors.value !== 'object') {
            status.textContent = 'The result selectors are not valid JSON.';
            return null;
          }
          const costModel = parseJson(cost.value());
          if (!costModel.ok) {
            status.textContent = 'The cost model is not valid JSON.';
            return null;
          }
          const headerText = parseJson(headers.value());
          if (!headerText.ok || !headerText.value
              || typeof headerText.value !== 'object') {
            status.textContent = 'The headers set by hand are not valid JSON.';
            return null;
          }
          first.models = modelList.value;
          first.request_template = template.value;
          first.poll = pollText.value;
          first.result_selectors = resultSelectors.value;
          first.cost_model = costModel.value;
          const policy = first.download_policy || {};
          policy.allowed_hosts = hosts.value().split(',')
            .map((host) => host.trim())
            .filter((host) => host.length > 0);
          first.download_policy = policy;
          return {
            schema_version: 1,
            id: id.value().trim(),
            display_name: name.value().trim(),
            base_url: base.value().trim(),
            key_account: account.value().trim(),
            auth_header: header.value().trim(),
            auth_prefix: prefix.value(),
            static_headers: headerText.value,
            /* A draft is never switched on: the operator does that by
               hand, after the draft has been reviewed and saved. */
            enabled: draft ? false : true,
            allow_private_network: privatenet.checked(),
            timeout_s: Number(timeout.value()) || 1800,
            poll_interval_s: Number(interval.value()) || 5,
            cost_unknown: unknown.checked(),
            operations: list
          };
        }

        async function refresh() {
          await loadProviders();
          if (sheet && typeof sheet.repaint === 'function') sheet.repaint();
        }

        /* The fields of the editor as the operator has them now. A Test
           that passed belongs to these values and to no other. */
        function fingerprint() {
          return [name.value(), id.value(), base.value(), account.value(),
            header.value(), prefix.value(), timeout.value(), interval.value(),
            headers.value(), operations.value(), models.value(), request.value(),
            poll.value(), selectors.value(), hosts.value(),
            privatenet.checked() ? '1' : '0', unknown.checked() ? '1' : '0']
            .join('\u0000');
        }
        /* What the last passing Test saw. */
        let tested = null;

        const buttons = ui.el('div', 'row');
        const save = ui.button('ds-btn ds-btn--primary ds-btn--sm', 'Save',
          async () => {
            const candidate = collect();
            if (!candidate) return;
            save.disabled = true;
            status.textContent = 'Saving…';
            try {
              if (saved) {
                await StudioMac.api.put('/api/settings/providers/' +
                  encodeURIComponent(providerId), candidate);
              } else {
                await StudioMac.api.post('/api/settings/providers', candidate);
              }
              status.textContent = 'Saved. Restart required.';
              setStatus('Restart required.');
              await refresh();
            } catch (err) {
              status.textContent = StudioMac.api.messageOf(err);
              StudioMac.router.reportError(err);
            } finally {
              if (draft) syncSave(); else save.disabled = false;
            }
          });
        save.setAttribute('data-testid', 'settings-provider-save');
        buttons.appendChild(save);

        /* A draft is saved only after a Test that passed with the fields
           as they are now. An edit after that waits for a new Test: the
           draft the operator reviewed is not the draft that is saved. */
        function syncSave() {
          if (!draft) return;
          save.disabled = !(tested !== null && tested === fingerprint());
        }
        if (draft) {
          save.disabled = true;
          [name, id, base, account, header, prefix, timeout, interval, hosts]
            .forEach((field) => field.input.addEventListener('input', syncSave));
          [headers, operations, models, request, poll, selectors]
            .forEach((field) => field.input.addEventListener('input', syncSave));
          privatenet.box.addEventListener('change', syncSave);
          unknown.box.addEventListener('change', syncSave);
        }

        const test = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Test',
          async () => {
            const candidate = collect();
            if (!candidate) return;
            test.disabled = true;
            status.textContent = 'Checking…';
            try {
              const answer = await StudioMac.api.post('/api/settings/providers/test',
                candidate);
              status.textContent = (answer && answer.message)
                ? answer.message : 'Checked.';
              /* The Test passed: the draft may be saved, as it is now and
                 not as it was. */
              if (draft && answer && answer.ok === true) {
                tested = fingerprint();
                syncSave();
              }
            } catch (err) {
              status.textContent = StudioMac.api.messageOf(err);
              StudioMac.router.reportError(err);
            } finally {
              test.disabled = false;
            }
          });
        test.setAttribute('data-testid', 'settings-provider-test');
        buttons.appendChild(test);

        if (saved && keyInput) {
          const saveKey = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
            'Save key', async () => {
              const value = keyInput.value;
              if (!value) {
                status.textContent = 'A key is needed.';
                return;
              }
              saveKey.disabled = true;
              status.textContent = 'Saving…';
              try {
                const answer = await StudioMac.api.put('/api/settings/services/' +
                  encodeURIComponent(providerId) + '/key', {key: value});
                keyInput.value = '';
                const later = answer && answer.restart_required;
                status.textContent = later ? 'Key saved. Restart required.' : 'Key saved. In use now.';
                setStatus(later ? 'Restart required.' : 'Saved.');
                await refresh();
              } catch (err) {
                status.textContent = StudioMac.api.messageOf(err);
                StudioMac.router.reportError(err);
              } finally {
                saveKey.disabled = false;
              }
            });
          saveKey.setAttribute('data-testid', 'settings-provider-key-save');
          buttons.appendChild(saveKey);
        }

        if (saved) {
          const remove = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove',
            async () => {
              remove.disabled = true;
              status.textContent = 'Removing…';
              try {
                await StudioMac.api.del('/api/settings/providers/' +
                  encodeURIComponent(providerId));
                status.textContent = 'Removed. Restart required.';
                setStatus('Restart required.');
                await refresh();
              } catch (err) {
                status.textContent = StudioMac.api.messageOf(err);
                StudioMac.router.reportError(err);
              } finally {
                remove.disabled = false;
              }
            });
          remove.setAttribute('data-testid', 'settings-provider-remove');
          buttons.appendChild(remove);
        }
        body.appendChild(buttons);

        fillFromOperation();
        return fold;
      }

      /* The panel of the picture service: the address, the button that
         tries it, the token that machine may want and the switch of the
         service. */
      function comfyPanel(host, payload) {
        const comfy = (payload && payload.comfy) || {};
        const services = (payload && Array.isArray(payload.services)) ? payload.services : [];
        const service = services.filter((item) => item && item.id === 'local_comfy')[0] || null;

        const block = ui.el('div', 'settings-group');
        block.appendChild(ui.el('div', 'settings-group-title', 'Picture service'));

        /* Where the pictures are made. */
        const where = ui.el('p', 'settings-note');
        where.setAttribute('data-testid', 'settings-comfy-where');
        where.textContent = 'The pictures are made by the ComfyUI on this Mac.';
        block.appendChild(where);

        /* One line: the address, and the button that tries it. */
        const answer = ui.el('p', 'settings-note');
        answer.setAttribute('role', 'status');
        answer.setAttribute('data-testid', 'settings-comfy-status');
        const line = ui.el('div', 'row');
        line.style.alignItems = 'flex-end';
        const field = textRow('Address', comfy.url || '', 'settings-comfy-url', (wanted) => {
          saveRuntime({services: {local_comfy: {url: wanted.trim()}}});
        });
        field.style.flex = '1';
        line.appendChild(field);
        const test = ui.button('ds-btn ds-btn--secondary', 'Test connection',
          async () => {
            test.disabled = true;
            answer.textContent = 'Trying…';
            try {
              const wanted = field.querySelector('input');
              const result = await StudioMac.api.post('/api/settings/comfy/test',
                {url: wanted ? wanted.value.trim() : ''});
              answer.textContent = result.message +
                (result.latency_ms ? ' (' + result.latency_ms + ' ms)' : '') +
                (result.missing && result.missing.length ? ' Missing: ' + result.missing.join(', ') : '');
            } catch (err) {
              answer.textContent = StudioMac.api.messageOf(err);
              StudioMac.router.reportError(err);
            } finally {
              test.disabled = false;
            }
          }, {icon: 'refresh'});
        test.setAttribute('data-testid', 'settings-comfy-test');
        line.appendChild(test);
        block.appendChild(line);
        block.appendChild(answer);

        /* The token of that machine. It lives in the keychain, and it is
           never shown again. */
        if (service) {
          block.appendChild(comfyTokenBlock(comfy, service));
        }

        /* The switch of the service itself. */
        const enabledField = service ? fieldOf(service, 'enabled') : null;
        if (enabledField && enabledField.editable) {
          block.appendChild(toggleRow('On', enabledField.value === true,
            'settings-comfy-enabled', (wanted) => {
              saveRuntime({services: {local_comfy: {enabled: wanted}}});
            }));
        }

        const runtime = (payload && payload.runtime) || {};
        const note = ui.el('p', 'settings-note');
        note.setAttribute('data-testid', 'settings-comfy-note');
        note.textContent = runtime.restart_required
          ? 'Restart required: a change here is used the next time this Mac starts.'
          : 'A change here is used the next time this Mac starts.';
        block.appendChild(note);
        host.appendChild(block);
        host.appendChild(restartBlock(payload));
      }

      /* The token of the picture service: whether one is there, and what
         to do about it. The token itself is typed into a password box
         and is never shown again. */
      function comfyTokenBlock(comfy, service, prefix) {
        const testPrefix = prefix ? 'settings-' + prefix + '-comfy-token' : 'settings-comfy-token';
        const block = ui.el('div', 'settings-group');
        block.appendChild(ui.el('div', 'settings-group-title', 'Token'));
        const list = ui.el('div', 'definition-list');
        const line = ui.el('div', 'definition-row');
        line.appendChild(ui.el('span', 'definition-term', 'Status'));
        const cell = ui.el('span', 'definition-value');
        cell.textContent = comfy.token_present ? 'A token is saved' : 'No token';
        line.appendChild(cell);
        list.appendChild(line);
        block.appendChild(list);

        const buttons = ui.el('div', 'row');
        const setButton = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          comfy.token_present ? 'Replace token' : 'Add token', () => askForKey(service));
        setButton.setAttribute('data-testid', testPrefix + '-set');
        buttons.appendChild(setButton);
        if (comfy.token_present) {
          const removeButton = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove token',
            () => removeKey(service));
          removeButton.setAttribute('data-testid', testPrefix + '-remove');
          buttons.appendChild(removeButton);
        }
        block.appendChild(buttons);
        return block;
      }

      /* ---- the models of a service ---- */

      /* The catalog of one service, as the Mac published it. */
      function modelsOf(payload, serviceId) {
        const all = (payload && Array.isArray(payload.service_models))
          ? payload.service_models : [];
        return all.filter((item) => item && item.service_id === serviceId)[0] || null;
      }

      /* The models of one service: a row for each of them, with the
         words of what it does and the price of it. The names, the words
         and the prices come from the Mac: the browser holds none of its
         own.

         A model the provider has but this studio does not know how to
         make is shown as it is, and it may not be picked: adding one is
         a change of the manifest, not of this screen. */
      function modelsGroup(service, payload) {
        const catalog = modelsOf(payload, service.id);
        if (!catalog) return null;
        const group = ui.el('div', 'settings-group');
        group.setAttribute('data-testid', 'settings-models-' + service.id);
        group.appendChild(ui.el('div', 'settings-group-title', 'Models'));

        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-2)';
        group.appendChild(body);

        const rows = ui.el('div', 'stack');
        rows.style.display = 'flex';
        rows.style.flexDirection = 'column';
        rows.style.gap = 'var(--studio-space-2)';
        body.appendChild(rows);

        /* The list as it is now. The prices of the provider may replace
           it when the operator asks for them. */
        let shown = catalog;

        const search = ui.el('input', 'input');
        search.type = 'search';
        search.placeholder = 'Find a model';
        search.setAttribute('data-testid', 'settings-models-' + service.id + '-search');

        /* The models the operator has chosen: the whole list of the
           service, so that one service may be changed alone. */
        function chosenIds() {
          return (shown.models || [])
            .filter((item) => item && item.set_up !== false && item.selected)
            .map((item) => item.engine_id);
        }

        function save() {
          const choice = {};
          choice[service.id] = chosenIds();
          return savePreferences({service_models: choice});
        }

        function modelRow(item) {
          const line = ui.el('label', 'settings-toggle settings-model');
          const box = ui.el('input');
          box.type = 'checkbox';
          box.checked = item.selected === true;
          box.setAttribute('data-testid',
            'settings-model-' + service.id + '-' + item.engine_id);
          if (item.set_up === false) box.disabled = true;
          line.appendChild(box);
          const words = (item.operations || []).slice();
          const price = item.price_display ? item.price_display : '';
          const name = item.label || item.engine_id;
          const note = item.available === false ? ' · not available now' : '';
          line.appendChild(ui.el('span', 'settings-toggle-label',
            name + (words.length ? ' — ' + words.join(', ') : '') +
            (price ? ' · ' + price : '') + note));
          if (item.set_up !== false) {
            box.addEventListener('change', () => {
              item.selected = box.checked === true;
              save();
            });
          }
          return line;
        }

        function paintRows() {
          ui.clear(rows);
          const text = String(search.value || '').trim().toLowerCase();
          const models = (shown.models || []).filter((item) => item);
          const fits = (item) => !text ||
            String(item.label || item.engine_id || '').toLowerCase().indexOf(text) >= 0;
          models.filter((item) => item.set_up !== false && fits(item))
            .forEach((item) => rows.appendChild(modelRow(item)));
          const others = models.filter((item) => item.set_up === false && fits(item));
          if (others.length) {
            rows.appendChild(ui.el('p', 'settings-note', 'Not set up in Vollen Studio'));
            others.forEach((item) => rows.appendChild(modelRow(item)));
          }
        }

        /* The list is long now and then: a box to find a model in it. */
        if ((catalog.models || []).length > 20) {
          body.appendChild(search);
          search.addEventListener('input', paintRows);
        }
        paintRows();

        if (catalog.can_refresh) {
          const button = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
            'Check prices', async () => {
              button.disabled = true;
              setStatus('Asking for the prices…');
              try {
                const answer = await StudioMac.api.post(
                  '/api/settings/services/' + encodeURIComponent(service.id) +
                  '/models/refresh', {});
                if (answer && Array.isArray(answer.models)) shown = answer;
                paintRows();
                setStatus('Prices checked.');
              } catch (err) {
                setStatus(StudioMac.api.messageOf(err));
                StudioMac.router.reportError(err);
              }
              button.disabled = false;
            });
          button.setAttribute('data-testid', 'settings-models-' + service.id + '-refresh');
          body.appendChild(button);
        }

        return group;
      }

      function serviceCard(service, payload) {
        const card = ui.el('section', 'card');
        card.setAttribute('data-testid', 'settings-service-' + service.id);

        const head = ui.el('div', 'card-head');
        head.appendChild(ui.el('h3', 'section-title', service.label || service.id));
        head.appendChild(healthBadge(service.state));
        card.appendChild(head);

        const rows = ui.el('div', 'stack');
        rows.style.display = 'flex';
        rows.style.flexDirection = 'column';
        rows.style.gap = 'var(--studio-space-2)';

        const enabledField = fieldOf(service, 'enabled');
        if (enabledField && enabledField.editable) {
          rows.appendChild(toggleRow('On', enabledField.value === true,
            'settings-service-' + service.id + '-enabled',
            (wanted) => {
              const change = {};
              change[service.id] = {enabled: wanted};
              saveRuntime({services: change});
            }));
        }

        /* The models of this service: which ones are shown, and what
           they cost. */
        const models = modelsGroup(service, payload);
        if (models) rows.appendChild(models);

        /* What this service has cost this month, when it has cost
           something. */
        if (service.month_spend_display) {
          const spent = ui.el('p', 'settings-note');
          spent.setAttribute('data-testid',
            'settings-service-' + service.id + '-spend');
          spent.textContent = 'This month: $' + service.month_spend_display;
          rows.appendChild(spent);
        }

        const urlField = fieldOf(service, 'url');
        if (urlField && urlField.editable) {
          rows.appendChild(textRow('Address', urlField.value, 'settings-service-' + service.id + '-url',
            (wanted) => {
              const change = {};
              change[service.id] = {url: wanted.trim()};
              saveRuntime({services: change});
            }));
        }

        const modelField = fieldOf(service, 'model');
        if (modelField && modelField.editable) {
          rows.appendChild(textRow('Model', modelField.value, 'settings-service-' + service.id + '-model',
            (wanted) => {
              const change = {};
              change[service.id] = {model: wanted.trim()};
              saveRuntime({services: change});
            }));
        }

        const timeoutField = fieldOf(service, 'timeout_s');
        if (timeoutField && timeoutField.editable) {
          /* How long a service may take is a setting for the rare day: it
             waits under "Advanced". */
          const advanced = ui.el('details', 'step step--quiet');
          advanced.setAttribute('data-testid', 'settings-service-' + service.id + '-advanced');
          advanced.appendChild(ui.el('summary', '', 'Advanced'));
          const advancedBody = ui.el('div', 'step-body');
          advanced.appendChild(advancedBody);
          advancedBody.appendChild(textRow('Wait (seconds)', timeoutField.value,
            'settings-service-' + service.id + '-timeout',
            (wanted) => {
              const change = {};
              change[service.id] = {timeout_s: parseInt(wanted, 10)};
              saveRuntime({services: change});
            }, {type: 'number'}));
          rows.appendChild(advanced);
        }

        const list = ui.el('div', 'definition-list');
        row(list, 'Privacy', service.privacy);
        if (service.cost) row(list, 'Cost', service.cost);
        if (service.latency) row(list, 'Wait', service.latency);
        if (service.health_reason) row(list, 'Why', service.health_reason);
        rows.appendChild(list);

        if (service.needs_key) rows.appendChild(keyBlock(service));

        /* The test: the same probe every other screen uses. */
        const testRow = ui.el('div', 'row');
        const test = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Test', () => probe(service.id),
          {icon: 'refresh'});
        test.setAttribute('data-testid', 'settings-service-' + service.id + '-test');
        testRow.appendChild(test);
        rows.appendChild(testRow);

        card.appendChild(rows);
        return card;
      }

      /* The key of one service: whether one is there, and what to do.

         The endpoints that set and remove a key are written by the person
         who owns the secrets:

           PUT    /api/settings/services/{id}/key   {key}
           DELETE /api/settings/services/{id}/key

         The answer is only {present, saved_at}, and the Mac reads that
         from GET /api/settings. The key itself is typed into a password
         box and is never shown again. */
      function keyBlock(service) {
        const block = ui.el('div', 'settings-group');
        block.appendChild(ui.el('div', 'settings-group-title', 'Key'));
        const key = service.key || {};
        const list = ui.el('div', 'definition-list');
        const line = ui.el('div', 'definition-row');
        line.appendChild(ui.el('span', 'definition-term', 'Status'));
        const cell = ui.el('span', 'definition-value');
        if (service.key_only === true) {
          /* A key the studio keeps and waits with. It says so, so that
             nobody waits for a service that cannot work yet. */
          cell.textContent = key.present
            ? 'Key saved. Vollen Studio doesn\'t use this service yet.'
            : 'No key yet. Vollen Studio doesn\'t use this service yet.';
        } else if (key.present) {
          const when = savedAtOf(key.saved_at);
          cell.textContent = when ? 'Key saved ' + when : 'Key saved';
        } else {
          cell.textContent = 'No key';
        }
        line.appendChild(cell);
        list.appendChild(line);

        /* Where a key for this service is made: the provider's own page. */
        const keyUrl = service.key_url || service.console_url;
        if (keyUrl) {
          const linkRow = ui.el('div', 'definition-row');
          linkRow.appendChild(ui.el('span', 'definition-term', 'Get a key'));
          const linkCell = ui.el('span', 'definition-value');
          const getKey = externalLink(keyUrl, (service.label || service.id) + ' ↗');
          getKey.setAttribute('data-testid', 'settings-key-link-' + service.id);
          linkCell.appendChild(getKey);
          linkRow.appendChild(linkCell);
          list.appendChild(linkRow);
        }

        const buttons = ui.el('div', 'row');
        const setButton = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          key.present ? 'Replace key' : 'Set key', () => askForKey(service));
        setButton.setAttribute('data-testid', 'settings-key-set-' + service.id);
        buttons.appendChild(setButton);
        if (key.present) {
          const removeButton = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Remove key',
            () => removeKey(service));
          removeButton.setAttribute('data-testid', 'settings-key-remove-' + service.id);
          buttons.appendChild(removeButton);
        }
        block.appendChild(list);
        block.appendChild(buttons);
        return block;
      }

      /* The sheet that takes a key. The key is never shown again. */
      function askForKey(service) {
        const dialog = ui.el('dialog', 'settings-card');
        const head = ui.el('div', 'card-head');
        head.appendChild(ui.el('h2', 'sheet-title', 'Key for ' + (service.label || service.id)));
        head.appendChild(ui.iconButton('close', 'Close', () => ui.closeDialog(dialog), {
          testid: 'settings-key-close'
        }));
        dialog.appendChild(head);

        const field = ui.el('label', 'field');
        field.appendChild(ui.el('span', 'field-label', 'Key'));
        const input = ui.el('input', 'input');
        input.type = 'password';
        input.autocomplete = 'off';
        input.setAttribute('autocomplete', 'off');
        input.setAttribute('data-testid', 'settings-key-input');
        field.appendChild(input);
        dialog.appendChild(field);

        const line = ui.el('p', 'settings-note');
        line.setAttribute('role', 'status');
        line.setAttribute('data-testid', 'settings-key-status');
        dialog.appendChild(line);

        const buttons = ui.el('div', 'row');
        const save = ui.button('ds-btn ds-btn--primary', 'Save key', async () => {
          const value = input.value;
          if (!value) {
            line.textContent = 'A key is needed.';
            return;
          }
          save.disabled = true;
          line.textContent = 'Saving…';
          try {
            const answer = await StudioMac.api.put('/api/settings/services/' +
              encodeURIComponent(service.id) + '/key', {key: value});
            input.value = '';
            ui.closeDialog(dialog);
            setStatus(service.key_only === true
              ? 'Key saved. Vollen Studio doesn\'t use this service yet.'
              : (answer && answer.restart_required
                ? 'Saved. Restart required.'
                : 'Saved. In use now. Press Test to check it.'));
            await load();
          } catch (err) {
            line.textContent = StudioMac.api.messageOf(err);
            StudioMac.router.reportError(err);
          } finally {
            save.disabled = false;
          }
        });
        save.setAttribute('data-testid', 'settings-key-save');
        buttons.appendChild(save);
        dialog.appendChild(buttons);

        ui.openDialog(dialog);
        input.focus();
      }

      async function removeKey(service) {
        setStatus('Saving…');
        try {
          await StudioMac.api.del('/api/settings/services/' + encodeURIComponent(service.id) + '/key');
          setStatus('Saved.');
          await load();
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      async function probe(connectorId) {
        setStatus('Checking…');
        try {
          const answer = await StudioMac.api.post('/api/settings/services/' +
            encodeURIComponent(connectorId) + '/check', {});
          /* A service that answers in words is done: the words say what
             the check found. Only a service that says nothing falls back
             to the ordinary probe. */
          if (answer && (answer.checked || answer.message)) {
            setStatus(answer.message || 'Checked.');
            return;
          }
          await StudioMac.api.post('/api/connectors/' + encodeURIComponent(connectorId) + '/probe', {});
          setStatus('Checked.');
          await load();
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* The line that says a restart is needed, and the button that does it. */
      function restartBlock(payload) {
        const block = ui.el('div', 'settings-group');
        const runtime = (payload && payload.runtime) || {};
        const needed = runtime.restart_required === true;
        const line = ui.el('p', 'settings-note');
        line.setAttribute('role', 'status');
        line.setAttribute('data-testid', 'settings-restart-status');
        line.textContent = needed ? 'Restart required.'
          : StudioMac.wording.This() + ' is running with these settings.';
        block.appendChild(line);
        const button = ui.button('ds-btn ds-btn--secondary',
          'Restart ' + StudioMac.wording.this(), () => restartMac(),
          {icon: 'refresh'});
        button.setAttribute('data-testid', 'settings-restart');
        block.appendChild(button);
        return block;
      }

      /* Stop this Mac and start it again, then reload the page. The
         helper is the one every screen that restarts the Mac uses. */
      async function restartMac() {
        await ui.restartMac(setStatus);
      }

      /* ---- Storage ---- */

      /* One row: the storage itself. The way out of it is in Advanced:
         it is rarely wanted, and it cannot be taken back. */
      function storageRows(list, payload) {
        const storage = (payload && payload.storage) || {};
        const counts = (payload && payload.counts) || {};
        list.appendChild(summaryRow(
          'Storage',
          storageText(storage, counts),
          () => openPanel('Storage', (inner) => {
            storagePanel(inner, payload);
          }),
          {testid: 'settings-row-storage', section: 'storage'}
        ));
      }

      /* The storage of this Mac, in one line. */
      function storageText(storage, counts) {
        const used = StudioMac.fmt.bytes(storage.used_bytes);
        const pictures = Number(counts.pictures) || 0;
        return used + ' used · ' + pictures + (pictures === 1 ? ' picture' : ' pictures');
      }

      /* The panel of the storage: what is used, the export, and the paths
         and the room kept under "More". */
      function storagePanel(host, payload) {
        const storage = (payload && payload.storage) || {};
        const counts = (payload && payload.counts) || {};
        const assets = counts.assets || {};

        const list = ui.el('div', 'definition-list');
        row(list, 'Used', StudioMac.fmt.bytes(storage.used_bytes));
        row(list, 'Free', StudioMac.fmt.bytes(storage.free_bytes));
        row(list, 'Pictures', counts.pictures);
        row(list, 'Videos', counts.videos);
        row(list, 'Prompts', counts.presets);
        row(list, 'Characters', assets.character);
        row(list, 'Poses', assets.pose);
        row(list, 'Outfits', assets.outfit);
        row(list, 'Locations', assets.location);
        host.appendChild(list);

        /* The paths and the room kept for pictures: they are used once
           and then left alone. */
        /* Shown open: a fold here did not open on the phone. */
        const more = ui.el('div', 'settings-group');
        more.setAttribute('data-testid', 'settings-storage-more');
        more.appendChild(ui.el('div', 'settings-group-title', 'Folder and room'));
        const moreBody = ui.el('div');
        more.appendChild(moreBody);

        const pathList = ui.el('div', 'definition-list');
        row(pathList, 'Data folder', storage.data_path);
        row(pathList, 'Room kept for pictures', StudioMac.fmt.bytes(storage.render_reserve_bytes));
        moreBody.appendChild(pathList);

        /* The room kept for pictures may be changed. */
        const limits = (payload && payload.runtime && payload.runtime.limits) || {};
        const floorGb = Math.round((limits.disk_floor_bytes || 0) / (1024 * 1024 * 1024));
        moreBody.appendChild(textRow('Room kept for pictures (GB)', floorGb, 'settings-disk-floor',
          (wanted) => {
            const value = parseInt(wanted, 10);
            if (!value || value < 2) {
              setStatus('The room kept for pictures must be at least 2 GB.');
              return;
            }
            saveRuntime({limits: {disk_floor_gb: value}});
          }, {type: 'number'}));

        /* Your media: take it with you. */
        const exportGroup = ui.el('div', 'settings-group');
        exportGroup.appendChild(ui.el('div', 'settings-group-title', 'Export'));
        const exportLine = ui.el('p', 'settings-note');
        exportLine.setAttribute('role', 'status');
        exportLine.setAttribute('data-testid', 'settings-export-preview');
        exportGroup.appendChild(exportLine);
        const exportRow = ui.el('div', 'row');
        const preview = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'What is in it', async () => {
          try {
            const answer = await StudioMac.api.post('/api/settings/storage/export-preview', {});
            exportLine.textContent = answer.pictures + ' pictures, ' + answer.library +
              ' library pictures, ' + answer.videos + ' videos and ' + answer.prompts + ' prompts.';
          } catch (err) {
            exportLine.textContent = StudioMac.api.messageOf(err);
          }
        });
        preview.setAttribute('data-testid', 'settings-export-preview-button');
        exportRow.appendChild(preview);
        const exportLink = ui.el('a', 'ds-btn ds-btn--secondary ds-btn--sm');
        exportLink.href = '/api/export.zip';
        exportLink.setAttribute('download', '');
        exportLink.setAttribute('data-testid', 'settings-export');
        exportLink.appendChild(ui.icon('download', {size: 'sm'}));
        exportLink.appendChild(ui.el('span', 'btn-label', 'Export all media (.zip)'));
        exportRow.appendChild(exportLink);
        exportGroup.appendChild(exportRow);
        host.appendChild(exportGroup);
        /* The paths and the room kept come last: they are used once. */
        host.appendChild(more);
        /* Delete everything is looked for here too: one tap to its panel. */
        const purgeOpen = ui.button('ds-btn ds-btn--danger ds-btn--sm', 'Delete everything…', () => {
          openPanel('Delete everything', (inner) => { deletePanel(inner, payload); });
        }, {icon: 'trash'});
        purgeOpen.setAttribute('data-testid', 'settings-storage-delete');
        host.appendChild(purgeOpen);
      }

      /* The way out: the preview of what would go, and the typed
         confirmation. It is a panel of its own, and it is the last row
         of the group. */
      function deletePanel(host, payload) {
        const danger = ui.el('div', 'settings-group');
        danger.appendChild(ui.el('div', 'settings-group-title', 'Delete everything'));
        danger.appendChild(ui.el('p', 'settings-note',
          'Deletes every gallery picture on ' + StudioMac.wording.this() +
          '. This cannot be undone: export first. ' +
          'Pictures that came from the old studio stay in its folder.'));
        const dangerLine = ui.el('p', 'settings-note');
        dangerLine.setAttribute('role', 'status');
        dangerLine.setAttribute('data-testid', 'settings-delete-preview');
        danger.appendChild(dangerLine);
        const dangerRow = ui.el('div', 'row');
        const dangerPreview = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'What would go', async () => {
          try {
            const answer = await StudioMac.api.post('/api/settings/storage/delete-preview', {});
            dangerLine.textContent = answer.pictures + ' pictures, ' + answer.library +
              ' library pictures and ' + answer.videos + ' videos would go.';
          } catch (err) {
            dangerLine.textContent = StudioMac.api.messageOf(err);
          }
        });
        dangerPreview.setAttribute('data-testid', 'settings-delete-preview-button');
        dangerRow.appendChild(dangerPreview);
        danger.appendChild(dangerRow);

        const libLabel = ui.el('label', 'row');
        const libBox = ui.el('input');
        libBox.type = 'checkbox';
        libBox.setAttribute('data-testid', 'settings-purge-libraries');
        libLabel.appendChild(libBox);
        libLabel.appendChild(ui.el('span', '', 'Also empty the Character, Pose, Outfit and Location libraries, and the reference videos'));
        danger.appendChild(libLabel);

        const typed = ui.el('input', 'text-input');
        typed.placeholder = 'Type DELETE to confirm';
        typed.setAttribute('aria-label', 'Type DELETE to confirm');
        typed.setAttribute('data-testid', 'settings-purge-confirm');
        danger.appendChild(typed);

        const purgeStatus = ui.el('p', 'settings-note');
        purgeStatus.setAttribute('role', 'status');
        purgeStatus.setAttribute('data-testid', 'settings-purge-status');
        danger.appendChild(purgeStatus);

        const purgeBtn = ui.button('ds-btn ds-btn--danger', 'Delete all pictures', async () => {
          if (typed.value.trim() !== 'DELETE') {
            purgeStatus.textContent = 'Type DELETE to confirm.';
            return;
          }
          purgeBtn.disabled = true;
          try {
            const done = await StudioMac.api.post('/api/purge', {confirm: 'DELETE', include_libraries: libBox.checked});
            /* Create's unsent draft pointed at what was just deleted. */
            try { global.localStorage.removeItem('studio-mac-create-draft'); } catch (err) { /* private mode */ }
            purgeStatus.textContent = 'Deleted ' + done.jobs_deleted + ' pictures' +
              (libBox.checked ? ' and ' + done.library_deleted + ' library pictures.' : '.');
            typed.value = '';
            await load();
          } catch (err) {
            purgeStatus.textContent = StudioMac.api.messageOf(err);
          } finally {
            purgeBtn.disabled = false;
          }
        }, {icon: 'trash'});
        purgeBtn.setAttribute('data-testid', 'settings-purge');
        danger.appendChild(purgeBtn);
        host.appendChild(danger);
      }

      /* ---- Advanced ---- */

      /* ---- the thumbnails of the libraries ---- */

      /* The line that says how far the sweep of the pictures has come.
         The sweep is the same one the shelves use: it makes one picture
         at a time, and it waits for the studio to be quiet. */
      function paintThumbnails() {
        const line = model.thumbnailsLine;
        if (!line) return;
        const sweep = model.thumbnails || {running: false, done: 0, total: 0};
        if (sweep.running) {
          line.textContent = 'Making thumbnails: ' + sweep.done + ' of ' + sweep.total;
        } else if (sweep.total) {
          line.textContent = sweep.done + ' of ' + sweep.total + ' thumbnails made.';
        } else {
          line.textContent = 'Every saved prompt, pose in words and expression may have a picture of its own.';
        }
        if (model.thumbnailsStop) model.thumbnailsStop.hidden = !sweep.running;
      }

      /* One sweep over every kind that has a picture missing: the saved
         prompts, the poses in words and the expressions, in that
         order. It is idempotent: a sweep that is already running is
         left alone. */
      function startThumbnails() {
        StudioMac.covers.startSweep(null, {
          onDone: (sweep) => {
            model.thumbnails = sweep;
            paintThumbnails();
            watchThumbnails();
          }
        });
        ui.toast('Making the thumbnails.');
      }

      async function stopThumbnails() {
        const sweep = await StudioMac.covers.stopSweep();
        if (!sweep) return;
        model.thumbnails = sweep;
        paintThumbnails();
        ui.toast('Stopped.');
      }

      /* The screen keeps up with the pictures that are being made. */
      function watchThumbnails() {
        if (model.stopWatch) {
          model.stopWatch();
          model.stopWatch = null;
        }
        model.stopWatch = StudioMac.covers.watchSweep((sweep) => {
          model.thumbnails = sweep;
          paintThumbnails();
        }, {sweep: model.thumbnails});
      }

      /* The rows of the Advanced group: one row for each part, and a
         panel of its own behind each of them. */
      function advancedRows(list, payload) {
        const runtime = (payload && payload.runtime) || {};
        const limits = runtime.limits || {};

        list.appendChild(summaryRow(
          'Queue and waiting',
          limits.queue_limit + ' may wait',
          () => openPanel('Queue and waiting', (inner) => {
            queuePanel(inner, payload);
          }),
          {testid: 'settings-row-queue', section: 'queue'}
        ));

        list.appendChild(summaryRow(
          'Cloud spend',
          spendText(),
          () => openPanel('Cloud spend', (inner) => {
            spendPanel(inner);
          }),
          {testid: 'settings-row-spend', section: 'cloud_spend'}
        ));

        list.appendChild(summaryRow(
          'Folders',
          foldersText(payload),
          () => openPanel('Folders', (inner) => {
            foldersPanel(inner, payload);
          }),
          {testid: 'settings-row-folders', section: 'folders'}
        ));

        const hosts = runtime.import_allow_hosts || [];
        list.appendChild(summaryRow(
          'Import hosts',
          hosts.length ? hosts.join(', ') : 'None',
          () => openPanel('Import hosts', (inner) => {
            importPanel(inner, payload);
          }),
          {testid: 'settings-row-import', section: 'import_hosts'}
        ));

        list.appendChild(summaryRow(
          'Models',
          modelsText(payload),
          () => openPanel('Models', (inner) => {
            modelsPanel(inner, payload);
          }),
          {testid: 'settings-row-models'}
        ));

        list.appendChild(summaryRow(
          'Thumbnails',
          thumbnailsText(),
          () => openPanel('Thumbnails', (inner) => {
            thumbnailsPanel(inner, payload);
          }),
          {testid: 'settings-row-thumbnails', section: 'thumbnails'}
        ));

        const logs = (payload && payload.logs) || {};
        list.appendChild(summaryRow(
          'Error log',
          StudioMac.fmt.bytes(logs.size_bytes),
          () => openPanel('Error log', (inner) => {
            logPanel(inner, payload);
          }),
          {testid: 'settings-row-logs'}
        ));

        /* The refusals: when a cloud service declined a job, which one,
           and the short code it gave. Never the prompt. */
        list.appendChild(summaryRow(
          'Refusals',
          'When a cloud service said no',
          () => openPanel('Refusals', (inner, sheet) => {
            refusalsPanel(inner, payload, sheet);
          }),
          {testid: 'settings-row-refusals'}
        ));

        list.appendChild(summaryRow(
          'Settings file',
          runtime.env_path || '—',
          () => openPanel('Settings file', (inner) => {
            filePanel(inner, payload);
          }),
          {testid: 'settings-row-file'}
        ));

        /* The way out of it all: it waits here, folded away with the
           rest of Advanced, because it cannot be taken back. */
        list.appendChild(summaryRow(
          'Delete everything',
          'Deletes every gallery picture',
          () => openPanel('Delete everything', (inner) => {
            deletePanel(inner, payload);
          }),
          {testid: 'settings-row-delete', danger: true}
        ));
      }

      /* The latest refusals, newest first, and the button that opens
         the whole file on the Mac itself. */
      /* What a refusal code means, in plain words. The code itself is
         shown too, small, for looking it up. */
      function refusalMeaning(code) {
        const text = String(code || '').toLowerCase();
        if (/moderat|content|policy|safety|n[s]fw|unsafe|block|filter|sensitive/.test(text)) {
          return 'Turned down by the service\'s content rules';
        }
        if (/quota|rate|billing|credit|limit|balance/.test(text)) {
          return 'Out of credit, or too many requests';
        }
        if (/auth|key|permission|forbidden/.test(text)) {
          return 'The key was not accepted';
        }
        return 'The service declined the job';
      }

      async function refusalsPanel(host, payload, sheet) {
        const status = ui.el('p', 'settings-note', 'Loading…');
        status.setAttribute('role', 'status');
        host.appendChild(status);
        const listEl = ui.el('div', 'stack');
        listEl.setAttribute('data-testid', 'settings-refusals-list');
        host.appendChild(listEl);
        const names = {};
        ((payload && payload.connectors) || []).forEach((spec) => {
          names[spec.id] = spec.label || spec.id;
        });
        try {
          const answer = await StudioMac.api.get('/api/settings/refusal-log/recent');
          const items = (answer && answer.refusals) || [];
          status.textContent = items.length
            ? 'The latest ' + items.length + ', newest first. Tap one to open its job.'
            : 'No cloud service has said no yet.';
          items.forEach((item) => {
            const when = new Date(item.at);
            const time = isNaN(when.getTime()) ? item.at : when.toLocaleString([], {
              weekday: 'short', month: 'short', day: 'numeric',
              hour: 'numeric', minute: '2-digit'
            });
            const card = ui.button('settings-refusal', '', () => {
              if (sheet && typeof sheet.close === 'function') sheet.close();
              if (StudioMac.jobDetail && typeof StudioMac.jobDetail.open === 'function') {
                StudioMac.jobDetail.open(item.job_id);
              }
            });
            card.textContent = '';
            card.setAttribute('data-testid', 'settings-refusal');
            card.appendChild(ui.el('div', 'settings-refusal-title',
              (names[item.provider] || item.provider) + ' · ' + time));
            card.appendChild(ui.el('div', 'settings-refusal-meaning', refusalMeaning(item.code)));
            card.appendChild(ui.el('div', 'settings-refusal-code', 'Code: ' + item.code));
            listEl.appendChild(card);
          });
        } catch (err) {
          status.textContent = StudioMac.api.messageOf(err);
        }
        const openRow = ui.el('div', 'row');
        const openButton = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Open the file on the Mac', openRefusalLog);
        openButton.setAttribute('data-testid', 'settings-refusal-log-open');
        openRow.appendChild(openButton);
        host.appendChild(openRow);
      }

      /* The refusal log, opened in the editor of the system. The answer
         says whether it was opened; the file itself is never sent
         anywhere, and its path is never shown. */
      async function openRefusalLog() {
        setStatus('Opening the refusal log…');
        try {
          await StudioMac.api.post('/api/settings/refusal-log/open', {});
          setStatus('The refusal log was opened.');
        } catch (err) {
          setStatus(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* Where the pictures of the picture service are written, in one
         line. */
      function foldersText(payload) {
        const runtime = (payload && payload.runtime) || {};
        const comfy = (payload && payload.comfy) || {};
        if (comfy.is_remote) return 'On the picture service machine';
        return runtime.comfy_output_root || '—';
      }

      /* The models of this Mac, in one line. */
      function modelsText(payload) {
        const published = Array.isArray(payload.models) ? payload.models : [];
        if (!published.length) return 'Nothing reported';
        const here = published.filter((entry) => entry && entry.present === true).length;
        return here + ' of ' + published.length + ' installed';
      }

      /* The sweep of the pictures, in one line. */
      function thumbnailsText() {
        const sweep = model.thumbnails || {running: false, done: 0, total: 0};
        if (sweep.running) return 'Making ' + sweep.done + ' of ' + sweep.total;
        if (sweep.total) return sweep.done + ' of ' + sweep.total + ' made';
        return 'Not started';
      }

      /* The money this Mac may spend on the cloud, in one line. */
      function spendText() {
        if (!model.spend) return 'Not known';
        const providers = paidEnabledProviders();
        if (!providers.length) return 'No paid service is on';
        return providers.map((provider) =>
          'Most per video ' + provider.label + ' $' + provider.jobDisplay).join(' · ');
      }

      /* A number of dollars, as the screen shows it. */
      function money(value) {
        const amount = Number(value || 0);
        return '$' + (isFinite(amount) ? amount.toFixed(2) : '0.00');
      }

      function ticksFromDollars(value) {
        const text = String(value || '').trim();
        if (!/^\d+(\.\d{0,10})?$/.test(text)) return null;
        const parts = text.split('.');
        const whole = Number(parts[0]);
        const fraction = Number((parts[1] || '').padEnd(10, '0'));
        const ticks = whole * 10000000000 + fraction;
        return Number.isSafeInteger(ticks) ? ticks : null;
      }

      function capDisplay(mapping, provider, fallback) {
        const value = mapping && mapping[provider];
        return typeof value === 'string' && value ? value : fallback;
      }

      /* Every service that has a price, and that therefore has a cap of
         one job and a cap of a month. The caps are the list: a service
         that is not in it costs nothing and needs no limit. */
      function pricedProviders() {
        const services = (model.body && Array.isArray(model.body.services))
          ? model.body.services : [];
        const jobCaps = (model.spend && model.spend.provider_job_cap_ticks) || {};
        const monthCaps = (model.spend && model.spend.provider_month_cap_ticks) || {};
        const jobDisplays = (model.spend && model.spend.provider_job_cap_display) || {};
        const monthDisplays = (model.spend && model.spend.provider_month_cap_display) || {};
        return services.filter((service) => service &&
          (Object.prototype.hasOwnProperty.call(jobCaps, service.id) ||
            Object.prototype.hasOwnProperty.call(monthCaps, service.id))).map((service) => ({
          id: service.id,
          label: service.label || service.id,
          enabled: service.enabled === true,
          jobDisplay: capDisplay(jobDisplays, service.id, '0.00'),
          monthDisplay: capDisplay(monthDisplays, service.id, '0.00')
        }));
      }

      /* The paid services that are on right now, for the one-line
         summary. */
      function paidEnabledProviders() {
        return pricedProviders().filter((provider) => provider.enabled);
      }

      /* The cloud spend: the most one clip may cost, and what the cloud
         has cost this month. */
      function spendPanel(host) {
        const group = ui.el('div', 'settings-group');
        group.appendChild(ui.el('div', 'settings-group-title', 'Cloud spend'));
        const note = ui.el('p', 'settings-note');
        note.textContent = 'Per-video, per-service monthly, and all-provider monthly caps are reserved before anything is sent.';
        group.appendChild(note);
        pricedProviders().forEach((provider) => {
          const videoTestid = provider.id === 'xai_grok'
            ? 'settings-spend-max-video'
            : 'settings-spend-max-video-' + provider.id;
          group.appendChild(textRow('Most per video — ' + provider.label + ' ($)',
            provider.jobDisplay, videoTestid, (wanted) => {
            const ticks = ticksFromDollars(wanted);
            if (ticks === null || ticks > 1000000000000) {
              setStatus('The limit is between $0.00 and $100.00.');
              return;
            }
            const caps = Object.assign({}, model.spend.provider_job_cap_ticks || {});
            caps[provider.id] = ticks;
            StudioMac.api.patch('/api/spend', {provider_job_cap_ticks: caps}).then((answer) => {
              if (model.stopped) return;
              model.spend = answer || model.spend;
              setStatus('The ' + provider.label + ' per-video limit is now $' +
                capDisplay(model.spend.provider_job_cap_display, provider.id, '0.00') + '.');
              paint();
            }, (err) => {
              setStatus(StudioMac.api.messageOf(err));
            });
          }));
          const monthTestid = provider.id === 'xai_grok'
            ? 'settings-spend-provider-month'
            : 'settings-spend-provider-month-' + provider.id;
          group.appendChild(textRow('Most per month — ' + provider.label + ' ($)',
            provider.monthDisplay, monthTestid, (wanted) => {
            const ticks = ticksFromDollars(wanted);
            if (ticks === null || ticks > 1000000000000) {
              setStatus('The limit is between $0.00 and $100.00.');
              return;
            }
            const caps = Object.assign({}, model.spend.provider_month_cap_ticks || {});
            caps[provider.id] = ticks;
            StudioMac.api.patch('/api/spend', {provider_month_cap_ticks: caps}).then((answer) => {
              if (model.stopped) return;
              model.spend = answer || model.spend;
              setStatus('The ' + provider.label + ' monthly cap is now $' +
                capDisplay(model.spend.provider_month_cap_display, provider.id, '0.00') + '.');
              paint();
            }, (err) => setStatus(StudioMac.api.messageOf(err)));
          }));
        });
        const globalDisplay = model.spend && model.spend.global_month_cap_display
          ? model.spend.global_month_cap_display : '10.00';
        group.appendChild(textRow('Global monthly cap ($)', globalDisplay,
          'settings-spend-global-month', (wanted) => {
            const ticks = ticksFromDollars(wanted);
            if (ticks === null || ticks > 1000000000000) {
              setStatus('The limit is between $0.00 and $100.00.');
              return;
            }
            StudioMac.api.patch('/api/spend', {global_month_cap_ticks: ticks}).then((answer) => {
              if (model.stopped) return;
              model.spend = answer || model.spend;
              setStatus('The global monthly cap is now $' +
                model.spend.global_month_cap_display + '.');
              paint();
            }, (err) => setStatus(StudioMac.api.messageOf(err)));
          }));
        const spent = ui.el('p', 'settings-note');
        spent.setAttribute('data-testid', 'settings-spend-month');
        const total = model.spend ? model.spend.month_total_display : '0.00';
        spent.textContent = 'The cloud has cost $' + total + ' this month.';
        group.appendChild(spent);
        host.appendChild(group);
      }

      /* The queue and the patience. */
      function queuePanel(host, payload) {        const runtime = (payload && payload.runtime) || {};
        const limits = runtime.limits || {};

        const limitsGroup = ui.el('div', 'settings-group');
        limitsGroup.appendChild(ui.el('div', 'settings-group-title', 'Queue and waiting'));
        limitsGroup.appendChild(textRow('Pictures that may wait', limits.queue_limit,
          'settings-queue-limit', (wanted) => {
            const value = parseInt(wanted, 10);
            if (!value || value < 1 || value > 30) {
              setStatus('The queue holds between 1 and 30 pictures.');
              return;
            }
            saveRuntime({limits: {queue_limit: value}});
          }, {type: 'number'}));
        host.appendChild(limitsGroup);
      }

      /* The thumbnails of the libraries: one row that fills them all. */
      function thumbnailsPanel(host, payload) {
        const thumbsGroup = ui.el('div', 'settings-group');
        thumbsGroup.appendChild(ui.el('div', 'settings-group-title', 'Thumbnails'));
        const thumbsLine = ui.el('p', 'settings-note');
        thumbsLine.setAttribute('role', 'status');
        thumbsLine.setAttribute('data-testid', 'settings-thumbnails-state');
        thumbsGroup.appendChild(thumbsLine);
        const thumbsRow = ui.el('div', 'row');
        const populate = ui.button('ds-btn ds-btn--secondary ds-btn--sm',
          'Populate thumbnails', () => startThumbnails(), {icon: 'image'});
        populate.setAttribute('data-testid', 'settings-thumbnails-start');
        thumbsRow.appendChild(populate);
        const stopThumbs = ui.button('ds-btn ds-btn--ghost ds-btn--sm',
          'Stop', () => stopThumbnails(), {icon: 'close'});
        stopThumbs.setAttribute('data-testid', 'settings-thumbnails-stop');
        thumbsRow.appendChild(stopThumbs);
        thumbsGroup.appendChild(thumbsRow);
        host.appendChild(thumbsGroup);
        model.thumbnailsLine = thumbsLine;
        model.thumbnailsStart = populate;
        model.thumbnailsStop = stopThumbs;
        paintThumbnails();
      }

      /* The Comfy paths. A ComfyUI on another machine keeps its own
         folders: there is nothing here to point at, and the models
         are installed on that machine. */
      function foldersPanel(host, payload) {
        const runtime = (payload && payload.runtime) || {};
        const comfy = (payload && payload.comfy) || {};
        const comfyGroup = ui.el('div', 'settings-group');
        comfyGroup.appendChild(ui.el('div', 'settings-group-title', 'Picture service folders'));
        if (comfy.is_remote) {
          comfyGroup.appendChild(ui.el('div', 'field-hint',
            'Install on the ComfyUI machine: the models, the LoRAs and the folder of finished pictures live there.'));
        } else {
          comfyGroup.appendChild(textRow('Where the pictures are written', runtime.comfy_output_root,
            'settings-comfy-output', (wanted) => {
              saveRuntime({comfy: {output_root: wanted.trim()}});
            }));
          comfyGroup.appendChild(textRow('The folder of this studio', runtime.comfy_owned_output_root,
            'settings-comfy-owned-output', (wanted) => {
              saveRuntime({comfy: {owned_output_root: wanted.trim()}});
            }));
          comfyGroup.appendChild(textRow('Where the models are kept', runtime.comfy_models_root,
            'settings-comfy-models', (wanted) => {
              saveRuntime({comfy: {models_root: wanted.trim()}});
            }));
          comfyGroup.appendChild(ui.el('div', 'field-hint',
            'Your own LoRAs are kept here, under loras/studio-mac/, so that the picture service reads them like any other LoRA.'));
        }
        host.appendChild(comfyGroup);
      }

      /* The hosts a picture may be fetched from. */
      function importPanel(host, payload) {
        const runtime = (payload && payload.runtime) || {};
        const importGroup = ui.el('div', 'settings-group');
        importGroup.appendChild(ui.el('div', 'settings-group-title', 'Picture import'));
        importGroup.appendChild(textRow('Hosts allowed', (runtime.import_allow_hosts || []).join(', '),
          'settings-import-hosts', (wanted) => {
            const hosts = wanted.split(',').map((host) => host.trim()).filter((host) => host);
            saveRuntime({import_allow_hosts: hosts});
          }));
        host.appendChild(importGroup);
      }

      /* The models this Mac holds, family by family. */
      function modelsPanel(host, payload) {
        const comfy = (payload && payload.comfy) || {};
        const modelsGroup = ui.el('div', 'settings-group');
        modelsGroup.appendChild(ui.el('div', 'settings-group-title', 'Models'));
        const published = Array.isArray(payload.models) ? payload.models : [];
        /* The families keep the order they come in, and every family is
           a group of its own. */
        const familyNames = [];
        const byFamily = new Map();
        published.forEach((entry) => {
          if (!entry) return;
          const name = String(entry.family_label || entry.name || entry.id || 'Models');
          if (!byFamily.has(name)) {
            byFamily.set(name, []);
            familyNames.push(name);
          }
          byFamily.get(name).push(entry);
        });
        familyNames.forEach((name) => {
          const entries = byFamily.get(name);
          const missing = entries.filter((entry) => entry.present !== true);
          const unknown = entries.filter((entry) => entry.present === null ||
            entry.present === undefined);
          modelsGroup.appendChild(ui.el('div', 'settings-group-title', name));
          const list = ui.el('div', 'definition-list');
          let status;
          if (!missing.length) {
            status = ui.statusBadge('Installed', 'ok');
          } else if (unknown.length) {
            status = ui.statusBadge('Unknown', 'warn');
          } else {
            status = ui.statusBadge('Missing: ' + missing.length + ' file' +
              (missing.length === 1 ? '' : 's'), 'error');
          }
          row(list, 'Status', status);
          missing.forEach((entry) => {
            const line = ui.el('div', 'definition-row');
            line.appendChild(ui.el('span', 'definition-term', String(entry.name || 'Model')));
            const cell = ui.el('span', 'definition-value');
            cell.appendChild(ui.el('span', 'field-hint', StudioMac.fmt.bytes(entry.size_bytes)));
            const source = String(entry.source || '');
            if (source) {
              const link = ui.el('a', '', 'source');
              link.href = source;
              link.setAttribute('rel', 'noreferrer noopener');
              link.setAttribute('target', '_blank');
              cell.appendChild(ui.el('span', 'field-hint', ' '));
              cell.appendChild(link);
            }
            /* The checksum of the file, so that the one on the ComfyUI
               machine may be checked against it. */
            const sha = String(entry.sha256 || '');
            if (sha) {
              cell.appendChild(ui.el('span', 'field-hint', ' '));
              cell.appendChild(ui.el('span', 'field-hint', 'sha256 ' + sha.slice(0, 12)));
            }
            line.appendChild(cell);
            list.appendChild(line);
          });
          /* Where the files are put. A ComfyUI on this Mac takes them
             here; a ComfyUI on another machine takes them there. */
          if (missing.length) {
            row(list, 'Where', comfy.is_remote
              ? 'Install on the ComfyUI machine'
              : 'Download the files to this Mac');
          }
          modelsGroup.appendChild(list);
        });
        if (!published.length) {
          const list = ui.el('div', 'definition-list');
          row(list, 'Models', 'Nothing reported');
          modelsGroup.appendChild(list);
        }
        /* The families that are known but not on this Mac yet: they are
           placeholders, and they say why they are not here. They wait
           under one small disclosure: one line each. */
        const known = Array.isArray(payload.families) ? payload.families : [];
        const notHere = known.filter((entry) => entry && entry.installed === false);
        if (notHere.length) {
          const moreModels = ui.el('details', 'step step--quiet');
          moreModels.setAttribute('data-testid', 'settings-models-more');
          moreModels.appendChild(ui.el('summary', '', 'More models (not installed)'));
          const moreBody = ui.el('div', 'step-body');
          moreModels.appendChild(moreBody);
          const list = ui.el('div', 'definition-list');
          notHere.forEach((entry) => {
            const line = ui.el('div', 'field-hint');
            line.appendChild(ui.el('span', 'definition-term', String(entry.label || entry.id)));
            line.appendChild(ui.el('span', '', ' — ' +
              (entry.note ? String(entry.note) : 'Not installed')));
            list.appendChild(line);
          });
          moreBody.appendChild(list);
          modelsGroup.appendChild(moreModels);
        }
        host.appendChild(modelsGroup);
      }

      /* The error log. */
      function logPanel(host, payload) {
        const logs = (payload && payload.logs) || {};
        const logGroup = ui.el('div', 'settings-group');
        logGroup.appendChild(ui.el('div', 'settings-group-title', 'Error log'));
        const logList = ui.el('div', 'definition-list');
        row(logList, 'File', logs.path);
        row(logList, 'Size', StudioMac.fmt.bytes(logs.size_bytes));
        logGroup.appendChild(logList);
        const logRow = ui.el('div', 'row');
        const download = ui.el('a', 'ds-btn ds-btn--secondary ds-btn--sm');
        download.href = '/api/settings/logs/download';
        download.setAttribute('download', '');
        download.setAttribute('data-testid', 'settings-logs-download');
        download.appendChild(ui.icon('download', {size: 'sm'}));
        download.appendChild(ui.el('span', 'btn-label', 'Download'));
        logRow.appendChild(download);
        const clear = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Clear', async () => {
          try {
            const answer = await StudioMac.api.post('/api/settings/logs/clear', {});
            setStatus('The log was cleared (' + StudioMac.fmt.bytes(answer.size_bytes) + ').');
            await load();
          } catch (err) {
            setStatus(StudioMac.api.messageOf(err));
          }
        });
        clear.setAttribute('data-testid', 'settings-logs-clear');
        logRow.appendChild(clear);
        logGroup.appendChild(logRow);
        host.appendChild(logGroup);
      }

      /* The file the settings live in. */
      function filePanel(host, payload) {
        const runtime = (payload && payload.runtime) || {};
        const fileGroup = ui.el('div', 'settings-group');
        fileGroup.appendChild(ui.el('div', 'settings-group-title', 'The settings file'));
        const fileList = ui.el('div', 'definition-list');
        row(fileList, 'File', runtime.env_path);
        fileGroup.appendChild(fileList);
        const fileRow = ui.el('div', 'row');
        const copy = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Copy path', async () => {
          const copied = await ui.copyText(runtime.env_path || '');
          setStatus(copied ? 'The path was copied.' : 'The path could not be copied.');
        });
        copy.setAttribute('data-testid', 'settings-copy-path');
        fileRow.appendChild(copy);
        fileGroup.appendChild(fileRow);
        host.appendChild(fileGroup);
      }

      /* ---- This machine ---- */

      /* The memory of the machine, in words. */
      function machineMemory(machine) {
        if (!machine.memory_gb) return 'Not known';
        const size = Math.round(machine.memory_gb) + ' GB';
        return machine.unified ? size + ', shared with the graphics' : size;
      }

      /* The card of the machine, in words. */
      function machineGraphics(machine) {
        const name = machine.gpu_name || '';
        if (machine.gpu_kind === 'apple') return name || 'An Apple GPU';
        if (machine.gpu_kind === 'nvidia') {
          const vram = machine.vram_gb
            ? ', ' + Math.round(machine.vram_gb) + ' GB of its own'
            : '';
          return (name || 'An NVIDIA card') + vram;
        }
        return name || 'Not known';
      }

      /* The room left on the volume that keeps the models. */
      function machineDisk(machine, remote) {
        if (remote) return 'Not known from here';
        if (typeof machine.disk_free_bytes !== 'number') return 'Not known';
        return StudioMac.fmt.bytes(machine.disk_free_bytes);
      }

      /* The state of one size of a family: here, partly here, or not. */
      function tierState(tier) {
        const files = Array.isArray(tier.files) ? tier.files : [];
        if (!files.length) return 'Not known';
        if (tier.complete) return 'All the files are here';
        if (tier.partial) return 'Some of the files are here';
        const unknown = files.some((file) =>
          !file || file.present === null || file.present === undefined);
        return unknown ? 'Not known' : 'Not here';
      }

      /* The files of one size of a family, and whether they are there. */
      function tierFileList(tier) {
        const list = ui.el('div', 'definition-list');
        const files = Array.isArray(tier.files) ? tier.files : [];
        files.forEach((file) => {
          if (!file) return;
          const line = ui.el('div', 'definition-row');
          line.appendChild(ui.el('span', 'definition-term',
            String(file.name || '')));
          const cell = ui.el('span', 'definition-value');
          let state = 'Not known';
          if (file.present === true) state = 'Here';
          else if (file.present === false) state = 'Not here';
          cell.appendChild(ui.el('span', 'field-hint', state));
          if (file.size_bytes) {
            cell.appendChild(ui.el('span', 'field-hint',
              ' ' + StudioMac.fmt.bytes(file.size_bytes)));
          }
          line.appendChild(cell);
          list.appendChild(line);
        });
        return list;
      }

      /* One family: the sizes it knows, the files that are there, and
         the size this machine should use. Every name comes from the
         Mac itself. */
      function buildFamilyBlock(family) {
        const block = ui.el('div', 'stack');
        block.style.display = 'flex';
        block.style.flexDirection = 'column';
        block.style.gap = 'var(--studio-space-2)';
        block.appendChild(ui.el('div', 'settings-group-title',
          String(family.label || family.id || '')));
        const list = ui.el('div', 'definition-list');
        row(list, 'Size of the files here', family.installed_size || 'Not known');
        const wanted = String(family.recommended_size || '');
        row(list, 'Size for this machine',
          wanted || 'No size of this family fits this machine');
        if (wanted && family.recommended_approx_gb) {
          row(list, 'Room the files take',
            'about ' + family.recommended_approx_gb + ' GB');
        }
        block.appendChild(list);
        /* The size this machine wants is never shown as the size that
           is here: the two are told apart in words as well. */
        if (wanted && !family.recommended_files_known) {
          block.appendChild(ui.el('span', 'field-hint',
            'The names of the files of that size are not known yet.'));
        }
        if (wanted && family.recommended_installed) {
          block.appendChild(ui.el('span', 'field-hint',
            'The files of that size are on the picture service.'));
        }
        const tiers = Array.isArray(family.tiers) ? family.tiers : [];
        tiers.forEach((tier) => {
          if (!tier) return;
          const title = ui.el('div', 'field-hint');
          title.appendChild(ui.el('span', '', String(tier.label || tier.size || '')));
          title.appendChild(ui.el('span', 'field-hint', ' — ' + tierState(tier)));
          block.appendChild(title);
          block.appendChild(tierFileList(tier));
        });
        return block;
      }

      /* A small row of its own: what this machine is, and what it may
         run. The operator rarely wants it, and it must be there when
         they do. */
      function buildMachineRow(payload) {
        const machine = payload.machine || null;
        const node = ui.el('details', 'card settings-group-card');
        node.setAttribute('data-testid', 'settings-machine');
        const summary = ui.el('summary', 'settings-summary');
        summary.appendChild(ui.el('span', 'settings-summary-title', 'This machine'));
        node.appendChild(summary);

        const host = ui.el('div', 'settings-group-body');
        const list = ui.el('div', 'stack');
        list.style.display = 'flex';
        list.style.flexDirection = 'column';
        list.style.gap = 'var(--studio-space-2)';

        if (!machine) {
          list.appendChild(ui.el('span', 'field-hint',
            'This machine could not be read.'));
        } else {
          const remote = Boolean(payload.comfy && payload.comfy.is_remote);
          row(list, 'Chip', machine.chip || 'Not known');
          row(list, remote ? 'Memory of the picture service' : 'Memory',
            machineMemory(machine));
          if (!machine.disk_is_local || machine.gpu_kind !== 'apple') {
            row(list, 'Graphics', machineGraphics(machine));
          }
          row(list, 'Free disk on the models volume', machineDisk(machine, remote));
          row(list, 'ComfyUI version', machine.comfy_version || 'Not reported');
          row(list, 'Recommended', machine.recommendation || '—');
          if (remote) {
            list.appendChild(ui.el('span', 'field-hint',
              'Install on the ComfyUI machine: the model files are there.'));
          }
          (machine.notes || []).forEach((note) => {
            list.appendChild(ui.el('span', 'field-hint', note));
          });
          /* The families: the files that are here, the size they are,
             and the size this machine should use. */
          const families = Array.isArray(machine.families) ? machine.families : [];
          if (families.length) {
            list.appendChild(ui.el('div', 'settings-group-title', 'Model families'));
            families.forEach((family) => {
              if (!family) return;
              list.appendChild(buildFamilyBlock(family));
            });
          }
        }
        list.appendChild(
          ui.guideButton('choose-your-model', 'Which model files fit this machine'));
        host.appendChild(list);
        node.appendChild(host);
        return node;
      }

      /* The row at the very bottom of the Settings screen. */
      function buildAboutRow() {
        const node = ui.el('button', 'settings-about');
        node.type = 'button';
        node.setAttribute('data-testid', 'settings-about');
        node.appendChild(ui.el('span', 'settings-about-title', 'About Vollen Studio ›'));
        node.appendChild(ui.el('span', 'settings-about-credit', 'Vollen Studio · powered by Vollen Data'));
        node.addEventListener('click', () => openAboutSheet());
        return node;
      }

      function buildAdminRow() {
        const node = ui.el('button', 'settings-about');
        node.type = 'button';
        node.setAttribute('data-testid', 'settings-admin');
        node.appendChild(ui.el('span', 'settings-about-title', 'Admin ›'));
        node.appendChild(ui.el('span', 'settings-about-credit', 'Edit the words Studio sends to its models'));
        node.addEventListener('click', () => StudioMac.router.go('#admin'));
        return node;
      }

      /* The Admin row is here only when this Mac has the Admin screen. */
      function adminRow() {
        if (!state.allowsScreen('admin')) return null;
        return buildAdminRow();
      }

      /* ---- the Agent panel ---- */

      /* The controller of this screen: what the Agent panel talks to.

         Settings are never changed on the agent's say-so. It proposes a
         change, and the operator applies it with a tap. It may open a
         section and point at it, and it never puts anything into a
         field. */

      /* The providers the Advisor, Describe and the Agent may use: the
         Mac names them, and they are read once for this screen. */
      let advisorOptionsPromise = null;

      function advisorOptions() {
        if (!ui.advisor || typeof ui.advisor.options !== 'function') {
          return Promise.resolve(null);
        }
        if (!advisorOptionsPromise) {
          advisorOptionsPromise = ui.advisor.options().then((options) => {
            if (!model.stopped) model.advisorOptions = options || null;
            return model.advisorOptions;
          }, () => {
            advisorOptionsPromise = null;
            return null;
          });
        }
        return advisorOptionsPromise;
      }

      /* The settings the Agent panel may propose, one by one: the name
         it uses, the row it belongs to, the label it is shown with, and
         the value and the choices of now.

         The choices come from the same place the sheet of that row
         builds its own: the Mac publishes the services, the engines and
         the sizes, and this screen names none of them. A part that has
         no list of choices is left out. */
      function agentControls() {
        const payload = model.body || {};
        const preferences = model.preferences || {};
        const defaults = preferences.defaults || {};
        const video = preferences.video_defaults || {};
        const list = [];

        /* The look of the device: the three the Appearance row offers. */
        list.push({
          name: 'theme',
          section: 'appearance',
          label: 'Theme',
          kind: 'choice',
          value: state.storedTheme() || 'auto',
          choices: [
            {id: 'auto', label: 'Auto'},
            {id: 'light', label: 'Light'},
            {id: 'dark', label: 'Dark'}
          ]
        });

        /* Where a new picture runs: this Mac, or a cloud service that
           has its key. The list holds the services this Mac publishes:
           there is no "This Mac" when this Mac has no ComfyUI of its
           own, and the picture then starts on the first service that is
           there.

           A Mac without the screen that makes new pictures has no
           picture default to change. */
        if (state.allowsScreen('create')) {
          const pictureServices = cloudServices(payload).filter(serviceUsable);
          const pictureChoices = [];
          if (localComfyOf(payload)) {
            pictureChoices.push({id: 'local_comfy', label: 'This Mac'});
          }
          pictureServices.forEach((spec) => {
            pictureChoices.push({id: spec.id, label: spec.label || spec.id});
          });
          list.push({
            name: 'picture_service',
            section: 'picture_defaults',
            label: 'Picture service',
            kind: 'choice',
            value: defaults.connector ? String(defaults.connector)
              : (pictureChoices[0] ? pictureChoices[0].id : ''),
            choices: pictureChoices
          });

          /* The engine that draws a new picture: the ones the sheet of the
             row offers. */
          const inCloud = !!pickedServiceOf(payload, defaults.connector);
          const pictureEngines = (inCloud
            ? enginesOf(payload, defaults.connector)
            : enginesOf(payload)
          ).filter((engine) => engine && !isDefaultEngine(engine) && !engine.unavailable_reason);
          if (pictureEngines.length) {
            list.push({
              name: 'picture_quality',
              section: 'picture_defaults',
              label: 'Picture quality',
              kind: 'choice',
              value: defaults.engine ? String(defaults.engine) : '',
              choices: pictureEngines.map((engine) => ({
                id: engine.id, label: engine.label || engine.id
              }))
            });
          }

          /* The shape of a new picture: the shapes the engine publishes. */
          const pictureEngine = engineOf(payload, defaults.engine, defaults.connector);
          const shapes = sizeShapesOf(pictureEngine);
          if (shapes.length) {
            list.push({
              name: 'picture_size',
              section: 'picture_defaults',
              label: 'Picture size',
              kind: 'choice',
              value: ui.sizeValueOf(defaults).shape,
              choices: shapes.map((shape) => ({
                id: shape, label: shapeLabelOf(pictureEngine, shape)
              }))
            });
          }
        }

        /* The service that makes a new clip. A Mac without the screen
           that makes clips has no video default to change. */
        if (state.allowsScreen('animate')) {
          const clipServices = videoServices(payload).filter(serviceUsable);
          if (clipServices.length) {
            list.push({
              name: 'video_service',
              section: 'video_defaults',
              label: 'Video service',
              kind: 'choice',
              value: video.connector ? String(video.connector) : '',
              choices: clipServices.map((spec) => ({
                id: spec.id, label: spec.label || spec.id
              }))
            });
          }

          /* The model that makes a new clip, and the length and the
             resolution it publishes. */
          const mode = video.mode === 'i2v' ? 'i2v' : 't2v';
          const clipEngines = videoEngines(payload, video.connector, mode);
          if (clipEngines.length) {
            list.push({
              name: 'video_quality',
              section: 'video_defaults',
              label: 'Video quality',
              kind: 'choice',
              value: video.engine ? String(video.engine) : '',
              choices: clipEngines.map((engine) => ({
                id: engine.id, label: engine.label || engine.id
              }))
            });
          }
          const parts = videoPartsOf(payload, video.connector, mode, video.engine, video.quality);
          if (parts.lengths.length) {
            list.push({
              name: 'video_duration',
              section: 'video_defaults',
              label: 'Video length',
              kind: 'choice',
              value: video.duration ? String(video.duration) : '',
              choices: parts.lengths.map((seconds) => ({
                id: String(seconds), label: seconds + ' s'
              }))
            });
          }
          if (parts.resolutions.length) {
            list.push({
              name: 'video_resolution',
              section: 'video_defaults',
              label: 'Video resolution',
              kind: 'choice',
              value: video.resolution ? String(video.resolution) : '',
              choices: parts.resolutions.map((name) => ({id: name, label: name}))
            });
          }
        }

        /* The provider and the model of the Advisor and of Describe: the
           lists their cards show. */
        const options = model.advisorOptions || {};
        /* The Advisor's own On switch, proposed like any other setting. */
        list.push({
          name: 'advisor_enabled',
          section: 'advisor',
          label: 'Advisor on',
          kind: 'toggle',
          value: advisorOf(preferences).enabled === true
        });
        ['advisor', 'describe'].forEach((lane) => {
          const values = lane === 'advisor' ? advisorOf(preferences) : describeOf(preferences);
          const inEffect = (options.in_effect && options.in_effect[lane]) || {};
          const provider = inEffect.provider || values.provider;
          const modelId = inEffect.model || values.model;
          const providers = (options.providers || []).filter((item) => item && item.available && !item.agent_only);
          if (providers.length) {
            list.push({
              name: lane + '_provider',
              section: lane,
              label: (lane === 'advisor' ? 'Advisor' : 'Describe') + ' provider',
              kind: 'choice',
              value: provider ? String(provider) : '',
              choices: providers.map((item) => ({
                id: item.id,
                label: item.label + (item.note ? ' ' + item.note : '')
              }))
            });
          }
          const chosen = (options.providers || []).filter(
            (item) => item && item.id === provider)[0];
          const models = (chosen && Array.isArray(chosen.models)) ? chosen.models : [];
          if (models.length) {
            list.push({
              name: lane + '_model',
              section: lane,
              label: (lane === 'advisor' ? 'Advisor' : 'Describe') + ' model',
              kind: 'choice',
              value: modelId ? String(modelId) : '',
              choices: models.map((item) => ({id: item.id, label: item.label}))
            });
          }
        });

        /* The queue of the studio: how many pictures may wait. */
        const runtime = payload.runtime || {};
        const limits = runtime.limits || {};
        list.push({
          name: 'queue_limit',
          section: 'queue',
          label: 'Pictures that may wait',
          kind: 'number',
          value: Number(limits.queue_limit) || 0
        });

        /* The thumbnails of the libraries: the sweep the row starts. */
        list.push({
          name: 'thumbnails',
          section: 'thumbnails',
          label: 'Thumbnails',
          kind: 'toggle',
          value: false
        });

        /* The walkthrough and the first-run tutorial: they are started,
           not set. */
        list.push({
          name: 'start_express_setup',
          section: 'express_setup',
          label: 'Express setup',
          kind: 'toggle',
          value: false
        });
        list.push({
          name: 'start_tutorial',
          section: 'tutorial',
          label: 'First-run tutorial',
          kind: 'toggle',
          value: false
        });
        return list;
      }

      /* The shapes an engine makes, and the name of each of them: the
         list the size picker of the sheet offers. */
      function sizeShapesOf(engine) {
        const table = engine && engine.size_table;
        if (table && Array.isArray(table.shapes) && table.shapes.length) {
          return table.shapes.map((item) => item.id);
        }
        const rows = ui.engineSizes(engine) || [];
        const shapes = [];
        rows.forEach((item) => {
          if (item && item.shape && shapes.indexOf(item.shape) < 0) shapes.push(item.shape);
        });
        return shapes;
      }

      /* The name of one shape, as the picker of the sheet shows it. */
      function shapeLabelOf(engine, shape) {
        const table = engine && engine.size_table;
        const rows = (table && Array.isArray(table.shapes)) ? table.shapes : [];
        const found = rows.filter((item) => item && item.id === shape)[0];
        if (found && found.label) return found.label;
        return shape ? shape.charAt(0).toUpperCase() + shape.slice(1) : 'Square';
      }

      /* The size an engine publishes for one shape and one tier. */
      function publishedSizeOf(engine, shape, tier) {
        const rows = ui.engineSizes(engine) || [];
        return rows.filter((item) =>
          item && item.shape === shape && item.tier === tier)[0] || null;
      }

      /* The sections of this screen the Agent panel may point at: the
         rows it may open, with the title each one is shown with. */
      function agentSections() {
        const sections = [];
        const seen = {};
        /* The rows that hold a setting the agent may propose. */
        agentControls().forEach((control) => {
          const name = control.section;
          if (!name || seen[name]) return;
          const row = model.sections[name];
          if (!row) return;
          seen[name] = true;
          sections.push({name: name, label: row.label, kind: 'set'});
        });
        /* The rows that are only opened, and the key of each service. */
        Object.keys(model.sections).filter((name) => agentMayOpen(name)).forEach((name) => {
          if (seen[name]) return;
          seen[name] = true;
          /* A row the agent may draft into is a row of its own kind:
             the operator reviews a draft there and saves it by hand. */
          const kind = AGENT_SETTINGS.draft.indexOf(name) >= 0 ? 'draft' : 'open';
          const entry = {name: name, label: model.sections[name].label, kind: kind};
          /* A draft that is open is all the agent hears about it: the
             draft itself never leaves this screen. */
          if (kind === 'draft') entry.draft = Boolean(model.draftOpen);
          sections.push(entry);
        });
        return sections;
      }

      /* What this screen shows to the Agent panel: the sections it may
         open, and the settings it may propose. Never a key, an address,
         an amount or a path. */
      function readState() {
        const controls = {};
        agentControls().forEach((control) => {
          const entry = {
            label: control.label,
            kind: control.kind,
            value: control.value
          };
          if (control.choices) entry.choices = control.choices;
          controls[control.name] = entry;
        });
        return {
          route: '#settings',
          mode: null,
          modes: [],
          sections: agentSections(),
          controls: controls,
          inputs: {},
          missing: [],
          ready: false,
          summary: {service: '', engine: '', estimate: ''}
        };
      }

      /* Whether a value may be put into a control: one of its choices, a
         switch that is on or off, or a number the field of that row
         takes. */
      function agentValueAllowed(name, control, value) {
        if (control.kind === 'choice') {
          const choices = Array.isArray(control.choices) ? control.choices : [];
          return choices.some((choice) => choice.id === String(value));
        }
        if (control.kind === 'toggle') {
          return value === true || value === false;
        }
        if (control.kind === 'number') {
          if (value === undefined || value === null || value === '') return false;
          const number = Number(value);
          if (!isFinite(number)) return false;
          /* The queue holds between 1 and 30 pictures: the bounds of
             the field of the row. */
          if (name === 'queue_limit') return number >= 1 && number <= 30;
          return Math.round(number) === number;
        }
        return false;
      }

      /* The value of a control as it is shown: the word of its choice,
         or the value itself. */
      function agentShown(control, value) {
        if (control.kind === 'choice' && Array.isArray(control.choices)) {
          const found = control.choices.filter((choice) =>
            choice.id === String(value))[0];
          if (found) return found.label;
        }
        return value === undefined || value === null ? '' : String(value);
      }

      /* The proposal: what the change would be, and what it would
         change. Nothing is changed here. */
      async function propose(name, value) {
        const screen = readState();
        const key = String(name === undefined || name === null ? '' : name);
        if (AGENT_SETTINGS.set.indexOf(key) < 0) {
          return {ok: false, error: 'That setting is not one the agent may change.', state: screen};
        }
        const control = screen.controls[key];
        if (!control) {
          return {ok: false, error: 'That setting is not one the agent may change.', state: screen};
        }
        if (!agentValueAllowed(key, control, value)) {
          return {ok: false, error: 'That is not one of its choices.', state: screen};
        }
        return {
          ok: true,
          proposal: {
            name: key,
            label: control.label,
            from: agentShown(control, control.value),
            to: agentShown(control, value)
          },
          state: screen
        };
      }

      /* The change itself: the same call the sheet of that row makes,
         and then the screen is drawn again. */
      async function apply(name, value) {
        const screen = readState();
        const key = String(name === undefined || name === null ? '' : name);
        if (AGENT_SETTINGS.set.indexOf(key) < 0) {
          return {ok: false, error: 'That setting is not one the agent may change.', state: screen};
        }
        const control = screen.controls[key];
        if (!control) {
          return {ok: false, error: 'That setting is not one the agent may change.', state: screen};
        }
        if (!agentValueAllowed(key, control, value)) {
          return {ok: false, error: 'That is not one of its choices.', state: screen};
        }
        const saved = await agentSave(key, value);
        if (!saved) {
          return {ok: false, error: 'That could not be saved.', state: readState()};
        }
        paint();
        return {ok: true, state: readState()};
      }

      /* The save of one setting: the call the sheet of that row makes,
         with the same words. */
      async function agentSave(name, value) {
        const payload = model.body || {};
        const preferences = model.preferences || {};
        const defaults = preferences.defaults || {};
        const video = preferences.video_defaults || {};

        if (name === 'theme') {
          state.applyTheme(value === 'auto' ? null : String(value));
          setStatus('Saved.');
          if (panelSheet && typeof panelSheet.repaint === 'function') {
            panelSheet.repaint();
          }
          return true;
        }
        if (name === 'picture_service') {
          let wanted = null;
          if (String(value) === 'local_comfy') {
            /* This Mac is the ComfyUI of this Mac: the default names no
               service, and the engine of this Mac does the work. */
            wanted = {connector: null,
              engine: firstEngineOf(enginesOf(payload).filter((engine) => !isDefaultEngine(engine)))};
          } else {
            const service = pickedServiceOf(payload, String(value));
            if (!service) return false;
            wanted = {connector: service.id};
            const first = firstEngineOf(enginesOf(payload, service.id));
            if (first) wanted.engine = first;
          }
          if (!wanted.engine) delete wanted.engine;
          return Boolean(await savePreferences({defaults: wanted}));
        }
        if (name === 'picture_quality') {
          return Boolean(await savePreferences({defaults: {engine: String(value)}}));
        }
        if (name === 'picture_size') {
          const engine = engineOf(payload, defaults.engine, defaults.connector);
          const choice = ui.sizeValueOf(defaults);
          const published = publishedSizeOf(engine, String(value), choice.tier);
          const wanted = {
            mode: 'shape',
            shape: String(value),
            tier: choice.tier,
            width: published ? published.width : choice.width,
            height: published ? published.height : choice.height
          };
          return Boolean(await savePreferences({defaults: ui.sizeDefaultsOf(wanted)}));
        }
        if (name === 'video_service') {
          const mode = video.mode === 'i2v' ? 'i2v' : 't2v';
          const engines = videoEngines(payload, String(value), mode);
          const engineId = engines.length ? engines[0].id : null;
          const parts = videoPartsOf(payload, String(value), mode, engineId, '');
          const shape = videoShapeOf(parts, video.duration, video.resolution);
          return Boolean(await savePreferences({video_defaults: {
            connector: String(value),
            engine: engineId,
            quality: parts.model ? parts.model.id : null,
            duration: shape.duration,
            resolution: shape.resolution
          }}));
        }
        if (name === 'video_quality') {
          const mode = video.mode === 'i2v' ? 'i2v' : 't2v';
          const parts = videoPartsOf(payload, video.connector, mode, String(value), '');
          const shape = videoShapeOf(parts, video.duration, video.resolution);
          return Boolean(await savePreferences({video_defaults: {
            engine: String(value),
            quality: parts.model ? parts.model.id : null,
            duration: shape.duration,
            resolution: shape.resolution
          }}));
        }
        if (name === 'video_duration') {
          return Boolean(await savePreferences({video_defaults: {duration: Number(value)}}));
        }
        if (name === 'video_resolution') {
          return Boolean(await savePreferences({video_defaults: {resolution: String(value)}}));
        }
        if (name === 'advisor_enabled') {
          const values = advisorOf(model.preferences || {});
          values.enabled = value === true;
          return Boolean(await saveAdvisor(values));
        }
        if (name === 'advisor_provider' || name === 'advisor_model') {
          return agentSaveLane('advisor', name, value);
        }
        if (name === 'describe_provider' || name === 'describe_model') {
          return agentSaveLane('describe', name, value);
        }
        if (name === 'queue_limit') {
          return Boolean(await saveRuntime({limits: {queue_limit: Number(value)}}));
        }
        if (name === 'thumbnails') {
          if (value === true) {
            startThumbnails();
            return true;
          }
          await stopThumbnails();
          return true;
        }
        if (name === 'start_express_setup') {
          await rerunSetup();
          return true;
        }
        if (name === 'start_tutorial') {
          await rerunTutorial();
          return true;
        }
        return false;
      }

      /* The provider or the model of the Advisor or of Describe: the card
         saves the whole part, the way its own chip does. */
      async function agentSaveLane(lane, name, value) {
        const preferences = model.preferences || {};
        const options = model.advisorOptions || {};
        const values = lane === 'advisor' ? advisorOf(preferences) : describeOf(preferences);
        const inEffect = (options.in_effect && options.in_effect[lane]) || {};
        if (name === lane + '_provider') {
          const item = (options.providers || []).filter(
            (entry) => entry && entry.id === String(value))[0];
          if (!item) return false;
          values.provider = item.id;
          const models = Array.isArray(item.models) ? item.models : [];
          values.model = models.length ? models[0].id : (values.model || '');
        } else {
          values.provider = inEffect.provider || values.provider;
          values.model = String(value);
        }
        if (lane === 'advisor') return saveAdvisor(values);
        return saveDescribe(values);
      }

      /* The row of a section: the way into it, and the title it is
         shown with. The name of a setting opens the row that holds it. */
      function agentSectionOf(name) {
        if (model.sections[name]) return model.sections[name];
        const control = agentControls().filter((item) => item.name === name)[0];
        if (!control) return null;
        return model.sections[control.section] || null;
      }

      /* The section the agent points at: it is opened the way a tap on
         the row opens it, and it is marked for a moment. Nothing is ever
         put into it. */
      /* Whether the agent may open a section only to point at it: one of
         the open tier, one of the draft tier, or the key row of one
         service (key_<service id>). */
      function agentMayOpen(name) {
        if (AGENT_SETTINGS.open.indexOf(name) >= 0) return true;
        if (AGENT_SETTINGS.draft.indexOf(name) >= 0) return true;
        return /^key_[a-z0-9_]+$/.test(name) && Boolean(model.sections[name]);
      }

      async function openSection(name) {
        const screen = readState();
        const key = String(name === undefined || name === null ? '' : name);
        if (AGENT_SETTINGS.set.indexOf(key) < 0 && !agentMayOpen(key)) {
          return {ok: false, error: 'That section is not one the agent may open.', state: screen};
        }
        const section = agentSectionOf(key);
        if (!section) {
          return {ok: false, error: 'That section is not one the agent may open.', state: screen};
        }
        agentHighlight(section.open(), section);
        return {ok: true, state: readState()};
      }

      /* The sheet that was opened is marked for a moment, so that the
         operator sees where the agent is pointing. */
      function agentHighlight(sheet, section) {
        const target = (sheet && sheet.body && sheet.body.classList)
          ? sheet.body
          : (section && section.node ? section.node : null);
        if (!target) return;
        target.classList.add('agent-highlight');
        if (typeof global.setTimeout === 'function') {
          global.setTimeout(() => {
            target.classList.remove('agent-highlight');
          }, 3000);
        }
      }

      /* The sheet that is open goes away: the same close the Close of
         the sheet uses. */
      function clear() {
        if (panelSheet) {
          panelSheet.close();
        }
        return Promise.resolve({ok: true, state: readState()});
      }

      /* ---- painting ---- */

      function paint() {
        ui.clear(body);
        model.sections = {};
        const payload = model.body;
        if (!payload) {
          body.appendChild(ui.skeletons(4));
          return;
        }
        /* The first screen is a list of summaries: four groups, and a row
           in each of them. A tap on a row opens the panel that changes
           it. */
        GROUPS.forEach((definition) => {
          /* The rows of Advanced wait folded: they are rarely wanted,
             and the screen is long enough without them. */
          const built = definition.key === 'advanced'
            ? foldedGroupCard(definition.title, definition.key)
            : groupCard(definition.title, definition.key);
          if (definition.key === 'everyday') everydayRows(built.list, payload);
          else if (definition.key === 'connections') connectionRows(built.list, payload);
          else if (definition.key === 'storage') storageRows(built.list, payload);
          else advancedRows(built.list, payload);
          body.appendChild(built.node);
        });
        /* The machine is a small row of its own: what this Mac is, and
           what it may run. */
        body.appendChild(buildMachineRow(payload));
        const admin = adminRow();
        if (admin) body.appendChild(admin);
        /* The About row is the last thing on the screen: it is rarely
           wanted, and it must be easy to reach when it is. */
        body.appendChild(buildAboutRow());
      }

      async function load(refresh) {
        if (!model.body) {
          ui.clear(body);
          body.appendChild(ui.skeletons(4));
        }
        try {
          const payload = await StudioMac.api.get(
            refresh ? '/api/settings?refresh=1' : '/api/settings');
          if (model.stopped) return;
          model.body = payload || {};
          if (model.body && model.body.preferences) applyPreferences(model.body.preferences);
          /* The bootstrap says which screens and services this Mac has:
             the rows of this screen are the ones of it. */
          try {
            await state.load();
          } catch (err) {
            /* the Mac keeps what it has */
          }
          if (model.stopped) return;
          paint();
        } catch (err) {
          if (model.stopped) return;
          ui.clear(body);
          body.appendChild(ui.errorPanel('The settings could not be read.', () => load(), 'Try again'));
          StudioMac.router.reportError(err);
        }
      }

      /* The money this Mac may spend: it is read on its own, because it
         changes with every clip. */
      async function loadSpend() {
        try {
          const answer = await StudioMac.api.get('/api/spend');
          if (model.stopped) return;
          model.spend = answer || null;
          paint();
        } catch (err) {
          /* the limit stays unknown; the screen says so */
        }
      }

      /* The custom providers of this Mac: they are read on their own,
         because they change when one is added and not when a setting
         is saved. */
      async function loadProviders() {
        try {
          const answer = await StudioMac.api.get('/api/settings/providers');
          if (model.stopped) return;
          model.providers = answer || null;
          paint();
        } catch (err) {
          if (model.stopped) return;
          model.providers = null;
        }
      }

      async function loadPreferences() {
        try {
          const answer = await state.loadPreferences();
          applyPreferences(answer);
        } catch (err) {
          /* the shipped defaults stay */
        }
      }

      /* The Agent panel waits for the first loads of this screen: the
         settings, the preferences and the providers of the Mac. */
      let readyResolve;
      const ready = new Promise((resolve) => { readyResolve = resolve; });
      Promise.all([
        load().then(() => null, () => null),
        loadPreferences().then(() => null, () => null),
        advisorOptions().then(() => null, () => null)
      ]).then(() => {
        readyResolve();
        openPendingDraft();
      }, () => {
        readyResolve();
      });
      loadSpend();
      loadProviders();
      /* The walkthrough ends on the About sheet: the address asks for
         it, and the sheet opens with the screen. */
      if (aboutWanted()) {
        openAboutSheet();
        /* The address goes back to plain Settings: the sheet is open
           now, and it must not open again on the next paint. */
        try {
          global.history.replaceState(null, '', '#settings');
        } catch (err) {
          /* the address stays as it is */
        }
      }
      /* The sweep of the pictures may still be at work: the row says so
         and offers to stop it. */
      StudioMac.covers.sweepState().then((answer) => {
        if (model.stopped) return;
        model.thumbnails = StudioMac.covers.sweepOf(answer);
        paintThumbnails();
        watchThumbnails();
      }, () => {});

      /* A draft of a provider that the Agent wrote waits for the
         operator: the Custom providers panel opens with it, filled in
         from the draft, and the review of it at the top. The draft is
         never saved by the agent and never by this screen: the operator
         reviews it, tests it and saves it by hand. */
      function openProviderDraft(definition) {
        if (!definition) return;
        /* The handoff is taken here as well: a draft is opened once. */
        const handoff = state.peekHandoff();
        if (handoff && handoff.intent === 'provider-draft') state.takeHandoff();
        model.draft = definition;
        model.draftOpen = true;
        const section = model.sections.custom_providers;
        /* An edition of this Mac has no custom providers: there is
           nowhere to put the draft. */
        if (!section) return;
        section.open();
      }

      /* The draft that waited for this screen to open. */
      function openPendingDraft() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'provider-draft') return;
        openProviderDraft(handoff.definition);
      }

      /* The controller of this screen: what the Agent panel talks to.
         Settings are never changed on the agent's say-so: it proposes a
         change, and the operator applies it with a tap. */
      const controller = {        ready: ready,
        readState: readState,
        propose: propose,
        apply: apply,
        openSection: openSection,
        clear: clear
      };
      const unregisterAgent = StudioMac.agentScreens.register('#settings', controller);

      return {
        destroy: function () {
          unregisterAgent();
          model.stopped = true;
          /* The wait for the sweep of the pictures stops with the
             screen. */
          if (model.stopWatch) {
            model.stopWatch();
            model.stopWatch = null;
          }
          /* The panel that is open goes with the screen. */
          if (panelSheet) {
            ui.closeDialog(panelSheet.dialog);
            panelSheet = null;
            advisorPanel = null;
          }
        }
      };
    }
  };

  /* The About sheet, opened from here and from the express setup: it is
     the last thing a fresh install sees. */
  StudioMac.settings = {
    openAbout: function () {
      return openAboutSheet();
    },
    splitServices: splitServices,
    videoServices: videoServices,
    videoDefaultsSummary: videoDefaultsSummary,
    videoEngines: videoEngines,
    firstServiceName: firstServiceName,
    defaultServiceName: defaultServiceName,
    pictureSizesOf: pictureSizesOf,
    pictureSizeText: pictureSizeText,
    pictureSizeRow: pictureSizeRow,
    comfyRowOf: comfyRowOf,
    serviceMapOf: serviceMapOf,
    serviceMapText: serviceMapText,
    serviceMapRow: serviceMapRow,
    serviceMapPanel: serviceMapPanel
  };
})(window);
