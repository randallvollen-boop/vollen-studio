"""Run the actual browser module against the media APIs it calls."""
from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

MODULE = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "upscale-websr.js"

HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const zlib = require('node:zlib');
const {WritableStream} = require('node:stream/web');
const bytes = new Uint8Array([7, 8, 9]);
const calls = {fetch: [], scripts: 0, parse: 0, engines: [], renders: 0,
  destroyed: 0, gpuDestroyed: 0, video: [], audio: [], metadata: [], events: [],
  samples: 0, bitmaps: 0, audioSamples: 0, finalized: 0, cancelled: 0, disposed: 0,
  canvasValid: false, staleCaptures: 0, targets: [], targetWrites: []};
const config = {width: 4, height: 2, audio: 'aac', encodeAudio: true, gpu: true};
const deferred = () => { const result = {}; result.promise = new Promise((resolve, reject) => {
  result.resolve = resolve; result.reject = reject;
}); return result; };
const tick = () => new Promise((resolve) => setImmediate(resolve));
async function until(test) {
  for (let i = 0; i < 100; i++) { if (test()) return; await tick(); }
  throw new Error('Expected operation was not reached');
}
const crcTable = (() => {
  const table = new Int32Array(256);
  for (let index = 0; index < 256; index += 1) {
    let value = index;
    for (let bit = 0; bit < 8; bit += 1) value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
    table[index] = value;
  }
  return table;
})();
function crc32(data) {
  let value = 0xffffffff;
  for (let index = 0; index < data.length; index += 1) {
    value = crcTable[(value ^ data[index]) & 0xff] ^ (value >>> 8);
  }
  return (value ^ 0xffffffff) >>> 0;
}
function pngChunk(type, data) {
  const chunk = Buffer.alloc(data.length + 12);
  chunk.writeUInt32BE(data.length, 0);
  chunk.write(type, 4, 'ascii');
  Buffer.from(data).copy(chunk, 8);
  chunk.writeUInt32BE(crc32(chunk.subarray(4, 8 + data.length)), 8 + data.length);
  return chunk;
}
function encodePng(pixels, width, height) {
  const stride = width * 4;
  const raw = Buffer.alloc(height * (stride + 1));
  for (let y = 0; y < height; y += 1) {
    const start = y * (stride + 1);
    raw[start] = 0;
    for (let x = 0; x < stride; x += 1) raw[start + 1 + x] = pixels[y * stride + x];
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header[8] = 8; header[9] = 6; header[10] = 0; header[11] = 0; header[12] = 0;
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk('IHDR', header), pngChunk('IDAT', zlib.deflateSync(raw)), pngChunk('IEND', Buffer.alloc(0))]);
}
function decodePng(source) {
  const buffer = Buffer.from(source);
  let offset = 8, width = 0, height = 0;
  const parts = [];
  while (offset < buffer.length) {
    const length = buffer.readUInt32BE(offset);
    const type = buffer.toString('ascii', offset + 4, offset + 8);
    const data = buffer.subarray(offset + 8, offset + 8 + length);
    if (type === 'IHDR') { width = data.readUInt32BE(0); height = data.readUInt32BE(4); }
    if (type === 'IDAT') parts.push(data);
    if (type === 'IEND') break;
    offset += 12 + length;
  }
  const raw = zlib.inflateSync(Buffer.concat(parts));
  const pixels = new Uint8ClampedArray(width * height * 4);
  for (let y = 0; y < height; y += 1) {
    const start = y * (width * 4 + 1);
    assert.equal(raw[start], 0, 'the mock encoder writes unfiltered rows');
    for (let x = 0; x < width * 4; x += 1) pixels[y * width * 4 + x] = raw[start + 1 + x];
  }
  return {width, height, pixels};
}
const manifest = {
  models: ['balanced', 'best'].map((mode) => ({id: 'upscale-websr-' + mode,
    path: 'upscale-websr/' + mode + '.bin'})),
  runtimes: [{id: 'websr-0.1.1', path: 'websr/websr.js'},
    {id: 'mediabunny-1.65.2', path: 'mb/mb.mjs'}]
};
function makeContext(target) {
  const context = {
    globalCompositeOperation: 'source-over',
    clearRect(x, y, width, height) {
      const pixels = target._pixels;
      for (let row = Math.max(0, y); row < Math.min(target.height, y + height); row += 1) {
        for (let col = Math.max(0, x); col < Math.min(target.width, x + width); col += 1) {
          const index = (row * target.width + col) * 4;
          pixels[index] = 0; pixels[index + 1] = 0; pixels[index + 2] = 0; pixels[index + 3] = 0;
        }
      }
    },
    drawImage(source, dx, dy, dw, dh) {
      const src = source._pixels || source.pixels || null;
      const sw = source.width || 0;
      const sh = source.height || 0;
      const tw = dw === undefined ? sw : dw;
      const th = dh === undefined ? sh : dh;
      const dest = target._pixels;
      for (let y = 0; y < th; y += 1) {
        const ty = dy + y;
        if (ty < 0 || ty >= target.height) continue;
        const sy = Math.min(sh - 1, Math.floor(y * sh / th));
        for (let x = 0; x < tw; x += 1) {
          const tx = dx + x;
          if (tx < 0 || tx >= target.width) continue;
          const sx = Math.min(sw - 1, Math.floor(x * sw / tw));
          const si = (sy * sw + sx) * 4;
          const di = (ty * target.width + tx) * 4;
          const sa = src ? src[si + 3] / 255 : 1;
          if (context.globalCompositeOperation === 'destination-in') {
            dest[di + 3] = Math.round(dest[di + 3] * sa);
            continue;
          }
          const da = dest[di + 3] / 255;
          const outA = sa + da * (1 - sa);
          if (outA > 0) {
            for (let channel = 0; channel < 3; channel += 1) {
              const value = src ? src[si + channel] : 0;
              dest[di + channel] = Math.round((value * sa + dest[di + channel] * da * (1 - sa)) / outA);
            }
          }
          dest[di + 3] = Math.round(outA * 255);
        }
      }
    }
  };
  return context;
}
class Canvas {
  constructor(width, height) {
    this._width = width || 0;
    this._height = height || 0;
    this._pixels = new Uint8ClampedArray(this._width * this._height * 4);
    this._context = null;
  }
  get width() { return this._width; }
  set width(value) { this._width = value || 0; this._resize(); }
  get height() { return this._height; }
  set height(value) { this._height = value || 0; this._resize(); }
  _resize() {
    const pixels = new Uint8ClampedArray(this._width * this._height * 4);
    pixels.set(this._pixels.subarray(0, Math.min(pixels.length, this._pixels.length)));
    this._pixels = pixels;
  }
  getContext(kind) {
    if (kind !== '2d') return null;
    if (!this._context) this._context = makeContext(this);
    return this._context;
  }
  async convertToBlob() {
    calls.events.push('encode');
    if (config.pngGate) await config.pngGate.promise;
    return new Blob([encodePng(this._pixels, this._width, this._height)], {type: 'image/png'});
  }
}
class WebSR {
  static parseBinaryWeights(buffer) {
    assert.ok(buffer instanceof ArrayBuffer, 'WebSR accepts an ArrayBuffer, not a typed array');
    calls.parse++; return {weights: true};
  }
  static async initWebGPU() {
    if (config.gpuGate) await config.gpuGate.promise;
    return config.gpu ? {destroy() { calls.gpuDestroyed++; }} : false;
  }
  constructor(options) { calls.engines.push(options); this.canvas = options.canvas; }
  async render() {
    calls.renders++;
    const pixels = this.canvas && this.canvas._pixels;
    if (pixels) {
      for (let index = 0; index < pixels.length; index += 4) {
        pixels[index] = 12; pixels[index + 1] = 34; pixels[index + 2] = 56; pixels[index + 3] = 255;
      }
    }
    if (config.renderGate) await config.renderGate.promise;
    calls.canvasValid = true;
  }
  async destroy() { calls.destroyed++; calls.events.push('destroy'); }
}
const videoTrack = {
  async getDisplayWidth() { return config.width; }, async getDisplayHeight() { return config.height; },
  async computeDuration() { return 0.2; }, async computePacketStats() { return {packetCount: 3}; },
  async canDecode() { return true; }
};
const audioTrack = {
  async getCodec() { return config.audio; }, async getDecoderConfig() { return {codec: 'mp4a.40.2'}; },
  async getNumberOfChannels() { return 2; }, async getSampleRate() { return 48000; },
  async canDecode() { return true; }
};
class Input {
  async getPrimaryVideoTrack() { return videoTrack; }
  async getPrimaryAudioTrack() { return config.audio ? audioTrack : null; }
  dispose() { calls.disposed++; }
}
class StreamTarget {
  constructor(writable) {
    assert.ok(writable instanceof WritableStream, 'MediaBunny needs a WritableStream for the target');
    this.writable = writable;
    calls.targets.push(this);
  }
}
async function writeChunk(target, data, position) {
  if (config.writeGate) await config.writeGate.promise;
  const writer = target.writable.getWriter();
  calls.targetWrites.push({type: 'write', position: position, bytes: data.byteLength});
  try {
    await writer.write({type: 'write', data: data, position: position});
  } finally {
    writer.releaseLock();
  }
}
class Output {
  constructor(options) {
    assert.ok(options.target instanceof StreamTarget, 'MediaBunny needs a Target instance');
    this.format = options.format; this.target = options.target;
  }
  addVideoTrack(source) { if (source) source.target = this.target; }
  addAudioTrack() {} async start() {}
  async finalize() {
    calls.finalized++;
    const plan = config.finalWrite || {bytes: [0, 1], position: 0};
    if (this.target) await writeChunk(this.target, new Uint8Array(plan.bytes), plan.position);
  }
  async cancel() { calls.cancelled++; if (config.cancelFails) throw new Error('cancel failed'); }
}
class CanvasSource {
  constructor(canvas, options) { assert.equal(options.codec, 'avc'); assert.equal(options.bitrate, 123); }
  async add(timestamp, duration) {
    calls.video.push([timestamp, duration]);
    if (!calls.canvasValid) calls.staleCaptures += 1;
    const plan = (config.writes || [])[calls.video.length - 1];
    if (plan && this.target) await writeChunk(this.target, new Uint8Array(plan.bytes), plan.position);
    if (config.addGate && calls.video.length === 1) await config.addGate.promise;
  }
  close() { calls.events.push('video-close'); }
}
class VideoSampleSink {
  async *samples() {
    const times = [0, 0.04, 0.09], durations = [0.04, 0.05, 0.11];
    for (let i = 0; i < times.length; i++) {
      assert.equal(calls.samples, 0, 'previous decoded frame must be closed');
      calls.samples++;
      yield {timestamp: times[i], duration: durations[i], draw() { calls.events.push('draw'); },
        close() { calls.samples--; }};
    }
  }
}
class EncodedPacketSink {
  async *packets() { for (const timestamp of [-0.01, 0.02, 0.07, 0.15]) yield {timestamp, duration: 0.02}; }
}
class EncodedAudioPacketSource {
  async add(packet, metadata) {
    await tick();
    calls.audio.push(packet.timestamp);
    calls.metadata.push(metadata);
    // The sound finished after the frame was drawn, so that frame is stale now.
    calls.canvasValid = false;
  }
  close() { calls.events.push('audio-close'); }
}
class AudioSampleSink {
  async *samples() {
    for (const timestamp of [-0.01, 0.02, 0.07, 0.15]) {
      calls.audioSamples++;
      yield {timestamp, close() { calls.audioSamples--; }};
    }
  }
}
class AudioSampleSource extends EncodedAudioPacketSource {
  constructor(options) { super(); assert.equal(options.codec, 'aac'); assert.equal(options.bitrate, 123); }
}
const MB = {Input, Output, BlobSource: class {}, StreamTarget, CanvasSource,
  VideoSampleSink, EncodedPacketSink, EncodedAudioPacketSource, AudioSampleSink, AudioSampleSource,
  Mp4OutputFormat: class {
    constructor(options) { assert.equal(options.fastStart, false, 'write encoded bytes before finalization'); }
    getSupportedAudioCodecs() { return ['aac']; }
  },
  ALL_FORMATS: [], QUALITY_HIGH: 123,
  canEncodeVideo: async (codec, options) => {assert.equal(options.bitrate, 123); return true;},
  canEncodeAudio: async () => config.encodeAudio};
