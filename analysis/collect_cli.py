"""Argument parsing for `mdarena collect`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .collect import collect, make_tarball


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mdarena collect",
        description=(
            "Copy only the files the analysis and submission tools read, so a jobs "
            "tree can be moved between machines without transferring the ~99.8% of "
            "it that nothing opens."
        ),
    )
    p.add_argument(
        "--jobs-root",
        action="append",
        required=True,
        type=Path,
        metavar="DIR",
        help="Directory containing timestamped run directories (e.g. .../jobs). Repeat to pool several.",
    )
    p.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        metavar="DIR",
        help="Where to write the collected tree. Its layout mirrors the input, so it is a drop-in --jobs-root.",
    )
    p.add_argument(
        "--no-trajectories",
        action="store_true",
        help=(
            "Skip agent/trajectory.json. Much smaller, but drops step and tool-use "
            "metrics, scan_exec_trajs.py, and a verify_submission.py check."
        ),
    )
    p.add_argument(
        "--no-repair",
        action="store_true",
        help=(
            "Do not rebuild a missing trajectory from the agent's native session "
            "store. Repair uses Harbor's own converter and is on by default."
        ),
    )
    p.add_argument(
        "--tar",
        type=Path,
        metavar="ARCHIVE",
        help="Also write the collected tree to a tar archive (.tar, .tar.gz or .tgz).",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any trial ends up without a trajectory. For scripted transfers.",
    )
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)

    report = collect(
        jobs_roots=args.jobs_root,
        output_dir=args.output_dir,
        with_trajectories=not args.no_trajectories,
        repair=not args.no_repair,
    )

    tally = report.tally()
    print(f"Collected {len(report.trials)} trials -> {args.output_dir}")
    print(f"  bytes written : {report.bytes_copied / 1e6:.1f} MB")
    print(f"  trajectories  : {tally or '-'}")
    print(f"  manifest      : {args.output_dir / 'collect-manifest.json'}")

    # Unreadable is the signature of a root_squash NFS mount: the agent ran as
    # root in the container, so its output is owned by `nobody` and mode 0600.
    # Worth naming explicitly, because the file exists and a plain "missing"
    # would send someone looking for the wrong problem.
    notes = report.repair_notes()
    if notes:
        print(f"  repair        : {notes}")

    blocked = notes.get("unreadable-session", 0)
    if blocked:
        print(
            f"\n  WARNING: {blocked} trial(s) have an agent session transcript that exists\n"
            "  but cannot be read, so their trajectory could not be rebuilt. This is what\n"
            "  a root_squash NFS export looks like: the container wrote them as root,\n"
            "  which maps to `nobody` with mode 0600. Recover with:\n"
            "      sudo chown -R $USER <jobs-root>\n"
            "  then re-run collect. For future sweeps, put jobs_dir on local disk.\n"
            "  The agent's raw stream was kept instead, so nothing is lost in transit.",
            file=sys.stderr,
        )

    if report.unreadable_trials:
        n = len(report.unreadable_trials)
        print(
            f"\n  WARNING: {n} trial(s) had files that exist but could not be read.\n"
            "  This is what a root_squash NFS export looks like: the container wrote\n"
            "  them as root, which maps to `nobody`, mode 0600. Recover with:\n"
            "      sudo chown -R $USER <jobs-root>\n"
            "  or re-run future sweeps with jobs_dir on local disk.",
            file=sys.stderr,
        )

    missing = tally.get("missing", 0)
    if missing:
        print(
            f"\n  WARNING: {missing} trial(s) have no trajectory and nothing to fall back on.\n"
            "  Analysis will still run, but their behavioural metrics will be absent.",
            file=sys.stderr,
        )

    if args.tar:
        size = make_tarball(args.output_dir, args.tar)
        print(f"  archive       : {args.tar} ({size / 1e6:.1f} MB)")

    if args.strict and (missing or report.unreadable_trials or blocked):
        raise SystemExit(1)
