"""Unit tests for scripts/check_verifier_imports.py.

This is a CI gate with no test of its own until now, which is the worst shape a
check can be in: a bug here does not fail loudly, it passes everything. The two
things worth pinning are the ones a silent bug would sit in.

**The `--with` parse must keep version pins.** `tests/test.sh` pins every
scientific dependency so that grading cannot drift between runs. If this script
parsed `numpy==2.2.6` down to `numpy`, it would resolve a different environment
from the one verifiers actually use and report it as healthy - the exact
opposite of the job.

**The retry must distinguish a damaged cache from a broken task.** A corrupt
`uv` cache fails as a missing *compiled submodule* of an installed package,
which reads identically to a real dependency bug. Getting this backwards means
either crying wolf on every stale cache or waving through a genuinely broken
verifier.

`uvx` is never invoked: every test here substitutes `_import_attempt`, so the
logic is exercised without a network or a Linux container.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import check_verifier_imports as cvi
import pytest


def completed(returncode: int, stderr: str = "", stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["uvx"], returncode=returncode, stdout=stdout, stderr=stderr)


def make_task(root: Path, test_sh: str | None, *, checks: bool = True) -> Path:
    task = root / "01_example"
    (task / "tests" / "correctness").mkdir(parents=True)
    if test_sh is not None:
        (task / "tests" / "test.sh").write_text(test_sh)
    if checks:
        (task / "tests" / "correctness" / "checks.py").write_text("import rewardkit\n")
    return task


# --------------------------------------------------------------------------
# parsing the verifier environment out of test.sh
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, expected",
    [
        ("uvx --with numpy==2.2.6 rewardkit /tests", ["numpy==2.2.6"]),
        ("uvx --with 'numpy==2.2.6' rewardkit /tests", ["numpy==2.2.6"]),
        ('uvx --with "numpy==2.2.6" rewardkit /tests', ["numpy==2.2.6"]),
        ("uvx --with=numpy==2.2.6 rewardkit /tests", ["numpy==2.2.6"]),
        ("uvx --with MDAnalysis==2.9.0 --with pandas==2.3.3 x", ["MDAnalysis==2.9.0", "pandas==2.3.3"]),
        ("uvx --with 'physical_validation==1.0.5' x", ["physical_validation==1.0.5"]),
        ("uvx --from 'harbor-rewardkit==0.1.*' rewardkit /tests", []),
    ],
)
def test_with_flags_are_parsed_with_their_pins(tmp_path: Path, line: str, expected: list[str]) -> None:
    """Dropping the version would resolve an environment no verifier runs."""
    assert cvi._with_flags(make_task(tmp_path, line)) == expected


def test_a_task_with_no_test_sh_declares_no_extras(tmp_path: Path) -> None:
    assert cvi._with_flags(make_task(tmp_path, None)) == []


def test_every_real_test_sh_parses_to_pinned_requirements() -> None:
    """No task may inject an unpinned dependency; CI would not notice by itself."""
    unpinned = [
        f"{task.name}: {package}"
        for task in sorted(p for p in cvi.TASKS_DIR.iterdir() if p.is_dir())
        for package in cvi._with_flags(task)
        if "==" not in package
    ]
    assert unpinned == []


# --------------------------------------------------------------------------
# a damaged cache is not a broken task
# --------------------------------------------------------------------------


def test_a_clean_import_is_not_reported(tmp_path: Path, monkeypatch) -> None:
    task = make_task(tmp_path, "uvx rewardkit /tests")
    monkeypatch.setattr(cvi, "_import_attempt", lambda *a, **k: completed(0))
    assert cvi._check_task(task) is None


def test_a_failure_that_clears_on_no_cache_blames_the_cache(tmp_path: Path, monkeypatch, capsys) -> None:
    """The one case that must not be reported as a task failure."""
    task = make_task(tmp_path, "uvx rewardkit /tests")
    attempts = []

    def attempt(_task, _checks, *, no_cache):
        attempts.append(no_cache)
        return completed(0) if no_cache else completed(1, "No module named 'pandas._libs.pandas_parser'")

    monkeypatch.setattr(cvi, "_import_attempt", attempt)
    assert cvi._check_task(task) is None
    assert attempts == [False, True], "must retry, and only the retry may skip the cache"
    assert "cache - not this task - is at fault" in capsys.readouterr().err


def test_a_failure_that_survives_no_cache_is_reported(tmp_path: Path, monkeypatch) -> None:
    task = make_task(tmp_path, "uvx rewardkit /tests")
    monkeypatch.setattr(cvi, "_import_attempt", lambda *a, **k: completed(1, "boom"))
    monkeypatch.setattr(cvi, "_diagnostics", lambda *a: "")
    error = cvi._check_task(task)
    assert error is not None
    assert "01_example" in error and "boom" in error


def test_a_task_without_checks_py_is_skipped(tmp_path: Path, monkeypatch) -> None:
    """Nothing to import is not a failure - `validate_tasks` owns that error."""
    task = make_task(tmp_path, "uvx rewardkit /tests", checks=False)
    monkeypatch.setattr(cvi, "_import_attempt", lambda *a, **k: pytest.fail("should not have run"))
    assert cvi._check_task(task) is None


def test_import_attempt_checks_every_nested_python_file(tmp_path: Path, monkeypatch) -> None:
    """Match Reward Kit's recursive discovery rather than importing only checks.py."""

    task = make_task(tmp_path, "uvx rewardkit /tests")
    helper = task / "tests" / "correctness" / "helpers" / "scientific_probe.py"
    helper.parent.mkdir()
    helper.write_text("import missing_scientific_dependency\n")
    captured = {}

    def fake_uvx(_task, program, *args, no_cache):
        captured["program"] = program
        captured["args"] = args
        captured["no_cache"] = no_cache
        return completed(0)

    monkeypatch.setattr(cvi, "_uvx_python", fake_uvx)
    cvi._import_attempt(task, task / "tests" / "correctness", no_cache=False)

    assert str(task / "tests" / "correctness" / "checks.py") in captured["program"]
    assert str(helper) in captured["program"]
    assert captured["args"] == ()
    assert captured["no_cache"] is False


