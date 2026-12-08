# Extending Vollen Studio

This page is for a developer who has never seen the code. It says where
things live and how to add the usual things: a cloud service, a model, a
screen. Every path is relative to the root of this repository.

You may read, change and run the code under the licence in `LICENSE`
(noncommercial) or `LICENSE-TRIAL` (a 32 day business trial). A fork must
use another name and logo: see [Theming and brand](#theming-and-brand).
Pull requests are not accepted (see `CONTRIBUTING.md`); issues are welcome.

## Architecture in one page

```
browser (plain JS)  ->  local FastAPI  ->  runner  ->  connector  ->  ComfyUI, ffmpeg or a cloud service
studio_mac/web          studio_mac/app.py   studio_mac/runner.py       studio_mac/connectors/
                        studio_mac/api/*    SQLite job store
```

- **The browser UI** is plain JavaScript, no build step. `studio_mac/web/index.html`
  loads one script per screen; each screen registers itself as
  `StudioMac.screens['#<id>']` (see `studio_mac/web/crop.js` for a small
  one). `studio_mac/web/app.js` is the router, `studio_mac/web/api.js` talks to
  the server, `studio_mac/web/components.js` holds the shared pieces such as
  the consent sheet.
- **The server** is FastAPI. `studio_mac/app.py` builds the app, builds the
  connectors and includes one router per file in `studio_mac/api/`. It binds
  `127.0.0.1` only.
- **The job store** is SQLite (`studio_mac/db.py`: tables `jobs`, `artifacts`,
  `recipes`, `preferences` and others). `studio_mac/runner.py` (`JobRunner`)
  takes a job, picks a connector, runs it one at a time for the local GPU,
  and writes the result back.
- **Connectors** (`studio_mac/connectors/`) do the work. `local_comfy.py` talks
  to ComfyUI (this computer or another one of your own),
  `local_ffmpeg.py` does the clip tools, `declarative_http.py` runs any cloud
  service described by a manifest, and a few files (`xai_grok.py`,
  `gemini_image.py`, ...) are older hand-written cloud connectors.
  `studio_mac/connectors/base.py` is the shared contract.
- **Keys** live in the macOS keychain or the Windows Credential Manager, under
  the service `opennanoclaw` (`studio_mac/keystore.py`, `studio_mac/keys.py`).
  A key is never printed, logged or returned in a reply.
- **Editions** pick which services and screens a copy of the studio has
  (see [Editions](#editions)).
- **The phone** reaches the app through your own Tailscale tailnet
  (`tailscale serve`). The app itself never listens on anything but loopback.

## Add a cloud service

### (a) A shipped manifest

A manifest is one JSON file. The generic connector
`studio_mac/connectors/declarative_http.py` runs it, and
`studio_mac/providers/schema.py` validates it (a file that does not pass is
refused, and the error says which field is wrong). The shipped ones are in
`studio_mac/providers/manifests/`: `wavespeed.json`, `venice.json`,
`openai.json` and `xai.json`. Copy `wavespeed.json` for a first look; it is the
shortest.

The top of a manifest names the service and how to sign in:

```json
{
  "schema_version": 1,
  "id": "wavespeed",
  "display_name": "WaveSpeed",
  "base_url": "https://api.wavespeed.ai/api/v3",
  "key_account": "WAVESPEED_API_KEY",
  "auth_header": "Authorization",
  "auth_prefix": "Bearer ",
  "key_check_path": "/balance",
  "enabled": false,
  "allow_private_network": false,
  "timeout_s": 1800,
  "poll_interval_s": 3,
  "max_parallel": 2
}
```

- `enabled` is **false** in a shipped manifest. The person turns a service on
  and adds a key in Settings; nothing is ever on by default.
- `error_map` turns a status code into a code and a plain sentence:
  `"429": {"code": "connector_busy", "message": "WaveSpeed is busy. Try again in a minute."}`.
  Write the message about the service, never about a content policy.
- `operations` is a list. Each one has an `operation` (`t2i`, `edit`, a clip
  kind, ...), a `media_type`, the `models` it offers (`id`, `engine_id`,
  `label`, aspect ratios), the `inputs` it takes (for example up to 4
  `reference_image` pictures), a `submit_method`, a `submit_path` and a
  `request_template`. The template uses placeholders such as `{prompt}`,
  `{aspect_ratio}` and `{input.reference_image.data_urls}`; the schema checks
  that every placeholder exists.
- **`submission_mode`** is `sync` or `async`. A **sync** service answers in
  the same call (WaveSpeed's pictures: `"enable_sync_mode": true`). It must
  not have a `poll`. An **async** service takes the job and is asked again
  until it is done, so it must have a `poll` block (`path`,
  `status_selector`, `status_map` for what each state means,
  `default_failure_code`, `retry_after_s`, `max_elapsed_s`; the Venice and xAI
  clips show how). The schema refuses a sync operation with a poll and an async one
  without.
- **Where the result comes from** is one of two selectors, never both:
  - `inline_base64_selector`, a path into the JSON answer that holds the
    file as base64 (`"data.outputs.0"` in WaveSpeed); or
  - `download_url_selector`, a path to an address the file is fetched from.
    The fetch is only allowed by `download_policy`: `allowed_hosts` (a short
    list of host names, exact), `max_bytes` and `media_types`
    (`"image/*"`). A host that is not listed is refused, and so is a file
    that is too big or the wrong type. `result_selectors` and
    `usage_cost_selector` pick out other fields, such as the cost the
    service reports.
- **`cost_model`** is money in whole ticks. One tick is a ten-billionth of a
  dollar, so **1 USD = 10,000,000,000 ticks** (1e10). WaveSpeed's Nano Banana
  picture is `400000000` ticks, which is 0.04 USD:

  ```json
  "cost_model": {
    "currency": "USD",
    "fixed_ticks_by_model": {"google/nano-banana-2.1/text-to-image": 400000000},
    "ticks_per_second_by_model_resolution": {},
    "min_billable_ticks": 0
  }
  ```

  A clip service uses `ticks_per_second_by_model_resolution` instead. Set
  `cost_unknown` to true only when you really cannot say, and the sheet will
  say so. The price is what the consent sheet shows before anything leaves
  the machine, and what the spend caps count.

The tests for a manifest are in `tests/contract/test_wavespeed_manifest.py`;
copy that file for yours, and run the schema over your manifest.

### (b) A custom provider at runtime

A person can add a service without touching the code: **Settings > Custom
providers** (`studio_mac/web/settings.js`, API in `studio_mac/api/providers.py`). It
takes the same manifest shape, saves it as one file in the data folder, and
keeps the key in the keychain under `CUSTOM_PROVIDER_<NAME>_API_KEY`
(`studio_mac/keystore.py`). It never holds a key in the file.

The Agent can **draft** one (`draft_provider` in `studio_mac/api/agent.py`). A
draft is only a proposal: the operator reviews it, tests it and saves it. The
Agent never saves it, never tests it, never switches it on and never touches
a key.

## Add a ComfyUI model or engine

A model family is one entry, one workflow template and one builder.

1. **Family**: add a `FamilySpec` in `studio_mac/families.py`. It lists the
   engines, every file the family needs (`ModelFile`: folder, name, size,
   **sha256**, source address), the template name, the builders that patch the
   template for text-to-picture and for edits, the size tiers, how many
   reference pictures it takes, and its sampling. The connector, the
   estimates, the Advisor and the LoRA library read this entry and nothing
   else.
2. **Profile**: `studio_mac/model_profiles.py` holds the `ModelProfile` of the
   Qwen-Image family (files, sampling, sigma schedule). A new family may use
   it or add its own.
3. **Workflow template**: put the ComfyUI graph, saved in "API format", in
   `studio_mac/vendor/` (for example `studio_mac/vendor/krea2_gguf.api.json`).
   The template is **patched, never built**: the code changes the values of
   nodes it finds (prompt, seed, size, the file names) and leaves the graph
   alone. The patching functions are in `studio_mac/workflows.py`,
   `studio_mac/workflows_flux2.py`, `studio_mac/workflows_krea2.py` and
   `studio_mac/workflows_box.py`; `studio_mac/workflows_upscale.py` is the small
   one to read first.
4. **Sizes**: `studio_mac/sizes.py` holds `SIZE_TABLE` and `PROVEN_SIZES`. Add
   only sizes you have really made; others are allowed but shown as "Not
   tested here".
5. **Checksums and the installer**: every model file is pinned by an exact
   address and a sha256. `scripts/model_manifest.py` reads the registry from
   the code and prints it; `scripts/install.sh` (and `scripts/install.ps1`)
   check every file they fetch against it, and the app refuses a model whose
   files are not all there. `studio_mac/installer.py` lists the ComfyUI node
   classes your graph needs, so the install check can name a missing one. The
   README's model table is generated from the same registry: do not type it
   by hand.
6. **GGUF caveat**: the quantised models are loaded by the ComfyUI-GGUF custom
   node. It only accepts the image architectures on the allow-list in its `loader.py`. A GGUF
   file of an architecture that is not in that list will not load, whatever
   its file name says. Check the list of the installed ComfyUI-GGUF before you
   add a family, and say in the family which version of the node it needs.
7. Add a test in `tests/unit/` that builds the graph and checks the patched
   values (the existing `test_*family*`/`test_workflows*` files show the shape).

## Add a screen or tool

1. **Catalog**: add a `ToolDefinition` to `TOOL_CATALOG` in
   `studio_mac/registry.py` (`id`, `label`, `hint`, `route`, `capability`,
   `media_type`, `refs`). The Tools screen reads this list.
2. **Screen**: add `studio_mac/web/<screen>.js` that sets
   `StudioMac.screens['#<screen>'] = {mount, destroy}`, and add a
   `<script src="/web/<screen>.js">` line to `studio_mac/web/index.html`.
   Copy `studio_mac/web/crop.js` for a screen with no cloud service.
3. **Route**: add the route to `TAB_OF_ROUTE` in `studio_mac/web/app.js` so the
   dock says where you are.
4. **Server**: add a router in `studio_mac/api/` and include it in
   `studio_mac/app.py`, if the screen needs more than the existing `/api/jobs`.
5. **Agent seam** (optional): a screen the Agent may drive registers a
   controller with `StudioMac.agentScreens.register(route, controller)` and
   emits `jobSubmitted` after `POST /api/jobs`. The contract is
   `docs/agent-seam.md`.
6. **Help page**: add a page in `docs/guide/` (lower case, hyphens), link it
   from `docs/guide/index.md`, and name it in the screen so its **How to use
   this** link opens it. The page is read by `studio_mac/api/guide.py`, and
   the Agent finds it with its `find_help` tool. There is one help page per
   feature.
7. **Editions**: a new screen id must be known to `studio_mac/editions.py`
   (it reads `TOOL_CATALOG` routes and the Agent's routes). See below.

## Editions

An edition says which services and screens a copy of the studio has. The files
are in `studio_mac/catalog/editions/` (`grok.json`, `chatgpt-picture-edits.json`).
`studio_mac/editions.py` reads and checks one, and `studio_mac/config.py` reads the
environment variable `STUDIO_MAC_EDITION=/path/to/edition.json`. With no
variable, the studio is the whole product.

```json
{
  "services": ["xai_grok"],
  "screens": ["create", "photo-edits", "animate", "edit-video", "gallery", "settings"],
  "start_screen": "create"
}
```

Exactly three fields: `services` (connector ids the copy may use), `screens`
(in the order they appear) and `start_screen` (one of those). An unknown
name, a name twice or a start screen that is not listed makes the product
refuse to start, and it says why. An edition is an allowance, not a switch:
a service it allows still stays off until the person turns it on, and an
edition never writes the person's keys or preferences. The Agent follows the
edition too (see `tests/unit/test_edition_agent.py`).

## Recipes

A recipe is an ordered list of cards that run one after the other: a picture,
a clip, a frame grab, a join, add sound, or save to a library.

- **Model and validation**: `RecipeCard` and `RecipeInput` in
  `studio_mac/models.py`; card types are `picture`, `save`, `clip`, `frame`,
  `join` and `add_sound`. A card's `inputs` are either a fixed picture or
  `{role, from_card}`, a result of an earlier card.
- **Storage and API**: the `recipes` table in `studio_mac/db.py`, the routes in
  `studio_mac/api/recipes.py`, and projects (export/import as a zip) in
  `studio_mac/recipe_projects.py`.
- **The driver**: `studio_mac/recipe_driver.py` runs the cards in order, through
  the same runner and the same checks as a job made by hand. A Private job
  stays Private through the whole recipe. It can pause after a card, so the
  person compares the takes and keeps one.
- **The screen**: `studio_mac/web/recipe.js` and `studio_mac/web/recipe-card.js`.
  A card opens in its own screen (Create, Animate, Edit video) for editing.
  The contract is `docs/recipe-seam.md`.
- **To add a card type**: add it to `RecipeCard`, validate it in `models.py`,
  run it in `recipe_driver.py`, draw it in `recipe-card.js`, and say so in
  `docs/recipe-seam.md`.
- The toy's night adventure is a recipe: one clip card per leg and a join
  card (or a picture card per leg when no clip service is on).

## The Agent

The Agent is a panel that drives the real screens the way a person would.

- **Server half**: `studio_mac/api/agent.py`. `TOOLS` is the list of tools the
  model may call (`open_screen`, `open_section`, `read_screen`, `set_mode`,
  `set_control`, `pick_input`, `save_to_library`, `list_library`, `clear_input`,
  `list_jobs`, `find_capability`, `find_help`, `write_recipe`,
  `draft_provider`). `SYSTEM_PROMPT` is its standing instruction.
  `refusal_rule` in the same file is the one sentence it may say when a
  service declines.
- **Browser half**: `studio_mac/web/agent.js`. `runLoop` is the loop: send the
  turn, run the tool calls on the screen, send the results back, up to a
  limit of rounds.
- **The seam**: `studio_mac/web/agent-seam.js` (the registry and the
  `jobSubmitted` event) and the frozen contract in `docs/agent-seam.md`.
  A screen exposes a controller; the Agent fills its controls exactly as a
  tap would.
- **Adding a tool**: add it to `TOOLS`, handle it in `agent.js`, add it to
  `tests/unit/test_agent_*`, and say in `SYSTEM_PROMPT` when to use it. A tool
  that does not belong in every edition is filtered in `tools_for`.

**The rule: the Agent never bypasses the person's checks.** It has no tool that
submits a job: it fills the screen and says "Ready.", and the screen's own
Make runs, with the same estimate, spend caps and consent sheet as a tap.
"Make without asking" (on by default, in Admin > Agent) lets the panel press
that Make itself; a job that leaves the computer or costs money still stops
at the consent sheet, which asks for every submission unless the person
turned the question off for the session. A
`write_recipe` call saves a new draft that is never run; the person presses
Make all. A custom provider is only drafted. A Private picture is never read
by it, and it is told only the name of a service that refuses, never a
reason. Do not add a tool that breaks any of these.

## Theming and brand

- **Tokens**: `studio_mac/web/tokens.css` defines the design tokens
  (`--studio-font-*`, spacing, colours, the accent). `studio_mac/web/app.css`
  uses them. Change a look by changing a token, not by writing a colour into
  a screen.
- **Brand files**: `studio_mac/web/img/brand/` holds the mark, the lockups
  (`vollen-studio-lockup-teal.svg`, `-light.svg`), the favicon and the app
  icons; `studio_mac/web/manifest.json` names the icons.
- **Trademark**: "Vollen Studio", "Vollen Data" and the Vollen Studio V logo
  are trademarks. The licences grant no right to them (`TRADEMARKS.md`).
  **A fork must rename the product and remove the logo files** in
  `studio_mac/web/img/brand/` and the README header. You may say "built on
  Vollen Studio" to describe where it came from.

## Tests and checks a contributor must pass

Set up and run (Python 3.12; `node` is needed for the `*_js` tests):

```sh
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
python -m pytest tests/unit tests/contract
```

`pyproject.toml` sets `testpaths = ["tests"]` and `asyncio_mode = "auto"`.

- `tests/unit/` holds the unit tests. Files ending `_js.py` run a screen's
  JavaScript in Node.
- `tests/contract/` holds the contracts that must not move: the API schema
  (`test_api_schema.py`), privacy (`test_privacy.py`), the Agent seam
  (`test_agent_seam_tiers.py`), the navigation and the import boundary.
- `tests/browser/test_acceptance.py` is a real-browser pass with Playwright.
  It only runs when `STUDIO_MAC_BASE_URL` points at a running studio on a
  **test** data folder, never a real one:
  `STUDIO_MAC_BASE_URL=http://127.0.0.1:8190 python -m pytest tests/browser`.
- Tests never need a key or the network; cloud services are mocked
  (`tests/unit/` and `tests/conftest.py` show how).

Rules that every change keeps:

- **Private jobs.** A picture or clip marked Private is hidden from the
  gallery by default and never goes to the Agent, the Advisor or a cloud
  service without a plain question to the person first. A copy made from a
  Private picture stays Private. `tests/contract/test_privacy.py` checks that
  a Private prompt and file name do not appear in listings.
- **Off-box consent.** Anything that leaves the computer asks first, in the
  consent sheet that names the service, the kind of content and the price
  (`confirmOffBox` in `studio_mac/web/components.js`). Do not add a path that
  sends data without it.
- **Spend caps.** Cloud jobs count against per-job, per-service and monthly
  caps (`resolved_caps` in `studio_mac/video_costs.py`, shown by `studio_mac/api/spend.py`).
- **Never weaken an assertion** to make a test pass. If a test fails, fix the
  code; if the rule has really changed, say why in the change and change the
  test to say the new rule as strictly as the old one.
- Keep keys, addresses of your own machines and personal paths out of code,
  tests, docs and examples. Use made-up values.
