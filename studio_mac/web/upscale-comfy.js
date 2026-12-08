/* Studio Mac — the picture upscale of a ComfyUI service.

   The screen of the upscale offers two places: the upscaler of the page
   and the ComfyUI of the operator. This file is the second one: it takes
   one picture, makes it bigger on that service, and shows what came out.
   The job is in the Gallery already, so there is nothing to save. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const TOOL_ID = 'upscale';
  const CAPABILITY = 'image_upscale';

  /* The engines of the place, as its capability publishes them: a machine
     without the 4x file does not offer the 4x engine. */
  function enginesOf(spec) {
    const capability = StudioMac.state.capability(spec.id, CAPABILITY);
    const engines = capability && Array.isArray(capability.engines)
      ? capability.engines : [];
    return engines.filter((engine) => engine && engine.id);
  }

  /* How many times bigger the engine makes a picture: the number in the
     name of the engine (Real-ESRGAN 2x, Real-ESRGAN 4x). */
  function factorOf(engine) {
    const said = String((engine && engine.label) || (engine && engine.id) || '');
    const found = said.match(/(\d+)\s*x/i);
    return found ? Number(found[1]) : 2;
  }

  /* The name of the place, as the row of the places says it. */
  function placeName(spec) {
    const name = String((spec && spec.label) || (spec && spec.id) || '');
    return name + ' · ComfyUI';
  }

  function render(options) {
    const opts = options || {};
    const spec = opts.spec;
    const host = StudioMac.upscaleHost;
    const node = ui.el('div', 'stack');
    const model = {engine: null, source: null, working: false, stopped: false};

    const engineRow = ui.el('div', 'chips');
    engineRow.setAttribute('data-testid', 'upscale-engines');
    const preview = ui.el('div', 'stack');
    preview.setAttribute('data-testid', 'upscale-preview');
    const status = ui.el('div', 'status');
    status.setAttribute('role', 'status');
    const run = ui.button('ds-btn ds-btn--primary',
      'Upscale on ' + placeName(spec), () => start(),
      {icon: 'image', testid: 'upscale-comfy-run'});

    /* The engines of the place: the machine holds what it holds. The row
       of them lives in the options of the screen, where the engine is
       chosen. */
    function paintEngines() {
      ui.clear(engineRow);
      enginesOf(spec).forEach((engine) => {
        const chip = ui.button('chip', engine.label || engine.id, () => {
          if (model.working) return;
          model.engine = engine;
          paintEngines();
          paintChosen();
          if (typeof opts.onEngine === 'function') opts.onEngine();
        });
        chip.setAttribute('data-testid', 'upscale-engine-' + engine.id);
        if (model.engine && model.engine.id === engine.id) chip.classList.add('is-on');
        if (!StudioMac.state.engineUsable(engine)) chip.disabled = true;
        engineRow.appendChild(chip);
      });
    }

    /* The picture that was picked, with the size it will have. It stays
       until the finished picture takes its place. */
    function paintChosen() {
      if (!model.source) return;
      host.showChosen(preview, model.source.job, factorOf(model.engine));
    }

    function paintRun() {
      run.disabled = model.working || !model.source || !model.engine;
    }

    /* What came out of the service. It is in the Gallery already. */
    function paintResult(job) {
      ui.clear(preview);
      const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
      const artifact = artifacts[0];
      if (!artifact) return;
      const box = ui.el('div', 'preview chosen-preview');
      const image = ui.el('img');
      image.src = artifact.url ||
        StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, false);
      image.alt = 'The bigger picture';
      box.appendChild(image);
      const open = ui.button('ds-btn ds-btn--secondary', 'Open in Gallery', () => {
        host.openGallery();
      }, {icon: 'image'});
      open.setAttribute('data-testid', 'upscale-gallery');
      box.appendChild(open);
      preview.appendChild(box);
    }

    function takeJob(job) {
      const artifact = job && Array.isArray(job.artifacts) ? job.artifacts[0] : null;
      if (!artifact) return;
      model.source = {job: job, jobId: job.job_id, artifactId: artifact.artifact_id};
      paintChosen();
      status.className = 'status';
      status.textContent = '';
      paintRun();
    }

    async function start() {
      if (model.working || !model.source || !model.engine) return;
      /* A service that sends the picture away asks the operator first. */
      const agreed = await ui.confirmOffBox(spec, {
        capability: CAPABILITY,
        engineId: model.engine.id
      });
      if (!agreed) return;
      model.working = true;
      paintRun();
      status.className = 'status';
      status.textContent = 'Making it bigger on ' + placeName(spec) + '…';
      try {
        const job = await StudioMac.api.post('/api/jobs', {
          tool_id: TOOL_ID,
          connector_id: spec.id,
          capability: CAPABILITY,
          prompt: '',
          engine_id: model.engine.id,
          inputs: [{
            role: 'reference_image',
            source: 'job_artifact',
            id: model.source.jobId,
            artifact_id: model.source.artifactId
          }],
          offbox_consent: true
        });
        const finished = await ui.pollJob(job.job_id, {
          interval: 2000,
          onLost: (err) => StudioMac.router.reportError(err)
        });
        if (model.stopped) return;
        if (finished && finished.state === 'completed') {
          status.className = 'status status--ok';
          status.textContent = 'The bigger picture is ready.';
          paintResult(finished);
        } else if (finished && finished.state === 'cancelled') {
          status.textContent = 'The work was stopped.';
        } else {
          status.className = 'status status--error';
          status.textContent = finished && finished.error
            ? finished.error.message : 'The picture could not be made bigger.';
        }
      } catch (err) {
        status.className = 'status status--error';
        status.textContent = StudioMac.api.messageOf(err);
        StudioMac.router.reportError(err);
      } finally {
        model.working = false;
        if (!model.stopped) paintRun();
      }
    }

    const picker = host.picker({
      title: 'Choose a picture',
      allowUnavailable: true,
      onPick: (job) => takeJob(job)
    });

    node.appendChild(picker.node);
    node.appendChild(preview);
    node.appendChild(status);
    node.appendChild(run);
    const engines = enginesOf(spec);
    model.engine = engines.length ? engines[0] : null;
    paintEngines();
    paintRun();

    return {
      node: node,
      /* The row of the engines, for the options of the screen. */
      engines: engineRow,
      /* The name of the engine that is in force. */
      engineName: function () {
        return model.engine ? (model.engine.label || model.engine.id) : '';
      },
      destroy: function () {
        model.stopped = true;
        if (picker.destroy) picker.destroy();
      }
    };
  }

  StudioMac.upscaleComfy = {render: render};
})(window);
