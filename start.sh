#!/bin/bash
# Double-click "Start Resume Tailor.command" on macOS, or run "bash start.sh" on
# Linux. The first run needs internet; after that the app works offline.
cd "$(dirname "$0")" || exit 1

echo
echo "  Resume tailor"
echo "  ============="
echo

# Finder starts this with a minimal PATH, so a Node installed with Homebrew
# would look missing.
if [ "$(uname)" = "Darwin" ]; then
  PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
  export PATH
fi

# LibreOffice is optional (it only checks the page count), but when it is
# installed it should be found: it is not on PATH on macOS.
if [ -z "$SOFFICE_BIN" ]; then
  for candidate in \
    "/Applications/LibreOffice.app/Contents/MacOS/soffice" \
    /usr/bin/soffice \
    /usr/lib/libreoffice/program/soffice \
    /snap/bin/libreoffice; do
    if [ -x "$candidate" ]; then
      SOFFICE_BIN="$candidate"
      export SOFFICE_BIN
      break
    fi
  done
fi

PY=".venv/bin/python"

if [ ! -x "$PY" ]; then
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 was not found. Install Python 3.11 or newer from"
    echo "  https://www.python.org/downloads/"
    echo "then start this again."
    exit 1
  fi
  echo "First run: setting up the app. This takes a few minutes and needs internet."
  echo
  python3 -m venv .venv || {
    echo "Could not create the Python environment."
    exit 1
  }
fi

# One import that needs everything requirements.txt provides, so this check
# cannot drift from that list.
if ! "$PY" -c "import api.main" >/dev/null 2>&1; then
  echo "Installing the pieces this needs. This takes a few minutes and needs internet."
  echo
  "$PY" -m pip install -r requirements.txt || {
    echo "Setup failed. Check the internet connection and try again."
    exit 1
  }
fi

# Building the Word file runs the renderer in node_modules, so Node is needed
# even though the page itself is already built.
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "Node.js was not found. Building the resume needs Node 18 or newer."
  echo "Install it from https://nodejs.org (choose the LTS version), then start this again."
  exit 1
fi

if [ ! -d node_modules ]; then
  echo "Installing the piece that builds the Word file. This needs internet."
  echo
  npm install || {
    echo "Setup failed. Check the internet connection and try again."
    exit 1
  }
fi

"$PY" -m tailor app
