# Troubleshooting

Every failure the app reports carries a stable code and a plain sentence. This page lists the ones you are most likely to meet.

## First, look at Settings

Settings is a list of summary rows. **Connections** says whether every service is ready, **Storage** says how much room is free, and **Advanced → Models** says which model files are present. A tap on the row of a service opens its panel, where a **Test** button asks the service whether it is answering.

The error log is at `<data root>/logs/errors.log`. It holds errors only, is capped at 5 MiB and is never rotated. **Advanced → Error log** downloads it.

## The Mac is busy

The Mac makes one picture at a time, but the next request is not refused: it waits its turn. The header shows *1 running · 3 waiting*, and tapping it opens the queue.

- The waiting pictures are shown in the order they were asked for.
- **Cancel** on one job takes it out of the queue at once. The pictures behind it move up.
- **Cancel all waiting** clears the queue, after a confirmation.
- A card is one block: its poses wait together, and cancelling the card cancels every pose.

The queue holds 12 waiting pictures. When it is full:

> This Mac already has 12 pictures waiting. Cancel one or let one finish, then try again.

Nothing is lost when this happens: the picture that was asked for is not taken, and it can be asked for again once there is room. A card that does not fit is not started at all.

Removing a picture that is still being made is still refused:

> This picture is still being made. Cancel it first.

The same answer comes when you try to purge the gallery while a job is running or waiting.

## The picture service is not ready

> The picture service on this Mac is not ready.

ComfyUI is not answering, or it is missing a node the graph needs. In order:

1. Check ComfyUI is running on `127.0.0.1:8188`.
2. Check it answers: `curl -s http://127.0.0.1:8188/system_stats`.
3. Check it carries these nodes: `UnetLoaderGGUF`, `QwenImage21Cache`, `TextEncodeQwenImage21`, `CLIPLoader`, `VAELoader`, `SaveImage`, and either `KSampler` or `SamplerCustom`. A Turbo render also needs `ManualSigmas`. A Klein render needs the nodes of its own template (`CLIPLoaderGGUF`, `EmptyFlux2LatentImage`, `Flux2Scheduler`, `CFGGuider` and the rest), and a Krea render needs `CLIPLoaderGGUF` and `TextEncodeQwenImageEditPlus`.
4. In Settings, open **Advanced → Models**. A model marked Missing is the reason.

## A Qwen-Image 2.1 model will not load (qwen_image21)

The stock ComfyUI-GGUF loader refuses a GGUF file whose architecture it does not know, and the Qwen-Image 2.1 models declare `qwen_image21`. The installer patches that loader when it finds such a model in the models folder, so a fresh install loads it. An update of ComfyUI or of the ComfyUI-GGUF pack puts the stock loader back and undoes the patch.

In the folder of the studio, run this to put it back:

```sh
.venv/bin/python -m studio_mac.gguf_compat --comfy-root ~/ComfyUI --models-root ~/ComfyUI/models
```

The command says what it did, and running it again changes nothing. The file as it was before the change is kept beside the loader as `loader.py.orig-qwen21`.

## The picture service is on another machine

> The picture service could not be reached.

Nothing answered: the other machine is off, the address is wrong, or the network between them is down.

> The picture service refused the token.

The token of that machine is wrong, or the machine wants another header. Press **Test connection** in the **Picture service** group of the **This Mac** row: it says which of the two it is.

> ComfyUI is there, but something the pictures need is not.

ComfyUI answered, but a node or a model file is missing on that machine. The message names them.

> The picture service took too long to answer.

The machine is slow, or the network is. The deadline is a part of the studio, not a setting of it: every render is given the same half hour.

When the picture service is on another machine, the whole of [Use a ComfyUI on another machine](use-a-comfyui-on-another-machine.md) applies: the addresses that are allowed, the token, and the list of things to try at home.

## Not enough disk

> There is not enough free disk space.

