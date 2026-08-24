"""Manifest parsing. Every failure must name the file and the run: a manifest
that silently drops a jobs root produces a short task count, which reads like
a model that scored badly rather than like a typo.
"""

from __future__ import annotations

import pytest

from analysis.manifest import load_manifest
from conftest_analysis import write_run


@pytest.fixture
def jobs(tmp_path):
    root = tmp_path / "eval" / "modelA" / "jobs"
    write_run(root, "r1", [{"task_id": "01_alpha", "suffix": "a",
                            "started_at": "2026-01-01T00:00:00Z"}])
    return root


def manifest(tmp_path, body: str):
    p = tmp_path / "runs.toml"
    p.write_text(body)
    return p


class TestParsing:
    def test_reads_label_and_jobs(self, tmp_path, jobs):
        m = manifest(tmp_path, f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n')
        runs = load_manifest(m)
        assert [r.label for r in runs] == ["A"]
        assert runs[0].jobs_roots == [jobs.resolve()]

    def test_a_bare_string_is_accepted_as_one_root(self, tmp_path, jobs):
        m = manifest(tmp_path, f'[[run]]\nlabel = "A"\njobs = "{jobs}"\n')
        assert load_manifest(m)[0].jobs_roots == [jobs.resolve()]

    def test_relative_paths_resolve_against_the_manifest_not_the_cwd(self, tmp_path, jobs):
        """A committed manifest has to work from any working directory."""
        m = manifest(tmp_path, '[[run]]\nlabel = "A"\njobs = ["eval/modelA/jobs"]\n')
        assert load_manifest(m)[0].jobs_roots == [jobs.resolve()]

    def test_optional_fields_default_to_none(self, tmp_path, jobs):
        m = manifest(tmp_path, f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n')
        run = load_manifest(m)[0]
        assert run.trials is None and run.version is None

    def test_per_run_trials_and_version_are_carried(self, tmp_path, jobs):
        m = manifest(tmp_path,
                     f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\ntrials = 2\nversion = "v0.2"\n')
        run = load_manifest(m)[0]
        assert run.trials == 2 and run.version == "v0.2"

    def test_several_runs_keep_their_order(self, tmp_path, jobs):
        m = manifest(tmp_path,
                     f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n'
                     f'[[run]]\nlabel = "B"\njobs = ["{jobs}"]\n')
        assert [r.label for r in load_manifest(m)] == ["A", "B"]


class TestErrors:
    """Each message must identify the manifest and, where relevant, the run."""

    def test_missing_file(self, tmp_path):
        with pytest.raises(ValueError, match="manifest not found"):
            load_manifest(tmp_path / "nope.toml")

    def test_invalid_toml(self, tmp_path):
        with pytest.raises(ValueError, match="not valid TOML"):
            load_manifest(manifest(tmp_path, "[[run]]\nlabel = \n"))

    def test_no_run_entries(self, tmp_path):
        with pytest.raises(ValueError, match="no \\[\\[run\\]\\] entries"):
            load_manifest(manifest(tmp_path, "# nothing here\n"))

    def test_single_table_instead_of_table_array(self, tmp_path, jobs):
        """`[run]` instead of `[[run]]` is the easiest TOML mistake to make."""
        with pytest.raises(ValueError, match=r"table array"):
            load_manifest(manifest(tmp_path, f'[run]\nlabel = "A"\njobs = ["{jobs}"]\n'))

    def test_missing_label(self, tmp_path, jobs):
        with pytest.raises(ValueError, match="#1 has no `label`"):
            load_manifest(manifest(tmp_path, f'[[run]]\njobs = ["{jobs}"]\n'))

    def test_duplicate_label(self, tmp_path, jobs):
        body = f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n'
        with pytest.raises(ValueError, match="duplicate label"):
            load_manifest(manifest(tmp_path, body))

    def test_missing_jobs(self, tmp_path):
        with pytest.raises(ValueError, match="has no `jobs`"):
            load_manifest(manifest(tmp_path, '[[run]]\nlabel = "A"\n'))

    def test_jobs_root_that_does_not_exist(self, tmp_path):
        with pytest.raises(ValueError, match="missing jobs root"):
            load_manifest(manifest(tmp_path, '[[run]]\nlabel = "A"\njobs = ["nowhere"]\n'))

    @pytest.mark.parametrize("bad", ["0", "-1", '"three"'])
    def test_non_positive_or_non_integer_trials(self, tmp_path, jobs, bad):
        body = f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\ntrials = {bad}\n'
        with pytest.raises(ValueError, match="expected a positive integer"):
            load_manifest(manifest(tmp_path, body))

    def test_the_error_names_the_offending_run(self, tmp_path, jobs):
        body = f'[[run]]\nlabel = "good"\njobs = ["{jobs}"]\n[[run]]\nlabel = "bad"\njobs = ["x"]\n'
        with pytest.raises(ValueError, match="'bad'"):
            load_manifest(manifest(tmp_path, body))
