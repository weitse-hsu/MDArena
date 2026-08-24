"""Shared pytest configuration.

The task-authoring scripts are standard-library only by design, so a
contributor working on tasks can run the suite without installing pandas,
matplotlib and the rest. The analysis package does need them, and an
uninstalled dependency would otherwise fail *collection* with an ImportError
that aborts the whole run rather than skipping the affected modules. CI
installs them (`requirements-dev.txt`), so this never fires there.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_ANALYSIS_DEPS = ("pandas", "numpy", "matplotlib", "tabulate")

_missing = [m for m in _ANALYSIS_DEPS if importlib.util.find_spec(m) is None]

collect_ignore = sorted(p.name for p in Path(__file__).parent.glob("test_analysis_*.py")) if _missing else []

if _missing:
    import warnings

    warnings.warn(
        f"Skipping the analysis tests: {', '.join(_missing)} not installed. Install requirements-dev.txt to run them.",
        stacklevel=1,
    )
