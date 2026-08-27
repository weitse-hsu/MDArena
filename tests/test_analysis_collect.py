"""Tests for `mdarena collect`.

The module exists because a finished sweep is ~99.8% bulk that nothing
downstream opens, so what matters here is not "did bytes move" but the
distinctions the module was written to preserve: absent vs unreadable, and the
four trajectory outcomes. Those are what a receiving machine has to act on, so
they are what these tests pin down.
"""

from __future__ import annotations

import json
import sys
import tarfile
from pathlib import Path

import pytest

from analysis import collect as collect_mod
from analysis.collect import KEEP, TRAJECTORY, CollectReport, TrialReport, collect, make_tarball
from conftest_analysis import write_run
from conftest_harbor_stub import FakeTrajectory, install_harbor_stub, write_session_store


def _trial(jobs, run="2026-01-01__00-00-00", task="01_alpha", suffix="a"):
    write_run(jobs, run, [{"task_id": task, "suffix": suffix, "started_at": "2026-01-01T00:00:00Z"}])
    return jobs / run / f"{task}__{suffix}"


class TestKeepSet:
    def test_copies_the_files_the_tooling_reads(self, tmp_path):
        trial = _trial(tmp_path / "jobs")
        (trial / "lock.json").write_text("{}")
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert len(report.trials) == 1
        copied = set(report.trials[0].copied)
        assert {"config.json", "result.json", "lock.json", "verifier/reward-details.json"} <= copied

    def test_leaves_the_bulk_behind(self, tmp_path):
        """The whole point: agent scratch is not copied."""
        trial = _trial(tmp_path / "jobs")
        (trial / "agent").mkdir(exist_ok=True)
        (trial / "agent" / "opencode.db").write_text("x" * 4096)
        collect([tmp_path / "jobs"], tmp_path / "out")

        assert not list((tmp_path / "out").rglob("opencode.db"))

    def test_a_missing_file_is_absent_not_an_error(self, tmp_path):
        trial = _trial(tmp_path / "jobs")
        (trial / "lock.json").unlink(missing_ok=True)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert "lock.json" in report.trials[0].absent
        assert not report.trials[0].unreadable

    def test_an_unreadable_file_is_distinguished_from_a_missing_one(self, tmp_path, monkeypatch):
        """On a root_squash mount these differ: one needs a chown, the other a re-run."""
        _trial(tmp_path / "jobs")
        real = collect_mod.shutil.copy2

        def deny_result_json(src, dst, *a, **k):
            if str(src).endswith("result.json"):
                raise PermissionError(13, "Permission denied")
            return real(src, dst, *a, **k)

        monkeypatch.setattr(collect_mod.shutil, "copy2", deny_result_json)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].unreadable == ["result.json"]
        assert "result.json" not in report.trials[0].absent
        assert report.unreadable_trials


class TestOutputLayout:
    def test_mirrors_the_input_so_it_is_a_drop_in_jobs_root(self, tmp_path):
        _trial(tmp_path / "jobs", run="2026-01-01__00-00-00")
        collect([tmp_path / "jobs"], tmp_path / "out")

        assert (tmp_path / "out" / "jobs" / "2026-01-01__00-00-00" / "01_alpha__a" / "config.json").is_file()

    def test_colliding_jobs_roots_do_not_merge(self, tmp_path):
        """Every sweep's root is called `jobs`; keying on that name pooled two models into one run."""
        for model in ("Opus-5", "Sonnet-5"):
            _trial(tmp_path / model / "jobs", run="2026-01-01__00-00-00", suffix=model[0])
        roots = [tmp_path / "Opus-5" / "jobs", tmp_path / "Sonnet-5" / "jobs"]
        report = collect(roots, tmp_path / "out")

        assert len(report.trials) == 2
        labels = {t.trial.split("/")[0] for t in report.trials}
        assert len(labels) == 2, f"roots collapsed into {labels}"

    def test_pools_several_roots(self, tmp_path):
        _trial(tmp_path / "a" / "jobs", suffix="x")
        _trial(tmp_path / "b" / "jobs", suffix="y")
        report = collect([tmp_path / "a" / "jobs", tmp_path / "b" / "jobs"], tmp_path / "out")

        assert len(report.trials) == 2


