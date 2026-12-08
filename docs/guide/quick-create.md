# Quick Create

Quick Create is where pictures are made. It has three parts: a prompt, up to three reference pieces (or more, if you raise the limit in [Settings](settings.md)), and a small picture-options line.

## The steps

1. **Start with a prompt.** The first chips are the prompt starters you have saved. Tap one to drop its text into the box. **Browse prompts** opens the full shelf as a grid: by the name of each prompt, or by the picture that stands for it - the way you chose on the [Prompts](prompts.md) screen. The picture starters of the old studio are here too, word for word as they were written. The clip starters of the old studio are not: they belong to [Animation](animation.md).
2. **Character (optional)**, **Pose (optional)**, **Outfit (optional)** and **Location (optional)**. Each step has **Choose** (pick from the library), **Upload** (add a file) and **Remove**. All four are optional: a picture from words alone is a fine picture. A picked Character also gets an **Expression** row under it: the expressions of your own list, one of them at a time. The Character step can hold two people: a **+ Add character** button opens a second slot, **Character 2**, with an Expression row of its own - see **Two characters** below. The Pose step also gets an **Or describe it** row: the poses of your own list, in words.
3. **Reference pictures (optional)**. Any number of pictures, up to what the engine takes, beside the named slots; adding one makes the picture an edit. **Choose** opens the shared **Library | Gallery** picker, remembers your source for this visit, and uses gallery pictures without making library copies; and more than one picture may be picked before the sheet is closed with **Done**. **Upload** adds a picture of this device (it is kept in the gallery). The picks are shown as chips in the *Pictures to edit* card, with the number they have, and each one may be taken away again.
4. **Prompt.** The box itself. Up to 6000 characters.

Your own words are never overwritten by a pick. If you type and then change a pick, the screen says *The picks changed*, says once that your own words will not be overwritten, and offers **Apply the picks**. Until you press it, the prompt stays yours.

When you leave Quick Create and come back, your draft is still there. A picture that has been made keeps the prompt and the picks too, so the next one starts from the same place.

## Which sections start open

The five steps open and close as you tap them. Which ones are open when you arrive is your own choice, and this browser remembers it: the sections you open stay open, and the ones you close stay closed. Nothing has to be set in [Settings](settings.md).

Out of the box only **Start with a prompt** is open.

Two things always win over the remembered choice: a step you open or close by hand keeps its own state, and a handoff that brings picks opens the slots it filled. A draft you come back to does not: the browser decides which steps start open.

## What the picks write into the prompt

Each pick earns one sentence, appended after the starter text:

| Pick | Sentence |
|---|---|
| Character | Use the person in image 1 as the subject. |
| Pose | Use image 2 as a visual guide for the pose. |
| Pose in words | They are walking toward the camera mid-stride, arms swinging naturally. |
| Outfit | Use the clothing shown in image 3. |
| Location | Use the setting in image 4 as the location and background. |

The numbers count your picks: a character, a pose, an outfit and a location read as image 1, 2, 3 and 4. Two characters come first: they read as image 1 and image 2, and the pose, the outfit and the location follow them. A picture you started from in the Gallery is image 1, so the picks start at image 2.

The pictures of **Reference pictures** earn no sentence of their own: they are pictures the model sees, and the model is told which number they have. They come after the picks, so a pick keeps its number however many of them there are.

## The expression of a character

When a Character is picked, a row of chips appears under it: **None**, and one chip for every expression in your own list. One of them is on at a time, and the row is gone when there is no character. A second character has a row of its own, with a face of its own.

When one of your expressions has a picture, a small **Pictures** switch stands at the end of the label and shows the row as pictures instead of words; the same switch is at the end of the **Or describe it** row of the Pose step, and each of them is remembered by this browser.

The chip shows the name; the words behind it go into the prompt. Choosing **Smile** adds one sentence, right after the character:

> Their expression is a warm, natural smile showing a little of the teeth.

The sentence comes after the character and before the pose, so a Pose picture never lends its face.

**Edit list** opens Libraries on the **Expressions** tab, where the list is yours to change: entries are added, edited and deleted, and the shipped list can be put back.

The expression is carried forward. It stays when the character is taken away and picked again, when a picture is made, and when the screen is opened again. **Clear all** puts it away with the rest.

## Two characters

One picture may hold two people. Under the **Character** step a small **+ Add character** button opens a second slot, **Character 2**, with its own **Choose**, **Upload** and **Remove** and its own **Expression** row. Two characters are the most one picture may hold.

