"""Shared plumbing for the maintainer scripts in this directory.

Deliberately tiny and dependency-free. Every other file here is a CLI entry
point; the leading underscore marks this one as not being one.
"""

from __future__ import annotations

import datetime
import sys
import time
from typing import Callable


def format_time(t, simple=False):
    """
    Converts time in seconds to a more readable format.

    Parameters
    ----------
    t : float
        The time in seconds.
    simple : bool
        Whether to use a simpler format, i.e. "A d B h C m D s". Default is False.

    Returns
    -------
    t_str : str
        A string representing the time duration in a format of "X hour(s) Y minute(s) Z second(s)", adjusting the units
        as necessary based on the input duration, e.g., 1 hour(s) 0 minute(s) 0 second(s) for 3600 seconds and
        15 minute(s) 30 second(s) for 930 seconds.
    """
    hh_mm_ss = str(datetime.timedelta(seconds=t)).split(":")

    if "day" in hh_mm_ss[0]:
        # hh_mm_ss[0] will contain "day" and cannot be converted to float
        hh, mm, ss = hh_mm_ss[0], float(hh_mm_ss[1]), float(hh_mm_ss[2])
        t_str = f"{hh} hour(s) {mm:.0f} minute(s) {ss:.0f} second(s)"
    else:
        hh, mm, ss = float(hh_mm_ss[0]), float(hh_mm_ss[1]), float(hh_mm_ss[2])
        if hh == 0:
            if mm == 0:
                t_str = f"{ss:.1f} second(s)"
            else:
                t_str = f"{mm:.0f} minute(s) {ss:.0f} second(s)"
        else:
            t_str = f"{hh:.0f} hour(s) {mm:.0f} minute(s) {ss:.0f} second(s)"

    if simple:
        t_str = t_str.replace(" day(s) ", " d ").replace(" hour(s) ", " h ").replace(" minute(s) ", " m ").replace(" second(s)", " s")  # noqa: E501

    return t_str


def _report_elapsed(start: float) -> None:
    # Flush first: piped to a file, stdout is block-buffered while stderr is
    # not, so without this the footer overtakes the report it belongs under.
    sys.stdout.flush()
    print(f"\nTime elapsed: {format_time(time.monotonic() - start)}", file=sys.stderr)


def timed(main: Callable[..., int], *args: object) -> int:
    """Run a script's `main` and report how long it took.

    Wrapping the call rather than instrumenting each `return` is what makes the
    timing trustworthy: these scripts exit from a dozen places, and a timer
    added at each one is a timer that will eventually be forgotten at a new one.
    A crash or an interrupt still reports - that is exactly when a maintainer
    wants to know how long it had been going.

    `SystemExit` is the exception: argparse leaves that way for `--help` and for
    a bad argument, and in both cases nothing ran. Timing a run that did not
    happen is noise, and on `--help` it appends a duration to the help text.

    Timing is wall-clock and measured here, so it covers the whole run including
    subprocesses, and stays meaningful for scripts that call no model at all.
    """
    start = time.monotonic()
    try:
        result = main(*args)
    except SystemExit:
        raise
    except BaseException:
        _report_elapsed(start)
        raise
    _report_elapsed(start)
    return result
