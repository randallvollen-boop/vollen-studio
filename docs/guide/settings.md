# Settings

Settings is where this Mac is told how to work. You reach it with the gear at the top right of **Tools**, and it stays at the address `#settings`. The first screen is a short list: four groups of summary rows. Every row carries a name, the value it has right now, and a chevron. A tap on a row opens the panel that changes it, in a sheet over the screen.

| Group | Rows |
|---|---|
| **Everyday** | **New-picture defaults**, **New-video defaults**, **Appearance**, **Time zone**, **Advisor**, **Describe**, **Express setup**, **First-run tutorial** |
| **Connections** | one row per service, the picture service first: the name and whether it is ready |
| **Storage** | **Storage** (what is used and the export) |
| **Advanced** | folded away until you open it: **Queue and waiting**, **Cloud spend**, **Folders**, **Import hosts**, **Models**, **Thumbnails**, **Error log**, **Settings file**, **Delete everything** |

Every change says what happened, in one line under the title: **Saving…**, **Saved**, **Restart required**, or the reason it was refused. A refused change puts every control back to the value this Mac holds.

The keys of the services are in [Connectors and keys](connectors-and-keys.md), and so is the file that holds the settings of the connectors. A picture service on another machine is in [Use a ComfyUI on another machine](use-a-comfyui-on-another-machine.md).

Below the four groups are two rows of their own: **This machine** and **About Vollen Studio ›**.

## Everyday

**Private carries to edits** keeps a new result Private when the picture or clip it starts from is Private; turn it off when an edit may be shared normally.

### New-picture defaults

The panel holds where a new picture is made and how big it is, and under **More** the settings that are set once and then left alone: the fast mode for reference cards, the pictures an edit may carry, the pose pictures and how this Mac makes a pose picture.

**Runs on** is the first choice: **This Mac** or **Cloud**. It says where a new picture goes before you choose anything else.

**Service** says which cloud service draws it, when **Cloud** is on. A service with no key saved for it is greyed out, and its tip says that no key is saved for it.

**Model** and **Quality** say which model of that service draws it and how well it does. They are there when the service offers more than one: OpenAI offers **GPT Image mini**, **GPT Image 2**, **GPT Image 1.5**, **GPT Image 2.5 Sunburst**, **GPT Image 2.5 Flare**, **GPT Image 2.6 Sunburst** and **GPT Image 2.6 Flare**, each of them at **Low**, **Medium** or **High**. A service with one model of its own offers no choice, and the rows go away.

On **This Mac** the choice is called **Engine**: **Turbo**, **Standard**, **Edit**, **Klein** or **Krea**.

The model and the size are one default: the picture you get when you do not choose. The size the Mac shows first is the one the server uses when a request carries no size, so the two never disagree.

An engine that cannot run here may not be the default: its chip is greyed out and the reason is written under the row, so a new picture never starts from an engine that cannot make one. When the files of a family are missing, every engine of that family is greyed out the same way, and the reason names the family to download.

**Shape** says what the picture looks like and **Size** says how big it is. The pixels of a size are in its tooltip, and the small **info** button beside **Size** shows the whole table, with the sizes this Mac has not made marked *not tested here*. **Custom** gives a width and a height of your own.

**Edits** says whether an edit follows its first picture or takes the size above: **Match the first picture** or **Use the size above**.

**Reuse** says what a picture you take again from the gallery keeps: **Same engine as the picture** (the engine that made it) or **My default engine** (the engine above). The words and the LoRAs of the picture come either way. A LoRA that does not fit the engine that was chosen is put back, and the screen says so.

**Fast mode for Quick Create** sets the speed LoRA of Quick Create.

### New-video defaults

The panel holds what a new clip starts from: the service that makes it, the model, the mode, the length, the resolution and the sound. It is one default, and it is kept on this Mac, so every device starts its next clip the same way.

**Service** says which cloud service makes the clip. Only the services that publish a clip are on offer, and a service with no key saved for it is greyed out: a clip cannot be made there.

