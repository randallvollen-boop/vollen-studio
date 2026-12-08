/* ────────────────────────────────────────────────────────────────────────
   Studio Icons registry (S2c — design system, brief 2026-10-19)

   Single source for every SVG line icon used across Studio. The brief
   (STANDARD §1 "One SVG icon per concept") names the concept keys below
   plus a few transition-only icons, and forbids substitutes (no emoji, no
   magic wand for Create, no trophy for Champion). The registry holds 51
   keys. Every glyph is hand-authored to the same 24×24 viewBox, stroke
   1.75 (token `--studio-icon-stroke`), round caps/joins, `currentColor`.

   Public API (window.Studio.icons):
     keys()                              → string[]
     svg(key, opts)                      → SVGElement
     html(key, opts)                     → string

   Options (all optional):
     size    'sm' | 'md' | 'lg'          → CSS class ds-icon--{size};
                                            default 'md' (20px via
                                            --studio-icon-{sm,md,lg})
     label   string                      → role=img + <title>; default
                                            decorative (aria-hidden=true,
                                            focusable=false)
     filled  boolean                     → only honored for `heart` /
                                            `star`; switches fill from
                                            none to currentColor (the on
                                            state of the same concept)
     state   'default'                   → only honored for `star`;
                                            adds the gold class. Champion
                                            is always gold.
     cls     string                      → extra class list appended
                                            verbatim (space-separated)

   Unknown key: in development the call logs and returns an empty
   <span></span> (so consumers don't accidentally show an emoji). In
   production it still returns an empty span — there is no fallback
   glyph by design (R10 / STANDARD §6: "never falls back to emoji").
   ──────────────────────────────────────────────────────────────────────── */

