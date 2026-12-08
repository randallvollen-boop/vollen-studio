# Agent seam contract (frozen for agent WP2 and WP3)

The Agent panel (web/agent.js, WP2) drives the real screens through this seam. Screens
(web/photo-edits.js and web/animate.js for #animate and #edit-video, WP3) implement it.
The server half (api/agent.py, WP1) is done: POST /api/agent/turn, GET /api/agent/jobs,
GET /api/agent/jobs/{id}. Changing anything below needs the integrator.

## Registry and events (web/agent-seam.js, shipped)

- `StudioMac.agentScreens.register(route, controller) -> unregister()`; call it in `mount()`
  and call the returned function in `destroy()`.
- `StudioMac.agentScreens.current() -> {route, controller} | null`.
- `StudioMac.agentEvents.on(name, fn) -> off()`, `StudioMac.agentEvents.emit(name, detail)`.
- Event `jobSubmitted`: `{jobId, route, toolId}`. A screen emits it IMMEDIATELY after
  `POST /api/jobs` resolves, in run() (photo-edits) and makeVideo() (animate), for every
  Make, whether pressed by hand or by the panel. Nothing else changes in those functions.

## Controller (one object per mounted screen)

All mutating methods return a Promise of `Result = {ok: boolean, error?: string,
warning?: string, state: ScreenState}`. They change the screen's own model and repaint it,
exactly as a tap would (same draft writes). They never submit a job.

- `ready: Promise<void>` — settles after the screen's first async loads are done
  (state.load, preferences, restoreDraft/applyVideoDefaults, sync, spend/apps/LoRAs).
  The panel awaits it after open_screen and before any other call.
- `readState(): ScreenState` — synchronous.
- `setMode(id: string): Promise<Result>` — a recipe id (photo-edits) or a mode id (animate).
- `setControl(name: string, value: string|number|boolean): Promise<Result>` — name as
  listed in `state.controls`; for a `choice` control the value is one of its choice ids;
  for `text`, the words. Setting a control on photo-edits that feeds the built prompt
  resets `promptEdited` so the prompt follows it again.
- `pickInput(role: string, job: AgentJob): Promise<Result>` — `job` is the panel's
  already-checked metadata from GET /api/agent/jobs/{id} (completed, has_result, media
  matches). The controller may fetch `/api/jobs/{id}` itself to build the pick (URL for
  the preview); nothing it fetches goes to the model. Refuses a role the screen lacks.
- `clearInput(role: string, index?: number): Promise<Result>`.
- `clear(): Promise<Result>` — the screen's own "Clear all" / back-to-list.
- `make(): Promise<void>` — calls the screen's own run()/makeVideo() unchanged, so the
  off-box consent sheet (confirmOffBox / confirmEgress), the estimate and the spend
  checks happen exactly as for a tap. Only the panel calls it, and only on an explicit go.

## ScreenState (what readState returns)

```
{
  route: '#photo-edits' | '#animate' | '#edit-video',
  mode: string | null,
  modes: [{id, label}],
  controls: { [name]: {label, kind: 'choice'|'text'|'number'|'toggle',
                       value, choices?: [{id, label}], required?: boolean} },
  inputs:   { [role]: {label, media: 'picture'|'video'|'sound', required: boolean,
                       max: number, items: [{job_id: string|null, label: string}]} },
  missing: [string],      // the screen's own block reason(s), in words
  ready: boolean,          // Make would run now (canMake / the same checks run() makes)
  summary: {service: string, engine: string, estimate: string}
}
```

Rules for readState:
- Only this screen's own values. Never another job's prompt, never a URL, path, data: or
  blob address, never file bytes. An input item has a `job_id` only when it came from a
  gallery job (`job_artifact`); otherwise `job_id: null` and a plain label.
- Controls that the agent must not set are left out: LoRAs, the drawn box, the masked
  replace's Describe choice (`replaceDescribe`), and any consent/egress setting.
- Control names are stable, short and lower_snake (e.g. `words`, `service`, `quality`,
  `duration`, `resolution`, `sound`, `who`, `style`, `smooth_factor`, `smooth_kind`,
  `background`, `camera_turn`, `camera_height`, `camera_distance`, `app`).

## Panel rules (WP2)

- Consent once per run for words to an off-box provider (`not at home`), reset on Stop,
  Clear and a provider change. Settings picker for the agent: xAI (default), OpenAI,
  MiniMax, custom.
- Before the first action on a screen that already holds words or inputs, ask: keep or
  clear. Any input `job_id` that GET /api/agent/jobs/{id} answers 404 stops the run with
  "This screen holds a picture the agent may not use. Clear it first."
- Go words: the whole message is one of "go", "make it", "yes, make it" (case and
  trailing punctuation ignored), the loop is idle at Ready, the current route is the
  prepared one, and `readState().ready` is true. A bare "yes" never counts.
- The Ready card is built from readState by code, not by the model.
- Caps: 10 tool rounds per operator message, 3 consecutive tool errors.
- A user-initiated route change pauses the run and aborts the in-flight turn.
- Job watching (jobSubmitted, then poll /api/agent/jobs/{id}): cancelled stops and waits;
  failed reports `{state, code, message}` to the model; completed gives the job id.
- Stop: abort the turn, cancel the run's queued jobs (POST /api/jobs/{id}/cancel).
- The panel is a non-dialog element outside #route-view; toggle in the rail/dock.

## Library by name — addendum

- Server: `GET /api/agent/library?kind&query&limit` → `{items: [{id, kind, name}]}` (kind:
  character | pose | outfit | location | video), read fresh on every call so a rename shows at
  once; `GET /api/agent/library/{id}` → one item. Never a thumbnail, path or address. A library
  picture made from a Private job is left out, and its id answers the same 404 as an unknown id.
- Tools: `list_library(kind?, query?, limit?)`; `pick_input(role, job_id | library_id)`.
- Controllers: `pickInput(role, item)` also takes `{source: 'library', id, kind, name,
  media_type}`. Animate / Edit video take it as the Library tile does (library_asset or
  video_library); Photo edits refuses it (its picture comes from the Gallery).
- Consent wording: "Your words, the names and short previews of your recent non-private jobs,
  and the names of your library items go to <service>. Pictures and clips never do."

## Settings controller ('#settings') — addendum, frozen for the settings work

Settings registers a controller like the screens, with a different shape: it never changes a
setting on the agent's say-so; it PROPOSES, and the panel applies only on the operator's tap
(or a whole-message "apply" at the Apply card). One change per card.

- `ready: Promise<void>`
- `readState(): SettingsState` —
  `{route: '#settings', mode: null, modes: [], sections: [{name, label, kind: 'set'|'open'|'draft',
    draft?: boolean}],
    controls: {[name]: {label, kind: 'choice'|'text'|'number'|'toggle', value, choices?}},
    inputs: {}, missing: [], ready: false, summary: {service: '', engine: '', estimate: ''}}`
  `controls` holds ONLY the allowlist below. Never a key, a key's presence beyond
  'set'/'not set', a URL or host, a folder path, or a spend amount.
  A `draft` section says `draft: true` while a draft of the provider waits for the operator,
  and nothing more: the draft itself, its address and its hosts never come back.
- `propose(name, value): Promise<{ok, error?, proposal?: {name, label, from, to}, state}>` —
  validates against the control's choices; changes NOTHING.
- `apply(name, value): Promise<{ok, error?, state}>` — saves through the same call the
  Settings sheet uses (PATCH /api/preferences or the section's own route) and repaints.
  Only the panel calls it, after the operator's tap.
- `openSection(name): Promise<{ok, error?, state}>` — opens that section's sheet and
  highlights it. It NEVER fills in any field (no key, no URL, no amount).
- `clear()`: closes an open sheet.

ONE allowlist object in settings.js (`AGENT_SETTINGS`) holds the three tiers:
```
set: appearance, theme, picture_defaults, picture_service, picture_quality, picture_size,
     video_defaults, video_service, video_quality, video_duration, video_resolution,
     advisor, advisor_enabled, advisor_provider, advisor_model,
     describe, describe_provider, describe_model,
     queue, queue_limit, thumbnails, express_setup, start_express_setup,
     tutorial, start_tutorial
open: service_keys, cloud_spend, import_hosts, folders, storage
draft: custom_providers
```
- set (proposable): appearance/theme; new-picture defaults; new-video defaults; Advisor
  provider and model; Describe provider and model; queue and waiting; thumbnails; starting
  Express setup or the first-run tutorial (as an action control).
- open (navigate and point only): service keys; Cloud spend; Import hosts;
  Folders; Storage.
  Each cloud service that takes a key is its own open section, `key_<service id>`, titled
  with the service's name; `service_keys` is the Picture service row.
- draft (review and tap): Custom providers. The agent may open that section and draft a
  definition of a provider into its editor; the operator reviews it, tests it and saves it
  by hand. The agent never saves a draft, never tests one, never switches one on, and never
  holds a key: a draft carries no key and no key value, and the key field of the editor stays
  empty for the operator to fill.
  The review the operator reads first is built from the fields of the draft itself, never from
  the words of the agent: the host of the address, the hosts the results come from, the price
  per model, the private-network warning, and "switched off".
  A draft is saved only after a Test that passed with the fields as they are then: an edit
  after that waits for a new Test. The draft is saved with the provider switched off.
  One draft is open at a time.
Anything not listed is absent from `readState` and gets the normal unknown-control or
unknown-section error from `propose`, `apply`, or `openSection`.

Key guard: `KEY_PATTERNS` in studio_mac/api/agent.py is the one source; it is published as
`/api/advisor/options` → `agent.key_patterns`. The panel tests every operator message
against them BEFORE it is shown or kept, and the turn route refuses a user message that
matches (422 key_in_message). A contract test asserts both use the same list.
