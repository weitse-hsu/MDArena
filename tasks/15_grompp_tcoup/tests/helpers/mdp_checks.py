from __future__ import annotations

from pathlib import Path


def _normalize_key(value: str) -> str:
    return value.strip().lower()


def _normalize_value(value: str) -> str:
    return " ".join(value.strip().split())


def parse_mdp_settings(path: Path) -> dict[str, str]:
    assert path.is_file(), f"Missing MDP file: {path}"
    settings = {}
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.split(";", 1)[0].strip()
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = _normalize_key(key)
        if key:
            settings[key] = _normalize_value(value)
    return settings


def assert_mdp_settings(path: Path, expected: dict[str, str]) -> None:
    actual = parse_mdp_settings(path)
    missing = []
    mismatched = []
    for key, expected_value in expected.items():
        actual_value = actual.get(_normalize_key(key))
        if actual_value is None:
            missing.append(key)
        elif actual_value != _normalize_value(expected_value):
            mismatched.append((key, expected_value, actual_value))
    assert not missing and not mismatched, (
        f"MDP setting mismatch: missing={missing}, mismatched={mismatched}"
    )
