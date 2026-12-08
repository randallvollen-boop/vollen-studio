# Title card

A title card is a short animation that carries words: the name of a film, a mark that draws itself, a small chart, a thank you at the end. The **Title card** tool writes one from your words and makes it into a clip.

The card is written by the chat service the **Advisor** uses, so it needs the same key. The clip is made on this Mac, with ffmpeg, and lands in the Gallery like any other clip.

## Where it stands

| Part | State |
|---|---|
| **The card** | Working. Words in, a short card out, in a frame that cannot reach anything else. |
| **The writer** | The chat service the Advisor uses. It writes a small program that draws the card. |
| **The clip** | Working. Made on this Mac, silent, and kept in the Gallery. |

## The screen

| Part of the screen | What it does |
|---|---|
| The badge | Says where it runs: the clip is made on this Mac, and the words go out with your key. |
| The engine card | Names the chat service that writes the card. **Change** opens its options. |
| **What should the card say?** | Your words. The four ideas below it fill the box to start you off. |
| The shape | **16:9** for a wide screen, **9:16** for a phone. |
| **Write it** | The chat service writes the card, and it plays at once. |
| **What should change?** | One change to the card you have. |
| **Remix** | Writes the card again, with that change in it. |
| **Make the video** | Draws the pictures and makes the clip. |
| **Open in Gallery** | Takes you to the clip in the Gallery. |

On a phone the whole form fits in about a screen and a half, down to the **Make the video** button.

## Writing a card

1. Open **Tools** and tap **Title card**.
2. Read the engine card at the top. It names the chat service that writes the card. Tap **Change** to pick another service or model: it is the same choice the Advisor makes, and **Settings > Advisor** holds it too.
3. Tap one of the four ideas — **Title**, **Logo reveal**, **Simple chart** or **End card** — and the box fills with words that start the card off. Write over them as much as you like.
4. Pick the shape: **16:9** for a wide screen, **9:16** for a phone.
5. Tap **Write it**. Your words go to the chat service, so the studio asks you once. The card plays as soon as it is written.
6. Tap **Make the video**. The pictures are drawn, kept on this Mac, and made into a clip. The clip appears under the button, with **Open in Gallery**.

## Changing a card

Type one change into **What should change?** and tap **Remix**. *Make the words bigger.* *Use a warm background.* *Take the logo out.* The whole card is written again with that change in it, and it plays at once.

Remix needs a card to change. Write one first.

## The card is a small program

The chat service writes a little JavaScript that draws on a canvas. It has two things in it:

```javascript
const DURATION = 4;

function draw(ctx, t, w, h) {
  // Draw the whole picture again, every time.
}
```

`DURATION` is the length of the card in seconds, from two to ten. `draw` is called once for every picture. It is given the drawing context, the time in seconds since the card began, and the width and the height of the canvas in pixels. It must draw the whole picture again from nothing every time: a card is one picture after another, not one picture that is changed.

The card runs in a frame of its own. The frame may run scripts and nothing else, so it cannot read this page, your cookies or your files. A policy inside the frame stops it fetching anything from anywhere. If the program has a mistake in it, the frame says so in plain words and nothing is sent.

## The clip

| Thing | What it is |
|---|---|
| Size | 1280 by 720 pixels, or 1080 by 1920 for a phone |
| Length | Two to ten seconds |
| Pictures | Thirty a second |
| Sound | None |
| Made by | ffmpeg, on this Mac, for nothing |

The clip is a normal clip. **Edit video** and **Join** can use it, and it sits in the Gallery with the rest.

## When it does not work

| What it says | What to do |
|---|---|
| The chat service is not set up | Put a key in **Settings > Advisor**, and turn the service on. |
| The service is off | Turn it on in **Settings > Advisor**. |
| The words could not be written | Write them again, in fewer words. |
| The card has a mistake in it | The frame says so. Tap **Write it** again. |
| The clip could not be made | Look at the job in the queue: the words of it say why it stopped. |
| Drawing the pictures took too long | A card of ten seconds is three hundred pictures. Try a shorter card. |

## Good cards

- **One idea in one card.** A title card that names the film does not need a logo, a date and a strap line.
- **Short words.** The words are drawn on the card, so a long line has to be small to fit.
- **Stillness.** A card that fades, slides or draws itself in reads better than one that spins.
- **Leave room.** Words near the edge of the frame are cut off by some players.

## See also

- [Animation](animation.md): a picture becomes a clip.
- [Settings](settings.md): the Advisor, its service and its model.
- [Gallery and recipes](gallery-and-recipes.md): where the clip is kept.
