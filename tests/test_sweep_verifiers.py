"""Unit tests for scripts/sweep_verifiers.py.

Docker is never invoked here. The parts worth testing are the ones that decide
*what to run* and *what a result means* - selector matching, the `--with` flags
lifted out of each task's own test.sh, the reward-file parsing, and the
flagging rule that differs between nop and oracle mode. Where Docker is
stubbed, the assertions are on the contract with it - the platform, resource
limits and mounts Harbor would use, and how exit markers are read back - never
merely that Docker was called.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import sweep_verifiers
from sweep_verifiers import Result


def make_task(root: Path, name: str, *, test_sh: str | None = None, toml: str | None = None) -> Path:
    """A task directory with the files sweep_verifiers actually reads."""
    task = root / name
    (task / "tests").mkdir(parents=True)
    (task / "task.toml").write_text(toml if toml is not None else "[verifier]\ntimeout_sec = 900.0\n")
    if test_sh is not None:
        (task / "tests" / "test.sh").write_text(test_sh)
    return task


def boilerplate(extras: str = "") -> str:
    """The uvx line every task's test.sh carries, optionally with --with flags."""
    return f"#!/usr/bin/env bash\nset -euo pipefail\n\nuvx --from 'harbor-rewardkit==0.1.*' {extras}rewardkit /tests\n"


def write_rewards(out: Path, score: float, criteria: list[dict]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "reward.json").write_text(json.dumps({"correctness": score}))
    (out / "reward-details.json").write_text(
        json.dumps({"correctness": {"score": score, "criteria": criteria, "kind": "programmatic"}})
    )


# --------------------------------------------------------------------------
# task_dirs
# --------------------------------------------------------------------------


@pytest.fixture
def tasks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "tasks"
    root.mkdir()
    for name in ("03_id_bp_resid", "13_hydration", "31_na_conductance", "31b_unrelated"):
        make_task(root, name)
    # No task.toml, so not a task - a stray directory must not be swept.
    (root / "README_assets").mkdir()
    monkeypatch.setattr(sweep_verifiers, "TASKS_DIR", root)
    return root


def test_task_dirs_returns_everything_sorted_when_unfiltered(tasks: Path) -> None:
    assert [p.name for p in sweep_verifiers.task_dirs([])] == [
        "03_id_bp_resid",
        "13_hydration",
        "31_na_conductance",
        "31b_unrelated",
    ]


def test_task_dirs_ignores_directories_without_a_task_toml(tasks: Path) -> None:
    assert "README_assets" not in [p.name for p in sweep_verifiers.task_dirs([])]


def test_task_dirs_matches_a_bare_number_as_a_prefix(tasks: Path) -> None:
    # "31" must not drag in 31b_unrelated, and must not match 13 either.
    assert [p.name for p in sweep_verifiers.task_dirs(["31"])] == ["31_na_conductance"]


def test_task_dirs_accepts_a_full_name_and_a_substring(tasks: Path) -> None:
    assert [p.name for p in sweep_verifiers.task_dirs(["13_hydration"])] == ["13_hydration"]
    assert [p.name for p in sweep_verifiers.task_dirs(["conductance"])] == ["31_na_conductance"]


def test_task_dirs_deduplicates_overlapping_selectors(tasks: Path) -> None:
    selected = sweep_verifiers.task_dirs(["31", "31_na_conductance", "conductance"])
    assert [p.name for p in selected] == ["31_na_conductance"]


def test_task_dirs_rejects_a_selector_matching_nothing(tasks: Path) -> None:
    with pytest.raises(SystemExit, match="no task matches"):
        sweep_verifiers.task_dirs(["99"])


# --------------------------------------------------------------------------
# the container script's entry point
# --------------------------------------------------------------------------


def test_container_script_runs_the_tasks_own_test_sh() -> None:
    """The sweep must invoke test.sh, not a rewardkit call rebuilt from it.

    It used to parse the `--with`/`--python` flags back out and run rewardkit
    itself, which skipped everything else test.sh does. Once tasks 33-37 moved
    their OpenFE inspection into that script, the report their criteria read was
    never written under the sweep, and task 37 was reported at 0.17 where a real
    Harbor run scores 0.83 - a phantom failure hiding a genuine one.
    """
    script = sweep_verifiers.CONTAINER_SCRIPT

    assert "bash /tests/test.sh" in script
    assert "uvx" not in script, "rebuilding the rewardkit call is the bug this replaced"
    # The LLM judge still must not run: there is no trajectory to grade here.
    assert "rm -rf /tests/process" in script


