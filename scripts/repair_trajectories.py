#!/usr/bin/env python
"""Rebuild `agent/trajectory.json` in place for trials that never got one.

Harbor runs the agent as root inside the container. On an NFS export with
`root_squash` that root maps to `nobody`, so Claude Code's session JSONL lands
owned by `nobody` with mode 0600 -- and Harbor's own conversion hook then
cannot read the file it just wrote. It logs a `PermissionError` at debug level
and returns, leaving a complete, scored trial with no trajectory and no warning.

`mdarena collect --repair` rebuilds trajectories into a *copy*. This script
writes them back into the original tree instead, which is what `harbor regrade`
needs: the judge reads `/logs/agent/trajectory.json` from the seeded trial, and
without it scores against the literal string "[trajectory not found]".

Run `make_readable.sh` first if the session files are still root-squashed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.discovery import find_trial_paths  # noqa: E402


def repair(trial_dir: Path, force: bool = False) -> str:
    agent = trial_dir / "agent"
    out = agent / "trajectory.json"
    if out.is_file() and not force:
        return "present"

    session_root = agent / "sessions" / "projects"
    try:
        if not session_root.is_dir():
            return "no-session"
    except PermissionError:
        return "unreadable-session"

    from harbor.agents.installed.claude_code import ClaudeCode

    try:
        dirs = ClaudeCode._session_dirs(agent)
    except PermissionError:
        return "unreadable-session"
    except Exception:
        return "no-session"
    if len(dirs) != 1:
        return "no-session" if not dirs else "ambiguous-session"

    try:
        inst = ClaudeCode.__new__(ClaudeCode)
        # `_convert_events_to_trajectory` folds in total cost from
        # `logs_dir/claude-code.txt`; a bare `__new__` has no such attribute.
        inst.logs_dir = agent
        trajectory = ClaudeCode._convert_events_to_trajectory(inst, dirs[0])
    except PermissionError:
        return "unreadable-session"
    except Exception as exc:
        print(f"    convert failed for {trial_dir.name}: {exc}", file=sys.stderr)
        return "convert-failed"
    if not trajectory:
        return "convert-failed"

    out.write_text(json.dumps(trajectory.to_json_dict(), indent=2, ensure_ascii=False))
    return "repaired"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--jobs-root", action="append", required=True, type=Path, metavar="DIR")
    p.add_argument("--force", action="store_true", help="Rebuild even where a trajectory already exists.")
    p.add_argument("--dry-run", action="store_true", help="Report what would happen, write nothing.")
    args = p.parse_args(argv)

    tally: dict[str, int] = {}
    for tp in find_trial_paths(args.jobs_root):
        if args.dry_run:
            has = (tp.trial_dir / "agent" / "trajectory.json").is_file()
            status = "present" if has else "would-repair"
        else:
            status = repair(tp.trial_dir, force=args.force)
        tally[status] = tally.get(status, 0) + 1

    for status, n in sorted(tally.items()):
        print(f"  {status:<20} {n}")
    blocked = tally.get("unreadable-session", 0)
    if blocked:
        print(
            f"\n  {blocked} session store(s) exist but cannot be read. Run "
            "scripts/make_readable.sh on the jobs root first.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
