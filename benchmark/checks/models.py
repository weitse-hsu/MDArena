"""Shared checker data models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CheckResult:
    type: str
    passed: bool
    feedback: str
    details: dict[str, Any] | None = None

    def to_json(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "passed": self.passed,
            "feedback": self.feedback,
        }
        if self.details:
            payload["details"] = self.details
        return payload


@dataclass(frozen=True)
class CsvTable:
    fieldnames: set[str]
    rows: list[dict[str, str]]
