# Gallery and recipes

The Gallery holds everything the Mac has made, and anything you upload to it. It is also where every picture keeps the notes that let you make it again.

## The grid

The newest pictures are at the top. Each tile shows a thumbnail, when it was made, and its state: *Making…* while it runs.

A picture that waits for its turn says where it stands:

> Waiting · 2nd in line · about 6 min

The place is counted from the front of the queue, and it closes up as soon as a picture before it is cancelled or finished. The time is an estimate, not a promise.

The grid looks at the Mac again every few seconds while something is being made, so the waiting tiles keep up with the queue on their own. Only the page you are on is looked at again.

**Upload** adds a picture from your phone. It becomes a gallery entry of its own, ready to edit, crop or describe.

**Show private** shows the Private pictures and clips, which are hidden by default. The same tick sits at the top of every "Choose from the gallery" sheet, and the two stay in step for this visit. Anything made from a Private pick is Private too.

## The pages

The grid shows one page at a time. Thirty pictures come with each page. Under the grid a pager says where you are:

> ‹ Previous   Page 2 of 7   1 … 2 3 4 … 7   Next ›

The numbered buttons turn to any page. The gaps (…) stand for the pages that are not shown: the first page, the page you are on, the two beside it and the last one.

The pager is hidden when there is only one page: there is nothing to turn to. Turning the page brings the top of the grid back into view, and the filter you chose stays as it is.

The Mac remembers the page you were on, so coming back from Quick Create lands on the same page.

### How many pictures a page holds

One page holds thirty pictures: enough to fill the screen, small enough to turn quickly. It is not a setting - there is nothing to choose in [Settings](settings.md).

## Didn't finish and All jobs

In **Gallery**, the **Didn't finish** filter shows failed or stopped jobs and their reasons. **All jobs** shows the job list, including jobs without a finished picture or clip. Open **Job details** to read the reason and use **Try again** for another attempt.

## Failure notices and Job details

A failure notice appears whichever screen you are on, so you do not have to stay on the screen that started the job. Open the job's details to see why it failed. **Attached** shows thumbnails of the pictures used in the job, so you can check the inputs as well as the reason.

## Recipe takes, pause and compare

In **Recipe**, a card keeps its completed results as **takes**. Turn on **Pause after this card** to review its result before the next card runs. **Compare** shows the takes together; choose **Keep this one** for the result you want to use. When the recipe says **Waiting for you**, choose **Continue** to carry on rather than starting the finished cards again.

## The queue in the header

The small button in the header is the **Queue**.

This Mac makes one picture at a time. The pictures you ask for wait their turn, in the order you asked for them.

While something is being made, the header of every screen shows a small button:

> 1 running · 3 waiting

Tap it and a sheet opens with every job that runs or waits. Each one shows a thumbnail (or the name of the tool), the first words of the prompt, and where it stands:

> Running · 2:14
> 2nd in line · about 6 min

Every job in the sheet has a **Cancel** button. The small **⋯** in the header of the sheet holds **Cancel all waiting**, which clears the queue in one go, after it asks you to confirm. The picture that is running goes on: only the waiting ones are cancelled.

Tap a job - a row of the queue - and the sheet shows its details in place of the list, with a **Back** that returns to the queue: how long it has been going by, how much of it is left, and then the numbers of the run under **Details** (the tool, the service, the engine, the size, the seed, the references and the LoRAs). The prompt is folded away under **Prompt**: your own words, and they stay on this Mac. The **Attached** part shows the pictures that went into it, one by one: the two people of a picture with two of them are told apart as **Character 1** and **Character 2**. The sheet follows the job while it runs, and says **Done** with the real time when it is finished - **View** then shows it in the Gallery. While the job is still running there is a red **Cancel** instead.

The queue holds 12 waiting pictures. The one that runs is not counted. When the queue is full, the Mac answers *This Mac already has 12 pictures waiting. Cancel one or let one finish, then try again*, and nothing is lost.

## Favourites