**Model** says which model of that service makes the clip. A service that publishes every model and quality as an engine of its own shows two rows of chips, **Model** and **Quality**, the way the picture defaults do.

**Mode** says how the clip starts: **From words** or **From picture**. The models of one mode are the models of that one, so the row of models moves with the mode.

**Length** and **Resolution** say how long the clip is and how sharp it is. The choices are the ones the model publishes: a model that takes fifteen lengths does not get fifteen chips.

**Sound** says whether the clip is made with a soundtrack of its own. It is there for a model that has such a choice.

The Animate screen opens on these defaults. A choice made in Animate does not touch them: they belong to the operator. Without a service saved here, the Animate screen keeps the choices of the browser it runs in, the way it always has.

### The pictures an edit may carry

**Most pictures per edit** is a number from **1** to **16**. It is how many reference pictures one edit may carry on the render machine. Out of the box it is **3**. It waits under **More**, with the other settings that are used once.

| Number | What it costs |
|---|---|
| 1-3 | What this Mac has been measured at. Safe on a 32 GB Mac. |
| 4-6 | More memory and more time per picture. The time is learned from this Mac's own renders, so the estimate grows with it. |
| 7-16 | A heavy edit. It wants a Mac with memory to spare, and the time of such an edit is a guess until this Mac has made one. |

**Why three to begin with.** Three is what this Mac has been measured at, and it is what fits without swapping. More pictures need more memory and more time, and the time of a heavy edit is only a guess until this Mac has made one. Raise the number when the Mac has room for it: the studio learns the new time by itself.

The number is only half of the limit: the model says what it can take, and the smaller of the two numbers is what an edit may carry.

| Model | Pictures it may carry |
|---|---|
| **Qwen-Image 2.1** | 16 |
| **FLUX.2 Klein 4B** | 3 |
| **Krea 2** | 3 |

So an edit with **Edit** rides the Qwen model, which could take sixteen, but this Mac starts at three. An edit with **Klein** or **Krea** stays at three whatever the number says, because that is all those models take.

The screen says the limit in words: *Up to 3 pictures with Edit: remove one to add another.* When the engine changes to one that takes fewer pictures, the picks that do not fit are put back, and the screen says how many were put back.

The four slots of Quick Create - Character, Pose, Outfit and Location - and the source picture hold five pictures between them. Further pictures go in the **Reference pictures (optional)** step under them, up to this number. The limit is checked when the picture is made: a picture that waits in the queue keeps the pictures it was given, even if the number is lowered while it waits.

### Pose pictures

A **Pose** picture only lends a body position, so it does not have to be read at full size: it is read at a quarter of a megapixel before the encoder sees it. That costs a moment and saves a lot of memory.

**Shrink pose pictures** is on out of the box, and **Pose picture size** says how small: from **0.1** to **1.0** megapixels, the shipped size being **0.25**. The size only shows while the shrink is on. Both wait under **More**.

Turning the shrink off reads a pose picture like any other one - a megapixel. It is worth it on a Mac with 64 GB of memory or more, and it is not worth it on a 32 GB Mac.

The shrink is for the poses of the library. The picture a new pose picture is made from is a person, and it is read like any other picture, whatever this setting says.

### Poses

The **Poses** group says how this Mac makes a pose picture of its own - the plain mannequin in the pose of a picture that the **Make pose picture** button in the Pose library makes. It waits under **More**, beside the pose picture size.

A pose picture is made with a **plain mannequin**: the person in the picture is replaced by a smooth, plain light-grey mannequin in exactly the same pose. The stick figure needs a pose detector, and this Mac has none, so there is no choice to make here.

A mannequin keeps the person out of the pose. A pose picture only lends a body position, so it should not carry a face, hair or clothes along with it: the pose can then be used for any character.

