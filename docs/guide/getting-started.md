# Getting started

Vollen Studio runs on one Mac and shows itself in a browser. You can use it on the Mac itself or on your phone over Tailscale.

## What you need

| Thing | Why |
|---|---|
| The Mac running Vollen Studio | It keeps the gallery, the libraries and the API |
| ComfyUI running on that Mac, on `http://127.0.0.1:8188` | It is the picture engine |
| Tailscale on the Mac and on your phone | The only path to the app from outside |
| The Vollen Studio app running | The gallery, the libraries and the API |

ComfyUI is started by hand. The Vollen Studio start script never starts ComfyUI and never downloads a model.

The picture engine may also be another machine of your own: a ComfyUI on the home network or on the tailnet. Vollen Studio then draws with that machine and keeps everything else here. That is written out in [Use a ComfyUI on another machine](use-a-comfyui-on-another-machine.md).

## The address

Vollen Studio itself listens on `127.0.0.1` only. Tailscale Serve publishes it to your tailnet, so the address you open in a browser is:

```text
https://<mac-name>.<tailnet>.ts.net:8190/
```

The port is whatever `STUDIO_MAC_PORT` was set to when the app started. The default port is 8190. The studio opens on **Create** - or on the **Express setup**, on a Mac that has never been set up; the four places of the dock are at the bottom of the screen.

Tailscale `*.ts.net` Host names are accepted automatically. A trusted proxy
with a different Host name must list that name in the comma-separated
`STUDIO_MAC_ALLOWED_HOSTS` setting before the studio starts.

To find the name:

```sh
tailscale status
```

The first line is this Mac. It shows the machine name and the `100.x.y.z` address it holds on the tailnet. That is the `<mac-name>.<tailnet>` part of the URL.

## Three connectivity checks

Run these in order. Each one answers a different question.

1. **Is the app up on this Mac?**

   ```sh
   curl --fail http://127.0.0.1:8190/api/health
   ```

   A healthy answer carries `"ok":true` and the version.

2. **Is the tailnet pointing at it?**

   ```sh
   tailscale serve status
   ```

   You want a rule that forwards the port you chose to `http://127.0.0.1:8190`.

3. **Can the phone reach it?**

   Open `https://<mac-name>.<tailnet>.ts.net:8190/` in the phone browser. The **Create** screen appears, with the dock of the four places at the bottom - or the **Express setup**, on a Mac that has never been set up.

If step 1 fails, the app is not running. If step 1 passes and step 2 shows nothing, the Serve rule is missing. If steps 1 and 2 pass and the phone shows an error, the phone is not on the tailnet.

Serve is tailnet only. Do not turn on Funnel: that would publish the studio to the whole internet.

## Start and stop

From the repository root:

```sh
bash scripts/start_studio_mac.sh
bash scripts/stop_studio_mac.sh
```

The start script:

- refuses to start when the port is already taken;
- creates the virtual environment and installs the package if the venv is missing;
- reads the connector keys from the macOS keychain into the process environment only, never echoing, logging or writing them;
- reads the on/off switches from the settings file — `<data root>/connectors.env` — and only the names it knows;
- starts one uvicorn worker on `127.0.0.1`, writes the PID to `<data root>/runtime/studio-mac.pid`, waits for `/api/health` and prints the address.

The stop script reads that PID file, checks the process really is Vollen Studio, sends `SIGTERM`, waits 15 seconds and sends `SIGKILL` only if it is still alive. It never uses a broad `pkill`.

To pick a port or a data folder:

```sh
STUDIO_MAC_PORT=8190 bash scripts/start_studio_mac.sh
STUDIO_MAC_DATA_ROOT=/tmp/studio-mac bash scripts/start_studio_mac.sh
```

## What happens when you open it

On a Mac that has never been set up, the **Express setup** opens by itself: five short steps that show what this Mac can do and how to make it ready. It is written out below. Once it is done, the studio opens on **Create**: the prompt box, the picks and the button that starts a picture.

The four places you keep returning to are in the dock on a phone and in the rail on a desktop: **Create**, **Gallery**, **Libraries**, **Tools**. The other tools live on **Tools**, where every tile comes from the app itself, not from a list in the interface. A tool that cannot run shows the reason on its tile. **Settings** is the gear at the top right of Tools. It is all written out in [Tools and navigation](tools-and-navigation.md).

## Express setup

The walkthrough has five steps, and the line at the top says where you are: *Step 3 of 5 · Services*.

| Step | What it does |
|---|---|
| **Welcome** | Two ways on: **Express setup**, or **I'll set it up myself** |
| **This Mac** | The address of the picture service, whether it is on, and **Find ComfyUI** or **Cloud only** |
| **Services** | The cloud services that need a key, if there are any. A key is never shown again, and every one of them may be left empty |
| **Choices** | Where new pictures are made, and the provider the **Advisor** and **Describe** use |
| **What works now** | One line for each job: **New picture**, **Edit a picture**, **Make a clip**, **Advisor**, **Describe**, **Upscale** |

You may stop at any step and come back later: the Mac keeps the step you reached, and a restart brings you back to it. The last step ends on the **About** sheet of Settings.

**Settings → Everyday → Express setup** runs the whole walkthrough again, from the beginning.

A service that has just been given a key may need this Mac to start again before it works. The walkthrough says so, and offers **Restart now** or **Continue without restarting**.

## First-run tutorial

The tutorial shows one of each reusable, one step at a time: a saved prompt, a character, an expression, a pose picture, a pose in words, an outfit, a location, and one picture that uses them all.

The tutorial makes nothing itself. Each step says what the reusable is, which one control makes it, and takes you to the screen that has that control - **New prompt**, **To library**, **Add expression**, **Make pose picture**, **Add word pose**, **Make picture**. Do the one thing, come back, and the Mac asks the libraries what they hold: the step is done when its library holds one more thing than it held when the tutorial started. Every step may be skipped, and a skipped step does not come back.

The steps that make a picture say where the pictures run now: on this Mac they are free, and a cloud service costs money per picture. If nothing on this Mac can make a picture yet, the step says so and may be skipped.

The last step is done when a new picture is in the Gallery.

**Settings → Everyday → First-run tutorial** starts the tutorial, and starts it again when it is done. The tutorial never opens by itself: a Mac that was already in use before the tutorial existed never sees it, and the Express setup does not lead into it.

## Where things live

| What | Where |
|---|---|
| Database | `<data root>/studio-mac.db` |
| Pictures the studio made | `<data root>/artifacts/` |
| Character, Pose, Outfit and Location library | `<data root>/assets/` |
| Reference videos | `<data root>/videos/` |
| Browser model files | `<data root>/models/` |
| Error log | `<data root>/logs/errors.log` |

The data root is `~/Library/Application Support/ai-stack/studio-mac` unless you set `STUDIO_MAC_DATA_ROOT`. The interface shows a label, never the path.

## If ComfyUI is not up

Every local tool goes quiet when ComfyUI is not answering, and the banner on Tools says why. Start ComfyUI by hand, then tap **Refresh** in Settings. The app does not restart ComfyUI for you.

When the picture engine is another machine, **Test connection** in the **Picture service** group says what that machine answers, and the address may be tried before it is saved.
