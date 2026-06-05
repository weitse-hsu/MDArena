"""CSV/table deterministic checks."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from .models import CheckResult
from .utils import (
    _absolute_tolerance,
    _agent_path,
    _case_path,
    _float,
    _read_csv,
    _required_columns,
    _required_str,
)


def check_csv_numeric_matches(
    check: dict[str, Any],
    *,
    agent_output_dir: Path,
    case_dir: Path,
) -> CheckResult:
    actual_rel = _required_str(check, "actual")
    reference_rel = _required_str(check, "reference")
    columns = check.get("columns")
    if not isinstance(columns, list) or not all(isinstance(column, str) for column in columns):
        msg = "csv_numeric_matches.columns must be a list of strings"
        raise ValueError(msg)

    actual_path = _agent_path(agent_output_dir, actual_rel)
    reference_path = _case_path(case_dir, reference_rel)
    if not actual_path.is_file():
        return CheckResult(type="csv_numeric_matches", passed=False, feedback=f"Missing {actual_rel}")
    if not reference_path.is_file():
        return CheckResult(
            type="csv_numeric_matches",
            passed=False,
            feedback=f"Missing {reference_rel}",
        )

    actual_table = _read_csv(actual_path)
    reference_table = _read_csv(reference_path)
    for label, table in (("actual", actual_table), ("reference", reference_table)):
        error = _required_columns(table, columns, label)
        if error:
            return CheckResult(type="csv_numeric_matches", passed=False, feedback=error)
    actual_rows = actual_table.rows
    reference_rows = reference_table.rows
    if len(actual_rows) != len(reference_rows):
        return CheckResult(
            type="csv_numeric_matches",
            passed=False,
            feedback=f"Row count mismatch: actual={len(actual_rows)}, reference={len(reference_rows)}",
        )

    tolerance = _absolute_tolerance(check)
    max_abs_error = 0.0
    worst: dict[str, Any] | None = None
    for row_index, (actual, reference) in enumerate(zip(actual_rows, reference_rows), 1):
        for column in columns:
            actual_value = _float(actual[column], column=column, row_index=row_index)
            reference_value = _float(reference[column], column=column, row_index=row_index)
            error = abs(actual_value - reference_value)
            if error > max_abs_error:
                max_abs_error = error
                worst = {
                    "row": row_index,
                    "column": column,
                    "actual": actual_value,
                    "reference": reference_value,
                    "abs_error": error,
                }
            if error > tolerance:
                return CheckResult(
                    type="csv_numeric_matches",
                    passed=False,
                    feedback=f"Column {column!r} row {row_index} exceeds tolerance",
                    details={"tolerance": tolerance, "worst": worst},
                )

    return CheckResult(
        type="csv_numeric_matches",
        passed=True,
        feedback="CSV numeric values match reference",
        details={"tolerance": tolerance, "max_abs_error": max_abs_error, "worst": worst},
    )


def _row_key(row: dict[str, str], key_columns: list[str], numeric_columns: set[str]) -> tuple[str, ...]:
    key = []
    for column in key_columns:
        value = row[column].strip()
        if column in numeric_columns:
            value = f"{float(value):.12g}"
        key.append(value)
    return tuple(key)


def check_csv_rows_match(
    check: dict[str, Any],
    *,
    agent_output_dir: Path,
    case_dir: Path,
) -> CheckResult:
    actual_rel = _required_str(check, "actual")
    reference_rel = _required_str(check, "reference")
    key_columns = check.get("key_columns")
    numeric_columns = check.get("numeric_columns")
    text_columns = check.get("text_columns")
    if not isinstance(key_columns, list) or not all(isinstance(item, str) for item in key_columns):
        msg = "csv_rows_match.key_columns must be a list of strings"
        raise ValueError(msg)
    if not isinstance(numeric_columns, list) or not all(
        isinstance(item, str) for item in numeric_columns
    ):
        msg = "csv_rows_match.numeric_columns must be a list of strings"
        raise ValueError(msg)
    if not isinstance(text_columns, list) or not all(isinstance(item, str) for item in text_columns):
        msg = "csv_rows_match.text_columns must be a list of strings"
        raise ValueError(msg)

    columns = list(dict.fromkeys([*key_columns, *numeric_columns, *text_columns]))
    actual_path = _agent_path(agent_output_dir, actual_rel)
    reference_path = _case_path(case_dir, reference_rel)
    if not actual_path.is_file():
        return CheckResult(type="csv_rows_match", passed=False, feedback=f"Missing {actual_rel}")
    if not reference_path.is_file():
        return CheckResult(type="csv_rows_match", passed=False, feedback=f"Missing {reference_rel}")

    actual_table = _read_csv(actual_path)
    reference_table = _read_csv(reference_path)
    for label, table in (("actual", actual_table), ("reference", reference_table)):
        error = _required_columns(table, columns, label)
        if error:
            return CheckResult(type="csv_rows_match", passed=False, feedback=error)
    actual_rows = actual_table.rows
    reference_rows = reference_table.rows

    numeric_set = set(numeric_columns)
    actual_by_key = {_row_key(row, key_columns, numeric_set): row for row in actual_rows}
    reference_by_key = {_row_key(row, key_columns, numeric_set): row for row in reference_rows}
    if not bool(check.get("allow_duplicates", True)):
        if len(actual_by_key) != len(actual_rows):
            return CheckResult(
                type="csv_rows_match",
                passed=False,
                feedback="Duplicate actual row keys found",
            )
        if len(reference_by_key) != len(reference_rows):
            return CheckResult(
                type="csv_rows_match",
                passed=False,
                feedback="Duplicate reference row keys found",
            )

    missing = [key for key in sorted(reference_by_key) if key not in actual_by_key]
    unexpected = [key for key in sorted(actual_by_key) if key not in reference_by_key]
    if missing or unexpected:
        return CheckResult(
            type="csv_rows_match",
            passed=False,
            feedback=f"CSV row-key mismatch: {len(missing)} missing, {len(unexpected)} unexpected",
            details={"missing": missing, "unexpected": unexpected},
        )

    tolerance = _absolute_tolerance(check)
    max_abs_error = 0.0
    worst: dict[str, Any] | None = None
    for key, reference in reference_by_key.items():
        actual = actual_by_key[key]
        for column in text_columns:
            if actual[column].strip() != reference[column].strip():
                return CheckResult(
                    type="csv_rows_match",
                    passed=False,
                    feedback=f"Text mismatch for key {key}, column {column!r}",
                    details={
                        "key": key,
                        "column": column,
                        "actual": actual[column],
                        "reference": reference[column],
                    },
                )
        for column in numeric_columns:
            actual_value = _float(actual[column], column=column, row_index=0)
            reference_value = _float(reference[column], column=column, row_index=0)
            error = abs(actual_value - reference_value)
            if error > max_abs_error:
                max_abs_error = error
                worst = {
                    "key": key,
                    "column": column,
                    "actual": actual_value,
                    "reference": reference_value,
                    "abs_error": error,
                }
            if not math.isfinite(error) or error > tolerance:
                return CheckResult(
                    type="csv_rows_match",
                    passed=False,
                    feedback=f"Numeric mismatch for key {key}, column {column!r}",
                    details={"tolerance": tolerance, "worst": worst},
                )

    return CheckResult(
        type="csv_rows_match",
        passed=True,
        feedback="CSV rows match reference",
        details={"tolerance": tolerance, "max_abs_error": max_abs_error, "worst": worst},
    )
