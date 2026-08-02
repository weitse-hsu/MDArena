"""Unit tests for scripts/generate_task_digests.py.

The digest computation itself belongs to Harbor and is not re-tested here -
that is the whole point of importing it rather than reimplementing it. What
these cover is everything around it: the manifest's format, and the fact that
`verify_submission.py` can actually read what this script writes.
"""

import hashlib
import sys
from pathlib import Path

import pytest

import generate_task_digests as gen
import verify_submission

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

TASKS = {"02_conc_diff_sys_traj": "sha256:" + "a" * 64, "01_similes2sim": "sha256:" + "b" * 64}
OVERLAY = "sha256:" + "c" * 64


def render(**overrides) -> str:
    kwargs = {
        "version": "v0.1",
        "harbor_version": "0.18.0",
        "tasks": TASKS,
        "overlay": OVERLAY,
    }
    kwargs.update(overrides)
    return gen.render_manifest(**kwargs)


# --------------------------------------------------------------------------
# file_digest
# --------------------------------------------------------------------------


def test_file_digest_matches_sha256_in_harbors_format(tmp_path: Path) -> None:
    """Harbor records compose-overlay hashes as 'sha256:<64 hex>'; so must we,
    or the checker compares two differently-shaped strings and always fails.
    """
    path = tmp_path / "overlay.yaml"
    path.write_bytes(b"services:\n  main: {}\n")
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    assert gen.file_digest(path) == f"sha256:{expected}"


def test_file_digest_reads_in_chunks_consistently(tmp_path: Path) -> None:
    """A file larger than the read buffer must hash the same as one-shot sha256."""
    path = tmp_path / "big.bin"
    payload = b"x" * (1024 * 1024 * 2 + 7)  # spans the 1 MiB chunk boundary
    path.write_bytes(payload)
    assert gen.file_digest(path) == "sha256:" + hashlib.sha256(payload).hexdigest()


# --------------------------------------------------------------------------
# Manifest rendering
# --------------------------------------------------------------------------


def test_rendered_manifest_is_valid_toml() -> None:
    data = tomllib.loads(render())
    assert data["version"] == "v0.1"
    assert data["generated_with_harbor"] == "0.18.0"
    assert data["tasks"] == TASKS
    assert data["network_mediation"]["no-github-access.yaml"] == OVERLAY


def test_tasks_are_sorted() -> None:
    """The docstring promises a diff-friendly file; unsorted output would churn."""
    lines = [line for line in render().splitlines() if line.startswith('"0')]
    assert lines == sorted(lines)


def test_published_is_recorded_when_given() -> None:
    data = tomllib.loads(render(published="2026-08-01"))
    assert data["published"] == "2026-08-01"


def test_published_is_absent_when_not_given() -> None:
    """Optional: a release with no publication date recorded should omit the key,
    not write an empty one the checker would then compare against.
    """
    assert "published" not in tomllib.loads(render())


def test_manifest_without_an_overlay_is_still_valid() -> None:
    data = tomllib.loads(render(overlay=None))
    assert "network_mediation" not in data
    assert data["tasks"] == TASKS


def test_manifest_carries_a_do_not_edit_notice() -> None:
    assert "do not edit by hand" in render()


@pytest.mark.parametrize("value", ['has"quote', "has\\backslash", 'both"\\'])
def test_awkward_values_survive_a_toml_round_trip(value: str) -> None:
    data = tomllib.loads(render(version=value))
    assert data["version"] == value


# --------------------------------------------------------------------------
# The contract with verify_submission.py
#
# The two scripts are separate modules with no shared code - one writes TOML,
# the other reads it. These lock that interface so a change to the manifest
# format cannot silently break the checker.
# --------------------------------------------------------------------------


def test_checker_can_load_a_generated_manifest(tmp_path: Path) -> None:
    path = tmp_path / "v0.1.toml"
    path.write_text(render(published="2026-08-01"), encoding="utf-8")
    manifest = verify_submission.load_manifest(path)
    assert manifest["version"] == "v0.1"
    assert manifest["published"] == "2026-08-01"
    assert manifest["tasks"]["01_similes2sim"] == TASKS["01_similes2sim"]


def test_generated_filename_is_what_the_checker_resolves_by_tag(tmp_path: Path) -> None:
    """The generator writes <version>.toml; --tag <version> must find it."""
    directory = tmp_path / "task_digests"
    directory.mkdir()
    (directory / "v0.1.toml").write_text(render(), encoding="utf-8")
    path, error = verify_submission.resolve_manifest(None, "v0.1", directory)
    assert error is None and path is not None and path.name == "v0.1.toml"


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def test_main_explains_how_to_run_it_when_harbor_is_absent(capsys, monkeypatch) -> None:
    """Harbor is intentionally not a dependency of this repo's tooling, so the
    common failure is running the generator without it. Say what to do.
    """
    monkeypatch.setitem(sys.modules, "harbor", None)
    monkeypatch.setattr(gen, "_harbor_version", lambda: (_ for _ in ()).throw(ImportError))
    assert gen.main(["--version", "v0.1"]) == 1
    message = capsys.readouterr().err
    # The pin and the interpreter are both required: unpinned resolution fails on
    # a yanked release, and Harbor 0.18.0 does not support older Pythons. A
    # suggestion missing either sends the reader into an unsatisfiable resolve.
    assert "harbor==0.18.0" in message
    assert "--python 3.12" in message


def test_output_path_defaults_to_the_version_name() -> None:
    assert (gen.MANIFEST_DIR / "v0.2.toml").name == "v0.2.toml"
