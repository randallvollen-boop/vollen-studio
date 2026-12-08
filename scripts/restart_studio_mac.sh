#!/bin/bash
#
# restart_studio_mac.sh — stop Studio Mac and start it again.
#
#   restart_studio_mac.sh
#
# This script is started by Studio Mac itself, when the operator asks for a
# restart in Settings. It waits a moment, so that the answer to the request
# reaches the phone, then it stops this Mac and starts it again with the
# same STUDIO_MAC_* environment it was given.
#
# It never stops a picture that is being made: the request that starts
# this script is refused while this Mac is busy.
#
# Bash 3.2 (the macOS system bash): no mapfile, no associative arrays, no
# ${x^^} and no `timeout` command.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

#: How long this Mac waits before it stops itself.
RESTART_WAIT_S=1

sleep "$RESTART_WAIT_S"

/bin/bash "$SCRIPT_DIR/stop_studio_mac.sh" || true
/bin/bash "$SCRIPT_DIR/start_studio_mac.sh"
