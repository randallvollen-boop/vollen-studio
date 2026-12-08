/* Studio Mac — the words for the machine the studio runs on.
   The bootstrap payload says which system this is: a Mac says "this Mac",
   every other machine says "this computer". The words are decided in one
   place, so that a screen never has to know. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  /* The system the last paint assumed. The bootstrap may not have
     arrived yet; until it does, the studio speaks as a Mac. */
  let painted = null;

  function system() {
    const state = StudioMac.state;
    const data = (state && state.data) || null;
    const bootstrap = (data && data.bootstrap) || null;
    return (bootstrap && bootstrap.system) || {};
  }

  /* The system this is, when the server has said. */
  function os() {
    const value = system().os;
    return (typeof value === 'string' && value) ? value : null;
  }

  function isMac() {
    const known = os();
    if (known === null) return true;
    return known === 'darwin';
  }

  /* "this Mac" on a Mac, "this computer" everywhere else. */
  function phrase(capital) {
    if (isMac()) return capital ? 'This Mac' : 'this Mac';
    return capital ? 'This computer' : 'this computer';
  }

  /* The name of the machine itself: "Mac" or "computer". */
  function noun(capital) {
    if (isMac()) return 'Mac';
    return capital ? 'Computer' : 'computer';
  }

  /* Note the system a paint was made with, so that a paint made before
     the bootstrap arrived may be made again with the right words. */
  function notePaint() {
    painted = os() || 'darwin';
  }

  /* Whether the words on the screen are the wrong ones. */
  function repaintNeeded() {
    const known = os();
    if (known === null) return false;
    return known !== painted;
  }

  StudioMac.wording = {
    os: os,
    isMac: isMac,
    phrase: phrase,
    noun: noun,
    notePaint: notePaint,
    repaintNeeded: repaintNeeded,
    this: function () { return phrase(false); },
    This: function () { return phrase(true); },
    leaves: function () { return 'Leaves ' + phrase(false); }
  };
})(window);
