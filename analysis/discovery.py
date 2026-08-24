"""Find Harbor trial directories under one or more `jobs`-style roots.

Layout on disk (as produced by the `harbor` runner):

    <jobs_root>/<run_timestamp>/<task_id>__<hash>/
        config.json
        result.json
        lock.json
        agent/trajectory.json, agent/opencode.txt, agent/setup/...
        verifier/reward.json, verifier/reward-details.json, verifier/test-stdout.txt
        artifacts/...

A `jobs_root` may contain more than one timestamped run (e.g. if a job was
restarted); a caller may also pass several `jobs_root`s (e.g. `jobs` and
`jobs_1`) to pool trials from independent launches of the same experiment.
This module only *discovers paths* -- it never reads or writes anything
outside of them, and never mutates anything under a jobs root.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TrialPath:
    """Pointer to a single trial's directory plus which run/root it came from."""

    trial_dir: Path
    run_dir: Path
    jobs_root: Path
    run_label: str  # human-friendly label, e.g. "jobs/2026-07-16__02-33-46"


def _is_run_dir(path: Path) -> bool:
    """A run dir has a job-level result.json/config.json sitting next to trial dirs."""
    return path.is_dir() and (path / "result.json").exists() and (path / "config.json").exists()


def _is_trial_dir(path: Path) -> bool:
    return path.is_dir() and (path / "config.json").exists() and "__" in path.name


def find_run_dirs(jobs_root: Path) -> list[Path]:
    """Return timestamped run directories directly under a jobs root.

    Falls back to treating `jobs_root` itself as a run dir if it directly
    contains trial directories (no extra timestamp nesting).
    """
    jobs_root = Path(jobs_root)
    if not jobs_root.exists():
        raise FileNotFoundError(f"jobs root does not exist: {jobs_root}")

    run_dirs = sorted(p for p in jobs_root.iterdir() if _is_run_dir(p))
    if run_dirs:
        return run_dirs

    # Maybe jobs_root *is* a run dir already.
    if any(_is_trial_dir(p) for p in jobs_root.iterdir() if p.is_dir()):
        return [jobs_root]

    return []


def find_trial_paths(jobs_roots: list[Path]) -> list[TrialPath]:
    """Discover every trial directory under the given jobs roots.

    Trials from different roots/runs are pooled together; downstream code
    groups them back up by task_id and orders them by start time to recover
    "attempt 1, 2, 3, ..." semantics regardless of which run/root produced them.
    """
    trial_paths: list[TrialPath] = []
    for root in jobs_roots:
        root = Path(root)
        for run_dir in find_run_dirs(root):
            for trial_dir in sorted(run_dir.iterdir()):
                if _is_trial_dir(trial_dir):
                    trial_paths.append(
                        TrialPath(
                            trial_dir=trial_dir,
                            run_dir=run_dir,
                            jobs_root=root,
                            run_label=f"{root.name}/{run_dir.name}",
                        )
                    )
    return trial_paths
