#!/bin/bash
#
# install.sh - the installer of Vollen Studio.
#
#   bash scripts/install.sh [--comfy-url URL] [--comfy-root DIR]
#                           [--models-dir DIR] [--download] [--venv DIR]
#
# What it does, in this order:
#
#   1. creates the virtual environment, if it is not there yet;
#   2. installs the pinned dependencies of pyproject.toml into it;
#   3. checks that ComfyUI answers, and that the node classes the studio
#      needs are in its /object_info;
#   4. asks ComfyUI which model files it holds, and prints the ones that are
#      missing with the command that fetches each one.
#
# With --download it fetches them: into the models folder of ComfyUI, with
# the checksum of the registry checked against the file that arrived.
#
# At the end it gives the GGUF loader of ComfyUI-GGUF the architecture of
# the Qwen-Image 2.1 models, but only when such a model is on the machine.
#
# It never uses sudo, it never starts ComfyUI, it never downloads a model
# unless it is asked to, and it never touches a file that is already there.
# Running it twice changes nothing the second time.
#
# Exit: 0 the studio is installed, 1 something is not.

set -euo pipefail

usage() {
  printf 'usage: install.sh [--comfy-url URL] [--comfy-root DIR] [--models-dir DIR] [--download] [--venv DIR]\n' >&2
}

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COMFY_URL="http://127.0.0.1:8188"
COMFY_ROOT="$HOME/ComfyUI"
MODELS_DIR=""
VENV="$ROOT/.venv"
DOWNLOAD=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --comfy-url|--comfy-root|--models-dir|--venv)
      if [ "$#" -lt 2 ]; then
        printf 'install: %s needs a value\n' "$1" >&2
        usage
        exit 2
      fi
      case "$1" in
        --comfy-url) COMFY_URL="$2" ;;
        --comfy-root) COMFY_ROOT="$2" ;;
        --models-dir) MODELS_DIR="$2" ;;
        --venv) VENV="$2" ;;
      esac
      shift
      ;;
    --download)
      DOWNLOAD=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      usage
      exit 2
      ;;
  esac
  shift
done

if [ -z "$MODELS_DIR" ]; then
  MODELS_DIR="$COMFY_ROOT/models"
fi

note() {
  printf '%s\n' "$1"
}

warn() {
  printf '%s\n' "$1" >&2
}

# -- the manifest ------------------------------------------------------------

MANIFEST="$ROOT/scripts/model_manifest.py"
if [ ! -f "$MANIFEST" ]; then
  warn "install: scripts/model_manifest.py is missing"
  exit 1
fi

# -- the virtual environment -------------------------------------------------

if [ ! -x "$VENV/bin/python" ]; then
  PYTHON_BIN=""
  for candidate in python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      break
    fi
  done
  if [ -z "$PYTHON_BIN" ]; then
    warn "install: python3.12 is needed, and it is not on this Mac"
    exit 1
  fi
  note "install: creating the virtual environment in $VENV"
  "$PYTHON_BIN" -m venv "$VENV"
fi

VENV_PY="$VENV/bin/python"

# -- the GGUF loader of ComfyUI-GGUF ------------------------------------------
# A Qwen-Image 2.1 model declares an architecture the stock loader of
# ComfyUI-GGUF does not know, and it refuses the model. When such a model is
# in the models folder, the loader is given that name. Running it twice
# changes nothing the second time.
gguf_compat() {
  if ! "$VENV_PY" -m studio_mac.gguf_compat \
    --comfy-root "$COMFY_ROOT" --models-root "$MODELS_DIR"; then
    warn "install: the Qwen-Image 2.1 loader of ComfyUI-GGUF is not in place"
  fi
}

# -- the pinned dependencies -------------------------------------------------

note "install: installing the pinned dependencies"
"$VENV_PY" -m pip install --disable-pip-version-check --upgrade pip >/dev/null
"$VENV_PY" -m pip install --disable-pip-version-check -e "$ROOT"

