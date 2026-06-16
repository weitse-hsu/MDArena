"""Unit tests for scripts/validate_cases.py."""

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

import validate_cases

QUESTION_ID = "1_test_question"


# ------------------------------------------------------------------ #
#  Helpers                                                             #
# ------------------------------------------------------------------ #

def _write_yaml(path: Path, data: dict) -> Path:
    path.write_text(yaml.dump(data))
    return path


def _make_input_file(question_dir: Path, name: str = "input.txt") -> Path:
    f = question_dir / name
    f.write_text("data")
    return f


def _minimal_ques(question_dir: Path, **overrides) -> Path:
    """Write a minimal valid ques.yaml and create its source input file."""
    _make_input_file(question_dir)
    data = {
        "id": question_dir.name,
        "title": "Test question",
        "prompt": "Do something.",
        "inputs": [
            {
                "source_path": "input.txt",
                "sandbox_path": "inputs/input.txt",
                "type": "text file",
                "description": "An input file.",
            }
        ],
        "deliverables": [
            {
                "sandbox_path": "outputs/result.txt",
                "type": "text file",
                "description": "The result.",
            }
        ],
        "environment": {"docker_image": "test_image"},
        "author": "Tester",
    }
    data.update(overrides)
    return _write_yaml(question_dir / "ques.yaml", data)


def _minimal_eval(question_dir: Path, **overrides) -> Path:
    """Write a minimal valid eval.yaml."""
    data = {
        "version": 1,
        "case_id": question_dir.name,
        "checks": [{"type": "file_exists", "path": "outputs/result.txt"}],
    }
    data.update(overrides)
    return _write_yaml(question_dir / "eval.yaml", data)


@pytest.fixture()
def question_dir(tmp_path):
    """A fully valid question directory under tmp_path.

    ROOT is patched to tmp_path for the duration of each test so that
    _input_source_exists accepts files in the temp directory.
    """
    d = tmp_path / QUESTION_ID
    d.mkdir()
    _minimal_ques(d)
    _minimal_eval(d)
    with patch.object(validate_cases, "ROOT", tmp_path):
        yield d


# ------------------------------------------------------------------ #
#  _validate_question                                                  #
# ------------------------------------------------------------------ #

