/* Studio Mac — the apps: prompt recipes (Freefield, MIT) with their own
   inputs. Photo edits offers the picture ones and Animate the clip ones.
   This file only reads them and fills their words; the screens draw them.

   A template says <ref_image_N> for the Nth picture of the app and
   {field} for an input of the operator. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;

  const ORDINALS = ['first', 'second', 'third', 'fourth'];

  let loading = null;

  /* The apps, read once per visit: {photo: [...], video: [...]}. */
  function load() {
    if (!loading) {
      loading = StudioMac.api.get('/api/apps').then((answer) => ({
        photo: (answer && Array.isArray(answer.photo)) ? answer.photo : [],
        video: (answer && Array.isArray(answer.video)) ? answer.video : []
      }), (err) => {
        loading = null;
        throw err;
      });
    }
    return loading;
  }

  /* How a picture is named in the words. An edit names its pictures in
     order, the way the other recipes do ("the second picture"); a clip
     made from one picture just says "the picture". */
  function pictureWord(index, single) {
    if (single) return 'the picture';
    const ordinal = ORDINALS[index];
    return ordinal ? 'the ' + ordinal + ' picture' : 'picture ' + (index + 1);
  }

  /* An app that has words to fill. Two apps of the source have none. */
  function usable(app) {
    return Boolean(app && Array.isArray(app.templates) && app.templates.length &&
      app.templates[0] && app.templates[0].template);
  }

  function inputsOf(app) {
    return (app && Array.isArray(app.inputs)) ? app.inputs : [];
  }

  /* The picture inputs of an app, in order: the first is the picture
     that is edited (or the first frame of a clip). */
  function imageInputs(app) {
    return inputsOf(app).filter((input) => input && input.type === 'image');
  }

  /* The choices an app starts with: its defaults, "Any" where a choice
     has one, and empty words. */
  function defaults(app) {
    const values = {};
    inputsOf(app).forEach((input) => {
      if (!input || !input.id || input.type === 'image') return;
      if (input.default !== undefined && input.default !== null) {
        values[input.id] = String(input.default);
      } else if (input.type === 'select') {
        const options = Array.isArray(input.options) ? input.options : [];
        const any = options.filter((option) => option && option.value === '')[0];
        values[input.id] = any ? '' : (options[0] ? String(options[0].value) : '');
      } else {
        values[input.id] = '';
      }
    });
    return values;
  }

  /* The words of a template with the pictures named and the choices put
     in. A choice that is empty ("Any") leaves no gap: the spaces close
     up, and no space is left before a full stop or a comma. */
  function fill(template, values, options) {
    const opts = options || {};
    const given = values || {};
    let text = String(template || '');
    text = text.replace(/<ref_image_(\d+)>/g, (match, index) =>
      pictureWord(Number(index), opts.single));
    text = text.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key) =>
      given[key] === undefined || given[key] === null ? '' : String(given[key]).trim());
    return text.replace(/\s+/g, ' ').replace(/\s+([.,;:!?])/g, '$1').trim();
  }

  /* The words of an app for these choices. */
  function promptOf(app, values, options) {
    return usable(app) ? fill(app.templates[0].template, values, options) : '';
  }

  /* The apps whose name or summary holds every word of the search. */
  function search(list, query) {
    const words = String(query || '').toLowerCase().split(/\s+/).filter(Boolean);
    return (Array.isArray(list) ? list : []).filter((app) => {
      if (!usable(app)) return false;
      const text = (String(app.name || '') + ' ' + String(app.summary || '')).toLowerCase();
      return words.every((word) => text.indexOf(word) >= 0);
    });
  }

  /* The apps of a list, in the groups they are in. The groups keep the
     order they are first seen in, and the apps with no group of their own
     come first, under no name. */
  function groupsOf(list) {
    const apps = Array.isArray(list) ? list : [];
    const groups = [];
    const byName = {};
    apps.forEach((app) => {
      const name = (app && app.group) ? String(app.group) : '';
      if (!Object.prototype.hasOwnProperty.call(byName, name)) {
        byName[name] = {name: name, apps: []};
        groups.push(byName[name]);
      }
      byName[name].apps.push(app);
    });
    const plain = groups.filter((group) => !group.name);
    const named = groups.filter((group) => group.name);
    return plain.concat(named);
  }

  StudioMac.apps = {
    load: load,
    pictureWord: pictureWord,
    usable: usable,
    imageInputs: imageInputs,
    defaults: defaults,
    fill: fill,
    promptOf: promptOf,
    search: search,
    groupsOf: groupsOf
  };
})(window);
