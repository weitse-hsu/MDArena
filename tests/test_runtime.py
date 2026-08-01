"""Unit tests for scripts/_runtime.py.

Small surface, but every script's exit path now runs through `timed`, so a bug
here breaks all six at once - including their exit codes, which CI reads.
"""

import pytest

import _runtime


# --------------------------------------------------------------------------
# format_duration
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0.0, "0.0s"),
        (4.24, "4.2s"),
        (59.9, "59.9s"),
        (60.0, "1m 00s"),
        (95.0, "1m 35s"),
        (3599.0, "59m 59s"),
        (3600.0, "1h 00m"),
        (7830.0, "2h 10m"),
    ],
)
def test_durations_read_in_units_a_person_can_hold(seconds: float, expected: str) -> None:
    assert _runtime.format_duration(seconds) == expected


def test_seconds_and_minutes_are_zero_padded_not_ragged() -> None:
    """'1m 5s' next to '1m 35s' misreads as the larger number at a glance."""
    assert _runtime.format_duration(65.0) == "1m 05s"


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
    assert "Elapsed:" in captured.err
    assert captured.out == ""


def test_elapsed_is_reported_even_when_the_script_raises(capsys) -> None:
    """A crash or an interrupt is exactly when 'how long had it been running'
    is worth knowing, so the timer must not depend on a clean return.
    """

    def explode() -> int:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _runtime.timed(explode)
    assert "Elapsed:" in capsys.readouterr().err