class TestValidateQuestion:

    def test_valid_question_passes(self, question_dir):
        assert validate_cases._validate_question(question_dir / "ques.yaml") == []

    def test_non_mapping_yaml_rejected(self, question_dir):
        (question_dir / "ques.yaml").write_text("- just a list\n")
        errors = validate_cases._validate_question(question_dir / "ques.yaml")
        assert any("mapping" in e for e in errors)

    @pytest.mark.parametrize("key", [
        "id", "title", "prompt", "inputs", "deliverables", "environment", "author"
    ])
    def test_missing_required_key(self, question_dir, key):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        del data[key]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any(key in e for e in errors)

    def test_id_not_matching_directory_name(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["id"] = "wrong_id"
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("does not match directory name" in e for e in errors)

    def test_empty_title_fails(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["title"] = ""
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("title" in e for e in errors)

    def test_empty_prompt_fails(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["prompt"] = ""
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("prompt" in e for e in errors)

    def test_missing_docker_image(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["environment"] = {}
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("docker_image" in e for e in errors)

    # inputs -------------------------------------------------------

    def test_empty_inputs_list_fails(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["inputs"] = []
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("inputs" in e for e in errors)

    def test_input_source_path_does_not_exist(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["inputs"][0]["source_path"] = "nonexistent.txt"
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("source_path" in e for e in errors)

    def test_input_sandbox_path_must_start_with_inputs(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["inputs"][0]["sandbox_path"] = "uploads/file.txt"
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("inputs/" in e for e in errors)

    def test_input_absolute_sandbox_path_rejected(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["inputs"][0]["sandbox_path"] = "/absolute/path.txt"
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("sandbox_path" in e for e in errors)

    def test_input_missing_type(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        del data["inputs"][0]["type"]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("type" in e and "input" in e for e in errors)

    def test_input_missing_description(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        del data["inputs"][0]["description"]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("description" in e and "input" in e for e in errors)

    # deliverables -------------------------------------------------

    def test_deliverable_sandbox_path_must_start_with_outputs(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["deliverables"][0]["sandbox_path"] = "results/out.txt"
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("outputs/" in e for e in errors)

    def test_deliverable_absolute_sandbox_path_rejected(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["deliverables"][0]["sandbox_path"] = "/absolute/result.txt"
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("sandbox_path" in e for e in errors)

    def test_deliverable_missing_type(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        del data["deliverables"][0]["type"]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("type" in e and "deliverable" in e for e in errors)

    def test_deliverable_missing_description(self, question_dir):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        del data["deliverables"][0]["description"]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_question(path)
        assert any("description" in e and "deliverable" in e for e in errors)

    # eval.yaml ----------------------------------------------------

    def test_missing_eval_yaml_is_an_error(self, question_dir):
        (question_dir / "eval.yaml").unlink()
        errors = validate_cases._validate_question(question_dir / "ques.yaml")
        assert any("eval.yaml" in e for e in errors)


# ------------------------------------------------------------------ #
#  _validate_eval                                                      #
# ------------------------------------------------------------------ #

class TestValidateEval:

    def test_valid_eval_passes(self, question_dir):
        errors = validate_cases._validate_eval(
            question_dir / "eval.yaml",
            expected_case_id=QUESTION_ID,
            deliverable_paths={"outputs/result.txt"},
        )
        assert errors == []

    def test_non_mapping_yaml_rejected(self, question_dir):
        (question_dir / "eval.yaml").write_text("- just a list\n")
        errors = validate_cases._validate_eval(question_dir / "eval.yaml")
        assert any("mapping" in e for e in errors)

    def test_wrong_version(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        data["version"] = 2
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(path)
        assert any("version" in e for e in errors)

    def test_missing_case_id(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        del data["case_id"]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(path)
        assert any("case_id" in e for e in errors)

    def test_case_id_mismatch(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        data["case_id"] = "some_other_question"
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(path, expected_case_id=QUESTION_ID)
        assert any("does not match question id" in e for e in errors)

    def test_empty_checks_fails(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        data["checks"] = []
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(path)
        assert any("checks" in e for e in errors)

    def test_unknown_check_type(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        data["checks"] = [{"type": "magic_check"}]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(path)
        assert any("magic_check" in e for e in errors)

    def test_file_exists_path_not_in_deliverables(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        data["checks"] = [{"type": "file_exists", "path": "outputs/unlisted.txt"}]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(
            path, deliverable_paths={"outputs/result.txt"}
        )
        assert any("unlisted.txt" in e for e in errors)

    def test_gro_check_validates_structure_field(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        data["checks"] = [{"type": "gro_contains_protein", "structure": "outputs/unlisted.gro"}]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(
            path, deliverable_paths={"outputs/result.txt"}
        )
        assert any("unlisted.gro" in e for e in errors)

    def test_custom_check_not_validated_against_deliverables(self, question_dir):
        path = question_dir / "eval.yaml"
        data = yaml.safe_load(path.read_text())
        data["checks"] = [{"type": "custom", "command": ["python3", "check.py"]}]
        path.write_text(yaml.dump(data))
        errors = validate_cases._validate_eval(
            path, deliverable_paths={"outputs/result.txt"}
        )
        assert errors == []


# ------------------------------------------------------------------ #
#  main                                                                #
# ------------------------------------------------------------------ #

class TestMain:

    def test_returns_0_for_valid_question(self, question_dir, tmp_path):
        with patch.object(validate_cases, "QUESTIONS_DIR", tmp_path):
            assert validate_cases.main() == 0

    def test_returns_1_when_no_questions_found(self, tmp_path):
        with patch.object(validate_cases, "QUESTIONS_DIR", tmp_path):
            assert validate_cases.main() == 1

    def test_returns_1_for_stray_directory(self, question_dir, tmp_path):
        (tmp_path / "stray_dir").mkdir()
        with patch.object(validate_cases, "QUESTIONS_DIR", tmp_path):
            assert validate_cases.main() == 1

    def test_returns_1_for_invalid_question(self, question_dir, tmp_path):
        path = question_dir / "ques.yaml"
        data = yaml.safe_load(path.read_text())
        data["title"] = ""
        path.write_text(yaml.dump(data))
        with patch.object(validate_cases, "QUESTIONS_DIR", tmp_path):
            assert validate_cases.main() == 1

    def test_returns_1_for_duplicate_ids(self, question_dir, tmp_path):
        d2 = tmp_path / "2_another_dir"
        d2.mkdir()
        _make_input_file(d2)
        _write_yaml(d2 / "ques.yaml", {
            "id": QUESTION_ID,  # same id as question_dir — duplicate
            "title": "Another question",
            "prompt": "Do something else.",
            "inputs": [{"source_path": "input.txt", "sandbox_path": "inputs/input.txt",
                        "type": "text", "description": "Input."}],
            "deliverables": [{"sandbox_path": "outputs/result.txt",
                              "type": "text", "description": "Result."}],
            "environment": {"docker_image": "test_image"},
            "author": "Tester",
        })
        _minimal_eval(d2)
        with patch.object(validate_cases, "QUESTIONS_DIR", tmp_path):
            assert validate_cases.main() == 1
