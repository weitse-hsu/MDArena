"""Unit tests for scripts/review_dossier.py.

The dossier is read by a person, so the thing worth testing is not its layout but
its *triage*: which tasks it flags, and - just as much - which it stays quiet
about. A flag that fires on everything is the same as no flag at all, which is
why the suppression cases below are as load-bearing as the detection ones.
"""

from __future__ import annotations

import json
from pathlib import Path

import review_dossier as dossier
import scan_correctness_weights as weights
from review_dossier import CriterionRuns, TaskRuns
from scan_correctness_weights import Registration, TaskScan


def scan_with(*registrations: Registration) -> TaskScan:
    return TaskScan("01_x", list(registrations))


def runs_with(scores: dict[str, list[float]], criteria: dict[str, tuple[int, int]]) -> TaskRuns:
    task_runs = TaskRuns()
    for model, values in scores.items():
        task_runs.scores[model].extend(values)
    for name, (passed, total) in criteria.items():
        task_runs.criteria[name] = CriterionRuns(passed=passed, total=total)
    return task_runs


def write_trial(eval_dir: Path, task: str, model: str, score: float, criteria: list[dict]) -> None:
    trial = eval_dir / model / "jobs" / "2026-01-01__00-00-00" / f"{task}__abc1234"
    (trial / "verifier").mkdir(parents=True)
    (trial / "verifier" / "reward-details.json").write_text(
        json.dumps({"correctness": {"score": score, "criteria": criteria}})
    )


# --------------------------------------------------------------------------
# collect_runs
# --------------------------------------------------------------------------


def test_collect_runs_aggregates_per_task_and_per_criterion(tmp_path: Path) -> None:
    write_trial(tmp_path, "07_x", "Opus", 1.0, [{"name": "a", "value": 1.0}, {"name": "b", "value": 1.0}])
    write_trial(tmp_path, "07_x", "Sonnet", 0.5, [{"name": "a", "value": 1.0}, {"name": "b", "value": 0.0}])
    runs = dossier.collect_runs(tmp_path)
    assert sorted(runs["07_x"].all_scores) == [0.5, 1.0]
    assert runs["07_x"].criteria["a"].passed == 2
    assert runs["07_x"].criteria["b"].passed == 1
    assert runs["07_x"].criteria["b"].total == 2


def test_collect_runs_tolerates_a_missing_or_corrupt_eval_tree(tmp_path: Path) -> None:
    assert dossier.collect_runs(tmp_path / "nope") == {}
    trial = tmp_path / "M" / "jobs" / "ts" / "01_x__aaa1111" / "verifier"
    trial.mkdir(parents=True)
    (trial / "reward-details.json").write_text("{ not json")
    assert dossier.collect_runs(tmp_path) == {}


# --------------------------------------------------------------------------
# flags: detection
# --------------------------------------------------------------------------


def test_no_substantive_check_is_flagged() -> None:
    scan = scan_with(Registration("file_exists", "outputs/a.json", 1.0))
    assert any("NO SUBSTANTIVE CHECK" in f for f in dossier.flags(scan, None))


def test_a_criterion_no_trial_ever_passed_is_flagged() -> None:
    scan = scan_with(Registration("criterion", "matches_stored_frame", 1.0))
    runs = runs_with({"M": [0.5] * 7}, {"matches_stored_frame": (0, 7)})
    assert any("ALWAYS FAILED" in f for f in dossier.flags(scan, runs))


def test_a_substantive_criterion_no_trial_ever_failed_is_flagged() -> None:
    scan = scan_with(Registration("criterion", "answer_is_present", 1.0))
    runs = runs_with({"M": [1.0, 0.5, 1.0]}, {"answer_is_present": (3, 3)})
    assert any("NEVER FAILED" in f for f in dossier.flags(scan, runs))


def test_identical_scores_across_trials_are_flagged() -> None:
    scan = scan_with(Registration("criterion", "c", 1.0))
    runs = runs_with({"A": [0.6667], "B": [0.6667], "C": [0.6667]}, {})
    assert any("NO SPREAD" in f for f in dossier.flags(scan, runs))


def test_a_task_nobody_ever_failed_is_flagged() -> None:
    scan = scan_with(Registration("criterion", "c", 1.0))
    assert any("ALL PASSED" in f for f in dossier.flags(scan, runs_with({"A": [1.0, 1.0]}, {})))


def test_absent_evidence_is_stated_rather_than_implied_clean() -> None:
    scan = scan_with(Registration("criterion", "c", 1.0))
    assert any("no recorded evaluation runs" in f for f in dossier.flags(scan, None))


# --------------------------------------------------------------------------
# flags: suppression, which is what keeps them worth reading
# --------------------------------------------------------------------------


