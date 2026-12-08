# Choose your model

The studio is the same on every machine, but the model files are not: a small machine and a big one cannot hold the same weights. This page says which files fit the machine you are on, where they go, and how to check that they are the right ones.

Nothing here is locked. The table fills in the defaults of Settings, and every number in it may be changed afterwards.

## 1. Know your machine

| Your machine | Where the numbers are |
|---|---|
| macOS | **Apple menu > About This Mac**: the **Memory** line (`16 GB`, `32 GB`, ...) and the chip under it |
| Windows | **Task Manager > Performance > Memory** for the memory, and **Performance > GPU** for the card: *Dedicated GPU memory* and *Shared GPU memory* |
| Linux | `nvidia-smi` for the card, `free -g` for the memory of the machine |
| Any of them | the picture service answers for itself: [http://127.0.0.1:8188/system_stats](http://127.0.0.1:8188/system_stats) |

**Unified memory** is one pool: the graphics, the model, the encoder and the system share it. Apple Silicon has it, and so have the NVIDIA N1X class machines. **Dedicated VRAM** is the card's own memory: the model lives there, and the text encoder may be read in the system memory when the card is full.

The script reads all of this and prints the answer:

```sh
python scripts/recommend_model.py
```

## 2. What fits your machine

### Apple Silicon (unified memory)

| Machine | Family | Variant | Download | Most pictures per edit | Pose pictures |
|---|---|---|---|---|---|
| 16 GB | FLUX.2 Klein 4B | Small (Q4 GGUF) | ~5.4 GB | 2 | On, 0.25 MP |
| 32 GB | Qwen-Image 2.1 Turbo | Small (Q4 GGUF) | ~11.4 GB | 3 | On, 0.25 MP |
| 64 GB | Qwen-Image 2.1 Turbo | Medium (Q8 GGUF) | ~15.5 GB | 6 | On, 0.5 MP |
| 128 GB | Qwen-Image 2.1 Turbo | Medium (Q8 GGUF) | ~15.5 GB | 10 | Off |
| 256 GB and more | Qwen-Image 2.1 Turbo | Full (bf16 safetensors) | ~24 GB | 16 | Off |

From 128 GB the plan gives Klein and Krea 2 the full (bf16) files; Qwen stays at Q8 until 256 GB, where every family may be full and two families may stay loaded.

### A PC with unified memory

| Machine | Family | Variant | Download | Most pictures per edit | Pose pictures |
|---|---|---|---|---|---|
| 32 GB | Qwen-Image 2.1 Turbo | Small (Q4 GGUF) | ~11.4 GB | 3 | On, 0.25 MP |
| 128 GB | Qwen-Image 2.1 Turbo | Medium (Q8 GGUF) | ~15.5 GB | 10 | Off |

### An NVIDIA card of its own (dedicated VRAM)

| Card | Family | Variant | Download | Most pictures per edit | Pose pictures |
|---|---|---|---|---|---|
| 8 GB | FLUX.2 Klein 4B | Small (Q4 GGUF) | ~5.4 GB | 2 | On, 0.25 MP |
| 12 GB | Qwen-Image 2.1 Turbo | Small (Q4 GGUF) | ~11.4 GB | 3 | On, 0.25 MP |
| 16 GB | Qwen-Image 2.1 Turbo | Medium (Q8 GGUF) | ~15.5 GB | 6 | On, 0.5 MP |
| 24 GB | Qwen-Image 2.1 Turbo | fp8 safetensors | ~15.5 GB | 10 | Off |
| 32 GB and more | Qwen-Image 2.1 Turbo | Full (bf16 safetensors) | ~24 GB | 16 | Off |

On a card of 8 to 16 GB the text encoder may be read in the system memory when the card is full. The card decides which file fits, not the memory of the machine.

The **download** is the whole set: the model, the text encoder and the VAE. It is what the files take on the disk, not what they take in the memory.

Four things the tables do not say:

- **Apple's GPU has no fp8.** PyTorch has no float8 on MPS. Use the GGUF files or the bf16 ones, never fp8.
- **An RTX 40 or 50 series card, and a Blackwell card, may read the fp8 files.** The older cards cannot, and they take the Q8 or the bf16 files instead.
- **16 GB is below the memory tiers of the plan, and no NVIDIA machine has run the studio yet.** Both are *not yet tested*.
- **Klein is the fast option**: four steps, and the smallest pair of files there is. Qwen-Image 2.1 Turbo is the model the public build runs by default, and it is the stronger one.

## 3. Where the files go

If the configured ComfyUI runs on another machine, install the files there. That machine's memory and GPU decide which row fits, and every model, encoder, VAE and custom node below belongs there, not on the computer running Vollen Studio.

The files go into the folders ComfyUI keeps them in:

| Kind of file | Folder |
|---|---|
| the model (unet) | `models/diffusion_models` (older ComfyUI: `models/unet`) |
| the text encoder | `models/text_encoders` |
| the VAE | `models/vae` |

**The GGUF files need ComfyUI-GGUF**, the custom node that goes beside ComfyUI. ComfyUI lists a GGUF model under `unet_gguf` and a GGUF text encoder under `clip_gguf`, so the two kinds never sit in the same list.

### The files that are pinned

Every file below carries the hash it must have. These are the files of the public build: the official Qwen-Image 2.1 Turbo and the two families beside it. There is no LoRA in the public build, and no LoRA-based profile.

**Qwen-Image 2.1 Turbo** (the profile of the public build, `qwen-turbo-8`)

| File | Size | In ComfyUI | Where it comes from |
|---|---|---|---|
| `qwen-image-2.1-turbo-Q4_K_M.gguf` | 4.42 GB | `models/diffusion_models` | [abenzerps/Qwen-Image-2.1-Turbo-Quantized](https://huggingface.co/abenzerps/Qwen-Image-2.1-Turbo-Quantized/resolve/main/qwen-image-2.1-turbo-Q4_K_M.gguf) |
| `qwen3vl_8b_w4a8.safetensors` | 6.31 GB | `models/text_encoders` | [Comfy-Org/Qwen-Image-2.1](https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_w4a8.safetensors) |
| `qwen_image_2.1_vae_bf16.safetensors` | 0.68 GB | `models/vae` | the file `vae/qwen_image_2.1_vae_bf16.safetensors` of [Comfy-Org/Qwen-Image-2.1](https://huggingface.co/Comfy-Org/Qwen-Image-2.1) |

**FLUX.2 Klein 4B** (the fast option)

| File | Size | In ComfyUI | Where it comes from |
|---|---|---|---|
| `flux-2-klein-4b-Q4_K_M.gguf` | 2.60 GB | `models/diffusion_models` | [unsloth/FLUX.2-klein-4B-GGUF](https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/a09d5bb51ac4000ccd9643d10e9db3ed14200508/flux-2-klein-4b-Q4_K_M.gguf) |
| `Qwen3-4B-Q4_K_M.gguf` | 2.50 GB | `models/text_encoders` | [unsloth/Qwen3-4B-GGUF](https://huggingface.co/unsloth/Qwen3-4B-GGUF/resolve/22c9fc8a8c7700b76a1789366280a6a5a1ad1120/Qwen3-4B-Q4_K_M.gguf) |
| `flux2-vae.safetensors` | 0.34 GB | `models/vae` | [Comfy-Org/flux2-dev](https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors) |

**Krea 2**

| File | Size | In ComfyUI | Where it comes from |
|---|---|---|---|
| `Krea-2-Turbo-Q4_K_S-4.27bpw.gguf` | 6.84 GB | `models/diffusion_models` | [byteshape/Krea-2-Turbo-GGUF](https://huggingface.co/byteshape/Krea-2-Turbo-GGUF/resolve/086f4b961740a430c8799cdf8441dc3bea57a47a/Krea-2-Turbo-Q4_K_S-4.27bpw.gguf) |
| `Qwen3-VL-4B-Instruct-Q4_K_M.gguf` | 2.50 GB | `models/text_encoders` | [unsloth/Qwen3-VL-4B-Instruct-GGUF](https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/Qwen3-VL-4B-Instruct-Q4_K_M.gguf) |
| `Qwen3-VL-4B-Instruct-mmproj-F16.gguf` | 0.84 GB | `models/text_encoders` | the file `mmproj-F16.gguf` of [unsloth/Qwen3-VL-4B-Instruct-GGUF](https://huggingface.co/unsloth/Qwen3-VL-4B-Instruct-GGUF/resolve/00c00da0690c4b14b5539b02c4ea5d7c9102b35e/mmproj-F16.gguf), **saved under the name in the first column** |
| `qwen_image_vae.safetensors` | 0.25 GB | `models/vae` | [Comfy-Org/Qwen-Image_ComfyUI](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/1f12b17be14c89b026c51a91d67c32f84bb047bc/split_files/vae/qwen_image_vae.safetensors) |

The projector of the Krea 2 encoder is saved under the name of the table and not under the name it is published under: ComfyUI-GGUF pairs the two by their names, and a projector called `mmproj-F16.gguf` is never found.

### The variants that are not pinned yet

The Q8, bf16 and fp8 files are **not yet tested** by the studio, and it pins no hash for them. Take them from the repository of the model and check the file list there before the studio asks for them:

| Variant | Repository | The name follows |
|---|---|---|
| Qwen-Image 2.1 Turbo, Q8 | [abenzerps/Qwen-Image-2.1-Turbo-Quantized](https://huggingface.co/abenzerps/Qwen-Image-2.1-Turbo-Quantized) | the pinned name with the quant changed: `qwen-image-2.1-turbo-Q8_K_M.gguf` |
| Qwen-Image 2.1 Turbo, bf16 and fp8 | [Comfy-Org/Qwen-Image-2.1](https://huggingface.co/Comfy-Org/Qwen-Image-2.1) | the same model in safetensors: `qwen-image-2.1-turbo-bf16.safetensors`, `qwen-image-2.1-turbo-fp8.safetensors` |
| FLUX.2 Klein 4B, Q8 | [unsloth/FLUX.2-klein-4B-GGUF](https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF) | the pinned name with the quant changed: `flux-2-klein-4b-Q8_K_M.gguf` |
| FLUX.2 Klein 4B, bf16 | [Comfy-Org/flux2-dev](https://huggingface.co/Comfy-Org/flux2-dev) | the same model in safetensors: `flux-2-klein-4b-bf16.safetensors` |
| Krea 2, Q8 | [byteshape/Krea-2-Turbo-GGUF](https://huggingface.co/byteshape/Krea-2-Turbo-GGUF) | the pinned name with the quant changed; Krea's name carries its bits per weight too, and that changes with the quant |
| Krea 2, bf16 | [byteshape/Krea-2-Turbo-GGUF](https://huggingface.co/byteshape/Krea-2-Turbo-GGUF) | the same model in safetensors: `Krea-2-Turbo-bf16.safetensors` |

The name is the pattern to look for, not a promise: read the file list of the repository, and take the hash from there too.

### Checking a file

The hash of a file is what says that it is the file that was meant. Read it with the tool of your system:

```sh
# macOS and Linux
shasum -a 256 ~/ComfyUI/models/diffusion_models/qwen-image-2.1-turbo-Q4_K_M.gguf

# Windows PowerShell
Get-FileHash "$env:USERPROFILE\ComfyUI\models\diffusion_models\qwen-image-2.1-turbo-Q4_K_M.gguf" -Algorithm SHA256
```

The hashes of the pinned files:

```text
d28bd7607b3096b1348c77df4e82f3e0d39fcfafc68d23cbb8a8ee15bbb20746  qwen-image-2.1-turbo-Q4_K_M.gguf
7754425e55e7bea2bfde4dde59a4cc236cb44e5ee9c215ea66ef8d47012824eb  qwen3vl_8b_w4a8.safetensors
0b25d143c8469b342bc5af3bce92b783bf6b0636d285f7b2f75e38af63af9a15  flux-2-klein-4b-Q4_K_M.gguf
f6f851777709861056efcdad3af01da38b31223a3ba26e61a4f8bf3a2195813a  Qwen3-4B-Q4_K_M.gguf
d64f3a68e1cc4f9f4e29b6e0da38a0204fe9a49f2d4053f0ec1fa1ca02f9c4b5  flux2-vae.safetensors
aed789ae9aa361aa8775bec16da647898d39b2cbbab8e15d35664e5778869c12  Krea-2-Turbo-Q4_K_S-4.27bpw.gguf
d4dcd426bfba75752a312b266b80fec8136fbaca13c62d93b7ac41fa67f0492b  Qwen3-VL-4B-Instruct-Q4_K_M.gguf
1b9f4e92f0fbda14d7d7b58baed86039b8a980fe503d9d6a9393f25c0028f1fc  Qwen3-VL-4B-Instruct-mmproj-F16.gguf
a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f  qwen_image_vae.safetensors
```

The VAE of the Qwen-Image 2.1 family (`qwen_image_2.1_vae_bf16.safetensors`) has no pinned hash yet: check it against the hash the repository publishes.

## 4. Set the profile and the defaults

**The profile is the model the studio runs.** The public build ships one picture model and no LoRA: the official Qwen-Image 2.1 Turbo, the id `qwen-turbo-8`. Klein is the fast option and is a family of its own: its files go into the same folders, and its engine appears in Quick Create as **Klein** when they are there.

To set the profile, put one line in the settings file (`<data root>/connectors.env`, or wherever **Advanced > The settings file** says it is) and restart the studio:

```text
STUDIO_MAC_MODEL_PROFILE=qwen-turbo-8
```

**Then set the two numbers the table gives you**, in Settings, under **Everyday > New-picture defaults > More**:

| Setting | What to set it to |
|---|---|
| **Most pictures per edit** | the number of the table (2, 3, 6, 10 or 16) |
| **Shrink pose pictures** | on, with **Pose picture size** at 0.25 MP or 0.5 MP, and off from 128 GB |

Both are defaults and not locks: the model says what it can take, the studio takes the smaller of the two numbers, and you may change either of them later.

The row just above **About** on the Settings screen, **This machine**, says what Vollen Studio found out about the render machine and what it recommends. It shows the chip, the memory, the free room of the volume that keeps the models, the version of ComfyUI, and then every family with the sizes: which files of each size are there, how large the files that are there are, and the size this machine should use. The size that is recommended is never shown as one that is installed.

When ComfyUI runs on another machine, the studio reads that machine's `/system_stats`, says that the model files are there, and shows **Install on the ComfyUI machine**.

Only the sizes whose file names are known are listed. A size whose files this build cannot name is not offered: the row says that the names of the files of that size are not known yet, and the sizes that are known are listed with their files, their room on the disk and the memory they need.