**Remove** on the first character does not empty the picture: the second character takes the first slot and becomes *Character 1*. The button to add a second character is only there when one character is picked and the picture limit has room for one more picture.

Each person is a subject of their own, and the sentences say so:

> Use the person in image 1 as the first subject.

> Use the person in image 2 as the second subject.

Each expression is a face of its own, and it follows its own person:

> The first subject's expression is a warm, natural smile showing a little of the teeth.

> The second subject's expression is a serious, composed expression, lips relaxed and closed.

A **Pose** picture is the pose of the first subject only:

> Pose the first subject as in image 3.

The second subject keeps the face, the clothes and the place they came with. A pose in words says the same: it is the pose of the first subject.

The picks are counted with the characters first: the first character is image 1, the second one is image 2, and the pose, the outfit and the location follow them. A picture you started from in the Gallery is still image 1, so the picks start at image 2.

### Tips for two people

- **Describe each person apart.** The model reads two pictures and has to tell the people apart. Two clear, separate pictures of the face - one light, one darker, a different angle - keep the two people apart better than two pictures that look the same.
- **Qwen Edit for faces.** The **Edit** engine draws with Qwen-Image 2.1, and it keeps two faces apart better than the other engines. The screen says so when two characters are picked and the engine is **Klein**: *Qwen Edit keeps two faces apart better.* The engine is never changed for you.
- **The picture limit is shared.** Two characters are two of the pictures the limit allows, and the source picture is one of them too. When the limit is full, the remaining steps say how much room is left: *Two characters leave room for 1 more picture.* The Mac refuses a picture that does not fit, so a pick is never quietly dropped.

## A pose in words

Under the Pose step there is an **Or describe it** row: **None**, and one chip for every pose in your own list. One of them is on at a time.

The chip shows the name; the words behind it go into the prompt. Choosing **Walking** adds one sentence, where the sentence of a Pose picture would have been:

> They are walking toward the camera mid-stride, arms swinging naturally.

Without a character picked, the sentence speaks of the subject instead:

> A person walking toward the camera mid-stride, arms swinging naturally.

The character decides this, not its picture: a character that is picked but brings no picture of its own still gets *They are*.

A word pose and a Pose picture are two poses: the studio keeps one of them at a time. Choosing the words puts the picture away, and choosing the picture puts the words away. The screen says which one it put away. When a Pose picture takes the place of the words, the sentence the words had earned goes out of the prompt with them, so that the picture carries one pose and not two.

A word pose is no picture: it takes no place in the picture limit, and no picture of it is sent. The Advisor is told the words of the pose at every level, so that it knows the pose even when it sees no picture of it.

The words travel with the draft, like the expression, and with the picture: a picture made with a word pose keeps them in its recipe, and **Reuse** puts them back in their place. **Clear all** puts them away with the rest.

**Edit list** opens Libraries on the **Pose** tab, in its **Words** view, where the list is yours to change. See [Libraries, outfits and poses](libraries-outfits-poses.md).

## The one line above the button

Just above **Make picture** there is one line that says what is about to happen: the size of the picture, where it runs and how long it takes.

> Square 512 · This Mac · about 1-2 min

Tap the line to open the picture options. It is the same sheet the gear opens.

The time comes from this Mac and not from a table in a book. The studio looks at the renders this Mac has finished, and works out how long this kind of picture takes here. Until there is enough history, it uses a measured typical, and it says so with a wider band around it. A small picture and a big one are counted apart: each learns its own time from the pictures of its own size.

## The picture options

The gear (**Picture options**) at the top right opens a sheet with the options of the picture. The one line above **Make picture** opens the same sheet.

| Group | What it holds |
|---|---|
| Run on | Which service runs the job: **This Mac**, or a cloud service you have turned on. A group with one choice is not shown: one destination is not a choice, and the summary at the bottom says where the picture goes |
| Engine | **Turbo**, **Standard**, **Edit**, **Klein** or **Krea** (see below). A cloud service with many models offers **Model** and **Quality** instead |
| Size | The shape and the size (see below) |
| LoRA | One line that says how many of your own LoRAs ride the picture, and the chips when you open it (see below) |
| More | A size of your own, the speed LoRA (**On** or **Off**, when the engine offers both), and the seed: a number from 0 to 4294967295, or empty for a fresh variation each time |
| Summary | Where the job runs, what leaves this Mac, and how long it takes on this Mac |

