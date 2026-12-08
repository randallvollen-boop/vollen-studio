# Connectors and keys

A connector is a service that can do a job for you. Some run on this Mac. Some run somewhere else and need a key. The registry decides which of them can run right now, and the interface never offers anything else.

**Settings is the way to change a connection.** Open Settings → **Connections**, tap the row of the service, and turn it on or off, change its address, its model or how long it may take, and give it a key. Everything you change there is saved at once. The picture service - the ComfyUI - is the first row of that group.

## The connectors on this Mac

| Connector | Kind | Where it runs | Key | Cost | Wait |
|---|---|---|---|---|---|
| **This Mac** | local | ComfyUI on `127.0.0.1:8188` | none | No API charge | Turbo about 4 min, Edit about 5 min, Klein about 1 min, Krea not measured here yet |
| **This Mac (ffmpeg)** | local | ffmpeg on this Mac | none | Free | A few seconds |
| **Describe (picture to words)** | api | the provider chosen in Settings | that provider's saved key | Chosen provider usage may be billed | Usually under two minutes |
| **On-device browser upscale** | browser | your browser | none | No API charge | A few minutes |
| **Upscale in ComfyUI** | local | ComfyUI on this Mac (Real-ESRGAN 2x or 4x) | none | No API charge | Depends on the picture size |
| **MiniMax image** | api | MiniMax | `MINIMAX_IMAGE_API_KEY` | Paid provider | |
| **Gemini image** | api | Google | `GEMINI_API_KEY` | Paid provider | |
| **Muse (Meta)** | api | Meta | `MODEL_API_KEY` | $0.01 per picture | |
| **Grok Imagine (xAI)** | api | xAI | `XAI_API_KEY` | $0.04 per picture | |
| **Seedance video** | api | Seedance | `SEEDANCE_API_KEY` | Paid provider | |
| **Venice** | api | Venice | `VENICE_API_KEY` | Paid provider, the price is asked for before the clip is made | |
| **OpenAI** | api | OpenAI | `OPENAI_API_KEY` | $0.01 to $0.25 a picture | |

Only **This Mac** is ready to use out of the box. Every other one needs two things: a key and a switch.

**This Mac (ffmpeg)** is there only when this Mac has ffmpeg. It joins clips and cuts them, and it needs no key: see [Animation](animation.md).

The picture service may also be another machine of your own: **Your ComfyUI**. It keeps its own name, its own key and its own queue, and it is in [Use a ComfyUI on another machine](use-a-comfyui-on-another-machine.md).

## The Connections group

Every service gets a row of its own. The row says the name of the service and whether it is **Ready**, **Not working**, **Off** or **Not set up**. A tap opens the panel of that service, and the panel says:

- whether the service is **Ready**, **Not working**, **Off** or **Not set up**;
- what it does with your words and your pictures — **Stays on this Mac**, **Goes to your own network**, **Pictures leave this Mac** or **Words leave this Mac**;
- what it costs, and how long it usually takes;
- whether a key is there: **Key saved** (with the date it was saved) or **No key**.

How long a service may take waits under **Advanced** inside the panel, because it is a setting for the rare day.

The panel also carries the buttons:

| Button | What it does |
|---|---|
| **Test** | asks the service whether it is answering right now |
| **Set key** / **Replace key** | opens a box for the key, and saves it in the macOS keychain |
| **Remove key** | takes the key out of the keychain |

Saving a key turns the service on: the switch follows the key, so there is nothing else to look for afterwards. The line under the title says **Saved. Restart required.** when the service has to start again before the key is in use, and **Saved. In use now. Press Test to check it.** when it does not.

The key itself is never shown again. It is typed into a password box, sent to this Mac, and stored in the keychain. It never appears in the screen, in a list, in the error log or in a download.

A change to a service is used the next time this Mac starts. The screen says **Restart required**, and the **Restart this Mac** button underneath does it: this Mac stops, starts again and the page reloads by itself. A Mac that is making a picture is never stopped — the button says *A picture is still being made. Restart once it finishes.*

## The picture service

The picture service is the first row of **Connections**, and its panel holds the **Address**, the **Test connection** button, the **Token** and the switch. The button tries the address that is in the field, so an address may be tried before it is saved, and it says what came back.

