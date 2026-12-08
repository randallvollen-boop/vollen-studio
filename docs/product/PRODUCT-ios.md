# Product

<!-- impeccable:product-schema 1 -->

Draft, 2026-12-01: the iPhone carve-off "Vollen Christmas Helper". The Mac app's
brief is studio_mac/PRODUCT.md and is unchanged by this file. The launch sheet with
mockups is https://claude.ai/artifact/QRK7oLYXsFc9kqDqJqT8i8 (part two).

## Platform

ios

## Users

- **Parents:** they make holiday pictures and short clips for their children on their
  own iPhone, usually in the evening after the kids are asleep. They are not technical,
  have never heard of ComfyUI or models, and have a few minutes, not an afternoon.
- They pay for Grok or ChatGPT already and are willing to paste the key that comes with
  that subscription, once, if a two-minute guide shows them where it is.

## Product Purpose

Turn a family's own photos into Christmas magic: a holiday card from a photo (snow, a
Santa hat, by the tree, a Christmas card) and "the elf's night adventure", where the
family's toy travels between photos of a few spots in the house. With Grok it becomes
a short movie with a magical Christmas soundtrack; with ChatGPT it becomes a "caught in
the act" photo story. Success means a parent gets a result worth showing their child
in the morning on the first try.

## Positioning

The app runs on the parent's phone and talks only to the service they chose, with their
own key. There is no Vollen server, no account with Vollen and no tracking. The service
bills the parent directly, and the app says the price before every Make. Christmas is
the first theme; later updates change the theme, so the bundle id and internal name are
neutral and the theme is content, not the app's identity.

## Operating Context

- Calls go from the phone to api.x.ai, api.openai.com and vidgen.x.ai over native
  networking. Keys live in the iPhone Keychain.
- Pictures take seconds. A Grok clip takes about a minute per 5-second leg; a 4-stop
  adventure is three legs, joined on the phone. Jobs must survive the app going to the
  background.
- Results save to Photos and share through the iPhone share sheet.
- A native SwiftUI app in its own repository. It reuses what Vollen Studio knows (request
  shapes, card words, prices, consent wording, refusal codes), not Studio's server or web
  screens. Build plan: https://claude.ai/artifact/8L2mn6UqVqbCVCjwGBa2Pw

## Capabilities and Constraints

- Grok: pictures, picture edits (up to 3 photos), photo to clip, first and last frame
  clips. ChatGPT: pictures and picture edits only, no clips.
- Fixed holiday cards with words written by us; no free typing in the first release.
- Sound: chosen before Make. "Magical Christmas" is the default unless the parent picks
  "No sound". It is Grok's own soundtrack, asked for in each leg's words; there is no
  bundled or licensed music in v1. Grok's sound is quiet (about -45 dB) and comes in one
  piece per leg, so the phone evens it to about -16 LUFS and fades at each join.
- ChatGPT redraws the scene slightly on edits; its adventure is a photo story, not a
  pixel-matched sequence.
- Apple requires our own objectionable-content check before anything is sent, plus Report
  and Block on results, consent before photos go to a third-party AI, accurate privacy
  labels and a working demo key for review. Studio has no content check today; this app
  needs one.
- Never use the name "Elf on the Shelf" (a registered trademark) or its elf's look. The
  toy in the photos is the family's own.

## Brand Commitments

- Name: "Vollen Christmas Helper". Vollen and the V mark are trademarks of Randall Vollen.
- Icon: a Christmas version of the V (candidates: Santa hat, snowfall, string lights,
  bauble; the operator picks). App Store icon 1024x1024 with no transparency.
- Colour: Studio's deep teal (#2F6F6B) on its dark ground (#0E1113), warmed by the theme's
  reds and golds in content, not in the controls.
- Voice: warm, short, plain. Talk to a parent, not to a technician: "Take a photo, then
  pick a card." Never name models; name the service only where the parent must choose it
  ("Uses your Grok key").
- Cost and destination are always said before Make.

## Evidence on Hand

- 2026-12-01 test batch on four generated elf stills: the Grok movie kept the elf and the
  room consistent; ChatGPT's action shots were charming but redrawn; Grok's sound was
  present but quiet; the Grok snow card put snow inside the room until the words said
  "outside the window". About $1.50 for the batch.
- No users, reviews or sales exist. Do not invent any.

## Product Principles

1. One photo, one tap, one result worth showing a child.
2. Say which service runs it and what it costs before it runs.
3. Nothing leaves the phone except to the service the parent chose.
4. Safe by construction: our words on every card, our check before sending, Report on
   every result.
5. The theme is content; the app outlives Christmas.