The star on a tile, and the **Favourite** action in the viewer, keeps a picture where you can find it again. The **Favourites** chip above the grid shows the favourites of the page you are on, and the line under the chip says so.

Favourites are saved on this device. They live in the browser of the phone or computer you used, and they do not travel to another device or into the export zip.

## The ComfyUI folder

The **ComfyUI** chip above the grid shows the pictures ComfyUI wrote into its own output folder, newest first. The folder this studio writes in is left out: those pictures are in the gallery already. Each tile says which folder the picture lies in. Tap a tile to open it, with its name, its folder, its size and the day it was written, and **Add to gallery** brings that picture into the gallery as a picture of its own, ready to edit, share or delete. The ComfyUI folder is only read: nothing is written in it, and the pictures stay where ComfyUI left them.

## The prompt pictures

The **Prompt pictures** chip above the grid shows the pictures this Mac made for the saved prompts - the ones that stand for a prompt on the shelf. They are kept out of the gallery itself: they belong to a prompt and not to a picture of their own, and the gallery is for the pictures you made.

The line under the chip says so:

> The pictures that stand for the saved prompts. They are kept out of the gallery itself.

Deleting one of them takes the picture away from the prompt as well, and the prompt is left without one - never with a broken image. The [Prompts](prompts.md) screen is where new ones are made.

## The viewer

Tap a tile to open it. Only a picture opens the viewer: a job that has no picture yet says what it is doing on its tile instead.

| Action | What it does |
|---|---|
| **Close** | Closes the viewer |
| **Edit** | Opens Quick Create with this picture as the source of an edit |
| **Details** | Opens the recipe, with **Share** and **Download** for the original file (on a phone, pressing the picture itself also shares or saves it) |
| **To library** | Copies the picture into Character, Pose, Outfit or Location |
| **Favourite** | Keeps the picture where you can find it again |
| **Delete** | Removes it for good, after one confirmation |

A picture or clip made from another one shows a **Made from** line under it; tap it to open the original (a Private original stays hidden, and does not open, unless Show private is on).

A picture that is still being made offers **Cancel** instead of **Delete**. You can stop a running render, and you can only remove a finished one.

**Cancel** on a picture that is still waiting takes it out of the queue straight away. It is never sent to the picture service, and the pictures behind it move up.

**Edit** is the shortest path to a variation. The picture becomes the source of the next job, the engine switches to Edit, and the prompt box is yours to write in.

**Previous** and **Next** move through the pictures of the page that is on now, without going back to the grid first. At the end of the page they turn the page for you: the last picture of one page leads to the first picture of the next.

## The recipe

**Details** opens the recipe of one picture: everything needed to make it again. The sheet is a short one: the name of the picture on top, a **×** at the right, and three actions in a row at the bottom - **Reuse**, **Share** and **Download**.

| Row | What it holds |
|---|---|
| Prompt | The exact text that was sent, with a **Copy** button |
| References | Thumbnails of the pictures that went in |
| Picture ID | The short form of the id, with a **Copy** button |
| Engine | Turbo, Standard, Edit, or the service that ran it |
| Size | The width and height of the result |
| Seed | The seed, with a **Copy** button |
| Steps | How many sampling steps ran |
| Speed LoRA | On or Off |
| LoRAs | Your own LoRAs, and how hard each of them pushed |
| Made | When the job was created, in the time zone of **Settings > Everyday > Time zone**, and how long ago that was |
| Started | When the render began, in the same time zone |
| Finished | When the render ended, in the same time zone |
| Took | How long it ran |

A picture that came from outside this studio (an upload, a crop, or something imported from the old studio) says *Made outside this studio* at the top.

### A picture with no recipe

A picture that was uploaded, or made before the studio kept recipes, has no prompt, no seed and no engine to show. The sheet says so in one line:

> This picture has no saved recipe (it was uploaded or made before recipes were kept.)

There is no **Reuse** on that sheet, because there is nothing to reuse. There is **Edit** instead, which opens the same picture in Quick Create.

## A toy's night adventure