The **Token** is the key of a ComfyUI that is not on this Mac. It is in the macOS keychain like the other keys, and the header it is sent in is `Authorization` by default.

## Adding a key by hand

The Settings card is the easy way. The keychain is the way when you are on the Mac itself.

Keys live in the macOS keychain, under the service name `opennanoclaw`. The start script reads them into the process environment only. They are never echoed, never logged and never written to a file.

```sh
security add-generic-password -U -s opennanoclaw -a GEMINI_API_KEY -w
```

Leave the `-w` with no value and macOS prompts you for the key, so it never lands in your shell history.

To remove one:

```sh
security delete-generic-password -s opennanoclaw -a GEMINI_API_KEY
```

The account names are exactly these:

```text
MINIMAX_API_KEY
MINIMAX_IMAGE_API_KEY
GEMINI_API_KEY
MODEL_API_KEY
SEEDANCE_API_KEY
XAI_API_KEY
VENICE_API_KEY
OPENAI_API_KEY
COMFYUI_AUTH_TOKEN
```

A key that you add by hand is found the next time this Mac starts.

## Getting a key for a paid picture service

Two of the picture services are paid per picture. The key comes from the provider, and the studio never sees anything else about your account.

| Service | Where the key comes from | What it costs |
|---|---|---|
| **Muse (Meta)** | the Meta Model API at [dev.meta.ai](https://dev.meta.ai) | $0.01 per picture |
| **Grok Imagine (xAI)** | the xAI console at [console.x.ai](https://console.x.ai) | $0.04 per picture |

Both are off until the key is there **and** the switch on the card is on. The card says what a picture costs before you send it, and every picture asks first, because the picture leaves this Mac.

## Grok Imagine also makes clips

The same Grok key draws clips. With the **Animate** tool a picture and a few words become a clip of a few seconds, and the clip is made by `grok-imagine-video-1.5-lite` (Lite) or `grok-imagine-video-1.5` (Standard).

| Quality | 480p | 720p | 1080p |
|---|---|---|---|
| Lite | $0.02 a second | $0.04 a second | — |
| Standard | $0.08 a second | $0.14 a second | $0.25 a second |

These are estimates, not a price list. The tool says what a clip may cost before it sends it, and **Settings → Advanced → Cloud spend → Most per video** is the limit of one clip (half a dollar out of the box). A clip over the limit is refused before it is sent.

The clip leaves the Mac like a picture does, so it asks first as well. See [Animation](animation.md).

## Venice makes clips as well

**Venice** is a service of its own, with a key of its own: `VENICE_API_KEY`, saved in the keychain like the others. It is off until you turn it on and give it the key.

With the **Animate** tool it makes a clip from words, a clip from a picture, a clip from a first and a last picture, a clip that copies a motion, and a clip that replaces a person from reference pictures. The models include Seedance, Wan, Kling and MiniMax H3 Recast, and the lengths and shapes of each are the ones that model takes.

Venice says what a clip will cost before it makes it, and the Mac asks it before the clip is sent. That price is what the clip is counted at, and it is what the spend limits hold.

## Venice makes pictures and edits pictures too

Venice also draws a picture from words and edits a picture you already have, at its own endpoints. The curated models are Venice SD 3.5, Flux 2 Pro, Seedream 5.5, Krea 2 Turbo, Recraft 4, Ideogram 4, Flux 2 Max and Nano Banana 2, and one picture of each costs from $0.01 to $0.10. Those prices are what this studio knows; **Check prices** on the Venice card asks Venice what its models cost today and shows that beside the name.

A picture is made at 1024x1024, 1536x1024 or 1024x1536, which are the sizes those models take. An edit sends the picture itself to Venice, not an address of this Mac.

## OpenAI makes pictures and edits pictures

**OpenAI** is a service of its own, with a key of its own: `OPENAI_API_KEY`, saved in the keychain like the others. The key comes from [platform.openai.com](https://platform.openai.com). It is off until you turn it on and give it the key.

With **Quick Create** it makes a picture from words, and in **Photo edits** it edits a picture you already have: the picture goes to OpenAI with the words, and the new picture comes back. The models are the GPT Image family - **GPT Image mini**, **GPT Image 2**, **GPT Image 1.5**, **GPT Image 2.5 Sunburst**, **GPT Image 2.5 Flare**, **GPT Image 2.6 Sunburst** and **GPT Image 2.6 Flare** - and each of them comes in three qualities: **Low**, **Medium** and **High**. In the picture options they are two rows of chips, **Model** and **Quality**; in **Settings → Everyday → New-picture defaults** the same two rows say what a new picture starts from.

| Model | Low | Medium | High |
|---|---|---|---|
| **GPT Image mini** | $0.01 | $0.02 | $0.06 |
| **GPT Image 2** | $0.02 | $0.06 | $0.25 |
| **GPT Image 1.5** | $0.02 | $0.06 | $0.20 |
| **GPT Image 2.5 Sunburst** | $0.02 | $0.04 | $0.08 |
| **GPT Image 2.5 Flare** | $0.02 | $0.04 | $0.08 |
| **GPT Image 2.6 Sunburst** | $0.04 | $0.06 | $0.08 |
| **GPT Image 2.6 Flare** | $0.04 | $0.06 | $0.08 |

An edit costs the same as a picture from words, and an edit may carry up to **16 pictures**. These are estimates, not a price list: the Mac counts the picture at the price of its model and quality, and the spend limits hold that price.

The **Test** button on the OpenAI card asks OpenAI one free question - whether the key works - and says so in plain words. It never draws a picture and it never costs anything.

## WaveSpeed makes pictures and edits pictures

**WaveSpeed** is a service of its own, with a key of its own: `WAVESPEED_API_KEY`, saved in the keychain like the others, and the key comes from [wavespeed.ai/accesskey](https://wavespeed.ai/accesskey). It ships switched off, so turn it on in **Settings → More services** and paste the key there; the key goes to the keychain and is never shown again.

It has two models: **Nano Banana 2.1** makes a picture from words for $0.04 a picture, and **Nano Banana 2.1 Edit** changes a picture you already have and takes up to four of your pictures with it, counted as $0.048 - that is what four pictures may cost.

WaveSpeed sends the finished picture back inside its own answer, so the studio downloads nothing from anywhere else.

A WaveSpeed key can be limited to certain internet addresses, so if WaveSpeed refuses this Mac, check that limit.

Clips from WaveSpeed are not here yet.

Like the other remote adapters, the first real call is the test that proves it, and it costs money.

## Turning a connector on

In Settings, the switch on the card does it. Underneath, every switch is one line in the settings file.

### The settings file

The file holds no secret. It is one `NAME=value` per line, and the lines are in alphabetical order:

```text
# Vollen Studio runtime configuration - managed by Settings; contains no secrets.
STUDIO_MAC_COMFY_ENABLED=1
STUDIO_MAC_COMFY_URL=http://127.0.0.1:8188
STUDIO_MAC_GEMINI_IMAGE_ENABLED=0
STUDIO_MAC_GEMINI_IMAGE_URL=https://…
```

The file is **read as data**, never as shell: every line is split at its first `=`, and a name this Mac does not know is ignored. A value may not carry a line break or a null.

| Service | Name | What it does |
|---|---|---|
| This Mac | `STUDIO_MAC_COMFY_ENABLED` | `1` lets the picture service run |
| This Mac | `STUDIO_MAC_COMFY_URL` | where ComfyUI answers: this Mac, or another machine of your own |
| This Mac | `STUDIO_MAC_COMFY_AUTH_HEADER` | the header the token of that machine is sent in (`Authorization`) |
| This Mac | `STUDIO_MAC_COMFY_OUTPUT_ROOT` | where the pictures are written |
| This Mac | `STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT` | the folder of this studio |
| Describe (picture to words) | `STUDIO_MAC_MINIMAX_DESCRIBE_ENABLED` | `1` allows it (the old name is kept for existing settings files) |
| Describe (picture to words) | `STUDIO_MAC_MINIMAX_DESCRIBE_TIMEOUT_S` | how long it may take |
| MiniMax image | `STUDIO_MAC_MINIMAX_IMAGE_ENABLED` | `1` turns it on |
| MiniMax image | `STUDIO_MAC_MINIMAX_IMAGE_URL` | where the pictures go |
| MiniMax image | `STUDIO_MAC_MINIMAX_IMAGE_MODEL` | the model that draws |
| MiniMax image | `STUDIO_MAC_MINIMAX_IMAGE_TIMEOUT_S` | how long it may take |
| Gemini image | `STUDIO_MAC_GEMINI_IMAGE_ENABLED` | `1` turns it on |
| Gemini image | `STUDIO_MAC_GEMINI_IMAGE_URL` | where the pictures go |
| Gemini image | `STUDIO_MAC_GEMINI_IMAGE_MODEL` | the model that draws |
| Gemini image | `STUDIO_MAC_GEMINI_IMAGE_TIMEOUT_S` | how long it may take |
| Muse (Meta) | `STUDIO_MAC_META_MUSE_ENABLED` | `1` turns it on |
| Muse (Meta) | `STUDIO_MAC_META_MUSE_URL` | where the pictures go |
| Muse (Meta) | `STUDIO_MAC_META_MUSE_MODEL` | the model that draws |
| Muse (Meta) | `STUDIO_MAC_META_MUSE_TIMEOUT_S` | how long it may take |
| Grok Imagine (xAI) | `STUDIO_MAC_XAI_GROK_ENABLED` | `1` turns it on |
| Grok Imagine (xAI) | `STUDIO_MAC_XAI_GROK_URL` | where the pictures go |
| Grok Imagine (xAI) | `STUDIO_MAC_XAI_GROK_MODEL` | the model that draws |
| Grok Imagine (xAI) | `STUDIO_MAC_XAI_GROK_TIMEOUT_S` | how long it may take |
| Seedance video | `STUDIO_MAC_SEEDANCE_ENABLED` | `1` turns it on |
| Seedance video | `STUDIO_MAC_SEEDANCE_URL` | where the clips go |
| Seedance video | `STUDIO_MAC_SEEDANCE_MODEL` | the model that draws |
| Seedance video | `STUDIO_MAC_SEEDANCE_TIMEOUT_S` | how long it may take |
| Venice | `STUDIO_MAC_VENICE_ENABLED` | `1` turns it on |
| OpenAI | `STUDIO_MAC_OPENAI_ENABLED` | `1` turns it on |

The same file carries the limits of this Mac:

| Name | What it is | Default |
|---|---|---|
| `STUDIO_MAC_DISK_FLOOR_GB` | the room kept for pictures | 8 (never below 2) |
| `STUDIO_MAC_QUEUE_LIMIT` | how many pictures may wait | 12 (1 to 30) |
| `STUDIO_MAC_IMPORT_ALLOW_HOSTS` | your own hosts the importer may fetch | empty |

### Where the file lives

The file is `<data root>/connectors.env`, and that is the only place it lives. Settings shows the path, and you may copy it. An older pointer in `<data root>/runtime/config-location` is not read: one that is left over is said once, at the start of this Mac, and then ignored.

The file is written for you: a new file, never half-written, with the mode `0600` (only you may read it).

After a hand edit, restart this Mac — with the **Restart this Mac** button, or by hand:

```sh
bash scripts/stop_studio_mac.sh
STUDIO_MAC_PORT=8190 bash scripts/start_studio_mac.sh
```

## The Settings screen

Settings is a short list: four groups of summary rows, and a tap on a row opens the panel that changes it. The screen itself is written out in [Settings](settings.md).

| Group | What is inside |
|---|---|
| **Everyday** | **New-picture defaults** (where a new picture runs, the service and model, the size, the fast mode, and under **More** the pictures an edit may carry and the pose pictures), **New-video defaults** (the service that makes a clip, the model, the mode, the length, the resolution and the sound), **Appearance**, **Advisor**, **Describe** and **Express setup** |
| **Connections** | one row per service: the address, the model, how long it may take, the key and the test |
| **Storage** | what is used and the export |
| **Advanced** | the queue, the cloud spend, the folders, the import hosts, the models, the thumbnails, the error log, the settings file and the delete |

Every change says what happened, in one line under the title: **Saving…**, **Saved**, **Restart required**, or the reason it was refused. A refused change puts every control back to the value this Mac holds.

The **Connections** rows, the keys they hold and the file that holds them are the subject of this page. The **Models** panel of **Advanced** is at the end of it.

### The models the picture service holds

The **Models** group lists the files of every model family that is on the picture service, one group per family:

| Group | What it says |
|---|---|
| **Qwen-Image 2.1** | **Installed**, or **Missing: N files** with the name, the size, the checksum and a link to the source of every file that is not there |
| **FLUX.2 Klein 4B** | the same |
| **Krea 2** | the same |

When the picture service is on another machine, the group says *Install on the ComfyUI machine* instead of *Download the files to this Mac*. The files are the same files either way.

A family whose files are not on the picture service is still shown, and so is its engine: the engine is listed but greyed out, with the reason written under it - *Download the Qwen-Image 2.1 files in Settings* for the Qwen family, *Download the FLUX.2 Klein files in Settings* for the Klein one, *Download the Krea 2 files in Settings* for the Krea one. On a picture service that is another machine, the reason is *Install these files on the ComfyUI machine*. The files go into the folders ComfyUI keeps them in, and the family may be used as soon as they are there.

The Klein and Krea engines need their files **and** the graph that draws with them. When the files are there but that graph is not, the engine says *FLUX.2 Klein is not set up on this Mac* (or *Krea 2 is not set up on this Mac*) instead of asking for files it already has.

The families are:

| Family | Engines | State | What it is | Files it needs |
|---|---|---|---|---|
| **Qwen-Image 2.1** | Turbo, Standard, Edit | on the picture service | The model this studio has always run. It is big, and it takes its time. | the GGUF model of the profile the studio runs, the Qwen3-VL text encoder, the VAE, and the speed LoRA when the profile has one |
| **FLUX.2 Klein 4B** | Klein | on the picture service, when its three files are there | A smaller model, distilled: it runs in **four steps** and is quicker. It has no speed LoRA - the four steps are the whole of it. | `flux-2-klein-4b-Q4_K_M.gguf`, `Qwen3-4B-Q4_K_M.gguf` and `flux2-vae.safetensors` |
| **Krea 2** | Krea | on the picture service, when its four files are there | The model's reference build, in a form this studio can run. It runs in **eight steps** from words, and **twelve** for an edit, and it is strong on realism and texture. | `Krea-2-Turbo-Q4_K_S-4.27bpw.gguf`, `Qwen3-VL-4B-Instruct-Q4_K_M.gguf`, `Qwen3-VL-4B-Instruct-mmproj-F16.gguf` and `qwen_image_vae.safetensors` |

The Klein pair is the smallest one that is safe on an Apple GPU: the model and the text encoder are both GGUF files, because the Apple GPU has no fp8. The Krea 2 files are GGUF files for the same reason - an NVIDIA card's fp8 encoder is not used here.

These three families are the ones the studio knows. A family that is not wired yet is not in the list at all: the plans for the old FLUX.1 workflows and for the H3 model live in the dated plan of the project, not in the studio.

### The files of Krea 2

Four files, and every one of them says where it comes from and what it should hash to:

| File | Size | In ComfyUI | Source |
|---|---|---|---|
| `Krea-2-Turbo-Q4_K_S-4.27bpw.gguf` | 6.84 GB | `models/unet_gguf` | [byteshape/Krea-2-Turbo-GGUF](https://huggingface.co/byteshape/Krea-2-Turbo-GGUF/resolve/086f4b961740a430c8799cdf8441dc3bea57a47a/Krea-2-Turbo-Q4_K_S-4.27bpw.gguf) (sha256 `aed789ae…8869c12`) |
| `Qwen3-VL-4B-Instruct-Q4_K_M.gguf` | 2.50 GB | `models/clip_gguf` | [unsloth/Qwen3-VL-4B-Instruct-GGUF](https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/Qwen3-VL-4B-Instruct-Q4_K_M.gguf) (sha256 `d4dcd426…f0492b`) |
| `Qwen3-VL-4B-Instruct-mmproj-F16.gguf` | 837 MB | `models/clip_gguf` | the file `mmproj-F16.gguf` of [unsloth/Qwen3-VL-4B-Instruct-GGUF](https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/mmproj-F16.gguf) (sha256 `1b9f4e92…028f1fc`), **saved under the name in the first column** |
| `qwen_image_vae.safetensors` | 254 MB | `models/vae` | [Comfy-Org/Qwen-Image_ComfyUI](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/1f12b17be14c89b026c51a91d67c32f84bb047bc/split_files/vae/qwen_image_vae.safetensors) (sha256 `a70580f0…e023d1f`) |

The projector is the projector of the text encoder, and ComfyUI-GGUF pairs the two by their names: it reads the name of the encoder without its quant suffix, in lower case (`qwen3-vl-4b-instruct`), and takes the projector whose own name carries it. So the projector is **saved as `Qwen3-VL-4B-Instruct-mmproj-F16.gguf`**, under the name of the first column, and not under the name it is published under (`mmproj-F16.gguf`). Saved under any other name it is never found, the family stays unavailable, and the Mac asks for the file again. It only has to be in the same folder as the encoder.

### Adding a model family

A new model family is **three things**: a spec entry, a template and a builder. Nothing else is touched - the connector, the estimates, the Advisor, the LoRA library, the registry and the Settings screen all read the spec.

1. **The spec entry**, in `studio_mac/families.py`, in the `FAMILIES` tuple. One `FamilySpec` holds everything that is family-specific:

   | Field | What it says |
   |---|---|
   | `id`, `label` | the name of the family |
   | `engines` | the engines it offers: their id, their label, the capabilities they take, whether they are proven, and the speed LoRA they may ride |
   | `files` | the files ComfyUI must hold: folder, name, size, checksum and a source pinned to a commit. The name is the name the file has on this Mac - the one ComfyUI knows it by, and the one it is saved under; the file at the source may have another name |
   | `template_name` | the vendored template, in `studio_mac/vendor/` |
   | `builders` | the two graphs: one from words and one with pictures |
   | `max_refs` | how many reference pictures the family may carry |
   | `sampling`, `edit_sampling` | the steps, the guidance, the sampler and the schedule |
   | `advisor_rules_key`, `advisor_rules_default` | the editable part of the Advisor's instruction the family uses, and the text this Mac ships with. The key is the name the text is stored under, and the Settings screen and the Advisor both read it from here - an empty key means the family has no text of its own |
   | `estimate_factor` | how much of a Qwen render a render of this family costs |
   | `lora_markers` | the tensor names that say a LoRA belongs to this family |
   | `unavailable_reason`, `not_set_up_reason` | what the interface says when the files, or the graph, are not here |
   | `placeholder`, `note` | whether the family is known but not wired, and why it is not here |
   | `node_classes`, `edit_nodes`, `match_size_node`, `sampler_nodes`, `speed_lora_nodes` | the node classes the preflight asks ComfyUI for |

2. **The template**, in `studio_mac/vendor/`: the graph the family draws with, in ComfyUI's API format, next to a `.provenance` file that says where it came from and what was changed. The template is patched, never built from scratch.

3. **The builder module**, `studio_mac/workflows_<family>.py`: one function for a picture from words and one for an edit. Both take the template and a `BuildRequest`, and both return the graph and the id of its save node. The builders are pure: the template they are given is never mutated.

The recipe is at the top of `studio_mac/families.py` too, and the tests in `tests/unit/test_krea2.py` show a whole family being added in the test file alone.

How many reference pictures a family may carry, and how a pose picture is read, are written out in [Settings](settings.md).

## What leaves the Mac

Every connector carries a privacy class, and the interface shows it in the Settings chip:

| Class | What it means |
|---|---|
| **Local** | Nothing leaves the Mac |
| **Private network** | It goes to another machine of your own: the house, or the tailnet |
| **Leaves this Mac** | It goes to a provider |

A picture service on another machine of your own is in the **private network** class: the pictures travel inside your own walls, and no question is asked for every picture. A picture service in the world - which needs `STUDIO_MAC_COMFY_ALLOW_PUBLIC=1` in the environment - is in the **leaves this Mac** class, and it asks like every other provider.

When a job goes to a provider, a confirmation sheet appears before anything is sent. It names the provider, the privacy class and the estimated cost, and it says that no other connector will be tried automatically. There is no blanket permission and no silent fallback: every single submission asks.

## The Advisor, and what it sends

The Advisor is the prompt helper in Quick Create and in Photo edits. In Settings you choose a provider - **MiniMax M3 (cloud)**, **Grok (xAI)**, **OpenAI**, **Venice** or **Custom** - and then one of that provider's vision models. It is one of the two lanes of the studio that send words away; the other one is the prompt import, below.

How much goes with the words is your choice, in Settings → **Everyday** → **Advisor** → *What the Advisor sees*:

| Level | What goes out |
|---|---|
| **Structure** | Your words and picture numbers |
| **Details** | Your words, names and choices |
| **Pictures** | Your words, names, choices and small copies of the attached pictures |

Whatever the level says is what the Advisor sees. The gallery, the libraries, your saved prompts and the key never leave the Mac.

Before the words go, the interface names the chosen provider and asks whether to send the prompt, then says what that level sends. You can turn that question off in Settings, and you can also say **Don't ask again this session**.

## The prompt import, and what it sends

Importing prompts from a web page is the other lane. You paste a link to a public page, the Mac fetches that page, and — whenever the MiniMax key is set on this Mac — the **text of the page** goes to MiniMax M3, which lists the prompts in it word for word. Up to 60,000 characters of text go; no picture ever does.

The Mac does not ask you before this one. The page is public, and you chose the link, but it is still text leaving the Mac.

Without the MiniMax key the Mac does a plain text scan of the page instead, and the sheet says *(simple scan: check them before saving)* because a scan is rougher. See [Prompts](prompts.md).

### Turning it off

Settings → **Everyday** → **Advisor** → the **On** switch turns the Advisor off. The **Improve** button then disappears from Quick Create and from Photo edits, and the Mac refuses every request for advice with *The Advisor is off. Turn it on in Settings.*

Turning the Advisor off does not touch the key in the keychain. It only stops the words from going.

### The keys of Advisor and Describe

Advisor and Describe each have their own provider and model choice in Settings. A choice uses the key already saved for that service: `MINIMAX_API_KEY`, `XAI_API_KEY`, `OPENAI_API_KEY` or `VENICE_API_KEY`. A provider with no key is greyed out and carries *no key* beside its name. When the provider you have chosen has no key, the Mac uses the first provider that has one instead, and the chip that is on says which one that is. When no provider has a key, the request is refused and the words or the picture never leave the Mac.

### A service of your own

**Custom** points the Advisor and Describe at any service that speaks the same chat format as the cloud ones above: Ollama or LM Studio on this Mac, one on another computer at home, or a service in the cloud such as OpenRouter or Together. It is set up in Settings → **Everyday** → **Advisor** (or **Describe**) → the **Custom** chip:

- **Address** - the address of the service, with `/v1` at the end. A plain `http` address works for a machine at home only; anywhere else the address has to carry `https`, so that the words of your prompt do not travel in the clear.
- **Key** - only for a service that wants one. It is kept in the keychain like every other key and is never shown again.
- **Load models** - the Mac asks the service which models it has and shows them as chips. Nothing is typed in.

When the service runs on this Mac or on another computer at home, your prompt never leaves the house: it goes to that machine and nowhere else. Describe needs a model that can see pictures - the Mac cannot tell which models of a service can, so it says so and names a few examples.

The key of the custom service lives under the account `CUSTOM_CHAT_API_KEY`, like the other keys. It is never returned by the API, never shown in the Settings screen, never written to the error log and never sent to the browser.

## A note on the remote adapters

The MiniMax image, Gemini, Muse, Grok and Seedance adapters were written against an assumed request shape, marked as such in their code. The first real call to each is the test that proves it, and those calls cost money. Use a picture that carries nothing private.

The shared vision-model call used by Advisor and Describe is the exception. Its original MiniMax path has been used for real.

## What a key never does

A key is never returned by the API, never shown in the Settings screen, never written to the error log and never sent to the browser. The interface only ever says whether a key is present.

## Who may change a setting

Every change this Mac makes — the settings, a job, a picture in a library, a saved prompt, a key, a purge — must come from the page this Mac served. A request that changes something under `/api` has to carry the mark `X-Studio-Request: 1`, and when it says where it comes from, that place must be this very address. The settings answer never sits in a cache.

A phone on your tailnet can reach this Mac, so these rules matter: the app listens on `127.0.0.1` only, there is no CORS, and a change from another page or another site is refused. A burst of changes is slowed down on purpose.
