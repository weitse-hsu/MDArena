"""Unit tests for scripts/report_runtimes.py.

This script exists to answer "what should `[agent].timeout_sec` be?", and
TODOS item 11 plans to re-derive all 50 of them from its output. So the thing
worth testing is not the formatting but the two claims the numbers make: that a
duration was measured from a run that actually finished, and that a run stopped
at the limit is reported as censored rather than averaged in as if it had.
A silent misparse here propagates into 50 task configs.
"""

from __future__ import annotations

import pytest

from pathlib import Path

import report_runtimes


def write_trial(
    root: Path,
    task: str,
    job: str,
    *,
    stamps: list[str] | None = None,
    exception: str | None = None,
    trajectory: str | None = None,
) -> Path:
    """A trial at the path layout Harbor actually produces."""
    trial = root / "2026-08-01__00-00-00" / f"{task}__{job}"
    if stamps is not None or trajectory is not None:
        agent = trial / "agent"
        agent.mkdir(parents=True)
        body = trajectory if trajectory is not None else ",".join(f'{{"timestamp": "{s}"}}' for s in (stamps or []))
        (agent / "trajectory.json").write_text(f"[{body}]")
    else:
        trial.mkdir(parents=True)
    if exception is not None:
        (trial / "exception.txt").write_text(exception)
    return trial


def write_task(repo: Path, name: str, body: str) -> None:
    task = repo / "tasks" / name
    task.mkdir(parents=True)
    (task / "task.toml").write_text(body)


# --------------------------------------------------------------------------
# configured_limits
# --------------------------------------------------------------------------


def test_configured_limits_reads_the_agent_timeout(tmp_path: Path) -> None:
    write_task(tmp_path, "03_id_bp_resid", "[agent]\ntimeout_sec = 3600.0\n")
    assert report_runtimes.configured_limits(tmp_path) == {"03_id_bp_resid": 3600.0}


def test_configured_limits_ignores_other_sections_timeouts(tmp_path: Path) -> None:
    """The file has three timeout_sec-shaped keys; only the agent's is the limit."""
    write_task(
        tmp_path,
        "31_traj_ana_na_conductance_6nq0",
        (
            "[verifier]\ntimeout_sec = 900.0\n\n"
            "[agent]\ntimeout_sec = 4500.0\n\n"
            "[environment]\nbuild_timeout_sec = 3600.0\ncpus = 2\n"
        ),
    )
    limits = report_runtimes.configured_limits(tmp_path)
    assert limits == {"31_traj_ana_na_conductance_6nq0": 4500.0}


def test_configured_limits_skips_a_task_with_no_agent_section(tmp_path: Path) -> None:
    write_task(tmp_path, "01_a", "[verifier]\ntimeout_sec = 900.0\n")
    write_task(tmp_path, "02_b", "[agent]\ntimeout_sec = 1800.0\n")
    assert report_runtimes.configured_limits(tmp_path) == {"02_b": 1800.0}


def test_configured_limits_matches_every_real_task() -> None:
    repo = Path(report_runtimes.__file__).resolve().parents[1]
    limits = report_runtimes.configured_limits(repo)
    assert len(limits) == 50
    # The uniform 3600 s floor was replaced on 2026-08-22 by per-task limits,
    # derived from v0.1 runtimes as
    #
    #     new = max(600, min(3 * longest_completed_run, current))
    #
    # rounded to five minutes. The `min` is what keeps this a reduction: four
    # tasks (23, 27, 32, 35) recorded their longest run close to the ceiling
    # they already had, so 3x would have *raised* the limit - which measures
    # the old ceiling rather than the task.
    #
    # Tasks that timed out in v0.1 are deliberately *not* excluded. Every
    # timeout examined closely is a hang - 0% CPU, no child process - and a
    # hang consumes whatever limit it is given, so a larger one buys nothing.
    # Retries cover that case instead. Only the four tasks with no completed
    # v0.1 run keep their original limit, having nothing to derive from.
    assert min(limits.values()) >= 600.0
    # And nothing may exceed the largest limit any task has ever carried; a
    # value above this is a typo rather than a decision.
    assert max(limits.values()) <= 9000.0


# --------------------------------------------------------------------------
# trial_dirs
# --------------------------------------------------------------------------


