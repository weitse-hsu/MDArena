"""`mdarena` console entry point.

A subcommand layer over the analysis CLI. It exists so the command can be run
from anywhere -- `python -m analysis.cli` only works from the directory above
the package, which is a real footgun: run it one level in and Python reports
"No module named 'analysis'", which says nothing about the cause.

Subcommands rather than a bare `mdarena-analyze` because the repository
already carries a dozen task-authoring scripts that would fit the same shell
later (`mdarena validate`, `mdarena canaries`); this leaves room without
committing to moving any of them now.
"""

from __future__ import annotations

import sys

from . import cli

COMMANDS = {"analyze": cli.main}

USAGE = """usage: mdarena <command> [options]

commands:
  analyze    Turn one or more Harbor eval runs into tables, figures and a report

Run `mdarena analyze --help` for its options.
"""


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE, end="")
        return
    command, rest = argv[0], argv[1:]
    if command not in COMMANDS:
        raise SystemExit(f"mdarena: unknown command {command!r}\n\n{USAGE}")
    COMMANDS[command](rest)


if __name__ == "__main__":
    main()