def _uvx_line(task: Path) -> str:
    """The rewardkit invocation inside a task's test.sh, or an empty string."""
    for line in (task / "tests" / "test.sh").read_text().splitlines():
        if "uvx" in line and "rewardkit" in line:
            return line
    return ""


def test_every_task_pins_its_verifier_dependencies() -> None:
    """An unpinned `--with` resolves fresh from PyPI and lets grading drift.

    The sweep no longer parses these - test.sh carries them straight through -
    but the invariant is still the repository's, so it is still checked here.
    """
    root = Path(sweep_verifiers.__file__).resolve().parents[1] / "tasks"
    tasks = [t for t in sorted(root.iterdir()) if (t / "task.toml").is_file()]
    assert len(tasks) == 50

    for task in tasks:
        packages = re.findall(r"--with\s+(?:'([^']+)'|\"([^\"]+)\"|(\S+))", _uvx_line(task))
        extras = [next(g for g in match if g) for match in packages]
        assert all(pkg and not pkg.startswith("-") for pkg in extras), task.name
        assert all("==" in pkg for pkg in extras), f"{task.name} has an unpinned --with: {extras}"
        # Both halves or neither. Pinning packages while uvx still chooses its
        # own interpreter is what broke 25_mglu5_membrane_setup: the resolver
        # landed on a scipy with no wheel for the Python it picked, and the
        # verifier died building it from source.
        if extras:
            assert "--python" in _uvx_line(task), f"{task.name} pins packages but not python"


# --------------------------------------------------------------------------
# verifier_timeout
# --------------------------------------------------------------------------


def test_verifier_timeout_reads_task_toml(tmp_path: Path) -> None:
    task = make_task(tmp_path, "t", toml="[verifier]\ntimeout_sec = 1800.0\n")
    assert sweep_verifiers.verifier_timeout(task) == 1800.0


def test_verifier_timeout_falls_back_when_unset(tmp_path: Path) -> None:
    task = make_task(tmp_path, "t", toml="[task]\nname = 'x'\n")
    assert sweep_verifiers.verifier_timeout(task) == sweep_verifiers.DEFAULT_VERIFIER_TIMEOUT


# --------------------------------------------------------------------------
# mode_timeout / environment_limits / has_solution
# --------------------------------------------------------------------------


def test_mode_timeout_adds_the_agent_budget_only_for_oracle(tmp_path: Path) -> None:
    """An oracle runs the same work an agent does, so it needs the same budget."""
    task = make_task(tmp_path, "t", toml="[verifier]\ntimeout_sec = 900.0\n\n[agent]\ntimeout_sec = 3600.0\n")
    slack = sweep_verifiers.TIMEOUT_SLACK
    assert sweep_verifiers.mode_timeout(task, "nop") == 900.0 + slack
    assert sweep_verifiers.mode_timeout(task, "oracle") == 4500.0 + slack


def test_mode_timeout_falls_back_when_the_agent_budget_is_unset(tmp_path: Path) -> None:
    task = make_task(tmp_path, "t", toml="[verifier]\ntimeout_sec = 900.0\n")
    expected = 900.0 + sweep_verifiers.DEFAULT_AGENT_TIMEOUT + sweep_verifiers.TIMEOUT_SLACK
    assert sweep_verifiers.mode_timeout(task, "oracle") == expected


def test_environment_limits_mirror_task_toml(tmp_path: Path) -> None:
    """Harbor enforces these, so a solution that outgrows them must fail here too."""
    task = make_task(tmp_path, "t", toml="[environment]\ncpus = 2\nmemory_mb = 8192\n")
    assert sweep_verifiers.environment_limits(task) == ["--cpus", "2.0", "--memory", "8192m"]


def test_environment_limits_omits_what_the_task_does_not_declare(tmp_path: Path) -> None:
    assert sweep_verifiers.environment_limits(make_task(tmp_path, "t")) == []


def test_has_solution_requires_the_solve_sh_entrypoint(tmp_path: Path) -> None:
    """A solution/ holding only helper scripts is not runnable, so it does not count."""
    task = make_task(tmp_path, "t")
    assert not sweep_verifiers.has_solution(task)
    (task / "solution").mkdir()
    assert not sweep_verifiers.has_solution(task)
    (task / "solution" / "solve.sh").write_text("echo hi\n")
    assert sweep_verifiers.has_solution(task)