# -- the recommendation ------------------------------------------------------

note "install: recommended model set for this machine"
"$VENV_PY" "$ROOT/scripts/recommend_model.py"

if [ "$DOWNLOAD" -eq 1 ]; then
  printf 'Download the missing model files? [y/N] '
  read -r answer || answer=""
  case "$answer" in
    y|Y|yes|YES|Yes) ;;
    *)
      DOWNLOAD=0
      note "install: no model files will be downloaded"
      ;;
  esac
fi

# -- the manifest of the models ----------------------------------------------

TMP="$(mktemp -d "${TMPDIR:-/tmp}/vollen-studio-install.XXXXXX")"

cleanup() {
  if [ -n "${TMP:-}" ] && [ -d "${TMP:-}" ]; then
    rm -rf "$TMP"
  fi
}
trap cleanup EXIT

"$VENV_PY" "$MANIFEST" > "$TMP/manifest.json"

# -- ComfyUI -----------------------------------------------------------------

COMFY_UP=0
if curl -fsS --max-time 30 -o "$TMP/object_info.json" "$COMFY_URL/object_info" \
  2>/dev/null; then
  COMFY_UP=1
  note "install: ComfyUI answers at $COMFY_URL"
else
  warn "install: ComfyUI does not answer at $COMFY_URL"
  warn "install: start ComfyUI by hand and run this again to check the models"
fi

if [ "$COMFY_UP" -eq 1 ]; then
  # The node classes the studio needs, and the ones ComfyUI has.
  "$VENV_PY" - "$TMP/object_info.json" "$TMP/manifest.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    document = json.load(handle)
with open(sys.argv[2], encoding="utf-8") as handle:
    manifest = json.load(handle)

available = set(document) if isinstance(document, dict) else set()
missing_any = False

for family in manifest.get("families") or []:
    nodes = list(family.get("nodes") or [])
    missing = [name for name in nodes if name not in available]
    if not missing:
        continue
    missing_any = True
    print(
        "install: %s needs these node classes:"
        % (family.get("label") or family.get("id") or "")
    )
    for name in missing:
        print("  %s" % name)

if missing_any:
    print(
        "install: the GGUF loaders come from the ComfyUI-GGUF custom node"
    )
    print("install: pack; the rest come from the packs of the models you use.")
else:
    print("install: the node classes the studio needs are all there")
PY
fi

# -- the model files ---------------------------------------------------------

if [ "$COMFY_UP" -eq 1 ]; then
  # The folders of ComfyUI that hold the files the studio needs.
  "$VENV_PY" - "$TMP/manifest.json" > "$TMP/folders.txt" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    manifest = json.load(handle)

folders = []
for model in manifest.get("models") or []:
    for row in model.get("files") or []:
        folder = row.get("folder") or ""
        if folder and folder not in folders:
            folders.append(folder)

for folder in folders:
    print(folder)
PY

  while IFS= read -r folder; do
    [ -n "$folder" ] || continue
    if ! curl -fsS --max-time 30 -o "$TMP/listing-$folder.json" \
      "$COMFY_URL/models/$folder" 2>/dev/null; then
      printf 'null' > "$TMP/listing-$folder.json"
    fi
  done < "$TMP/folders.txt"

  # The files ComfyUI does not hold.
  "$VENV_PY" - "$TMP/manifest.json" "$TMP" > "$TMP/missing.tsv" <<'PY'
import json
import os
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    manifest = json.load(handle)
tmp = sys.argv[2]

names = {}
for model in manifest.get("models") or []:
    for row in model.get("files") or []:
        folder = row.get("folder") or ""
        if folder in names:
            continue
        path = os.path.join(tmp, "listing-%s.json" % folder)
        found = set()
        try:
            with open(path, encoding="utf-8") as handle:
                entries = json.load(handle)
        except (OSError, ValueError):
            entries = None
        if entries is None:
            print("install: ComfyUI did not answer for the folder %s" % folder,
                  file=sys.stderr)
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, str):
                    found.add(entry)
                elif isinstance(entry, dict) and entry.get("name"):
                    found.add(str(entry["name"]))
        names[folder] = found

