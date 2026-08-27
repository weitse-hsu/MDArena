"""Tests for the `mdarena collect` command line.

The CLI's job beyond argument parsing is to make a silent failure loud. A
transfer that quietly drops trajectories looks identical to a good one until a
report turns up with a short task count weeks later, so the warnings and the
`--strict` exit code are the behaviour under test, not decoration.
"""

from __future__ import annotations

import json
import sys
import tarfile

import pytest

from analysis.collect_cli import build_parser, main
from conftest_analysis import write_run
from conftest_harbor_stub import install_harbor_stub, write_session_store


def _jobs(tmp_path, task="01_alpha", suffix="a"):
    jobs = tmp_path / "jobs"
    write_run(jobs, "2026-01-01__00-00-00", [{"task_id": task, "suffix": suffix, "started_at": "2026-01-01T00:00:00Z"}])
    return jobs


class TestParser:
    def test_jobs_root_is_required(self):
        with pytest.raises(SystemExit):
            build_parser().parse_args(["--output-dir", "out"])

    def test_output_dir_is_required(self):
        with pytest.raises(SystemExit):
            build_parser().parse_args(["--jobs-root", "jobs"])

    def test_jobs_root_repeats_to_pool_several(self):
        args = build_parser().parse_args(["--jobs-root", "a", "--jobs-root", "b", "--output-dir", "out"])
        assert [str(p) for p in args.jobs_root] == ["a", "b"]

    def test_flags_default_to_the_useful_behaviour(self):
        args = build_parser().parse_args(["--jobs-root", "a", "--output-dir", "out"])
        assert args.no_trajectories is False
        assert args.no_repair is False
        assert args.strict is False
        assert args.tar is None


class TestRun:
    def test_collects_and_reports(self, tmp_path, capsys):
        jobs = _jobs(tmp_path)
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out")])
        out = capsys.readouterr().out

        assert "Collected 1 trials" in out
        assert "manifest" in out
        assert (tmp_path / "out" / "collect-manifest.json").is_file()

    def test_writes_a_tarball_when_asked(self, tmp_path, capsys):
        jobs = _jobs(tmp_path)
        archive = tmp_path / "bundle.tar.gz"
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out"), "--tar", str(archive)])

        assert archive.is_file()
        assert "archive" in capsys.readouterr().out
        with tarfile.open(archive) as tar:
            assert tar.getnames()

    def test_no_trajectories_is_reflected_in_the_manifest(self, tmp_path, capsys):
        jobs = _jobs(tmp_path)
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out"), "--no-trajectories"])
        manifest = json.loads((tmp_path / "out" / "collect-manifest.json").read_text())

        assert manifest["with_trajectories"] is False
        assert "agent/trajectory.json" not in manifest["keep"] or manifest["trajectory_tally"] == {"skipped": 1}

    def test_no_repair_is_honoured(self, tmp_path, monkeypatch, capsys):
        jobs = _jobs(tmp_path)
        write_session_store(jobs / "2026-01-01__00-00-00" / "01_alpha__a")
        install_harbor_stub(monkeypatch)
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out"), "--no-repair"])

        assert not list((tmp_path / "out").rglob("trajectory.json"))


class TestWarnings:
    def test_a_trial_with_no_trajectory_warns_on_stderr(self, tmp_path, capsys, monkeypatch):
        jobs = _jobs(tmp_path)
        install_harbor_stub(monkeypatch)
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out")])

        assert "no trajectory and nothing to fall back on" in capsys.readouterr().err

    def test_an_unreadable_session_names_root_squash_and_the_remedy(self, tmp_path, capsys, monkeypatch):
        """`missing` would send someone looking for the wrong problem entirely."""
        jobs = _jobs(tmp_path)
        write_session_store(jobs / "2026-01-01__00-00-00" / "01_alpha__a")

        def boom(agent_dir):
            raise PermissionError(13, "Permission denied")

        install_harbor_stub(monkeypatch, session_dirs=boom)
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out")])
        err = capsys.readouterr().err

        assert "root_squash" in err
        assert "chown" in err

    def test_a_clean_collection_warns_about_nothing(self, tmp_path, capsys):
        jobs = _jobs(tmp_path)
        trial = jobs / "2026-01-01__00-00-00" / "01_alpha__a"
        (trial / "agent").mkdir(parents=True, exist_ok=True)
        (trial / "agent" / "trajectory.json").write_text(json.dumps({"steps": []}))
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out")])

        assert capsys.readouterr().err == ""


