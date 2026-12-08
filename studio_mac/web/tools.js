/* Studio Mac — Tools: the tools that are not Create, Gallery or
   Libraries. The tiles come from the registry: the server decides which
   tools exist, what they are called and whether they can run right
   now. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* The tools that live on this screen, grouped by what you are working
     on, most used first. Each group has its own colour (tool-group--*).

     Create, Gallery and Libraries are the other three places of the
     dock, and Prompts is a card of the Libraries: a tile here would be
     a second way to the same place, and two ways to one place is how a
     studio grows too many doors. */
  const GROUPS = [
    {hue: 'picture', title: 'Pictures',
      tools: ['photo-edits', 'cutout', 'describe', 'upscale', 'crop']},
    {hue: 'video', title: 'Video',
      tools: ['animate', 'edit-video', 'title-card', 'frame']},
    {hue: 'people', title: 'People and cards',
      tools: ['ref-card', 'card-builder', 'recipes']},
    {hue: 'sound', title: 'Sound',
      tools: ['clean-voice', 'add-sound']}
  ];

  /* Recipes is not in the registry, so its name and its hint are set
     here, at the source. */
  const RECIPES_TOOL = {
    id: 'recipes', label: 'Recipes', route: '#recipe',
    hint: 'Plan several shots and make them in order'
  };

  /* Where a tool runs, in four plain words. The order is the order of
     caution: when a tool may run in more than one place, the most
     careful word is the one that is shown. */
  const PLACES = {
    mac: {rank: 0, label: 'On this Mac',
      title: 'Free, and nothing leaves this Mac.'},
    net: {rank: 1, label: 'On your network',
      title: 'Runs on another machine of yours. Nothing goes to a company.'},
    key: {rank: 2, label: 'Uses your key',
      title: 'Sends the work to a service you turned on, with your own key.'},
    pay: {rank: 3, label: 'Costs money',
      title: 'The service you turned on bills each run.'}
  };

  /* The quiet line under the pill: what else this tool may use, when
     that is more careful than where it runs by default. */
  const ALSO = {
    net: 'Can use your network',
    key: 'Can use your key',
    pay: 'Can use paid services'
  };

  /* The title of that line: where the tool runs, and that the operator
     may choose otherwise. */
  const ALSO_TITLE = {
    mac: 'Runs on this Mac unless you pick another service.',
    net: 'Runs on your network unless you pick another service.',
    key: 'Runs with your key unless you pick another service.'
  };

  /* The place of one service for one work. A service on this Mac or in
     the browser, that keeps everything local, is on this Mac. Anything
     else leaves the Mac, and it costs money when it says a price. */
  function servicePlace(spec, capabilityId) {
    if (!spec) return 'key';
    const cost = String(spec.cost_hint || '');
    const priced = /\$|\bpaid\b/i.test(cost);
    const here = (spec.kind === 'local' || spec.kind === 'browser') &&
      spec.privacy_class === 'local_only';
    if (here && !priced) return 'mac';
    /* A machine of the operator's own, on the house network or the
       tailnet: the privacy class says so, never the connector's id. */
    const own = spec.kind === 'local' &&
      (spec.privacy_class === 'private_network' || spec.privacy_class === 'tailnet');
    if (own && !priced) return 'net';
    const caps = Array.isArray(spec.capabilities) ? spec.capabilities : [];
    const cap = caps.filter((item) => item && item.id === capabilityId)[0];
    if (priced && !(cap && cap.free === true)) return 'pay';
    return 'key';
  }

  /* The services that may do the work of a tool, in the order this
     Mac publishes them. The server says which of them may run the work
     right now; when it says nothing, the services that publish the
     capability are the ones of the tool. Recipes can use any service
     that is on. */
  function servicesOf(tool, connectors) {
    const all = Array.isArray(connectors) ? connectors : [];
    const ids = Array.isArray(tool && tool.connector_ids) ? tool.connector_ids : [];
    const work = tool && tool.capability;
    let specs = all.filter((spec) => spec && ids.indexOf(spec.id) >= 0);
    if (!specs.length && work) {
      specs = all.filter((spec) => spec && Array.isArray(spec.capabilities) &&
        spec.capabilities.some((cap) => cap && cap.id === work));
    }
    if (!specs.length && !work) {
      specs = all.filter((spec) => spec && spec.enabled !== false &&
        Array.isArray(spec.capabilities) && spec.capabilities.length);
    }
    return specs.filter((spec) => spec && spec.enabled !== false);
  }

  /* The screen a tool opens on, as the preferences name it: the route
     without its '#', and the dashes of the name as underscores. */
  function screenKeyOf(tool) {
    return String((tool && tool.route) || '')
      .replace(/^#/, '').replace(/-/g, '_');
  }

  /* The service the operator saved for that screen in Settings, when
     this Mac still offers it for the tool. */
  function savedServiceOf(tool, services, preferences) {
    const saved = (preferences && preferences.run_on_by_screen) || null;
    const id = saved ? saved[screenKeyOf(tool)] : null;
    if (!id) return null;
    return services.filter((spec) => spec && spec.id === String(id))[0] || null;
  }

  /* The service a tool runs on by default.

     The same rule the screens use when they open: the service the
     operator saved for that screen in Settings, when this Mac offers
     it, and otherwise the first service this Mac publishes that can
     do the work. */
  function defaultService(tool, services, preferences) {
    if (!services.length) return null;
    return savedServiceOf(tool, services, preferences) || services[0];
  }

  /* The run-place of a tool: where it runs BY DEFAULT, and what else
     it may use when that is more careful than the default.

     The pill is the default. The quiet line under it says that another
     service may be used, and names the most careful of them. Null when
     nothing says. */
  function runPlaces(tool, connectors, preferences) {
    const prefs = preferences === undefined ? state.preferences() : preferences;
    const work = tool && tool.capability;
    const services = servicesOf(tool, connectors);
    if (!services.length) {
      return {
        place: /^browser_/.test(String(work || '')) ? 'mac' : null,
        also: null,
        alsoText: '',
        alsoTitle: ''
      };
    }
    const chosen = defaultService(tool, services, prefs);
    const place = servicePlace(chosen, work);
    /* The most careful of the other services: the one that would cost
       the most, if the operator were to pick it. */
    let also = null;
    services.forEach((spec) => {
      if (chosen && spec.id === chosen.id) return;
      const other = servicePlace(spec, work);
      if (!also || PLACES[other].rank > PLACES[also].rank) also = other;
    });
    const cautious = (also && PLACES[also].rank > PLACES[place].rank) ? also : null;
    return {
      place: place,
      also: cautious,
      alsoText: cautious ? ALSO[cautious] : '',
      alsoTitle: cautious ? (ALSO_TITLE[place] || '') : ''
    };
  }

  /* The run-place of a tool, from what the server says about its
     services: null when nothing says. */
  function runPlace(tool, connectors) {
    return runPlaces(tool, connectors).place;
  }

  /* The tool a job belongs to, by the id of the tool list. */
  function jobTool(job) {
    const id = StudioMac.state.jobToolId
      ? StudioMac.state.jobToolId(job)
      : String((job && job.tool_id) || '');
    return id.replace(/_/g, '-');
  }

  /* A job that is Private, or was made from one, never lends its
     picture: the Mac says so with the same flag the Gallery reads. */
  function isPrivate(job) {
    return Boolean(job && (job.private === true ||
      /^private$/i.test(String(job.privacy || ''))));
  }

  /* The tools used most recently, newest first: one entry for each
     tool, with the small picture of its last finished result. A result
     that is Private gives no picture, and nothing of it is looked at. */
  function recentTools(jobs, shown, limit) {
    const known = {};
    (shown || []).forEach((tool) => { known[tool.id] = tool; });
    const seen = {};
    const found = [];
    const list = (Array.isArray(jobs) ? jobs : []).slice().sort((a, b) =>
      String((b && (b.completed_at || b.created_at)) || '')
        .localeCompare(String((a && (a.completed_at || a.created_at)) || '')));
    list.forEach((job) => {
      if (found.length >= (limit || 3)) return;
      if (!job || job.state !== 'completed') return;
      const id = jobTool(job);
      if (!known[id] || seen[id]) return;
      seen[id] = true;
      let thumb = '';
      if (!isPrivate(job)) {
        const art = (Array.isArray(job.artifacts) ? job.artifacts : [])
          .filter((item) => item && item.thumbnail_url)[0];
        thumb = art ? art.thumbnail_url : '';
      }
      found.push({tool: known[id], thumb: thumb, at: job.completed_at || job.created_at || ''});
    });
    return found;
  }

  /* How long ago, short: "2 h ago". */
  function whenShort(iso, now) {
    const then = new Date(iso);
    if (!iso || isNaN(then.getTime())) return '';
    const minutes = Math.max(0, Math.round(((now || Date.now()) - then.getTime()) / 60000));
    if (minutes < 1) return 'Just now';
    if (minutes < 60) return minutes + ' min ago';
    const hours = Math.round(minutes / 60);
    if (hours < 24) return hours + ' h ago';
    const days = Math.round(hours / 24);
    return days === 1 ? 'Yesterday' : days + ' d ago';
  }

  StudioMac.toolsScreen = {
    runPlace: runPlace, recentTools: recentTools, whenShort: whenShort,
    PLACES: PLACES, RECIPES_TOOL: RECIPES_TOOL, GROUPS: GROUPS
  };

  function openTool(tool) {
    StudioMac.router.go(tool.route);
  }

  StudioMac.screens['#tools'] = {
    title: 'Tools',
    mount: function (root) {
      const screen = ui.el('section', 'screen');
      screen.setAttribute('data-screen', 'tools');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Tools'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle',
        'Change pictures, clips and sound.'));
      header.appendChild(titleBox);
      /* The guide sits in the header, not in the grid and not in the dock. */
      header.appendChild(ui.guideButton('tools-and-navigation'));
      /* Settings is not a place of its own any more: it is the gear at
         the top right of this screen. */
      const settings = ui.iconButton('settings', 'Settings', () => {
        StudioMac.router.go('#settings');
      }, {testid: 'tools-settings'});
      header.appendChild(settings);
      screen.appendChild(header);

      const banner = ui.el('div');
      screen.appendChild(banner);

      /* What was made last comes first: it is filled when the jobs are
         read, and it is not there when there is nothing to say. */
      const recent = ui.el('section', 'tools-recent');
      recent.setAttribute('data-testid', 'tools-recent');
      recent.hidden = true;
      screen.appendChild(recent);

      const grid = ui.el('div', 'tool-groups');
      screen.appendChild(grid);
      root.appendChild(screen);

      function paintBanner() {
        ui.clear(banner);
        state.systemNotices().forEach((notice) => {
          banner.appendChild(ui.el('div', 'system-banner system-banner--' + notice.kind, notice.text));
        });
      }

      /* The tools of one group, in the order they are shown. The
         registry is the only authority: a tool it does not publish is
         not on this Mac. The Recipes tile is made here, because the
         registry does not publish it - and it is made only when this
         Mac has the Recipe screen. */
      function toolsOf(tools, ids) {
        const wanted = [];
        ids.forEach((id) => {
          const found = (tools || []).filter((tool) => tool && tool.id === id && tool.route)[0] ||
            (id === 'recipes' && state.allowsScreen('recipe') ? RECIPES_TOOL : null);
          if (!found) return;
          /* A tool of a screen this Mac does not have is not offered. */
          if (found.route && !state.allowsScreen(found.route)) return;
          wanted.push(found);
        });
        return wanted;
      }

      function paintTiles(tools) {
        ui.clear(grid);
        const connectors = state.connectors();
        GROUPS.forEach((group) => {
          const found = toolsOf(tools, group.tools);
          if (!found.length) return;
          const section = ui.el('section', 'tool-group tool-group--' + group.hue);
          section.appendChild(ui.el('h2', 'tool-group-title', group.title));
          const rows = ui.el('ul', 'tool-list');
          found.forEach((tool) => {
            const item = ui.el('li', 'tool-list-item');
            item.appendChild(rowOf(tool, connectors));
            rows.appendChild(item);
          });
          section.appendChild(rows);
          grid.appendChild(section);
        });
        if (grid.childNodes.length) {
          grid.appendChild(ui.el('p', 'tools-legend',
            'The pill says where a tool runs by default. On this Mac is free and ' +
            'nothing leaves it. On your network runs on another machine of yours; ' +
            'nothing goes to a company. Uses your key sends the work to a service ' +
            'you turned on. Costs money is billed by that service. A quiet line ' +
            'under the pill says what else the tool may use.'));
        }
      }

      function rowOf(tool, connectors) {
        const card = ui.el('a', 'tool-row' +
          (tool.available === false ? ' is-unavailable' : ''));
        card.href = tool.route;
        card.setAttribute('data-testid', 'tools-tile-' + tool.id);
        if (tool.available === false) {
          card.setAttribute('aria-disabled', 'true');
          card.setAttribute('data-available', 'false');
        }
        const iconWrap = ui.el('span', 'tool-row-icon');
        iconWrap.appendChild(ui.icon(StudioMac.router.TOOL_ICON[tool.id] || 'tools', {size: 'md'}));
        card.appendChild(iconWrap);
        const text = ui.el('span', 'tool-row-text');
        text.appendChild(ui.el('span', 'tool-row-label', tool.label || ''));
        if (tool.hint) text.appendChild(ui.el('span', 'tool-row-hint', tool.hint));
        if (tool.available === false && tool.reason) {
          /* Why the tool cannot run right now: a dot and a word (C04). */
          const note = ui.statusBadge(tool.reason, 'warn');
          note.classList.add('tool-row-note');
          text.appendChild(note);
        }
        card.appendChild(text);
        const places = runPlaces(tool, connectors);
        if (places.place) {
          /* The pill says where the tool runs by default. The quiet line
             under it says what else it may use. */
          const stack = ui.el('span', 'run-place-stack');
          const pill = ui.el('span', 'run-place run-place--' + places.place);
          pill.setAttribute('data-testid', 'tools-place-' + tool.id);
          pill.setAttribute('data-place', places.place);
          pill.title = PLACES[places.place].title;
          pill.appendChild(ui.el('i', 'run-place-dot'));
          pill.appendChild(ui.el('span', 'run-place-word', PLACES[places.place].label));
          stack.appendChild(pill);
          if (places.alsoText) {
            const also = ui.el('span', 'field-hint', places.alsoText);
            also.setAttribute('data-testid', 'tools-place-also-' + tool.id);
            also.title = places.alsoTitle;
            stack.appendChild(also);
          }
          card.appendChild(stack);
        }
        card.addEventListener('click', (event) => {
          event.preventDefault();
          if (tool.available === false) {
            /* A tool that cannot run right now says why. */
            ui.toast(tool.reason || 'Not available right now.');
            return;
          }
          openTool(tool);
        });
        return card;
      }

      /* The hue of the group of a tool, for a card with no picture. */
      function hueOf(toolId) {
        const group = GROUPS.filter((item) => item.tools.indexOf(toolId) >= 0)[0];
        return group ? group.hue : 'picture';
      }

      function recentCard(entry) {
        const tool = entry.tool;
        const card = ui.el('a', 'recent-card');
        card.href = tool.route;
        card.setAttribute('data-testid', 'tools-recent-' + tool.id);
        const thumb = ui.el('span', 'recent-thumb recent-thumb--' + hueOf(tool.id));
        const glyph = StudioMac.router.TOOL_ICON[tool.id] || 'tools';
        if (entry.thumb) {
          const image = ui.el('img', 'recent-image');
          image.alt = '';
          image.loading = 'lazy';
          image.src = entry.thumb;
          /* A picture that cannot be read leaves the tool and its icon. */
          image.addEventListener('error', () => {
            thumb.classList.remove('has-image');
            if (image.parentNode) image.parentNode.removeChild(image);
          });
          thumb.classList.add('has-image');
          thumb.appendChild(image);
          const badge = ui.el('span', 'recent-badge');
          badge.appendChild(ui.icon(glyph, {size: 'md'}));
          thumb.appendChild(badge);
        } else {
          const bare = ui.el('span', 'recent-glyph');
          bare.appendChild(ui.icon(glyph, {size: 'lg'}));
          thumb.appendChild(bare);
        }
        card.appendChild(thumb);
        const body = ui.el('span', 'recent-body');
        body.appendChild(ui.el('span', 'recent-name', tool.label || ''));
        body.appendChild(ui.el('span', 'recent-time', whenShort(entry.at)));
        card.appendChild(body);
        card.addEventListener('click', (event) => {
          event.preventDefault();
          if (tool.available === false) {
            ui.toast(tool.reason || 'Not available right now.');
            return;
          }
          openTool(tool);
        });
        return card;
      }

      function paintRecent(jobs, tools) {
        ui.clear(recent);
        const shown = [];
        GROUPS.forEach((group) => toolsOf(tools, group.tools).forEach((tool) => shown.push(tool)));
        const found = recentTools(jobs, shown, 3);
        recent.hidden = false;
        if (!found.length) {
          recent.appendChild(ui.el('p', 'tools-recent-empty', 'Your recent tools will show here.'));
          return;
        }
        recent.appendChild(ui.el('h2', 'tools-recent-title', 'Pick up where you left off'));
        const list = ui.el('ul', 'recent-list');
        found.forEach((entry) => {
          const item = ui.el('li', 'recent-item');
          item.appendChild(recentCard(entry));
          list.appendChild(item);
        });
        recent.appendChild(list);
      }

      /* The newest jobs, Private ones named only so that they can be
         left out of the pictures: each carries the flag the Gallery
         reads. A list that cannot be read says nothing. */
      function loadRecent(tools) {
        StudioMac.api.get('/api/jobs?limit=60&show_private=1').then((body) => {
          if (destroyed) return;
          paintRecent(body && body.items, tools);
        }, () => { /* the tools below are all the screen needs */ });
      }

      let destroyed = false;
      paintBanner();
      grid.appendChild(ui.skeletons(6));

      state.load().then(() => state.loadPreferences().catch(() => null)).then(() => {
        paintBanner();
        paintTiles(state.tools());
        loadRecent(state.tools());
      }, (err) => {
        ui.clear(grid);
        grid.appendChild(ui.errorPanel(
          'The list of tools could not be read from ' + StudioMac.wording.this() + '.',
          () => {
            ui.clear(grid);
            grid.appendChild(ui.skeletons(6));
            state.load().then(() => {
              paintBanner();
              paintTiles(state.tools());
              loadRecent(state.tools());
            }, () => { /* the panel below shows the failure again */ });
          },
          'Try again'
        ));
        StudioMac.router.reportError(err);
      });

      return {destroy: function () { destroyed = true; }};
    }
  };
})(window);
