"""Unit tests for scripts/_runtime.py.

Small surface, but every script's exit path now runs through `timed`, so a bug
here breaks all six at once - including their exit codes, which CI reads.
"""

import pytest

import _runtime


# --------------------------------------------------------------------------
# format_time
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0.0, "0.0 second(s)"),
        (4.24, "4.2 second(s)"),
        (59.9, "59.9 second(s)"),
        (60.0, "1 minute(s) 0 second(s)"),
        (95.0, "1 minute(s) 35 second(s)"),
        (3599.0, "59 minute(s) 59 second(s)"),
        (7830.0, "2 hour(s) 10 minute(s) 30 second(s)"),
    ],
)
def test_units_drop_away_as_the_duration_shrinks(seconds: float, expected: str) -> None:
    assert _runtime.format_time(seconds) == expected


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(3600.0, "1 hour(s) 0 minute(s) 0 second(s)"), (930.0, "15 minute(s) 30 second(s)")],
)
def test_the_documented_examples_are_what_it_actually_returns(seconds: float, expected: str) -> None:
    """Both cases are stated in format_time's own docstring, so they are the
    published contract rather than merely current behaviour.
    """
    assert _runtime.format_time(seconds) == expected


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(4.24, "4.2 s"), (95.0, "1 m 35 s"), (7830.0, "2 h 10 m 30 s")],
)
def test_simple_form_abbreviates_every_unit(seconds: float, expected: str) -> None:
    """Used where elapsed time is one clause among several, as in the reviewer's
    usage line, and the spelled-out units would crowd out the tokens and cost.
    """
    assert _runtime.format_time(seconds, simple=True) == expected


def test_sub_second_runs_keep_a_decimal() -> None:
    """Most of these scripts finish in seconds; rounding to whole seconds would
    report the fast ones as taking no time at all.
    """
    assert _runtime.format_time(0.44) == "0.4 second(s)"


# --------------------------------------------------------------------------
# timed
# --------------------------------------------------------------------------


def test_the_exit_code_is_passed_straight_through() -> None:
    """CI reads these exit codes; a wrapper that swallowed one would turn every
    failing validation run green.
    """
    assert _runtime.timed(lambda: 0) == 0
    assert _runtime.timed(lambda: 1) == 1


def test_arguments_reach_main() -> None:
    assert _runtime.timed(lambda argv: len(argv), ["a", "b"]) == 2


def test_elapsed_is_reported_on_stderr_so_piped_reports_stay_clean(capsys) -> None:
    """Several of these scripts write a report to stdout that a maintainer may
    redirect to a file; a timing footer does not belong in it.
    """
    _runtime.timed(lambda: 0)
    captured = capsys.readouterr()
    assert "Time elapsed:" in captured.err
    assert captured.out == ""


def test_help_does_not_get_a_duration_appended(capsys) -> None:
    """argparse leaves via SystemExit for --help; nothing ran, and the footer
    would land at the bottom of the help text as if it were part of it.
    """

    def show_help() -> int:
        print("usage: ...")
        raise SystemExit(0)

    with pytest.raises(SystemExit):
        _runtime.timed(show_help)
    assert "Time elapsed" not in capsys.readouterr().err


def test_an_ordinary_failing_run_is_still_timed(capsys) -> None:
    """A non-zero *return* is a run that happened and failed - unlike SystemExit,
    which here means argparse bailed before the work started.
    """
    assert _runtime.timed(lambda: 1) == 1
    assert "Time elapsed" in capsys.readouterr().err


def test_elapsed_is_reported_even_when_the_script_raises(capsys) -> None:
    """A crash or an interrupt is exactly when 'how long had it been running'
    is worth knowing, so the timer must not depend on a clean return.
    """

    def explode() -> int:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _runtime.timed(explode)
    assert "Time elapsed:" in capsys.readouterr().err
