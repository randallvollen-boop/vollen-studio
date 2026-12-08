<picture>
  <source media="(prefers-color-scheme: dark)" srcset="studio_mac/web/img/brand/vollen-studio-lockup-light.svg">
  <img src="studio_mac/web/img/brand/vollen-studio-lockup-teal.svg" alt="Vollen Studio" width="444" height="178">
</picture>

# Vollen Studio

**powered by Vollen Data**

Your private image studio.

Vollen Studio is free for personal use. If it helps you, please support it:

[![Ko-fi](https://img.shields.io/badge/Ko--fi-Support-2F6F6B?style=flat&logo=kofi&logoColor=white)](https://ko-fi.com/randallvollen)
[![PayPal](https://img.shields.io/badge/PayPal-Donate-2F6F6B?style=flat&logo=paypal&logoColor=white)](https://www.paypal.me/rlvollen)

<img src="studio_mac/web/img/donate-paypal-qr.jpg" alt="PayPal donation QR code" width="160">

**Requirements:** Apple Silicon Mac (32 GB+) or Windows 11 PC with an
NVIDIA GPU or ARM64 (32 GB+), ComfyUI 0.46+ with ComfyUI-GGUF.

![Licence: PolyForm NC](https://img.shields.io/badge/Licence%3A%20PolyForm%20NC-2F6F6B?style=flat)

Vollen Studio is a picture studio that runs on your own computer, a Mac or a
Windows 11 PC. It draws with your own ComfyUI, keeps its gallery, its
libraries and its saved prompts in its own folder, and shows them to your
phone over your own tailnet. Nothing leaves your computer unless you turn on
a service that needs it.

Want to add a cloud service, a model or a screen? See
[EXTENDING.md](EXTENDING.md).

## What it does

- **Quick Create** - a picture from words, with the engine, the size and the
  seed under your hand.
- **Photo edits** - change a picture you already have, with up to three
  reference pictures, and the person stays the same from one edit to the next.
- **Libraries** - Character, Pose, Outfit and Location pictures, and your own
  LoRA files.
- **Reference cards** - one person in several poses, made from pose pictures
  and cut back into poses.
- **The gallery** - every picture and clip your computer made, with the recipe
  that made it. A picture made from another one has a "Made from" link back to
  the original. Export or delete the lot when you like.
- **Prompts** - a library of saved prompts, each with a cover picture, and an
  importer for the prompts of a web page.
- **Recipes** - several steps or shots laid out as cards and run in order. You
  can pause after a card, compare the takes and keep the one you like.
- **A toy's night adventure** - a recipe that moves a toy between photos of a
  few spots and joins the legs into one short movie.
- **Animate and Edit video** - clips from pictures or words, and changes to a
  clip you already have. Clips are made by cloud services you turn on (Grok
  and Venice). There is no clip maker on your own computer.
- **Clip tools on your computer** - join clips, trim, add sound, clean a voice
  and grab a frame. They need no key, no cost and no cloud. Crop is there for
  pictures.
- **Upscale** - make a picture bigger in your browser (2x), or use the free
  Real-ESRGAN upscaler of your ComfyUI (2x or 4x) for pictures and clips.
- **The Agent** - a helper in plain words. It fills in the screens and drafts
  recipes for you, and can press Make for you. Anything that costs money or
  leaves your computer still asks you first.
- **The Advisor** - writes the prompt with you, and never writes a name or a
  file name into it.
- **An API** - a plain local HTTP API, so an agent on the Mac can drive the
  same studio the browser does.
- **Optional cloud services** - Grok, ChatGPT (OpenAI), Venice, WaveSpeed and
  any service you add as a custom provider. Each is off until you add your own
  key. Each one says what it costs before it runs.
- **Your pictures stay home** - nothing leaves your computer until you press
  Make and agree to the question that names the service.

## What it needs

| Thing | Why |
|---|---|
| An Apple Silicon Mac (32 GB+) or Windows 11 PC with an NVIDIA GPU or ARM64 (32 GB+) | The models and the rendering |
| ComfyUI 0.46 or later, with the ComfyUI-GGUF custom node pack | The picture engine |
| Python 3.12 | The app |
| Tailscale, on the computer and on the phone | The only path to the app from outside |

ComfyUI is started by hand. The studio never starts it and never downloads a
model behind your back: the installer tells you what is missing and gives you
the command that fetches it.

## The models

The table below is the model registry, read from the code - not a list typed
out by hand. The default model is **official Qwen-Image 2.1 Turbo**, with no
adapter. The other families are the distilled FLUX.2 Klein and Krea 2 models.

| Model | File | Folder | Size | SHA-256 | Download |
|---|---|---|---|---|---|
| Qwen-Image 2.1 Turbo, 8 steps (default) | `qwen-image-2.1-turbo-Q4_K_M.gguf` | `unet_gguf` | 4.12 GiB | `d28bd7607b3096b1348c77df4e82f3e0d39fcfafc68d23cbb8a8ee15bbb20746` | [download](https://huggingface.co/abenzerps/Qwen-Image-2.1-Turbo-Quantized/resolve/main/qwen-image-2.1-turbo-Q4_K_M.gguf) |
|  | `qwen3vl_8b_w4a8.safetensors` | `text_encoders` | 5.88 GiB | `7754425e55e7bea2bfde4dde59a4cc236cb44e5ee9c215ea66ef8d47012824eb` | [download](https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_w4a8.safetensors) |
|  | `qwen_image_2.1_vae_bf16.safetensors` | `vae` | 644.22 MiB | `bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9` | [download](https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/vae/qwen_image_2.1_vae_bf16.safetensors) |
| flux2-klein | `flux-2-klein-4b-Q4_K_M.gguf` | `unet_gguf` | 2.43 GiB | `0b25d143c8469b342bc5af3bce92b783bf6b0636d285f7b2f75e38af63af9a15` | [download](https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/a09d5bb51ac4000ccd9643d10e9db3ed14200508/flux-2-klein-4b-Q4_K_M.gguf) |
|  | `Qwen3-4B-Q4_K_M.gguf` | `clip_gguf` | 2.33 GiB | `f6f851777709861056efcdad3af01da38b31223a3ba26e61a4f8bf3a2195813a` | [download](https://huggingface.co/unsloth/Qwen3-4B-GGUF/resolve/22c9fc8a8c7700b76a1789366280a6a5a1ad1120/Qwen3-4B-Q4_K_M.gguf) |
|  | `flux2-vae.safetensors` | `vae` | 320.64 MiB | `d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5` | [download](https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors) |
| krea2 | `Krea-2-Turbo-Q4_K_S-4.27bpw.gguf` | `unet_gguf` | 6.37 GiB | `aed789ae9aa361aa8775bec16da647898d39b2cbbab8e15d35664e5778869c12` | [download](https://huggingface.co/byteshape/Krea-2-Turbo-GGUF/resolve/086f4b961740a430c8799cdf8441dc3bea57a47a/Krea-2-Turbo-Q4_K_S-4.27bpw.gguf) |
|  | `Qwen3-VL-4B-Instruct-Q4_K_M.gguf` | `clip_gguf` | 2.33 GiB | `d4dcd426bfba75752a312b266b80fec8136fbaca13c62d93b7ac41fa67f0492b` | [download](https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/Qwen3-VL-4B-Instruct-Q4_K_M.gguf) |
|  | `Qwen3-VL-4B-Instruct-mmproj-F16.gguf` | `clip_gguf` | 797.44 MiB | `1b9f4e92f0fbda14d7d7b58baed86039b8a980fe503d9d6a9393f25c0028f1fc` | [download](https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/mmproj-F16.gguf) |
|  | `qwen_image_vae.safetensors` | `vae` | 242.05 MiB | `a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f` | [download](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/1f12b17be14c89b026c51a91d67c32f84bb047bc/split_files/vae/qwen_image_vae.safetensors) |

Every file is pinned to an exact address and an exact checksum. The
installer checks the checksum of every file it fetches, and the app refuses
a model whose files are not all there.

The shared files are the text encoder and the VAE: the three ways of running
Qwen-Image 2.1 use the same two. The VAE of Qwen-Image 2.1 has no published
checksum in the registry, so it is fetched without one and the installer says
so.

## Install

```sh
git clone https://github.com/RandallVollen-boop/vollen-studio.git
cd vollen-studio
bash scripts/install.sh
```

If ComfyUI is not on this computer at `127.0.0.1:8188`, first see
[Connect to your ComfyUI](#connect-to-your-comfyui).

The installer creates a virtual environment in `.venv`, installs the pinned
dependencies, checks that ComfyUI answers and that the custom nodes it needs
are there, and then prints the model files that are missing with the command
that fetches each one. It never needs `sudo`.

To fetch the files as well:

```sh
bash scripts/install.sh --download --models-dir ~/ComfyUI/models
```

Every file is checked against the checksum in the registry, and a file whose
checksum does not match is refused and left for you to look at.

Then start the app (Mac; for Windows see below):

```sh
bash scripts/start_studio_mac.sh
```

It answers on <http://127.0.0.1:8190/>. The stop script is
`bash scripts/stop_studio_mac.sh`. The start script keeps its own virtual
environment in the data folder, so it can be started on its own, without the
installer.

### Windows

The same `main` branch runs on Windows 11 (NVIDIA or ARM64, 32 GB+). In
PowerShell, from the cloned folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\start_vollen_studio.ps1
```

Then open <http://127.0.0.1:8189/>. The stop script is
`.\scripts\stop_vollen_studio.ps1`. Keys are kept in Windows Credential
Manager. The full walk-through, with the model downloads and the
troubleshooting table, is in [the Windows guide](docs/guide/windows.md).

## Connect to your ComfyUI

ComfyUI on this computer at `127.0.0.1:8188` needs no setup. Otherwise open
**Settings > ComfyUI**, enter its address, and choose **Test connection**. You
can instead set the address before starting:

```sh
export STUDIO_MAC_COMFY_URL="http://192.168.1.50:8188"
```

```powershell
$env:STUDIO_MAC_COMFY_URL = "http://192.168.1.50:8188"
```

Put a token for a ComfyUI that requires one in **Settings > ComfyUI**; it is
stored in Keychain on macOS or Windows Credential Manager. Install the models
on the ComfyUI machine. Only private-network addresses—this machine, your home
network, or Tailscale—are accepted. See
[Use a ComfyUI on another machine](docs/guide/use-a-comfyui-on-another-machine.md).

## The phone

The app listens on `127.0.0.1` and on nothing else. To reach it from your
phone, publish it on your own tailnet:

```sh
tailscale serve --bg http://127.0.0.1:8190
```

The address it gives you is `https://<computer-name>.<tailnet>.ts.net:8190/`
(`8189` on Windows).
Only the devices on your tailnet can reach it. Do not turn on Funnel: that
would publish the studio to the whole internet.

## Security

- The app binds `127.0.0.1`. It is never bound to `0.0.0.0`, and the start
  script refuses to start when another process holds the port.
- Your pictures, your library and your prompts stay on your computer. Every request
  that would send something away asks first, and names the provider, the
  privacy class and the cost.
- The keys of the connectors live in the macOS keychain, or in the Windows
  Credential Manager, under the service `opennanoclaw`. They are read into
  the process only: never printed, never logged, never written to a file.
- Your pictures and your prompts live in one data folder
  (`~/Library/Application Support/ai-stack/studio-mac` on a Mac,
  `%LOCALAPPDATA%\VollenStudio` on Windows, or wherever
  `STUDIO_MAC_DATA_ROOT` points). Export it, or purge it, from Settings.
- The app answers `/api/health` without a key, and every other endpoint
  answers the same way for everyone who can reach it: the API is local, and
  the tailnet is the boundary.

## The guide

The guide for the person using the studio is in
[`docs/guide/`](docs/guide/index.md): getting started, the tools and the
navigation, Settings,
Quick Create, the libraries, the reference cards, the gallery and recipes,
the photo tools, animation, the prompts, the connectors and the keys, the
API for agents, and what to do when something does not work. To change the
code, read [EXTENDING.md](EXTENDING.md).

## Support

Vollen Studio is free for personal use. If it helps you, please support the
project through [Ko-fi](https://ko-fi.com/randallvollen) or
[PayPal](https://www.paypal.me/rlvollen).

## Licence

**Licence.** Free for noncommercial use (personal, hobby, research, nonprofit) under PolyForm Noncommercial 1.0.0 (LICENSE). Businesses can trial it for 32 days under PolyForm Free Trial 1.0.0 (LICENSE-TRIAL). Commercial use, white-labelling, paid hosting or resale needs a commercial licence: randy@vollendata.com. Source-available, not OSI open source.

You may choose either licence.

**Commercial licence.** Terms and prices are agreed per use:
[randy@vollendata.com](mailto:randy@vollendata.com).

"Vollen Studio" and "Vollen Data" are trademarks of Randall Vollen. The licences grant no rights to these names; forks must use a different name and logo.
