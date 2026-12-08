# Libraries, outfits, poses and places

Libraries holds the pieces you reuse: the people, the poses, the clothes, the places, the clips of a movement, your own expressions, your own poses in words and your own LoRAs.

Libraries opens on a card for each library. Every card says what that library holds - *12 pictures*, *14 expressions*, *3 LoRAs* - and shows up to three of its newest pictures. The Poses card counts the poses in words as well: *8 pictures, 12 words*. Tap a card to open that library.

| Card | What goes in it |
|---|---|
| **Characters** | A person you want to keep the same |
| **Poses** | A pose you want to copy, in a picture or in words |
| **Outfits** | A piece of clothing or a full outfit |
| **Locations** | A place or a background you want to reuse |
| **Expressions** | The words of the faces you use again |
| **Videos** | Short clips of a movement you want to copy |
| **LoRAs** | Your own LoRA files, kept for this Mac |
| **Prompts** | Your saved prompt starters. It is not a library of pictures, but it is kept the same way, and a tap opens the prompt shelf |

The cards are two across on a phone and three or four on a wider screen. Inside a library, an arrow at the top says **Libraries**: tap it and the cards come back. The library you were in is not remembered - the cards are always the way in.

A library may also be opened by its own address: `#libraries?tab=expression`.

The **Poses** library holds two things. A strip says which one is open: **Pictures** or **Words**.

## Adding to a library

Two buttons sit under the heading: **Upload** and **Import link**.

An empty library says what it wants: *Add your first Character picture.* The Location library says: *Add a place or background.*

**Upload** adds a file from your phone. PNG, JPEG, WebP and GIF are accepted, up to 25 MiB each.

**Import link** pulls pictures from a web page:

1. Tap **Import link**, then paste a link to a public page with pictures.
2. Choose which library the pictures belong to.
3. Tap **Find pictures**. The Mac reads the page and shows what it found.
4. Tick the ones to keep. Up to 30 can be saved at a time.
5. Tap **Save selected**.

Only public addresses are fetched. To import from your own site on the tailnet or your home network, list its host name in `connectors.env`:

```text
STUDIO_MAC_IMPORT_ALLOW_HOSTS=my-site.<tailnet>.ts.net,intranet.example
```

## Using a library picture

Tap a picture to open it. The sheet is a short one: the picture, its name on top, and two actions in a row at the bottom.

| Action | What it does |
|---|---|
| **Add to picks** | Puts it in the pick tray for this library |
| **Delete** | Asks once more, then removes the library copy |

The **×** at the top right of the sheet leaves it as it is.

The pick tray sits at the bottom of the screen. It holds one picture per slot: a character, a pose, an outfit, a location. Each chip has a × to take it out.

**Send to Quick Create (n)** sends the whole tray at once. Quick Create opens with those slots filled, the prompt composed, and the job set to an edit.

Picture pickers have a **Library | Gallery** switch and remember your last choice for this visit. An empty library opens Gallery. Only the pose pickers for structured reference cards stay in the library; Quick Create's Pose slot can use Gallery too. Gallery pictures are used directly, without a library copy; **Load more** shows older pictures. **Show private** uses the Gallery's own tick. Jobs submitted with a Private picture stay Private. Gallery choices in Photo edits, Crop and the card tools exclude Private pictures.

## Character reference sets

Open **Libraries > Characters** and choose a character. **Add picture** adds another view of the same person to their reference set; **Appearance** keeps a short note about how they look, saved with **Save note**.

Pick the character in **Create** to use the set: each character's main picture is included first, then extra views fit within the engine's picture limit. For clips of one person, use their views in **Animate > Same character**. The extra views belong to that character, rather than being separate people.

## Making a pose picture

The **Poses** library has one more button next to **Upload**: **Make pose picture**. It turns a picture of a person into a clean pose picture - a plain grey mannequin in exactly the same pose - and keeps the result in the Pose library.

1. Tap **Make pose picture**.
2. Choose where the picture comes from: the row of actions at the bottom of the sheet holds **Gallery**, **Library** (any of the four libraries), **Upload** and **Card** (a reference card that is cut into poses).
3. The Mac makes the pose picture. The button says **Making pose picture…**, and the line above the pictures says how long it takes on this Mac.
4. When it is done, the new pose is in the Pose library, named after the picture it came from (`Mara pose`), or `Pose 2026-11-22` when the picture had no name of its own.

