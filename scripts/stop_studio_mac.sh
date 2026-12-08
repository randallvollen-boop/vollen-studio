#!/bin/bash
#
# stop_studio_mac.sh — stop Studio Mac on this Mac.
#
#   stop_studio_mac.sh
#
# Only the PID in the PID file is stopped, and only after its command line
# has been checked: this script never signals a process it cannot prove is
# our uvicorn, and it never uses a broad `pkill`.
#
# Bash 3.2 (the macOS system bash): no mapfile, no associative arrays, no
# ${x^^} and no `timeout` command.

set -euo pipefail

#: How long the process gets to exit on SIGTERM before it is killed.
STOP_GRACE_S=15

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

# ---------------------------------------------------------------------------
# (a) The paths
# ---------------------------------------------------------------------------

DATA_ROOT="${STUDIO_MAC_DATA_ROOT:-$HOME/Library/Application Support/ai-stack/studio-mac}"
RUNTIME="$DATA_ROOT/runtime"
PID_FILE="$RUNTIME/studio-mac.pid"

# ---------------------------------------------------------------------------
# (b) The PID file
# ---------------------------------------------------------------------------

if [ ! -f "$PID_FILE" ]; then
  printf 'not running\n'
  exit 0
fi

pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
case "$pid" in
  ''|*[!0-9]*)
    rm -f "$PID_FILE"
    printf 'not running\n'
    exit 0
    ;;
esac

if ! kill -0 "$pid" 2>/dev/null; then
  rm -f "$PID_FILE"
  printf 'not running\n'
  exit 0
fi

# The PID is alive: it must still be our uvicorn. A reused PID is NOT ours.
running_cmd="$(ps -o command= -p "$pid" 2>/dev/null || true)"
case "$running_cmd" in
  *uvicorn*studio_mac.app:app*) ;;
  *) fail "process $pid is not Studio Mac, refusing to stop it" ;;
esac

# ---------------------------------------------------------------------------
# (c) TERM first, then KILL
# ---------------------------------------------------------------------------

kill -TERM "$pid" 2>/dev/null || true

waited=0
while [ "$waited" -lt "$STOP_GRACE_S" ]; do
  if ! kill -0 "$pid" 2>/dev/null; then
    break
  fi
  sleep 1
  waited=$((waited + 1))
done

if kill -0 "$pid" 2>/dev/null; then
  kill -KILL "$pid" 2>/dev/null || true
  sleep 1
fi

rm -f "$PID_FILE"
printf 'stopped\n'
