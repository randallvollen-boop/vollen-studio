(function (host, global) {
  'use strict';
  const StudioMac = global.StudioMac;
  let leave = function () {};

  function render() {
    const root = host.el('div', 'stack');
    const modeRow = host.el('div', 'chips');
    const preview = host.el('div', 'stack');
    const notice = host.el('div', 'field-hint',
      'Free · runs in your browser on this Mac. Nothing leaves this Mac.');
    const compatibility = host.el('div', 'field-hint', 'Needs Chrome or Safari 26.');
    const status = host.el('div', 'field-hint');
    const actions = host.el('div', 'row');
    let chosen = null;
    let result = null;
    let resultUrl = '';
    let slider = null;
    let mode = 'balanced';
    let activeWork = null;
    let alive = true;

    function current(work) {
      return alive && activeWork === work && !work.controller.signal.aborted;
    }

    function clearResult() {
      if (slider && slider.destroy) slider.destroy();
      slider = null;
      preview.textContent = '';
      if (resultUrl) global.URL.revokeObjectURL(resultUrl);
      resultUrl = '';
      result = null;
      save.removeAttribute('data-saved');
      save.textContent = 'Save to Gallery';
      save.disabled = true;
      download.disabled = true;
      share.disabled = true;
    }

    function cancelWork() {
      if (activeWork) activeWork.controller.abort();
      activeWork = null;
    }

    function setBusy(busy) {
      runButton.disabled = busy || !chosen;
      stop.disabled = !busy;
      save.disabled = busy || !result;
      download.disabled = busy || !result;
      share.disabled = busy || !result;
      modeRow.querySelectorAll('button').forEach((chip) => { chip.disabled = busy; });
    }

    /* The picture that was picked, with the size it will have. It stays
       until the bigger picture takes its place. */
    function showChosen() {
      if (!chosen) return;
      preview.textContent = '';
      const artifact = (chosen.artifacts || [])[0];
      if (!artifact) return;
      const box = host.el('div', 'preview chosen-preview');
      box.setAttribute('data-testid', 'upscale-chosen');
      const image = host.el('img');
      image.src = artifact.thumbnail_url || host.jobUrl(chosen.job_id);
      image.alt = 'The picture to enlarge';
      box.appendChild(image);
      const width = Number(artifact.width);
      const height = Number(artifact.height);
      if (width > 0 && height > 0) {
        box.appendChild(host.el('div', 'field-hint', width + ' × ' + height +
          ' → ' + (width * 2) + ' × ' + (height * 2)));
      }
      preview.appendChild(box);
    }

    function paintModes() {
      modeRow.textContent = '';
      ['balanced', 'best'].forEach((id) => {
        const info = StudioMac.upscaleWebSR.modeInfo(id);
        const label = id === 'balanced' ? 'Balanced (faster)' : 'Best (sharper)';
        const chip = host.button('chip', label, () => {
          if (activeWork) return;
          mode = id;
          clearResult();
          showChosen();
          status.textContent = '';
          paintModes();
          setBusy(false);
        });
        chip.setAttribute('data-testid', 'upscale-mode-' + id);
        chip.setAttribute('data-network', info.networkName || '');
        if (mode === id) chip.classList.add('is-on');
        modeRow.appendChild(chip);
      });
    }

    const picker = host.picker({title: 'Choose a picture', onPick: (job) => {
      if (!alive) return;
      cancelWork();
      chosen = job;
      clearResult();
      showChosen();
      status.textContent = 'Picture selected.';
      setBusy(false);
    }});

    async function run() {
      if (!chosen || activeWork) {
        if (!chosen) status.textContent = 'Choose a picture first.';
        return;
      }
      const source = {jobId: chosen.job_id, url: host.jobUrl(chosen.job_id)};
      const runMode = mode;
      const work = {controller: new global.AbortController()};
      activeWork = work;
      clearResult();
      showChosen();
      status.textContent = 'Loading picture…';
      setBusy(true);
      let bitmap = null;
      try {
        const response = await global.fetch(source.url, {signal: work.controller.signal});
        if (!current(work)) return;
        if (!response.ok) throw new Error('Could not read that picture.');
        const bytes = await response.blob();
        if (!current(work)) return;
        bitmap = await global.createImageBitmap(bytes);
        if (!current(work)) return;
        status.textContent = 'Upscaling on this Mac…';
        const output = await StudioMac.upscaleWebSR.upscalePicture(bitmap, {
          mode: runMode,
          signal: work.controller.signal,
          onProgress: () => {
            if (current(work)) status.textContent = 'Upscaling on this Mac…';
          }
        });
        if (!current(work)) return;
        result = {blob: output.blob, mode: output.mode || runMode, parentId: source.jobId};
        resultUrl = global.URL.createObjectURL(result.blob);
        slider = host.beforeAfter.create({before: source.url, after: resultUrl,
          beforeAlt: 'Original picture', afterAlt: 'Upscaled picture'});
        /* The bigger picture takes the place of the chosen one. */
        preview.textContent = '';
        preview.appendChild(slider.node || slider);
        status.textContent = output.width + ' × ' + output.height + ' · ready to save.';
      } catch (error) {
        if (current(work) && error.name !== 'AbortError') status.textContent = StudioMac.api.messageOf(error);
      } finally {
        if (bitmap) bitmap.close();
        if (activeWork === work) {
          activeWork = null;
          if (alive && work.controller.signal.aborted) status.textContent = 'Stopped. You can try again.';
          if (alive) setBusy(false);
        }
      }
    }

    const runButton = host.button('ds-btn ds-btn--primary', 'Upscale', run, {icon: 'image'});
    runButton.setAttribute('data-testid', 'upscale-run');
    const stop = host.button('ds-btn ds-btn--secondary', 'Stop', () => {
      if (activeWork) activeWork.controller.abort();
    }, {icon: 'close'});
    stop.setAttribute('data-testid', 'upscale-stop');
    const save = host.button('ds-btn ds-btn--secondary', 'Save to Gallery', async () => {
      if (!result || activeWork) return;
      if (save.getAttribute('data-saved') === 'true') {
        host.openGallery();
        return;
      }
      const saved = result;
      const controller = new global.AbortController();
      const saveWork = {controller: controller};
      activeWork = saveWork;
      status.textContent = 'Saving to Gallery…';
      setBusy(true);
      try {
        await host.saveDerived({blob: saved.blob, parentId: saved.parentId, mode: saved.mode,
          signal: controller.signal});
        if (!current(saveWork) || result !== saved) return;
        save.setAttribute('data-saved', 'true');
        save.textContent = 'Open Gallery';
        status.textContent = 'Saved to Gallery.';
      } catch (error) {
        if (current(saveWork) && error.name !== 'AbortError') status.textContent = StudioMac.api.messageOf(error);
      } finally {
        if (activeWork === saveWork) {
          activeWork = null;
          if (alive && controller.signal.aborted) status.textContent = 'Stopped. Check Gallery before saving again.';
          if (alive) setBusy(false);
        }
      }
    });
    const download = host.button('ds-btn ds-btn--secondary', 'Download', () => {
      if (!result) return;
      const link = global.document.createElement('a');
      link.href = resultUrl;
      link.download = 'upscale.png';
      link.click();
    });
    const share = host.button('ds-btn ds-btn--secondary', 'Share', () => {
      if (result) host.share({blob: result.blob, resultUrl: resultUrl});
    });

    actions.appendChild(runButton);
    actions.appendChild(stop);
    actions.appendChild(save);
    actions.appendChild(download);
    actions.appendChild(share);
    paintModes();
    root.appendChild(modeRow);
    root.appendChild(notice);
    root.appendChild(compatibility);
    root.appendChild(picker.node);
    root.appendChild(actions);
    root.appendChild(status);
    root.appendChild(preview);
    setBusy(false);
    leave = function () {
      alive = false;
      cancelWork();
      clearResult();
      if (picker.destroy) picker.destroy();
    };
    return root;
  }

  host.registerTool({label: 'Upscale', hint: 'Make a picture 2x larger in this browser.',
    render: render, leave: () => leave()});
})(window.StudioMac.upscaleHost, window);
