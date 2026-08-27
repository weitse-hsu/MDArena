"""Tests for `scripts/repair_trajectories.py`.

The script exists because Harbor's own conversion hook fails silently on a
root_squash NFS mount: it logs a PermissionError at debug level and returns,
leaving a complete, scored trial with no trajectory and no warning. So the
behaviour that matters is the distinction between "cannot read it" (fix with a
chmod) and "there is nothing there" (nothing to fix), and never raising in
either case.
"""

from __future__ import annotations

import json
import sys

import pytest

import repair_trajectories as rt
from conftest_analysis import write_run
from conftest_harbor_stub import install_harbor_stub, write_session_store


def _trial(tmp_path, task="01_alpha", suffix="a"):
    jobs = tmp_path / "jobs"
    write_run(jobs, "2026-01-01__00-00-00", [{"task_id": task, "suffix": suffix, "started_at": "2026-01-01T00:00:00Z"}])
    return jobs, jobs / "2026-01-01__00-00-00" / f"{task}__{suffix}"


class TestRepair:
    def test_rebuilds_into_the_trial_itself(self, tmp_path, monkeypatch):
        """In place, not into a copy: regrade reads /logs/agent/trajectory.json from the source."""
        _, trial = _trial(tmp_path)
        write_session_store(trial)
        install_harbor_stub(monkeypatch)

        assert rt.repair(trial) == "repaired"
        doc = json.loads((trial / "agent" / "trajectory.json").read_text())
        assert doc["steps"] == [{"n": 1}]

    def test_an_existing_trajectory_is_left_alone(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        (trial / "agent").mkdir(parents=True, exist_ok=True)
        (trial / "agent" / "trajectory.json").write_text('{"steps": "original"}')
        install_harbor_stub(monkeypatch)

        assert rt.repair(trial) == "present"
        assert json.loads((trial / "agent" / "trajectory.json").read_text())["steps"] == "original"

    def test_force_overwrites_it(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        write_session_store(trial)
        (trial / "agent" / "trajectory.json").write_text('{"steps": "original"}')
        install_harbor_stub(monkeypatch)

        assert rt.repair(trial, force=True) == "repaired"
        assert json.loads((trial / "agent" / "trajectory.json").read_text())["steps"] == [{"n": 1}]

    def test_no_session_store_is_not_an_error(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        install_harbor_stub(monkeypatch)
        assert rt.repair(trial) == "no-session"

    def test_an_unreadable_session_is_distinguished(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        write_session_store(trial)

        def boom(agent_dir):
            raise PermissionError(13, "Permission denied")

        install_harbor_stub(monkeypatch, session_dirs=boom)
        assert rt.repair(trial) == "unreadable-session"

    def test_two_sessions_are_ambiguous_rather_than_guessed(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        write_session_store(trial, projects={"-app": "a", "-other": "b"})
        install_harbor_stub(monkeypatch)
        assert rt.repair(trial) == "ambiguous-session"

    def test_a_converter_that_raises_is_reported(self, tmp_path, monkeypatch, capsys):
        _, trial = _trial(tmp_path)
        write_session_store(trial)

        def boom(self, session_dir):
            raise RuntimeError("malformed transcript")

        install_harbor_stub(monkeypatch, convert=boom)
        assert rt.repair(trial) == "convert-failed"
        assert "convert failed" in capsys.readouterr().err

    def test_an_empty_conversion_is_convert_failed(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        write_session_store(trial)

        from conftest_harbor_stub import FakeTrajectory

        install_harbor_stub(monkeypatch, convert=lambda self, d: FakeTrajectory({}))
        assert rt.repair(trial) == "convert-failed"


class TestMain:
    def test_reports_a_tally(self, tmp_path, monkeypatch, capsys):
        jobs, trial = _trial(tmp_path)
        write_session_store(trial)
        install_harbor_stub(monkeypatch)

        assert rt.main(["--jobs-root", str(jobs)]) == 0
        assert "repaired" in capsys.readouterr().out

    def test_dry_run_writes_nothing(self, tmp_path, monkeypatch, capsys):
        jobs, trial = _trial(tmp_path)
        write_session_store(trial)
        install_harbor_stub(monkeypatch)

        assert rt.main(["--jobs-root", str(jobs), "--dry-run"]) == 0
        assert "would-repair" in capsys.readouterr().out
        assert not (trial / "agent" / "trajectory.json").exists()

    def test_dry_run_reports_what_is_already_present(self, tmp_path, capsys):
        jobs, trial = _trial(tmp_path)
        (trial / "agent").mkdir(parents=True, exist_ok=True)
        (trial / "agent" / "trajectory.json").write_text("{}")

        rt.main(["--jobs-root", str(jobs), "--dry-run"])
        assert "present" in capsys.readouterr().out

    def test_exits_non_zero_and_names_the_remedy_when_blocked(self, tmp_path, monkeypatch, capsys):
        jobs, trial = _trial(tmp_path)
        write_session_store(trial)

        def boom(agent_dir):
            raise PermissionError(13, "Permission denied")

        install_harbor_stub(monkeypatch, session_dirs=boom)

        assert rt.main(["--jobs-root", str(jobs)]) == 1
        assert "make_readable.sh" in capsys.readouterr().err

    def test_pools_several_roots(self, tmp_path, monkeypatch, capsys):
        roots = []
        for model in ("a", "b"):
            jobs, trial = _trial(tmp_path / model, suffix=model)
            write_session_store(trial)
            roots += ["--jobs-root", str(jobs)]
        install_harbor_stub(monkeypatch)

        rt.main(roots)
        counts = dict(line.split() for line in capsys.readouterr().out.strip().splitlines())
        assert counts == {"repaired": "2"}

    def test_jobs_root_is_required(self):
        with pytest.raises(SystemExit):
            rt.main([])

    def test_runs_as_a_script(self, tmp_path, monkeypatch):
        """`python scripts/repair_trajectories.py` must work, not just the import."""
        import subprocess

        jobs, _ = _trial(tmp_path)
        proc = subprocess.run(
            [sys.executable, str(rt.__file__), "--jobs-root", str(jobs), "--dry-run"],
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stderr
        assert "would-repair" in proc.stdout


class TestRepairErrorPaths:
    def test_an_unreadable_projects_dir_is_unreadable_not_missing(self, tmp_path, monkeypatch):
        from pathlib import Path

        _, trial = _trial(tmp_path)
        write_session_store(trial)
        real = Path.is_dir

        def guarded(self):
            if self.name == "projects" and self.parent.name == "sessions":
                raise PermissionError(13, "Permission denied")
            return real(self)

        monkeypatch.setattr(Path, "is_dir", guarded)
        assert rt.repair(trial) == "unreadable-session"

    def test_a_session_lookup_that_fails_otherwise_is_no_session(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        write_session_store(trial)

        def boom(agent_dir):
            raise RuntimeError("harbor changed shape")

        install_harbor_stub(monkeypatch, session_dirs=boom)
        assert rt.repair(trial) == "no-session"

    def test_a_conversion_denied_by_permissions_is_unreadable(self, tmp_path, monkeypatch):
        _, trial = _trial(tmp_path)
        write_session_store(trial)

        def boom(self, session_dir):
            raise PermissionError(13, "Permission denied")

        install_harbor_stub(monkeypatch, convert=boom)
        assert rt.repair(trial) == "unreadable-session"
