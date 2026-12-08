# Reference cards

A reference card puts one person in several poses on one sheet. It is the fastest way to build a consistent set: the same face, the same hair, the same clothes, turned around.

## Making a card

1. Pick the picture the card is made from: **Gallery**, **Library** or **Upload**.
2. Open the gear (**Picture options**) and pick a **pose template**.
3. Under **More** in the same sheet, turn **Fast mode** on if you want it. It is a single switch, and fast mode is about 3x quicker.
4. Tap **Make card**.

The card runs in the background. The status line tells you where it is: *Laying the poses out…*, then *Pose 3 of 4: Profile… · 12:04 · about 10 min left*, then *The card is ready*. The time that is left comes from the same estimate as the line before the card starts, and it counts the poses that are still to come. **Cancel** stops it while it runs.

If the Mac stops answering, the screen says *Connection lost. Your Mac may still be working.* and offers **Check again**. The card keeps going, and the screen keeps looking for it. The card is remembered, so that leaving the screen and coming back finds it again.

## Making a card from pose pictures

Instead of a named template, a card may be made from **pose pictures**: the mannequins and poses of the Pose library.

1. Pick the picture of the person, as usual: **Gallery**, **Library** or **Upload**.
2. Tap **From pose pictures**, then **Choose pose pictures**. Pick two to nine pictures from the Pose library, in the order they should stand on the sheet. The sheet stays open while you pick, and **Done** gives the picks back.
3. The layout of the sheet follows how many you picked: two of them stand side by side (2×1), three or four in a grid of two (2×2), five or six in a grid of three (3×2), and seven or more in a grid of three by three (3×3).
4. Tap **Make card**.

Every panel is an ordinary card pose: the person of the card is drawn in the pose of the picture, and the picture lends the body and nothing else. The face, the hair, the skin tone, the body shape and the clothes stay those of the person in image 1.

The pose picture is read small, the way every pose picture is read: it lends a body position, and it is not a portrait. The finished panels are laid out on the sheet exactly as the panels of a named template are, with the name of the pose under each one.

## The one-picture character sheet

A card may also be made in **one render**. A shipped skeleton sheet draws five views at once; any other picture in the Pose library may instead guide one pose.

1. Pick the picture of the person, as usual: **Gallery**, **Library** or **Upload**.
2. Tap **One picture (sheet)**.
3. Tap **Choose pose** and pick any picture from the Pose library. The full-body sheet is picked for you at first. A Pose Maker picture works as a single pose too. An ordinary photo or upload is allowed, but the screen warns that it may be copied instead of followed.
4. Under **Extra words** you may say anything else the sheet should show: *she wears a black hoodie*.
5. Tap **Make card**.

The pose is image 1 and the person is image 2. With either shipped sheet, the model puts the person into all five views, aligns them, and puts them on black. With a Pose Maker picture or another single pose, it draws the character once in that pose and does not ask for five views.

The choice is greyed when this Mac cannot draw the sheet, and it says why: *Needs the PoseStudio LoRA in the ComfyUI loras folder.*, or *Needs Qwen Image 2.1 on this Mac.* The LoRA of the pose sheets is a file of the picture service, and the sheet is drawn with it.

Two pose sheets ship with the studio, and they are in the Pose library from the start:

| Sheet | What it is |
|---|---|
| **Full-body turnaround (5 views)** | The whole body: front, three-quarter right, side right, back, three-quarter left |
| **Head turnaround (5 views)** | The head and the shoulders alone, in the same five angles |

They are skeletons, drawn by the studio itself: the limbs in the colours of OpenPose, the joints as dots, on black. The person in them is nobody — it is a stand, and the picture of the operator is the one that is drawn in it. Any Pose-library picture may be used; only these two shipped sheets get the five-view instruction.

One render draws the whole sheet, so the sheet costs about the time of one pose. The five views are drawn by the model in one go, so the sheet is close but not exact: the hands and the folds of the clothes are the model's own. A card that draws every pose on its own is the exact one.

## Which way to make a card

There are four ways, and they are made for different moments.

