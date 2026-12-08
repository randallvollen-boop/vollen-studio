/* Studio Mac — the gallery: the thumbnail grid, the viewer, upload,
   share, download, the two-step delete and "Start from this". */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac;
  const ui = StudioMac.ui;
  const state = StudioMac.state;

  /* How many pictures one page holds. It is not a choice: thirty
     pictures fill the screen, and turn quickly. */
  const PAGE_SIZE = 30;

  /* How often the gallery looks again while something is being made. */
  const REFRESH_MS = 5000;
  const ASSET_KINDS = [
    {kind: 'character', label: 'Character'},
    {kind: 'pose', label: 'Pose'},
    {kind: 'outfit', label: 'Outfit'},
    {kind: 'location', label: 'Location'}
  ];

  /* The states a job is still being made in. */
  const ACTIVE_STATES = ['queued', 'submitted', 'running', 'fetching'];

  /* Where the favourites of this device are kept. */
  const FAVOURITES_KEY = 'studio-mac-favourites';

  /* Where the page of the gallery is kept, so that coming back from
     Quick Create lands on the same page. */
  const PAGE_KEY = 'studio-mac-gallery-page';

  /* Where the filter of the gallery is kept, for this visit only. */
  const FILTER_KEY = state.GALLERY_FILTER_KEY || 'studio-mac-gallery-filter';

  /* The filter that shows the pictures ComfyUI wrote into its own
     output folder. */
  const COMFY_FILTER = 'comfy';

  /* The filter that shows the pictures this Mac made for the saved
     prompts. They are left out of the gallery: they stand for a prompt
     and not for a picture of their own. */
  const COVERS_FILTER = 'covers';
  const COVERS_TOOL = 'prompt-cover';

  /* The filter that shows the jobs that did not finish: they are not
     pictures, so they do not take a tile. They wait behind a chip of
     their own, and they are found there. */
  const UNFINISHED_FILTER = 'unfinished';

  /* The filter that shows every job of this Mac: the pictures, the
     clips and the jobs that are still being made. One job is one row,
     however many pictures it made. */
  const JOBS_FILTER = 'jobs';

  function readFavourites() {
    try {
      const raw = global.localStorage.getItem(FAVOURITES_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed.map((id) => String(id)) : [];
    } catch (err) {
      /* private mode: the star is only for this page */
      return [];
    }
  }

  function writeFavourites(ids) {
    try {
      global.localStorage.setItem(FAVOURITES_KEY, JSON.stringify(ids));
    } catch (err) {
      /* private mode: the star is only for this page */
    }
  }

  /* The page the gallery was on. It is remembered on this device only. */
  function readStoredPage() {
    try {
      const page = parseInt(global.sessionStorage.getItem(PAGE_KEY), 10);
      if (Number.isFinite(page) && page > 0) return page;
    } catch (err) {
      /* private mode: the page is only for this visit */
    }
    return 1;
  }

  function rememberPage(page) {
    try {
      global.sessionStorage.setItem(PAGE_KEY, String(page));
    } catch (err) {
      /* private mode: the page is only for this visit */
    }
  }

  /* The filter the gallery was on. It is remembered for this visit. */
  function readStoredFilter() {
    try {
      const value = global.sessionStorage.getItem(FILTER_KEY);
      if (value === 'favourites' || value === COMFY_FILTER || value === COVERS_FILTER ||
          value === UNFINISHED_FILTER || value === JOBS_FILTER) {
        return value;
      }
    } catch (err) {
      /* private mode: the filter is only for this visit */
    }
    return 'all';
  }

  /* Whether Private pictures are shown: off by default, for this visit. */
  const SHOW_PRIVATE_KEY = 'studio-mac.gallery.show-private';

  function readShowPrivate() {
    try {
      return global.sessionStorage.getItem(SHOW_PRIVATE_KEY) === '1';
    } catch (err) {
      return false;
    }
  }

  function rememberShowPrivate(on) {
    try {
      global.sessionStorage.setItem(SHOW_PRIVATE_KEY, on ? '1' : '0');
    } catch (err) {
      /* private mode: the choice is only for this page */
    }
  }

  /* Whether the gallery shows everything, only photos or only videos,
     for this visit. */
  const MEDIA_KEY = 'studio-mac.gallery.media';

  function readMedia() {
    try {
      const value = global.sessionStorage.getItem(MEDIA_KEY);
      if (value === 'image' || value === 'video') return value;
    } catch (err) {
      /* private mode: the choice is only for this page */
    }
    return 'all';
  }

  function rememberMedia(media) {
    try {
      global.sessionStorage.setItem(MEDIA_KEY, media);
    } catch (err) {
      /* private mode: the choice is only for this page */
    }
  }

  /* A gallery query that asks for photos or videos only. */
  function withMedia(query, media) {
    return media === 'image' || media === 'video' ? query + '&media_type=' + media : query;
  }

  /* A gallery query that also asks for Private pictures when they are
     shown. */
  function withPrivate(query, show) {
    return show ? query + '&show_private=1' : query;
  }

  /* The inputs a tile of a job on its way shows: four small pictures at
     most, and how many more there are. */
  function tileInputs(inputs) {
    const list = Array.isArray(inputs) ? inputs : [];
    return {shown: list.slice(0, 4), more: Math.max(0, list.length - 4)};
  }

  function rememberFilter(kind) {
    try {
      global.sessionStorage.setItem(FILTER_KEY, String(kind));
    } catch (err) {
      /* private mode: the filter is only for this visit */
    }
  }

  function artifactOf(job) {
    if (!job || !Array.isArray(job.artifacts) || !job.artifacts.length) return null;
    return job.artifacts[0];
  }

  /* A job may return more than one picture. Each artifact is its own
     gallery entry, while actions that change or delete it still belong to
     the one job that owns all of the results. */
  function entriesOf(jobs) {
    return (jobs || []).reduce((entries, job) => {
      const artifacts = job && Array.isArray(job.artifacts) ? job.artifacts : [];
      const media = artifacts.filter((artifact) => artifact &&
        artifact.media_type === job.media_type);
      if (job && job.state === 'completed' && media.length > 1) {
        media.forEach((artifact) => {
          entries.push(Object.assign({}, job, {artifacts: [artifact]}));
        });
      } else {
        entries.push(job);
      }
      return entries;
    }, []);
  }

  /* The question before a delete. A delete takes the whole job, so a
     picture made together with others says that they go with it. */
  function deleteQuestion(entries, jobId) {
    const others = (entries || []).filter((item) =>
      item && item.job_id === jobId).length - 1;
    if (others < 1) return 'Delete this picture for good?';
    return 'Delete this picture and the ' + others + ' other' +
      (others === 1 ? '' : 's') + ' made with it?';
  }

  /* A clip shows its length only when the length is known: an unknown
     length is no badge, not 0:00. */
  function hasLength(durationMs) {
    return typeof durationMs === 'number' && Number.isFinite(durationMs) && durationMs > 0;
  }

  /* Why a job did not finish, in the words of the Mac. */
  function unfinishedReason(job) {
    if (job && job.state === 'cancelled') return 'You stopped this one.';
    if (job && job.error && job.error.message) return job.error.message;
    return 'This job did not finish.';
  }

  /* The moment a job stopped, when it stopped. */
  function unfinishedMoment(job) {
    if (!job) return '';
    return job.completed_at || job.updated_at || job.created_at || '';
  }

  /* The name of the tool, or of the screen, the job came from. The
     modes of Edit video are Edit video's own: they say the screen and
     not the tool they are made with. */
  function jobScreenName(job) {
    return state.jobScreenName(job);
  }

  /* What a row says the job was: the screen, and the plain name of the
     mode it was made in. */
  function unfinishedName(job) {
    return state.jobName(job);
  }

  /* The service the job ran on, as the Mac names it. */
  function unfinishedService(job) {
    return state.jobServiceName(job);
  }

  /* The jobs that did not finish, newest first: a job that stopped just
     now is above one that stopped long ago. */
  function unfinishedRows(jobs) {
    const rows = (jobs || []).slice();
    rows.sort((left, right) => state.jobMoment(right) - state.jobMoment(left));
    return rows;
  }

  StudioMac.galleryWords = {
    hasLength: hasLength,
    deleteQuestion: deleteQuestion,
    withPrivate: withPrivate,
    withMedia: withMedia,
    tileInputs: tileInputs,
    unfinishedReason: unfinishedReason,
    unfinishedMoment: unfinishedMoment,
    jobScreenName: jobScreenName,
    unfinishedName: unfinishedName,
    unfinishedService: unfinishedService,
    unfinishedRows: unfinishedRows
  };

  function sameEntry(left, right) {
    const leftArtifact = artifactOf(left);
    const rightArtifact = artifactOf(right);
    return Boolean(left && right && left.job_id === right.job_id &&
      leftArtifact && rightArtifact &&
      leftArtifact.artifact_id === rightArtifact.artifact_id);
  }

  function isActive(job) {
    return Boolean(job) && ACTIVE_STATES.indexOf(job.state) >= 0;
  }

  /* What the tile says under a picture that is not finished. */
  function stateText(state) {
    if (state === 'failed') return 'Failed';
    if (state === 'cancelled') return 'Cancelled';
    return 'Making…';
  }

  function artifactUrl(job, artifact, thumbnail) {
    if (!artifact) return '';
    if (thumbnail && artifact.thumbnail_url) return artifact.thumbnail_url;
    if (artifact.url) return artifact.url;
    return StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, Boolean(thumbnail));
  }

  StudioMac.screens['#gallery'] = {
    title: 'Gallery',

    mount: function (root) {
      const model = {
        items: [],
        unfinished: [],
        unfinishedTotal: 0,
        page: readStoredPage(),
        pages: 1,
        total: 0,
        pageSize: PAGE_SIZE,
        loading: false,
        requestCounter: 0,
        stopped: false,
        favourites: readFavourites(),
        showPrivate: readShowPrivate(),
        media: readMedia(),
        filter: 'all',
        refreshTimer: null,
        /* The pictures ComfyUI wrote into its own output folder. */
        comfyItems: [],
        comfyPage: 1,
        comfyPages: 1,
        comfyTotal: 0,
        comfyLoading: false,
        /* The pictures that were already brought into the gallery. */
        comfyImported: {},
        /* Every job of this Mac: one row for each job, however many
           pictures it made. */
        jobs: [],
        jobsPage: 1,
        jobsPages: 1,
        jobsTotal: 0,
        jobsLoading: false,
        jobsRequest: 0
      };

      const screen = ui.el('section', 'screen screen--wide');
      screen.setAttribute('data-screen', 'gallery');

      const header = ui.el('header', 'screen-header');
      const titleBox = ui.el('div');
      titleBox.appendChild(ui.el('h1', 'screen-title', 'Gallery'));
      titleBox.appendChild(ui.el('p', 'screen-subtitle', "Pictures and clips you've made or uploaded."));
      header.appendChild(titleBox);
      header.appendChild(ui.guideButton('gallery-and-recipes'));
      const upload = ui.button('ds-btn ds-btn--primary', 'Upload', () => file.click(), {icon: 'upload'});
      upload.setAttribute('data-testid', 'gallery-upload');
      header.appendChild(upload);
      const file = ui.el('input');
      file.type = 'file';
      file.accept = 'image/*';
      file.multiple = true;
      file.hidden = true;
      file.setAttribute('data-testid', 'gallery-file');
      file.addEventListener('change', () => {
        const chosen = file.files ? Array.prototype.slice.call(file.files) : [];
        file.value = '';
        if (chosen.length) uploadPictures(chosen, upload);
      });
      header.appendChild(file);
      screen.appendChild(header);

      const banner = ui.el('div');
      screen.appendChild(banner);

      const filterRow = ui.el('div', 'chips chips--scroll');
      filterRow.setAttribute('data-testid', 'gallery-filters');
      const allChip = ui.button('chip is-on', 'All pictures', () => setFilter('all'));
      allChip.setAttribute('data-testid', 'gallery-filter-all');
      const favouriteChip = ui.button('chip', 'Favourites', () => setFilter('favourites'), {icon: 'star'});
      favouriteChip.setAttribute('data-testid', 'gallery-filter-favourites');
      favouriteChip.setAttribute('title', 'Saved on this device');
      const comfyChip = ui.button('chip', 'ComfyUI', () => setFilter(COMFY_FILTER), {icon: 'image'});
      comfyChip.setAttribute('data-testid', 'gallery-filter-comfy');
      comfyChip.setAttribute('title', 'Pictures ComfyUI wrote in its own folder');
      const coversChip = ui.button('chip', 'Prompt pictures', () => setFilter(COVERS_FILTER), {icon: 'image'});
      coversChip.setAttribute('data-testid', 'gallery-filter-covers');
      coversChip.setAttribute('title', 'The pictures that stand for the saved prompts');
      /* The jobs that did not finish are behind a chip of their own: they
         are not pictures, and they would take the whole grid. */
      const unfinishedChip = ui.button('chip', "Didn't finish (0)",
        () => setFilter(UNFINISHED_FILTER));
      unfinishedChip.setAttribute('data-testid', 'gallery-filter-unfinished');
      unfinishedChip.setAttribute('title', 'The jobs that failed or were stopped');
      /* Every job of this Mac is behind a chip of its own: the jobs that
         are still being made are not pictures either. */
      const jobsChip = ui.button('chip', 'All jobs', () => setFilter(JOBS_FILTER));
      jobsChip.setAttribute('data-testid', 'gallery-filter-jobs');
      jobsChip.setAttribute('title', 'Every job of this Mac, the newest first');
      filterRow.appendChild(allChip);
      filterRow.appendChild(favouriteChip);
      /* The folder of a ComfyUI on another machine is not here: there is
         nothing of it to show. The bootstrap may still be on its way, so
         the chip is taken away when it lands. */
      if (!StudioMac.state.comfyIsRemote()) {
        filterRow.appendChild(comfyChip);
        if (!StudioMac.state.data.bootstrap) {
          StudioMac.state.load().then(function () {
            if (StudioMac.state.comfyIsRemote() && comfyChip.parentNode) {
              comfyChip.parentNode.removeChild(comfyChip);
            }
          });
        }
      }
      filterRow.appendChild(coversChip);
      filterRow.appendChild(unfinishedChip);
      filterRow.appendChild(jobsChip);
      screen.appendChild(filterRow);

      /* Photos, videos or both, and the Private pictures: one small row.
         Private pictures stay out of the gallery unless the box is ticked. */
      const viewRow = ui.el('div', 'gallery-private-toggle');
      viewRow.setAttribute('data-testid', 'gallery-view-row');
      const mediaChips = {};
      [['all', 'All'], ['image', 'Photos'], ['video', 'Videos']].forEach(([media, label]) => {
        const chip = ui.button('chip', label, () => {
          if (model.media === media) return;
          model.media = media;
          rememberMedia(media);
          Object.keys(mediaChips).forEach((key) => {
            mediaChips[key].classList.toggle('is-on', key === media);
          });
          loadPage(1);
        });
        chip.setAttribute('data-testid', 'gallery-media-' + media);
        chip.classList.toggle('is-on', model.media === media);
        mediaChips[media] = chip;
        viewRow.appendChild(chip);
      });
      const privateRow = ui.el('label', 'gallery-private-box');
      const privateBox = ui.el('input');
      privateBox.type = 'checkbox';
      privateBox.checked = model.showPrivate;
      privateBox.setAttribute('data-testid', 'gallery-show-private');
      privateBox.addEventListener('change', () => {
        model.showPrivate = privateBox.checked;
        rememberShowPrivate(model.showPrivate);
        loadUnfinished().then(() => {
          /* The page that is on now is read again: the private jobs are
             in it now, or they are not. */
          if (model.filter === JOBS_FILTER) return loadJobsPage(1);
          return loadPage(1);
        });
      });
      privateRow.appendChild(privateBox);
      privateRow.appendChild(ui.el('span', '', 'Show private'));
      viewRow.appendChild(privateRow);
      screen.appendChild(viewRow);

      const grid = ui.el('div', 'media-grid gallery-grid');
      grid.setAttribute('data-testid', 'gallery-grid');
      screen.appendChild(grid);

      /* The pager under the grid: the page that is on now, and the way
         to the ones beside it. */
      const pager = ui.el('div', 'gallery-pager');
      pager.setAttribute('data-testid', 'gallery-pager');
      screen.appendChild(pager);

      /* The jobs that did not finish. They are not pictures, so they do
         not take a tile: they wait behind the chip of their own, and each
         one says what it was and why it stopped. */
      const unfinishedList = ui.el('div', 'gallery-unfinished-list');
      unfinishedList.setAttribute('data-testid', 'gallery-unfinished');
      screen.appendChild(unfinishedList);

      /* Every job of this Mac. One job is one row, however many
         pictures it made. */
      const jobsList = ui.el('div', 'gallery-unfinished-list');
      jobsList.setAttribute('data-testid', 'gallery-jobs');
      screen.appendChild(jobsList);

      root.appendChild(screen);

      function paintBanner() {
        ui.clear(banner);
        state.systemNotices().forEach((notice) => {
          banner.appendChild(ui.el('div', 'system-banner system-banner--' + notice.kind, notice.text));
        });
      }

      function isFavourite(jobId) {
        return model.favourites.indexOf(String(jobId)) >= 0;
      }

      /* The star: a picture that is worth finding again. It is kept on
         this device and nowhere else. */
      function toggleFavourite(jobId) {
        const id = String(jobId);
        const at = model.favourites.indexOf(id);
        if (at >= 0) model.favourites.splice(at, 1);
        else model.favourites.push(id);
        writeFavourites(model.favourites);
        paint();
        return at < 0;
      }

      function markUnfinishedSeen() {
        state.markUnfinishedSeen();
        StudioMac.router.paintGalleryBadge(0);
      }

      function setFilter(kind) {
        const was = model.filter;
        model.filter = kind;
        rememberFilter(kind);
        allChip.classList.toggle('is-on', kind === 'all');
        favouriteChip.classList.toggle('is-on', kind === 'favourites');
        comfyChip.classList.toggle('is-on', kind === COMFY_FILTER);
        coversChip.classList.toggle('is-on', kind === COVERS_FILTER);
        unfinishedChip.classList.toggle('is-on', kind === UNFINISHED_FILTER);
        jobsChip.classList.toggle('is-on', kind === JOBS_FILTER);
        /* The ComfyUI folder holds files, not jobs: the queue of this
           studio and the jobs that did not finish have nothing to do
           with it, and the banner goes away with them. */
        banner.hidden = kind === COMFY_FILTER;
        screen.classList.toggle('is-comfy', kind === COMFY_FILTER);
        /* The photos and the videos are not asked for while the jobs are
           on: a row of a job says what it is. The private box stays: a
           private job is a job too. */
        showMediaChips(kind !== UNFINISHED_FILTER && kind !== JOBS_FILTER);
        if (kind === COMFY_FILTER && model.refreshTimer) {
          global.clearTimeout(model.refreshTimer);
          model.refreshTimer = null;
        }
        if (kind === UNFINISHED_FILTER) {
          /* The operator is looking at the jobs that did not finish: the
             moment is kept, so that the badge does not ask again. */
          markUnfinishedSeen();
        }
        paint();
        if (kind === UNFINISHED_FILTER) {
          /* The jobs that did not finish are read on their own: the grid
             of pictures is not wanted while they are on. */
          loadUnfinished().then(paint);
        } else if (kind === JOBS_FILTER) {
          /* Every job is read on its own: the grid of pictures is not
             wanted while they are on. */
          loadJobsPage(1);
        } else if (kind === COMFY_FILTER) {
          /* The folder is read while the grid waits: there is no empty
             answer before the first page is there. */
          ui.clear(grid);
          grid.appendChild(ui.skeletons(6));
          loadComfyPage(1);
        } else if (was === COMFY_FILTER) {
          /* The gallery is read again: a picture of the ComfyUI folder
             may have been brought into it. */
          loadPage(model.page);
        } else if ((was === COVERS_FILTER) !== (kind === COVERS_FILTER)) {
          /* The gallery is read again: the prompt pictures are a page
             of their own, and the gallery is another page. */
          loadPage(model.page);
        } else if (was === UNFINISHED_FILTER || was === JOBS_FILTER) {
          /* The pictures are back: the gallery is read again. */
          loadPage(model.page);
        }
      }

      /* The photos and the videos are taken away while the jobs are on.
         A button has its own display rule, so the hidden flag alone does
         not take it off the screen. */
      function showMediaChips(wanted) {
        Object.keys(mediaChips).forEach((key) => {
          const chip = mediaChips[key];
          chip.hidden = !wanted;
          chip.style.display = wanted ? '' : 'none';
        });
      }

      /* One picture of the gallery, as a tile of the grid. */
      function tileFor(job) {
        const artifact = artifactOf(job);
        const wrap = ui.el('div', 'tile-wrap');
        const tile = ui.el('button', 'media-tile');
        tile.setAttribute('data-testid', 'gallery-tile');
        tile.setAttribute('data-job-id', job.job_id);
        if (artifact) tile.setAttribute('data-artifact-id', artifact.artifact_id);
        if (artifact && artifact.media_type === 'video') {
          /* A clip shows its poster frame: the first frame of the clip,
             taken with ffmpeg. A Mac that cannot make one shows a film
             icon instead, and the clip still plays when it is opened. */
          const frame = ui.el('div', 'media-tile-frame');
          const poster = ui.el('img');
          poster.alt = '';
          poster.loading = 'lazy';
          poster.src = artifactUrl(job, artifact, true);
          poster.addEventListener('error', () => {
            const holder = poster.parentNode;
            if (!holder) return;
            poster.remove();
            const mark = ui.el('div', 'media-tile-film');
            mark.appendChild(ui.icon('film', {size: 'md'}));
            holder.insertBefore(mark, holder.firstChild);
          });
          frame.appendChild(poster);
          const play = ui.el('span', 'media-tile-play');
          play.setAttribute('data-testid', 'gallery-video-play-badge');
          play.appendChild(ui.icon('play', {size: 'md', filled: true}));
          frame.appendChild(play);
          if (hasLength(artifact.duration_ms)) {
            frame.appendChild(ui.el('span', 'media-tile-badge',
              StudioMac.fmt.clipLength(artifact.duration_ms)));
          }
          tile.appendChild(frame);
        } else if (artifact) {
          const image = ui.el('img');
          image.src = artifactUrl(job, artifact, true);
          image.alt = '';
          image.loading = 'lazy';
          /* A picture that cannot be shown says so: a grey square says
             nothing at all. */
          image.addEventListener('error', () => {
            const holder = image.parentNode;
            if (!holder) return;
            image.remove();
            holder.appendChild(ui.el('span', 'media-tile-nopreview', 'No preview'));
          });
          tile.appendChild(image);
        } else if (isActive(job) && Array.isArray(job.inputs) && job.inputs.length) {
          tile.appendChild(inputsPreview(job));
        } else {
          const placeholder = ui.el('div', 'media-tile-nopreview');
          placeholder.style.aspectRatio = '4 / 5';
          placeholder.style.background = 'var(--studio-media-bg)';
          placeholder.textContent = 'No preview';
          tile.appendChild(placeholder);
        }
        const meta = ui.el('div', 'media-tile-meta');
        meta.appendChild(ui.el('div', '', StudioMac.fmt.when(job.created_at) || ''));
        if (isActive(job)) {
          /* A job on its way says where it runs and what it was asked. */
          const where = StudioMac.state.connector(job.connector_id);
          meta.appendChild(ui.el('div', 'media-tile-where',
            (where && where.label) || job.connector_id));
          if (job.prompt_preview) {
            const words = ui.el('div', 'media-tile-prompt', job.prompt_preview);
            words.setAttribute('data-testid', 'gallery-tile-prompt');
            meta.appendChild(words);
          }
        }
        if (job.state === 'queued') {
          /* The picture waits for its turn: the tile says where it
             stands in the queue. */
          meta.appendChild(ui.waitingState(job, {testid: 'gallery-waiting'}));
        } else if (isActive(job)) {
          meta.appendChild(ui.el('div', '', StudioMac.fmt.running(job)));
        } else if (job.state !== 'completed') {
          meta.appendChild(ui.el('div', '', stateText(job.state)));
        }
        tile.appendChild(meta);
        tile.addEventListener('click', () => {
          /* The viewer shows a picture. A job that has none yet opens
             nothing: the tile says what it is doing instead. */
          if (!artifactOf(job)) return;
          openViewer(job, artifact.media_type === 'video');
        });
        wrap.appendChild(tile);

        const saved = isFavourite(job.job_id);
        const star = ui.iconButton('star',
          saved ? 'Remove from favourites' : 'Save to favourites',
          () => toggleFavourite(job.job_id),
          {className: 'tile-star', testid: 'gallery-star', iconFilled: saved});
        wrap.appendChild(star);
        const lock = ui.iconButton('lock',
          job.private ? 'Private: tap to show it to everyone' : 'Make private',
          () => togglePrivate(job),
          {className: 'tile-lock' + (job.private ? ' is-on' : ''), testid: 'gallery-private'});
        wrap.appendChild(lock);
        return wrap;
      }

      /* The inputs of a job on its way, as small pictures: it has no
         picture of its own yet. */
      function inputsPreview(job) {
        const parts = tileInputs(job.inputs);
        const box = ui.el('div', 'media-tile-inputs');
        box.setAttribute('data-testid', 'gallery-tile-inputs');
        parts.shown.forEach((input) => {
          const cell = ui.el('div', 'media-tile-input');
          if (input.thumbnail_url) {
            const image = ui.el('img');
            image.alt = '';
            image.loading = 'lazy';
            image.src = input.thumbnail_url;
            cell.appendChild(image);
          } else {
            cell.appendChild(ui.icon(input.media === 'sound' ? 'audio' : 'image', {size: 'md'}));
          }
          if (input.media === 'video') {
            const play = ui.el('span', 'media-tile-play');
            play.appendChild(ui.icon('play', {size: 'sm', filled: true}));
            cell.appendChild(play);
          }
          box.appendChild(cell);
        });
        if (parts.more) box.appendChild(ui.el('div', 'media-tile-input media-tile-more', '+' + parts.more));
        return box;
      }

      /* Private on or off. A picture made Private leaves the gallery
         unless Private pictures are shown. */
      async function togglePrivate(job) {
        const next = !job.private;
        try {
          await StudioMac.api.patch('/api/jobs/' + encodeURIComponent(job.job_id), {private: next});
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return;
        }
        model.items.forEach((item) => {
          if (item.job_id === job.job_id) item.private = next;
        });
        if (next && !model.showPrivate) {
          model.items = model.items.filter((item) => item.job_id !== job.job_id);
          ui.toast('Made private. Tick "Show private" to see it.');
        }
        paint();
      }

      /* The pictures that the filter shows. A job that did not finish is
         not a picture: it waits in the folded box at the end instead. */
      function visible() {
        const pictures = entriesOf(model.items).filter((job) => !unfinished(job));
        if (model.filter === 'favourites') {
          return pictures.filter((job) => isFavourite(job.job_id));
        }
        return pictures;
      }

      /* ---- the ComfyUI folder ---- */

      /* Where the picture of the ComfyUI folder is served from. */
      function comfyUrl(comfyId, thumbnail) {
        const base = '/api/comfy-outputs/' + encodeURIComponent(comfyId);
        return thumbnail ? base + '/thumbnail' : base + '/file';
      }

      /* One picture of the ComfyUI folder: the small copy, and the
         folder it lies in. */
      function comfyTileFor(item) {
        const wrap = ui.el('div', 'tile-wrap');
        const tile = ui.el('button', 'media-tile');
        tile.setAttribute('data-testid', 'comfy-tile');
        tile.setAttribute('data-comfy-id', item.id);
        const image = ui.el('img');
        image.src = comfyUrl(item.id, true);
        image.alt = '';
        image.loading = 'lazy';
        /* A picture that cannot be shown says so: a grey square says
           nothing at all. */
        image.addEventListener('error', () => {
          const holder = image.parentNode;
          if (!holder) return;
          image.remove();
          holder.appendChild(ui.el('span', 'media-tile-nopreview', 'No preview'));
        });
        tile.appendChild(image);
        const meta = ui.el('div', 'media-tile-meta');
        meta.appendChild(ui.el('div', 'tile-folder', item.folder || 'top level'));
        tile.appendChild(meta);
        tile.addEventListener('click', () => openComfyViewer(item));
        wrap.appendChild(tile);
        return wrap;
      }

      /* The grid of the ComfyUI folder. */
      function paintComfy() {
        const items = model.comfyItems;
        if (!items.length) {
          const text = model.comfyTotal > 0
            ? 'There are no pictures on this page.'
            : 'No ComfyUI pictures yet.';
          grid.appendChild(ui.emptyState(text));
          return;
        }
        items.forEach((item) => grid.appendChild(comfyTileFor(item)));
      }

      /* A job that did not finish: it failed, or it was stopped. */
      function unfinished(job) {
        if (!job) return false;
        return job.state === 'failed' || job.state === 'cancelled';
      }

      /* One job that did not finish: what it was, where it ran, when it
         stopped and why. The row opens the details of the job. */
      function unfinishedRow(job, allJobs) {
        const row = ui.el('div', 'row');
        row.setAttribute('data-testid', allJobs ? 'gallery-job-row' : 'gallery-unfinished-row');
        row.setAttribute('data-job-id', job.job_id);
        row.setAttribute('role', 'button');
        row.setAttribute('tabindex', '0');
        row.setAttribute('aria-label', 'Details of this job');
        row.addEventListener('click', () => openJobDetails(job.job_id));
        row.addEventListener('keydown', (event) => {
          if (event.target !== row) return;
          if (event.key !== 'Enter' && event.key !== ' ') return;
          event.preventDefault();
          openJobDetails(job.job_id);
        });
        const words = ui.el('div', 'grow');
        words.appendChild(ui.el('div', '', unfinishedName(job)));
        const where = unfinishedService(job);
        const when = StudioMac.fmt.when(allJobs ? job.created_at : unfinishedMoment(job)) || '';
        words.appendChild(ui.el('div', 'field-hint',
          [where, when].filter(Boolean).join(' · ')));
        words.appendChild(ui.el('div', 'field-hint', allJobs
          ? [state.jobStateName(job), state.jobDuration(job)].filter(Boolean).join(' · ')
          : unfinishedReason(job)));
        row.appendChild(words);
        if (allJobs) return row;
        const remove = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Delete',
          (event) => {
            /* The delete button is its own thing: it never opens the
               details of the job. */
            if (event && event.stopPropagation) event.stopPropagation();
            deleteUnfinished(job);
          }, {icon: 'trash'});
        remove.setAttribute('data-testid', 'gallery-unfinished-delete');
        /* The job may be tried again: the Mac kept the request it was
           given and makes a new job out of it. */
        const retry = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Try again',
          (event) => {
            /* The button is its own thing: it never opens the details
               of the old job. */
            if (event && event.stopPropagation) event.stopPropagation();
            retryUnfinished(job, retry);
          }, {icon: 'play'});
        retry.setAttribute('data-testid', 'gallery-unfinished-retry');
        row.appendChild(retry);
        row.appendChild(remove);
        return row;
      }

      /* The jobs that did not finish, each with what it was and why it
         stopped. They wait behind the chip of their own: they are not
         pictures and they do not take a tile. */
      function paintUnfinished() {
        ui.clear(unfinishedList);
        unfinishedList.hidden = model.filter !== UNFINISHED_FILTER;
        if (model.filter !== UNFINISHED_FILTER) return;
        const rows = unfinishedRows(model.unfinished);
        if (!rows.length) {
          unfinishedList.appendChild(ui.emptyState('Nothing failed here.'));
          return;
        }
        rows.forEach((job) => unfinishedList.appendChild(unfinishedRow(job)));
      }

      /* Every job of this Mac, one row for each job. A job that made
         three pictures is still one row. */
      function paintJobs() {
        ui.clear(jobsList);
        jobsList.hidden = model.filter !== JOBS_FILTER;
        if (model.filter !== JOBS_FILTER) return;
        if (!model.jobs.length) {
          jobsList.appendChild(ui.emptyState('No jobs here yet.'));
          return;
        }
        model.jobs.forEach((job) => jobsList.appendChild(unfinishedRow(job, true)));
      }

      /* The details of one job. The sheet is shared with the queue. */
      function openJobDetails(jobId) {
        if (!jobId) return;
        if (StudioMac.jobDetail && typeof StudioMac.jobDetail.open === 'function') {
          StudioMac.jobDetail.open(jobId);
        }
      }

      async function deleteUnfinished(job) {
        try {
          await StudioMac.api.del('/api/jobs/' + encodeURIComponent(job.job_id));
          model.unfinished = model.unfinished.filter((item) => item.job_id !== job.job_id);
          model.unfinishedTotal = Math.max(0, model.unfinishedTotal - 1);
          ui.setLabel(unfinishedChip, "Didn't finish (" + model.unfinishedTotal + ')');
          paint();
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* Try one of the jobs that did not finish again. The consent and
         the new job are the shared ones: the gallery only says which
         job it was. The new job opens in Job details; the row of the
         old one stays where it is. */
      async function retryUnfinished(job, button) {
        if (button) button.disabled = true;
        try {
          const created = await ui.retryJob(job);
          if (!created) return null;
          openJobDetails(created.job_id);
          return created;
        } catch (err) {
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
          return null;
        } finally {
          if (button) button.disabled = false;
        }
      }

      /* What the empty grid says. */
      function emptyText() {
        if (model.filter === 'favourites') {
          return 'No favourites on this page. Favourites are saved on this ' +
            'device: tap the star on a picture to keep it here.';
        }
        if (model.filter === COVERS_FILTER) {
          return 'No prompt pictures yet. Make them from the Prompts screen.';
        }
        if (model.total > 0) {
          return 'There are no pictures on this page.';
        }
        return 'Nothing here yet. Make a picture or upload one.';
      }

      /* The grid of pictures is taken away while the rows are on: the
         jobs that did not finish are not tiles. */
      function showGrid(wanted) {
        grid.hidden = !wanted;
        grid.style.display = wanted ? '' : 'none';
      }

      function paint() {
        ui.clear(grid);
        paintUnfinished();
        paintJobs();
        if (model.filter === UNFINISHED_FILTER || model.filter === JOBS_FILTER) {
          showGrid(false);
        } else {
          showGrid(true);
          if (model.filter === COMFY_FILTER) {
            paintComfy();
          } else {
            const shown = visible();
            if (!shown.length) {
              grid.appendChild(ui.emptyState(emptyText()));
            } else {
              shown.forEach((job) => grid.appendChild(tileFor(job)));
            }
          }
        }
        paintPager();
      }

      /* ---- the pages ---- */

      /* One page of the pictures. The filter that shows the prompt
         pictures asks for them by the tool that made them. */
      function picturesQuery(page) {
        let query = '/api/jobs?view=pictures&limit=' + model.pageSize + '&page=' + page;
        if (model.filter === COVERS_FILTER) {
          query += '&tool_id=' + encodeURIComponent(COVERS_TOOL);
        }
        return withPrivate(withMedia(query, model.media), model.showPrivate);
      }

      /* One page of the pictures in the folder of ComfyUI. */
      function comfyQuery(page) {
        return '/api/comfy-outputs?limit=' + model.pageSize + '&page=' + page;
      }

      /* The page that is on now, and the last one: the pager follows
         the view that is shown. */
      function currentPage() {
        if (model.filter === COMFY_FILTER) return model.comfyPage;
        if (model.filter === JOBS_FILTER) return model.jobsPage;
        return model.page;
      }

      function currentPages() {
        if (model.filter === COMFY_FILTER) return model.comfyPages;
        if (model.filter === JOBS_FILTER) return model.jobsPages;
        return model.pages;
      }

      /* The page numbers that are shown: the first page, the last page,
         the page that is on now and the two beside it. The pages in
         between are gaps. */
      function pageNumbers(current, last) {
        const wanted = [1, current - 1, current, current + 1, last];
        const numbers = [];
        wanted.forEach((number) => {
          if (number < 1 || number > last) return;
          if (numbers.indexOf(number) < 0) numbers.push(number);
        });
        numbers.sort(function (a, b) { return a - b; });
        return numbers;
      }

      /* The pager under the grid. It is hidden when there is one page
         only: there is nothing to turn to. */
      function paintPager() {
        ui.clear(pager);
        if (model.filter === UNFINISHED_FILTER) {
          /* The rows are the screen now: there are no pages of them. */
          pager.hidden = true;
          return;
        }
        const last = currentPages();
        const here = currentPage();
        pager.hidden = last <= 1;
        if (last <= 1) return;

        const previous = ui.button('ds-btn ds-btn--secondary ds-btn--sm', '‹ Previous',
          () => goToPage(here - 1));
        previous.setAttribute('data-testid', 'gallery-page-prev');
        previous.disabled = here <= 1;
        pager.appendChild(previous);

        const count = ui.el('span', 'gallery-pager-count',
          'Page ' + here + ' of ' + last);
        count.setAttribute('data-testid', 'gallery-pager-count');
        pager.appendChild(count);

        const numbers = ui.el('div', 'chips');
        let before = 0;
        pageNumbers(here, last).forEach((number) => {
          if (number > before + 1) {
            /* The pages that are not shown are a gap, not a button. */
            numbers.appendChild(ui.el('span', 'gallery-pager-gap', '…'));
          }
          before = number;
          const chip = ui.button('chip', String(number), () => goToPage(number));
          chip.setAttribute('data-testid', 'gallery-page-' + number);
          if (number === here) chip.classList.add('is-on');
          numbers.appendChild(chip);
        });
        pager.appendChild(numbers);

        const next = ui.button('ds-btn ds-btn--secondary ds-btn--sm', 'Next ›',
          () => goToPage(here + 1));
        next.setAttribute('data-testid', 'gallery-page-next');
        next.disabled = here >= last;
        pager.appendChild(next);
      }

      /* Another page of the gallery. The filter stays as it is, and the
         top of the grid comes back into view. */
      async function goToPage(page) {
        const wanted = Math.max(1, page);
        if (wanted === currentPage()) return;
        if (model.filter === COMFY_FILTER) await loadComfyPage(wanted);
        else if (model.filter === JOBS_FILTER) await loadJobsPage(wanted);
        else await loadPage(wanted);
        scrollToGrid();
      }

      /* The top of the grid comes into view when the page turns. */
      function scrollToGrid() {
        if (typeof grid.scrollIntoView !== 'function') return;
        try {
          grid.scrollIntoView({behavior: 'smooth', block: 'start'});
        } catch (err) {
          grid.scrollIntoView();
        }
      }

      /* One page of the pictures. The page that is asked for is the one
         that is shown, and the pager follows it. */
      async function loadPage(page) {
        const wanted = Math.max(1, page);
        const query = picturesQuery(wanted);
        const request = ++model.requestCounter;
        model.loading = true;
        let again = 0;
        try {
          const body = await StudioMac.api.get(query);
          if (request !== model.requestCounter || query !== picturesQuery(wanted)) return;
          const items = (body && Array.isArray(body.items)) ? body.items : [];
          const total = (body && typeof body.total === 'number') ? body.total : items.length;
          const pages = (body && typeof body.pages === 'number') ? body.pages : 1;
          if (pages >= 1 && wanted > pages) {
            /* The page is gone (its last pictures were deleted): the last
               page takes its place. */
            again = pages;
          } else {
            model.items = items;
            model.total = total;
            model.pages = pages;
            model.page = wanted;
            rememberPage(wanted);
            paint();
          }
        } catch (err) {
          if (request !== model.requestCounter) return;
          ui.clear(grid);
          grid.appendChild(ui.errorPanel('The gallery could not be read.',
            () => loadPage(wanted), 'Try again'));
          StudioMac.router.reportError(err);
        } finally {
          if (request === model.requestCounter) model.loading = false;
          scheduleRefresh();
        }
        if (again) await loadPage(again);
      }

      /* The view that is on now: the pictures of the gallery, or the
         pictures of the folder of ComfyUI. */
      function loadView() {
        if (model.filter === COMFY_FILTER) return loadComfyPage(1);
        return loadPage(model.page);
      }

      /* One page of the pictures in the folder of ComfyUI. Nothing is
         being made there, so the page is read once and left alone. */
      async function loadComfyPage(page) {
        if (model.comfyLoading) return;
        model.comfyLoading = true;
        const wanted = Math.max(1, page);
        let again = 0;
        try {
          const body = await StudioMac.api.get(comfyQuery(wanted));
          const items = (body && Array.isArray(body.items)) ? body.items : [];
          const total = (body && typeof body.total === 'number') ? body.total : items.length;
          const pages = (body && typeof body.pages === 'number') ? body.pages : 1;
          if (pages >= 1 && wanted > pages) {
            /* The page is gone: the last page takes its place. */
            again = pages;
          } else {
            model.comfyItems = items;
            model.comfyTotal = total;
            model.comfyPages = pages;
            model.comfyPage = wanted;
            paint();
          }
        } catch (err) {
          ui.clear(grid);
          grid.appendChild(ui.errorPanel('The ComfyUI folder could not be read.',
            () => loadComfyPage(wanted), 'Try again'));
          StudioMac.router.reportError(err);
        } finally {
          model.comfyLoading = false;
        }
        if (again) await loadComfyPage(again);
      }

      /* One page of every job of this Mac. The jobs are not pictures:
         they are read on their own, one row for each job. */
      function jobsQuery(page) {
        const query = '/api/jobs?view=all&limit=' + model.pageSize + '&page=' + page;
        return withPrivate(query, model.showPrivate);
      }

      async function loadJobsPage(page) {
        const wanted = Math.max(1, page);
        const query = jobsQuery(wanted);
        const request = ++model.jobsRequest;
        model.jobsLoading = true;
        let again = 0;
        try {
          const body = await StudioMac.api.get(query);
          /* The page turned while this answer was on its way: it is not
             the page that is on now, so it is left alone. */
          if (request !== model.jobsRequest || model.stopped ||
              model.filter !== JOBS_FILTER || query !== jobsQuery(wanted)) return;
          const items = (body && Array.isArray(body.items)) ? body.items : [];
          const total = (body && typeof body.total === 'number') ? body.total : items.length;
          const pages = (body && typeof body.pages === 'number') ? body.pages : 1;
          if (pages >= 1 && wanted > pages) {
            /* The page is gone: the last page takes its place. */
            again = pages;
          } else {
            model.jobs = items;
            model.jobsTotal = total;
            model.jobsPages = pages;
            model.jobsPage = wanted;
            paint();
          }
        } catch (err) {
          if (request !== model.jobsRequest || model.stopped || model.filter !== JOBS_FILTER) return;
          ui.clear(jobsList);
          jobsList.appendChild(ui.errorPanel('The jobs could not be read.',
            () => loadJobsPage(wanted), 'Try again'));
          StudioMac.router.reportError(err);
        } finally {
          if (request === model.jobsRequest) model.jobsLoading = false;
        }
        if (again) await loadJobsPage(again);
      }

      /* The page of the jobs that are on is read again with the queue: a
         job that was running may be done, and a new one may have come.
         The queue looks after them: there is no second timer here. */
      function refreshJobs() {
        if (model.stopped || model.jobsLoading) return;
        if (model.filter !== JOBS_FILTER) return;
        return loadJobsPage(model.jobsPage);
      }

      /* The jobs that did not finish are read on their own, every page
         of them, so that the count they show is the count of all of
         them. */
      async function loadUnfinished() {
        try {
          const answer = await state.unfinishedJobs({showPrivate: model.showPrivate});
          model.unfinished = answer.items;
          model.unfinishedTotal = answer.total;
        } catch (err) {
          model.unfinished = [];
          model.unfinishedTotal = 0;
        }
        ui.setLabel(unfinishedChip, "Didn't finish (" + model.unfinishedTotal + ')');
      }

      /* The gallery is looked at again while something is being made: a
         waiting picture moves up the queue, and the tile says so. Only
         the page that is on now is read again. */
      function scheduleRefresh() {
        if (model.refreshTimer) {
          global.clearTimeout(model.refreshTimer);
          model.refreshTimer = null;
        }
        if (model.stopped) return;
        /* The ComfyUI folder holds files, not jobs: there is nothing to
           wait for there. */
        if (model.filter === COMFY_FILTER) return;
        /* The jobs of every kind are looked after by the queue of the
           app: there is no timer of their own here. */
        if (model.filter === JOBS_FILTER) return;
        const busy = model.items.some((job) => isActive(job));
        if (!busy) return;
        model.refreshTimer = global.setTimeout(() => {
          model.refreshTimer = null;
          refresh();
        }, REFRESH_MS);
      }

      async function refresh() {
        if (model.stopped) return;
        if (model.filter === COMFY_FILTER) return;
        if (model.filter === JOBS_FILTER) return;
        const page = model.page;
        const query = picturesQuery(page);
        const request = model.requestCounter;
        try {
          const body = await StudioMac.api.get(query);
          /* The page turned while this answer was on its way: it is not
             the page that is on now, so it is left alone. */
          if (model.page !== page || request !== model.requestCounter || query !== picturesQuery(page)) return;
          const items = (body && Array.isArray(body.items)) ? body.items : [];
          model.items = items;
          if (body && typeof body.total === 'number') model.total = body.total;
          if (body && typeof body.pages === 'number') model.pages = body.pages;
          await loadUnfinished();
          paint();
        } catch (err) {
          StudioMac.router.reportError(err);
        }
        scheduleRefresh();
      }

      /* ---- the viewer ---- */

      /* The viewer. What it offers depends on the job: a picture that is
         finished can be shared and used, a picture that is still being made
         can only be cancelled, and a picture that failed can be deleted. */
      function openViewer(job, startVideo) {
        const artifact = artifactOf(job);
        const active = isActive(job);
        const failed = Boolean(job) && job.state === 'failed';
        const made = Boolean(job) && job.state === 'completed' && Boolean(artifact);
        const isPicture = made && artifact.media_type === 'image';
        const isVideo = made && artifact.media_type === 'video';

        const dialog = ui.el('dialog', 'viewer');
        dialog.setAttribute('data-testid', 'gallery-viewer');

        /* The X, at the top right of the picture. */
        dialog.appendChild(ui.iconButton('close', 'Close', () => ui.closeDialog(dialog), {
          className: 'viewer-close'
        }));

        /* Animate and Cut out are secondary actions of a finished picture. They live
           in the viewer's ellipsis so the playback and walk controls keep
           their room on a phone. */
        if (isPicture) {
          dialog.appendChild(ui.iconButton('more', 'More actions', () => {
            ui.overflowMenu([{
              label: 'Animate',
              icon: 'film',
              testid: 'gallery-animate',
              onClick: () => {
                state.setHandoff({intent: 'animate-source', jobId: job.job_id,
                  artifactId: artifact.artifact_id});
                ui.closeDialog(dialog);
                StudioMac.router.go('#animate');
              }
            }, {
              label: 'Cut out',
              icon: 'image',
              testid: 'gallery-cutout',
              onClick: () => {
                state.setHandoff({
                  intent: 'cutout-source',
                  jobId: job.job_id,
                  artifactId: artifact.artifact_id
                });
                ui.closeDialog(dialog);
                StudioMac.router.go('#cutout');
              }
            }, {
              /* Fix a spot: the picture goes to Photo edits, which
                 knows which picture of the job it is. */
              label: 'Fix a spot',
              icon: 'edit',
              testid: 'gallery-fix-spot',
              onClick: () => {
                state.setHandoff({
                  intent: 'fix-spot',
                  jobId: job.job_id,
                  artifactId: artifact.artifact_id
                });
                ui.closeDialog(dialog);
                StudioMac.router.go('#photo-edits');
              }
            }], {title: 'Picture actions'});
          }, {className: 'viewer-more', testid: 'gallery-more'}));
        }

        /* The picture, with the walk-through buttons over its edges. */
        const stage = ui.el('div', 'viewer-stage');
        if (made) {
          const media = artifact.media_type === 'video' ? ui.el('video') : ui.el('img');
          media.className = 'viewer-media';
          media.setAttribute('data-testid', 'gallery-viewer-media');
          if (media.tagName === 'VIDEO') {
            media.controls = true;
            /* The clip plays where it is, with its own controls. It never
               starts by itself, and it is not muted. */
            media.setAttribute('playsinline', 'playsinline');
            media.preload = 'metadata';
            media.muted = false;
            media.src = artifactUrl(job, artifact, false);
            if (artifact.thumbnail_url) media.poster = artifact.thumbnail_url;
            if (startVideo) {
              media.addEventListener('loadedmetadata', () => {
                document.querySelectorAll('video').forEach((other) => {
                  if (other !== media) other.pause();
                });
                const started = media.play();
                if (started && typeof started.catch === 'function') started.catch(() => {});
              }, {once: true});
            }
          } else {
            media.src = artifactUrl(job, artifact, false);
            media.alt = 'Picture';
          }
          stage.appendChild(media);
        }

        /* The pictures on either side of this one. At the end of the page
           the walk turns to the page beside it. */
        const neighbour = neighbourOf(job, -1);
        const after = neighbourOf(job, 1);
        if (neighbour || model.page > 1) {
          const back = ui.iconButton('chevron-left', 'Previous picture', () => {
            stepTo(job, -1, dialog);
          }, {className: 'viewer-edge viewer-edge--prev', title: 'Previous'});
          back.setAttribute('data-testid', 'gallery-previous');
          stage.appendChild(back);
        }
        if (after || model.page < model.pages) {
          const forward = ui.iconButton('chevron-right', 'Next picture', () => {
            stepTo(job, 1, dialog);
          }, {className: 'viewer-edge viewer-edge--next', title: 'Next'});
          forward.setAttribute('data-testid', 'gallery-next');
          stage.appendChild(forward);
        }
        if (stage.childNodes.length) dialog.appendChild(stage);

        const info = ui.el('div', 'status');
        info.setAttribute('role', 'status');
        if (failed) {
          info.className = 'status status--error';
          info.textContent = (job.error && job.error.message)
            ? job.error.message
            : 'This picture could not be made.';
        } else if (active) {
          info.textContent = 'This picture is still being made.';
        } else if (!made) {
          info.textContent = 'There is no picture for this job.';
        }
        dialog.appendChild(info);

        /* Where this one came from, when it says so itself. */
        const madeFrom = ui.el('div', 'viewer-made-from');
        madeFrom.hidden = true;
        dialog.appendChild(madeFrom);
        if (job.parent_job_id) paintMadeFrom(job, madeFrom, dialog);

        /* The row of actions: the icon on top, the word under it. */
        const actions = ui.el('div', 'action-dock');
        dialog.appendChild(actions);

        if (made) {
          if (isPicture) {
            const fromThis = ui.dockAction('Edit', {
              icon: 'edit',
              ariaLabel: 'Edit this picture',
              title: 'Edit this picture',
              testid: 'gallery-start-from',
              onClick: () => {
                state.setHandoff(Object.assign({intent: 'gallery-source', jobId: job.job_id,
                  artifactId: artifact.artifact_id}, job.connector_id ? {connectorId: job.connector_id} : {}));
                ui.closeDialog(dialog);
                StudioMac.router.go('#create');
              }
            });
            actions.appendChild(fromThis);

          }

          if (isVideo) {
            actions.appendChild(ui.dockAction('Add sound', {
              icon: 'audio',
              testid: 'gallery-add-sound',
              onClick: () => {
                state.setHandoff({
                  intent: 'add-sound-source',
                  jobId: job.job_id,
                  artifactId: artifact.artifact_id
                });
                ui.closeDialog(dialog);
                StudioMac.router.go('#add-sound');
              }
            }));
          }

          const infoBtn = ui.dockAction('Details', {
            icon: 'info',
            testid: 'gallery-info',
            onClick: () => openRecipe(job)
          });
          actions.appendChild(infoBtn);

          if (isPicture) {
            const saveTo = ui.dockAction('To library', {
              icon: 'bookmark',
              title: 'Save to your library',
              ariaLabel: 'Save to your library',
              testid: 'gallery-save-to',
              onClick: () => saveToLibrary(job, info)
            });
            actions.appendChild(saveTo);
          } else if (isVideo) {
            /* A clip goes into the Videos library, and not into a shelf of
               pictures. */
            const saveTo = ui.dockAction('To library', {
              icon: 'bookmark',
              title: 'Save to the Videos library',
              ariaLabel: 'Save to the Videos library',
              testid: 'gallery-save-to',
              onClick: () => saveClipToLibrary(job, info)
            });
            actions.appendChild(saveTo);
          }
        }

        /* The star: this picture is worth finding again. */
        const star = ui.dockAction('Favourite', {
          icon: 'star',
          iconFilled: isFavourite(job.job_id),
          ariaLabel: isFavourite(job.job_id) ? 'Remove from favourites' : 'Save to favourites',
          testid: 'gallery-star',
          onClick: () => {
            const saved = toggleFavourite(job.job_id);
            star.setAttribute('aria-label', saved ? 'Remove from favourites' : 'Save to favourites');
            const current = star.querySelector('svg');
            if (current) {
              star.replaceChild(ui.icon('star', {size: 'md', filled: saved}), current);
            }
            info.textContent = saved
              ? 'Saved to your favourites. They are kept on this device.'
              : 'Removed from your favourites.';
          }
        });
        actions.appendChild(star);

        const privacy = ui.dockAction(job.private ? 'Not private' : 'Private', {
          icon: 'lock',
          testid: 'gallery-viewer-private',
          onClick: async () => {
            await togglePrivate(job);
            ui.closeDialog(dialog);
          }
        });
        actions.appendChild(privacy);

        if (active) {
          const cancel = ui.dockAction('Cancel', {
            icon: 'close',
            modifier: 'danger',
            testid: 'gallery-cancel',
            onClick: () => cancelJob(job, dialog, info)
          });
          actions.appendChild(cancel);
        } else {
          const remove = ui.dockAction('Delete', {
            icon: 'trash',
            modifier: 'danger',
            testid: 'gallery-delete',
            onClick: () => armDelete(job, actions, dialog, info)
          });
          actions.appendChild(remove);
        }

        ui.openDialog(dialog, {
          onClose: () => {
            dialog.querySelectorAll('video').forEach((video) => video.pause());
          }
        });
      }

      /* A picture that is still being made is cancelled, not deleted. */
      async function cancelJob(job, dialog, info) {
        try {
          await StudioMac.api.post('/api/jobs/' + encodeURIComponent(job.job_id) + '/cancel', {});
          info.textContent = 'The picture was cancelled.';
          ui.closeDialog(dialog);
          loadPage(model.page);
        } catch (err) {
          info.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        }
      }

      /* A picture the details of a job ask for: the job that has just
         been made is opened in the viewer as soon as the gallery is on.

         The handoff is only taken when it is meant for this screen: a
         handoff of another screen is left where it is. */
      function openPendingPicture() {
        const handoff = state.peekHandoff();
        if (!handoff || handoff.intent !== 'open-job' || !handoff.jobId) return;
        state.takeHandoff();
        StudioMac.api.get('/api/jobs/' + encodeURIComponent(handoff.jobId)).then((job) => {
          if (model.stopped || !job) return;
          openViewer(job);
        }, (err) => {
          if (model.stopped) return;
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        });
      }

      /* ---- the viewer of the ComfyUI folder ---- */

      /* The picture next to this one in the page that is on now. */
      function comfyNeighbour(item, step) {
        const items = model.comfyItems;
        const index = items.findIndex((entry) => entry.id === item.id);
        if (index < 0) return null;
        return items[index + step] || null;
      }

      /* One row of the details of a picture: the name under the label. */
      function comfyRow(label, value) {
        const box = ui.el('div', 'field');
        box.appendChild(ui.el('span', 'field-label', label));
        box.appendChild(ui.el('span', '', value));
        return box;
      }

      /* The words of a button in the dock, without taking the icon
         away from it. */
      function setDockLabel(node, text) {
        if (!node) return node;
        const label = node.querySelector('.action-dock-label');
        if (label) label.textContent = String(text);
        else ui.setLabel(node, text);
        return node;
      }

      /* The viewer of one picture of the ComfyUI folder. It shows the
         file as it lies there, and the way to bring it into the
         gallery. */
      function openComfyViewer(item) {
        const dialog = ui.el('dialog', 'viewer');
        dialog.setAttribute('data-testid', 'comfy-viewer');

        /* The X, at the top right of the picture. */
        dialog.appendChild(ui.iconButton('close', 'Close', () => ui.closeDialog(dialog), {
          className: 'viewer-close'
        }));

        /* The picture, with the walk-through buttons over its edges. */
        const stage = ui.el('div', 'viewer-stage');
        const media = ui.el('img', 'viewer-media');
        media.setAttribute('data-testid', 'comfy-viewer-media');
        media.src = comfyUrl(item.id, false);
        media.alt = item.name || 'Picture';
        stage.appendChild(media);

        if (comfyNeighbour(item, -1)) {
          const back = ui.iconButton('chevron-left', 'Previous picture', () => {
            stepToComfy(item, -1, dialog);
          }, {className: 'viewer-edge viewer-edge--prev', title: 'Previous'});
          back.setAttribute('data-testid', 'gallery-previous');
          stage.appendChild(back);
        }
        if (comfyNeighbour(item, 1)) {
          const forward = ui.iconButton('chevron-right', 'Next picture', () => {
            stepToComfy(item, 1, dialog);
          }, {className: 'viewer-edge viewer-edge--next', title: 'Next'});
          forward.setAttribute('data-testid', 'gallery-next');
          stage.appendChild(forward);
        }
        dialog.appendChild(stage);

        /* What the picture is: its name, its folder, its size and the
           day it was written. */
        const details = ui.el('div', 'comfy-details');
        details.appendChild(comfyRow('Name', item.name || ''));
        details.appendChild(comfyRow('Folder', item.folder || 'top level'));
        details.appendChild(comfyRow('Size', StudioMac.fmt.bytes(item.size_bytes)));
        details.appendChild(comfyRow('Date', StudioMac.fmt.when(item.modified) || 'unknown'));
        dialog.appendChild(details);

        /* The row of actions: one action, the way into the gallery. */
        const actions = ui.el('div', 'action-dock');
        dialog.appendChild(actions);

        const added = Boolean(model.comfyImported[item.id]);
        const add = ui.dockAction(added ? 'Added' : 'Add to gallery', {
          icon: added ? 'check' : 'import',
          modifier: 'primary',
          testid: 'comfy-import',
          onClick: () => importComfyPicture(item, add)
        });
        if (added) add.disabled = true;
        actions.appendChild(add);

        ui.openDialog(dialog);
      }

      /* The picture next to this one. The walk stays on the page that is
         on now. */
      function stepToComfy(item, step, dialog) {
        const neighbour = comfyNeighbour(item, step);
        if (!neighbour) return;
        ui.closeDialog(dialog);
        openComfyViewer(neighbour);
      }

      /* Bring one picture of the ComfyUI folder into the gallery. It
         comes in by the same path as an upload from the phone: the
         bytes are copied, and the picture is one of the gallery's. */
      async function importComfyPicture(item, button) {
        button.disabled = true;
        try {
          await StudioMac.api.post(
            '/api/comfy-outputs/' + encodeURIComponent(item.id) + '/import', {});
          model.comfyImported[item.id] = true;
          setDockLabel(button, 'Added');
          ui.toast('Added to the gallery.');
        } catch (err) {
          button.disabled = false;
          ui.toast(StudioMac.api.messageOf(err));
          StudioMac.router.reportError(err);
        }
      }

      /* ---- the recipe ---- */

      /* The picture next to this one in the list. Only the jobs that have
         a picture are walked: the viewer never opens on a job without
         one. */
      function neighbourOf(job, step) {
        const items = visible().filter((item) => artifactOf(item));
        const index = items.findIndex((item) => sameEntry(item, job));
        if (index < 0) return null;
        return items[index + step] || null;
      }

      /* The picture next to this one. The walk stays on the page that is
         on now; at the end of the page it turns to the page beside it
         and opens on the picture that is against the turn. */
      async function stepTo(job, step, dialog) {
        const neighbour = neighbourOf(job, step);
        if (neighbour) {
          ui.closeDialog(dialog);
          openViewer(neighbour);
          return;
        }
        const wanted = model.page + (step > 0 ? 1 : -1);
        if (wanted < 1 || wanted > model.pages) return;
        await loadPage(wanted);
        const pictures = entriesOf(model.items).filter((item) => artifactOf(item));
        const edge = step > 0 ? pictures[0] : pictures[pictures.length - 1];
        if (!edge) return;
        ui.closeDialog(dialog);
        openViewer(edge);
      }

      /* A recipe that holds a prompt, a seed or an engine can be used
         again. One that holds nothing cannot. */
      function recipeIsUsable(recipe) {
        if (!recipe) return false;
        if (recipe.prompt) return true;
        if (recipe.seed !== null && recipe.seed !== undefined) return true;
        if (recipe.engine_id) return true;
        return false;
      }

      /* The details of a picture: the recipe, and what may be done with
         the picture. The actions are in the dock: Reuse, Share and
         Download. There is no Close in the dock; the Close is in the
         header of the sheet. */
      function openRecipe(job) {
        /* The details are dense: on a wide screen they stand in two
           columns, so the whole recipe reads without scrolling. */
        const body = ui.el('div', 'stack recipe-dense');
        const reading = ui.el('div', 'status', 'Reading the recipe…');
        body.appendChild(reading);

        /* Share and Download live here, not in the viewer: a phone already
           shares and saves a picture that is pressed in the viewer. */
        const artifact = artifactOf(job);
        const isVideo = artifact && artifact.media_type === 'video';
        /* What sharing said, at the top of the sheet: the body is
           repainted when the recipe arrives, so the line is put back. */
        const shareNote = ui.el('div', 'field-hint');
        function sayShared(text) {
          shareNote.textContent = text;
          body.insertBefore(shareNote, body.firstChild);
        }
        const share = {
          label: 'Share',
          icon: 'share',
          testid: 'gallery-share',
          onClick: () => {
            const url = global.location.origin + artifactUrl(job, artifact, false);
            fetch(artifactUrl(job, artifact, false), {credentials: 'same-origin'})
              .then((response) => {
                if (!response.ok) throw new Error('The picture could not be read.');
                return response.blob();
              })
              .then((blob) => ui.shareFile(
                blob, isVideo ? 'video.mp4' : 'picture.png', url))
              .then((message) => {
                if (message) sayShared(message);
              }, (err) => {
                sayShared(StudioMac.api.messageOf(err));
              });
          }
        };
        const download = {
          label: 'Download',
          icon: 'download',
          href: artifactUrl(job, artifact, false),
          download: isVideo ? 'video' : 'picture',
          testid: 'gallery-download'
        };
        /* The first action of the dock: the picture is made again from
           the recipe, or edited when there is no recipe to reuse. */
        const reuse = {
          label: 'Reuse',
          icon: 'create',
          modifier: 'primary',
          testid: 'gallery-use-recipe',
          onClick: () => {
            if (!recipe) return;
            state.setHandoff({intent: 'recipe', recipe: recipe});
            ui.closeDialog(sheet.dialog);
            /* The job is made again on the screen that made it. */
            const screens = {
              animate: '#animate',
              'photo-edits': '#photo-edits'
            };
            /* The modes of Edit video are Edit video's own list, so a new
               mode is reused on the screen that made it. */
            const edited = (StudioMac.animate && StudioMac.animate.editModes) ||
              ['replace', 'restyle', 'motion_ref', 'extend', 'upscale', 'audio', 'join'];
            const screen = recipe.tool_id === 'animate' && edited.indexOf(recipe.capability) >= 0
              ? '#edit-video'
              : screens[recipe.tool_id];
            StudioMac.router.go(screen || '#create');
          }
        };
        const edit = {
          label: 'Edit',
          icon: 'edit',
          modifier: 'primary',
          testid: 'gallery-edit-picture',
          onClick: () => {
            state.setHandoff(Object.assign({intent: 'gallery-source', jobId: job.job_id},
              job.connector_id ? {connectorId: job.connector_id} : {}));
            ui.closeDialog(sheet.dialog);
            StudioMac.router.go('#create');
          }
        };
        const fileActions = artifact ? [share, download] : [];
        const sheet = ui.openSheet({
          title: isVideo ? 'Video details' : 'Picture details',
          body: body,
          dock: [reuse].concat(fileActions)
        });
        sheet.dialog.classList.add('recipe-sheet');

        let recipe = null;
        StudioMac.api.get('/api/jobs/' + encodeURIComponent(job.job_id) + '/recipe').then((answer) => {
          if (model.stopped) return;
          recipe = answer;
          ui.clear(body);
          if (isVideo) {
            const player = ui.el('video', 'preview-video');
            player.controls = true;
            player.preload = 'metadata';
            player.setAttribute('playsinline', 'playsinline');
            player.src = artifactUrl(job, artifact, false);
            if (artifact.thumbnail_url) player.poster = artifact.thumbnail_url;
            player.setAttribute('data-testid', 'gallery-details-video-player');
            player.addEventListener('play', () => {
              document.querySelectorAll('video').forEach((other) => {
                if (other !== player) other.pause();
              });
            });
            body.appendChild(player);
          }
          if (recipe && recipe.capability === 'video_generation' && recipe.tool_id !== 'animate') {
            /* A clip is not made again in Quick Create: a clip is made in
               the Animate screen, from a picture. */
            sheet.setDock(fileActions);
          }
          if (recipe && recipe.tool_id === 'upscale' && recipe.connector_id === 'browser_import') {
            sheet.setDock([edit].concat(fileActions));
            paintRecipe(body, recipe);
            return;
          }
          if (!recipeIsUsable(recipe)) {
            /* Nothing to reuse: the picture is edited instead. */
            sheet.setDock([edit].concat(fileActions));
            body.appendChild(ui.el('div', 'status status--warn',
              'This picture has no saved recipe (it was uploaded or made before recipes were kept).'));
            return;
          }
          paintRecipe(body, recipe);
        }, (err) => {
          ui.clear(body);
          body.appendChild(ui.errorPanel(StudioMac.api.messageOf(err), null));
          StudioMac.router.reportError(err);
        });
      }

      function paintRecipe(body, recipe) {
        if (!recipe) {
          body.appendChild(ui.el('div', 'status', 'There is no recipe for this picture.'));
          return;
        }
        if (recipe.source === 'comfyui') {
          body.appendChild(ui.el('div', 'status status--warn', 'Made in ComfyUI.'));
        } else if (recipe.source !== 'studio') {
          body.appendChild(ui.el('div', 'status status--warn', 'Made outside this studio.'));
        }
        if (recipe.prompt) {
          const prompt = ui.el('textarea', 'textarea');
          prompt.value = recipe.prompt;
          prompt.readOnly = true;
          prompt.rows = 3;
          prompt.setAttribute('data-testid', 'gallery-recipe-prompt');
          const promptRow = ui.el('div', 'row');
          promptRow.appendChild(prompt);
          const copy = ui.button('ds-btn ds-btn--secondary', 'Copy', async () => {
            const copied = await ui.copyText(recipe.prompt, prompt);
            ui.toast(copied ? 'Prompt copied.' : 'The prompt could not be copied.');
          }, {icon: 'copy'});
          copy.setAttribute('aria-label', 'Copy prompt');
          copy.setAttribute('data-testid', 'gallery-recipe-copy-prompt');
          promptRow.appendChild(copy);
          body.appendChild(recipeRow('Prompt', promptRow, true));
        }
        /* The pictures that went in: they come before the numbers. */
        body.appendChild(recipeRow('References', referenceList(recipe.references), true));
        /* The picture's own ID: the short form to read out, the full one to copy. */
        if (recipe.job_id) {
          const idRow = ui.el('div', 'row');
          idRow.appendChild(ui.el('code', '', String(recipe.job_id).slice(0, 8)));
          const copyId = ui.button('ds-btn ds-btn--sm ds-btn--ghost', 'Copy', async () => {
            const copied = await ui.copyText(String(recipe.job_id));
            ui.toast(copied ? 'Picture ID copied.' : 'Could not copy.');
          }, {icon: 'copy'});
          copyId.setAttribute('aria-label', 'Copy picture ID');
          copyId.setAttribute('data-testid', 'gallery-recipe-copy-id');
          idRow.appendChild(copyId);
          body.appendChild(recipeRow('Picture ID', idRow));
        }
        /* What kind of job it was, in plain words. */
        body.appendChild(recipeRow('Job', ui.el('div', '', jobKindText(recipe))));
        /* A clip says what it was made with; a picture says the other
           things. */
        if (recipe.capability === 'video_generation') {
          const details = ui.el('div', '', videoDetailsText(recipe));
          details.setAttribute('data-testid', 'gallery-video-details');
          body.appendChild(recipeRow('Engine', ui.el('div', '', engineText(recipe))));
          body.appendChild(recipeRow('Size', ui.el('div', '', videoSizeText(recipe))));
          body.appendChild(recipeRow('Video', details));
        } else {
          body.appendChild(recipeRow('Engine', ui.el('div', '', engineText(recipe))));
          body.appendChild(recipeRow('Size', ui.el('div', '', sizeText(recipe))));
          body.appendChild(recipeRow('Seed', seedBox(recipe)));
          body.appendChild(recipeRow('Steps', ui.el('div', '', numberText(recipe.steps))));
          body.appendChild(recipeRow('Speed LoRA', ui.el('div', '', loraText(recipe.speed_lora))));
          body.appendChild(recipeRow(
            operatorLoraList(recipe).length > 1 ? 'LoRAs' : 'LoRA',
            ui.el('div', '', operatorLoraText(recipe))));
        }
        body.appendChild(recipeRow('Made', ui.el('div', '', madeText(recipe))));
        /* When the render began and when it ended, in the time zone of
           the operator. */
        const started = StudioMac.fmt.dateTime(recipe.started_at);
        if (started) {
          body.appendChild(recipeRow('Started', ui.el('div', '', started)));
        }
        const finished = StudioMac.fmt.dateTime(recipe.completed_at);
        if (finished) {
          body.appendChild(recipeRow('Finished', ui.el('div', '', finished)));
        }
        body.appendChild(recipeRow('Took', ui.el('div', '', durationText(recipe.duration_s))));
        /* The wait in the queue is told apart from the render itself. */
        if (typeof recipe.waited_s === 'number' && recipe.waited_s >= 5) {
          body.appendChild(recipeRow('Waited', ui.el('div', '', durationText(recipe.waited_s))));
        }
      }

      /* When the job was made: the moment in the time zone of the
         operator, and how long ago that was. */
      function madeText(recipe) {
        const moment = StudioMac.fmt.dateTime(recipe.created_at);
        const ago = StudioMac.fmt.when(recipe.created_at);
        if (!moment) return ago || 'Not known';
        return ago ? moment + ' (' + ago + ')' : moment;
      }

      /* The clip settings in short, plain words. */
      function videoDetailsText(recipe) {
        const parts = [];
        if (typeof recipe.video_duration_s === 'number') {
          parts.push('Length ' + recipe.video_duration_s + ' s');
        }
        /* The resolution is on the Size row. */
        const quality = String(recipe.engine_id || '').toLowerCase();
        const providerModel = String(recipe.video_model || '').toLowerCase();
        if (quality === 'lite' || providerModel.indexOf('-lite') >= 0) parts.push('Lite');
        else if (quality === 'standard' || providerModel === 'grok-imagine-video-1.5' ||
                 providerModel === 'grok-imagine-video') parts.push('Standard');
        else if (recipe.video_model) parts.push(String(recipe.video_model));
        if (typeof recipe.video_cost_usd === 'number') {
          parts.push('$' + recipe.video_cost_usd.toFixed(2));
        }
        return parts.length ? parts.join(' · ') : 'Not known';
      }

      /* The engine in full: the model family, the engine of it, and the
         machine or service it ran on. */
      function engineText(recipe) {
        const family = String(recipe.engine_family || '').trim();
        const engine = String(recipe.engine_label || recipe.engine_id || '').trim();
        const model = String(recipe.video_model || '').trim();
        const parts = [];
        if (family) parts.push(family);
        if (engine && engine.toLowerCase() !== family.toLowerCase()) parts.push(engine);
        if (!family && model && model.toLowerCase() !== engine.toLowerCase()) parts.push(model);
        const where = String(recipe.connector_label || '').trim();
        if (!parts.length) return where || 'Not known';
        return parts.join(' · ') + (where ? ' on ' + where : '');
      }

      /* The frame of a clip: its own size when the recipe has one, else
         the resolution that was asked for. */
      function videoSizeText(recipe) {
        if (recipe.width !== null && recipe.width !== undefined &&
            recipe.height !== null && recipe.height !== undefined) {
          return recipe.width + ' × ' + recipe.height;
        }
        return recipe.video_resolution ? String(recipe.video_resolution) : 'Not known';
      }

      function recipeRow(label, value, wide) {
        const box = ui.el('div', wide ? 'field recipe-wide' : 'field');
        box.appendChild(ui.el('span', 'field-label', label));
        box.appendChild(value);
        return box;
      }

      function numberText(value) {
        if (value === null || value === undefined) return 'Not known';
        return String(value);
      }

      function sizeText(recipe) {
        if (recipe.width === null || recipe.width === undefined) return 'Not known';
        return recipe.width + ' × ' + numberText(recipe.height);
      }

      function loraText(value) {
        if (value === true) return 'On';
        if (value === false) return 'Off';
        return 'Not stated';
      }

      /* The operator's own LoRAs: their names, and how hard each of them
         pushed. */
      function operatorLoraText(recipe) {
        const list = operatorLoraList(recipe);
        if (!list.length) return 'None';
        return list.map((lora) => {
          const strength = typeof lora.strength === 'number'
            ? ' at ' + (Math.round(lora.strength * 100) / 100) : '';
          return String(lora.lora_name || 'LoRA') + strength;
        }).join(', ');
      }

      /* The LoRAs of a recipe. The list of the recipe is the only shape:
         the Mac reads the old pair of fields of an old job and puts them
         in the list before it answers. */
      function operatorLoraList(recipe) {
        if (!recipe) return [];
        const list = Array.isArray(recipe.loras) ? recipe.loras : [];
        return list.filter((item) => item && item.lora_id);
      }

      function durationText(seconds) {
        if (typeof seconds !== 'number') return 'Not known';
        if (seconds < 60) return Math.round(seconds) + ' seconds';
        const minutes = Math.floor(seconds / 60);
        const rest = Math.round(seconds - minutes * 60);
        return minutes + (minutes === 1 ? ' minute' : ' minutes') +
          (rest ? ' ' + rest + ' seconds' : '');
      }

      function seedBox(recipe) {
        const row = ui.el('div', 'row');
        if (recipe.seed === null || recipe.seed === undefined) {
          row.appendChild(ui.el('span', '', 'Not known'));
          return row;
        }
        row.appendChild(ui.el('span', '', String(recipe.seed)));
        const copy = ui.button('ds-btn ds-btn--secondary', 'Copy', async () => {
          const copied = await ui.copyText(String(recipe.seed), null);
          ui.toast(copied ? 'Seed copied.' : 'The seed could not be copied.');
        }, {icon: 'copy'});
        copy.setAttribute('data-testid', 'gallery-recipe-copy-seed');
        row.appendChild(copy);
        return row;
      }

      function referenceList(references) {
        const row = ui.el('div', 'row');
        const list = Array.isArray(references) ? references : [];
        if (!list.length) {
          row.appendChild(ui.el('span', 'field-hint', 'No references.'));
          return row;
        }
        list.forEach((reference) => row.appendChild(referenceThumb(reference)));
        return row;
      }

      /* A small picture of one reference: a library picture, or the first
         picture of another job. */
      function referenceThumb(reference) {
        const box = ui.el('div');
        box.style.display = 'flex';
        box.style.flexDirection = 'column';
        box.style.gap = 'var(--studio-space-1)';
        const picture = ui.el('img');
        picture.alt = '';
        picture.loading = 'lazy';
        picture.style.width = '72px';
        picture.style.height = '72px';
        picture.style.objectFit = 'cover';
        box.appendChild(picture);
        const label = reference.name ||
          (reference.kind === 'asset' ? 'Library picture' : 'Picture');
        box.appendChild(ui.el('span', 'field-hint', label));
        if (reference.kind === 'asset') {
          picture.src = '/api/assets/' + encodeURIComponent(reference.id) + '/thumbnail';
        } else {
          StudioMac.api.get('/api/jobs/' + encodeURIComponent(reference.id)).then((job) => {
            const artifact = job && Array.isArray(job.artifacts) ? job.artifacts[0] : null;
            if (!artifact) return;
            picture.src = StudioMac.api.artifactUrl(job.job_id, artifact.artifact_id, true);
          }, () => { /* the picture is gone; the row stays empty */ });
        }
        return box;
      }

      /* The words for the tool that made the parent. */
      const PARENT_TOOLS = {gallery: 'Gallery', 'photo-edits': 'Photo edits', animate: 'Animate',
        upscale: 'Upscale', create: 'Create'};
      function parentName(parent, artifact) {
        const tool = PARENT_TOOLS[String(parent.tool_id || '')];
        const what = artifact.media_type === 'video' ? 'clip' : 'picture';
        if (tool === 'Gallery') return 'Gallery ' + what;
        return tool || (what === 'clip' ? 'Clip' : 'Picture');
      }

      /* The "Made from" line of the viewer: the job this one came from, with
         a small picture of it. A Private parent stays Private: unless the
         gallery is showing Private items, the line has no picture and
         opens nothing. A parent that is gone, or cannot be read, says
         nothing. */
      function paintMadeFrom(job, box, dialog) {
        StudioMac.api.get('/api/jobs/' + encodeURIComponent(job.parent_job_id)).then((parent) => {
          if (model.stopped || dialog.open === false) return;
          const artifact = artifactOf(parent);
          if (!parent || !artifact) return;
          const secret = parent.private === true ||
            String(parent.privacy || '').toLowerCase() === 'private';
          ui.clear(box);
          box.appendChild(ui.el('span', 'viewer-made-from-label', 'Made from'));
          if (secret && !model.showPrivate) {
            const hidden = ui.el('span', 'viewer-made-from-name', 'a Private picture');
            hidden.setAttribute('data-testid', 'gallery-made-from-private');
            box.appendChild(hidden);
            box.hidden = false;
            return;
          }
          const link = ui.el('button', 'viewer-made-from-link');
          link.type = 'button';
          link.setAttribute('data-testid', 'gallery-made-from');
          const thumb = ui.el('img', 'viewer-made-from-thumb');
          thumb.alt = '';
          thumb.loading = 'lazy';
          thumb.src = artifactUrl(parent, artifact, true);
          link.appendChild(thumb);
          link.appendChild(ui.el('span', 'viewer-made-from-name', parentName(parent, artifact)));
          link.addEventListener('click', () => {
            ui.closeDialog(dialog);
            openViewer(parent);
          });
          box.appendChild(link);
          box.hidden = false;
        }, () => { /* the parent is gone: the line stays empty */ });
      }

      function armDelete(job, actions, dialog, info) {
        ui.clear(actions);
        const row = ui.el('div', 'viewer-confirm');
        row.appendChild(ui.el('span', '', deleteQuestion(entriesOf(model.items), job.job_id)));
        const yes = ui.button('ds-btn ds-btn--danger', 'Delete', () => deletePicture(job, dialog, info), {icon: 'trash'});
        yes.setAttribute('data-testid', 'gallery-delete-confirm');
        row.appendChild(yes);
        const no = ui.button('ds-btn ds-btn--ghost', 'Cancel', () => {
          ui.closeDialog(dialog);
          openViewer(job);
        }, {icon: 'close'});
        row.appendChild(no);
        actions.appendChild(row);
      }

      async function deletePicture(job, dialog, info) {
        try {
          await StudioMac.api.del('/api/jobs/' + encodeURIComponent(job.job_id));
          model.items = model.items.filter((item) => item.job_id !== job.job_id);
          ui.closeDialog(dialog);
          paint();
        } catch (err) {
          info.textContent = StudioMac.api.messageOf(err);
          StudioMac.router.reportError(err);
        }
      }

      const JOB_KINDS = {t2i: 'Picture from words', edit: 'Picture edit', i2v: 'Clip from a picture',
        t2v: 'Clip from words', restyle: 'Video edit',
        video_generation: 'Clip', upscale: 'Upscale', add_sound: 'Add sound', replace: 'Replace',
        frame: 'Frame from a clip', cutout: 'Cutout', input: 'Imported'};
      function jobKindText(recipe) {
        return JOB_KINDS[recipe.capability] || recipe.tool_label || 'Not known';
      }

      /* The form that puts a picture in a library: the name and the
         library it goes to, and one Save. The Close is in the header. */
      function saveToLibrary(job, info) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        const kindRow = ui.el('div', 'chips');
        let kind = 'character';
        ASSET_KINDS.forEach((entry) => {
          const chip = ui.button('chip', entry.label, () => {
            kind = entry.kind;
            kindRow.querySelectorAll('.chip').forEach((node) => node.classList.remove('is-on'));
            chip.classList.add('is-on');
          });
          if (entry.kind === kind) chip.classList.add('is-on');
          kindRow.appendChild(chip);
        });
        body.appendChild(kindRow);
        const field = ui.el('label', 'field');
        field.appendChild(ui.el('span', 'field-label', 'Name'));
        const input = ui.el('input', 'input');
        input.type = 'text';
        input.maxLength = 60;
        input.setAttribute('data-testid', 'gallery-save-name');
        field.appendChild(input);
        body.appendChild(field);

        const save = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Save', async () => {
          const name = input.value.trim();
          if (!name) {
            input.setAttribute('aria-invalid', 'true');
            ui.toast('Give it a name first.');
            input.focus();
            return;
          }
          try {
            await StudioMac.api.post('/api/jobs/' + encodeURIComponent(job.job_id) + '/save-to-assets', {
              kind: kind,
              name: name
            });
            ui.closeDialog(sheet.dialog);
            if (info) info.textContent = 'Saved to your library.';
            ui.toast('Saved to your library.');
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
        }, {icon: 'check'});
        save.setAttribute('data-testid', 'gallery-save');
        const sheet = ui.openSheet({
          title: 'Save to…',
          body: body,
          actions: [save]
        });
        input.focus();
      }

      /* The form that puts a clip in the Videos library: the name, and one
         Save. The Close is in the header. */
      function saveClipToLibrary(job, info) {
        const body = ui.el('div', 'stack');
        body.style.display = 'flex';
        body.style.flexDirection = 'column';
        body.style.gap = 'var(--studio-space-3)';
        body.appendChild(ui.el('p', 'settings-note',
          'The clip is copied into the Videos library, where it plays like any other reference clip.'));
        const field = ui.el('label', 'field');
        field.appendChild(ui.el('span', 'field-label', 'Name'));
        const input = ui.el('input', 'input');
        input.type = 'text';
        input.maxLength = 60;
        input.setAttribute('data-testid', 'gallery-save-name');
        field.appendChild(input);
        body.appendChild(field);

        const save = ui.button('ds-btn ds-btn--primary ds-btn--block', 'Save', async () => {
          const name = input.value.trim();
          if (!name) {
            input.setAttribute('aria-invalid', 'true');
            ui.toast('Give it a name first.');
            input.focus();
            return;
          }
          try {
            await StudioMac.api.post(
              '/api/jobs/' + encodeURIComponent(job.job_id) + '/save-to-videos',
              {name: name}
            );
            ui.closeDialog(sheet.dialog);
            if (info) info.textContent = 'Saved to the Videos library.';
            ui.toast('Saved to the Videos library.');
          } catch (err) {
            ui.toast(StudioMac.api.messageOf(err));
            StudioMac.router.reportError(err);
          }
        }, {icon: 'check'});
        save.setAttribute('data-testid', 'gallery-save');
        const sheet = ui.openSheet({
          title: 'Save to the Videos library',
          body: body,
          actions: [save]
        });
        input.focus();
      }

      /* ---- upload ---- */

      async function uploadPictures(chosen, button) {
        const result = await ui.uploadEach(chosen, button, async (one) => {
          const png = await ui.toPng(one, 1600);
          await ui.importPicture(png, 'gallery-upload');
        });
        if (result.firstError) StudioMac.router.reportError(result.firstError);
        ui.toast(ui.batchMessage(result));
        /* The pictures that were uploaded are the newest ones: they are at
           the top of the gallery, on the first page. */
        if (result.done) loadPage(1);
      }

      /* The filter of the last visit is the filter of this one: the chip
         that was chosen is the chip that is on. */
      const stored = readStoredFilter();
      model.filter = stored;
      allChip.classList.toggle('is-on', stored === 'all');
      favouriteChip.classList.toggle('is-on', stored === 'favourites');
      comfyChip.classList.toggle('is-on', stored === COMFY_FILTER);
      coversChip.classList.toggle('is-on', stored === COVERS_FILTER);
      unfinishedChip.classList.toggle('is-on', stored === UNFINISHED_FILTER);
      jobsChip.classList.toggle('is-on', stored === JOBS_FILTER);
      banner.hidden = stored === COMFY_FILTER;
      screen.classList.toggle('is-comfy', stored === COMFY_FILTER);
      showMediaChips(stored !== UNFINISHED_FILTER && stored !== JOBS_FILTER);

      paintBanner();
      grid.appendChild(ui.skeletons(6));
      /* One page holds thirty pictures. It is not a setting: the first
         page is asked for at once. */
      model.pageSize = PAGE_SIZE;
      if (stored === UNFINISHED_FILTER) {
        /* The jobs that did not finish are the screen: the operator is
           looking at them, and the badge does not ask again. */
        markUnfinishedSeen();
        paint();
        loadUnfinished().then(paint).then(openPendingPicture, openPendingPicture);
      } else if (stored === JOBS_FILTER) {
        /* Every job is the screen: the operator is looking at them. */
        paint();
        loadJobsPage(1).then(openPendingPicture, openPendingPicture);
        loadUnfinished().then(function () {
          paintUnfinished();
        });
      } else {
        loadView().then(openPendingPicture, openPendingPicture);
        loadUnfinished().then(function () {
          /* The chip of the jobs that did not finish is drawn on its
             own: the grid waits for its page. */
          paintUnfinished();
        });
      }
      /* The page of the jobs is read again with the queue of the app:
         there is no timer of its own here. */
      if (StudioMac.router && typeof StudioMac.router.setScreenRefresh === 'function') {
        StudioMac.router.setScreenRefresh(refreshJobs);
      }
      /* The names of the tools and the services come from the Mac: the
         rows are painted again when they arrive. */
      if (!state.data.bootstrap) {
        state.load().then(paint, function () {
          /* The Mac did not answer about itself: the rows keep the
             names they have. */
        });
      }

      return {
        destroy: function () {
          model.stopped = true;
          if (model.refreshTimer) {
            global.clearTimeout(model.refreshTimer);
            model.refreshTimer = null;
          }
          if (StudioMac.router && typeof StudioMac.router.setScreenRefresh === 'function') {
            StudioMac.router.setScreenRefresh(null);
          }
        }
      };
    }
  };
})(window);