def test_a_presence_check_that_never_failed_is_not_flagged() -> None:
    """`file_exists` passing means the agent made the file. That is not a finding.

    Before this suppression the flag fired on 32 of 50 tasks and carried no
    information; restricted to substantive criteria it fires on 19.
    """
    scan = scan_with(
        Registration("file_exists", "outputs/a.gro", 1.0),
        Registration("criterion", "real_check", 1.0),
    )
    runs = runs_with({"M": [1.0, 0.5, 0.5]}, {"file_exists:outputs/a.gro": (3, 3), "real_check": (1, 3)})
    assert not any("NEVER FAILED" in f for f in dossier.flags(scan, runs))


def test_a_weak_regex_that_never_failed_is_not_flagged() -> None:
    scan = scan_with(
        Registration("file_contains_regex", "final_answer.txt", 1.0, r"\S"),
        Registration("criterion", "real_check", 1.0),
    )
    runs = runs_with({"M": [1.0, 0.5, 0.5]}, {"file_contains_regex:final_answer.txt": (3, 3), "real_check": (1, 3)})
    assert not any("NEVER FAILED" in f for f in dossier.flags(scan, runs))


def test_a_substantive_regex_that_never_failed_is_still_flagged() -> None:
    """The same function does both jobs, so suppression keys on the pattern."""
    scan = scan_with(Registration("file_contains_regex", "outputs/s.gro", 1.0, r"(?m)^\s*\d+(SOL)\s+"))
    runs = runs_with({"M": [1.0, 1.0, 0.5]}, {"file_contains_regex:outputs/s.gro": (3, 3)})
    assert any("NEVER FAILED" in f for f in dossier.flags(scan, runs))


def test_too_few_trials_to_conclude_anything_is_not_flagged() -> None:
    scan = scan_with(Registration("criterion", "c", 1.0))
    runs = runs_with({"M": [1.0, 1.0]}, {"c": (2, 2)})
    assert not any("NEVER FAILED" in f for f in dossier.flags(scan, runs))


def test_sharp_flags_are_ordered_before_informational_ones() -> None:
    scan = scan_with(Registration("file_exists", "a", 1.0))
    found = dossier.flags(scan, None)
    assert "NO SUBSTANTIVE CHECK" in found[0]


# --------------------------------------------------------------------------
# source extraction
# --------------------------------------------------------------------------


def test_criterion_sources_captures_docstring_and_body(tmp_path: Path) -> None:
    checks = tmp_path / "checks.py"
    checks.write_text(
        "from rewardkit import criterion\n"
        "@criterion\n"
        "def has_protein(_w):\n"
        '    """Docstring line."""\n'
        "    return True\n"
    )
    source = dossier.criterion_sources(checks)["has_protein"]
    assert "Docstring line." in source
    assert "return True" in source


def test_criterion_sources_ignores_undecorated_helpers(tmp_path: Path) -> None:
    checks = tmp_path / "checks.py"
    checks.write_text("def _helper(x):\n    return x\n")
    assert dossier.criterion_sources(checks) == {}


def test_criterion_sources_tolerates_unparseable_files(tmp_path: Path) -> None:
    checks = tmp_path / "checks.py"
    checks.write_text("def broken(:\n")
    assert dossier.criterion_sources(checks) == {}


def test_judge_criteria_reads_each_description(tmp_path: Path) -> None:
    judge = tmp_path / "tests" / "process" / "judge.toml"
    judge.parent.mkdir(parents=True)
    judge.write_text(
        '[judge]\nmodel = "claude-opus-5"\n\n'
        '[[criterion]]\ndescription = "Did the agent do X?"\ntype = "binary"\n\n'
        '[[criterion]]\ndescription = "Did the agent do Y?"\ntype = "binary"\n'
    )
    assert dossier.judge_criteria(tmp_path) == ["Did the agent do X?", "Did the agent do Y?"]


# --------------------------------------------------------------------------
# the real tree
# --------------------------------------------------------------------------


def test_renders_every_real_task_without_raising() -> None:
    for task in weights.task_dirs():
        scan = weights.scan_task(task)
        assert dossier.render(task, scan, None).startswith(f"## {task.name}")


def test_the_five_participation_only_tasks_are_flagged_in_the_real_tree() -> None:
    flagged = {
        task.name
        for task in weights.task_dirs()
        if any("NO SUBSTANTIVE CHECK" in f for f in dossier.flags(weights.scan_task(task), None))
    }
    assert flagged == {
        "33_fep_openfe_rbfe_d3",
        "34_fep_openfe_rbfe_def_ox2_s1",
        "35_fep_openfe_abfe_d3",
        "36_fep_openfe_abfe_mglu5r",
        "37_fep_openfe_abfe_a2ar",
    }
