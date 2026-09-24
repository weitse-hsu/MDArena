"""scripts/apply_regrades.py: merge a regrade's grade back into the original trial.

The point of merging is that analysis sees the original trial - its task, its
start time, its agent timings - with only the grade replaced. The last test
checks exactly that through the analysis loader itself.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import apply_regrades  # noqa: E402

from analysis.discovery import find_trial_paths  # noqa: E402
from analysis.loader import load_trial_record  # noqa: E402

TASK = "31_traj_ana_na_conductance_6nq0"


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _original(root: Path, *, rewards: dict | None, exception: str | None = None) -> Path:
    trial = root / "jobs" / "2026-09-24__01-56-28" / f"{TASK}__orig123"
    _write(trial / "config.json", {"task": {"path": f"/repo/tasks/{TASK}"}})
    _write(
        trial / "result.json",
        {
            "trial_name": trial.name,
            "task_id": {"path": f"/repo/tasks/{TASK}"},
            "started_at": "2026-09-24T03:14:00Z",
            "finished_at": "2026-09-24T03:18:06Z",
            "agent_execution": {"started_at": "2026-09-24T03:14:10Z", "finished_at": "2026-09-24T03:15:30Z"},
            "verifier": {"started_at": "2026-09-24T03:15:32Z", "finished_at": "2026-09-24T03:18:06Z"},
            "verifier_result": {"rewards": rewards} if rewards else None,
            "exception_info": {"exception_type": exception, "exception_message": "x"} if exception else None,
        },
    )
    (trial / "verifier").mkdir()
    (trial / "verifier" / "test-stdout.txt").write_text("old grading\n")
    if rewards:
        _write(trial / "verifier" / "reward.json", rewards)
    if exception:
        (trial / "exception.txt").write_text(exception)
    return trial


def _regrade(root: Path, source: Path, *, rewards: dict | None, exception: str | None = None) -> Path:
    trial = root / "regrades" / f"{source.name}__new4567"
    _write(
        trial / "config.json",
        {
            "task": {"path": f"/eval/regrade_trials/{source.name}"},
            "source_trial": {"action": "regrade", "type": "local", "path": str(source)},
        },
    )
    _write(
        trial / "result.json",
        {
            "trial_name": trial.name,
            "task_id": {"path": f"/eval/regrade_trials/{source.name}"},
            "started_at": "2026-09-24T16:09:41Z",
            "finished_at": "2026-09-24T16:12:37Z",
            "agent_execution": None,
            "verifier": {"started_at": "2026-09-24T16:09:42Z", "finished_at": "2026-09-24T16:12:37Z"},
            "verifier_result": {"rewards": rewards} if rewards else None,
            "exception_info": {"exception_type": exception} if exception else None,
        },
    )
    (trial / "verifier").mkdir()
    (trial / "verifier" / "test-stdout.txt").write_text("new grading\n")
    if rewards:
        _write(trial / "verifier" / "reward.json", rewards)
    return trial


def test_merge_replaces_only_the_grade_and_keeps_a_backup(tmp_path: Path) -> None:
    source = _original(tmp_path, rewards={"correctness": 0.75, "process": 0.8333})
    before = json.loads((source / "result.json").read_text())
    _regrade(tmp_path, source, rewards={"correctness": 1.0, "process": 1.0})

    assert apply_regrades.main([str(tmp_path / "regrades"), "--backup", str(tmp_path / "backup")]) == 0

    after = json.loads((source / "result.json").read_text())
    assert after["verifier_result"] == {"rewards": {"correctness": 1.0, "process": 1.0}}
    for key in ("trial_name", "task_id", "started_at", "finished_at", "agent_execution", "verifier"):
        assert after[key] == before[key], key
    assert (source / "verifier" / "test-stdout.txt").read_text() == "new grading\n"

    backup = tmp_path / "backup" / "2026-09-24__01-56-28" / source.name
    assert json.loads((backup / "result.json").read_text()) == before
    assert (backup / "verifier" / "test-stdout.txt").read_text() == "old grading\n"
    marker = json.loads((source / "regraded.json").read_text())
    assert marker["rewards_before"] == {"correctness": 0.75, "process": 0.8333}
    assert marker["rewards_after"] == {"correctness": 1.0, "process": 1.0}
    assert marker["regrade_verifier_timing"]["started_at"] == "2026-09-24T16:09:42Z"


def test_a_verifier_exception_is_cleared_but_an_agent_one_is_kept(tmp_path: Path) -> None:
    source = _original(tmp_path, rewards=None, exception="RewardFileNotFoundError")
    _regrade(tmp_path, source, rewards={"correctness": 1.0, "process": 1.0})
    apply_regrades.main([str(tmp_path / "regrades"), "--backup", str(tmp_path / "backup")])
    assert json.loads((source / "result.json").read_text())["exception_info"] is None
    assert not (source / "exception.txt").exists()

    other = tmp_path / "second"
    source = _original(other, rewards={"correctness": 0.5, "process": 0.5}, exception="AgentTimeoutError")
    _regrade(other, source, rewards={"correctness": 1.0, "process": 1.0})
    apply_regrades.main([str(other / "regrades"), "--backup", str(other / "backup")])
    assert json.loads((source / "result.json").read_text())["exception_info"]["exception_type"] == "AgentTimeoutError"


def test_a_failed_regrade_is_not_merged(tmp_path: Path, capsys) -> None:
    source = _original(tmp_path, rewards={"correctness": 0.75, "process": 0.8333})
    before = (source / "result.json").read_text()
    _regrade(tmp_path, source, rewards=None, exception="RewardFileNotFoundError")

    assert apply_regrades.main([str(tmp_path / "regrades"), "--backup", str(tmp_path / "backup")]) == 1
    assert (source / "result.json").read_text() == before
    assert not (tmp_path / "backup").exists()
    assert "the regrade raised RewardFileNotFoundError" in capsys.readouterr().out


def test_dry_run_writes_nothing_and_a_second_merge_is_a_no_op(tmp_path: Path, capsys) -> None:
    source = _original(tmp_path, rewards={"correctness": 0.75, "process": 0.8333})
    before = (source / "result.json").read_text()
    _regrade(tmp_path, source, rewards={"correctness": 1.0, "process": 1.0})
    args = [str(tmp_path / "regrades"), "--backup", str(tmp_path / "backup")]

    assert apply_regrades.main([*args, "--dry-run"]) == 0
    assert (source / "result.json").read_text() == before
    assert not (tmp_path / "backup").exists()

    apply_regrades.main(args)
    capsys.readouterr()
    assert apply_regrades.main(args) == 0
    assert "already merged" in capsys.readouterr().out


def test_analysis_sees_the_original_trial_with_the_new_grade(tmp_path: Path) -> None:
    source = _original(tmp_path, rewards={"correctness": 0.75, "process": 0.8333})
    _regrade(tmp_path, source, rewards={"correctness": 1.0, "process": 1.0})
    apply_regrades.main([str(tmp_path / "regrades"), "--backup", str(tmp_path / "backup")])

    (trial,) = find_trial_paths([tmp_path / "jobs"])
    record = load_trial_record(trial)
    assert record["task_id"] == TASK
    assert record["trial_name"] == source.name
    assert record["started_at"].isoformat() == "2026-09-24T03:14:00+00:00"
    assert (record["correctness"], record["process"]) == (1.0, 1.0)


def test_a_verifier_dir_holding_undeletable_files_is_moved_not_deleted(tmp_path: Path) -> None:
    """On NFS with root_squash the verifier writes subdirectories as `nobody`,
    whose files the host user cannot delete; deleting the old verifier/ then
    failed halfway. Moving the directory whole needs no access to its contents."""
    source = _original(tmp_path, rewards={"correctness": 0.8182, "process": 1.0})
    plots = source / "verifier" / "radial_void_plots"
    plots.mkdir()
    (plots / "leaflet.png").write_text("png")
    plots.chmod(0o555)
    _regrade(tmp_path, source, rewards={"correctness": 1.0, "process": 1.0})
    try:
        assert apply_regrades.main([str(tmp_path / "regrades"), "--backup", str(tmp_path / "backup")]) == 0
        moved = tmp_path / "backup" / "2026-09-24__01-56-28" / source.name / "verifier" / "radial_void_plots"
        assert (moved / "leaflet.png").read_text() == "png"
        assert not (source / "verifier" / "radial_void_plots").exists()
        assert (source / "verifier" / "test-stdout.txt").read_text() == "new grading\n"
    finally:
        for path in tmp_path.rglob("radial_void_plots"):
            path.chmod(0o755)


def test_every_refusal_leaves_the_original_untouched(tmp_path: Path, monkeypatch, capsys) -> None:
    """Each way a merge can be refused must change nothing in the original."""
    source = _original(tmp_path, rewards={"correctness": 0.75, "process": 0.8333})
    before = (source / "result.json").read_text()
    regraded = _regrade(tmp_path, source, rewards={"correctness": 1.0, "process": 1.0})
    backup = tmp_path / "backup"

    def status() -> str:
        return apply_regrades.apply_one(regraded, backup)

    # A backup from an earlier merge is never overwritten.
    (backup / source.parent.name / source.name).mkdir(parents=True)
    assert status().startswith("error") and "already exists" in status()
    (backup / source.parent.name / source.name).rmdir()

    # If the old verifier/ cannot be moved aside, nothing is merged.
    def refuse(*_args):
        raise OSError("cross-device link")

    monkeypatch.setattr(apply_regrades.os, "rename", refuse)
    assert "could not move verifier/" in status()
    monkeypatch.undo()
    assert (source / "verifier" / "test-stdout.txt").read_text() == "old grading\n"

    # A regrade with no rewards, a regrade still running, a directory that is
    # not a regrade, and a source with no result.json are all refused.
    result = json.loads((regraded / "result.json").read_text())
    (regraded / "result.json").write_text(json.dumps({**result, "verifier_result": None}))
    assert "recorded no rewards" in status()
    (regraded / "result.json").unlink()
    assert "still running" in status()
    (regraded / "result.json").write_text(json.dumps(result))
    (source / "result.json").rename(source / "result.json.away")
    assert "has no readable result.json" in status()
    (source / "result.json.away").rename(source / "result.json")
    (regraded / "config.json").write_text("{}")
    assert "not a regrade" in status()

    assert (source / "result.json").read_text() == before
    assert not (source / "regraded.json").exists()
    (tmp_path / "empty").mkdir()
    assert apply_regrades.main([str(tmp_path / "empty"), "--backup", str(backup)]) == 1
    assert "no trial directories" in capsys.readouterr().err