The Summary is never hidden, and neither is the cost of a service that is not on this Mac. The sheet is the same one the other screens that make a picture use.

### The engines

| Engine | What it does | Speed LoRA offered | Steps |
|---|---|---|---|
| **Turbo** | A picture from words | On | 6 |
| **Standard** | The same, at 25 steps and without the speed LoRA | Off | 25 |
| **Edit** | A picture that uses reference pictures | On or Off | 6 on, 25 off |
| **Klein** | A picture from words, with the FLUX.2 Klein model | Off | 4 |
| **Krea** | A picture from words, with the Krea 2 model | Off | 8 |

**Standard** is marked *Not tested here*, so its chip is disabled and the reason is written under the group. Turbo is the engine that works here, and it is the default.

The Klein model is a distilled one: it runs in **four steps**, and it has no speed LoRA - the four steps are the whole of it. The Krea 2 model runs in **eight steps** from words and **twelve** for an edit, and it has no speed LoRA either.

An engine that cannot run here is never used, and never kept: a draft or a saved default that names one is put aside, another engine takes its place, and one line says so - *Klein is not available here; using Turbo.*

### The model families

This Mac draws with three model families: **Qwen-Image 2.1** (Turbo, Standard, Edit), **FLUX.2 Klein 4B** (Klein) and **Krea 2** (Krea). Two more are known and are not here yet. The families, the engines that ride them, the files they need and the ones that are missing are written out in [Connectors and keys](connectors-and-keys.md).

**Klein** is marked *Download the FLUX.2 Klein files in Settings* until its three files are on the picture service, so its chip is disabled and the reason is written under the group. When the files are there but the graph that draws with them is not, the reason is *FLUX.2 Klein is not set up on this Mac* instead. **Krea** is marked *Download the Krea 2 files in Settings* until its four files are on the picture service, and *Krea 2 is not set up on this Mac* when the graph that draws with them is not here. Settings → **Advanced** → **Models** says which files are missing, how big they are and where to get them.

The Qwen engines are greyed out the same way when the Qwen files are not here: the reason reads *Download the Qwen-Image 2.1 files in Settings*.

The chip carries the family in its tooltip, so you can see which model an engine rides before you pick it.

An edit with **Klein** works the same way as an edit with **Edit**, but by **reference latents**: every picture you attach is read, turned into a latent of its own, and hung on the picture the model draws - once on each side of the guidance. The first picture sets the size, and the others are added to it. The picture limit is the same for both. An edit with **Krea** works the same way: every picture rides the model as an in-context reference, and the first one is turned into a latent of its own.

A service that offers only one engine offers no choice, so the **Engine** group is not shown for it. A service that offers many - OpenAI, for one - shows **Model** and **Quality** instead: the model is the family of pictures, and the quality says how well it draws them.

The default is yours to change: Settings → **Everyday** → **New-picture defaults** holds where a new picture runs (**This Mac** or **Cloud**), which service and model draw it, and the size it starts from. The model and the size are one default, so the screen and the Mac always agree on the frame of a picture that carries no size of its own. The same panel says whether an edit follows its first picture or takes a size of its own, and what a reused picture keeps. An engine that cannot run here is greyed out there and may not be the default.

**Edit** appears when the job carries reference pictures: a picture from the Gallery used as the source, or a Character, Pose, Outfit or Location pick.

The **Speed LoRA** group only appears for **Edit**, the one engine that offers both settings, and it waits under **More**. Turbo always rides the fast schedule and Standard never does. Klein and Krea have no speed LoRA at all, so the group stays away when they are the engine.

### Your own LoRAs

The **LoRA** group holds the LoRAs of the family the engine draws with. It is folded: one line says how many ride the picture - *2 LoRAs on* - and the chips are under it.

The group only appears for the engines that draw on this Mac - **Turbo**, **Standard**, **Edit** and **Klein** - and only when there are LoRAs to choose from. An engine of another service draws somewhere else, and the weights of this Mac do not go with it: there is no LoRA row for it, and a picture asked for with one is refused. A model with no LoRAs of its own has no LoRA row either.

Tap a chip and the LoRA rides the picture; tap it again and it does not. Up to **four** LoRAs ride one picture at the same time, and a fifth tap is answered with one line: *Up to 4 LoRAs at once*.