The pose picture is an ordinary pose picture: it can be sent to Quick Create like any other, and it can be used on a reference card.

The picture you start from is read whole, whatever the **Shrink pose pictures** setting says: that setting is for the poses of the library, and a person is not a pose.

The pose picture itself is made small. It follows the shape of the picture you started from — a person standing gives a portrait, a person lying down gives a landscape, and a picture that is much wider than it is tall gives a wide one — and it is made at the **Small** size of that shape. A big photo does not make a big pose picture.

One pose picture is one entry in the Pose library. If the Mac stops in the middle of the work, the picture is put in the library the next time it starts.

The work is remembered while it goes on: if you leave Libraries and come back, the button still says **Making pose picture…** and the screen waits for the same picture. You cannot start a second one while the first is still running.

If the picture cannot be made, the line above the pictures says why, and the picture you started from is left exactly as it was.

### Cutting a card into poses

The sheet of **Make pose picture** has a second source: **From a reference card**. A reference card is a sheet of poses, and it may be cut back into poses.

1. Tap **Make pose picture**, then **From a reference card**.
2. Choose the card: **Gallery**, **Library** or **Upload**.
3. Under **More**, choose how it is cut: **2×1**, **2×2**, **3×2**, **3×3**, **1×4** or **4×1**. The Mac suggests one - the layout of the card the picture came from, and otherwise the shape of the picture - and the preview shows the lines of the cut. The choice is yours to change.
4. Under **More**, if the card is already made of mannequins, turn on **The card is already mannequins: save the panels as poses**. The panels are then saved as they are, and no render is made at all.
5. Tap **Make poses**.

The cut is made on this Mac, with no model and no render: a card that the studio laid out itself is cut where its poses stand - every panel is the pose itself, without the gutter and without the label - and any other picture is divided into equal cells, read from the left to the right and from the top to the bottom. Every panel then becomes a pose picture of its own - one edit job for each panel, at the small size of the shape of the panel - and the poses are named after the card: *Mara card pose 1*, *Mara card pose 2*.

The work goes as one block: every panel of the cut is taken into the queue at once, and the line says where it stands: *Pose 2 of 4*. A cut that does not fit in the queue is not started at all. **Stop** stops the cut, and a cut that was stopped stays stopped when the studio starts again. If the studio stops in the middle of the work, the cut is found again when it starts, and the panels that are done stay done.

The whole of it is in [Reference cards](reference-cards.md).

### Why a mannequin

A pose picture only lends a body position, so it should not carry a person along with it. A mannequin is a body with no face, no hair and no clothes: the position is what is kept, and the person is left out. The pose can then be used for any character, and a picture of one person is not repeated in every picture that borrows the position.

### How the pose picture is made

The way a pose picture is made is yours to choose, under Settings → **Everyday** → **New-picture defaults** → **More** → **Poses**: the engine that draws it and the words that go into the prompt. The method is the plain mannequin, because the stick figure needs a pose detector and this Mac has none. See [Settings](settings.md).

## The poses in words

The **Words** view of the **Poses** library holds poses that are not pictures: a name, and the words that go into the prompt. There is no **Upload** and no **Import link** here, and there is no **Make pose picture** either: a pose in words is written, not made.

Every pose is one tile of a grid: the picture that stands for it, and its name under it. A pose that has no picture yet shows its name on a plain tile. A tap on a tile opens a short sheet with the words behind the pose and a row of actions at the bottom: **Edit**, **More** and **Delete**. **More** holds the two things about the picture of the pose.

| Action | What it does |
|---|---|
| **Add word pose** | Opens a sheet with a **Label** (up to 40 characters) and a **Phrase** (up to 200 characters) |
| **Edit** | Changes the name and the words of a pose |
| **Delete** | Asks once more, then removes the pose |
| **Make picture** | Draws the pose: a plain grey mannequin, whole body, in the pose the words say (under **More**) |
| **Use a gallery picture** | Makes a picture of the gallery stand for the pose (under **More**) |
| **Reset to the shipped list** | Asks once more, then puts the twelve poses this Mac ships with back. It is the last row of the small **⋯** menu next to **Add word pose** |
| **Make pose pictures** | Draws a picture for every pose that has none, one at a time. It is in the same **⋯** menu |

