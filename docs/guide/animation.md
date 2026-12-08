# Animation

Vollen Studio makes and edits short clips with the cloud services you enable. A clip leaves this computer, so the studio shows the destination and estimate and asks for permission before sending it.

## The Video page

**Animate** and **Edit video** are one page, called **Video**. It has three tabs at the top of the form: **Create video**, **Edit video** and **Motion control**. The Animate link opens Create video, and the Edit video link opens Edit video.

The form is on the left. The workspace is on the right, with **History** and **How it works**. On a phone the form comes first and the workspace follows under it.

Motion control is **Coming soon**. Its tab says what it will do, and it runs nothing and sends nothing.

## Make a clip

1. Open **Tools** and tap **Animate**. The page opens on **Create video**.
2. Check the **model card** at the top. It names the model and the service it runs on, with the price. Tap **Change** to open the video options and pick another service or model.
3. Add what you have. **Start frame** and **End frame** are two optional boxes. Each takes a picture from the **Gallery**, the **Library** or an **Upload**. **Add reference media** is a third optional box.
4. Write what moves in the **Prompt** box, in one line, and choose a camera move when it helps.
5. Check the settings grid and the estimate, then tap **Make clip**. Review the permission sheet before anything is sent.

### The mode follows the boxes

You do not choose a mode on Create video. What you fill in chooses it:

| What is filled in | The clip is made |
|---|---|
| Nothing | From words |
| A start frame | From the picture |
| A start frame and an end frame | From the first frame to the last |
| One or more reference pictures | With the same character |

A reference picture wins: the frames stay in their boxes but are not used while reference pictures are added, and the page says so. If no enabled service makes the mode the boxes ask for, the page keeps the mode it had and the line by **Make clip** says what is missing.

### Sound, and the settings grid

A model that has a sound switch shows **Sound on** or **Sound off** inside the prompt box.

Under the prompt is a grid of up to four settings: **Model**, **Aspect**, **Length** and **Resolution**. It shows only the ones the model has. The video options keep the rest, such as the service and the voices.

The defaults under **Settings → Everyday → New-video defaults** choose the initial service and model. They are starting choices, not automatic fallbacks: a failed provider is not silently replaced by another one.

## Edit a clip

Open **Edit video**, or open a clip in the Gallery and choose **Edit video**. The public build has two main edit choices:

- **Character swap** puts the person from a reference picture into a clip. Venice can publish Recast, Seedance and Seedance Flash for this choice.
- **Change with words** uses Grok edit. Describe what should change and what should stay the same.

The screen shows only engines declared by an enabled, ready service, and cloud engines are marked **Cloud · paid**. A saved draft reopens on the same engine when it is still available.

Under **More**, cloud services may also publish **Extend**, **Copy moves**, **Upscale clip** and **Sound**. The controls, input limits and lengths come from the selected service.

Grok edits accept at most 8.7 seconds of a source clip. For a longer source, choose whether to keep the start or the end; the original clip is not changed.

## Work with clips on this computer

The local FFmpeg service provides operations that do not use a generation model:

- **Trim** in the Videos library keeps a selected portion of a clip.
- **Frame** saves a picture from a chosen moment.
- **Join** combines selected clips in order.
- **Add sound** combines a clip with uploaded or Gallery audio. Choose the start time, volume, and whether to replace or mix with the clip's existing audio.
- **Title card** turns a few words into an animated card, encoded on this Mac. The words are written into the card by the chat service you set up.

These operations stay on this computer, apart from the words of a Title card. They appear only when FFmpeg is ready.

**Upscale clip** also has a free choice: the **Real-ESRGAN** upscaler of your ComfyUI. It appears under **Run on** as **This Mac** when ComfyUI has the Real-ESRGAN files, and you pick **2x** or **4x**. The clip is made bigger one short piece at a time, put back together, and its own sound is put back. It needs ffmpeg, and it refuses a clip longer than 120 seconds, or one that would come out with a long side over 16384 pixels, before it starts.

## Estimates and permission

Cloud prices can change. The line beside **Make clip** is an estimate based on the selected provider, engine, duration and resolution; the permission sheet repeats it. Per-service spending limits under **Settings → Advanced → Cloud spend** can refuse a request before it is sent.

Several cloud requests may run at once when their service allows it. Local work still follows the local queue.

## The clip afterwards

Finished clips appear in History and the Gallery with their provider, engine, duration, resolution and settled cost when one is reported. A clip can be copied to the **Videos** library for later editing or as a motion reference.

For reliable motion prompts, describe one action, say whether the camera moves, and name what should stay still. See the [prompt guide](prompt-guide.md) for examples.
