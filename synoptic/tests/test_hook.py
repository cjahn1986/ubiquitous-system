import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "guard_db_write.py"
sys.path.insert(0, str(HOOK.parent))
import guard_db_write as g  # noqa: E402

DB = "data/synoptic.db"

BLOCK = [
    f'sqlite3 {DB} "INSERT INTO claims VALUES (1)"',
    f"sqlite3 {DB} 'update claims set grade=\"A\"'",
    f'sqlite3 {DB} "DELETE FROM claims"',
    f'sqlite3 {DB} "PRAGMA foreign_keys = OFF"',
    f"sqlite3 {DB} < fix.sql",
    f"cat fix.sql | sqlite3 {DB}",
    f"sqlite3 {DB}",
    f'sqlite3 {DB} ".import rows.csv claims"',
    f"rm -f {DB}",
    f"mv other.db {DB}",
    f"cp other.db {DB}",
    f"echo x > {DB}",
    f"truncate -s 0 {DB}",
    f"dd if=/dev/zero of={DB} bs=1 count=1",
    f"""python3 -c "import sqlite3; sqlite3.connect('{DB}').execute('DROP TABLE claims')" """,
    f"cd data && sqlite3 synoptic.db 'insert into meta values(1,2)'",
]
ALLOW = [
    "syn claims --json",
    'syn claim add --doc 1 --page 1 --quote "we update the record" --statement "Insert this" --kind assertion --grade C',
    f'sqlite3 {DB} "SELECT count(*) FROM claims"',
    f"sqlite3 -readonly {DB} .schema",
    f"cp {DB} backups/synoptic-2026-12-08.bak",
    "ls -la data/",
    "pytest -q",
    'sqlite3 other.db "INSERT INTO t VALUES (1)"',  # not the Synoptic database
]


@pytest.mark.parametrize("cmd", BLOCK)
def test_bash_blocked(cmd):
    assert g.check_bash(cmd), cmd


@pytest.mark.parametrize("cmd", ALLOW)
def test_bash_allowed(cmd):
    assert g.check_bash(cmd) is None, g.check_bash(cmd)


@pytest.mark.parametrize("tool,path,blocked", [
    ("Write", "/x/data/synoptic.db", True),
    ("Edit", "/x/data/synoptic.db-wal", True),
    ("MultiEdit", "synoptic.db-journal", True),
    ("Write", "/x/data/notes.md", False),
    ("Edit", "/x/synoptic/gateway.py", False),
])
def test_file_tools(tool, path, blocked):
    assert bool(g.decide({"tool_name": tool, "tool_input": {"file_path": path}})) is blocked


def test_other_db_files_inside_synoptic_home_are_protected(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNOPTIC_HOME", str(tmp_path))
    assert g.is_db_file(str(tmp_path / "renamed.sqlite"))
    assert not g.is_db_file(str(tmp_path.parent / "elsewhere.sqlite"))


def run(payload):
    return subprocess.run([sys.executable, str(HOOK)], input=payload, text=True, capture_output=True)


def test_hook_process_exit_codes():
    blocked = run(json.dumps({"tool_name": "Bash", "tool_input": {"command": f"rm {DB}"}}))
    assert blocked.returncode == 2 and "syn" in blocked.stderr
    ok = run(json.dumps({"tool_name": "Bash", "tool_input": {"command": "syn docs"}}))
    assert ok.returncode == 0 and ok.stderr == ""
    assert run("not json").returncode == 0  # never break the session
    assert run(json.dumps({"tool_name": "Read", "tool_input": {"file_path": DB}})).returncode == 0


def test_settings_register_the_hook():
    root = Path(__file__).resolve().parents[1]
    for settings, expected in ((root / ".claude" / "settings.json", "hooks/guard_db_write.py"),
                               (root.parent / ".claude" / "settings.json", "synoptic/hooks/guard_db_write.py")):
        if not settings.exists():
            continue
        cfg = json.loads(settings.read_text())
        entry = cfg["hooks"]["PreToolUse"][0]
        assert "Bash" in entry["matcher"] and "Write" in entry["matcher"]
        assert expected in entry["hooks"][0]["command"]


@pytest.mark.parametrize("command", [
    "syn lookup 3 --doi 10.7717/peerj.4375",
    ".venv/bin/syn lookup 3 --pmid 29456894 --apply",
    "cd synoptic && syn lookup 2 --title 'The state of OA'",
    "python -m synoptic lookup 2 --doi 10.1000/x",
    "python3 -m synoptic.cli lookup 2 --doi 10.1000/x",
])
def test_lookup_asks_the_owner(command):
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}}), capture_output=True, text=True)
    assert proc.returncode == 0
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask" and "owner approves" in out["permissionDecisionReason"]


@pytest.mark.parametrize("command", [
    "syn propose accept 3",
    "syn propose accept 3 --grade D --actor owner",
    ".venv/bin/syn propose reject 4 5 --reason 'not on the page'",
    "python -m synoptic propose accept 7",
    "curl -s -X POST -d csrf=abc http://127.0.0.1:8765/proposals/3/accept",
    "curl -d 'ids=1&ids=2' 127.0.0.1:8765/proposals/bulk",
])
def test_decisions_on_proposals_ask_the_owner(command):
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}}), capture_output=True, text=True)
    assert proc.returncode == 0
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask" and "owner decides" in out["permissionDecisionReason"]


@pytest.mark.parametrize("command", ["syn claims --json", "syn cite --question 1", "syn show 2",
                                     "syn provenance 1 -o lookup-notes.md",
                                     "syn extract 2 --pages 1-3 -o sheet.md",
                                     "syn propose import proposals.json --actor claude",
                                     "syn propose add --doc 1 --page 2 --quote 'x' --statement 'accept it'",
                                     "syn propose withdraw 3 --reason misread --actor claude",
                                     "syn proposals --status all", "syn propose stats",
                                     "curl -s http://127.0.0.1:8765/review"])
def test_other_syn_commands_are_not_asked(command):
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}}), capture_output=True, text=True)
    assert proc.returncode == 0 and proc.stdout.strip() == ""
