"""The estimators that produce the numbers a paper would quote.

Each expected value here is computed by hand or from a closed form, never from
running the code and pasting what it said.
"""

from __future__ import annotations

from math import comb

import numpy as np
import pandas as pd
import pytest

from analysis import aggregate as agg


def trials(rows: list[tuple[str, float, float]], status: str = "completed") -> pd.DataFrame:
    """(task_id, correctness, process) triples as a trials frame."""
    return pd.DataFrame(
        [
            {"task_id": t, "correctness": c, "process": p, "status": status, "cost_usd": 1.0, "wall_time_sec": 60.0}
            for t, c, p in rows
        ]
    )


class TestPassAtK:
    def test_matches_the_closed_form(self):
        # 1 - C(n-c, k)/C(n, k): 5 attempts, 2 pass, k=3.
        assert agg._pass_at_k(5, 2, 3) == pytest.approx(1 - comb(3, 3) / comb(5, 3))

    def test_certain_when_failures_are_fewer_than_k(self):
        # 3 attempts, 2 pass -> only one failure, so any 2 must include a pass.
        assert agg._pass_at_k(3, 2, 2) == 1.0

    def test_zero_when_nothing_passed(self):
        assert agg._pass_at_k(3, 0, 1) == 0.0

    def test_undefined_when_k_exceeds_attempts(self):
        # Reported as n/a rather than 0: two attempts say nothing about three.
        assert agg._pass_at_k(2, 1, 3) is None

    def test_is_monotone_in_k(self):
        vals = [agg._pass_at_k(6, 2, k) for k in (1, 2, 3, 4)]
        assert vals == sorted(vals)


class TestPassHatK:
    def test_all_of_n_is_one_only_when_every_attempt_passed(self):
        assert agg._pass_hat_k(3, 3, 3) == 1.0
        assert agg._pass_hat_k(3, 2, 3) == 0.0

    def test_subsample_uses_the_hypergeometric_form(self):
        # P(both of 2 drawn from 4 attempts pass | 3 passed) = C(3,2)/C(4,2).
        assert agg._pass_hat_k(4, 3, 2) == pytest.approx(comb(3, 2) / comb(4, 2))

    def test_zero_when_fewer_passes_than_k(self):
        assert agg._pass_hat_k(4, 1, 2) == 0.0

    def test_undefined_when_k_exceeds_attempts(self):
        assert agg._pass_hat_k(2, 2, 3) is None


class TestSandwich:
    """pass^k <= pass@1 <= pass@k, the ordering the metrics table must respect."""

    @pytest.mark.parametrize("c", [0, 1, 2, 3])
    def test_holds_for_every_success_count(self, c):
        n, k = 3, 3
        assert agg._pass_hat_k(n, c, k) <= agg._pass_at_k(n, c, 1) <= agg._pass_at_k(n, c, k)

    def test_collapses_when_the_task_is_deterministic(self):
        for c in (0, 3):
            assert agg._pass_hat_k(3, c, 3) == agg._pass_at_k(3, c, 1) == agg._pass_at_k(3, c, 3)


class TestZeroFill:
    def test_an_errored_trial_scores_zero_not_missing(self):
        df = trials([("a", 1.0, 1.0)])
        df.loc[0, ["correctness", "process"]] = [None, None]
        df.loc[0, "status"] = "error"
        out = agg.with_zero_filled_scores(df)
        assert out.loc[0, "correctness_adj"] == 0.0
        assert out.loc[0, "process_adj"] == 0.0

    def test_leaves_the_original_columns_alone(self):
        df = trials([("a", 0.5, 0.5)])
        out = agg.with_zero_filled_scores(df)
        assert out.loc[0, "correctness"] == 0.5