class TestStrict:
    def test_exits_non_zero_when_a_trajectory_is_missing(self, tmp_path, monkeypatch):
        jobs = _jobs(tmp_path)
        install_harbor_stub(monkeypatch)
        with pytest.raises(SystemExit) as exc:
            main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out"), "--strict"])

        assert exc.value.code == 1

    def test_stays_quiet_when_everything_is_present(self, tmp_path):
        jobs = _jobs(tmp_path)
        trial = jobs / "2026-01-01__00-00-00" / "01_alpha__a"
        (trial / "agent").mkdir(parents=True, exist_ok=True)
        (trial / "agent" / "trajectory.json").write_text(json.dumps({"steps": []}))
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out"), "--strict"])

    def test_without_strict_a_missing_trajectory_is_not_fatal(self, tmp_path, monkeypatch):
        """Analysis still runs without trajectories; only a scripted transfer should stop."""
        jobs = _jobs(tmp_path)
        install_harbor_stub(monkeypatch)
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out")])


class TestEntryPoint:
    def test_mdarena_collect_dispatches_here(self, tmp_path, monkeypatch):
        from analysis import __main__ as entry

        seen = {}
        monkeypatch.setitem(entry.COMMANDS, "collect", lambda argv: seen.setdefault("argv", argv))
        entry.main(["collect", "--jobs-root", "x", "--output-dir", "y"])

        assert seen["argv"] == ["--jobs-root", "x", "--output-dir", "y"]

    def test_collect_runs_end_to_end_through_the_entry_point(self, tmp_path, capsys):
        from analysis import __main__ as entry

        jobs = _jobs(tmp_path)
        entry.main(["collect", "--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out")])

        assert "Collected 1 trials" in capsys.readouterr().out

    def test_usage_lists_collect(self, capsys):
        from analysis import __main__ as entry

        entry.main([])
        assert "collect" in capsys.readouterr().out

    def test_argv_is_read_from_sys_when_not_passed(self, tmp_path, monkeypatch, capsys):
        from analysis import __main__ as entry

        monkeypatch.setattr(sys, "argv", ["mdarena", "--help"])
        entry.main()
        assert "usage: mdarena" in capsys.readouterr().out


class TestUnreadableFiles:
    def test_files_that_exist_but_cannot_be_read_get_their_own_warning(self, tmp_path, capsys, monkeypatch):
        """Separate from the trajectory warning: this one means a chown, not a re-run."""
        import analysis.collect as collect_mod

        jobs = _jobs(tmp_path)
        real = collect_mod.shutil.copy2

        def deny_lock(src, dst, *a, **k):
            if str(src).endswith("result.json"):
                raise PermissionError(13, "Permission denied")
            return real(src, dst, *a, **k)

        monkeypatch.setattr(collect_mod.shutil, "copy2", deny_lock)
        main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out")])
        err = capsys.readouterr().err

        assert "could not be read" in err
        assert "chown" in err

    def test_strict_also_trips_on_unreadable_files(self, tmp_path, monkeypatch):
        import analysis.collect as collect_mod

        jobs = _jobs(tmp_path)
        trial = jobs / "2026-01-01__00-00-00" / "01_alpha__a"
        (trial / "agent").mkdir(parents=True, exist_ok=True)
        (trial / "agent" / "trajectory.json").write_text("{}")
        real = collect_mod.shutil.copy2

        def deny(src, dst, *a, **k):
            if str(src).endswith("result.json"):
                raise PermissionError(13, "Permission denied")
            return real(src, dst, *a, **k)

        monkeypatch.setattr(collect_mod.shutil, "copy2", deny)
        with pytest.raises(SystemExit) as exc:
            main(["--jobs-root", str(jobs), "--output-dir", str(tmp_path / "out"), "--strict"])

        assert exc.value.code == 1