Twelve poses ship with the studio: **Standing**, **Walking**, **Sitting**, **Cross-legged**, **Leaning**, **Over the shoulder**, **Arms crossed**, **Hands in pockets**, **Hand on hip**, **Kneeling**, **Lying** and **Running**.

The name is what the tile shows; the phrase is what goes into the prompt. A new pose is given an id of its own, so two poses called *Standing* can live side by side. The picture of a pose is written down under that id: a pose that keeps its id keeps its picture, and a pose that is deleted takes its picture with it.

The list is yours, and it is kept on this Mac: every device that uses this Mac sees it. Quick Create offers the poses under the **Pose** step, one of them at a time.

The view can be opened by its own address: `#libraries?tab=pose&view=words`. That is what **Edit list** under the Pose step does.

### Which pose to use

| What you have | What to use |
|---|---|
| The position in your head, or nearly right | A **word pose**. It costs nothing, and it says what you mean. |
| A picture of a person in a position you want exactly | A **pose picture**. The body follows the picture closely. |
| A picture of a person, and you want the position without the person | **Make a pose picture**: it turns the person into a plain mannequin in the same pose. |

A word pose is a sentence, and the model reads it as one: it may place the body a little differently each time. A pose picture is a picture, and the body follows it much more closely - and a picture takes one of the places of the edit's picture limit, while a word pose takes none.

A mannequin is a pose picture without a person: the position is kept and the face, the hair and the clothes are left out, so the pose can be used for any character.

### A word pose and a pose picture

They are two poses, so the studio keeps one of them at a time. Choosing a word pose in Quick Create puts the pose picture away, and choosing a pose picture puts the words away. The screen says which one it put away.

The words of a pose travel with the picture that was made with them: they are kept in the recipe, so that **Reuse** puts the same pose back in its place.

### Poses in words and the pose templates

A pose in words may fill a cell of a pose template, and a whole template may be made of them. On the **Reference card** screen, tap **Pose templates** and then **Edit** a template: every cell has a small **From word poses** button that fills it from this list. The **New** button asks how the template is made: **Blank template**, or **From word poses**, which makes a template of four or nine poses in words, in order.

The link is a copy, not a live one: a pose in words that is edited later does not change a template that was made of it. See [Reference cards](reference-cards.md).

## The expression library

The **Expressions** library holds words, not pictures. There is no **Upload** and no **Import link** here: an expression is a name and the words that go into a prompt.

Every entry is one tile of a grid: the picture that stands for it, and its name under it. An expression that has no picture yet shows its name on a plain tile. A tap on a tile opens a short sheet with the words behind the expression and a row of actions at the bottom: **Edit**, **More** and **Delete**. **More** holds the two things about the picture of the expression.

| Action | What it does |
|---|---|
| **Add expression** | Opens a sheet with a **Label** (up to 40 characters) and a **Phrase** (up to 200 characters) |
| **Edit** | Changes the name and the words of an entry |
| **Delete** | Asks once more, then removes the entry |
| **Make picture** | Draws the expression: a plain grey clay head and shoulders, front view, showing what the words say (under **More**) |
| **Use a gallery picture** | Makes a picture of the gallery stand for the expression (under **More**) |
| **Reset to the shipped list** | Asks once more, then puts the twelve expressions this Mac ships with back. It is the last row of the small **⋯** menu next to **Add expression** |
| **Make expression pictures** | Draws a picture for every expression that has none, one at a time. It is in the same **⋯** menu |

The name is what the tile shows; the phrase is what goes into the prompt. A new entry is given an id of its own, so two entries called *Smile* can live side by side. The picture of an expression is written down under that id: an expression that keeps its id keeps its picture, and an expression that is deleted takes its picture with it.

Twelve expressions ship with the studio: **Neutral**, **Soft smile**, **Smile**, **Laughing**, **Serious**, **Confident**, **Thoughtful**, **Surprised**, **Playful**, **Sad**, **Winking** and **Sultry**.