**Engine** says which engine draws the pose picture. There is one chip for every engine of this Mac that may edit and can run here: **Klein**, **Edit** (the Qwen model) and **Krea**, when the files of that model are here. An engine that cannot run here is greyed out and the reason is written under the row. **Automatic** is on out of the box, and then this Mac decides: the Klein engine when its files are here, and the Qwen edit engine when they are not.

The engine you choose is the engine that draws. An engine that cannot run here is refused, with the reason it gives, and no picture is made with another engine in its place. Only **Automatic** lets this Mac choose for you, and it chooses between the Klein engine and the Qwen edit engine - never a third one.

The size of a pose picture is not a setting. It is the **Small** size of the shape of the picture the pose was copied from: a person standing gives a portrait, a person lying down gives a landscape. A big photo does not make a big pose picture.

**Pose prompt** is the words that go into the prompt of the pose picture. Leave it empty and the words this Mac ships with are used:

> Replace the person in image 1 with a smooth, plain light-grey mannequin in exactly the same pose: the same head angle, arms, hands, legs and weight. No face details, no hair, no clothes. A plain light background, even soft light. Keep the framing and the body proportions of image 1.

An empty box means the shipped words, so a later update of the Mac reaches you on its own. The box takes up to 2000 characters.

### Appearance

The **Appearance** chips (Auto, Light, Dark) are kept by this device alone: your phone keeps its own.

### Time zone

The **Time zone** chips say the zone the times are told in: **Eastern**, **Central**, **Mountain**, **Pacific**, **UTC** and **London**. The time of a job in the gallery - when it was made, when it began and when it ended - is written in it, with the zone in short form beside it (EST, CST, GMT). The Mac ships with **Eastern**.

### The Advisor

The **Advisor** panel carries the switch, the provider, the model, the style, what the Advisor is allowed to see (**Structure**, **Details** or **Pictures**), whether you are asked before every send, the most words an answer may have and the words you always include. The **Test** button asks the cloud model for one answer, so that two answers can be compared.

The **Provider** row names the four cloud services the Advisor may use: **MiniMax M3 (cloud)**, **Grok (xAI)**, **OpenAI** and **Venice**. Each one uses the key you have already saved for that service in **Connections**, so there is nothing else to set up; a provider you have no key for is greyed out and carries *no key* beside its name. When the provider you have chosen has no key, the Mac uses the first provider that has one instead, and the chip that is on says which one that is. The words of your prompt go to the provider you have chosen, and so do the small copies of the pictures when the level sends them. The **Model** row is another set of chips and shows only the curated vision models of that provider.

Under those fields, **Instructions** opens the parts of the instruction you may write yourself: the **Rules**, one best-practice box for every model this Mac knows (**Qwen-Image 2.1 best practice**, **FLUX.2 Klein 4B best practice**, **Krea 2 best practice**), the **Picture rules** and **Advanced craft** (realism detail, faces, skin, light, poses, hands, scenes with several people, removals). Each box shows the text this Mac ships with until you write your own, and **Reset** puts the shipped text back. A text that is the same as the shipped one is kept as nothing, so a later update of the Mac reaches you on its own. **Show the full instruction** shows the whole instruction as it would go out, with its length in words. The answer format, the privacy level, the edit and shape rules and the word limit belong to the Mac and cannot be edited.

The best practice of a model is what the Advisor writes for it: the **Qwen-Image 2.1 best practice** goes out for a Qwen request, the **FLUX.2 Klein 4B best practice** for a Klein one and the **Krea 2 best practice** for a Krea one. Each of them takes the place of the Qwen one whenever the request rides that model. The boxes are made from the models this Mac knows, so a model that is added later brings its own box with it.

What the Advisor sends, and what leaves the Mac, is written in [Connectors and keys](connectors-and-keys.md).

### Describe

The **Describe** panel in the same group has the same **Provider** and **Model** chips as the Advisor, but keeps its own choice. Describe sends its fixed question and one small copy of the picture to that vision model, and it is ready only when the chosen provider's key is saved.

### Express setup