A toy's night adventure is a short movie made from photos of one toy taken in several spots: the end table, the curtain, the curtain rod, the tree.

Take 2 to 6 photos, keep the phone in the same orientation and the toy in the same pose in every one of them, and make sure the light is good.

Put the photos in the Gallery, or save them to the library, so the Agent can find them.

Every leg of the adventure is one Clip card: the mode is **First + last** (the capability is first_last) and the engine is grok-imagine-video-1.5.

The start frame is stop N and the end frame is stop N+1 (each an input of the card: a start_frame and an end_frame taken from the Gallery or the library), so three stops make two legs and four stops make three.

Each leg is 5 seconds long, at 480p or at 720p: 720p looks better and costs more.

The words of a leg say what the toy does between the two stops: "The same small elf doll, unchanged, <move> from where it starts to where it ends. The camera holds still. Smooth, natural motion."

The moves are climbs, jumps, parachutes, slides, floats on a balloon, and rides a toy train.

The last card is one **Join** card: its inputs are the Clip cards in the order you want them played, each as a source video taken from that card (two to ten of them).

It costs about $0.40 for each 5-second leg at 480p and about $0.70 at 720p, so a four-stop adventure is about $1.20 to $2.10.

If one leg looks wrong, remake only that card: the other legs stay as they are.

You can also ask the Agent for it in one line: "Make a toy adventure from my last 4 photos".

**With ChatGPT: caught in the act**

ChatGPT makes no clips, so each leg of the adventure becomes one still "action shot" instead of a movie.

Every leg is one Picture card on **Photo edits** with OpenAI: the capability is **edit**, the engine is openai_26s_medium (GPT Image 2.6 Sunburst · Medium, about $0.06 a picture), and the inputs are the two reference_image pictures of stop N and stop N+1.

The words say: "Caught in the act: the same small elf doll from these photos, unchanged, halfway through <move>, in this same room. A candid photo, as if snapped by surprise, with a little motion blur."

The result is the real stop photos and the action shots, in order, as a photo story: there is no **Join** card.

A four-stop story is about $0.18.

With both services on, the Agent asks whether you want the animated movie (Grok) or the photo story (ChatGPT).

## Reuse

**Reuse** sends the whole recipe to Quick Create and closes the sheet. What comes back:

- the prompt, in the box, as your own text so the picks cannot overwrite it;
- the source picture, if the picture had one;
- the library pictures it used, back in their Character, Pose, Outfit or Location slots;
- the words of the pose, when the picture was made with a pose in words;
- the engine, the size, the seed and the speed LoRA, but only the ones this Mac still offers;
- your own LoRAs, back with the strength each of them had, when they are still in the library and they fit the engine.

From there you change one thing and generate. That is how you explore a picture without losing the frame you liked.

Which engine a reused picture keeps is yours to choose: **Settings → Everyday → New-picture defaults** → **Reuse** says whether it keeps **Same engine as the picture** or **My default engine**.

## Export everything

Settings → **Storage** has **Export all media (.zip)**.

The zip contains:

```text
gallery/2026-11-21-140233_a1b2c3d4_0.png
libraries/character/Ana-front_9f8e7d6c.png
prompts.json
```

`prompts.json` holds the name and the text of every saved prompt. The zip is built in a temporary folder and removed straight after it is sent.

## Delete everything

Settings → **Advanced** has **Delete everything**, with **Delete all pictures**. It deletes every gallery picture this Mac owns, and you have to type `DELETE` to confirm. A checkbox adds the Character, Pose, Outfit and Location libraries, and the reference videos, to the deletion.

Two things to know:

- The deletion is refused while a picture is still being made. Wait for the job to finish.
- Pictures that came from the old studio are not deleted. They stay in their own folder, and only the reference to them goes.

Export first. There is no undo.

## Where the gallery lives

| What | Where |
|---|---|
| Pictures the studio made | `<data root>/artifacts/<job id>/` |
| Thumbnails | `<data root>/runtime/thumbnails/` |
| Database rows | `<data root>/studio-mac.db` |

Every job is private to this Mac.