The list is yours, and it is kept on this Mac: every device that uses this Mac sees it. Quick Create offers the entries under a picked Character, and the Photo edit **Change expression** uses the same list.

The library can be opened by its own address: `#libraries?tab=expression`. That is what **Edit list** under a Character does.

## Reference videos

The **Videos** library holds the clips of a movement: a walk, a turn, a wave, the way a piece of cloth falls. They are kept for the animation work that comes later.

An empty library says what it wants: *Add your first reference video. Short clips (under 2 minutes) of a movement you want to copy work best.*

**Upload** adds a clip from your phone. MP4, MOV and WebM are accepted, up to 200 MB and two minutes each. The Mac shows how far the upload has got while it happens.

**Import link** finds the clips on a public page:

1. Tap **Import link**, then paste a link to a public page with videos.
2. Tap **Find videos**. The Mac reads the page and lists the clips it found.
3. Tick the ones to keep. Up to 10 can be saved at a time.
4. Tap **Save selected**.

Only public addresses are fetched, and the same address checks as the picture import apply.

Tap a clip to open it. From there:

| Action | What it does |
|---|---|
| **Rename** | Gives the clip another name |
| **Download** | Saves the clip to your device |
| **Delete** | Asks once more, then removes the clip and its poster |

The **×** at the top right of the sheet leaves it as it is.

A tile shows the poster frame of the clip and how long it is, in minutes and seconds. A clip the Mac could not take a poster from shows a film icon instead.

The clips are not in the pick tray. The tray is for pictures, and it stays that way until a video engine can use them.

## The LoRA library

The **LoRAs** library holds your own LoRA files: the small sets of weights that nudge a model towards one look. They are the last library the studio added, and the only one whose files do not live in the Vollen Studio data folder.

**Upload** adds the files from your phone. Several can be chosen at once. Only `.safetensors` files are read, up to 2 GB each; a `.ckpt`, a `.pt` or a `.bin` is refused, and nothing is ever unpickled. The Mac shows how far the upload has got while it happens.

The file is kept in ComfyUI's own models folder, under `loras/studio-mac/`, so that ComfyUI reads it like any other LoRA. Nothing is ever overwritten: a file whose name is already taken gets a number beside it (`my-lora.safetensors`, then `my-lora-2.safetensors`). Two uploads of one name that arrive at the same moment are safe too - the second one is kept beside the first.

The Mac reads the header of the file - the names of the tensors inside it - and works out which model the LoRA belongs to:

| What the header says | Which model it is |
|---|---|
| `transformer_blocks` together with `img_mlp`, `txt_mlp`, `img_mod` or `txt_mod` | Qwen-Image 2.1 |
| `double_blocks`, `single_blocks`, `single_transformer_blocks` | FLUX.2 Klein 4B |
| neither | the Mac asks you |

`transformer_blocks` on its own is not enough: other models have blocks of their own, so the Mac asks you about those too. When the header says neither, the upload asks which model the file is for before it goes up - **Krea 2** is one of the models it offers, because no marker is known for a Krea 2 LoRA yet. Nothing is guessed for you.

What the file says always wins. If you choose a model and the header says another one, the file is kept as the header says and the answer tells you so. The model you chose is used only when the header says nothing.

The header has to be the header of a real safetensors file: every tensor says what it is and where its bytes are, the tensors sit next to one another, and the last one ends where the file ends. A file that says otherwise is refused, and only the header is ever read - never a byte of the weights themselves.

Every LoRA is one row: its name, the model it belongs to and how hard it pushes. A tap on the row opens it. The small **⋯** at the end of the row holds the two other things.

When your LoRAs belong to more than one model, a row of chips above the list says which model the list shows: **All**, and one chip for each model. With **All**, the LoRAs stand together under the name of their model. One model only is no choice, and the row of chips is not there.

| Action | What it does |
|---|---|
| **Edit** | Changes the name, the strength and the trigger words. The file size and the trigger words are in here |
| **Delete** | Asks once more, then removes that one file and the row that named it. It is the last row of the **⋯** menu |

