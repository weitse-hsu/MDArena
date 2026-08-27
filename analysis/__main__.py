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

import importlib
import sys

# Imported lazily inside main(): `analyze` pulls in pandas/matplotlib, which
# `collect` has no use for. Collecting a jobs tree is something you want to do
# on the machine that produced it -- often a compute node with a bare
# interpreter -- so a missing plotting stack must not block it.
def _run(module_name: str, argv: list[str]) -> None:
    """Import a subcommand module on first use and hand it the remaining argv."""
    module = importlib.import_module(f".{module_name}", __package__)
    module.main(argv)


# Values are callables taking argv, not (module, function) pairs: a test can
# then substitute a plain function to assert what dispatch forwards, and the
# import still happens inside the call rather than at module import.
COMMANDS = {
    "analyze": lambda argv: _run("cli", argv),
    "collect": lambda argv: _run("collect_cli", argv),
}

USAGE = """usage: mdarena <command> [options]

commands:
  analyze    Turn one or more Harbor eval runs into tables, figures and a report
  collect    Copy only the files the tooling reads, for moving runs between machines

Run `mdarena <command> --help` for its options.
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
