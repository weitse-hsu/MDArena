"""Discovery, parsing and replicate indexing -- where a silently wrong number
would come from. A trial attributed to the wrong task, or an attempt ordered
wrongly, produces a plausible report that is simply false.
"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from analysis import loader, task_meta
from conftest_analysis import write_run, write_task_tree, write_trajectory, write_trial


@pytest.fixture
def jobs(tmp_path):
    root = tmp_path / "jobs"
    write_run(
        root,
        "2026-01-01__00-00-00",
        [
            {"task_id": "01_alpha", "suffix": "aaa", "started_at": "2026-01-01T00:00:00Z"},
            {
                "task_id": "02_beta",
                "suffix": "bbb",
                "started_at": "2026-01-01T00:05:00Z",
                "correctness": 0.5,
                "process": 0.0,
            },
        ],
    )
    return root


class TestDiscovery:
    def test_finds_trials_under_a_timestamped_run(self, jobs):
        found = loader.find_trial_paths([jobs])
        assert {p.trial_dir.name.split("__")[0] for p in found} == {"01_alpha", "02_beta"}

    def test_accepts_a_run_directory_passed_directly(self, jobs):
        """Callers point at either `jobs/` or one run inside it; both must work."""
        run = jobs / "2026-01-01__00-00-00"
        assert len(loader.find_trial_paths([run])) == 2

    def test_pools_several_roots(self, tmp_path):
        a, b = tmp_path / "jobs_a", tmp_path / "jobs_b"
        write_run(a, "r1", [{"task_id": "01_alpha", "suffix": "a1", "started_at": "2026-01-01T00:00:00Z"}])
        write_run(b, "r2", [{"task_id": "01_alpha", "suffix": "b1", "started_at": "2026-01-02T00:00:00Z"}])
        assert len(loader.find_trial_paths([a, b])) == 2

    def test_records_which_run_each_trial_came_from(self, jobs):
        found = loader.find_trial_paths([jobs])
        assert all(p.run_label.endswith("2026-01-01__00-00-00") for p in found)

    def test_missing_root_is_an_error_not_an_empty_result(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            loader.find_trial_paths([tmp_path / "nope"])

    def test_ignores_directories_that_are_not_trials(self, jobs):
        (jobs / "2026-01-01__00-00-00" / "not_a_trial").mkdir()
        assert len(loader.find_trial_paths([jobs])) == 2


class TestTaskIdJoinKey:
    def test_derived_from_the_path_not_the_task_name(self, tmp_path):
        """`task_name` drops the numeric prefix for tasks 20-50 upstream.

        Joining on it would split one task into two rows, so the loader takes
        the basename of `task_id.path` instead. This asserts that directly.
        """
        run = write_run(tmp_path / "jobs", "r", [])
        write_trial(run, "30_gamma", "x", "2026-01-01T00:00:00Z", task_name="cam_umbrella_pore_6nq0")
        df = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))
        assert df["task_id"].tolist() == ["30_gamma"]


class TestReplicateIndexing:
    def test_attempts_are_numbered_by_start_time(self, tmp_path):
        run = write_run(tmp_path / "jobs", "r", [])
        write_trial(run, "01_alpha", "late", "2026-01-02T00:00:00Z")
        write_trial(run, "01_alpha", "early", "2026-01-01T00:00:00Z")
        df = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))
        first = df.sort_values("attempt_index").iloc[0]
        assert first["attempt_index"] == 1
        assert "early" in first["trial_name"]

    def test_numbering_crosses_run_directories(self, tmp_path):
        """A sweep split into batches is still one sequence of attempts."""
        a, b = tmp_path / "jobs_a", tmp_path / "jobs_b"
        write_run(a, "r1", [{"task_id": "01_alpha", "suffix": "second", "started_at": "2026-01-02T00:00:00Z"}])
        write_run(b, "r2", [{"task_id": "01_alpha", "suffix": "first", "started_at": "2026-01-01T00:00:00Z"}])
        df = loader.build_trials_dataframe(loader.find_trial_paths([a, b]))
        assert sorted(df["attempt_index"]) == [1, 2]
        assert "first" in df.sort_values("attempt_index").iloc[0]["trial_name"]

    def test_numbering_restarts_per_task(self, tmp_path):
        run = write_run(tmp_path / "jobs", "r", [])
        for task in ("01_alpha", "02_beta"):
            for i, when in enumerate(("2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")):
                write_trial(run, task, f"{task}{i}", when)
        df = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))
        assert sorted(df.groupby("task_id")["attempt_index"].max()) == [2, 2]


class TestSelection:
    def _df(self, tmp_path, n):
        run = write_run(tmp_path / "jobs", "r", [])
        for i in range(n):
            write_trial(run, "01_alpha", f"t{i}", f"2026-01-0{i + 1}T00:00:00Z")
        return loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))

    def test_keeps_the_earliest_n_attempts(self, tmp_path):
        assert len(loader.select_trials(self._df(tmp_path, 3), 2)) == 2

    def test_none_keeps_everything(self, tmp_path):
        assert len(loader.select_trials(self._df(tmp_path, 3), None)) == 3

    def test_a_task_short_of_n_is_kept_not_dropped(self, tmp_path):
        """Partial data is signal while a sweep is in flight."""
        df = self._df(tmp_path, 2)
        assert len(loader.select_trials(df, 5)) == 2

    def test_coverage_flags_the_short_tasks(self, tmp_path):
        cov = loader.coverage_report(self._df(tmp_path, 2), 3)
        assert not bool(cov["fully_covered"].iloc[0])
        assert int(cov["n_available_trials"].iloc[0]) == 2


class TestScoreParsing:
    def test_reads_both_dimensions(self, jobs):
        df = loader.build_trials_dataframe(loader.find_trial_paths([jobs]))
        beta = df[df["task_id"] == "02_beta"].iloc[0]
        assert beta["correctness"] == 0.5
        assert beta["process"] == 0.0

    def test_a_trial_without_reward_details_still_loads(self, tmp_path):
        """A crash before grading is a row with null scores, not a dropped trial."""
        run = write_run(tmp_path / "jobs", "r", [])
        write_trial(run, "01_alpha", "x", "2026-01-01T00:00:00Z", correctness=None, exception_type="AgentTimeoutError")
        df = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))
        assert len(df) == 1
        assert df["exception_type"].iloc[0] == "AgentTimeoutError"

    def test_malformed_json_does_not_abort_the_run(self, tmp_path):
        run = write_run(tmp_path / "jobs", "r", [])
        d = write_trial(run, "01_alpha", "x", "2026-01-01T00:00:00Z")
        (d / "verifier" / "reward-details.json").write_text("{ not json")
        df = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))
        assert len(df) == 1


class TestCostFallback:
    """`result.json` carries no cost under an OAuth/subscription login, so the
    number is taken from the harness's own trajectory instead. Getting this
    wrong is invisible: the cost column is simply NaN for a whole model.
    """

    def _load(self, tmp_path, **trial_kwargs):
        run = write_run(tmp_path / "jobs", "r", [])
        d = write_trial(run, "01_alpha", "x", "2026-01-01T00:00:00Z", **trial_kwargs)
        return d, loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).iloc[0]

    def test_result_json_cost_wins_when_present(self, tmp_path):
        d, row = self._load(tmp_path, cost_usd=2.5)
        write_trajectory(d, [], total_cost_usd=99.0)
        row = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).iloc[0]
        assert row["cost_usd"] == 2.5
        assert row["cost_source"] == "agent_result"

    def test_falls_back_to_the_trajectory_when_result_json_has_none(self, tmp_path):
        d, _ = self._load(tmp_path, cost_usd=None)
        write_trajectory(d, [], total_cost_usd=1.75)
        row = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).iloc[0]
        assert row["cost_usd"] == 1.75
        assert row["cost_source"] == "trajectory"

    def test_stays_none_when_neither_source_reports_a_cost(self, tmp_path):
        """OpenCode against GLM and Qwen records no cost anywhere. None is the
        honest answer; a zero would silently read as "this model was free"."""
        d, _ = self._load(tmp_path, cost_usd=None)
        write_trajectory(d, [], total_steps=3)
        row = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).iloc[0]
        assert pd.isna(row["cost_usd"])
        assert row["cost_source"] is None

    def test_a_missing_trajectory_is_not_an_error(self, tmp_path):
        _, row = self._load(tmp_path, cost_usd=None)
        assert pd.isna(row["cost_usd"])

    def test_a_malformed_trajectory_is_not_an_error(self, tmp_path):
        d, _ = self._load(tmp_path, cost_usd=None)
        (d / "agent").mkdir(parents=True, exist_ok=True)
        (d / "agent" / "trajectory.json").write_text("{ not json")
        row = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).iloc[0]
        assert pd.isna(row["cost_usd"])

    def test_a_non_numeric_total_cost_is_ignored(self, tmp_path):
        d, _ = self._load(tmp_path, cost_usd=None)
        (d / "agent").mkdir(parents=True, exist_ok=True)
        (d / "agent" / "trajectory.json").write_text('{"final_metrics": {"total_cost_usd": "1.50"}}')
        row = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).iloc[0]
        assert pd.isna(row["cost_usd"])


class TestTaskMetadata:
    def test_reads_task_type_as_the_category(self, tmp_path):
        """v0.2 renamed `category` to `task_type`; reading the old name gave
        every task a null category and collapsed the grouping to one bucket.
        """
        tasks = write_task_tree(tmp_path / "tasks", {"01_alpha": {"task_type": "analysis", "difficulty": "easy"}})
        meta = task_meta.load_task_metadata(tasks)
        assert meta["category"].tolist() == ["analysis"]

    def test_falls_back_to_category_for_v0_1_tasks(self, tmp_path):
        tasks = write_task_tree(tmp_path / "tasks", {"01_alpha": {"category": "legacy_name", "difficulty": "hard"}})
        assert task_meta.load_task_metadata(tasks)["category"].tolist() == ["legacy_name"]

    def test_task_type_wins_when_both_are_present(self, tmp_path):
        tasks = write_task_tree(
            tmp_path / "tasks", {"01_alpha": {"task_type": "new", "category": "old", "difficulty": "easy"}}
        )
        assert task_meta.load_task_metadata(tasks)["category"].tolist() == ["new"]

    def test_difficulty_order_is_low_to_high(self):
        assert task_meta.DIFFICULTY_ORDER == ["easy", "medium", "hard"]


class TestUnfinishedTrials:
    def test_a_trial_with_no_result_json_yet_is_skipped_not_an_error(self, tmp_path):
        """A sweep is often analysed while trials are still queued; those have a
        directory but no result.json, and are not failures."""
        run = write_run(tmp_path / "jobs", "r", [])
        write_trial(run, "01_alpha", "done", "2026-01-01T00:00:00Z")
        pending = write_trial(run, "02_beta", "pending", "2026-01-01T00:00:00Z")
        (pending / "result.json").unlink()
        df = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))
        assert df["task_id"].tolist() == ["01_alpha"]

    def test_a_phase_that_never_finished_has_no_duration(self, tmp_path):
        """A trial killed mid-phase records a start with no finish. Its duration
        is unknown - reporting 0 or a negative span would skew the timing table."""
        run = write_run(tmp_path / "jobs", "r", [])
        d = write_trial(run, "01_alpha", "x", "2026-01-01T00:00:00Z")
        result = json.loads((d / "result.json").read_text())
        result["verifier"] = {"started_at": "2026-01-01T00:10:00Z", "finished_at": None}
        (d / "result.json").write_text(json.dumps(result))
        row = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).iloc[0]
        assert pd.isna(row["verifier_sec"])
        assert row["agent_execution_sec"] == 36000.0, "the finished phase is still timed"


class TestCriteriaRows:
    """The long-format criteria table behind "which kind of check fails most"."""

    def _rows(self, tmp_path, details, **trial_kwargs):
        run = write_run(tmp_path / "jobs", "r", [])
        d = write_trial(run, "01_alpha", "x", "2026-01-01T00:00:00Z", **trial_kwargs)
        if details is None:
            (d / "verifier" / "reward-details.json").unlink(missing_ok=True)
        else:
            (d / "verifier" / "reward-details.json").write_text(json.dumps(details))
        df = loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))
        return loader.extract_criteria_rows(df)

    @pytest.mark.parametrize(
        "value, expected",
        [
            (True, 1.0),
            (False, 0.0),
            (0.25, 0.25),
            (" Yes ", 1.0),
            ("PASS", 1.0),
            ("false", 0.0),
            ("Fail", 0.0),
            ("partially", None),
        ],
    )
    def test_values_are_normalised_to_a_number_or_left_unknown(self, tmp_path, value, expected):
        """LLM-judge criteria report words, programmatic ones numbers or bools. An
        unrecognised word must stay unknown, not be counted as a failure."""
        details = {"process": {"kind": "llm", "criteria": [{"name": "q?", "value": value}]}}
        rows = self._rows(tmp_path, details)
        got = rows["numeric_value"].iloc[0]
        assert pd.isna(got) if expected is None else got == expected

    def test_builtin_checks_share_a_kind_and_custom_ones_do_not(self, tmp_path):
        details = {
            "correctness": {
                "kind": "programmatic",
                "criteria": [
                    {"name": "file_exists:outputs/a.xvg", "value": 1, "weight": 2.0},
                    {"name": "rmsd_within_tolerance", "value": 0},
                ],
            }
        }
        rows = self._rows(tmp_path, details).set_index("criterion_name")
        assert rows.loc["file_exists:outputs/a.xvg", "check_type"] == "file_exists"
        assert bool(rows.loc["file_exists:outputs/a.xvg", "is_builtin"])
        assert rows.loc["file_exists:outputs/a.xvg", "weight"] == 2.0
        # Missing, not `is None`: pandas 2 keeps the None, pandas 3 infers a
        # string column and stores it as NaN. Either way it is absent.
        assert pd.isna(rows.loc["rmsd_within_tolerance", "check_type"])
        assert not bool(rows.loc["rmsd_within_tolerance", "is_builtin"])
        assert rows.loc["rmsd_within_tolerance", "weight"] == 1.0, "an unweighted criterion defaults to 1"

    def test_a_missing_dimension_contributes_no_rows(self, tmp_path):
        details = {"correctness": {"criteria": [{"name": "c", "value": 1}]}, "process": None}
        rows = self._rows(tmp_path, details)
        assert rows["reward_kind"].tolist() == ["correctness"]

    def test_a_trial_without_reward_details_contributes_no_rows(self, tmp_path):
        assert self._rows(tmp_path, None).empty

    def test_errored_trials_are_excluded(self, tmp_path):
        """A crashed trial's partial details would be read as genuine check failures."""
        details = {"correctness": {"criteria": [{"name": "c", "value": 0}]}}
        assert self._rows(tmp_path, details, exception_type="AgentTimeoutError").empty