A render needs 8 GiB free on the data root. The banner on Tools says so as soon as the free space drops below that. The data root is on the same disk as ComfyUI, so freeing space anywhere on that disk helps.

## Short messages and what they mean

| The message | What to do |
|---|---|
| Not tested here. | Use **Turbo**. **Standard** is disabled on purpose, with that reason. |
| The number of reference pictures is not right for that choice. | An edit needs at least one picture, and at most as many as the model and this Mac allow - three out of the box. The picture you started from counts as one. |
| That seed is out of range. | A seed runs from 0 to 4294967295. The seed field marks the value as you type it. |
| The prompt took too long to compose. | Composition waits 30 seconds and is normally instant. Try again, or write the prompt yourself. |
| That service is not set up on this Mac. | It needs a key in the keychain and, for most services, a switch in `connectors.env`. Settings shows which half is missing. |
| The picture service could not be reached. | The picture service is not answering: it is off, the address is wrong, or the network is down. |
| The picture service refused the token. | The token of that machine is wrong, or it wants another header. **Test connection** says which. |
| The ComfyUI output folder is not on this Mac. | The picture service is on another machine: its folder is there, not here. |
| Install or take the LoRA away on the ComfyUI machine. | The picture service is on another machine: a LoRA is put in and taken away there. |
| This service needs permission for each request. | Send the job from the interface, where the confirmation sheet appears. |
| That file is too large. | An upload may be up to 25 MiB. |
| This Mac already has 12 pictures waiting. | The queue is full. Cancel one, or let one finish, then ask again. |
| That file type is not supported. | The gallery and the libraries take PNG, JPEG, WebP and GIF. |
| That name is already used. | Prompt names and standard names are unique. Edit the one that is already there instead. |
| Unavailable for now. | Not a fault to chase. The tool stays off until the model and the runtime pair is fixed. Use the sizes Turbo offers. |
| Only public websites can be imported. | For your own site, add its host name to `STUDIO_MAC_IMPORT_ALLOW_HOSTS` in `connectors.env` and restart. |

## The app does not start

Two failures come from the start script itself.

> port 8190 is already in use by another process

Another program holds the port. Stop it, or start Vollen Studio on another port with `STUDIO_MAC_PORT`.

> Vollen Studio did not answer /api/health within 60 seconds

The script prints the last 20 lines of the error log and stops. The log is at `<data root>/logs/errors.log`. A missing Python 3.12 or a failed install is the usual cause.

## The phone cannot reach it

Work through the three checks in [Getting started](getting-started.md): `curl` on the Mac, `tailscale serve status`, then the URL in the phone. If the first two pass and the phone fails, the phone is not on the tailnet.

## A picture took longer than usual

The wait depends on the job. On this Mac, measured:

| The job | How long it takes |
|---|---|
| A Turbo picture from words | about 4 minutes (188 to 312 seconds) |
| An edit with one picture, speed LoRA on | about 5 minutes (275 to 293 seconds) |
| An edit with three pictures, speed LoRA on | about 12 minutes |
| An edit with one picture, speed LoRA off | about 14 minutes |
| A Standard picture, 25 steps | about 15 minutes |

These numbers are not written in a book. The studio learns them from the renders this Mac has finished, and it shows a band around the middle of them, so the estimate says how long it may take rather than how long it must take. A render that is cut short, or one that was something else entirely, is left out of the count.

A three-reference edit is the heaviest local job: it moves a lot of memory through swap and the Mac gets slow while it runs. That is normal, and the picture still arrives.

While a render runs, the status line says *Working… · about N min left*. When the render goes past that, it says *almost done* and then *taking longer than usual*. Nothing is lost: the picture still arrives.

## The connection dropped while a picture was being made

> Connection lost. Your Mac may still be working.

The render did not fail: the phone lost the Mac for a moment. The screen keeps looking for the job, a little less often each time, and offers **Check again** so that you can ask at once. Leaving the screen and coming back finds the same job rather than starting another one, and **Cancel** stops it if you would rather not wait.
