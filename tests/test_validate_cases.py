"""Unit tests for scripts/validate_cases.py."""

import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from jsonschema.exceptions import ValidationError

import validate_cases

REPO_ROOT = Path(__file__).resolve().parents[1]
CASE_SCHEMA = REPO_ROOT / "benchmark" / "schemas" / "case.schema.yaml"
RUBRIC_SCHEMA = REPO_ROOT / "benchmark" / "schemas" / "rubric.schema.yaml"
TAGS_FILE = REPO_ROOT / "benchmark" / "tags.yaml"


def _write_yaml(path, data):
    path.write_text(yaml.dump(data))
    return path


def _minimal_case(tmp_path, **overrides):
    data = {
        "id": "0001_test", "title": "T", "status": "draft", "difficulty": "easy",
        "description": "D", "tags": {"system": ["protein"], "protocol": ["classical_md"],
                                     "task": ["analysis"], "tool": ["gromacs"]},
        "inputs": [{"path": "i.xtc", "type": "trajectory"}],
        "deliverables": [{"path": "o.xvg", "type": "data_file"}],
        "author": "A", "reviewers": [],
    }
    data.update(overrides)
    return _write_yaml(tmp_path / "case.yaml", data)


def _minimal_rubric(tmp_path):
    data = {
        "case_id": "0001_test",
        "scoring": {"total_points": 100},
        "subtasks": [{"id": "t1", "weight": 1.0, "description": "Do it."}],
    }
    return _write_yaml(tmp_path / "rubric.yaml", data)


@pytest.fixture()
def case_dir(tmp_path):
    d = tmp_path / "cases" / "0001_test"
    (d / "checks").mkdir(parents=True)
    _minimal_case(d)
    _minimal_rubric(d)
    (d / "prompt.md").write_text("# Prompt\n")
    (d / "checks" / "check.py").write_text("")
    return d


def _patch_main(cases_dir):
    return patch.multiple(
        "validate_cases",
        CASES_DIR=str(cases_dir),
        SCHEMAS_DIR=str(REPO_ROOT / "benchmark" / "schemas"),
        TAGS_FILE=str(TAGS_FILE),
    )


# --- validate_case ---

def test_validate_case_passes_for_valid_yaml(tmp_path):
    validate_cases.validate_case(str(_minimal_case(tmp_path)), str(CASE_SCHEMA))


def test_validate_case_raises_for_invalid_status(tmp_path):
    f = _minimal_case(tmp_path, status="oops")
    with pytest.raises(ValidationError):
        validate_cases.validate_case(str(f), str(CASE_SCHEMA))


# --- validate_tags ---

def test_validate_tags_returns_empty_for_valid_tags(tmp_path):
    assert validate_cases.validate_tags(str(_minimal_case(tmp_path)), str(TAGS_FILE)) == []


def test_validate_tags_catches_invalid_axis(tmp_path):
    f = _minimal_case(tmp_path)
    data = yaml.safe_load(f.read_text())
    data["tags"]["bad_axis"] = ["protein"]
    f.write_text(yaml.dump(data))
    errors = validate_cases.validate_tags(str(f), str(TAGS_FILE))
    assert len(errors) == 1 and "bad_axis" in errors[0]


def test_validate_tags_catches_invalid_value(tmp_path):
    f = _minimal_case(tmp_path)
    data = yaml.safe_load(f.read_text())
    data["tags"]["system"] = ["not_a_system"]
    f.write_text(yaml.dump(data))
    errors = validate_cases.validate_tags(str(f), str(TAGS_FILE))
    assert len(errors) == 1 and "not_a_system" in errors[0]


def test_validate_tags_handles_empty_yaml_without_crash(tmp_path):
    # Regression: load_yaml returns None for empty files; guard with `or {}`
    f = tmp_path / "case.yaml"
    f.write_text("")
    assert validate_cases.validate_tags(str(f), str(TAGS_FILE)) == []


# --- validate_case_layout ---

def test_validate_case_layout_passes_for_complete_dir(case_dir):
    assert validate_cases.validate_case_layout(str(case_dir)) == []


def test_validate_case_layout_catches_missing_required_file(case_dir):
    (case_dir / "prompt.md").unlink()
    errors = validate_cases.validate_case_layout(str(case_dir))
    assert any("prompt.md" in e for e in errors)


def test_validate_case_layout_catches_missing_checks_dir(case_dir):
    shutil.rmtree(str(case_dir / "checks"))
    errors = validate_cases.validate_case_layout(str(case_dir))
    assert any("checks" in e for e in errors)


def test_validate_case_layout_catches_missing_check_py(case_dir):
    (case_dir / "checks" / "check.py").unlink()
    errors = validate_cases.validate_case_layout(str(case_dir))
    assert any("check.py" in e for e in errors)


# --- main ---

def test_main_returns_0_for_valid_case(case_dir):
    with _patch_main(case_dir.parent):
        assert validate_cases.main() == 0


def test_main_returns_1_for_incomplete_case(tmp_path):
    (tmp_path / "cases" / "0001_bad").mkdir(parents=True)
    with _patch_main(tmp_path / "cases"):
        assert validate_cases.main() == 1


def test_main_returns_1_when_schema_missing(tmp_path):
    (tmp_path / "cases").mkdir()
    with patch.multiple("validate_cases", CASES_DIR=str(tmp_path / "cases"),
                        SCHEMAS_DIR=str(tmp_path / "no_schemas")):
        assert validate_cases.main() == 1


def test_main_returns_1_not_crash_for_malformed_yaml(case_dir):
    # Regression: yaml.YAMLError was uncaught, crashing the script
    (case_dir / "case.yaml").write_text("key: [unclosed\n")
    with _patch_main(case_dir.parent):
        assert validate_cases.main() == 1
