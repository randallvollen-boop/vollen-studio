# Prompts

The prompt library is a shelf of wording you like. It is the first thing Quick Create offers you, and the fastest way to get a good result twice.

You reach it two ways: the **Prompts** card of the **Libraries** tab, which says how many prompts are saved, and **Browse prompts** in the first step of Quick Create, which opens the same shelf without leaving the screen. The address of the shelf is `#prompts`.

## What is on the shelf

The shelf is a grid of tiles. Each tile holds a prompt: its **name**, and - when the prompt has one - the **picture** that stands for it. A tap on a tile **Uses** the prompt; the **⋯** button in its corner opens a short sheet with the first words of the prompt and a row of actions at the bottom: **Edit**, **Copy**, **More** and **Delete** (with one confirmation). **More** holds **Make picture** and **Use a gallery picture**.

| Action | What it does |
|---|---|
| **Use** | Opens Quick Create with the prompt in the box, as your own words |
| **Copy** | Takes the text to the clipboard, so it can be pasted anywhere |
| **Make picture** | Makes one picture of this prompt now (under **More**) |
| **Use a gallery picture** | Takes a picture you already made and lets it stand for this prompt (under **More**) |

**Use** is the shortest path: no starter picker in between, and the prompt lands in the box where you can change it. A tap on a tile is always **Use**; the small **⋯** button in the corner holds everything else.

The **⋯** in the header of the screen holds the two things that are done to the whole shelf: **Import prompts** and **Make prompt pictures**.

**Copy** copies the text silently. When the browser refuses the clipboard, the words are shown in a sheet instead, so that you can copy them by hand.

**Search** above the shelf filters it by name and by the words in the prompt.

Use **All**, **Pictures** or **Videos** to filter the shelf, and choose **Makes: Picture** or **Video** when you create or edit a prompt.

**New prompt** opens the editor:

| Field | Limit |
|---|---|
| Name | 80 characters |
| Prompt | 6000 characters |

A fresh install starts with ten examples, including *Portrait*, *Product shot*, *Landscape* and *Still life*. They are there to be replaced.

## Name or picture

The shelf can be read two ways, and you choose on this screen, under the search box:

| Setting | What the shelf looks like |
|---|---|
| **Name** (the shipped choice) | Small tiles of names, two or three across on a phone. The name is cut after two lines. |
| **Picture** | The picture that stands for each prompt, with the name under it. A prompt without a picture is a plain tile with its name on it. |

The setting is on every device that talks to the Mac: it is kept by the Mac, not by your phone. So the shelf reads the same way on the phone and on the desk.

## The picture of a prompt

A prompt may have one picture that stands for it. There are three ways to give it one:

- **Make picture** under **More** in the sheet of a tile: one picture is made of that prompt, now, and it stands for the prompt when it is ready. When this Mac has more than one engine that may draw a picture from words, the chips ask which one to use, and the choice is remembered for the next time.
- **Use a gallery picture** in the same place: you pick a picture you already made, and it stands for the prompt from then on.
- **Make prompt pictures**: the Mac makes a picture for every prompt that has none. This is described below.

A picture that stands for a prompt belongs to the job that made it. Delete that picture and the prompt is left without one - never with a broken image. The **Prompt pictures** filter in the [Gallery](gallery-and-recipes.md) shows the pictures the Mac made for the shelf.

## Making the prompt pictures

**Make prompt pictures** (in the **⋯** menu of the screen) queues one picture for every prompt that has none.

The line above the shelf says how far it has come, and only while the sweep is running:

> Making prompt pictures: 3 of 11

with a **Stop** button beside it. Tap **Stop** and the sweep ends there; the pictures that were already made stay.

The sweep is low priority, and it says so in what it does:

- it makes **one** picture at a time;
- it only starts the next one while the studio has nothing else to do, so the sweep never fills the queue with work of its own;
- a picture you ask for goes before the next picture the sweep makes. A picture that is already being made is not interrupted, but the sweep waits for you before it makes another one;
- it stops when every prompt has a picture, or when you tap **Stop**.

The pictures are made with the engine of the **Make pose picture** rule: the Klein engine when its files are on this Mac, and the Turbo engine of the Qwen model when they are not. They are always small portraits, and the words are your own, exactly as they stand on the shelf. The Advisor is not asked: the picture is made of the words you wrote.

The sweep keeps its place when the Mac restarts: it comes back on its own when it was running, and it stays stopped when you stopped it.

## Saving a prompt from Quick Create

In Quick Create, **Save as prompt** takes the text in the box and puts it on the shelf. The sentences the studio wrote for your picks are taken back out first, so the saved prompt does not carry the identity of a person, a pose or an outfit with it. What is left is your wording, which is exactly what you want to reuse. The sentences are only taken out when they are still at the end of the text: if you wrote more words after them, those words stay and the sentences stay with them.

## Using prompts

In Quick Create, the first step shows up to six of your prompts as chips. Tap one and its text drops into the box. **Browse prompts** opens the whole shelf as a grid, in the way you chose above: by name, or by the picture that stands for each prompt.

## Importing prompts from a web page

1. Tap **Import prompts** in the **⋯** menu of the screen, and paste a link to a public page with prompts on it.
2. Tap **Find prompts**. This can take up to a minute.
3. Read the list, untick anything you do not want, and tap **Save selected**.

Nothing is saved until you choose. Every entry arrives ticked, so the list is a proposal, not a decision.

How the reading works:

- The page is fetched by the Mac, not by a third party.
- The page text, never a picture, goes to MiniMax M3, which lists the prompts word for word. This happens whenever the MiniMax key is set on this Mac, and the Mac does not ask you first.
- Without a key for that service, a plain text scan is used instead. The sheet then says *(simple scan: check them before saving)*, because a scan is rougher.
- robots.txt is not consulted.

Only public addresses are fetched. To import from your own site on the tailnet or your home network, list its host name in `connectors.env`:

```text
STUDIO_MAC_IMPORT_ALLOW_HOSTS=my-site.<tailnet>.ts.net,intranet.example
```

Restart Vollen Studio after editing `connectors.env` so the new list is read.

## A good naming habit

Name a prompt after what it makes, not after where it came from:

- `Portrait - soft window light`
- `Product shot - ceramic on wood`
- `Outfit study - plain grey backdrop`

Six months later you will be glad.

## Where the shelf lives

| Thing | Where |
|---|---|
| Saved prompts | `<data root>/studio-mac.db`, the presets table |
| The picture of a prompt | The same table: the job that made it and the picture of that job |
| In the export zip | `prompts.json` |

The export writes each entry as its name and its prompt text, so the shelf travels with the pictures. The picture that stands for a prompt is not part of `prompts.json`: it belongs to the job that made it, and it travels with the pictures of the gallery.
