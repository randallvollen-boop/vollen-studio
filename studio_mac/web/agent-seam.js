/* Studio Mac — the seam between the Agent panel and the screens.

   A screen that the agent may work registers a controller while it is
   mounted, and takes it away when it is destroyed. The panel reaches the
   open screen only through it. Screens also say when a job was sent, so
   the panel sees every Make, pressed by hand or by "go".

   The contract is docs/agent-seam.md. Nothing here talks to a model. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;

  let mounted = null;
  const listeners = {};

  StudioMac.agentScreens = {
    /* A screen registers its controller for its route. The function that
       comes back takes it away again; it does nothing when another screen
       has registered since. */
    register: function (route, controller) {
      const entry = {route: String(route), controller: controller};
      mounted = entry;
      return function () {
        if (mounted === entry) mounted = null;
      };
    },
    /* The screen that is open now, or null. */
    current: function () {
      return mounted;
    }
  };

  StudioMac.agentEvents = {
    on: function (name, fn) {
      (listeners[name] = listeners[name] || []).push(fn);
      return function () {
        listeners[name] = (listeners[name] || []).filter((item) => item !== fn);
      };
    },
    emit: function (name, detail) {
      (listeners[name] || []).slice().forEach((fn) => {
        try {
          fn(detail);
        } catch (err) {
          /* one listener never stops the others */
        }
      });
    }
  };
})(window);
