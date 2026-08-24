"""End to end through the CLI, on a tree small enough that every number in the
report can be checked by hand. These are the tests that would catch a renderer
reading a key the aggregates stopped producing.
"""

from __future__ import annotations


import pytest

from analysis import cli
from conftest_analysis import step, write_run, write_task_tree, write_trajectory


@pytest.fixture
def tree(tmp_path):
    """Two tasks x two attempts. Task alpha always passes; beta never does."""
    jobs = tmp_path / "eval" / "modelA" / "jobs"
    write_run(
        jobs,
        "2026-01-01__00-00-00",
        [
            {"task_id": "01_alpha", "suffix": "a1", "started_at": "2026-01-01T00:00:00Z"},
            {
                "task_id": "02_beta",
                "suffix": "b1",
                "started_at": "2026-01-01T00:01:00Z",
                "correctness": 0.0,
                "process": 0.0,
            },
        ],
    )
    write_run(
        jobs,
        "2026-01-02__00-00-00",
        [
            {"task_id": "01_alpha", "suffix": "a2", "started_at": "2026-01-02T00:00:00Z"},
            {
                "task_id": "02_beta",
                "suffix": "b2",
                "started_at": "2026-01-02T00:01:00Z",
                "correctness": 0.0,
                "process": 0.0,
            },
        ],
    )
    tasks = write_task_tree(
        tmp_path / "tasks",
        {
            "01_alpha": {"task_type": "analysis", "difficulty": "easy"},
            "02_beta": {"task_type": "free_energy", "difficulty": "hard"},
        },
    )
    return jobs, tasks


def run_cli(jobs, tasks, out, extra=()):
    return cli.main(
        [
            "--jobs-root",
            str(jobs),
            "--tasks-dir",
            str(tasks),
            "--agent-label",
            "modelA",
            "--output-dir",
            str(out),
            "--no-trajectory",
            *extra,
        ]
    )


class TestSingleRun:
    def test_writes_the_expected_artifacts(self, tree, tmp_path):
        jobs, tasks = tree
        out = tmp_path / "out"
        run_cli(jobs, tasks, out)
        assert (out / "report.md").is_file()
        assert (out / "report.html").is_file()
        for name in ("trials", "task_summary", "metrics", "pass_at_k", "outcome_quadrants", "efficiency", "coverage"):
            assert (out / "tables" / f"{name}.csv").is_file(), name

    def test_scores_are_what_the_fixture_says(self, tree, tmp_path):
        """Half the tasks pass every attempt, so strict pass@1 is exactly 0.5."""
        import pandas as pd

        jobs, tasks = tree
        out = tmp_path / "out"
        run_cli(jobs, tasks, out)
        m = pd.read_csv(out / "tables" / "metrics.csv").set_index("metric")["value"]
        assert m["strict pass@1"] == pytest.approx(0.5)
        assert m["pass@2"] == pytest.approx(0.5)  # beta never passes, so no rescue
        assert m["pass^2"] == pytest.approx(0.5)  # alpha always passes

    def test_categories_come_from_task_type(self, tree, tmp_path):
        import pandas as pd

        jobs, tasks = tree
        out = tmp_path / "out"
        run_cli(jobs, tasks, out)
        cats = pd.read_csv(out / "tables" / "category_summary.csv")["category"].tolist()
        assert sorted(cats) == ["analysis", "free_energy"]

    def test_html_is_self_contained(self, tree, tmp_path):
        """Figures are inlined; the report must survive being emailed alone."""
        jobs, tasks = tree
        out = tmp_path / "out"
        run_cli(jobs, tasks, out)
        html = (out / "report.html").read_text()
        assert "data:image/png;base64," in html
        assert '<img src="figures/' not in html

    def test_the_invocation_is_recorded(self, tree, tmp_path):
        jobs, tasks = tree
        out = tmp_path / "out"
        run_cli(jobs, tasks, out)
        md = (out / "report.md").read_text()
        assert "- Working directory:" in md
        assert "- Command:" in md

    def test_trials_csv_is_one_row_per_trial(self, tree, tmp_path):
        import pandas as pd

        jobs, tasks = tree
        out = tmp_path / "out"
        run_cli(jobs, tasks, out)
        df = pd.read_csv(out / "tables" / "trials.csv")
        assert len(df) == 4
        assert set(df["attempt_index"]) == {1, 2}

    def test_trials_flag_limits_the_attempts_used(self, tree, tmp_path):
        import pandas as pd

        jobs, tasks = tree
        out = tmp_path / "out"
        run_cli(jobs, tasks, out, extra=["--trials", "1"])
        assert len(pd.read_csv(out / "tables" / "trials.csv")) == 2


