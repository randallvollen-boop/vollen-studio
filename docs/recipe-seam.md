# Recipe seam (frozen for Recipe WP4 and WP5)

The Recipe screen (web/recipe.js, route `#recipe`, WP5) holds a recipe: an ordered list of
typed cards. Picture cards are edited in Create (`#create`), Clip cards in Animate (`#animate`
for t2v, i2v, first_last, refs) or Edit video (`#edit-video` for the other clip modes)
(WP4). Frame, Save and Join cards are edited inline on their card and never open a screen.
The server half is done: `studio_mac/api/recipes.py`, `studio_mac/recipe_driver.py`, models
`RecipeCard` / `RecipeInput` in `studio_mac/models.py`.

## A card (as GET /api/recipes/{id} returns it)

```
{card_id, type: 'picture'|'save'|'clip'|'frame'|'join', title,
 request: {...},            // the screen's /api/jobs body WITHOUT inputs, references, offbox_consent
 inputs: [RecipeInput],     // ONE ordered list, compose order
 library_kind, library_name,   // save only
 at_seconds,                   // frame only: null = last frame
 status: 'waiting'|'making'|'done'|'failed', job_id, output, error, started_at}   // server-owned
RecipeInput = {role, from_card} | {role, source, id, artifact_id?, ordinal?}
              + optional slot (UI hint: character|pose|outfit|location|source|extra|<animate slot role>)
              + optional label (short name for a fixed input)
```

The recipe document also has `revision`, `paused_after_restart`, and GET adds `running`.

## Opening a card in its screen (WP5 -> WP4)

The Recipe screen calls
`StudioMac.state.setHandoff({intent: 'recipe-card', recipeId, recipeName, cardId, cardNumber, card})`
then `StudioMac.router.go(route)`. The screen takes the handoff on mount (the way it takes its
other handoffs) and enters **recipe-edit mode**:

- A bar at the top: "Card N of <recipe name>" with **Save card** (primary) and **Cancel**.
  The screen's own Make button is hidden while in this mode. Nothing is ever submitted.
- `loadCard(card)` fills the screen from `card.request` + `card.inputs`:
  - Animate / Edit video: mode = request.capability; service (connector_id), quality
    (engine_id), duration (video_duration_s), resolution (video_resolution), sound, voices,
    words (prompt), who (replace_who) and the other request fields the screen owns; picks
    from fixed inputs into the slot named by `role` (library_asset / video_library /
    job_artifact / upload, with the preview URL the screen already uses for that source).
  - Create: words, service, engine, size, seed, LoRAs, word_pose, characters (asset ids and
    expressions from request.characters); each library_asset input goes into the slot its
    `slot` hint names (character / pose / outfit / location), a job_artifact with slot
    `source` becomes the starting picture, anything else becomes an extra reference picture.
  - A `from_card` input becomes a **placeholder chip** in its slot (or, in Create, among the
    extra reference pictures, keeping its position): "From card N · <title>". It can be
    removed like a pick. It is never a real pick and never reaches /api/jobs.
- **Save card** calls `exportCard()` and hands back:
  `setHandoff({intent: 'recipe-card-saved', recipeId, cardId, card: {request, inputs}})`,
  then `router.go('#recipe')`.
  - `request` is built by the SAME function the screen's Make uses (factor the body out of
    makeVideo / generatePicture into one builder), minus `inputs`, `references` and
    `offbox_consent`.
  - `inputs` is the ordered typed list: fixed picks as RecipeInput with `slot` and `label`,
    placeholders as `{role, from_card, slot}` at their position. Create converts its
    references to typed inputs here: every picture becomes `{role: 'reference_image',
    source: 'library_asset' | 'job_artifact', id, slot, label}` in referencesFor() order,
    and `request.characters` stays as the screen builds it.
- **Cancel**: `setHandoff({intent: 'recipe-open', recipeId})`, `router.go('#recipe')`.
- Leaving the screen any other way drops recipe-edit mode; the next normal visit is the
  normal screen with its own draft untouched (recipe-edit mode never writes the screen's
  draft).

## The Recipe screen on return (WP5)

On mount, `takeHandoff()`: `recipe-card-saved` replaces that card's definition (request,
inputs; title unchanged) and PUTs the recipe with its revision; `recipe-open` opens that
recipe. A 409 revision conflict reloads the recipe and says "This recipe changed; open the
card again."

## Server routes WP5 uses

`GET/POST /api/recipes`, `GET/PUT/DELETE /api/recipes/{id}`, `POST /api/recipes/{id}/run`
`{from_card_id?, consent}` (409 `recipe_needs_consent`: show the message in a confirm sheet,
then run again with consent true), `POST /api/recipes/{id}/stop`.
