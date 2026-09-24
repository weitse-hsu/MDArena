"""scripts/make_regrade_trials.sh: per-trial regrade copies carrying the transcript.

A regrade's separate verifier never sees /logs/agent, so without this the
process judge has nothing to read. The end-to-end test runs the resulting
test.sh and checks the judge is handed the trial's own transcript.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

from test_test_sh_transcript import _dimensions, _run, _staged

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "make_regrade_trials.sh"
TASK = "02_conc_diff_sys_traj"


def _trial(root: Path, name: str = f"{TASK}__abc1234", *, transcript: bool = True) -> Path:
    trial = root / "jobs" / "run" / name
    agent = trial / "agent"
    agent.mkdir(parents=True)
    (trial / "config.json").write_text(json.dumps({"task": {"path": f"/somewhere/else/tasks/{TASK}"}}))
    (agent / "instruction.txt").write_text("the task instruction\n")
    if transcript:
        session = agent / "sessions" / "projects" / "-app" / "s1.jsonl"
        session.parent.mkdir(parents=True)
        session.write_text('{"type": "assistant", "tool": "Bash"}\n')
        (agent / "claude-code.txt").write_text("raw log\n")
    return trial


def _make(dest: Path, *trials: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), str(dest), str(REPO / "tasks"), *map(str, trials)],
        capture_output=True,
        text=True,
    )


def test_copy_is_named_after_the_trial_and_carries_its_transcript(tmp_path: Path) -> None:
    trial = _trial(tmp_path)
    result = _make(tmp_path / "out", trial)
    assert result.returncode == 0, result.stderr

    out = tmp_path / "out" / trial.name
    agent = out / "tests" / ".agent"
    assert (agent / "sessions" / "projects" / "-app" / "s1.jsonl").is_file()
    assert (agent / "claude-code.txt").is_file()
    # The task comes from the tasks dir given, not the path the trial recorded.
    assert 'environment_mode = "separate"' in (out / "task.toml").read_text()

    script = (out / "tests" / "test.sh").read_text()
    assert script.index("cp -a /logs/artifacts/app/. /app/") < script.index("cp -a /tests/.agent/. /logs/agent/")
    assert script.index("cp -a /tests/.agent/. /logs/agent/") < script.index("JUDGE_DIR=/app/.judge")


def test_the_regraded_test_sh_hands_the_judge_the_trials_transcript(tmp_path: Path) -> None:
    trial = _trial(tmp_path)
    _make(tmp_path / "out", trial)
    tests = tmp_path / "out" / trial.name / "tests"

    # Lay the copy out as the verifier image would: /tests is the tests dir,
    # and /logs/agent starts empty.
    root = tmp_path / "container"
    (root / "logs" / "agent").mkdir(parents=True)
    subprocess.run(["cp", "-a", f"{tests}/.", str(root / "tests")], check=True)
    result = _run(tests / "test.sh", root)

    assert _staged(root) == '{"type": "assistant", "tool": "Bash"}\n', result.stderr
    assert "process" in _dimensions(root)


def test_a_trial_without_a_transcript_is_flagged(tmp_path: Path) -> None:
    trial = _trial(tmp_path, transcript=False)
    result = _make(tmp_path / "out", trial)
    assert result.returncode == 0
    assert "has no transcript" in result.stderr


def test_a_trial_whose_task_is_missing_is_refused(tmp_path: Path) -> None:
    trial = _trial(tmp_path)
    (trial / "config.json").write_text(json.dumps({"task": {"path": "/x/tasks/99_not_a_task"}}))
    result = _make(tmp_path / "out", trial)
    assert result.returncode != 0
    assert "99_not_a_task is not in" in result.stderr


def test_symlinks_that_harbor_copies_are_put_back(tmp_path: Path) -> None:
    """Harbor seeds a regrade by copying the trial *following* symlinks, so a
    check that shared files are linked, not duplicated (task 39), failed every
    regraded trial that had passed. The copy records the links and test.sh
    restores them."""
    trial = _trial(tmp_path)
    outputs = trial / "artifacts" / "app" / "outputs"
    (outputs / "shared").mkdir(parents=True)
    (outputs / "shared" / "topol.top").write_text("[ system ]\n")
    (outputs / "leg").mkdir()
    (outputs / "leg" / "topol.top").symlink_to("../shared/topol.top")
    (outputs / "leg_ff").symlink_to("shared")
    # A host-side link added so dangling links resolve; never recorded.
    (trial / "artifacts" / "app" / "inputs").symlink_to(tmp_path)

    _make(tmp_path / "out", trial)
    tests = tmp_path / "out" / trial.name / "tests"
    assert sorted((tests / ".artifact-links").read_text().splitlines()) == [
        "outputs/leg/topol.top\t../shared/topol.top",
        "outputs/leg_ff\tshared",
    ]

    # Replay the restore on artifacts copied the way Harbor copies them.
    app = tmp_path / "app"
    app.mkdir()
    subprocess.run(["cp", "-rL", str(outputs), str(app / "outputs")], check=True)
    assert not (app / "outputs" / "leg_ff").is_symlink()
    script = (tests / "test.sh").read_text()
    end = "done < /tests/.artifact-links"
    loop = script[script.index("while IFS=") : script.index(end) + len(end)]
    loop = loop.replace("/app/", f"{app}/").replace("/tests/", f"{tests}/")
    subprocess.run(["bash", "-c", loop], check=True)

    assert (app / "outputs" / "leg" / "topol.top").is_symlink()
    assert (app / "outputs" / "leg_ff").is_symlink()
    assert (app / "outputs" / "leg" / "topol.top").read_text() == "[ system ]\n"