class TestRootLabels:
    def test_distinct_names_are_left_alone(self, tmp_path):
        roots = [tmp_path / "alpha", tmp_path / "beta"]
        for r in roots:
            r.mkdir()
        labels = collect_mod._root_labels(roots)
        assert sorted(labels.values()) == ["alpha", "beta"]

    def test_walks_up_until_unique(self, tmp_path):
        roots = [tmp_path / "m1" / "jobs", tmp_path / "m2" / "jobs"]
        for r in roots:
            r.mkdir(parents=True)
        labels = collect_mod._root_labels(roots)
        assert len(set(labels.values())) == 2
        assert all("jobs" in v for v in labels.values())

    def test_the_same_root_twice_collapses_to_one_label(self, tmp_path):
        root = tmp_path / "jobs"
        root.mkdir()
        assert len(collect_mod._root_labels([root, root])) == 1

    def test_falls_back_to_a_numeric_suffix_when_no_depth_disambiguates(self, tmp_path):
        """Labels are built from the last 1-5 path parts; identical tails need a counter."""
        roots = [tmp_path / top / "a" / "b" / "c" / "d" / "jobs" for top in ("A", "B")]
        for r in roots:
            r.mkdir(parents=True)
        labels = collect_mod._root_labels(roots)

        assert len(set(labels.values())) == 2
        assert sorted(labels.values()) == ["jobs__0", "jobs__1"]


class TestTrajectories:
    def test_an_existing_trajectory_is_copied_as_present(self, tmp_path):
        trial = _trial(tmp_path / "jobs")
        (trial / "agent").mkdir(exist_ok=True)
        (trial / TRAJECTORY).write_text(json.dumps({"steps": []}))
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].trajectory == "present"
        assert report.tally() == {"present": 1}

    def test_no_trajectories_flag_skips_the_whole_question(self, tmp_path):
        trial = _trial(tmp_path / "jobs")
        (trial / "agent").mkdir(exist_ok=True)
        (trial / TRAJECTORY).write_text("{}")
        report = collect([tmp_path / "jobs"], tmp_path / "out", with_trajectories=False)

        assert report.trials[0].trajectory == "skipped"
        assert not list((tmp_path / "out").rglob("trajectory.json"))

    def test_rebuilt_from_the_session_store_when_absent(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)
        install_harbor_stub(monkeypatch)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].trajectory == "repaired"
        rebuilt = tmp_path / "out" / "jobs" / "2026-01-01__00-00-00" / "01_alpha__a" / TRAJECTORY
        assert json.loads(rebuilt.read_text())["steps"] == [{"n": 1}]

    def test_an_agent_with_no_session_store_reports_no_session(self, tmp_path, monkeypatch):
        """opencode keeps no session store; reporting `no-harbor` sent people to install Harbor for nothing."""
        _trial(tmp_path / "jobs")
        install_harbor_stub(monkeypatch)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "no-session"

    def test_missing_harbor_is_reported_not_raised(self, tmp_path, monkeypatch):
        """Harbor is not an install dependency, so its absence must degrade, not raise."""
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)
        # A None entry in sys.modules makes `import` raise ImportError, so this
        # holds whether or not Harbor is installed where the suite runs.
        monkeypatch.setitem(sys.modules, "harbor.agents.installed.claude_code", None)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "no-harbor"

    def test_an_unreadable_session_is_its_own_status(self, tmp_path, monkeypatch):
        """`unreadable-session` means a chown fixes it; `no-session` means nothing can."""
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)

        def boom(agent_dir):
            raise PermissionError(13, "Permission denied")

        install_harbor_stub(monkeypatch, session_dirs=boom)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "unreadable-session"

    def test_two_session_dirs_are_ambiguous_rather_than_guessed(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial, projects={"-app": "a", "-workspace": "b"})
        install_harbor_stub(monkeypatch)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "ambiguous-session"

    def test_a_converter_that_raises_is_convert_failed(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)

        def boom(self, session_dir):
            raise RuntimeError("malformed transcript")

        install_harbor_stub(monkeypatch, convert=boom)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "convert-failed"

    def test_no_repair_flag_does_not_attempt_one(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)
        install_harbor_stub(monkeypatch)
        report = collect([tmp_path / "jobs"], tmp_path / "out", repair=False)

        assert report.trials[0].repair_note == "not-attempted"

    def test_the_raw_stream_is_kept_when_repair_cannot_help(self, tmp_path, monkeypatch):
        """The behavioural record must survive the transfer even with no trajectory."""
        trial = _trial(tmp_path / "jobs")
        (trial / "agent").mkdir(exist_ok=True)
        (trial / "agent" / "opencode.txt").write_text("the agent said things")
        install_harbor_stub(monkeypatch)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].trajectory == "raw-only"
        assert (tmp_path / "out" / "jobs" / "2026-01-01__00-00-00" / "01_alpha__a" / "agent" / "opencode.txt").is_file()

    def test_nothing_to_fall_back_on_is_missing(self, tmp_path, monkeypatch):
        _trial(tmp_path / "jobs")
        install_harbor_stub(monkeypatch)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].trajectory == "missing"


