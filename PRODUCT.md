# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Two primary audiences, weighted equally:

- **The operator:** runs Vollen Studio on their own Mac and uses it daily
  to make and change pictures and clips.
- **Public users:** people who install the public noncommercial release (the planned
  `vollen-studio` repository) on their own Apple Silicon Mac. They arrive without the
  operator's history, so the studio must explain itself.

Both use it on the Mac's desktop browser and on a phone over Tailscale. Neither device is
secondary.

## Product Purpose

A private picture studio that runs on one Mac. It makes pictures (and, through services
the user turns on, clips and sound) with the Mac's own ComfyUI. It keeps the gallery,
libraries, saved prompts and settings in its own data folder, and serves the interface to
the user's own devices. Success means that someone with no ComfyUI knowledge gets a good
picture quickly and can keep refining it: "That is a working picture. Everything else is
refinement." (docs/guide/index.md).

## Positioning

The studio and everything it keeps live on the user's own Mac. Cloud and paid services are
optional connectors the user turns on with their own keys. Free local paths are the
default, and anything that leaves the Mac or costs money is said up front.

## Operating Context

- Local jobs are slow and serial: about 4 minutes for a Turbo picture, up to about 15 for a
  standard one, one picture at a time, with a queue of up to 12. Screens show learned time
  estimates and what is running or waiting.
- Phone access is through Tailscale Serve (https). The app binds 127.0.0.1:8189.
- Main areas: Create, Gallery, Libraries, Tools, and an Agent panel. Tools are grouped as
  Pictures, Video, People and cards, and Sound, and each tool has a Help page
  (docs/guide/*.md).
- Optional services (MiniMax, Grok, Gemini, Muse, Venice, Seedance and others) need the
  user's own keys, stored in the macOS keychain.

## Capabilities and Constraints

- The Agent panel runs on a chosen chat service (currently MiniMax M3). It fills screens and
  proposes settings changes.
- Private pictures: a job tagged Private, and everything made from it, stays Private.
- Upscale: in the browser today (WebSR 2x). A local ComfyUI Real-ESRGAN path at 2x and 4x
  is being added.
- Future direction (the operator, 2026-11-30): a hosted cloud platform version is planned. Its Tools
  entry is to be "Ask first": a "What do you want to make or change?" box with starters that hands
  off to the Agent, above a quiet tool index (prototype: docs/design/tools-B.html; A is docs/design/tools-A.html;
  both shown at https://claude.ai/artifact/LDjfp9qGwZj7JjtPvKAa7Y). The local Mac build uses
  "Your work first" (direction A) for Tools.
- Undecided: the model the public build recommends by default (see
  docs/plans/2026-11-22-studio-mac-public-repo.md).

## Brand Commitments

- The name "Vollen Studio", "powered by Vollen Data". Both are trademarks of Randall Vollen.
  Keep the V mark and the lockup (web/img/brand/). The redesign works around them.
- Voice: plain English. Short plain sentences, no jargon ("Make a picture larger on this
  device"). User-facing text avoids model and engine names unless the user needs them to
  choose.
- "We make it easy": the user never has to understand ComfyUI, models or nodes to get a
  result. The easy path is the default, and depth is available without being required.
- Private, local-first: free local options come first, and anything that sends data off the
  Mac or costs money is labelled before it runs.

## Evidence on Hand

- User guide: docs/guide/ (getting started, photo tools, animation, settings and more).
- Brand assets: studio_mac/web/img/brand/ (mark, lockups, favicon).
- Measured local job times on the operator's Mac: docs/guide/index.md table.
- No testimonials, user counts, reviews or press exist. Do not invent any.

## Product Principles

1. Easy by default: one obvious next step on every screen. Options come second.
2. Say where it runs and what it costs before it runs.
3. The Mac and the phone are both first-class.
4. A first-time public user must succeed without the operator's knowledge.
5. Plain words over technical ones.
