"""Find Harbor trial directories on disk.

Split out of `loader.py` so it carries no third-party imports. `loader` needs
pandas to build a dataframe; discovery only needs pathlib, and `collect` needs
discovery without wanting a plotting stack. Collecting a jobs tree is often
done on the machine that produced it -- a compute node with a bare interpreter
-- so keeping this module import-light is what makes that possible.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


# --- Trial discovery (was discovery.py) ------------------------------------
# Harbor layout: <jobs_root>/<run_timestamp>/<task_id>__<hash>/ containing
# result.json, config.json, agent/ and verifier/. A jobs_root may hold several
# timestamped runs, and several jobs_roots may be pooled -- attempt order is
# recovered downstream by start time, not by directory.


@dataclass(frozen=True)
class TrialPath:
    """Pointer to a single trial's directory plus which run/root it came from."""

    trial_dir: Path
    run_dir: Path
    jobs_root: Path
    run_label: str  # human-friendly label, e.g. "jobs/2026-07-16__02-33-46"


def _is_trial_dir(path: Path) -> bool:
    """One trial: `<task_id>__<hash>` holding the agent and verifier output."""
    if not path.is_dir() or "__" not in path.name:
        return False
    if not (path / "config.json").exists():
        return False
    return (path / "verifier").is_dir() or (path / "agent").is_dir()


def _is_run_dir(path: Path) -> bool:
    """A run: a directory that *contains* trial directories.

    Defined structurally rather than by which files it holds. A trial carries
    the same `config.json` and `result.json` a run does, and a run's timestamp
    name (`2026-01-01__00-00-00`) contains the same `__` a trial name does, so
    neither files nor naming can tell them apart -- only what is nested inside.
    """
    return path.is_dir() and any(_is_trial_dir(c) for c in path.iterdir() if c.is_dir())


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


PHASES = ("environment_setup", "agent_setup", "agent_execution", "verifier")