def test_trial_dirs_finds_trials_and_keys_them_by_job_hash(tmp_path: Path) -> None:
    write_trial(tmp_path, "03_id_bp_resid", "abc123", stamps=[])
    found = report_runtimes.trial_dirs([tmp_path])
    assert list(found) == ["abc123"]
    assert found["abc123"][0] == "03_id_bp_resid"


def test_trial_dirs_deduplicates_the_same_trial_under_two_roots(tmp_path: Path) -> None:
    """The same trial often appears under several jobs directories; counting it
    twice would double every per-task tally."""
    for root in ("run_a", "run_b"):
        write_trial(tmp_path / root, "03_id_bp_resid", "abc123", stamps=[])
    found = report_runtimes.trial_dirs([tmp_path / "run_a", tmp_path / "run_b"])
    assert len(found) == 1


def test_trial_dirs_ignores_the_dated_parent_directory(tmp_path: Path) -> None:
    """`2026-08-01__00-00-00` also contains a double underscore, so the name
    pattern - not just the glob - is what has to reject it."""
    write_trial(tmp_path, "03_id_bp_resid", "abc123", stamps=[])
    assert all("2026" not in task for task, _ in report_runtimes.trial_dirs([tmp_path]).values())


def test_trial_dirs_ignores_a_file_that_looks_like_a_trial(tmp_path: Path) -> None:
    """Only directories are trials; a stray `03_a__abc.log` must not be counted."""
    (tmp_path / "03_id_bp_resid__abc123").write_text("a log, not a trial")
    assert report_runtimes.trial_dirs([tmp_path]) == {}


# --------------------------------------------------------------------------
# agent_seconds
# --------------------------------------------------------------------------


def test_agent_seconds_spans_first_to_last_timestamp(tmp_path: Path) -> None:
    trial = write_trial(
        tmp_path,
        "03_a",
        "j1",
        stamps=[
            "2026-08-01T00:00:00",
            "2026-08-01T00:01:00",
            "2026-08-01T00:02:30",
        ],
    )
    assert report_runtimes.agent_seconds(trial) == 150.0


def test_agent_seconds_tolerates_a_trailing_z(tmp_path: Path) -> None:
    trial = write_trial(tmp_path, "03_a", "j1", stamps=["2026-08-01T00:00:00Z", "2026-08-01T00:00:05Z"])
    assert report_runtimes.agent_seconds(trial) == 5.0


def test_agent_seconds_is_none_without_a_trajectory(tmp_path: Path) -> None:
    """A trial killed before writing one has no measurable duration - which is
    exactly the censoring this script exists to report rather than hide."""
    trial = write_trial(tmp_path, "03_a", "j1")
    assert report_runtimes.agent_seconds(trial) is None


def test_agent_seconds_is_none_with_fewer_than_two_stamps(tmp_path: Path) -> None:
    trial = write_trial(tmp_path, "03_a", "j1", stamps=["2026-08-01T00:00:00"])
    assert report_runtimes.agent_seconds(trial) is None


def test_agent_seconds_is_none_on_unparseable_stamps(tmp_path: Path) -> None:
    trial = write_trial(
        tmp_path, "03_a", "j1", trajectory='{"timestamp": "not-a-date-at-all-x"}, {"timestamp": "also-not-a-date-xxx"}'
    )
    assert report_runtimes.agent_seconds(trial) is None


def test_agent_seconds_is_none_on_a_stamp_that_matches_but_is_not_a_date(tmp_path: Path) -> None:
    """The timestamp pattern admits any digits, so month 13 gets as far as the
    date parser; one corrupt trial must not abort the whole report.
    """
    trial = write_trial(tmp_path, "03_a", "j1", stamps=["2026-13-45T00:00:00", "2026-08-01T00:00:05"])
    assert report_runtimes.agent_seconds(trial) is None


def test_agent_seconds_is_none_when_the_trajectory_cannot_be_read(tmp_path: Path) -> None:
    trial = write_trial(tmp_path, "03_a", "j1")
    (trial / "agent" / "trajectory.json").mkdir(parents=True)  # exists, but reading it raises
    assert report_runtimes.agent_seconds(trial) is None


