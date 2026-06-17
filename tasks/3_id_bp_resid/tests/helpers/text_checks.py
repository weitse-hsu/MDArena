from __future__ import annotations

from pathlib import Path


def normalized_lines(
    path: Path,
    *,
    strip: bool = True,
    collapse_whitespace: bool = True,
    uppercase: bool = True,
) -> list[str]:
    lines = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if strip:
            line = line.strip()
        if collapse_whitespace:
            line = " ".join(line.split())
        if uppercase:
            line = line.upper()
        if line:
            lines.append(line)
    return lines


def assert_line_set_matches(
    *,
    actual: Path,
    reference: Path,
    allow_duplicates: bool = False,
) -> None:
    actual_lines = normalized_lines(actual)
    reference_lines = normalized_lines(reference)

    if not allow_duplicates:
        duplicates = sorted(
            {
                line
                for line in actual_lines
                if actual_lines.count(line) > 1
            }
        )
        assert not duplicates, f"Duplicate output line(s): {duplicates}"

    missing = sorted(set(reference_lines) - set(actual_lines))
    unexpected = sorted(set(actual_lines) - set(reference_lines))
    assert not missing and not unexpected, (
        f"Line-set mismatch: missing={missing}, unexpected={unexpected}"
    )