Every LoRA that is on gets a row of its own under the chips: its name, a **-** button, the strength, and a **+** button. The **strength** says how hard the LoRA pushes, from 0 to 2 in steps of 0.05: zero is off, 1 is the strength the file asks for, and 2 is twice as hard. The row starts at the strength you saved for that LoRA in the library. Holding a button repeats it.

The LoRAs ride the model one after the other, in the order you chose them: the first one rides the model, the second rides the first, and the third rides the second.

A LoRA of the other family is not kept. Change the engine and the LoRA is put back, with one line saying so: *The LoRA "Film grain" was put back: it does not fit Klein.* The picture is never made with a LoRA of the wrong model.

The trigger words of a LoRA, the file itself and where it is kept are described in [Libraries, outfits and poses](libraries-outfits-poses.md).

The LoRAs travel with the draft: they are still there after a reload of the screen.

### Sizes

The size is a **shape** and a **size**. The shape says what the picture looks like, the size says how big it is, and the pixels of a size are in its tooltip. The small **info** button beside **Size** shows the whole table at once, and marks the sizes this Mac has not made *not tested here*.

**Shape**: **Square**, **Portrait**, **Landscape** or **Wide**.

**Size**: **Small**, **Standard** or **Large**.

| Shape | Small | Standard | Large |
|---|---|---|---|
| **Square** | 512 × 512 | 1024 × 1024 | 1440 × 1440 |
| **Portrait** | 448 × 576 | 832 × 1216 | 1152 × 1536 |
| **Landscape** | 576 × 448 | 1216 × 832 | 1536 × 1152 |
| **Wide** | 640 × 352 | 1280 × 720 | 1664 × 928 |

Three of them have been made on this Mac and are known to work: 832 × 1216, 1024 × 1024 and 1216 × 832. Every other size is marked *not tested here*. That is not a refusal: the picture is still made. It says the size has not been tried here, so it may take longer than the time above, and it may come out looking different from the usual ones.

The sizes that are marked *not tested here* are the ones to try carefully: a big picture costs more time and more memory, and a small one may lose some detail.

### A size of your own

**Custom** waits under **More**, with the speed LoRA and the seed. It shows two boxes: the width and the height. Both move in steps of 32 pixels and stay between 256 and 2048. A number outside those bounds is pulled back inside, and a number that is not a multiple of 32 is moved onto the nearest step.

A picture of more than 2 megapixels - more than about 1440 by 1440 - carries a warning: it may take longer than the time above, and it may look different.

### An edit and its size

When the job is an edit, the first choice under **Size** is **Match first picture**. That is what an edit does out of the box: the picture follows the first picture, at the resolution the model works at.

Choosing a shape and a size instead gives the edit a size of its own: the picture comes out at those pixels, and the encoder works at the resolution that size asks for. A small edit is encoded small, which is quicker; a big one is encoded at 1024, the way it always was.

### The default size

Settings → **Everyday** → **New-picture defaults** holds where a new picture runs and the size it starts from: the shape, the size, or a size of your own. **Edits** on the same panel says whether an edit follows its first picture or takes the size above. The picture limit and the pose pictures wait under **More** on the same panel - see [Settings](settings.md).


### The seed

The seed sits under **More**, a small folded box near the bottom of the picture options. An empty seed field means a fresh variation every time. Fill it in and the render is repeatable: same seed, same prompt, same framing. The seed of a finished picture is in its **Picture details** sheet, with a **Copy** button.

### Variations

**Variations** sits under **More**, next to the seed: **1**, **2** or **4** pictures from one press of **Make picture**. Each picture is a job of its own, with the next seed: with seed 100 and 4 variations you get seeds 100, 101, 102 and 103, so any one of them can be made again. With an empty seed the first one is fresh and the rest follow it. The time and the cost on the line above the button are multiplied by the number you chose, and a cloud service asks for your OK once for all of them. Your choice is remembered for the next visit.

## Edits and the picture limit

An edit carries a limited number of pictures, and the source counts. The limit is the smallest of three things: what the model can take, what the engine offers, and what you have set yourself in Settings. With the model this Mac runs by default that is up to sixteen pictures; the Klein and Krea engines take three.

A picture you started from is one of them, so a source plus a character, a pose and an outfit is already four. The screen says so when it happens rather than quietly dropping a piece. The picks are counted in the order character, pose, outfit, location, so the later ones are the ones that are put back. Two characters are counted first of all: they are the two first pictures, and the pose, the outfit and the location follow them.