def test_agent_seconds_reads_the_other_timestamp_field_names(tmp_path: Path) -> None:
    trial = write_trial(
        tmp_path,
        "03_a",
        "j1",
        trajectory='{"started_at": "2026-08-01T00:00:00"}, {"created_at": "2026-08-01T00:00:20"}',
    )
    assert report_runtimes.agent_seconds(trial) == 20.0


# --------------------------------------------------------------------------
# timed_out
# --------------------------------------------------------------------------


def test_timed_out_detects_the_agent_timeout(tmp_path: Path) -> None:
    trial = write_trial(tmp_path, "03_a", "j1", exception="harbor.AgentTimeoutError: exceeded 900s")
    assert report_runtimes.timed_out(trial)


def test_timed_out_is_false_for_other_failures(tmp_path: Path) -> None:
    """An API usage limit is not a starved task, and must not inflate the
    censored count that the timeout advice is read off."""
    trial = write_trial(tmp_path, "03_a", "j1", exception="ApiUsageLimitError: no funds")
    assert not report_runtimes.timed_out(trial)


def test_timed_out_is_false_without_an_exception_file(tmp_path: Path) -> None:
    assert not report_runtimes.timed_out(write_trial(tmp_path, "03_a", "j1"))


def test_timed_out_is_false_when_the_exception_file_cannot_be_read(tmp_path: Path) -> None:
    trial = write_trial(tmp_path, "03_a", "j1")
    (trial / "exception.txt").mkdir()
    assert not report_runtimes.timed_out(trial)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    write_task(tmp_path / "repo", "03_id_bp_resid", "[agent]\ntimeout_sec = 100.0\n")
    write_task(tmp_path / "repo", "04_traj_ana_dist", "[agent]\ntimeout_sec = 100.0\n")
    return tmp_path / "repo"


def test_main_reports_a_completed_run_against_its_limit(tmp_path: Path, repo: Path, capsys) -> None:
    write_trial(tmp_path / "jobs", "03_id_bp_resid", "j1", stamps=["2026-08-01T00:00:00", "2026-08-01T00:00:50"])
    assert report_runtimes.main([str(tmp_path / "jobs"), "--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    # 50 s of a 100 s limit.
    assert "50%" in out
    assert "1 tasks with trial data" in out


def test_main_keeps_a_task_whose_only_trials_were_killed(tmp_path: Path, repo: Path, capsys) -> None:
    """The row that matters most: no duration to average, but the task is not
    absent from the report - dropping it would read as "never run"."""
    write_trial(tmp_path / "jobs", "03_id_bp_resid", "j1", exception="AgentTimeoutError")
    assert report_runtimes.main([str(tmp_path / "jobs"), "--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "03_id_bp_resid" in out
    assert "have killed trials" in out


def test_main_omits_tasks_with_no_trials_at_all(tmp_path: Path, repo: Path, capsys) -> None:
    write_trial(tmp_path / "jobs", "03_id_bp_resid", "j1", stamps=["2026-08-01T00:00:00", "2026-08-01T00:00:10"])
    report_runtimes.main([str(tmp_path / "jobs"), "--repo", str(repo)])
    assert "04_traj_ana_dist" not in capsys.readouterr().out


def test_main_warns_that_used_understates_when_runs_were_killed(tmp_path: Path, repo: Path, capsys) -> None:
    """A low 'used' next to a nonzero 'killed' is the trap this script is meant
    to stop someone walking into, so the caveat must be printed, not implied."""
    write_trial(tmp_path / "jobs", "03_id_bp_resid", "j1", stamps=["2026-08-01T00:00:00", "2026-08-01T00:00:05"])
    write_trial(tmp_path / "jobs", "03_id_bp_resid", "j2", exception="AgentTimeoutError")
    report_runtimes.main([str(tmp_path / "jobs"), "--repo", str(repo)])
    out = capsys.readouterr().out
    assert "understatements" in out
    assert "Do not lower a limit" in out


def test_main_fails_when_the_repo_has_no_tasks(tmp_path: Path, capsys) -> None:
    (tmp_path / "empty").mkdir()
    assert report_runtimes.main([str(tmp_path), "--repo", str(tmp_path / "empty")]) == 1
    assert "No task.toml files" in capsys.readouterr().err
