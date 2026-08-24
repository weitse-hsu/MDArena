"""Paths that only appear on other people's machines or other people's data:
the older-pandas branch, a sweep still in flight, an empty result set, and the
error-reporting tables that only exist once something has failed.
"""

from __future__ import annotations

import pandas as pd

from analysis import aggregate as agg
from analysis import loader
from conftest_analysis import write_run, write_trial


class TestPandasCompat:
    """`include_groups=` exists only from pandas 2.2; both branches must agree."""

    def test_both_branches_produce_the_same_table(self, monkeypatch):
        df = pd.DataFrame(
            {
                "task_id": ["a", "a", "b"],
                "correctness": [1.0, 0.0, 1.0],
                "process": [1.0, 1.0, 1.0],
                "status": ["completed"] * 3,
                "cost_usd": [1.0] * 3,
                "wall_time_sec": [60.0] * 3,
                "exception_type": [None] * 3,
            }
        )
        modern = agg.task_level_summary(df)
        monkeypatch.setattr(agg, "_PD_GE_22", False)
        legacy = agg.task_level_summary(df)
        pd.testing.assert_frame_equal(modern, legacy)

    def test_version_parsing_tolerates_a_suffix(self, monkeypatch):
        monkeypatch.setattr(agg.pd, "__version__", "2.2.0rc0")
        assert agg._pd_version() == (2, 2)

    def test_version_parsing_handles_a_plain_release(self, monkeypatch):
        monkeypatch.setattr(agg.pd, "__version__", "1.5.3")
        assert agg._pd_version() == (1, 5)


class TestInFlightSweep:
    def test_a_trial_still_running_is_left_out(self, tmp_path):
        """Harbor writes result.json when the trial starts. A row with no finish
        time is an attempt in flight, not a result, so the loader drops it --
        which is why a live sweep reports fewer trials than trial directories.
        """
        run = write_run(tmp_path / "jobs", "r", [])
        d = write_trial(run, "01_alpha", "a", "2026-01-01T00:00:00Z")
        import json

        result = json.loads((d / "result.json").read_text())
        del result["finished_at"]
        (d / "result.json").write_text(json.dumps(result))
        assert loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"])).empty

    def test_an_unparseable_timestamp_does_not_abort_the_load(self, tmp_path):
        run = write_run(tmp_path / "jobs", "r", [])
        d = write_trial(run, "01_alpha", "a", "2026-01-01T00:00:00Z")
        import json

        result = json.loads((d / "result.json").read_text())
        result["started_at"] = "not a date"
        (d / "result.json").write_text(json.dumps(result))
        assert len(loader.build_trials_dataframe(loader.find_trial_paths([tmp_path / "jobs"]))) == 1


class TestErrorReporting:
    def _with_errors(self):
        return pd.DataFrame(
            {
                "task_id": ["a", "b", "c", "d"],
                "correctness": [1.0, None, None, 0.0],
                "process": [1.0, None, None, 0.0],
                "status": ["completed", "error", "error", "completed"],
                "exception_type": [None, "AgentTimeoutError", "AgentTimeoutError", None],
                "cost_usd": [1.0] * 4,
                "wall_time_sec": [60.0] * 4,
            }
        )

    def test_reliability_ranks_the_exception_types(self):
        out = agg.reliability_summary(self._with_errors())
        assert out.iloc[0]["exception_type"] == "AgentTimeoutError"
        assert int(out.iloc[0]["n"]) == 2
        assert out.iloc[0]["share_of_errors"] == 1.0
        assert out.iloc[0]["share_of_all_trials"] == 0.5

    def test_reliability_is_empty_when_nothing_failed(self):
        clean = self._with_errors()
        clean["status"] = "completed"
        clean["exception_type"] = None
        assert agg.reliability_summary(clean).empty

    def test_highlights_report_the_leading_failure_cause(self):
        df = self._with_errors()
        task_summary = agg.task_level_summary(df)
        empty_groups = pd.DataFrame(columns=["category", "n_tasks"])
        bullets = agg.narrative_highlights(
            df,
            task_summary,
            empty_groups,
            pd.DataFrame(columns=["difficulty"]),
            agg.reliability_summary(df),
            {"cost_vs_correctness": None},
        )
        assert any("AgentTimeoutError" in b for b in bullets)

    def test_highlights_flag_single_task_categories(self):
        df = self._with_errors()
        cats = pd.DataFrame({"category": ["lonely", "busy"], "n_tasks": [1, 3]})
        bullets = agg.narrative_highlights(
            df, agg.task_level_summary(df), cats, pd.DataFrame(columns=["difficulty"]), pd.DataFrame(), {}
        )
        assert any("lonely" in b for b in bullets)


class TestEmptyInputs:
    """An empty or unscored sweep should produce empty tables, not tracebacks."""

    def test_no_trials_found_gives_an_empty_frame(self):
        assert loader.build_trials_dataframe([]).empty

    def test_criteria_breakdown_of_nothing(self):
        assert agg.criteria_breakdown(pd.DataFrame()).empty

    def test_worst_criteria_of_nothing(self):
        assert agg.worst_criteria(pd.DataFrame()).empty

    def test_trials_with_trajectory_passes_through_when_none_exist(self):
        df = pd.DataFrame({"trial_name": ["x"], "task_id": ["a"], "attempt_index": [1]})
        pd.testing.assert_frame_equal(agg.trials_with_trajectory(df, pd.DataFrame()), df)
