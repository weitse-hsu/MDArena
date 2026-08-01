"""Shared plumbing for the maintainer scripts in this directory.

Deliberately tiny and dependency-free. Every other file here is a CLI entry
point; the leading underscore marks this one as not being one.
"""

from __future__ import annotations

import sys
import time
from typing import Callable


def format_duration(seconds: float) -> str:
    """Elapsed time, in whichever unit a reader can hold in their head.

    A validation sweep or a review pass runs to tens of minutes, and "2437.1s"
    is a number nobody converts correctly at a glance.
    """
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, remainder = divmod(int(seconds), 60)
    if minutes < 60:
        return f"{minutes}m {remainder:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


def timed(main: Callable[..., int], *args: object) -> int:
    """Run a script's `main` and report how long it took.

    Wrapping the call rather than instrumenting each `return` is what makes the
    timing trustworthy: these scripts exit from a dozen places, and a timer
    added at each one is a timer that will eventually be forgotten at a new one.
    The `finally` also means a run that crashes or is interrupted still says how
    long it had been going - which is exactly when a maintainer wants to know.

    Timing is wall-clock and measured here, so it covers the whole run including
    subprocesses, and stays meaningful for scripts that call no model at all.
    """
    start = time.monotonic()
    try:
        return main(*args)
    finally:
        # Flush first: piped to a file, stdout is block-buffered while stderr is
        # not, so without this the footer overtakes the report it belongs under.
        sys.stdout.flush()
        print(f"\nElapsed: {format_duration(time.monotonic() - start)}", file=sys.stderr)
