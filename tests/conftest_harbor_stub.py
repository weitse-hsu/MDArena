"""A stand-in for the Harbor package, which the analysis tooling never depends on.

`collect` and `repair_trajectories` rebuild a missing `trajectory.json` using
Harbor's own converter, so a repaired trajectory is byte-comparable with one
Harbor wrote itself. Harbor is the thing that *produced* the runs, not
something analysis needs, so it is not an install dependency and is absent
from CI -- which is exactly why both modules import it lazily and degrade to a
status string rather than raising.

These helpers let a test drive either side of that: `install_harbor_stub`
makes the import succeed and control what the converter does, and its absence
exercises the `no-harbor` path for free.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path


class FakeTrajectory:
    def __init__(self, doc: dict):
        self._doc = doc

    def to_json_dict(self) -> dict:
        return self._doc

    def __bool__(self) -> bool:
        # The real converter returns something falsy when there is nothing to
        # convert, and both call sites treat that as `convert-failed`.
        return bool(self._doc)


def install_harbor_stub(monkeypatch, *, session_dirs=None, convert=None):
    """Put a minimal `harbor.agents.installed.claude_code.ClaudeCode` on sys.path.

    `session_dirs` and `convert` are callables receiving the agent dir and the
    chosen session dir respectively; either may raise to exercise the error
    branches.
    """

    def default_session_dirs(agent_dir):
        root = Path(agent_dir) / "sessions" / "projects"
        return sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []

    def default_convert(self, session_dir):
        return FakeTrajectory({"schema_version": "ATIF-v1.7", "steps": [{"n": 1}], "source": str(session_dir)})

    class ClaudeCode:
        _session_dirs = staticmethod(session_dirs or default_session_dirs)
        _convert_events_to_trajectory = convert or default_convert

    module = types.ModuleType("harbor.agents.installed.claude_code")
    module.ClaudeCode = ClaudeCode

    for name in ("harbor", "harbor.agents", "harbor.agents.installed"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "harbor.agents.installed.claude_code", module)
    return ClaudeCode


def write_session_store(trial_dir: Path, *, projects: dict[str, str] | None = None) -> Path:
    """A Claude Code session store under `agent/sessions/projects/<project>/`."""
    projects = {"-app": "session-a"} if projects is None else projects
    root = trial_dir / "agent" / "sessions" / "projects"
    for project, session in projects.items():
        d = root / project
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{session}.jsonl").write_text('{"type":"user","content":"hi"}\n')
    return root
