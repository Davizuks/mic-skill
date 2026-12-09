#!/usr/bin/env bash
# Entry point of the /mic skill: mic.sh rec | next | retry | doctor | devices | config | set | setup
#
# `rec` never fails: Claude Code aborts a skill whose inlined command exits
# non-zero, so every outcome is reported as a [mic:...] tag on stdout instead.

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
home="$HOME"
venv_python="bin/python"
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*)
    # Python on Windows takes the home folder from USERPROFILE, and Git Bash may
    # have HOME somewhere else. Both sides must agree on where the data lives.
    home="$(cygpath -u "${USERPROFILE:-$HOME}")"
    venv_python="Scripts/python.exe"
    ;;
esac
data="${MIC_SKILL_HOME:-${XDG_DATA_HOME:-$home/.local/share}/mic-skill}"
python="$data/venv/$venv_python"

find_python() {
  local candidate
  for candidate in python3 python "py -3"; do
    # On Windows a `python3` that only opens the Microsoft Store can be on the
    # PATH, so a candidate counts only if it really runs.
    if $candidate -c 'import sys, venv; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

setup() {
  set -e
  mkdir -p "$data"
  if [ ! -x "$python" ]; then
    local system_python
    if ! system_python="$(find_python)"; then
      echo "Python 3.9 or newer with the venv module was not found." >&2
      echo "Debian and Ubuntu: sudo apt install python3-venv." >&2
      echo "macOS: xcode-select --install, or install Python from python.org." >&2
      echo "Windows: install Python from python.org with 'Add python.exe to PATH' checked." >&2
      exit 1
    fi
    echo "Creating the Python environment in $data/venv"
    $system_python -m venv "$data/venv"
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