The **Express setup** row runs the walkthrough again from the beginning. It is the same five steps a new install opens by itself with: **Welcome**, **This Mac**, **Services**, **Choices** and **What works now**, and it ends on the **About** sheet. It is written out in [Getting started](getting-started.md).

### First-run tutorial

The **First-run tutorial** row starts the tutorial that shows one of each reusable, one step at a time. It never opens by itself: the row starts it, and starts it again when it is done. It is written out in [Getting started](getting-started.md).

## Connections

One row per service. The row says the name of the service and whether it is ready: **Ready**, **Not working**, **Off** or **Not set up**. A tap opens the panel of that service.

**What each service can do** is the visible last row: it lists each ready service with the tasks it can do, and names services that are not ready with why.

The services that are **Not set up** wait under one folded **More services** line, together with **Custom providers**. The services that are in use stay at the top, where they are seen.

The **picture service** - the ComfyUI - comes first, because it is the one that is used. Its row is named **This Mac**, or **Your ComfyUI** with the host of the other machine. Its panel holds the **Picture service** group: the **Address** of the service and the **Test connection** button beside it. The button tries the address that is in the field, not the one the studio runs with yet, so an address may be tried before it is saved. It says what came back: the service answered, the address is not on your own network, nothing answered, the answer took too long, the secure connection failed, the token was refused, it is not ComfyUI, or a node or a model is missing.

Under it is the **Token**: whether one is saved, and the buttons that add, replace or take it away. The token lives in the macOS keychain. It is never shown again.

A change in a service is used the next time the studio starts. The panel says so, and the line under the title says **Restart required** when a change is waiting.

Every other service has a panel of its own: the switch, the address, the model, the key and the **Test** button. The key is **Set key** when there is none and **Replace key** when there is one, and saving a key turns the service on: the switch follows the key, so there is nothing else to look for afterwards. The line under the title says **Saved. Restart required.** when the service has to start again before the key is in use, and **Saved. In use now. Press Test to check it.** when it does not. **How long it may take** waits under **Advanced** inside that panel, because it is a setting for the rare day.

A cloud service that has more than one model holds a **Models** group as well. One row per model: its name, what it is for - **Pictures**, **Edits**, **Video**, **Advisor** or **Describe** - and what one of them costs. Untick a model and it is not offered any more: not in Quick Create, not in Animate, and not among the chips of the Advisor or of Describe. Unticking every model of a service turns that service off for the work it was chosen for.

**Check prices** asks the service what its models cost today and shows that beside the name. The answer is not kept: it is gone when the screen is closed. The price of a job is still the price this studio knows, and the spend limits hold that price.

A model the service has but this studio does not know how to make waits greyed under **Not set up in Vollen Studio**. It may not be picked: adding one is a change of the service's manifest, not of this screen.

Every browser request must name this studio in its `Host` header. Loopback
hosts and `*.ts.net` Tailscale Serve names are accepted automatically. If a
trusted reverse proxy uses another name, add it to the optional comma-separated
`STUDIO_MAC_ALLOWED_HOSTS` environment setting (names only, without schemes or
ports). Do not add public or untrusted names.

When the picture service is on another machine of your own, the row names it, and the folders of that machine are not shown under **Advanced**: the models and the LoRAs are installed on the ComfyUI machine.

## Storage

The **Storage** panel says how much room is used and how much is free, and holds the counts of pictures, videos, prompts and library pictures. **What is in it** counts what an export would take before you export it. **Export all media (.zip)** takes everything.

Under **More** are the paths and the room kept for pictures: the data folder, and the **Room kept for pictures (GB)**, which may be changed.

**Delete everything** is a row of its own under **Advanced**, in red, because it cannot be taken back. Its panel says what would go (**What would go**) and asks you to type `DELETE` before it removes anything.

## Advanced

Advanced waits folded, because its rows are rarely wanted. Open it and each part is a row of its own, and a tap opens the panel of that part.

