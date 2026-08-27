"""Copy the parts of a jobs tree the tooling actually reads.

A finished sweep is mostly bulk that nothing downstream opens: agent artifacts
and per-trial agent scratch (opencode's SQLite database, Claude's session
store) are together ~99.8% of a jobs directory. On a measured 150-trial sweep
that is 18.7 GB, of which the analysis and submission tools read 46 MB.

That matters when runs are produced on several machines and pooled in one
place for `mdarena analyze`: transferring the whole tree moves gigabytes to
read megabytes.

What is kept, and why
---------------------
`config.json`            `loader._is_trial_dir` refuses a directory without it,
                         so a trial missing this file is invisible to analysis
                         rather than merely incomplete.
`result.json`            Every reward, token count, timing and exception.
`lock.json`              `scripts/verify_submission.py` walks a tree by
                         `rglob("lock.json")`; drop it and submission
                         verification silently finds nothing to check.
`verifier/reward-details.json`   Per-criterion breakdown.
`agent/trajectory.json`  Step and tool-use metrics, `scripts/scan_exec_trajs.py`,
                         and a `verify_submission.py` presence check.

Trajectories that are not there
-------------------------------
`trajectory.json` is written by the agent's post-run hook, and that hook can
fail without failing the trial. The case that prompted this module: Harbor
runs the agent as root inside the container, and on an NFS mount exported with
`root_squash` the Claude Code session JSONL lands owned by `nobody` with mode
0600. The conversion hook then cannot read its own output, logs a
`PermissionError` at debug level, and returns -- leaving a complete, scored
trial with no trajectory and no warning.

So this module never assumes a trajectory is present. For each trial it
records one of:

    present     copied as found
    repaired    absent, but rebuilt here from the agent's native session
    raw-only    absent and unrepairable; the agent's raw stream was kept
                instead, so the behavioural record survives the transfer
    missing     absent, with nothing to fall back on

and writes the tally to a manifest. Nothing is dropped quietly: a sweep that
arrives without trajectories should be visible at the point of transfer, not
discovered later when a report has a suspiciously short task count.
"""

from __future__ import annotations

import json
import shutil
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .discovery import find_run_dirs, find_trial_paths

# Relative to a trial directory. Order is copy order, not importance.
KEEP = (
    "config.json",
    "result.json",
    "lock.json",
    "verifier/reward-details.json",
    "agent/trajectory.json",
)

# Kept only when `agent/trajectory.json` is absent: the agent's own stdout
# stream, which carries the same behavioural content in a native format.
# Small enough to be an unconditional fallback -- 0.25-0.59 MB per trial
# measured across Claude Code and opencode sweeps.
RAW_STREAMS = ("agent/claude-code.txt", "agent/opencode.txt")

TRAJECTORY = "agent/trajectory.json"


@dataclass
class TrialReport:
    """What happened to one trial."""

    trial: str
    copied: list[str] = field(default_factory=list)
    absent: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    trajectory: str = "missing"  # present | repaired | raw-only | missing | skipped
    repair_note: str = ""  # why repair did not produce a trajectory


@dataclass
class CollectReport:
    """What happened to the whole collection."""

    trials: list[TrialReport] = field(default_factory=list)
    bytes_copied: int = 0

    def tally(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for t in self.trials:
            out[t.trajectory] = out.get(t.trajectory, 0) + 1
        return out

    @property
    def unreadable_trials(self) -> list[TrialReport]:
        return [t for t in self.trials if t.unreadable]

    def repair_notes(self) -> dict[str, int]:
        """Why repair failed, tallied. Empty when nothing needed repairing."""
        out: dict[str, int] = {}
        for t in self.trials:
            if t.repair_note:
                out[t.repair_note] = out.get(t.repair_note, 0) + 1
        return out


def _copy(src: Path, dst: Path) -> int | None:
    """Copy one file. Returns bytes copied, None if absent, -1 if unreadable.

    Unreadable is kept distinct from absent throughout: on a root_squash mount
    they are the difference between "this trial never produced the file" and
    "this file exists and you cannot read it", which have different fixes.
    """
    if not src.is_file():
        return None
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return dst.stat().st_size
    except PermissionError:
        return -1


def _root_labels(roots: list[Path]) -> dict[Path, str]:
    """Give each jobs root a directory name that is unique within this collection.

    Every sweep's jobs root tends to be called `jobs`, because that is Harbor's
    default and the layout puts the model in the *parent* directories
    (`Gemini/3.7-flash/jobs`, `Claude/Opus-5/jobs`). Keying the output on the
    root's own name therefore merges every model into one directory: trials
    survive only if their run timestamps happen not to collide, and the result
    silently pools two models into what analysis reads as a single run.

    So walk up the path until the labels are distinct, and only then fall back
    to a numeric suffix.
    """
    resolved = [Path(r).resolve() for r in roots]
    for depth in range(1, 6):
        labels = {r: "__".join(r.parts[-depth:]).strip("/").replace("/", "__") for r in resolved}
        if len(set(labels.values())) == len(resolved):
            return labels
    return {r: f"{r.name}__{i}" for i, r in enumerate(resolved)}


def _repair_trajectory(trial_dir: Path, dst_dir: Path) -> str:
    """Rebuild `agent/trajectory.json` from the agent's native session store.

    Uses Harbor's own converter rather than a second implementation, so a
    repaired trajectory is byte-comparable with one Harbor wrote itself. Harbor
    is not a dependency of this package -- it is the thing that produced the
    runs, not something analysis needs -- so the import is local and a missing
    or restructured Harbor simply means no repair, never a crash.

    Returns why it could or could not repair, rather than a bare bool. The
    distinction is the whole point: `unreadable-session` means the transcript
    is sitting right there and the fix is a `chown`, while `no-session` means
    there is nothing to recover and the fix is re-running the trial. Collapsing
    both to False is how the original bug stayed invisible for 300 trials.
    """
    # Look for a session store before reaching for Harbor. Only Claude Code
    # keeps one; opencode writes its whole transcript to `agent/opencode.txt`
    # and has nothing to rebuild from. Importing first meant every opencode
    # trial was reported as `no-harbor`, which reads as "install Harbor and
    # this is fixable" when the truth is there was never anything to repair.
    agent_dir = trial_dir / "agent"
    session_root = agent_dir / "sessions" / "projects"
    try:
        if not session_root.is_dir():
            return "no-session"
    except PermissionError:
        return "unreadable-session"

    try:
        from harbor.agents.installed.claude_code import ClaudeCode
    except Exception:
        return "no-harbor"

    try:
        session_dirs = ClaudeCode._session_dirs(agent_dir)
    except PermissionError:
        return "unreadable-session"
    except Exception:
        return "no-session"
    if len(session_dirs) != 1:
        # Zero means no session store; more than one means Harbor itself
        # cannot say which is the primary transcript, and guessing here would
        # be worse than leaving the trajectory absent.
        return "no-session" if not session_dirs else "ambiguous-session"

    try:
        instance = ClaudeCode.__new__(ClaudeCode)
        # `_convert_events_to_trajectory` reaches for `self.logs_dir` to fold the
        # run's total cost in from `claude-code.txt`. A bare `__new__` has no
        # such attribute, so without this every repair died in an AttributeError
        # and was reported as `convert-failed` -- indistinguishable from a
        # genuinely unconvertible session.
        instance.logs_dir = agent_dir
        trajectory = ClaudeCode._convert_events_to_trajectory(instance, session_dirs[0])
    except PermissionError:
        return "unreadable-session"
    except Exception:
        return "convert-failed"
    if not trajectory:
        return "convert-failed"

    out = dst_dir / TRAJECTORY
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(trajectory.to_json_dict(), handle, indent=2, ensure_ascii=False)
    return "repaired"


def collect(
    jobs_roots: Iterable[Path],
    output_dir: Path,
    with_trajectories: bool = True,
    repair: bool = True,
) -> CollectReport:
    """Copy the keep-set of every trial under `jobs_roots` into `output_dir`.

    The output mirrors the input layout (`<jobs_root_name>/<run>/<trial>/...`)
    so the result is a drop-in `--jobs-root` for `mdarena analyze`.
    """
    output_dir = Path(output_dir)
    report = CollectReport()

    roots = [Path(r) for r in jobs_roots]
    labels = _root_labels(roots)
    trial_paths = find_trial_paths(roots)

    for tp in trial_paths:
        rel = Path(labels[Path(tp.jobs_root).resolve()]) / tp.run_dir.name / tp.trial_dir.name
        dst_dir = output_dir / rel
        tr = TrialReport(trial=str(rel))

        for name in KEEP:
            if name == TRAJECTORY and not with_trajectories:
                continue
            size = _copy(tp.trial_dir / name, dst_dir / name)
            if size is None:
                tr.absent.append(name)
            elif size < 0:
                tr.unreadable.append(name)
            else:
                tr.copied.append(name)
                report.bytes_copied += size

        if not with_trajectories:
            tr.trajectory = "skipped"
        elif TRAJECTORY in tr.copied:
            tr.trajectory = "present"
        else:
            outcome = _repair_trajectory(tp.trial_dir, dst_dir) if repair else "not-attempted"
            if outcome == "repaired":
                tr.trajectory = "repaired"
                report.bytes_copied += (dst_dir / TRAJECTORY).stat().st_size
            else:
                tr.repair_note = outcome
                for raw in RAW_STREAMS:
                    size = _copy(tp.trial_dir / raw, dst_dir / raw)
                    if size and size > 0:
                        tr.trajectory = "raw-only"
                        tr.copied.append(raw)
                        report.bytes_copied += size
                        break

        report.trials.append(tr)

    _write_manifest(output_dir, roots, report, with_trajectories)
    return report


def _write_manifest(output_dir: Path, roots: list[Path], report: CollectReport, with_trajectories: bool) -> None:
    """Record what was collected, so the receiving end can assert completeness.

    `analysis/README.md` warns that omitting a jobs directory "fails silently
    as a short task count". The same is true of a transfer that drops files:
    this manifest is what turns that into something checkable.
    """
    manifest = {
        "sources": [str(Path(r).resolve()) for r in roots],
        "n_trials": len(report.trials),
        "bytes": report.bytes_copied,
        "with_trajectories": with_trajectories,
        "keep": list(KEEP),
        "trajectory_tally": report.tally(),
        "repair_notes": report.repair_notes(),
        "trials": [
            {
                "trial": t.trial,
                "trajectory": t.trajectory,
                "repair_note": t.repair_note,
                "copied": t.copied,
                "absent": t.absent,
                "unreadable": t.unreadable,
            }
            for t in report.trials
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    with open(output_dir / "collect-manifest.json", "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)


def make_tarball(output_dir: Path, archive: Path) -> int:
    """Tar the collected tree. Thousands of small files transfer far better as one."""
    archive = Path(archive)
    archive.parent.mkdir(parents=True, exist_ok=True)
    mode = "w:gz" if archive.suffix in (".gz", ".tgz") else "w"
    with tarfile.open(archive, mode) as tar:
        tar.add(output_dir, arcname=Path(output_dir).name)
    return archive.stat().st_size


__all__ = ["KEEP", "collect", "make_tarball", "CollectReport", "TrialReport", "find_run_dirs"]