const urls = new Map();
const window = {StudioMac: {}, navigator: {gpu: {}}, Blob, OffscreenCanvas: Canvas,
  WritableStream,
  URL: {createObjectURL(blob) { const url = 'blob:' + urls.size; urls.set(url, blob); return url; },
    revokeObjectURL(url) { urls.delete(url); }},
  document: {createElement: () => ({remove() {}}), head: {appendChild(script) {
    calls.scripts++; window.WebSR = WebSR;
    if (config.scriptGate) config.scriptGate.promise.then(() => script.onload());
    else queueMicrotask(() => script.onload());
  }}},
  async createImageBitmap() {
    assert.equal(calls.bitmaps, 0, 'only one render bitmap may be alive');
    calls.bitmaps++; return {close() {calls.bitmaps--;}};
  },
  async fetch(path) {
    calls.fetch.push(path);
    if (path === '/models/manifest.json') {
      if (config.manifestGate) await config.manifestGate.promise;
      return {ok: true, json: async () => manifest};
    }
    if (config.weightsGate && path.endsWith('.bin')) await config.weightsGate.promise;
    return {ok: true, arrayBuffer: async () => bytes.slice().buffer};
  }
};
const context = vm.createContext({window, console, Blob, Uint8Array, ArrayBuffer, WritableStream});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, {
  importModuleDynamically: async (url) => {
    assert.ok(urls.has(url), 'execute the verified blob URL');
    if (config.mediaGate) await config.mediaGate.promise;
    const module = new vm.SyntheticModule(Object.keys(MB), function () {
      for (const [name, value] of Object.entries(MB)) this.setExport(name, value);
    }, {context});
    await module.link(() => {}); await module.evaluate(); return module;
  }
});
const api = window.StudioMac.upscaleWebSR;
"""


def run_node(assertions: str) -> None:
    script = HARNESS + "\n(async () => {\n" + assertions + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });"
    result = subprocess.run(
        ["node", "--experimental-vm-modules", "-e", script, str(MODULE)],
        text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.rstrip().endswith("DONE"), result.stderr + result.stdout


def test_missing_webgpu_rejects_both_kinds_before_fetch():
    run_node("""
      window.navigator = {};
      await assert.rejects(api.upscalePicture({width: 8, height: 8}), /Needs Chrome or Safari 26 with WebGPU/);
      await assert.rejects(api.upscaleClip(new Blob()), /Needs Chrome or Safari 26 with WebGPU/);
      assert.equal(calls.fetch.length, 0);
    """)


def test_both_models_default_cache_and_picture_lifetime():
    run_node("""
      const one = await api.upscalePicture({width: 2048, height: 10});
      assert.equal(one.mode, 'balanced'); assert.equal(one.width, 4096); assert.equal(one.height, 20);
      assert.equal(one.blob.type, 'image/png');
      await api.upscalePicture({width: 4, height: 2});
      const best = await api.upscalePicture({width: 4, height: 2}, {mode: 'best'});
      assert.equal(best.mode, 'best');
      assert.deepEqual(calls.engines.map(x => x.network_name), ['websr/gan-s', 'websr/gan-s', 'websr/gan-m']);
      assert.equal(calls.fetch.filter(x => x.includes('balanced.bin')).length, 1);
      assert.equal(calls.fetch.filter(x => x.includes('best.bin')).length, 1);
      assert.equal(calls.scripts, 1); assert.equal(calls.parse, 2);
      assert.deepEqual(calls.events, ['encode', 'destroy', 'encode', 'destroy', 'encode', 'destroy']);
      assert.equal(urls.size, 0);
    """)


def test_caps_stop_before_weights_and_release_clip_input():
    run_node("""
      await assert.rejects(api.upscalePicture({width: 2049, height: 1}), /4096/);
      assert.equal(calls.fetch.length, 0);
      config.width = 2049;
      await assert.rejects(api.upscaleClip(new Blob()), /4096/);
      assert.equal(calls.parse, 0); assert.equal(calls.engines.length, 0);
      assert.equal(calls.disposed, 1);
      assert.equal(calls.fetch.filter(x => x.endsWith('.bin')).length, 0);
    """)


@pytest.mark.parametrize("group", ["models", "runtimes"])
def test_load_failure_allows_retry(group):
    run_node(f"""
      const fetch = window.fetch;
      const path = '/models/' + manifest.{group}[0].path;
      window.fetch = async url => url === path ? {{ok: false}} : fetch(url);
      await assert.rejects(api.upscalePicture({{width: 1, height: 1}}), /not set up/);
      assert.equal(calls.engines.length, 0); assert.equal(calls.parse, 0);
      window.fetch = fetch;
      await api.upscalePicture({{width: 1, height: 1}});
      assert.equal(calls.engines.length, 1);
    """)


def test_clip_backpressure_timing_progress_and_audio_copy():
    run_node("""
      config.addGate = deferred(); const progress = [];
      const pending = api.upscaleClip(new Blob(), {onProgress: value => progress.push(value)});
      await until(() => calls.video.length === 1);
      await tick(); assert.equal(calls.renders, 1);
      config.addGate.resolve();
      const result = await pending;
      assert.equal(result.mimeType, 'video/mp4'); assert.equal(result.frameCount, 3);
      assert.equal(result.audio, 'copy'); assert.equal(result.duration, 0.2);
      assert.deepEqual(calls.video, [[0, 0.04], [0.04, 0.05], [0.09, 0.11]]);
      assert.deepEqual(calls.audio, [-0.01, 0.02, 0.07, 0.15]);
      assert.equal(calls.metadata[0].decoderConfig.codec, 'mp4a.40.2');
      assert.ok(calls.metadata.slice(1).every(x => x === undefined));
      assert.deepEqual(progress.map(x => [x.done, x.total]), [[1,3], [2,3], [3,3]]);
      assert.equal(calls.samples, 0); assert.equal(calls.bitmaps, 0);
      assert.equal(calls.finalized, 1); assert.equal(calls.cancelled, 0);
      assert.equal(calls.destroyed, 1); assert.equal(calls.disposed, 1);
    """)


@pytest.mark.parametrize("audio, possible, expected", [("vorbis", True, "aac"), (None, True, "none"), ("vorbis", False, "error")])
def test_audio_fallback_or_clear_failure(audio, possible, expected):
    import json

    run_node(f"""
      config.audio = {json.dumps(audio)}; config.encodeAudio = {json.dumps(possible)};
      if ('{expected}' === 'error') {{
        await assert.rejects(api.upscaleClip(new Blob()), /sound.*could not be kept/);
        assert.equal(calls.finalized, 0); assert.equal(calls.disposed, 1);
      }} else {{
        const result = await api.upscaleClip(new Blob()); assert.equal(result.audio, '{expected}');
        assert.equal(calls.audioSamples, 0);
      }}
    """)


def test_the_encoded_target_is_written_through_a_writable_stream():
    run_node("""
      assert.throws(() => new MB.StreamTarget({onData() {}}), /WritableStream/);
      const result = await api.upscaleClip(new Blob());
      assert.equal(result.mimeType, 'video/mp4'); assert.equal(result.frameCount, 3);
      assert.equal(calls.targets.length, 1);
      assert.ok(calls.targets[0].writable instanceof WritableStream);
      assert.deepEqual(calls.targetWrites, [{type: 'write', position: 0, bytes: 2}]);
    """)


@pytest.mark.parametrize("audio, kind", [("aac", "copy"), ("vorbis", "aac")])
def test_the_sound_is_drained_before_the_frame_is_rendered_and_captured(audio, kind):
    import json

    run_node(f"""
      config.audio = {json.dumps(audio)};
      const result = await api.upscaleClip(new Blob());
      assert.equal(result.audio, '{kind}'); assert.equal(result.frameCount, 3);
      assert.equal(calls.staleCaptures, 0, 'a frame was captured before its own render');
      assert.equal(calls.audio.length, 4);
    """)


def test_the_clip_waits_for_the_target_write_to_finish():
    run_node("""
      config.writes = [{bytes: [0x41], position: 0}];
      config.writeGate = deferred();
      const pending = api.upscaleClip(new Blob());
      await until(() => calls.video.length === 1);
      await tick();
      assert.equal(calls.finalized, 0, 'the clip waits for the target write');
      config.writeGate.resolve();
      const result = await pending;
      assert.equal(result.mimeType, 'video/mp4'); assert.equal(result.frameCount, 3);
      assert.equal(calls.targetWrites.length, 2);
    """)


def test_stop_during_render_closes_resources_without_writing_a_frame():
    run_node("""
      config.renderGate = deferred(); const controller = new AbortController();
      const pending = api.upscaleClip(new Blob(), {signal: controller.signal});
      await until(() => calls.renders === 1);
      controller.abort(); config.renderGate.resolve();
      await assert.rejects(pending, {name: 'AbortError'});
      assert.equal(calls.video.length, 0); assert.equal(calls.finalized, 0);
      assert.equal(calls.cancelled, 1); assert.equal(calls.disposed, 1);
      assert.equal(calls.samples, 0); assert.equal(calls.bitmaps, 0); assert.equal(calls.destroyed, 1);
    """)


def test_stop_after_png_encode_or_gpu_creation_cleans_up():
    run_node("""
      config.pngGate = deferred(); const controller = new AbortController();
      const pending = api.upscalePicture({width: 4, height: 2}, {signal: controller.signal});
      await until(() => calls.events.includes('encode'));
      controller.abort(); config.pngGate.resolve();
      await assert.rejects(pending, {name: 'AbortError'}); assert.equal(calls.destroyed, 1);
      config.pngGate = null; config.gpuGate = deferred(); const other = new AbortController();
      const second = api.upscalePicture({width: 4, height: 2}, {signal: other.signal});
      await tick(); other.abort(); config.gpuGate.resolve();
      await assert.rejects(second, {name: 'AbortError'}); assert.equal(calls.gpuDestroyed, 2);
    """)


def test_cancel_failure_still_releases_decoders_and_gpu():
    run_node("""
      config.renderGate = deferred(); config.cancelFails = true;
      const controller = new AbortController();
      const pending = api.upscaleClip(new Blob(), {signal: controller.signal});
      await until(() => calls.renders === 1);
      controller.abort(); config.renderGate.resolve();
      await assert.rejects(pending, /cancel failed/);
      assert.equal(calls.disposed, 1); assert.equal(calls.destroyed, 1);
      assert.equal(calls.samples, 0); assert.equal(calls.bitmaps, 0);
    """)


def test_unavailable_adapter_has_the_browser_message():
    run_node("""
      config.gpu = false;
      await assert.rejects(api.upscalePicture({width: 4, height: 2}), /Needs Chrome or Safari 26 with WebGPU/);
      assert.equal(calls.engines.length, 0);
    """)


def test_picture_keeps_the_transparency_of_the_original():
    run_node("""
      const bitmap = {width: 2, height: 2, pixels: new Uint8ClampedArray(16), close() {}};
      const alphas = [[0, 128], [255, 64]];
      for (let y = 0; y < 2; y += 1) for (let x = 0; x < 2; x += 1) {
        const index = (y * 2 + x) * 4;
        bitmap.pixels[index] = 200; bitmap.pixels[index + 1] = 100; bitmap.pixels[index + 2] = 50;
        bitmap.pixels[index + 3] = alphas[y][x];
      }
      const result = await api.upscalePicture(bitmap);
      const decoded = decodePng(await result.blob.arrayBuffer());
      assert.equal(decoded.width, 4); assert.equal(decoded.height, 4);
      const alpha = (x, y) => decoded.pixels[(y * decoded.width + x) * 4 + 3];
      assert.equal(alpha(0, 0), 0, 'a transparent pixel stays transparent');
      assert.equal(alpha(2, 0), 128, 'a half transparent pixel stays half transparent');
      assert.equal(alpha(0, 2), 255, 'an opaque pixel stays opaque');
      assert.equal(alpha(2, 2), 64, 'a partly transparent pixel keeps its share');
      const colour = (x, y) => Array.from(
        decoded.pixels.slice((y * decoded.width + x) * 4, (y * decoded.width + x) * 4 + 3));
      assert.deepEqual(colour(0, 2), [12, 34, 56], 'the upscaled colour is kept');
    """)


def test_clip_stops_while_it_crosses_the_memory_limit():
    run_node("""
      config.writes = [{bytes: [0x41, 0x42], position: 200 * 1024 * 1024 - 1}];
      await assert.rejects(api.upscaleClip(new Blob()), /too large/);
      assert.equal(calls.finalized, 0);
      assert.equal(calls.cancelled, 1);
      assert.equal(calls.disposed, 1);
      assert.equal(calls.destroyed, 1);
      assert.equal(calls.samples, 0);
    """)


def test_encoded_clip_keeps_the_positions_of_its_writes():
    run_node("""
      config.writes = [{bytes: [0x41, 0x42], position: 0}, {bytes: [0x43], position: 2}];
      config.finalWrite = {bytes: [0x44, 0x45], position: 0};
      const result = await api.upscaleClip(new Blob());
      const written = Array.from(new Uint8Array(await result.blob.arrayBuffer()));
      assert.deepEqual(written, [0x44, 0x45, 0x43]);
      assert.equal(calls.finalized, 1); assert.equal(calls.cancelled, 0);
    """)


@pytest.mark.parametrize("stall", ["manifest", "script", "weights"])
def test_abort_settles_while_a_shared_download_is_stalled(stall):
    gates = {"manifest": "manifestGate", "script": "scriptGate", "weights": "weightsGate"}
    waits = {
        "manifest": "calls.fetch.includes('/models/manifest.json')",
        "script": "calls.scripts === 1",
        "weights": "calls.fetch.some((path) => path.endsWith('balanced.bin'))",
    }
    run_node(f"""
      config.{gates[stall]} = deferred();
      const controller = new AbortController();
      const pending = api.upscalePicture({{width: 4, height: 2}}, {{signal: controller.signal}});
      await until(() => {waits[stall]});
      controller.abort();
      await assert.rejects(pending, {{name: 'AbortError'}});
      assert.equal(calls.engines.length, 0);
      config.{gates[stall]}.resolve();
      const second = await api.upscalePicture({{width: 4, height: 2}});
      assert.equal(second.width, 8);
      assert.equal(calls.scripts, 1);
      assert.equal(calls.fetch.filter((path) => path.includes('balanced.bin')).length, 1);
    """)


def test_clip_writes_cross_storage_pages_and_can_backpatch():
    run_node("""
      const edge = 1024 * 1024;
      config.writes = [{bytes: [1, 2, 3], position: edge - 1}];
      config.finalWrite = {bytes: [4], position: edge};
      const result = await api.upscaleClip(new Blob());
      const bytes = new Uint8Array(await result.blob.arrayBuffer());
      assert.equal(bytes.length, edge + 2);
      assert.deepEqual(Array.from(bytes.slice(edge - 2)), [0, 1, 4, 3]);
    """)


def test_clip_abort_settles_while_media_runtime_is_stalled():
    run_node("""
      config.mediaGate = deferred();
      const controller = new AbortController();
      const pending = api.upscaleClip(new Blob(), {signal: controller.signal});
      await until(() => urls.size === 1);
      controller.abort();
      await assert.rejects(pending, {name: 'AbortError'});
      assert.equal(calls.engines.length, 0);
      config.mediaGate.resolve();
      const next = await api.upscaleClip(new Blob());
      assert.equal(next.frameCount, 3);
      assert.equal(calls.fetch.filter((path) => path.endsWith('mb.mjs')).length, 1);
    """)


def test_an_already_stopped_run_never_fetches():
    run_node("""
      const controller = new AbortController();
      controller.abort();
      await assert.rejects(api.upscalePicture({width: 4, height: 2}, {signal: controller.signal}), {name: 'AbortError'});
      await assert.rejects(api.upscaleClip(new Blob(), {signal: controller.signal}), {name: 'AbortError'});
      assert.equal(calls.fetch.length, 0);
    """)


def test_each_track_closes_as_soon_as_it_ends() -> None:
    """An open track with nothing queued makes the muxer hold the other
    track's samples past the size check: the sound closes at its end, and
    the picture closes before the sound tail goes in."""

    text = (Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "upscale-websr.js").read_text(encoding="utf-8")
    assert "if (next.done) { finish(); return; }" in text
    assert "if (closed) return;" in text
    tail = text[text.index("That clip has no readable frames."):]
    assert tail.index("videoSource.close();") < tail.index("await audio.drain(Infinity);")