for model in manifest.get("models") or []:
    for row in model.get("files") or []:
        folder = row.get("folder") or ""
        name = row.get("name") or ""
        if not name:
            continue
        if folder in names and name in names[folder]:
            continue
        print(
            "\t".join(
                [
                    folder,
                    name,
                    str(row.get("size_text") or ""),
                    row.get("sha256") or "",
                    row.get("url") or "",
                ]
            )
        )
PY
fi

if [ ! -f "$TMP/missing.tsv" ]; then
  note "install: the model files were not checked; ComfyUI did not answer"
  gguf_compat
  note "install: the studio is installed. Start ComfyUI and run this again."
  exit 0
fi

if [ ! -s "$TMP/missing.tsv" ]; then
  note "install: every model file the studio needs is already there"
  gguf_compat
  note "install: the studio is installed. Start it with scripts/start_studio_mac.sh"
  exit 0
fi

note "install: these model files are missing:"
while IFS=$'\t' read -r folder name size sha url; do
  [ -n "$name" ] || continue
  target="$MODELS_DIR/$folder/$name"
  printf '  %s (%s)\n' "$name" "$size"
  printf '    curl -L -o "%s" "%s"\n' "$target" "$url"
  if [ -n "$sha" ]; then
    printf '    shasum -a 256 "%s"\n' "$target"
  else
    printf '    (no checksum is published for this file)\n'
  fi
done < "$TMP/missing.tsv"

if [ "$DOWNLOAD" -ne 1 ]; then
  note "install: run this again with --download to fetch them."
  gguf_compat
  exit 0
fi

FAILED=0
while IFS=$'\t' read -r folder name size sha url; do
  [ -n "$name" ] || continue
  if [ -z "$url" ]; then
    warn "install: $name has no address in the registry; it was not fetched"
    FAILED=$((FAILED + 1))
    continue
  fi
  directory="$MODELS_DIR/$folder"
  mkdir -p "$directory"
  target="$directory/$name"
  part="$target.part.$$"
  if [ -z "$sha" ]; then
    warn "install: $name has no published checksum; refusing the download"
    FAILED=$((FAILED + 1))
    continue
  fi
  if [ -f "$target" ] && [ -n "$sha" ]; then
    already="$(shasum -a 256 "$target" | cut -d' ' -f1)"
    if [ "$already" = "$sha" ]; then
      printf 'install: %s is already there\n' "$name"
      continue
    fi
  fi
  printf 'install: fetching %s\n' "$name"
  if ! curl -L --fail --progress-bar -o "$part" "$url"; then
    warn "install: $name could not be fetched"
    rm -f "$part"
    FAILED=$((FAILED + 1))
    continue
  fi
  actual_size="$(wc -c < "$part" | tr -d ' ')"
  if [ "$actual_size" != "$size" ]; then
    warn "install: the size of $name does not match"
    rm -f "$part"
    FAILED=$((FAILED + 1))
    continue
  fi
  got="$(shasum -a 256 "$part" | cut -d' ' -f1)"
  if [ "$got" != "$sha" ]; then
      warn "install: the checksum of $name does not match"
      warn "install: expected $sha"
      warn "install: got      $got"
      warn "install: the file was not kept: $part"
      FAILED=$((FAILED + 1))
    rm -f "$part"
    continue
  fi
  mv "$part" "$target"
  printf 'install: %s is in place\n' "$name"
done < "$TMP/missing.tsv"

if [ "$FAILED" -gt 0 ]; then
  warn "install: $FAILED files were not fetched"
  exit 1
fi

note "install: every model file is in place"
gguf_compat
note "install: the studio is installed. Start it with scripts/start_studio_mac.sh"
exit 0
