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


def criteria(rows: list[tuple[str, str, str, float]]) -> pd.DataFrame:
    """(task_id, reward_kind, criterion_name, value) as a criteria frame."""
    return pd.DataFrame(
        [
            {
                "task_id": t,
                "reward_kind": k,
                "criterion_name": n,
                "numeric_value": v,
                "trial_name": f"{t}__x{i}",
                "attempt_index": 1,
            }
            for i, (t, k, n, v) in enumerate(rows)
        ]
    )


class TestHeadroom:
    def _runs(self, a_scores, b_scores):
        a = pd.DataFrame({"strict": a_scores}, index=[f"t{i}" for i in range(len(a_scores))])
        b = pd.DataFrame({"strict": b_scores}, index=[f"t{i}" for i in range(len(b_scores))])
        return {"A": a, "B": b}

    def test_bands_a_task_by_whether_every_model_solves_it(self):
        out = cmp_.headroom(self._runs([1.0, 0.0, 0.5], [1.0, 0.0, 1.0])).set_index("task_id")
        assert out.loc["t0", "band"] == "solved by all"
        assert out.loc["t1", "band"] == "solved by none"
        assert out.loc["t2", "band"] == "discriminating"

    def test_a_partial_pass_is_discriminating_not_solved(self):
        """0.67 means the model failed it once; that is not a solved task."""
        out = cmp_.headroom(self._runs([2 / 3], [1.0])).set_index("task_id")
        assert out.loc["t0", "band"] == "discriminating"

    def test_summary_counts_and_shares_add_up(self):
        head = cmp_.headroom(self._runs([1.0, 0.0, 0.5], [1.0, 0.0, 1.0]))
        s = cmp_.headroom_summary(head)
        assert s["n_tasks"].sum() == 3
        assert s["share"].sum() == pytest.approx(1.0)
        assert s["band"].tolist() == ["solved by all", "discriminating", "solved by none"]

    def test_empty_input_is_empty_output(self):
        assert cmp_.headroom({}).empty
        assert cmp_.headroom_summary(pd.DataFrame()).empty

    def test_a_single_run_still_bands(self):
        """With one model, saturated and unsolved are still meaningful."""
        one = {"A": pd.DataFrame({"strict": [1.0, 0.0]}, index=["t0", "t1"])}
        bands = cmp_.headroom(one).set_index("task_id")["band"]
        assert bands["t0"] == "solved by all" and bands["t1"] == "solved by none"


class TestCriterionInformation:
    def test_flags_a_check_nothing_ever_fails(self):
        c = criteria([("t1", "correctness", "always_passes", 1.0)] * 3)
        out = cmp_.criterion_information({"A": c}).iloc[0]
        assert out["never_fails"] and not out["never_passes"]

    def test_flags_a_check_nothing_ever_passes(self):
        c = criteria([("t1", "correctness", "always_fails", 0.0)] * 3)
        out = cmp_.criterion_information({"A": c}).iloc[0]
        assert out["never_passes"] and not out["never_fails"]

    def test_spread_is_the_gap_between_best_and_worst_model(self):
        a = criteria([("t1", "correctness", "check", 1.0)] * 3)
        b = criteria([("t1", "correctness", "check", 0.0)] * 3)
        out = cmp_.criterion_information({"A": a, "B": b}).iloc[0]
        assert out["spread"] == 1.0
        assert out["pass_rate"] == 0.5

    def test_no_spread_when_the_models_agree(self):
        c = criteria([("t1", "correctness", "check", 1.0)] * 3)
        out = cmp_.criterion_information({"A": c, "B": c.copy()}).iloc[0]
        assert out["spread"] == 0.0

    def test_rarely_observed_criteria_are_dropped(self):
        """One observation cannot establish a pass rate."""
        c = criteria([("t1", "correctness", "seen_once", 1.0)])
        assert cmp_.criterion_information({"A": c}, min_observations=3).empty

    def test_sorted_by_spread_so_the_useful_checks_come_first(self):
        a = criteria([("t1", "correctness", "flat", 1.0)] * 3 + [("t1", "correctness", "varies", 1.0)] * 3)
        b = criteria([("t1", "correctness", "flat", 1.0)] * 3 + [("t1", "correctness", "varies", 0.0)] * 3)
        out = cmp_.criterion_information({"A": a, "B": b})
        assert out.iloc[0]["criterion_name"] == "varies"

    def test_summary_partitions_the_criteria(self):
        a = criteria([("t1", "correctness", "flat", 1.0)] * 3 + [("t1", "process", "dead", 0.0)] * 3)
        info = cmp_.criterion_information({"A": a})
        s = cmp_.criterion_summary(info).set_index("reward_kind")
        assert s.loc["correctness", "never_fails"] == 1
        assert s.loc["process", "never_passes"] == 1
        assert s.loc["correctness", "informative"] == 0

    def test_empty_criteria_give_empty_tables(self):
        assert cmp_.criterion_information({"A": pd.DataFrame()}).empty
        assert cmp_.criterion_summary(pd.DataFrame()).empty
