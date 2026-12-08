#!/bin/bash
#
# start_studio_mac.sh — start Studio Mac on this Mac.
#
#   start_studio_mac.sh
#
# Studio Mac is ONE uvicorn worker on 127.0.0.1:8190 in front of the Mac's
# own ComfyUI on 127.0.0.1:8188. This script NEVER binds 0.0.0.0, NEVER
# starts ComfyUI and NEVER downloads a model: the operator starts ComfyUI
# by hand.
#
# The ComfyUI may also be another machine of the operator's own: its
# address is in the runtime file, and its token - when it wants one - is
# read from the macOS keychain like the other keys.
#
# The MiniMax key is read from the macOS keychain into this process's
# environment only. It is never echoed, never logged and never written to
# a file.
#
# Bash 3.2 (the macOS system bash): no mapfile, no associative arrays, no
# ${x^^} and no `timeout` command.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
#: The folder that holds pyproject.toml and the python package.
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

#: The address Studio Mac listens on. Loopback only, always.
HOST="127.0.0.1"

#: How long the app gets to answer /api/health before it is stopped again.
START_WAIT_S=60

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

note() {
  printf '%s\n' "$1"
}

# ---------------------------------------------------------------------------
# (a) The paths
# ---------------------------------------------------------------------------

DATA_ROOT="${STUDIO_MAC_DATA_ROOT:-$HOME/Library/Application Support/ai-stack/studio-mac}"
PORT="${STUDIO_MAC_PORT:-8190}"
VENV="$DATA_ROOT/venv"
RUNTIME="$DATA_ROOT/runtime"
PID_FILE="$RUNTIME/studio-mac.pid"
LOG_FILE="$DATA_ROOT/logs/errors.log"

case "$PORT" in
  ''|*[!0-9]*) fail "STUDIO_MAC_PORT must be a port number" ;;
esac

mkdir -p "$RUNTIME"
mkdir -p "$DATA_ROOT/logs"

# ---------------------------------------------------------------------------
# (b) Is it already running?
# ---------------------------------------------------------------------------

if [ -f "$PID_FILE" ]; then
  running_pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
  case "$running_pid" in
    ''|*[!0-9]*) running_pid="" ;;
  esac
  if [ -n "$running_pid" ] && kill -0 "$running_pid" 2>/dev/null; then
    running_cmd="$(ps -o command= -p "$running_pid" 2>/dev/null || true)"
    case "$running_cmd" in
      *uvicorn*studio_mac.app:app*)
        note "already running at http://$HOST:$PORT/"
        exit 0
        ;;
    esac
  fi
fi

# ---------------------------------------------------------------------------
# (c) Is the port free?
# ---------------------------------------------------------------------------

port_in_use() {
  if command -v nc >/dev/null 2>&1; then
    nc -z "$HOST" "$1" >/dev/null 2>&1
  elif [ -x /usr/bin/nc ]; then
    /usr/bin/nc -z "$HOST" "$1" >/dev/null 2>&1
  else
    curl -fsS --max-time 2 "http://$HOST:$1/" >/dev/null 2>&1
  fi
}

if port_in_use "$PORT"; then
  fail "port $PORT is already in use by another process"
fi

# ---------------------------------------------------------------------------
# (d) The venv
# ---------------------------------------------------------------------------

venv_created=0
if [ ! -x "$VENV/bin/python" ]; then
  if ! command -v python3.12 >/dev/null 2>&1; then
    fail "python3.12 is not installed and the venv is missing: $VENV"
  fi
  python3.12 -m venv "$VENV" || fail "could not create the venv at $VENV"
  venv_created=1
fi

# Check from the project folder: from the repo root, the project folder
# itself would shadow the package of the same name.
if [ "$venv_created" -eq 1 ] ||
   ! (cd "$PROJECT_DIR" && "$VENV/bin/python" -c "import studio_mac.app") >/dev/null 2>&1; then
  "$VENV/bin/python" -m pip install --disable-pip-version-check \
    --require-virtualenv -e "$PROJECT_DIR" \
    || fail "could not install Studio Mac into the venv at $VENV"
fi

# ---------------------------------------------------------------------------
# (e) Connector keys and switches
# ---------------------------------------------------------------------------
#
# Keys come from the macOS keychain (service opennanoclaw) into this
# process's environment only. They are never echoed, never logged and never
# written to a file. A key already in the environment wins.
#
# COMFYUI_AUTH_TOKEN is the token of a ComfyUI that is not on this Mac. It
# is read here like every other key: the connector sends it with every
# request it makes to that machine, and nothing else ever sees it.
#
# The accounts of the services that carry a key and have no connector of
# their own are read here too. The studio keeps them and waits; the key
# is in the environment so that the code that may use them later finds
# them, and nothing else ever sees them.

for key_name in MINIMAX_API_KEY MINIMAX_IMAGE_API_KEY GEMINI_API_KEY MODEL_API_KEY SEEDANCE_API_KEY XAI_API_KEY OPENAI_API_KEY VENICE_API_KEY CUSTOM_CHAT_API_KEY COMFYUI_AUTH_TOKEN CIVITAI_API_TOKEN OPENROUTER_API_KEY FAL_KEY REPLICATE_API_TOKEN RUNWAYML_API_SECRET LUMA_API_KEY ELEVENLABS_API_KEY HF_TOKEN; do
  if [ -z "$(printenv "$key_name" 2>/dev/null || true)" ]; then
    key_value="$(
      security find-generic-password -s opennanoclaw -a "$key_name" -w 2>/dev/null || true
    )"
    if [ -n "$key_value" ]; then
      export "$key_name=$key_value"
    fi
    unset key_value
  fi
