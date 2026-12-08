# Vollen Studio on Windows

The same studio that runs on a Mac runs on a Windows computer, beside a
ComfyUI that is already installed on the same machine. Nothing about the
pictures changes: the same models, the same engines, the same gallery,
the same keys.

The only thing that changes is where the studio keeps its data and where
it keeps the keys.

**Requirements:** Apple Silicon Mac (32 GB+) or Windows 11 PC with an NVIDIA
GPU or ARM64 (32 GB+), ComfyUI 0.46+ with ComfyUI-GGUF.

## Connect to your ComfyUI

ComfyUI on this computer at `127.0.0.1:8188` needs no setup. Otherwise use
**Settings → Connections → This Mac** to enter its address and choose
**Test connection**, or set `$env:STUDIO_MAC_COMFY_URL = "http://192.168.1.50:8188"`
before starting. Put a required token in the same panel; it is stored in Windows
Credential Manager (Keychain on macOS). Install the models on the ComfyUI
machine. Only this machine, home-network, and Tailscale addresses are accepted.
See [Use a ComfyUI on another machine](use-a-comfyui-on-another-machine.md).

| | On a Mac | On Windows |
|---|---|---|
| The data folder | `~/Library/Application Support/ai-stack/studio-mac` | `%LOCALAPPDATA%\VollenStudio` |
| The keys | the login keychain, service `opennanoclaw` | the Windows Credential Manager, service `opennanoclaw` |
| The memory of the machine | `sysctl hw.memsize` | `psutil` |
| The chip of the machine | `sysctl machdep.cpu.brand_string` | the processor of the machine |

The data folder may be named by hand with `STUDIO_MAC_DATA_ROOT`, on
either system. The name of the key service and the name of every key are
the same on both, so a key keeps its name when it moves.

## Before you start

- **Python 3.12.** The arm64 build of the Python installer is the right
  one on a Windows on Arm machine (an NVIDIA N1X, for instance). The
  x64 build works too, under emulation, when the arm64 build of a
  package is missing.
- **Git**, to get the code.
- **ComfyUI, already running** on `http://127.0.0.1:8188`, with
  **ComfyUI-GGUF** installed. ComfyUI is started by hand: the studio
  never starts it, and never binds anything but `127.0.0.1`.

Everything else — the model files, the node packs — is checked by the
installer, which says what is missing.

## Install

From the folder of the checkout:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

The script

1. creates the venv and installs the studio into it,
2. asks ComfyUI whether it answers, and which node classes it carries,
3. asks ComfyUI which model files it holds, and lists the ones that are
   missing with their address and their checksum.

To fetch the missing files as well, name the models folder of ComfyUI:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 `
  -Download -ModelsDir C:\ComfyUI\models
```

Every file is checked with `Get-FileHash` against the checksum the
studio knows. A file whose checksum does not match is reported and
removed: it is never left behind.

## Start

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_vollen_studio.ps1
```

The studio serves `http://127.0.0.1:8189` and opens the browser there.
The venv is created when it is missing, and the product is installed
into it when it is not there yet.

The plain way of starting it works too:

```powershell
$env:STUDIO_MAC_PORT = "8189"
.venv\Scripts\python.exe -m studio_mac
```

To stop it:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop_vollen_studio.ps1
```

## The phone

Tailscale is the way the phone reaches the studio, on Windows as on a
Mac. Install Tailscale, sign in with the same tailnet, and let it serve
the studio over HTTPS:

```powershell
tailscale serve --bg --https 8189 http://127.0.0.1:8189
```

The address Tailscale prints is the address of the studio: open it on
the phone, and the studio comes up on **Create**.

## When something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| `port 8189 is already in use by another process` | Something else holds the port. | Stop it, or start the studio on another port with `-Port 8191`. |
| The studio does not answer within 60 seconds | It did not start. | Read `%LOCALAPPDATA%\VollenStudio\logs\errors.log` — the last twenty lines are printed as well. |
| The picture service is not answering | ComfyUI is not running, or it is on another address. | Start ComfyUI, and check `STUDIO_MAC_COMFY_URL`. |
| `The credential store did not take the key` | The Credential Manager refused the key. | Check that the account of this Windows user may write to it, and try again. |
| A picture is refused for want of memory | The machine has too little free disk, or too little memory for the size asked for. | Free disk space, or ask for a smaller picture. |
| `No module named studio_mac` | The studio is not installed into the venv. | Run `.\scripts\install.ps1` again. |
| The custom node classes are missing | ComfyUI does not carry the packs the graphs need. | Install the packs the installer named, and restart ComfyUI. |

The error log is at `%LOCALAPPDATA%\VollenStudio\logs\errors.log`. It
holds errors only, is capped at 5 MiB and never holds a key, a prompt
or a path.

## What cannot be proven here

The port, the Credential Manager and the emulated Python are properties
of the machine, not of the code. Only a real Windows computer can show
that they work.
