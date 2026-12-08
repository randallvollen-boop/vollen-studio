# Photo tools

Six tools that work on the pictures and clips you already have: Crop, Frame from a video, Photo edits, Describe, Cut out and Upscale.

## Crop and resize

Crop happens in the browser. The picture never leaves the Mac until you save the result.

1. Tap **Choose a picture** to pick one from the gallery, or **Upload** to crop a picture from your device. Only the cropped result is saved to the gallery.
2. Drag any corner handle. The opposite corner stays put, so the frame grows from the corner you grabbed.
3. The area outside the frame is dimmed and the frame is outlined, so you can see exactly what you will keep.
4. Pick a size under **Longest edge**: **Original size**, or a longest side of **1600 px**, **1200 px**, **800 px** or **400 px**.
5. Tap **Save to Gallery**.

After a picture is chosen the screen says: *Drag the corners to choose what to keep. Saving adds a new picture to the Gallery; the original stays.*

The line under the size chips tells you what the saved picture will be, for example *Result: 1024 × 768 pixels*.

**Reset crop** puts the frame back to the whole picture.

With a keyboard, the arrow keys move the focused corner by one pixel and Shift plus an arrow moves it by ten.

A good crop for a lookbook: leave the head room in, take the empty floor out, and set the longest side to 1600.

## Frame from a video

Frame keeps one frame of a clip as a picture. The clip never leaves the Mac: the frame is drawn in the browser, and only the picture is saved.

1. Tap **Gallery** to pick a clip you made, **Library** to pick one of the Videos library, or **Upload** to choose a clip from your device. An uploaded clip is read where it is - nothing is sent anywhere.
2. The clip appears under the header. The slider moves it in big jumps; the buttons under it move it in small ones: **−1 s**, **−1 frame**, **+1 frame**, **+1 s**, **First** and **Last**.
3. The line under the clip says where you are, for example *12.345 s · frame 370*.
4. Tap **Save this frame**.

With a keyboard, the left and right arrow keys move one frame, and shift plus an arrow moves one second.

The picture is as big as the clip: a 1920 × 1080 clip gives a 1920 × 1080 picture. Saving adds a new picture to the Gallery; the clip stays as it was.

A clip that comes from another site cannot be read here, and the screen says so: save it to Videos first, then take the frame again.

## The seven photo edits

Pick the picture first (**Choose** from the gallery, or **Upload**), then pick the edit.

| Edit | Choices | What it changes |
|---|---|---|
| **Change the style** | Looks, Artists, or your own style | The whole style |
| **Change expression** | Your own expressions, or your own words | The face only |
| **Describe a change** | Your own words, up to 6000 characters | Whatever you describe |
| **Redo a box** | A box you draw, what goes in it, and an optional picture to copy from | Only the box |
| **Hair colour** | black, dark brown, blonde, copper red, silver grey, pastel pink, or your own | The colour only |
| **Remove an object** | What to remove, up to 80 characters | One thing, and the gap behind it |
| **Restore old photo** | Restore, or Restore and colourise | Scratches, dust, creases, noise, soft detail |

Each edit keeps everything else: the same person, the same clothes, the same pose, the same lighting, the same background and the same framing.

The service that runs the edit is picked under **Run on** in the picture options, behind the gear. When there is only one service that can do it, the group is not shown: one destination is not a choice, and the summary at the bottom says where the edit goes.

The picture, the edit, the prompt and **Make the edit** are what the screen is about. Everything else is behind the gear (**Picture options**) at the top right: where the edit runs, the engine, the size, the speed LoRA, your own LoRA, the picture limit and the time the edit takes.

**Engine** picks the model that draws the edit:

