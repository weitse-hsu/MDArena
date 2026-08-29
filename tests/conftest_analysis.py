"""Builders for a synthetic Harbor jobs tree, shared by the analysis tests.

Reading a real 127-trial sweep into a test makes assertions unfalsifiable --
you end up asserting whatever the current data happens to say. These build the
smallest tree that exercises a code path, with the scores written by hand so
the expected answer can be computed on paper.
"""

from __future__ import annotations

import json
from pathlib import Path


def write_trial(
    run_dir: Path,
    task_id: str,
    suffix: str,
    started_at: str,
    correctness: float | None = 1.0,
    process: float | None = 1.0,
    status: str = "completed",
    cost_usd: float | None = 1.0,
    wall_time_sec: float = 60.0,
    task_name: str | None = None,
    exception_type: str | None = None,
) -> Path:
    """One trial directory, with only the fields the loader actually reads."""
    d = run_dir / f"{task_id}__{suffix}"
    (d / "verifier").mkdir(parents=True, exist_ok=True)
    (d / "config.json").write_text("{}")

    finished = started_at.replace("T0", "T1") if "T0" in started_at else started_at
    result = {
        "task_name": task_name if task_name is not None else f"mdarena/{task_id}",
        "task_id": {"path": f"/somewhere/tasks/{task_id}"},
        "trial_name": d.name,
        "started_at": started_at,
        "finished_at": finished,
        "agent_info": {
            "name": "test-agent",
            "version": "1.0",
            "model_info": {"name": "test-model", "provider": "test"},
        },
        "agent_execution": {"started_at": started_at, "finished_at": finished},
        "agent_result": {"n_input_tokens": 100, "n_cache_tokens": 0, "n_output_tokens": 10, "cost_usd": cost_usd},
        "verifier_result": {"rewards": {}},
    }
    if correctness is not None:
        result["verifier_result"]["rewards"] = {"correctness": correctness, "process": process}
    if exception_type:
        result["exception_info"] = {"exception_type": exception_type, "exception_message": "boom"}
        (d / "exception.txt").write_text(f"{exception_type}: boom")
    (d / "result.json").write_text(json.dumps(result))

    if correctness is not None:
        (d / "verifier" / "reward.json").write_text(json.dumps({"correctness": correctness, "process": process}))
        (d / "verifier" / "reward-details.json").write_text(
            json.dumps(
                {
                    "correctness": {
                        "score": correctness,
                        "criteria": [{"name": "file_exists:outputs/x", "value": correctness >= 1.0, "weight": 1.0}],
                    },
                    "process": {
                        "score": process,
                        "criteria": [
                            {"name": "did the agent do the thing?", "value": (process or 0) >= 1.0, "weight": 1.0}
                        ],
                    },
                }
            )
        )
    return d


def write_run(root: Path, name: str, trials: list[dict]) -> Path:
    """A timestamped run directory holding several trials."""
    run = root / name
    run.mkdir(parents=True, exist_ok=True)
    (run / "config.json").write_text("{}")
    (run / "result.json").write_text("{}")
    for t in trials:
        write_trial(run, **t)
    return run


def write_task_tree(root: Path, tasks: dict[str, dict]) -> Path:
    """A tasks/ directory with just the [metadata] the analysis reads."""
    for task_id, meta in tasks.items():
        d = root / task_id
        d.mkdir(parents=True, exist_ok=True)
        lines = ["[task]", f'name = "{task_id}"', "", "[metadata]", f'task_id = "{task_id}"']
        for key, value in meta.items():
            lines.append(f'{key} = "{value}"')
        (d / "task.toml").write_text("\n".join(lines) + "\n")
    return root


def write_trajectory(
    trial_dir: Path,
    steps: list[dict],
    total_steps: int | None = None,
    total_cost_usd: float | None = None,
) -> Path:
    """An ATIF-shaped `agent/trajectory.json` for one trial."""
    (trial_dir / "agent").mkdir(parents=True, exist_ok=True)
    doc = {"schema_version": "ATIF-v1.7", "steps": steps}
    final_metrics: dict = {}
    if total_steps is not None:
        final_metrics["total_steps"] = total_steps
    if total_cost_usd is not None:
        final_metrics["total_cost_usd"] = total_cost_usd
    if final_metrics:
        doc["final_metrics"] = final_metrics
    path = trial_dir / "agent" / "trajectory.json"
    path.write_text(json.dumps(doc))
    return path


def step(tools: list[str] | None = None, reasoning: str | None = None, observation: str | None = None) -> dict:
    """One trajectory step, with only the fields the summariser reads."""
    out: dict = {}
    if tools:
        out["tool_calls"] = [{"function_name": t} for t in tools]
    if reasoning:
        out["reasoning_content"] = reasoning
    if observation is not None:
        out["observation"] = observation
    return out
