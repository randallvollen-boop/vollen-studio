# Browser models (expected data-root layout)

WebSR runs in the browser on this Mac. The importer owns these files; they
are not committed and must not be copied into place by hand.

```text
<data_root>/models/
├── upscale-websr/
│   ├── gan-s.bin                 # Balanced, websr/gan-s
│   └── gan-m.bin                 # Best, websr/gan-m
├── websr-0.1.1/
│   └── websr.js
└── mediabunny-1.65.2/
    └── mediabunny.min.mjs
```

`/models/manifest.json` serves the bundled manifest at
`studio_mac/vendor/browser-models-manifest.json`; an old data-root copy is ignored.
The browser verifies each
runtime and weight SHA-256 before it executes or parses it. Balanced and Best
both produce 2x output; the output long side may not exceed 4096 pixels.

The runtime licenses are MIT (WebSR) and MPL-2.0 (MediaBunny). The package's
`WEIGHTS.md` identifies gan-s and gan-m; a weight license is not inferred here.
Set `STUDIO_WEBSR_TEST_MODELS` to an isolated staging directory with this layout
outside `~/Library/Application Support` to run the optional checksum tests.
Without it, those checks skip; they never discover or hash a live data root.
