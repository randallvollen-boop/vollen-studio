#!/bin/bash
#
# install_voice_isolator.sh — make the Clean voice tool of Studio Mac.
#
#   install_voice_isolator.sh
#
# The voice of a sound is taken out on this Mac, by a model that needs
# torch. The venv of the studio stays small: this script makes a venv of
# its own, beside it, and puts the model in that one.
#
#   <data root>/venv        the venv of the studio
#   <data root>/voice-venv  the venv of the voice
#
# The model is about 256 MB and it is fetched once. Nothing of it ever
# leaves this Mac: the work is made here, and no word of it is sent
# anywhere.
#
# The script may be run again at any time: it does nothing when the
# voice is already there, and it always says where the venv is.
#
# Bash 3.2 (the macOS system bash): no mapfile, no associative arrays, no
# ${x^^} and no `timeout` command.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
#: The folder that holds pyproject.toml and the python package.
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

#: The folder that holds the data of this Mac.
DATA_ROOT="${STUDIO_MAC_DATA_ROOT:-$HOME/Library/Application Support/ai-stack/studio-mac}"
#: The venv of the voice: beside the venv of the studio.
VOICE_VENV="$DATA_ROOT/voice-venv"
#: The package that takes the voice out of a sound.
PACKAGE="inworld-voice-isolation"
#: The program that does the work.
WORKER="voice-isolate"
#: The program that says whether the voice is ready.
DOCTOR="voice-isolate-doctor"

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

note() {
  printf '%s\n' "$1"
}

# ---------------------------------------------------------------------------
# (a) The python
# ---------------------------------------------------------------------------
#
# The model needs a python of its own: 3.12 is the one the studio runs
# on, and the one the venv of the voice is made with.

if ! command -v python3.12 >/dev/null 2>&1; then
  fail "python3.12 is not installed: install it and run this script again"
fi

# ---------------------------------------------------------------------------
# (b) The venv
# ---------------------------------------------------------------------------

if [ ! -x "$VOICE_VENV/bin/python" ]; then
  note "making the venv of the voice at $VOICE_VENV"
  python3.12 -m venv "$VOICE_VENV" ||
    fail "could not make the venv at $VOICE_VENV"
else
  note "the venv of the voice is already there: $VOICE_VENV"
fi

# ---------------------------------------------------------------------------
# (c) The package
# ---------------------------------------------------------------------------
#
# The package is put in once. A venv that already holds the program is
# left alone: running the script twice must not change anything.

if [ -x "$VOICE_VENV/bin/$WORKER" ]; then
  note "the voice is already installed in the venv"
else
  note "installing $PACKAGE"
  "$VOICE_VENV/bin/python" -m pip install --disable-pip-version-check \
    --require-virtualenv --upgrade "$PACKAGE" ||
    fail "could not install $PACKAGE into the venv at $VOICE_VENV"
fi

note "installing the one track per person helper"
"$VOICE_VENV/bin/python" -m pip install "pyannote.audio==4.1.1" ||
  fail "could not install pyannote.audio into the venv at $VOICE_VENV"

if ! "$VOICE_VENV/bin/hf" download \
  pyannote/speaker-diarization-community-1 >/dev/null; then
  note "One track per person needs a Hugging Face sign-in: accept the terms at
https://huggingface.co/pyannote/speaker-diarization-community-1, then run: \"$VOICE_VENV/bin/hf\" auth login"
fi

# ---------------------------------------------------------------------------
# (d) The doctor
# ---------------------------------------------------------------------------
#
# The doctor says whether the voice is ready, and it fetches the model
# the first time it is run. A doctor that says no is not hidden: the
# words of the tool are then the words of the doctor.

if [ -x "$VOICE_VENV/bin/$DOCTOR" ]; then
  note "asking the doctor of the voice"
  "$VOICE_VENV/bin/$DOCTOR" --full ||
    fail "the doctor of the voice says it is not ready yet"
else
  fail "the doctor of the voice is not there: $VOICE_VENV/bin/$DOCTOR"
fi

# ---------------------------------------------------------------------------
# (e) The answer
# ---------------------------------------------------------------------------

note "the venv of the voice: $VOICE_VENV"
note "Clean voice is ready. Start Studio Mac again to see it."
