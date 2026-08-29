"""Declare which job directories belong to which run, in a file.

`--jobs-root` works when a run is one directory. It stops working when one is
not: a Claude Opus 5 sweep batched around the subscription's five-hour cap is
four configs times three replicates, twelve directories that are collectively
*one* model's results. Retyping twelve flags is error-prone in a way that fails
silently -- miss one and you get 46 tasks instead of 50, with nothing to say so.

So the set is written down instead:

    [[run]]
    label = "gemini-3.5-flash"
    jobs  = ["v2/Gemini/3.5-flash/jobs"]

    [[run]]
    label   = "claude-opus-5"
    jobs    = ["v2/Claude_Code/Opus-5/jobs/batch1",
               "v2/Claude_Code/Opus-5/jobs/batch2"]
    trials  = 3            # optional, overrides --trials for this run
    version = "v0.2.0"       # optional, free-form provenance note

Relative `jobs` paths resolve against the manifest's own directory, not the
working directory, so a committed manifest keeps working from anywhere. The
file doubles as the provenance record for a figure: which runs produced it is
in version control rather than in somebody's shell history.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib  # Python >= 3.11
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]


@dataclass(frozen=True)
class Run:
    """One labelled collection of jobs roots to analyse together."""

    label: str
    jobs_roots: list[Path]
    trials: int | None = None
    version: str | None = None


def load_manifest(path: Path | str) -> list[Run]:
    """Parse a run manifest into `Run` records, or raise `ValueError` saying why.

    Every failure is reported against the manifest path and the offending
    label, because the alternative -- a silently empty or short run -- looks
    exactly like a model that scored badly.
    """
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"manifest not found: {path}")
    try:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{path}: not valid TOML -- {exc}") from exc

    entries = doc.get("run")
    if not entries:
        raise ValueError(f"{path}: no [[run]] entries")
    if not isinstance(entries, list):
        raise ValueError(f"{path}: `run` must be a table array -- write [[run]], not [run]")

    base = path.parent
    runs: list[Run] = []
    seen: set[str] = set()
    for i, entry in enumerate(entries, 1):
        label = entry.get("label")
        if not label:
            raise ValueError(f"{path}: [[run]] #{i} has no `label`")
        if label in seen:
            raise ValueError(f"{path}: duplicate label {label!r} -- labels name output directories")
        seen.add(label)

        jobs = entry.get("jobs")
        if not jobs:
            raise ValueError(f"{path}: run {label!r} has no `jobs`")
        if isinstance(jobs, str):
            jobs = [jobs]

        roots: list[Path] = []
        for j in jobs:
            root = Path(j)
            root = root if root.is_absolute() else (base / root)
            if not root.is_dir():
                raise ValueError(f"{path}: run {label!r} lists a missing jobs root: {root}")
            roots.append(root.resolve())

        trials = entry.get("trials")
        if trials is not None and (not isinstance(trials, int) or trials < 1):
            raise ValueError(f"{path}: run {label!r} has `trials` = {trials!r}, expected a positive integer")

        runs.append(Run(label=label, jobs_roots=roots, trials=trials, version=entry.get("version")))
    return runs