class TestBootstrapCI:
    def test_brackets_the_point_estimate(self):
        df = pd.DataFrame({"task_id": [f"t{i}" for i in range(40)], "v": [0.0, 1.0] * 20})
        lo, hi, hw = agg.bootstrap_ci(df, "v", n_boot=500)
        assert lo < 0.5 < hi
        assert hw > 0

    def test_is_deterministic_for_a_fixed_seed(self):
        df = pd.DataFrame({"task_id": [f"t{i}" for i in range(30)], "v": np.linspace(0, 1, 30)})
        assert agg.bootstrap_ci(df, "v", n_boot=300) == agg.bootstrap_ci(df, "v", n_boot=300)

    def test_clustering_widens_the_interval(self):
        """Three identical trials per task carry one task's worth of information.

        Resampling trials would treat 60 rows as 60 independent draws; the
        task-clustered interval must come out wider than that.
        """
        vals = [0.0, 1.0] * 10
        clustered = pd.DataFrame(
            {"task_id": sum([[f"t{i}"] * 3 for i in range(20)], []), "v": sum([[v] * 3 for v in vals], [])}
        )
        flat = pd.DataFrame({"task_id": [f"t{i}" for i in range(60)], "v": vals * 3})
        _, _, hw_clustered = agg.bootstrap_ci(clustered, "v", n_boot=1000)
        _, _, hw_flat = agg.bootstrap_ci(flat, "v", n_boot=1000)
        assert hw_clustered > hw_flat

    def test_degenerate_input_is_nan_not_a_crash(self):
        one = pd.DataFrame({"task_id": ["t"], "v": [1.0]})
        assert all(np.isnan(x) for x in agg.bootstrap_ci(one, "v"))


class TestVarianceDecomposition:
    def test_all_variance_is_between_tasks_when_replicates_agree(self):
        df = pd.DataFrame({"task_id": ["a", "a", "b", "b"], "strict": [1.0, 1.0, 0.0, 0.0]})
        out = agg.variance_decomposition(df)
        assert out["within_task"] == 0.0
        assert out["icc"] == 1.0

    def test_no_variance_between_tasks_when_every_task_is_identical(self):
        df = pd.DataFrame({"task_id": ["a", "a", "b", "b"], "strict": [1.0, 0.0, 1.0, 0.0]})
        out = agg.variance_decomposition(df)
        assert out["between_task"] == 0.0
        assert out["icc"] == 0.0


class TestCostEffectiveness:
    def test_splits_spend_by_whether_it_bought_a_pass(self):
        df = trials([("a", 1.0, 1.0), ("b", 0.0, 1.0), ("c", 1.0, 0.0)])
        df["cost_usd"] = [2.0, 3.0, 5.0]
        out = agg.cost_effectiveness(df)
        # Only task a is a strict pass; b and c are not, so $8 bought nothing.
        assert out["n_success"] == 1
        assert out["cost_on_success"] == 2.0
        assert out["cost_on_failure"] == 8.0
        assert out["cost_per_success"] == 2.0
        assert out["total_cost_per_success"] == 10.0
        assert out["share_wasted"] == pytest.approx(0.8)

    def test_no_successes_gives_nan_rather_than_dividing_by_zero(self):
        out = agg.cost_effectiveness(trials([("a", 0.0, 0.0)]))
        assert np.isnan(out["cost_per_success"])


class TestOutcomeQuadrants:
    def test_counts_partition_the_trials(self):
        df = trials([("a", 1.0, 1.0), ("b", 0.0, 1.0), ("c", 1.0, 0.0), ("d", 0.0, 0.0)])
        out = agg.outcome_quadrants(df)
        assert out["n_trials"].sum() == len(df)
        assert out["share"].sum() == pytest.approx(1.0)

    def test_separates_right_answer_from_right_approach(self):
        df = trials([("a", 0.0, 1.0), ("b", 1.0, 0.0)])
        out = agg.outcome_quadrants(df).set_index("quadrant")["n_trials"]
        assert out["incorrect / good process"] == 1
        assert out["correct / poor process"] == 1


