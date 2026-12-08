# Vollen Studio user guide

Vollen Studio is a picture studio that runs on one Mac. It makes pictures with the Mac's own ComfyUI, keeps its gallery, libraries and saved prompts in its own folder, and serves them to your phone over Tailscale. Nothing goes to the public internet unless you turn on a service that needs it.

The studio is **pictures first**. Animation is here too: the **Animate** tool turns one of your pictures into a short clip, with a service you turn on yourself.

## The five minute start

1. Open the studio on your phone: `https://<mac-name>.<tailnet>.ts.net:8190/`. You land on **Create**. On a Mac that has never been set up, the **Express setup** opens first: five short steps that show you what this Mac can do.
2. The first step holds your prompt starters, and the prompt box sits just below it.
3. Type what you want. For example: `A ceramic mug on a plain wooden table, soft studio lighting and a clean background.`
4. Tap **Make picture**. The picture takes about 4 minutes on the Mac.
5. When it is ready it appears under **Results this session**, and in the **Gallery**.

That is a working picture. Everything else in this guide is refinement.

## What this Mac can do today

| Job | Where it runs | Time |
|---|---|---|
| Turbo picture from words | This Mac | about 4 min |
| Edit with one picture | This Mac | about 5 min |
| Edit with three pictures | This Mac | about 12 min |
| Edit without the speed LoRA | This Mac | about 14 min |
| Standard picture, 25 steps | This Mac | about 15 min |
| Describe a picture | chosen cloud vision model (needs its key) | under two minutes |
| Better prompt words (the Advisor) | chosen cloud vision model (needs its key) | under a minute |
| Reference card | This Mac | about 5 min per pose |
| Pose picture (a mannequin in the pose of a picture) | This Mac | about 5 min |
| Picture with one of your own LoRAs | This Mac | the same as the picture without it |
| Upscale | This Mac (ComfyUI, 2x or 4x) or this browser (2x) | depends on the picture size |
| Animation (a clip of a picture) | Grok Imagine Video (needs a key) | a few seconds of clip, at the provider's pace |

The times of the local jobs are not written in a book. The studio learns them from the renders this Mac has finished, and every screen shows the estimate it has worked out for the job in hand.

The Mac makes one picture at a time. The next request is not refused: it waits its turn in a queue of up to 12 waiting pictures, and the header of every screen says what is running and what waits.

## Also in the studio

- **Recipes**: lay several steps or shots out as cards and run them in order; see [Gallery and recipes](gallery-and-recipes.md).
- **A toy's night adventure**: a recipe that moves a toy between photos of a few spots and joins the legs into one short movie.
- **The Agent**: a helper in plain words that fills in the screens and drafts recipes; it never makes anything without the studio's own Make, and see [Agent API](agent-api.md) for the HTTP side.
- **Upscale (Real-ESRGAN)**: make a picture or a clip bigger, 2x or 4x, free, on your own ComfyUI; see [Photo tools](photo-tools.md) and [Animation](animation.md).
- **Clip tools on your computer**: join clips, trim, add sound, clean a voice and grab a frame, with no key and no cost; see [Animation](animation.md).

## The pages

| Page | What it covers |
|---|---|
| [Getting started](getting-started.md) | Open it on your phone, find the address, start and stop the app, the Express setup walkthrough and the first-run tutorial |
| [Tools and navigation](tools-and-navigation.md) | The four places, the tiles of Tools, and why a tile may be greyed out |
| [Settings](settings.md) | The four groups of summary rows, the defaults, the Advisor and Describe, the pictures an edit may carry, the pose pictures, how a pose picture is made |
| [Choose your model](choose-your-model.md) | Which model files fit your machine, where they go, how to check them, and how to set the profile |
| [Quick Create](quick-create.md) | Engines, sizes, seeds, the speed LoRA, the picture options |
| [Libraries, outfits and poses](libraries-outfits-poses.md) | Character, Pose, Outfit and Location pictures, making a pose picture, the expression library, the poses in words, the reference videos, your own LoRAs, and how they combine |
| [Reference cards](reference-cards.md) | One person in several poses, a card made from pose pictures, a character sheet made in one picture, cutting a card back into poses, the shipped prompts, and the card builder |
| [Gallery and recipes](gallery-and-recipes.md) | The viewer, picture details, reuse, favourites, export and deletion |
| [Photo tools](photo-tools.md) | Crop, Frame from a video, the six photo edits, Describe, Upscale |
| [Prompts](prompts.md) | The prompt library, the pictures that stand for the prompts, and importing prompts from a web page |
| [Prompt guide](prompt-guide.md) | The anatomy of a still prompt and a motion prompt, with examples |
| [Animation](animation.md) | The Animate tool: a picture becomes a clip, what it costs, and how to write a motion prompt |
| [Title card](title-card.md) | The Title card tool: a card written by the chat service, the shape of it, and the clip it becomes |
| [Connectors and keys](connectors-and-keys.md) | Adding a key, turning a service on, what leaves the Mac |
| [Use a ComfyUI on another machine](use-a-comfyui-on-another-machine.md) | A picture service on another machine of your own: the addresses that are allowed, the token, and what to try at home |
| [Agent API](agent-api.md) | The local HTTP API for Claude Code and other agents |
| [MCP server](mcp.md) | The same API for agents that speak MCP: Claude Code, Codex and the rest |
| [Troubleshooting](troubleshooting.md) | The failures you are most likely to meet |
| [Windows](windows.md) | The same studio on a Windows computer: what it needs, how it is started, the phone |
| [Creating responsibly](creating-responsibly.md) | Consent, rights to reference pictures, brands and IP |

Every tool screen carries a **How to use this** link that opens the page of this guide that belongs to it.

This guide is for the person using the studio.
## A first project, end to end

1. Make a **Character** picture in Quick Create and save it to the Character library from the Gallery.
2. Make a **Pose** picture and save it to the Pose library.
3. Open **Libraries**, pick the character, pick the pose, and send both to Quick Create.
4. The prompt fills in with sentences that use each picture. Add your own words on top.
5. Tap **Make picture**. The result keeps the person and the pose.
6. Open the picture, tap **Picture details**, and copy the seed. Next time, paste that seed and change one word: the framing stays close and the detail shifts.

That is how the whole studio fits together: make pieces, keep them, recombine them.

## Support Vollen Studio

Vollen Studio is free for personal use, and support is what keeps it going.

- [Ko-fi](https://ko-fi.com/randallvollen)
- [PayPal](https://www.paypal.me/rlvollen)
