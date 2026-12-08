# The MCP server

Vollen Studio ships an MCP server: a small program that speaks the Model Context Protocol over stdio and calls the studio's own HTTP API. It adds no behaviour of its own — every tool is a thin client of a route of the [Agent API](agent-api.md), and the studio stays the only authority. With it, Claude Code, Codex, Antigravity or any other agent can make a picture or a clip on the studio, watch the queue and count the libraries without writing a line of HTTP.

The server is the standard library alone: no new package is installed, and nothing is written into the data folder of the studio. It speaks JSON-RPC 2.0 over stdin and stdout, one message per line, and logs to stderr only.

## Before you start

1. The studio must be running. `curl -s http://127.0.0.1:8190/api/health` says whether it is.
2. The agent must be able to reach the studio. By default that is the loopback of the same machine.
3. You need the Python of the studio: the one in the venv the installer made.

| | The Python of the studio |
|---|---|
| On a Mac | `$HOME/Library/Application Support/ai-stack/studio-mac/venv/bin/python` |
| On Windows | `%LOCALAPPDATA%\VollenStudio\venv\Scripts\python.exe` |

The server also runs as a module: `python -m studio_mac.mcp_server`. That is the same program as the `vollen-studio-mcp` command the installer puts in the venv.

## Claude Code

```sh
claude mcp add vollen-studio -- \
  "$HOME/Library/Application Support/ai-stack/studio-mac/venv/bin/python" \
  -m studio_mac.mcp_server
```

Then ask the agent what the studio can do. `claude mcp list` says whether the server is there; `claude mcp get vollen-studio` shows the command it was given.

## Codex

Codex reads its servers from `~/.codex/config.toml`:

```toml
[mcp_servers.vollen-studio]
command = "/path/to/venv/bin/python"
args = ["-m", "studio_mac.mcp_server"]
```

## Any other client

Every client that reads a JSON block of servers takes the same shape:

```json
{
  "mcpServers": {
    "vollen-studio": {
      "command": "/path/to/venv/bin/python",
      "args": ["-m", "studio_mac.mcp_server"]
    }
  }
}
```

The path is the Python of the studio, not the Python of the system: the studio is a package of its own, and the agent must be able to import it.

## On Windows

The command is the same; the path is the one of the Windows venv. In PowerShell:

```powershell
claude mcp add vollen-studio -- "$env:LOCALAPPDATA\VollenStudio\venv\Scripts\python.exe" -m studio_mac.mcp_server
```

In a JSON block the backslashes are doubled:

```json
{
  "mcpServers": {
    "vollen-studio": {
      "command": "C:\\Users\\you\\AppData\\Local\\VollenStudio\\venv\\Scripts\\python.exe",
      "args": ["-m", "studio_mac.mcp_server"]
    }
  }
}
```

## A studio on another machine

The server asks for the studio on the loopback unless the environment says otherwise. `VOLLEN_STUDIO_URL` names a studio that lives on another machine of your own:

```json
{
  "mcpServers": {
    "vollen-studio": {
      "command": "/path/to/venv/bin/python",
      "args": ["-m", "studio_mac.mcp_server"],
      "env": {
        "VOLLEN_STUDIO_URL": "https://studio.tail1234.ts.net:8190"
      }
    }
  }
}
```

The command line carries it too: `vollen-studio-mcp --url https://studio.tail1234.ts.net:8190`.

These addresses may be reached:

| Address | Example |
|---|---|
| This machine | `http://127.0.0.1:8190` |
| A home network | `http://10.1.2.3:8190` |
| The tailnet | `http://100.64.0.1:8190` |
| A tailnet name | `https://studio.tail1234.ts.net:8190` |
| A private name | `http://studio.local:8190` |

A tailnet name must carry **https**. A public address is refused: the studio has no authentication of its own, and the address is the guard.

## The six tools

| Tool | What it does | Arguments |
|---|---|---|
| `studio_status` | What this studio can do right now: the engines that are ready, the sizes, the limits and the queue | none |
| `make_picture` | Make one picture and wait for it | `prompt` (required), `run_on`, `engine_id`, `size`, `seed`, `loras`, `wait` |
| `job_status` | One job: how far it has come, where its picture is, what went wrong | `job_id` |
| `list_jobs` | The jobs of the studio, newest first — metadata only | `limit` (ten by default, fifty at most) |
| `cancel_job` | Stop a job that runs or waits its turn | `job_id` |
| `list_libraries` | The libraries of the studio, in numbers | none |

A few notes on the tools:

- **The machine.** `run_on` is `this_mac`, the default. `studio_status` lists each engine with its connector. The MCP draws only on this Mac: cloud services are not offered here, because each of them asks the operator for consent first.
- **The engine.** Leave `engine_id` out and the first proven engine of the studio draws the picture. Name one and the studio says so plainly when that engine cannot run here.
- **The size.** `size` takes a preset name — `square-standard`, `portrait-standard`, `wide-small` — or the pixels themselves, `1024x1024`. `studio_status` lists the names.
- **The wait.** `make_picture` waits for the picture, up to fifteen minutes, and answers with the job, the state and the address of the picture on the studio. `wait: false` answers at once with the job that was queued.
- **The seed.** Leave `seed` out for a new one.
- **The LoRAs.** `loras` takes a list of the operator's own LoRAs, each one with the id of the LoRA and the strength it pushes with: `[{"lora_id": "...", "strength": 0.8}]`. Up to four of them ride the picture, in the order they are listed. Leave the list out for no LoRA at all.

A note on private jobs: `job_status` refuses a private job.

## The boundary

The boundary is the boundary of the Agent API, and it is the same one:

- The studio has **no authentication of its own**. Only the loopback, the tailnet and your own private network may be reached; a public address is refused.
- Every change the server makes carries the mark `X-Studio-Request: 1`, exactly as the page of the studio does.
- The server names one connector: `local_comfy`, the picture service on the studio's own machine. It never sets `offbox_consent`, so a picture made through it never leaves the machine.
- The tools that list things carry no words of your own: `list_jobs` gives ids, states, tools and times, and `list_libraries` gives counts. The prompt of a picture is not published anywhere but in the recipe of that one job.

When the studio refuses something, the agent is told in the studio's own words. A failure never arrives as a stack trace.
