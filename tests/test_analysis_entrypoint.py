"""The `mdarena` console entry point: subcommand dispatch and its errors."""

from __future__ import annotations

import pytest

from analysis import __main__ as entry
from conftest_analysis import write_run, write_task_tree


def test_no_arguments_prints_usage(capsys):
    entry.main([])
    assert "usage: mdarena" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_prints_usage(capsys, flag):
    entry.main([flag])
    assert "analyze" in capsys.readouterr().out


def test_unknown_command_names_it_and_shows_usage():
    with pytest.raises(SystemExit, match="unknown command 'bogus'"):
        entry.main(["bogus"])


def test_analyze_dispatches_to_the_cli(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setitem(entry.COMMANDS, "analyze", lambda argv: seen.setdefault("argv", argv))
    entry.main(["analyze", "--jobs-root", "x"])
    assert seen["argv"] == ["--jobs-root", "x"]


def test_analyze_runs_end_to_end(tmp_path):
    """The entry point must reach the same code path as `python -m analysis.cli`."""
    jobs = tmp_path / "jobs"
    write_run(jobs, "r", [{"task_id": "01_alpha", "suffix": "a", "started_at": "2026-01-01T00:00:00Z"}])
    tasks = write_task_tree(tmp_path / "tasks", {"01_alpha": {"task_type": "analysis", "difficulty": "easy"}})
    out = tmp_path / "out"
    entry.main(
        [
            "analyze",
            "--jobs-root",
            str(jobs),
            "--tasks-dir",
            str(tasks),
            "--agent-label",
            "A",
            "--output-dir",
            str(out),
            "--no-trajectory",
        ]
    )
    assert (out / "report.html").is_file()