The limit itself - what the model can take and what this Mac will do - is written out in [Settings](settings.md).

The four slots and the source hold five pictures. Any further pictures go in the **Reference pictures (optional)** step under them. They come after the picks, so a pick keeps its number (*image 2*, *image 3*), and they are the first to be put back when the engine changes. The limit is checked when the picture is made, not only on the screen: a picture that waits in the queue keeps the pictures it was given.

When the engine changes to one that takes fewer pictures, the picks that do not fit are put back and the screen says how many: *2 pictures were put back: Klein takes 3.*

### Pose pictures are read small

A **Pose** pick only lends a body position, so it is read small before the encoder sees it: that costs a moment and saves a lot of memory. The size it is read at, and the switch that turns the shrink off, are written out in [Settings](settings.md).

## Making the picture

Tap **Make picture**. The Mac takes the picture into its queue and answers at once. While the picture waits for its turn, the status line says where it stands:

> Waiting · 2nd in line · about 4 min

When the render starts, the status line counts the render instead:

> Working… 1:24 · about 3 min left

That "about 3 min left" is the same estimate as the line above the button: the time this Mac expects for this kind of picture. When the render goes past it, the line says *almost done*, and then *taking longer than usual*, rather than counting down to nothing.

While it runs there is a **Cancel** button, and the screen remembers the job. Leave the screen and come back, and it reconnects to the same render instead of starting another one.

If the Mac stops answering, the screen says *Connection lost. Your Mac may still be working.* and offers **Check again**. The render is not lost: the screen keeps looking, a little less often each time, until the job answers.

When the picture is ready it appears under **Results this session**, and in the Gallery.

## Copy, Clear and Clear all

Under the prompt box, **Copy** puts the prompt on the clipboard and **Clear** empties the box. Your picks stay, and the next pick writes a fresh prompt.

**Clear all** puts the prompt, the picks and the seed away, so that the next picture starts from nothing. The engine and the size stay: they are the last ones you used. Both clears show an **Undo** for a few seconds.

The Mac makes one picture at a time, but it does not refuse the next one. The pictures you ask for wait their turn in a queue, in the order you asked for them, and you may keep asking for more while they wait. The button comes back as soon as the Mac has taken the picture.

Up to 12 pictures may wait at the same time. The one that is running is not counted. When the queue is full, the Mac answers *This Mac already has 12 pictures waiting. Cancel one or let one finish, then try again*, and nothing is lost.

If the service you picked is off-box, a confirmation sheet names the provider, the privacy class and the cost before anything is sent. There is no blanket permission and no automatic fallback to another service.

## Improve, with the Advisor

Under the prompt box, next to **Copy** and **Clear**, there is an **Improve** button when the Advisor is on. It asks the cloud vision model chosen in Settings for better words for the same idea.

The button only appears when the Advisor is on. Settings → **Everyday** → **Advisor** holds: an on switch, the provider, the model, the style, what the Advisor may see, the question before each send, the most words, and the words you always include.

What happens when you tap it:

1. The Mac asks whether the words may go: *Send this prompt to MiniMax M3?* and then says what this level sends: *Your words and picture numbers*, *Your words, names and choices*, or *Your words, names, choices and small copies of the attached pictures*. **Send** goes on, **Cancel** stops, and **Don't ask again this session** stops the question for the rest of this session.
2. The button says **Thinking…** while the model works.
3. A sheet shows the new prompt. The words that were added are marked, the words that were taken away are struck through, and a short note says what changed.
4. **Apply** puts the new words in the prompt box, as your own words. **Copy** takes the suggestion to the clipboard. **Close** leaves your prompt as it was.

Applying shows a toast with an **Undo**, so the old words come back when you change your mind.

Two styles:

| Style | What it does |
|---|---|
| **Light touch** | Keeps your words and your meaning. It tightens them and adds the light, the framing and the camera detail that was missing. |
| **Full rewrite** | Writes the prompt again from the start, with the same subject, the same people and the same meaning. |

How much goes with the words is the level you chose in Settings: **Structure** sends your words and picture numbers, **Details** adds the names and choices, and **Pictures** adds small copies of the attached pictures.

The words you always include are added to every request, so you can write *always natural skin texture* once and forget about it.

## Saving the prompt

**Save as prompt** takes the text out of the box and stores it in the Prompts library. The sentences the studio added for your picks are taken back out first, so the saved prompt does not carry the identity of a person, a pose, an outfit or a place with it.