def test_every_real_task_with_a_solution_has_a_solve_sh() -> None:
    """Tasks shipping a runnable oracle; the sweep must report the rest honestly.

    The count is asserted exactly rather than as a floor so that it has to be
    updated deliberately. TODOS item 16 is walking it from 31 to 50, and each
    commit that adds solutions bumps this line - which is the point: a number
    that moves on purpose documents coverage, where a floor would let a deleted
    solution pass unnoticed.
    """
    root = Path(sweep_verifiers.__file__).resolve().parents[1] / "tasks"
    tasks = [t for t in sorted(root.iterdir()) if (t / "task.toml").is_file()]
    with_dir = [t.name for t in tasks if (t / "solution").is_dir()]
    runnable = [t.name for t in tasks if sweep_verifiers.has_solution(t)]
    assert len(tasks) == 50
    # A solution/ without solve.sh would be silently skipped, so the two must agree.
    assert with_dir == runnable
    assert len(runnable) == 50


def test_oracle_default_concurrency_is_lower_than_nop() -> None:
    """Every task declares memory_mb = 8192; honouring that is what caps oracle mode."""
    assert sweep_verifiers.DEFAULT_JOBS["oracle"] < sweep_verifiers.DEFAULT_JOBS["nop"]


# --------------------------------------------------------------------------
# read_scores
# --------------------------------------------------------------------------


def test_read_scores_reports_none_when_no_reward_json_was_written(tmp_path: Path) -> None:
    """The failure the sweep exists to find: a raising criterion writes nothing."""
    assert sweep_verifiers.read_scores(tmp_path) == (None, {}, {})


def test_read_scores_returns_zero_and_no_criteria_for_a_clean_nop(tmp_path: Path) -> None:
    write_rewards(
        tmp_path,
        0.0,
        [
            {"name": "file_exists:outputs/a.csv", "value": 0.0, "weight": 0.0},
            {"name": "answer_matches_reference", "value": 0.0, "weight": 1.0},
        ],
    )
    assert sweep_verifiers.read_scores(tmp_path) == (0.0, {}, {})


def test_read_scores_separates_raw_value_from_weighted_contribution(tmp_path: Path) -> None:
    write_rewards(
        tmp_path,
        0.5,
        [
            {"name": "file_not_exists:outputs/traj.xtc", "value": 1.0, "weight": 1.0},
            {"name": "file_exists:final_answer.txt", "value": 1.0, "weight": 0.0},
            {"name": "partial", "value": 0.25, "weight": 2.0},
        ],
    )
    score, raw, weighted = sweep_verifiers.read_scores(tmp_path)
    assert score == 0.5
    assert raw == {"file_not_exists:outputs/traj.xtc": 1.0, "file_exists:final_answer.txt": 1.0, "partial": 0.25}
    # A criterion kept at weight 0 is visible but contributes nothing - that is
    # the distinction the report needs in order to rank findings.
    assert weighted["file_exists:final_answer.txt"] == 0.0
    assert weighted["partial"] == 0.5


def test_read_scores_still_reports_the_score_without_a_details_file(tmp_path: Path) -> None:
    """reward.json is what Harbor records; details are a nicety for the report."""
    (tmp_path / "reward.json").write_text(json.dumps({"correctness": 0.0}))
    assert sweep_verifiers.read_scores(tmp_path) == (0.0, {}, {})


def test_read_scores_survives_a_malformed_details_file(tmp_path: Path) -> None:
    write_rewards(tmp_path, 0.0, [])
    (tmp_path / "reward-details.json").write_text(
        json.dumps({"correctness": {"criteria": ["junk", {"name": "real", "value": 1.0, "weight": 1.0}]}})
    )
    score, raw, _ = sweep_verifiers.read_scores(tmp_path)
    assert score == 0.0
    assert raw == {"real": 1.0}


def test_read_scores_skips_criteria_with_unusable_values(tmp_path: Path) -> None:
    write_rewards(
        tmp_path,
        0.0,
        [
            {"name": "missing_value", "weight": 1.0},
            {"name": "text_value", "value": "n/a", "weight": 1.0},
            {"name": "real", "value": 1.0, "weight": 1.0},
        ],
    )
    _, raw, _ = sweep_verifiers.read_scores(tmp_path)
    assert raw == {"real": 1.0}


# --------------------------------------------------------------------------
# _last_error
# --------------------------------------------------------------------------


