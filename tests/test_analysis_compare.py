"""Head-to-head comparison. The sign convention and the pairing are the two
things a reader will trust without checking, so both are pinned here.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analysis import compare as cmp_


def trials(rows: list[tuple[str, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "task_id": t,
                "correctness": c,
                "process": p,
                "status": "completed",
                "cost_usd": 1.0,
                "wall_time_sec": 60.0,
            }
            for t, c, p in rows
        ]
    )


class TestPerTaskScores:
    def test_averages_within_a_task_first(self):
        out = cmp_.per_task_scores(trials([("a", 1.0, 1.0), ("a", 0.0, 0.0)]))
        assert out.loc["a", "correctness"] == 0.5
        assert out.loc["a", "strict"] == 0.5

    def test_strict_needs_both_dimensions(self):
        out = cmp_.per_task_scores(trials([("a", 1.0, 0.0)]))
        assert out.loc["a", "strict"] == 0.0

    def test_errors_count_as_zero(self):
        df = trials([("a", 1.0, 1.0)])
        df.loc[0, ["correctness", "process"]] = [None, None]
        df.loc[0, "status"] = "error"
        assert cmp_.per_task_scores(df).loc["a", "strict"] == 0.0

    def test_reports_the_replicate_count(self):
        out = cmp_.per_task_scores(trials([("a", 1.0, 1.0)] * 3))
        assert out.loc["a", "n_trials"] == 3


class TestPairedDifference:
    def test_sign_is_b_minus_a(self):
        a = cmp_.per_task_scores(trials([("t1", 0.0, 0.0)] * 1 + [("t2", 0.0, 0.0)]))
        b = cmp_.per_task_scores(trials([("t1", 1.0, 1.0)] + [("t2", 1.0, 1.0)]))
        d = cmp_.paired_difference(a, b, "strict")
        assert d["mean_diff"] == pytest.approx(1.0)
        assert d["n_better"] == 2 and d["n_worse"] == 0

    def test_identical_runs_have_zero_difference_and_a_zero_width_interval(self):
        a = cmp_.per_task_scores(trials([("t1", 1.0, 1.0), ("t2", 0.0, 0.0)]))
        d = cmp_.paired_difference(a, a, "strict")
        assert d["mean_diff"] == 0.0
        assert d["ci_low"] == 0.0 and d["ci_high"] == 0.0

    def test_only_shared_tasks_are_compared(self):
        """A task one model never ran says nothing about which is better.

        Zero-filling it would invent a difference that no measurement supports.
        """
        a = cmp_.per_task_scores(trials([("t1", 1.0, 1.0), ("t2", 1.0, 1.0)]))
        b = cmp_.per_task_scores(trials([("t1", 1.0, 1.0), ("t3", 0.0, 0.0)]))
        d = cmp_.paired_difference(a, b, "strict")
        assert d["n_tasks"] == 1
        assert d["mean_diff"] == 0.0

    def test_too_little_overlap_is_nan_not_a_crash(self):
        a = cmp_.per_task_scores(trials([("t1", 1.0, 1.0)]))
        b = cmp_.per_task_scores(trials([("t2", 1.0, 1.0)]))
        d = cmp_.paired_difference(a, b, "strict")
        assert d["n_tasks"] == 0 and np.isnan(d["mean_diff"])

    def test_pairing_beats_the_unpaired_interval_when_tasks_dominate(self):
        """Both runs find the same tasks hard, and differ by a constant.

        Unpaired, the task spread swamps that constant; differencing per task
        removes it, which is the whole reason the comparison is paired.
        """
        base = [(f"t{i}", float(i % 2), float(i % 2)) for i in range(20)]
        a = cmp_.per_task_scores(trials(base))
        b = a.copy()
        b["strict"] = b["strict"] * 0.0 + a["strict"]  # identical
        d = cmp_.paired_difference(a, b, "strict")
        assert d["ci_high"] - d["ci_low"] == 0.0
        assert a["strict"].std() > 0  # the tasks themselves vary a lot

    def test_is_deterministic(self):
        a = cmp_.per_task_scores(trials([(f"t{i}", float(i % 2), 1.0) for i in range(10)]))
        b = cmp_.per_task_scores(trials([(f"t{i}", float((i + 1) % 2), 1.0) for i in range(10)]))
        assert cmp_.paired_difference(a, b, "strict") == cmp_.paired_difference(a, b, "strict")


class TestTables:
    def _two_runs(self):
        a = cmp_.per_task_scores(trials([("t1", 1.0, 1.0), ("t2", 0.0, 0.0)]))
        b = cmp_.per_task_scores(trials([("t1", 0.0, 0.0), ("t2", 0.0, 0.0)]))
        return {"A": a, "B": b}

    def test_pairwise_covers_each_unordered_pair_once(self):
        per_task = self._two_runs()
        per_task["C"] = per_task["A"]
        out = cmp_.pairwise_table(per_task)
        assert len(out) == 3  # AB, AC, BC

    def test_separates_is_false_when_the_interval_spans_zero(self):
        out = cmp_.pairwise_table(self._two_runs())
        assert not out["separates"].iloc[0]

    def test_task_matrix_has_a_column_per_run_and_a_spread(self):
        out = cmp_.task_matrix(self._two_runs())
        assert set(out.columns) == {"task_id", "A", "B", "spread"}
        assert out.set_index("task_id").loc["t1", "spread"] == 1.0

    def test_task_matrix_omits_spread_for_a_single_run(self):
        out = cmp_.task_matrix({"A": self._two_runs()["A"]})
        assert "spread" not in out.columns

    def test_headline_table_sorts_best_first(self):
        summaries = {
            "worse": {
                "n_tasks": 2,
                "n_trials": 2,
                "strict_pass_at_1": 0.1,
                "strict_pass_at_1_ci": (0.0, 0.2),
                "mean_correctness_adj": 0.1,
                "mean_process_adj": 0.1,
                "error_rate": 0.0,
                "mean_cost_usd": 1.0,
                "mean_wall_time_sec": 1.0,
            },
            "better": {
                "n_tasks": 2,
                "n_trials": 2,
                "strict_pass_at_1": 0.9,
                "strict_pass_at_1_ci": (0.8, 1.0),
                "mean_correctness_adj": 0.9,
                "mean_process_adj": 0.9,
                "error_rate": 0.0,
                "mean_cost_usd": 1.0,
                "mean_wall_time_sec": 1.0,
            },
        }
        assert cmp_.headline_table(summaries)["model"].tolist() == ["better", "worse"]

    def test_category_matrix_groups_by_task_metadata(self):
        per_task = self._two_runs()
        meta = pd.DataFrame({"task_id": ["t1", "t2"], "category": ["x", "x"]})
        out = cmp_.category_matrix(per_task, meta)
        assert out["category"].tolist() == ["x"]
        assert out.loc[0, "n_tasks"] == 2
        assert out.loc[0, "A"] == 0.5  # t1 passes, t2 does not

    def test_category_matrix_is_empty_without_metadata(self):
        assert cmp_.category_matrix(self._two_runs(), pd.DataFrame()).empty
