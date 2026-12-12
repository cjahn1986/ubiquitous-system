#!/bin/bash
# Installs the Python stack (requirements.txt) at the start of every Claude Code CLOUD session.
# Run by the SessionStart hook in .claude/settings.json. On your own computer it exits at once,
# so it never touches your local Python (use a venv + `pip install -r requirements.txt` there).
# Output is kept quiet on purpose: anything printed here is shown to Claude as session context.

if [ "$CLAUDE_CODE_REMOTE" != "true" ]; then
  exit 0
fi

cd "$CLAUDE_PROJECT_DIR" || exit 0
log=/tmp/install_pkgs.log

# pip skips packages that are already installed, so this is quick when nothing is missing.
if ! PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1 \
     python3 -m pip install --quiet -r requirements.txt >"$log" 2>&1; then
  echo "Note: installing requirements.txt failed in this cloud session; some Python packages may be missing. Details: $log"
fi
exit 0
