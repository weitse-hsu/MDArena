"""scripts/make_regrade_task.sh: the patched task copy `harbor trial regrade` needs."""

from __future__ import annotations

from pathlib import Path
import subprocess

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "make_regrade_task.sh"


def _task(root: Path, *, set_line: str = "set -u\n") -> Path:
    task = root / "tasks" / "99_example"
    (task / "tests").mkdir(parents=True)
    (task / "environment" / "inputs").mkdir(parents=True)
    (task / "task.toml").write_text('[task]\nname = "mdarena/example"\n\n[verifier]\ntimeout_sec = 60\n')
    (task / "tests" / "test.sh").write_text(f"#!/usr/bin/env bash\n{set_line}\nuvx rewardkit /tests\n")
    (task / "environment" / "Dockerfile").write_text("FROM mdarena:latest\nCOPY inputs/ /app/inputs/\n")
    (task / "environment" / "inputs" / "system.gro").write_text("x\n")
    return task


def _make(dest: Path, task: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), str(dest), str(task)], capture_output=True, text=True)


def test_copy_is_separate_mode_with_shim_inputs_and_curl(tmp_path: Path) -> None:
    task = _task(tmp_path)
    assert _make(tmp_path / "out", task).returncode == 0
    out = tmp_path / "out" / "99_example"

    assert 'environment_mode = "separate"' in (out / "task.toml").read_text()
    lines = (out / "tests" / "test.sh").read_text().splitlines()
    assert lines[1] == "set -u"
    assert "regrade shim" in lines[3]
    assert (out / "tests" / ".inputs" / "system.gro").is_file()
    assert not (out / "tests" / "inputs").exists()

    dockerfile = (out / "tests" / "Dockerfile").read_text()
    assert "COPY .inputs/ /app/inputs/" in dockerfile
    assert "COPY . /tests/" in dockerfile
    # The judge installer needs curl, which only a normal run's agent
    # installer provides; task 25's image has none.
    assert "command -v curl" in dockerfile
    assert dockerfile.index("COPY . /tests/") < dockerfile.index("command -v curl")
    # The original task is untouched.
    assert "environment_mode" not in (task / "task.toml").read_text()


def test_rerunning_does_not_repeat_any_step(tmp_path: Path) -> None:
    task = _task(tmp_path)
    out = tmp_path / "out" / "99_example"
    _make(tmp_path / "out", task)
    # Patch the copy in place a second time, as a re-run over it would.
    assert _make(tmp_path / "again", out).returncode == 0
    again = tmp_path / "again" / "99_example"
    assert (again / "tests" / "test.sh").read_text().count("regrade shim") == 1
    assert (again / "tests" / "Dockerfile").read_text().count("command -v curl") == 1


def test_a_script_with_no_set_line_is_refused(tmp_path: Path) -> None:
    task = _task(tmp_path, set_line="")
    result = _make(tmp_path / "out", task)
    assert result.returncode != 0
    assert "no `set` line" in result.stderr


def test_every_real_task_gets_the_curl_step(tmp_path: Path) -> None:
    tasks = sorted((REPO / "tasks").glob("2[45]_*"))
    result = subprocess.run(["bash", str(SCRIPT), str(tmp_path), *map(str, tasks)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    for task in tasks:
        assert "command -v curl" in (tmp_path / task.name / "tests" / "Dockerfile").read_text()
