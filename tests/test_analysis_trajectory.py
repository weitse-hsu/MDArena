"""Trajectory summaries -- the behavioural signal `result.json` does not carry:
how many steps an agent took, which tools it reached for, and how often its own
commands came back looking like errors.
"""

from __future__ import annotations

import pandas as pd
import pytest

from analysis import trajectory as traj
from conftest_analysis import step, write_run, write_trajectory, write_trial


@pytest.fixture
def trial(tmp_path):
    run = write_run(tmp_path / "jobs", "r", [])
    return write_trial(run, "01_alpha", "a", "2026-01-01T00:00:00Z")


class TestSummarize:
    def test_counts_steps_and_tool_calls(self, trial):
        write_trajectory(trial, [step(["bash", "read"]), step(["bash"])])
        out = traj.summarize_trajectory(trial)
        assert out["n_steps"] == 2
        assert out["n_tool_calls"] == 3
        assert out["n_bash_calls"] == 2
        assert out["n_distinct_tools"] == 2

    def test_counts_reasoning_and_its_average_length(self, trial):
        write_trajectory(trial, [step(reasoning="ab"), step(reasoning="abcd"), step(["bash"])])
        out = traj.summarize_trajectory(trial)
        assert out["n_reasoning_steps"] == 2
        assert out["avg_reasoning_chars"] == 3.0

    @pytest.mark.parametrize(
        "text",
        [
            "Traceback (most recent call last)",
            "bash: gmx: command not found",
            "No such file or directory",
            "ERROR: could not parse",
        ],
    )
    def test_recognises_failed_observations(self, trial, text):
        write_trajectory(trial, [step(["bash"], observation=text)])
        assert traj.summarize_trajectory(trial)["n_error_observations"] == 1

    def test_a_clean_observation_is_not_an_error(self, trial):
        write_trajectory(trial, [step(["bash"], observation="wrote outputs/topol.top")])
        assert traj.summarize_trajectory(trial)["n_error_observations"] == 0

    def test_error_rate_is_per_tool_call(self, trial):
        write_trajectory(trial, [step(["bash"], observation="Traceback"), step(["bash"])])
        assert traj.summarize_trajectory(trial)["error_observation_rate"] == 0.5

    def test_rates_are_none_rather_than_zero_when_undefined(self, trial):
        """No tool calls means no error *rate*, which is not the same as 0%."""
        write_trajectory(trial, [step()])
        out = traj.summarize_trajectory(trial)
        assert out["error_observation_rate"] is None
        assert out["avg_reasoning_chars"] is None

    def test_prefers_the_reported_total_step_count(self, trial):
        """A truncated trajectory still knows how many steps really ran."""
        write_trajectory(trial, [step(["bash"])], total_steps=97)
        assert traj.summarize_trajectory(trial)["trajectory_total_steps"] == 97

    def test_falls_back_to_the_steps_present(self, trial):
        write_trajectory(trial, [step(["bash"]), step(["bash"])])
        assert traj.summarize_trajectory(trial)["trajectory_total_steps"] == 2

    def test_missing_trajectory_is_none(self, trial):
        assert traj.summarize_trajectory(trial) is None

    def test_malformed_trajectory_is_none_not_a_crash(self, trial):
        (trial / "agent").mkdir(parents=True, exist_ok=True)
        (trial / "agent" / "trajectory.json").write_text("{ not json")
        assert traj.summarize_trajectory(trial) is None

    def test_unnamed_tool_calls_are_bucketed(self, trial):
        write_trajectory(trial, [{"tool_calls": [{}]}])
        out = traj.summarize_trajectory(trial)
        assert out["n_tool_calls"] == 1
        assert out["tool_name_counts"] == {"unknown": 1}


class TestDataframe:
    def test_skips_trials_without_a_trajectory(self, tmp_path):
        run = write_run(tmp_path / "jobs", "r", [])
        a = write_trial(run, "01_alpha", "a", "2026-01-01T00:00:00Z")
        write_trial(run, "02_beta", "b", "2026-01-01T00:01:00Z")
        write_trajectory(a, [step(["bash"])])
        df = pd.DataFrame(
            [
                {"trial_dir": str(a), "trial_name": "01_alpha__a", "task_id": "01_alpha", "attempt_index": 1},
                {
                    "trial_dir": str(run / "02_beta__b"),
                    "trial_name": "02_beta__b",
                    "task_id": "02_beta",
                    "attempt_index": 1,
                },
            ]
        )
        out = traj.build_trajectory_dataframe(df)
        assert out["trial_name"].tolist() == ["01_alpha__a"]

    def test_empty_when_no_trial_has_one(self, tmp_path):
        run = write_run(tmp_path / "jobs", "r", [])
        d = write_trial(run, "01_alpha", "a", "2026-01-01T00:00:00Z")
        df = pd.DataFrame([{"trial_dir": str(d), "trial_name": "x", "task_id": "01_alpha", "attempt_index": 1}])
        assert traj.build_trajectory_dataframe(df).empty


class TestToolUsage:
    def test_sums_across_trials_and_ranks_by_frequency(self):
        df = pd.DataFrame({"tool_name_counts": [{"bash": 3, "read": 1}, {"bash": 2, "edit": 7}]})
        out = traj.aggregate_tool_usage(df)
        assert out["bash"] == 5  # summed across both trials
        assert out.index.tolist() == ["edit", "bash", "read"]
