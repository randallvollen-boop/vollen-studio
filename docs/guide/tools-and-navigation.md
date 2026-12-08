# Tools and navigation

The studio has four places. **Create**, **Gallery**, **Libraries** and **Tools** are in the dock at the bottom of a phone and in the rail on the left of a desktop. Everything else is one tap away from one of them.

## The four places

| Place | What it is for |
|---|---|
| **Create** | Build a picture from a prompt and a few pieces |
| **Gallery** | Everything the Mac has made, plus uploads |
| **Libraries** | The pictures you keep: characters, poses, outfits, places, expressions, videos, your own LoRAs - and the saved prompts |
| **Tools** | The tools that are none of the above: photo edits, reference card, card builder, describe, cut out, animate, crop and resize, frame from a video, upscale, clean voice |

The app opens on **Create**. The four places keep their place in the dock in the same order everywhere, so that the bottom of the screen always means the same thing.

## The Tools screen

Tools carries the tools that are not one of the other three places. Every tile comes from the app's own registry, so it always shows what this Mac can actually do at this moment.

| Tile | Opens | What it is for |
|---|---|---|
| **Photo edits** | Photo edits | Change a picture |
| **Reference card** | Reference card | New poses of one person |
| **Card builder** | Card builder | Arrange your pictures on a card |
| **Describe a picture** | Describe | Turn a picture into words you can reuse |
| **Cut out** | Cut out | Keep one thing and clear the rest |
| **Animate** | Animate | Turn a picture into a short clip |
| **Crop and resize** | Crop | Cut a picture down on the device |
| **Frame from a video** | Frame | Stop on a frame of a clip and save it as a picture |
| **Upscale picture** | Upscale | Make a picture larger on the device |
| **Clean voice** | Clean voice | Keep the voice of a sound and take the noise away |
| **Add sound** | Add sound | Put a finished sound into a finished clip |

There is no **Create**, **Gallery**, **Libraries** or **Prompts** tile here, and no tiles for what is coming. The **Outfits**, **Poses** and **Locations** tiles are gone too: they were a second way into libraries that the **Libraries** tab holds as cards. A tile that is a second way to a place you can already reach from the dock is a tile that sends you to the wrong place by accident; a tile for something that does not exist yet is a promise the app cannot keep. The old **Hub** address still works: it opens this screen.

**Clean voice** takes a sound or video; for video it pulls the sound off first, then keeps the voice and saves what was removed. Choose **Just the sound** to stop after the soundtrack is made, even when the voice model is not installed. Everything stays on this Mac.

Choose **Words** to have the sound written down instead of cleaned: the Muse service of Meta reads it, so the sound leaves this Mac and you are asked every time. The choice is greyed out without that key, the words are saved as a text file of the job, and Words works on up to 10 minutes of sound.

**Add sound** puts a sound that is already made into a clip that is already made. Pick the clip from the Gallery, pick the sound from the Gallery or upload it, and say where the sound starts and how loud it is. **Replace** takes the sound of the clip away; **Mix own sound** keeps it and lays yours over it. It runs on this Mac. It is not the **Sound** mode of Animate: that one makes a new clip that follows the sound you give it. The clip viewer of the Gallery has **Add sound** as well, for a clip you are looking at.

The **Guide** link at the top opens this guide. Every tool screen has a **How to use this** link that opens the page that belongs to it, so you never have to hunt for the answer while you are in the middle of a job.

Leaving a screen for the guide loses nothing: a draft, a prompt in the box and a render that is running all stay where they were.

## The gear

The gear at the top right of Tools opens **Settings**: what this Mac can do, how much room it has, and which services are connected. Settings is not a place of its own any more - it belongs to Tools - but its address has not changed, so `#settings` still opens it, and the Tools tab stays marked while it is open.

## The banner

A banner appears above the tiles when something needs your attention:

- The Mac is low on free disk. The app needs 8 GiB free before it will start a render.
- The picture service on this Mac is not answering. The banner repeats the reason the app holds.

The banner is information, not a blocker. Everything else on Tools keeps working.

## Why a tile is greyed out

A tile that cannot run right now stays visible and explains itself on the tile itself. The reason is one of these:

| Reason | What it means |
|---|---|
| The picture service on this Mac is not answering. | ComfyUI is not up, or it did not answer |
| No service on this Mac can do this right now. | The service exists but is off, or its key is missing |
| Unavailable for now. | The tool is off; the screen it opens says why |
| This Mac has no description key. | The Describe service needs a key in the keychain |
| Disabled or key missing | An off-box service needs both a key and a switch |

Tapping a greyed-out tile does not open it: a short message says why it is off and what turns it on.

**Animate** is a tile like the others: it turns a picture into a short clip, and it is greyed out when no service on this Mac can make one. It is written out in [Animation](animation.md).

## The Libraries cards

The Libraries tab opens with one card for each library, with the number of things it holds and a few of its newest pictures. Tap a card to open that library, and the arrow at the top of a library takes you back to the cards.

There is one more card: **Prompts**. It says how many prompts are saved and shows the newest pictures that stand for them. A tap opens the prompt library, which is written out in [Prompts](prompts.md).

The prompts are also where you have always reached them from: in Quick Create, the first step holds your prompt starters, and **Browse prompts** opens the same shelf without leaving the screen.

## The old addresses

The addresses of the screens have not changed, so an old bookmark still opens what it opened before. Two things are worth knowing:

- `#hub` opens **Tools**. The Hub was the directory of every tool; Tools is the directory of the tools that are not one of the other three places.
- `#libraries?tab=pose` still opens one library at once, and `#libraries?tab=pose&view=words` still opens the poses in words.

## The queue

The queue is not a place of its own. It is the small button under the title of whatever screen is open, and it is there when something is being made or when something waits. It opens a list of the running and the waiting jobs, and a job in the list opens its details. It is written out under *The Mac is busy* in [Troubleshooting](troubleshooting.md).

## Settings

Settings is a short list: four groups of summary rows. Each row says what it is and what it is now, and a tap opens the panel that changes it:

| Group | What it holds |
|---|---|
| **Everyday** | **New-picture defaults**, **New-video defaults**, **Appearance**, **Advisor**, **Describe**, **Express setup** and **First-run tutorial** |
| **Connections** | One row per service: the name and whether it is ready. A tap opens the address, the model, the key and the test |
| **Storage** | What is used and the export |
| **Advanced** | The queue, the cloud spend, the folders, the import hosts, the models, the thumbnails, the error log, the settings file and **Delete everything** |

The screen itself is written out in [Settings](settings.md).

A change is saved the moment you turn it, and the line under the title says *Saved*.

The **Delete everything** row sits at the bottom of **Advanced**: it asks you to type `DELETE` before it removes anything, and it says what would go first.

## A good first loop

1. **Create**: write a prompt and tap **Make picture**.
2. **Gallery**: open the result, tap **Picture details**, and copy the seed.
3. **Libraries**: open the **Prompts** card, and save the prompt text you liked.
4. **Create**: paste the prompt, paste the seed, and change one word.

Now you can repeat a good result without hunting for it.