def test_last_error_prefers_the_traceback() -> None:
    log = "resolving\nTraceback (most recent call last):\n  File x\n  line y\nKeyError: 'ion_id'\n"
    assert "KeyError: 'ion_id'" in sweep_verifiers._last_error(log)
    assert "resolving" not in sweep_verifiers._last_error(log)


def test_last_error_falls_back_to_the_tail() -> None:
    assert sweep_verifiers._last_error("a\n\nb\nc\n") == "a | b | c"


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------


def test_report_is_clean_when_every_task_scores_zero_in_nop_mode(capsys) -> None:
    results = [Result("a", "ok", score=0.0), Result("b", "ok", score=0.0)]
    assert sweep_verifiers.report(results, "nop") == 0
    assert "2/2 clean" in capsys.readouterr().out


def test_report_flags_a_nonzero_nop_score_and_names_the_criterion(capsys) -> None:
    results = [Result("a", "ok", score=0.5, nonzero={"file_not_exists:x": 1.0}, weighted={"file_not_exists:x": 1.0})]
    assert sweep_verifiers.report(results, "nop") == 1
    out = capsys.readouterr().out
    assert "scored above zero on an empty workspace" in out
    assert "file_not_exists:x" in out


def test_report_flags_the_opposite_direction_in_oracle_mode(capsys) -> None:
    """The same harness, the inverted rule: an oracle below 1.0 is the finding."""
    results = [Result("a", "ok", score=0.0), Result("b", "ok", score=1.0)]
    assert sweep_verifiers.report(results, "oracle") == 1
    out = capsys.readouterr().out
    assert "scored below 1.0" in out
    assert "1/2 clean" in out


def test_timed_sweep_stamps_every_return_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """sweep_task returns from eight places; the timer wraps it rather than
    living at each one, so an early return is timed too."""
    monkeypatch.setattr(sweep_verifiers, "sweep_task", lambda *a, **k: Result("t", "no-solution"))
    result = sweep_verifiers.timed_sweep(tmp_path, tmp_path, False, "oracle")
    assert result.seconds >= 0.0
    assert result.status == "no-solution"


def test_report_ranks_by_wall_clock_and_omits_unrun_tasks(capsys) -> None:
    results = [
        Result("slow", "ok", score=1.0, seconds=300.0),
        Result("quick", "ok", score=1.0, seconds=5.0),
        Result("never_ran", "no-solution"),
    ]
    sweep_verifiers.report(results, "oracle")
    out = capsys.readouterr().out
    ranking = out.split("Slowest tasks")[1]
    assert ranking.index("slow") < ranking.index("quick")
    # A task that never ran has no runtime, so it must not appear in a ranking
    # of runtimes as a spurious 0 s.
    assert "never_ran" not in ranking


def test_report_does_not_count_a_missing_solution_as_a_failure(capsys) -> None:
    """ "Cannot be checked" and "is broken" call for different work, so they are
    counted apart and the exit code stays clean."""
    results = [Result("has_one", "ok", score=1.0), Result("has_none", "no-solution")]
    assert sweep_verifiers.report(results, "oracle") == 0
    out = capsys.readouterr().out
    assert "1 task(s) ship no reference solution" in out
    assert "has_none" in out
    # Denominator is what was actually checked, not the number of tasks passed in.
    assert "1/1 clean, 0 flagged, 0 unscored, 1 uncheckable" in out


def test_report_flags_a_solution_that_failed_even_with_a_score(capsys) -> None:
    results = [Result("t", "solution-failed", score=0.4, detail="solve.sh exited 1: boom")]
    assert sweep_verifiers.report(results, "oracle") == 1
    out = capsys.readouterr().out
    assert "solution-failed" in out
    assert "boom" in out
    # It has a score, but it is not a clean result and must not be counted as one.
    assert "0/1 clean" in out


def test_report_separates_unscored_tasks_from_low_scoring_ones(capsys) -> None:
    results = [
        Result("crashed", "no-reward", detail="exit 1: KeyError: 'ion_id'"),
        Result("fine", "ok", score=0.0),
    ]
    assert sweep_verifiers.report(results, "nop") == 1
    out = capsys.readouterr().out
    assert "1 task(s) produced no usable score" in out
    assert "KeyError: 'ion_id'" in out
    assert "1/2 clean, 0 flagged, 1 unscored" in out


