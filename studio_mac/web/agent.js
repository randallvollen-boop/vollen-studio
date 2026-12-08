/* Studio Mac — the Agent panel. Screens are reached only through agent-seam. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  function cleanText(value, limit) {
    const text = String(value === undefined || value === null ? '' : value)
      .replace(/\b(?:https?|data|blob|file):[^\s]+/gi, '[address removed]')
      .replace(/(?:\/Users\/|\/private\/|[A-Za-z]:\\\\)[^\s]*/g, '[address removed]')
      .replace(/(?:^|\s)\/(?:[\w.-]+\/){1,}[\w.-]+/g, ' [address removed]');
    return text.slice(0, limit || 8000);
  }

  function cleanState(source) {
    const state = source || {};
    const controls = {};
    Object.keys(state.controls || {}).forEach((name) => {
      const control = state.controls[name] || {};
      controls[String(name)] = {
        label: cleanText(control.label, 160),
        kind: cleanText(control.kind, 30),
        value: typeof control.value === 'string' ? cleanText(control.value) : control.value,
        choices: Array.isArray(control.choices) ? control.choices.map((choice) => ({
          id: cleanText(choice && choice.id, 80), label: cleanText(choice && choice.label, 160)
        })) : undefined,
        required: control.required === true ? true : undefined
      };
      if (!controls[String(name)].choices) delete controls[String(name)].choices;
      if (controls[String(name)].required === undefined) delete controls[String(name)].required;
    });
    const inputs = {};
    Object.keys(state.inputs || {}).forEach((role) => {
      const input = state.inputs[role] || {};
      inputs[String(role)] = {
        label: cleanText(input.label, 160), media: cleanText(input.media, 20),
        required: input.required === true, max: Number(input.max) || 0,
        items: Array.isArray(input.items) ? input.items.map((item) => ({
          job_id: item && item.job_id ? cleanText(item.job_id, 64) : null,
          library_id: item && item.library_id ? cleanText(item.library_id, 64) : null,
          label: cleanText(item && item.label, 160)
        })) : []
      };
    });
    const summary = state.summary || {};
    const result = {
      route: cleanText(state.route, 40), mode: state.mode === null ? null : cleanText(state.mode, 80),
      modes: Array.isArray(state.modes) ? state.modes.map((mode) => {
        const item = {id: cleanText(mode && mode.id, 80), label: cleanText(mode && mode.label, 160)};
        if (mode && mode.hint) item.hint = cleanText(mode.hint, 200);
        return item;
      }) : [],
      controls: controls, inputs: inputs,
      /* Settings lists the sections it may open: their names and titles.
         A section the agent may draft into is a section of its own kind. */
      sections: Array.isArray(state.sections) ? state.sections.map((item) => {
        const kind = (item && item.kind) === 'set' ? 'set'
          : ((item && item.kind) === 'draft' ? 'draft' : 'open');
        const section = {
          name: cleanText(item && item.name, 60), label: cleanText(item && item.label, 160),
          kind: kind
        };
        /* A draft that is open is said and nothing more: the draft
           itself never comes back to the model. */
        if (kind === 'draft') section.draft = (item && item.draft) === true;
        return section;
      }) : undefined,
      missing: Array.isArray(state.missing) ? state.missing.map((item) => cleanText(item, 240)) : [],
      ready: state.ready === true,
      summary: {service: cleanText(summary.service, 160), engine: cleanText(summary.engine, 160)}
    };
    if (summary.estimate) result.summary.estimate = cleanText(summary.estimate, 160);
    if (!result.sections) delete result.sections;
    return result;
  }

  /* Whether words carry something that looks like a key. The patterns
     are the Mac's own (published with the Advisor options): there is
     one list, and the server checks the same one. */
  function looksLikeKey(text, patterns) {
    const value = String(text || '');
    return (Array.isArray(patterns) ? patterns : []).some((source) => {
      try {
        return new RegExp(source).test(value);
      } catch (err) {
        return false;
      }
    });
  }

  /* An Apply card is applied by a tap, or by "apply" as the whole message. */
  function isApplyWord(text) {
    return String(text || '').trim().toLowerCase().replace(/[.!\s]+$/, '').trim() === 'apply';
  }

  function isGoWord(text) {
    const value = String(text || '').trim().toLowerCase().replace(/[.!\s]+$/, '').trim();
    return value === 'go' || value === 'make it' || value === 'yes, make it';
  }

  function canGo(run, state, route) {
    return !!(run && run.phase === 'ready' && route === run.preparedRoute && state && state.ready === true);
  }

  function readyCard(state) {
    const clean = cleanState(state);
    const lines = [
      {label: 'Screen', value: clean.route},
      {label: 'Mode', value: (clean.modes.filter((item) => item.id === clean.mode)[0] || {}).label || clean.mode || '—'},
      {label: 'Service', value: clean.summary.service || '—'},
      {label: 'Engine', value: clean.summary.engine || '—'}
    ];
    Object.keys(clean.inputs).forEach((role) => {
      const input = clean.inputs[role];
      lines.push({label: input.label || role, value: String(input.items.length) + ' item' + (input.items.length === 1 ? '' : 's')});
    });
    Object.keys(clean.controls).forEach((name) => {
      const control = clean.controls[name];
      if (control.kind === 'text') lines.push({label: control.label || name, value: cleanText(control.value, 160)});
    });
    lines.push({label: 'Estimate', value: clean.summary.estimate || '—'});
    return lines;
  }

  /* The value of a control as the operator reads it: a choice's label,
     On/Off, or the words. */
  function valueLabel(control) {
    const item = control || {};
    if (item.kind === 'toggle') return item.value ? 'On' : 'Off';
    if (Array.isArray(item.choices)) {
      const found = item.choices.filter((choice) => String(choice.id) === String(item.value))[0];
      if (found) return found.label || String(found.id);
    }
    return cleanText(item.value === undefined || item.value === null ? '' : item.value, 160);
  }

  /* The job card: built by code from the screen's own read-back, so it can
     only show what the screen holds. One row per thing that matters. */
  function jobCardRows(source) {
    const clean = cleanState(source);
    const rows = [];
    const mode = clean.modes.filter((item) => item.id === clean.mode)[0];
    if (clean.mode) rows.push({kind: 'control', name: 'mode', label: 'Mode', value: (mode && mode.label) || clean.mode});
    Object.keys(clean.controls).forEach((name) => {
      const control = clean.controls[name];
      const value = valueLabel(control);
      if (!String(value).trim() && !control.required) return;
      rows.push({kind: 'control', name: name, label: control.label || name, value: value});
    });
    Object.keys(clean.inputs).forEach((role) => {
      const input = clean.inputs[role];
      if (!input.items.length && !input.required) return;
      rows.push({kind: 'input', name: role, label: input.label || role,
        value: input.items.map((item) => item.label).filter(Boolean).join(', ') ||
          (input.items.length ? String(input.items.length) : ''),
        needed: input.required && !input.items.length});
    });
    const service = [clean.summary.service, clean.summary.engine].filter(Boolean).join(' · ');
    if (service) rows.push({kind: 'summary', name: '', label: 'Service', value: service});
    if (clean.summary.estimate) rows.push({kind: 'summary', name: '', label: 'Cost', value: clean.summary.estimate});
    rows.push({kind: 'status', name: '', label: 'Status', value: clean.ready ? 'Ready'
      : 'Waiting for: ' + (clean.missing.map((item) => item.replace(/[\s.;]+$/, '')).filter(Boolean).join('; ') ||
        'something still missing')});
    return rows;
  }

  /* Asked versus set: when the screen holds another value than the one
     asked for, say so in plain words. Only for choices and numbers. */
  function askedNote(name, asked, source) {
    const control = ((source && source.controls) || {})[name];
    if (!control || (control.kind !== 'choice' && control.kind !== 'number')) return '';
    if (asked === undefined || asked === null || asked === '') return '';
    const wanted = String(asked).trim().toLowerCase();
    const got = valueLabel(control);
    const choices = Array.isArray(control.choices) ? control.choices : [];
    const same = (choice) => String(choice.id).toLowerCase() === wanted || String(choice.label || '').toLowerCase() === wanted;
    if (String(control.value).toLowerCase() === wanted || got.toLowerCase() === wanted) return '';
    const current = choices.filter((choice) => String(choice.id) === String(control.value))[0];
    if (current && same(current)) return '';
    const named = choices.filter(same)[0];
    let askedText = named ? (named.label || String(named.id)) : cleanText(asked, 80);
    const unit = /^[\d.]+\s*([^\d\s].*)$/.exec(got);
    if (!named && unit && /^[\d.]+$/.test(String(asked).trim())) askedText = String(asked).trim() + ' ' + unit[1];
    return askedText + " isn't offered here; set " + got + '.';
  }

  /* What the screen holds, to tell later what the operator changed by hand.
     Inputs keep only their count: a picked item's name is never repeated. */
  function snapshotOf(source) {
    const clean = cleanState(source);
    const controls = {};
    Object.keys(clean.controls).forEach((name) => {
      controls[name] = {label: valueLabel(clean.controls[name]), kind: clean.controls[name].kind,
        value: String(clean.controls[name].value === undefined ? '' : clean.controls[name].value)};
    });
    const inputs = {};
    Object.keys(clean.inputs).forEach((role) => {
      inputs[role] = {label: clean.inputs[role].label || role, count: clean.inputs[role].items.length,
        ids: clean.inputs[role].items.map((item) => item.job_id || item.library_id || item.label).join('|')};
    });
    const mode = clean.modes.filter((item) => item.id === clean.mode)[0];
    return {route: clean.route, mode: String(clean.mode || ''), modeLabel: (mode && mode.label) || String(clean.mode || ''),
      controls: controls, inputs: inputs};
  }

  /* One line for the model when the operator changed the screen by hand
     since the agent last stopped, or '' when nothing changed. */
  function changesSince(before, after) {
    if (!before || !after || before.route !== after.route) return '';
    const parts = [];
    if (before.mode !== after.mode) parts.push('mode to ' + after.modeLabel);
    Object.keys(after.controls).forEach((name) => {
      const was = before.controls[name];
      const now = after.controls[name];
      if (!was || was.value === now.value) return;
      parts.push(now.kind === 'text' ? name + ' to "' + cleanText(now.value, 200) + '"' : name + ' to ' + now.label);
    });
    Object.keys(after.inputs).forEach((role) => {
      const was = before.inputs[role];
      const now = after.inputs[role];
      if (!was || was.ids === now.ids) return;
      parts.push(role + ' (' + (now.count ? 'now ' + now.count + ' picked' : 'now empty') + ')');
    });
    if (!parts.length) return '';
    return 'The operator changed ' + parts.join(', ') + '; keep ' + (parts.length > 1 ? 'these' : 'it') + '.';
  }

  function redactCheckIds(state) {
    const ids = [];
    Object.keys((state && state.inputs) || {}).forEach((role) => {
      const input = state.inputs[role] || {};
      (input.items || []).forEach((item) => {
        if (item && item.job_id) ids.push(String(item.job_id));
      });
    });
    return ids;
  }

  function cleanJobs(items) {
    return (Array.isArray(items) ? items : []).map((item) => ({
      job_id: cleanText(item && item.job_id, 64), state: cleanText(item && item.state, 40),
      tool_id: cleanText(item && item.tool_id, 80), capability: cleanText(item && item.capability, 120),
      media_type: cleanText(item && item.media_type, 20), created_at: cleanText(item && item.created_at, 80),
      prompt_preview: item && item.prompt_preview ? cleanText(item.prompt_preview, 160) : null,
      has_result: item && item.has_result === true,
      width: Number(item && item.width) || null, height: Number(item && item.height) || null,
      duration_ms: Number(item && item.duration_ms) || null,
      made_in_this_request: item && item.made_in_this_request === true
    }));
  }

  function cleanLibrary(items) {
    return (Array.isArray(items) ? items : []).map((item) => ({
      id: cleanText(item && item.id, 64), kind: cleanText(item && item.kind, 20),
      name: cleanText(item && item.name, 120)
    }));
  }

  /* The answers of the guide: a link to a page of the guide, and the
     words that say where a thing is. Only a link of the guide is kept,
     and a place that is not a screen the agent may open stays words. */
  const GUIDE_LINK = /^\/guide\/[a-z0-9-]+#[a-z0-9-]+$/;

  function cleanHelp(source) {
    const state = source || {};
    const matches = (Array.isArray(state.matches) ? state.matches : []).map((item) => ({
      page: cleanText(item && item.page, 60),
      heading: cleanText(item && item.heading, 160),
      url: GUIDE_LINK.test(String((item && item.url) || '')) ? String(item.url) : '',
      paragraph: cleanText(item && item.paragraph, 600)
    }));
    const whereIs = {};
    Object.keys(state.where_is || {}).forEach((name) => {
      const value = String((state.where_is || {})[name] || '');
      whereIs[cleanText(name, 60)] = ALLOWED_ROUTES.indexOf(value) >= 0
        ? value
        : cleanText(value, 200);
    });
    return {matches: matches, where_is: whereIs};
  }

  /* The capability map: the tasks the operator may ask for, and the
     services that may do them. */
  /* The capability lookup, made small for the model (a message may carry
     at most 8,000 characters, and a full studio lists dozens of engine
     sizes): per service the engine names, the lengths it offers and the
     most reference pictures; the exact sizes are on the screen once it is
     open. Only the first two matches carry their routes. */
  const CAPABILITY_BUDGET = 4000;
  function cleanCapabilities(source) {
    const state = source || {};
    const matches = (Array.isArray(state.matches) ? state.matches : []).slice(0, 3).map((task, index) => {
      const one = task || {};
      const made = {
        id: cleanText(one.id, 80), name: cleanText(one.name, 160),
        screen: cleanText(one.screen, 40),
        choice: one.choice ? cleanText(one.choice, 60) : null,
        available: one.available === true
      };
      if (!made.available || index > 1) return made;
      made.routes = (Array.isArray(one.routes) ? one.routes : []).slice(0, 8).map((route) => {
        const item = route || {};
        const engines = Array.isArray(item.engines) ? item.engines : [];
        const lengths = [];
        let maxRefs = 0;
        engines.forEach((engine) => {
          ((engine && engine.durations) || []).forEach((seconds) => {
            const value = Number(seconds) || 0;
            if (value && lengths.indexOf(value) < 0) lengths.push(value);
          });
          maxRefs = Math.max(maxRefs, Number(engine && engine.maxRefs) || 0);
        });
        const out = {
          service: cleanText(item.service, 80),
          connectorId: cleanText(item.connectorId, 60),
          engines: engines.slice(0, 6).map((engine) => cleanText(engine && (engine.id || engine.label), 60))
        };
        if (engines.length > 6) out.moreEngines = engines.length - 6;
        if (lengths.length) out.lengths = lengths.sort((a, b) => a - b).slice(0, 16);
        if (maxRefs) out.maxRefs = maxRefs;
        if (item.how) out.how = cleanText(item.how, 400);
        return out;
      });
      const notReady = (Array.isArray(one.notReady) ? one.notReady : []).slice(0, 4).map((item) => ({
        service: cleanText(item && item.service, 80), reason: cleanText(item && item.reason, 120)
      }));
      if (notReady.length) made.notReady = notReady;
      return made;
    });
    const available = (Array.isArray(state.available) ? state.available : []).slice(0, 12)
      .map((name) => cleanText(name, 80));
    const menu = (Array.isArray(state.menu) ? state.menu : []).slice(0, 40)
      .map((task) => cleanText(task && task.id, 40) + (task && task.available === true ? '' : ' (not here)'));
    const result = {matches: matches, available: available, menu: menu};
    /* A task that is not in this edition is said so: the reason of it
       must survive the trimming below, or the Agent cannot answer with
       it. */
    if (state.not_in_edition && typeof state.not_in_edition === 'object') {
      result.not_in_edition = {
        id: cleanText(state.not_in_edition.id, 80),
        name: cleanText(state.not_in_edition.name, 160)
      };
    }
    /* Never over budget: the routes of the second match go first, then
       the engine names. */
    if (JSON.stringify(result).length > CAPABILITY_BUDGET && matches[1]) delete matches[1].routes;
    if (JSON.stringify(result).length > CAPABILITY_BUDGET) {
      matches.forEach((match) => (match.routes || []).forEach((route) => { delete route.engines; }));
    }
    return result;
  }

  function toolResult(result, action) {
    const item = result || {};
    const state = item.state || {};
    const body = {ok: item.ok === true};
    if (item.error) body.error = cleanText(item.error, 500);
    if (item.warning) body.warning = cleanText(item.warning, 500);
    if (action === 'find_help') {
      body.state = cleanHelp(state);
      return JSON.stringify(body);
    }
    if (action === 'find_capability') {
      body.state = {capabilities: cleanCapabilities(state.capabilities)};
      return JSON.stringify(body);
    }
    if (action === 'write_recipe') {
      /* The draft is named and nothing else: the document of the recipe,
         its cards and their results never go to the model. */
      const recipe = {};
      if (state.recipe_id) recipe.recipe_id = cleanText(state.recipe_id, 64);
      if (state.message) recipe.message = cleanText(state.message, 200);
      body.state = recipe;
      if (Array.isArray(item.problems)) {
        body.problems = item.problems.map((one) => cleanText(one, 500));
      }
      return JSON.stringify(body);
    }
    if (action === 'draft_provider') {
      /* A draft of a provider is said and nothing else: the definition,
         the address and the hosts of it never go to the model. */
      body.state = {draft: 'open'};
      return JSON.stringify(body);
    }
    if (Array.isArray(state.library)) {
      body.state = {library: cleanLibrary(state.library)};
    } else if (Array.isArray(state.items) || Array.isArray(state.jobs)) {
      body.state = {items: cleanJobs(state.items || state.jobs)};
      if (typeof state.note === 'string') body.state.note = cleanText(state.note, 200);
    } else {
      body.state = cleanState(state);
      if (['set_control', 'pick_input', 'clear_input'].indexOf(action) >= 0) {
        Object.keys(body.state.controls).forEach((name) => {
          delete body.state.controls[name].choices;
        });
      }
    }
    let text = JSON.stringify(body);
    if (text.length > 7800 && body.state && body.state.controls) {
      Object.keys(body.state.controls).forEach((name) => {
        delete body.state.controls[name].choices;
      });
      text = JSON.stringify(body);
    }
    if (text.length > 7800 && body.state) {
      body.state = {
        route: body.state.route || '', mode: body.state.mode || null,
        missing: body.state.missing || [], ready: body.state.ready === true,
        summary: body.state.summary || {}
      };
      text = JSON.stringify(body);
    }
    if (text.length > 7800) {
      body.state = {truncated: true};
      text = JSON.stringify(body);
    }
    return text;
  }

  /* The server takes at most 8,000 characters in one message: a longer
     one is cut, and says so, rather than refused whole. */
  const MESSAGE_CHARS = 7900;
  function nextMessages(history, maxChars) {
    const messages = (history || []).map((item) => {
      const copy = Object.assign({}, item);
      if (typeof copy.content === 'string' && copy.content.length > MESSAGE_CHARS) {
        copy.content = copy.content.slice(0, MESSAGE_CHARS - 40) + ' [cut: this result was too long]';
      }
      return copy;
    });
    const wanted = maxChars || 64000;
    const candidates = messages.map((item, index) => item.role === 'tool' ? index : -1)
      .filter((index) => index >= 0);
    while (JSON.stringify(messages).length > wanted && candidates.length) {
      const index = candidates.shift();
      messages[index].content = '(older result removed)';
    }
    while (messages.length > 60) {
      const start = messages.findIndex((item) => item.role !== 'system');
      if (start < 0) break;
      let end = start + 1;
      while (end < messages.length && messages[end].role !== 'user') end += 1;
      messages.splice(start, end - start);
    }
    return messages;
  }

  /* The screens the agent may open. */
  const ALLOWED_ROUTES = ['#create', '#photo-edits', '#animate', '#edit-video', '#ref-card', '#settings'];
  const ROUTE_NAMES = {'#create': 'Create', '#photo-edits': 'Photo edits', '#animate': 'Animate',
    '#edit-video': 'Edit video', '#ref-card': 'Reference card',
    '#settings': 'Settings'};

  /* Whether this Mac shows that screen. The Mac says so, and a Mac
     without an edition shows every screen it has. */
  function allowsScreen(route) {
    const store = StudioMac.state;
    if (!store || typeof store.allowsScreen !== 'function') return true;
    return store.allowsScreen(route);
  }

  /* The screens the agent may open: its own routes, and the ones this
     Mac has. A screen this Mac does not have is refused like a screen
     that does not exist at all. */
  function allowedRoutes() {
    return ALLOWED_ROUTES.filter((route) => allowsScreen(route));
  }

  /* The marks of the words of a reply: **bold**, *italic*, `code`, a
     list and a link. A mark becomes an element of ours; the words
     inside it keep their own marks, and never markup of their own.
     A bold may hold another mark: its asterisks are never left raw. */
  const MARKS = /(\*\*(?:[^*]|\*(?!\*))+\*\*|\*[^*\n]+\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\n]*\)|#[a-z][a-z0-9-]*)/g;

  /* The same marks without the bold one: the words inside a bold keep
     their marks, but a bold never opens inside a bold. */
  const MARKS_IN_BOLD = /(\*(?!\*)[^*\n]+\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\n]*\)|#[a-z][a-z0-9-]*)/g;

  /* A node of the studio: the element helper when the panel is there,
     the document itself when it is not. */
  function makeNode(tag, className, text) {
    const helper = StudioMac.ui && StudioMac.ui.el ? StudioMac.ui.el : null;
    if (helper) return helper(tag, className, text);
    const node = global.document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  /* The words of one line, with the marks they carry. */
  function markedNodes(text, onRoute, marks) {
    const nodes = [];
    String(text || '').split(marks || MARKS).forEach((part) => {
      if (!part) return;
      nodes.push.apply(nodes, markNodes(part, onRoute, marks));
    });
    return nodes;
  }

  /* One mark of the words: the mark becomes an element, and what is
     inside it keeps its own marks. A bold holds the words of a route,
     a link or a code, and they are drawn there too. */
  function markNodes(part, onRoute, marks) {
    if (part.slice(0, 2) === '**' && part.slice(-2) === '**' && part.length > 4) {
      const bold = makeNode('strong', 'agent-bold');
      markedNodes(part.slice(2, -2), onRoute, marks || MARKS_IN_BOLD)
        .forEach((node) => bold.appendChild(node));
      return [bold];
    }
    if (part.charAt(0) === '*' && part.charAt(part.length - 1) === '*' && part.length > 2) {
      return [makeNode('em', 'agent-italic', part.slice(1, -1))];
    }
    if (part.charAt(0) === '`' && part.charAt(part.length - 1) === '`') {
      return [makeNode('code', 'agent-code', part.slice(1, -1))];
    }
    if (part.charAt(0) === '[' && part.indexOf('](') > 0) return linkNodes(part);
    if (part.charAt(0) === '#') return routeNodes(part, onRoute);
    return [makeNode('span', '', part)];
  }

  /* A link in the words: only http and https may be a link, and it
     opens in a new tab. Any other address keeps its words. */
  function linkNodes(part) {
    const close = part.indexOf('](');
    const label = part.slice(1, close);
    const address = part.slice(close + 2, part.length - 1);
    if (!/^https?:\/\/\S+$/i.test(address)) return [makeNode('span', '', label)];
    const link = makeNode('a', 'agent-link', label);
    link.setAttribute('href', address);
    link.setAttribute('target', '_blank');
    link.setAttribute('rel', 'noopener noreferrer');
    return [link];
  }

  /* A screen named in the words: a small button that opens it. A name
     this Mac does not know stays text. */
  function routeNodes(token, onRoute) {
    if (allowedRoutes().indexOf(token) < 0) return [makeNode('span', '', token)];
    const button = makeNode('button', 'agent-chip', ROUTE_NAMES[token] || token);
    button.type = 'button';
    button.setAttribute('data-route', token);
    if (typeof onRoute === 'function') button.addEventListener('click', () => onRoute(token));
    return [button];
  }

  /* The words of a reply: a list keeps its list, a line keeps its
     marks, and the words of the model stay words. */
  function markdownNodes(text, onRoute) {
    const box = makeNode('div', 'agent-marked');
    let para = null;
    let list = null;
    let kind = '';
    String(text || '').split('\n').forEach((raw) => {
      const line = raw.replace(/\s+$/, '');
      const bullet = line.match(/^\s*[-*]\s+(.*)$/);
      const number = line.match(/^\s*\d+[.)]\s+(.*)$/);
      if (bullet || number) {
        para = null;
        const wanted = bullet ? 'ul' : 'ol';
        if (!list || kind !== wanted) {
          list = makeNode(wanted, 'agent-list');
          kind = wanted;
          box.appendChild(list);
        }
        const entry = makeNode('li', 'agent-list-item');
        markedNodes(bullet ? bullet[1] : number[1], onRoute)
          .forEach((node) => entry.appendChild(node));
        list.appendChild(entry);
        return;
      }
      list = null;
      kind = '';
      if (!line.trim()) {
        para = null;
        return;
      }
      if (!para) {
        para = makeNode('p', 'agent-paragraph');
        box.appendChild(para);
      } else {
        para.appendChild(makeNode('br', 'agent-break'));
      }
      markedNodes(line, onRoute).forEach((node) => para.appendChild(node));
    });
    return box;
  }

  /* Whether the provider the operator saved for the Agent may be used
     here. The Mac says so: the Agent never falls back to another
     provider, and a provider that is not in this edition is said so
     before a word of the operator is sent. */
  function agentStatus(options) {
    const agent = (options && options.in_effect && options.in_effect.agent) || {};
    const allowed = agent.allowed_in_edition !== false;
    return {
      provider: String(agent.provider || ''),
      label: String(agent.label || agent.provider || ''),
      allowed: allowed,
      reason: allowed ? '' : String(agent.reason || 'It is not part of this edition.')
    };
  }

  StudioMac.agentCore = {
    looksLikeKey: looksLikeKey, isApplyWord: isApplyWord,
    isGoWord: isGoWord, canGo: canGo, readyCard: readyCard, jobCardRows: jobCardRows,
    askedNote: askedNote, snapshotOf: snapshotOf, changesSince: changesSince,
    redactCheckIds: redactCheckIds, toolResult: toolResult, nextMessages: nextMessages,
    allowedRoutes: allowedRoutes, allowsScreen: allowsScreen, agentStatus: agentStatus,
    markdown: markdownNodes
  };

  if (!global.document) return;

  const ui = StudioMac.ui;
  const state = StudioMac.state;
  const KEY_NOTICE = 'That looks like a key. Paste it into its own field in Settings, not here.';
  /* What the model says when the recipe is saved: the operator reads it. */
  const RECIPE_READY = 'Your recipe is ready: check the cards and press Make all.';
  /* The settings a card's request may hold: the plain settings of a job. */
  const RECIPE_REQUEST_FIELDS = ['connector_id', 'capability', 'engine_id', 'prompt', 'width', 'height',
    'seed', 'speed_lora',
    'video_duration_s', 'video_resolution', 'video_sound', 'word_pose',
    'edit_size', 'sound_start_s', 'sound_volume', 'sound_mode'];
  let panel = null;
  let active = null;
  let draft = '';
  let agentNavigating = false;
  let optionsPromise = null;
  let providerCheckPending = false;
  /* Whether the provider the operator saved may be used here. It is
     read when the panel opens and before every turn. */
  let providerState = null;

  function makeRun() {
    return {
      phase: 'idle', preparedRoute: '', consent: false, settingKey: '', messages: [],
      jobs: {}, touched: {}, abort: null, pending: false, stopped: false, making: false,
      toolErrors: 0, notReadyNotes: 0, asked: {}, snapshot: null, madeKeys: [], makes: 0, leaveWarned: {}, proposal: null,
      /* A provider draft that waits for the operator: one at a time. */
      draft: null,
      advice: false, recipeLibrary: {}, recipeJobs: {}
    };
  }

  function current() {
    return StudioMac.agentScreens && StudioMac.agentScreens.current ? StudioMac.agentScreens.current() : null;
  }

  function preferences() {
    const stored = state && state.preferences ? state.preferences() : null;
    return (stored && stored.agent) || {provider: 'xai', model: ''};
  }

  async function reloadPreferences() {
    const answer = await StudioMac.api.get('/api/preferences');
    if (state && state.setPreferences) state.setPreferences(answer);
    return answer;
  }

  function settingKey() {
    const values = preferences();
    return String(values.provider || '') + '\n' + String(values.model || '');
  }

  async function providerInfo(provider) {
    if (!optionsPromise) optionsPromise = ui.advisor.options().catch(() => null);
    const options = await optionsPromise;
    if (!options) optionsPromise = null;
    const found = ((options && options.providers) || []).filter((item) => item.id === provider)[0] || null;
    return {
      label: (found && (found.short || found.label)) || provider,
      entry: found,
      customLocal: Boolean(options && options.agent && options.agent.custom_local === true)
    };
  }

  /* The options of the Mac, read now. The provider the operator has
     just changed must not be held back by the answer of a moment ago:
     the answer of now is the answer from now on. */
  async function refreshProviderState() {
    let options = null;
    try {
      options = await ui.advisor.options();
    } catch (err) {
      options = null;
    }
    optionsPromise = options ? Promise.resolve(options) : null;
    providerState = agentStatus(options);
    return providerState;
  }

  /* The notice of a provider that may not be used here: the Agent says
     why before it takes a word of the operator, and the way out is
     Settings - when this Mac has Settings. */
  function providerNotice() {
    if (!panel || !providerState || providerState.allowed) return null;
    const card = ui.el('section', 'agent-ready card');
    card.setAttribute('data-testid', 'agent-provider-notice');
    card.appendChild(ui.el('h3', 'section-title', 'The Agent cannot run yet'));
    card.appendChild(ui.el('p', '', providerState.reason ||
      'The saved provider is not usable in this edition.'));
    if (allowedRoutes().indexOf('#settings') >= 0) {
      card.appendChild(ui.button('ds-btn ds-btn--secondary', 'Settings', () => {
        StudioMac.router.go('#settings');
      }));
    }
    return card;
  }

  async function needsRunConsent(run) {
    const values = preferences();
    const info = await providerInfo(values.provider);
    /* Only a custom service the Mac says is on this network keeps the
       words at home; everything else asks first. */
    const localCustom = values.provider === 'custom' && info.customLocal === true;
    if (values.provider === 'custom' && localCustom) return true;
    if (run.consent) return true;
    return new Promise((resolve) => {
      const body = ui.el('div', 'stack');
      body.appendChild(ui.el('p', '', 'Your words, the names and short previews of your recent non-private jobs, and the names of your library items go to ' + info.label + '. Pictures and clips never do.'));
      let done = false;
      const finish = (answer) => {
        if (done) return;
        done = true;
        resolve(answer);
      };
      const decline = ui.button('ds-btn ds-btn--ghost', 'Decline', () => {
        ui.closeDialog(sheet.dialog);
        finish(false);
      });
      const agree = ui.button('ds-btn ds-btn--primary', 'Agree', () => {
        ui.closeDialog(sheet.dialog);
        finish(true);
      });
      const sheet = ui.openSheet({title: info.label, body: body, actions: [decline, agree], onClose: () => finish(false)});
    }).then((accepted) => {
      if (accepted) run.consent = true;
      return accepted;
    });
  }

  /* The words of a line, and the words that did not fit in it. A long
     reply is not cut away: the rest is kept, and one tap shows it. */
  const REPLY_LIMIT = 8000;
  const REPLY_PREVIEW = 2000;

  /* The words a yes/no question may begin with. The Agent asks a few
     kinds of question; these are the ones a Yes or a No answers. */
  const YES_NO_STARTS = /^(would you like|do you want|shall i|should i|want me to|can i|may i|is that ok|is that okay|ok to|okay to)(\b|$)/;

  /* The last sentence of a reply: the words after the last mark that
     ends a sentence. The marks of Markdown are not words. */
  function lastSentence(text) {
    const plain = String(text || '').replace(/[*_`]/g, '').trim();
    if (!plain) return '';
    const found = plain.match(/[^.!?]*[.!?]+\s*$/);
    return (found ? found[0] : plain).trim();
  }

  /* Whether the last sentence of a reply asks for a Yes or a No. */
  function asksYesOrNo(text) {
    const sentence = lastSentence(text).toLowerCase();
    if (!sentence || sentence.charAt(sentence.length - 1) !== '?') return false;
    return YES_NO_STARTS.test(sentence);
  }

  function replyWords(text) {
    const kept = cleanText(text, REPLY_LIMIT + 1);
    const full = kept.slice(0, REPLY_LIMIT);
    const preview = full.slice(0, REPLY_PREVIEW);
    return {full: full, preview: preview, cut: full.length > preview.length,
      hard: kept.length > REPLY_LIMIT};
  }

  function line(kind, text, target) {
    if (!panel) return;
    const words = replyWords(text);
    panel.lines.push({kind: kind, text: words.preview, full: words.full, cut: words.cut,
      hard: words.hard, expanded: false, target: target || null});
    paint();
  }

  /* Where an action of the agent takes place: the screen, and the control
     in it. Only for display: a tap on the line shows the place again. */
  function targetOf(call) {
    const args = call.arguments || {};
    const entry = current();
    const here = entry ? entry.route : '';
    if (call.name === 'open_screen') return {route: String(args.route || ''), control: ''};
    if (call.name === 'set_control') return {route: here, control: String(args.name || '')};
    if (call.name === 'pick_input' || call.name === 'clear_input') return {route: here, control: String(args.role || '')};
    if (call.name === 'set_mode') return {route: here, control: 'mode'};
    return null;
  }

  /* A tap on a done line opens its screen and points at the control. It
     never sets a value, and it does nothing while the agent is working. */
  async function showTarget(target) {
    const run = active;
    if (!target || (run && (run.abort || run.phase === 'working'))) return;
    if (allowedRoutes().indexOf(target.route) < 0) return;
    let entry = current();
    if (!entry || entry.route !== target.route) {
      agentNavigating = true;
      StudioMac.router.go(target.route);
      entry = await waitForRoute(target.route);
      agentNavigating = false;
    }
    if (!entry || !entry.controller) return;
    await entry.controller.ready;
    if (target.control && typeof entry.controller.highlight === 'function') {
      try {
        await entry.controller.highlight(target.control);
      } catch (err) {
        /* nothing to point at */
      }
    }
  }

  function narration(call) {
    const args = call.arguments || {};
    if (call.name === 'open_screen') return 'Opening ' + (ROUTE_NAMES[args.route] || 'a screen');
    if (call.name === 'read_screen') return 'Reading this screen';
    if (call.name === 'set_mode') return 'Choosing ' + cleanText(args.mode, 100);
    if (call.name === 'set_control') return 'Setting ' + cleanText(args.name, 80) + ' to ' + cleanText(args.value, 120);
    if (call.name === 'pick_input') return 'Picking an input';
    if (call.name === 'clear_input') return 'Clearing an input';
    if (call.name === 'list_jobs') return 'Looking at recent jobs';
    if (call.name === 'list_library') return 'Looking in the library';
    if (call.name === 'save_to_library') return 'Saving to the library as ' + cleanText(args.name, 60);
    if (call.name === 'find_help') return 'Reading the guide';
    if (call.name === 'find_capability') return 'Looking up what your services can do';
    if (call.name === 'open_section') return 'Opening ' + cleanText(args.name, 60).replace(/_/g, ' ');
    if (call.name === 'write_recipe') return 'Writing the recipe';
    if (call.name === 'draft_provider') return 'Drafting a provider for review';
    return 'Working on this screen';
  }

  function hasExisting(stateValue) {
    const words = Object.keys((stateValue && stateValue.controls) || {}).some((name) => {
      const control = stateValue.controls[name] || {};
      return control.kind === 'text' && String(control.value || '').trim();
    });
    const inputs = Object.keys((stateValue && stateValue.inputs) || {}).some((role) => {
      return ((stateValue.inputs[role] || {}).items || []).length > 0;
    });
    return words || inputs;
  }

  function askKeepClear() {
    return new Promise((resolve) => {
      if (!panel) return resolve('keep');
      const wrap = ui.el('div', 'agent-choice', 'This screen already has words or pictures. Keep them, or clear them?');
      const actions = ui.el('div', 'row');
      actions.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Keep', () => {
        wrap.remove();
        resolve('keep');
      }));
      actions.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Clear', () => {
        wrap.remove();
        resolve('clear');
      }));
      wrap.appendChild(actions);
      panel.choices.appendChild(wrap);
    });
  }

  async function touch(run, entry) {
    if (!entry || !entry.controller) return {ok: false, error: 'Open a screen first.', state: {}};
    await entry.controller.ready;
    let screen = entry.controller.readState();
    /* Keep or clear is asked once per screen and run; the Private check
       below runs on every read, because a picture may be swapped in by
       hand between two reads. */
    if (!run.touched[entry.route] && hasExisting(screen)) {
      const answer = await askKeepClear();
      if (run !== active || run.stopped) return {ok: false, error: 'The run stopped.', state: {}};
      if (answer === 'clear') {
        const cleared = await entry.controller.clear();
        if (!cleared.ok) return {ok: false, error: cleared.error || 'The screen could not be cleared.', state: {}};
        screen = entry.controller.readState();
      }
    }
    const ids = redactCheckIds(screen);
    for (let index = 0; index < ids.length; index += 1) {
      try {
        await StudioMac.api.get('/api/agent/jobs/' + encodeURIComponent(ids[index]));
      } catch (err) {
        if (StudioMac.api.codeOf(err) === 'job_not_found' || err.status === 404) {
          return {ok: false, error: 'This screen holds a picture the agent may not use. Clear it first.', state: {}, blocked: true};
        }
        return {ok: false, error: StudioMac.api.messageOf(err), state: {}};
      }
    }
    run.touched[entry.route] = true;
    return {ok: true, state: screen};
  }

  function waitForRoute(route) {
    return new Promise((resolve) => {
      const started = Date.now();
      const check = () => {
        const entry = current();
        if (entry && entry.route === route) return resolve(entry);
        if (Date.now() - started >= 5000) return resolve(null);
        global.setTimeout(check, 50);
      };
      check();
    });
  }

  /* A draft uses only sources the agent has listed. Check each one again
     at save time: the operator may have made it Private since the list. */
  async function recipeInputProblem(run, args) {
    const cards = Array.isArray(args.cards) ? args.cards : [];
    for (const card of cards) {
      if (!card || typeof card !== 'object') continue;
      const request = card.request || {};
      const unknown = Object.keys(request).find((name) => RECIPE_REQUEST_FIELDS.indexOf(name) < 0);
      if (unknown) return 'Card ' + cleanText(card.card_id, 40) + ': ' + cleanText(unknown, 80) +
        ' is not a draft setting. Put sources in the card inputs.';
      const inputs = Array.isArray(card.inputs) ? card.inputs : [];
      for (const input of inputs) {
        if (!input || typeof input !== 'object') continue;
        if (input.from_card !== undefined && input.source === undefined) continue;
        const id = String(input.id || '');
        if (input.source === 'library_asset' || input.source === 'video_library') {
          if (!Object.prototype.hasOwnProperty.call(run.recipeLibrary, id)) {
            return 'Use a library id returned by list_library.';
          }
          try {
            const item = await StudioMac.api.get('/api/agent/library/' + encodeURIComponent(id));
            const source = item && item.kind === 'video' ? 'video_library' : 'library_asset';
            if (!item || item.id !== id || source !== input.source) return 'That library item cannot be used.';
          } catch (err) {
            return 'That library item cannot be used.';
          }
        } else if (input.source === 'job_artifact') {
          if (!Object.prototype.hasOwnProperty.call(run.recipeJobs, id)) {
            return 'Use a job id returned by list_jobs.';
          }
          try {
            const job = await StudioMac.api.get('/api/agent/jobs/' + encodeURIComponent(id));
            if (!job || job.job_id !== id || job.state !== 'completed' || job.has_result !== true) {
              return 'That job cannot be used.';
            }
          } catch (err) {
            return 'That job cannot be used.';
          }
        } else {
          return 'Use a listed library item, a listed job, or an earlier card as the input.';
        }
        if (run !== active || run.stopped) return 'The run stopped.';
      }
    }
    return '';
  }

  async function openScreen(run, route) {
    /* A screen this Mac does not have is refused like a screen that
       does not exist. */
    if (allowedRoutes().indexOf(route) < 0) return {ok: false, error: 'That screen cannot be opened.', state: {}};
    let entry = current();
    if (!entry || entry.route !== route) {
      agentNavigating = true;
      StudioMac.router.go(route);
      entry = await waitForRoute(route);
      agentNavigating = false;
    }
    if (!entry) return {ok: false, error: 'That screen did not open.', state: {}};
    return touch(run, entry);
  }

  /* A new recipe draft: the cards are saved, never made. The operator
     makes the recipe on the Recipe screen, which opens by itself. */
  async function writeRecipe(run, args) {
    /* A Mac that has no Recipe screen has no recipe: the draft is not
       written, and the screen is not opened. */
    if (!allowsScreen('#recipe')) return {ok: false, error: 'That screen cannot be opened.', state: {}};
    /* Every source of the inputs is checked again just before the draft
       is saved: a job or a library item that was hidden since it was
       listed must not go into a recipe. */
    const problem = await recipeInputProblem(run, args);
    if (run !== active || run.stopped) {
      const stopped = 'The run stopped.';
      return {ok: false, error: stopped, problems: [stopped], state: {}};
    }
    if (problem) return {ok: false, error: problem, problems: [problem], state: {}};
    let doc;
    try {
      doc = await StudioMac.api.post('/api/recipes', {name: args.name, cards: args.cards});
    } catch (err) {
      const message = StudioMac.api.messageOf(err);
      return {ok: false, error: message, problems: [message], state: {}};
    }
    if (run !== active || run.stopped) {
      const stopped = 'The run stopped.';
      return {ok: false, error: stopped, problems: [stopped], state: {}};
    }
    const recipeId = String((doc && doc.recipe_id) || '');
    if (!recipeId) {
      const nothing = 'The recipe was not saved.';
      return {ok: false, error: nothing, problems: [nothing], state: {}};
    }
    /* The screen the agent was on is the operator's again: no Make, no
       Apply, and nothing of the old screen in the next turn. */
    run.preparedRoute = '';
    run.snapshot = null;
    run.proposal = null;
    state.setHandoff({intent: 'recipe-open', recipeId: recipeId});
    /* Recipe has no Agent seam. A different route finishes navigating in
       hashchange; an already open Recipe is remounted synchronously. */
    agentNavigating = StudioMac.router.currentRoute() !== '#recipe';
    StudioMac.router.go('#recipe');
    return {ok: true, state: {recipe_id: recipeId, message: RECIPE_READY}};
  }

  /* A draft of a provider: one at a time. The definition is kept in the
     panel and nothing is saved: the operator reviews it in Settings,
     tests it and saves it by hand. */
  function draftProvider(run, args) {
    const definition = args.definition;
    if (!definition || typeof definition !== 'object') {
      return {ok: false, error: 'That provider draft is empty.', state: {}};
    }
    run.draft = {definition: definition};
    paint();
    return {ok: true, state: {draft: 'open'}};
  }

  /* The operator taps "Review in Settings": the draft goes to the
     Settings screen, which opens it in the Custom providers editor,
     filled in, with the review of it at the top. Nothing is saved here:
     the operator reviews it, tests it and saves it by hand. */
  function reviewDraft() {
    const run = active;
    if (!run || !run.draft) return;
    const definition = run.draft.definition;
    run.draft = null;
    /* The screen the agent was on is the operator's again: no Make, no
       Apply, and nothing of the old screen in the next turn. */
    run.preparedRoute = '';
    run.snapshot = null;
    run.proposal = null;
    /* The draft waits for the Settings screen: it takes the handoff when
       it opens, and opens the panel of the Custom providers with it. */
    state.setHandoff({intent: 'provider-draft', definition: definition});
    agentNavigating = StudioMac.router.currentRoute() !== '#settings';
    StudioMac.router.go('#settings');
    paint();
  }

  async function execute(run, call) {
    const args = call.arguments || {};
    if (call.error) return {ok: false, error: call.error, state: {}};
    if (call.name === 'find_help') {
      /* Help is read: the screen is not touched and nothing is changed. */
      const question = cleanText(args.question, 500);
      if (!question) return {ok: false, error: 'That question is empty.', state: {}};
      try {
        const answer = await StudioMac.api.get('/api/agent/help?question=' + encodeURIComponent(question));
        return {ok: true, state: {matches: (answer && answer.matches) || [], where_is: (answer && answer.where_is) || {}}};
      } catch (err) {
        return {ok: false, error: StudioMac.api.messageOf(err), state: {}};
      }
    }
    if (call.name === 'find_capability') {
      /* The map is read: the screen is not touched and nothing is changed. */
      const task = cleanText(args.task, 200);
      if (!task) return {ok: false, error: 'That task is empty.', state: {}};
      const map = StudioMac.capabilityMap;
      if (!map || typeof map.find !== 'function') {
        return {ok: false, error: 'The capability map is not here.', state: {}};
      }
      /* The services may have been switched since the page loaded: the
         map is built from the studio as it is now. */
      if (StudioMac.state && typeof StudioMac.state.reload === 'function') {
        try { await StudioMac.state.reload(); } catch (err) { /* the last known list is used */ }
      }
      return {ok: true, state: {capabilities: map.find(task)}};
    }
    if (call.name === 'open_screen') return openScreen(run, args.route);
    if (call.name === 'list_library') {
      const kinds = ['any', 'character', 'pose', 'outfit', 'location', 'video'];
      const kind = kinds.indexOf(args.kind) >= 0 ? args.kind : 'any';
      const limit = Math.max(1, Math.min(50, Number(args.limit) || 30));
      const query = cleanText(args.query, 80);
      try {
        const answer = await StudioMac.api.get('/api/agent/library?kind=' + encodeURIComponent(kind) +
          '&limit=' + limit + (query ? '&query=' + encodeURIComponent(query) : ''));
        const items = (answer && answer.items) || [];
        /* The ids of this run are remembered: a draft may use only what
           was listed, and each one of them is checked again when the
           draft is saved. */
        items.forEach((item) => {
          if (item && item.id) run.recipeLibrary[String(item.id)] = String(item.kind || '');
        });
        return {ok: true, state: {library: items}};
      } catch (err) {
        return {ok: false, error: StudioMac.api.messageOf(err), state: {}};
      }
    }
    if (call.name === 'list_jobs') {
      const media = ['any', 'image', 'video'].indexOf(args.media) >= 0 ? args.media : 'any';
      const limit = Math.max(1, Math.min(20, Number(args.limit) || 12));
      try {
        const answer = await StudioMac.api.get('/api/agent/jobs?media=' + encodeURIComponent(media) + '&limit=' + limit);
        const items = (answer && answer.items) || [];
        const madeNow = run.madeIds || [];
        items.forEach((item) => {
          if (!item || !item.job_id) return;
          run.recipeJobs[String(item.job_id)] = true;
          item.made_in_this_request = madeNow.indexOf(String(item.job_id)) >= 0;
        });
        return {ok: true, state: {items: items, note: madeNow.length
          ? 'Only jobs with made_in_this_request true were made for this request.'
          : 'None of these was made for this request: never use one as the result of a step.'}};
      } catch (err) {
        return {ok: false, error: StudioMac.api.messageOf(err), state: {}};
      }
    }
    if (call.name === 'save_to_library') return saveToLibrary(run, args);
    if (call.name === 'write_recipe') return writeRecipe(run, args);
    if (call.name === 'draft_provider') return draftProvider(run, args);
    const entry = current();
    const checked = await touch(run, entry);
    if (!checked.ok) return checked;
    const controller = entry.controller;
    if (call.name === 'read_screen') return {ok: true, state: controller.readState()};
    if (call.name === 'set_mode') return controller.setMode(String(args.mode || ''));
    if (call.name === 'open_section') {
      if (entry.route !== '#settings' || !controller.openSection) {
        return {ok: false, error: 'Open Settings first.', state: controller.readState()};
      }
      const opened = await controller.openSection(String(args.name || ''));
      if (opened && opened.ok) run.settingsActed = true;
      return opened;
    }
    if (call.name === 'set_control' && entry.route === '#settings') {
      /* Settings are never changed by the agent: it proposes, and the
         operator applies with a tap. */
      const proposed = await controller.propose(String(args.name || ''), args.value);
      if (!proposed || !proposed.ok) return proposed;
      run.settingsActed = true;
      /* Apply lives in this panel. A Settings row may already have left
         its modal sheet open, so dismiss it before showing the card. */
      await controller.clear();
      run.proposal = {
        name: String(args.name || ''), value: args.value,
        label: cleanText(proposed.proposal && proposed.proposal.label, 120),
        from: cleanText(proposed.proposal && proposed.proposal.from, 120),
        to: cleanText(proposed.proposal && proposed.proposal.to, 120)
      };
      paint();
      return {ok: true, warning: 'Proposed. The operator applies it.', state: proposed.state};
    }
    if (call.name === 'set_control' && String(args.name || '') === 'find' && vagueThing(args.value)) {
      return {ok: false, error: 'Too vague.', ask: 'What should I remove? Name it, for example "the red kettle".',
        state: controller.readState()};
    }
    if (call.name === 'set_control') return checkedSet(controller, String(args.name || ''), args.value);
    if (call.name === 'clear_input') return controller.clearInput(String(args.role || ''), args.index);
    if (call.name === 'pick_input' && args.library_id) {
      try {
        const item = await StudioMac.api.get('/api/agent/library/' + encodeURIComponent(String(args.library_id)));
        return controller.pickInput(String(args.role || ''), {
          source: 'library', id: item.id, kind: item.kind, name: item.name,
          media_type: item.kind === 'video' ? 'video' : 'image'
        });
      } catch (err) {
        /* A job id sent as a library id: it is picked as the job it is. */
        if (err && err.status === 404 && !args.job_id) {
          return execute(run, Object.assign({}, call, {arguments: {role: args.role, job_id: args.library_id}}));
        }
        return {ok: false, error: 'That library item cannot be used.', state: controller.readState()};
      }
    }
    if (call.name === 'pick_input' && !mayPickJob(run, controller, String(args.job_id || ''))) {
      return {ok: false, error: 'Not picked.', ask: PICK_QUESTION, state: controller.readState()};
    }
    if (call.name === 'pick_input') {
      try {
        const job = await StudioMac.api.get('/api/agent/jobs/' + encodeURIComponent(String(args.job_id || '')));
        if (!job || job.state !== 'completed' || job.has_result !== true) {
          return {ok: false, error: 'That job cannot be used.', state: controller.readState()};
        }
        return controller.pickInput(String(args.role || ''), job);
      } catch (err) {
        /* A job the Agent may not see (Private) and one that is gone get
           the same answer. Retrying cannot help: the run stops on one
           line the operator can act on. */
        if (err && err.status === 404) {
          /* A short id (as the Gallery shows it) is the one job it
             begins; some models pass it as it was written. */
          const short = String(args.job_id || '');
          if (SHORT_JOB_ID.test(short) && !args._resolved) {
            const full = await fullJobId(run, controller, short);
            if (!full) {
              return {ok: false, error: 'No such job id.', ask: UNKNOWN_ID, state: controller.readState()};
            }
            return execute(run, Object.assign({}, call, {arguments: {role: args.role, job_id: full, _resolved: true}}));
          }
          return {ok: false, error: 'That job cannot be used.', ask: UNSEEN_PICTURE, state: controller.readState()};
        }
        return {ok: false, error: 'That job cannot be used.', state: controller.readState()};
      }
    }
    return {ok: false, error: 'There is no such action.', state: controller.readState()};
  }

  function assistantCall(call) {
    const source = call.arguments || {};
    const name = String(call.name || '');
    const safeArguments = {};
    if (name === 'open_screen') safeArguments.route = cleanText(source.route, 40);
    if (name === 'set_mode') safeArguments.mode = cleanText(source.mode, 80);
    if (name === 'set_control') {
      safeArguments.name = cleanText(source.name, 40);
      safeArguments.value = typeof source.value === 'string' ? cleanText(source.value) : source.value;
    }
    if (name === 'pick_input') {
      safeArguments.role = cleanText(source.role, 40);
      if (source.job_id) safeArguments.job_id = cleanText(source.job_id, 64);
      if (source.library_id) safeArguments.library_id = cleanText(source.library_id, 64);
    }
    if (name === 'clear_input') {
      safeArguments.role = cleanText(source.role, 40);
      if (Number.isInteger(source.index)) safeArguments.index = source.index;
    }
    if (name === 'save_to_library') {
      safeArguments.job_id = cleanText(source.job_id, 64);
      safeArguments.kind = cleanText(source.kind, 20);
      safeArguments.name = cleanText(source.name, 60);
    }
    if (name === 'list_library') {
      if (source.kind) safeArguments.kind = cleanText(source.kind, 20);
      if (source.query) safeArguments.query = cleanText(source.query, 80);
      if (Number.isInteger(source.limit)) safeArguments.limit = source.limit;
    }
    if (name === 'list_jobs') {
      if (source.media) safeArguments.media = cleanText(source.media, 20);
      if (Number.isInteger(source.limit)) safeArguments.limit = source.limit;
    }
    if (name === 'find_help') safeArguments.question = cleanText(source.question, 500);
    if (name === 'find_capability') safeArguments.task = cleanText(source.task, 200);
    if (name === 'write_recipe') {
      safeArguments.name = cleanText(source.name, 80);
      safeArguments.cards = (Array.isArray(source.cards) ? source.cards : []).map(cleanRecipeCard);
    }
    if (name === 'draft_provider') {
      /* Only the name of the draft is kept: the document of the provider
         never comes back to the model. */
      const definition = source.definition || {};
      safeArguments.definition = {id: cleanText(definition.id, 64)};
    }
    return {id: String(call.id || ''), name: name, arguments: safeArguments};
  }

  /* The card of a draft, as the model may see it again when it repairs
     one: only the fields of the draft, and nothing nested the studio
     does not know. */
  function cleanRecipeCard(source) {
    const card = source && typeof source === 'object' ? source : {};
    const clean = {};
    if (card.card_id !== undefined) clean.card_id = cleanText(card.card_id, 40);
    if (card.type !== undefined) clean.type = cleanText(card.type, 20);
    if (card.title !== undefined) clean.title = cleanText(card.title, 80);
    if (card.parts !== undefined) {
      clean.parts = (Array.isArray(card.parts) ? card.parts : []).map((part) => cleanText(part, 2000));
    }
    if (card.shape !== undefined) clean.shape = cleanText(card.shape, 20);
    if (card.request !== undefined) clean.request = cleanRecipeRequest(card.request);
    if (card.inputs !== undefined) {
      clean.inputs = (Array.isArray(card.inputs) ? card.inputs : []).map(cleanRecipeInput);
    }
    if (card.library_kind !== undefined) clean.library_kind = cleanText(card.library_kind, 20);
    if (card.library_name !== undefined) clean.library_name = cleanText(card.library_name, 80);
    if (typeof card.at_seconds === 'number' && Number.isFinite(card.at_seconds)) {
      clean.at_seconds = card.at_seconds;
    }
    if (card.pause_after !== undefined) clean.pause_after = card.pause_after === true;
    return clean;
  }

  function cleanRecipeRequest(source) {
    const request = source && typeof source === 'object' ? source : {};
    const clean = {};
    RECIPE_REQUEST_FIELDS.forEach((field) => {
      const value = request[field];
      if (value === undefined || value === null) return;
      if (typeof value === 'string') {
        clean[field] = cleanText(value, 6000);
        return;
      }
      if (typeof value === 'number' && Number.isFinite(value)) {
        clean[field] = value;
        return;
      }
      if (typeof value === 'boolean') clean[field] = value;
    });
    return clean;
  }

  function cleanRecipeInput(source) {
    const input = source && typeof source === 'object' ? source : {};
    const clean = {};
    if (input.role !== undefined) clean.role = cleanText(input.role, 40);
    if (input.source !== undefined) clean.source = cleanText(input.source, 30);
    if (input.id !== undefined) clean.id = cleanText(input.id, 120);
    if (input.from_card !== undefined) clean.from_card = cleanText(input.from_card, 40);
    if (Number.isInteger(input.ordinal)) clean.ordinal = input.ordinal;
    if (input.slot !== undefined) clean.slot = cleanText(input.slot, 30);
    if (input.label !== undefined) clean.label = cleanText(input.label, 80);
    return clean;
  }

  async function runLoop(run, rounds) {
    if (run !== active || run.stopped || run.abort) return;
    /* One step of a full screen can take a dozen calls (one per turn on
       some models); twenty rounds per step is the guard. */
    if (rounds >= 20) {
      run.phase = 'idle';
      line('notice', 'The agent stopped after twenty action rounds.');
      return;
    }
    const values = preferences();
    if (run.settingKey && run.settingKey !== settingKey()) {
      run.consent = false;
      line('notice', 'The Agent setting changed. Please send your words again.');
      return;
    }
    if (!await needsRunConsent(run)) {
      line('notice', 'Nothing was sent.');
      return;
    }
    run.settingKey = settingKey();
    run.phase = 'working';
    paint();
    const abort = new global.AbortController();
    run.abort = abort;
    let reply;
    try {
      reply = await StudioMac.api.post('/api/agent/turn', {
        provider: values.provider, model: values.model, consent: run.consent,
        messages: nextMessages(run.messages, 64000)
      }, {signal: abort.signal});
    } catch (err) {
      if (abort.signal.aborted) return;
      run.phase = 'idle';
      if (StudioMac.api.codeOf(err) === 'agent_settings_changed') {
        try { await reloadPreferences(); } catch (reloadError) { /* next send retries */ }
        run.consent = false;
        line('notice', 'The Agent setting changed. Please send your words again.');
      } else {
        line('notice', StudioMac.api.messageOf(err));
      }
      return;
    } finally {
      if (run.abort === abort) run.abort = null;
    }
    if (run !== active || run.stopped) return;
    const said = cleanText(reply && reply.text);
    const calls = Array.isArray(reply && reply.tool_calls) ? reply.tool_calls : [];
    const entry = current();
    const screen = entry && entry.controller ? entry.controller.readState() : null;
    const onRail = !!(entry && screen && allowedRoutes().indexOf(entry.route) >= 0 && run.touched[entry.route]);
    /* An answer to a question is not work: it changes nothing, so the
       notes that ask for work do not belong to it. */
    const advice = run.advice === true;
    /* The job card is the truth: a "Ready" the screen does not back is not
       shown. The model's other words stay as chat. */
    const settings = !!(entry && entry.route === '#settings');
    const falseReady = !advice && (/^\W*ready\b/i.test(said) || endsReady(said)) && onRail && !settings && screen.ready !== true;
    /* On Settings the Apply card is the truth: words that claim a change
       with no proposal behind them are not shown, and the model is told
       once or twice to make the call. */
    const asking = /\?\s*$/.test(said);
    const falseChange = !advice && settings && !calls.length && !run.settingsActed && !asking &&
      run.notReadyNotes < 2 && /\b(propos|set |set:|chang|appl|open)/i.test(said);
    /* Settings has no Make: a "Ready: press Make" sentence there is dropped. */
    const shown = settings ? said.replace(/\s*Ready:\s*press Make[^.]*\.?/gi, '').trim() : said;
    if (shown && !falseReady && !falseChange) line('agent', shown);
    if (!calls.length && !said) {
      /* An empty answer (no words, no action): the model is asked once to
         answer; a second empty answer is said to the operator, never
         left silent. */
      run.phase = 'idle';
      if (!run.emptyNudged) {
        run.emptyNudged = true;
        run.messages.push({role: 'user', content: 'Your last answer was empty. Answer the operator: ' +
          'act with a tool, or ask one short question that ends with "?".'});
        runLoop(run, rounds + 1);
        return;
      }
      run.emptyNudged = false;
      line('notice', 'The Agent gave no answer. Say it another way, or pick another model in Settings > Agent.');
      paint();
      return;
    }
    run.emptyNudged = false;
    if (!calls.length) {
      if (said) run.messages.push({role: 'assistant', content: said});
      /* "I understood: ..." and nothing done is a plan, not an answer:
         the model is told once to act; a second plan alone is said to
         the operator, never left silent. */
      if (!advice && !asking && !endsReady(said) && /^\W*i understood\b/i.test(said)) {
        if (!run.planNudged) {
          run.planNudged = true;
          run.messages.push({role: 'user', content: 'You said what you understood but did nothing. ' +
            'Do it now with the tools (start with find_capability), or ask one short question that ends with "?".'});
          runLoop(run, rounds + 1);
          return;
        }
        run.planNudged = false;
        run.phase = 'idle';
        line('notice', 'The Agent said what it would do but did not do it. Say "go on", or pick another model in Settings > Agent.');
        paint();
        return;
      }
      run.planNudged = false;
      if (falseChange) {
        run.notReadyNotes += 1;
        run.messages.push({role: 'user', content: 'Nothing was done yet: no set_control or open_section ' +
          'call was made. Call set_control to propose a change (the operator taps Apply), or open_section ' +
          'to open the place the operator types in.'});
        runLoop(run, rounds + 1);
        return;
      }
      if (settings) {
        run.phase = 'idle';
      } else if (screen && screen.ready === true && asking) {
        /* A question waits for the operator's answer: nothing is made. */
        run.phase = 'idle';
      } else if (screen && screen.ready === true && madeAlready(run, screen)) {
        /* Already made exactly this in this request: never a second Make. */
        run.phase = 'idle';
      } else if (screen && screen.ready === true) {
        run.phase = 'ready';
        run.preparedRoute = entry.route;
        run.notReadyNotes = 0;
        /* The one make rule: the studio presses Make only on "Ready." (any
           other words, "Done." included, leave the Make card to the
           operator), and at most six times in one request. */
        const saidReady = endsReady(said);
        if (saidReady && preferences().auto_make !== false && (run.makes || 0) >= 6) {
          line('notice', 'The agent paused after six jobs. Say "go on" to continue.');
        } else if (!saidReady && preferences().auto_make !== false &&
            (run.madeRoutes || []).indexOf(entry.route) < 0 && !(run.makes > 0)) {
          /* "Done." on a filled screen this request never made is not
             silent. A screen made once and changed since stays quiet. */
          line('notice', 'Nothing was made on ' + (ROUTE_NAMES[entry.route] || 'this screen') +
            '. Press Make, or say go.');
        } else if (saidReady && preferences().auto_make !== false) {
          /* The run carries on when the job finishes: the next step of a
             chain, or a one-line "done" for a single step. */
          run.waitingForJob = true;
          paint();
          makeNow();
          return;
        }
      } else if (onRail && !asking && !advice && run.notReadyNotes < 2 && !(said && onlyOperatorInputs(screen))) {
        /* The check station: the model stopped, the screen is not ready.
           The studio sends the exact missing list, twice in a row at most. */
        run.notReadyNotes += 1;
        const missing = missingOf(screen);
        line('notice', 'Not ready yet: ' + missing);
        run.messages.push({role: 'user', content: 'The screen is not ready: ' + missing +
          '. Fill what you can, or say what only the operator can do.'});
        runLoop(run, rounds + 1);
        return;
      } else {
        run.phase = 'idle';
      }
      if (screen && entry) run.snapshot = snapshotOf(screen);
      paint();
      if (run.pending) {
        run.pending = false;
        runLoop(run, 0);
      }
      return;
    }
    run.messages.push({role: 'assistant', content: cleanText(reply && reply.text), tool_calls: calls.map(assistantCall)});
    /* "Ready." that comes with calls is still Ready. When a call would
       leave the screen (another screen, a recipe), the screen is made
       first and the calls wait for the job; otherwise the calls run and
       the screen is made after them if it is ready. */
    const saidReadyWithCalls = !advice && endsReady(said) && preferences().auto_make !== false &&
      (run.makes || 0) < 6;
    const leaving = calls.some((call) => call.name === 'write_recipe' || (call.name === 'open_screen' &&
      !!entry && String((call.arguments || {}).route || '') !== entry.route));
    if (saidReadyWithCalls && leaving && makeableNow(run)) {
      calls.forEach((skipped) => run.messages.push({role: 'tool', tool_call_id: String(skipped.id || ''),
        content: JSON.stringify({ok: false, error: 'Not done: the studio made the screen you filled. Wait. ' +
          'You will be told the finished job id; then do the next step with it.'})}));
      run.phase = 'ready';
      run.preparedRoute = entry.route;
      run.notReadyNotes = 0;
      run.waitingForJob = true;
      paint();
      makeNow();
      return;
    }
    const readyAfterReads = saidReadyWithCalls && !leaving;
    for (let index = 0; index < calls.length; index += 1) {
      const call = calls[index];
      /* Auto make: a filled, ready screen is made before the Agent leaves it.
         The rest of the step waits for the job; the run carries on when it
         finishes (watchJob). */
      if (leavesReadyScreen(run, call)) {
        /* Leaving a filled, ready, unmade screen: the first try is
           refused; a second try goes through (the operator may want it
           unmade). Nothing is made implicitly. */
        run.leaveWarned = run.leaveWarned || {};
        run.leaveWarned[screenKey(current().controller.readState())] = true;
        calls.slice(index).forEach((skipped, at) => run.messages.push({role: 'tool',
          tool_call_id: String(skipped.id || ''),
          content: JSON.stringify({ok: false, error: at === 0
            ? 'Refused: the screen you filled is ready and not made. Say "Ready." to make it, or do ' +
              'this again to leave it unmade.'
            : 'Not done: an earlier action in this turn was refused.'})}));
        break;
      }
      /* Reading the guide is advice, not work: the notes that ask for
         work wait for the next request of the operator. */
      if (call.name === 'find_help') run.advice = true;
      else if (['open_screen', 'open_section', 'set_mode', 'set_control', 'pick_input', 'clear_input', 'write_recipe', 'find_capability', 'draft_provider'].indexOf(call.name) >= 0) run.advice = false;
      line('narration', narration(call), targetOf(call));
      let result;
      try {
        result = await execute(run, call);
      } catch (err) {
        result = {ok: false, error: StudioMac.api.messageOf(err), state: {}};
      }
      /* Pace: an action that changes the screen is shown, pointed at,
         and held a moment so the operator can follow it. Stop ends the
         wait at once. */
      if (result && result.ok && STEP_CALLS.indexOf(call.name) >= 0 && paceMs() > 0) {
        await pointAt(call);
        if (!await held(run, paceMs())) return;
      }
      /* Settings change only on Apply, so asked-versus-set would misread a proposal. */
      const onSettings = !!(current() && current().route === '#settings');
      if (call.name === 'set_control' && !call.error && !onSettings) noteAsked(run, call, result);
      run.messages.push({role: 'tool', tool_call_id: String(call.id || ''), content: toolResult(result, call.name)});
      if (run !== active || run.stopped) return;
      /* A guess the studio will not make: the run stops on one question
         to the operator, whatever the model would do next. */
      if (result.ask) {
        calls.slice(index + 1).forEach((skipped) => run.messages.push({role: 'tool',
          tool_call_id: String(skipped.id || ''),
          content: JSON.stringify({ok: false, error: 'Not done: the operator was asked first.'})}));
        run.messages.push({role: 'assistant', content: result.ask});
        line('agent', result.ask);
        run.phase = 'idle';
        run.waitingForJob = false;
        paint();
        return;
      }
      if (result.ok) run.toolErrors = 0;
      else run.toolErrors += 1;
      /* A draft waits for the operator: nothing is made here, and the
         run stops with the draft on the screen. */
      if (call.name === 'draft_provider' && result.ok) {
        calls.slice(index + 1).forEach((skipped) => run.messages.push({role: 'tool',
          tool_call_id: String(skipped.id || ''),
          content: JSON.stringify({ok: false, error: 'Not done: the draft waits for the operator.'})}));
        run.phase = 'idle';
        run.waitingForJob = false;
        paint();
        return;
      }
      if (result.blocked) {
        stopRun('This screen holds a picture the agent may not use. Clear it first.', false);
        return;
      }
      if (run.toolErrors >= 3) {
        run.phase = 'idle';
        line('notice', 'The agent stopped after three action errors.');
        return;
      }
    }
    if (readyAfterReads) {
      const after = current();
      if (makeableNow(run)) {
        run.phase = 'ready';
        run.preparedRoute = after.route;
        run.notReadyNotes = 0;
        run.waitingForJob = true;
        paint();
        makeNow();
        return;
      }
    }
    runLoop(run, rounds + 1);
  }

  /* Whether all that is missing is inputs only the operator can give:
     every reason is one of the empty required inputs. Once the model has
     said so, a note would only repeat it; the card's Choose button takes
     over. */
  function onlyOperatorInputs(screen) {
    const inputs = (screen && screen.inputs) || {};
    const empty = Object.keys(inputs).filter((role) => {
      const input = inputs[role] || {};
      return input.required === true && !(input.items || []).length;
    }).length;
    const missing = (screen && screen.missing) || [];
    /* "Choose the picture to edit.", "Add the clip.": a reason about an
       input names what it takes. Anything else (words, a box, a service)
       is the model's to fix. */
    const aboutInput = (text) => /^(choose|add|upload|pick)\b/i.test(String(text).trim()) &&
      /\b(pictures?|clips?|videos?|sounds?|frames?)\b/i.test(String(text));
    return empty > 0 && missing.length > 0 && missing.length <= empty && missing.every(aboutInput);
  }

  /* The screen's own missing list, in words. */
  function missingOf(screen) {
    const items = ((screen && screen.missing) || []).map((item) => cleanText(item, 200).replace(/[\s.;]+$/, ''))
      .filter(Boolean);
    return items.join('; ') || 'something is still missing';
  }

  /* Asked versus set. A refused value is kept as the one asked for; when
     the control is then set to something else, the card says so, and the
     model hears it in the tool result. */
  function noteAsked(run, call, result) {
    const args = call.arguments || {};
    const name = String(args.name || '');
    if (!result || !result.ok) {
      if (name && !(name in run.asked)) run.asked[name] = args.value;
      return;
    }
    const asked = name in run.asked ? run.asked[name] : args.value;
    delete run.asked[name];
    const note = askedNote(name, asked, result.state);
    if (!note) return;
    line('notice', note);
    if (!result.warning) result.warning = note;
  }

  /* The reply ends on its own sentence "Ready." (a summary may come
     before it). "Ready, but do not make it yet." does not end so. */
  function endsReady(text) {
    return /(^|[.!?:\n]\s*)ready[.!]?\s*$/i.test(String(text || ''));
  }

  /* The Agent picks a job only when it knows which one: one it made in
     this conversation, one already on the screen, or one whose id (or
     its first eight characters) the operator wrote in this request.
     Anything else is a guess: the operator is asked instead. */
  const PICK_QUESTION = 'Which picture or clip should I use? Choose it on the card, or reply with its job ID.';
  const UNSEEN_PICTURE = 'I can\'t use that one: it is Private or no longer exists. Untick Private on it, ' +
    'or pick another.';
  function mayPickJob(run, controller, jobId) {
    const id = String(jobId || '').toLowerCase();
    if (!id) return true;
    if ((run.agentMade || []).some((made) => made === id || (id.length >= 6 && made.indexOf(id) === 0))) return true;
    const words = String(run.requestWords || '').toLowerCase();
    if (id.length >= 8 && words.indexOf(id.slice(0, 8)) >= 0) return true;
    const state = controller && controller.readState ? controller.readState() : null;
    return Object.keys((state && state.inputs) || {}).some((role) =>
      ((state.inputs[role] || {}).items || []).some((item) => String(item && item.job_id || '').toLowerCase() === id));
  }

  /* A finished picture into the library, through the operator's own
     Save to library. The picture must be one the Agent may pick (made
     here, on the screen, or named by id), and one it may see now. */
  async function saveToLibrary(run, args) {
    let id = String(args.job_id || '');
    if (id && SHORT_JOB_ID.test(id)) {
      const here = current();
      const full = await fullJobId(run, here && here.controller, id);
      if (!full) return {ok: false, error: 'No such job id.', ask: UNKNOWN_ID, state: {}};
      id = full;
    }
    const name = String(args.name || '').trim();
    if (!id || !name || name.length > 60 ||
        ['character', 'pose', 'outfit', 'location'].indexOf(args.kind) < 0) {
      return {ok: false, error: 'Choose a picture, a library and a name of up to 60 characters.', state: {}};
    }
    const entry = current();
    if (!mayPickJob(run, entry && entry.controller, id)) {
      return {ok: false, error: 'Not saved.', ask: PICK_QUESTION, state: {}};
    }
    try {
      const job = await StudioMac.api.get('/api/agent/jobs/' + encodeURIComponent(id));
      if (!job || job.state !== 'completed' || job.has_result !== true || job.media_type !== 'image') {
        return {ok: false, error: 'That picture cannot be used.', state: {}};
      }
      if (run !== active || run.stopped) return {ok: false, error: 'The run stopped.', state: {}};
      const item = await StudioMac.api.post('/api/jobs/' + encodeURIComponent(id) + '/save-to-assets',
        {kind: args.kind, name: name});
      if (!item || !item.asset_id) return {ok: false, error: 'The picture was not saved.', state: {}};
      run.recipeLibrary[String(item.asset_id)] = args.kind;
      return {ok: true, state: {library: [{id: item.asset_id, kind: args.kind, name: item.display_name}]}};
    } catch (err) {
      return {ok: false, error: 'That picture could not be saved to the library.', state: {}};
    }
  }

  const FULL_JOB_ID = /^[0-9a-f]{32}$/i;
  const SHORT_JOB_ID = /^[0-9a-f]{6,31}$/i;
  /* The most the job list gives at once (api/agent.py agent_jobs le=20). */
  const RESOLVE_LIMIT = 20;
  const UNKNOWN_ID = 'I can\'t find a job with that id. Choose it on the card, or give its full id.';

  /* The one job a short id begins: from this conversation, the screen,
     then the recent jobs the Agent may see. Two or none: no job. */
  async function fullJobId(run, controller, short) {
    const prefix = String(short || '').toLowerCase().trim();
    if (prefix.length < 6) return null;
    const known = (run.agentMade || []).slice();
    const state = controller && controller.readState ? controller.readState() : null;
    Object.keys((state && state.inputs) || {}).forEach((role) => {
      ((state.inputs[role] || {}).items || []).forEach((item) => {
        if (item && item.job_id) known.push(String(item.job_id).toLowerCase());
      });
    });
    let found = known.filter((id) => id.indexOf(prefix) === 0);
    if (!found.length) {
      try {
        const answer = await StudioMac.api.get('/api/agent/jobs?media=any&limit=' + RESOLVE_LIMIT);
        found = ((answer && answer.items) || []).map((item) => String(item.job_id || '').toLowerCase())
          .filter((id) => id.indexOf(prefix) === 0);
      } catch (err) {
        return null;
      }
    }
    const unique = found.filter((id, index) => found.indexOf(id) === index);
    return unique.length === 1 ? unique[0] : null;
  }

  /* What to remove must be named: "something distracting" is a guess. */
  function vagueThing(value) {
    const text = String(value || '').trim();
    return !text || /\b(something|anything|stuff|whatever|distracting|unwanted|it)\b/i.test(text);
  }

  /* Pace (Admin > Agent): how long each on-screen step is held. */
  const PACE_MS = {fast: 0, normal: 700, slow: 2000};
  const STEP_CALLS = ['open_screen', 'open_section', 'set_mode', 'set_control', 'pick_input', 'clear_input'];
  function paceMs() {
    return PACE_MS[preferences().pace] || 0;
  }

  /* The control a step changed is marked on the screen. */
  async function pointAt(call) {
    const target = targetOf(call);
    const entry = current();
    if (!target || !target.control || !entry || !entry.controller ||
        typeof entry.controller.highlight !== 'function') return;
    try {
      await entry.controller.highlight(target.control);
    } catch (err) { /* pointing is a help, never a failure */ }
  }

  /* Wait, in short slices, so Stop is felt at once. False: the run ended. */
  async function held(run, ms) {
    for (let waited = 0; waited < ms; waited += 100) {
      if (run !== active || run.stopped) return false;
      await new Promise((resolve) => global.setTimeout(resolve, Math.min(100, ms - waited)));
    }
    return !(run !== active || run.stopped);
  }

  /* The open screen is one the Agent filled, ready, and not made yet. */
  function makeableNow(run) {
    const entry = current();
    const state = entry && entry.controller ? entry.controller.readState() : null;
    return !!(entry && state && state.ready === true && entry.route !== '#settings' && run.touched[entry.route] &&
      allowedRoutes().indexOf(entry.route) >= 0 && !madeAlready(run, state));
  }

  /* Every screen made in this request (not only the last): the same
     prepared screen is never made twice; A, B, then A again is not
     made again either. A changed screen is a new one. */
  function madeAlready(run, screen) {
    return (run.madeKeys || []).indexOf(screenKey(screen)) >= 0;
  }

  /* A key of what the screen holds, to tell a made job from a changed one. */
  function screenKey(screen) {
    try {
      return JSON.stringify(snapshotOf(screen));
    } catch (err) {
      return '';
    }
  }

  /* The screen may become ready by hand (the operator picks the picture
     the card asked for): Make then moves onto the card. A screen that is
     no longer ready takes it away again. */
  function syncReady(run, entry, screen) {
    if (!run || run.stopped || run.abort || run.making || !entry || !screen) return;
    /* Settings has proposals, not jobs. It never enters the Ready/Make
       state even though it uses the same Agent seam as job screens. */
    if (entry.route === '#settings') return;
    if (!run.touched[entry.route] || allowedRoutes().indexOf(entry.route) < 0) return;
    if (run.phase === 'idle' && screen.ready === true && !madeAlready(run, screen)) {
      run.phase = 'ready';
      run.preparedRoute = entry.route;
    } else if (run.phase === 'ready' && screen.ready !== true) {
      run.phase = 'idle';
    }
  }

  function leavesReadyScreen(run, call) {
    if (preferences().auto_make === false) return false;
    if (['open_screen', 'write_recipe'].indexOf(call.name) < 0) return false;
    const entry = current();
    if (!entry || !entry.controller || entry.route === '#settings' || !run.touched[entry.route]) return false;
    const target = String((call.arguments || {}).route || '');
    if (call.name === 'open_screen' && target === entry.route) return false;
    const screen = entry.controller.readState();
    if (!screen || screen.ready !== true || madeAlready(run, screen)) return false;
    return !(run.leaveWarned && run.leaveWarned[screenKey(screen)]);
  }

  /* A new Run on brings its own engines and sizes: the answer carries the
     screen after it settled, never the old service's choices. */
  async function checkedSet(controller, name, value) {
    const result = await controller.setControl(name, value);
    if (!result || !result.ok) return result;
    let state = (result && result.state) || controller.readState();
    for (let waited = 0; name === 'service' && waited < 2000; waited += 200) {
      await new Promise((resolve) => global.setTimeout(resolve, 200));
      const next = controller.readState();
      const same = JSON.stringify(next) === JSON.stringify(state);
      state = next;
      if (same && waited >= 400) break;
    }
    return Object.assign({}, result, {state: state});
  }

  function jobMessage(job, failed) {
    if (!failed) return 'The job ' + cleanText(job.job_id, 64) + ' finished. Look at the operator\'s ' +
      'request: if it named another step ("then animate it"), do that step now with this job id. ' +
      'If every step it named is made, say "Done." and stop.';
    return JSON.stringify({state: 'failed', code: cleanText(job.code || 'failed', 80),
      message: cleanText(job.message || 'The job failed.', 240),
      note: 'Tell the operator. Do not retry or change the engine unless they ask.'});
  }

  function watchJob(run, jobId) {
    if (!run.jobs[jobId]) return;
    const poll = async () => {
      if (run !== active || run.stopped || !run.jobs[jobId]) return;
      const entry = run.jobs[jobId];
      if (entry.card) {
        const answer = await cardResult(jobId);
        if (run !== active || run.stopped || !run.jobs[jobId]) return;
        if (answer.again) { run.jobs[jobId].timer = global.setTimeout(poll, 3000); return; }
        delete run.jobs[jobId];
        if (answer.cancelled || answer.gone) {
          run.waitingForJob = false;
          run.phase = 'idle';
          line('notice', answer.cancelled ? 'The card was stopped.' : 'The card is unavailable: there is nothing to wait for.');
          paint();
          return;
        }
        if (answer.failed) {
          const message = answer.message || 'The card could not be made.';
          run.messages.push({role: 'user', content: jobMessage({code: answer.code || 'failed', message: message}, true)});
          run.waitingForJob = false;
          run.phase = 'idle';
          line('notice', 'The job failed: ' + cleanText(message, 200) + ' Say what to do next.');
          paint();
          return;
        }
        const job = answer.job;
        const finalId = String(job && job.job_id || '');
        if (!finalId) { run.phase = 'idle'; return; }
        run.submitted = (run.submitted || 0) + 1;
        run.madeIds = (run.madeIds || []).concat([finalId]);
        run.agentMade = (run.agentMade || []).concat([finalId.toLowerCase()]);
        run.messages.push({role: 'user', content: jobMessage(job, false)});
        line('notice', 'The card is finished: the job ' + cleanText(finalId, 64) + ' finished.');
        if (run.waitingForJob && !Object.keys(run.jobs).length && preferences().auto_make !== false) {
          run.waitingForJob = false;
          runLoop(run, 0);
        }
        return;
      }
      let job;
      try {
        job = await StudioMac.api.get('/api/agent/jobs/' + encodeURIComponent(jobId));
      } catch (err) {
        if (err.status === 404) delete run.jobs[jobId];
        else run.jobs[jobId].timer = global.setTimeout(poll, 3000);
        return;
      }
      const status = String(job && job.state || '').toLowerCase();
      if (status === 'completed' || status === 'failed') {
        delete run.jobs[jobId];
        /* The result is kept for the next turn the operator starts. The
           panel never starts a turn on its own: that would send words to
           the model (and ask for consent) while the operator is busy
           elsewhere. */
        run.messages.push({role: 'user', content: jobMessage(job, status === 'failed')});
        line('notice', status === 'completed' ? 'The job ' + jobId + ' finished.' : 'The job failed: ' +
          cleanText(job.message || job.code || 'no reason given', 200) + ' Say what to do next.');
        /* A failed job ends the run: never a retry or another engine by
           itself. The operator says what next. */
        if (status === 'failed') {
          run.waitingForJob = false;
          run.phase = 'idle';
          paint();
          return;
        }
        /* With Make without asking on, a chain the Agent paused carries on
           by itself (the words already went with the operator's consent). */
        if (run.waitingForJob && !Object.keys(run.jobs).length && preferences().auto_make !== false) {
          run.waitingForJob = false;
          runLoop(run, 0);
        }
        return;
      }
      if (status === 'cancelled') {
        delete run.jobs[jobId];
        run.phase = 'idle';
        line('notice', 'The job was cancelled.');
        return;
      }
      run.jobs[jobId].timer = global.setTimeout(poll, 3000);
    };
    run.jobs[jobId].timer = global.setTimeout(poll, 3000);
  }

  async function cardResult(cardId) {
    let card;
    try { card = await StudioMac.api.get('/api/cards/' + encodeURIComponent(cardId)); }
    catch (err) { return err && err.status === 404 ? {gone: true} : {again: true}; }
    const status = String(card && card.state || '').toLowerCase();
    if (status === 'failed') return {failed: true, code: card && card.code, message: card && card.message};
    if (status === 'cancelled') return {cancelled: true};
    if (status !== 'completed' || !card || !card.job_id) return {again: true};
    try { return {job: await StudioMac.api.get('/api/agent/jobs/' + encodeURIComponent(String(card.job_id)))}; }
    catch (err) { return err && err.status === 404 ? {gone: true} : {again: true}; }
  }

  function submitted(detail) {
    if (!active || active.stopped || !detail || (!detail.jobId && !detail.cardId)) return;
    const id = String(detail.jobId || detail.cardId);
    if (active.jobs[id]) return;
    active.submitted = (active.submitted || 0) + 1;
    if (detail.jobId) {
      active.madeIds = (active.madeIds || []).concat([id]);
      active.agentMade = (active.agentMade || []).concat([id.toLowerCase()]);
    }
    active.jobs[id] = {timer: null, card: !!detail.cardId && !detail.jobId};
    watchJob(active, id);
  }

  async function makeNow() {
    const run = active;
    const entry = current();
    const screen = entry && entry.controller ? entry.controller.readState() : null;
    if (!canGo(run, screen, entry && entry.route) || run.making) {
      line('notice', 'Nothing to make yet.');
      return;
    }
    run.making = true;
    paint();
    /* The screen as it is made, read before Make; it is remembered only
       when a job really went out (a failed Make is not a made screen). */
    const key = screenKey(screen);
    const sent = run.submitted || 0;
    try {
      await entry.controller.make();
      if ((run.submitted || 0) > sent) {
        run.phase = 'idle';
        run.madeKeys = (run.madeKeys || []).concat([key]);
        run.madeRoutes = (run.madeRoutes || []).concat([entry.route]);
        run.makes = (run.makes || 0) + 1;
      } else {
        run.waitingForJob = false;
        line('notice', 'Nothing was made.');
      }
    } catch (err) {
      line('notice', StudioMac.api.messageOf(err));
    } finally {
      run.making = false;
      paint();
    }
  }

  function cancelJobs(run) {
    Object.keys(run.jobs).forEach((id) => {
      const job = run.jobs[id];
      if (job.timer) global.clearTimeout(job.timer);
      StudioMac.api.post((job.card ? '/api/cards/' : '/api/jobs/') + encodeURIComponent(id) + '/cancel', {}).catch(() => {});
    });
    run.jobs = {};
  }

  function stopRun(message, cancel) {
    const run = active;
    if (!run) return;
    run.stopped = true;
    if (run.abort) run.abort.abort();
    if (cancel !== false) cancelJobs(run);
    run.phase = 'idle';
    run.consent = false;
    run.preparedRoute = '';
    run.abort = null;
    if (message) line('notice', message);
    paint();
  }

  function clearPanel() {
    /* Clearing the panel only empties it: a job that is still being made,
       by hand or by the panel, keeps going. Stop is the way to stop. */
    if (active) stopRun('', false);
    active = makeRun();
    panel.lines = [];
    panel.choices.textContent = '';
    paint();
  }

  /* The patterns of a key, from the Mac. Without them nothing is sent. */
  async function keyPatterns() {
    if (!optionsPromise) optionsPromise = ui.advisor.options().catch(() => null);
    const options = await optionsPromise;
    if (!options) optionsPromise = null;
    return options && options.agent && Array.isArray(options.agent.key_patterns)
      ? options.agent.key_patterns : null;
  }

  async function applyNow() {
    const run = active;
    const entry = current();
    const proposal = run && run.proposal;
    if (!proposal || !entry || entry.route !== '#settings' || !entry.controller.apply) {
      line('notice', 'Nothing to apply.');
      return;
    }
    run.proposal = null;
    const result = await entry.controller.apply(proposal.name, proposal.value);
    if (!result || !result.ok) {
      line('notice', (result && result.error) || 'That could not be applied.');
      return;
    }
    line('notice', 'Applied: ' + proposal.label + ' is now ' + proposal.to + '.');
    run.messages.push({role: 'user', content: 'Applied: ' + proposal.label + ' is now ' + proposal.to + '.'});
    if (!run.abort) runLoop(run, 0);
  }

  /* The words of the operator go out through this one door. The text box
     gives them; the two answers under a question of the Agent bring one
     word of their own. The Send button and the Enter key give no words,
     so the text of the box is used. */
  async function send(answer) {
    const submittedDraft = typeof answer === 'string' ? answer : draft;
    const text = submittedDraft.trim();
    if (!text) return;
    /* The provider of the Agent is read before the words of the
       operator: a provider this Mac may not use is said so, and the
       words of the operator are kept as they are. */
    if (providerCheckPending) return;
    providerCheckPending = true;
    let status;
    try {
      status = await refreshProviderState();
    } finally {
      providerCheckPending = false;
    }
    if (status && !status.allowed) {
      line('notice', 'The Agent cannot run yet: ' +
        (status.reason || 'the saved provider is not usable in this edition.'));
      return;
    }
    /* The operator may have kept typing while the provider was checked.
       Only take away the words that were actually submitted. */
    if (draft === submittedDraft) {
      draft = '';
      if (panel && panel.input) panel.input.value = '';
    }
    /* A key never goes further than this: it is not shown, not kept and
       not sent. */
    const patterns = await keyPatterns();
    if (!patterns) {
      line('notice', 'The agent is not ready yet. Try again in a moment.');
      return;
    }
    if (looksLikeKey(text, patterns)) {
      line('notice', KEY_NOTICE);
      return;
    }
    if (isApplyWord(text) && active && active.proposal) {
      line('operator', text);
      await applyNow();
      paint();
      return;
    }
    if (!active || active.stopped) active = makeRun();
    const run = active;
    const entry = current();
    const screen = entry && entry.controller ? entry.controller.readState() : null;
    syncReady(run, entry, screen);
    if (isGoWord(text)) {
      if (canGo(run, screen, entry && entry.route)) {
        line('operator', text);
        await makeNow();
      } else {
        line('notice', 'Nothing to make yet.');
      }
      paint();
      return;
    }
    line('operator', text);
    /* A new request: its own made screens, its own six makes. */
    run.madeKeys = [];
    run.madeRoutes = [];
    run.madeIds = [];
    run.requestWords = text;
    run.makes = 0;
    run.leaveWarned = {};
    run.notReadyNotes = 0;
    run.settingsActed = false;
    run.advice = false;
    /* Hand edits since the agent stopped go first, so it keeps them. */
    let words = cleanText(text);
    if (screen && entry && !run.abort && run.phase !== 'working') {
      const changes = changesSince(run.snapshot, snapshotOf(screen));
      if (changes) words = changes + '\n' + words;
      run.snapshot = null;
    }
    run.messages.push({role: 'user', content: words});
    if (run.abort || run.phase === 'working') run.pending = true;
    else runLoop(run, 0);
    paint();
  }

  /* The words of the engine line: the service the Agent runs on, and
     where the words of the operator go. The name of the model is in
     Settings, and stays there. */
  function engineText(label, local) {
    if (local) return 'Runs on this Mac';
    return 'Uses ' + (label || 'the service you have chosen') + ' · your words leave this Mac';
  }

  /* The engine line, read again only when the saved service or model
     changed. */
  async function paintEngine() {
    if (!panel || !panel.engine) return;
    const key = settingKey();
    if (panel.engineKey === key) return;
    panel.engineKey = key;
    const values = preferences();
    let text = '';
    try {
      const info = await providerInfo(values.provider);
      /* Only a custom service the Mac says is on this network keeps the
         words at home; every other one sends them away. */
      text = engineText(info.label, values.provider === 'custom' && info.customLocal === true);
    } catch (err) {
      text = engineText(values.provider, false);
    }
    /* A newer setting may have been painted while this one was read. */
    if (panel.engineKey === key) panel.engine.textContent = text;
  }

  /* The two answers under a yes/no question of the Agent: they are the
     words of the operator, and they go out the way the Send button
     sends them. */
  function quickAnswers() {
    const row = ui.el('div', 'row agent-quick');
    const yes = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Yes', () => send('Yes'));
    yes.setAttribute('data-testid', 'agent-quick-yes');
    row.appendChild(yes);
    const no = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'No', () => send('No'));
    no.setAttribute('data-testid', 'agent-quick-no');
    row.appendChild(no);
    return row;
  }

  /* One line of the conversation: the words of the reply with their
     marks, a button when the line points at a place, and a way to see
     the rest of a reply that did not fit. */
  function renderLine(item) {
    const words = item.expanded ? item.full : item.text;
    if (item.target) {
      const node = ui.el('button', 'agent-line agent-line--' + item.kind + ' agent-line--link');
      node.type = 'button';
      node.textContent = words;
      node.addEventListener('click', () => showTarget(item.target));
      return node;
    }
    const node = ui.el('div', 'agent-line agent-line--' + item.kind);
    if (item.kind === 'agent') {
      node.appendChild(markdownNodes(words, openRoute));
    } else {
      node.textContent = words;
    }
    if (item.cut && !item.expanded) {
      node.appendChild(makeNode('span', 'agent-cut', '…'));
      const more = ui.button('ds-btn ds-btn--ghost ds-btn--sm', 'Show more', () => {
        item.expanded = true;
        paint();
      });
      more.setAttribute('data-testid', 'agent-show-more');
      node.appendChild(more);
    } else if (item.hard && item.expanded) {
      node.appendChild(makeNode('span', 'agent-cut', '…'));
    }
    /* The newest line of the Agent may be answered with one word: the
       two answers are under it, and under no other line. */
    if (latest() === item && item.kind === 'agent' && asksYesOrNo(words)) {
      node.appendChild(quickAnswers());
    }
    return node;
  }

  /* The newest line of the conversation. */
  function latest() {
    if (!panel || !panel.lines.length) return null;
    return panel.lines[panel.lines.length - 1];
  }

  /* A screen named in the words: the panel opens it the way a link
     line opens a place. */
  function openRoute(route) {
    showTarget({route: route, control: ''});
  }

  function paint() {
    if (!panel) return;
    paintEngine();
    paintStarters();
    const run = active || makeRun();
    ui.clear(panel.linesHost);
    panel.lines.forEach((item) => {
      panel.linesHost.appendChild(renderLine(item));
    });
    ui.clear(panel.ready);
    const notice = providerNotice();
    if (notice) panel.ready.appendChild(notice);
    if (run.proposal) {
      const card = ui.el('section', 'agent-ready card');
      card.setAttribute('data-testid', 'agent-apply-card');
      card.appendChild(ui.el('h3', 'section-title', 'Apply this change?'));
      card.appendChild(ui.el('p', '', run.proposal.label + ': ' + (run.proposal.from || '—') +
        ' \u2192 ' + (run.proposal.to || '—')));
      card.appendChild(ui.button('ds-btn ds-btn--primary', 'Apply', applyNow));
      card.appendChild(ui.button('ds-btn ds-btn--ghost', 'Not now', () => {
        run.proposal = null;
        paint();
      }));
      panel.ready.appendChild(card);
    }
    if (run.draft) {
      /* A provider draft waits for the operator. The panel says only
         that a draft is there: what it would do is said in Settings,
         in the review of the draft itself. */
      const card = ui.el('section', 'agent-ready card');
      card.setAttribute('data-testid', 'agent-draft-card');
      card.appendChild(ui.el('h3', 'section-title', 'A provider draft is ready'));
      card.appendChild(ui.el('p', '',
        'The operator reviews it in Settings, tests it and saves it by hand.'));
      card.appendChild(ui.button('ds-btn ds-btn--primary', 'Review in Settings', reviewDraft));
      card.appendChild(ui.button('ds-btn ds-btn--ghost', 'Not now', () => {
        run.draft = null;
        paint();
      }));
      panel.ready.appendChild(card);
    }
    const entry = current();
    const screen = entry && entry.controller ? entry.controller.readState() : null;
    syncReady(run, entry, screen);
    panel.cardKey = screen ? screenKey(screen) : '';
    if (entry && entry.route !== '#settings' && screen && !run.stopped && run.touched[entry.route] &&
        ALLOWED_ROUTES.indexOf(entry.route) >= 0) {
      panel.ready.appendChild(jobCard(run, entry, screen));
    }
    panel.input.value = draft;
    /* A new line brings the conversation to its newest line, once the
       cards below it are drawn; a repaint without one leaves the reader
       where they are. */
    if (panel.lines.length !== panel.shownLines) {
      panel.shownLines = panel.lines.length;
      panel.linesHost.scrollTop = panel.linesHost.scrollHeight;
    }
    /* Stop is there while there is anything to stop: a turn, a Ready
       screen, or a job of this run still on its way. */
    const busy = !(run.phase === 'idle' && !run.abort && !Object.keys(run.jobs || {}).length);
    panel.stop.hidden = !busy;
    syncToggles();
  }

  /* The job card: one row per mode, set control and input, then the
     service and the status. A row points at its field; a missing input the
     operator must give has its own button. Make lives here once ready. */
  function jobCard(run, entry, screen) {
    const route = entry.route;
    const card = ui.el('section', 'agent-ready card');
    card.setAttribute('data-testid', 'agent-job-card');
    const ready = canGo(run, screen, route);
    card.appendChild(ui.el('h3', 'section-title', (ready ? 'Ready' : 'Job') + ' · ' + (ROUTE_NAMES[route] || '')));
    const list = ui.el('div', 'definition-list');
    jobCardRows(screen).forEach((item) => {
      const row = ui.el('div', 'definition-row');
      row.setAttribute('data-testid', 'agent-job-row');
      row.appendChild(ui.el('span', 'definition-term', item.label));
      row.appendChild(ui.el('span', 'definition-value', item.value || '—'));
      if (item.name) {
        const target = {route: route, control: item.name};
        row.classList.add('agent-line--link');
        row.setAttribute('role', 'button');
        row.setAttribute('tabindex', '0');
        row.addEventListener('click', () => showTarget(target));
        row.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') showTarget(target);
        });
      }
      if (item.needed) {
        row.appendChild(ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Choose ' + String(item.label).toLowerCase(),
          () => showTarget({route: route, control: item.name})));
      }
      if (item.kind === 'status') row.setAttribute('data-testid', 'agent-job-status');
      list.appendChild(row);
    });
    card.appendChild(list);
    if (ready) card.appendChild(ui.button('ds-btn ds-btn--primary', 'Make', makeNow));
    return card;
  }

  /* A screen changed by hand repaints the card; nothing else is redrawn
     unless the screen moved. */
  function watchScreen() {
    if (!panel || !panel.node.classList.contains('is-open')) return;
    const entry = current();
    const screen = entry && entry.controller ? entry.controller.readState() : null;
    const key = screen ? screenKey(screen) : '';
    if (key !== panel.cardKey) paint();
  }

  function toggle() {
    if (!panel) return;
    panel.node.classList.toggle('is-open');
    const shell = document.getElementById('app-shell');
    if (shell) shell.classList.toggle('agent-panel-open', panel.node.classList.contains('is-open'));
    /* The panel is opened: the provider of the Agent is read now, and
       the operator is told at once when it may not be used here. */
    if (panel.node.classList.contains('is-open')) {
      panel.engineKey = null;
      Promise.resolve(reloadPreferences()).catch(() => null)
        .then(() => refreshProviderState())
        .then(() => paint()).catch(() => {});
    }
    syncToggles();
  }

  /* Escape closes the panel, when the operator is inside it. */
  function closePanel() {
    if (!panel || !panel.node.classList.contains('is-open')) return;
    toggle();
  }

  /* The empty panel: four ways to start. Each one fills the input with
     a sentence the operator may change; none of them sends. */
  const STARTERS = [
    {label: 'Make a picture', words: 'I want to make a picture of …'},
    {label: 'Change a picture', words: 'I want to change a picture I already made: …'},
    {label: 'Make a clip', words: 'I want to make a clip of …'},
    {label: 'Ask a question', words: 'I have a question about …'}
  ];

  function paintStarters() {
    if (!panel || !panel.starters) return;
    const hidden = panel.lines.length > 0;
    /* The starters are drawn once: a repaint that changes nothing must
       not take the focus away from the button under the operator's
       finger. */
    if (panel.startersBuilt && panel.starters.hidden === hidden) return;
    panel.startersBuilt = true;
    panel.starters.hidden = hidden;
    ui.clear(panel.starters);
    if (hidden) return;
    STARTERS.forEach((starter) => {
      const button = ui.button('agent-starter', starter.label, () => {
        draft = starter.words;
        panel.input.value = draft;
        panel.input.focus();
      });
      button.setAttribute('data-testid', 'agent-starter');
      panel.starters.appendChild(button);
    });
  }

  function syncToggles() {
    const open = panel && panel.node.classList.contains('is-open');
    document.querySelectorAll('[data-agent-toggle]').forEach((node) => node.setAttribute('aria-pressed', open ? 'true' : 'false'));
  }

  function paintToggles() {
    const rail = document.querySelector('#desktop-rail .rail-list');
    if (rail && !rail.querySelector('[data-agent-toggle]')) {
      const button = ui.button('rail-item agent-toggle', 'Agent', toggle, {icon: 'curator'});
      button.setAttribute('data-agent-toggle', 'rail');
      rail.appendChild(button);
    }
    const dock = document.querySelector('#phone-dock .dock-list');
    if (dock && !dock.querySelector('[data-agent-toggle]')) {
      const button = ui.button('dock-item agent-toggle', 'Agent', toggle, {icon: 'curator'});
      button.setAttribute('data-agent-toggle', 'dock');
      dock.appendChild(button);
    }
    syncToggles();
  }

  function mount() {
    if (panel) return;
    const shell = document.getElementById('app-shell');
    if (!shell) return;
    const node = ui.el('aside', 'agent-panel');
    node.id = 'agent-panel';
    node.setAttribute('aria-label', 'Agent');
    const head = ui.el('div', 'agent-panel-head');
    head.appendChild(ui.el('h2', 'section-title', 'Agent'));
    head.appendChild(ui.iconButton('close', 'Close Agent', toggle));
    node.appendChild(head);
    /* Which service the Agent runs on, and where the words of the
       operator go, so they never have to guess where a refusal came
       from. */
    const engine = ui.el('p', 'settings-note agent-engine', '');
    engine.setAttribute('data-testid', 'agent-engine');
    node.appendChild(engine);
    /* The empty panel: four ways to start. */
    const starters = ui.el('div', 'agent-starters');
    starters.setAttribute('data-testid', 'agent-starters');
    node.appendChild(starters);
    const linesHost = ui.el('div', 'agent-lines');
    linesHost.setAttribute('aria-live', 'polite');
    node.appendChild(linesHost);
    const choices = ui.el('div', 'agent-choices');
    node.appendChild(choices);
    const ready = ui.el('div', 'agent-ready-host');
    node.appendChild(ready);
    const composer = ui.el('div', 'agent-composer');
    const input = ui.el('textarea', 'textarea');
    input.rows = 3;
    input.maxLength = 8000;
    input.placeholder = 'Ask or tell the Agent what to make';
    input.addEventListener('input', () => { draft = input.value; });
    input.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter') return;
      /* A word that is still being composed is not a word yet. */
      if (event.isComposing) return;
      /* Shift+Enter is a new line; every other Enter sends. */
      if (event.shiftKey) return;
      event.preventDefault();
      send();
    });
    composer.appendChild(input);
    const actions = ui.el('div', 'row');
    actions.appendChild(ui.button('ds-btn ds-btn--primary', 'Send', send));
    const stop = ui.button('ds-btn ds-btn--secondary', 'Stop', () => stopRun('Stopped.', true));
    actions.appendChild(stop);
    actions.appendChild(ui.button('ds-btn ds-btn--ghost', 'Clear', clearPanel));
    composer.appendChild(actions);
    node.appendChild(composer);
    /* Escape closes the panel, when the operator is inside it. */
    node.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closePanel();
    });
    shell.appendChild(node);
    panel = {node: node, lines: [], linesHost: linesHost, choices: choices, ready: ready, input: input, stop: stop,
      engine: engine, engineKey: null, starters: starters, startersBuilt: false};
    active = makeRun();
    if (state && state.loadPreferences) state.loadPreferences().catch(() => {});
    if (StudioMac.agentEvents) StudioMac.agentEvents.on('jobSubmitted', submitted);
    global.addEventListener('hashchange', () => {
      if (agentNavigating) {
        /* The Recipe screen has no seam of its own: the navigation the
           agent made ends here, and the run is not paused. */
        if (StudioMac.router.currentRoute() === '#recipe') agentNavigating = false;
        /* Settings is where a provider draft is reviewed: the
           navigation the agent made ends here too. */
        if (StudioMac.router.currentRoute() === '#settings') agentNavigating = false;
        return;
      }
      if (!active) return;
      if (active.phase === 'working') {
        stopRun('Paused — you switched screens.', false);
      } else if (active.phase === 'ready') {
        active.phase = 'idle';
        active.preparedRoute = '';
        paint();
      }
    });
    global.addEventListener('pagehide', () => { if (active && active.abort) active.abort.abort(); });
    paintToggles();
    paint();
    if (global.setInterval) global.setInterval(watchScreen, 1000);
  }

  StudioMac.agentPanel = {mount: mount, paintToggles: paintToggles, toggle: toggle};
})(window);
