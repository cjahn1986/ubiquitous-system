#!/usr/bin/env bash
# One-step setup for Synoptic on Linux and macOS.
#
#   bash install.sh             # venv + Synoptic + pattern engine + tests
#   bash install.sh --minimal   # skip the pattern engine (numpy, scipy, networkx)
#   bash install.sh --check     # also run the acceptance check at the end
#
# Everything goes into synoptic/.venv, so it never touches the system Python
# (that is what the "externally-managed-environment" error protects).
# Running it again is safe: it reuses the venv and upgrades the install.
set -euo pipefail

cd "$(dirname "$0")"
EXTRAS="dev,patterns"
RUN_CHECK=0
for arg in "$@"; do
  case "$arg" in
    --minimal) EXTRAS="dev" ;;
    --check) RUN_CHECK=1 ;;
    -h|--help) sed -n 2,10p "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)" >&2; exit 2 ;;
  esac
done

say() { printf '\n== %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

# 1. A Python that is 3.11 or newer
say "Looking for Python 3.11 or newer"
PY=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$candidate"
    break
  fi
done
[ -n "$PY" ] || fail "Python 3.11+ not found.
  Ubuntu/Debian: sudo apt install python3 python3-venv python3-full
  macOS:         brew install python@3.12"
echo "Using $("$PY" --version) ($(command -v "$PY"))"

# 2. The virtual environment
if [ -x .venv/bin/python ]; then
  say "Reusing the existing virtual environment in synoptic/.venv"
else
  say "Creating a virtual environment in synoptic/.venv"
  if ! "$PY" -m venv .venv; then
    rm -rf .venv
    fail "Python could not create a virtual environment.
  Ubuntu/Debian: sudo apt install python3-venv python3-full
  then run this script again."
  fi
fi

# 3. Synoptic itself
say "Installing Synoptic (extras: $EXTRAS)"
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e ".[$EXTRAS]"
echo "Installed: $(.venv/bin/syn --version 2>/dev/null || echo syn)"

# 4. Tesseract (needed only for scanned PDFs and images)
say "Checking for Tesseract OCR"
if command -v tesseract >/dev/null 2>&1; then
  tesseract --version 2>&1 | head -n 1
else
  echo "Tesseract is not installed. Text PDFs work without it; scans and images need it."
  echo "  Ubuntu/Debian: sudo apt install tesseract-ocr"
  echo "  macOS:         brew install tesseract"
fi

# 5. The library
say "Creating your library"
.venv/bin/syn init

if [ "$RUN_CHECK" = 1 ]; then
  say "Running the acceptance check"
  .venv/bin/syn check
fi

cat <<EOF

Done. In each new terminal, start with:

  cd "$(pwd)"
  source .venv/bin/activate

Then:

  syn check          # acceptance check (runs in a throwaway folder)
  syn add paper.pdf  # put a document in your library
  syn serve --open   # dashboard at http://127.0.0.1:8765

Without activating, call it directly: $(pwd)/.venv/bin/syn
EOF
