"""Select a fixed number of trials per task for apples-to-apples comparison."""

from __future__ import annotations

import pandas as pd


def select_trials(df: pd.DataFrame, n_trials: int | None) -> pd.DataFrame:
    """Keep at most `n_trials` earliest attempts per task (by started_at,
    already encoded in `attempt_index`). `n_trials=None` keeps everything.

    Tasks with fewer available attempts than requested are kept as-is (with
    a `n_available_trials` < n_trials, visible to the caller via coverage
    reporting) rather than dropped -- partial data is still useful signal
    while a run is in flight.
    """
    if n_trials is None:
        return df.copy()
    return df[df["attempt_index"] <= n_trials].copy()


def coverage_report(df: pd.DataFrame, n_trials: int | None) -> pd.DataFrame:
    """Per-task count of available attempts vs. how many were requested."""
    counts = df.groupby("task_id")["attempt_index"].max().rename("n_available_trials")
    counts = counts.to_frame()
    if n_trials is not None:
        counts["n_requested_trials"] = n_trials
        counts["fully_covered"] = counts["n_available_trials"] >= n_trials
    return counts.reset_index()