def test_uvx_python_resolves_the_same_environment_as_test_sh(tmp_path: Path, monkeypatch) -> None:
    """The command must carry rewardkit's pin and every pinned `--with` from
    test.sh; anything else checks an environment no verifier runs in.
    """
    task = make_task(tmp_path, "uvx --with numpy==2.2.6 --with 'MDAnalysis==2.9.0' rewardkit /tests")
    seen: list[list[str]] = []
    monkeypatch.setattr(cvi.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or completed(0))

    cvi._uvx_python(task, "print(1)", "arg1", no_cache=False)
    assert seen[0] == [
        "uvx", "--from", "harbor-rewardkit==0.1.*",
        "--with", "numpy==2.2.6", "--with", "MDAnalysis==2.9.0",
        "python3", "-c", "print(1)", "arg1",
    ]  # fmt: skip


def test_uvx_python_bypasses_the_cache_only_when_asked(tmp_path: Path, monkeypatch) -> None:
    """--no-cache is the retry that tells a corrupt cache from a broken task; on
    the first attempt it would make every CI run re-download everything.
    """
    task = make_task(tmp_path, "uvx rewardkit /tests")
    seen: list[list[str]] = []
    monkeypatch.setattr(cvi.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or completed(0))
    cvi._uvx_python(task, "pass", no_cache=False)
    cvi._uvx_python(task, "pass", no_cache=True)
    assert "--no-cache" not in seen[0]
    assert "--no-cache" in seen[1]
    assert seen[1].index("--no-cache") < seen[1].index("python3"), "a flag after python3 goes to Python, not uvx"


# --------------------------------------------------------------------------
# diagnostics
# --------------------------------------------------------------------------


def test_diagnostics_are_skipped_when_no_module_name_is_in_the_error(tmp_path: Path, monkeypatch) -> None:
    """Without a module to probe there is nothing to dump, and no uvx run to pay for."""
    monkeypatch.setattr(cvi, "_uvx_python", lambda *a, **k: pytest.fail("should not have probed"))
    assert cvi._diagnostics(tmp_path, "SyntaxError: invalid syntax") == ""


def test_diagnostics_probe_the_module_the_traceback_names(tmp_path: Path, monkeypatch) -> None:
    seen: list[str] = []

    def probe(_task, program, *args, no_cache):
        seen.extend(args)
        assert no_cache, "a cache dump of a broken cache is worthless"
        return completed(0, stdout='{"missing_module": "x"}')

    monkeypatch.setattr(cvi, "_uvx_python", probe)
    out = cvi._diagnostics(tmp_path, "ModuleNotFoundError: No module named 'pandas._libs'")
    assert seen == ["pandas._libs"]
    assert "missing_module" in out


# --------------------------------------------------------------------------
# exit codes
# --------------------------------------------------------------------------


def test_main_returns_zero_when_every_task_imports(monkeypatch, capsys) -> None:
    monkeypatch.setattr(cvi, "_check_task", lambda _task: None)
    assert cvi.main() == 0
    assert "import cleanly" in capsys.readouterr().out


def test_main_returns_one_and_names_each_failure(monkeypatch, capsys) -> None:
    monkeypatch.setattr(cvi, "_check_task", lambda task: f"{task.name}: broken")
    assert cvi.main() == 1
    captured = capsys.readouterr()
    assert "50 task(s) failed" in captured.out
    assert "[FAIL]" in captured.err
