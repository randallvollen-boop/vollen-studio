# Use a ComfyUI on another machine

Vollen Studio can draw with a ComfyUI that is not on this Mac: another machine of yours, on your own network. The pictures travel to that machine and come back. The studio still keeps the gallery, the libraries and the saved prompts here.

This page is for the operator. It says what may be reached, how the token is set up, and what to try at home before you trust it.

## What may be reached

Vollen Studio only talks to a ComfyUI on your own network. The addresses it accepts:

| Address | Example |
|---|---|
| This Mac | `http://127.0.0.1:8188` |
| A home network | `http://192.168.1.5:8188` |
| Tailscale | `http://100.64.0.1:8188` |
| A Tailscale name | `https://studio.tail1234.ts.net` |
| A private name | `http://comfy.local:8188` |
| The unique local IPv6 addresses | `http://[fd00::1]:8188` |

A Tailscale name must carry **https**. A private name (`.local`, or a name with no dot in it) is only accepted when it answers inside your own network.

A public address is refused. If you must use one, set `STUDIO_MAC_COMFY_ALLOW_PUBLIC=1` in the environment of the Mac that runs Vollen Studio, and use **https**. That switch is never a setting of the screen: a public picture service is not a casual toggle.

Vollen Studio itself still listens on `127.0.0.1` only. Nothing about this changes.

## Setting the address

1. Open **Settings** and the **This Mac** row of **Connections** - the picture service. Its panel holds the **Picture service** group.
2. Put the address in the **Address** field.
3. Press **Test connection**. The button tries the address that is in the field, not the one the studio runs with yet, so you may try an address before you save it.

The test says what came back:

| What it says | What it means |
|---|---|
| The picture service answered. | The machine is there and carries what the pictures need. |
| That address is not on your own network. | The address is outside the policy above. |
| The picture service could not be reached. | Nothing answered: the machine is off, or the address is wrong. |
| The picture service took too long to answer. | The machine did not answer in time. |
| The secure connection could not be made. | The certificate was not trusted. |
| The picture service refused the token. | The token is wrong, or the machine wants another header. |
| That address did not answer like ComfyUI. | Something answered, but it is not ComfyUI. |
| ComfyUI is there, but something the pictures need is not. | The nodes or the model files are missing. It says which. |

4. Save the address. A change is used the next time the studio starts: press **Restart this Mac** when it is quiet.

## The token

A ComfyUI behind a proxy often wants a token. Vollen Studio keeps it in the macOS keychain, like the other keys: it is never written to a file, never logged, and never shown again.

In the **Picture service** panel:

- **Add token** asks for the token and puts it in the keychain, and **Replace token** does the same when there is one already.
- **Remove token** takes it away.
- The status line says only whether a token is there.

The token is sent with every request to that machine, and with nothing else. The header is `Authorization` by default, and the token is sent as `Bearer <token>`. A machine that wants another header is told so with `STUDIO_MAC_COMFY_AUTH_HEADER` in the runtime file; a custom header receives the raw token.

The start script reads the token from the keychain at every start, so a token that was added is in use after the next restart.

## A Tailscale example

Your other machine is a Mac on the same tailnet.

1. On that machine, start ComfyUI and note its tailnet address: `tailscale ip -4` says `100.x.y.z`, and the name is `<machine>.<tailnet>.ts.net`.
2. On the Mac that runs Vollen Studio, put `http://100.x.y.z:8188` in the **Address** field and press **Test connection**.
3. If the machine is behind Tailscale Serve, use `https://<machine>.<tailnet>.ts.net` instead. The name must carry https.
4. Add a token when the machine wants one.
5. Restart the studio and make one picture.

## What is not offered when the ComfyUI is elsewhere

| On this Mac | On another machine |
|---|---|
| The ComfyUI output folder is browsed in the Gallery | Not offered: the folder is on that machine |
| The copies of a finished picture are cleaned up here | They stay on that machine: clean them up there |
| Your own LoRAs are put in and taken away here | Install them on the ComfyUI machine |
| The models are downloaded to this Mac | Install them on the ComfyUI machine |

The models are the same files either way: the same names, the same sizes and the same checksums. The **Models** part of Settings says *Install on the ComfyUI machine*, and shows the source, the size and the checksum of every file.

## Cancelling a picture

A cancel stops the picture in Vollen Studio at once. The other machine is only interrupted when that picture is the one it is running: the studio asks the queue of that machine first, and otherwise takes the picture out of that queue. A machine that is shared with other work is never interrupted by a stranger.

## What to try at home

These are the things that cannot be proven without the real machine. Run them once, on your own network, before you rely on it.

- [ ] The **Test connection** button says *The picture service answered.*
- [ ] The machine carries every `/models/<folder>` route the studio asks for. If it does not, the studio falls back to the node list and says so.
- [ ] The model files have the names the studio expects, in the folders the studio expects (the GGUF folders are `unet_gguf` and `clip_gguf`).
- [ ] The custom nodes of the workflow are installed on that machine.
- [ ] A proxy in front of ComfyUI keeps the path prefix for `/prompt`, `/history`, `/view`, `/upload/image` and `/models`.
- [ ] The proxy wants the header the studio sends, and does not use another scheme.
- [ ] The proxy does not limit the size of an upload.
- [ ] The proxy does not answer with a redirect.
- [ ] The certificate of the machine is one the Mac trusts. There is no switch that turns the check off.
- [ ] A big reference picture goes up and a finished picture comes down, over Tailscale or over the home network.
- [ ] The render survives a short break in the network: the studio waits a few failures out and then says the machine is gone.
- [ ] A cancel stops your picture and leaves the other work on that machine alone.
- [ ] The finished pictures of that machine are cleaned up there, by you, in the way you want.
- [ ] The private name of the machine answers the same way every time.
- [ ] The queue, the number of pictures per edit, the pose size and the render timeout suit that machine.
- [ ] One picture goes all the way: the reference goes up, the model loads, the prompt is accepted, the history answers, the picture comes back, the studio restarts and finds the work again, and the token is accepted the whole way.
