"""Tests for `scripts/make_readable.sh`.

Only the parts that do not need Docker. The chmod itself is deliberately
untested here: it depends on an NFS export with root_squash mapping container
root to the files' owner, which cannot be reproduced in CI. What *can* be
pinned down is that the script refuses bad input clearly instead of running
`docker run` against a path that does not exist.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_readable.sh"


def run(*args, **kwargs):
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, **kwargs)


def test_the_script_is_executable():
    assert SCRIPT.is_file()
    assert SCRIPT.stat().st_mode & 0o111, "must be runnable without an explicit interpreter"


def test_it_is_valid_bash():
    proc = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_no_arguments_prints_usage_and_exits_two():
    proc = run()
    assert proc.returncode == 2
    assert "usage:" in proc.stderr


def test_a_missing_directory_is_named_and_refused(tmp_path):
    proc = run(str(tmp_path / "nope"))
    assert proc.returncode == 1
    assert "not a directory" in proc.stderr


def test_it_uses_strict_mode():
    """`set -euo pipefail` is what stops a failed chmod from being reported as success."""
    assert "set -euo pipefail" in SCRIPT.read_text()


def test_it_chmods_recursively_from_each_session_store():
    """Busybox find accepts a grouped `-o` expression and then applies nothing, silently."""
    body = SCRIPT.read_text()
    assert "chmod -R a+rX" in body
    assert "-name sessions" in body


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck not installed")
def test_shellcheck_is_clean():
    proc = subprocess.run(["shellcheck", str(SCRIPT)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout
