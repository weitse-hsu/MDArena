#!/usr/bin/env python3
"""Merge `harbor trial regrade` results back into the trials they regraded.

A regrade writes a *new* trial directory, and that directory is wrong for
analysis in two ways. Its `result.json` records the regrade task copy as its
task path, so `mdarena analyze` - which keys tasks on that path's basename -
files a per-trial copy from scripts/make_regrade_trials.sh under a task named
after the trial. And it records the regrade's own start time with no agent
timings, so the trial sorts as the last attempt of its task and reports the
verifier's few minutes as its wall time. Left next to the original it is also
counted twice.

This copies only the new grade into the original trial instead: the regrade's
`verifier/` directory replaces the original's, and `verifier_result` in the
original `result.json` is replaced with the regrade's. Timings are left as
recorded, so the trial's phases still add up; the regrade's own verifier
timings go into `regraded.json`. A verifier-side exception (no reward file, verifier timeout, ...) is
cleared, since the regrade superseded it; any other exception is left alone.
Everything the agent did - name, task, start time, timings, tokens - stays as
recorded. What the merge replaces - the old `verifier/`, `result.json` and
any `exception.txt` - is moved to the backup directory first, and a
`regraded.json` beside the trial's `result.json` records where the grade came
from and the rewards before and after.

A regrade that itself failed (an exception, or no rewards) is reported and
skipped. Write regrades outside the jobs tree being analysed, or move them out
after merging, or `mdarena analyze` will still find them.

usage: apply_regrades.py <regrade-dir> --backup <dir> [--dry-run]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys

# Exceptions raised by verification, which a successful regrade replaces. An
# agent-side exception (AgentTimeoutError, ...) describes the run itself and
# is kept.
VERIFIER_EXCEPTIONS = {
    "RewardFileNotFoundError",
    "RewardFileEmptyError",
    "VerifierTimeoutError",
    "VerifierOutputParseError",
    "DownloadVerifierDirError",
    "AddTestsDirError",
}


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _source_of(regraded: Path) -> Path | None:
    config = _read_json(regraded / "config.json") or {}
    source = config.get("source_trial") or {}
    if source.get("action") != "regrade" or not source.get("path"):
        return None
    return Path(source["path"])


def apply_one(regraded: Path, backup_root: Path, *, dry_run: bool = False) -> str:
    """Merge one regraded trial into its source. Returns a one-line status."""
    source = _source_of(regraded)
    if source is None:
        return f"skip      {regraded.name}: not a regrade (no source_trial in config.json)"
    new = _read_json(regraded / "result.json")
    if new is None:
        return f"skip      {regraded.name}: no result.json (still running?)"
    if new.get("exception_info"):
        kind = new["exception_info"].get("exception_type")
        return f"failed    {regraded.name}: the regrade raised {kind}; nothing merged"
    rewards = (new.get("verifier_result") or {}).get("rewards")
    if not rewards:
        return f"failed    {regraded.name}: the regrade recorded no rewards; nothing merged"
    old = _read_json(source / "result.json")
    if old is None:
        return f"error     {regraded.name}: source trial {source} has no readable result.json"
    marker = _read_json(source / "regraded.json")
    if marker and marker.get("regrade_trial") == str(regraded):
        return f"done      {source.name}: already merged from {regraded.name}"

    before = (old.get("verifier_result") or {}).get("rewards")
    exception = old.get("exception_info") or {}
    clears = exception.get("exception_type") in VERIFIER_EXCEPTIONS
    change = f"{source.name}: {before} -> {rewards}"
    if clears:
        change += f" (cleared {exception['exception_type']})"
    if dry_run:
        return f"would merge {change}"

    backup = backup_root / source.parent.name / source.name
    if backup.exists():
        return f"error     {source.name}: backup {backup} already exists; nothing merged"
    backup.mkdir(parents=True)
    shutil.copy2(source / "result.json", backup / "result.json")
    # Move the old verifier/ aside rather than deleting it. On NFS with
    # root_squash the verifier wrote files as `nobody`, which the host user
    # cannot delete from a directory it does not own - but the verifier/
    # directory itself is the user's, and a rename moves it whole without
    # touching what is inside. The backup must be on the same filesystem.
    try:
        os.rename(source / "verifier", backup / "verifier")
    except OSError as exc:
        return f"error     {source.name}: could not move verifier/ to the backup ({exc}); nothing merged"
    shutil.copytree(regraded / "verifier", source / "verifier", symlinks=True)
    old["verifier_result"] = new.get("verifier_result")
    if clears:
        old["exception_info"] = None
        if (source / "exception.txt").exists():
            os.rename(source / "exception.txt", backup / "exception.txt")
    (source / "result.json").write_text(json.dumps(old, indent=4) + "\n")
    (source / "regraded.json").write_text(
        json.dumps(
            {
                "regrade_trial": str(regraded),
                "regrade_task": ((new.get("task_id") or {}).get("path")),
                "merged_at": datetime.now(timezone.utc).isoformat(),
                "rewards_before": before,
                "rewards_after": rewards,
                "regrade_verifier_timing": new.get("verifier"),
                "cleared_exception": exception.get("exception_type") if clears else None,
                "backup": str(backup),
            },
            indent=4,
        )
        + "\n"
    )
    return f"merged    {change}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "regrade_dir", type=Path, help="directory holding the regraded trials (harbor trial regrade -o)"
    )
    parser.add_argument(
        "--backup", type=Path, required=True, help="where the replaced files go; must be on the same filesystem"
    )
    parser.add_argument("--dry-run", action="store_true", help="report what would change without writing anything")
    args = parser.parse_args(argv)

    trials = sorted(p for p in args.regrade_dir.iterdir() if (p / "config.json").is_file())
    if not trials:
        print(f"no trial directories in {args.regrade_dir}", file=sys.stderr)
        return 1
    statuses = [apply_one(t, args.backup, dry_run=args.dry_run) for t in trials]
    for line in statuses:
        print(line)
    kinds = ("merged", "would merge", "done", "skip", "failed", "error")
    counts = {kind: sum(s.startswith(kind) for s in statuses) for kind in kinds}
    print("\n" + ", ".join(f"{n} {kind}" for kind, n in counts.items() if n))
    return 1 if counts["failed"] or counts["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
