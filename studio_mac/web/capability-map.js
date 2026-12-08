/* Studio Mac — the capability map.

   What the switched-on services can do, by task, in the words the operator
   uses. The table of the tasks is not written here: it comes with the
   bootstrap of the studio, so that the services, the engines, the lengths
   and the sizes come from the studio itself, and the map never says more
   than the services that are running do.

   The Agent looks a task up here before it fills a screen. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  /* The words that say nothing of the task. */
  const STOP_WORDS = ['a', 'an', 'the', 'of', 'my', 'me', 'it', 'to', 'in', 'on', 'with',
    'and', 'for', 'from', 'that', 'this', 'into', 'is', 'are', 'be'];

  /* The words that many tasks share: they are counted, but they never
     carry a match of their own. */
  const COMMON_WORDS = ['picture', 'clip', 'video', 'image', 'words', 'person', 'new'];

  /* ---- the definitions ------------------------------------------------- */

  /* The table of what the operator may ask for. It is read every time
     it is asked for: the studio may have been asked again, and then the
     table of now is the one that is used. */
  function definitions() {
    const state = StudioMac.state;
    const list = (state && typeof state.outcomes === 'function') ? state.outcomes() : null;
    return Array.isArray(list) ? list : [];
  }

  /* The tasks this Mac's edition took away. They are named and nothing
     else: the map uses them to say that a task is not in this edition,
     and they carry no route - a task that is not here cannot be made. */
  function excluded() {
    const state = StudioMac.state;
    if (!state || typeof state.excludedOutcomes !== 'function') return [];
    const list = state.excludedOutcomes();
    return Array.isArray(list) ? list : [];
  }

  /* ---- the services ---------------------------------------------------- */

  function connectors() {
    const state = StudioMac.state;
    if (!state || typeof state.connectors !== 'function') return [];
    const list = state.connectors();
    return Array.isArray(list) ? list : [];
  }

  /* The capability of a service that does the task, and its id. */
  function capabilityOf(connector, capabilityIds) {
    if (!connector || !Array.isArray(connector.capabilities)) return null;
    const wanted = Array.isArray(capabilityIds) ? capabilityIds : [capabilityIds];
    for (const capabilityId of wanted) {
      const found = connector.capabilities.filter(
        (item) => item && item.id === capabilityId
      )[0];
      if (found) return {id: capabilityId, spec: found};
    }
    return null;
  }

  /* A service that may run right now. */
  function isReady(connector) {
    if (!connector) return false;
    if (String(connector.state || '') !== 'active') return false;
    if (connector.configured === false) return false;
    return true;
  }

  /* Why a service may not run, in words. */
  function reasonOf(connector) {
    const reason = String((connector && connector.health_reason) || '');
    if (reason) return reason;
    if (connector && connector.configured === false) return 'It has no key yet.';
    return 'It is not ready right now.';
  }

  function serviceName(connector) {
    return String((connector && connector.label) || (connector && connector.id) || '');
  }

  /* The lengths an engine may be made in: the ones the models of the
     capability declare, and nothing else. */
  function durationsOf(capability, engineId) {
    const models = (capability && Array.isArray(capability.models)) ? capability.models : [];
    const found = new Set();
    models.forEach((model) => {
      if (!model || String(model.engine_id || '') !== String(engineId)) return;
      if (!Array.isArray(model.durations_s)) return;
      model.durations_s.forEach((seconds) => {
        const number = Number(seconds);
        if (isFinite(number) && number > 0) found.add(number);
      });
    });
    return Array.from(found).sort((one, other) => one - other);
  }

  /* The sizes an engine offers, as they are published. */
  function sizesOf(engine) {
    const list = (engine && Array.isArray(engine.sizes)) ? engine.sizes : [];
    return list.map((size) => {
      const item = size || {};
      const out = {};
      if (typeof item.width === 'number') out.width = item.width;
      if (typeof item.height === 'number') out.height = item.height;
      if (item.shape) out.shape = String(item.shape);
      if (item.tier) out.tier = String(item.tier);
      return out;
    }).filter((item) => Object.keys(item).length > 0);
  }

  /* Whether a capability carries pictures with the request. A capability
     that takes none says nothing about how many pictures it takes. */
  function takesPictures(capability) {
    if (!capability) return false;
    if (Number(capability.max_refs) > 0) return true;
    if (Number(capability.max_reference_images) > 0) return true;
    return false;
  }

  /* How many pictures an engine may carry on this Mac. */
  function maxRefsOf(engine, capabilityId) {
    const state = StudioMac.state;
    if (!state || typeof state.maxReferences !== 'function') return 0;
    const number = Number(state.maxReferences(engine, capabilityId, engine && engine.id));
    return isFinite(number) && number > 0 ? number : 0;
  }

  /* The engines of a capability, as the map gives them. A field that the
     service does not publish is left out: it is never made up. */
  function engineEntries(capability, capabilityId) {
    const list = (capability && Array.isArray(capability.engines)) ? capability.engines : [];
    return list.filter((engine) => engine && engine.id).map((engine) => {
      const entry = {id: String(engine.id), label: String(engine.label || engine.id)};
      const durations = durationsOf(capability, engine.id);
      if (durations.length) entry.durations = durations;
      const sizes = sizesOf(engine);
      if (sizes.length) entry.sizes = sizes;
      const maxRefs = takesPictures(capability) ? maxRefsOf(engine, capabilityId) : 0;
      if (maxRefs > 0) entry.maxRefs = maxRefs;
      return entry;
    });
  }

  /* ---- the tasks ------------------------------------------------------- */

  /* The in-page tools are not services: only the two upscalings of them
     are tasks of their own - the picture that is made bigger here, and
     the clip that is made bigger here. */
  const BROWSER_CAPABILITIES = ['browser_upscale', 'upscale'];

  function tasks() {
    const list = connectors();
    return definitions().map((task) => {
      const routes = [];
      const notReady = [];
      list.forEach((connector) => {
        if (!connector || !connector.id) return;
        /* The map says what the screen says: a service the screen does
           not offer for this task is not a way to do it. */
        if (Array.isArray(task.only) && task.only.indexOf(String(connector.id)) < 0) return;
        if (Array.isArray(task.not) && task.not.indexOf(String(connector.id)) >= 0) return;
        const found = capabilityOf(connector, task.capabilities);
        if (!found) return;
        /* The in-page tools are not services: only the upscalings of them
           are tasks of their own. */
        if (String(connector.kind || '') === 'browser' &&
            BROWSER_CAPABILITIES.indexOf(found.id) < 0) return;
        if (!isReady(connector)) {
          notReady.push({
            service: serviceName(connector),
            connectorId: String(connector.id),
            reason: reasonOf(connector)
          });
          return;
        }
        let engines = engineEntries(found.spec, found.id);
        if (Array.isArray(task.engines) && task.engines.length) {
          engines = engines.filter((engine) => task.engines.indexOf(engine.id) >= 0);
          /* A service whose engines cannot do this task does not do it. */
          if (!engines.length) return;
        }
        /* An engine excluded by this outcome is not one of its routes. */
        if (Array.isArray(task.not_engines) && task.not_engines.length) {
          engines = engines.filter((engine) => task.not_engines.indexOf(engine.id) < 0);
          if (!engines.length) return;
        }
        const route = {
          service: serviceName(connector),
          connectorId: String(connector.id),
          engines: engines
        };
        if (task.how) route.how = String(task.how);
        routes.push(route);
      });
      /* Another way to do the task, on a service of its own. */
      (task.also || []).forEach((also) => {
        const connector = list.filter(
          (item) => item && item.id === also.connector
        )[0];
        if (!connector) return;
        const found = capabilityOf(connector, [also.capability]);
        if (!found) return;
        if (!isReady(connector)) {
          notReady.push({
            service: serviceName(connector),
            connectorId: String(connector.id),
            reason: reasonOf(connector)
          });
          return;
        }
        let engines = engineEntries(found.spec, found.id);
        if (also.engine) {
          const kept = engines.filter((engine) => engine.id === also.engine);
          /* A service that does not have the engine named is not this
             other way: the route is not there at all. */
          if (!kept.length) return;
          engines = kept;
        }
        const route = {
          service: serviceName(connector),
          connectorId: String(connector.id),
          engines: engines
        };
        if (also.how) route.how = String(also.how);
        routes.push(route);
      });
      return {
        id: task.id,
        name: task.name,
        screen: task.screen,
        choice: task.choice || task.mode || null,
        available: routes.length > 0,
        routes: routes,
        notReady: notReady
      };
    });
  }

  /* ---- the services of the map ----------------------------------------- */

  /* What each service can do, in the words of the catalog: the services
     that may do something, each with the tasks it may do, and the
     services that may not, each with the reason it may not.

     The tasks of a service keep the order of the catalog: the map says
     them as the studio publishes them, and it says nothing more.

     A service that is not ready may do nothing here: it is named once,
     with the reason it may not run. */
  function serviceMap() {
    const all = tasks();
    const services = [];
    const known = new Map();
    all.forEach((task) => {
      if (!task) return;
      (task.routes || []).forEach((route) => {
        if (!route || !route.connectorId) return;
        const id = String(route.connectorId);
        let group = known.get(id);
        if (!group) {
          group = {service: String(route.service || id), connectorId: id, tasks: []};
          known.set(id, group);
          services.push(group);
        }
        const name = String(task.name || task.id || '');
        if (name && group.tasks.indexOf(name) < 0) group.tasks.push(name);
      });
    });
    const notReady = [];
    all.forEach((task) => {
      if (!task) return;
      (task.notReady || []).forEach((entry) => {
        if (!entry || !entry.connectorId) return;
        const id = String(entry.connectorId);
        /* A service that may do something is named with its tasks. */
        if (known.has(id)) return;
        if (notReady.filter((one) => one.connectorId === id).length) return;
        notReady.push({
          service: String(entry.service || id),
          connectorId: id,
          reason: String(entry.reason || 'It is not ready right now.')
        });
      });
    });
    return {services: services, notReady: notReady};
  }

  /* ---- the lookup ------------------------------------------------------ */

  function tokens(text) {
    return String(text || '').toLowerCase().split(/[^a-z0-9]+/).filter((word) => {
      if (!word) return false;
      return STOP_WORDS.indexOf(word) < 0;
    });
  }

  /* Whether the words of the operator hold the words of a phrase, in
     order and whole. The words of the phrase are the words of it
     without the ones that say nothing: "take a picture from the clip"
     and "Take a picture from a clip" are the same three words. */
  function holdsPhrase(said, phrase) {
    if (!phrase.length || phrase.length > said.length) return false;
    for (let start = 0; start + phrase.length <= said.length; start += 1) {
      let same = true;
      for (let offset = 0; offset < phrase.length; offset += 1) {
        if (said[start + offset] !== phrase[offset]) {
          same = false;
          break;
        }
      }
      if (same) return true;
    }
    return false;
  }

  /* The phrases of a task: its name and every other way of saying it.
     A phrase of one word only is not a phrase: "picture" is too broad
     to name a task, and it must never name one that is not here. */
  function phrasesOf(task) {
    const words = [task.name].concat(Array.isArray(task.words) ? task.words : []);
    return words.map((word) => tokens(word)).filter((phrase) => phrase.length > 1);
  }

  /* The named medium of an outcome.  "Picture", "photo" and "image"
     are one medium; "clip" and "video" are the other. */
  const MEDIA = [
    ['picture', 'photo', 'image'],
    ['clip', 'video']
  ];

  function namesOtherMedium(task, wanted) {
    const said = new Set(tokens(wanted));
    const own = new Set(keyTokens(task));
    return MEDIA.some((medium) => medium.some((word) => said.has(word)) &&
      !medium.some((word) => own.has(word)));
  }

  function hasMatchingMediumTask(tasks, wanted) {
    const said = new Set(tokens(wanted));
    return tasks.some((task) => MEDIA.some((medium) =>
      medium.some((word) => said.has(word)) && medium.some((word) => keyTokens(task).has(word))
    ) && matchesTask(task, wanted));
  }

  /* The task the operator means for certain.
     The id of a task is that task. Else it is the task whose own phrase
     of several words the operator said, the longest phrase first: more
     words is more specific.
     The tasks of this Mac and the tasks its edition took away are
     weighed together, so that a short phrase of a task that is not here
     cannot beat a longer phrase of one that is. */
  function definiteTask(wanted, gone) {
    const said = String(wanted || '').trim().toLowerCase();
    const here = definitions();
    const hereById = here.filter(
      (task) => String(task.id || '').trim().toLowerCase() === said
    )[0];
    if (hereById) return {task: hereById, gone: false};
    const goneById = gone.filter(
      (task) => String(task.id || '').trim().toLowerCase() === said
    )[0];
    if (goneById) return {task: goneById, gone: true};
    const words = tokens(said);
    if (!words.length) return null;
    let best = null;
    const weigh = (task, isGone) => {
      phrasesOf(task).forEach((phrase) => {
        if (!holdsPhrase(words, phrase)) return;
        const count = phrase.length;
        const length = phrase.join(' ').length;
        if (best && (count < best.count || (count === best.count && length <= best.length))) return;
        best = {task: task, gone: isGone, count: count, length: length};
      });
    };
    here.forEach((task) => weigh(task, false));
    gone.forEach((task) => {
      /* A generic phrase of a picture outcome must not refuse a clip or
         video request when this edition still has a matching video task. */
      if (!namesOtherMedium(task, wanted) || !hasMatchingMediumTask(here, wanted)) {
        weigh(task, true);
      }
    });
    return best;
  }

  /* The words of a task: its name, its id and every other way of saying
     it. */
  function keyTokens(task) {
    const words = [task.name, String(task.id || '').replace(/_/g, ' ')].concat(
      Array.isArray(task.words) ? task.words : []
    );
    const found = new Set();
    words.forEach((word) => {
      tokens(word).forEach((token) => found.add(token));
    });
    return found;
  }

  /* Whether the words the operator used are about this task. */
  /* The longest phrase of the task (its id, its name or one of its
     words) that is in the words of the operator; 0 when none is. */
  function exactMatch(task, wanted) {
    if (!wanted) return 0;
    const id = String(task.id || '').toLowerCase();
    const name = String(task.name || '').toLowerCase();
    const words = Array.isArray(task.words) ? task.words : [];
    let best = 0;
    [id, id.replace(/_/g, ' '), name].concat(
      words.map((word) => String(word || '').toLowerCase())
    ).forEach((text) => {
      if (text && wanted.indexOf(text) >= 0 && text.length > best) best = text.length;
    });
    return best;
  }

  /* Whether the task's own phrase that was said is one word only: such a
     word ("picture", "upscale") is too broad to beat a closer task. */
  function exactPhrase(task, wanted) {
    const id = String(task.id || '').toLowerCase();
    const name = String(task.name || '').toLowerCase();
    const words = Array.isArray(task.words) ? task.words : [];
    let found = '';
    [id, id.replace(/_/g, ' '), name].concat(
      words.map((word) => String(word || '').toLowerCase())
    ).forEach((text) => {
      if (text && wanted.indexOf(text) >= 0 && text.length > found.length) found = text;
    });
    return found;
  }

  function matchesTask(task, wanted) {
    if (!wanted) return false;
    if (exactMatch(task, wanted)) return true;
    return looseMatch(task, wanted);
  }

  function looseMatch(task, wanted) {
    if (!wanted) return false;
    /* Two words of the task among the words of the operator are enough,
       and one of them must be a word of its own. */
    const said = new Set(tokens(wanted));
    let shared = 0;
    let own = 0;
    keyTokens(task).forEach((token) => {
      if (!said.has(token)) return;
      shared += 1;
      if (COMMON_WORDS.indexOf(token) < 0) own += 1;
    });
    return shared >= 2 && own >= 1;
  }

  /* The task the operator means, and what the services can do. */
  /* A task id finds that task; words find up to three tasks. The menu of
     every task (id, name, whether it can be done here) always comes back,
     so the Agent can ask again by id when the words matched nothing or
     the wrong thing. */
  function find(text) {
    const wanted = String(text || '').toLowerCase().trim();
    const all = tasks();
    const available = all.filter((task) => task.available)
      .map((task) => task.name).slice(0, 12);
    const menu = all.map((task) => ({id: task.id, name: task.name, available: task.available}));
    /* A task this Mac's edition took away is said so, and nothing else
       is offered in its place: the operator asked for it, and it is not
       here. The tasks that are here are still named in the menu. */
    const gone = excluded();
    if (gone.length) {
      const definite = definiteTask(wanted, gone);
      if (definite && definite.gone) {
        return {
          matches: [],
          not_in_edition: {
            id: String(definite.task.id || ''),
            name: String(definite.task.name || '')
          },
          available: available,
          menu: menu
        };
      }
    }
    let matches = all.filter((task) => task.id === wanted);
    if (!matches.length) {
      /* First the tasks one of whose own phrases of several words the
         operator said, the longest phrase first; then the looser two-word
         matches; then the tasks matched by one broad word only. Three at
         most. */
      const exact = [];
      const loose = [];
      const broad = [];
      definitions().forEach((definition, index) => {
        const phrase = exactPhrase(definition, wanted);
        if (phrase && phrase.indexOf(' ') >= 0) {
          exact.push({task: all[index], length: phrase.length, index: index});
        } else if (matchesTask(definition, wanted) && !phrase) {
          loose.push(all[index]);
        } else if (phrase) {
          /* A broad word that also makes a loose match counts as loose. */
          if (looseMatch(definition, wanted)) loose.push(all[index]);
          else broad.push(all[index]);
        }
      });
      exact.sort((one, two) => (two.length - one.length) || (one.index - two.index));
      matches = exact.map((one) => one.task).concat(loose, broad).slice(0, 3);
    }
    return {matches: matches, available: available, menu: menu};
  }

  StudioMac.capabilityMap = {tasks: tasks, find: find, serviceMap: serviceMap};
})(window);