| What you want | What to use |
|---|---|
| The same person turned around, the same way every time | A **pose template** |
| The same person in poses you already own | **From pose pictures** |
| The whole sheet of views in one render | **One picture (sheet)** |
| Pictures you already have, put on one sheet | The **card builder** |
| One render, and the time now | The **shipped prompts** below |

The named templates and the pose pictures both draw every pose on its own, so the sheet is exact and the face stays the face. They cost one render per pose: about four to six minutes each, so a 2×2 card is about 16 to 24 minutes and a 3×3 card about 36 to 54 minutes.

The one-picture sheet and the shipped prompts are the quick ways: one render, one sheet, about five minutes. The figures are drawn by the model rather than by a render of their own, so the sheet is close but not exact: the hands and the folds of the clothes are the model's own. Use them when the time matters more than the last detail, and when a sheet that is *nearly* the same is enough.

## How long it takes

A pose is an edit with one picture, so a pose takes about **5 minutes** with the fast mode on, and about **14 minutes** with it off.

| Pose template | Poses | Time |
|---|---|---|
| Standard 2×2 | 4 | about 16 to 24 minutes |
| Standard 3×3 | 9 | about 36 to 54 minutes |

The screen shows this estimate before you start, and it learns from the renders this Mac has finished. The total sits next to the **Make card** button, and the time for one pose is a short line under the choices:

> about 16-24 min
> 4-6 min per pose.

## The shipped standards

**Standard 2×2** holds four poses: Front, Three-quarter, Profile, Back.

**Standard 3×3** holds nine: Front, Three-quarter, Profile, Back, Three-quarter right, Profile right, Face close-up, Sitting, Walking.

Both use the same background text: a plain light grey studio background, even soft light, same person, same face, same hair and same clothing as the reference picture, photorealistic.

## The two ways a card is made

| Mode | What it does |
|---|---|
| **One per pose (best)** | One render per pose, then the poses are laid out on a sheet |
| **Fast: one picture** | A single render that already contains the poses |

The fast mode takes about five minutes in total. The per-pose mode is the one worth waiting for, because each pose is drawn on its own.

## The two shipped prompts

Two prompts ship with the studio for the work of the cards and the poses. They live on the **Prompts** screen, and they are the one-render way of the two paths above.

| Prompt | What it does | Pictures |
|---|---|---|
| **Reference sheet from mannequins** | Draws the person of image 1 in the poses of the mannequins of image 2, on the same layout and the same scale | 2 |
| **Mannequin reference sheet** | Turns every figure of image 1 into a plain grey mannequin, in the same pose and the same place | 1 |

**Reference sheet from mannequins** is the quick way to the same sheet a card from pose pictures makes: pick the picture of the person, pick the sheet of the mannequins, and the model draws the person in every pose at once.

**Mannequin reference sheet** is the quick way back: it turns a finished sheet of a person into a sheet of mannequins, which may then be cut into poses.

Both are quicker than the paths that draw every pose on its own, and both are less exact: the figures are drawn by the model rather than by a render of their own.

The two prompts are seeded once, when the studio starts for the first time. A prompt of your own that carries the same name is never written over.

## Cutting a card back into poses

A card is a sheet of poses, and a sheet of poses may be cut into poses again. In the **Pose** tab of the Libraries screen, tap **Make pose picture** and then **From a reference card**.

1. Choose the card: **Gallery**, **Library** or **Upload**.
2. Open the gear (**Picture options**) and choose how it is cut: **2×1**, **2×2**, **3×2**, **3×3**, **1×4** or **4×1**. The Mac suggests one: the layout of the card the picture came from, and otherwise the shape of the picture - a tall picture is a column of four, a wide one a row of four, and a square one a grid of four. The preview shows the lines of the cut, and the choice is yours to change.
3. Under **More** in that sheet, if the card is already made of mannequins, turn on **The card is already mannequins: save the panels as poses**. The panels are then saved as they are, and no render is made at all.
4. Tap **Make poses**.

The panels are cut on this Mac, with no model and no render. A card that the studio laid out itself is cut where its poses stand: every panel is the pose itself, without the gutter between the poses and without the label under them. Any other picture is divided into equal cells, read from the left to the right and from the top to the bottom. Every panel then becomes a pose picture of its own, made by the pose maker of this Mac - one edit job for each panel, at the small size of the shape of the panel.

