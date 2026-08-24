"""Unit tests for scripts/review_dossier.py.

The dossier is read by a person, so the thing worth testing is not its layout but
its *triage*: which tasks it flags, and - just as much - which it stays quiet
about. A flag that fires on everything is the same as no flag at all, which is
why the suppression cases below are as load-bearing as the detection ones.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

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
    assert any("NO REAL CHECKS" in f for f in dossier.flags(scan, None))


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
    assert "NO REAL CHECKS" in found[0]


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


def test_no_task_is_flagged_no_real_checks_in_the_real_tree() -> None:
    """`33`-`37` carried this flag until they gained reference comparisons.

    Kept as an invariant rather than deleted: the dossier's whole purpose is to
    surface a verifier that measures nothing, so a task acquiring the flag again
    should break the suite and be named by it.
    """
    flagged = {
        task.name
        for task in weights.task_dirs()
        if any("NO REAL CHECKS" in f for f in dossier.flags(weights.scan_task(task), None))
    }
    assert flagged == set()


# --------------------------------------------------------------------------
# contents table
# --------------------------------------------------------------------------


def test_contents_links_resolve_to_real_section_anchors() -> None:
    """A broken anchor makes the index useless for the one thing it is for."""
    import re

    tasks = weights.task_dirs()
    scans = {t.name: weights.scan_task(t) for t in tasks}
    table = dossier.contents(tasks, scans, {})
    linked = set(re.findall(r"\]\(#([^)]+)\)", table))
    # GitHub lowercases heading text to form the anchor; these names are already
    # lowercase apart from nothing, but the rule is what the link must follow.
    assert linked == {t.name.lower() for t in tasks}


def test_contents_reports_share_and_content_weight() -> None:
    scan = TaskScan("33_x", [Registration("file_exists", "outputs/a.json", 1.0)])
    row = dossier.contents([Path("tasks/33_x")], {"33_x": scan}, {})
    assert "| 100% |" in row and "no-real-checks" in row


def test_contents_leaves_the_flag_cell_empty_when_nothing_is_suspected() -> None:
    scan = TaskScan("01_x", [Registration("criterion", "real", 1.0)])
    runs = runs_with({"A": [1.0], "B": [0.5], "C": [0.0]}, {"real": (1, 3)})
    row = dossier.contents([Path("tasks/01_x")], {"01_x": scan}, {"01_x": runs})
    assert row.rstrip().endswith("|  |")


# --------------------------------------------------------------------------
# expected_outputs
# --------------------------------------------------------------------------


def make_expected(root: Path, files: dict[str, str], checks_body: str) -> Path:
    task = root / "01_x"
    correctness = task / "tests" / "correctness"
    (correctness / "expected_outputs").mkdir(parents=True)
    for name, text in files.items():
        (correctness / "expected_outputs" / name).write_text(text)
    (correctness / "checks.py").write_text(checks_body)
    return task


def test_expected_outputs_absent(tmp_path: Path) -> None:
    assert dossier.expected_outputs(tmp_path / "01_x") == ([], False)


def test_expected_outputs_present_and_referenced(tmp_path: Path) -> None:
    task = make_expected(
        tmp_path,
        {"rmsd.csv": "a,b\n"},
        "REF = '/tests/correctness/expected_outputs/rmsd.csv'\n",
    )
    assert dossier.expected_outputs(task) == (["expected_outputs/rmsd.csv"], True)


def test_expected_outputs_present_but_never_read_is_flagged(tmp_path: Path) -> None:
    """A stored answer nothing consults should be flagged."""
    task = make_expected(tmp_path, {"rmsd.csv": "a,b\n"}, "import rewardkit as rk\nrk.file_exists('a')\n")
    assert dossier.expected_outputs(task) == (["expected_outputs/rmsd.csv"], False)
    scan = scan_with(Registration("criterion", "c", 1.0))
    assert any("UNUSED REFERENCE" in f for f in dossier.flags(scan, None, task))


def test_a_consulted_reference_is_not_flagged_as_unused(tmp_path: Path) -> None:
    task = make_expected(tmp_path, {"rmsd.csv": "a,b\n"}, "REF = 'expected_outputs/rmsd.csv'\n")
    scan = scan_with(Registration("criterion", "c", 1.0))
    assert not any("UNUSED REFERENCE" in f for f in dossier.flags(scan, None, task))


def test_the_real_tree_has_no_unused_references() -> None:
    """Pinned so introducing an unused stored answer is visible."""
    unused = {
        task.name
        for task in weights.task_dirs()
        if (lambda pair: pair[0] and not pair[1])(dossier.expected_outputs(task))
    }
    assert unused == set()


def test_a_reference_directory_named_reference_is_found_too(tmp_path: Path) -> None:
    """Both spellings are in use; looking for only one misreported task 31."""
    task = tmp_path / "31_x"
    correctness = task / "tests" / "correctness"
    (correctness / "reference").mkdir(parents=True)
    (correctness / "reference" / "events.csv").write_text("a,b\n")
    (correctness / "checks.py").write_text('REF_DIR = Path(__file__).with_name("reference")\n')
    assert dossier.expected_outputs(task) == (["reference/events.csv"], True)


def test_task_31_reference_directory_is_detected_in_the_real_tree() -> None:
    task = next(p for p in weights.task_dirs() if p.name.startswith("31_"))
    files, referenced = dossier.expected_outputs(task)
    assert referenced and len(files) == 2


# --------------------------------------------------------------------------
# the run-evidence table, and writing the document
# --------------------------------------------------------------------------
#
# The per-criterion pass counts are the part of this document that reading the
# code cannot give you: a criterion that passed in every recorded run and failed
# in none has never discriminated between a right and a wrong answer, whatever
# its body says. If that table renders wrong, the audit silently loses the only
# evidence it has.


def test_the_run_table_reports_each_criterion_as_passed_over_total() -> None:
    body = dossier.render(
        Path("tasks/01_x"),
        scan_with(Registration("criterion", "real_check", 1.0)),
        runs_with({"opus": [1.0, 0.5]}, {"real_check": (2, 11), "never_fails": (11, 11)}),
    )
    assert "| `real_check` | 2/11 |" in body
    assert "| `never_fails` | 11/11 |" in body
    assert "| opus | 1, 0.5 |" in body


def test_a_task_with_no_recorded_runs_renders_no_evidence_table() -> None:
    """An empty table would read as "ran and never failed", which is the
    opposite of "never ran"."""
    body = dossier.render(Path("tasks/01_x"), scan_with(Registration("criterion", "c", 1.0)), None)
    assert "Recorded runs" not in body


def test_every_task_section_ends_with_a_verdict_line() -> None:
    """The document is a worksheet; without the prompt nobody records one."""
    body = dossier.render(Path("tasks/01_x"), scan_with(Registration("criterion", "c", 1.0)), None)
    assert "**Verdict:**" in body


@pytest.mark.parametrize(
    "eval_dir, expected",
    [
        (Path("MDArena_eval/v1"), "v1"),
        (Path("/somewhere/else/v2"), "v2"),
    ],
)
def test_the_eval_label_never_bakes_in_a_home_directory(eval_dir: Path, expected: str) -> None:
    """This string is committed, so an absolute path would name one laptop."""
    label = dossier._eval_label(eval_dir)
    assert expected in label
    assert not label.startswith("/"), label


def test_main_writes_a_document_naming_its_evidence_source(tmp_path, monkeypatch, capsys) -> None:
    task = tmp_path / "tasks" / "01_x"
    (task / "tests" / "correctness").mkdir(parents=True)
    (task / "task.toml").write_text("[task]\nauthors = ['WTH']\n")
    (task / "instruction.md").write_text("# Do the thing\n")
    (task / "tests" / "correctness" / "checks.py").write_text(
        "import rewardkit as rk\nrk.file_exists('outputs/a', weight=0.0)\n"
        "from rewardkit import criterion\n@criterion\ndef real(_w):\n    return True\n"
    )
    monkeypatch.setattr(weights, "task_dirs", lambda: [task])

    eval_dir = tmp_path / "MDArena_eval" / "v1"
    write_trial(eval_dir, "01_x", "opus", 1.0, [{"name": "real", "value": 1.0}])
    out = tmp_path / "review.md"

    assert dossier.main(["--eval-dir", str(eval_dir), "--output", str(out)]) == 0
    text = out.read_text()
    assert "# Verifier review" in text
    assert "01_x" in text
    assert "v1" in text, "the header must say which evaluation the run columns describe"
    assert "1 tasks" in capsys.readouterr().out


def test_main_limits_the_document_to_the_tasks_asked_for(tmp_path, monkeypatch) -> None:
    tasks = []
    for name in ("01_x", "02_y"):
        task = tmp_path / "tasks" / name
        (task / "tests" / "correctness").mkdir(parents=True)
        (task / "task.toml").write_text("[task]\nauthors = ['WTH']\n")
        (task / "tests" / "correctness" / "checks.py").write_text(
            "import rewardkit as rk\nrk.file_exists('outputs/a')\n"
        )
        tasks.append(task)
    monkeypatch.setattr(weights, "task_dirs", lambda: tasks)

    out = tmp_path / "review.md"
    assert dossier.main(["--task", "02", "--output", str(out), "--eval-dir", str(tmp_path / "none")]) == 0
    text = out.read_text()
    assert "02_y" in text and "01_x" not in text