done

# The on/off switches (no secrets) live in one env file, one NAME=value per
# line. The file is <data root>/connectors.env, and it is always there:
# the pointer that used to say where it lives is not read any more.
#
# The file is READ AS DATA, never sourced as shell: every line is split at
# its first `=` and only the STUDIO_MAC_* names below are read. A name that
# is not on this list is ignored, and a value may never hold a key.
#
# The list below is exactly the names the settings may write
# (studio_mac/config.py, RUNTIME_FIELDS). A name that the settings write
# and this list does not name would never reach a clean start.
POINTER_FILE="$RUNTIME/config-location"
SWITCHES="$DATA_ROOT/connectors.env"
if [ -f "$POINTER_FILE" ]; then
  printf '%s\n' "note: $POINTER_FILE is no longer read; the settings file is $SWITCHES" >&2
fi

if [ -f "$SWITCHES" ]; then
  while IFS='=' read -r switch_name switch_value; do
    case "$switch_name" in
      STUDIO_MAC_COMFY_AUTH_HEADER|STUDIO_MAC_COMFY_ENABLED|\
      STUDIO_MAC_COMFY_MODELS_ROOT|\
      STUDIO_MAC_COMFY_OUTPUT_ROOT|STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT|\
      STUDIO_MAC_COMFY_URL|STUDIO_MAC_DISK_FLOOR_GB|\
      STUDIO_MAC_GEMINI_IMAGE_ENABLED|STUDIO_MAC_GEMINI_IMAGE_MODEL|\
      STUDIO_MAC_GEMINI_IMAGE_TIMEOUT_S|STUDIO_MAC_GEMINI_IMAGE_URL|\
      STUDIO_MAC_IMPORT_ALLOW_HOSTS|\
      STUDIO_MAC_META_MUSE_ENABLED|STUDIO_MAC_META_MUSE_MODEL|\
      STUDIO_MAC_META_MUSE_TIMEOUT_S|STUDIO_MAC_META_MUSE_URL|\
      STUDIO_MAC_MINIMAX_DESCRIBE_ENABLED|STUDIO_MAC_MINIMAX_DESCRIBE_MODEL|\
      STUDIO_MAC_MINIMAX_DESCRIBE_TIMEOUT_S|STUDIO_MAC_MINIMAX_DESCRIBE_URL|\
      STUDIO_MAC_MINIMAX_IMAGE_ENABLED|STUDIO_MAC_MINIMAX_IMAGE_MODEL|\
      STUDIO_MAC_MINIMAX_IMAGE_TIMEOUT_S|STUDIO_MAC_MINIMAX_IMAGE_URL|\
      STUDIO_MAC_MODEL_PROFILE|\
      STUDIO_MAC_QUEUE_LIMIT|\
      STUDIO_MAC_SEEDANCE_ENABLED|STUDIO_MAC_SEEDANCE_MODEL|\
      STUDIO_MAC_SEEDANCE_TIMEOUT_S|STUDIO_MAC_SEEDANCE_URL|\
      STUDIO_MAC_XAI_GROK_ENABLED|STUDIO_MAC_XAI_GROK_MODEL|\
      STUDIO_MAC_XAI_GROK_TIMEOUT_S|STUDIO_MAC_XAI_GROK_URL|\
      STUDIO_MAC_VENICE_ENABLED|STUDIO_MAC_OPENAI_ENABLED)
        export "$switch_name=$switch_value" ;;
    esac
  done < "$SWITCHES"
fi

# ---------------------------------------------------------------------------
# (f) Start
# ---------------------------------------------------------------------------

export STUDIO_MAC_DATA_ROOT="$DATA_ROOT"
export STUDIO_MAC_PORT="$PORT"

cd "$PROJECT_DIR"
nohup "$VENV/bin/python" -m uvicorn studio_mac.app:app \
  --host "$HOST" \
  --port "$PORT" \
  --workers 1 \
  --timeout-keep-alive 75 \
  --no-access-log \
  --log-level error \
  </dev/null >/dev/null 2>>"$LOG_FILE" &
uvicorn_pid=$!
printf '%s\n' "$uvicorn_pid" > "$PID_FILE"

# ---------------------------------------------------------------------------
# (g) Wait for /api/health
# ---------------------------------------------------------------------------
#
# The wait is bounded by the clock, not by a loop counter: a slow answer
# must not stretch the 60 seconds into minutes.

deadline=$(($(date +%s) + START_WAIT_S))
answered=0
while [ "$(date +%s)" -lt "$deadline" ]; do
  if curl -fsS --max-time 5 "http://$HOST:$PORT/api/health" >/dev/null 2>&1; then
    answered=1
    break
  fi
  if ! kill -0 "$uvicorn_pid" 2>/dev/null; then
    break
  fi
  # A child that died is a zombie until it is reaped, and a zombie still
  # answers `kill -0`.
  proc_state="$(ps -o stat= -p "$uvicorn_pid" 2>/dev/null | tr -d '[:space:]' || true)"
  case "$proc_state" in
    ""|Z*) break ;;
  esac
  sleep 1
done

if [ "$answered" -ne 1 ]; then
  kill "$uvicorn_pid" 2>/dev/null || true
  sleep 1
  kill -KILL "$uvicorn_pid" 2>/dev/null || true
  rm -f "$PID_FILE"
  printf -- '--- last 20 lines of %s ---\n' "$LOG_FILE" >&2
  if [ -f "$LOG_FILE" ]; then
    tail -n 20 "$LOG_FILE" >&2
  fi
  fail "Studio Mac did not answer /api/health within $START_WAIT_S seconds"
fi

note "Studio Mac: http://$HOST:$PORT/"