# --------------------------------------------------------------------------
# sweep_task: which failure becomes which status
# --------------------------------------------------------------------------
#
# Docker is stubbed out here, deliberately - what is being tested is the mapping
# from "what went wrong" to the status the report groups on, and every one of
# these five has a different meaning to a reader. Collapsing `no-reward` into a
# score of 0.0, or `solution-failed` into `ok`, is exactly the kind of bug that
# makes a sweep look clean when it is not.


@pytest.fixture
def stub_docker(monkeypatch: pytest.MonkeyPatch):
    """No image builds, no containers, no `docker rmi`."""
    monkeypatch.setattr(sweep_verifiers, "build_image", lambda *a: (True, ""))
    monkeypatch.setattr(sweep_verifiers, "mode_timeout", lambda *a: 1.0)
    monkeypatch.setattr(sweep_verifiers.subprocess, "run", lambda *a, **k: None)


def _task(tmp_path: Path, *, solution: bool) -> Path:
    task = tmp_path / "tasks" / "01_example"
    task.mkdir(parents=True)
    (task / "task.toml").write_text("[task]\nname = 'x'\n")
    if solution:
        (task / "solution").mkdir()
        (task / "solution" / "solve.sh").write_text("#!/usr/bin/env bash\n")
    return task


def test_a_task_with_no_solution_is_inventory_not_failure(tmp_path: Path) -> None:
    """Conflating it with a low score would overstate the damage and hide coverage."""
    result = sweep_verifiers.sweep_task(_task(tmp_path, solution=False), tmp_path, False, "oracle")
    assert result.status == "no-solution"
    assert result.score is None


def test_the_same_task_is_swept_normally_in_nop_mode(tmp_path: Path, stub_docker, monkeypatch) -> None:
    """nop grades an empty workspace, so a missing solution is irrelevant to it."""
    monkeypatch.setattr(sweep_verifiers, "run_in_container", lambda *a: (0, 0, ""))
    monkeypatch.setattr(sweep_verifiers, "read_scores", lambda _d: (0.0, {}, {}))
    result = sweep_verifiers.sweep_task(_task(tmp_path, solution=False), tmp_path, False, "nop")
    assert result.status == "ok"
    assert result.score == 0.0


def test_a_build_failure_never_reaches_the_container(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(sweep_verifiers, "build_image", lambda *a: (False, "step 3/7 failed"))
    monkeypatch.setattr(sweep_verifiers, "run_in_container", lambda *a: pytest.fail("should not have run"))
    result = sweep_verifiers.sweep_task(_task(tmp_path, solution=True), tmp_path, False, "oracle")
    assert result.status == "build-failed"
    assert "step 3/7 failed" in result.detail


def test_a_timeout_is_reported_as_a_timeout(tmp_path: Path, stub_docker, monkeypatch) -> None:
    def boom(*_a):
        raise sweep_verifiers.subprocess.TimeoutExpired(cmd="docker", timeout=1.0)

    monkeypatch.setattr(sweep_verifiers, "run_in_container", boom)
    result = sweep_verifiers.sweep_task(_task(tmp_path, solution=True), tmp_path, False, "oracle")
    assert result.status == "timeout"
    assert result.score is None


def test_no_reward_json_is_its_own_status_not_a_zero(tmp_path: Path, stub_docker, monkeypatch) -> None:
    """A criterion that raised writes no reward.json; Harbor then records *no*
    score, which in a results table is indistinguishable from a task nobody ran.
    Reporting it as 0.0 would hide the difference this sweep exists to surface.
    """
    monkeypatch.setattr(sweep_verifiers, "run_in_container", lambda *a: (1, 0, "Traceback\nboom"))
    monkeypatch.setattr(sweep_verifiers, "read_scores", lambda _d: (None, {}, {}))
    result = sweep_verifiers.sweep_task(_task(tmp_path, solution=True), tmp_path, False, "oracle")
    assert result.status == "no-reward"
    assert result.score is None
    assert "boom" in result.detail


def test_a_half_dead_solution_keeps_its_score_but_is_not_ok(tmp_path: Path, stub_docker, monkeypatch) -> None:
    """The score says which criteria it reached; the status stops it counting as clean."""
    task = _task(tmp_path, solution=True)
    out_dir = tmp_path / task.name
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "solution.log").write_text("gmx grompp: Fatal error\n")

    monkeypatch.setattr(sweep_verifiers, "run_in_container", lambda *a: (0, 1, ""))
    monkeypatch.setattr(sweep_verifiers, "read_scores", lambda _d: (0.5, {"a": 1.0}, {"a": 1.0}))
    result = sweep_verifiers.sweep_task(task, tmp_path, False, "oracle")
    assert result.status == "solution-failed"
    assert result.score == 0.5
    assert "Fatal error" in result.detail
    assert sweep_verifiers.report([result], "oracle") == 1, "never counted as clean"


