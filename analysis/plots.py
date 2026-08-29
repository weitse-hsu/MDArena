"""Matplotlib figure generation for the MDArena analysis report.

All figures are saved as PNG (paper/light surface) into `output_dir`. Nothing
here reads or writes anything under `jobs/` or `MDArena/`.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .task_meta import DIFFICULTY_ORDER  # noqa: E402

# --- Colour constants (was palette.py) -------------------------------------
# From the repo's dataviz reference palette: 8 categorical hues validated for
# colorblind-safe adjacent contrast, a blue sequential ramp for ordinal data,
# and a fixed status set. Light/paper surface only.

# Categorical, in fixed validated order -- always slice from the front, never reorder.
CATEGORICAL = [
    "#2a78d6",  # 1 blue
    "#008300",  # 2 green
    "#e87ba4",  # 3 magenta
    "#eda100",  # 4 yellow
    "#1baf7a",  # 5 aqua
    "#eb6834",  # 6 orange
    "#4a3aa7",  # 7 violet
    "#e34948",  # 8 red
]

# Blue sequential ramp, light -> dark (for ordinal data like difficulty, or magnitude).
SEQUENTIAL_BLUE = ["#cde2fb", "#9ec5f4", "#5598e7", "#2a78d6", "#1c5cab", "#0d366b"]

STATUS = {
    "good": "#0ca30c",
    "warning": "#fab219",
    "serious": "#ec835a",
    "critical": "#d03b3b",
}

# Chart chrome (light surface only -- these figures are for a written report/paper).
SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
BASELINE = "#c3c2b7"

DIFFICULTY_COLORS = dict(zip(DIFFICULTY_ORDER, [SEQUENTIAL_BLUE[1], SEQUENTIAL_BLUE[3], SEQUENTIAL_BLUE[5]]))


def categorical_colors(labels: list[str]) -> dict[str, str]:
    """Map labels to categorical colors, cycling with 'Other' fold-in past 8."""
    colors: dict[str, str] = {}
    for i, label in enumerate(labels):
        colors[label] = CATEGORICAL[i] if i < len(CATEGORICAL) else INK_MUTED
    return colors


# --- Figures ---------------------------------------------------------------

plt.rcParams.update(
    {
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "text.color": INK_PRIMARY,
        "axes.labelcolor": INK_PRIMARY,
        "axes.edgecolor": BASELINE,
        "xtick.color": INK_SECONDARY,
        "ytick.color": INK_SECONDARY,
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
    }
)


def _clean_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(BASELINE)
    ax.spines["bottom"].set_color(BASELINE)
    ax.grid(axis="x", color=GRIDLINE, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)


def _save(fig, output_dir: Path, filename: str) -> Path:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    fig.tight_layout()
    fig.savefig(path, dpi=600)
    plt.close(fig)
    return path


def plot_group_summary(group_df: pd.DataFrame, group_col: str, output_dir: Path, filename: str, title: str) -> Path:
    """Grouped horizontal bars: mean correctness (adj) and mean process (adj) per
    category/difficulty, sorted ascending by correctness.
    """
    d = group_df.sort_values("mean_correctness_adj").reset_index(drop=True)
    labels = [f"{v} (n={n})" for v, n in zip(d[group_col].astype(str), d["n_tasks"])]
    y = np.arange(len(labels))
    height = 0.36

    fig, ax = plt.subplots(figsize=(9, max(3, 0.5 * len(labels) + 1)))
    ax.barh(y + height / 2, d["mean_correctness_adj"], height=height, color=CATEGORICAL[0], label="Correctness")
    ax.barh(y - height / 2, d["mean_process_adj"], height=height, color=CATEGORICAL[4], label="Process")
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("Mean reward (reliability-adjusted, errors = 0)")
    ax.set_title(title)
    for yi, row in zip(y, d.itertuples()):
        ax.text(
            row.mean_correctness_adj + 0.015,
            yi + height / 2,
            f"{row.mean_correctness_adj:.2f}",
            va="center",
            fontsize=8,
            color=INK_SECONDARY,
        )
        ax.text(
            row.mean_process_adj + 0.015,
            yi - height / 2,
            f"{row.mean_process_adj:.2f}",
            va="center",
            fontsize=8,
            color=INK_SECONDARY,
        )
    _clean_axes(ax)
    ax.legend(loc="lower right", frameon=False)
    return _save(fig, output_dir, filename)


def plot_task_level(task_summary: pd.DataFrame, output_dir: Path, filename: str = "task_scores.png") -> Path:
    """One horizontal bar per task (correctness, adjusted), colored by difficulty
    (ordinal -> sequential blue ramp), sorted ascending (hardest for the agent
    at the top of interest, i.e. lowest score first).
    """
    d = task_summary.sort_values("mean_correctness_adj").reset_index(drop=True)
    y = np.arange(len(d))
    colors = [DIFFICULTY_COLORS.get(str(x).lower(), INK_MUTED) for x in d.get("difficulty", [])]

    fig, ax = plt.subplots(figsize=(9, max(6, 0.28 * len(d) + 1)))
    ax.barh(y, d["mean_correctness_adj"], color=colors, zorder=3)
    # error trials marker
    has_err = d["n_error"] > 0
    ax.scatter(
        d.loc[has_err, "mean_correctness_adj"] + 0.02,
        y[has_err.values],
        marker="x",
        color=STATUS["critical"],
        s=25,
        zorder=4,
        label="task had >=1 errored trial",
    )
    ax.set_yticks(y)
    ax.set_yticklabels(d["task_id"], fontsize=7.5)
    ax.set_xlim(0, 1.15)
    ax.set_xlabel("Mean correctness (reliability-adjusted)")
    ax.set_title("Per-task correctness, colored by difficulty")
    _clean_axes(ax)

    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in DIFFICULTY_COLORS.values()]
    ax.legend(
        handles + [ax.collections[-1]],
        list(DIFFICULTY_COLORS.keys()) + ["task had >=1 errored trial"],
        loc="lower right",
        frameon=False,
        fontsize=8,
    )
    return _save(fig, output_dir, filename)


def plot_consistency(
    task_summary: pd.DataFrame, n_trials: int, output_dir: Path, filename: str = "consistency.png"
) -> Path:
    """How many tasks had 0, some, or all trials pass -- using the status palette
    (critical=all fail, warning=mixed, good=all pass).
    """
    d = task_summary.copy()
    d["n_pass_trials"] = (d["strict_pass_at_1"].fillna(0) * d["n_trials"]).round().astype(int)

    def _bucket(row) -> str:
        if row["n_completed"] == 0:
            return "no completed trials"
        if row["n_pass_trials"] == 0:
            return "all trials failed"
        if row["n_pass_trials"] == row["n_completed"]:
            return "all trials passed"
        return "mixed (inconsistent)"

    d["bucket"] = d.apply(_bucket, axis=1)
    order = ["all trials passed", "mixed (inconsistent)", "all trials failed", "no completed trials"]
    counts = d["bucket"].value_counts().reindex(order, fill_value=0)
    colors = [STATUS["good"], STATUS["warning"], STATUS["critical"], INK_MUTED]

    fig, ax = plt.subplots(figsize=(6.5, 4))
    bars = ax.bar(range(len(order)), counts.values, color=colors, zorder=3)
    ax.set_xticks(range(len(order)))
    ax.set_xticklabels([o.replace(" (inconsistent)", "\n(inconsistent)") for o in order], fontsize=8.5)
    ax.set_ylabel("Number of tasks")
    ax.set_title(f"Agreement across {n_trials} trials per task (n={len(d)} tasks)")
    for b, v in zip(bars, counts.values):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.3, str(int(v)), ha="center", fontsize=9)
    ax.grid(axis="y", color=GRIDLINE, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    return _save(fig, output_dir, filename)


def plot_reliability(reliability_df: pd.DataFrame, output_dir: Path, filename: str = "reliability.png") -> Path:
    if reliability_df.empty:
        return None
    d = reliability_df.sort_values("n")
    colors = categorical_colors(d["exception_type"].tolist())

    fig, ax = plt.subplots(figsize=(7, max(2.5, 0.5 * len(d) + 1)))
    ax.barh(d["exception_type"], d["n"], color=[colors[t] for t in d["exception_type"]], zorder=3)
    ax.set_xlabel("Number of errored trials")
    ax.set_title("Errored-trial breakdown by exception type")
    _clean_axes(ax)
    for i, (n, share) in enumerate(zip(d["n"], d["share_of_all_trials"])):
        ax.text(n + 0.1, i, f"{n} ({share:.0%} of all trials)", va="center", fontsize=8, color=INK_SECONDARY)
    return _save(fig, output_dir, filename)


def plot_correctness_vs_process(
    df: pd.DataFrame, output_dir: Path, filename: str = "correctness_vs_process.png"
) -> Path:
    completed = df[df["status"] == "completed"].dropna(subset=["correctness", "process"])
    if completed.empty:
        return None
    fig, ax = plt.subplots(figsize=(6, 6))
    rng = np.random.default_rng(0)
    jitter = lambda s: s + rng.uniform(-0.012, 0.012, size=len(s))  # noqa: E731
    ax.scatter(
        jitter(completed["correctness"]),
        jitter(completed["process"]),
        s=32,
        color=CATEGORICAL[0],
        alpha=0.55,
        edgecolor="white",
        linewidth=0.4,
    )
    ax.plot([0, 1], [0, 1], color=INK_MUTED, linewidth=1, linestyle="--", zorder=1)
    ax.set_xlim(-0.05, 1.05)
    ax.set_ylim(-0.05, 1.05)
    ax.set_xlabel("Correctness (programmatic checks)")
    ax.set_ylabel("Process (LLM-judge rubric)")
    ax.set_title("Correctness vs. process, per completed trial")
    corr = completed["correctness"].corr(completed["process"])
    ax.text(0.03, 0.97, f"Pearson r = {corr:.2f}", transform=ax.transAxes, va="top", fontsize=9, color=INK_SECONDARY)
    _clean_axes(ax)
    ax.grid(axis="y", color=GRIDLINE, linewidth=0.8, zorder=0)
    return _save(fig, output_dir, filename)


def plot_cost_and_tokens(df: pd.DataFrame, output_dir: Path, filename: str = "cost_efficiency.png") -> Path:
    d = df.dropna(subset=["cost_usd"]).copy()
    if d.empty:
        return None
    d["outcome"] = np.where(
        d["status"] == "error",
        "error",
        np.where(d["correctness"].fillna(0) >= 0.999, "pass", "fail"),
    )
    color_map = {"pass": STATUS["good"], "fail": STATUS["serious"], "error": STATUS["critical"]}

    fig, ax = plt.subplots(figsize=(7, 6))
    for outcome, sub in d.groupby("outcome"):
        ax.scatter(
            sub["wall_time_sec"] / 60.0,
            sub["cost_usd"],
            s=28,
            alpha=0.65,
            color=color_map[outcome],
            edgecolor="white",
            linewidth=0.4,
            label=outcome,
        )
    ax.set_xlabel("Wall time (minutes)")
    ax.set_ylabel("Cost (USD)")
    ax.set_title("Per-trial cost vs. wall time, by outcome")
    _clean_axes(ax)
    ax.legend(frameon=False, loc="upper left")
    return _save(fig, output_dir, filename)


def plot_criteria_breakdown(
    criteria_summary: pd.DataFrame, output_dir: Path, filename: str = "criteria_breakdown.png"
) -> Path:
    if criteria_summary.empty:
        return None
    d = criteria_summary.sort_values("pass_rate")
    labels = [f"[{k}] {t}" for k, t in zip(d["reward_kind"], d["check_type"])]
    colors = [CATEGORICAL[0] if k == "correctness" else CATEGORICAL[4] for k in d["reward_kind"]]

    fig, ax = plt.subplots(figsize=(9, max(3, 0.4 * len(d) + 1)))
    ax.barh(labels, d["pass_rate"], color=colors, zorder=3)
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("Pass rate across all completed trials")
    ax.set_title("Which built-in check kind fails most?\n(blue=correctness, yellow=process)", fontsize=11)
    _clean_axes(ax)
    for i, (rate, n) in enumerate(zip(d["pass_rate"], d["n"])):
        ax.text(rate + 0.015, i, f"{rate:.0%} (n={n})", va="center", fontsize=7.5, color=INK_SECONDARY)
    return _save(fig, output_dir, filename)


def plot_tool_usage(tool_totals: pd.Series, output_dir: Path, filename: str = "tool_usage.png") -> Path:
    if tool_totals.empty:
        return None
    d = tool_totals.sort_values()
    colors = categorical_colors(list(tool_totals.index))
    fig, ax = plt.subplots(figsize=(6.5, max(3, 0.4 * len(d) + 1)))
    ax.barh(d.index, d.values, color=[colors[i] for i in d.index], zorder=3)
    ax.set_xlabel("Total tool calls across all trials")
    ax.set_title("Tool usage")
    _clean_axes(ax)
    for i, v in enumerate(d.values):
        ax.text(v + max(d.values) * 0.01, i, str(int(v)), va="center", fontsize=8, color=INK_SECONDARY)
    return _save(fig, output_dir, filename)


def plot_steps_vs_score(
    traj_df: pd.DataFrame, df: pd.DataFrame, output_dir: Path, filename: str = "steps_vs_score.png"
) -> Path:
    if traj_df.empty:
        return None
    merged = df.merge(traj_df[["trial_name", "n_steps"]], on="trial_name", how="inner")
    merged = merged.dropna(subset=["n_steps"])
    merged["correctness_adj"] = merged["correctness"].where(merged["status"] != "error", 0.0)
    if merged.empty:
        return None

    fig, ax = plt.subplots(figsize=(7, 5.5))
    ax.scatter(
        merged["n_steps"],
        merged["correctness_adj"],
        s=28,
        alpha=0.6,
        color=CATEGORICAL[6],
        edgecolor="white",
        linewidth=0.4,
    )
    ax.set_xlabel("Number of agent steps")
    ax.set_ylabel("Correctness (reliability-adjusted)")
    ax.set_title("Agent effort (step count) vs. outcome")
    ax.set_ylim(-0.05, 1.1)
    _clean_axes(ax)
    ax.grid(axis="y", color=GRIDLINE, linewidth=0.8, zorder=0)
    return _save(fig, output_dir, filename)


def plot_model_comparison(headline: pd.DataFrame, output_dir: Path, filename: str = "model_comparison.png") -> Path:
    """Grouped bars of the three headline rates, with the strict pass@1 CI.

    Only strict pass@1 carries an error bar: it is the metric the comparison
    turns on, and drawing intervals on all three would imply the other two had
    been given the same paired treatment, which they have not.
    """
    metrics = [
        ("strict_pass_at_1", "Strict pass@1"),
        ("mean_correctness_adj", "Correctness"),
        ("mean_process_adj", "Process"),
    ]
    models = headline["model"].tolist()
    n_m, n_g = len(models), len(metrics)
    fig, ax = plt.subplots(figsize=(max(6.5, 1.6 * n_m * n_g / 2), 4.2))
    width = 0.8 / n_m
    x = np.arange(n_g)
    colors = CATEGORICAL

    for i, model in enumerate(models):
        row = headline[headline["model"] == model].iloc[0]
        vals = [row[k] for k, _ in metrics]
        offset = (i - (n_m - 1) / 2) * width
        err = None
        if pd.notna(row.get("strict_ci_low")):
            lo = row["strict_pass_at_1"] - row["strict_ci_low"]
            hi = row["strict_ci_high"] - row["strict_pass_at_1"]
            err = [[lo, 0, 0], [hi, 0, 0]]
        ax.bar(
            x + offset,
            vals,
            width,
            label=model,
            color=colors[i % len(colors)],
            yerr=err,
            capsize=3,
            error_kw={"ecolor": INK_SECONDARY, "lw": 1},
        )
        for xi, v in zip(x + offset, vals):
            ax.text(xi, v + 0.02, f"{v:.0%}", ha="center", va="bottom", fontsize=7, color=INK_SECONDARY)

    ax.set_xticks(x)
    ax.set_xticklabels([lab for _, lab in metrics])
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("Rate (errors counted as 0)")
    ax.set_title("Headline rates by model")
    ax.legend(frameon=False, fontsize=8)
    ax.grid(axis="y", color=GRIDLINE, lw=0.6)
    ax.set_axisbelow(True)
    return _save(fig, output_dir, filename)
