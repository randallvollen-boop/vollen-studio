# Agent API

Vollen Studio has a plain HTTP API on the Mac itself. It is the same API the browser uses, so an agent (Claude Code, a script, anything with curl) can make pictures, read recipes and drive the libraries.

## The two ways in

- **[MCP server](mcp.md)** — the way to drive the studio from an agent. It is a small program that speaks the Model Context Protocol, so Claude Code, Codex or any other agent works with the studio without writing HTTP at all.
- **`/openapi.json`** — the live inventory of every route this Mac serves, with the shape of every request and every answer. It is written by the running product, so it is never out of date.

There is no third list of routes to keep in step: the OpenAPI document is the one, and it is the product itself that writes it.

```sh
curl -s http://127.0.0.1:8190/openapi.json
```

## The boundary

- The app listens on `127.0.0.1` only, on the port `STUDIO_MAC_PORT`.
- The API has **no authentication of its own**. Loopback binding and the tailnet-only Serve rule are what protect it. Never enable Funnel.
- An agent on the Mac talks to it directly. An agent elsewhere on the tailnet reaches it through `https://<mac-name>.<tailnet>.ts.net:8190`.
- **Every request that changes something carries the mark `X-Studio-Request: 1`.** Reading (`GET`) is free; changing (`POST`, `PUT`, `PATCH`, `DELETE`) under `/api` is refused with `403` without the mark. The page of the Mac sends it on every change it makes, and an agent sends it in the same way.

## One example

```sh
curl -s -X POST http://127.0.0.1:8190/api/jobs \
  -H 'Content-Type: application/json' \
  -H 'X-Studio-Request: 1' \
  -d '{
    "tool_id": "quick",
    "connector_id": "local_comfy",
    "capability": "t2i",
    "prompt": "A ceramic mug on a pale oak table, matte glaze, soft directional light, clean background, product photograph.",
    "engine_id": "turbo",
    "width": 1024,
    "height": 1024,
    "references": []
  }'
```

The answer is `202` with a `job_id`. The job runs in the background; `GET /api/jobs/<job_id>` says how far it has come, and `/openapi.json` says what every field of the request and the answer means.

`GET /api/bootstrap` is the other one worth knowing: it carries the tools, the connectors, the engines and the sizes of this Mac, plus the limits. A tool that is not available carries the reason why, and an engine that is not proven carries its own.

## What the API does not say

The job list never carries a prompt. The single-picture views do: the recipe and the prompt library. Both are your own detail views on your own Mac, and the export carries them as well.