| Engine | What it is |
|---|---|
| **Edit** | Qwen-Image 2.1, the model this Mac has always run. The default. |
| **Klein** | FLUX.2 Klein 4B: a smaller, distilled model that runs in **four steps** and is quicker. It is marked *Download the FLUX.2 Klein files in Settings* until its files are on the picture service, and *FLUX.2 Klein is not set up on this Mac* when the graph that draws with them is not here. |
| **Krea** | Krea 2: the model's reference build, in a form this studio can run. It is marked *Download the Krea 2 files in Settings* until its four files are on the picture service, and *Krea 2 is not set up on this Mac* when the graph that draws with them is not here. |

The model families, the files they need and the ones that are missing are written out in [Connectors and keys](connectors-and-keys.md).

Both take the same picture and the same instructions. A Klein edit works by **reference latents**: every picture is read, turned into a latent of its own, and hung on the picture the model draws - once on each side of the guidance. The first picture sets the size, and the others are added to it. A Krea edit works the same way: every picture rides the model as an in-context reference, and the first one becomes a latent of its own.

An engine that cannot run here is never used: the chip is greyed out, and if the engine a draft names is not available, another one takes its place and one line says so - *Klein is not available here; using Edit.* The **Edit** engine is greyed out the same way when the Qwen files are not on this Mac, with the reason *Download the Qwen-Image 2.1 files in Settings*.

Under the engine the screen says how many pictures that engine may carry on this Mac: *Up to 3 pictures with Edit: remove one to add another.* The limit itself - what the model can take and what this Mac will do - is written out in [Settings](settings.md). A photo edit carries the one picture it starts from, so the limit only matters when more pictures are added to it.

**Shrink pose pictures** is a setting of this Mac, and it is written out in [Settings](settings.md): a pose picture only lends a body position, so it is read small, and the switch turns that off on a Mac with memory to spare. It shows up where pose pictures are picked - in Quick Create and in the reference cards - and not in the photo edits, which carry the picture they start from.

The line under the choices says how long the edit takes on this Mac, worked out from the edits this Mac has finished. **Speed LoRA** turns the fast schedule on or off, and with it off an edit takes about 14 minutes. Klein and Krea have no speed LoRA, so the line stays away when they are the engine.

To turn the speed LoRA off in **Photo edits** or **Create**, open **Picture options** (the gear), expand **More**, and choose **Speed LoRA > Off**. This choice is only shown for engines that offer both On and Off.

**LoRA** picks your own LoRAs: the chips are the ones that belong to the model the engine draws with, and tapping one turns it on and off again. Up to four of them ride the edit at the same time. Every LoRA that is on gets a row of its own under the chips: its name, a **-** button, the strength, and a **+** button. The strength says how hard the LoRA pushes, from 0 to 2 in steps of 0.05, and it starts at the strength you saved for that LoRA in the library. A LoRA of the other model is put back when you change the engine, and one line says so. The trigger words of a LoRA, the file itself and where it is kept are described in [Libraries, outfits and poses](libraries-outfits-poses.md).

**Size** says how big the edited picture comes out.

The first choice is **Match first picture**. That is what an edit does out of the box: the picture keeps the size of the picture it starts from, and the model works at its own resolution.

Choosing a shape and a size instead gives the edit a size of its own:

| Shape | Small | Standard | Large |
|---|---|---|---|
| **Square** | 512 × 512 | 1024 × 1024 | 1440 × 1440 |
| **Portrait** | 448 × 576 | 832 × 1216 | 1152 × 1536 |
| **Landscape** | 576 × 448 | 1216 × 832 | 1536 × 1152 |
| **Wide** | 640 × 352 | 1280 × 720 | 1664 × 928 |

**Custom** shows a width and a height of your own. Both move in steps of 32 pixels and stay between 256 and 2048.

A size marked *not tested here* has never been made on this Mac. The edit is still made: it says so because the size may take longer than the time above, and the result may look different from the usual ones. A picture of more than 2 megapixels carries a warning for the same reason.