The strength is a number from 0 to 2: 0 is off, 1 is the strength the file asks for, 2 is twice as hard. It is set with the same **-** and **+** buttons the pictures use, in steps of 0.05, and holding a button repeats it. The strength you save here is the strength the LoRA starts at in [Quick Create](quick-create.md). The trigger words are the words that switch the LoRA on - the studio puts them in front of the prompt for you, once, whenever the LoRA is used, in Quick Create and in the photo edits alike. A prompt that already carries the words is left alone, whether the words are written in capitals or with spaces of their own.

The library can be opened by its own address: `#libraries?tab=lora`.

These LoRAs are for **This Mac**. The list in [Quick Create](quick-create.md) shows the files found in the configured ComfyUI model folders and identifies the picture family when it can.

## Outfits, poses and places

The three libraries are cards of their own on the Libraries screen:

- **Outfits** opens the Outfits library.
- **Poses** opens the Poses library.
- **Locations** opens the Locations library.

All three are the same library screen with a different library open, so you can move between them whenever you like. The arrow at the top takes you back to the cards of every library.

Each library also has its own address, so a link may open it at once: `#libraries?tab=outfit`, `#libraries?tab=pose`, `#libraries?tab=location`.

## Building an outfit study

1. Make a picture of the person you want to dress, in a simple pose, and save it to the Character library.
2. Find or make a picture of the outfit, and save it to the Outfit library.
3. In Libraries, pick the character, then pick the outfit.
4. Tap **Send to Quick Create (2)**.
5. The prompt now reads like: `Use the person in image 1 as the subject. Use the clothing shown in image 2.`
6. Add your own words on the end. For example: `A full length studio fashion photograph on a plain light grey backdrop, soft even light.`
7. Tap **Make picture**.

The edit takes about five minutes on the Mac.

## Building a pose study

The same three steps, with a Pose picture instead of an Outfit one. The prompt says *Use image 2 as a visual guide for the pose*, and the result keeps the person while borrowing the stance.

A pose in words is the quicker way to the same study. There is nothing to pick and nothing to upload: under the Pose step, tap a chip of your own list. The prompt says *They are walking toward the camera mid-stride, arms swinging naturally*, and the pose takes no place in the picture limit.

## Building a place study

1. Make or find a clear photo of the place you want, and save it to the Location library.
2. In Libraries, pick the character, then pick the location.
3. Tap **Send to Quick Create (2)**.
4. The prompt now reads like: `Use the person in image 1 as the subject. Use the setting in image 2 as the location and background.`
5. Add your own words on the end if you want to say more about the light or the season.
6. Tap **Make picture**.

The picks are counted in the order character, pose, outfit, location, so a place is the last one to be counted. When the limit is reached, the pieces that come later in that order are the ones that are put back.

## Saving a gallery picture into a library

From the Gallery: open a picture, tap **To library**, choose Character, Pose, Outfit or Location, give it a name (up to 60 characters) and tap **Save**. The **×** at the top right of the form leaves it as it was. The library copy is a separate copy of the picture, not a link to the gallery entry.

## The picture limit

An edit carries a limited number of pictures. The source picture counts as one, so a source plus a character, a pose and an outfit is already four. Each filled slot counts, even when two slots use the same picture. Drop one piece and the studio tells you which. A location is a piece like any other.

A pose in words is not a piece: it is a sentence, and it counts for nothing in the limit.

The limit is the smallest of what the model can take, what the engine offers and what this Mac will do: Settings → **Everyday** → **New-picture defaults** → **More** holds **Most pictures per edit**, from 1 to 16, starting at 3. See [Settings](settings.md).

## What is kept where

| Thing | Where |
|---|---|
| Library pictures | `<data root>/assets/` |
| Reference videos | `<data root>/videos/` |
| Gallery pictures | `<data root>/artifacts/` |
| LoRA files | ComfyUI's models folder: `<models>/loras/studio-mac/` |

The first three live under the Vollen Studio data folder on the Mac, and all of them are included in the export zip.

The LoRA files are the exception: they live in ComfyUI's own models folder, because ComfyUI is what reads them. The models folder is set in Settings → **Advanced** → **Folders**; it is `~/ComfyUI/models` unless you have moved it. The export zip does not carry them: they are weights, and they are large.
