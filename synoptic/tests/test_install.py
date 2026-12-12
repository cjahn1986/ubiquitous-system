"""install.sh: parses, documents itself, refuses unknown options (it does not install here)."""
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "install.sh"
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="bash not available")


def run(*args):
    return subprocess.run([BASH, str(SCRIPT), *args], capture_output=True, text=True, timeout=30)


def test_script_parses():
    assert subprocess.run([BASH, "-n", str(SCRIPT)]).returncode == 0


def test_help_names_the_options():
    r = run("--help")
    assert r.returncode == 0
    for word in ("--minimal", "--check", "externally-managed-environment"):
        assert word in r.stdout


def test_unknown_option_is_refused():
    r = run("--frobnicate")
    assert r.returncode == 2 and "Unknown option" in r.stderr


def test_installs_into_a_venv_never_the_system_python():
    text = SCRIPT.read_text()
    assert "-m venv .venv" in text
    assert ".venv/bin/python -m pip install" in text
    assert "--break-system-packages" not in text
    assert "python3-venv" in text      # the fix it prints when venv is missing