(function (window) {
  'use strict';

  // ── Registry ─────────────────────────────────────────────────────────
  // `kind: 'lines'`    — single <path d="..."> with stroke (default).
  // `kind: 'lines+'`   — multiple <path> elements (use the array of d).
  // `kind: 'dots'`     — circle elements (more icon), no stroke-only path.
  // Every glyph lives inside the 0..24 box; designers are free to extend
  // toward the edges but the box MUST stay at 24×24 (C02 / C20).
  //
  // Where shell.js or bottom-bar.js already define a matching concept,
  // their seed path is reused verbatim. The Concept column maps to the
  // STANDARD §1 table — there is no "more decorative" alternative.

  var REGISTRY = {
    /* Concept: Create — square with plus */
    create: {
      kind: 'lines',
      d: 'M5 5h14v14H5z M12 9v6 M9 12h6',
      concept: 'Create',
    },

    /* Concept: Curator — diamond with focus cross */
    curator: {
      kind: 'lines',
      d: 'M12 3l3 6 6 3-6 3-3 6-3-6-6-3 6-3z M12 3v18 M3 12h18',
      concept: 'Curator',
    },

    /* Concept: Identity — person outline (seeded) */
    identity: {
      kind: 'lines',
      d: 'M12 4a4 4 0 1 1 0 8 4 4 0 0 1 0-8z M5 20c0-3 3-5 7-5s7 2 7 5',
      concept: 'Identity / persona',
    },

    /* Concept: Gallery / image — framed landscape (seeded) */
    image: {
      kind: 'lines',
      d: 'M3 5h18v14H3z M3 17l4-5 4 5 4-3 6 5',
      concept: 'Gallery / image',
    },

    /* Concept: Runs / history — clock face with curved arrow back */
    history: {
      kind: 'lines',
      d: 'M12 7v6l4 2 M5 12a7 7 0 1 0 7-7 M5 12l-3-3 M5 12l3-3',
      concept: 'Runs / history',
    },

    /* Concept: Reload / refresh data — one open circular arrow: a 300°
       arc with a single arrowhead at its end, no clock hands (that is
       `history`) and no second blade (that is a rotate / undo pair).
       The gap sits on the right so the arrowhead reads clockwise. */
    refresh: {
      kind: 'lines',
      d: 'M18.93 16 A8 8 0 1 1 18.93 8 M18.93 4 L18.93 8 L15.47 6',
      concept: 'Reload / refresh data',
    },

    /* Concept: Film — filmstrip with sprocket holes top and bottom */
    film: {
      kind: 'lines',
      d: 'M4 4h16v16H4z M4 8h2 M4 12h2 M4 16h2 M18 8h2 M18 12h2 M18 16h2 M10 8v8',
      concept: 'Film / video',
    },

    /* Concept: Rate / review — a thumb-up verdict inside a review row. */
    rate: {
      kind: 'lines',
      d: 'M4 11h4v9H4z M8 19h8.5a2 2 0 0 0 1.9-1.4l1.4-5A2 2 0 0 0 17.9 10H14l.6-3.1A2.4 2.4 0 0 0 12.2 4L8 11z',
      concept: 'Rate / review',
    },

    /* Concept: Host Short — portrait short-form frame with a play mark. */
    'host-short': {
      kind: 'lines',
      d: 'M7 3h10v18H7z M10 8l5 3-5 3z M10 18h4',
      concept: 'Host Short / short-form review',
    },

    /* Concept: Random — two crossing shuffle arrows, in-bounds
       (all coords in [0,24]). Each arrow is a diagonal line with a
       short chevron arrowhead at the lower end. */
    random: {
      kind: 'lines',
      d: 'M6 6 L18 18 M15 18 L18 18 L18 15 M18 6 L6 18 M9 18 L6 18 L6 15',
      concept: 'Random',
    },

    /* Concept: Tools — wrench */
    tools: {
      kind: 'lines',
      d: 'M14.7 6.3a4 4 0 0 0 -5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.5-2.5z',
      concept: 'Tools',
    },

    /* Concept: Services — two stacked server units with status dots
       (seeded from core/bottom-bar.js system.services — extended to two
       units so the "stack" is unambiguous, brief C04) */
    services: {
      kind: 'lines',
      d: 'M3 4h18v6H3z M3 14h18v6H3z M6 7h.01 M6 17h.01',
      concept: 'Services',
    },

    /* Concept: Settings — gear outline (seeded from shell.js
       system.settings, fully collapsed into one path) */
    settings: {
      kind: 'lines',
      d: 'M4 7h9 M17 7h3 M15 5v4 M4 12h3 M11 12h9 M9 10v4 M4 17h11 M19 17h1 M17 15v4',
      concept: 'Settings',
    },

    /* Tools glyphs: one shape per tool, so no two tiles share a picture. */
    scissors: {
      kind: 'lines',
      d: 'M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M8.1 8.1L20 20 M8.1 15.9L20 4',
      concept: 'Cut out',
    },
    crop: {
      kind: 'lines',
      d: 'M6 2v14a2 2 0 0 0 2 2h14 M18 22V8a2 2 0 0 0-2-2H2',
      concept: 'Crop',
    },
    enlarge: {
      kind: 'lines',
      d: 'M15 3h6v6 M9 21H3v-6 M21 3l-7 7 M3 21l7-7',
      concept: 'Make larger',
    },
    music: {
      kind: 'lines',
      d: 'M9 18V5l12-2v13 M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M18 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
      concept: 'Sound effects',
    },
    clapper: {
      kind: 'lines',
      d: 'M4 10h16v9a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z M4 10l-.6-3.4 15.8-2.8.6 3.4z M8.5 6l2 3.3 M13.5 5.1l2 3.3',
      concept: 'Edit video',
    },
    person: {
      kind: 'lines',
      d: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21a8 8 0 0 1 16 0',
      concept: 'Reference card',
    },

    /* Concept: Learn — open book (spine in the middle, two facing pages) */
    learn: {
      kind: 'lines',
      d: 'M3 5h7a3 3 0 0 1 3 3v11 M21 5h-7a3 3 0 0 0 -3 3v11 M3 5v11a3 3 0 0 0 3 3h7 M21 5v11a3 3 0 0 1 -3 3h-7',
      concept: 'Learn',
    },

    /* Concept: Agents & queue — three stacked rows plus a clock badge
       at the right; the rows say "queue", the clock says "agents" */
    queue: {
      kind: 'lines',
      d: 'M3 6h11 M3 12h11 M3 18h8 M17 11a4 4 0 1 0 4 4v-3l-3 1 M12 6h2',
      concept: 'Agents & queue',
    },

    /* Concept: Apps / external link — arrow leaving a square */
    external: {
      kind: 'lines',
      d: 'M14 3h7v7 M21 3l-11 11 M5 5h6 M19 13v6H5V5h6',
      concept: 'Apps / external link',
    },

    /* Concept: Share — a tray/box with an arrow LEAVING it upward (the iOS
       share mark). Deliberately NOT `external`: `external` is an arrow
       leaving a square too, but it points into a LINK target (an app icon),
       while this one is an arrow leaving an open box — "hand this file to
       another app". Lead amendment 2026-11-05. */
    share: {
      kind: 'lines',
      d: 'M12 14V3 M8 7l4-4 4 4 M5 12v7h14v-7',
      concept: 'Share',
    },

    /* Concept: Add / new — plus alone (different from `create`, which is
       a framed square with plus) */
    plus: {
      kind: 'lines',
      d: 'M12 5v14 M5 12h14',
      concept: 'Add / new',
    },

    /* Concept: Edit — pencil (seeded from shell.js create.editor) */
    edit: {
      kind: 'lines',
      d: 'M3 19l3-1 11-11-2-2L4 16l-1 3z M14 5l3 3',
      concept: 'Edit',
    },

    /* Concept: Search — magnifier (circle + handle) */
    search: {
      kind: 'lines',
      d: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M21 21l-5-5',
      concept: 'Search',
    },

    /* Concept: Filters — three sliders */
    filter: {
      kind: 'lines',
      d: 'M4 6h16 M4 12h16 M4 18h16 M15 4v4 M9 10v4 M17 16v4',
      concept: 'Filters',
    },

    /* Concept: Sort — ordered rows with a down arrow indicator */
    sort: {
      kind: 'lines',
      d: 'M4 6h16 M4 12h11 M4 18h13 M18 18l-3 3-3-3',
      concept: 'Sort',
    },

    /* Concept: Grid — 2×2 of equal squares (deliberately distinct from
       `overview`, which is one frame divided into four panes) */
    grid: {
      kind: 'lines',
      d: 'M3 3h8v8H3z M13 3h8v8h-8z M3 13h8v8H3z M13 13h8v8h-8z',
      concept: 'Grid',
    },

    /* Concept: List — three rows with leading bullets (distinct from
       `menu`, which is three plain lines) */
    list: {
      kind: 'lines',
      d: 'M5 6h.01 M5 12h.01 M5 18h.01 M8 6h12 M8 12h12 M8 18h12',
      concept: 'List',
    },

    /* Concept: Overflow / More — three horizontal dots (circles) */
    more: {
      kind: 'dots',
      dots: [
        { cx: 5, cy: 12 },
        { cx: 12, cy: 12 },
        { cx: 19, cy: 12 },
      ],
      concept: 'Overflow / More',
    },

    /* Concept: Default persona / primary reference / default card —
       five-point star; filled = on state */
    star: {
      kind: 'lines',
      d: 'M12 3l2.6 5.7 6.4.9-4.6 4.5 1.1 6.4L12 17l-5.5 3.5 1.1-6.4L3 9.6l6.4-.9z',
      concept: 'Default persona / primary reference / default card',
    },

    /* Concept: Favorite — heart; filled = on state */
    heart: {
      kind: 'lines',
      d: 'M12 20s-7-4.5-9-9c-1.2-2.6.5-6 4-6 1.7 0 3.4 1 5 3 1.6-2 3.3-3 5-3 3.5 0 5.2 3.4 4 6-2 4.5-9 9-9 9z',
      concept: 'Favorite',
    },

    /* Concept: Pinned — pushpin */
    pin: {
      kind: 'lines',
      d: 'M9 4h6l-1 7 5 5H5l5-5z M12 16v5',
      concept: 'Pinned',
    },

    /* Concept: Champion — crown; always gold */
    champion: {
      kind: 'lines',
      d: 'M3 17h18 M3 17l2-9 4 4 3-7 3 7 4-4 2 9',
      concept: 'Curator champion',
    },

    /* Concept: Selected / success — checkmark */
    check: {
      kind: 'lines',
      d: 'M5 12l5 5 9-11',
      concept: 'Selected / success',
    },

    /* Concept: Close — X */
    close: {
      kind: 'lines',
      d: 'M6 6l12 12 M18 6L6 18',
      concept: 'Close',
    },

    /* Concept: Back — left arrow */
    back: {
      kind: 'lines',
      d: 'M19 12H5 M12 5l-7 7 7 7',
      concept: 'Back',
    },

    /* Concept: Expand / collapse / dropdown — chevron-down (rotate
       180° in CSS when expanded; the SVG itself always points down).
       The key is the hyphenated form (matches STANDARD §1): JS
       identifier syntax forbids a bare hyphen, so the name is
       quoted in the registry object. */
    'chevron-down': {
      kind: 'lines',
      d: 'M6 9l6 6 6-6',
      concept: 'Expand / collapse / dropdown',
    },

    /* Concept: Play — right triangle */
    play: {
      kind: 'lines',
      d: 'M8 5l11 7-11 7z',
      concept: 'Play',
    },

    /* Concept: Pause — two bars */
    pause: {
      kind: 'lines',
      d: 'M8 5v14 M16 5v14',
      concept: 'Pause',
    },

    /* Concept: Voice / audio — waveform */
    audio: {
      kind: 'lines',
      d: 'M3 12h2 M7 8v8 M11 4v16 M15 8v8 M19 11v2 M21 12h0',
      concept: 'Voice / audio',
    },

    /* Concept: References — two overlapping images (different from
       `image`, which is a single framed landscape) */
    references: {
      kind: 'lines',
      d: 'M3 5h12v12H3z M9 9h12v12H9z M3 13l4-4 4 4',
      concept: 'References',
    },

    /* Concept: Identity card — rectangle with header line and body
       lines (deliberately distinct from `references`) */
    card: {
      kind: 'lines',
      d: 'M3 5h18v14H3z M3 9h18 M7 13h10 M7 16h6',
      concept: 'Identity card',
    },

    /* Concept: Overview — single outer frame divided into four panes
       by a horizontal and a vertical line (deliberately distinct from
       `grid`, which is four independent squares) */
    overview: {
      kind: 'lines',
      d: 'M3 3h18v18H3z M3 12h18 M12 3v18',
      concept: 'Overview',
    },

    /* Concept: Usage — bar marks above a baseline */
    usage: {
      kind: 'lines',
      d: 'M3 21h18 M3 21v-7 M9 21V9 M15 21v-5 M21 21v-3',
      concept: 'Usage',
    },

    /* Concept: Changes — branch nodes (two commits, each with two
       children joined by a vertical line, à la git graph) */
    changes: {
      kind: 'lines',
      d: 'M6 3v6 M6 9v6 M6 15v6 M3 3h6 M9 3h6 M3 15h6 M3 21h6 M9 15h6 M18 21h6 M18 3v18',
      concept: 'Changes',
    },

    /* Concept: Import — arrow into a tray (arrow points down into the
       tray, opposite of `external`) */
    import: {
      kind: 'lines',
      d: 'M3 14h6v3h6v-3h6 M12 3v10 M8 8l4 5 4-5',
      concept: 'Import',
    },

    /* Concept: Archive — storage box with separate lid (different from
       `trash`, which has an open top and vertical bars) */
    archive: {
      kind: 'lines',
      d: 'M3 4h18v4H3z M5 8v12h14V8 M5 12h14 M10 12v4 M14 12v4',
      concept: 'Archive',
    },

    /* Concept: Delete — bin (lid + handle + body with vertical bars) */
    trash: {
      kind: 'lines',
      d: 'M5 7h14 M9 7V4h6v3 M6 7l1 13h10l1-13 M10 11v6 M14 11v6',
      concept: 'Delete',
    },

    /* Concept: Private — padlock (body + shackle + keyhole). Added
       2026-11-09 for the Gallery's Private toggle (operator: jobs tagged
       "Private" are excluded from agent searches). The on state is a
       colour class on the control, never a fill. */
    lock: {
      kind: 'lines',
      d: 'M6 11h12v10H6z M8 11V7a4 4 0 0 1 8 0v4 M12 15v2',
      concept: 'Private',
    },

    /* Concept: Warning / danger — triangle with exclamation */
    warning: {
      kind: 'lines',
      d: 'M12 3l9 16H3z M12 10v4 M12 17h0.01',
      concept: 'Warning / danger',
    },

    /* Concept: Error — circle with X */
    error: {
      kind: 'lines',
      d: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M9 9l6 6 M15 9l-6 6',
      concept: 'Error',
    },

    /* Concept: Info — circle with i */
    info: {
      kind: 'lines',
      d: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 11v5 M12 8h0.01',
      concept: 'Info',
    },

    /* Concept: Neutral — circle with minus */
    neutral: {
      kind: 'lines',
      d: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M8 12h8',
      concept: 'Neutral',
    },

    /* Concept: Busy — broken circle (three-quarter arc) */
    spinner: {
      kind: 'lines',
      d: 'M21 12a9 9 0 1 1 -3 -6.7',
      concept: 'Busy',
    },

    /* Concept: Legacy global menu (transition only). Three horizontal
       lines, no bullets (distinct from `list`, which has bullets) */
    menu: {
      kind: 'lines',
      d: 'M4 6h16 M4 12h16 M4 18h16',
      concept: 'Legacy global menu',
    },

    /* ── the control kit (C01-C04) ───────────────────────────────────────
       The icons the compact buttons lead with. Added 2026-11-21 for the
       Studio Mac restyle: every action button now carries one of these
       in front of its words. */

    /* Concept: Download — an arrow down onto a line */
    download: {
      kind: 'lines',
      d: 'M12 3v11 M8 10l4 4 4-4 M4 20h16',
      concept: 'Download',
    },

    /* Concept: Upload / from this device — an arrow up off a line */
    upload: {
      kind: 'lines',
      d: 'M12 21V10 M8 14l4-4 4 4 M4 4h16',
      concept: 'Upload / from this device',
    },

    /* Concept: Save / bookmark — a ribbon in a book */
    bookmark: {
      kind: 'lines',
      d: 'M6 3h12v18l-6-4-6 4z',
      concept: 'Save / bookmark',
    },

    /* Concept: Copy — two sheets, one on top of the other */
    copy: {
      kind: 'lines',
      d: 'M9 9h11v11H9z M5 15V4h11',
      concept: 'Copy',
    },

    /* Concept: Back chevron — points left */
    'chevron-left': {
      kind: 'lines',
      d: 'M15 5l-7 7 7 7',
      concept: 'Back chevron',
    },

    /* Concept: Forward chevron — points right */
    'chevron-right': {
      kind: 'lines',
      d: 'M9 5l7 7-7 7',
      concept: 'Forward chevron',
    },

    /* Concept: Help / how to use this — a circle with a question mark */
    help: {
      kind: 'lines',
      d: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M9.2 9.2a2.8 2.8 0 0 1 5.4 1c0 1.9-2.6 2.2-2.6 4 M12 17.5h0.01',
      concept: 'Help / how to use this',
    },

    /* Concept: Frame from a video — capture corners round one picture */
    frame: {
      kind: 'lines',
      d: 'M4 8V5a1 1 0 0 1 1-1h3 M16 4h3a1 1 0 0 1 1 1v3 M20 16v3a1 1 0 0 1-1 1h-3 M8 20H5a1 1 0 0 1-1-1v-3 M9 9h6v6H9z',
      concept: 'Frame from a video',
    },

    /* Concept: Recipes — a checklist of steps made in order */
    recipes: {
      kind: 'lines',
      d: 'M4 6l1.6 1.6L8.5 4.5 M4 13l1.6 1.6L8.5 11.5 M4 20h.01 M12 6h8 M12 13h8 M12 20h8',
      concept: 'Recipes',
    },

    /* Concept: Sound effects — a speaker with two waves */
    speaker: {
      kind: 'lines',
      d: 'M4 10v4h3.5L12 18V6L7.5 10z M15.5 9a4 4 0 0 1 0 6 M18.2 6.5a8 8 0 0 1 0 11',
      concept: 'Sound effects',
    },

    /* Concept: A web page — the globe (a page read from the web) */
    globe: {
      kind: 'lines',
      d: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M3 12h18 M12 3c2.4 2.6 3.6 5.6 3.6 9s-1.2 6.4-3.6 9c-2.4-2.6-3.6-5.6-3.6-9S9.6 5.6 12 3z',
      concept: 'A web page',
    },
  };

  // ── Size tokens (C02) ─────────────────────────────────────────────────
  var SIZE_CLASS = {
    sm: 'ds-icon--sm',
    md: 'ds-icon--md',
    lg: 'ds-icon--lg',
  };

  // ── Helpers ──────────────────────────────────────────────────────────

  /* Build the class attribute for an icon. Centralised so the gold
     "default" rule and the champion override are reviewed in one place:
     champion is ALWAYS gold; star is gold only when its state is
     "default" (the on-state of ★ default persona / primary reference /
     default card, STANDARD §1). All other keys remain currentColor.

     The two gold classes (`.ds-icon--champion`, `.ds-icon--default`) are
     the ONLY way to opt into `var(--gold)`; a caller can NEVER inject
     them via `opts.cls` because that vector would let non-reserved
     keys paint themselves gold. The internal class builder above
     gates them, and `opts.cls` is filtered below. */
  var RESERVED_GOLD_CLASSES = ['ds-icon--champion', 'ds-icon--default'];
  function _buildClass(key, opts) {
    var cls = 'ds-icon';
    var size = (opts && opts.size) || 'md';
    if (SIZE_CLASS[size]) cls += ' ' + SIZE_CLASS[size];
    if (key === 'champion') cls += ' ds-icon--champion';
    if (key === 'star' && opts && opts.state === 'default') {
      cls += ' ds-icon--default';
    }
    if (opts && typeof opts.cls === 'string' && opts.cls.length) {
      var extra = opts.cls.split(/\s+/).filter(function (c) {
        // Drop falsy / empty splits AND the two reserved gold classes.
        return c.length && RESERVED_GOLD_CLASSES.indexOf(c) === -1;
      });
      if (extra.length) cls += ' ' + extra.join(' ');
    }
    return cls;
  }

  /* Heart and star are the only concepts permitted a filled on-state
     (STANDARD §1). The `filled` option is ignored for everything else
     so callers cannot smuggle arbitrary fills past the gold rule. */
  function _canFill(key) {
    return key === 'heart' || key === 'star';
  }

  /* Build the inner SVG content for a glyph. Lines: one or more <path>;
     dots: one <circle> per dot. Stroke / fill are NOT set here — those
     are class-driven so theme, gold and disabled states all flow from
     the same CSS.

     Children are created with `document.createElementNS` and appended
     directly. Using `innerHTML` here would create HTML-namespace
     nodes, which an <svg> parent refuses to render as graphics.
     (The DOM tree is well-formed; only the namespace makes the
     browser recognise <path> / <circle> as SVG primitives.) */
  var SVG_NS = 'http://www.w3.org/2000/svg';
  function _appendChild(parent, tag, attrs) {
    var el = document.createElementNS(SVG_NS, tag);
    for (var k in attrs) {
      if (Object.prototype.hasOwnProperty.call(attrs, k)) {
        el.setAttribute(k, String(attrs[k]));
      }
    }
    parent.appendChild(el);
    return el;
  }
  function _buildInner(glyph, filled, parent) {
    var fillMode = filled ? 'currentColor' : 'none';
    if (glyph.kind === 'dots') {
      for (var i = 0; i < glyph.dots.length; i++) {
        var dot = glyph.dots[i];
        _appendChild(parent, 'circle', {
          cx: dot.cx, cy: dot.cy, r: 1.5, fill: fillMode
        });
      }
      return;
    }
    // 'lines' or 'lines+'
    var paths = glyph.kind === 'lines+' ? glyph.d : [glyph.d];
    for (var j = 0; j < paths.length; j++) {
      _appendChild(parent, 'path', { d: paths[j], fill: fillMode });
    }
  }

  /* Construct a fresh <svg> element from a key + opts. Used by both
     svg() and html() — html() runs the same builder and serialises the
     resulting element via outerHTML. */
  function _build(key, opts) {
    var glyph = REGISTRY[key];
    var ns = SVG_NS;
    var svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('class', _buildClass(key, opts));
    svg.setAttribute('focusable', 'false');

    if (opts && typeof opts.label === 'string' && opts.label.length) {
      // Labelled icon: becomes a labelled image, NOT decorative.
      svg.setAttribute('role', 'img');
      svg.setAttribute('aria-hidden', 'false');
    } else {
      // Default: decorative. The standard requires aria-hidden and
      // focusable=false on purely decorative SVGs (C02).
      svg.setAttribute('aria-hidden', 'true');
    }

    // Inner content (paths / circles) is appended BEFORE the optional
    // <title>, so the title sits at the END of the SVG — the
    // recommended order for assistive tech. Children are appended
    // directly via createElementNS so they live in the SVG namespace
    // and actually render; innerHTML would create HTML-namespace
    // children that the SVG parent does not paint.
    if (glyph) {
      var filled = !!(opts && opts.filled) && _canFill(key);
      _buildInner(glyph, filled, svg);
    }
    if (opts && typeof opts.label === 'string' && opts.label.length) {
      var title = document.createElementNS(ns, 'title');
      title.textContent = opts.label;
      svg.appendChild(title);
    }
    return svg;
  }

  /* ── Public API ───────────────────────────────────────────────────── */

  function svg(key, opts) {
    if (!REGISTRY[key]) {
      // Unknown key: never substitute an emoji (R10 / STANDARD §6).
      // We log so the developer catches the typo and return an empty
      // span so the caller's layout doesn't shift.
      if (typeof console !== 'undefined' && console.error) {
        console.error('Studio.icons.svg: unknown key ' + JSON.stringify(key));
      }
      var span = document.createElement('span');
      span.className = 'ds-icon ds-icon--missing';
      return span;
    }
    return _build(key, opts || {});
  }

  function html(key, opts) {
    if (!REGISTRY[key]) {
      if (typeof console !== 'undefined' && console.error) {
        console.error('Studio.icons.html: unknown key ' + JSON.stringify(key));
      }
      return '';
    }
    return _build(key, opts || {}).outerHTML;
  }

  function keys() {
    return Object.keys(REGISTRY);
  }

  // ── Install namespace ────────────────────────────────────────────────
  // Per S2 conventions icons live on `window.Studio.icons` (NOT inside
  // `Studio.ds`) — this is the only S2 surface with its own slot.
  window.Studio = window.Studio || {};
  window.Studio.icons = {
    svg: svg,
    html: html,
    keys: keys,
  };
})(typeof window !== 'undefined' ? window : this);