Tap **Make the edit**. The status line says how long it has been going on and how much is left of it, and there is a **Cancel** button while it runs. If the Mac stops answering, the screen says *Connection lost. Your Mac may still be working.* and offers **Check again**. The edit is remembered, so leaving the screen and coming back finds it again.

The result appears as a before and after pair, with **Open Gallery** and **Try again**.

The free-text edit is the most flexible one. For example: `make it night time, and add a red scarf`.

### Redo a box

Drag on the picture to draw a box, then say what goes in it. Add a second picture under **Copy from** to put a person, object or outfit from it in the box. Only the box is redrawn: the box and a little room around it go to Qwen-Image 2.1 Edit on this Mac, and the result is blended back with a soft edge, so the rest of the picture stays exactly as it was. A redrawn box can leave a faint double edge where a thin line crosses its border; draw the box a little wider than the thing to change.

### Fix a spot

Open **Gallery > viewer > ⋯ > Fix a spot**, or choose **Fix a spot** from **Create** results or **Job details**. It opens the picture in **Photo edits > Redo a box**: draw the area you want to fix and say what goes there. Only that area is redrawn, not the whole picture.

### Change the style

The style edit has two groups of chips and one box of your own.

**Looks**: cartoon, anime, 3D animated film, comic book, watercolour painting, oil painting, pencil sketch, pixel art, claymation, storybook illustration.

**Artists**: Picasso, Van Gogh, Monet, Rembrandt, Klimt, Hokusai, Warhol, Dalí, Frida Kahlo, Edward Hopper, Mucha, Lichtenstein.

An artist chip carries its own description into the prompt, so the chip shows only the name. Picasso, for example, brings *Pablo Picasso's cubist style: fragmented geometric planes, bold outlines, several viewpoints at once, muted earthy and blue tones*.

**Other style** is a box of your own, up to 80 characters. When it is filled it takes the place of the chips.

The prompt it builds is `Redraw this photo in a cartoon style.` and then the line that keeps everything else the same: `Keep the same people, faces, poses and composition.`

### Change expression

The chips of this edit are the expressions of your own list: the one in Libraries, on the **Expressions** tab. The chip shows the name; the words behind it go into the prompt. So the chip **Smile** brings *a warm, natural smile showing a little of the teeth* into the prompt.

**Other expression** is a box of your own, up to 80 characters. When it is filled it takes the place of the chips.

If the Mac has not read your list yet, the six expressions the studio ships with are shown instead: smiling, laughing, serious, surprised, sad and winking.

### The "and…" line

Four of the six edits have an **and…** box under the choices: **Change the style**, **Change expression**, **Hair colour** and **Restore old photo**. **Describe a change** and **Remove an object** do not, because they are already your own words.

The box is optional and holds up to 300 characters. What is in it is added to the prompt as `Also: ...`, and the line that keeps everything else the same then ends with `, apart from the changes above` so that the two do not contradict each other.

### Edit prompt

Under the choices there is a folded box, **Edit prompt**. It holds the prompt the edit will send, exactly as it will be sent.

Type in it and your words are the prompt. A small **Reset prompt** button appears beside the box, and it puts the built prompt back.

Choosing another chip, or typing in the **and…** box, rebuilds the prompt, but only while you have not edited it yourself.

Two examples:

**A style change with something extra.** The chip is Picasso, and the **and…** box says *give her blue hair and add falling snow*. The prompt is:

`Redraw this photo in Pablo Picasso's cubist style: fragmented geometric planes, bold outlines, several viewpoints at once, muted earthy and blue tones. Also: give her blue hair and add falling snow. Keep the same people, faces, poses and composition, apart from the changes above.`

**An expression change.** The chip is laughing, and the **and…** box says *give her a bouquet of tulips*. The prompt is:

`Change only the facial expression of the person so their expression is laughing, looking natural. Also: give her a bouquet of tulips. Keep the same person, face shape, hair, clothing, pose, lighting, background and framing, apart from the changes above.`

### Improve the prompt with the Advisor

