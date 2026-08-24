"""Summarize per-trial agent trajectories (agent/trajectory.json).

This captures *behavioral* signal that result.json doesn't: how many steps
the agent took, which tools it reached for, how much it reasoned, and how
often its own tool calls came back looking like errors. All heuristic and
read-only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

_ERROR_PATTERN = re.compile(r"\b(error|traceback|exception|command not found|no such file)\b", re.IGNORECASE)


def summarize_trajectory(trial_dir: Path) -> dict[str, Any] | None:
    traj_path = Path(trial_dir) / "agent" / "trajectory.json"
    if not traj_path.exists():
        return None
    try:
        with open(traj_path) as f:
            traj = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None

    steps = traj.get("steps", []) or []
    final_metrics = traj.get("final_metrics", {}) or {}

    n_tool_calls = 0
    tool_name_counts: dict[str, int] = {}
    n_error_observations = 0
    n_reasoning_steps = 0
    reasoning_chars = 0

    for step in steps:
        reasoning = step.get("reasoning_content")
        if reasoning:
            n_reasoning_steps += 1
            reasoning_chars += len(reasoning)

        for tc in step.get("tool_calls") or []:
            n_tool_calls += 1
            name = tc.get("function_name", "unknown")
            tool_name_counts[name] = tool_name_counts.get(name, 0) + 1

        observation = step.get("observation")
        if observation:
            obs_text = json.dumps(observation)
            if _ERROR_PATTERN.search(obs_text):
                n_error_observations += 1

    n_steps = len(steps)
    bash_calls = tool_name_counts.get("bash", 0)

    return {
        "n_steps": n_steps,
        "n_tool_calls": n_tool_calls,
        "n_distinct_tools": len(tool_name_counts),
        "tool_name_counts": tool_name_counts,
        "n_bash_calls": bash_calls,
        "n_error_observations": n_error_observations,
        "error_observation_rate": (n_error_observations / n_tool_calls) if n_tool_calls else None,
        "n_reasoning_steps": n_reasoning_steps,
        "avg_reasoning_chars": (reasoning_chars / n_reasoning_steps) if n_reasoning_steps else None,
        "trajectory_total_steps": final_metrics.get("total_steps", n_steps),
    }


def build_trajectory_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Given the main trials dataframe, compute trajectory summaries for each
    completed/error trial that has a trajectory.json, keyed by trial_name."""
    rows = []
    for _, trial in df.iterrows():
        summary = summarize_trajectory(Path(trial["trial_dir"]))
        if summary is None:
            continue
        summary["trial_name"] = trial["trial_name"]
        summary["task_id"] = trial["task_id"]
        summary["attempt_index"] = trial["attempt_index"]
        rows.append(summary)
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame.from_records(rows)


def aggregate_tool_usage(traj_df: pd.DataFrame) -> pd.Series:
    """Sum tool_name_counts across all trials into one overall histogram."""
    totals: dict[str, int] = {}
    for counts in traj_df["tool_name_counts"]:
        for name, n in counts.items():
            totals[name] = totals.get(name, 0) + n
    return pd.Series(totals).sort_values(ascending=False)