class TestMetricsTable:
    def test_pass_at_1_equals_pass_hat_1_equals_strict(self):
        df = trials([("a", 1.0, 1.0), ("a", 0.0, 0.0), ("b", 1.0, 1.0), ("b", 1.0, 1.0)])
        m = agg.metrics_table(df, [1]).set_index("metric")["value"]
        assert m["pass@1"] == pytest.approx(m["pass^1"])
        assert m["pass@1"] == pytest.approx(m["strict pass@1"])

    def test_reports_how_many_tasks_support_each_k(self):
        # task a has 3 trials, task b has 2 -- pass@3 is defined for a only.
        df = trials([("a", 1.0, 1.0)] * 3 + [("b", 1.0, 1.0)] * 2)
        m = agg.metrics_table(df, [2, 3]).set_index("metric")["n_tasks"]
        assert m["pass@2"] == 2
        assert m["pass@3"] == 1

    def test_macro_average_ignores_uneven_replicate_counts(self):
        """A task with more attempts must not get more weight.

        Task a fails all four attempts, task b passes its one. Micro-averaging
        over trials would give 1/5; the macro mean over tasks is 1/2.
        """
        df = trials([("a", 0.0, 0.0)] * 4 + [("b", 1.0, 1.0)])
        m = agg.metrics_table(df, [1]).set_index("metric")["value"]
        assert m["strict pass@1"] == pytest.approx(0.5)


class TestTaskLevelStrictPass:
    """`task_summary.strict_pass_at_1` must mean what its name says.

    It was once called `pass_rate` and defined as
    `(completed.correctness >= 1).mean()`, which is neither strict nor a rate
    over all trials: it ignored the process reward, and it dropped errored
    trials rather than scoring them zero. Nothing asserted otherwise, so the
    per-task, per-difficulty and per-category tables all reported an inflated
    number for a year. These are the three properties that were missing.
    """

    def _summary(self, df: pd.DataFrame) -> pd.DataFrame:
        # `trials()` builds the minimum the estimators need; the per-task table
        # also reads the error breakdown, so supply that column here rather than
        # widening the shared helper for one caller.
        df = df.copy()
        df["exception_type"] = np.where(df["status"] == "error", "AgentTimeoutError", None)
        return agg.task_level_summary(df, task_meta=None)

    def test_a_full_correctness_score_alone_is_not_a_pass(self):
        """The failure that made a 1.0/0.0 task look solved."""
        out = self._summary(trials([("01_a", 1.0, 0.0)]))
        assert out["strict_pass_at_1"].iloc[0] == 0.0

    def test_both_rewards_full_is_a_pass(self):
        out = self._summary(trials([("01_a", 1.0, 1.0)]))
        assert out["strict_pass_at_1"].iloc[0] == 1.0

    def test_an_all_errored_task_scores_zero_rather_than_nan(self):
        """The failure that deleted a model's worst tasks from every mean.

        Qwen3-Coder had 11 tasks whose every trial crashed. Under the old
        definition each produced NaN, so a mean taken over tasks silently
        skipped them and reported the model's score over the 39 tasks where it
        had managed to finish something.
        """
        out = self._summary(trials([("01_a", 0.0, 0.0)], status="error"))
        assert out["strict_pass_at_1"].iloc[0] == 0.0
        assert not out["strict_pass_at_1"].isna().any()

    def test_an_errored_trial_counts_as_a_failure_even_if_it_was_graded(self):
        """Harbor grades whatever the agent left, so a crash can still score
        1.0/1.0. It is still a failed delivery."""
        df = pd.concat([trials([("01_a", 1.0, 1.0)]), trials([("01_a", 1.0, 1.0)], status="error")])
        assert self._summary(df)["strict_pass_at_1"].iloc[0] == pytest.approx(0.5)

    def test_macro_average_reproduces_the_headline_number(self):
        """The invariant that ties the per-task table to the reported figure:
        averaging it over tasks must give `overall_summary`'s strict pass@1."""
        df = trials(
            [
                ("01_a", 1.0, 1.0), ("01_a", 1.0, 0.5), ("01_a", 0.0, 1.0),
                ("02_b", 1.0, 1.0), ("02_b", 1.0, 1.0), ("02_b", 1.0, 1.0),
                ("03_c", 0.0, 0.0), ("03_c", 1.0, 1.0), ("03_c", 0.2, 1.0),
            ]
        )
        overall = df.copy()
        for column in ("n_input_tokens", "n_cache_tokens", "n_output_tokens"):
            overall[column] = 0
        by_task = self._summary(df)["strict_pass_at_1"].mean()
        assert by_task == pytest.approx(agg.overall_summary(overall)["strict_pass_at_1"])
