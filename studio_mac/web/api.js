/* Studio Mac — same-origin HTTP client.
   Every request goes to the server that served this page. Errors are
   normalised to one shape: {code, message, field, status}. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};
  const SESSION_KEY = 'studio-mac-session-id';

  function newSessionId() {
    if (global.crypto && typeof global.crypto.randomUUID === 'function') {
      return global.crypto.randomUUID();
    }
    if (global.crypto && typeof global.crypto.getRandomValues === 'function') {
      const bytes = new Uint8Array(16);
      global.crypto.getRandomValues(bytes);
      return Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('');
    }
    return 'browser-' + Date.now().toString(36) + '-' +
      Math.random().toString(36).slice(2);
  }

  function studioSessionId() {
    try {
      const stored = global.sessionStorage.getItem(SESSION_KEY);
      if (stored) return stored;
      const created = newSessionId();
      global.sessionStorage.setItem(SESSION_KEY, created);
      return created;
    } catch (err) {
      return newSessionId();
    }
  }

  const SESSION_ID = studioSessionId();

  const GENERIC = {
    400: 'The request was not accepted.',
    404: 'That was not found.',
    409: 'That cannot be done right now.',
    413: 'That file is too large.',
    415: 'That file type is not supported.',
    422: 'That request was not valid.',
    502: 'The other service sent back something unexpected.',
    503: 'The service is not ready.',
    504: 'The service took too long.',
    507: 'There is not enough free disk space.'
  };

  class ApiError extends Error {
    constructor(code, message, status, field) {
      super(message || code);
      this.name = 'ApiError';
      this.code = code || 'error';
      this.status = status || 0;
      this.field = field || null;
    }
  }

  /* The two messages that name the machine are made when they are
     needed: the server may not have said yet which system this is. */
  function messageFor(status) {
    if (status === 429) {
      return StudioMac.wording.This() +
        ' is full. Wait for a picture to finish, then try again.';
    }
    if (status === 500) {
      return 'Something went wrong on ' + StudioMac.wording.this() + '.';
    }
    return GENERIC[status] || 'Something went wrong.';
  }

  function normalize(status, payload) {
    if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
      const code = typeof payload.code === 'string' ? payload.code : null;
      const message = typeof payload.message === 'string' && payload.message
        ? payload.message
        : (typeof payload.detail === 'string' ? payload.detail : null);
      const field = typeof payload.field === 'string' ? payload.field : null;
      if (code || message) {
        return new ApiError(code || 'error', message || messageFor(status), status, field);
      }
      if (Array.isArray(payload.detail)) {
        const first = payload.detail[0];
        const text = first && typeof first.msg === 'string' ? first.msg : null;
        return new ApiError('invalid_request', text || messageFor(status), status, null);
      }
    }
    return new ApiError('error', messageFor(status), status, null);
  }

  function networkError(cause) {
    const err = new ApiError('network_error',
      StudioMac.wording.This() + ' could not be reached.', 0, null);
    err.cause = cause;
    return err;
  }

  function requestHeaders(method, headers) {
    const result = Object.assign({}, headers || {});
    result['X-Studio-Session-Id'] = SESSION_ID;
    /* Every change carries its own mark: the server only accepts a
       request that came from this page. */
    if (method !== 'GET' && method !== 'HEAD') result['X-Studio-Request'] = '1';
    return result;
  }

  async function request(method, path, options) {
    const opts = options || {};
    const init = {
      method: method,
      credentials: 'same-origin',
      headers: requestHeaders(method, opts.headers),
      signal: opts.signal
    };
    let body = null;
    if (opts.body !== undefined && opts.body !== null) {
      body = opts.body;
      if (!init.headers['Content-Type']) {
        init.headers['Content-Type'] = 'application/json';
      }
    } else if (opts.json !== undefined) {
      body = JSON.stringify(opts.json);
      init.headers['Content-Type'] = 'application/json';
    }

    if (body !== null) init.body = body;

    let response;
    try {
      response = await fetch(path, init);
    } catch (cause) {
      if (cause && cause.name === 'AbortError') throw cause;
      throw networkError(cause);
    }

    if (response.status === 204) return null;

    const contentType = response.headers.get('content-type') || '';
    let payload = null;
    if (contentType.indexOf('application/json') >= 0) {
      try {
        payload = await response.json();
      } catch (cause) {
        payload = null;
      }
    }

    if (!response.ok) throw normalize(response.status, payload);
    return payload;
  }

  function uploadWithProgress(path, blob, headers, onProgress, options) {
    const opts = options || {};
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', path);
      const requestHeadersForUpload = requestHeaders('POST', headers);
      Object.keys(requestHeadersForUpload).forEach((key) => {
        xhr.setRequestHeader(key, requestHeadersForUpload[key]);
      });
      xhr.upload.addEventListener('progress', (event) => {
        if (!event.lengthComputable || !onProgress) return;
        onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
      });
      xhr.addEventListener('load', () => {
        if (xhr.status === 204) {
          resolve(null);
          return;
        }
        let payload = null;
        if ((xhr.getResponseHeader('content-type') || '').indexOf('application/json') >= 0) {
          try { payload = JSON.parse(xhr.responseText); } catch (cause) { payload = null; }
        }
        if (xhr.status < 200 || xhr.status >= 300) {
          reject(normalize(xhr.status, payload));
          return;
        }
        resolve(payload);
      });
      xhr.addEventListener('error', () => reject(networkError()));
      xhr.addEventListener('abort', () => reject(new ApiError('aborted', 'The upload was stopped.', 0, null)));
      if (opts.signal) {
        if (opts.signal.aborted) xhr.abort();
        else opts.signal.addEventListener('abort', () => xhr.abort(), {once: true});
      }
      xhr.send(blob);
    });
  }

  /* The estimates this session has asked for. The answer only changes when
     this Mac has made a new kind of picture, so it is kept for the
     session. A clip edit is not kept: this Mac may have learned the time
     of a clip edit since the last answer. */
  const estimateCache = new Map();

  /* The fields of a question about the time of a render. Every screen
     that asks names them here, and nowhere else: the picture screen, the
     clip screen and the take screen all speak the same shape. */
  const ESTIMATE_SHAPE = [
    ['connectorId', 'connector_id', 'text'],
    ['engineId', 'engine_id', 'text'],
    ['capability', 'capability', 'text'],
    ['refs', 'refs', 'number'],
    ['speedLora', 'speed_lora', 'switch'],
    ['width', 'width', 'number'],
    ['height', 'height', 'number'],
    ['editSize', 'edit_size', 'text'],
    ['sourceJobId', 'source_job_id', 'text'],
    ['sourceAssetId', 'source_asset_id', 'text'],
    ['sourceArtifactId', 'source_artifact_id', 'text'],
    ['sourceDurationMs', 'source_duration_ms', 'number'],
    ['videoResolution', 'video_resolution', 'text'],
    ['steps', 'steps', 'number'],
    ['videoDurationS', 'video_duration_s', 'number']
  ];

  /* The shape of one question, as the fields that carry it. A field that
     is not there is not asked about. */
  function estimateShape(shape) {
    const info = shape || {};
    const out = {};
    ESTIMATE_SHAPE.forEach((entry) => {
      const value = info[entry[0]];
      if (value === undefined || value === null || value === '') return;
      out[entry[0]] = value;
    });
    return out;
  }

  /* The question the Mac is asked about the time of a render. */
  function estimateQuery(shape) {
    const info = estimateShape(shape);
    const parts = [];
    ESTIMATE_SHAPE.forEach((entry) => {
      const value = info[entry[0]];
      if (value === undefined) return;
      if (entry[2] === 'switch') {
        parts.push(entry[1] + '=' + (value ? 'true' : 'false'));
        return;
      }
      parts.push(entry[1] + '=' + encodeURIComponent(String(value)));
    });
    return '/api/estimate?' + parts.join('&');
  }

  async function estimate(query) {
    const info = estimateShape(query);
    const path = estimateQuery(query);
    /* A clip edit is asked for again: this Mac may have finished one
       since the last answer, and then it knows the time. */
    const ofClip = Boolean(info.sourceDurationMs || info.videoResolution);
    const kept = !ofClip;
    if (kept && estimateCache.has(path)) return estimateCache.get(path);
    const pending = request('GET', path).then((body) => {
      return body || null;
    }, () => {
      /* The Mac did not answer. The estimate is asked for again later. */
      estimateCache.delete(path);
      return null;
    });
    if (kept) estimateCache.set(path, pending);
    return pending;
  }

  const api = {
    ApiError: ApiError,
    request: request,
    get: function (path, options) { return request('GET', path, options); },
    post: function (path, json, options) { return request('POST', path, Object.assign({}, options, {json: json})); },
    patch: function (path, json, options) { return request('PATCH', path, Object.assign({}, options, {json: json})); },
    put: function (path, json, options) { return request('PUT', path, Object.assign({}, options, {json: json})); },
    del: function (path, options) { return request('DELETE', path, options); },
    estimate: estimate,
    estimateShape: estimateShape,
    estimateQuery: estimateQuery,

    /* A raw-body upload. The server names the file itself; the metadata
       rides in headers. */
    upload: function (path, blob, headers, options) {
      return request('POST', path, Object.assign({}, options, {
        headers: headers || {}, body: blob
      }));
    },

    uploadWithProgress: uploadWithProgress,

    /* The bytes of an artifact, addressed the way the server published it. */
    artifactUrl: function (jobId, artifactId, thumbnail) {
      const base = '/api/jobs/' + encodeURIComponent(jobId) + '/artifacts/' + encodeURIComponent(artifactId);
      return thumbnail ? base + '/thumbnail' : base;
    },

    /* The server's own message, or a readable fallback. */
    messageOf: function (err) {
      if (!err) return 'Something went wrong.';
      if (typeof err.message === 'string' && err.message) return err.message;
      return messageFor(err.status || 0);
    },

    codeOf: function (err) {
      return err && typeof err.code === 'string' ? err.code : 'error';
    }
  };

  StudioMac.api = api;
})(window);