Under **Edit prompt** there is an **Improve** button, beside **Reset prompt**. It works like the one in Quick Create: the same question before the send, the same sheet with the marked words, the same **Apply**, **Copy** and **Close**, and an **Undo** after applying.

The Advisor writes an edit instruction here, not a new scene: it says what to change and what to keep. For the style edit it keeps the style phrase and the line that says to keep the same people.

How much goes with the words is the level you chose in Settings: **Structure** sends your words and picture numbers, **Details** adds the names and choices, and **Pictures** adds small copies of the attached pictures. The button is not there when the Advisor is off.

## Describe a picture

Describe turns a picture into words you can reuse. It is the quickest way to write the prompt for a picture you already like.

The screen starts with one line: *Choose a Gallery picture to turn it into a reusable prompt.*

1. Tap **Choose a picture**.
2. Tap **Describe picture**.
3. Read the result, and tap **Copy description** to take it with you.

**Copy description** only appears once there is a description to copy.

After a description there are two more ways to use it:

| Action | What it does |
|---|---|
| **Use** | Puts the description in the Quick Create prompt box, as your own words |
| **Save as prompt** | Stores it in the prompt library, named after its first forty characters |

The description is written for reuse as an image prompt, so it lands in the right shape.

The line under **Describe picture** names the engine, for example *Describe with Venice · Qwen 3.8 Flash*. The gear at the top right changes it: pick a service that has a key saved, then its model when it has more than one. It is the same choice as Settings → **Describe**.

This one runs off the Mac, on the cloud vision model chosen under Settings → **Describe**, so a confirmation sheet appears before the picture is sent. It names the service, the privacy class and the cost. Describe is ready only when the chosen provider's key is saved.

## Cut out

Cut out keeps the thing you name and makes everything around it transparent.

1. Pick one Gallery picture, or upload one.
2. In **What to cut out**, write a short phrase such as *the person* or *the red cup*.
3. Tap **Run**.

The result shows two pictures: the transparent cut-out and its black-and-white mask. Both are saved in the Gallery. You can also open a picture in the Gallery, tap the **…** menu and choose **Cut out** to start with that picture already selected.

Cut out sends the picture and phrase to Muse (Meta), where SAM 3.1 finds the matching object. The confirmation sheet appears before anything is sent. One run costs $0.0025. The tool is greyed out with *Needs a Muse (Meta) key* until that key is saved. If the phrase does not match anything, the screen says *Nothing matching that was found.*

## Upscale

**Upscale** makes a picture larger. Both ways are free, and nothing is sent to a paid service. Pick one under **Run on**.

When you pick a picture, it shows at once with its size and the size it will have, such as *1024 × 1536 → 4096 × 6144*.

**In this browser** uses WebSR and makes the picture exactly 2x larger. Choose **Balanced** for a faster result or **Best** for a sharper one. It needs Chrome or Safari 26 with WebGPU, and the tab must stay open while it works. The long side of the result can be at most 4096 pixels, so choose a smaller original when a 2x result would be larger. When it is done, compare before and after, then press **Save to Gallery**. Use **Stop** to cancel.

**This Mac** uses Real-ESRGAN in ComfyUI. It appears as a chip when ComfyUI has the upscaler. Choose **2x** or **4x**. It keeps working if you close the tab, and the finished picture goes straight to the Gallery, linked to the picture it came from. It only refuses a result whose long side would be over 16384 pixels, or that would be over 268 megapixels. When the job ends, the picture Studio sent to ComfyUI is deleted from ComfyUI's input folder on this Mac.

A scale is offered only when its file, `RealESRGAN_x2plus.pth` or `RealESRGAN_x4plus.pth`, is in ComfyUI's `models/upscale_models` folder.

Use **This Mac** when you want 4x, a big result, or to leave the page. Use **In this browser** for a quick 2x on a small picture. If your browser cannot upscale, because it has no WebGPU, **This Mac** is picked for you.
