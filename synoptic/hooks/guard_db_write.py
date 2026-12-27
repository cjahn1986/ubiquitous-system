#!/usr/bin/env python3
"""Claude Code PreToolUse hook: keep Claude from writing to the Synoptic database directly.

All writes must go through the `syn` gateway (BRIEF.md ground rule 7). This hook blocks:
  * Write / Edit / MultiEdit / NotebookEdit on the database files;
  * Bash commands that reference the database AND either run SQL writes, feed sqlite3
    a script, or remove/move/overwrite/redirect onto the file.
Read-only `sqlite3 synoptic.db "SELECT ..."` and every `syn ...` command are allowed.

It also makes Claude Code ASK the owner before any `syn lookup` runs (BRIEF.md section 12):
a lookup sends a DOI, PMID or title to an outside service, so the owner approves each one.
And it asks before `syn propose accept` / `syn propose reject`, or a POST to the dashboard's
review routes (BRIEF.md section 13): Claude proposes, the owner decides.

Protocol: reads the hook JSON on stdin; exit 0 = allow, exit 2 = block (reason on stderr,
which Claude Code shows to Claude); exit 0 with a JSON `permissionDecision: "ask"` on stdout =
show the owner a permission prompt. This is a guard rail for an assistant, not a security
boundary; the database's own triggers are the second layer.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

DB_NAME_RE = re.compile(r"synoptic\.db(?:-wal|-shm|-journal)?$", re.IGNORECASE)
DB_SUFFIXES = (".db", ".db-wal", ".db-shm", ".db-journal", ".sqlite", ".sqlite3")
# A reference to the database inside a shell command.
DB_REF_RE = re.compile(r"synoptic\.db\b|\$\{?SYNOPTIC_HOME\}?[^\s'\"]*\.db", re.IGNORECASE)
SQL_WRITE_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|vacuum|attach|detach|reindex)\b"
    r"|\bpragma\s+\w+\s*=|\.import\b|\.restore\b|\.read\b|\.load\b|\.clone\b|\.recover\b|\.save\b|\.backup\b",
    re.IGNORECASE)
DESTRUCTIVE_RE = re.compile(r"\b(rm|unlink|shred|truncate|mv)\b[^;&|]*synoptic\.db", re.IGNORECASE)
REDIRECT_RE = re.compile(r">>?\s*['\"]?[^\s;&|'\"]*synoptic\.db", re.IGNORECASE)
COPY_CMDS = ("cp", "install", "rsync", "scp", "ln")
# `syn lookup`, `.venv/bin/syn lookup`, `python -m synoptic lookup`, `python -m synoptic.cli lookup`
LOOKUP_RE = re.compile(r"(?:\bsyn(?:\.exe)?|-m\s+synoptic(?:\.cli)?)\s+lookup\b", re.IGNORECASE)
ASK_LOOKUP = ("Synoptic: `syn lookup` sends a DOI, PMID or title to an outside service (Crossref, OpenAlex "
              "or PubMed). Nothing from the documents' text is sent. The owner approves each lookup.")

# `syn propose accept|reject` in any of the same spellings
DECIDE_RE = re.compile(r"(?:\bsyn(?:\.exe)?|-m\s+synoptic(?:\.cli)?)\s+propose\s+(accept|reject)\b",
                       re.IGNORECASE)
# an HTTP client posting to the dashboard's review routes
DASH_DECIDE_RE = re.compile(r"\b(curl|wget|http|httpie|python3?)\b.*/proposals/(\d+/)?(accept|reject|bulk)\b",
                            re.IGNORECASE)
ASK_DECIDE = ("Synoptic: this accepts or rejects proposed claims. Claude proposes and the owner decides "
              "(BRIEF.md section 13), so the owner approves each decision made on their behalf.")

HELP = ("Synoptic ground rule 7: all database writes go through the `syn` gateway "
        "(e.g. `syn add`, `syn claim add`, `syn claim supersede`, `syn entity add`). "
        "Direct writes to synoptic.db are blocked. Read-only queries are fine: "
        "`sqlite3 synoptic.db \"SELECT ...\"` or `syn claims --json`.")


def synoptic_home() -> Path | None:
    env = os.environ.get("SYNOPTIC_HOME")
    if env:
        return Path(env).expanduser().resolve()
    proj = os.environ.get("CLAUDE_PROJECT_DIR")
    if proj:
        for cand in (Path(proj) / "data", Path(proj) / "synoptic" / "data"):
            if cand.exists():
                return cand.resolve()
    return None


def is_db_file(path_str: str) -> bool:
    if not path_str:
        return False
    p = Path(path_str)
    if DB_NAME_RE.search(p.name):
        return True
    home = synoptic_home()
    if home and p.name.lower().endswith(DB_SUFFIXES):
        try:
            p.expanduser().resolve().relative_to(home)
            return True
        except ValueError:
            pass
    return False


def _segments(command: str) -> list[str]:
    """Split a command line on ;, &&, ||, | and newlines (quoting is not parsed)."""
    return [s for s in re.split(r"\s*(?:;|&&|\|\||\||\n)\s*", command) if s.strip()]


def check_bash(command: str) -> str | None:
    if not DB_REF_RE.search(command):
        return None
    if DESTRUCTIVE_RE.search(command):
        return "removing, moving or truncating the database file"
    if REDIRECT_RE.search(command):
        return "redirecting output onto the database file"
    for seg in _segments(command):
        tokens = [t.strip("'\"") for t in seg.split()]
        if not tokens:
            continue
        cmd = Path(tokens[0]).name
        if cmd in COPY_CMDS and len(tokens) > 2 and DB_REF_RE.search(tokens[-1]):
            return "copying a file onto the database"  # copying FROM it (a backup) is fine
        if cmd == "dd" and re.search(r"\bof=\S*synoptic\.db", seg, re.IGNORECASE):
            return "writing onto the database file with dd"
        if cmd == "tee" and any(DB_REF_RE.search(t) for t in tokens[1:]):
            return "writing onto the database file with tee"
        if "tee" in tokens and any(DB_REF_RE.search(t) for t in tokens[tokens.index("tee") + 1:]):
            return "writing onto the database file with tee"
    uses_sqlite = re.search(r"\bsqlite3?\b", command)
    if uses_sqlite and SQL_WRITE_RE.search(command):
        return "running a SQL write against the database"
    if re.search(r"\bsqlite3\b[^|;&]*synoptic\.db", command):
        # sqlite3 with input piped or redirected in, or no SQL argument (interactive shell).
        if re.search(r"\|\s*sqlite3\b", command) or re.search(r"\bsqlite3\b[^|;&]*<", command):
            return "feeding a script to sqlite3 (cannot verify it is read-only)"
        m = re.search(r"\bsqlite3\b(?:\s+-\S+)*\s+\S*synoptic\.db['\"]?\s*(.*)", command)
        if m is not None and not m.group(1).strip():
            return "opening an interactive sqlite3 shell on the database"
    if re.search(r"\b(python3?|py|node|perl|ruby)\b", command) and SQL_WRITE_RE.search(command):
        return "a script that writes SQL to the database"
    return None


def decide(payload: dict) -> str | None:
    tool = payload.get("tool_name", "")
    inp = payload.get("tool_input") or {}
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        if is_db_file(path):
            return f"{tool} on the database file {path}"
        return None
    if tool == "Bash":
        return check_bash(inp.get("command", ""))
    return None


def needs_owner(payload: dict) -> str | None:
    """A reason to ask the owner first (an outside lookup, or a decision on a proposal), or None."""
    if payload.get("tool_name") != "Bash":
        return None
    command = (payload.get("tool_input") or {}).get("command", "")
    if LOOKUP_RE.search(command):
        return ASK_LOOKUP
    if DECIDE_RE.search(command) or DASH_DECIDE_RE.search(command):
        return ASK_DECIDE
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0  # never break the session on malformed input
    reason = decide(payload)
    if reason:
        print(f"Blocked by Synoptic database-write hook: {reason}. {HELP}", file=sys.stderr)
        return 2
    ask = needs_owner(payload)
    if ask:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": ask}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
