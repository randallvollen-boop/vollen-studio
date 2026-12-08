/* Studio Mac — the title card plays in a frame of its own.

   A title card is small JavaScript that draws on a canvas. It comes from
   the chat service, so it runs in a frame that has no way out: the
   sandbox allows scripts and nothing else, the page of the frame says
   that nothing may be fetched, and the frame never touches this page.

   The parent does two things with the frame. It sends the code, and it
   watches what comes back. When it wants the pictures, it asks the frame
   to draw every frame of the card, and the frame sends them back as PNG
   bytes, one after the other, in order.

   The code of the card is put in a script of its own inside the frame,
   so the card runs there and nowhere else. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  /* The page of the frame says that nothing may be fetched: no scripts
     from elsewhere, no styles from elsewhere, and no pictures but the
     ones that are already in the frame. */
  const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

  /* A card is at least two seconds long, and at most ten. */
  const MIN_DURATION = 2;
  const MAX_DURATION = 10;

  /* A card is drawn at thirty frames a second. */
  const FPS = 30;

  /* How long the drawing of the frames may take before it is called off. */
  const RENDER_TIMEOUT_MS = 120000;

  /* The size of the frame when the caller does not say. */
  const DEFAULT_WIDTH = 1280;
  const DEFAULT_HEIGHT = 720;

  /* The runner of the frame. It is plain text that is written into the
     page of the frame, so it keeps to what the frame has: a canvas, a
     message, and nothing else. It never looks at the page that holds
     it, and it never keeps anything: no cookies, no storage. The only
     way out is the message it posts back to the window it came from. */
  const RUNNER = `(function () {
  'use strict';

  var canvas = document.getElementById('stage');
  var ctx = canvas.getContext('2d');
  var FPS = 30;
  var MIN_DURATION = 2;
  var MAX_DURATION = 10;

  /* The card that is on, the script it lives in, and the loop that
     plays it. */
  var card = null;
  var script = null;
  var made = null;
  var broken = false;
  var width = 640;
  var height = 360;
  var playing = false;
  var preview = 0;

  function tell(message) {
    window.parent.postMessage({type: 'error', message: String(message).slice(0, 400)}, '*');
  }

  function lengthOf(value) {
    var number = Number(value);
    if (!isFinite(number)) return MIN_DURATION;
    return Math.min(MAX_DURATION, Math.max(MIN_DURATION, number));
  }

  /* The card says how long it is, and how it is drawn, at the end of
     its own code. The script hands the card over when it is done. The
     handover is inside the scope of the card, so that it may name
     DURATION and draw without trouble. */
  var HANDOVER = 'window.__card = {DURATION: typeof DURATION === "number" ? DURATION : 4, ' +
    'draw: typeof draw === "function" ? draw : null};';

  /* A mistake in the code of the card is caught here, and told to the
     one who wrote it. */
  window.onerror = function (message, source, line, column, error) {
    broken = true;
    tell((error && error.message) ? error.message : message);
    return true;
  };

  /* The code of the card goes in a script of its own, and the script
     runs at once. The old script is taken away first, so that only one
     card lives in the frame. The code is run in strict mode, so the
     card cannot lean on the loose habits of the page.

     The code of the card lives in a function of its own. A card that says
     "const DURATION" then keeps that name to itself, so the card after it
     may say it too: two cards may not argue over one name. The card hands
     its own length and its own drawing over from inside that function,
     where both of them are in sight. */
  function build(code) {
    var text = String(code || '');
    if (script) {
      if (script.parentNode) script.parentNode.removeChild(script);
      script = null;
    }
    window.__card = null;
    broken = false;
    var holder = document.createElement('script');
    holder.textContent = '(function(){ "use strict";\\n' + text + '\\n; ' + HANDOVER + '\\n})();';
    script = holder;
    document.body.appendChild(holder);
    if (broken) return null;
    var gave = window.__card;
    window.__card = null;
    if (!gave || typeof gave.draw !== 'function') {
      throw new Error('The card has no draw function.');
    }
    return {draw: gave.draw, duration: lengthOf(gave.DURATION)};
  }

  function paint(seconds) {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, width, height);
    ctx.save();
    try {
      card.draw(ctx, seconds, width, height);
    } finally {
      ctx.restore();
    }
  }

  function stop() {
    playing = false;
    if (preview) cancelAnimationFrame(preview);
    preview = 0;
  }

  /* The card plays over and over, so the operator can see it while it
     is being written. */
  function play() {
    stop();
    playing = true;
    var start = Date.now();
    function tick() {
      if (!playing || !card) return;
      var seconds = ((Date.now() - start) / 1000) % card.duration;
      try {
        paint(seconds);
      } catch (error) {
        stop();
        tell(error && error.message ? error.message : error);
        return;
      }
      preview = requestAnimationFrame(tick);
    }
    preview = requestAnimationFrame(tick);
  }

  /* The pictures of the card are drawn one after the other, so they
     keep the order of the card. Each one is sent back as PNG bytes. */
  function drawAll(total) {
    if (!card) {
      tell('There is no card to draw.');
      return;
    }
    stop();
    var count = Math.max(1, Math.round(total));
    var index = 0;
    function step() {
      if (index >= count) {
        window.parent.postMessage({type: 'done', count: count}, '*');
        return;
      }
      var current = index;
      index += 1;
      try {
        paint(current / FPS);
      } catch (error) {
        tell(error && error.message ? error.message : error);
        return;
      }
      canvas.toBlob(function (blob) {
        if (!blob) {
          tell('A picture of the card could not be drawn.');
          return;
        }
        blob.arrayBuffer().then(function (buffer) {
          window.parent.postMessage({type: 'frame', i: current, png: buffer}, '*', [buffer]);
          step();
        }, function (error) {
          tell(error && error.message ? error.message : error);
        });
      }, 'image/png');
    }
    step();
  }

  /* The frame says the card is ready. */
  function sayReady() {
    window.parent.postMessage({type: 'ready', duration: card.duration}, '*');
  }

  /* The code comes in, and the card starts to play. */
  function load(message) {
    width = Math.max(1, Math.round(Number(message.width) || 640));
    height = Math.max(1, Math.round(Number(message.height) || 360));
    canvas.width = width;
    canvas.height = height;
    var text = String(message.code || '');
    /* The same code comes in again when the frame is told to load its
       page once more. The card is already made, so it is left alone. */
    if (made === text && card) {
      sayReady();
      return;
    }
    var built = null;
    var failure = null;
    try {
      built = build(text);
    } catch (error) {
      failure = error;
    }
    if (failure) {
      card = null;
      made = null;
      tell(failure && failure.message ? failure.message : failure);
      return;
    }
    if (!built) {
      /* The mistake was told by the error handler already. */
      card = null;
      made = null;
      return;
    }
    made = text;
    card = built;
    sayReady();
    play();
  }

  /* Only the window that holds the frame may give it orders. */
  window.addEventListener('message', function (event) {
    if (event.source !== window.parent) return;
    var message = event.data || {};
    if (message.type === 'code') {
      load(message);
      return;
    }
    if (message.type === 'render') {
      var total = Number(message.count) > 0 ? Number(message.count)
        : Math.round((card ? card.duration : MIN_DURATION) * FPS);
      drawAll(total);
    }
  });
})();`;

  /* The whole page of the frame: the policy, the canvas, and the
     runner. Nothing else goes in it. */
  function srcdocFor() {
    return [
      '<!DOCTYPE html>',
      '<html lang="en">',
      '<head>',
      '<meta charset="utf-8">',
      '<meta http-equiv="Content-Security-Policy" content="' + CSP + '">',
      '<title>Title card</title>',
      '<style>html, body { margin: 0; height: 100%; background: #000; }',
      'canvas { display: block; width: 100%; height: 100%; }</style>',
      '</head>',
      '<body>',
      '<canvas id="stage" width="640" height="360"></canvas>',
      '<script>' + RUNNER + '<' + '/script>',
      '</body>',
      '</html>'
    ].join('\n');
  }

  /* The frame of the card, and the talk with it.

     The frame has no way back to this page: the sandbox says scripts
     and nothing else, so the frame lives in a place of its own and
     cannot read this page, its cookies or its storage. The code goes in
     once the frame has loaded, and the pictures come back as PNG bytes
     in the order they were drawn. */
  function mount(host, options) {
    const settings = options || {};
    const width = Math.max(1, Math.round(Number(settings.width) || DEFAULT_WIDTH));
    const height = Math.max(1, Math.round(Number(settings.height) || DEFAULT_HEIGHT));
    const onError = typeof settings.onError === 'function' ? settings.onError : function () {};

    let code = String(settings.code || '');
    let ready = false;
    let duration = 0;
    let lastError = null;
    let pending = null;
    let destroyed = false;
    const waiters = [];

    const frame = global.document.createElement('iframe');
    frame.setAttribute('sandbox', 'allow-scripts');
    frame.setAttribute('referrerpolicy', 'no-referrer');
    frame.setAttribute('srcdoc', srcdocFor());
    frame.setAttribute('title', 'Title card');
    frame.style.width = width + 'px';
    frame.style.height = height + 'px';

    /* The frame has an origin of its own that nobody can name, so the
       code goes in with a star. */
    function post(message) {
      if (destroyed || !frame.contentWindow) return;
      frame.contentWindow.postMessage(message, '*');
    }

    function settleWaiters(error) {
      const list = waiters.splice(0, waiters.length);
      list.forEach((waiter) => {
        if (error) waiter.reject(new Error(error));
        else waiter.resolve(duration);
      });
    }

    /* The card is ready when the frame says so. It never says so if the
       code had a mistake in it, so that is told to whoever waits. */
    function whenReady() {
      if (ready) return Promise.resolve(duration);
      if (lastError) return Promise.reject(new Error(lastError));
      return new Promise((resolve, reject) => {
        waiters.push({resolve: resolve, reject: reject});
      });
    }

    function finish() {
      if (!pending) return;
      const job = pending;
      pending = null;
      global.clearTimeout(job.timer);
      const pictures = job.pictures
        .slice()
        .sort((one, other) => one.i - other.i)
        .map((picture) => picture.bytes);
      job.resolve(pictures);
    }

    function fail(text) {
      if (pending) {
        const job = pending;
        pending = null;
        global.clearTimeout(job.timer);
        job.reject(new Error(text));
      }
    }

    /* Only the frame itself may speak for the card. */
    function onMessage(event) {
      if (destroyed) return;
      if (event.source !== frame.contentWindow) return;
      const message = event.data || {};
      if (message.type === 'ready') {
        ready = true;
        lastError = null;
        duration = Number(message.duration) || MIN_DURATION;
        settleWaiters(null);
        return;
      }
      if (message.type === 'frame') {
        if (pending) {
          pending.pictures.push({i: Number(message.i) || 0, bytes: toBytes(message.png)});
        }
        return;
      }
      if (message.type === 'done') {
        finish();
        return;
      }
      if (message.type === 'error') {
        const text = String(message.message || 'The card has a mistake in it.');
        ready = false;
        lastError = text;
        settleWaiters(text);
        fail(text);
        onError(text);
      }
    }

    function onLoad() {
      post({type: 'code', code: code, width: width, height: height});
    }

    /* New code for the card. The frame starts again with it, so that
       the old card leaves nothing behind in the frame. */
    function setCode(next) {
      code = String(next || '');
      ready = false;
      lastError = null;
      /* The pictures of the old card are called off. */
      fail('The card was changed.');
      /* The page of the frame is loaded again. The runner is fresh, and
         the new code goes into it. */
      frame.removeAttribute('srcdoc');
      frame.setAttribute('srcdoc', srcdocFor());
    }

    /* The pictures of the card, in order. It waits for the card to be
       ready, and it is called off if the frame says there is a mistake
       or if the drawing takes too long. */
    function render() {
      if (pending) return Promise.reject(new Error('The pictures are already being drawn.'));
      return new Promise((resolve, reject) => {
        const job = {pictures: [], resolve: resolve, reject: reject, timer: null};
        pending = job;
        /* The wait counts from the moment the pictures were asked for,
           not from the moment the frame answers. */
        job.timer = global.setTimeout(() => {
          if (pending !== job) return;
          pending = null;
          reject(new Error('Drawing the pictures took too long.'));
        }, RENDER_TIMEOUT_MS);
        whenReady().then(() => {
          if (pending !== job) return;
          post({type: 'render', count: Math.max(1, Math.round(duration * FPS))});
        }, (error) => {
          if (pending !== job) return;
          pending = null;
          global.clearTimeout(job.timer);
          reject(error);
        });
      });
    }

    function destroy() {
      destroyed = true;
      global.removeEventListener('message', onMessage);
      frame.removeEventListener('load', onLoad);
      fail('The card was closed.');
      settleWaiters('The card was closed.');
      if (frame.parentNode) frame.parentNode.removeChild(frame);
    }

    global.addEventListener('message', onMessage);
    frame.addEventListener('load', onLoad);
    (host || global.document.body).appendChild(frame);

    return {
      frame: frame,
      setCode: setCode,
      render: render,
      destroy: destroy
    };
  }

  /* ---- the pictures in one file ---------------------------------------- */

  /* The bytes of a file, whatever the caller had. */
  function toBytes(value) {
    if (value === null || value === undefined) return new Uint8Array(0);
    if (ArrayBuffer.isView(value)) {
      return new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
    }
    if (Object.prototype.toString.call(value) === '[object ArrayBuffer]') {
      return new Uint8Array(value);
    }
    if (Array.isArray(value)) return new Uint8Array(value);
    return new Uint8Array(0);
  }

  /* The name of a file, as the bytes of a zip file keeps it. */
  function utf8(text) {
    const bytes = [];
    for (let index = 0; index < text.length; index += 1) {
      let code = text.charCodeAt(index);
      if (code < 0x80) {
        bytes.push(code);
      } else if (code < 0x800) {
        bytes.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
      } else if (code >= 0xd800 && code <= 0xdbff && index + 1 < text.length) {
        const next = text.charCodeAt(index + 1);
        code = 0x10000 + ((code - 0xd800) << 10) + (next - 0xdc00);
        index += 1;
        bytes.push(0xf0 | (code >> 18), 0x80 | ((code >> 12) & 0x3f),
          0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
      } else {
        bytes.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
      }
    }
    return new Uint8Array(bytes);
  }

  /* The check that says whether a file was changed on the way. */
  const CRC_TABLE = (function () {
    const table = new Uint32Array(256);
    for (let index = 0; index < 256; index += 1) {
      let value = index;
      for (let bit = 0; bit < 8; bit += 1) {
        value = (value & 1) ? (0xedb88320 ^ (value >>> 1)) : (value >>> 1);
      }
      table[index] = value >>> 0;
    }
    return table;
  })();

  function crc32(bytes) {
    let value = 0xffffffff;
    for (let index = 0; index < bytes.length; index += 1) {
      value = CRC_TABLE[(value ^ bytes[index]) & 0xff] ^ (value >>> 8);
    }
    return (value ^ 0xffffffff) >>> 0;
  }

  function joined(chunks) {
    let length = 0;
    chunks.forEach((chunk) => { length += chunk.length; });
    const out = new Uint8Array(length);
    let at = 0;
    chunks.forEach((chunk) => {
      out.set(chunk, at);
      at += chunk.length;
    });
    return out;
  }

  /* The pictures of a card in one file, so they can be sent up as one
     file. Nothing is squeezed: the pictures are already squeezed, and a
     zip file that keeps them as they are is quick to make and quick to
     read. */
  function zipStore(files) {
    const list = files || [];
    const pieces = [];
    const middle = [];
    let offset = 0;

    list.forEach((file) => {
      const name = utf8(String(file && file.name ? file.name : ''));
      const data = toBytes(file && file.bytes);
      const sum = crc32(data);

      const local = new Uint8Array(30 + name.length);
      const localHead = new DataView(local.buffer);
      localHead.setUint32(0, 0x04034b50, true);
      localHead.setUint16(4, 20, true);
      localHead.setUint16(6, 0x0800, true);
      localHead.setUint16(8, 0, true);
      localHead.setUint16(10, 0, true);
      localHead.setUint16(12, 33, true);
      localHead.setUint32(14, sum, true);
      localHead.setUint32(18, data.length, true);
      localHead.setUint32(22, data.length, true);
      localHead.setUint16(26, name.length, true);
      localHead.setUint16(28, 0, true);
      local.set(name, 30);
      pieces.push(local, data);

      const head = new Uint8Array(46 + name.length);
      const middleHead = new DataView(head.buffer);
      middleHead.setUint32(0, 0x02014b50, true);
      middleHead.setUint16(4, 20, true);
      middleHead.setUint16(6, 20, true);
      middleHead.setUint16(8, 0x0800, true);
      middleHead.setUint16(10, 0, true);
      middleHead.setUint16(12, 0, true);
      middleHead.setUint16(14, 33, true);
      middleHead.setUint32(16, sum, true);
      middleHead.setUint32(20, data.length, true);
      middleHead.setUint32(24, data.length, true);
      middleHead.setUint16(28, name.length, true);
      middleHead.setUint16(30, 0, true);
      middleHead.setUint16(32, 0, true);
      middleHead.setUint16(34, 0, true);
      middleHead.setUint16(36, 0, true);
      middleHead.setUint32(38, 0, true);
      middleHead.setUint32(42, offset, true);
      head.set(name, 46);
      middle.push(head);

      offset += local.length + data.length;
    });

    const directory = joined(middle);
    const end = new Uint8Array(22);
    const endHead = new DataView(end.buffer);
    endHead.setUint32(0, 0x06054b50, true);
    endHead.setUint16(4, 0, true);
    endHead.setUint16(6, 0, true);
    endHead.setUint16(8, list.length, true);
    endHead.setUint16(10, list.length, true);
    endHead.setUint32(12, directory.length, true);
    endHead.setUint32(16, offset, true);
    endHead.setUint16(20, 0, true);

    return joined(pieces.concat([directory, end]));
  }

  StudioMac.titleCardFrame = {
    srcdocFor: srcdocFor,
    mount: mount,
    zipStore: zipStore,
    fps: FPS,
    renderTimeoutMs: RENDER_TIMEOUT_MS
  };
})(window);