def test_images_are_removed_after_a_run_unless_kept(tmp_path: Path, monkeypatch) -> None:
    """Each task image is several GB; a sweep of 50 that leaked them would fill
    the disk. --keep-images is the only thing that should leave them behind.
    """
    calls: list[list[str]] = []
    monkeypatch.setattr(sweep_verifiers, "build_image", lambda *a: (True, ""))
    monkeypatch.setattr(sweep_verifiers, "mode_timeout", lambda *a: 1.0)
    monkeypatch.setattr(sweep_verifiers, "run_in_container", lambda *a: (0, 0, ""))
    monkeypatch.setattr(sweep_verifiers, "read_scores", lambda _d: (0.0, {}, {}))
    monkeypatch.setattr(sweep_verifiers.subprocess, "run", lambda argv, **k: calls.append(argv))

    task = _task(tmp_path, solution=True)
    sweep_verifiers.sweep_task(task, tmp_path, False, "nop")
    assert calls == [["docker", "rmi", "-f", "mdarena-sweep/01_example:latest"]]

    calls.clear()
    sweep_verifiers.sweep_task(task, tmp_path, True, "nop")
    assert calls == []


def test_the_image_is_removed_even_when_the_run_times_out(tmp_path: Path, monkeypatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(sweep_verifiers, "build_image", lambda *a: (True, ""))
    monkeypatch.setattr(sweep_verifiers, "mode_timeout", lambda *a: 1.0)

    def boom(*_a):
        raise sweep_verifiers.subprocess.TimeoutExpired(cmd="docker", timeout=1.0)

    monkeypatch.setattr(sweep_verifiers, "run_in_container", boom)
    monkeypatch.setattr(sweep_verifiers.subprocess, "run", lambda argv, **k: calls.append(argv))
    result = sweep_verifiers.sweep_task(_task(tmp_path, solution=True), tmp_path, False, "oracle")
    assert result.status == "timeout"
    assert calls and calls[0][:2] == ["docker", "rmi"]


# --------------------------------------------------------------------------
# The docker boundary: what is sent, and how its output is read back
# --------------------------------------------------------------------------


class _Proc:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


@pytest.fixture
def docker(monkeypatch: pytest.MonkeyPatch):
    """Capture every docker invocation; `replies` supplies each call's result."""
    calls: list[dict] = []
    replies: list = []

    def run(argv, **kwargs):
        calls.append({"argv": argv, **kwargs})
        reply = replies.pop(0) if replies else _Proc()
        if isinstance(reply, BaseException):
            raise reply
        return reply

    monkeypatch.setattr(sweep_verifiers.subprocess, "run", run)
    return calls, replies


def test_build_image_targets_amd64_and_the_tasks_own_dockerfile(tmp_path: Path, docker) -> None:
    """Harbor builds linux/amd64; building natively on an arm host would sweep a
    different image from the one agents run in.
    """
    calls, replies = docker
    replies.append(_Proc(1, stdout="Step 3/7\n", stderr="failed to solve\n"))
    ok, log = sweep_verifiers.build_image(tmp_path / "01_x", "mdarena-sweep/01_x:latest")
    assert ok is False
    assert "Step 3/7" in log and "failed to solve" in log, "both streams are needed to diagnose a build"
    argv = calls[0]["argv"]
    assert argv[:2] == ["docker", "build"]
    assert argv[argv.index("--platform") + 1] == "linux/amd64"
    assert argv[argv.index("-f") + 1] == str(tmp_path / "01_x" / "environment" / "Dockerfile")
    assert argv[argv.index("-t") + 1] == "mdarena-sweep/01_x:latest"
    assert argv[-1] == str(tmp_path / "01_x" / "environment")


def test_build_image_reports_success(tmp_path: Path, docker) -> None:
    assert sweep_verifiers.build_image(tmp_path, "t")[0] is True


def _container_task(tmp_path: Path) -> Path:
    return make_task(tmp_path, "01_x", toml="[environment]\ncpus = 2\nmemory_mb = 4096\n")


def test_run_in_container_reads_the_verifier_exit_from_the_marker(tmp_path: Path, docker) -> None:
    """The trailing `cp` and `chmod` would mask test.sh's exit code, so docker's
    own return code is not the verifier's; the marker is.
    """
    calls, replies = docker
    replies.append(_Proc(0, stdout="grading...\n__SWEEP_EXIT__ 3\n"))
    code, solve, log = sweep_verifiers.run_in_container(_container_task(tmp_path), "tag", tmp_path, 42.0, "nop")
    assert (code, solve) == (3, 0)
    assert "grading" in log
    assert calls[0]["timeout"] == 42.0


def test_run_in_container_falls_back_to_dockers_code_when_it_never_started(tmp_path: Path, docker) -> None:
    _calls, replies = docker
    replies.append(_Proc(125, stderr="docker: Error response from daemon: no such image\n"))
    code, _solve, log = sweep_verifiers.run_in_container(_container_task(tmp_path), "tag", tmp_path, 1.0, "nop")
    assert code == 125
    assert "no such image" in log


def test_run_in_container_nop_mode_has_no_solution_step_or_mount(tmp_path: Path, docker) -> None:
    """nop *is* the absence of the solve step; running solve.sh there would grade
    the reference answer and report it as an empty workspace.
    """
    calls, _ = docker
    task = _container_task(tmp_path)
    sweep_verifiers.run_in_container(task, "tag", tmp_path / "out", 1.0, "nop")
    argv = calls[0]["argv"]
    assert not any("/solution-src" in a for a in argv)
    assert "solve.sh" not in argv[-1]
    assert "bash /tests/test.sh" in argv[-1]
    assert f"{task / 'tests'}:/tests-src:ro" in argv
    assert f"{tmp_path / 'out'}:/out" in argv


def test_run_in_container_oracle_mode_mounts_and_runs_the_solution(tmp_path: Path, docker) -> None:
    calls, replies = docker
    replies.append(_Proc(0, stdout="__SWEEP_SOLVE__ 2\n__SWEEP_EXIT__ 0\n"))
    task = _container_task(tmp_path)
    code, solve, _ = sweep_verifiers.run_in_container(task, "tag", tmp_path, 1.0, "oracle")
    assert (code, solve) == (0, 2)
    argv = calls[0]["argv"]
    assert f"{task / 'solution'}:/solution-src:ro" in argv
    script = argv[-1]
    assert script.index("solve.sh") < script.index("bash /tests/test.sh"), "solve before grading"


def test_run_in_container_applies_the_tasks_resource_limits(tmp_path: Path, docker) -> None:
    """A solution needing more memory than task.toml allows must fail here too,
    as it will under Harbor.
    """
    calls, _ = docker
    sweep_verifiers.run_in_container(_container_task(tmp_path), "the-tag", tmp_path, 1.0, "nop")
    argv = calls[0]["argv"]
    assert argv[argv.index("--memory") + 1] == "4096m"
    assert argv[argv.index("--cpus") + 1] == "2.0"
    assert argv[argv.index("--platform") + 1] == "linux/amd64"
    assert argv.index("--memory") < argv.index("the-tag"), "flags after the image name go to the container"


def test_base_image_digests_falls_back_when_inspect_flaps(docker, monkeypatch) -> None:
    """`docker image inspect <tag>` has been seen to fail intermittently for an
    image that exists; the sweep refuses to start on a "missing" base, so the
    second lookup is what keeps a flapping tag from blocking every run.
    """
    monkeypatch.setattr(sweep_verifiers, "KNOWN_BASE_IMAGES", {"mdarena:latest"})
    calls, replies = docker
    replies += [_Proc(1, stderr="No such image"), _Proc(0, stdout="sha256:abc\nsha256:def\n")]
    assert sweep_verifiers.base_image_digests() == {"mdarena:latest": "sha256:abc"}
    assert calls[1]["argv"][-1] == "reference=mdarena:latest"


def test_base_image_digests_skips_the_fallback_when_inspect_works(docker, monkeypatch) -> None:
    monkeypatch.setattr(sweep_verifiers, "KNOWN_BASE_IMAGES", {"a:latest", "b:latest"})
    calls, replies = docker
    replies += [_Proc(0, stdout="sha256:aaa\n"), _Proc(0, stdout="sha256:bbb\n")]
    assert sweep_verifiers.base_image_digests() == {"a:latest": "sha256:aaa", "b:latest": "sha256:bbb"}
    assert len(calls) == 2


def test_base_image_digests_reports_missing_only_when_both_lookups_fail(docker, monkeypatch) -> None:
    """An empty listing with exit 0 is how `docker images --filter` says "none"."""
    monkeypatch.setattr(sweep_verifiers, "KNOWN_BASE_IMAGES", {"mdarena:latest"})
    _calls, replies = docker
    replies += [_Proc(1), _Proc(0, stdout="\n")]
    assert sweep_verifiers.base_image_digests() == {"mdarena:latest": "missing"}


# --------------------------------------------------------------------------
# main: orchestration
# --------------------------------------------------------------------------


@pytest.fixture
def sweep_main(tasks: Path, monkeypatch: pytest.MonkeyPatch):
    """main() over the four-task fixture with docker replaced by `sweep_task`."""
    monkeypatch.setattr(sweep_verifiers, "base_image_digests", lambda: {"mdarena:latest": "sha256:abc"})
    outcomes: dict[str, object] = {}

    def fake_sweep(task: Path, workdir: Path, keep_images: bool, mode: str) -> Result:
        outcome = outcomes.get(task.name, Result(task.name, "ok", score=0.0, log="LOG"))
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(sweep_verifiers, "sweep_task", fake_sweep)

    def run(*argv: str) -> int:
        monkeypatch.setattr(sweep_verifiers.sys, "argv", ["sweep_verifiers.py", *argv])
        return sweep_verifiers.main()

    run.outcomes = outcomes
    return run


def test_main_refuses_to_start_without_a_base_image(sweep_main, monkeypatch) -> None:
    """Every task image builds FROM a base; sweeping without one reports fifty
    build failures that are really one missing prerequisite.
    """
    monkeypatch.setattr(sweep_verifiers, "base_image_digests", lambda: {"mdarena:latest": "missing"})
    monkeypatch.setattr(sweep_verifiers, "sweep_task", lambda *a: pytest.fail("must not sweep"))
    with pytest.raises(SystemExit, match="base image"):
        sweep_main()


def test_main_exits_zero_on_a_clean_nop_sweep_and_writes_json(sweep_main, tmp_path: Path) -> None:
    out = tmp_path / "results.json"
    assert sweep_main("--json", str(out)) == 0
    data = json.loads(out.read_text())
    assert data["mode"] == "nop"
    assert data["base_images"] == {"mdarena:latest": "sha256:abc"}
    assert [r["task"] for r in data["results"]] == sorted(r["task"] for r in data["results"])
    assert len(data["results"]) == 4
    assert all("log" not in r for r in data["results"]), "logs are megabytes; the JSON is a summary"


def test_one_crashing_task_does_not_sink_the_sweep(sweep_main, tmp_path: Path) -> None:
    """An exception in one worker becomes an `error` result for that task; the
    other tasks are still reported and the run exits non-zero.
    """
    sweep_main.outcomes["13_hydration"] = RuntimeError("docker socket vanished")
    out = tmp_path / "results.json"
    assert sweep_main("--json", str(out)) == 1
    by_task = {r["task"]: r for r in json.loads(out.read_text())["results"]}
    assert len(by_task) == 4
    assert by_task["13_hydration"]["status"] == "error"
    assert "RuntimeError: docker socket vanished" in by_task["13_hydration"]["detail"]
    assert by_task["03_id_bp_resid"]["status"] == "ok"


def test_main_passes_mode_and_task_selection_through(sweep_main, monkeypatch) -> None:
    seen: list[tuple[str, bool, str]] = []

    def fake_sweep(task: Path, workdir: Path, keep_images: bool, mode: str) -> Result:
        seen.append((task.name, keep_images, mode))
        return Result(task.name, "ok", score=1.0)

    monkeypatch.setattr(sweep_verifiers, "sweep_task", fake_sweep)
    assert sweep_main("--mode", "oracle", "--task", "31", "--keep-images", "--jobs", "1") == 0
    assert seen == [("31_na_conductance", True, "oracle")]


def test_main_exit_code_follows_the_mode_specific_flag(sweep_main) -> None:
    """0.5 is a leak in nop mode and a failure in oracle mode - either way non-zero."""
    sweep_main.outcomes["03_id_bp_resid"] = Result("03_id_bp_resid", "ok", score=0.5)
    assert sweep_main("--task", "03") == 1
    sweep_main.outcomes["03_id_bp_resid"] = Result("03_id_bp_resid", "ok", score=1.0)
    assert sweep_main("--task", "03", "--mode", "oracle") == 0
