/* Pictures and clips made twice as large, in the open browser page. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};
  const SCALE = 2;
  const CAP = 4096;
  const OUTPUT_LIMIT = 200 * 1024 * 1024;
  const NO_GPU = 'Needs Chrome or Safari 26 with WebGPU';
  const modes = {
    balanced: {label: 'Balanced', networkName: 'websr/gan-s'},
    best: {label: 'Best', networkName: 'websr/gan-m'}
  };
  let manifestPromise = null;
  let websrPromise = null;
  let mediaBunnyPromise = null;
  const weightsPromises = {};

  function abortError() {
    const error = new Error('The upscale was stopped.');
    error.name = 'AbortError';
    return error;
  }

  function checkAbort(signal) {
    if (!signal || !signal.aborted) return;
    throw abortError();
  }

  /* One run may stop waiting; the shared download carries on for the next run. */
  function abortable(promise, signal) {
    if (!signal) return promise;
    if (signal.aborted) return Promise.reject(abortError());
    return new Promise((resolve, reject) => {
      let settled = false;
      const onAbort = () => {
        if (settled) return;
        settled = true;
        signal.removeEventListener('abort', onAbort);
        reject(abortError());
      };
      signal.addEventListener('abort', onAbort);
      promise.then((value) => {
        if (settled) return;
        settled = true;
        signal.removeEventListener('abort', onAbort);
        resolve(value);
      }, (error) => {
        if (settled) return;
        settled = true;
        signal.removeEventListener('abort', onAbort);
        reject(error);
      });
    });
  }

  function requireGpu() {
    if (!global.navigator || !global.navigator.gpu) throw new Error(NO_GPU);
  }

  function close(value) {
    if (value && typeof value.close === 'function') value.close();
  }

  function modeInfo(mode) {
    const key = mode || 'balanced';
    const info = modes[key];
    if (!info) throw new Error('Choose Balanced or Best.');
    return {
      mode: key, label: info.label, networkName: info.networkName, scale: SCALE,
      recipe: 'Upscaled on this Mac · ' + info.label + ' (WebSR ' +
        info.networkName.split('/')[1] + ') 2x'
    };
  }

  async function loadBytes(entry) {
    if (!entry || !entry.path) {
      throw new Error('The browser upscaler is not set up on this Mac yet.');
    }
    const url = '/models/' + entry.path.split('/').map(encodeURIComponent).join('/');
    const response = await global.fetch(url, {credentials: 'same-origin'});
    if (!response.ok) throw new Error('The browser upscaler is not set up on this Mac yet.');
    return response.arrayBuffer();
  }

  function loadManifest() {
    if (!manifestPromise) {
      manifestPromise = global.fetch('/models/manifest.json', {credentials: 'same-origin'})
        .then((response) => {
          if (!response.ok) throw new Error('The browser upscaler is not set up on this Mac yet.');
          return response.json();
        }).catch((error) => { manifestPromise = null; throw error; });
    }
    return manifestPromise;
  }

  function findEntry(manifest, group, id) {
    return (manifest[group] || []).find((entry) => entry && entry.id === id);
  }

  async function loadScript(entry) {
    const bytes = await loadBytes(entry);
    const url = global.URL.createObjectURL(new global.Blob([bytes], {type: 'text/javascript'}));
    const script = global.document.createElement('script');
    try {
      await new Promise((resolve, reject) => {
        script.onload = resolve;
        script.onerror = () => reject(new Error('The browser runtime did not load.'));
        script.src = url;
        global.document.head.appendChild(script);
      });
    } finally {
      global.URL.revokeObjectURL(url);
      script.remove();
    }
  }

  function loadWebSR(manifest) {
    if (!websrPromise) {
      websrPromise = loadScript(findEntry(manifest, 'runtimes', 'websr-0.1.1'))
        .then(() => {
          if (!global.WebSR) throw new Error('The browser runtime did not load.');
          return global.WebSR;
        }).catch((error) => { websrPromise = null; throw error; });
    }
    return websrPromise;
  }

  function loadMediaBunny(manifest) {
    if (!mediaBunnyPromise) {
      mediaBunnyPromise = loadBytes(findEntry(manifest, 'runtimes', 'mediabunny-1.65.2'))
        .then(async (bytes) => {
          const url = global.URL.createObjectURL(new global.Blob([bytes], {type: 'text/javascript'}));
          try { return await import(url); } finally { global.URL.revokeObjectURL(url); }
        }).catch((error) => { mediaBunnyPromise = null; throw error; });
    }
    return mediaBunnyPromise;
  }

  /* Successful weights are shared by runs; stopping one run cannot poison another. */
  function loadWeights(manifest, info) {
    if (!weightsPromises[info.mode]) {
      weightsPromises[info.mode] = Promise.all([
        loadBytes(findEntry(manifest, 'models', 'upscale-websr-' + info.mode)),
        loadWebSR(manifest)
      ]).then(([bytes, WebSR]) => WebSR.parseBinaryWeights(bytes))
        .catch((error) => { delete weightsPromises[info.mode]; throw error; });
    }
    return weightsPromises[info.mode];
  }

  function canvas(width, height, supplied) {
    const value = supplied || (typeof global.OffscreenCanvas === 'function'
      ? new global.OffscreenCanvas(width, height) : global.document.createElement('canvas'));
    value.width = width;
    value.height = height;
    return value;
  }

  function pngBlob(value) {
    if (typeof value.convertToBlob === 'function') return value.convertToBlob({type: 'image/png'});
    return new Promise((resolve, reject) => value.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error('Could not encode PNG.'));
    }, 'image/png'));
  }

  function assertOutputSize(width, height) {
    if (!(width > 0 && height > 0)) throw new Error('That picture or clip has no readable size.');
    if (Math.max(width, height) * SCALE > CAP) {
      throw new Error('The result may be at most 4096 px on its long side.');
    }
  }

  /* WebSR paints opaque pixels; the original keeps its own transparency. */
  function composeAlpha(rendered, source, width, height) {
    const result = canvas(width, height);
    const context = result.getContext('2d');
    context.clearRect(0, 0, width, height);
    context.drawImage(rendered, 0, 0, width, height);
    context.globalCompositeOperation = 'destination-in';
    context.drawImage(source, 0, 0, width, height);
    context.globalCompositeOperation = 'source-over';
    return result;
  }

  /* The encoded clip is bounded while it is written, not after it is whole. */
  function encodedTarget(MB, limit) {
    const chunkSize = 1024 * 1024;
    const chunks = [];
    let extent = 0;
    let failure = null;
    /* MediaBunny writes into a stream; every chunk carries the position it belongs at. */
    const writable = new global.WritableStream({
      write: ({data, position}) => {
        if (failure) throw failure;
        const end = position + data.byteLength;
        if (end > limit) {
          failure = new Error('The finished clip is too large to save.');
          throw failure;
        }
        // Fixed-size pages let MP4 backpatch its header without keeping old writes.
        while (chunks.length * chunkSize < end) {
          chunks.push(new Uint8Array(Math.min(chunkSize, limit - chunks.length * chunkSize)));
        }
        let offset = 0;
        while (offset < data.byteLength) {
          const index = Math.floor((position + offset) / chunkSize);
          const start = (position + offset) % chunkSize;
          const length = Math.min(data.byteLength - offset, chunks[index].length - start);
          chunks[index].set(data.subarray(offset, offset + length), start);
          offset += length;
        }
        extent = Math.max(extent, end);
      }
    });
    const target = new MB.StreamTarget(writable);

    return {
      target: target,
      assert: () => { if (failure) throw failure; },
      blob: () => new global.Blob(chunks.map((chunk, index) =>
        chunk.subarray(0, Math.min(chunk.length, extent - index * chunkSize))), {type: 'video/mp4'})
    };
  }

  async function makeEngine(info, targetCanvas, signal) {
    const manifest = await abortable(loadManifest(), signal);
    checkAbort(signal);
    const [WebSR, weights] = await abortable(
      Promise.all([loadWebSR(manifest), loadWeights(manifest, info)]), signal);
    checkAbort(signal);
    let gpu = null;
    try {
      gpu = await WebSR.initWebGPU();
      checkAbort(signal);
      if (!gpu) throw new Error(NO_GPU);
      const websr = new WebSR({network_name: info.networkName, weights: weights, gpu: gpu, canvas: targetCanvas});
      return {
        render: (...args) => websr.render(...args),
        destroy: async () => {
          // WebSR has no context to destroy until its first render.
          try { await websr.destroy(); } finally { gpu.destroy(); }
        }
      };
    } catch (error) {
      if (gpu) gpu.destroy();
      throw error;
    }
  }

  async function upscalePicture(imageBitmap, options) {
    const opts = options || {};
    checkAbort(opts.signal);
    requireGpu();
    const info = modeInfo(opts.mode);
    const width = imageBitmap && imageBitmap.width;
    const height = imageBitmap && imageBitmap.height;
    assertOutputSize(width, height);
    const target = canvas(width * SCALE, height * SCALE, opts.canvas);
    let engine = null;
    try {
      engine = await makeEngine(info, target, opts.signal);
      await engine.render(imageBitmap, (done, total) => {
        if (!opts.signal || !opts.signal.aborted) {
          if (opts.onProgress) opts.onProgress({done: done, total: total, message: 'Upscaling picture…'});
        }
      });
      checkAbort(opts.signal);
      const blob = await pngBlob(composeAlpha(target, imageBitmap, width * SCALE, height * SCALE));
      checkAbort(opts.signal);
      return Object.assign({blob: blob, mimeType: 'image/png', width: width * SCALE, height: height * SCALE}, info);
    } finally {
      if (engine) await engine.destroy();
    }
  }

  /* Keep one sound packet or sample ahead, not a whole decoded soundtrack. */
  async function audioPump(MB, track, output, signal) {
    if (!track) return {kind: 'none', drain: async () => {}, finish: () => {}, close: async () => {}};
    const codec = await track.getCodec();
    let iterator, source, metadata, kind;
    if (codec && output.format.getSupportedAudioCodecs().includes(codec)) {
      metadata = await track.getDecoderConfig();
      if (!metadata) throw new Error('The sound of this clip could not be kept.');
      source = new MB.EncodedAudioPacketSource(codec);
      iterator = new MB.EncodedPacketSink(track).packets()[Symbol.asyncIterator]();
      kind = 'copy';
    } else {
      const channels = await track.getNumberOfChannels();
      const sampleRate = await track.getSampleRate();
      if (!await track.canDecode() || !await MB.canEncodeAudio('aac', {
        numberOfChannels: channels, sampleRate: sampleRate, bitrate: MB.QUALITY_HIGH
      })) throw new Error('The sound of this clip could not be kept.');
      source = new MB.AudioSampleSource({codec: 'aac', bitrate: MB.QUALITY_HIGH});
      iterator = new MB.AudioSampleSink(track).samples()[Symbol.asyncIterator]();
      kind = 'aac';
    }
    output.addAudioTrack(source);
    let next = null;
    let first = true;
    /* The sound track is closed the moment its last sample is in: an
       open track with nothing queued makes the muxer hold every video
       frame after it, past the size check. */
    let closed = false;
    const finish = () => {
      if (closed) return;
      closed = true;
      source.close();
    };
    return {
      kind: kind,
      drain: async (until) => {
        while (true) {
          checkAbort(signal);
          if (!next) next = await iterator.next();
          checkAbort(signal);
          if (next.done) { finish(); return; }
          if (next.value.timestamp > until) return;
          const sample = next.value;
          next = null;
          try {
            if (kind === 'copy') await source.add(sample, first ? {decoderConfig: metadata} : undefined);
            else await source.add(sample);
            first = false;
          } finally { close(sample); }
        }
      },
      finish: finish,
      close: async () => {
        if (next && !next.done) close(next.value);
        if (iterator.return) await iterator.return();
      }
    };
  }

  async function upscaleClip(sourceBlob, options) {
    const opts = options || {};
    checkAbort(opts.signal);
    requireGpu();
    const info = modeInfo(opts.mode);
    const manifest = await abortable(loadManifest(), opts.signal);
    checkAbort(opts.signal);
    const MB = await abortable(loadMediaBunny(manifest), opts.signal);
    checkAbort(opts.signal);
    let input = null, output = null, engine = null, audio = null, finalized = false;
    try {
      input = new MB.Input({formats: MB.ALL_FORMATS, source: new MB.BlobSource(sourceBlob)});
      const videoTrack = await input.getPrimaryVideoTrack();
      if (!videoTrack) throw new Error('That clip could not be read.');
      const width = await videoTrack.getDisplayWidth();
      const height = await videoTrack.getDisplayHeight();
      assertOutputSize(width, height);
      const duration = await videoTrack.computeDuration();
      const stats = await videoTrack.computePacketStats(Infinity);
      checkAbort(opts.signal);
      if (!await videoTrack.canDecode() || !await MB.canEncodeVideo('avc', {
        width: width * SCALE, height: height * SCALE, bitrate: MB.QUALITY_HIGH
      })) throw new Error('This browser cannot read or write the clip.');
      checkAbort(opts.signal);
      const outputCanvas = canvas(width * SCALE, height * SCALE, opts.canvas);
      const inputCanvas = canvas(width, height);
      const context = inputCanvas.getContext('2d');
      const encoded = encodedTarget(MB, OUTPUT_LIMIT);
      output = new MB.Output({format: new MB.Mp4OutputFormat({fastStart: false}), target: encoded.target});
      const videoSource = new MB.CanvasSource(outputCanvas, {
        codec: 'avc', keyFrameInterval: 2, bitrate: MB.QUALITY_HIGH
      });
      output.addVideoTrack(videoSource);
      audio = await audioPump(MB, await input.getPrimaryAudioTrack(), output, opts.signal);
      checkAbort(opts.signal);
      engine = await makeEngine(info, outputCanvas, opts.signal);
      await output.start();
      let frameCount = 0;
      for await (const sample of new MB.VideoSampleSink(videoTrack).samples()) {
        let bitmap = null;
        try {
          checkAbort(opts.signal);
          context.clearRect(0, 0, width, height);
          sample.draw(context, 0, 0, width, height);
          bitmap = await global.createImageBitmap(inputCanvas);
          checkAbort(opts.signal);
          // The sound is settled first, so nothing else may run between the
          // render and the capture of this frame.
          await audio.drain(sample.timestamp);
          checkAbort(opts.signal);
          await engine.render(bitmap);
          checkAbort(opts.signal);
          await videoSource.add(sample.timestamp, sample.duration);
          encoded.assert();
          checkAbort(opts.signal);
          frameCount += 1;
          if (opts.onProgress) opts.onProgress({
            done: frameCount, total: stats.packetCount,
            message: 'Frame ' + frameCount + ' of ' + stats.packetCount + ' · Keep this page open'
          });
        } finally {
          close(bitmap);
          close(sample);
        }
      }
      if (!frameCount) throw new Error('That clip has no readable frames.');
      /* The picture track is closed before the rest of the sound goes in,
         for the same reason: the sound tail must not wait on it. */
      videoSource.close();
      await audio.drain(Infinity);
      checkAbort(opts.signal);
      audio.finish();
      await output.finalize();
      encoded.assert();
      finalized = true;
      checkAbort(opts.signal);
      const blob = encoded.blob();
      if (blob.size > OUTPUT_LIMIT) throw new Error('The finished clip is too large to save.');
      return Object.assign({
        blob: blob, mimeType: 'video/mp4', width: width * SCALE, height: height * SCALE,
        duration: duration, frameCount: frameCount, audio: audio.kind
      }, info);
    } finally {
      try {
        if (output && !finalized) await output.cancel();
      } finally {
        try { if (audio) await audio.close(); }
        finally {
          if (input) input.dispose();
          if (engine) await engine.destroy();
        }
      }
    }
  }

  StudioMac.upscaleWebSR = {modeInfo: modeInfo, upscalePicture: upscalePicture, upscaleClip: upscaleClip};
})(window);