The poses are named after the card, one number apart: *Mara card pose 1*, *Mara card pose 2*. They are kept in the Pose library, and each one keeps the job that made it as its parent.

The work goes as one block: every panel of the cut is taken into the queue at once, behind the work that is already there, and the line says where it stands - *Pose 2 of 4*. A block that does not fit in the queue is not taken at all, so a cut is never half made. **Stop** stops the cut, and a cut that was stopped stays stopped when the studio starts again. If the studio stops in the middle of the work, the cut is found again when it starts, and the panels that are done stay done.

## Editing a pose template

Tap **Pose templates** at the top right of the Reference card screen. Every template has a small **⋯** at its end, and it holds **Edit**, **Copy** and **Delete** (the last one is red, and it asks once more). The **New** button at the bottom asks how the new template is made.

| Field | Limit | What it is |
|---|---|---|
| Name | 60 characters | The name on the chip |
| Layout | 2×2 or 3×3 | How many poses the sheet holds |
| How it is made | One per pose, or Fast | The mode above |
| Background | 600 characters | The shared setting for every pose |
| Pose N | 40 characters | The label printed under the pose |
| What to draw | 600 characters | The instruction for that one pose |

Changing the layout resizes the pose list to match: four cells for 2×2, nine for 3×3.

A standard worth keeping for yourself might be a set of head-and-shoulders angles for a product shot, or full body poses for a fashion sheet. Copy the shipped one, edit the cells, and you have your own.

### Filling a cell from a pose in words

Every cell of a template has a small **From word poses** button. It opens the list of the poses in words of the [Pose library](libraries-outfits-poses.md), and the pose you choose fills the cell: **Pose N** gets the name of the pose, and **What to draw** gets its words. You may change both afterwards.

The link is a copy, not a live one: a pose in words that is edited later does not change a template that was made of it.

### A template made of word poses

**New** asks how the new template is made. Choose **From word poses**: pick four or nine poses in words, in order, and a new template is made of them: the layout follows the count (2×2 for up to four, 3×3 for up to nine), and the cells that no pose filled keep the text of the shipped standard of that layout. The template is called **Word poses 1**, and the name may be changed before it is saved.

## The card builder

The card builder is a different tool with a different job: it takes up to nine **existing** pictures and arranges them on one card. Nothing leaves the browser until you save. It is the way to **merge photos into a card**.

| Control | Choices |
|---|---|
| Layout | 2 × 2 or 3 × 3 |
| Shape | Square or Portrait |
| Layout (folded away) | Space between pictures: 0 to 32 pixels, 12 by default. Background: White, Black or Grey |

An empty cell shows one thing only: **Choose picture**, which offers the Gallery and the four libraries. **Clear**, the **Zoom** slider and the label appear once the cell holds a picture. One line above the grid says *Drag a picture to move it.*

**Clear** takes a picture out of its cell and offers **Undo** for five seconds, so a slip of the finger costs nothing.

Switching between 2 × 2 and 3 × 3 keeps the pictures that the smaller grid does not show. They come back when you switch again.

The cell is 768 pixels wide. A square cell is 768 tall, a portrait cell 1152 tall, and the screen tells you the exact size of the finished card. Until a picture is chosen, a short line stands in for the empty preview.

**Save to Gallery** writes the card into the gallery as one picture, ready to use as a reference.

## A card waits its turn

The Mac makes one picture at a time, and a card is a run of pictures. The poses of a card are taken into the queue together, as one block: they wait behind the work that is already there, and no later job slips in between the poses of a card.

The progress line says where the card stands while it waits:

> Waiting · 2nd in line · about 9 min · Pose 1 of 4

When the first pose starts, the line counts the poses that are done and the time that has gone by.

**Cancel** stops the whole card. Every pose that waits leaves the queue at once, and the pose that runs is stopped where it is.

A card needs room in the queue: a 3 × 3 card takes nine places at once, and a 2 × 2 card takes four. When the queue cannot hold the whole card, the Mac answers *This Mac already has 12 pictures waiting. Cancel one or let one finish, then try again*, and the card is not started at all. Half a card is never made.