class TestTrajectorySection:
    def test_tool_usage_reaches_the_report_when_trajectories_exist(self, tree, tmp_path):
        """Without `--no-trajectory` the behavioural section must render."""
        import pandas as pd

        jobs, tasks = tree
        for trial in jobs.glob("*/*__*"):
            write_trajectory(trial, [step(["bash"], observation="Traceback"), step(["read"], reasoning="thinking")])
        out = tmp_path / "out"
        cli.main(
            ["--jobs-root", str(jobs), "--tasks-dir", str(tasks), "--agent-label", "modelA", "--output-dir", str(out)]
        )
        summary = pd.read_csv(out / "tables" / "trajectory_summary.csv")
        assert len(summary) == 4
        assert summary["n_tool_calls"].sum() == 8
        assert "Agent behavior" in (out / "report.html").read_text()


class TestManifestRun:
    def test_writes_a_report_per_run_plus_a_comparison(self, tree, tmp_path):
        jobs, tasks = tree
        m = tmp_path / "runs.toml"
        m.write_text(f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n[[run]]\nlabel = "B"\njobs = ["{jobs}"]\n')
        out = tmp_path / "out"
        cli.main(["--manifest", str(m), "--tasks-dir", str(tasks), "--output-dir", str(out), "--no-trajectory"])
        assert (out / "A" / "report.md").is_file()
        assert (out / "B" / "report.md").is_file()
        assert (out / "comparison.md").is_file()
        assert (out / "comparison.html").is_file()

    def test_identical_runs_do_not_separate(self, tree, tmp_path):
        """The same jobs under two labels must show a zero difference."""
        import pandas as pd

        jobs, tasks = tree
        m = tmp_path / "runs.toml"
        m.write_text(f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n[[run]]\nlabel = "B"\njobs = ["{jobs}"]\n')
        out = tmp_path / "out"
        cli.main(["--manifest", str(m), "--tasks-dir", str(tasks), "--output-dir", str(out), "--no-trajectory"])
        pw = pd.read_csv(out / "tables" / "pairwise.csv")
        assert (pw["mean_diff"] == 0).all()
        assert not pw["separates"].any()

    def test_headroom_and_criterion_tables_are_written(self, tree, tmp_path):
        import pandas as pd

        jobs, tasks = tree
        m = tmp_path / "runs.toml"
        m.write_text(f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n[[run]]\nlabel = "B"\njobs = ["{jobs}"]\n')
        out = tmp_path / "out"
        cli.main(["--manifest", str(m), "--tasks-dir", str(tasks), "--output-dir", str(out), "--no-trajectory"])
        summary = pd.read_csv(out / "tables" / "headroom_summary.csv").set_index("band")
        # alpha passes every attempt, beta fails every attempt: nothing discriminates.
        assert summary.loc["solved by all", "n_tasks"] == 1
        assert summary.loc["solved by none", "n_tasks"] == 1
        assert summary.loc["discriminating", "n_tasks"] == 0
        assert (out / "tables" / "criterion_information.csv").is_file()
        assert "Benchmark headroom" in (out / "comparison.md").read_text()

    def test_one_run_writes_no_comparison(self, tree, tmp_path):
        jobs, tasks = tree
        m = tmp_path / "runs.toml"
        m.write_text(f'[[run]]\nlabel = "A"\njobs = ["{jobs}"]\n')
        out = tmp_path / "out"
        cli.main(["--manifest", str(m), "--tasks-dir", str(tasks), "--output-dir", str(out), "--no-trajectory"])
        assert (out / "A" / "report.md").is_file()
        assert not (out / "comparison.md").exists()


class TestArgumentValidation:
    def test_neither_manifest_nor_jobs_root(self, tmp_path):
        with pytest.raises(SystemExit):
            cli.main(["--tasks-dir", str(tmp_path), "--output-dir", str(tmp_path)])

    def test_both_manifest_and_jobs_root(self, tree, tmp_path):
        jobs, tasks = tree
        with pytest.raises(SystemExit):
            cli.main(
                [
                    "--manifest",
                    "x.toml",
                    "--jobs-root",
                    str(jobs),
                    "--tasks-dir",
                    str(tasks),
                    "--output-dir",
                    str(tmp_path),
                ]
            )

    def test_agent_label_conflicts_with_manifest(self, tree, tmp_path):
        _, tasks = tree
        with pytest.raises(SystemExit):
            cli.main(
                ["--manifest", "x.toml", "--agent-label", "A", "--tasks-dir", str(tasks), "--output-dir", str(tmp_path)]
            )

    def test_a_bad_manifest_exits_with_the_parse_error(self, tree, tmp_path):
        _, tasks = tree
        bad = tmp_path / "bad.toml"
        bad.write_text("# no runs\n")
        with pytest.raises(SystemExit, match=r"no \[\[run\]\] entries"):
            cli.main(["--manifest", str(bad), "--tasks-dir", str(tasks), "--output-dir", str(tmp_path / "out")])
