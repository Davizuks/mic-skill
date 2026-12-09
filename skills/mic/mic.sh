#!/usr/bin/env bash
# Entry point of the /mic skill: mic.sh rec | retry | doctor | devices | config | set | setup
#
# `rec` never fails: Claude Code aborts a skill whose inlined command exits
# non-zero, so every outcome is reported as a [mic:...] tag on stdout instead.

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
data="${MIC_SKILL_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/mic-skill}"
python="$data/venv/bin/python"

setup() {
  set -e
  if ! command -v python3 >/dev/null; then
    echo "python3 was not found. Install Python 3.9 or newer and run setup again." >&2
    exit 1
  fi
  mkdir -p "$data"
  if [ ! -x "$python" ]; then
    echo "Creating the Python environment in $data/venv"
    if ! python3 -m venv "$data/venv"; then
      echo "Could not create a virtual environment. On Debian and Ubuntu: sudo apt install python3-venv" >&2
      exit 1
    fi
  fi
  echo "Installing faster-whisper (about 400 MB)"
  "$python" -m pip install --quiet --upgrade pip
  "$python" -m pip install --quiet -r "$here/requirements.txt"
  echo "Downloading the speech model if it is not here yet (about 460 MB for small)"
  "$python" "$here/mic.py" download
  echo "Setup finished."
}

if [ "${1:-rec}" = "setup" ]; then
  setup
  exit 0
fi

if [ ! -x "$python" ]; then
  echo "[mic:setup-needed]"
  exit 0
fi

# Run as a child so a crash can still be reported with a tag, and pass a
# cancellation on so the microphone is released at once.
"$python" "$here/mic.py" "$@" &
recorder=$!
trap 'kill "$recorder" 2>/dev/null' TERM INT HUP
wait "$recorder" || echo "[mic:error] the recorder stopped unexpectedly; see $data/mic.log"
exit 0