class TestManifest:
    def test_records_what_was_collected(self, tmp_path):
        _trial(tmp_path / "jobs")
        report = collect([tmp_path / "jobs"], tmp_path / "out")
        manifest = json.loads((tmp_path / "out" / "collect-manifest.json").read_text())

        assert manifest["n_trials"] == 1
        assert manifest["keep"] == list(KEEP)
        assert manifest["with_trajectories"] is True
        assert manifest["sources"] == [str((tmp_path / "jobs").resolve())]
        assert manifest["trajectory_tally"] == report.tally()

    def test_lists_every_trial_with_its_status(self, tmp_path):
        _trial(tmp_path / "jobs", task="01_alpha", suffix="a")
        _trial(tmp_path / "jobs", task="02_beta", suffix="b")
        collect([tmp_path / "jobs"], tmp_path / "out")
        manifest = json.loads((tmp_path / "out" / "collect-manifest.json").read_text())

        assert len(manifest["trials"]) == 2
        assert all("trajectory" in t and "copied" in t for t in manifest["trials"])


class TestReport:
    def test_tally_counts_each_outcome(self):
        report = CollectReport(trials=[TrialReport("a", trajectory="present"), TrialReport("b", trajectory="present")])
        assert report.tally() == {"present": 2}

    def test_repair_notes_are_empty_when_nothing_needed_repairing(self):
        assert CollectReport(trials=[TrialReport("a", trajectory="present")]).repair_notes() == {}

    def test_repair_notes_tally_the_reasons(self):
        trials = [TrialReport("a", repair_note="no-session"), TrialReport("b", repair_note="no-session")]
        assert CollectReport(trials=trials).repair_notes() == {"no-session": 2}


class TestTarball:
    def test_writes_a_gzip_archive(self, tmp_path):
        _trial(tmp_path / "jobs")
        collect([tmp_path / "jobs"], tmp_path / "out")
        size = make_tarball(tmp_path / "out", tmp_path / "bundle.tar.gz")

        assert size > 0
        with tarfile.open(tmp_path / "bundle.tar.gz") as tar:
            assert any(n.endswith("config.json") for n in tar.getnames())

    def test_writes_an_uncompressed_archive(self, tmp_path):
        _trial(tmp_path / "jobs")
        collect([tmp_path / "jobs"], tmp_path / "out")
        make_tarball(tmp_path / "out", tmp_path / "bundle.tar")

        with tarfile.open(tmp_path / "bundle.tar") as tar:
            assert tar.getnames()


class TestMissingRoot:
    def test_a_nonexistent_root_is_reported(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            collect([tmp_path / "nope"], tmp_path / "out")


class TestDiscovery:
    """`find_run_dirs` decides what counts as a run; `collect` and `analyze` both rely on it."""

    def test_a_jobs_root_that_is_itself_a_run_dir_is_accepted(self, tmp_path):
        """Harbor's default nests runs under jobs/, but a bare run dir must still work."""
        run = tmp_path / "2026-01-01__00-00-00"
        _trial(tmp_path, run=run.name)
        report = collect([run], tmp_path / "out")

        assert len(report.trials) == 1

    def test_a_root_with_no_trials_yields_nothing(self, tmp_path):
        empty = tmp_path / "jobs"
        empty.mkdir()
        report = collect([empty], tmp_path / "out")

        assert report.trials == []

    def test_a_directory_without_config_json_is_not_a_trial(self, tmp_path):
        """`_is_trial_dir` refuses it, which is how a half-deleted trial stays invisible."""
        jobs = tmp_path / "jobs"
        trial = _trial(jobs)
        (trial / "config.json").unlink()
        report = collect([jobs], tmp_path / "out")

        assert report.trials == []


class TestRepairErrorPaths:
    """Every branch here maps to a different remedy, which is why they are not one status."""

    @staticmethod
    def _deny_is_dir_on_projects(monkeypatch):
        """Make `agent/sessions/projects` itself unreadable, as root_squash does."""
        real = Path.is_dir

        def guarded(self):
            if self.name == "projects" and self.parent.name == "sessions":
                raise PermissionError(13, "Permission denied")
            return real(self)

        monkeypatch.setattr(Path, "is_dir", guarded)

    def test_an_unreadable_projects_dir_is_unreadable_not_missing(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)
        install_harbor_stub(monkeypatch)
        self._deny_is_dir_on_projects(monkeypatch)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "unreadable-session"

    def test_a_session_lookup_that_fails_otherwise_is_no_session(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)

        def boom(agent_dir):
            raise RuntimeError("harbor changed shape")

        install_harbor_stub(monkeypatch, session_dirs=boom)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "no-session"

    def test_a_conversion_denied_by_permissions_is_unreadable(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)

        def boom(self, session_dir):
            raise PermissionError(13, "Permission denied")

        install_harbor_stub(monkeypatch, convert=boom)
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "unreadable-session"

    def test_an_empty_conversion_is_convert_failed(self, tmp_path, monkeypatch):
        trial = _trial(tmp_path / "jobs")
        write_session_store(trial)
        install_harbor_stub(monkeypatch, convert=lambda self, d: FakeTrajectory({}))
        report = collect([tmp_path / "jobs"], tmp_path / "out")

        assert report.trials[0].repair_note == "convert-failed"
