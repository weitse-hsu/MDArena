MDArena analysis
================

Turns a Harbor eval run into tables, figures and a report. Read-only: it parses
`result.json`, `verifier/*.json` and `agent/trajectory.json` under a jobs
directory, plus `task.toml` for task metadata, and writes only to its own
`--output-dir`. It never modifies a jobs directory or the task tree.

Imported from `MDArena_eval/v1/analysis`, where it was built as a prototype for
an in-repo CLI. See "Planned work" for what still differs from that goal.

## Running it

```bash
pip install -r requirements.txt        # pandas, numpy, matplotlib, tabulate

python -m analysis.cli \
  --jobs-root ../MDArena_eval/v2/Gemini/3.5-flash/jobs \
  --tasks-dir ./tasks \
  --trials 3 \
  --ks 1,2,3 \
  --agent-label gemini-3.5-flash \
  --output-dir ./output/gemini-3.5-flash
```

Writes `report.md`, `report.html` (self-contained, figures inlined as base64),
`figures/*.png` and `tables/*.csv`. Safe to re-run at any time, including while
a sweep is still in flight - it always reads current state.

### Several runs at once

A run is not always one directory: an Opus 5 sweep batched around the
subscription cap is four configs times three replicates. Declare the set in a
manifest instead of retyping twelve `--jobs-root` flags, where missing one
fails silently as a short task count:

```toml
# MDArena_eval/v2/runs.toml -- relative paths resolve against this file
[[run]]
label   = "gemini-3.5-flash"
version = "v0.2"
jobs    = ["Gemini/3.5-flash/jobs"]

[[run]]
label   = "claude-opus-5"
jobs    = ["Claude_Code/Opus-5/jobs/batch1", "Claude_Code/Opus-5/jobs/batch2"]
trials  = 3        # optional, overrides --trials for this run
```

```bash
python -m analysis.cli --manifest ../MDArena_eval/v2/runs.toml \
  --tasks-dir ./tasks --ks 1,2,3 --output-dir ../MDArena_eval/v2/analysis
```

Each run is analysed in turn into `<output-dir>/<label>/`. Statistics are still
computed one run at a time -- head-to-head comparison across runs is the next
piece of work. Commit the manifest: it is the provenance record saying which
directories produced a given figure.

Useful flags: `--jobs-root` takes the directory *containing* timestamped run dirs
(e.g. `.../jobs`, not `.../jobs/2026-08-22__22-20-04`) and repeats, to pool a
run split across several of them; `--trials/-n` caps attempts per task (earliest first, tasks with
fewer are kept and flagged); `--ks` sets the pass@k columns;
`--no-trajectory` skips trajectory parsing, which is the slow part.

## The modules

One pipeline, one stage per file. Data flows top to bottom.

```
loader -> aggregate -> plots -> report / report_html
   ^          ^
task_meta  trajectory
```

| Module | Lines | Role |
|---|---|---|
| `manifest.py` | 101 | Parse a run manifest into labelled sets of jobs roots |
| `loader.py` | 277 | Find trial directories, parse each into flat records, build the trials and criteria frames, and select the first N attempts per task |
| `task_meta.py` | 56 | Read `task.toml` for category, difficulty, task type |
| `trajectory.py` | 97 | Summarise `agent/trajectory.json` into step and tool-use counts |
| `aggregate.py` | 319 | Every statistic: overall, per task, by group, pass@k, reliability, criteria |
| `plots.py` | 317 | Matplotlib figures, and the colour constants they use |
| `report.py` | 254 | Render the Markdown report |
| `report_html.py` | 606 | Render the standalone HTML report |
| `cli.py` | 206 | Argument parsing; wires the stages together |

`aggregate.py` is where the numbers are defined and is the file to read first.
`cli.py` shows the whole flow in one screen and is the file to read second.

## Gotchas, learned the hard way

- **Do not join on `task_name`.** It mirrors `task.toml`'s `[task].name`, which
  carries the numeric prefix only for tasks 01-19. `loader.py` derives
  `task_id` from the basename of `result["task_id"]["path"]`, which always
  matches the task directory. Key new data on that.
- **An errored trial is a data point, not a gap.** A trial that timed out or
  crashed still scores - Harbor runs the verifier on whatever the agent left.
  Every aggregate reports an *adjusted* view (error counts as 0) and a
  *conditional* view (graded trials only). Pick one deliberately; do not
  average them.
- **Category tables average per-task means**, so a 13-task category cannot
  drown a 1-task one. Several categories hold exactly one task - the report
  flags them. Read those rows as one data point.
- **Categories are never hardcoded.** Re-categorise freely in `task.toml` and
  re-run; no code change needed. Difficulty ordering is the one exception,
  fixed once in `task_meta.DIFFICULTY_ORDER`.
- **Scores are not comparable across dataset versions.** v0.1 and v0.2 differ
  after the correctness reweighting. Do not pool them.

## Planned work

- **Multi-model comparison.** `--manifest` analyses several runs, but each in
  isolation. The paper needs head-to-head tables and figures, which means a
  model column carried through the aggregates.
- **`metrics.csv`.** pass@k, pass^k and means per model, with paired bootstrap
  confidence intervals over tasks. With 50 tasks and n=3, unpaired error bars
  hide every real difference.
- **Console script.** Wire into `pyproject.toml` as `mdarena analyze`.
- **Tests.** None yet. The loader, the dedup rule and replicate indexing are
  where a silent wrong number would come from.