| Row | What is in it |
|---|---|
| **Queue and waiting** | how many pictures may wait |
| **Cloud spend** | what the cloud may cost: the most per video and per month for each service, and the cap for the month |
| **Folders** | where the pictures are written, the folder of this studio, and where the models are kept |
| **Import hosts** | the hosts a picture may be fetched from |
| **Models** | the model families and their files: which are there and which are missing |
| **Thumbnails** | the sweep that draws a picture for everything that may have one |
| **Error log** | the file, its size, **Download** and **Clear** |
| **Settings file** | the file the settings live in: **Copy path** |
| **Delete everything** | the way out of it all: it asks you to type `DELETE` before it removes anything |

The error log is one file with the errors only, capped at 5 MiB. The download is sanitized again on the way out: no path, no key and no prompt ever reach it.

### Thumbnails

**Populate thumbnails** draws a picture for everything that may have one and has none: the saved prompts, then the poses in words, then the expressions. It is the same sweep the shelves use: one picture at a time, only while the studio is quiet, and never in front of a picture you asked for. The line under the button says how far it has come (*Making thumbnails: 3 of 14*), and a **Stop** button ends it there; the pictures that were already made stay. A thing that has a picture is never drawn again.

The **Models** panel lists the model families and their files: which are there and which are missing. A family whose files are not there yet - the FLUX.2 Klein 4B files, the Krea 2 files - is listed there with the size, the source and the checksum of every file that is missing. When the picture service is on another machine, the group says *Install on the ComfyUI machine* instead of *Download the files to this Mac*. The families that are known but not wired at all wait under **More models (not installed)**. It is written out in [Connectors and keys](connectors-and-keys.md).

The **Folders** panel holds three paths: where the pictures are written, the folder of this studio inside it, and where the models are kept. The last one is the folder your own LoRAs live in, under `loras/studio-mac/`. It is `~/ComfyUI/models` unless you have moved it. A change is written to the settings file and takes effect the next time this Mac starts.

When the picture service is on another machine, those folders are on that machine, and the models and the LoRAs are installed there.

## This machine

Just above **About** there is one small row, **This machine**. It opens to the facts of the machine: the chip, the memory of the render machine, the free room of the volume that keeps the models, and the version of ComfyUI - **Not reported** when the service does not say one. Under them comes every model family, with the sizes: which files of each size are there, how large the files that are there are (**Small**, **Medium**, **Full** or **Not known**), and the size this machine should use. The two are told apart: a size that is recommended is never shown as one that is installed, and a size whose file names are not known yet says so.

When ComfyUI is remote, these facts come from that machine, the model files are on that machine, and the row says **Install on the ComfyUI machine**.

The numbers are read from the machine itself, and they are defaults and not locks: **Most pictures per edit** and **Shrink pose pictures** under **Everyday > New-picture defaults > More** may be changed at any time. The page [Choose your model](choose-your-model.md) says all of it in words, with the table that follows from your machine, the folders the files go into and the hashes they must have.

## About

The last row of the Settings screen is **About Vollen Studio ›**. It opens a sheet that holds:

- the name, the words under it and the version of the code that is running (the short commit);
- the licence in one paragraph, and a link to each licence text in full;
- the trademark notice;
- **Support the project**: a line saying what support is for (funding the research and small projects), a Ko-fi button, a PayPal button, and the PayPal code to scan with a phone;
- **For business use:** the address where a commercial licence is asked for.

These support links live here in **About** only; they do not push the Tools or Settings lists down.

Nothing is asked for, and nothing opens on its own. The sheet is there when you want it.

The two licence files sit beside this guide: `LICENSE` (PolyForm Noncommercial 1.0.0) and `LICENSE-TRIAL` (PolyForm Free Trial 1.0.0). The Mac serves them as plain text, at `/about/licence` and `/about/licence-trial`.

The licence in short: free for personal, hobby, research and nonprofit use; a business may try it for 32 days; any other use - including white-labelling, paid hosting or resale - needs a commercial licence, and the terms and the price are agreed per use. Write to [randy@vollendata.com](mailto:randy@vollendata.com).
