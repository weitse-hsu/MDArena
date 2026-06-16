"""Deterministic benchmark check registry."""

from .models import CheckResult
from .registry import CHECKS

__all__ = ["CHECKS", "CheckResult"]
